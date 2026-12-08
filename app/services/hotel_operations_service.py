"""Read-side access (and plain-language fallbacks) for the operational hotel data:

* airports, distances and airport-transfer options
* what each meal plan includes
* physical room inventory (how many real rooms exist, by room type)

Everything is returned as plain dicts so it can be handed to the grounded-reply layer as
verified database facts. Text builders produce deterministic answers used as the fallback
when the language model is unavailable or its answer fails validation.
"""

from __future__ import annotations

from decimal import Decimal
import re
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from app.database.models import HotelAirport, HotelMealOffering, HotelMealPlan, HotelRoom, RoomType
from app.services.conversation_understanding import fold

_VEHICLE_EN = {"PRIVATE_CAR": "private car", "MINIVAN": "minivan", "SHARED_SHUTTLE": "shared shuttle", "VIP": "VIP car"}
_VEHICLE_AR = {"PRIVATE_CAR": "سيارة خاصة", "MINIVAN": "ميني فان", "SHARED_SHUTTLE": "شاتل مشترك", "VIP": "سيارة VIP"}
_MEAL_EN = {"breakfast": "breakfast", "lunch": "lunch", "dinner": "dinner", "snacks": "snacks"}
_MEAL_AR = {"breakfast": "الإفطار", "lunch": "الغداء", "dinner": "العشاء", "snacks": "سناكس"}
_PLAN_ORDER = {"ROOM_ONLY": 0, "BREAKFAST": 1, "HALF_BOARD": 2, "FULL_BOARD": 3, "ALL_INCLUSIVE": 4}


def _num(value: Any) -> str:
    if isinstance(value, Decimal):
        value = float(value)
    return f"{value:g}" if isinstance(value, float) else str(value)


def _types_ar(count: int) -> str:
    if count == 1:
        return "نوع غرفة واحد"
    if count == 2:
        return "نوعين من الغرف"
    return f"{count} أنواع غرف" if count <= 10 else f"{count} نوع غرفة"


def _money(value: Any) -> str:
    return f"{float(value):,.0f}"


def _format_transfer_price(option: dict[str, Any], arabic: bool) -> str:
    status = str(option.get("data_status") or "UNVERIFIED").upper()
    if status == "UNVERIFIED":
        return "السعر عند الطلب" if arabic else "price on request"
    basis = option.get("pricing_basis")
    if basis == "INCLUDED":
        return "مشمول في الإقامة" if arabic else "included in the stay"
    currency = str(option.get("currency_code") or "").strip()
    currency_part = f" {currency}" if currency else ""
    unit = ("للفرد" if basis == "PER_PERSON" else "للسيارة") if arabic else ("per person" if basis == "PER_PERSON" else "per vehicle")
    direction = ("اتجاه واحد" if option.get("one_way", True) else "ذهاب وعودة") if arabic else ("one way" if option.get("one_way", True) else "round trip")
    def amount(value: Any) -> str:
        return f"{float(value):,.2f}".rstrip("0").rstrip(".")
    pieces = []
    price = option.get("price_amount")
    if price is not None:
        pieces.append(f"{amount(price)}{currency_part} {unit} ({direction})" if arabic else f"{amount(price)}{currency_part} {unit} {direction}")
    round_trip = option.get("round_trip_price")
    if round_trip is not None:
        pieces.append(f"ذهاب وعودة: {amount(round_trip)}{currency_part}" if arabic else f"round trip: {amount(round_trip)}{currency_part}")
    if not pieces:
        return "السعر عند الطلب" if arabic else "price on request"
    return "، ".join(pieces) if arabic else ", ".join(pieces)


# --------------------------------------------------------------------------- #
# Airports and transfers
# --------------------------------------------------------------------------- #

def get_hotel_airports(db: Session, hotel_id: int) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(HotelAirport)
        .options(selectinload(HotelAirport.transfer_options))
        .where(HotelAirport.property_id == hotel_id)
        .order_by(HotelAirport.is_primary.desc(), HotelAirport.distance_km)
    ).all()
    return [{
        "name": row.name,
        "name_ar": row.name_ar,
        "iata_code": row.iata_code,
        "distance_km": float(row.distance_km) if row.distance_km is not None else None,
        "drive_time_minutes": row.drive_time_minutes,
        "is_primary": row.is_primary,
        "notes": row.notes,
        "notes_ar": row.notes_ar,
        "taxi_fare_min": float(row.taxi_fare_min) if row.taxi_fare_min is not None else None,
        "taxi_fare_max": float(row.taxi_fare_max) if row.taxi_fare_max is not None else None,
        "data_status": row.data_status,
        "transfer_options": [{
            "vehicle_name_ar": option.vehicle_name_ar,
            "description": option.description,
            "description_ar": option.description_ar,
            "round_trip_price": float(option.round_trip_price) if option.round_trip_price is not None else None,
            "free_waiting_minutes": option.free_waiting_minutes,
            "night_surcharge_percent": option.night_surcharge_percent,
            "night_surcharge_hours": option.night_surcharge_hours,
            "flight_tracking": option.flight_tracking,
            "meeting_point": option.meeting_point,
            "meeting_point_ar": option.meeting_point_ar,
            "cancellation_policy": option.cancellation_policy,
            "cancellation_policy_ar": option.cancellation_policy_ar,
            "booking_instructions": option.booking_instructions,
            "booking_instructions_ar": option.booking_instructions_ar,
            "departure_lead_minutes": option.departure_lead_minutes,
            "payment_methods": option.payment_methods,
            "payment_methods_ar": option.payment_methods_ar,
            "vehicle_type": option.vehicle_type,
            "passenger_capacity": option.passenger_capacity,
            "luggage_capacity": option.luggage_capacity,
            "price_amount": float(option.price_amount) if option.price_amount is not None else None,
            "currency_code": option.currency_code,
            "pricing_basis": option.pricing_basis,
            "one_way": option.one_way,
            "advance_notice_hours": option.advance_notice_hours,
            "available_24h": option.available_24h,
            "meet_and_greet": option.meet_and_greet,
            "child_seat_on_request": option.child_seat_on_request,
            "notes": option.notes,
            "data_status": option.data_status,
        } for option in row.transfer_options if option.is_active],
    } for row in rows]


def has_displayable_transfer_options(airports: list[dict[str, Any]]) -> bool:
    """Whether scoped airport data contains a usable demo or verified option."""
    return any(
        bool(option.get("vehicle_type"))
        and str(option.get("data_status") or "UNVERIFIED").upper() in {"SAMPLE", "VERIFIED"}
        for airport in airports
        for option in airport.get("transfer_options") or []
    )


_VEHICLE_ALIASES = {
    "PRIVATE_CAR": ("private car", "private vehicle", "سيارة خاصة", "العربية الخاصة", "العربيه الخاصه", "عربية خاصة", "عربيه خاصه", "خصوصي"),
    "MINIVAN": ("minivan", "mini van", "ميني فان", "مينى فان"),
    "SHARED_SHUTTLE": ("shared bus", "shared shuttle", "shuttle bus", "باص مشترك", "أتوبيس مشترك", "اتوبيس مشترك", "شاتل مشترك"),
}


def detect_transport_vehicle_type(message: str) -> str | None:
    """Resolve an explicitly named transfer vehicle without consulting an LLM."""
    text = fold(message).casefold()
    for vehicle_type, aliases in _VEHICLE_ALIASES.items():
        if any(fold(alias).casefold() in text for alias in aliases):
            return vehicle_type
    return None


def _names_unmatched_airport(message: str) -> bool:
    """Recognise an airport location mention, not ordinary airport questions."""
    import re

    text = fold(message).casefold()
    # In an imperative such as "Show airport transfers", the word before
    # "airport" is the request verb, not an airport name. Keep this separate
    # from place detection so an explicit "Show Dubai airport" still counts
    # as a named airport request.
    if re.search(
        r"\b(?:show|list)\s+(?:the\s+)?airport\s+(?:transfers?|transfer\s+options)\b",
        text,
    ):
        return False

    # A named place normally occupies the slot next to "airport" or follows a
    # location preposition. Generic question words and hotel references are not
    # treated as airport names.
    function_words = {
        "the", "a", "an", "is", "are", "was", "were", "do", "does", "did",
        "you", "we", "there", "offer", "have", "nearest", "closest", "far",
        "near", "close", "international", "airport", "hotel", "property", "resort",
        "\u062f\u0648\u0644\u064a", "\u062f\u0648\u0644\u064a\u0629", "\u0642\u0631\u064a\u0628", "\u0642\u0631\u064a\u0628\u0629", "\u0627\u0642\u0631\u0628", "\u0627\u0644\u0627\u0642\u0631\u0628",
        "branch", "\u0645\u0646", "\u0627\u0644\u0649", "\u0641\u064a", "\u0644", "\u0644\u0644", "\u0628\u062a\u0627\u0639", "\u0628\u062a\u0627\u0639\u0629",
        "\u0627\u0644\u0641\u0646\u062f\u0642", "\u0641\u0646\u062f\u0642", "\u0627\u0644\u0641\u0631\u0639", "\u0627\u0644\u062f\u0648\u0644\u064a", "\u0627\u0644\u062f\u0648\u0644\u064a\u0629", "\u0627\u0644\u0645\u0637\u0627\u0631",
    }

    if re.search(r"\b[A-Z]{3}\s+airport\b", message):
        return True

    english_location = re.search(
        r"\b(?:at|from|to|via|through)\s+(?:the\s+)?([a-z][a-z-]*)\s+airport\b"
        r"|\b([a-z][a-z-]*)\s+airport\b"
        r"|\bairport\s+(?:in|of|near|around|at)\s+([a-z][a-z-]*)\b"
        r"|\b([a-z][a-z-]*)\s+international\s+airport\b",
        text,
    )
    if english_location:
        place = next((group for group in english_location.groups() if group), "")
        if place not in function_words:
            return True

    # The bare Arabic form introduces a place; the definite form "??????" and
    # references such as "???? ??????" describe a generic hotel airport.
    arabic_location = re.search(r"(?<!\u0627\u0644)\u0645\u0637\u0627\u0631\s+([\u0600-\u06ff]+)", text)
    return bool(arabic_location and arabic_location.group(1) not in function_words)

def resolve_transport_selection(
    airports: list[dict[str, Any]],
    message: str,
    booking_context: dict[str, Any] | None,
    hotel_id: int,
) -> tuple[list[dict[str, Any]], str | None, str | None]:
    """Scope airport and vehicle using this turn, then same-hotel conversation context."""
    from app.services.fuzzy_matching_service import rank_entities

    context = booking_context or {}
    same_transport_context = (
        str(context.get("current_hotel_id")) == str(hotel_id)
        and context.get("current_topic") == "transportation"
    )
    airport_match = rank_entities(
        message,
        [
            (row["iata_code"], [row["name"], row.get("name_ar") or "", row["iata_code"]])
            for row in airports
        ],
    ) if airports else None
    ambiguous_airport = bool(
        airport_match and airport_match.status == "clarify" and len(airport_match.alternatives) > 1
    )
    airport_code = (
        airport_match.candidate
        if airport_match and (
            airport_match.status == "matched"
            or (airport_match.status == "clarify" and len(airport_match.alternatives) == 1)
        )
        else None
    )
    unmatched_airport = bool(
        airport_code is None
        and not ambiguous_airport
        and _names_unmatched_airport(message)
    )
    if airport_code is None and not ambiguous_airport and not unmatched_airport and same_transport_context:
        saved_code = context.get("current_airport_code")
        if saved_code and any(str(row.get("iata_code")) == str(saved_code) for row in airports):
            airport_code = str(saved_code)

    vehicle_type = detect_transport_vehicle_type(message)
    if vehicle_type is None and same_transport_context:
        saved_vehicle = context.get("current_vehicle_type")
        if saved_vehicle in _VEHICLE_ALIASES:
            vehicle_type = saved_vehicle

    selected_airports = [
        row for row in airports
        if not ambiguous_airport and not unmatched_airport
        and (airport_code is None or str(row.get("iata_code")) == str(airport_code))
    ]
    scoped: list[dict[str, Any]] = []
    for airport in selected_airports:
        current = dict(airport)
        options = airport.get("transfer_options") or []
        if vehicle_type:
            options = [option for option in options if option.get("vehicle_type") == vehicle_type]
        current["transfer_options"] = []
        for option in options:
            safe_option = dict(option)
            if str(safe_option.get("data_status") or "UNVERIFIED").upper() == "UNVERIFIED":
                safe_option["price_amount"] = None
                safe_option["round_trip_price"] = None
            current["transfer_options"].append(safe_option)
        scoped.append(current)
    return scoped, airport_code, vehicle_type


def _luggage_ar(text: str | None) -> str | None:
    if not text:
        return None
    import re
    match = re.match(r"(\d+)\s+large suitcases", text)
    if match:
        return f"{match.group(1)} شنط كبيرة"
    if "per guest" in text:
        return "شنطة واحدة لكل فرد"
    return text


def format_transport_reply(airports: list[dict[str, Any]], hotel_name: str, language: str) -> str:
    """Airport, distance, every transfer option with its real details, and how to book."""
    arabic = language == "Arabic"
    if not airports:
        return (
            "لا تتوفر لدي حاليًا بيانات مؤكدة عن المطار أو خدمة التوصيل لهذا الفندق."
            if arabic else
            "I do not currently have confirmed airport or transfer information for this hotel."
        )
    lines: list[str] = []
    first_option: dict[str, Any] | None = None
    for airport in airports:
        name = (airport["name_ar"] if arabic and airport.get("name_ar") else airport["name"])
        distance = airport["distance_km"]
        minutes = airport["drive_time_minutes"]
        if arabic:
            lines.append(
                (f"أقرب مطار لـ {hotel_name} هو {name}" if airport["is_primary"] else f"مطار بديل: {name}")
                + (f"، على بعد حوالي {_num(distance)} كم" if distance else "")
                + (f" (حوالي {minutes} دقيقة بالسيارة)." if minutes else ".")
            )
        else:
            lines.append(
                (f"The nearest airport to {hotel_name} is {name}" if airport["is_primary"] else f"Alternative airport: {name}")
                + (f", about {_num(distance)} km away" if distance else "")
                + (f" (around {minutes} minutes by car)." if minutes else ".")
            )
        options = airport["transfer_options"]
        if options:
            lines.append("التوصيل من المطار للفندق:" if arabic else "Transfers from this airport to the hotel:")
        else:
            lines.append('لا يوجد خيار نقل مسجل يطابق هذا الطلب.' if arabic else "No matching transfer option is recorded for this request.")
        for option in options:
            first_option = first_option or option
            vehicle = (option.get("vehicle_name_ar") if arabic and option.get("vehicle_name_ar") else None) or (_VEHICLE_AR if arabic else _VEHICLE_EN).get(option["vehicle_type"], option["vehicle_type"])
            seats = option["passenger_capacity"]
            price_text = _format_transfer_price(option, arabic)
            if arabic:
                lines.append(f"• {vehicle}" + (f" (حتى {seats} {'فرد' if seats == 1 or seats >= 11 else 'أفراد'})" if seats else "") + f": {price_text}")
                if option.get("description_ar"):
                    lines.append(f"   {option['description_ar']}")
                details = []
                if option.get("meeting_point_ar"): details.append(option["meeting_point_ar"].rstrip("."))
                if option.get("free_waiting_minutes"): details.append(f"انتظار مجاني {option['free_waiting_minutes']} دقيقة بعد الهبوط")
                if option.get("flight_tracking"): details.append("بنتابع ميعاد الرحلة")
                luggage = _luggage_ar(option.get("luggage_capacity"))
                if luggage: details.append(f"الشنط: {luggage}")
                if option.get("child_seat_on_request"): details.append("كرسي طفل عند الطلب")
                if option.get("night_surcharge_percent"):
                    details.append(f"زيادة {option['night_surcharge_percent']}% من {option['night_surcharge_hours'].replace('-', ' إلى ')}")
                if details:
                    lines.append("   " + "، ".join(details) + ".")
            else:
                lines.append(f"• {vehicle}" + (f" (up to {seats} guests)" if seats else "") + f": {price_text}")
                if option.get("description"):
                    lines.append(f"   {option['description']}")
                details = []
                if option.get("meeting_point"): details.append(option["meeting_point"].rstrip("."))
                if option.get("free_waiting_minutes"): details.append(f"{option['free_waiting_minutes']} minutes free waiting after landing")
                if option.get("flight_tracking"): details.append("flight tracking")
                if option.get("luggage_capacity"): details.append(f"luggage: {option['luggage_capacity']}")
                if option.get("child_seat_on_request"): details.append("child seat on request")
                if option.get("night_surcharge_percent"):
                    details.append(f"{option['night_surcharge_percent']}% night surcharge {option['night_surcharge_hours']}")
                if details:
                    lines.append("   " + "; ".join(details) + ".")
        if airport.get("taxi_fare_min") and airport.get("taxi_fare_max"):
            lines.append(
                f"للمقارنة: تاكسي المطار تقريبًا من {_money(airport['taxi_fare_min'])} إلى {_money(airport['taxi_fare_max'])} جنيه (تقدير)." if arabic
                else f"For comparison, an airport taxi is roughly {_money(airport['taxi_fare_min'])}-{_money(airport['taxi_fare_max'])} EGP (estimate)."
            )
    if first_option:
        if arabic:
            if first_option.get("booking_instructions_ar"): lines.append("الحجز: " + first_option["booking_instructions_ar"])
            if first_option.get("cancellation_policy_ar"): lines.append("الإلغاء: " + first_option["cancellation_policy_ar"])
            if first_option.get("payment_methods_ar"): lines.append("الدفع: " + first_option["payment_methods_ar"])
            if first_option.get("departure_lead_minutes"):
                lines.append(f"للمغادرة: اتحرك من الفندق قبل ميعاد الرحلة بحوالي {first_option['departure_lead_minutes'] // 60} ساعات.")
        else:
            if first_option.get("booking_instructions"): lines.append("Booking: " + first_option["booking_instructions"])
            if first_option.get("cancellation_policy"): lines.append("Cancellation: " + first_option["cancellation_policy"])
            if first_option.get("payment_methods"): lines.append("Payment: " + first_option["payment_methods"])
            if first_option.get("departure_lead_minutes"):
                lines.append(f"For departures, leave the hotel about {first_option['departure_lead_minutes'] // 60} hours before your flight.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Meal plans
# --------------------------------------------------------------------------- #

def get_hotel_meal_plans(db: Session, hotel_id: int) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(HotelMealPlan).where(HotelMealPlan.property_id == hotel_id, HotelMealPlan.is_active.is_(True))
        .where(HotelMealPlan.data_status == "VERIFIED")
    ).all()
    rows = sorted(rows, key=lambda row: _PLAN_ORDER.get(row.meal_plan_code, 99))
    return [{
        "code": row.meal_plan_code,
        "name": row.name,
        "name_ar": row.name_ar,
        "description": row.description,
        "meals_included": row.meals_included,
        "beverages_included": row.beverages_included,
        "meal_times": row.meal_times,
        "restaurants_access": row.restaurants_access,
        "children_policy": row.children_policy,
        "dietary_options": row.dietary_options,
        "not_included": row.not_included,
        "description_ar": row.description_ar,
        "beverages_included_ar": row.beverages_included_ar,
        "restaurants_access_ar": row.restaurants_access_ar,
        "children_policy_ar": row.children_policy_ar,
        "dietary_options_ar": row.dietary_options_ar,
        "not_included_ar": row.not_included_ar,
        "data_status": row.data_status,
    } for row in rows]


def format_meal_plans_reply(plans: list[dict[str, Any]], language: str) -> str:
    arabic = language == "Arabic"
    if not plans:
        return ""
    lines = ["خطط الوجبات المتاحة:" if arabic else "Meal plans offered:"]
    for plan in plans:
        ordered_meals = sorted(plan["meals_included"], key=lambda m: {"breakfast": 0, "lunch": 1, "snacks": 2, "dinner": 3}.get(m, 9))
        meals = "، ".join(_MEAL_AR.get(m, m) for m in ordered_meals) if arabic else ", ".join(_MEAL_EN.get(m, m) for m in ordered_meals)
        order = {"breakfast": 0, "lunch": 1, "snacks": 2, "dinner": 3}
        times = " | ".join(
            f"{(_MEAL_AR if arabic else _MEAL_EN).get(k, k)} {v}"
            for k, v in sorted((plan["meal_times"] or {}).items(), key=lambda kv: order.get(kv[0], 9))
        )
        title = plan["name_ar"] if arabic and plan.get("name_ar") else plan["name"]
        lines.append(f"• {title}: {times if times else meals}")
        drinks = plan.get("beverages_included_ar") if arabic else plan.get("beverages_included")
        if drinks:
            lines.append(("  المشروبات: " if arabic else "  Drinks: ") + drinks)
    first = plans[0]
    dietary = first.get("dietary_options_ar") if arabic else first.get("dietary_options")
    if dietary:
        lines.append(("الاحتياجات الغذائية: " if arabic else "Dietary options: ") + ("، " if arabic else ", ").join(dietary))
    children = first.get("children_policy_ar") if arabic else first.get("children_policy")
    if children:
        lines.append(("الأطفال: " if arabic else "Children: ") + children)
    # No "indicative" sentence here: the grounded-reply layer appends the standard notice once.
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Physical room inventory
# --------------------------------------------------------------------------- #

def get_room_inventory(db: Session, hotel_id: int) -> dict[str, Any]:
    """Return evidenced unit counts; SAMPLE room-number rows are never inventory facts."""
    in_service = func.sum(case((HotelRoom.status == "ACTIVE", 1), else_=0))
    rows = db.execute(
        select(RoomType.id, RoomType.name, func.count(HotelRoom.id), in_service)
        .outerjoin(HotelRoom, (HotelRoom.room_type_id == RoomType.id) & (HotelRoom.data_status == "VERIFIED"))
        .where(RoomType.property_id == hotel_id, RoomType.is_active.is_(True))
        .group_by(RoomType.id, RoomType.name)
        .order_by(func.count(HotelRoom.id).desc(), RoomType.name)
    ).all()
    by_type = []
    active_types = db.scalars(select(RoomType).where(
        RoomType.property_id == hotel_id, RoomType.is_active.is_(True),
    )).all()
    verified_count_types = 0
    for rid, name, verified_units, active in rows:
        room_type = db.get(RoomType, rid)
        reported = room_type.reported_unit_count
        use_reported = reported is not None and room_type.unit_count_data_status == "VERIFIED"
        if use_reported or verified_units:
            verified_count_types += 1
        count = int(reported if use_reported else verified_units)
        if count:
            by_type.append({
                "room_type_id": rid, "name": name, "rooms": count,
                "in_service": int(active or 0) if not use_reported else None,
                "data_status": "VERIFIED",
                "source": room_type.unit_count_source if use_reported else "verified room-unit records",
            })
    known_subtotal = sum(item["rooms"] for item in by_type)
    complete = bool(active_types) and verified_count_types == len(active_types)
    return {
        "total_rooms": known_subtotal if complete else 0,
        "known_subtotal": known_subtotal,
        "counts_complete": complete,
        "types_with_verified_counts": verified_count_types,
        "active_room_types": len(active_types),
        "rooms_in_service": sum(item["in_service"] or 0 for item in by_type),
        "room_types_with_rooms": len(by_type),
        "by_room_type": by_type,
        "data_status": "VERIFIED" if complete else "PARTIAL" if by_type else "UNKNOWN",
    }


def room_counts_by_type(db: Session, hotel_id: int) -> dict[int, int]:
    return {item["room_type_id"]: item["rooms"] for item in get_room_inventory(db, hotel_id)["by_room_type"]}


def format_room_total_sentence(inventory: dict[str, Any], hotel_name: str, type_count: int, language: str) -> str:
    total = inventory["total_rooms"]
    if not total:
        known = inventory.get("types_with_verified_counts", 0)
        if not known:
            return ""
        if language == "Arabic":
            return f"المتاح لدي أعداد موثقة لـ {known} من أصل {inventory.get('active_room_types', type_count)} نوع غرفة في {hotel_name}، لكن الإجمالي الكامل غير مؤكد."
        return f"Verified counts are available for {known} of {inventory.get('active_room_types', type_count)} room types at {hotel_name}; the complete total is unconfirmed."
    sample = inventory["data_status"] == "SAMPLE"
    if language == "Arabic":
        text = f"إجمالي الغرف الفعلية في {hotel_name} حوالي {total} غرفة موزعة على {_types_ar(type_count)}."
        return text + (" (الأعداد استرشادية.)" if sample else "")
    text = f"In total {hotel_name} has about {total} physical rooms across {type_count} room types."
    return text + (" (Room totals are indicative.)" if sample else "")


# --------------------------------------------------------------------------- #
# Natural-language fallbacks for general information (overview, location, contact,
# restaurants, offers, booking guidance). Arabic output never contains raw English
# sentences from the database; only proper names (hotel, restaurant, room names) stay Latin.
# --------------------------------------------------------------------------- #

_PROMO_AR = {
    "Advance Stay Saving": "عرض الحجز المبكر",
    "Extended Escape": "عرض الإقامة الطويلة",
    "Family Dining Credit": "رصيد الطعام للعائلات",
}


def _list_ar(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return "، ".join(items[:-1]) + " و" + items[-1]


def _list_en(items: list[str]) -> str:
    items = [i for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def format_hotel_overview(
    info: dict[str, Any],
    display_name: str,
    facility_names: list[str],
    restaurants: list[dict[str, Any]],
    inventory: dict[str, Any],
    airports: list[dict[str, Any]],
    language: str,
) -> str:
    arabic = language == "Arabic"
    description = (info.get("description_ar") if arabic else info.get("description")) or ""
    stars = info.get("star_rating")
    city = info.get("city_display") or info.get("city") or ""
    in_name = bool(city) and city.casefold() in display_name.casefold()
    parts: list[str] = []
    if arabic:
        where = "" if in_name else f" في {city}"
        parts.append(f"{display_name} فندق {stars} نجوم{where}." if stars else f"{display_name}{where}.")
    else:
        where = "" if in_name else f" in {city}"
        parts.append(f"{display_name} is a {stars}-star hotel{where}." if stars else f"{display_name}{where}.")
    if description:
        parts.append(description)
    highlights = info.get("highlights_ar") if arabic else info.get("highlights")
    if highlights:
        parts.append(("أهم المميزات: " if arabic else "Highlights: ") + (_list_ar(highlights[:4]) if arabic else _list_en(highlights[:4])) + ".")
    facts: list[str] = []
    if inventory.get("total_rooms"):
        facts.append(
            f"حوالي {inventory['total_rooms']} غرفة موزعة على {_types_ar(inventory['room_types_with_rooms'])}" if arabic
            else f"about {inventory['total_rooms']} rooms across {inventory['room_types_with_rooms']} room types"
        )
    if restaurants:
        facts.append(f"{len(restaurants)} مطاعم ولاونجات" if arabic else f"{len(restaurants)} restaurants and lounges")
    if facility_names:
        shown = facility_names[:6]
        facts.append(("مرافق منها " + _list_ar(shown)) if arabic else ("facilities including " + _list_en(shown)))
    if facts:
        parts.append(("بيضم " if arabic else "It offers ") + (_list_ar(facts) if arabic else _list_en(facts)) + ".")
    primary = next((a for a in airports if a.get("is_primary")), airports[0] if airports else None)
    if primary and primary.get("distance_km"):
        airport_name = primary.get("name_ar") if arabic and primary.get("name_ar") else primary["name"]
        parts.append(
            f"أقرب مطار هو {airport_name} على بعد حوالي {_num(primary['distance_km'])} كم." if arabic
            else f"The nearest airport is {airport_name}, about {_num(primary['distance_km'])} km away."
        )
    parts.append(
        "تحب أفصّلك الغرف ولا المطاعم ولا التوصيل من المطار؟" if arabic
        else "Would you like details on the rooms, the restaurants or airport transfers?"
    )
    return "\n".join(parts)


def is_hotel_location_request(message: str) -> bool:
    """Identify address/map requests so they stay on the deterministic SQL path."""
    text = fold(message or "").casefold()
    english = (
        r"\b(?:address|location|map|directions?|pin)\b|"
        r"\bwhere(?:'s|\s+is)\s+\S+|"
        r"\bhow\s+(?:do\s+i|can\s+i)\s+get\s+to\b|"
        r"\b(?:send|share|drop)\s+(?:me\s+)?(?:the\s+)?(?:location|map|pin|address)\b"
    )
    arabic = (
        r"(?:ال)?لوكيشن|(?:ال)?موقع|(?:ال)?عنوان|(?:ال)?خريطه|"
        r"مكان\s+(?:الفندق|الفرع|المنتجع)|(?:الفندق|الفرع|المنتجع)\s+مكانه|"
        r"(?:الفندق|الفرع|المنتجع)\s+فين|(?:فين|اين|وين)\s+\S+|"
        r"اتجاهات|ازاي\s+(?:اروح|اوصل)|كيف\s+(?:اذهب|اصل)"
    )
    return bool(re.search(english, text) or re.search(arabic, text))


def hotel_map_url(info: dict[str, Any]) -> str | None:
    """Use the stored map link, or build one only from a complete coordinate pair."""
    saved_url = info.get("google_maps_url")
    if isinstance(saved_url, str) and saved_url.strip():
        return saved_url.strip()

    latitude, longitude = info.get("latitude"), info.get("longitude")
    if latitude is None or longitude is None:
        return None
    try:
        lat = Decimal(str(latitude))
        lon = Decimal(str(longitude))
    except Exception:
        return None
    if not lat.is_finite() or not lon.is_finite() or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        return None
    return f"https://www.google.com/maps/search/?api=1&query={lat},{lon}"


def format_location_reply(info: dict[str, Any], display_name: str, airports: list[dict[str, Any]], language: str) -> str:
    arabic = language == "Arabic"
    city = info.get("city_display") or info.get("city") or ""
    in_name = bool(city) and city.casefold() in display_name.casefold()
    lines = [
        (f"{display_name}." if in_name or not city else f"{display_name} في {city}.") if arabic
        else (f"{display_name}." if in_name or not city else f"{display_name} is in {city}.")
    ]
    if info.get("address"):
        lines.append(("العنوان: " if arabic else "Address: ") + str(info["address"]))
    else:
        lines.append("لا يتوفر عنوان مسجل لهذا الفندق." if arabic else "No address is recorded for this hotel.")
    map_url = hotel_map_url(info)
    if map_url:
        lines.append(("الموقع على الخريطة: " if arabic else "Map: ") + map_url)
    else:
        lines.append("لا يتوفر رابط موقع مسجل لهذا الفندق." if arabic else "No map location is recorded for this hotel.")
    primary = next((a for a in airports if a.get("is_primary")), airports[0] if airports else None)
    if primary and primary.get("distance_km"):
        airport_name = primary.get("name_ar") if arabic and primary.get("name_ar") else primary["name"]
        minutes = primary.get("drive_time_minutes")
        lines.append(
            f"أقرب مطار: {airport_name} (حوالي {_num(primary['distance_km'])} كم" + (f"، {minutes} دقيقة بالسيارة" if minutes else "") + ")." if arabic
            else f"Nearest airport: {airport_name} (about {_num(primary['distance_km'])} km" + (f", {minutes} minutes by car" if minutes else "") + ")."
        )
    return "\n".join(lines)


def format_contact_reply(info: dict[str, Any], display_name: str, language: str) -> str:
    arabic = language == "Arabic"
    lines = []
    if info.get("phone"):
        lines.append((f"رقم تليفون {display_name}: " if arabic else f"{display_name} phone: ") + str(info["phone"]))
    if info.get("email"):
        lines.append(("البريد الإلكتروني: " if arabic else "Email: ") + str(info["email"]))
    if not lines:
        return (
            "بيانات الاتصال الرسمية لسه مش مؤكدة عندي. الأفضل تستخدم وسيلة تواصل منشورة من الفندق."
            if arabic else "Official contact details are not confirmed yet; please use a channel published by the hotel."
        )
    return "\n".join(lines)


def format_restaurants_reply(restaurants: list[dict[str, Any]], display_name: str, language: str) -> str:
    arabic = language == "Arabic"
    if not restaurants:
        return (
            "مفيش مطاعم مسجلة للفندق ده حاليًا." if arabic else "No restaurants are registered for this hotel at the moment."
        )
    lines = [
        f"في {display_name} {len(restaurants)} مطاعم ولاونجات:" if arabic
        else f"{display_name} has {len(restaurants)} restaurants and lounges:"
    ]
    for item in restaurants[:10]:
        venue = (item.get("venue_type_ar") if arabic else item.get("venue_type")) or ""
        cuisine = (item.get("cuisine_ar") if arabic else item.get("cuisine")) or ""
        detail = " — ".join(x for x in (venue, cuisine) if x)
        lines.append(f"• {item['name']}" + (f": {detail}" if detail else ""))
    needs_booking = [r["name"] for r in restaurants if r.get("reservation_required")]
    if needs_booking:
        lines.append(
            ("بعض المطاعم محتاجة حجز مسبق: " if arabic else "Some venues require reservation: ") + (_list_ar(needs_booking[:4]) if arabic else _list_en(needs_booking[:4])) + "."
        )
    return "\n".join(lines)


def format_promotions_reply(promotions: list[dict[str, Any]], language: str) -> str:
    arabic = language == "Arabic"
    if not promotions:
        return (
            "مقدرتش أتأكد من وجود عرض ساري للفندق ده دلوقتي." if arabic
            else "I couldn't confirm an active offer for this hotel right now."
        )
    lines = ["العروض الحالية المتاحة:" if arabic else "Current offers:"]
    for item in promotions:
        kind = str(item.get("discount_type", "")).upper()
        value = item.get("discount_value")
        amount = f"{float(value):g}" if value is not None else ""
        if arabic:
            text = f"خصم {amount}%" if kind == "PERCENTAGE" else f"رصيد {amount} جنيه" if kind == "FIXED_AMOUNT" else amount
            lines.append(f"• {_PROMO_AR.get(item['name'], item['name'])}: {text}")
        else:
            text = f"{amount}% off" if kind == "PERCENTAGE" else f"{amount} EGP credit" if kind == "FIXED_AMOUNT" else amount
            lines.append(f"• {item['name']}: {text}")
    lines.append(
        "الشروط وفترات السريان بتختلف من عرض لعرض، فأكدها مع الفندق عند الحجز." if arabic
        else "Conditions and validity periods differ per offer; please confirm them when booking."
    )
    return "\n".join(lines)


def format_booking_guidance(display_name: str | None, language: str) -> str:
    arabic = language == "Arabic"
    at = f" في {display_name}" if (arabic and display_name) else f" at {display_name}" if display_name else ""
    if arabic:
        return (
            f"تمام، أقدر أساعدك تختار الغرفة المناسبة وتعرف الأسعار{at}، لكن تأكيد الحجز نفسه بيتم من خلال الفندق. "
            "ابعتلي تاريخ الوصول والمغادرة، وعدد الأفراد (كبار وأطفال)، ونوع الغرفة اللي بتفضلها، وأنا أجهّزلك الخيارات."
        )
    return (
        f"Happy to help you choose a room and check prices{at}, although the booking itself is confirmed through the hotel. "
        "Send me your check-in and check-out dates, the number of adults and children and your preferred room type, and I'll prepare the options."
    )


# --------------------------------------------------------------------------- #
# Policies
# --------------------------------------------------------------------------- #

_POLICY_TOPICS = (
    ("CHECK_IN", r"check\s*-?\s*in|check\s*-?\s*out|arriv|depart|تسجيل|وصول|مغادر|دخول|خروج|تشيك|امتي|امتى|ميعاد|مواعيد"),
    ("CANCELLATION", r"cancel|refund|الغاء|إلغاء|استرداد|استرجاع"),
    ("MODIFICATION", r"modif|change\s+(?:my|the)\s+(?:booking|reservation)|تعديل|تغيير\s+الحجز"),
    ("PETS", r"\bpets?\b|\bdogs?\b|\bcats?\b|حيوان|كلب|كلاب|قطط|قطه|اليف"),
    ("SMOKING", r"smok|تدخين|سجاير|سجائر|مدخن"),
    ("EXTRA_BED", r"extra\s+bed|cot|crib|سرير\s+(?:اضافي|إضافي|اطفال|أطفال|طفل)|سرير\s+زيادة"),
    ("CHILDREN", r"child|kid|اطفال|أطفال|طفل|عيال"),
    ("DEPOSIT", r"deposit|payment|credit\s+card|عربون|دفع|ضمان|بطاقه|بطاقة|فيزا"),
    ("IDENTIFICATION", r"\bid\b|passport|identif|هويه|هوية|بطاقه\s+شخصيه|جواز|بطاقة\s+شخصية"),
    ("DRESS_CODE", r"dress|ملابس|لبس|زي"),
    ("ACCESSIBILITY", r"accessib|wheelchair|disab|كرسي\s+متحرك|اعاقه|إعاقة|ذوي\s+الاحتياجات"),
    ("POOL", r"pool\s+safety|lifeguard|سلامه|سلامة|منقذ"),
    ("AIRPORT_TRANSFER", r"airport|transfer|مطار|توصيل"),
    ("DIETARY", r"dietary|allerg|vegan|vegetarian|halal|gluten|حساسيه|حساسية|نباتي|حلال|جلوتين"),
    ("CHILD_MEALS", r"child(?:ren'?s)?\s+meal|baby\s+food|وجبات\s+(?:الاطفال|الأطفال)"),
)


def select_policies(policies: list[dict[str, Any]], message_text: str) -> list[dict[str, Any]]:
    import re
    text = message_text.casefold()
    wanted = [code for code, pattern in _POLICY_TOPICS if re.search(pattern, text)]
    chosen = [p for code in wanted for p in policies if p["policy_type"] == code]
    seen: set[str] = set()
    unique = []
    for policy in chosen:
        if policy["policy_type"] not in seen:
            seen.add(policy["policy_type"])
            unique.append(policy)
    return unique


def format_policy_reply(policies: list[dict[str, Any]], message_text: str, language: str) -> str:
    arabic = language == "Arabic"
    if not policies:
        return (
            "مفيش سياسة مسجلة للفندق ده تجاوب على السؤال ده حاليًا. ممكن تأكد مع الفندق مباشرة."
            if arabic else "No registered policy answers this question yet; please confirm with the hotel directly."
        )
    chosen = select_policies(policies, message_text)
    if not chosen:
        titles = [(p.get("title_ar") if arabic else p.get("title")) or p["title"] for p in policies]
        unique_titles = list(dict.fromkeys(titles))[:8]
        return (
            "أقدر أوضحلك سياسات الفندق في: " + _list_ar(unique_titles) + ". تحب تعرف عن أنهي واحدة؟" if arabic
            else "I can explain the hotel's policies on: " + _list_en(unique_titles) + ". Which one would you like to know about?"
        )
    lines = []
    for policy in chosen[:3]:
        title = (policy.get("title_ar") if arabic else policy.get("title")) or policy["title"]
        body = (policy.get("description_ar") if arabic else policy.get("description")) or policy["description"]
        lines.append(body if len(chosen[:3]) == 1 else f"{title}: {body}")
    return "\n".join(lines)


def format_transport_overview(rows: list[tuple[str, list[dict[str, Any]]]], language: str) -> str:
    """No branch chosen yet: nearest airport and cheapest transfer for every branch."""
    arabic = language == "Arabic"
    lines = [
        "كل الفروع بتوفر توصيل من المطار بحجز مسبق. ده أقرب مطار لكل فرع:" if arabic
        else "Every branch offers pre-booked airport transfers. Nearest airport for each branch:"
    ]
    for name, airports in rows:
        primary = next((a for a in airports if a.get("is_primary")), airports[0] if airports else None)
        if not primary:
            continue
        airport = primary.get("name_ar") if arabic and primary.get("name_ar") else primary["name"]
        prices = [o["price_amount"] for o in primary["transfer_options"] if o.get("price_amount") is not None]
        distance = _num(primary["distance_km"]) if primary.get("distance_km") else None
        if arabic:
            detail = f"{airport}" + (f" (حوالي {distance} كم" + (f"، {primary['drive_time_minutes']} دقيقة" if primary.get("drive_time_minutes") else "") + ")" if distance else "")
            if prices:
                detail += f" — التوصيل يبدأ من {_money(min(prices))} جنيه"
        else:
            detail = f"{airport}" + (f" (about {distance} km" + (f", {primary['drive_time_minutes']} min" if primary.get("drive_time_minutes") else "") + ")" if distance else "")
            if prices:
                detail += f" — transfers from {_money(min(prices))} EGP"
        lines.append(f"• {name}: {detail}")
    lines.append(
        "قولي أي فرع يهمك وأفصّلك الأنواع والأسعار." if arabic
        else "Tell me which branch you're interested in and I'll give the vehicle types and prices."
    )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Detailed meal services: breakfast / lunch / dinner / snacks / kids / diets / themed nights
# --------------------------------------------------------------------------- #

_PLAN_NAME_AR = {"BREAKFAST": "الإقامة مع الإفطار", "HALF_BOARD": "نصف الإقامة", "FULL_BOARD": "الإقامة الكاملة", "ALL_INCLUSIVE": "الشامل كل شيء"}
_PLAN_NAME_EN = {"BREAKFAST": "Bed & Breakfast", "HALF_BOARD": "Half Board", "FULL_BOARD": "Full Board", "ALL_INCLUSIVE": "All Inclusive"}
_MEAL_TITLE_AR = {
    "BREAKFAST": "الإفطار", "LUNCH": "الغداء", "AFTERNOON_SNACKS": "سناكس بعد الظهر", "DINNER": "العشاء", "LATE_NIGHT": "آخر الليل",
    "KIDS": "وجبات الأطفال", "ROOM_SERVICE": "خدمة الغرف", "SPECIAL_DIET": "الاحتياجات الغذائية الخاصة", "THEMED_NIGHTS": "ليالي العشاء الموضوعية",
}
_MEAL_TITLE_EN = {
    "BREAKFAST": "Breakfast", "LUNCH": "Lunch", "AFTERNOON_SNACKS": "Afternoon snacks", "DINNER": "Dinner", "LATE_NIGHT": "Late night",
    "KIDS": "Children's meals", "ROOM_SERVICE": "Room service", "SPECIAL_DIET": "Special dietary needs", "THEMED_NIGHTS": "Themed dinner nights",
}
_MEAL_ORDER = ["BREAKFAST", "LUNCH", "AFTERNOON_SNACKS", "DINNER", "THEMED_NIGHTS", "LATE_NIGHT", "KIDS", "ROOM_SERVICE", "SPECIAL_DIET"]

_MEAL_FOCUS = (
    ("THEMED_NIGHTS", r"ليالي|ليله\s+موضوع|themed|theme\s+night|مطبخ\s+كل\s+يوم|كل\s+يوم\s+(?:ايه|اي)\s+(?:اكل|مطبخ)"),
    ("SPECIAL_DIET", r"نباتي|vegan|vegetarian|حلال|halal|جلوتين|gluten|حساسيه|allerg|دايت|diet|ريجيم"),
    ("KIDS", r"اطفال|اولاد|عيال|كيدز|kids?|child|baby|رضيع|رضع"),
    ("ROOM_SERVICE", r"خدمه\s+الغرف|room\s+service|اكل\s+في\s+الغرفه|اطلب\s+اكل"),
    ("LATE_NIGHT", r"آخر\s+الليل|اخر\s+الليل|late\s+night|بعد\s+العشاء|متاخر|midnight"),
    ("AFTERNOON_SNACKS", r"سناكس|snack|تي\s+تايم|afternoon\s+tea|شاي\s+بعد"),
    ("BREAKFAST", r"فطار|افطار|فطور|breakfast"),
    ("LUNCH", r"غداء|غدا|lunch"),
    ("DINNER", r"عشاء|عشا(?!ن)|dinner|supper"),
)


def detect_meal_focus(message: str) -> str | None:
    from app.services.conversation_understanding import fold
    import re
    text = fold(message)
    for meal, pattern in _MEAL_FOCUS:
        if re.search(pattern, text) or re.search(pattern, message or "", re.IGNORECASE):
            return meal
    return None


def get_meal_offerings(db: Session, hotel_id: int) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(HotelMealOffering).options(selectinload(HotelMealOffering.restaurant))
        .where(HotelMealOffering.property_id == hotel_id, HotelMealOffering.is_active.is_(True))
    ).all()
    rows = sorted(rows, key=lambda r: (_MEAL_ORDER.index(r.meal_type) if r.meal_type in _MEAL_ORDER else 99, r.id))
    return [{
        "meal_type": r.meal_type, "service_style": r.service_style, "name": r.name, "name_ar": r.name_ar,
        "description": r.description, "description_ar": r.description_ar,
        "serving_hours": r.serving_hours, "serving_days": r.serving_days,
        "menu_highlights": r.menu_highlights, "menu_highlights_ar": r.menu_highlights_ar,
        "dietary_tags": r.dietary_tags, "included_in_plans": r.included_in_plans,
        "additional_charge": r.additional_charge, "reservation_required": r.reservation_required,
        "restaurant": r.restaurant.name if r.restaurant else None,
        "age_note": r.age_note, "age_note_ar": r.age_note_ar, "data_status": r.data_status,
    } for r in rows]


def _offering_lines(item: dict[str, Any], arabic: bool, with_items: bool = True) -> list[str]:
    title = (item.get("name_ar") if arabic else None) or item["name"]
    hours = item.get("serving_hours")
    days = item.get("serving_days")
    when = ""
    if hours:
        when = hours if hours != "during meal times" else ("خلال مواعيد الوجبات" if arabic else "during meal times")
        if days == "daily":
            when += " (يوميًا)" if arabic else " (daily)"
    where = f" — {item['restaurant']}" if item.get("restaurant") else ""
    head = f"• {title}" + (f": {when}" if when else "") + where
    lines = [head]
    description = (item.get("description_ar") if arabic else item.get("description"))
    if description:
        lines.append(f"   {description}")
    highlights = (item.get("menu_highlights_ar") if arabic else item.get("menu_highlights")) or []
    if with_items and highlights:
        lines.append(("   بيقدّم: " if arabic else "   Serves: ") + ("، " if arabic else ", ").join(highlights))
    plans = item.get("included_in_plans") or []
    if arabic:
        if plans:
            lines.append("   مشمول في: " + "، ".join(_PLAN_NAME_AR.get(p, p) for p in plans))
        elif item.get("additional_charge"):
            lines.append("   برسوم إضافية")
        if item.get("additional_charge") and plans:
            lines.append("   قد تُطبق رسوم إضافية في بعض الخطط")
        if item.get("reservation_required"): lines.append("   يلزم الحجز المسبق")
        if item.get("age_note_ar"): lines.append(f"   {item['age_note_ar']}")
    else:
        if plans:
            lines.append("   Included in: " + ", ".join(_PLAN_NAME_EN.get(p, p) for p in plans))
        elif item.get("additional_charge"):
            lines.append("   Extra charge applies")
        if item.get("additional_charge") and plans:
            lines.append("   An extra charge may apply in some plans")
        if item.get("reservation_required"): lines.append("   Reservation required")
        if item.get("age_note"): lines.append(f"   {item['age_note']}")
    return lines


def format_meal_offerings_reply(offerings: list[dict[str, Any]], plans: list[dict[str, Any]], focus: str | None, language: str) -> str:
    arabic = language == "Arabic"
    if not offerings:
        return ""
    if focus:
        chosen = [o for o in offerings if o["meal_type"] == focus]
        if focus == "BREAKFAST":
            chosen = [o for o in offerings if o["meal_type"] == "BREAKFAST"]
        if not chosen:
            return ""
        title = (_MEAL_TITLE_AR if arabic else _MEAL_TITLE_EN)[focus]
        lines = [f"{title} في الفندق:" if arabic else f"{title} at the hotel:"]
        for item in chosen:
            lines += _offering_lines(item, arabic)
        lines.append(
            "تحب أقولك الفرق بين خطط الوجبات (إفطار، نصف إقامة، كاملة، شامل)؟" if arabic
            else "Want the difference between the meal plans (breakfast, half board, full board, all inclusive)?"
        )
        return "\n".join(lines)
    # overview: one line per meal type, then the plans
    lines = ["نظام الوجبات في الفندق:" if arabic else "Dining at the hotel:"]
    by_type: dict[str, list[dict[str, Any]]] = {}
    for item in offerings:
        by_type.setdefault(item["meal_type"], []).append(item)
    for meal in _MEAL_ORDER:
        group = by_type.get(meal)
        if not group:
            continue
        title = (_MEAL_TITLE_AR if arabic else _MEAL_TITLE_EN)[meal]
        if meal == "THEMED_NIGHTS":
            nights = (group[0].get("menu_highlights_ar") if arabic else group[0].get("menu_highlights")) or []
            lines.append(f"• {title}: " + ("، " if arabic else ", ").join(nights))
            continue
        parts = []
        for g in group:
            name = (g.get("name_ar") if arabic else None) or g["name"]
            hours = g.get("serving_hours")
            parts.append(f"{name} ({hours})" if hours and hours != "during meal times" else name)
        lines.append(f"• {title}: " + ("، " if arabic else ", ").join(parts))
    if plans:
        lines.append("")
        lines.append(format_meal_plans_reply(plans, language))
    lines.append(
        "اسألني عن وجبة معينة (الإفطار، الغداء، العشاء، الأطفال، النباتي...) وأقولك الأصناف والمواعيد." if arabic
        else "Ask about a specific meal (breakfast, lunch, dinner, kids, vegetarian...) for the menu highlights and hours."
    )
    return "\n".join(lines)

from app.database.models import MealPlanType


def get_standard_meal_plan_types(db: Session) -> list[dict[str, Any]]:
    """Return standard meal plan types, independent of hotel availability."""
    statement = select(MealPlanType).order_by(MealPlanType.id)
    plans = db.scalars(statement).all()

    return [
        {
            "id": plan.id,
            "code": plan.code,
            "name": plan.name,
            "name_ar": plan.name_ar,
            "description": plan.description,
            "description_ar": plan.description_ar,
            "included_meals": plan.included_meals or [],
            "included_drinks": plan.included_drinks or [],
            "notes": plan.notes,
        }
        for plan in plans
    ]


def format_standard_meal_plan_types(plans: list[dict[str, Any]], language: str) -> str:
    """Explain standard meal-plan labels without claiming a particular hotel offers them."""
    if not plans:
        return "لا تتوفر لدي قائمة موثقة بأنواع خطط الوجبات." if language == "Arabic" else "No verified meal-plan catalog is available."
    arabic = language == "Arabic"
    lines = ["أنواع خطط الوجبات الشائعة (وتختلف الإتاحة والتفاصيل حسب الفندق):" if arabic else "Standard meal plan types; availability varies by hotel and inclusions may differ:"]
    for plan in plans:
        name = (plan.get("name_ar") if arabic else None) or plan["name"]
        description = (plan.get("description_ar") if arabic else None) or plan.get("description")
        lines.append(f"• {name} ({plan['code']})" + (f": {description}" if description else ""))
    if not arabic:
        lines.append("Please check the selected hotel's listing for availability and exact inclusions.")
    else:
        lines.append("للتأكد من الإتاحة والمحتويات، راجع بيانات الفندق المحدد.")
    return "\n".join(lines)
