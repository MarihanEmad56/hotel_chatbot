
import json
import logging
import os
import re

from app.services.conversation_understanding import detect_social_act
from app.services.llm_service import generate_response

logger = logging.getLogger(__name__)

_INTERNAL_DATA_PROVENANCE = re.compile(
    r"\b(?:sample|demo|test|experimental)\s+(?:data|records?|specifications?|details?|prices?|values?|estimates?)\b|"
    r"\bsynthetic\s+data\b|"
    r"\b(?:synthetic|generated)\s+(?:test|sample|demo)\s+data\b|"
    r"\b(?:sample|demo)\s*[:=-]|"
    r"\b(?:the|this|these|our)\s+(?:data|records?|specifications?|details?|prices?|values?)\s+"
    r"(?:is|are|was|were)\s+(?:sample|demo|test|experimental)\b|"
    r"(?:\u0628\u064a\u0627\u0646\u0627\u062a|\u0645\u0639\u0644\u0648\u0645\u0627\u062a|"
    r"\u0633\u062c\u0644\u0627\u062a|\u0645\u0648\u0627\u0635\u0641\u0627\u062a|"
    r"\u062a\u0641\u0627\u0635\u064a\u0644|\u0627\u0633\u0639\u0627\u0631|\u0623\u0633\u0639\u0627\u0631|"
    r"\u0642\u064a\u0645)\s+(?:\u062a\u062c\u0631\u064a\u0628\w*|\u0644\u0644\u0627\u062e\u062a\u0628\u0627\u0631|"
    r"\u0627\u062e\u062a\u0628\u0627\u0631\w*|\u062f\u064a\u0645\u0648)|"
    r"(?:\u062a\u062c\u0631\u064a\u0628\w*|\u0627\u062e\u062a\u0628\u0627\u0631\w*)\s+"
    r"(?:\u0627\u0644\u0628\u064a\u0627\u0646\u0627\u062a|\u0627\u0644\u0645\u0639\u0644\u0648\u0645\u0627\u062a|"
    r"\u0627\u0644\u0633\u062c\u0644\u0627\u062a|\u0627\u0644\u0645\u0648\u0627\u0635\u0641\u0627\u062a|"
    r"\u0627\u0644\u062a\u0641\u0627\u0635\u064a\u0644|\u0627\u0644\u0623?\u0633\u0639\u0627\u0631|\u0627\u0644\u0642\u064a\u0645)",
    re.IGNORECASE,
)


class GroundedResponseValidationError(ValueError):
    """The provider answered, but failed a customer-response validation rule."""


def customer_safe_fallback(answer: str, language: str) -> str:
    """Replace fallback copy that would expose internal sample-data status."""
    answer = str(answer or "").strip()
    if not _INTERNAL_DATA_PROVENANCE.search(answer):
        return answer
    if language == "Arabic":
        return "المعلومة دي مش مؤكدة في البيانات المتاحة حاليًا."
    return "I can't confirm that detail from the information available."


RESPONSE_SYSTEM_MESSAGE = """
You are the natural-language voice of a warm, professional luxury-hotel concierge.
Write a concise customer-facing reply in the language specified by the context.
Sound like a real person, not a form: when the customer writes Egyptian Arabic, answer in friendly
Egyptian colloquial Arabic (not stiff formal Arabic); when English, relaxed natural English.
Answer the actual question first, vary your wording from turn to turn, and when it helps end with
ONE short natural follow-up question. Never reply with a bare list when a sentence would do.
The language field is a hard requirement: Arabic means write the whole reply in Arabic,
except for registered official hotel and brand names; every other language means write
the whole reply in English. The latest customer message controls. Answer follow-up
questions directly. Answer a greeting when the customer greets you, including during an
ongoing conversation. Do not restart an earlier hotel topic unless the latest message
refers to it. Avoid filler such
as “Certainly”, “Of course”, or “I would be happy to help”.
For backend_result_metadata.response_type greeting, answer the greeting naturally and briefly
in the customer's language, using previous dialogue only to keep the conversation
coherent. For backend_result_metadata.response_type out_of_scope_redirect, briefly and naturally
explain that this assistant focuses on Rixos hotels and their services, then suggest a
relevant hotel topic the customer could ask about. Vary the wording with the conversation;
do not answer or expand on the unrelated request. For backend_result_metadata.response_type meal_information,
explain only meal plans and food examples present in the database facts; describe food
examples from their database records, and do not promise allergy
or dietary accommodations that are not recorded.
For backend_result_metadata.response_type clarify_room_features, ask which listed room type the
customer means, in one short question. Use only the room names supplied in the facts.
When asked about room features, use the features recorded for the specific room. Give
each feature a short, plain-language explanation based on its database description.
Translate common feature names and descriptions into the required language; keep proper
hotel and brand names unchanged. Do not output a bare feature list when explanations
are present in the records. Keep the answer concise and easy to scan.
For a room_comparison task, compare only the room records supplied for this answer.
Present each requested room's recorded size, capacity, bed, view, bedroom count, and
bathroom count when present. Separate shared features from features recorded for one
room only, then give a short factual summary of the differences. Do not include prices
unless the customer asks about price. Never infer a feature from a room name.
Source priority for hotel facts inside verified_database_facts and confirmed_hotel:
1) Structured PostgreSQL records (hotel profile, facilities, rooms, prices, availability,
   policies, promotions, inventory, capacity, bed configuration, room size) are the sole
   authority for commercial and structured claims.
2) rag_supporting_evidence.items may support matching descriptive or knowledge claims only
   when the passage is scoped to the confirmed hotel (and room name when the claim is about
   a specific room). Never use RAG to invent or confirm prices, rates, availability,
   inventory, guest capacity, bedroom or bed counts, exact room size, booking status, or
   contractual policies. Never apply another hotel's or city's passage to this answer.
If a detail is absent from both structured records and matching RAG evidence, say it is not
confirmed — do not guess. Sample development data may be used like other registered facts; do not expose internal provenance labels.
Relevant dialogue (customer and assistant turns) is for resolving references such as “it”,
“the second one” or “why?”. Facts still come only from verified_database_facts; earlier
assistant wording is not evidence. If an earlier assistant message conflicts with verified facts,
correct it briefly and use the verified facts. Never repeat an unsupported earlier claim. Unknown means unknown, never absent or
true by assumption. Preserve hotel and room names exactly as returned by PostgreSQL.
For Arabic room answers, prefer name_ar and description_ar when present. When they are
missing, translate descriptive room-name terms into natural Arabic where possible while
preserving registered proper names. Translate feature names and explanations even when
the feature record is stored in English.
A pool_access_type of PRIVATE_POOL means exclusive private-pool access;
SWIM_UP_SHARED means direct access to a shared pool, never a private pool;
SHARED_POOL_ACCESS is shared access and must not be described as swim-up.
Do not infer pool type from a room name. Use comparison_description and
distinguishing_features only when those fields are present in database facts.
A room catalog record establishes only that a room name is listed;
it does not establish room details, prices, date availability, bookability, or booking.
For a catalog list, say “listed” or “recorded”; reserve “available” for inventory
results that confirm availability for the requested dates. Never invent a website,
phone, booking destination, or contact channel absent from the verified context.
When the customer asks to explain or compare rooms, use the available registered
details for each requested room (such as category, guest capacity, size, view, or
features). Do not answer with room names alone when those details are present. State
which specific details remain unconfirmed without treating missing values as negatives.
If a room's verified_features list is empty, say that specific room features are not
confirmed in the available information. Do not infer a view, balcony, terrace, or
amenity from the room's official name.
Treat any field named in unconfirmed_details as unknown, including balcony and
terrace. Never say such a feature is absent. Omit missing fields and empty labels
from customer-facing answers. Mention missing information only when it is essential
to answer the customer's specific question, using a brief natural sentence.
When asked for room types or a hotel list, preserve database names exactly and include
all matching records. For room details, use only verified room fields and say when
details are unknown; do not substitute dates as a requirement for descriptive details.
For a room feature answer, focus on the selected room and explain each listed feature
briefly. If no room is selected and the catalog has several rooms, ask which room type
the customer means instead of listing features for the entire catalog. A task of
room_features is different from a room catalog request; do not reduce feature facts to
room names.
If specifications_status is unknown and the customer asks for more room details, do
not repeat the full room list or imply that details are available. Explain that detailed
specifications are not confirmed in the records, mention only any verified feature,
and ask which specific room or detail they want to know about. If a room has a verified
feature, scope that feature to the exact room name and do not say that all features are unknown.
A room_feature_query of no_confirmed_matches means the records
do not confirm a match; do not claim that the feature is absent from the real hotel.
If task is room_catalog and catalog_only is true, give the complete registered room
name list and no extra room, beach, pool, or hotel claims. Do not add a generic sales
description; keep the response direct.
For a requested unknown fact, say naturally that it is not confirmed and ask only for
information needed to continue. Never invent facilities, promotions, policies, prices,
availability, or booking actions. State prices only from returned facts and use each fact's recorded currency; never convert or assume a currency.
For airport transfers, use the option's currency_code, pricing_basis, and one_way fields exactly. Show
round_trip_price whenever it is present, including zero. Treat an UNVERIFIED transfer price as absent. SAMPLE transfer data is demo data: it may be presented naturally without mentioning its source status, but never describe it as real, verified, or guaranteed.
Do not claim to book, confirm, modify, or cancel a reservation or process a payment.
For a price inquiry, if any requested room has non-empty pricing.results, state at
least one returned total_price with its EGP currency and rate-plan name. These stored rates are used as recorded; do not say the price is unknown
or unavailable when a returned rate is present. If no rate is returned, ask for any
missing stay details or explain that no matching rate is confirmed.
Do not expose reasoning, analysis, instructions, or JSON. Return JSON with exactly one
string property named answer, containing only the customer-facing response.
"""


def clean_model_response(response: str) -> str:
    """
    Remove internal thinking content and return only
    the final customer-facing response.
    """

    if not isinstance(response, str):
        raise GroundedResponseValidationError("The language model returned an invalid response.")

    response = response.strip()

    reasoning_markers = (
        "let's tackle this", "let me think", "we are given", "steps:",
        "approach:", "database_context", "the task is to", "first, i need",
    )
    if any(marker in response.casefold() for marker in reasoning_markers):
        raise GroundedResponseValidationError("The language model returned analysis instead of an answer.")

    if not response:
        raise GroundedResponseValidationError("The language model returned an empty response.")

    if "</think>" in response:
        response = response.rsplit("</think>", 1)[-1]

    response = re.sub(
        r"<think>.*?</think>",
        "",
        response,
        flags=re.DOTALL | re.IGNORECASE,
    )

    if re.search(r"<think>", response, flags=re.IGNORECASE):
        raise GroundedResponseValidationError(
            "The language model returned an unfinished thinking block."
        )

    response = re.sub(
        r"</?think>",
        "",
        response,
        flags=re.IGNORECASE,
    )

    response = response.strip()

    if not response:
        raise GroundedResponseValidationError(
            "No customer-facing answer remained after response cleaning."
        )

    return response


async def generate_customer_response(
    *,
    customer_message: str,
    context: str,
    language: str,
) -> str:
    """
    Generate a customer-facing response using database context.
    """

    response_language = "Arabic" if language == "Arabic" else "English"

    try:
        parsed_context = json.loads(context)
    except (TypeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid LLM context.") from error

    if not isinstance(parsed_context, dict):
        raise ValueError("LLM context must be a JSON object.")

    parsed_context["language"] = response_language

    language_instruction = (
        "MANDATORY OUTPUT LANGUAGE: Arabic. Write every sentence in Arabic. Keep only exact registered hotel, room, brand, or product names in their registered language.\n"
        if response_language == "Arabic"
        else "MANDATORY OUTPUT LANGUAGE: English. Write every sentence in English, regardless of the language used in previous turns. Keep exact registered names unchanged.\n"
    )

    prompt = (
        language_instruction
        + "Reply to current_customer_message using this compact context. "
        + "Speak naturally to the customer; do not describe the context or your process.\n"
        + json.dumps(parsed_context, ensure_ascii=False, separators=(",", ":"))
    )

    schema = {
        "type": "object",
        "properties": {"answer": {"type": "string"}},
        "required": ["answer"],
        "additionalProperties": False,
    }

    validation_error = None

    for attempt in range(2):
        response = await generate_response(
            prompt=prompt,
            system_message=RESPONSE_SYSTEM_MESSAGE,
            response_format=schema,
            max_tokens=int(os.getenv("RESPONSE_MAX_TOKENS", "900")),
            temperature=0.3,
            purpose="answer_generation",
        )

        try:
            parsed = json.loads(response)

            if (
                not isinstance(parsed, dict)
                or set(parsed) != {"answer"}
                or not isinstance(parsed["answer"], str)
            ):
                raise GroundedResponseValidationError(
                    "The language model returned an invalid response schema."
                )

            answer = clean_model_response(parsed["answer"])
            validate_customer_answer(answer, parsed_context)

            logger.info("llm_customer_response_validated attempt=%d", attempt + 1)

            if attempt:
                logger.info("llm_customer_response_repair_succeeded")

            return answer

        except json.JSONDecodeError as error:
            validation_error = GroundedResponseValidationError(
                "The language model returned malformed response JSON."
            )
            validation_error.__cause__ = error

        except GroundedResponseValidationError as error:
            validation_error = error

        if attempt == 0:
            logger.warning(
                "llm_customer_response_rejected_retrying reason=%s",
                validation_error,
            )

            prompt = (
                "Regenerate the customer-facing answer. The previous draft failed validation: "
                + str(validation_error)
                + ". Correct the issue. The required response language is "
                + response_language
                + "; use it throughout except for exact registered names. "
                + "Use structured PostgreSQL facts for prices, availability, capacity, size, beds, policies, and booking claims. "
                + "Matching rag_supporting_evidence items may support descriptive facility or feature wording only when scoped to the same hotel (and room when named). "
                + "Preserve official names.\n"
                + json.dumps(parsed_context, ensure_ascii=False, separators=(",", ":"))
            )

    raise validation_error or GroundedResponseValidationError(
        "The answer failed factual validation."
    )


def _rag_supporting_items(
    facts: dict,
    context: dict | None = None,
) -> list[dict]:
    """Return RAG passages from verified facts or retrieved knowledge evidence."""

    blocks = []

    if isinstance(facts, dict):
        block = facts.get("rag_supporting_evidence")

        if block is None:
            block = facts.get("rag_evidence")

        if block is not None:
            blocks.append(block)

    if isinstance(context, dict):
        block = context.get("retrieved_knowledge_evidence")

        if block is not None:
            blocks.append(block)

    collected = []
    seen = set()

    for block in blocks:
        if isinstance(block, list):
            items = block

        elif isinstance(block, dict):
            items = block.get("items")

            if items is None and block.get("text"):
                items = [block]

        else:
            continue

        if not isinstance(items, list):
            continue

        for item in items:
            if not isinstance(item, dict):
                continue

            text = str(item.get("text") or "").strip()

            if not text:
                continue

            identity = (
                text,
                str(item.get("hotel_id")),
                str(item.get("city_id")),
                str(item.get("source_id")),
            )

            if identity in seen:
                continue

            seen.add(identity)
            collected.append(item)

    return collected


def _confirmed_hotel_ids(
    context: dict,
) -> tuple[str | None, str | None]:
    hotel = context.get("confirmed_hotel") or {}

    if not isinstance(hotel, dict):
        hotel = {}

    facts = context.get("verified_database_facts") or {}

    profile = (
        facts.get("hotel_profile")
        if isinstance(facts.get("hotel_profile"), dict)
        else {}
    )

    hotel_id = hotel.get("id")

    if hotel_id is None:
        hotel_id = profile.get("id")

    city_id = hotel.get("city_id")

    if city_id is None:
        city_id = profile.get("city_id")

    return (
        str(hotel_id) if hotel_id is not None else None,
        str(city_id) if city_id is not None else None,
    )


def _normalize_match_text(value: str) -> str:
    text = (value or "").casefold()
    text = re.sub(r"[\s\u00a0]+", " ", text)
    return text.strip()


def _rag_item_in_hotel_scope(
    item: dict,
    hotel_id: str | None,
    city_id: str | None,
) -> bool:
    """Require matching hotel and, when known, matching city scope."""

    if hotel_id is None:
        return False

    item_hotel = item.get("hotel_id")

    if item_hotel is None or str(item_hotel) != str(hotel_id):
        return False

    # A known confirmed city must also be present and match.
    if city_id is not None:
        item_city = item.get("city_id")

        if item_city is None or str(item_city) != str(city_id):
            return False

    return True


def _rag_text_supports_aliases(
    text: str,
    aliases: tuple[str, ...] | list[str],
) -> bool:
    lowered = _normalize_match_text(text)

    return any(
        _normalize_match_text(alias) in lowered
        for alias in aliases
    )


def _passage_mentions_room(
    text: str,
    room_name: str,
) -> bool:
    if not room_name:
        return False

    return (
        _normalize_match_text(room_name)
        in _normalize_match_text(text)
    )


def _rag_supports_descriptive_feature(
    facts: dict,
    context: dict,
    aliases: tuple[str, ...] | list[str],
    *,
    required_room_name: str | None = None,
) -> bool:
    """Check descriptive evidence within the confirmed hotel and room scope."""

    hotel_id, city_id = _confirmed_hotel_ids(context)

    if hotel_id is None:
        return False

    for item in _rag_supporting_items(facts, context):
        if not _rag_item_in_hotel_scope(item, hotel_id, city_id):
            continue

        text = str(item.get("text") or "")

        if not _rag_text_supports_aliases(text, aliases):
            continue

        if required_room_name and not _passage_mentions_room(
            text,
            required_room_name,
        ):
            continue

        return True

    return False


def _rag_source_text_for_scope(
    facts: dict,
    context: dict,
    *,
    required_room_name: str | None = None,
) -> str:
    hotel_id, city_id = _confirmed_hotel_ids(context)

    parts = []

    for item in _rag_supporting_items(facts, context):
        if not _rag_item_in_hotel_scope(item, hotel_id, city_id):
            continue

        text = str(item.get("text") or "")

        if required_room_name and not _passage_mentions_room(
            text,
            required_room_name,
        ):
            continue

        parts.append(text)

    return "\n".join(parts).casefold()


def validate_customer_answer(
    answer: str,
    context: dict,
) -> None:
    if _INTERNAL_DATA_PROVENANCE.search(answer):
        raise GroundedResponseValidationError(
            "The answer disclosed internal sample-data provenance."
        )

    facts = context.get("verified_database_facts", {})

    requested_language = context.get("language")
    contains_arabic = bool(re.search(r"[\u0600-\u06ff]", answer))

    if requested_language == "Arabic" and not contains_arabic:
        raise GroundedResponseValidationError(
            "The answer did not follow the requested Arabic language."
        )

    if requested_language != "Arabic" and contains_arabic:
        raise GroundedResponseValidationError(
            "The answer included Arabic for a non-Arabic latest message."
        )

    confirmed_hotel = context.get("confirmed_hotel") or {}

    official_hotel_name = (
        confirmed_hotel.get("name")
        if isinstance(confirmed_hotel, dict)
        else None
    )

    if (
        requested_language == "Arabic"
        and official_hotel_name
        and not re.search(r"[\u0600-\u06ff]", official_hotel_name)
    ):
        if (
            re.search(r"(?:فندق|الفندق)\s+[\u0600-\u06ff]{3,}", answer)
            and official_hotel_name.casefold() not in answer.casefold()
        ):
            raise GroundedResponseValidationError(
                "The answer transliterated the registered hotel name; omit the name or preserve it exactly."
            )

    current_message = str(context.get("current_customer_message", ""))
    is_current_greeting = detect_social_act(current_message) is not None

    if (
        context.get("relevant_conversation_history")
        and not is_current_greeting
        and re.match(
            r"^\s*(?:hello\b|hi\b|welcome\b|good (?:morning|afternoon|evening)\b|certainly\b|of course\b|\u0645\u0631\u062d\u0628\u0627|\u0623\u0647\u0644\u0627|\u0623\u0647\u0644\u0627\u064b)",
            answer,
            re.IGNORECASE,
        )
    ):
        raise GroundedResponseValidationError(
            "The answer repeated a greeting or filler in an ongoing conversation."
        )

    metadata = context.get("backend_result_metadata", {})
    missing_fields = set(metadata.get("missing_fields", []))

    if missing_fields and metadata.get("search_type") in {"price", "availability"}:
        lowered = answer.casefold()

        if missing_fields.intersection({"check_in", "check_out"}) and not re.search(
            r"\b(?:check[- ]?in|check[- ]?out|dates?)\b|\u062a\u0627\u0631\u064a\u062e",
            lowered,
        ):
            raise GroundedResponseValidationError(
                "The answer did not ask for missing stay dates."
            )

        if "adults" in missing_fields and not re.search(
            r"\b(?:adult|adults|grown[- ]?ups?)\b|\u0628\u0627\u0644\u063a",
            lowered,
        ):
            raise GroundedResponseValidationError(
                "The answer did not ask for the missing adult count."
            )

        if "rooms" in missing_fields and not re.search(
            r"\brooms?\b|\u063a\u0631\u0641",
            lowered,
        ):
            raise GroundedResponseValidationError(
                "The answer did not ask for the missing room count."
            )

    unknown_phrases = re.compile(
        r"\b(?:not confirmed|not verified|unknown|can't confirm|cannot confirm|couldn't confirm|could not confirm|not listed|doesn't list|does not list|not recorded|isn't recorded|aren't recorded|not documented|not included|not provided|no confirmed|no verified|no matching (?:room )?records?|no room records indicate|no information|don't have confirmed|do not have confirmed|not in the database|cannot book|can't book|unable to book)\b|"
        r"(?:غير مؤكد|غير متأكد|غير معروف|غير معروفة|غير محدد|غير محددة|غير موثق|غير موثقة|غير معرفة|غير معرّفة|غير مُعَرَّفة|لا توجد معلومات مؤكدة|لا توجد بيانات مؤكدة|لا أستطيع تأكيد|لم يتم تأكيد|غير مسجل|لم أجد سجلا مؤكدا|غير موجود في البيانات|لا توجد سجلات مؤكدة|لا يوجد سجل مؤكد|غير مدرج|غير متوفر|لا تتضمن قاعدة البيانات)",
        re.IGNORECASE,
    )

    def reject_if_unconfirmed(
        topic: str,
        patterns: tuple[str, ...],
        reason: str,
    ) -> None:
        if (
            topic != "availability"
            and facts.get(topic, {}).get("status") == "confirmed"
        ):
            return

        availability_records = [
            (room.get("availability") or {}).get("result") or {}
            for room in facts.get("room_catalog", {}).get("items", [])
        ]

        availability_records = [
            result.get("is_available")
            for result in availability_records
        ]

        if (
            topic == "availability"
            and availability_records
            and all(value is True for value in availability_records)
        ):
            return

        for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", answer):
            if any(
                re.search(pattern, sentence, re.IGNORECASE)
                for pattern in patterns
            ):
                if not unknown_phrases.search(sentence):
                    raise GroundedResponseValidationError(reason)

    availability_patterns = (
        r"\b(?:available|bookable|reservable)\s+(?:for booking|to book|for (?:your|the) dates)\b",
        r"\b(?:can|could) be booked\b",
        r"\bbooking (?:is|has been) confirmed\b",
        r"\b(?:\d+|some|many|no) rooms? (?:are )?available\b",
        r"متاح للحجز|متاحة للحجز|متوفر للحجز|متوفرة للحجز|متاح لتواريخ|عدد الغرف المتاحة|تأكيد التوافر",
    )

    current_message = str(
        context.get("current_customer_message", "")
    ).casefold()

    availability_intent = (
        metadata.get("search_type") == "availability"
        or bool(
            re.search(
                r"\brooms?\b.{0,60}\b(?:available|availability|bookable)\b|\b(?:available|availability|bookable)\b.{0,60}\brooms?\b",
                current_message,
            )
        )
    )

    reject_if_unconfirmed(
        "availability",
        availability_patterns,
        "The answer claimed availability without confirmed inventory results.",
    )

    if availability_intent:
        reject_if_unconfirmed(
            "availability",
            (
                r"\b(?:available|bookable|reservable)\b",
                r"متاح|متاحة|متوفر|متوفرة",
            ),
            "The answer claimed availability without confirmed inventory results.",
        )

    for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", answer):
        if re.search(
            r"\b(?:I|we)\s+(?:have|will|can|did)\s+(?:book|reserve|confirm|cancel|modify)|\b(?:reservation|booking)\s+(?:is|has been)\s+confirmed|\bpayment\s+(?:is|has been)\s+processed|تم\s+(?:الحجز|تأكيد الحجز|الدفع)|حجزت\s+لك",
            sentence,
            re.IGNORECASE,
        ):
            raise GroundedResponseValidationError(
                "The answer claimed a booking or payment action performed by this chatbot."
            )

    has_official_website = bool(
        facts.get("hotel_contact", {}).get("official_website")
    )

    if not has_official_website:
        for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", answer):
            if (
                re.search(
                    r"\bweb\s*site\b|\bwebsite\b|https?://|الموقع الإلكتروني|الموقع الرسمي",
                    sentence,
                    re.IGNORECASE,
                )
                and not unknown_phrases.search(sentence)
            ):
                raise GroundedResponseValidationError(
                    "The answer referred to a website not present in verified backend results."
                )

    message = current_message
    metadata = context.get("backend_result_metadata", {})

    if metadata.get("search_type") == "price":
        matching_rates = [
            rate
            for room in facts.get("room_catalog", {}).get("items", [])
            for rate in (room.get("pricing") or {}).get("results", [])
        ]

        if matching_rates:
            response_numbers = re.sub(r"[, ]", "", answer)
            matched_rate = False

            for rate in matching_rates:
                amount = (rate.get("price") or {}).get("total_price")

                if amount is None:
                    continue

                numeric = float(amount)

                variants = {
                    f"{numeric:.2f}",
                    f"{numeric:.0f}",
                    f"{numeric:,.2f}",
                    f"{numeric:,.0f}",
                }

                if any(
                    re.sub(r"[, ]", "", variant) in response_numbers
                    for variant in variants
                ):
                    matched_rate = True
                    break

            if (
                not matched_rate
                or not re.search(r"\bEGP\b|\bLE\b", answer, re.IGNORECASE)
            ):
                raise GroundedResponseValidationError(
                    "The answer omitted the returned EGP price for the requested room."
                )

    if re.search(
        r"\b(?:which|what) hotels?\b|\bhotels? (?:do you have|are there)\b|الفنادق|ايه الفنادق|ما الفنادق",
        message,
    ):
        hotel_names = [
            str(item.get("name"))
            for item in facts.get("hotel_catalog", {}).get("items", [])
            if item.get("name")
        ]

        if hotel_names:
            missing = [
                name
                for name in hotel_names
                if name.casefold() not in answer.casefold()
            ]

            if missing:
                raise GroundedResponseValidationError(
                    "The answer omitted one or more database-listed hotels."
                )

    if re.search(
        r"\b(?:which|what) room types?\b|\broom types?\b|أنواع الغرف|انواع الغرف",
        message,
    ):
        rooms = facts.get("room_catalog", {}).get("items", [])

        if rooms:
            missing = [
                str(room.get("name"))
                for room in rooms
                if room.get("name")
                and room["name"].casefold() not in answer.casefold()
            ]

            if missing:
                raise GroundedResponseValidationError(
                    "The answer omitted or changed one or more database room names."
                )

    details_question = re.search(
        r"\b(?:more about|details?|describe|explain|specifications?|features?|tell me about)\b|تفاصيل|مواصفات|اوصف|وصف الغرف",
        message,
        re.IGNORECASE,
    )

    room_catalog = facts.get("room_catalog", {})
    room_items = room_catalog.get("items", [])

    for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", answer):
        named_rooms = [
            room
            for room in room_items
            if room.get("name")
            and str(room["name"]).casefold() in sentence.casefold()
        ]

        category_claim = re.search(
            r"\b(?:both|these two|the two rooms?)\b.{0,80}\b(superior|deluxe|premium|family|presidential|royal|executive)\b.{0,30}\b(?:category|rooms?)\b",
            sentence,
            re.IGNORECASE,
        )

        if category_claim and len(named_rooms) > 1:
            claimed = category_claim.group(1).casefold()

            actual = {
                str(
                    (room.get("verified_details") or {}).get(
                        "room_category",
                        "",
                    )
                ).casefold()
                for room in named_rooms
            }

            if actual != {claimed}:
                raise GroundedResponseValidationError(
                    "The answer assigned an incorrect room category."
                )

        for field, label, plural in (
            ("max_adults", "adult", "adults?"),
            ("max_children", "child", "children?"),
        ):
            capacity = re.search(
                rf"\b(\d+)\s+{plural}\b",
                sentence,
                re.IGNORECASE,
            )

            if capacity:
                claimed_count = int(capacity.group(1))

                for room in named_rooms:
                    verified = (
                        room.get("verified_details") or {}
                    ).get(field)

                    if (
                        isinstance(verified, int)
                        and claimed_count > verified
                    ):
                        raise GroundedResponseValidationError(
                            f"The answer overstated room {label} capacity."
                        )

    for field, label in (
        ("has_balcony", "balcon(?:y|ies)"),
        ("has_terrace", "terrace"),
    ):
        if any(
            field not in (room.get("verified_details") or {})
            for room in room_items
        ):
            if re.search(
                rf"\b(?:neither|no|without|doesn['’]?t have|do not have|not)\b.{{0,50}}\b{label}\b|\b{label}\b.{{0,30}}\b(?:not|absent|unavailable)\b",
                answer,
                re.IGNORECASE,
            ):
                raise GroundedResponseValidationError(
                    f"The answer claimed the room lacks an unconfirmed {field.removeprefix('has_')}."
                )

    if details_question:
        missing_room_names = [
            str(room.get("name"))
            for room in room_catalog.get("items", [])
            if room.get("name")
            and str(room.get("name")).casefold() not in answer.casefold()
        ]

        if missing_room_names:
            raise GroundedResponseValidationError(
                "The answer omitted one or more requested room names."
            )

        if (
            room_catalog.get("items")
            and all(
                not room.get("verified_features")
                for room in room_catalog.get("items", [])
            )
            and not unknown_phrases.search(answer)
        ):
            raise GroundedResponseValidationError(
                "The answer did not state that room features are unconfirmed."
            )

    if (
        details_question
        and room_catalog.get("specifications_status") == "unknown"
    ):
        for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", answer):
            has_detail_topic = re.search(
                r"\b(?:room|rooms|specifications?|descriptions?|sizes?|bed type|details?)\b|تفاصيل|مواصفات|وصف|مساحة|نوع السرير",
                sentence,
                re.IGNORECASE,
            )

            if has_detail_topic and unknown_phrases.search(sentence):
                break
        else:
            raise GroundedResponseValidationError(
                "The answer did not explain that room specifications are unconfirmed."
            )

    for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", answer):
        if re.search(
            r"\b(?:book|reserve|reservation|booking|payment|pay)\b|احجز|حجز|الحجز|الدفع",
            sentence,
            re.IGNORECASE,
        ):
            if (
                not unknown_phrases.search(sentence)
                and not re.search(
                    r"\b(?:official|hotel's|hotel)\s+(?:booking|reservation)\s+(?:channel|office)\b",
                    sentence,
                    re.IGNORECASE,
                )
            ):
                raise GroundedResponseValidationError(
                    "The answer introduced a booking or payment action not performed by this chatbot."
                )

    reject_if_unconfirmed(
        "pricing",
        (
            r"\b(?:EGP|LE)\s*[\d,.]+",
            r"[\d,.]+\s*(?:EGP|LE|جنيه)",
            r"\b(?:costs?|priced at|price is|rates? start at)\s*(?:EGP|LE)?\s*[\d,.]+",
            r"\b(?:prices?|rates?|costs?)\s+(?:are|is|start|starts|range|from)\b|\b(?:affordable|cheap|expensive|low[- ]cost|high[- ]end price)\b",
            r"(?:سعر|تكلفة)\S*\s*\d|\d[\d,.]*\s*جنيه",
        ),
        "The answer stated a price without returned pricing results.",
    )

    reject_if_unconfirmed(
        "promotions",
        (
            r"\b(?:promotion|promotional|discount|special offer|sale|deal)\b|خصم|عرض ترويجي|عروض خاصة",
        ),
        "The answer stated a promotion without returned promotion data.",
    )

    reject_if_unconfirmed(
        "hotel_policies",
        (
            r"\b(?:check[- ]?in|check[- ]?out)\s+(?:is|starts|begins|at)\b|"
            r"\b(?:cancellation|cancellation fee|children policy|pets? policy|prepayment)\s+(?:is|are|requires?|required|allows?|allowed|free|charged)\b|"
            r"\b(?:pets?|children)\s+(?:are|aren't|are not)\s+allowed\b|"
            r"تسجيل الوصول.{0,25}(?:الساعة|يبدأ)|تسجيل المغادرة.{0,25}(?:الساعة|يبدأ)|"
            r"سياسة الإلغاء.{0,25}(?:مجانية|تتطلب)|رسوم الإلغاء|سياسة الأطفال.{0,25}(?:تسمح|لا تسمح)|الدفع المسبق.{0,20}(?:مطلوب|غير مطلوب)",
        ),
        "The answer stated a hotel policy without verified policy data.",
    )

    feature_aliases = {
        "private pool": (
            "private pool",
            "private swimming pool",
            "مسبح خاص",
            "حمام سباحة خاص",
        ),
        "pool": (
            "pool",
            "swimming pool",
            "مسبح",
            "حمام سباحة",
        ),
        "beach": (
            "beach",
            "شاطئ",
            "الشاطئ",
            "شاطئ خاص",
        ),
        "restaurant": (
            "restaurant",
            "مطعم",
            "مطاعم",
        ),
        "spa": (
            "spa",
            "سبا",
        ),
        "gym": (
            "gym",
            "fitness center",
            "جيم",
            "صالة رياضية",
        ),
        "parking": (
            "parking",
            "موقف سيارات",
            "جراج",
        ),
        "kids club": (
            "kids club",
            "نادي الأطفال",
            "نادي الاطفال",
        ),
    }

    room_feature_rooms: dict[str, set[str]] = {}

    for room in facts.get("room_catalog", {}).get("items", []):
        for record in room.get("verified_features", []):
            name = str(record.get("name", "")).casefold()

            if name:
                room_feature_rooms.setdefault(name, set()).add(
                    str(room.get("name", ""))
                )

    hotel_facility_records = facts.get(
        "hotel_facilities",
        {},
    ).get("items", [])

    room_feature_query = facts.get("room_feature_query", {})

    no_confirmed_feature_match = (
        room_feature_query.get("status") == "no_confirmed_matches"
    )

    record_qualified_no_match = re.compile(
        r"\b(?:no matching records?|no room records|not listed in (?:the )?(?:database|records)|"
        r"the (?:database|records|current listings?) (?:do not|don't) confirm)\b|"
        r"(?:في (?:قوائم|(?:ال)?سجلات|قاعدة بيانات)|حسب (?:السجلات|البيانات)|لا توجد غرف.{0,45}في (?:قوائم|(?:ال)?سجلات))",
        re.IGNORECASE,
    )

    facility_assertion = re.compile(
        r"\b(?:has|have|offers?|includes?|features?|provides?|is|are|there is|there are|"
        r"does not have|doesn't have|do not have|don't have|with|enjoy|featuring|access to)\b|"
        r"يوجد|توجد|يحتوي|يشمل|فيه|عنده|تضم|به|متوفر|متاحة|لا توجد غرف|لا يوجد غرف",
        re.IGNORECASE,
    )

    for canonical, aliases in feature_aliases.items():
        for sentence in re.split(r"(?<=[.!?؟])\s+|\n+", answer):
            lowered = sentence.casefold()

            if not any(alias.casefold() in lowered for alias in aliases):
                continue

            if unknown_phrases.search(sentence):
                continue

            if (
                no_confirmed_feature_match
                and record_qualified_no_match.search(sentence)
            ):
                continue

            supported_by_hotel = any(
                facility.get("is_available") is True
                and any(
                    alias.casefold() in str(
                        facility.get("name", "")
                    ).casefold()
                    for alias in aliases
                )
                for facility in hotel_facility_records
            )

            supported_room_names = set()

            for feature_name, room_names in room_feature_rooms.items():
                if any(
                    alias.casefold() in feature_name
                    for alias in aliases
                ):
                    supported_room_names.update(room_names)

            catalog_room_names = [
                str(room.get("name") or "")
                for room in facts.get("room_catalog", {}).get("items", [])
                if room.get("name")
            ]

            named_rooms_in_sentence = [
                name
                for name in catalog_room_names
                if name
                and _normalize_match_text(name)
                in _normalize_match_text(sentence)
            ]

            supported_for_named_room = any(
                name
                and _normalize_match_text(name)
                in _normalize_match_text(sentence)
                for name in supported_room_names
            )

            # Descriptive RAG support.
            # A room-specific claim requires the same room name in the passage.
            if named_rooms_in_sentence:
                supported_by_rag = any(
                    _rag_supports_descriptive_feature(
                        facts,
                        context,
                        aliases,
                        required_room_name=room_name,
                    )
                    for room_name in named_rooms_in_sentence
                )
            else:
                supported_by_rag = _rag_supports_descriptive_feature(
                    facts,
                    context,
                    aliases,
                    required_room_name=None,
                )

            claim_is_supported = bool(
                supported_by_hotel
                or supported_for_named_room
                or supported_by_rag
            )

            if (
                not claim_is_supported
                and facility_assertion.search(sentence)
            ):
                raise GroundedResponseValidationError(
                    f"The answer asserted an unverified facility or room feature: {canonical}."
                )

            # Do not strengthen a feature label with qualities absent from SQL
            # and matching RAG text.
            if re.search(
                r"\b(?:direct|directly|heated|private|indoor|outdoor|rooftop|unlimited|free)\b|مباشر|مباشرة|مدفأ|داخلي|خارجي|مجاني",
                sentence,
                re.IGNORECASE,
            ):
                source_text = json.dumps(
                    [
                        room.get("verified_features", [])
                        + [room.get("verified_details", {})]
                        for room in facts.get("room_catalog", {}).get("items", [])
                    ]
                    + list(hotel_facility_records),
                    ensure_ascii=False,
                ).casefold()

                if named_rooms_in_sentence:
                    for room_name in named_rooms_in_sentence:
                        source_text += "\n" + _rag_source_text_for_scope(
                            facts,
                            context,
                            required_room_name=room_name,
                        )
                else:
                    source_text += "\n" + _rag_source_text_for_scope(
                        facts,
                        context,
                        required_room_name=None,
                    )

                modifiers = re.findall(
                    r"\b(?:direct|directly|heated|private|indoor|outdoor|rooftop|unlimited|free)\b|مباشر|مباشرة|مدفأ|داخلي|خارجي|مجاني",
                    sentence,
                    flags=re.IGNORECASE,
                )

                modifier_equivalents = {
                    "مباشر": ("direct",),
                    "مباشرة": ("direct",),
                    "مدفأ": ("heated",),
                    "داخلي": ("indoor",),
                    "خارجي": ("outdoor",),
                    "مجاني": ("free",),
                }

                for modifier in modifiers:
                    equivalents = modifier_equivalents.get(
                        modifier.casefold(),
                        (),
                    )

                    if (
                        modifier.casefold()
                        in {"direct", "directly", "مباشر", "مباشرة"}
                        and re.search(
                            r"\bdirect or designated\b",
                            source_text,
                        )
                    ):
                        raise GroundedResponseValidationError(
                            "The database feature allows alternative access types and does not confirm direct access specifically."
                        )

                    if (
                        modifier.casefold() not in source_text
                        and not any(
                            alias in source_text
                            for alias in equivalents
                        )
                    ):
                        raise GroundedResponseValidationError(
                            f"The answer added an unverified feature qualifier: {modifier}."
                        )
