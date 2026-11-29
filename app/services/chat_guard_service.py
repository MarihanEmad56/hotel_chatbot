
import json
import logging
import re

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
    unrelated general questions belong to OUT_OF_SCOPE.

12. If the message is too vague to classify, use UNCLEAR_INTENT
    and category UNCLEAR.

13. Do not treat a hotel-related question as out of scope merely
    because it is phrased casually or indirectly.

14. Detect the actual language of the latest customer message.
    Return the language name, for example Arabic, English, French,
    German, or Other.

15. Do not answer the customer. Only classify the message.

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

        context_lines.append(f"{role}: {content}")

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
    """Conservative multilingual fallback used only when the intent LLM fails."""
    text = (message or "").casefold()
    context = conversation_context or []
    arabic = bool(re.search(r"[\u0600-\u06ff]", text))

    def has(pattern: str) -> bool:
        return bool(re.search(pattern, text, flags=re.IGNORECASE))

    arabic_hotel = r"\u0641\u0646\u062f\u0642|\u0631\u064a\u0643\u0633\u0648\u0633"
    arabic_room = r"\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627|\u0628\u0646\u062c\u0644\u0648|\u0627\u0646\u0648\u0627\u0639"
    arabic_price = r"\u0633\u0639\u0631|\u0627\u0633\u0639\u0627\u0631|\u0623\u0633\u0639\u0627\u0631|\u062a\u0643\u0644\u0641|\u0628\u0643\u0627\u0645|\u0628\u0643\u0645|\u0643\u0627\u0645"
    asks_for_branches = has(r"\b(?:branch(?:es)?|properties|locations)\b|\u0641\u0631\u0639|\u0641\u0631\u0648\u0639|\u0641\u0646\u0627\u062f\u0642")
    follow_up = has(r"\b(?:it|its|there|that|those|them|what about|and the|the other|second)\b|\u0637\u064a\u0628|\u0628\u062a\u0627\u0639|\u0639\u0646\u062f\u0647|\u062f\u064a|\u062f\u0647")
    previous_hotel_topic = any(
        re.search(r"\b(?:hotel|rixos|room|rooms|suite|bungalow|price|cost|rate|stay)\b|" + arabic_hotel + "|" + arabic_room + "|" + arabic_price,
                  str(item.get("content", "")).casefold())
        for item in context[-6:]
    )
    concepts = (
        ("promotion", r"\b(?:promotions?|offers?|discounts?|deals?)\b|\u0639\u0631\u0636|\u062e\u0635\u0645"),
        ("room", r"\b(?:room|rooms|suite|suites|villa|bungalow|accommodation|type|types)\b|" + arabic_room),
        ("availability", r"\b(?:available|availability|vacancy|bookable)\b|\u0645\u062a\u0627\u062d|\u0645\u062a\u0648\u0641\u0631|\u0627\u0644\u062a\u0648\u0641\u0631"),
        ("price", r"\b(?:price|prices|cost|costs|rate|rates|how much)\b|" + arabic_price),
        ("facility", r"\b(?:facility|facilities|pool|beach|restaurant|spa|gym)\b|\u0645\u0631\u0627\u0641\u0642|\u0634\u0627\u0637\u0626|\u0645\u0633\u0628\u062d|\u0645\u0637\u0639\u0645"),
        ("location", r"\b(?:where|address|location)\b|\u0627\u064a\u0646|\u0623\u064a\u0646|\u0639\u0646\u0648\u0627\u0646|\u0645\u0648\u0642\u0639"),
    )
    explicit = next((name for name, pattern in concepts if has(pattern)), None)
    in_scope = asks_for_branches or explicit is not None or has(r"\b(?:hotel|rixos)\b|" + arabic_hotel) or (follow_up and previous_hotel_topic)
    language = "Arabic" if arabic else "English"
    if not in_scope:
        return {"intent": "GENERAL_QUESTION", "category": "OUT_OF_SCOPE", "language": language, "hotel_reference": "NONE"}
    intent_by_concept = {
        "promotion": "HOTEL_PROMOTION_INQUIRY", "room": "HOTEL_ROOM_INQUIRY",
        "availability": "HOTEL_AVAILABILITY_INQUIRY", "price": "HOTEL_PRICE_INQUIRY",
        "facility": "HOTEL_FACILITY_INQUIRY", "location": "HOTEL_LOCATION_INQUIRY",
    }
    if asks_for_branches:
        intent = "HOTEL_BRANCH_LIST"
    elif explicit:
        intent = intent_by_concept[explicit]
    elif has(r"\b(?:phone|email|contact)\b|\u0647\u0627\u062a\u0641|\u062a\u0644\u064a\u0641\u0648\u0646|\u0628\u0631\u064a\u062f"):
        intent = "HOTEL_CONTACT_INQUIRY"
    else:
        intent = "HOTEL_GENERAL_INQUIRY"
    return {"intent": intent, "category": "HOTEL", "language": language,
            "hotel_reference": "CURRENT" if follow_up or previous_hotel_topic else "NONE"}
async def classify_customer_message(
    message: str,
    conversation_context: list[dict] | None = None,
) -> dict:
    prompt = build_classification_prompt(
        message=message,
        conversation_context=conversation_context,
    )

    try:
        response_text = await generate_response(
            prompt=prompt,
            system_message=CLASSIFICATION_SYSTEM_MESSAGE,
            response_format="json",
        )

        data = json.loads(response_text)

        if not isinstance(data, dict):
            raise ValueError(
                "Classifier response must be a JSON object."
            )

        classification = _normalize_classification(data)

        # A named room is the subject of a room-feature question, even when
        # the feature itself is also a hotel facility (for example a pool).
        if (
            classification["intent"] == "HOTEL_FACILITY_INQUIRY"
            and re.search(r"\brooms?\b|غرف|الغرف|غرفة", message.casefold())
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

        return classification

    except (ValueError, TypeError, json.JSONDecodeError):
        logger.exception("LLM intent/context understanding returned invalid structured data.")
        return _safe_local_classification(message, conversation_context)

    except Exception:
        logger.exception("LLM intent/context understanding failed.")
        return _safe_local_classification(message, conversation_context)
