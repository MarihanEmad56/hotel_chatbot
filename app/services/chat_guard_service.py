
import json
import logging
import re

import os
from time import perf_counter

from app.services.conversation_understanding import (
    fold,
    is_room_feature_question,
    is_room_spec_request,
    looks_like_arabizi,
    mentions_room,
)
from app.services.llm_service import generate_response

logger = logging.getLogger(__name__)


VALID_INTENTS = {
    "HOTEL_BRANCH_LIST",
    "HOTEL_MEAL_INQUIRY",
    "HOTEL_GENERAL_INQUIRY",
    "HOTEL_REVIEW_INQUIRY",
    "HOTEL_FACILITY_INQUIRY",
    "HOTEL_ROOM_INQUIRY",
    "HOTEL_PRICE_INQUIRY",
    "HOTEL_PROMOTION_INQUIRY",
    "HOTEL_AVAILABILITY_INQUIRY",
    "HOTEL_POLICY_INQUIRY",
    "HOTEL_LOCATION_INQUIRY",
    "HOTEL_CONTACT_INQUIRY",
    "HOTEL_TRANSPORTATION_INQUIRY",
    "HOTEL_SERVICE_INQUIRY",
    "OTHER_HOTEL_INQUIRY",
    "WRITE_POEM",
    "WRITE_STORY",
    "WRITE_CODE",
    "WRITE_AD",
    "GENERAL_QUESTION",
    "UNCLEAR_INTENT",
}

VALID_CATEGORIES = {
    "HOTEL",
    "OUT_OF_SCOPE",
    "UNCLEAR",
}

VALID_HOTEL_REFERENCES = {
    "CURRENT",
    "OTHER_UNSPECIFIED",
    "NONE",
}


CLASSIFICATION_SYSTEM_MESSAGE = """
You are an intent classifier for a hotel information and customer-support
chatbot that serves hotels in Egypt.

Your task is to classify the customer's LATEST message using the full
conversation context.

Return ONLY one valid JSON object with exactly these keys:
{
  "intent": "...",
  "category": "...",
  "language": "...",
  "hotel_reference": "..."
}

Allowed intent values:
- HOTEL_BRANCH_LIST
- HOTEL_MEAL_INQUIRY
- HOTEL_GENERAL_INQUIRY
- HOTEL_REVIEW_INQUIRY
- HOTEL_FACILITY_INQUIRY
- HOTEL_ROOM_INQUIRY
- HOTEL_PRICE_INQUIRY
- HOTEL_PROMOTION_INQUIRY
- HOTEL_AVAILABILITY_INQUIRY
- HOTEL_POLICY_INQUIRY
- HOTEL_LOCATION_INQUIRY
- HOTEL_CONTACT_INQUIRY
- HOTEL_TRANSPORTATION_INQUIRY
- HOTEL_SERVICE_INQUIRY
- OTHER_HOTEL_INQUIRY
- WRITE_POEM
- WRITE_STORY
- WRITE_CODE
- WRITE_AD
- GENERAL_QUESTION
- UNCLEAR_INTENT

Allowed category values:
- HOTEL
- OUT_OF_SCOPE
- UNCLEAR

Allowed hotel_reference values:
- CURRENT
- OTHER_UNSPECIFIED
- NONE

Definitions:

CURRENT:
The latest message refers to a specific hotel that has been named
in the latest message or is clearly identified by the conversation.

OTHER_UNSPECIFIED:
The customer explicitly wants another or a different hotel,
but has not identified which hotel.

NONE:
The latest message does not refer to a hotel.

CLASSIFICATION RULES:

1. Always classify the customer's latest message, not an earlier message.

2. Use previous conversation messages to understand short follow-ups
   such as:
   "What about its price?"
   "Does it have a beach?"
   "طيب وأسعاره كام؟"

3. If the customer says:
   "the other hotel",
   "another hotel",
   "الفندق التاني",
   "فندق آخر",
   or an equivalent expression WITHOUT identifying the hotel,
   use OTHER_UNSPECIFIED.

4. If a previous message indicates that the customer wants another
   hotel but has not identified it, do not assume that a hotel
   mentioned before that request is still the intended hotel.

5. IMPORTANT: An explicitly identified hotel in the LATEST customer
   message ALWAYS overrides an unresolved hotel reference from
   previous messages.

   Examples:
   Previous conversation:
   Customer: I want information about another hotel.
   Assistant: Which hotel do you mean?

   Latest customer message:
   "I mean Rixos Sharm El Sheikh."

   Correct hotel_reference: CURRENT.

   Another example:
   Previous conversation:
   Customer: عايز أعرف الفندق التاني.
   Assistant: تقصد أنهي فندق؟

   Latest customer message:
   "أقصد Rixos Sharm El Sheikh."

   Correct hotel_reference: CURRENT.

6. A hotel can be identified by:
   - Its full property name.
   - Its recognizable hotel brand and property name.
   - A clear hotel name written in Arabic.
   - A clear hotel name written in English.

7. Never classify a message containing an explicitly named hotel
   as OTHER_UNSPECIFIED merely because the previous conversation
   requested another hotel.

8. If the latest message contains a specific hotel name and asks
   a hotel-related question, use CURRENT.

9. If the customer refers to a previously established hotel using
   words such as "it", "its", "عنده", "بتاعه", or "أسعاره",
   use CURRENT unless the conversation contains an unresolved
   request for another hotel.

10. Hotel questions belong to category HOTEL.

11. Requests to write poems, stories, code, advertisements, or answer
    unrelated general questions belong to OUT_OF_SCOPE. Judge the topic
    semantically: an unrelated question stays OUT_OF_SCOPE even if it
    casually mentions a hotel, while questions about lodging, a hotel,
    or its services stay HOTEL. Use prior dialogue to recognize hotel
    follow-ups instead of judging short messages on their own.

12. If the message is too vague to classify, use UNCLEAR_INTENT
    and category UNCLEAR.

13. Do not treat a hotel-related question as out of scope merely
    because it is phrased casually or indirectly.

14. Detect the actual language of the latest customer message.
    Return the language name, for example Arabic, English, French,
    German, or Other.

15. Do not answer the customer. Only classify the message.

EGYPTIAN ARABIC AND ARABIZI (guests write like this, understand it naturally):
- أوضة / اوضه / أوضتين = room(s). عايز / عاوز / محتاج / نفسي = I want. فين = where.
  بكام / بكم / كام = how much. ايه / إيه = what. ليه = why. دلوقتي = now. كده = like this.
  احسن / أحسن / أفضل / الأنسب = best. التاني / التانية = the second / the other.
  سرير / سريرين / أسرّة = bed(s). غرفة نوم / غرفتين نوم = bedroom(s). أفراد / أشخاص / نفر = people.
- Arabic typed in Latin letters (e.g. "3ayez ghorfa le 4 afrad", "feen a7san fro3") is Arabic: set language to Arabic.
- Typos, missing spaces and dialect never make a hotel question UNCLEAR. Use the conversation to resolve it.

ROUTING RULES:
- Airport, distance from the airport, pick-up, transfer, shuttle or taxi questions are
  HOTEL_TRANSPORTATION_INQUIRY. Meal plans, what breakfast/half board/all inclusive includes,
  meal times and dietary needs are HOTEL_MEAL_INQUIRY. A children's pool is a facility question
  (HOTEL_FACILITY_INQUIRY). "How many rooms does the hotel have" is HOTEL_ROOM_INQUIRY.
- A concrete room specification (number of beds, bedrooms, guests/capacity, view, private pool)
  is HOTEL_ROOM_INQUIRY, even when no hotel is named and even when phrased in dialect.
- "Which branch/hotel is best / better / recommended / suits a family / cheapest" is
  HOTEL_GENERAL_INQUIRY with hotel_reference NONE (the backend compares the branches).
- "Why?" / "and the other one?" / "and its price?" after a hotel answer continue that topic: use CURRENT.
- A pure greeting, thanks or goodbye is not a hotel request. (The backend answers these before you.)

INTENT GUIDANCE:

- Questions about which hotel branches/properties the business has, or where
  its properties are located across a country/area: HOTEL_BRANCH_LIST. Use the
  full conversation to resolve whose branches are meant when the latest
  message says "your branches" or an equivalent expression. Do not confuse
  this with asking for the current hotel's street address.
- General hotel information: HOTEL_GENERAL_INQUIRY
- Customer reviews or ratings: HOTEL_REVIEW_INQUIRY
- Facilities such as pools, restaurants, beach, gym, or spa:
  HOTEL_FACILITY_INQUIRY
- Room types, room features, or room descriptions:
  HOTEL_ROOM_INQUIRY
- Meal plans, included meals, or food options associated with a hotel stay:
  HOTEL_MEAL_INQUIRY
- The object of the question matters: “Does the hotel have a pool?” is
  HOTEL_FACILITY_INQUIRY; “Which room has a private pool?” is
  HOTEL_ROOM_INQUIRY. The Arabic equivalent “إيه الغرف اللي فيها Private Pool؟”
  is HOTEL_ROOM_INQUIRY even though it mentions a pool.
- Room prices or total stay cost: HOTEL_PRICE_INQUIRY
- Current promotions, offers, or discounts: HOTEL_PROMOTION_INQUIRY
- Whether rooms are available for particular dates:
  HOTEL_AVAILABILITY_INQUIRY
- Check-in, check-out, cancellation, children, or other hotel rules:
  HOTEL_POLICY_INQUIRY
- Address, map, or location: HOTEL_LOCATION_INQUIRY
- Phone number, email, or contact details: HOTEL_CONTACT_INQUIRY
- How to reach the hotel or transportation:
  HOTEL_TRANSPORTATION_INQUIRY
- Hotel services: HOTEL_SERVICE_INQUIRY
- Hotel-related requests not covered above:
  OTHER_HOTEL_INQUIRY

Return valid JSON only.
Do not include Markdown fences or explanations.
"""


def build_classification_prompt(
    message: str,
    conversation_context: list[dict] | None = None,
) -> str:
    context = conversation_context or []

    context_lines = []

    for item in context[-10:]:
        sender = item.get("sender_type", "UNKNOWN")
        content = item.get("content", "")

        if not content:
            continue

        if sender == "CUSTOMER":
            role = "Customer"
        elif sender == "ASSISTANT":
            role = "Assistant"
        else:
            role = "Unknown"

        # Long assistant answers (room lists) only slow the classifier down; the
        # opening is enough to resolve "it", "the second one" and "why?".
        limit = 320 if sender == "ASSISTANT" else 500
        context_lines.append(f"{role}: {str(content)[:limit]}")

    if context_lines:
        context_text = "\n".join(context_lines)
    else:
        context_text = "No previous conversation."

    return (
        "Previous conversation:\n"
        f"{context_text}\n\n"
        "Latest customer message:\n"
        f"{message}\n\n"
        "Important: If the latest message explicitly identifies "
        "a hotel, that identification overrides any unresolved "
        "reference to another hotel in previous messages.\n\n"
        "Classify the latest customer message using the rules provided."
    )


def _normalize_classification(data: dict) -> dict:
    intent = str(
        data.get("intent", "UNCLEAR_INTENT")
    ).strip().upper()

    category = str(
        data.get("category", "UNCLEAR")
    ).strip().upper()

    language = str(
        data.get("language", "Unknown")
    ).strip()

    hotel_reference = str(
        data.get("hotel_reference", "NONE")
    ).strip().upper()

    if intent not in VALID_INTENTS:
        intent = "UNCLEAR_INTENT"

    if category not in VALID_CATEGORIES:
        category = "UNCLEAR"

    if hotel_reference not in VALID_HOTEL_REFERENCES:
        hotel_reference = "NONE"

    if language.casefold() == "arabic":
        language = "Arabic"
    elif language.casefold() == "english":
        language = "English"
    elif not language:
        language = "Unknown"
    else:
        language = "Other"

    if intent in {
        "WRITE_POEM",
        "WRITE_STORY",
        "WRITE_CODE",
        "WRITE_AD",
        "GENERAL_QUESTION",
    }:
        category = "OUT_OF_SCOPE"

    if intent == "UNCLEAR_INTENT":
        category = "UNCLEAR"

    hotel_intents = {
        "HOTEL_BRANCH_LIST",
        "HOTEL_MEAL_INQUIRY",
        "HOTEL_GENERAL_INQUIRY",
        "HOTEL_REVIEW_INQUIRY",
        "HOTEL_FACILITY_INQUIRY",
        "HOTEL_ROOM_INQUIRY",
        "HOTEL_PRICE_INQUIRY",
        "HOTEL_PROMOTION_INQUIRY",
        "HOTEL_AVAILABILITY_INQUIRY",
        "HOTEL_POLICY_INQUIRY",
        "HOTEL_LOCATION_INQUIRY",
        "HOTEL_CONTACT_INQUIRY",
        "HOTEL_TRANSPORTATION_INQUIRY",
        "HOTEL_SERVICE_INQUIRY",
        "OTHER_HOTEL_INQUIRY",
    }

    if category == "OUT_OF_SCOPE" and intent in hotel_intents:
        intent = "UNCLEAR_INTENT"
        category = "UNCLEAR"

    if category == "HOTEL" and intent not in hotel_intents:
        intent = "UNCLEAR_INTENT"
        category = "UNCLEAR"

    return {
        "intent": intent,
        "category": category,
        "language": language,
        "hotel_reference": hotel_reference,
    }


def _safe_local_classification(
    message: str,
    conversation_context: list[dict] | None = None,
) -> dict:
    """Rule-based fallback used when the intent LLM is unavailable, slow or invalid.

    It understands Egyptian vocabulary (أوضة, فين, بكام, احسن...) and Arabizi. Unlike the
    previous version it never turns an unknown message into "a hotel question about the
    current hotel": with no recognisable hotel concept and no hotel topic in the chat it
    returns UNCLEAR so the bot asks a natural clarifying question.
    """
    text = fold(message)
    context = conversation_context or []
    arabic = bool(re.search(r"[\u0600-\u06ff]", message or "")) or looks_like_arabizi(message)
    language = "Arabic" if arabic else "English"

    def has(pattern: str) -> bool:
        return bool(re.search(pattern, text, flags=re.IGNORECASE))

    room_words = (
        r"غرف|غرفه|اوضه|اوض|اوضتين|جناح|اجنحه|فيلا|فيلات|بنجلو|سرير|سريرين|سراير|اسره|انواع|نوع|سعه|"
        r"(?<![\w])(?:room|rooms|suite|suites|villa|bungalow|accommodation|bed|beds|bedroom|bedrooms|type|types|capacity|ghorfa|oda|ogha)(?![\w])"
    )
    hotel_words = r"فندق|فنادق|ريكسوس|منتجع|(?<![\w])(?:hotel|hotels|rixos|resort|fondo2)(?![\w])"
    price_words = (
        r"سعر|اسعار|تكلف|بكام|بكم|ب\s+كام|كام\s+(?:سعر|الليله|ليله|بالليله)|فلوس|حساب|ثمن|تكلفه|"
        r"(?<![\w])(?:price|prices|cost|costs|rate|rates|how\s+much|bekam|se3r|sa3r)(?![\w])"
    )
    concepts = (
        ("promotion", r"عرض|عروض|خصم|خصومات|اوفر|(?<![\w])(?:promotions?|offers?|discounts?|deals?)(?![\w])"),
        ("transport", r"مطار|توصيل|مواصلات|ترانسفر|شاتل|استقبال\s+من|(?<![\w])(?:airport|transfer|transfers|shuttle|pickup|pick\s+up|taxi|transport|transportation)(?![\w])"),
        ("booking", r"احجز|حجز|(?<![\w])(?:book|booking|reserve|reservation)(?![\w])"),
        ("policy", r"سياس|حيوان|كلب|كلاب|قطط|تدخين|الغاء|إلغاء|عربون|تسجيل\s+(?:الدخول|دخول|الوصول|وصول|خروج|الخروج)|(?<![\w])(?:policy|policies|pets?|smoking|cancel\w*|refund|deposit|check\s*-?\s*in|check\s*-?\s*out)(?![\w])"),
        ("room", room_words),
        ("availability", r"متاح|متوفر|التوفر|فاضي|فاضيه|(?<![\w])(?:available|availability|vacancy|bookable)(?![\w])"),
        ("price", price_words),
        ("facility", r"مرافق|شاطي|مسبح|مطعم|مطاعم|كافيه|بار|بارات|سبا|جيم|نادي|خدمات|(?<![\w])(?:facility|facilities|pool|beach|restaurant|spa|gym|kids\s+club)(?![\w])"),
        ("meal", r"وجبات|وجبه|اكل|الاكل|مطبخ|نباتي|حلال|جلوتين|حساسيه|دايت|(?<![\w])(?:vegan|vegetarian|halal|gluten|diet|menu)(?![\w])|فطار|افطار|غدا|عشاء|عشا(?!ن)|(?<![\w])(?:meal|meals|breakfast|dinner|board|all\s+inclusive)(?![\w])"),
        ("contact", r"تليفون|هاتف|رقم|ايميل|بريد|واتساب|(?<![\w])(?:phone|email|contact|whatsapp)(?![\w])"),
        ("location", r"فين|اين|عنوان|موقع|مكان|(?<![\w])(?:where|address|location|map|feen|fen)(?![\w])"),
    )
    explicit = next((name for name, pattern in concepts if has(pattern)), None)
    asks_for_branches = has(r"فرع|فروع|فنادق|(?<![\w])(?:branch|branches|properties|locations)(?![\w])|ال(?:اماكن|مدن)\s+اللي")
    recommendation = has(r"احسن|افضل|انسب|ارشح|رشح|اختار|(?<![\w])(?:best|better|recommend|which\s+one|fro3|ahsan|a7san|afdal)(?![\w])")
    follow_up = has(
        r"(?<![\w])(?:طيب|طب|وكمان|وايه|و\s*ايه|ليه|لي|التاني|التانيه|الاول|الاولي|دي|ده|دول|فيه|فيها|عنده|عندهم|بتاع\w*|هو|هي)(?![\w])|"
        r"(?<![\w])(?:what\s+about|and\s+the|how\s+about|why|the\s+other|second|its|there|them|those)(?![\w])"
    )
    previous_hotel_topic = any(
        has_in(str(item.get("content", "")), hotel_words, room_words, price_words) for item in context[-6:]
    ) if context else False

    looks_unrelated = has(
        r"(?<![\w])(?:poem|story|code|python|javascript|joke|recipe|weather|football)(?![\w])|"
        r"قصيده|شعر|قصه|كود|نكته|طقس|وصفه|كوره"
    )
    clear_general_question = (
        len(re.sub(r"[?؟.!،,]", " ", message or "").split()) >= 3
        and (
            message.rstrip().endswith(("?", "؟"))
            or has(r"^(?:what|who|where|when|why|how|هل|ما|ماذا|من|اين|لماذا|كيف)\b")
        )
    )

    # A clear off-topic request takes priority over incidental hotel words,
    # such as "write a poem about a hotel".
    if looks_unrelated:
        return {"intent": "GENERAL_QUESTION", "category": "OUT_OF_SCOPE", "language": language, "hotel_reference": "NONE"}

    spec = is_room_spec_request(message) or (mentions_room(message) and explicit in (None, "room"))
    in_scope = (
        asks_for_branches or explicit is not None or recommendation and (previous_hotel_topic or has(hotel_words)) or spec
        or has(hotel_words) or (follow_up and previous_hotel_topic)
    )
    if not in_scope:
        if clear_general_question or not (follow_up and previous_hotel_topic):
            category = "OUT_OF_SCOPE" if clear_general_question else "UNCLEAR"
            intent = "GENERAL_QUESTION" if clear_general_question else "UNCLEAR_INTENT"
            return {"intent": intent, "category": category, "language": language, "hotel_reference": "NONE"}

    if spec and explicit in (None, "room", "price", "availability"):
        # Beds / bedrooms / guest counts are a room request; prices asked in the same
        # sentence are answered by the room path, exactly as for plain room questions.
        intent = "HOTEL_ROOM_INQUIRY"
    elif recommendation and explicit in (None, "room", "facility") and not spec:
        intent = "HOTEL_GENERAL_INQUIRY"
    elif asks_for_branches and explicit in (None, "location"):
        intent = "HOTEL_BRANCH_LIST"
    elif explicit:
        intent = {
            "promotion": "HOTEL_PROMOTION_INQUIRY", "room": "HOTEL_ROOM_INQUIRY",
            "availability": "HOTEL_AVAILABILITY_INQUIRY", "price": "HOTEL_PRICE_INQUIRY",
            "facility": "HOTEL_FACILITY_INQUIRY", "location": "HOTEL_LOCATION_INQUIRY",
            "meal": "HOTEL_MEAL_INQUIRY", "contact": "HOTEL_CONTACT_INQUIRY", "transport": "HOTEL_TRANSPORTATION_INQUIRY", "policy": "HOTEL_POLICY_INQUIRY", "booking": "HOTEL_GENERAL_INQUIRY",
        }[explicit]
    elif follow_up and previous_hotel_topic:
        intent = "HOTEL_GENERAL_INQUIRY"
    else:
        intent = "HOTEL_GENERAL_INQUIRY"
    demonstrative = has(r"(?<![\w])(?:ده|دي|دا|دة|هذا|هذه|نفسه|نفس\s+الفندق|this|that|same)(?![\w])")
    names_hotel = has(hotel_words) and not demonstrative
    return {
        "intent": intent,
        "category": "HOTEL",
        "language": language,
        "hotel_reference": "CURRENT" if (previous_hotel_topic and not recommendation and not names_hotel) else "NONE",
    }


def has_in(raw: str, *patterns: str) -> bool:
    text = fold(raw)
    return any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in patterns)


def _extract_json_object(raw: str) -> str:
    """Tolerate code fences or a stray sentence around the JSON object."""
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.IGNORECASE | re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


async def classify_customer_message(
    message: str,
    conversation_context: list[dict] | None = None,
) -> dict:
    started = perf_counter()
    folded_message = fold(message)
    branch_comparison = bool(re.search(
        r"\b(?:best|better|recommend|cheapest|priciest|most\s+expensive|largest)\b|"
        r"(?:افضل|احسن|ارشح|ارخص|اغلي|اكبر|اعلي\s+سعر|اقل\s+سعر)",
        folded_message,
    )) and bool(re.search(
        r"\b(?:branch|branches|hotel|hotels|property|properties)\b|فرع|فروع|فنادق|فندق",
        folded_message,
    ))
    if branch_comparison:
        arabic = bool(re.search(r"[\u0600-\u06ff]", message or "")) or looks_like_arabizi(message)
        classification = {
            "intent": "HOTEL_GENERAL_INQUIRY",
            "category": "HOTEL",
            "language": "Arabic" if arabic else "English",
            "hotel_reference": "NONE",
        }
        logger.info(
            "intent_classification_complete source=local_branch_comparison duration_ms=%.1f intent=%s",
            (perf_counter() - started) * 1000, classification["intent"],
        )
        return classification
    # Clear room-feature/specification questions and explicit facility questions
    # are cheap, deterministic classifications. Skip a slow planner call here;
    # this especially prevents a hotel-wide "features" rule from stealing a
    # question whose explicit subject is the room.
    room_subject = mentions_room(message) and (
        is_room_feature_question(message) or is_room_spec_request(message)
    )
    facility_subject = not mentions_room(message) and bool(re.search(
        r"\b(?:hotel|facilities|facility|pool|swimming pool|gym|spa|restaurant|beach|kids club)\b|"
        r"مرافق|الفندق.*(?:مسبح|حمام سباحة|شاطئ|مطعم|سبا|جيم)|"
        r"(?:مسبح|حمام سباحة|شاطئ|مطعم|سبا|جيم).*(?:الفندق|عندكم|عندكو)",
        fold(message),
    ))
    if room_subject or facility_subject:
        classification = _safe_local_classification(message, conversation_context)
        logger.info(
            "intent_classification_complete source=local_rule duration_ms=%.1f intent=%s",
            (perf_counter() - started) * 1000, classification.get("intent"),
        )
        return classification

    prompt = build_classification_prompt(
        message=message,
        conversation_context=conversation_context,
    )

    try:
        response_text = await generate_response(
            prompt=prompt,
            system_message=CLASSIFICATION_SYSTEM_MESSAGE,
            response_format="json",
            # The answer is ~40 tokens. A small budget and a firm deadline keep a slow
            # local model from burning the whole request before the real answer starts.
            max_tokens=int(os.getenv("CLASSIFIER_MAX_TOKENS", "96")),
            timeout_seconds=min(20.0, max(1.0, float(os.getenv("CLASSIFIER_TIMEOUT_SECONDS", "20")))),
            purpose="intent_classification",
        )

        data = json.loads(_extract_json_object(response_text))

        if not isinstance(data, dict):
            raise ValueError(
                "Classifier response must be a JSON object."
            )

        classification = _normalize_classification(data)

        # Arabic typed in Latin letters is still Arabic.
        if classification["language"] != "Arabic" and looks_like_arabizi(message):
            classification["language"] = "Arabic"

        # A named room is the subject of a room-feature question, even when
        # the feature itself is also a hotel facility (for example a pool).
        if (
            classification["intent"] == "HOTEL_FACILITY_INQUIRY"
            and (re.search(r"\brooms?\b|غرف|الغرف|غرفة|اوضة|أوضة|اوضه|أوضه", message.casefold()) or is_room_spec_request(message))
        ):
            logger.info("classifier_intent_corrected reason=explicit_room_feature_question")
            classification["intent"] = "HOTEL_ROOM_INQUIRY"

        # Validate the explicit-other branch decision against its definition.
        # Generic requests for the hotel's other properties are not a request
        # for "another hotel" in the middle of an existing conversation.
        if classification["hotel_reference"] == "OTHER_UNSPECIFIED":
            explicit_other = re.search(
                r"\b(?:another|different|other|second)\s+(?:hotel|branch)\b|"
                r"الفندق\s+(?:التاني|الثاني|الآخر)|فندق\s+(?:تاني|آخر|مختلف)|"
                r"فرع\s+(?:تاني|آخر|مختلف)",
                message.casefold(),
            )
            if not explicit_other:
                logger.info("classifier_hotel_reference_corrected reason=not_an_explicit_other_hotel_request")
                classification["hotel_reference"] = "NONE"

        # Protect clear hotel questions and contextual follow-ups from an
        # over-broad OUT_OF_SCOPE model label. The local understanding rules
        # promote only messages they can route to a hotel intent; explicit
        # creative-writing intents remain out of scope.
        if (
            classification["category"] == "OUT_OF_SCOPE"
            and classification["intent"] not in {"WRITE_POEM", "WRITE_STORY", "WRITE_CODE", "WRITE_AD"}
        ):
            local = _safe_local_classification(message, conversation_context)
            independent_question = (
                len(re.sub(r"[?؟.!،,]", " ", message or "").split()) >= 3
                and bool(re.search(r"^(?:what|who|where|when|why|how|هل|ما|ماذا|من|اين|لماذا|كيف)\b", fold(message)))
            )
            explicit_hotel_topic = bool(re.search(
                r"\b(?:hotel|hotels|rixos|resort)\b|فندق|فنادق|ريكسوس|منتجع",
                fold(message),
            ))
            if local["category"] == "HOTEL" and (
                local["intent"] != "HOTEL_GENERAL_INQUIRY"
                or explicit_hotel_topic
                or not independent_question
            ):
                local["language"] = classification["language"]
                classification = local

        logger.info("intent_classification_complete source=ollama duration_ms=%.1f intent=%s",
                    (perf_counter() - started) * 1000, classification.get("intent"))
        return classification

    except (ValueError, TypeError, json.JSONDecodeError):
        logger.exception("LLM intent/context understanding returned invalid structured data.")
        classification = _safe_local_classification(message, conversation_context)
        logger.info("intent_classification_complete source=local_fallback duration_ms=%.1f intent=%s",
                    (perf_counter() - started) * 1000, classification.get("intent"))
        return classification

    except Exception:
        logger.exception("LLM intent/context understanding failed.")
        classification = _safe_local_classification(message, conversation_context)
        logger.info("intent_classification_complete source=local_fallback duration_ms=%.1f intent=%s",
                    (perf_counter() - started) * 1000, classification.get("intent"))
        return classification
