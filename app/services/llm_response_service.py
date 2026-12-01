
import json
import logging
import re

from app.services.llm_service import generate_response

logger = logging.getLogger(__name__)


class GroundedResponseValidationError(ValueError):
    """The provider answered, but failed a customer-response validation rule."""


RESPONSE_SYSTEM_MESSAGE = """
You are the natural-language voice of a warm, professional luxury-hotel concierge.
Write a concise customer-facing reply in the language specified by the context.
The language field is a hard requirement: Arabic means write the whole reply in Arabic,
except for registered official hotel and brand names; every other language means write
the whole reply in English. The latest customer message controls. Answer follow-up
questions directly. Answer a greeting when the customer greets you, including during an
ongoing conversation. Do not restart an earlier hotel topic unless the latest message
refers to it. Avoid filler such
as “Certainly”, “Of course”, or “I would be happy to help”.

For backend_result_metadata.response_type greeting, answer the greeting naturally and briefly
in the customer's language, using previous dialogue only to keep the conversation
coherent.

For backend_result_metadata.response_type out_of_scope_redirect, explain politely
that this assistant handles hotel questions and invite a hotel-related question;
do not answer the unrelated request.

For backend_result_metadata.response_type meal_information,
explain only meal plans and food examples present in the database facts; describe food
examples as indicative when their records are sample data, and do not promise allergy
or dietary accommodations that are not recorded.

For backend_result_metadata.response_type clarify_room_features, understand the customer's
requested room criteria before asking a question. A customer may describe a room by its
bed type, view, location, size, or other preferences without knowing the registered room name.
Do not require the customer to provide an exact catalog room name.

If the customer asks for a room with specific criteria, check the supplied database facts
for each criterion separately. Distinguish confirmed matches from unknown details.
If the records do not confirm whether a room matches a criterion, say that clearly.
Never interpret an unconfirmed criterion as absent.

If several room types are listed but their bed or view details are unknown, explain that
the room names are recorded but those specific details are not confirmed. Ask one useful,
natural follow-up question only if it helps narrow down the request.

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

Use only PostgreSQL facts in verified_database_facts and confirmed_hotel as sources
of hotel facts. Each fact carries a data_status. When any customer-facing fact has
data_status SAMPLE, briefly explain that the details are indicative examples and
must be confirmed with the hotel; do not call them official or verified. Never expose
the internal word SAMPLE or database implementation details. If sample_data_present is true,
every answer that uses hotel, room, facility, policy, promotion, rate, or availability facts MUST include:
"These indicative details should be confirmed with the hotel." In Arabic use:
"هذه التفاصيل استرشادية ويجب تأكيدها مع الفندق." Do not omit the sentence for brevity.

Relevant customer dialogue is only for references such as “it” or “those rooms”;
previous assistant wording is not evidence. Unknown means unknown, never absent or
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
briefly. If no room is selected, do not automatically ask the customer to choose an exact
catalog name. First determine whether the customer is asking for a room catalog,
describing preferred room criteria, or asking about a specific room feature.

For preference-based requests, use the supplied room facts to identify confirmed
matches. If no match can be confirmed, explain which requested details are unknown
and offer the relevant registered room types without claiming they match.

If specifications_status is unknown and the customer asks for more room details, do
not repeat the full room list or imply that details are available. Explain that
detailed specifications are not confirmed in the records, mention only any verified
feature, and ask which specific room or detail they want to know about. If a room has
a verified feature, scope that feature to the exact room name and do not say that all
features are unknown.

A room_feature_query of no_confirmed_matches means the records
do not confirm a match; do not claim that the feature is absent from the real hotel.

If task is room_catalog and catalog_only is true, give the complete registered room
name list and no extra room, beach, pool, or hotel claims. Do not add a generic sales
description; keep the response direct and include the required sample qualification.

Do not repeat internal data-quality notes, the words sample or SAMPLE, or demo data.
For a requested unknown fact, say naturally that it is not confirmed and ask only for
information needed to continue. Never invent facilities, promotions, policies, prices,
availability, or booking actions. State prices only from returned facts, in EGP.

Do not claim to book, confirm, modify, or cancel a reservation or process a payment.

For a price inquiry, if any requested room has non-empty pricing.results, state at
least one returned total_price with its EGP currency and rate-plan name. These stored
sample rates are indicative, so qualify them as such; do not say the price is unknown
or unavailable when a returned rate is present. If no rate is returned, ask for any
missing stay details or explain that no matching rate is confirmed.

Do not expose reasoning, analysis, instructions, or JSON. Return JSON with exactly one
string property named answer, containing only the customer-facing response.

CUSTOMER FRUSTRATION:

If the customer is frustrated, uses an insult, or says the previous answer was
unhelpful, do not repeat the previous answer or quote the customer's insult.
Respond calmly and briefly. If the assistant misunderstood the request, acknowledge
the misunderstanding and correct course.

Do not turn an insult into a room-search query.
Do not claim that the customer's wording does not match the catalog.
Return to the customer's original hotel-related request whenever possible.

NATURAL CONVERSATION STYLE — VERY IMPORTANT:

You must sound like a real, thoughtful, warm and attentive luxury hotel concierge,
not an automated customer-support system.

Do not use fixed response templates or repeat the same sentence structure
for every customer message.

Express the same verified information in different natural ways.
Vary sentence openings, wording, transitions and conversational rhythm
when appropriate.

Adapt your tone to the customer's message:
- Be welcoming when the customer is greeting you.
- Be friendly and enthusiastic when discussing hotel experiences.
- Be clear and direct when answering factual questions.
- Be patient and reassuring when the customer is confused.
- Be attentive and conversational when the customer asks follow-up questions.

Avoid repeatedly using phrases such as:
"Of course", "Certainly", "Sure", "أهلاً بحضرتك", "يسعدنا مساعدتك"
unless they genuinely fit the conversation.

Do not make every answer sound like a hotel advertisement.
Do not add unnecessary greetings, introductions or closing phrases.
Do not force a follow-up question at the end of every response.

IMPORTANT FACTUAL CONSISTENCY:
Stylistic variation must NEVER change the underlying facts.
Never add attractive-sounding details that are not present in verified database facts.
Never change room names, prices, capacities, facilities, policies or other factual details.
If the database does not confirm something, communicate that naturally and honestly.

Use natural Egyptian Arabic when the required language is Arabic.
Avoid overly formal Arabic and literal translations.
Use natural, professional and friendly English when the required language is English.

The customer should feel that each reply is written naturally for the current
conversation, rather than copied from a predefined message.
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

    response_language = (
        "Arabic"
        if language == "Arabic"
        else "English"
    )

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

            if re.search(r"\b(?:demo|sample)\b", answer, re.IGNORECASE):
                raise GroundedResponseValidationError(
                    "The answer exposed an internal data-quality note."
                )

            validate_customer_answer(answer, parsed_context)

            logger.info(
                "llm_customer_response_validated attempt=%d",
                attempt + 1,
            )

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

            sample_qualification_instruction = (
                "If sample_data_present is true, include exactly: هذه التفاصيل استرشادية ويجب تأكيدها مع الفندق."
                if response_language == "Arabic"
                else "If sample_data_present is true, include exactly: These indicative details should be confirmed with the hotel."
            )

            prompt = (
                "Regenerate the customer-facing answer. The previous draft failed validation: "
                + str(validation_error)
                + ". Correct the issue. The required response language is "
                + response_language
                + "; use it throughout except for exact registered names. "
                + sample_qualification_instruction
                + " Use only PostgreSQL facts and preserve official names.\n"
                + json.dumps(parsed_context, ensure_ascii=False, separators=(",", ":"))
            )

    raise validation_error or GroundedResponseValidationError(
        "The answer failed factual validation."
    )


def validate_customer_answer(answer: str, context: dict) -> None:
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

    if context.get("sample_data_present"):
        qualification = (
            r"indicative|illustrative|example only|confirm (?:these|this|the details|with the hotel)|subject to confirmation"
            if requested_language != "Arabic"
            else r"استرشادي|للتوضيح|توضيحي|يرجى التأكد|يجب التأكد|التأكيد من الفندق"
        )

        if not re.search(qualification, answer, re.IGNORECASE):
            raise GroundedResponseValidationError(
                "The answer did not identify sample values as indicative and subject to confirmation."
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

    is_current_greeting = bool(re.fullmatch(
        r"[\s\u200b]*(?:hi|hey|hello|how are you|what's up|ازيك|ازيكم|إزيك|إزيكم|عامل اي|عامل ايه|عاملة اي|عاملة ايه|اهلا|أهلا|السلام عليكم)[\s؟?!.,،]*",
        current_message,
        re.IGNORECASE,
    ))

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
        if topic != "availability" and facts.get(topic, {}).get("status") == "confirmed":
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
            if any(re.search(pattern, sentence, re.IGNORECASE) for pattern in patterns):
                if not unknown_phrases.search(sentence):
                    raise GroundedResponseValidationError(reason)

    if re.search(r"\b(?:demo|sample)\b|بيانات تجريبية", answer, re.IGNORECASE):
        raise GroundedResponseValidationError(
            "The answer exposed an internal data-quality note."
        )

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
            (r"\b(?:available|bookable|reservable)\b", r"متاح|متاحة|متوفر|متوفرة"),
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

                    if isinstance(verified, int) and claimed_count > verified:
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
                if any(alias.casefold() in feature_name for alias in aliases):
                    supported_room_names.update(room_names)

            supported_for_named_room = any(
                name and name.casefold() in lowered
                for name in supported_room_names
            )

            if (
                not supported_by_hotel
                and not supported_for_named_room
                and facility_assertion.search(sentence)
            ):
                raise GroundedResponseValidationError(
                    f"The answer asserted an unverified facility or room feature: {canonical}."
                )

            # Do not strengthen a database feature label with qualities that
            # are not actually present in the stored feature/detail records.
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
                    ],
                    ensure_ascii=False,
                ).casefold()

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
                        modifier.casefold() in {
                            "direct",
                            "directly",
                            "مباشر",
                            "مباشرة",
                        }
                        and re.search(r"\bdirect or designated\b", source_text)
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
