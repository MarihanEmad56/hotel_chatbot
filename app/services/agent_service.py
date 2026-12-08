"""Understanding by the model, facts from the database.

The old design routed every message through a fixed list of intents and regexes, so a question that
was phrased in a way nobody had listed ended in "please clarify". Here the language model is only
asked ONE thing: *which data lookups answer this question?* It returns a small JSON plan such as

    {"language": "Arabic",
     "calls": [{"tool": "facilities", "args": {"hotel": "Rixos Radamis", "names": ["gym", "spa"]}},
               {"tool": "airport_transfers", "args": {"hotel": "CURRENT"}}]}

The backend validates the plan, runs each lookup against the database and writes the answer from the
returned rows. The model never writes a fact, so it cannot invent one ("cleanliness", a price, a
distance). One question can combine several lookups ("is there a gym and how far is the airport?"),
which a fixed intent list cannot do.

If the model is unavailable, returns an invalid plan, or picks no tool, ``run_agent`` returns None and
the regular rule-based pipeline answers instead.

Environment:
    AGENT_ENABLED=1            (default) turn the layer on/off
    AGENT_TIMEOUT_SECONDS=15   planner deadline
"""

from __future__ import annotations

import json
import logging
import os
import re
from time import perf_counter
from typing import Any

from sqlalchemy.orm import Session

from app.services.conversation_understanding import (
    RoomRequirements,
    detect_social_act,
    is_arabic,
    is_room_spec_request,
    looks_like_arabizi,
    parse_room_requirements,
    resolve_ordinal,
    search_rooms_by_requirements,
    format_room_match_reply,
)
from app.services.llm_service import generate_response

logger = logging.getLogger(__name__)

MAX_CALLS = 4

TOOLS: dict[str, str] = {
    "list_hotels": 'Lists the hotels. args: {"city": optional city name}',
    "hotel_overview": 'Description, star rating, highlights, size (number of rooms), restaurants and facilities summary of one hotel. args: {"hotel": name|"CURRENT"}',
    "room_types": (
        'Room categories of a hotel, optionally filtered. args: {"hotel": name|"CURRENT", "bedrooms": int?, "beds": int?, '
        '"guests": int? (maximum capacity wanted), "view": "sea"|"garden"|"pool"?, "private_pool": bool?, '
        '"kind": "villa"|"bungalow"|"chalet"|"duplex"|"studio"?, "prices": bool? (true when the customer asks for prices)}'
    ),
    "room_count": 'How many physical rooms and room types a hotel has. args: {"hotel": name|"CURRENT"}',
    "facilities": (
        'Facilities (pool, kids pool, gym, spa, beach, kids club, aqua park...) with hours, location, charges. '
        'args: {"hotel": name|"CURRENT", "names": [facility words as the customer said them]?  (omit to list all)}'
    ),
    "restaurants": 'Restaurants and bars with cuisine and reservation rules. args: {"hotel": name|"CURRENT"}',
    "meal_plans": (
        'Food: breakfast/lunch/dinner menus and hours, themed nights, kids meals, vegetarian/halal/vegan/gluten-free, room service, '
        'and what each meal plan (half board, full board, all inclusive) includes. '
        'args: {"hotel": name|"CURRENT", "focus": words naming the meal, e.g. "breakfast"|"dinner"|"kids"|"vegetarian"|"themed nights"?}'
    ),
    "policies": (
        'Check-in/out, cancellation, pets, smoking, children, extra bed, deposit, ID, dress code, accessibility. '
        'args: {"hotel": name|"CURRENT", "topic": words about the topic}'
    ),
    "airport_transfers": 'Nearest airport, distance, drive time and transfer vehicles with prices. args: {"hotel": name|"CURRENT"}',
    "promotions": 'Active offers and discounts. args: {"hotel": name|"CURRENT"}',
    "contact_location": 'Address, map link, phone, email. args: {"hotel": name|"CURRENT"}',
    "recommend_hotel": (
        'Compare branches on recorded data (room size, sea views, private pools, family rooms, kids club, lowest price) '
        'and recommend one. args: {"city": optional city name}. Use for "which is best / cheapest / for families".'
    ),
    "compare_hotels": 'Side-by-side facts for two or more named hotels. args: {"hotels": [names]}',
}

PLANNER_SYSTEM = """You are the understanding layer of a hotel concierge chatbot for Rixos hotels in Egypt.
Your ONLY job is to decide which data lookups answer the customer's latest message. You never answer it.
Customers write English, Modern Standard Arabic, Egyptian dialect (أوضة، عايز، فين، بكام، ايه)
and Arabic typed in Latin letters ("3ayez ghorfa"). Typos are normal; understand the meaning.

Return ONLY JSON: {"language":"Arabic"|"English","calls":[{"tool":"...","args":{...}}]}
Rules:
- Pick 1 to 4 tools. Combine tools when the message asks several things.
- Use "CURRENT" for the hotel when the customer means the hotel already being discussed or names none.
  If the customer names a hotel or city, put that name in args.
- Resolve references ("it", "that one", "and the price?", "why?") from the recent dialogue.
- Cleanliness, guest reviews and staff quality are NOT recorded. For "which is best" use recommend_hotel anyway.
- If the latest message is clearly about a topic outside Rixos hotels and hotel services, return "calls": []. Do not choose a hotel tool just because a hotel appeared incidentally in the message.
- For short follow-ups, use the recent dialogue to decide whether they continue a hotel topic; do not treat them as standalone unrelated questions.
- Greetings, thanks, booking confirmation, live availability, or anything no tool covers: return "calls": [].
- Never invent tool names or arguments. Omit arguments you are unsure about.
"""


def agent_enabled() -> bool:
    return os.getenv("AGENT_ENABLED", "1") != "0"


def _extract_json(raw: str) -> dict | None:
    text = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.DOTALL).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.IGNORECASE | re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def validate_plan(data: dict | None) -> list[dict[str, Any]]:
    """Keep only well-formed calls to known tools."""
    if not data:
        return []
    calls = []
    for item in (data.get("calls") or [])[:MAX_CALLS]:
        if not isinstance(item, dict) or item.get("tool") not in TOOLS:
            continue
        args = item.get("args") if isinstance(item.get("args"), dict) else {}
        calls.append({"tool": item["tool"], "args": args})
    return calls


def pipeline_owns(message: str, booking_context: dict[str, Any]) -> bool:
    """Follow-ups that depend on conversation state stay with the rule-based pipeline, which tracks it."""
    from app.services import chat_service as cs
    from app.services import hotel_operations_service as ops

    # Map and address requests use the same deterministic branch resolution in
    # Chat; bypassing the planner prevents it from choosing a sibling property.
    if ops.is_hotel_location_request(message):
        return True

    # Explicit subjects and known facilities have deterministic routes. Do not
    # spend a planner call deciding between the room and hotel facility tools.
    if cs.is_room_feature_question(message) or (
        cs.mentions_room(message) and cs.is_room_spec_request(message)
    ):
        return True
    if not cs.mentions_room(message) and (
        cs.is_hotel_features_followup(message)
        or cs.resolve_requested_facility(message).status == "matched"
    ):
        return True

    topic = booking_context.get("current_topic")
    if booking_context.get("last_room_type_ids"):
        from app.services import chat_service as cs
        if (
            cs.is_room_feature_listing_request(message)
            or cs.is_room_explanation_followup(message, booking_context)
            or cs.is_room_feature_followup(message)
        ):
            return True
    if booking_context.get("current_hotel_id"):
        text = message.casefold()
        short_followup = len(text.split()) <= 10
        if (
            topic == "transportation"
            and short_followup
            and cs.detect_transport_vehicle_type(message) is not None
        ):
            return True
        if short_followup and re.search(
            r"مميزات|ميزات|اللي\s+بيميز|احكيلي\s+عنه|اشرحلي\s+عنه|"
            r"features?\s+of\s+(?:it|this)|what\s+makes\s+it|tell\s+me\s+about\s+it|"
            r"مطار|airport|توصيل|استقبال|فطار|افطار|فطور|breakfast|غدا|غداء|lunch|"
            r"عشا|عشاء|dinner|مطاعم|restaurants?|مسبح|حمام\s+سباحه|شاطئ|شاطي|pool|beach|"
            r"جيم|gym|سبا|spa|نادي\s+اطفال|kids\s+club",
            text,
        ):
            return True
        if booking_context.get("current_topic") == "transportation" and short_followup and re.search(
            r"distance|far|long|time|minutes?|hours?|price|fare|car|vehicle|كم|بعيد|المسافه|المسافة|"
            r"وقت|بياخد|ياخد|سعر|بكام|العربيه|العربية",
            text,
        ):
            return True
        if booking_context.get("current_topic") in {"meal", "restaurant"} and short_followup and re.search(
            r"breakfast|lunch|dinner|vegetarian|vegan|gluten|hours?|time|when|where|مواعيد|الفطار|الإفطار|"
            r"الغدا|الغداء|العشا|العشاء|نباتي|حساسيه|حساسية|فين|امتى|متى|يفتح|بيفتح",
            text,
        ):
            return True
        if topic in {"room_catalog", "room_details", "room_features", "room_comparison", "room_spec"}:
            if re.search(
                r"coffee|قهو|ماكين|بانيو|bathtub|shower|دش|بلكون|شرفه|view|اطلال|مساح|size|"
                r"wheelchair|كرسي\s+متحرك|cot|crib|سرير\s+(?:اطفال|طفل)|تسع",
                text,
            ):
                return True
    if is_room_spec_request(message) or (topic in {"room_spec", "room_spec_search"} and not parse_room_requirements(message).is_empty()):
        return True
    if booking_context.get("last_room_type_ids") and resolve_ordinal(message, len(booking_context["last_room_type_ids"])) is not None:
        return True
    if booking_context.get("pending_intent"):
        return True
    return False


async def plan(message: str, conversation_context: list[dict], hotels: list[Any], current_hotel: Any | None) -> tuple[list[dict], str | None]:
    dialogue = "\n".join(
        f"{'Customer' if item.get('sender_type') == 'CUSTOMER' else 'Assistant'}: {str(item.get('content', ''))[:260]}"
        for item in (conversation_context or [])[-6:]
    )
    catalogue = "\n".join(f"- {h.name} ({getattr(getattr(h, 'city', None), 'name_en', '')})" for h in hotels)
    tool_text = "\n".join(f"* {name}: {desc}" for name, desc in TOOLS.items())
    prompt = (
        f"TOOLS:\n{tool_text}\n\nHOTELS:\n{catalogue}\n"
        f"CURRENT HOTEL: {current_hotel.name if current_hotel else 'none'}\n\n"
        f"RECENT DIALOGUE:\n{dialogue or '(none)'}\n\nCUSTOMER MESSAGE: {message}\n\nJSON:"
    )
    raw = await generate_response(
        prompt=prompt,
        system_message=PLANNER_SYSTEM,
        response_format="json",
        max_tokens=int(os.getenv("AGENT_MAX_TOKENS", "260")),
        timeout_seconds=float(os.getenv("AGENT_TIMEOUT_SECONDS", "15")),
        purpose="agent_planning",
    )
    data = _extract_json(raw)
    language = data.get("language") if data else None
    return validate_plan(data), language if language in {"Arabic", "English"} else None


# --------------------------------------------------------------------------- #
# Executing the plan (all facts come from the database)
# --------------------------------------------------------------------------- #

class NeedHotel(Exception):
    """A tool needs a hotel and none could be determined."""


def _resolve_hotel(db: Session, arg: Any, current_hotel: Any | None):
    from app.services import chat_service as cs

    text = str(arg or "").strip()
    if text and text.upper() != "CURRENT":
        found = cs.find_hotel_in_message(db, text)
        if found is not None:
            return found
        city = cs.find_city_in_message(db, text)
        if city is not None:
            in_city = cs.get_hotels_by_city(db, city.id)
            if len(in_city) == 1:
                return in_city[0]
    if current_hotel is not None and (not text or text.upper() == "CURRENT"):
        return current_hotel
    raise NeedHotel(text)


async def _execute(db: Session, call: dict[str, Any], language: str, message: str, current_hotel: Any | None, conversation_id: str):
    """Run one lookup. Returns (text, hotel_or_None)."""
    from app.services import chat_service as cs
    from app.services import hotel_operations_service as ops

    tool, args = call["tool"], call["args"]
    arabic = language == "Arabic"

    if tool == "list_hotels":
        city_text = str(args.get("city") or message)
        return await cs.generate_hotel_list_reply(db=db, language=language, message=city_text), None

    if tool == "recommend_hotel":
        city = cs.find_city_in_message(db, str(args.get("city") or message))
        hotels = cs.get_hotels_by_city(db, city.id) if city else cs.get_all_hotels(db=db)
        return cs.generate_hotel_recommendation_reply(
            db=db, hotels=hotels, language=language, conversation_id=conversation_id, message=message,
        ), None

    if tool == "compare_hotels":
        names = args.get("hotels") if isinstance(args.get("hotels"), list) else []
        hotels = []
        for name in names[:4]:
            found = cs.find_hotel_in_message(db, str(name))
            if found is not None and found not in hotels:
                hotels.append(found)
        if len(hotels) < 2:
            raise NeedHotel("compare")
        rows = [cs._hotel_recommendation_metrics(db, h) for h in hotels]
        lines = ["مقارنة سريعة من البيانات المسجلة:" if arabic else "Quick comparison from the recorded data:"]
        for row in rows:
            facts = []
            hotel = row["hotel"]
            if row["average_area"]:
                facts.append((f"متوسط المساحة {row['average_area']:.0f} م²" if arabic else f"average room {row['average_area']:.0f} m²"))
            if row["sea_count"]:
                facts.append((f"إطلالة بحرية في {row['sea_count']} من أصل {cs._types_word(row['room_count'])}" if arabic
                              else f"sea views in {row['sea_count']} of {row['room_count']} room types"))
            if row["private_pool_count"]:
                facts.append((f"{row['private_pool_count']} بمسبح خاص" if arabic else f"{row['private_pool_count']} with a private pool"))
            if row["kids_club"]:
                facts.append("نادي أطفال" if arabic else "kids club")
            if row["min_price"] is not None:
                facts.append((f"يبدأ من {row['min_price']:,.0f} جنيه" if arabic else f"from {row['min_price']:,.0f} EGP"))
            inventory = ops.get_room_inventory(db, hotel.id)
            if inventory["total_rooms"]:
                facts.append((f"حوالي {inventory['total_rooms']} غرفة" if arabic else f"about {inventory['total_rooms']} rooms"))
            lines.append(f"• {cs.get_hotel_display_name(hotel, language)}: " + " | ".join(facts))
        return "\n".join(lines), None

    hotel = _resolve_hotel(db, args.get("hotel"), current_hotel)
    name = cs.get_hotel_display_name(hotel, language)

    if tool == "hotel_overview":
        return await cs.generate_hotel_information_reply(
            db=db, message=message, language=language, intent="HOTEL_GENERAL_INQUIRY", hotel=hotel, conversation_context=[],
        ), hotel

    if tool == "room_count":
        rooms = cs.get_room_types_by_hotel(db=db, hotel_id=hotel.id)
        sentence = ops.format_room_total_sentence(ops.get_room_inventory(db, hotel.id), name, len(rooms), language)
        return sentence or (f"المسجل {len(rooms)} نوع غرفة." if arabic else f"{len(rooms)} room types are registered."), hotel

    if tool == "room_types":
        kind = args.get("kind")
        req = _room_requirements_for_call(db, args, message, conversation_id)
        if kind and str(kind).lower() in {k[0] for k in cs._ACCOMMODATION_KINDS} and req.is_empty():
            rooms = cs.get_room_types_by_hotel(db=db, hotel_id=hotel.id)
            key = str(kind).lower()
            word = next(k[2] for k in cs._ACCOMMODATION_KINDS if k[0] == key)
            return cs.generate_accommodation_kind_reply(db, hotel, rooms, (key, word), language), hotel
        if req.is_empty():
            rooms = cs.get_room_types_by_hotel(db=db, hotel_id=hotel.id)
            return cs.format_room_catalog_reply(rooms, hotel, language), hotel

        # Constrained searches must be narrowed in SQL before any match ranking.
        # The all-room query is intentionally not used as a filtering source.
        rooms = cs.search_room_types_by_requirements(db, hotel.id, req)
        if kind and str(kind).lower() in {k[0] for k in cs._ACCOMMODATION_KINDS}:
            rooms = [room for room in rooms if str(kind).casefold() in room.name.casefold()]
        outcome = search_rooms_by_requirements(rooms, req)
        shown = [m.room for m in (outcome.exact + outcome.possible)[:12] + outcome.near]
        prices = cs._room_price_labels(db, shown, language) if args.get("prices") else None
        return format_room_match_reply(outcome, name, language, prices=prices, limit=12), hotel

    if tool == "facilities":
        wanted = [str(n) for n in (args.get("names") or []) if str(n).strip()]
        facilities = (cs.get_hotel_facilities_by_name(db=db, hotel_name=hotel.name) or {}).get("facilities", [])
        sample_notice = ""
        if not wanted:
            names = [(cs.get_facility_arabic_name(f) if arabic else f["name"]) for f in facilities if f.get("is_available")]
            reply = (("المرافق الموجودة في " + name + ": " + "، ".join(names) + ".") if arabic
                     else (f"Facilities at {hotel.name}: " + ", ".join(names) + "."))
            return sample_notice + reply, hotel
        parts = []
        for word in wanted[:4]:
            keys = cs.resolve_all_requested_facilities(word) or []
            if not keys:
                continue
            if keys[0] == "restaurant":
                parts.append(ops.format_restaurants_reply(cs.get_hotel_restaurants(db, hotel.id), name, language))
                continue
            code = cs.normalize_text(keys[0].replace(" ", "_"))
            found = next((f for f in facilities if cs.get_facility_code(f) == code), None)
            parts.append(
                cs.describe_facility_fallback(found, name, hotel.name, language) if found is not None
                else (f"{cs.FACILITY_NAMES_BY_KEY.get(keys[0], keys[0])} مش موجود في {name}." if arabic else f"{keys[0].title()} is not listed at {hotel.name}.")
            )
        if not parts:
            raise NeedHotel("facility")
        return sample_notice + "\n".join(parts), hotel

    if tool == "restaurants":
        return ops.format_restaurants_reply(cs.get_hotel_restaurants(db, hotel.id), name, language), hotel
    if tool == "meal_plans":
        return cs.generate_meal_information_reply(db, hotel, language, str(args.get("focus") or message)), hotel
    if tool == "policies":
        policies = cs.get_hotel_policies(db, hotel.id)
        return ops.format_policy_reply(policies, str(args.get("topic") or message), language), hotel
    if tool == "airport_transfers":
        airports = ops.get_hotel_airports(db, hotel.id)
        from app.services.booking_context_service import get_booking_context, update_booking_context
        context = get_booking_context(db, conversation_id)
        selected, airport_code, vehicle_type = ops.resolve_transport_selection(
            airports, message, context, hotel.id
        )
        update_booking_context(db, conversation_id, {
            "current_hotel_id": hotel.id,
            "current_city_id": hotel.city_id,
            "current_topic": "transportation",
            "current_airport_code": airport_code,
            "current_vehicle_type": vehicle_type,
        })
        return ops.format_transport_reply(selected, name, language), hotel
    if tool == "promotions":
        promotions = cs.get_hotel_promotions(db=db, hotel_id=hotel.id)
        return ops.format_promotions_reply(promotions, language), hotel
    if tool == "contact_location":
        profile = cs.get_hotel_information(db=db, hotel_id=hotel.id) or {}
        city_obj = getattr(hotel, "city", None)
        profile["city_display"] = (cs.get_city_display_name(city_obj.name_en, language) if arabic else city_obj.name_en) if city_obj is not None else profile.get("city")
        return ops.format_location_reply(profile, name, ops.get_hotel_airports(db, hotel.id), language) + (
            "\n" + ops.format_contact_reply(profile, name, language)
        ), hotel
    raise NeedHotel(tool)


def _int(value: Any) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 0 < number <= 30 else None


def _room_requirements_for_call(
    db: Session,
    args: dict[str, Any],
    message: str,
    conversation_id: str,
) -> RoomRequirements:
    """Combine planner arguments, explicit wording, and active room criteria.

    The planner can miss a dimension in colloquial wording. Parsing the guest's
    own message here makes the tool execution independent of ``pipeline_owns``.
    New criteria take precedence over saved criteria, while unspecified fields
    remain sticky for a room search follow-up.
    """
    planned = RoomRequirements(
        bedrooms=_int(args.get("bedrooms")),
        beds=_int(args.get("beds")),
        bed_kind=args.get("bed_kind") if isinstance(args.get("bed_kind"), str) else None,
        guests=_int(args.get("guests")),
        view=args.get("view") if args.get("view") in {"sea", "garden", "pool"} else None,
        private_pool=bool(args.get("private_pool")),
    )
    parsed = parse_room_requirements(message)
    current = parsed.merged_over(planned)
    if re.search(r"(?<![\w])single\s+bed(?![\w])", message.casefold()):
        # Treat this phrase as bed count, even if the planner labels "single"
        # as a bed type. It must not become a SQL text filter for that type.
        current.bed_kind = None

    if conversation_id:
        from app.services.booking_context_service import get_booking_context

        saved = get_booking_context(db, conversation_id)
        if saved.get("current_topic") in {"room_spec", "room_spec_search"}:
            previous = RoomRequirements.from_dict(saved.get("room_requirements"))
            current = current.merged_over(previous)
    return current


async def _run_agent_internal(
    db: Session,
    message: str,
    conversation_id: str,
    conversation_context: list[dict],
    booking_context: dict[str, Any],
) -> str | None:
    """Return the answer, or None to let the rule-based pipeline handle the message."""
    from app.services import chat_service as cs
    from app.services.chat_guard_service import _safe_local_classification

    local_scope = _safe_local_classification(message, conversation_context)
    if local_scope.get("category") == "OUT_OF_SCOPE":
        # Let Chat produce the customer-facing redirect; the Agent should not
        # spend a planner call or select an unrelated hotel lookup tool.
        return None

    # Room recommendations must use the deterministic comparison and its
    # verified room facts; a generic tool plan can otherwise return a catalog.
    if (
        not agent_enabled()
        or detect_social_act(message)
        or pipeline_owns(message, booking_context)
        or cs.is_room_recommendation_request(message)
    ):
        return None

    hotels = cs.get_all_hotels(db=db)
    current_hotel = None
    if booking_context.get("current_hotel_id"):
        current_hotel = next((h for h in hotels if h.id == booking_context["current_hotel_id"]), None)
    try:
        calls, planned_language = await plan(message, conversation_context, hotels, current_hotel)
    except Exception:
        logger.info("agent_planner_unavailable falling_back_to_pipeline")
        return None
    if not calls:
        return None

    language = planned_language or ("Arabic" if (is_arabic(message) or looks_like_arabizi(message)) else "English")
    parts: list[str] = []
    used_hotel = None
    try:
        for call in calls:
            text, hotel = await _execute(db, call, language, message, current_hotel, conversation_id)
            if text and text not in parts:
                parts.append(text)
            used_hotel = hotel or used_hotel
    except NeedHotel:
        logger.info("agent_needs_hotel falling_back_to_pipeline")
        return None
    except Exception:
        logger.exception("agent_tool_failed falling_back_to_pipeline")
        return None
    if not parts:
        return None

    from app.services.booking_context_service import get_booking_context, update_booking_context
    tool_names = {call["tool"] for call in calls}
    if tool_names == {"recommend_hotel"}:
        # The recommendation formatter stores its selected hotel and ordered alternatives.
        pass
    elif "compare_hotels" in tool_names:
        compare_call = next(call for call in calls if call["tool"] == "compare_hotels")
        from app.services import chat_service as cs
        compared = [
            hotel for name in (compare_call["args"].get("hotels") or [])[:4]
            if (hotel := cs.find_hotel_in_message(db, str(name))) is not None
        ]
        updates = {
            "comparison_hotel_ids": [hotel.id for hotel in compared],
            "last_hotel_ids": [hotel.id for hotel in compared],
            "current_topic": "hotel_comparison",
            "requested_language": language,
        }
        if compared:
            updates.update({"previous_hotel_id": compared[0].id, "current_hotel_id": compared[-1].id,
                            "current_city_id": compared[-1].city_id})
        update_booking_context(db, conversation_id, updates)
    elif used_hotel is not None:
        topic_by_tool = {
            "hotel_overview": "hotel_overview", "room_types": "room_catalog",
            "room_count": "room_count", "facilities": "hotel_facility",
            "restaurants": "restaurant", "meal_plans": "meal",
            "airport_transfers": "transportation", "policies": "hotel_policy",
            "contact_location": "hotel_contact",
        }
        topic = next((topic_by_tool[name] for name in (
            "room_types", "meal_plans", "restaurants", "facilities", "airport_transfers",
            "policies", "contact_location", "room_count", "hotel_overview",
        ) if name in tool_names), "hotel_overview")
        updates = {
            "current_hotel_id": used_hotel.id, "current_city_id": used_hotel.city_id,
            "current_topic": topic, "requested_language": language,
        }
        if (
            str(booking_context.get("current_hotel_id")) != str(used_hotel.id)
            and "airport_transfers" not in tool_names
        ):
            updates["current_airport_code"] = None
            updates["current_vehicle_type"] = None
        if "facilities" in tool_names:
            from app.services import chat_service as cs
            requested = cs.resolve_all_requested_facilities(message)
            if len(requested) == 1:
                updates["current_service_code"] = requested[0].replace(" ", "_").upper()
            updates["current_feature_query"] = message
        if "meal_plans" in tool_names:
            from app.services.hotel_operations_service import detect_meal_focus
            meal = detect_meal_focus(message)
            if meal:
                updates["current_meal_type"] = meal
            from app.services import chat_service as cs
            restaurants = cs.get_hotel_restaurants(db, used_hotel.id)
            if restaurants:
                match = cs.rank_entities(message, [(r["name"], [r["name"], r.get("cuisine") or "", r.get("venue_type") or ""]) for r in restaurants])
                if match.status == "matched" and match.candidate:
                    updates["current_restaurant_name"] = match.candidate
        if "room_types" in tool_names:
            from app.services import chat_service as cs
            args = next(call["args"] for call in calls if call["tool"] == "room_types")
            kind = args.get("kind")
            requirements = _room_requirements_for_call(db, args, message, conversation_id)
            if requirements.is_empty():
                rooms = cs.get_room_types_by_hotel(db, used_hotel.id)
            else:
                rooms = cs.search_room_types_by_requirements(db, used_hotel.id, requirements)
                outcome = search_rooms_by_requirements(rooms, requirements)
                rooms = [item.room for item in (outcome.exact + outcome.possible)[:12] + outcome.near]
            if kind:
                rooms = [room for room in rooms if str(kind).casefold() in room.name.casefold()]
            room_ids = list(dict.fromkeys(room.id for room in rooms))
            updates["last_room_type_ids"] = room_ids
            updates["current_room_type_id"] = room_ids[0] if len(room_ids) == 1 else None
            updates["current_topic"] = "room_spec" if not requirements.is_empty() or kind else "room_catalog"
            if not requirements.is_empty():
                updates["room_requirements"] = requirements.to_dict()
        update_booking_context(db, conversation_id, updates)
    reply = "\n\n".join(parts)

    from app.services.humanizer_service import polish_reply
    reply = await polish_reply(reply, message, language, protected_names=[h.name for h in hotels], conversation_context=conversation_context)
    logger.info("agent_answered tools=%s", [c["tool"] for c in calls])
    return reply


async def run_agent(
    db: Session,
    message: str,
    conversation_id: str,
    conversation_context: list[dict],
    booking_context: dict[str, Any],
) -> str | None:
    """Time the full agent stage, including local bypasses and fallbacks."""
    started = perf_counter()
    status = "fallback"
    try:
        result = await _run_agent_internal(
            db, message, conversation_id, conversation_context, booking_context,
        )
        status = "answered" if result else "fallback"
        return result
    except Exception:
        status = "error"
        raise
    finally:
        logger.info("agent_stage_complete status=%s duration_ms=%.1f",
                    status, (perf_counter() - started) * 1000)
