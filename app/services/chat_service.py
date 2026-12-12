
import re
import logging
from time import perf_counter

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from app.database.models import RatePlan, RoomType

from app.services.conversation_service import (
    create_conversation,
    get_active_conversation,
)

from app.services.chat_message_service import (
    save_message,
    get_conversation_messages,
)

from app.services.chat_guard_service import (
    classify_customer_message,
)

from app.services.hotel_service import (
    get_all_hotels,
    get_hotel_by_id,
    get_hotel_information,
    get_hotels_by_city,
)
from app.services.hotel_content_service import (
    get_hotel_policies,
    get_hotel_restaurants,
    search_hotel_faqs,
)

from app.services.hotel_facility_service import (
    get_hotel_facilities_by_name,
)

from app.services.room_service import (
    get_room_types_by_hotel,
    get_room_types_by_city,
    search_room_types_by_requirements,
)


from app.services.booking_context_service import (
    get_booking_context,
    update_booking_context,
)

from app.services.promotion_service import get_hotel_promotions

from app.services.llm_context_service import build_customer_response_context
from app.services.fuzzy_matching_service import (
    DUPLEX_ALIASES,
    FUZZY_CLARIFY_THRESHOLD,
    HOSPITALITY_ALIASES,
    MatchDecision,
    match_aliases,
    normalize_search_text,
    rank_entities,
)

from app.services.llm_response_service import (
    generate_customer_response,
    GroundedResponseValidationError,
    customer_safe_fallback,
)
from app.services.conversation_understanding import (
    RoomRequirements,
    bed_text,
    view_text,
    describe_requirements,
    detect_social_act,
    difference_text,
    _expresses_solo_occupancy,
    fold,
    format_room_match_reply,
    is_arabic,
    is_room_feature_question,
    is_room_spec_request,
    looks_like_arabizi,
    mentions_room,
    parse_recommendation_preferences,
    parse_room_requirements,
    resolve_ordinal,
    room_capacity,
    search_rooms_by_requirements,
)
from app.services.humanizer_service import polish_reply, social_reply
from app.services.llm_service import llm_reply_mode
from app.services.agent_service import run_agent
from app.services.rag_service import retrieve_evidence
from app.services.feature_glossary_service import FEATURE_AR_BY_NAME, load_glossary, maybe_explain_features
from app.services.arabic_names import arabic_room_name, bilingual_room_name
from app.services.customer_localization_service import (
    localize_catalog_term,
    unknown_arabic_record,
)
from app.services.hotel_operations_service import (
    format_booking_guidance,
    format_contact_reply,
    format_hotel_overview,
    format_location_reply,
    detect_meal_focus,
    format_meal_offerings_reply,
    format_meal_plans_reply,
    get_meal_offerings,
    format_policy_reply,
    format_promotions_reply,
    format_restaurants_reply,
    format_room_total_sentence,
    format_transport_overview,
    format_transport_reply,
    get_hotel_airports,
    has_displayable_transfer_options,
    detect_transport_vehicle_type,
    is_hotel_location_request,
    resolve_transport_selection,
    get_hotel_meal_plans,
    get_standard_meal_plan_types,
    format_standard_meal_plan_types,
    get_room_inventory,
    room_counts_by_type,
)


logger = logging.getLogger(__name__)


def is_standard_meal_plan_catalog_request(message: str) -> bool:
    """Match general questions about meal-plan categories, excluding hotel availability."""
    text = normalize_search_text(message or "")
    has_meal = any(token in text for token in ("meal plan", "meal plans", "meal-plan", "انواع الوجبات", "انواع خطط الوجبات", "خطط الوجبات"))
    asks_types = any(token in text for token in ("types", "type", "انواع", "ايه", "ما هي", "ماهي"))
    availability = any(token in text for token in ("available", "availability", "متاح", "متاحة", "موجود", "موجودة"))
    return has_meal and asks_types and not availability


# =========================================================
# 1. Hotel names and aliases
# =========================================================

def _unaccent(value: str) -> str:
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFKD", value) if not unicodedata.combining(ch))


HOTEL_NAME_ALIASES = {
    "rixos premium magawish suites & villas": [
        "ماجاويش", "مجاويش", "ماجاوش", "مجاوش", "ريكسوس ماجاويش", "ريكسوس مجاويش", "ريكسوس الغردقة", "ريكسوس غردقة",
        "magawish", "rixos magawish", "rixos hurghada",
    ],
    "rixos premium alamein": [
        "ريكسوس بريميوم العلمين", "بريميوم العلمين", "العلمين الجديدة ريكسوس", "rixos premium alamein", "premium alamein",
    ],
    "rixos alamein": [
        "ريكسوس العلمين", "rixos alamein",
    ],    "rixos premium seagate": [
        "سيجيت", "سي جيت", "سيجيت بريميوم", "سي جيت بريميوم", "سيغيت",
        "seagate", "rixos seagate", "seagate rixos", "seagate premium",
    ],
    "rixos radamis sharm el sheikh": [
        "راداميس", "ريكسوس راداميس", "radamis sharm", "rixos radamis",
    ],
    "club prive by rixos sharm el sheikh": [
        "كلوب بريفيه", "كلوب بريف", "club prive rixos", "club prive sharm",
    ],
    "rixos montaza alexandria": [
        "ريكسوس منتزه",
        "ريكسوس المنتزه",
        "ريكسوس منتزه اسكندرية",
        "ريكسوس المنتزه اسكندرية",
        "ريكسوس الاسكندرية",
        "ريكسوس اسكندرية",
        "فندق ريكسوس منتزه",
        "فندق ريكسوس المنتزه",
        "فندق ريكسوس الاسكندرية",
        "فندق ريكسوس اسكندرية",
        "rixos montaza",
        "rixos montaza alexandria",
        "rixos montazah",
        "rixos alexandria",
    ],

    "rixos sharm el sheikh": [
        "ريكسوس شرم الشيخ",
        "فندق ريكسوس شرم الشيخ",
        "rixos sharm el sheikh",
        "rixos sharm elsheikh",
        "rixos sharm el-sheikh",
    ],
}

HOTEL_NAME_ALIASES = {_unaccent(key): value for key, value in HOTEL_NAME_ALIASES.items()}
HOTEL_NAME_ALIASES["club prive by rixos sharm el sheikh"] = sorted(
    set(HOTEL_NAME_ALIASES.get("club prive by rixos sharm el sheikh", []) + [
        "كلوب بريفيه باي ريكسوس شرم الشيخ", "كلوب بريفيه شرم الشيخ", "كلوب بريفيه", "كلوب بريف", "club prive",
    ]), key=len, reverse=True,
)


HOTEL_DISPLAY_NAMES_AR = {
    "rixos montaza alexandria": "ريكسوس المنتزه الإسكندرية",
    "rixos premium alamein": "ريكسوس بريميوم العلمين الجديدة",
    "rixos premium seagate": "ريكسوس بريميوم سيجيت",
    "rixos premium magawish suites & villas": "ريكسوس بريميوم مجاويش سويتس آند فيلاس",
    "rixos premium magawish suites and villas": "ريكسوس بريميوم مجاويش سويتس آند فيلاس",
    "rixos premium magawish suites villas": "ريكسوس بريميوم مجاويش سويتس آند فيلاس",
    "rixos radamis sharm el sheikh": "ريكسوس راداميس شرم الشيخ",
    "rixos sharm el sheikh": "ريكسوس شرم الشيخ",
    "club prive by rixos sharm el sheikh": "كلوب بريفيه باي ريكسوس شرم الشيخ",
    "club privé by rixos sharm el sheikh": "كلوب بريفيه باي ريكسوس شرم الشيخ",
    "rixos alamein": "ريكسوس العلمين",
}


CITY_ALIASES = {
    "alexandria": [
        "اسكندرية",
        "الاسكندرية",
        "الإسكندرية",
        "اسكندلرية",
        "اسكندرية",
        "الاسكندريه",
        "alexandria",
    ],
    "sharm el sheikh": [
        "شرم الشيخ",
        "شرم",
        "sharm el sheikh",
        "sharm",
    ],
    "hurghada": [
        "الغردقة",
        "الغردقه",
        "hurghada",
    ],
    "cairo": [
        "القاهرة",
        "القاهره",
        "cairo",
    ],
    "mars alam": [
        "مرسى علم",
        "مرسي علم",
        "مرسى العلم",
        "مرسي العلم",
        "marsa alam",
        "mars alam",
    ],
    "marsa alam": [
        "مرسى علم",
        "مرسي علم",
        "مرسى العلم",
        "مرسي العلم",
        "mars alam",
        "marsa alam",
    ],
    "alamein": [
        "العلمين",
        "alamein",
    ],
    "new alamein": [
        "العلمين الجديدة",
        "العلمين الجديده",
        "new alamein",
    ],
}


def is_standalone_greeting(message: str) -> bool:
    """Keep a casual greeting from inheriting the previous hotel task."""
    text = normalize_text(message).strip(" ؟?!.,،")
    text = re.sub(r"^(?:ايه العبط ده|ايه الكلام ده|ايه ده|مش فاهم|مش فاهمة)\s+", "", text)
    return bool(re.fullmatch(
        r"(?:ازيك|ازيكم|عامل اي|عامل ايه|عامله اي|عامله ايه|عامل إيه|عاملة اي|عاملة ايه|عاملة إيه|اهلا|اهلا وسهلا|السلام عليكم|صباح الخير|مساء الخير|"
        r"إزيك|إزيكم|hello|hi|hey|good morning|good evening)", text
    ))


def is_hotel_count_request(message: str) -> bool:
    text = normalize_text(message)
    return bool(re.search(
        r"كم\s+(?:عدد\s+)?(?:فروع|فنادق|الفروع|الفنادق)|عدد\s+(?:فروع|فنادق)|"
        r"how\s+many\s+(?:rixos\s+)?(?:branches|hotels|properties)", text
    ))


def is_booking_intent(message: str) -> bool:
    """"I want to book" without dates/prices: the bot guides, it never claims to book."""
    text = normalize_text(message)
    return bool(re.search(
        r"(?:عايز|عاوز|عايزه|محتاج|نفسي|اريد|ابغى|حابب|ممكن|اقدر|ازاي)\s+(?:ا)?(?:احجز|حجز|اعمل\s+حجز)|"
        r"\b(?:احجز|حجز)\b|\b(?:i\s+(?:want|would\s+like|need)\s+to\s+book|book\s+(?:a|me)|make\s+a\s+(?:booking|reservation)|reserve)\b",
        text,
    )) and not re.search(r"سعر|بكام|price|how\s+much|عروض|offers?", text)


def is_meal_information_request(message: str) -> bool:
    text = normalize_text(message)
    return bool(re.search(
        r"نوع\s+(?:ال)?وجبات|انواع\s+(?:ال)?وجبات|خطط\s+(?:ال)?وجبات|"
        r"الوجبات\s+(?:المتاحة|الموجودة|عندكم)|(?:ايه|ما)\s+(?:هي\s+)?الوجبات|"
        r"وجبات\s+(?:الفطار|الإفطار|الغدا|الغداء|العشا|العشاء)|meal\s+plans?|types?\s+of\s+meals?|what\s+meals?|"
        r"(?:ال)?وجبات|(?:ال)?اكل|half\s+board|full\s+board|all\s+inclusive|نص\s+اقامه|اقامه\s+كامله|شامل\s+كل|"
        r"(?:is|are)\s+(?:breakfast|dinner|lunch|food)\s+included|vegetarian|vegan|halal|gluten|نباتي|حلال|حساسيه|"
        r"meal\s+times?|breakfast\s+(?:time|hours)|مواعيد\s+(?:ال)?(?:فطار|وجبات|اكل)",
        text,
    ))


def is_hotel_features_followup(message: str) -> bool:
    """Recognize a short question about the active hotel's distinguishing features."""
    # A room noun plus a feature/specification/comparison term is unambiguously
    # about room types. Never let the broader hotel feature matcher capture it.
    if is_room_feature_question(message):
        return False
    text = normalize_text(message)
    return bool(re.search(
        r"\b(?:what\s+(?:are|makes)\s+(?:its|the)\s+(?:features|advantages)|"
        r"what\s+makes\s+it\s+special|tell\s+me\s+about\s+it|describe\s+the\s+hotel)\b|"
        r"مميزات(?:ه|ها|هم)?|ميزات(?:ه|ها|هم)?|اللي\s+بيميز(?:ه|ها)?|"
        r"مميزات\s+(?:الفندق|الفرع)|ميزات\s+(?:الفندق|الفرع)",
        text,
    ))


def is_room_feature_followup(message: str) -> bool:
    """Recognize room amenity/spec questions that commonly omit the room noun."""
    text = normalize_text(message)
    return bool(re.search(
        r"\b(?:coffee\s*machine|tea\s*(?:and|&)\s*coffee|bathtub|bath\s*tub|pool|swim\w*|"
        r"walk\s*in\s*shower|shower|balcony|terrace|view|wheelchair|accessible|"
        r"baby\s*cot|crib|room\s*size|how\s*big|how\s*many\s*(?:guests|people)|capacity)\b|"
        r"ماكين(?:ة|ه)\s*(?:القهوة|قهوه)|قهوة|بانيو|مسبح|حمام\s+سباحه|حوض\s+(?:استحمام|الاستحمام)|"
        r"دش|بلكونة|شرفة|اطلالة|إطلالة|بحر|جنينة|حديقة|كرسي\s+متحرك|"
        r"سرير\s+(?:أطفال|اطفال|طفل|رضيع)|مساح(?:تها|ته)|تسع\s+(?:كام|كم)|"
        r"تستوعب|تسع\s+(?:فرد|أفراد|افراد)",
        text,
    ))


def is_solo_room_recommendation_request(message: str) -> bool:
    text = normalize_text(message)
    asks_best = bool(re.search(r"احسن|أحسن|أفضل|افضل|أرشح|ارشح|recommend|best", text))
    asks_solo = bool(re.search(r"\b(?:alone|by myself|solo|one person|single guest)\b|لوحدي|لوحدى|شخص واحد|لوحده", text))
    return asks_best and asks_solo


def is_room_recommendation_request(message: str) -> bool:
    """Distinguish a request to choose a room from a request to list room types."""
    text = normalize_text(message)
    asks_best = bool(re.search(
        r"\b(?:best|better|recommend|recommended|widest|largest|spacious|nicest|prettiest)\b|"
        r"\u0627\u0641\u0636\u0644|\u0623\u0641\u0636\u0644|\u0627\u062d\u0633\u0646|\u0623\u062d\u0633\u0646|"
        r"\u0627\u0631\u0634\u062d|\u0631\u0634\u062d|\u0627\u0648\u0633\u0639|\u0623\u0648\u0633\u0639|"
        r"\u0648\u0627\u0633\u0639\u0629|\u0627\u0643\u0628\u0631|\u0623\u0643\u0628\u0631|"
        r"\u0627\u062d\u0644\u0649|\u0623\u062d\u0644\u0649|\u062d\u0644\u0648\u0629",
        text,
    ))
    asks_room = bool(re.search(
        r"\b(?:room|suite|villa|bungalow|accommodation)\b|"
        r"\u063a\u0631\u0641\u0629|\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627|"
        r"\u0627\u0648\u0636\u0629|\u0627\u0648\u0636\u0647|\u0627\u0648\u0636",
        text,
    ))
    preference = bool(re.search(
        r"\u0639\u0627\u0626\u0644|\u0627\u0633\u0631\u0629|\u0627\u0633\u0631\u0647|"
        r"\u0627\u0637\u0644\u0627\u0644|\u0627\u0637\u0644\u0627\u0644\u0629|\u0628\u062d\u0631|"
        r"\u062c\u0646\u064a\u0646\u0629|\u062d\u062f\u064a\u0642\u0629|\u0645\u0633\u0627\u062d\u0629|"
        r"\u0645\u0633\u0628\u062d|\u062a\u0631\u0627\u0633|\u0628\u0644\u0643\u0648\u0646\u0629|"
        r"\u0628\u0627\u0646\u064a\u0648|\u0642\u0647\u0648\u0629|\u0647\u0627\u062f\u064a\u0629|\u0632\u062d\u0645\u0629",
        text,
    ))
    people_request = parse_room_requirements(message).guests is not None
    return (asks_best and asks_room) or ((preference or people_request) and asks_room)


def is_room_recommendation_followup(message: str, booking_context: dict | None) -> bool:
    if (booking_context or {}).get("current_topic") not in {
        "room_recommendation", "room_spec_search",
    }:
        return False

    normalized = normalize_text(message)
    criteria_followup = (
        not parse_room_requirements(message).is_empty()
        and (
            is_spec_followup(message)
            or bool(re.match(r"^(?:لا\s+)?(?:طب\s+)?خلي(?:ها|هم)\b", normalized))
        )
    )

    return bool(re.search(
        r"balcon|terrace|view|bath|tub|bathtub|shower|coffee|espresso|pool|living|kitchen|quiet|"
        r"\u0628\u0644\u0643\u0648\u0646\u0629|\u0634\u0631\u0641\u0629|\u062a\u0631\u0627\u0633|"
        r"\u0627\u0637\u0644\u0627\u0644|\u0628\u062d\u0631|\u062c\u0646\u064a\u0646\u0629|\u062d\u062f\u064a\u0642\u0629|"
        r"\u0628\u0627\u0646\u064a\u0648|\u062f\u0634|\u0642\u0647\u0648\u0629|\u0645\u0633\u0628\u062d|"
        r"\u0647\u0627\u062f\u064a\u0629|\u0632\u062d\u0645\u0629|\u0645\u0639\u064a\u0634\u0629|\u0645\u0637\u0628\u062e|"
        r"\u062e\u0644\u064a\u0647\u0627\s+\u0641\u064a|\u062e\u0644\u064a\u0647\u0645\s+\u0641\u064a|"
        r"\u0645\u062f\u064a\u0646\u0629\s+(?:\u062a\u0627\u0646\u064a\u0629|\u0627\u062e\u0631\u0649)|"
        r"change\s+city|another\s+city|switch\s+city",
        normalized,
    )) or criteria_followup


def _room_recommendation_reply_preserves_facts(
    reply: str,
    fallback: str,
    rooms: list,
    language: str,
) -> bool:
    """Accept model prose only when it keeps the scored order and recorded room facts."""
    if not reply or not rooms:
        return False
    lowered = reply.casefold()
    positions = []
    for room in rooms:
        names = [
            str(getattr(room, "name", "") or ""),
            str(getattr(room, "name_ar", "") or ""),
            bilingual_room_name(room.name, language),
        ]
        matches = [lowered.find(name.casefold()) for name in names if name and lowered.find(name.casefold()) >= 0]
        if not matches:
            return False
        positions.append(min(matches))
    if positions != sorted(positions):
        return False

    normalized_reply = fold(reply)
    normalized_fallback = fold(fallback)
    for field in (
        "has_balcony", "has_terrace", "has_private_pool", "has_living_area",
        "has_dining_area", "has_kitchenette",
    ):
        label = field.removeprefix("has_").replace("_", " ")
        if label in normalized_reply and label not in normalized_fallback:
            if not any(getattr(room, field, None) is True for room in rooms):
                return False
    # Feature names and specifications are data-derived; reject a feature term
    # the model introduces when none of the compared rooms records it.
    if "private pool" in normalized_reply and "private pool" not in normalized_fallback:
        if not any(_room_has_private_pool(room) for room in rooms):
            return False
    if re.search(r"\b(?:sea|ocean|beach)\b", normalized_reply) and not re.search(r"\b(?:sea|ocean|beach)\b", normalized_fallback):
        if not any("sea" in fold(getattr(room, "view_type", "")) or "beach" in fold(getattr(room, "view_type", "")) for room in rooms):
            return False
    if re.search(r"\b(?:family|families|kids|children)\b", normalized_reply) and not re.search(r"\b(?:family|families|kids|children)\b", normalized_fallback):
        if not any(
            (room_capacity(room) or 0) >= 4
            or bool(getattr(room, "family_features", None))
            or "family" in fold(getattr(room, "room_category", ""))
            for room in rooms
        ):
            return False
    return True


async def _room_recommendation_reply(db: Session, hotel, rooms: list, message: str, language: str,
                                     conversation_id: str | None, conversation_context: list[dict] | None) -> str:
    """Rank only this hotel's recorded room rows; never use price as a quality proxy."""
    arabic = language == "Arabic"
    saved_context = get_booking_context(db, conversation_id) if conversation_id else {}
    req = parse_room_requirements(message)
    normalized = normalize_text(message)
    wants_largest = bool(re.search(r"widest|largest|spacious|\u0627\u0648\u0633\u0639|\u0623\u0648\u0633\u0639|\u0648\u0627\u0633\u0639\u0629", normalized))
    wants_view = bool(re.search(r"view|\u0627\u0637\u0644\u0627\u0644|\u0628\u062d\u0631|\u062c\u0646\u064a\u0646\u0629|\u062d\u062f\u064a\u0642\u0629", normalized))
    family = bool(re.search(r"family|\u0639\u0627\u0626\u0644|\u0627\u0633\u0631\u0629|\u0627\u0633\u0631\u0647", normalized))
    wants_private_pool = bool(re.search(r"private pool|\u0645\u0633\u0628\u062d\s*\u062e\u0627\u0635|\u062d\u0645\u0627\u0645\s*\u0633\u0628\u0627\u062d\u0629\s*\u062e\u0627\u0635", normalized))
    wants_balcony = bool(re.search(r"balcon|\u0628\u0644\u0643\u0648\u0646\u0629|\u0634\u0631\u0641\u0629", normalized))
    wants_terrace = bool(re.search(r"terrace|\u062a\u0631\u0627\u0633", normalized))
    wants_bathtub = bool(re.search(r"bathtub|bath\s*tub|\u0628\u0627\u0646\u064a\u0648", normalized))
    wants_coffee = bool(re.search(r"coffee|espresso|\u0642\u0647\u0648\u0629|\u0643\u0627\u0641\u064a", normalized))
    wants_quiet = bool(re.search(r"quiet|quietly|peaceful|\u0647\u0627\u062f\u064a\u0629|\u0647\u062f\u0648\u0621|\u0628\u0639\u064a\u062f\u0629?\s*\u0639\u0646\s*\u0627\u0644\u0632\u062d\u0645\u0629", normalized))
    wants_living_area = bool(re.search(r"living\s*area|\u0645\u0643\u0627\u0646\s*\u0644\u0644\u062c\u0644\u0648\u0633|\u0635\u0627\u0644\u0629\s*\u0645\u0639\u064a\u0634\u0629", normalized))
    wants_kitchenette = bool(re.search(r"kitchen|\u0645\u0637\u0628\u062e", normalized))
    wants_value = bool(re.search(r"value|price\s*(?:vs|versus|against|compared)|\u0642\u064a\u0645\u0629|\u0645\u0642\u0627\u0628\u0644\s*\u0627\u0644\u0633\u0639\u0631|\u0627\u0644\u0633\u0639\u0631\s*\u0645\u0642\u0627\u0628\u0644", normalized))
    if not req.view:
        if re.search(r"\b(?:sea|ocean|beach)\b|\u0628\u062d\u0631|\u0634\u0627\u0637\u0626", normalized):
            req.view = "sea"
        elif re.search(r"\bgarden\b|\u062c\u0646\u064a\u0646\u0629|\u062c\u0646\u064a\u0646\u0647|\u062d\u062f\u064a\u0642\u0629", normalized):
            req.view = "garden"
        elif re.search(r"\bpool\s*view\b|\u0627\u0637\u0644\u0627\u0644\u0629?\s*(?:\u0639\u0644\u0649\s*)?(?:\u0627\u0644)?\u0645\u0633\u0628\u062d", normalized):
            req.view = "pool"
    feature_terms: list[str] = []
    if wants_private_pool:
        feature_terms.append("PRIVATE_POOL")
    if wants_balcony:
        feature_terms.append("BALCONY")
    if wants_terrace:
        feature_terms.append("TERRACE")
    if wants_bathtub:
        feature_terms.append("BATHTUB")
    if wants_coffee:
        feature_terms.append("COFFEE_TEA")
    has_specific_criteria = bool(req.guests or req.bedrooms or req.view or wants_largest or family or feature_terms or wants_value or wants_quiet or wants_living_area or wants_kitchenette)

    saved_room_ids = saved_context.get("last_room_type_ids") or []
    recommendation_followup = is_room_recommendation_followup(message, saved_context)

    # A city change is also a room-recommendation follow-up.
    if (
        saved_context.get("current_topic") in {"room_recommendation", "room_spec_search"}
        and saved_context.get("current_city_id") is not None
        and saved_context.get("current_city_id") != hotel.city_id
    ):
        recommendation_followup = True

    if (
        saved_context.get("current_topic") in {"room_recommendation", "room_spec_search"}
        and saved_context.get("room_requirements")
    ):
        previous_req = RoomRequirements.from_dict(saved_context.get("room_requirements"))
        if previous_req and (not req.is_empty() or recommendation_followup):
            req = req.merged_over(previous_req)
            recommendation_followup = True
    candidates = search_room_types_by_requirements(db, hotel.id, req) if not req.is_empty() else list(rooms)
    if req.guests:
        # Unknown capacity is not proof that a room can host the party.
        candidates = [r for r in candidates if room_capacity(r) is not None and room_capacity(r) >= req.guests]
    if req.bedrooms:
        candidates = [r for r in candidates if r.bedroom_count is not None and r.bedroom_count >= req.bedrooms]
    if req.view:
        view_key = {"sea": ("sea", "ocean"), "garden": ("garden",), "pool": ("pool",)}[req.view]
        candidates = [r for r in candidates if r.view_type and any(k in r.view_type.casefold() for k in view_key)]
    if wants_view and not req.view:
        candidates = [r for r in candidates if r.view_type]
    requested_features = {
        "PRIVATE_POOL": lambda r: _room_has_private_pool(r),
        "BALCONY": lambda r: r.has_balcony is True or any("balcony" in v.casefold() for v in _room_feature_values(r)),
        "TERRACE": lambda r: r.has_terrace is True or any("terrace" in v.casefold() for v in _room_feature_values(r)),
        "BATHTUB": lambda r: any("bathtub" in v.casefold() or "bath tub" in v.casefold() or "\u0628\u0627\u0646\u064a\u0648" in normalize_text(v) for v in _room_feature_values(r)),
        "COFFEE_TEA": lambda r: any(any(token in v.casefold() for token in ("coffee", "espresso", "\u0642\u0647\u0648\u0629")) for v in _room_feature_values(r)),
        "LIVING_AREA": lambda r: r.has_living_area is True or any("living area" in v.casefold() for v in _room_feature_values(r)),
        "KITCHENETTE": lambda r: r.has_kitchenette is True or any("kitchenette" in v.casefold() for v in _room_feature_values(r)),
    }
    for feature_code in feature_terms:
        candidates = [r for r in candidates if requested_features[feature_code](r)]
    if wants_quiet:
        candidates = [r for r in candidates if any("quiet" in v.casefold() or "\u0647\u0627\u062f\u0626" in normalize_text(v) for v in _room_feature_values(r))]
    if wants_living_area:
        candidates = [r for r in candidates if requested_features["LIVING_AREA"](r)]
    if wants_kitchenette:
        candidates = [r for r in candidates if requested_features["KITCHENETTE"](r)]
    if wants_largest:
        candidates = [r for r in candidates if r.room_size_sqm is not None]
    if wants_value:
        candidates = [r for r in candidates if (
            r.base_price is not None
            and r.base_price_data_status == "VERIFIED"
            and r.base_price_currency_code == "EGP"
            and r.base_price_source
            and r.base_price_verified_at is not None
        )]

    # Always recalculate against this hotel's catalog using the accumulated
    # constraints; saved recommendations never override the current filters.

    # When no preference is supplied, rank the full room set by normalized
    # recorded area, occupancy, bedrooms and explicit facility fields.
    if not has_specific_criteria:
        dimensions = [
            lambda r: float(r.room_size_sqm) if r.room_size_sqm is not None else None,
            lambda r: float(room_capacity(r)) if room_capacity(r) is not None else None,
            lambda r: float(r.bedroom_count) if r.bedroom_count is not None else None,
            lambda r: float(sum(getattr(r, key, None) is True for key in ("has_balcony", "has_terrace", "has_private_pool", "has_living_area", "has_kitchenette"))),
        ]
        scores = {r.id: [] for r in rooms}
        for dimension in dimensions:
            values = [(r, dimension(r)) for r in rooms if dimension(r) is not None]
            if not values:
                continue
            low, high = min(v for _, v in values), max(v for _, v in values)
            for room, value in values:
                scores[room.id].append((value - low) / (high - low) if high > low else 0.5)
        ranked = sorted(rooms, key=lambda r: (sum(scores[r.id]) / len(scores[r.id]) if scores[r.id] else -1, r.name), reverse=True)
        examples = ranked[:3]
        if arabic:
            lines = ["?? ???? ???????? ??? ?????? ??????? ?????? ???? ????? ????????? ???????:"]
            for room in examples:
                facts = []
                if room.max_occupancy is not None: facts.append(f"??? ??? {room.max_occupancy} ?????")
                if room.bedroom_count is not None: facts.append(f"{room.bedroom_count} ???? ???")
                if room.room_size_sqm is not None: facts.append(f"{float(room.room_size_sqm):g} ??")
                if room.view_type: facts.append(view_text(room.view_type, True) or room.view_type)
                lines.append(f"? {bilingual_room_name(room.name, language)}" + (": " + "? ".join(facts) if facts else ": ???????? ??? ??????"))
        else:
            lines = ["These are the leading options based on recorded area, capacity, bedrooms and features:"]
            for room in examples:
                facts = []
                if room.max_occupancy is not None: facts.append(f"capacity {room.max_occupancy}")
                if room.bedroom_count is not None: facts.append(f"{room.bedroom_count} bedroom(s)")
                if room.room_size_sqm is not None: facts.append(f"{float(room.room_size_sqm):g} m?")
                if room.view_type: facts.append(room.view_type)
                lines.append(f"? {room.name}" + (": " + ", ".join(facts) if facts else ": details are incomplete"))
        candidates = examples
    elif candidates:
        price_by_id = {}
        if wants_value:
            price_by_id = {r.id: r.base_price for r in candidates}
        def score(room):
            return (
                # Among rooms that satisfy the requested capacity, prefer the
                # smallest sufficient occupancy before any preference scores.
                # Negation works with the descending sort below.
                -max(0, int(room_capacity(room) or 0) - int(req.guests or 0)) if req.guests else 0,
                -float(price_by_id[room.id]) if wants_value and room.id in price_by_id else 0,
                float(room.room_size_sqm or 0) if wants_largest else 0,
                int(bool(req.view and room.view_type and any(k in room.view_type.casefold() for k in {"sea": ("sea", "ocean", "beach"), "garden": ("garden", "park"), "pool": ("pool",)}[req.view]))),
                sum(requested_features[code](room) for code in feature_terms),
                int(bool(family and (room.room_category == "FAMILY" or "family" in room.name.casefold() or room.family_features))),
                int(room.bedroom_count or 0) if family else 0,
                int(bool(room.view_type)) if wants_view else 0,
            )
        candidates.sort(key=lambda r: (score(r), r.name), reverse=True)
        candidates = candidates[:3]
        selected = candidates[0]
        facts = []
        if selected.room_size_sqm is not None: facts.append(f"المساحة المسجلة {float(selected.room_size_sqm):g} م²" if arabic else f"recorded area {float(selected.room_size_sqm):g} m²")
        if room_capacity(selected) is not None: facts.append(f"السعة المسجلة حتى {room_capacity(selected)} أفراد" if arabic else f"recorded capacity up to {room_capacity(selected)} guests")
        if selected.bedroom_count is not None: facts.append(f"{selected.bedroom_count} غرفة نوم" if arabic else f"{selected.bedroom_count} bedroom(s)")
        if selected.view_type: facts.append((view_text(selected.view_type, True) or selected.view_type) if arabic else selected.view_type)
        if selected.has_balcony is True: facts.append("شرفة" if arabic else "balcony")
        if selected.has_terrace is True: facts.append("تراس" if arabic else "terrace")
        if selected.has_private_pool is True: facts.append("مسبح خاص مسجل" if arabic else "recorded private pool")
        if selected.has_living_area is True: facts.append("منطقة معيشة" if arabic else "living area")
        if wants_value and selected.base_price is not None:
            facts.append((f"سعر أساسي مسجل {float(selected.base_price):,.0f} جنيه" if arabic else f"recorded base price EGP {float(selected.base_price):,.0f}"))
        registered_features = [
            (link.feature.name_ar if arabic and link.feature.name_ar else link.feature.name)
            for link in getattr(selected, "feature_links", []) or []
            if link.is_available and link.feature and link.feature.is_active
        ][:5]
        if registered_features:
            facts.append(("مميزات مسجلة: " if arabic else "listed features: ") + ("، " if arabic else ", ").join(registered_features))
        for link in getattr(selected, "feature_links", []) or []:
            if link.is_available and link.data_status == "VERIFIED" and link.feature and link.feature.is_active:
                facts.append(link.feature.name_ar if arabic and link.feature.name_ar else link.feature.name)
        if arabic:
            lines = [f"أقرب ترشيح حسب طلبك هو {bilingual_room_name(selected.name, language)}" + ("؛ لأنها " + "، ".join(facts) if facts else ".")]
            if len(candidates) > 1:
                lines.append("قارنتها كمان مع: " + "، ".join(bilingual_room_name(r.name, language) for r in candidates[1:]) + ".")
        else:
            lines = [f"Based on your criteria, the closest match is {selected.name}" + (": " + ", ".join(facts) if facts else ".")]
            if len(candidates) > 1:
                lines.append("I also compared it with: " + ", ".join(r.name for r in candidates[1:]) + ".")
        if wants_value and len(candidates) < 2:
            lines.append("مش متاح عندي أكتر من سعر موثق للمقارنة بين السعر والمميزات." if arabic else "I do not have enough verified room prices to compare value across options.")
    elif not candidates:
        lines = ["مش لاقي نوع غرفة مسجل يحقق الشروط دي في الفرع." if arabic else "No registered room type at this branch matches those requirements."]
    else:
        if arabic:
            if wants_value:
                reason = "مفيش أسعار موثقة كفاية للمقارنة بين القيمة والمميزات."
            elif feature_terms or wants_quiet or wants_living_area or wants_kitchenette:
                reason = "مش لاقي الميزة دي مسجلة في نوع غرفة محدد ضمن البيانات المتاحة."
            else:
                reason = "مش لاقي في البيانات المسجلة غرفة مؤكدة السعة أو المواصفات المطلوبة؛ مش هقدر أرشح واحدة من غير معلومات كافية."
            lines = [reason]
        else:
            if wants_value:
                reason = "There are not enough verified room prices to compare value against features."
            elif feature_terms or wants_quiet or wants_living_area or wants_kitchenette:
                reason = "That feature is not recorded for a specific room type in the available data."
            else:
                reason = "I couldn't find a room with recorded capacity or details that confirm your requirements, so I can't recommend one reliably."
            lines = [reason]

    if conversation_id:
        update_booking_context(db, conversation_id, {
            "current_hotel_id": hotel.id,
            "current_city_id": hotel.city_id,
            "last_room_type_ids": [r.id for r in candidates] if candidates else saved_room_ids,
            "current_room_type_id": candidates[0].id if len(candidates) == 1 else None,
            "current_topic": "room_recommendation",
            "room_requirements": req.to_dict(),
            "requested_language": language,
        })
    fallback = "\n".join(lines)
    generated_reply = await try_generate_grounded_reply(
        fallback_reply=fallback,
        customer_message=message,
        language=language,
        conversation_context=conversation_context,
        booking_context=get_booking_context(db, conversation_id) if conversation_id else None,
        hotel=hotel,
        room_results=build_room_information_results(hotel, candidates),
        additional_data={
            "answer_type": "room_recommendation",
            "recommendation_criteria": req.to_dict(),
            "compared_room_ids": [r.id for r in candidates],
            "sample_data_present": any(r.data_status == "SAMPLE" for r in candidates),
        },
        force_model=True,
    )
    if not _room_recommendation_reply_preserves_facts(
        generated_reply, fallback, candidates, language
    ):
        logger.warning("room_recommendation_model_reply_rejected reason=ranking_or_fact_mismatch")
        return fallback
    return generated_reply


def is_hotel_recommendation_request(message: str) -> bool:
    text = normalize_text(message)
    asks_room = bool(re.search(
        r"\b(?:room|rooms|suite|suites|villa|bungalow)\b|"
        r"\u063a\u0631\u0641\u0629|\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627|"
        r"\u0623?\u0648\u0636\u0629|\u0623?\u0648\u0636\u0647|\u0627\u0648\u0636|\u0623\u0648\u0636",
        text,
    ))
    asks_property = bool(re.search(
        r"\b(?:hotel|property|branch|resort)\b|\u0641\u0646\u062f\u0642|\u0641\u0631\u0639",
        text,
    ))
    if asks_room and not asks_property:
        return False
    return bool(re.search(
        r"\b(?:best|better|recommend|top\s+hotel|rank\s+(?:the\s+)?hotels?)\b|"
        r"\u0627\u0641\u0636\u0644|\u0623\u0641\u0636\u0644|\u0627\u062d\u0633\u0646|\u0623\u062d\u0633\u0646|\u0627\u0631\u0634\u062d|\u0631\u0634\u062d|\u0631\u062a\u0628|"
        r"\u0645\u064a\u0646\s+(?:\u0647\u0648\s+)?(?:\u0627\u0644)?(?:\u0627\u0641\u0636\u0644|\u0623\u0641\u0636\u0644|\u0627\u062d\u0633\u0646|\u0623\u062d\u0633\u0646)",
        text,
    ))


def is_recommendation_reason_followup(message: str) -> bool:
    text = normalize_text(message)
    if text == "\u0627\u0634\u0645\u0639\u0646\u064a":
        return True
    return bool(re.fullmatch(
        r"(?:why|how come|why is that|why is it better|\u0644\u064a|\u0644\u064a\u0647(?:\s+\u0643\u062f\u0647)?|\u0639\u0634\u0627\u0646\s+\u0627\u064a\u0647|\u0644\u064a\u0647|\u0627\u0634\u0645\u0639\u0646\u0649|\u0637\u0628\s+\u0644\u064a\u0647(?:\s+\u062f\u0647\s+\u0627\u062d\u0633\u0646)?)\s*[؟?!.]*",
        text,
    ))


def branch_ordinal_index(message: str) -> int | None:
    """Return an explicit ordinal branch reference without guessing a branch."""
    text = normalize_text(message)
    ordinal = (
        r"first|1st|second|2nd|third|3rd|fourth|4th|"
        r"\u0627\u0644\u0623\u0648\u0644|\u0627\u0644\u062b\u0627\u0646\u064a|"
        r"\u0627\u0644\u062b\u0627\u0646\u064a\u0647|\u0627\u0644\u062a\u0627\u0646\u064a|"
        r"\u0627\u0644\u062b\u0627\u0646\u064a\u0629|\u0627\u0644\u062b\u0627\u0644\u062b|"
        r"\u0627\u0644\u0631\u0627\u0628\u0639"
    )
    match = re.search(
        rf"\b({ordinal})\s+(?:hotel|property|branch)\b|"
        rf"(?:hotel|property|branch)\s+({ordinal})\b|"
        rf"(?:\u0641\u0646\u062f\u0642|\u0641\u0631\u0639)\s+({ordinal})\b",
        text,
    )
    if not match:
        return None
    word = next((group for group in match.groups() if group), "")
    return {
        "first": 0, "1st": 0, "second": 1, "2nd": 1,
        "third": 2, "3rd": 2, "fourth": 3, "4th": 3,
        "\u0627\u0644\u0623\u0648\u0644": 0,
        "\u0627\u0644\u062b\u0627\u0646\u064a": 1,
        "\u0627\u0644\u062b\u0627\u0646\u064a\u0647": 1,
        "\u0627\u0644\u062a\u0627\u0646\u064a": 1,
        "\u0627\u0644\u062b\u0627\u0646\u064a\u0629": 1,
        "\u0627\u0644\u062b\u0627\u0644\u062b": 2,
        "\u0627\u0644\u0631\u0627\u0628\u0639": 3,
    }.get(word)


CITY_DISPLAY_NAMES_AR = {
    "alexandria": "الإسكندرية",
    "sharm el sheikh": "شرم الشيخ",
    "hurghada": "الغردقة",
    "cairo": "القاهرة",
    "mars alam": "مرسى علم",
    "marsa alam": "مرسى علم",
    "alamein": "العلمين",
    "new alamein": "العلمين الجديدة",
}


# =========================================================
# 2. Facility names and keywords
# =========================================================

FACILITY_KEYWORDS = {
    "private beach": [
        "private beach",
        "beach",
        "شاطئ خاص",
        "البحر الخاص",
        "شاطئ",
        "البحر",
        "بحر",
    ],

    "indoor pool": [
        "indoor pool",
        "مسبح داخلي",
        "حمام سباحة داخلي",
        "بيسين داخلي",
    ],

    "swimming pool": [
        "swimming pool",
        "pool",
        "مسبح",
        "حمام سباحة",
        "حمامات السباحة",
        "بيسين",
    ],

    "restaurant": [
        "restaurant",
        "restaurants",
        "مطعم",
        "مطاعم",
    ],

    "spa": [
        "spa",
        "سبا",
        "السبا",
    ],

    "gym": [
        "gym",
        "fitness center",
        "جيم",
        "صالة رياضية",
    ],

    "kids pool": [
        "kids pool",
        "children's pool",
        "childrens pool",
        "children pool",
        "kiddie pool",
        "baby pool",
        "مسبح اطفال",
        "مسبح الاطفال",
        "مسبح أطفال",
        "مسبح الأطفال",
        "حمام سباحة اطفال",
        "حمام سباحة الاطفال",
        "بيسين اطفال",
        "بيسين الاطفال",
        "مسبح للاطفال",
        "مسبح للأطفال",
    ],

    "airport transfer": [
        "airport transfer",
        "airport transfers",
        "airport pickup",
        "airport pick up",
        "airport shuttle",
        "توصيل من المطار",
        "توصيل المطار",
        "التوصيل من المطار",
        "ترانسفر",
        "استقبال من المطار",
    ],

    "aqua park": [
        "aqua park",
        "water park",
        "اكوا بارك",
        "أكوا بارك",
        "ملاهي مائية",
        "حديقة مائية",
    ],

    "beach club": [
        "beach club",
        "بيتش كلوب",
    ],

    "kids club": [
        "kids club",
        "نادي الأطفال",
        "نادي الاطفال",
        "منطقة الأطفال",
        "منطقة الاطفال",
        "kids area",
    ],

    "water sports": [
        "water sports",
        "رياضات مائية",
        "الرياضات المائية",
    ],

    "conference facilities": [
        "conference",
        "meeting rooms",
        "قاعات اجتماعات",
        "قاعات مؤتمرات",
    ],

    "parking": [
        "parking",
        "موقف سيارات",
        "جراج",
        "ركن السيارات",
    ],
}


FACILITY_NAMES_AR = {
    "PRIVATE_BEACH": "الشاطئ الخاص",
    "INDOOR_POOL": "حمام سباحة داخلي",
    "SWIMMING_POOL": "حمام سباحة",
    "RESTAURANT": "مطعم",
    "RESTAURANTS": "مطاعم",
    "SPA": "سبا",
    "GYM": "صالة رياضية",
    "KIDS_CLUB": "نادي الأطفال",
    "KIDS_POOL": "مسبح الأطفال",
    "AIRPORT_TRANSFER": "التوصيل من المطار",
    "AQUA_PARK": "الحديقة المائية",
    "BEACH_CLUB": "نادي الشاطئ",
    "SHUTTLE": "شاتل داخلي",
    "WATER_SPORTS": "رياضات مائية",
    "CONFERENCE_FACILITIES": "قاعات مؤتمرات",
    "PARKING": "موقف سيارات",
    "ROOM_SERVICE": "خدمة تناول الطعام داخل الغرفة",
    "CONCIERGE": "خدمة الكونسيرج ومساعدة النزلاء",
    "LAUNDRY": "خدمة غسيل الملابس",
    "MEETING_ROOMS": "قاعات الاجتماعات",
    "ENTERTAINMENT": "الترفيه والأنشطة",
    "WIFI_HOTEL": "واي فاي",
    "HOUSEKEEPING": "خدمة تنظيف الغرف",
    "MEDICAL": "خدمة طبية",
    "SHOP": "متجر الهدايا",
    "BUSINESS_CENTER": "مركز الأعمال",
    "LIBRARY_LOUNGE": "صالة المكتبة",
    "SPORTS_COURTS": "ملاعب رياضية",
}


FACILITY_NAMES_BY_KEY = {
    "private beach": "الشاطئ الخاص",
    "indoor pool": "حمام سباحة داخلي",
    "swimming pool": "حمام سباحة",
    "restaurant": "مطعم",
    "spa": "سبا",
    "gym": "صالة رياضية",
    "kids club": "نادي الأطفال",
    "kids pool": "مسبح الأطفال",
    "airport transfer": "التوصيل من المطار",
    "aqua park": "الحديقة المائية",
    "beach club": "نادي الشاطئ",
    "water sports": "رياضات مائية",
    "conference facilities": "قاعات مؤتمرات",
    "parking": "موقف سيارات",
}


# =========================================================
# 3. Supported hotel intents
# =========================================================

HOTEL_INTENTS = {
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


def is_room_comparison_request(
    message: str,
    conversation_context: list[dict] | None = None,
) -> bool:
    """Recognize explicit room comparisons without waiting on model classification."""
    text = normalize_text(message)
    if re.search(
        r"\b(?:price|prices|rate|rates|cost|costs|budget|egp|currency)\b|"
        r"\u0633\u0639\u0631|\u0627\u0633\u0639\u0627\u0631|\u0623\u0633\u0639\u0627\u0631|\u062a\u0643\u0644\u0641|\u062c\u0646\u064a\u0647",
        text,
    ):
        return False
    comparison = bool(re.search(
        r"\b(?:compare|comparison|differences?|versus|vs)\b|"
        r"\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629|\u0627\u0644\u0641\u0631\u0642|\u0641\u0631\u0648\u0642",
        text,
    ))
    if not comparison:
        return False
    if re.search(r"\b(?:room|rooms|suite|villa|accommodation|type|types)\b|"
                 r"\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627|\u0627\u0646\u0648\u0627\u0639", text):
        return True
    history = " ".join(str(item.get("content", "")) for item in (conversation_context or [])[-6:])
    return bool(re.search(r"\b(?:room|rooms|suite|villa)\b|\u063a\u0631\u0641|\u062c\u0646\u0627\u062d", normalize_text(history)))


def is_room_price_comparison_request(message: str) -> bool:
    """Recognize a request to compare room differences and prices together."""
    text = normalize_text(message)
    has_comparison = bool(re.search(
        r"\b(?:difference|differences|compare|comparison|versus|vs)\b|"
        r"\u0641\u0631\u0642|\u0641\u0631\u0648\u0642|\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629",
        text,
    ))
    has_price = bool(re.search(
        r"\b(?:price|prices|rate|rates|cost|costs)\b|"
        r"\u0633\u0639\u0631|\u0627\u0633\u0639\u0627\u0631|\u062a\u0643\u0644\u0641",
        text,
    ))
    has_room_scope = bool(re.search(
        r"\b(?:room|rooms|suite|suites|villa|villas|type|types)\b|"
        r"\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627|\u0646\u0648\u0639|\u0627\u0646\u0648\u0627\u0639",
        text,
    ))
    return has_comparison and has_price and has_room_scope


def is_room_count_request(message: str) -> bool:
    text = normalize_text(message)
    return bool(re.search(
        r"\bhow\s+many\s+(?:room\s+)?types?\b|\bnumber\s+of\s+room\s+types?\b|"
        r"\bhow\s+many\s+rooms?\s+types?\b|"
        r"\b\u0643\u0645\s+(?:\u0646\u0648\u0639|\u0627\u0646\u0648\u0627\u0639)\s+(?:\u063a\u0631\u0641|\u063a\u0631\u0641\u0629)\b|"
        r"\b\u0643\u0627\u0645\s+(?:\u0646\u0648\u0639|\u0627\u0646\u0648\u0627\u0639)\s+(?:\u063a\u0631\u0641|\u063a\u0631\u0641\u0629)\b|"
        r"\b\u0639\u062f\u062f\s+(?:\u0627\u0646\u0648\u0627\u0639|\u0623\u0646\u0648\u0627\u0639)\s+(?:\u0627\u0644\u063a\u0631\u0641|\u063a\u0631\u0641)\b|"
        r"\b\u0643\u0645\s+\u0639\u062f\u062f\s+(?:\u0627\u0646\u0648\u0627\u0639\s+)?\u0627\u0644\u063a\u0631\u0641\b|"
        r"\bكم\s+عدد\s+(?:انواع\s+)?الغرف\b|"
        r"\bكل\s+فندق\b.*\bكم\s+عدد\s+الغرف\b|"
        r"\bhow\s+many\s+rooms?\b|"
        r"\b(?:كم|كام)\s+(?:غرفة|غرفه|اوضة|اوضه|غرف)(?!\s+(?:نوم|لل))|\bعدد\s+(?:ال)?(?:غرف|اوض)\b(?!\s+نوم)",
        text,
    ))


def asks_for_room_types(message: str) -> bool:
    return bool(re.search(r"types?\b|نوع|انواع|أنواع", normalize_text(message)))


def is_short_room_count_followup(message: str, conversation_context: list[dict] | None) -> bool:
    text = normalize_text(message).strip(" ?؟!.")
    if not re.fullmatch(r"(?:طب\s*)?(?:كم|كام)\s+(?:نوع|عدد)(?:\s+(?:الغرفة|الغرف|غرفة|غرف))?", text):
        return False
    recent_history = " ".join(
        normalize_text(str(item.get("content", "")))
        for item in (conversation_context or [])[-6:]
    )
    return bool(re.search(r"room|rooms|suite|villa|غرف|غرفة|جناح|نوع", recent_history))


def is_room_catalog_followup(message: str, conversation_context: list[dict] | None) -> bool:
    text = normalize_text(message)
    asks_for_types = bool(re.search(
        r"\b(?:what\s+are\s+the\s+)?(?:their|those|these|available)?\s*(?:room\s+)?types\b|"
        r"\bwhat\s+types\b|\b(?:tell\s+me\s+them|what\s+are\s+they|list\s+them)\b|"
        r"\b(?:what\s+are\s+the\s+)?room\s+types\b|"
        r"\u0627\u064a\u0647\s+(?:\u0627\u0646\u0648\u0627\u0639\u0647\u0645|\u0627\u0646\u0648\u0627\u0639\u0647\u0627|\u0627\u0646\u0648\u0627\u0639\s+\u0627\u0644\u063a\u0631\u0641|\u0647\u0645\u0627)|"
        r"(?:\u0627\u064a\u0647|\u0645\u0627)\s+\u0627\u0646\u0648\u0627\u0639(?:\u0647\u0645|\u0647\u0627)?|\u0623\u0646\u0648\u0627\u0639\u0647\u0645|\u0623\u0646\u0648\u0627\u0639\u0647\u0627|"
        r"\b(?:their|those|these)\b",
        text,
    ))
    if not asks_for_types:
        return False
    history = conversation_context or []
    return any(
        item.get("sender_type") == "CUSTOMER"
        and (is_room_count_request(str(item.get("content", "")))
             or message_mentions_room_type(str(item.get("content", ""))))
        for item in history[-8:]
    )


def requested_bedroom_count(message: str) -> int | None:
    """Extract a bedroom count filter; never infer it from a room's name."""
    text = normalize_text(message)
    patterns = (
        (1, r"\b(?:one|1|single)\s+bedrooms?\b|\bbedrooms?\s+(?:one|1)\b|\u063a\u0631\u0641\u0629\s+\u0646\u0648\u0645\s+(?:\u0648\u0627\u062d\u062f\u0629|\u0648\u0627\u062d\u062f|1)|\u063a\u0631\u0641\u0629\s+\u0646\u0648\u0645\u064a\u0629\s+\u0648\u0627\u062d\u062f\u0629"),
        (2, r"\b(?:two|2|double)\s+bedrooms?\b|\bbedrooms?\s+(?:two|2)\b|\u063a\u0631\u0641\u062a\u064a\s+\u0646\u0648\u0645|\u063a\u0631\u0641\u062a\u0627\u0646\s+\u0646\u0648\u0645|\u063a\u0631\u0641\u062a\u064a\u0646\s+\u0646\u0648\u0645|\u063a\u0631\u0641\u062a\u064a\u0646\s+\u0646\u0648\u0645"),
        (3, r"\b(?:three|3)\s+bedrooms?\b|\bbedrooms?\s+(?:three|3)\b|\u062b\u0644\u0627\u062b\s+\u063a\u0631\u0641\s+\u0646\u0648\u0645"),
    )
    for count, pattern in patterns:
        if re.search(pattern, text):
            return count
    return None


def is_room_price_rationale_request(message: str) -> bool:
    text = normalize_text(message)
    return bool(re.search(
        r"\b(?:why|more expensive|higher priced?|costlier|costs? more|price difference)\b|"
        r"\u0644\u064a\u0647|\u0628\u064a\u0647|\u0627\u063a\u0644\u0649|\u0627\u063a\u0644\u064a|\u0627\u0639\u0644\u0649 \u0633\u0639\u0631|\u0641\u0631\u0642 \u0627\u0644\u0633\u0639\u0631"
    , text))


def is_room_feature_listing_request(message: str) -> bool:
    text = normalize_text(message)
    return bool(re.search(
        r"\b(?:what\s+are\s+the\s+)?(?:features|amenities)\s+(?:of|in|for)\b|"
        r"\b(?:what\s+are\s+the\s+)?(?:advantages|benefits)\s+of\s+(?:each\s+)?(?:room\s+)?type\b|"
        r"\b(?:advantages|benefits|features)\b.*\b(?:each|every|room|type)\b|"
        r"\bwhat\s+does\s+(?:the\s+)?room\s+(?:include|have)\b|"
        r"\broom\s+(?:features|amenities)\b|"
        r"مميزات\s+(?:الغرفة|الغرف|غرف|غرفه|الغرفتين|غرفتين|الاتنين|الاثنين)|مميزات\s+.*(?:غرفة|غرف|غرفتين)|"
        r"(?:features?|amenities|attributes|specifications?)\s+(?:of|in|for)\s+.*\b(?:room|rooms|suites?)\b|"
        r"مميزات(?:هم|هما|ها|ه)(?:\s*(?:ايه|إيه|ما|؟|\?))?|"
        r"(?:ايه|إيه|ما)\s+مميزات(?:هم|هما|ها|ه)|"
        r"(?:الغرف\s+دي|دي\s+الغرف|كل\s+واحدة\s+فيهم|كل\s+واحد\s+فيهم).*مميزات|"
        r"ايه\s+.*مميزات\s+(?:الغرفة|الغرف)|"
        r"مميزات\s+كل\s+غرفة|مميزات\s+كل\s+نوع|مميزات\s+الغرف\s+دي|مميزات\s+كل\s+غرفه|"
        r"مميزات\s+(?:كل\s+)?نوع|(?:اشرح|ايه|ما)\s+(?:هي\s+)?المميزات(?:\s+بالعربي)?|"
        r"(?:ممكن\s+)?(?:تشرح|اشرح|اشرحلي|اشرح\s+لي)\s*(?:لي\s*)?(?:هم|لهم|الغرفتين|الاتنين)?\s*(?:بالتفصيل)?\s*(?:المميزات|المميزات\s+بتاعتهم)?|"
        r"(?:شرح|تفاصيل)\s+(?:مميزات\s+)?(?:الغرفتين|الغرف|الاتنين)|"
        r"\b(?:explain|describe)\s+(?:the\s+)?(?:features|amenities)\s+(?:of\s+)?(?:both|them)\b|"
        r"\b(?:explain|describe)\s+(?:both|them)\b|"
        r"المميزات\s+بالعربي",
        text,
    ))


def is_room_selection_reference(message: str) -> bool:
    text = normalize_text(message).strip(" ؟?!.,،")
    return bool(re.search(
        r"\b(?:both|them|those two|the two|both rooms|all of them|each one|these rooms)\b|"
        r"الاتنين|الاثنين|الأتنين|كلاهما|كلتاهما|دول|الغرفتين|غرفتين|"
        r"(?:^|\s)(?:هم|هما|دي)(?:$|\s)|كل\s+واحد[ة]?\s+فيهم",
        text,
    ))


def is_room_explanation_followup(message: str, booking_context: dict | None) -> bool:
    room_ids = (booking_context or {}).get("last_room_type_ids") or []
    topic = str((booking_context or {}).get("current_topic") or "")
    if len(room_ids) < 2 or topic not in {"room", "room_catalog", "room_comparison", "room_features", "room_details"}:
        return False
    text = normalize_text(message)
    return is_room_feature_listing_request(message) or is_room_selection_reference(message) or bool(
        re.search(r"اشرح|شرح|تفصيل|مميزات|الفرق|الاتنين|الاثنين|كلاهما|\b(?:explain|describe|both|them)\b", text)
    )


def is_explicit_room_price_request(message: str) -> bool:
    text = normalize_text(message)
    return bool(re.search(
        r"\b(?:price|prices|rate|rates|cost|costs|how\s+much|what\s+does\s+.*cost)\b|"
        r"سعر|اسعار|تكلفة|بكام|بكم|كام\s+سعر",
        text,
    ))


def message_mentions_room_type(message: str) -> bool:
    return bool(re.search(
        r"\b(?:room|rooms|suite|suites|villa|bungalow|duplex|deluxe|accessible|family|superior|junior)\b|"
        r"غرف|غرفة|جناح|فيلا|دوبلكس|دبلوكس",
        normalize_text(message),
    ))


def message_mentions_specific_room_name(message: str) -> bool:
    return bool(re.search(
        r"\b(?:duplex|deluxe|accessible|family|superior|junior|classic|bungalow|villa|studio|presidential|royal|garden|sea|swim\s*up)\b|\bpremium\s+(?:room|suite|villa)\b|"
        r"دوبلكس|دبلوكس|ديلوكس|عائلي|حديقة|بحر|فيلا|جناح",
        normalize_text(message),
    ))


def room_name_clarification_reply(language: str) -> str:
    return (
        "تقصد أي نوع غرفة تحديدًا؟ اكتب الاسم أو الإطلالة لأعرض سعر الغرفة الصحيحة."
        if language == "Arabic"
        else "Which room type do you mean? Please include its name or view so I can retrieve the correct rate."
    )


def is_room_confirmation_followup(message: str, conversation_context: list[dict] | None) -> bool:
    text = normalize_text(message)
    if text not in {"yes", "yeah", "yep", "sure", "ok", "okay", "اه", "اها", "ايوه", "أيوه", "تمام", "ماشي", "حاضر"}:
        return False
    history = conversation_context or []
    last_assistant_index = next((i for i in range(len(history) - 1, -1, -1)
                                 if history[i].get("sender_type") == "ASSISTANT"), None)
    if last_assistant_index is None:
        return False
    assistant_text = normalize_text(history[last_assistant_index].get("content", ""))
    offer = bool(re.search(
        r"\b(?:would you like|do you want|shall i|if you(?:'d| would) like|i can show|i can list)\b|"
        r"هل تحب|تحب اعرض|اقدر اعرض|استطيع ان اعرض|لو تحب|هل ترغب",
        assistant_text,
    ))
    previous_room_request = any(
        item.get("sender_type") == "CUSTOMER"
        and (match_aliases(item.get("content", ""), DUPLEX_ALIASES).status != "none"
             or re.search(r"\b(?:room|rooms|suite|villa)\b|غرف|غرفة|جناح", normalize_text(item.get("content", ""))))
        for item in history[:last_assistant_index]
    )
    return offer and previous_room_request


# =========================================================
# 4. Text normalization
# =========================================================

def normalize_text(value: str) -> str:
    # Keep the original message untouched for display; normalize only the
    # ephemeral search copy. Ta marbuta (ة) remains distinct from ه.
    return normalize_search_text(value)






MEAL_PLAN_CODES = {
    "room_only": "ROOM_ONLY",
    "breakfast": "BREAKFAST",
    "half_board": "HALF_BOARD",
    "full_board": "FULL_BOARD",
    "all_inclusive": "ALL_INCLUSIVE",
}


def resolve_requested_meal_plan(message: str) -> MatchDecision:
    matches = []
    clarifications = []
    for concept, aliases in HOSPITALITY_ALIASES.items():
        if concept not in MEAL_PLAN_CODES:
            continue
        decision = match_aliases(message, aliases)
        if decision.status == "matched":
            matches.append(MEAL_PLAN_CODES[concept])
        elif decision.status == "clarify":
            clarifications.append(MEAL_PLAN_CODES[concept])
    matches = list(dict.fromkeys(matches))
    if len(matches) == 1:
        return MatchDecision("matched", matches[0], 0.99, "alias")
    if len(matches) > 1:
        return MatchDecision("clarify", None, 0.8, "ambiguous", tuple(matches))
    if len(clarifications) == 1:
        return MatchDecision("clarify", clarifications[0], 0.8, "fuzzy", tuple(clarifications))
    if len(clarifications) > 1:
        return MatchDecision("clarify", None, 0.76, "ambiguous", tuple(clarifications))
    return MatchDecision("none")


def generate_meal_information_reply(db: Session, hotel, language: str, message: str = "") -> str:
    offerings = get_meal_offerings(db, hotel.id)
    focused = format_meal_offerings_reply(
        offerings, get_hotel_meal_plans(db, hotel.id), detect_meal_focus(message), language,
    )
    if focused:
        return focused
    detailed = format_meal_plans_reply(get_hotel_meal_plans(db, hotel.id), language)
    if detailed:
        return detailed
    plans = db.scalars(select(RatePlan).join(RoomType, RoomType.id == RatePlan.room_type_id).where(
        RoomType.property_id == hotel.id, RoomType.is_active.is_(True), RatePlan.is_active.is_(True)
    ).order_by(RatePlan.meal_plan)).all()
    unique = {}
    for plan in plans:
        unique.setdefault(plan.meal_plan, plan)
    labels = {
        "ROOM_ONLY": "بدون وجبات", "BREAKFAST": "إفطار", "HALF_BOARD": "إفطار وعشاء",
        "FULL_BOARD": "إفطار وغداء وعشاء", "ALL_INCLUSIVE": "إقامة شاملة",
    }
    if language == "Arabic":
        if not unique:
            return "لا توجد خطط وجبات مسجلة لهذا الفندق حاليًا."
        result = ["خطط الوجبات المسجلة:"]
        result.extend(f"• {labels.get(code, code)}" for code in unique)
        sample_items = next((
            str(value).removeprefix("Sample foods: ")
            for plan in unique.values()
            for value in (plan.included_services or [])
            if str(value).startswith("Sample foods:")
        ), None)
        if sample_items:
            result.append("أمثلة أطباق: " + sample_items)
        return "\n".join(result)
    labels_en = {"ROOM_ONLY": "Room only", "BREAKFAST": "Breakfast", "HALF_BOARD": "Breakfast and dinner", "FULL_BOARD": "Breakfast, lunch, and dinner", "ALL_INCLUSIVE": "All inclusive"}
    samples = next((str(value).removeprefix("Sample foods: ") for plan in unique.values()
                    for value in (plan.included_services or []) if str(value).startswith("Sample foods:")), None)
    sample_line = f"\nFood examples: {samples}." if samples else ""
    return "Meal plans currently listed:\n" + "\n".join(f"• {labels_en.get(code, code)}" for code in unique) + sample_line


def get_meal_plan_facts(db: Session, hotel) -> list[dict[str, Any]]:
    detailed = get_hotel_meal_plans(db, hotel.id)
    if detailed:
        return detailed
    plans = db.scalars(select(RatePlan).join(RoomType, RoomType.id == RatePlan.room_type_id).where(
        RoomType.property_id == hotel.id, RoomType.is_active.is_(True), RatePlan.is_active.is_(True)
    ).order_by(RatePlan.meal_plan, RatePlan.name)).all()
    seen = set()
    facts = []
    for plan in plans:
        key = plan.meal_plan
        if key in seen:
            continue
        seen.add(key)
        facts.append({
            "meal_plan": plan.meal_plan,
            "name": plan.name,
            "description": plan.description,
            "included_services": plan.included_services or [],
            "data_status": plan.data_status,
        })
    return facts


def get_hotel_display_name(
    hotel,
    language: str,
) -> str:

    if language != "Arabic":
        return hotel.name

    normalized_name = normalize_text(hotel.name)

    return HOTEL_DISPLAY_NAMES_AR.get(
        normalized_name,
        hotel.name,
    )


def get_city_display_name(
    city_name: str | None,
    language: str,
) -> str:

    if not city_name:

        return (
            "مدينة غير محددة"
            if language == "Arabic"
            else "City not specified"
        )

    if language != "Arabic":
        return city_name

    return CITY_DISPLAY_NAMES_AR.get(
        normalize_text(city_name),
        city_name,
    )


def get_city_aliases(city_name: str) -> list[str]:

    normalized_city = normalize_text(city_name)

    aliases = [city_name]

    for canonical_city, city_aliases in CITY_ALIASES.items():

        if normalized_city == normalize_text(canonical_city):

            aliases.extend(city_aliases)

            break

    return [
        normalize_text(item)
        for item in aliases
        if item
    ]


def _city_alias_mentioned(message: str, alias: str) -> bool:
    """Match a city alias as a token, allowing Arabic conjunction waw (وشرم)."""
    if not alias:
        return False
    return bool(re.search(
        rf"(?<![\w])(?:و)?{re.escape(alias)}(?![\w])",
        message,
        flags=re.IGNORECASE,
    ))


def find_city_in_message(db: Session, message: str):
    from app.database.models import City
    normalized_message = normalize_text(message)
    message_words = f" {normalized_message} "
    cities = db.query(City).order_by(City.name).all()
    # prefer more specific city matches first (New Alamein before Alamein)
    cities = sorted(cities, key=lambda c: len(normalize_text(c.name_en or c.name or "")), reverse=True)
    for city in cities:
        names = [getattr(city, "name", None), getattr(city, "name_en", None)]
        aliases = set()
        for name in names:
            if not name:
                continue
            aliases.add(normalize_text(name))
            for alias in get_city_aliases(name):
                aliases.add(normalize_text(alias))
        aliases.discard("")
        city_en = normalize_text(getattr(city, "name_en", "") or "")
        if city_en == "alamein" and (" new alamein " in message_words or " العلمين الجديدة " in message_words or " العلمين الجديده " in message_words):
            continue
        if any(_city_alias_mentioned(normalized_message, alias) for alias in aliases):
            return city
    decision = rank_entities(
        message,
        [
            (
                str(city.id),
                [
                    city.name,
                    city.name_en,
                    *get_city_aliases(city.name_en),
                    *CITY_ALIASES.get(normalize_text(city.name_en), []),
                ],
            )
            for city in cities
        ],
    )
    if decision.status == "matched" and decision.candidate:
        return next((city for city in cities if str(city.id) == decision.candidate), None)
    return None


def get_location_city_candidates(db: Session, city, message: str, explicit_hotel=None) -> list:
    """Return all branches matching a generic city request, without widening a specific one."""
    exact = get_hotels_by_city(db, city.id)
    if explicit_hotel is not None or not is_hotel_location_request(message):
        return exact

    normalized_message = normalize_text(message)
    if re.search(r"\bnew\b|الجديده|الجديدة", normalized_message):
        return exact

    def city_cores(value: Any) -> set[str]:
        names = (getattr(value, "name", None), getattr(value, "name_en", None))
        return {
            re.sub(r"\bnew\b|الجديده|الجديدة", "", normalize_text(name)).strip()
            for name in names if name
        } - {""}

    requested_cores = city_cores(city)
    if not requested_cores:
        return exact

    expanded = []
    for candidate in get_all_hotels(db=db):
        candidate_city = getattr(candidate, "city", None)
        if requested_cores.intersection(city_cores(candidate_city)):
            expanded.append(candidate)
    return expanded if len(expanded) > len(exact) else exact


def select_location_hotel(
    explicit_hotel,
    city_candidates: list,
    current_hotel,
    *,
    explicit_city: bool,
    allow_context: bool,
):
    """Prefer the latest explicit property, ask on ambiguous cities, else reuse context."""
    if explicit_hotel is not None:
        return explicit_hotel
    if explicit_city:
        return city_candidates[0] if len(city_candidates) == 1 else None
    return current_hotel if allow_context else None


def hotel_city_is_mentioned(
    hotel,
    normalized_message: str,
) -> bool:

    if not hotel.city:
        return False

    city_names = {
        getattr(hotel.city, "name", None),
        getattr(hotel.city, "name_en", None),
    }
    aliases = {
        alias
        for city_name in city_names
        if city_name
        for alias in get_city_aliases(city_name)
        if alias
    }
    # A specific New Alamein mention must not match Alamein by substring.
    city_name_en = normalize_text(getattr(hotel.city, "name_en", ""))
    message_words = f" {normalized_message} "
    if city_name_en == "alamein" and (
        " new alamein " in message_words
        or " العلمين الجديدة " in message_words
        or " العلمين الجديده " in message_words
    ):
        return False

    if any(_city_alias_mentioned(normalized_message, alias) for alias in aliases):
        return True
    decision = rank_entities(
        normalized_message,
        [(normalize_text(getattr(hotel.city, "name_en", "") or hotel.city.name), aliases)],
    )
    return decision.status == "matched"


# =========================================================
# 5. Guard replies
# =========================================================

def generate_guard_reply(
    intent: str,
    language: str,
    customer_message: str = "",
) -> str:

    if intent != "UNCLEAR_INTENT":
        variants = {
            "Arabic": (
                "تخصصي فنادق Rixos وخدمات الإقامة، فمش هقدر أساعد في الموضوع ده. أقدر أجاوبك عن الفروع أو الغرف أو الأسعار أو المطاعم والمرافق والانتقالات.",
                "أنا هنا لمعلومات وخدمات فنادق Rixos، زي الحجز والغرف والأسعار والمطاعم والمرافق. لو عندك سؤال في أي منها ابعتهولي.",
                "الموضوع ده خارج نطاق مساعدتي، لكن أقدر أساعدك في فنادق Rixos وخدماتها. تحب تعرف عن فندق أو خدمة معينة؟",
            ),
            "English": (
                "I focus on Rixos hotels and their stay services, so I can’t help with that topic. I can help with branches, rooms, prices, restaurants, facilities, or transfers.",
                "My area is Rixos hotel information, including stays, bookings, prices, restaurants, and facilities. Is there a hotel question I can help with?",
                "That’s outside what I can help with here, but I can answer questions about Rixos hotels and their services. What would you like to know about a hotel?",
            ),
        }
        options = variants.get(language, variants["English"])
        seed = sum((index + 1) * ord(char) for index, char in enumerate(customer_message.casefold()))
        return options[seed % len(options)]

    if language == "Arabic":

        if intent == "UNCLEAR_INTENT":

            return (
                "ممكن توضح لي استفسارك بشكل أكبر؟ "
                "أقدر أساعدك في معلومات فنادق ريكسوس والغرف والأسعار "
                "والتوافر والمرافق والخدمات والسياسات."
            )

        return (
            "أقدر أساعدك في الاستفسارات المتعلقة بالفنادق "
            "والغرف والأسعار والتوافر والمرافق والخدمات والسياسات. "
            "لكن لا أستطيع تنفيذ طلبات خارج نطاق خدمات الفنادق."
        )

    if intent == "UNCLEAR_INTENT":

        return (
            "Could you clarify your question? "
            "I can help with Rixos hotel information, rooms, prices, "
            "availability, facilities, and hotel policies."
        )

    return (
        "I can help with hotel-related questions about hotel "
        "information, rooms, prices, availability, facilities, "
        "and policies. I cannot handle requests outside the "
        "hotel service scope."
    )


# =========================================================
# 6. Conversation management
# =========================================================

def get_or_create_conversation(
    db: Session,
    conversation_id: str | None,
):

    if conversation_id:

        conversation = get_active_conversation(
            db=db,
            conversation_id=conversation_id,
        )

        if conversation is not None:
            return conversation

        # Never silently move a caller onto a fresh conversation: doing so
        # makes a stale or mistyped identifier look like lost chat context.
        raise ValueError("Conversation not found or no longer active.")

    return create_conversation(db=db)


def get_previous_conversation_context(
    db: Session,
    conversation_id: int,
    current_message_id: int,
) -> list[dict]:

    messages = get_conversation_messages(
        db=db,
        conversation_id=conversation_id,
    )

    context = []

    for item in messages:

        if item.id == current_message_id:
            continue

        context.append({
            "sender_type": item.sender_type,
            "content": item.content,
        })

    # Preserve enough turns for follow-ups in long concierge conversations.
    return context[-30:]


def format_conversation_context(
    conversation_context: list[dict] | None,
) -> str:

    if not conversation_context:
        return ""

    lines = []

    for item in conversation_context:

        sender = item.get(
            "sender_type",
            "UNKNOWN",
        )

        content = item.get(
            "content",
            "",
        )

        if sender == "CUSTOMER":
            role = "Customer"

        elif sender == "ASSISTANT":
            role = "Assistant"

        else:
            role = sender

        lines.append(
            f"{role}: {content}"
        )

    return "\n".join(lines)


# =========================================================
# 7. LLM grounded response generation
# =========================================================

async def generate_grounded_customer_reply(
    *,
    customer_message: str,
    language: str,
    conversation_context: list[dict] | None = None,
    booking_context: dict | None = None,
    hotel: Any = None,
    room_results: list | None = None,
    hotel_facilities: list | None = None,
    additional_data: dict | None = None,
) -> str:

    context = build_customer_response_context(
        customer_message=customer_message,
        conversation_history=conversation_context,
        booking_context=booking_context,
        hotel=hotel,
        room_results=room_results,
        hotel_facilities=hotel_facilities,
        additional_data=additional_data,
    )

    return await generate_customer_response(
        customer_message=customer_message,
        context=context,
        language=language,
    )


async def try_generate_grounded_reply(
    *,
    fallback_reply: str,
    customer_message: str,
    language: str,
    conversation_context: list[dict] | None = None,
    booking_context: dict | None = None,
    hotel: Any = None,
    room_results: list | None = None,
    hotel_facilities: list | None = None,
    additional_data: dict | None = None,
    force_model: bool = False,
) -> str:

    try:
        response_context = build_customer_response_context(
            customer_message=customer_message,
            conversation_history=conversation_context,
            booking_context=booking_context,
            hotel=hotel,
            room_results=room_results,
            hotel_facilities=hotel_facilities,
            additional_data=additional_data,
        )
    except Exception:
        response_context = "{}"

    if llm_reply_mode() != "full" and not force_model:
        # Answer straight from the database (optionally reworded in "polish" mode).
        safe_fallback = customer_safe_fallback(fallback_reply, language)
        return await _polish_customer_reply(
            safe_fallback, customer_message, language,
            protected_names=_protected_names_from(additional_data, hotel),
            conversation_context=conversation_context,
        )

    try:

        reply = await generate_grounded_customer_reply(
            customer_message=customer_message,
            language=language,
            conversation_context=conversation_context,
            booking_context=booking_context,
            hotel=hotel,
            room_results=room_results,
            hotel_facilities=hotel_facilities,
            additional_data=additional_data,
        )

        if not reply or not reply.strip():
            raise ValueError("The language model returned an empty response.")

        return customer_safe_fallback(reply.strip(), language)

    except GroundedResponseValidationError as error:

        logger.warning("llm_customer_response_rejected reason=%s", error)
        logger.warning("llm_customer_response_fallback reason=validation_rejected")

        safe_fallback = customer_safe_fallback(fallback_reply, language)
        return await _polish_customer_reply(
            safe_fallback, customer_message, language,
            protected_names=_protected_names_from(additional_data, hotel),
            conversation_context=conversation_context,
        )

    except Exception:

        logger.exception("llm_customer_response_failed using_verified_fallback")
        safe_fallback = customer_safe_fallback(fallback_reply, language)
        return await _polish_customer_reply(
            safe_fallback, customer_message, language,
            protected_names=_protected_names_from(additional_data, hotel),
            conversation_context=conversation_context,
        )


async def _polish_customer_reply(draft: str, customer_message: str, language: str, **kwargs) -> str:
    """Polish a draft, then enforce customer-safe provenance on the final text."""
    polished = await polish_reply(draft, customer_message, language, **kwargs)
    return customer_safe_fallback(polished, language)


def _protected_names_from(additional_data: Any, hotel: Any) -> list[str]:
    """Names the rewrite must keep verbatim (restaurants, hotel)."""
    names: list[str] = []
    for item in (additional_data or {}).get("restaurants", []) if isinstance(additional_data, dict) else []:
        if isinstance(item, dict) and item.get("name"):
            names.append(str(item["name"]))
    return names


# =========================================================
# 8. Hotel retrieval
# =========================================================

def find_hotel_in_message(
    db: Session,
    message: str,
):

    normalized_message = normalize_text(message)

    hotels = get_all_hotels(db=db)

    exact_matches = []

    for hotel in hotels:

        normalized_name = normalize_text(hotel.name)

        if (
            normalized_name
            and f" {normalized_name} " in f" {normalized_message} "
        ):

            exact_matches.append((len(normalized_name), hotel))

    if exact_matches:
        # Property names can contain another property's name, e.g. "Club
        # Privé by Rixos Sharm El Sheikh" contains "Rixos Sharm El Sheikh".
        # Prefer the most specific full name and reject only an equal-length
        # collision, instead of losing the explicit property selection.
        longest = max(length for length, _hotel in exact_matches)
        best = {hotel.id: hotel for length, hotel in exact_matches if length == longest}
        return next(iter(best.values())) if len(best) == 1 else None

    alias_matches = []

    for hotel in hotels:

        aliases = HOTEL_NAME_ALIASES.get(
            _unaccent(normalize_text(hotel.name)),
            [],
        )

        if any(
            normalize_text(alias)
            and f" {normalize_text(alias)} " in f" {normalized_message} "
            for alias in aliases
        ):

            alias_matches.append(hotel)

    if len(alias_matches) > 1:
        # "كلوب بريفيه باي ريكسوس شرم الشيخ" contains the shorter alias "ريكسوس شرم الشيخ":
        # the hotel whose matched alias is longest is the one the customer named.
        scored = []
        for hotel in alias_matches:
            longest_alias = max(
                (len(normalize_text(alias)) for alias in HOTEL_NAME_ALIASES.get(_unaccent(normalize_text(hotel.name)), [])
                 if normalize_text(alias) and f" {normalize_text(alias)} " in f" {normalized_message} "),
                default=0,
            )
            scored.append((longest_alias, hotel))
        best_length = max(length for length, _ in scored)
        alias_matches = [hotel for length, hotel in scored if length == best_length]

    unique_alias_matches = {
        hotel.id: hotel
        for hotel in alias_matches
    }

    if len(unique_alias_matches) == 1:
        return next(iter(unique_alias_matches.values()))

    if len(unique_alias_matches) > 1:
        return None

    # Last resort: spelling-tolerant matching against canonical names and
    # explicit bilingual aliases. A medium-confidence result is never used to
    # pick a hotel silently.
    if not _fuzzy_hotel_match_allowed(message):
        return None
    decision = rank_entities(
        message,
        [
            (
                str(hotel.id),
                [
                    hotel.name,
                    *HOTEL_NAME_ALIASES.get(_unaccent(normalize_text(hotel.name)), []),
                    HOTEL_DISPLAY_NAMES_AR.get(normalize_text(hotel.name), ""),
                ],
            )
            for hotel in hotels
        ],
    )
    if decision.status == "matched" and decision.candidate:
        return next((hotel for hotel in hotels if str(hotel.id) == decision.candidate), None)

    brand_name = find_brand_in_message(
        db=db,
        message=message,
    )

    if brand_name:

        brand_matches = get_hotels_for_brand(
            db=db,
            brand_name=brand_name,
        )

        city_matches = [
            hotel
            for hotel in brand_matches
            if hotel_city_is_mentioned(
                hotel,
                normalized_message,
            )
        ]

        if len(city_matches) == 1:
            return city_matches[0]

    return None


def _fuzzy_hotel_match_allowed(message: str) -> bool:
    """Spelling-tolerant hotel matching is for short messages that name a hotel.

    A long pasted list ("Sea View, Smart Television, ...") would otherwise be "close enough" to
    "Seagate" and trigger a bogus "did you mean...?".
    """
    words = normalize_text(message).split()
    names_brand = bool(re.search(r"rixos|ريكسوس|hotel|فندق|فرع|branch|resort|منتجع", normalize_text(message)))
    comma_list = len(re.findall(r"[A-Za-z][\w\- ]+,", message or "")) >= 3
    return not (comma_list or (len(words) >= 14 and not names_brand))


def get_hotel_match_clarification(db: Session, message: str) -> list:
    """Return candidate properties when fuzzy spelling is not decisive."""
    if not _fuzzy_hotel_match_allowed(message):
        return []
    hotels = get_all_hotels(db=db)
    decision = rank_entities(
        message,
        [
            (
                str(hotel.id),
                [
                    hotel.name,
                    *HOTEL_NAME_ALIASES.get(_unaccent(normalize_text(hotel.name)), []),
                    HOTEL_DISPLAY_NAMES_AR.get(normalize_text(hotel.name), ""),
                ],
            )
            for hotel in hotels
        ],
    )
    if decision.status != "clarify":
        return []
    ids = set(decision.alternatives or ((decision.candidate,) if decision.candidate else ()))
    return [hotel for hotel in hotels if str(hotel.id) in ids]


def find_hotel_in_conversation(
    db: Session,
    conversation_id: int,
):

    messages = get_conversation_messages(
        db=db,
        conversation_id=conversation_id,
    )

    for item in reversed(messages):

        if item.sender_type != "CUSTOMER":
            continue

        hotel = find_hotel_in_message(
            db=db,
            message=item.content,
        )

        if hotel is not None:
            return hotel

    return None


# =========================================================
# 9. Brand detection and branch selection
# =========================================================

def find_brand_in_message(
    db: Session,
    message: str,
):

    normalized_message = normalize_text(message)

    hotels = get_all_hotels(db=db)

    brands = {}

    for hotel in hotels:

        if hotel.brand:

            normalized_brand = normalize_text(
                hotel.brand.name
            )

            if normalized_brand:

                brands[normalized_brand] = hotel.brand.name

    for normalized_brand, original_brand in brands.items():

        if normalized_brand in normalized_message:
            return original_brand

    if "ريكسوس" in normalized_message:
        return "Rixos"

    if "rixos" in normalized_message:
        return "Rixos"

    return None


def find_brand_in_conversation(
    db: Session,
    conversation_id: int,
):

    messages = get_conversation_messages(
        db=db,
        conversation_id=conversation_id,
    )

    for item in reversed(messages):

        if item.sender_type != "CUSTOMER":
            continue

        brand_name = find_brand_in_message(
            db=db,
            message=item.content,
        )

        if brand_name:
            return brand_name

    return None


def get_hotels_for_brand(
    db: Session,
    brand_name: str,
):

    hotels = get_all_hotels(db=db)

    normalized_brand = normalize_text(brand_name)

    return [
        hotel
        for hotel in hotels
        if (
            hotel.brand
            and normalize_text(hotel.brand.name) == normalized_brand
        )
    ]


def get_brand_hotels_in_message_city(
    db: Session,
    brand_name: str,
    message: str,
):

    normalized_message = normalize_text(message)

    return [
        hotel
        for hotel in get_hotels_for_brand(
            db=db,
            brand_name=brand_name,
        )
        if hotel_city_is_mentioned(
            hotel,
            normalized_message,
        )
    ]


def serialize_branch_list(
    hotels: list,
) -> list[dict]:

    return [
        {
            "name": hotel.name,
            "brand": hotel.brand.name if hotel.brand else None,
            "city": hotel.city.name if hotel.city else None,
            "address": hotel.address,
        }
        for hotel in hotels
    ]


def generate_branch_choices_reply(
    hotels: list,
    language: str,
    city_name: str | None = None,
) -> str:

    if language == "Arabic":

        heading = (
            f"لقيت أكتر من فرع في "
            f"{get_city_display_name(city_name, language)}:"
            if city_name
            else "لقيت أكتر من فرع مطابق لطلبك:"
        )

        lines = [
            heading,
            "",
        ]

        for index, hotel in enumerate(
            hotels,
            start=1,
        ):
            city = hotel.city.name if hotel.city else None
            branch_name = get_hotel_display_name(hotel, language)
            if city:
                branch_name = f"{branch_name} - {get_city_display_name(city, language)}"
            lines.append(
                f"{index}. {branch_name}"
            )

        lines.extend([
            "",
            "تقصد أنهي فرع؟",
        ])

        return "\n".join(lines)

    heading = (
        f"I found more than one branch in {city_name}:"
        if city_name
        else "I found more than one matching branch:"
    )

    lines = [
        heading,
        "",
    ]

    for index, hotel in enumerate(
        hotels,
        start=1,
    ):

        city = (
            hotel.city.name
            if hotel.city
            else "City not specified"
        )

        lines.append(
            f"{index}. {hotel.name} - {city}"
        )

    lines.extend([
        "",
        "Which branch do you mean?",
    ])

    return "\n".join(lines)


async def generate_brand_hotels_reply(
    db: Session,
    brand_name: str,
    language: str,
    message: str,
    conversation_context: list[dict] | None = None,
) -> str:

    hotels = get_hotels_for_brand(
        db=db,
        brand_name=brand_name,
    )

    if not hotels:

        return (
            f"مش لاقي فروع مسجلة لعلامة {brand_name} حاليًا."
            if language == "Arabic"
            else f"No registered branches were found for {brand_name}."
        )

    fallback = generate_branch_choices_reply(
        hotels,
        language,
    )
    return fallback


# =========================================================
# 10. Hotel selection replies
# =========================================================

def generate_missing_hotel_reply(
    language: str,
) -> str:

    if language == "Arabic":

        return (
            "أكيد، بس محتاج أعرف تقصد أنهي فرع؟ عندنا فروع في الإسكندرية والعلمين والعلمين الجديدة "
            "وشرم الشيخ والغردقة. قولي المدينة أو اسم الفندق وأجاوبك على طول."
        )

    return (
        "Happy to help, but which branch do you mean? We have hotels in Alexandria, Alamein, "
        "New Alamein, Sharm El Sheikh and Hurghada. Tell me the city or hotel name and I'll answer right away."
    )


def generate_unidentified_other_hotel_reply(
    language: str,
) -> str:

    if language == "Arabic":

        return (
            "أكيد. تقصد أنهي فندق تاني؟ "
            "اكتب اسمه أو المدينة."
        )

    return (
        "Which other hotel do you mean? "
        "Please provide its name or city."
    )



async def generate_hotel_list_reply(
    db: Session,
    language: str,
    message: str,
    conversation_context: list[dict] | None = None,
    brand_filter: str | None = None,
) -> str:
    requested_city = find_city_in_message(db=db, message=message)
    if requested_city:
        hotels = get_hotels_by_city(db=db, city_id=requested_city.id)
    else:
        hotels = get_all_hotels(db=db)

    if brand_filter:
        normalized_brand = normalize_text(brand_filter)
        hotels = [hotel for hotel in hotels if getattr(hotel, "brand", None)
                  and normalize_text(hotel.brand.name) == normalized_brand]
    elif re.search(r"rixos|ريكسوس|ركسوس", normalize_text(message)):
        # Unit-level records may omit the joined brand relation; preserve those
        # supplied rows rather than dropping them without evidence.
        if all(hasattr(hotel, "brand") for hotel in hotels):
            hotels = [hotel for hotel in hotels if hotel.brand and any(
                token in normalize_text(hotel.brand.name) for token in ("rixos", "ريكسوس", "ركسوس")
            )]

    if is_hotel_count_request(message):
        scope = get_city_display_name(requested_city.name, language) if requested_city else ("مصر" if language == "Arabic" else "Egypt")
        count = len({hotel.id for hotel in hotels})
        if language == "Arabic":
            return f"المسجل حاليًا في قاعدة البيانات: {count} فندقًا/فرعًا في {scope}."
        return f"There are {count} hotel/branch records listed for {scope}."

    if not hotels:
        return (
            "قائمة فنادق ريكسوس غير متاحة حاليًا."
            if language == "Arabic"
            else "The Rixos hotel list is not currently available."
        )

    # This is a data-list request: render exactly the active PostgreSQL rows.
    # Sending the list through an LLM risks omission or invented properties.
    fallback_lines = [
        "الفنادق المسجلة حاليًا:" if language == "Arabic" else "Rixos hotels currently listed:"
    ]
    for hotel in hotels:
        city = None
        if hotel.city:
            city = hotel.city.name if language == "Arabic" else (hotel.city.name_en or hotel.city.name)
        displayed_name = get_hotel_display_name(hotel, language)
        if displayed_name != hotel.name:
            displayed_name = f"{displayed_name} ({hotel.name})"
        fallback_lines.append(f"- {displayed_name}" + (f" — {city}" if city else ""))
    return "\n".join(fallback_lines)


# =========================================================
# 11. Facility matching
# =========================================================

def resolve_requested_facility(message: str) -> MatchDecision:
    normalized_message = normalize_text(message)
    matches = []
    for facility_name, keywords in FACILITY_KEYWORDS.items():
        for keyword in keywords:
            normalized_keyword = normalize_text(keyword)
            if f" {normalized_keyword} " in f" {normalized_message} ":
                matches.append((len(normalized_keyword), facility_name))
    if matches:
        matches.sort(reverse=True)
        return MatchDecision("matched", matches[0][1], 0.99, "phrase")
    return rank_entities(
        message,
        [(name, keywords) for name, keywords in FACILITY_KEYWORDS.items()],
    )


def find_requested_facility(message: str):
    decision = resolve_requested_facility(message)
    return decision.candidate if decision.status == "matched" else None


def get_facility_code(
    facility: dict,
) -> str:

    return normalize_text(
        facility.get("code", "")
    ).replace(
        " ",
        "_",
    )


def get_facility_arabic_name(
    facility: dict,
    requested_facility: str | None = None,
) -> str:

    code = get_facility_code(facility).upper()

    stored_arabic_name = str(facility.get("name_ar") or "").strip()
    if stored_arabic_name and normalize_text(stored_arabic_name) != normalize_text("مرفق الفندق"):
        return stored_arabic_name

    if code in FACILITY_NAMES_AR:
        return FACILITY_NAMES_AR[code]

    if requested_facility:

        translated = FACILITY_NAMES_BY_KEY.get(requested_facility)
        if translated:
            return translated

    normalized_name = normalize_text(
        facility.get("name", "")
    )

    for facility_key, arabic_name in FACILITY_NAMES_BY_KEY.items():

        if normalized_name == normalize_text(facility_key):
            return arabic_name

    return unknown_arabic_record("facility")


# =========================================================
# 12. Facility replies
# =========================================================

def _is_latin(text: Any) -> bool:
    return bool(re.search(r"[A-Za-z]", str(text or ""))) and not re.search(r"[\u0600-\u06ff]", str(text or ""))


def describe_facility_fallback(facility: dict, display_name: str, hotel_name: str, language: str) -> str:
    """One facility, described with its own registered details (location, hours, charges, attributes)."""
    arabic = language == "Arabic"
    name = get_facility_arabic_name(facility) if arabic else facility.get("name", "")
    attrs = facility.get("attributes") or {}
    hours = facility.get("operating_hours") or {}
    lines = [
        (f"{name} موجود في {display_name}." if facility.get("is_available") else f"{name} غير متاح في {display_name}.")
        if arabic else
        (f"{name} is available at {hotel_name}." if facility.get("is_available") else f"{name} is not available at {hotel_name}.")
    ]
    if facility.get("description") and not arabic:
        lines.append(str(facility["description"]))
    if arabic:
        if attrs.get("depth_min_m") is not None:
            lines.append(f"العمق من {attrs['depth_min_m']:g} إلى {attrs['depth_max_m']:g} متر، للأطفال حتى 12 سنة." if attrs.get("age_range") == "up to 12" else f"العمق من {attrs['depth_min_m']:g} إلى {attrs['depth_max_m']:g} متر.")
        if attrs.get("heated") is True: lines.append("المسبح مُدفأ.")
        if attrs.get("adult_supervision_required"): lines.append("لازم يكون الأطفال مع شخص بالغ طول الوقت.")
        if attrs.get("lifeguard_on_duty"): lines.append("يوجد منقذ.")
        location = attrs.get("location_ar") or (facility.get("location") if not _is_latin(facility.get("location")) else None)
        if location: lines.append(f"المكان: {location}.")
        if attrs.get("extras_ar"): lines.append(f"المميزات: {attrs['extras_ar']}.")
        if hours.get("daily"): lines.append(f"المواعيد: {hours['daily']}.")
        if facility.get("additional_charge") is False: lines.append("بدون رسوم إضافية.")
        elif facility.get("additional_charge"): lines.append("قد تُطبق رسوم إضافية.")
        if facility.get("reservation_required"): lines.append("يلزم الحجز المسبق.")
    else:
        if attrs.get("depth_min_m") is not None and not facility.get("description"):
            lines.append(f"Depth: {attrs['depth_min_m']:g}-{attrs['depth_max_m']:g} m; age range: {attrs.get('age_range', 'children')}.")
        if attrs.get("heated") is True: lines.append("The pool is heated.")
        if attrs.get("adult_supervision_required") and not facility.get("description"): lines.append("Children must be supervised by an adult.")
        if attrs.get("lifeguard_on_duty"): lines.append("A lifeguard is on duty.")
        if facility.get("location"): lines.append(f"Location: {facility['location']}.")
        if attrs.get("extras"): lines.append(f"Features: {attrs['extras']}.")
        if hours.get("daily"): lines.append(f"Hours: {hours['daily']}.")
        if facility.get("additional_charge") is False: lines.append("No additional charge.")
        elif facility.get("additional_charge"): lines.append("Additional charges may apply.")
        if facility.get("reservation_required"): lines.append("Advance reservation is required.")
    return " ".join(lines)


def resolve_all_requested_facilities(message: str) -> list[str]:
    """Every distinct facility named in the message ("جيم وسبا" asks about two)."""
    padded = f" {normalize_text(message)} "
    padded = re.sub(r"\sو(?=\S)", " ", padded)  # "جيم وسبا" -> "جيم سبا"
    hits: list[tuple[str, str]] = []
    for key, keywords in FACILITY_KEYWORDS.items():
        for keyword in keywords:
            nk = normalize_text(keyword)
            if f" {nk} " in padded or (len(nk) > 2 and re.search(rf"(?<![\w]){re.escape(nk)}", padded) and " " not in nk and nk in padded):
                hits.append((key, nk))
                break
    # "kids pool" contains "pool": keep the more specific facility only
    return [key for key, kw in hits if not any(kw != other and kw in other for _, other in hits)]


async def generate_facility_reply(
    db: Session,
    message: str,
    language: str,
    hotel_name: str,
    display_hotel_name: str | None = None,
    conversation_context: list[dict] | None = None,
) -> str:

    display_name = display_hotel_name or hotel_name

    result = get_hotel_facilities_by_name(
        db=db,
        hotel_name=hotel_name,
    )

    if result is None:

        return (
            "لم أتمكن من العثور على بيانات الفندق المطلوبة."
            if language == "Arabic"
            else "I could not find the requested hotel's information."
        )

    facilities = result["facilities"]

    requested_facility_decision = resolve_requested_facility(message)
    if requested_facility_decision.status == "clarify":
        alternatives = requested_facility_decision.alternatives or (
            (requested_facility_decision.candidate,)
            if requested_facility_decision.candidate else ()
        )
        option_names = [
            FACILITY_NAMES_BY_KEY.get(item, item)
            if language == "Arabic" else item
            for item in alternatives
        ]
        choices = " أو ".join(option_names) if language == "Arabic" else " or ".join(option_names)
        if language == "Arabic":
            return f"هل تقصد {choices}؟ لم أتمكن من مطابقة الكلمة بثقة كافية."
        return f"Did you mean {choices}? I could not match that spelling with enough confidence."
    requested_facility = requested_facility_decision.candidate if requested_facility_decision.status == "matched" else None

    if requested_facility:

        expected_code = normalize_text(
            requested_facility.replace(" ", "_")
        )

        matching_facilities = [
            facility
            for facility in facilities
            if get_facility_code(facility) == expected_code
        ]

        if not matching_facilities:

            fallback = (
                f"لا تتوفر لدي معلومات مؤكدة عن "
                f"{FACILITY_NAMES_BY_KEY.get(requested_facility, requested_facility)} "
                f"في {display_name}."
                if language == "Arabic"
                else f"I do not have confirmed information about "
                f"{requested_facility} at {hotel_name}."
            )

            return await try_generate_grounded_reply(
                fallback_reply=fallback,
                customer_message=message,
                language=language,
                conversation_context=conversation_context,
                additional_data={
                    "requested_facility": requested_facility,
                    "facility_information_found": False,
                },
                hotel_facilities=facilities,
            )

    all_requested = resolve_all_requested_facilities(message)
    if len(all_requested) > 1:
        described = []
        for key in all_requested:
            code = normalize_text(key.replace(" ", "_"))
            found = next((f for f in facilities if get_facility_code(f) == code), None)
            if found is not None:
                described.append(describe_facility_fallback(found, display_name, hotel_name, language))
            else:
                described.append(
                    f"{FACILITY_NAMES_BY_KEY.get(key, key)} مش موجود في {display_name}." if language == "Arabic"
                    else f"{key.title()} is not listed at {hotel_name}."
                )
        return await try_generate_grounded_reply(
            fallback_reply="\n".join(described),
            customer_message=message,
            language=language,
            conversation_context=conversation_context,
            hotel_facilities=facilities,
            additional_data={"requested_facility": ", ".join(all_requested), "facility_information_found": True},
        )

    if requested_facility == "restaurant":
        restaurant_rows = get_hotel_restaurants(db, result["hotel_id"])
        return await try_generate_grounded_reply(
            fallback_reply=format_restaurants_reply(restaurant_rows, display_name, language),
            customer_message=message,
            language=language,
            conversation_context=conversation_context,
            hotel_facilities=facilities,
            additional_data={
                "requested_facility": requested_facility,
                "facility_information_found": True,
                "restaurants": restaurant_rows,
            },
        )

    if requested_facility and matching_facilities:
        fallback = describe_facility_fallback(matching_facilities[0], display_name, hotel_name, language)
        return await try_generate_grounded_reply(
            fallback_reply=fallback,
            customer_message=message,
            language=language,
            conversation_context=conversation_context,
            hotel_facilities=matching_facilities,
            additional_data={
                "requested_facility": requested_facility,
                "facility_information_found": True,
            },
        )

    if language == "Arabic":

        fallback_lines = [
            f"المرافق المسجلة في {display_name}:"
        ]

        for facility in facilities:

            name = get_facility_arabic_name(facility)

            status = (
                "متاح"
                if facility["is_available"]
                else "غير متاح"
            )

            fallback_lines.append(
                f"- {name}: {status}"
            )

    else:

        fallback_lines = [
            f"Recorded facilities at {hotel_name}:"
        ]

        for facility in facilities:

            status = (
                "Available"
                if facility["is_available"]
                else "Not available"
            )

            fallback_lines.append(
                f"- {facility['name']}: {status}"
            )

    fallback = "\n".join(fallback_lines)

    return await try_generate_grounded_reply(
        fallback_reply=fallback,
        customer_message=message,
        language=language,
        conversation_context=conversation_context,
        hotel_facilities=facilities,
        additional_data={
            "requested_facility": requested_facility,
            "facility_information_found": True,
        },
    )


# =========================================================
# 13. Hotel information replies
# =========================================================


async def fetch_scoped_rag_evidence(
    db: Session,
    message: str,
    hotel,
    booking_context: dict | None = None,
    *,
    max_evidence: int = 5,
) -> list[dict]:
    """Retrieve descriptive RAG passages scoped to one confirmed hotel.

    Uses the latest message plus booking_context to decide explicit vs inherited
    hotel/city scope. Returns only evidence whose hotel_id (and city_id when
    present) match the resolved property. Intended for descriptive knowledge
    only — never as a source of prices, availability, capacity, or other
    structured SQL facts.
    """
    mentioned_hotel = find_hotel_in_message(db, message)
    mentioned_city = find_city_in_message(db, message)
    explicit_hotel_id = (
        hotel.id if mentioned_hotel is not None and mentioned_hotel.id == hotel.id else None
    )
    explicit_city_id = (
        mentioned_city.id if mentioned_city is not None and mentioned_city.id == hotel.city_id else None
    )
    # A city-only request may resolve to one branch in the dispatcher.
    # Pin retrieval to that resolved branch as well as the explicitly
    # requested city so sibling hotels cannot enter its evidence set.
    if explicit_hotel_id is None and explicit_city_id is not None:
        explicit_hotel_id = hotel.id
    context_hotel_id = None
    context_city_id = None
    if explicit_hotel_id is None and explicit_city_id is None:
        saved_hotel_id = (booking_context or {}).get("current_hotel_id")
        saved_city_id = (booking_context or {}).get("current_city_id")
        if saved_hotel_id is not None and str(saved_hotel_id) == str(hotel.id):
            context_hotel_id = hotel.id
            context_city_id = hotel.city_id
        elif saved_city_id is not None and str(saved_city_id) == str(hotel.city_id):
            context_city_id = hotel.city_id
        else:
            # A hotel resolved by the dispatcher is still a hard scope,
            # even when older clients do not supply booking context.
            context_hotel_id = hotel.id

    try:
        retrieved = await retrieve_evidence(
            message,
            explicit_hotel_id=explicit_hotel_id,
            explicit_city_id=explicit_city_id,
            context_hotel_id=context_hotel_id,
            context_city_id=context_city_id,
            max_evidence=max_evidence,
        )
    except Exception as error:
        # RAG is an optional descriptive fallback. An unavailable index
        # must leave the existing SQL-backed answer path usable.
        logger.warning(
            "hotel_rag_evidence_unavailable reason=%s hotel_id=%s",
            type(error).__name__, hotel.id,
        )
        return []

    # Defense in depth: only attach evidence that belongs to this resolved
    # property and its city, even if an index entry has bad metadata.
    return [
        item for item in retrieved
        if str(item.get("hotel_id")) == str(hotel.id)
        and (item.get("city_id") is None or str(item.get("city_id")) == str(hotel.city_id))
    ]


async def generate_hotel_information_reply(
    db: Session,
    message: str,
    language: str,
    intent: str,
    hotel,
    conversation_context: list[dict] | None = None,
    booking_context: dict | None = None,
) -> str:

    hotel_info = get_hotel_information(
        db=db,
        hotel_id=hotel.id,
    )

    if hotel_info is None:

        return (
            "لم أتمكن من العثور على بيانات الفندق."
            if language == "Arabic"
            else "I could not find the hotel's information."
        )

    if intent == "HOTEL_LOCATION_INQUIRY":
        city_obj = getattr(hotel, "city", None)
        hotel_info["city_display"] = (
            get_city_display_name(city_obj.name_en, language)
            if city_obj is not None and language == "Arabic"
            else city_obj.name_en if city_obj is not None
            else hotel_info.get("city")
        )
        # Location is a structured SQL answer. Return the shared formatter
        # directly so the planner, RAG, and response model cannot replace a
        # branch-specific map link with a guessed or neighboring location.
        return format_location_reply(
            hotel_info,
            get_hotel_display_name(hotel, language),
            get_hotel_airports(db, hotel.id),
            language,
        )

    # These normalized records are supplied as structured facts, not copied
    # into code or used as answers without the grounded response validator.
    hotel_content = {
        "hotel_policies": get_hotel_policies(db, hotel.id),
        "restaurants": get_hotel_restaurants(db, hotel.id),
        "faqs": search_hotel_faqs(
            db,
            hotel.id,
            "ar" if language == "Arabic" else "en",
            limit=20,
        ),
        "room_inventory": get_room_inventory(db, hotel.id),
    }

    # The structured dispatchers (location, contact, transport, policy, etc.)
    # remain authoritative. RAG is only a fallback for descriptive questions
    # whose matching SQL-backed description/service data is absent.
    descriptive_intents = {
        "HOTEL_GENERAL_INQUIRY",
        "HOTEL_REVIEW_INQUIRY",
        "HOTEL_SERVICE_INQUIRY",
        "OTHER_HOTEL_INQUIRY",
    }
    profile_description = str(hotel_info.get("description") or "").strip()
    profile_highlights = hotel_info.get("highlights") or []
    profile_services = str(hotel_info.get("service_information") or "").strip()
    sql_descriptive_data = bool(
        profile_description or profile_highlights or profile_services
        or hotel_content["faqs"] or hotel_content["restaurants"]
    )
    if intent == "HOTEL_REVIEW_INQUIRY":
        # The structured hotel lookup has no customer-review records, so a
        # profile description cannot by itself answer a review question.
        sql_descriptive_data = False
    elif intent == "HOTEL_SERVICE_INQUIRY":
        facility_result = get_hotel_facilities_by_name(db=db, hotel_name=hotel.name) or {}
        sql_descriptive_data = sql_descriptive_data or any(
            row.get("is_available") for row in facility_result.get("facilities", [])
        )

    if intent in descriptive_intents and not sql_descriptive_data:
        # Single scoped retrieval path: booking_context + message resolve the
        # hotel/city hard scope; only matching descriptive passages are attached.
        scoped_evidence = await fetch_scoped_rag_evidence(
            db, message, hotel, booking_context, max_evidence=5,
        )
        if scoped_evidence:
            hotel_content["rag_evidence"] = scoped_evidence
    restaurant_match = rank_entities(
        message,
        [
            (restaurant["name"], [restaurant["name"]])
            for restaurant in hotel_content["restaurants"]
        ],
    )
    if restaurant_match.status == "clarify":
        candidates = restaurant_match.alternatives or (
            (restaurant_match.candidate,) if restaurant_match.candidate else ()
        )
        if language == "Arabic":
            return "هل تقصد مطعم " + " أم ".join(candidates) + "؟"
        return "Which restaurant did you mean: " + " or ".join(candidates) + "?"
    if restaurant_match.status == "matched" and restaurant_match.candidate:
        hotel_content["matched_restaurant_record"] = next(
            (row for row in hotel_content["restaurants"] if row["name"] == restaurant_match.candidate),
            None,
        )

    if intent == "HOTEL_TRANSPORTATION_INQUIRY":

        all_airports = get_hotel_airports(db, hotel.id)
        airports, _airport_code, _vehicle_type = resolve_transport_selection(
            all_airports, message, booking_context, hotel.id
        )
        hotel_content["airports"] = airports
        fallback = format_transport_reply(airports, get_hotel_display_name(hotel, language), language)

        additional_data = {
            "requested_information": "transportation",
            "verified_transportation_data_available": has_displayable_transfer_options(airports),
            **hotel_content,
        }

    elif intent == "HOTEL_POLICY_INQUIRY":

        fallback = format_policy_reply(hotel_content["hotel_policies"], message, language)

        additional_data = {
            "requested_information": "hotel_policy",
            "verified_policy_data_available": bool(hotel_content["hotel_policies"]),
            **hotel_content,
        }

    elif intent in {
        "HOTEL_REVIEW_INQUIRY",
        "HOTEL_SERVICE_INQUIRY",
        "OTHER_HOTEL_INQUIRY",
    }:

        fallback = (
            "لا تتوفر لدي معلومات موثقة كافية للإجابة عن هذا الاستفسار حاليًا."
            if language == "Arabic"
            else "I do not currently have enough verified information to answer this question."
        )

        additional_data = {
            "requested_information": intent,
            "verified_information_available": False,
            **hotel_content,
        }

    else:
        display_name = get_hotel_display_name(hotel, language)
        city_obj = getattr(hotel, "city", None)
        hotel_info["city_display"] = (get_city_display_name(city_obj.name_en, language) if language == "Arabic" else city_obj.name_en) if city_obj is not None else hotel_info.get("city")
        profile = getattr(hotel, "profile", None)
        hotel_info["description_ar"] = getattr(profile, "description_ar", None)
        hotel_info["highlights_ar"] = getattr(profile, "highlights_ar", None) or []
        airports = get_hotel_airports(db, hotel.id)
        inventory = hotel_content.get("room_inventory") or {}
        if is_booking_intent(message):
            fallback = format_booking_guidance(display_name, language)
        elif intent == "HOTEL_LOCATION_INQUIRY":
            fallback = format_location_reply(hotel_info, display_name, airports, language)
        elif intent == "HOTEL_CONTACT_INQUIRY":
            fallback = format_contact_reply(hotel_info, display_name, language)
        else:
            facility_rows = (get_hotel_facilities_by_name(db=db, hotel_name=hotel.name) or {}).get("facilities", [])
            names = [
                (get_facility_arabic_name(f) if language == "Arabic" else f["name"])
                for f in facility_rows if f.get("is_available")
            ]
            fallback = format_hotel_overview(
                hotel_info, display_name, names, hotel_content["restaurants"], inventory, airports, language,
            )

        additional_data = {
            "requested_information": intent,
            **hotel_content,
        }

        if intent == "HOTEL_LOCATION_INQUIRY":

            additional_data["google_maps_url"] = hotel_info.get(
                "google_maps_url"
            )

        if intent == "HOTEL_CONTACT_INQUIRY":

            additional_data["phone"] = hotel_info.get("phone")

            additional_data["email"] = hotel_info.get("email")

    return await try_generate_grounded_reply(
        fallback_reply=fallback,
        customer_message=message,
        language=language,
        conversation_context=conversation_context,
        hotel=hotel_info,
        additional_data=additional_data,
    )


# =========================================================
# 14. Room replies
# =========================================================

def build_room_information_results(
    hotel,
    rooms: list,
) -> list[dict]:

    results = []

    for room in rooms:

        features = []

        for link in getattr(room, "feature_links", []) or []:

            # A relationship row alone is not evidence that the feature is
            # currently offered. Keep the same active/available semantics as
            # room search and the database-backed feature query.
            if (
                link.is_available
                and link.feature
                and link.feature.is_active
            ):
                features.append(link.feature)

        room_hotel = hotel or room.property
        results.append({
            "room_type": room,
            "hotel": room_hotel,
            "city": room_hotel.city if room_hotel else None,
            "brand": room_hotel.brand if room_hotel else None,
            "features": features,
            "availability": None,
            "prices": [],
        })

    return results


def _feature_name_tokens(room) -> list[str]:
    names = []
    for link in (getattr(room, "feature_links", []) or []):
        if not getattr(link, "is_available", False):
            continue
        feature = getattr(link, "feature", None)
        if not feature or not getattr(feature, "is_active", False):
            continue
        names.append(str(getattr(feature, "name", "") or "").strip())
    return [n for n in names if n]


def format_room_details_fallback(rooms: list, language: str, base_prices_by_room: dict[int, Any] | None = None) -> str:
    """Render registered room facts and persisted prices only."""
    arabic = language == "Arabic"
    label = lambda en, ar: ar if arabic else en
    lines = [label(f"Room options ({len(rooms)})", f"\u062e\u064a\u0627\u0631\u0627\u062a \u0627\u0644\u063a\u0631\u0641 ({len(rooms)})"), ""]
    for room in rooms:
        translated_name = (getattr(room, "name_ar", None) or translate_room_name(room.name)) if arabic else None
        name = room.name if not arabic or not translated_name else f"{room.name} ({translated_name})"
        lines.append(f"\u2022 {name}")
        fields = [
            ("Size", "\u0627\u0644\u0645\u0633\u0627\u062d\u0629", (f"{float(room.room_size_sqm):g}" if getattr(room, "room_size_sqm", None) else None), (" \u0645\u00b2" if arabic else " m\u00b2")),
            ("Maximum occupancy", "\u0627\u0644\u0633\u0639\u0629 \u0627\u0644\u0642\u0635\u0648\u0649", getattr(room, "max_occupancy", None), ""),
            ("Maximum adults", "\u0627\u0644\u0628\u0627\u0644\u063a\u0648\u0646", getattr(room, "max_adults", None), ""),
            ("Maximum children", "\u0627\u0644\u0623\u0637\u0641\u0627\u0644", getattr(room, "max_children", None), ""),
            ("Bed configuration", "\u062a\u0643\u0648\u064a\u0646 \u0627\u0644\u0623\u0633\u0631\u0651\u0629", bed_text(getattr(room, "bed_type", None), arabic) if getattr(room, "bed_type", None) else None, ""),
            ("View", "\u0627\u0644\u0625\u0637\u0644\u0627\u0644\u0629", view_text(getattr(room, "view_type", None), arabic), ""),
            ("Bedrooms", "\u063a\u0631\u0641 \u0627\u0644\u0646\u0648\u0645", getattr(room, "bedroom_count", None), ""),
            ("Bathrooms", "\u0627\u0644\u062d\u0645\u0627\u0645\u0627\u062a", getattr(room, "bathroom_count", None), ""),
        ]
        units = getattr(room, "unit_count", None)
        if units:
            fields.append(("Rooms of this type", "عدد الغرف من هذا النوع", units, ""))
        for en, ar, val, suffix in fields:
            if val is not None and val != "": lines.append(f"  {label(en, ar)}: {val}{suffix}")
            elif en != "Rooms of this type": lines.append(f"  {label(en, ar)}: {label('not recorded', '\u063a\u064a\u0631 \u0645\u0633\u062c\u0644')}")
        accommodation_type = getattr(room, "accommodation_type", None)
        if accommodation_type:
            localized_type = localize_catalog_term(str(accommodation_type), language, code=str(accommodation_type)) if arabic else str(accommodation_type)
            lines.append(f"  {label('Accommodation type', '\u0646\u0648\u0639 \u0627\u0644\u0648\u062d\u062f\u0629')}: {localized_type or unknown_arabic_record('type')}")
        room_category = getattr(room, "room_category", None)
        if room_category:
            localized_category = localize_catalog_term(str(room_category), language, code=str(room_category)) if arabic else str(room_category)
            lines.append(f"  {label('Room category', '\u0641\u0626\u0629 \u0627\u0644\u063a\u0631\u0641\u0629')}: {localized_category or unknown_arabic_record('type')}")
        binary_fields = (
            ("has_balcony", "Balcony", "\u0634\u0631\u0641\u0629"),
            ("has_terrace", "Terrace", "\u062a\u0631\u0627\u0633"),
            ("has_living_area", "Separate living area", "\u0645\u0646\u0637\u0642\u0629 \u0645\u0639\u064a\u0634\u0629 \u0645\u0646\u0641\u0635\u0644\u0629"),
            ("has_dining_area", "Dining area", "\u0645\u0646\u0637\u0642\u0629 \u0637\u0639\u0627\u0645"),
            ("has_kitchenette", "Kitchenette", "\u0645\u0637\u0628\u062e \u0635\u063a\u064a\u0631"),
            ("has_private_pool", "Private pool", "\u0645\u0633\u0628\u062d \u062e\u0627\u0635"),
        )
        for field, en, ar in binary_fields:
            value = getattr(room, field, None)
            rendered = label("not recorded" if value is None else ("yes" if value else "no"),
                             "\u063a\u064a\u0631 \u0645\u0633\u062c\u0644" if value is None else ("\u0646\u0639\u0645" if value else "\u0644\u0627"))
            lines.append(f"  {label(en, ar)}: {rendered}")
        pool = {"PRIVATE_POOL": label("Private pool", "\u0645\u0633\u0628\u062d \u062e\u0627\u0635"), "SWIM_UP_SHARED": label("Swim-up access", "\u062f\u062e\u0648\u0644 \u0645\u0628\u0627\u0634\u0631 \u0644\u0644\u0645\u0633\u0628\u062d"), "SHARED_POOL_ACCESS": label("Shared pool access", "\u062f\u062e\u0648\u0644 \u0625\u0644\u0649 \u0645\u0633\u0628\u062d \u0645\u0634\u062a\u0631\u0643")}.get(getattr(room, "pool_access_type", None))
        if pool: lines.append(f"  {label('Pool access', '\u0627\u0644\u0648\u0635\u0648\u0644 \u0625\u0644\u0649 \u0627\u0644\u0645\u0633\u0628\u062d')}: {pool}")
        amenities = list(getattr(room, "indoor_amenities", None) or []) + list(getattr(room, "outdoor_amenities", None) or []) + _feature_name_tokens(room)
        if arabic:
            amenities = [FEATURE_AR_BY_NAME.get(str(a)) or localize_catalog_term(str(a), language) or unknown_arabic_record("feature") for a in amenities]
        if amenities: lines.append(f"  {label('Amenities and highlights', '\u0627\u0644\u062a\u062c\u0647\u064a\u0632\u0627\u062a \u0648\u0627\u0644\u0645\u0645\u064a\u0632\u0627\u062a')}: {', '.join(dict.fromkeys(map(str, amenities)))}")
        else: lines.append(f"  {label('Amenities and highlights', '\u0627\u0644\u062a\u062c\u0647\u064a\u0632\u0627\u062a \u0648\u0627\u0644\u0645\u0645\u064a\u0632\u0627\u062a')}: {label('not recorded', '\u063a\u064a\u0631 \u0645\u0633\u062c\u0644')}")
        services = [
            (localize_catalog_term(str(value), language) or unknown_arabic_record("service")) if arabic else str(value)
            for value in (getattr(room, "included_services", None) or []) if value
        ]
        if services:
            lines.append(f"  {label('Services', '\u0627\u0644\u062e\u062f\u0645\u0627\u062a')}: {', '.join(services)}")
        else:
            lines.append(f"  {label('Services', '\u0627\u0644\u062e\u062f\u0645\u0627\u062a')}: {label('not recorded', '\u063a\u064a\u0631 \u0645\u0633\u062c\u0644')}")
        if base_prices_by_room is not None:
            price = base_prices_by_room.get(room.id)
            if price is None:
                lines.append(label("  Base price: not available in the database", "  \u0627\u0644\u0633\u0639\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a \u063a\u064a\u0631 \u0645\u062a\u0627\u062d \u0641\u064a \u0642\u0627\u0639\u062f\u0629 \u0627\u0644\u0628\u064a\u0627\u0646\u0627\u062a \u062d\u0627\u0644\u064a\u064b\u0627"))
            else:
                sample = getattr(room, "base_price_data_status", None) == "SAMPLE"
                marker = ""
                lines.append(("  \u0627\u0644\u0633\u0639\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a \u0644\u0644\u063a\u0631\u0641\u0629: " if arabic else "  Room base price: ") + format_money(price, arabic) + marker)
        lines.append("")
    return "\n".join(lines).rstrip()

def translate_room_name(name: str) -> str:
    """Translate common room-name terms while retaining proper names."""
    translated = arabic_room_name(name)
    if translated != name:
        return translated
    replacements = (
        (r"\bOne Bedroom\b", "غرفة نوم واحدة"), (r"\bTwo Bedroom\b", "غرفتا نوم"),
        (r"\bThree Bedroom\b", "ثلاث غرف نوم"), (r"\bFour Bedroom\b", "أربع غرف نوم"),
        (r"\bRoyal\b", "ملكي"), (r"\bPresidential\b", "رئاسي"),
        (r"\bFamily\b", "عائلي"), (r"\bJunior Suite\b", "جناح جونيور"),
        (r"\bSuite\b", "جناح"), (r"\bVilla\b", "فيلا"), (r"\bRoom\b", "غرفة"),
        (r"\bGarden View\b", "بإطلالة على الحديقة"), (r"\bSea View\b", "بإطلالة على البحر"),
        (r"\bPool View\b", "بإطلالة على المسبح"), (r"\bPanoramic Sea View\b", "بإطلالة بانورامية على البحر"),
        (r"\bDeluxe\b", "ديلوكس"), (r"\bSuperior\b", "سوبيريور"),
        (r"\bStandard\b", "قياسية"), (r"\bPremium\b", "مميزة"),
        (r"\bAccessible\b", "مهيأة لسهولة الوصول"), (r"\bSwim-Up\b", "بمدخل مباشر للمسبح"),
        (r"\bPrivate Pool\b", "بمسبح خاص"), (r"\bSignature\b", "سيجنتشر"),
    )
    translated = name
    for pattern, replacement in sorted(replacements, key=lambda item: len(item[0]), reverse=True):
        translated = re.sub(pattern, replacement, translated, flags=re.IGNORECASE)
    return translated


def format_room_base_prices(db: Session, rooms: list, language: str) -> dict[int, Any]:
    """Return persisted, provenance-labelled room base prices from PostgreSQL."""
    room_ids = [room.id for room in rooms]
    if not room_ids:
        return {}
    records = db.scalars(select(RoomType).where(
        RoomType.id.in_(room_ids),
        RoomType.base_price.is_not(None),
        RoomType.base_price_currency_code == "EGP",
        RoomType.base_price_source.is_not(None),
        RoomType.base_price_data_status.in_(["SAMPLE", "VERIFIED"]),
        RoomType.base_price_verified_at.is_not(None),
    )).all()
    return {room.id: room.base_price for room in records}


def format_room_price_rationale(rooms: list, prices: dict[int, Any], language: str) -> str:
    """Explain observable room differences without inventing hotel pricing rules."""
    priced = [room for room in rooms if prices.get(room.id) is not None]
    if len(priced) < 2:
        return "I need two registered room prices to compare them." if language != "Arabic" else "أحتاج سعرين مسجلين للمقارنة بينهما."
    high = max(priced, key=lambda room: prices[room.id])
    low = min(priced, key=lambda room: prices[room.id])
    arabic = language == "Arabic"
    high_name = getattr(high, "name_ar", None) or high.name if arabic else high.name
    low_name = getattr(low, "name_ar", None) or low.name if arabic else low.name
    delta = Decimal(str(prices[high.id])) - Decimal(str(prices[low.id]))
    facts = []
    high_area, low_area = getattr(high, "room_size_sqm", None), getattr(low, "room_size_sqm", None)
    if high_area is not None and low_area is not None and high_area != low_area:
        facts.append(
            (f"مساحة {high_name} {high_area} م² مقابل {low_area} م²" if arabic
             else f"{high_name} has {high_area} m² versus {low_area} m²")
        )
    high_beds, low_beds = getattr(high, "bedroom_count", None), getattr(low, "bedroom_count", None)
    if high_beds is not None and low_beds is not None and high_beds != low_beds:
        facts.append(
            (f"{high_name}: {high_beds} غرف نوم، مقابل {low_name}: {low_beds}" if arabic
             else f"{high_name} has {high_beds} bedrooms versus {low_name}'s {low_beds}")
        )
    high_view, low_view = getattr(high, "view_type", None), getattr(low, "view_type", None)
    if high_view and low_view and normalize_text(str(high_view)) != normalize_text(str(low_view)):
        facts.append(
            (f"الإطلالة المسجلة {high_view} مقابل {low_view}" if arabic
             else f"the recorded views are {high_view} versus {low_view}")
        )
    high_pool, low_pool = getattr(high, "pool_access_type", None), getattr(low, "pool_access_type", None)
    if high_pool and low_pool and high_pool != low_pool:
        facts.append(
            (f"وصول المسبح المسجل مختلف ({high_pool} مقابل {low_pool})" if arabic
             else f"their recorded pool access differs ({high_pool} versus {low_pool})")
        )
    comparison = "; ".join(facts) if facts else (
        "لا توجد فروق مواصفات مسجلة تفسر فرق السعر." if arabic
        else "No registered room-specification differences explain the price gap."
    )
    if arabic:
        return (
            f"سعر {high_name} هو {format_money(prices[high.id], True)}، وسعر {low_name} هو {format_money(prices[low.id], True)}؛ "
            f"الفرق {format_money(delta, True)}. المسجل عن الغرف: {comparison}. "
            "قاعدة البيانات لا تسجل سبب التسعير الرسمي، لذلك لا أقدر أنسب فرق السعر لسبب آخر."
        )
    return (
        f"{high_name} is {format_egp(prices[high.id])}, compared with {low_name} at {format_egp(prices[low.id])} "
        f"(a {format_egp(delta)} difference). The registered room differences are: {comparison}. "
        "The database does not record the hotel's official pricing rationale, so I can't attribute the gap to an unrecorded factor."
    )

def deduplicate_rate_plans(plans: list) -> list:
    """Collapse duplicate rows only when price and booking terms are identical."""
    unique = []
    seen = set()
    for plan in plans:
        key = (
            plan.meal_plan,
            str(plan.base_price),
            plan.free_cancellation_before_hours,
            bool(plan.requires_prepayment),
            str(getattr(plan, "base_price_data_status", None) or getattr(plan, "data_status", "SAMPLE")).upper(),
        )
        if key not in seen:
            seen.add(key)
            unique.append(plan)
    return unique


def format_meal_plan_name(meal_plan: str | None, language: str) -> str:
    if language != "Arabic":
        return str(meal_plan or "Rate plan")
    return {
        "ROOM_ONLY": "إقامة بدون وجبات",
        "BREAKFAST": "إفطار",
        "HALF_BOARD": "إفطار وعشاء",
        "FULL_BOARD": "إفطار وغداء وعشاء",
        "ALL_INCLUSIVE": "إقامة شاملة",
    }.get(str(meal_plan or "").upper(), "خطة الوجبات المسجلة")


def format_rate_plan_terms(plan, language: str) -> str | None:
    name_and_description = normalize_text(f"{getattr(plan, 'name', '') or ''} {getattr(plan, 'description', '') or ''}")
    requires_prepayment = bool(getattr(plan, "requires_prepayment", False))
    cancellation_hours = getattr(plan, "free_cancellation_before_hours", None)
    if language == "Arabic":
        if requires_prepayment:
            if "non refundable" in name_and_description or "nonrefundable" in name_and_description or "غير قابل للاسترداد" in name_and_description:
                return "شراء مسبق، غير قابل للاسترداد ويتطلب الدفع المسبق"
            return "يتطلب الدفع المسبق"
        if cancellation_hours:
            return f"مرن مع إلغاء مجاني قبل الوصول بـ{cancellation_hours} ساعة"
        return None
    if requires_prepayment:
        if "non refundable" in name_and_description or "nonrefundable" in name_and_description:
            return "Advance purchase, non-refundable, prepayment required"
        return "Prepayment required"
    if cancellation_hours:
        return f"Flexible; free cancellation until {cancellation_hours} hours before arrival"
    return None


def build_room_price_comparison_reply(db: Session, hotel, language: str, conversation_id: str | None = None, message: str = "") -> str:
    """Compare only named or context-selected rooms using fixed base prices."""
    rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
    if not rooms:
        return "?? ??? ????? ??? ????? ???? ??????." if language == "Arabic" else "I couldn't find any listed room types at this hotel."
    named_ids, status, _concept = resolve_named_room_types(message, rooms)
    if status == "clarify":
        return room_name_clarification_reply(language)
    state = get_booking_context(db, conversation_id) if conversation_id else {}
    text = normalize_text(message)
    asks_all = bool(re.search(r"\b(?:all|every|each)\b|\u0643\u0644|\u062c\u0645\u064a\u0639", text))
    if named_ids:
        selected = [room for room in rooms if room.id in set(named_ids)]
    elif not asks_all and state.get("last_room_type_ids"):
        ids = set(state["last_room_type_ids"])
        selected = [room for room in rooms if room.id in ids]
    else:
        selected = rooms
    if conversation_id:
        update_booking_context(db, conversation_id, {
            "last_room_type_ids": [room.id for room in selected],
            "current_room_type_id": selected[0].id if len(selected) == 1 else None,
            "current_topic": "price_comparison",
            "requested_language": language,
        })
    prices = format_room_base_prices(db, selected, language)
    return format_room_details_fallback(selected, language, prices)


def _room_feature_tokens(room) -> list[str]:
    tokens = []
    for link in (getattr(room, "feature_links", []) or []):
        if not getattr(link, "is_available", False):
            continue
        feature = getattr(link, "feature", None)
        if not feature or not getattr(feature, "is_active", False):
            continue
        tokens.append(normalize_text(" ".join((
            str(getattr(feature, "name", "") or ""),
            str(getattr(feature, "code", "") or ""),
            str(getattr(feature, "description", "") or ""),
        ))))
    return tokens


def _room_has_private_pool(room) -> bool:
    access_type = getattr(room, "pool_access_type", None)
    if access_type is not None:
        return access_type == "PRIVATE_POOL"
    if getattr(room, "has_private_pool", None) is True:
        return True
    for token in _room_feature_tokens(room):
        if "swim up" in token or "swimup" in token or "سباحه مباشره" in token or "\u0633\u0628\u0627\u062d\u0629 \u0645\u0628\u0627\u0634\u0631\u0629" in token:
            continue
        if "private pool" in token or "private swimming pool" in token or "مسبح خاص" in token or "حمام سباحه خاص" in token or "\u062d\u0645\u0627\u0645 \u0633\u0628\u0627\u062d\u0629 \u062e\u0627\u0635" in token:
            return True
    return False


def _room_has_swim_up(room) -> bool:
    access_type = getattr(room, "pool_access_type", None)
    if access_type is not None:
        return access_type == "SWIM_UP_SHARED"
    for token in _room_feature_tokens(room):
        if "swim up" in token or "swimup" in token or "direct pool access" in token or "وصول مباشر للمسبح" in token or "سباحه مباشره" in token or "\u0633\u0628\u0627\u062d\u0629 \u0645\u0628\u0627\u0634\u0631\u0629" in token:
            return True
    return False


def _matches_hospitality_term(message: str, concept: str) -> bool:
    aliases = HOSPITALITY_ALIASES.get(concept, ())
    return match_aliases(message, aliases).status == "matched"


def _room_feature_values(room) -> list[str]:
    values = _feature_name_tokens(room)
    values.extend(
        str(getattr(room, field))
        for field in ("view_type", "bed_type", "pool_access_type", "pool_access_details", "pool_access_details_ar")
        if getattr(room, field, None)
    )
    boolean_features = {
        "has_balcony": "balcony",
        "has_terrace": "terrace",
        "has_living_area": "living area",
        "has_dining_area": "dining area",
        "has_kitchenette": "kitchenette",
        "has_private_pool": "private pool",
    }
    values.extend(
        label for field, label in boolean_features.items()
        if getattr(room, field, None) is True
    )
    for field in ("indoor_amenities", "outdoor_amenities", "family_features", "distinguishing_features", "included_services"):
        raw = getattr(room, field, None) or []
        if isinstance(raw, (list, tuple)):
            values.extend(str(item) for item in raw if item)
    return list(dict.fromkeys(value.strip() for value in values if value and value.strip()))


def resolve_room_feature_request(message: str, rooms: list) -> tuple[MatchDecision, list[str]]:
    terms = list(dict.fromkeys(
        term
        for room in rooms
        for term in _room_feature_values(room)
    ))
    matched = []
    clarifications = []
    for term in terms:
        normalized_term = normalize_text(term)
        aliases = [term]
        for concept, concept_aliases in HOSPITALITY_ALIASES.items():
            if any(
                normalize_text(alias) == normalized_term
                or normalize_text(concept.replace("_", " ")) == normalized_term
                for alias in concept_aliases
            ):
                aliases.extend(concept_aliases)
                aliases.append(concept.replace("_", " "))
        decision = match_aliases(message, aliases)
        if decision.status == "matched":
            matched.append(term)
        elif decision.status == "clarify":
            clarifications.append(term)
    if matched:
        return MatchDecision("matched", matched[0], 0.99, "phrase", tuple(matched)), matched
    if clarifications:
        return MatchDecision("clarify", None, FUZZY_CLARIFY_THRESHOLD, "fuzzy", tuple(dict.fromkeys(clarifications))), []
    decision = rank_entities(message, [(term, [term]) for term in terms])
    return decision, [decision.candidate] if decision.status == "matched" and decision.candidate else []


def format_room_catalog_reply(rooms: list, hotel, language: str) -> str:
    arabic = language == "Arabic"
    hotel_name = get_hotel_display_name(hotel, language) if arabic else hotel.name
    names = [bilingual_room_name(room.name, language) for room in rooms]
    if arabic:
        return f"أنواع الغرف المسجلة في {hotel_name} ({len(rooms)}):\n" + "\n".join(f"• {name}" for name in names)
    return f"Room types listed at {hotel_name} ({len(rooms)}):\n" + "\n".join(f"• {name}" for name in names)


def format_filtered_room_prices(db: Session, rooms: list, language: str) -> str:
    """List only matched room types and their persisted base prices."""
    prices = format_room_base_prices(db, rooms, language)
    arabic = language == "Arabic"
    lines = ["أسعار الغرف المطابقة لعدد غرف النوم:" if arabic else "Base prices for matching bedroom counts:"]
    for room in rooms:
        name = (getattr(room, "name_ar", None) or room.name) if arabic else room.name
        price = prices.get(room.id)
        if price is None:
            value = "غير متوفر حاليًا" if arabic else "Not currently available"
        else:
            marker = ""
            value = format_money(price, arabic) + marker
        lines.append(f"• {name}: {value}")
    return "\n".join(lines)


def translate_room_feature(value: str, language: str) -> str:
    if language != "Arabic" or re.search(r"[\u0600-\u06ff]", str(value)):
        return str(value)
    return localize_catalog_term(value, language) or unknown_arabic_record("feature")


ROOM_FEATURE_AR = {
    "WIFI": ("واي فاي", "اتصال لاسلكي بالإنترنت داخل مكان الإقامة."),
    "AIR_CONDITIONING": ("تكييف بتحكم فردي", "يمكن للنزيل ضبط درجة تبريد الغرفة."),
    "SMART_TV": ("تلفزيون ذكي", "تلفزيون يدعم وظائف الترفيه المتصلة."),
    "SAFE": ("خزنة داخل الغرفة", "لحفظ المتعلقات الشخصية بأمان."),
    "MINI_BAR": ("ميني بار", "مشروبات ومأكولات مبردة داخل الغرفة؛ وقد تختلف الرسوم حسب الخطة."),
    "COFFEE_TEA": ("مرافق إعداد القهوة والشاي", "لتحضير القهوة أو الشاي داخل الغرفة."),
    "ESPRESSO_MACHINE": ("ماكينة إسبريسو", "لتحضير قهوة الإسبريسو داخل الغرفة."),
    "WORK_DESK": ("مكتب للعمل", "مساحة مخصصة للكتابة أو استخدام الحاسوب المحمول."),
    "BATHROBES": ("أرواب وشباشب", "متوفرة للاستخدام أثناء الإقامة."),
    "HAIR_DRYER": ("مجفف شعر", "متوفر في الحمام."),
    "WALK_IN_SHOWER": ("دش واسع دون حوض", "مساحة دش منفصلة يسهل الدخول إليها."),
    "BATHTUB": ("حوض استحمام", "حوض استحمام داخل الحمام."),
    "JACUZZI": ("جاكوزي", "جاكوزي ضمن تجهيزات الغرفة المسجلة."),
    "BALCONY": ("شرفة", "شرفة خاصة متصلة بالغرفة."),
    "TERRACE": ("تراس", "مساحة خارجية خاصة متصلة بالغرفة."),
    "SEA_VIEW": ("إطلالة على البحر", "تطل الغرفة على البحر وفقًا للبيانات المسجلة."),
    "GARDEN_VIEW": ("إطلالة على الحديقة", "تطل الغرفة على الحدائق وفقًا للبيانات المسجلة."),
    "POOL_VIEW": ("إطلالة على المسبح", "تطل الغرفة على منطقة المسبح."),
    "PANORAMIC_VIEW": ("إطلالة بانورامية", "إطلالة واسعة على الساحل أو المنتجع بحسب وصف الغرفة."),
    "BEACH_ACCESS": ("الوصول إلى الشاطئ", "مسار وصول إلى شاطئ المنتجع."),
    "BEACHFRONT": ("موقع أمام الشاطئ", "تقع الوحدة مباشرة بجوار منطقة الشاطئ بحسب وصفها."),
    "SWIM_UP": ("دخول مباشر إلى مسبح مشترك", "يمكن الوصول إلى المسبح المشترك من التراس؛ المسبح ليس خاصًا."),
    "PRIVATE_POOL": ("مسبح خاص", "مسبح خاص مخصص لمكان الإقامة."),
    "LIVING_AREA": ("منطقة معيشة منفصلة", "مساحة جلوس منفصلة داخل مكان الإقامة."),
    "DINING_AREA": ("منطقة لتناول الطعام", "مساحة مخصصة لتناول الطعام."),
    "KITCHENETTE": ("مطبخ صغير", "مساحة بسيطة لتحضير الطعام."),
    "FULL_KITCHEN": ("مطبخ كامل", "مطبخ مجهز لتحضير الوجبات."),
    "WASHING_MACHINE": ("غسالة ملابس", "متوفرة في بعض وحدات الفيلات المسجلة."),
    "CONNECTING_ROOMS": ("غرف متصلة", "يمكن طلب ترتيب غرف متصلة، ويعتمد تأكيده على التوافر."),
    "BABY_COT": ("سرير طفل رضيع عند الطلب", "يحتاج الطلب إلى تأكيد التوافر من الفندق."),
    "ACCESSIBLE_BATHROOM": ("حمام مهيأ لسهولة الوصول", "تتوفر تجهيزات مخصصة لسهولة الاستخدام في هذه الغرفة."),
    "STEP_FREE_ACCESS": ("مدخل دون درجات", "مسار دخول دون درجات وفقًا للتجهيز المسجل."),
}


def _room_feature_records(room, language: str) -> list[tuple[str, str]]:
    records: list[tuple[str, str]] = []
    seen: set[str] = set()
    for link in (getattr(room, "feature_links", []) or []):
        feature = getattr(link, "feature", None)
        if not getattr(link, "is_available", False) or not feature or not getattr(feature, "is_active", False):
            continue
        code = str(getattr(feature, "code", "") or "").upper()
        source_name = str(getattr(feature, "name", "") or "").strip()
        if language == "Arabic":
            name = (getattr(feature, "name_ar", None) or "").strip() or localize_catalog_term(source_name, language, code=code) or unknown_arabic_record("feature")
            description = (getattr(feature, "description_ar", None) or "").strip()
            if not description and code in ROOM_FEATURE_AR:
                description = ROOM_FEATURE_AR[code][1]
        else:
            name = source_name
            description = str(getattr(feature, "description", "") or "").strip()
        key = normalize_text(name)
        if name and key not in seen:
            records.append((name, description))
            seen.add(key)

    for value in ((getattr(room, "indoor_amenities", None) or []) + (getattr(room, "outdoor_amenities", None) or [])):
        name = translate_room_feature(str(value), language).strip()
        key = normalize_text(name)
        if name and key not in seen:
            records.append((name, ""))
            seen.add(key)
    return records


def format_room_feature_reply(rooms: list, hotel, language: str, feature_query: dict | None = None) -> str:
    arabic = language == "Arabic"
    if feature_query:
        requested = [normalize_text(item) for item in str(feature_query.get("requested_feature", "")).split(",") if item.strip()]
        lines = ["الغرف والميزة المسجلة:" if arabic else "Recorded room features:"]
        for room in rooms:
            room_name = bilingual_room_name(room.name, language)
            matched = []
            for link in (getattr(room, "feature_links", []) or []):
                feature_record = getattr(link, "feature", None)
                if not getattr(link, "is_available", False) or not feature_record or not getattr(feature_record, "is_active", False):
                    continue
                code = str(getattr(feature_record, "code", "") or "").upper()
                source_name = str(getattr(feature_record, "name", "") or "").strip()
                source_description = str(getattr(feature_record, "description", "") or "").strip()
                source_terms = {normalize_text(source_name), normalize_text(code.replace("_", " ")),
                                normalize_text(source_description)}
                if not any(query and any(query in term for term in source_terms) for query in requested):
                    continue
                if arabic:
                    display_name = (getattr(feature_record, "name_ar", None) or "").strip() or localize_catalog_term(source_name, language, code=code) or unknown_arabic_record("feature")
                    display_description = (getattr(feature_record, "description_ar", None) or "").strip()
                    if not display_description and code in ROOM_FEATURE_AR:
                        display_description = ROOM_FEATURE_AR[code][1]
                    matched.append((display_name, display_description))
                else:
                    matched.append((source_name, source_description))
            if not matched:
                continue
            lines.append(f"\n{room_name}")
            lines.extend(f"• {name}: {description}" if description else f"• {name}" for name, description in matched)
        return "\n".join(lines)

    hotel_name = get_hotel_display_name(hotel, language) if arabic else hotel.name
    lines = [f"مميزات الغرف المسجلة في {hotel_name}:" if arabic else f"Recorded room features at {hotel_name}:"]
    for room in rooms:
        name = bilingual_room_name(room.name, language)
        lines.append(f"\n{name}")
        values = _room_feature_records(room, language)
        if getattr(room, "view_type", None):
            view = translate_room_feature(str(room.view_type), language)
            values.append(("الإطلالة" if arabic else "View", view))
        if getattr(room, "pool_access_type", None):
            pool = {"PRIVATE_POOL": ("مسبح خاص" if arabic else "Private pool"),
                    "SWIM_UP_SHARED": ("دخول مباشر إلى مسبح مشترك" if arabic else "Direct access to a shared pool"),
                    "SHARED_POOL_ACCESS": ("دخول إلى مسبح مشترك" if arabic else "Shared pool access")}.get(room.pool_access_type)
            if pool:
                values.append(("الوصول للمسبح" if arabic else "Pool access", pool))
        unique_values = list(dict.fromkeys((label, desc) for label, desc in values if label))
        if unique_values:
            lines.extend(f"• {label}: {description}" if description else f"• {label}" for label, description in unique_values)
        else:
            lines.append("لا توجد مميزات مؤكدة في السجلات لهذه الغرفة." if arabic else "No room features are confirmed in the records for this room.")
    return "\n".join(lines)


def format_room_comparison_fallback(rooms: list, language: str) -> str:
    """Render each selected room from its own stored fields, without filling gaps."""
    if len(rooms) < 2:
        return format_room_details_fallback(rooms, language)
    arabic = language == "Arabic"
    na = "\u063a\u064a\u0631 \u0645\u062a\u0627\u062d \u0641\u064a \u0627\u0644\u0633\u062c\u0644\u0627\u062a" if arabic else "Not recorded"
    headers = (["\u0646\u0648\u0639 \u0627\u0644\u0648\u062d\u062f\u0629", "\u0627\u0644\u0645\u0633\u0627\u062d\u0629", "\u0627\u0644\u0633\u0639\u0629", "\u063a\u0631\u0641 \u0627\u0644\u0646\u0648\u0645", "\u0627\u0644\u0623\u0633\u0631\u0651\u0629", "\u0627\u0644\u0625\u0637\u0644\u0627\u0644\u0629", "\u0627\u0644\u0645\u0645\u064a\u0632\u0627\u062a \u0648\u0627\u0644\u062e\u062f\u0645\u0627\u062a"] if arabic else ["Accommodation type", "Area", "Capacity", "Bedrooms", "Beds", "View", "Recorded features and services"])

    def localized(value, kind="feature"):
        if value in (None, ""):
            return na
        if not arabic:
            return str(value)
        return localize_catalog_term(str(value), language) or unknown_arabic_record(kind)

    rows = []
    for room in rooms:
        accommodation = localized(getattr(room, "accommodation_type", None), "type")
        category = getattr(room, "room_category", None)
        if category:
            accommodation += " ? " + localized(category, "type")
        capacity_parts = []
        for field, label_ar, label_en in (("max_occupancy", "\u0627\u0644\u0625\u062c\u0645\u0627\u0644\u064a", "total"), ("max_adults", "\u0628\u0627\u0644\u063a\u0648\u0646", "adults"), ("max_children", "\u0623\u0637\u0641\u0627\u0644", "children")):
            value = getattr(room, field, None)
            if value is not None:
                capacity_parts.append(f"{label_ar if arabic else label_en} {value}")
        capacity = ("\u060c " if arabic else ", ").join(capacity_parts) or na
        features = [f"{name}: {description}" if description else name for name, description in _room_feature_records(room, language)]
        for field in ("indoor_amenities", "outdoor_amenities", "family_features", "distinguishing_features", "included_services"):
            kind = "service" if field == "included_services" else "feature"
            features.extend(localized(value, kind) for value in (getattr(room, field, None) or []))
        flags = (("has_balcony", "Balcony", "\u0634\u0631\u0641\u0629"), ("has_terrace", "Terrace", "\u062a\u0631\u0627\u0633"), ("has_living_area", "Separate living area", "\u0645\u0646\u0637\u0642\u0629 \u0645\u0639\u064a\u0634\u0629 \u0645\u0646\u0641\u0635\u0644\u0629"), ("has_dining_area", "Dining area", "\u0645\u0646\u0637\u0642\u0629 \u0637\u0639\u0627\u0645"), ("has_kitchenette", "Kitchenette", "\u0645\u0637\u0628\u062e \u0635\u063a\u064a\u0631"), ("has_private_pool", "Private pool", "\u0645\u0633\u0628\u062d \u062e\u0627\u0635"))
        for field, en, ar in flags:
            value = getattr(room, field, None)
            if value is True:
                features.append(ar if arabic else en)
            elif value is False:
                features.append(("\u0644\u0627 \u064a\u0648\u062c\u062f " + ar) if arabic else f"No {en.casefold()}")
        pool_access = getattr(room, "pool_access_type", None)
        if pool_access:
            features.append(localized(pool_access))
        feature_text = ("\u061b " if arabic else "; ").join(dict.fromkeys(features)) or na
        area_value = getattr(room, "room_size_sqm", None)
        area = f"{float(area_value):g} {'\u0645\u00b2' if arabic else 'm\u00b2'}" if area_value is not None else na
        bed_value = getattr(room, "bed_type", None)
        bed = bed_text(bed_value, arabic) if bed_value else na
        view_value = getattr(room, "view_type", None)
        view = view_text(view_value, arabic) if view_value else na
        rows.append([
            bilingual_room_name(room.name, language), accommodation, area, capacity,
            str(getattr(room, "bedroom_count", None)) if getattr(room, "bedroom_count", None) is not None else na,
            bed or na, view or na, feature_text,
        ])
    title = f"\u0645\u0642\u0627\u0631\u0646\u0629 {len(rooms)} \u0623\u0646\u0648\u0627\u0639 \u063a\u0631\u0641 \u062d\u0633\u0628 \u0627\u0644\u0628\u064a\u0627\u0646\u0627\u062a \u0627\u0644\u0645\u0633\u062c\u0644\u0629:" if arabic else f"Comparison of {len(rooms)} room types from recorded data:"
    first_header = "\u0646\u0648\u0639 \u0627\u0644\u063a\u0631\u0641\u0629" if arabic else "Room type"
    lines = [title, "| " + " | ".join([first_header, *headers]) + " |", "| " + " | ".join(["---"] * (len(headers) + 1)) + " |"]
    lines.extend("| " + " | ".join(str(value).replace("|", "/").replace("\n", " ") for value in row) + " |" for row in rows)
    return "\n".join(lines)

_ENGLISH_FUNCTION_WORDS = re.compile(
    r"\b(?:the|is|are|a|an|of|for|do|does|can|could|how|what|which|where|when|why|i|you|we|my|your|me|please|there|any|with|have|has|compare|comparison|difference|differences|explain|describe|show|list|tell|room|rooms|hotel|hotels|between|versus)\b",
    re.IGNORECASE,
)


def infer_language(message: str, conversation_context: list[dict] | None = None) -> str:
    """Arabic if written in Arabic/Arabizi, or if a short bare English name continues an Arabic chat."""
    if re.search(r"[\u0600-\u06ff]", message or "") or looks_like_arabizi(message):
        return "Arabic"
    words = (message or "").split()
    if conversation_context and len(words) <= 6 and not _ENGLISH_FUNCTION_WORDS.search(message or ""):
        previous = [m for m in conversation_context if m.get("sender_type") == "CUSTOMER"][-3:]
        if any(re.search(r"[\u0600-\u06ff]", str(m.get("content", ""))) for m in previous):
            return "Arabic"
    return "English"


def find_room_name_elsewhere(db: Session, message: str, hotel) -> list:
    """Hotels that have a room type literally named in the message (when the current hotel does not)."""
    text = f" {normalize_text(message)} "
    owners = []
    for other in get_all_hotels(db=db):
        for room in get_room_types_by_hotel(db=db, hotel_id=other.id):
            name = normalize_text(room.name)
            if len(name) >= 8 and f" {name} " in text:
                owners.append((other, room))
    here = [pair for pair in owners if pair[0].id == hotel.id]
    return [] if here else owners


_SPEC_FOLLOWUP = re.compile(
    r"^(?:طب|طيب|و|ولو|لو|بس|يعني|what if|and|how about|what about|but|ok so|so)\b", re.IGNORECASE
)
_EXPLICIT_SPEC_EDIT = re.compile(
    r"^(?:make|change|set|switch|keep|leave)\s+(?:it|that|this)\b|"
    r"^(?:\u062e\u0644\u064a(?:\u0647\u0627|\u0647\u0645)?|"
    r"\u0628\u062f\u0644(?:\u0647\u0627|\u0647|\u0647\u0645)?|"
    r"\u063a\u064a\u0631(?:\u0647\u0627|\u0647|\u0647\u0645)?)\b",
    re.IGNORECASE,
)


def is_spec_followup(message: str) -> bool:
    """A short change to the previous criteria ("طب ولو 3 افراد؟"), not a brand-new request."""
    text = normalize_text(message)
    if len(text.split()) > 8:
        return False
    if _EXPLICIT_SPEC_EDIT.match(text):
        return not parse_room_requirements(message).is_empty()
    if mentions_room(message):
        return False
    if _expresses_solo_occupancy(fold(message)):
        return True
    return bool(_SPEC_FOLLOWUP.match(text)) or bool(re.match(r"^(?:ل|لـ)?\s*\d+\s*(?:افراد|اشخاص|اطفال|سراير|اسره)", text))


def _room_price_labels(db: Session, rooms: list, language: str) -> dict[int, str]:
    prices = format_room_base_prices(db, rooms, language)
    labels = {}
    for room in rooms:
        price = prices.get(room.id)
        if price is None:
            continue
        amount = f"{float(price):,.0f}"
        labels[room.id] = f"السعر الأساسي {amount} جنيه" if language == "Arabic" else f"base price {amount} EGP"
    return labels


def sample_notice_needed(rooms: list, hotel) -> bool:
    return False


def _room_match_rank(match, requirements: RoomRequirements) -> tuple:
    room = match.room
    capacity = room_capacity(room)
    capacity_excess = capacity - requirements.guests if requirements.guests is not None and capacity is not None else 0
    area = float(room.room_size_sqm) if room.room_size_sqm is not None else float("inf")
    price = float(room.base_price) if room.base_price is not None else float("inf")
    return capacity_excess, area, price, room.name.casefold()


async def generate_room_spec_reply(
    db: Session,
    hotel,
    rooms: list,
    req: RoomRequirements,
    language: str,
    message: str,
    conversation_id: str | None,
    conversation_context: list[dict] | None,
) -> str:
    """Answer "a room with 2 beds for 4 people" from real columns: bedrooms != beds != capacity."""
    previous = get_booking_context(db, conversation_id) if conversation_id else {}
    previous_req = RoomRequirements.from_dict(previous.get("room_requirements"))
    if (
        previous.get("current_topic") in {"room_spec", "room_spec_search", "price"}
        and previous_req
        and is_spec_followup(message)
    ):
        req = req.merged_over(previous_req)
    filtered_rooms = search_room_types_by_requirements(db, hotel.id, req) if not req.is_empty() else rooms
    outcome = search_rooms_by_requirements(filtered_rooms, req)
    if not outcome.exact and not outcome.possible and not outcome.near and filtered_rooms:
        # Keep SQL as the source of matching candidates; this fallback only
        # calculates nearest alternatives from the same hotel catalog.
        outcome = search_rooms_by_requirements(rooms, req)
    outcome.exact.sort(key=lambda match: _room_match_rank(match, req))
    outcome.possible.sort(key=lambda match: (len(match.unknown), _room_match_rank(match, req)))
    shown = [m.room for m in (outcome.exact + outcome.possible)[:12] + outcome.near]
    draft = format_room_match_reply(
        outcome,
        get_hotel_display_name(hotel, language),
        language,
        prices=_room_price_labels(db, shown, language) if (is_explicit_room_price_request(message) or req.bedrooms is not None) else None,
        limit=12,
    )
    if conversation_id:
        update_booking_context(db, conversation_id, {
            "current_hotel_id": hotel.id,
            "current_city_id": hotel.city_id,
            "last_room_type_ids": [room.id for room in shown],
            "current_room_type_id": shown[0].id if len(shown) == 1 else None,
            "current_topic": "room_spec",
            "room_requirements": req.to_dict(),
            "requested_language": language,
        })
    return await _polish_customer_reply(
        draft, message, language,
        protected_names=[(r.name_ar or r.name) if language == "Arabic" else r.name for r in shown],
        conversation_context=conversation_context,
    )


async def generate_spec_search_across_hotels(
    db: Session,
    hotels: list,
    req: RoomRequirements,
    language: str,
    message: str,
    conversation_id: str,
    conversation_context: list[dict] | None,
    city_message: str | None = None,
) -> str:
    """No branch chosen yet: look through every branch instead of answering "which hotel?"."""
    arabic = language == "Arabic"
    saved_context = get_booking_context(db, conversation_id)
    # `message` may be an inherited room-criteria utterance. City scope must
    # always come from the latest customer turn so an earlier city cannot win.
    explicit_city = find_city_in_message(db, city_message or message)
    if explicit_city is not None:
        hotels = get_hotels_by_city(db, explicit_city.id)
    elif saved_context.get("current_topic") == "room_spec_search" and saved_context.get("last_hotel_ids"):
        allowed_ids = set(saved_context["last_hotel_ids"])
        hotels = [hotel for hotel in hotels if hotel.id in allowed_ids]
    old_req = RoomRequirements.from_dict(saved_context.get("room_requirements"))
    criteria_followup = (
        is_spec_followup(message)
        or city_message is None
        or bool(city_message and is_room_recommendation_followup(city_message, saved_context))
    )
    if (
        saved_context.get("current_topic") in {"room_spec", "room_spec_search"}
        and old_req
        and criteria_followup
    ):
        req = req.merged_over(old_req)
    results = []
    for hotel in hotels:
        sql_rooms = search_room_types_by_requirements(db, hotel.id, req)
        outcome = search_rooms_by_requirements(sql_rooms, req, near_limit=1)
        if not outcome.exact and not outcome.possible:
            outcome = search_rooms_by_requirements(get_room_types_by_hotel(db=db, hotel_id=hotel.id), req, near_limit=1)
        outcome.exact.sort(key=lambda match: _room_match_rank(match, req))
        outcome.possible.sort(key=lambda match: (len(match.unknown), _room_match_rank(match, req)))
        results.append((hotel, outcome))
    fits = [(h, o) for h, o in results if o.exact or o.possible]
    update_booking_context(db, conversation_id, {
        "current_hotel_id": None,
        "current_room_type_id": None,
        "current_topic": "room_spec_search",
        "room_requirements": req.to_dict(),
        "last_hotel_ids": [h.id for h, _ in (fits or results)],
        "current_city_id": (explicit_city.id if explicit_city is not None else
                            (hotels[0].city_id if hotels and all(h.city_id == hotels[0].city_id for h in hotels) else None)),
        "pending_intent": "HOTEL_ROOM_INQUIRY",
        "pending_message": message,
        "requested_language": language,
    })
    wanted = describe_requirements(req, arabic)
    lines: list[str] = []
    protected: list[str] = []
    if fits:
        lines.append(f"لقيت غرف مطابقة لطلبك ({wanted}) في {len(fits)} فروع:" if arabic
                     else f"I found rooms that fit ({wanted}) at {len(fits)} branches:")
        for hotel, outcome in fits:
            names = [((m.room.name_ar or m.room.name) if arabic else m.room.name) for m in (outcome.exact + outcome.possible)[:3]]
            protected += names
            lines.append(f"• {get_hotel_display_name(hotel, language)}: " + ("، " if arabic else ", ").join(names))
        lines.append("قولي أي فرع يعجبك وأفصّلك مواصفات الغرف والفروق بينها." if arabic
                     else "Tell me which branch you like and I'll go through the rooms and how they differ.")
    else:
        candidates = [(h, m) for h, o in results for m in o.near]
        if candidates:
            hotel, match = min(candidates, key=lambda item: item[1].distance)
            hotel_name = get_hotel_display_name(hotel, language)
            room_name = (match.room.name_ar or match.room.name) if arabic else match.room.name
            protected.append(room_name)
            diff = difference_text(match, arabic)
            lines.append(
                f"مفيش فرع عنده نوع غرفة مطابق بالظبط لـ ({wanted}). أقرب حاجة لقيتها: {room_name} في {hotel_name}، والفرق: {diff}." if arabic
                else f"No branch has a room type that matches ({wanted}) exactly. The closest is {room_name} at {hotel_name}: {diff}."
            )
            lines.append("تحب أدورلك على بدائل بمعيار تاني؟" if arabic else "Want me to look for alternatives with a different priority?")
        else:
            if explicit_city is not None:
                city_name = get_city_display_name(explicit_city.name_en or explicit_city.name, language)
                lines.append(
                    f"ملقتش غرف مسجلة تطابق طلبك في {city_name}." if arabic
                    else f"I found no registered rooms matching your request in {city_name}."
                )
            else:
                lines.append(f"معنديش غرف مسجلة أقدر أطابقها مع ({wanted})." if arabic else f"I have no registered rooms I can match with ({wanted}).")
    return await _polish_customer_reply("\n".join(lines), message, language, protected_names=protected, conversation_context=conversation_context)


_ACCOMMODATION_KINDS = (
    ("villa", r"villas?|فيلا|فيلات|فلل", "فيلات"),
    ("bungalow", r"bungalows?|بنجالو|بنجلو|بنجالوهات", "بنجالو"),
    ("chalet", r"chalets?|شاليه|شاليهات", "شاليهات"),
    ("duplex", r"duplex|دوبلكس", "دوبلكس"),
    ("studio", r"studios?|استوديو", "استوديو"),
)


def detect_accommodation_kind(message: str) -> tuple[str, str] | None:
    text = normalize_text(message)
    for key, pattern, arabic in _ACCOMMODATION_KINDS:
        if re.search(rf"(?<![\w])(?:{pattern})(?![\w])", text):
            return key, arabic
    return None


def generate_accommodation_kind_reply(db: Session, hotel, rooms: list, kind: tuple[str, str], language: str) -> str:
    """"Do you have villas?": answer for this hotel, and point to the branches that do."""
    key, arabic_word = kind
    arabic = language == "Arabic"
    here = [r for r in rooms if key in r.name.casefold()]
    name = get_hotel_display_name(hotel, language)
    if here:
        lines = [(f"أيوه، في {name} فيه {arabic_word}:" if arabic else f"Yes, {name} has {key}s:")]
        for room in here:
            facts = []
            if room.bedroom_count:
                facts.append((f"{room.bedroom_count} غرف نوم" if room.bedroom_count > 1 else "غرفة نوم واحدة") if arabic else f"{room.bedroom_count} bedroom(s)")
            capacity = room_capacity(room)
            if capacity:
                facts.append(f"السعة القصوى {capacity} {'فرد' if capacity >= 11 else 'أفراد'}" if arabic else f"max capacity {capacity}")
            if room.room_size_sqm:
                facts.append(f"{float(room.room_size_sqm):g} " + ("م²" if arabic else "m²"))
            lines.append(f"• {bilingual_room_name(room.name, language)}" + (": " + " | ".join(facts) if facts else ""))
        lines.append("تحب أقارن بينهم ولا أقولك الأسعار؟" if arabic else "Want me to compare them or show the prices?")
        return "\n".join(lines)
    elsewhere = []
    for other in get_all_hotels(db=db):
        if other.id == hotel.id:
            continue
        kinds = [r for r in get_room_types_by_hotel(db=db, hotel_id=other.id) if key in r.name.casefold()]
        if kinds:
            elsewhere.append(get_hotel_display_name(other, language))
    if arabic:
        text = f"مفيش {arabic_word} في {name}."
        if elsewhere:
            text += " موجودة في: " + "، ".join(elsewhere) + ". تحب أفصّلك أي فرع منهم؟"
        return text
    text = f"{name} does not have {key}s."
    if elsewhere:
        text += " Available at: " + ", ".join(elsewhere) + ". Want details on one of them?"
    return text


async def generate_room_reply(
    db: Session,
    hotel,
    language: str,
    message: str,
    conversation_context: list[dict] | None = None,
    conversation_id: str | None = None,
) -> str:
    rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
    load_glossary(db)  # Arabic feature names for the details view
    saved_room_context = get_booking_context(db, conversation_id) if conversation_id else {}
    if (
        is_room_recommendation_request(message)
        or is_room_recommendation_followup(message, saved_room_context)
    ):
        return await _room_recommendation_reply(
            db, hotel, rooms, message, language, conversation_id, conversation_context,
        )
    unit_counts = room_counts_by_type(db, hotel.id)
    for _room in rooms:
        _room.unit_count = unit_counts.get(_room.id)  # real rooms of this type (transient attribute)
    if is_room_count_request(message) or is_short_room_count_followup(message, conversation_context):
        unique_rooms = {room.id: room for room in rooms}
        count = len(unique_rooms)
        if conversation_id:
            update_booking_context(db, conversation_id, {
                "last_room_type_ids": list(unique_rooms),
                "current_room_type_id": None,
                "current_topic": "room_catalog",
                "requested_language": language,
            })
        inventory = get_room_inventory(db, hotel.id)
        total_sentence = format_room_total_sentence(inventory, get_hotel_display_name(hotel, language), count, language)
        if total_sentence and not asks_for_room_types(message):
            # "How many rooms?" means real rooms; mention the types as context.
            return total_sentence
        if language == "Arabic":
            return f"المسجل في {get_hotel_display_name(hotel, language)} هو {count} نوع غرفة." + (f" {total_sentence}" if total_sentence else "")
        return f"There are {count} room types listed at {hotel.name}." + (f" {total_sentence}" if total_sentence else "")
    catalog_followup = (
        is_room_catalog_followup(message, conversation_context)
        and saved_room_context.get("current_topic") in {"room_catalog", "room_count"}
    )
    normalized_message = normalize_text(message)
    details_requested = bool(re.search(
        r"\b(?:explain|describe|details?|features?|advantages?|benefits?|specifications?|compare|comparison|difference|differences|tell\s+me\s+more|more\s+about)\b|\u062a\u0641\u0627\u0635\u064a\u0644|\u0645\u0648\u0627\u0635\u0641\u0627\u062a|\u0645\u064a\u0632\u0627\u062a|\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629|\u0627\u0644\u0641\u0631\u0642|\u0645\u0632\u064a\u062f|\u0627\u062e\u0628\u0631",
        normalized_message,
    ))
    comparison_requested = bool(re.search(
        r"\b(?:compare|comparison|difference|differences|vs\.?|versus)\b|\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629|\u0627\u0644\u0641\u0631\u0642|\u0641\u0631\u0642",
        normalized_message,
    ))
    saved_comparison_ids = saved_room_context.get("last_room_type_ids") or []
    comparison_followup = (
        saved_room_context.get("current_topic") == "room_comparison"
        and len(saved_comparison_ids) > 1
        and bool(re.search(
            r"\b(?:compare|comparison|difference|differences|details?|explain|clarify|clearer|elaborate|again|between|them|these)\b|"
            r"\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629|\u0627\u0644\u0641\u0631\u0642|\u0641\u0631\u0642|"
            r"\u062a\u0641\u0627\u0635\u064a\u0644|\u0648\u0636\u062d|\u0628\u0634\u0643\u0644 \u0623\u0648\u0636\u062d|\u0628\u064a\u0646\u0647\u0645",
            normalized_message,
        ))
    )
    if comparison_followup:
        comparison_requested = True
        details_requested = True

    named_ids, room_match_status, requested_room_concept = resolve_named_room_types(message, rooms)
    if room_match_status == "missing" and requested_room_concept == "Duplex":
        if language == "Arabic":
            return "لم أجد فئة دوبلكس مسجلة في هذا الفندق. هل تريد أن أعرض أنواع الغرف الأخرى المتاحة؟"
        return "I couldn't find a Duplex category in this hotel's records. Would you like me to show the other available room types?"
    if room_match_status == "clarify" and requested_room_concept == "Duplex":
        if language == "Arabic":
            return "هل تقصد غرفة Duplex؟ لم أتمكن من مطابقة كتابة الاسم بثقة كافية."
        return "Did you mean a Duplex room? I could not match that spelling with enough confidence."

    selected_by_reference = False
    if named_ids:
        by_room_id = {room.id: room for room in rooms}
        selected_rooms = [by_room_id[room_id] for room_id in named_ids if room_id in by_room_id]
        selected_by_reference = True
    elif comparison_followup:
        ids = set(saved_comparison_ids)
        selected_rooms = [room for room in rooms if room.id in ids]
        selected_by_reference = bool(selected_rooms)
    elif re.search(r"\b(?:first|second|third|both|two|2|these|those|them|it)\b|\u0627\u0644\u0627\u0648\u0644|\u0627\u0644\u062b\u0627\u0646\u064a|\u0627\u0644\u062a\u0627\u0644\u062a|\u0643\u0644\u0627\u0647\u0645\u0627|\u062f\u0648\u0644|\u0627\u0644\u0627\u062a\u0646\u064a\u0646|\u0627\u0644\u0627\u062b\u0646\u064a\u0646|\u0627\u0644\u063a\u0631\u0641\u062a\u064a\u0646", normalized_message):
        referenced_ids = get_referenced_room_ids(
            db=db,
            hotel_id=hotel.id,
            conversation_context=(conversation_context or []) + [
                {"sender_type": "CUSTOMER", "content": message}
            ],
        )
        saved = get_booking_context(db, conversation_id) if conversation_id else {}
        saved_room_ids = saved.get("last_room_type_ids") or []
        if (saved.get("current_topic") in {"room", "room_catalog", "room_comparison", "room_features", "room_details"}
                and len(saved_room_ids) > 1):
            referenced_ids = saved_room_ids
        if referenced_ids:
            selected_rooms = [room for room in rooms if room.id in set(referenced_ids)]
            selected_by_reference = True
        else:
            selected_rooms = rooms
    else:
        selected_rooms = rooms

    if catalog_followup and saved_room_context.get("last_room_type_ids"):
        previous_ids = set(saved_room_context["last_room_type_ids"])
        selected_rooms = [room for room in rooms if room.id in previous_ids]
        selected_by_reference = bool(selected_rooms)

    if not named_ids:
        owners = find_room_name_elsewhere(db, message, hotel)
        if owners:
            room_name = bilingual_room_name(owners[0][1].name, language)
            places = "، ".join(dict.fromkeys(get_hotel_display_name(h, language) for h, _ in owners)) if language == "Arabic" \
                else ", ".join(dict.fromkeys(get_hotel_display_name(h, language) for h, _ in owners))
            here_name = get_hotel_display_name(hotel, language)
            return (
                f"مفيش نوع غرفة باسم {room_name} في {here_name}. النوع ده موجود في: {places}. تحب أفصّلك مواصفاته ولا أعرض لك الأنواع الموجودة في {here_name}؟"
                if language == "Arabic" else
                f"{here_name} has no room type called {room_name}. It is offered at: {places}. Want its details, or the room types available at {here_name}?"
            )

    kind = detect_accommodation_kind(message)
    if kind and not named_ids and parse_room_requirements(message).is_empty():
        return await try_generate_grounded_reply(
            fallback_reply=generate_accommodation_kind_reply(db, hotel, rooms, kind, language),
            customer_message=message,
            language=language,
            conversation_context=conversation_context,
            hotel=hotel,
        )

    # "the second one" / "التانية": resolve against the rooms listed in the previous answer.
    ordinal_index = resolve_ordinal(message, len(saved_room_context.get("last_room_type_ids") or []))
    if ordinal_index is not None and not named_ids:
        by_id = {room.id: room for room in rooms}
        ordered = [by_id[i] for i in saved_room_context["last_room_type_ids"] if i in by_id]
        if ordinal_index < len(ordered):
            selected_rooms = [ordered[ordinal_index]]
            selected_by_reference = True
            details_requested = True

    # Beds, bedrooms and maximum capacity are different columns. Match every requested
    # dimension together and explain the differences instead of dumping the whole
    # catalogue or answering "we have no such room".
    spec_req = parse_room_requirements(message)
    previous_spec = RoomRequirements.from_dict(saved_room_context.get("room_requirements"))
    if (previous_spec is not None and not spec_req.is_empty()
            and saved_room_context.get("current_topic") in {"room_spec", "room_spec_search"}
            and is_spec_followup(message)):
        spec_req = spec_req.merged_over(previous_spec)
    if (not spec_req.is_empty() and not named_ids and ordinal_index is None
            and not comparison_requested and not catalog_followup
            and not is_room_feature_listing_request(message)
            and not is_room_explanation_followup(message, saved_room_context)):
        return await generate_room_spec_reply(
            db=db, hotel=hotel, rooms=rooms, req=spec_req, language=language,
            message=message, conversation_id=conversation_id,
            conversation_context=conversation_context,
        )

    bedroom_count_filter = requested_bedroom_count(message)
    if bedroom_count_filter is not None:
        selected_rooms = [
            room for room in rooms
            if room.bedroom_count == bedroom_count_filter
        ]
        selected_by_reference = True

    family_room_request = bool(re.search(
        r"\b(?:family|families|family[- ]friendly)\b|\u0639\u0627\u0626\u0644\u064a|\u0639\u0627\u0626\u0644\u0647|\u0644\u0644\u0639\u0627\u0626\u0644|\u0623\u0633\u0631\u064a|\u0627\u0633\u0631\u064a",
        normalized_message,
    ))
    if family_room_request:
        def has_registered_family_data(room):
            category = normalize_text(getattr(room, "room_category", ""))
            name = normalize_text(getattr(room, "name", ""))
            features = getattr(room, "family_features", None) or []
            return category == "family" or "family" in name or bool(features)
        selected_rooms = [room for room in rooms if has_registered_family_data(room)]
        selected_by_reference = True

    feature_listing_requested = is_room_feature_listing_request(message) or is_room_explanation_followup(message, saved_room_context)
    feature_selection_needed = False
    asks_all_room_features = bool(re.search(
        r"\b(?:all|every|each)\b|كل|جميع|\brooms\b|\broom types\b|"
        r"الغرف|غرف(?:تين)?|اوض(?:تين)?|أوض(?:تين)?",
        normalized_message,
    ))
    if feature_listing_requested and not named_ids and not selected_by_reference and not asks_all_room_features:
        saved = saved_room_context
        current_room_id = saved.get("current_room_type_id")
        saved_room_ids = saved.get("last_room_type_ids") or []
        if (saved.get("current_topic") in {"room", "room_catalog", "room_comparison", "room_features", "room_details"}
                and len(saved_room_ids) > 1):
            selected_rooms = [room for room in rooms if room.id in set(saved_room_ids)]
            selected_by_reference = bool(selected_rooms)
        else:
            if not current_room_id and len(saved_room_ids) == 1:
                current_room_id = saved_room_ids[0]
        if current_room_id and not selected_by_reference:
            selected_rooms = [room for room in rooms if room.id == int(current_room_id)]
            selected_by_reference = bool(selected_rooms)
        elif not selected_by_reference and len(rooms) > 1:
            feature_selection_needed = True

    solo_recommendation = is_solo_room_recommendation_request(message)
    verified_prices = []
    if solo_recommendation and selected_rooms and not named_ids:
        eligible_ids = [room.id for room in selected_rooms if (room.max_occupancy or room.max_adults or 1) >= 1]
        eligible = [room for room in selected_rooms if room.id in set(eligible_ids)]
        verified_prices = [room for room in eligible if getattr(room, "base_price", None) is not None
                           and getattr(room, "base_price_currency_code", None) == "EGP"
                           and getattr(room, "base_price_source", None)
                           and getattr(room, "base_price_verified_at", None)]
        picked = min(verified_prices, key=lambda room: room.base_price) if verified_prices else None
        selected_rooms = [picked or min(selected_rooms, key=lambda room: (room.max_occupancy or room.max_adults or 99, room.name))]

    private_pool_requested = _matches_hospitality_term(message, "private_pool") or any(
        phrase in normalized_message
        for phrase in ("private pool", "private swimming pool", "مسبح خاص", "حمام سباحه خاص")
    )
    swim_up_requested = _matches_hospitality_term(message, "swim_up") or any(
        phrase in normalized_message
        for phrase in ("swim up", "swim-up", "swimup", "direct pool access", "وصول مباشر للمسبح", "مسبح مباشر")
    )

    room_feature_query = None
    if not private_pool_requested and not swim_up_requested and not feature_listing_requested:
        feature_decision, matched_feature_terms = resolve_room_feature_request(message, rooms)
        if feature_decision.status == "clarify":
            options = feature_decision.alternatives or (
                (feature_decision.candidate,) if feature_decision.candidate else ()
            )
            if language == "Arabic":
                return "هل تقصد الميزة " + " أو ".join(options) + "؟ لم أتمكن من مطابقة الكلمة بثقة كافية."
            return "Did you mean " + " or ".join(options) + "? I could not match that amenity with enough confidence."
        if matched_feature_terms:
            if not named_ids and not selected_by_reference and conversation_id:
                saved = get_booking_context(db, conversation_id)
                current_room_id = saved.get("current_room_type_id")
                if current_room_id:
                    selected_rooms = [room for room in rooms if room.id == int(current_room_id)]
                    selected_by_reference = bool(selected_rooms)
            matched_feature_norms = {normalize_text(term) for term in matched_feature_terms}
            selected_rooms = [
                room for room in selected_rooms
                if any(normalize_text(term) in matched_feature_norms for term in _room_feature_values(room))
            ]
            room_feature_query = {
                "requested_feature": ", ".join(matched_feature_terms),
                "status": "confirmed_matches" if selected_rooms else "no_confirmed_matches",
                "matching_room_count": len(selected_rooms),
            }
    if private_pool_requested or swim_up_requested:
        if private_pool_requested and not swim_up_requested:
            feature_label = "Private Pool"
            matcher = _room_has_private_pool
        elif swim_up_requested and not private_pool_requested:
            feature_label = "Swim-up Access"
            matcher = _room_has_swim_up
        else:
            feature_label = "Private Pool / Swim-up Access"
            matcher = lambda r: _room_has_private_pool(r) or _room_has_swim_up(r)
        matched = [room for room in (selected_rooms if selected_by_reference else rooms) if matcher(room)]
        selected_rooms = matched
        room_feature_query = {
            "requested_feature": feature_label,
            "status": "confirmed_matches" if selected_rooms else "no_confirmed_matches",
            "matching_room_count": len(selected_rooms),
        }

    if (room_match_status == "clarify" and requested_room_concept != "Duplex"
            and not room_feature_query and message_mentions_specific_room_name(message)):
        return room_name_clarification_reply(language)

    if comparison_requested:
        details_requested = True
    if family_room_request:
        details_requested = True

    explicit_price_request = is_explicit_room_price_request(message)
    all_room_comparison = comparison_requested and (
        bool(re.search(r"\b(?:all|every)\b|كل|جميع", normalized_message))
        or (selected_by_reference and len(selected_rooms) > 2)
    )
    feature_only_query = bool(room_feature_query and not details_requested and not explicit_price_request)
    show_room_prices = explicit_price_request or bedroom_count_filter is not None

    if rooms:
        if comparison_requested and len(selected_rooms) > 1:
            fallback = format_room_comparison_fallback(selected_rooms, language)
        elif all_room_comparison:
            all_room_prices = format_room_base_prices(db, selected_rooms, language) if explicit_price_request else None
            fallback = format_room_details_fallback(selected_rooms, language, all_room_prices)
        elif catalog_followup:
            fallback = format_room_catalog_reply(selected_rooms, hotel, language)
        elif bedroom_count_filter is not None:
            if selected_rooms:
                fallback = format_filtered_room_prices(db, selected_rooms, language)
            else:
                fallback = (
                    f"لا توجد غرف مسجلة تحتوي على {bedroom_count_filter} غرفة نوم في هذا الفرع."
                    if language == "Arabic" else
                    f"No room types with {bedroom_count_filter} bedrooms are registered at this branch."
                )
        elif feature_selection_needed:
            names = [room.name_ar or translate_room_name(room.name) for room in rooms] if language == "Arabic" else [room.name for room in rooms]
            fallback = (
                "تقصد مميزات أي غرفة؟ اختر نوعًا من القائمة المسجلة: " + "، ".join(names)
                if language == "Arabic" else
                "Which room type do you mean? Choose one from the listed rooms: " + ", ".join(names)
            )
        elif room_feature_query and not selected_rooms:
            feature_label = room_feature_query.get("requested_feature", "requested feature")
            if language == "Arabic":
                fallback = (
                    f"السجلات الحالية لفندق {hotel.name} لا تؤكد وجود ميزة {feature_label} في أي غرفة مسجلة. "
                    "إذا تحب، أقدر أراجع أنواع الغرف المسجلة ومميزاتها المؤكدة."
                )
            else:
                fallback = (
                    f"Current records for {hotel.name} do not confirm {feature_label} for any listed room type. "
                    "I can review the listed room types and their confirmed features if you'd like."
                )
        elif feature_listing_requested:
            fallback = (
                ("مميزات وتفاصيل أنواع الغرف التي عرضناها:" if language == "Arabic" else "Features and details for the room types shown:")
                + "\n\n" + format_room_details_fallback(selected_rooms, language)
            )
        elif feature_only_query:
            fallback = format_room_feature_reply(selected_rooms, hotel, language, room_feature_query)
        elif solo_recommendation and selected_rooms:
            recommended = selected_rooms[0]
            name = (recommended.name_ar or translate_room_name(recommended.name)) if language == "Arabic" else recommended.name
            has_verified_price = recommended in verified_prices
            fallback = (
                f"أرشح لك {name} كخيار لشخص واحد؛ قدرته المسجلة مناسبة. "
                + ("وهو الأقل سعرًا بين الخيارات المسجلة." if has_verified_price else "السعر الأساسي غير متاح حاليًا.")
                if language == "Arabic" else
                f"I recommend {name} for one guest because its recorded capacity fits. "
                + ("It has the lowest verified base price among the listed options." if has_verified_price else "Its base price is not currently available.")
            )
        elif details_requested or selected_by_reference or explicit_price_request:
            prices_by_room = format_room_base_prices(db, selected_rooms, language) if show_room_prices else None
            fallback = format_room_details_fallback(selected_rooms, language, prices_by_room)
        elif language == "Arabic":
            fallback = (
                f"أنواع الغرف المسجلة في {get_hotel_display_name(hotel, language)}:\n"
                + "\n".join(f"• {bilingual_room_name(room.name, language)}" for room in selected_rooms)
            )
        else:
            fallback = (
                f"Room types listed at {hotel.name}: "
                + ", ".join(room.name for room in selected_rooms)
                + "."
            )
    else:
        fallback = (
            f"لا توجد أنواع غرف نشطة مسجلة حاليًا لفندق {get_hotel_display_name(hotel, language)} في قاعدة البيانات."
            if language == "Arabic"
            else f"There are no active room types currently listed for {hotel.name} in the database."
        )

    if conversation_id:
        update_booking_context(
            db,
            conversation_id,
            {
                "last_room_type_ids": [room.id for room in selected_rooms],
                "current_room_type_id": selected_rooms[0].id if len(selected_rooms) == 1 else None,
                "current_topic": (
                    "room_comparison" if comparison_requested else
                    "room_features" if feature_listing_requested or feature_only_query else
                    "room_details" if details_requested else "room_catalog"
                ),
                "requested_language": language,
            },
        )

    if (solo_recommendation
            or all_room_comparison
            or (feature_listing_requested and len(selected_rooms) > 2)
            or (comparison_requested and len(selected_rooms) > 1)
            or (selected_by_reference and details_requested and not feature_listing_requested and not comparison_requested)
            or is_room_catalog_followup(message, conversation_context)
            or is_room_count_request(message)
            or bedroom_count_filter is not None):
        # Comparisons are deterministic and complete: build the customer reply
        # from every selected PostgreSQL row, avoiding a large, lossy prompt and
        # model retries that can time out on multi-room responses.
        logger.info(
            "room_comparison_complete hotel_id=%s returned_room_count=%s",
            hotel.id,
            len(selected_rooms),
        )
        return fallback

    return await try_generate_grounded_reply(
        fallback_reply=fallback,
        customer_message=message,
        language=language,
        conversation_context=conversation_context,
        hotel=hotel,
        room_results=build_room_information_results(hotel, selected_rooms),
        additional_data={
            "answer_type": "room_comparison" if comparison_requested else ("room_features" if feature_listing_requested or feature_only_query else ("room_details" if details_requested else "room_catalog")),
            "catalog_only": feature_selection_needed or (not details_requested and not comparison_requested and not room_feature_query and not feature_listing_requested),
            "response_type": "clarify_room_features" if feature_selection_needed else ("room_features" if feature_listing_requested or feature_only_query else None),
            "comparison_requested": comparison_requested,
            "registered_room_count": len(selected_rooms),
            "facts_retrieved_from_database": True,
            "room_feature_query": room_feature_query,
        },
    )

def generate_city_room_count_reply(
    db: Session,
    city_hotels: list,
    language: str,
    conversation_id: str,
) -> str:
    """Give deterministic counts for every property in an explicitly named city."""
    city = city_hotels[0].city
    branch_counts = []
    physical_totals: dict[int, int] = {}
    all_room_ids = set()
    for hotel in city_hotels:
        rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
        room_ids = {room.id for room in rooms}
        all_room_ids.update(room_ids)
        branch_counts.append((hotel, len(room_ids)))
        physical_totals[hotel.id] = get_room_inventory(db, hotel.id)["total_rooms"]

    update_booking_context(db, conversation_id, {
        "current_hotel_id": None,
        "current_city_id": city.id,
        "last_hotel_ids": [hotel.id for hotel, _ in branch_counts],
        # The city can contain several properties; don't leave one property's
        # room list as the implied referent for the next comparison question.
        "last_room_type_ids": None,
        "current_topic": "room_count",
        "requested_language": language,
    })

    if language == "Arabic":
        lines = [f"في {get_city_display_name(city.name, language)} سجلت أنواع الغرف التالية حسب الفرع:"]
        lines.extend(
            f"- {get_hotel_display_name(hotel, language)}: {count} نوع غرفة"
            + (f" ({physical_totals[hotel.id]} غرفة فعلية)" if physical_totals.get(hotel.id) else "")
            for hotel, count in branch_counts
        )
        lines.append(f"الإجمالي: {len(all_room_ids)} نوع غرفة مسجل عبر {len(branch_counts)} فروع.")
        lines.append("لو تحب أقارن الغرف، حدّد الفرع المقصود.")
        return "\n".join(lines)

    lines = [f"Room types registered in {city.name} by property:"]
    lines.extend(
        f"- {hotel.name}: {count} room types" + (f" ({physical_totals[hotel.id]} physical rooms)" if physical_totals.get(hotel.id) else "")
        for hotel, count in branch_counts
    )
    lines.append(f"Total: {len(all_room_ids)} registered room types across {len(branch_counts)} properties.")
    lines.append("Tell me which property you want compared.")
    return "\n".join(lines)


async def generate_city_room_reply(
    db: Session,
    city_hotels: list,
    language: str,
    message: str,
    conversation_context: list[dict] | None,
    conversation_id: str,
) -> str:
    """Answer room questions across all active properties in the requested city."""
    city = city_hotels[0].city
    rooms = get_room_types_by_city(db, city.id)
    normalized = normalize_text(message)
    details_requested = bool(re.search(
        r"\b(?:explain|describe|details?|features?|advantages?|benefits?|specifications?|compare|comparison|difference|differences)\b|تفاصيل|مواصفات|ميزات|مميزات|الفرق|قارن",
        normalized,
    ))
    if re.search(r"\b(?:first|1st)\s+(?:two|2)\b|\b(?:both|the two)\s+rooms?\b", normalized):
        rooms = rooms[:2]
    elif re.search(r"\b(?:first|1st)\s+room\b", normalized):
        rooms = rooms[:1]
    elif re.search(r"\b(?:second|2nd)\s+room\b", normalized):
        rooms = rooms[1:2]
    elif re.search(r"\b(?:third|3rd)\s+room\b", normalized):
        rooms = rooms[2:3]

    update_booking_context(db, conversation_id, {
        "current_hotel_id": None,
        "current_city_id": city.id,
        "last_hotel_ids": [hotel.id for hotel in city_hotels],
        "last_room_type_ids": [room.id for room in rooms],
        "current_topic": "room_catalog",
        "requested_language": language,
    })
    branch_records = [{
        "name": hotel.name,
        "city": hotel.city.name if hotel.city else None,
        "brand": hotel.brand.name if hotel.brand else None,
        "data_status": hotel.data_status,
    } for hotel in city_hotels]
    grouped = {}
    for room in rooms:
        property_name = room.property.name if room.property else ""
        grouped.setdefault(property_name, []).append(room)
    if details_requested:
        fallback = "\n\n".join(
            f"{property_name}:\n{format_room_details_fallback(items, language)}"
            for property_name, items in grouped.items()
        )
    else:
        fallback = "\n".join(
            f"{property_name}: " + ", ".join(room.name for room in items)
            for property_name, items in grouped.items()
        )
    # City-wide room lists and comparisons are already assembled from the
    # complete database result. Returning this deterministic answer prevents
    # the model from replacing it with a stale hotel or claiming fields are absent.
    return fallback


def _types_word(count: int) -> str:
    return f"{count} أنواع غرف" if count <= 10 else f"{count} نوع غرفة"


def _hotel_recommendation_metrics(db: Session, hotel) -> dict[str, Any]:
    """Facts used to compare branches. Everything comes from registered rows only."""
    query_started = perf_counter()
    try:
        rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
    except Exception:
        logger.exception("branch_room_metrics_query_failed hotel_id=%s duration_ms=%.1f",
                         hotel.id, (perf_counter() - query_started) * 1000)
        raise
    logger.info("branch_room_metrics_query_complete hotel_id=%s result_count=%s duration_ms=%.1f",
                hotel.id, len(rooms), (perf_counter() - query_started) * 1000)
    areas = [Decimal(str(room.room_size_sqm)) for room in rooms if room.room_size_sqm]
    sea_rooms, garden_rooms, pool_rooms, family_rooms, prices = [], [], [], [], []
    for room in rooms:
        view = normalize_text(str(getattr(room, "view_type", "") or ""))
        feature_codes = {
            str(getattr(getattr(link, "feature", None), "code", "") or "").upper()
            for link in (getattr(room, "feature_links", None) or [])
            if getattr(link, "is_available", False)
            and getattr(getattr(link, "feature", None), "is_active", False)
        }
        if "sea" in view or "beach" in view or "SEA_VIEW" in feature_codes or "BEACHFRONT" in feature_codes:
            sea_rooms.append(room)
        if "garden" in view or "park" in view:
            garden_rooms.append(room)
        if getattr(room, "has_private_pool", None) or getattr(room, "pool_access_type", None) == "PRIVATE_POOL":
            pool_rooms.append(room)
        capacity = room_capacity(room)
        if (capacity and capacity >= 4) or getattr(room, "family_features", None):
            family_rooms.append(room)
        if (getattr(room, "base_price", None) is not None
                and getattr(room, "base_price_currency_code", None) == "EGP"):
            prices.append(Decimal(str(room.base_price)))
    facility_names = set()
    facility_query_started = perf_counter()
    try:
        from app.services.hotel_facility_service import get_hotel_facilities
        for link in get_hotel_facilities(db=db, hotel_id=hotel.id):
            if getattr(link, "is_available", True) and link.facility:
                facility_names.add(normalize_text(str(link.facility.name)))
        logger.info("branch_facility_metrics_query_complete hotel_id=%s result_count=%s duration_ms=%.1f",
                    hotel.id, len(facility_names), (perf_counter() - facility_query_started) * 1000)
    except Exception:  # facilities are a bonus signal, never a reason to fail
        logger.exception("recommendation_facilities_unavailable hotel_id=%s duration_ms=%.1f",
                         hotel.id, (perf_counter() - facility_query_started) * 1000)
    count = len(rooms)
    views_recorded = sum(bool(getattr(room, "view_type", None)) for room in rooms)
    service_information = str(
        getattr(getattr(hotel, "profile", None), "service_information", "") or ""
    ).strip()
    service_information_items = [
        item.strip(" •-\t") for item in re.split(r"[;\n|]+", service_information)
        if item.strip(" •-\t")
    ]
    return {
        "hotel": hotel,
        "room_count": count,
        "average_area": (sum(areas) / len(areas)) if areas else None,
        "areas": areas,
        "sea_count": len(sea_rooms),
        "sea_share": Decimal(len(sea_rooms)) / Decimal(count) if count and views_recorded else None,
        "garden_count": len(garden_rooms),
        "garden_share": Decimal(len(garden_rooms)) / Decimal(count) if count and views_recorded else None,
        "private_pool_count": len(pool_rooms),
        "family_count": len(family_rooms),
        "family_share": Decimal(len(family_rooms)) / Decimal(count) if count else Decimal(0),
        "min_price": min(prices) if prices else None,
        "max_price": max(prices) if prices else None,
        "facility_count": len(facility_names) if facility_names else None,
        "service_information": service_information or None,
        "service_information_count": len(service_information_items),
        "kids_club": any("kids" in name for name in facility_names),
        "private_beach": any("beach" in name for name in facility_names),
        "pool": any("pool" in name for name in facility_names),
        "spa": any("spa" in name for name in facility_names),
    }


def _score_hotels(metrics: list[dict[str, Any]], prefs) -> None:
    """Weighted 0-1 score. Weights move with what the customer said they care about."""
    weights = {"area": 0.2, "sea": 0.2, "pool": 0.1, "family": 0.1, "value": 0.1, "facilities": 0.1}
    if prefs.family:
        weights.update(family=0.35, facilities=0.2, area=0.15)
    if prefs.couple:
        weights.update(sea=0.3, pool=0.25, facilities=0.15)
    if prefs.pool:
        weights["pool"] = 0.4
    if prefs.sea:
        weights["sea"] = 0.4
    if prefs.budget:
        weights["value"] = 0.5
    if prefs.luxury:
        weights.update(area=0.3, pool=0.25)
    if prefs.size:
        weights["area"] = 0.4
    max_area = max((row["average_area"] or Decimal(0) for row in metrics), default=Decimal(0))
    max_pool = max((row["private_pool_count"] for row in metrics), default=0)
    prices = [row["min_price"] for row in metrics if row["min_price"] is not None]
    min_price, max_price = (min(prices), max(prices)) if prices else (None, None)
    for row in metrics:
        area = float(row["average_area"] / max_area) if row["average_area"] and max_area else 0.0
        pool = 0.5 * (row["private_pool_count"] / max_pool if max_pool else 0.0) + 0.5 * (1.0 if row["pool"] else 0.0)
        facilities = sum(bool(row[key]) for key in ("kids_club", "private_beach", "pool", "spa")) / 4
        if prefs.family and row["kids_club"]:
            facilities = min(1.0, facilities + 0.25)
        if row["min_price"] is None or min_price is None or max_price == min_price:
            value = 0.5
        else:
            value = float(1 - (row["min_price"] - min_price) / (max_price - min_price))
        row["score"] = (
            weights["area"] * area + weights["sea"] * float(row["sea_share"] or 0) + weights["pool"] * pool
            + weights["family"] * float(row["family_share"]) + weights["value"] * value
            + weights["facilities"] * facilities
        )
        # Prices must be compared on the same registered EGP base-price basis.
        # SAMPLE is retained as requested; provenance is not rewritten.
        row["criterion_value"] = {
            "HIGHEST_PRICE": row.get("max_price"),
            "LOWEST_PRICE": row.get("min_price"),
            "BEST_SEA_VIEW": row.get("sea_share"),
            "BEST_GARDEN_VIEW": row.get("garden_share"),
            "BEST_ROOM_SIZE": row.get("average_area"),
            "BEST_FAMILY": row.get("family_share"),
            "BEST_FACILITIES": row.get("facility_count"),
        }.get(prefs.criterion)

    # When a customer names multiple comparison dimensions, score only those
    # dimensions. In particular, room area must not affect a sea/facilities ask.
    dimensions = []
    if prefs.sea or prefs.criterion == "BEST_SEA_VIEW":
        dimensions.append(("sea", lambda row: float(row.get("sea_share") or 0)))
    if prefs.facilities or prefs.criterion == "BEST_FACILITIES":
        dimensions.append(("facilities", lambda row: float(
            (row.get("facility_count") or 0) + row.get("service_information_count", 0)
        )))
    if prefs.size or prefs.criterion == "BEST_ROOM_SIZE":
        dimensions.append(("area", lambda row: float(row.get("average_area") or 0)))
    if prefs.family or prefs.criterion == "BEST_FAMILY":
        dimensions.append(("family", lambda row: float(row.get("family_share") or 0)))
    if prefs.pool:
        dimensions.append(("pool", lambda row: float(row.get("private_pool_count") or 0) + bool(row.get("pool"))))
    if len(dimensions) > 1:
        values = {key: [getter(row) for row in metrics] for key, getter in dimensions}
        maxima = {key: max(items, default=0) for key, items in values.items()}
        for row in metrics:
            scores = [
                getter(row) / maxima[key] if maxima[key] else 0.0
                for key, getter in dimensions
            ]
            row["score"] = sum(scores) / len(scores)


def _strengths(row: dict[str, Any], others: list[dict[str, Any]], arabic: bool) -> list[str]:
    """Short, true statements about why a branch stands out against the others."""
    out: list[str] = []
    def best(key, minimum=0):
        values = [o[key] for o in others if o[key] is not None]
        return row[key] is not None and row[key] > minimum and all(row[key] >= v for v in values)
    if best("average_area"):
        out.append(f"متوسط مساحة الغرف {row['average_area']:.0f} م² وهو الأكبر" if arabic else f"largest average room size ({row['average_area']:.0f} m²)")
    if best("sea_share") and row["sea_count"]:
        out.append(f"الإطلالة البحرية في {row['sea_count']} من أصل {_types_word(row['room_count'])}" if arabic else f"sea views in {row['sea_count']} of {row['room_count']} room types")
    if best("private_pool_count"):
        out.append(f"مسبح خاص في {row['private_pool_count']} نوع غرفة" if arabic else f"{row['private_pool_count']} room types with a private pool")
    if best("family_count"):
        out.append(f"{row['family_count']} من أنواع الغرف بتناسب العائلات (سعة 4 أفراد أو أكتر)" if arabic else f"{row['family_count']} family-sized room types (4+ guests)")
    if row["kids_club"]:
        out.append("فيه نادي للأطفال" if arabic else "has a kids club")
    if row["min_price"] is not None and all(o["min_price"] is None or row["min_price"] <= o["min_price"] for o in others):
        out.append(f"أقل سعر أساسي مسجل {row['min_price']:,.0f} جنيه" if arabic else f"lowest recorded base price from {row['min_price']:,.0f} EGP")
    return out


def generate_hotel_recommendation_reply(
    db: Session,
    hotels: list,
    language: str,
    conversation_id: str | None = None,
    reason_followup: bool = False,
    message: str = "",
    selected_rank: int | None = None,
) -> str:
    """Compare the branches on registered data and recommend one for what the customer said."""
    arabic = language == "Arabic"
    hotels = list(hotels or [])
    if not hotels:
        return "لم أجد بيانات كافية لترشيح فرع." if arabic else "I couldn't find enough registered data to recommend a property."
    prefs = parse_recommendation_preferences(message)
    saved = get_booking_context(db, conversation_id) if conversation_id else {}
    previous_prefs = saved.get("recommendation_preferences") or {}
    if saved.get("current_topic") == "hotel_recommendation" and previous_prefs:
        latest_criterion = prefs.criterion
        for field in ("family", "couple", "pool", "sea", "budget", "luxury", "size", "facilities"):
            setattr(prefs, field, bool(getattr(prefs, field) or previous_prefs.get(field)))
        prefs.guests = prefs.guests or previous_prefs.get("guests")
        prefs.unsupported = sorted(set(prefs.unsupported) | set(previous_prefs.get("unsupported", [])))
        prefs.criterion = latest_criterion or previous_prefs.get("criterion")
    if prefs.criterion == "VIEW_UNSPECIFIED":
        return ("تقصد الإطلالة البحرية ولا إطلالة الحديقة؟" if arabic
                else "Do you mean a sea view or a garden view?")

    has_preferences = any((
        prefs.family,
        prefs.couple,
        prefs.pool,
        prefs.sea,
        prefs.budget,
        prefs.luxury,
        prefs.size,
        prefs.facilities,
        bool(prefs.guests),
        bool(prefs.unsupported),
    ))

    metrics = [_hotel_recommendation_metrics(db, hotel) for hotel in hotels]
    _score_hotels(metrics, prefs)
    if prefs.family:
        family_matches = [row for row in metrics if row["family_count"] > 0]
        if family_matches:
            metrics = family_matches
    if prefs.pool:
        pool_matches = [row for row in metrics if row["private_pool_count"] > 0 or row["pool"]]
        if pool_matches:
            metrics = pool_matches
    multi_criteria = sum((
        bool(prefs.sea or prefs.criterion == "BEST_SEA_VIEW"),
        bool(prefs.facilities or prefs.criterion == "BEST_FACILITIES"),
        bool(prefs.size or prefs.criterion == "BEST_ROOM_SIZE"),
        bool(prefs.family or prefs.criterion == "BEST_FAMILY"),
        bool(prefs.pool),
    )) > 1
    if not multi_criteria and prefs.criterion in {"HIGHEST_PRICE", "LOWEST_PRICE", "BEST_SEA_VIEW", "BEST_GARDEN_VIEW", "BEST_ROOM_SIZE", "BEST_FAMILY", "BEST_FACILITIES"}:
        reverse = prefs.criterion != "LOWEST_PRICE"
        metrics.sort(key=lambda row: (
            row.get("criterion_value") is None,
            -(float(row["criterion_value"])) if row.get("criterion_value") is not None and reverse else
            (float(row["criterion_value"]) if row.get("criterion_value") is not None else 0),
            row["hotel"].name.casefold(),
        ))
        if not any(row.get("criterion_value") is not None for row in metrics):
            return ("مش عندي بيانات مسجلة كفاية للمقارنة بالمعيار ده." if arabic
                    else "I do not have enough recorded data to compare on that criterion.")
    elif prefs.criterion == "BEST_OVERALL"and not has_preferences:
        # "Best overall" has no objective winner in the available records.
        # Keep every active branch and explain the trade-offs instead of using
        # the largest average room area as an unstated universal preference.
        metrics.sort(key=lambda row: row["hotel"].name.casefold())
    else:
        metrics.sort(key=lambda row: (-row["score"], row["hotel"].name.casefold()))
    if selected_rank is not None and int(selected_rank) >= len(metrics):
        return ("مش موجود فرع تاني في المقارنة المحفوظة." if arabic
                else "There is no second branch in the saved comparison.")
    if selected_rank is not None:
        selected_rank = max(0, min(int(selected_rank), len(metrics) - 1))
    chosen = metrics[selected_rank or 0]
    others = [row for index, row in enumerate(metrics) if index != (selected_rank or 0)]
    if conversation_id:
        update_booking_context(db, conversation_id, {
            "current_hotel_id": None,
            "current_room_type_id": None,
            "last_room_type_ids": None,
            "current_topic": "hotel_recommendation",
            "current_city_id": None,
            "last_hotel_ids": [row["hotel"].id for row in metrics],
            "recommendation_preferences": {
                "family": prefs.family, "couple": prefs.couple, "pool": prefs.pool,
                "sea": prefs.sea, "budget": prefs.budget, "luxury": prefs.luxury,
                "size": prefs.size, "guests": prefs.guests,
                "facilities": prefs.facilities,
                "unsupported": prefs.unsupported,
                "criterion": prefs.criterion.value if hasattr(prefs.criterion, "value") else prefs.criterion,
            },
            "requested_language": language,
        })
    name = get_hotel_display_name(chosen["hotel"], language)
    reasons = _strengths(chosen, others, arabic)
    criterion_reason_builders = {
        "HIGHEST_PRICE": lambda: f"أعلى سعر أساسي مسجل عندي {chosen['max_price']:,.0f} جنيه" if arabic else f"highest registered base price is {chosen['max_price']:,.0f} EGP",
        "LOWEST_PRICE": lambda: f"أقل سعر أساسي مسجل عندي {chosen['min_price']:,.0f} جنيه" if arabic else f"lowest registered base price is {chosen['min_price']:,.0f} EGP",
        "BEST_SEA_VIEW": lambda: f"الإطلالة البحرية مسجلة في {chosen['sea_count']} من {chosen['room_count']} نوع غرفة" if arabic else f"sea views are recorded for {chosen['sea_count']} of {chosen['room_count']} room types",
        "BEST_GARDEN_VIEW": lambda: f"إطلالة الحديقة مسجلة في {chosen['garden_count']} من {chosen['room_count']} نوع غرفة" if arabic else f"garden views are recorded for {chosen['garden_count']} of {chosen['room_count']} room types",
        "BEST_ROOM_SIZE": lambda: f"متوسط المساحة المسجلة {chosen['average_area']:.0f} م²" if arabic else f"largest recorded average room area is {chosen['average_area']:.0f} m²",
        "BEST_FAMILY": lambda: f"عدد أنواع الغرف بسعة عائلية {chosen['family_count']}" if arabic else f"{chosen['family_count']} room types have recorded family capacity",
        "BEST_FACILITIES": lambda: f"لديه {chosen['facility_count']} مرافق فندقية مسجلة" if arabic else f"it has {chosen['facility_count']} registered hotel facilities",
    }
    criterion_reason_builder = criterion_reason_builders.get(prefs.criterion)
    criterion_reason = criterion_reason_builder() if criterion_reason_builder and not multi_criteria else None
    if criterion_reason:
        reasons = [criterion_reason]
    if multi_criteria:
        reasons = []
        if prefs.sea and chosen["sea_count"]:
            reasons.append(
                f"الإطلالة البحرية مسجلة في {chosen['sea_count']} من {chosen['room_count']} نوع غرفة"
                if arabic else f"sea views are recorded for {chosen['sea_count']} of {chosen['room_count']} room types"
            )
        if prefs.facilities and chosen.get("facility_count") is not None:
            reasons.append(
                f"لديه {chosen['facility_count']} مرافق مسجلة"
                if arabic else f"it has {chosen['facility_count']} registered facilities"
            )

    wants = []
    if prefs.family: wants.append("عيلة" if arabic else "family")
    if prefs.couple: wants.append("رحلة رومانسية" if arabic else "a romantic trip")
    if prefs.pool: wants.append("مسبح" if arabic else "pool")
    if prefs.sea: wants.append("بحر" if arabic else "sea")
    if prefs.facilities: wants.append("إمكانيات" if arabic else "facilities")
    if prefs.budget: wants.append("ميزانية" if arabic else "budget")
    if prefs.luxury: wants.append("رفاهية" if arabic else "luxury")

    if reason_followup:
        if not others:
            return (f"{name} هو الفرع الوحيد المسجل عندي في الاختيار ده." if arabic
                    else f"{name} is the only branch I have registered for this choice.")
        runner = others[0]
        runner_name = get_hotel_display_name(runner["hotel"], language)
        points = reasons
        if arabic:
            body = "؛ ".join(points) if points else "الفروق بين الفروع في البيانات المسجلة صغيرة"
            return (f"رشّحت {name} لأن {body}. أقرب فرع ليه هو {runner_name}"
                    f"{(' (متوسط المساحة ' + format(runner['average_area'], '.0f') + ' م²)') if runner['average_area'] else ''}. "
                    "\u0644\u0645 \u0623\u0639\u0631\u0636 \u062f\u0631\u062c\u0627\u062a \u0631\u0642\u0645\u064a\u0629 \u0644\u0644\u0646\u0638\u0627\u0641\u0629 \u0623\u0648 \u062a\u0642\u064a\u064a\u0645\u0627\u062a \u0627\u0644\u0636\u064a\u0648\u0641 \u0644\u0639\u062f\u0645 \u062a\u0648\u0641\u0631 \u062f\u0631\u062c\u0627\u062a \u0645\u0648\u062b\u0648\u0642\u0629 \u0644\u0644\u0627\u0639\u062a\u0645\u0627\u062f \u0639\u0644\u064a\u0647\u0627. \u062a\u062d\u0628 \u0623\u0641\u0635\u0651\u0644\u0643 \u063a\u0631\u0641 \u0627\u0644\u0641\u0631\u0639\u061f")
        body = "; ".join(points) if points else "the registered differences between branches are small"
        return (f"I recommended {name} because {body}. The closest alternative is {runner_name}"
                f"{(' (average room size ' + format(runner['average_area'], '.0f') + ' m²)') if runner['average_area'] else ''}. "
                "I did not use cleanliness or guest-rating scores because no verified scores were available. Want me to go through its rooms?")

    def line(row):
        facts = []
        if row["average_area"] and (prefs.size or prefs.criterion == "BEST_ROOM_SIZE"):
            facts.append(f"متوسط المساحة {row['average_area']:.0f} م²" if arabic else f"average room size {row['average_area']:.0f} m²")
        if row["room_count"] and row["sea_count"] and (prefs.sea or prefs.criterion == "BEST_OVERALL"):
            facts.append(f"إطلالة بحرية في {row['sea_count']} من أصل {_types_word(row['room_count'])}" if arabic else f"sea views in {row['sea_count']} of {row['room_count']} room types")
        if row["garden_count"] and prefs.criterion == "BEST_GARDEN_VIEW": facts.append(f"إطلالة حديقة في {row['garden_count']} نوع غرفة" if arabic else f"garden views in {row['garden_count']} room types")
        if row["private_pool_count"]: facts.append(f"{row['private_pool_count']} بمسبح خاص" if arabic else f"{row['private_pool_count']} with private pool")
        if row["min_price"] is not None: facts.append(f"يبدأ من {row['min_price']:,.0f} جنيه" if arabic else f"from {row['min_price']:,.0f} EGP")
        if prefs.criterion == "HIGHEST_PRICE" and row["max_price"] is not None: facts.append(f"أعلى سعر أساسي مسجل {row['max_price']:,.0f} جنيه" if arabic else f"highest recorded base price {row['max_price']:,.0f} EGP")
        if (prefs.facilities or prefs.criterion in {"BEST_FACILITIES", "BEST_OVERALL"}) and row["facility_count"] is not None: facts.append(f"{row['facility_count']} مرافق مسجلة" if arabic else f"{row['facility_count']} registered facilities")
        if row.get("service_information"):
            service_text = row["service_information"]
            if arabic:
                items = [item.strip(" \u2022-\t") for item in re.split(r"[;\n|,]+", service_text) if item.strip(" \u2022-\t")]
                service_text = "\u060c ".join(dict.fromkeys(localize_catalog_term(item, language) or unknown_arabic_record("service") for item in items)) or unknown_arabic_record("service")
            facts.append(("\u0627\u0644\u062e\u062f\u0645\u0627\u062a \u0627\u0644\u0645\u0633\u062c\u0644\u0629: " if arabic else "recorded services: ") + service_text)
        return f"• {get_hotel_display_name(row['hotel'], language)}: " + " | ".join(facts)

    if selected_rank is not None:
        selected_facts = []
        if prefs.sea and chosen["sea_count"]:
            selected_facts.append(
                f"إطلالة بحرية مسجلة في {chosen['sea_count']} من {chosen['room_count']} نوع غرفة"
                if arabic else f"sea views are recorded in {chosen['sea_count']} of {chosen['room_count']} room types"
            )
        if prefs.facilities and chosen.get("facility_count") is not None:
            selected_facts.append(
                f"لديه {chosen['facility_count']} مرافق مسجلة"
                if arabic else f"it has {chosen['facility_count']} registered facilities"
            )
        details = "، ".join(selected_facts) if selected_facts else (
            "دي بيانات الفرع المسجلة" if arabic else "these are the branch's registered details"
        )
        if arabic:
            return f"الفرع رقم {selected_rank + 1} في المقارنة هو {name}. {details}.\n" + line(chosen)
        return f"Branch {selected_rank + 1} in the comparison is {name}. {details}.\n" + line(chosen)

    if prefs.criterion == "BEST_OVERALL"and not has_preferences:
        if arabic:
            return "مفيش فرع أفضل مطلقًا من البيانات المتاحة؛ الاختيار يعتمد على أولوياتك. دي مقارنة الفروع النشطة حسب المعلومات المسجلة:\n" + "\n".join(line(row) for row in metrics)
        return "There is no universal best branch in the available data; it depends on your priorities. Here is a comparison of the active branches using recorded information:\n" + "\n".join(line(row) for row in metrics)

    if arabic:
        lead = f"لو بتدور على {' و'.join(wants)}، " if wants else ""
        if prefs.unsupported:
            missing = {
                "cleanliness": "النضافة",
                "reviews": "تقييمات النزلاء",
                "service": "مستوى الخدمة",
            }
            lead = (
                "للأسف " + " و".join(missing[k] for k in prefs.unsupported)
                + " مش مسجلة عندي، ومفيش بيانات موثوقة للاعتماد عليها. "
                + "لكن حسب المسجل فعلًا، " + lead
            )
        head = f"{lead}أرشحلك {name}" + (f" لأن {'، '.join(reasons[:3])}." if reasons else " حسب البيانات المسجلة.")
        lines = [head]
        if others:
            lines.append("المقارنة السريعة:")
            lines += [line(row) for row in metrics[:4]]
        lines.append("تحب أفصّلك غرف " + name + " ولا أقارنه بفرع تاني؟")
        return "\n".join(lines)
    lead = f"If you're after {' and '.join(wants)}, " if wants else ""
    if prefs.unsupported:
        missing = {"cleanliness": "cleanliness", "reviews": "guest reviews", "service": "service quality"}
        lead = ("Unfortunately " + " and ".join(missing[k] for k in prefs.unsupported)
                    + "\u0644\u0627 \u062a\u062a\u0648\u0641\u0631 \u0644\u062f\u064a \u0628\u064a\u0627\u0646\u0627\u062a \u0645\u0648\u062b\u0648\u0642\u0629 \u0644\u0644\u0627\u0639\u062a\u0645\u0627\u062f \u0639\u0644\u064a\u0647\u0627. \u0644\u0643\u0646 \u062d\u0633\u0628 \u0627\u0644\u0645\u0633\u062c\u0644 \u0641\u0639\u0644\u064b\u0627، " + lead)
    head = f"{lead}I'd recommend {name}" + (f" because of {'; '.join(reasons[:3])}." if reasons else " based on the registered data.")
    lines = [head]
    if others:
        lines.append("Quick comparison:")
        lines += [line(row) for row in metrics[:4]]
    lines.append(f"Want me to go through {name}'s rooms or compare it with another branch?")
    return "\n".join(lines)

async def generate_promotion_reply(
    db: Session,
    hotel,
    message: str,
    language: str,
    conversation_context: list[dict] | None = None,
) -> str:
    promotions = get_hotel_promotions(db=db, hotel_id=hotel.id)
    fallback = format_promotions_reply(promotions, language)
    return await try_generate_grounded_reply(
        fallback_reply=fallback,
        customer_message=message,
        language=language,
        conversation_context=conversation_context,
        hotel=hotel,
        additional_data={
            "answer_type": "promotions",
            "promotions": promotions,
            "promotions_checked": True,
        },
    )

# =========================================================
# 15. Booking context and missing information
# =========================================================





def get_referenced_room_ids(
    db: Session,
    hotel_id: int,
    conversation_context: list[dict] | None,
) -> list[int] | None:
    """Resolve ordinal room references against this hotel's current catalog.

    Customer wording supplies the reference; room identity and ordering always
    come from the active PostgreSQL catalog for the selected property.
    """
    reference = None
    for item in reversed(conversation_context or []):
        if item.get("sender_type") != "CUSTOMER":
            continue
        text = normalize_text(item.get("content", ""))
        if re.search(r"\b(?:first|1st)\s+(?:two|2)\b|\b(?:both|the two)\s+rooms?\b", text):
            reference = 2
            break
        if re.search(r"\b(?:first|1st)\s+room\b", text):
            reference = 1
            break
        if re.search(r"\b(?:second|2nd)\s+room\b", text):
            reference = 2
            break
        if re.search(r"\b(?:third|3rd)\s+room\b", text):
            reference = 3
            break

    if reference is None:
        return None
    rooms = get_room_types_by_hotel(db=db, hotel_id=hotel_id)
    return [room.id for room in rooms[:reference]]


def get_named_room_ids(db: Session, hotel_id: int, message: str) -> list[int] | None:
    """Resolve room mentions conservatively against this hotel's active catalog."""
    rooms = get_room_types_by_hotel(db=db, hotel_id=hotel_id)
    matches, _status, _label = resolve_named_room_types(message, rooms)
    return matches or None


def _room_search_aliases(room) -> list[str]:
    aliases = [room.name, getattr(room, "name_ar", None)]
    normalized_name = normalize_text(room.name)
    normalized_category = normalize_text(getattr(room, "room_category", ""))
    if _is_duplex_room(room):
        aliases.extend(DUPLEX_ALIASES)
    # Individual descriptive tokens support partial room references; generic
    # accommodation/category terms are omitted to prevent broad false matches.
    generic = {
        "room", "rooms", "suite", "suites", "villa", "family",
        "premium", "superior", "junior", "bedroom", "view", "sea", "garden",
        "pool", "resort", "standard", "classic", "king", "twin",
    }
    aliases.extend(
        token for token in normalized_name.split()
        if len(token) >= 5 and token not in generic
    )
    return [alias for alias in aliases if alias]


def _is_duplex_room(room) -> bool:
    if "duplex" in normalize_text(getattr(room, "name", "")):
        return True
    if normalize_text(getattr(room, "room_category", "")) == "duplex":
        return True
    return match_aliases(getattr(room, "name_ar", "") or "", DUPLEX_ALIASES).status == "matched"


def resolve_named_room_types(message: str, rooms: list) -> tuple[list[int], str, str | None]:
    """Return (room ids, status, requested concept) without guessing records."""
    normalized_message = normalize_text(message)
    # Arabic conjunctions are commonly attached to the following English name
    # ("وDeluxe Suite"). Separate script boundaries before exact matching so
    # the second entity in a comparison is not silently dropped.
    normalized_message = re.sub(r"(?<=[\u0600-\u06ff])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[\u0600-\u06ff])", " ", normalized_message)

    # A complete stored name is decisive. Multiple complete names are allowed
    # for a comparison; partial and fuzzy matches are evaluated afterwards.
    exact_ids = [
        room.id for room in rooms
        if any(
            normalize_text(alias)
            and f" {normalize_text(alias)} " in f" {normalized_message} "
            for alias in (room.name, getattr(room, "name_ar", None))
            if alias
        )
    ]
    if exact_ids:
        return list(dict.fromkeys(exact_ids)), "matched", None

    duplex = match_aliases(message, DUPLEX_ALIASES)
    if duplex.status in {"matched", "clarify"}:
        matches = [
            room.id for room in rooms
            if _is_duplex_room(room)
        ]
        if duplex.status == "clarify":
            return [], "clarify", "Duplex"
        if matches:
            return matches, "matched", "Duplex"
        return [], "missing", "Duplex"

    ranked = rank_entities(
        message,
        [(str(room.id), _room_search_aliases(room)) for room in rooms],
    )
    if ranked.status == "matched" and ranked.candidate:
        return [int(ranked.candidate)], "matched", None
    if ranked.status == "clarify":
        return [], "clarify", ranked.candidate
    return [], "none", None




# =========================================================
# 16. Price formatting and search result fallbacks
# =========================================================

def format_money(value: Any, arabic: bool) -> str:
    """Arabic: "8,400 جنيه" (no stray "EGP"/".00"); English keeps the existing format."""
    if not arabic:
        return format_egp(value)
    amount = Decimal(str(value))
    text = f"{amount:,.0f}" if amount == amount.to_integral_value() else f"{amount:,.2f}"
    return f"{text} جنيه"


def format_egp(
    value: Any,
) -> str:

    amount = Decimal(str(value))

    return f"{amount:,.2f} EGP"




def generate_base_price_reply(db: Session, hotel, message: str, language: str, conversation_id: str) -> str:
    """Answer from a persisted room base price, independent of stay dates."""
    rooms = get_room_types_by_hotel(db, hotel.id)
    if not rooms:
        return "\u0644\u0645 \u0623\u062c\u062f \u0623\u0646\u0648\u0627\u0639 \u063a\u0631\u0641 \u0645\u0633\u062c\u0644\u0629 \u0644\u0647\u0630\u0627 \u0627\u0644\u0641\u0646\u062f\u0642." if language == "Arabic" else "I couldn't find any listed room types at this hotel."
    named_ids, status, concept = resolve_named_room_types(message, rooms)
    bedroom_count_filter = requested_bedroom_count(message)
    if status == "missing" and concept == "Duplex":
        return "\u0644\u0645 \u0623\u062c\u062f \u063a\u0631\u0641\u0629 Duplex \u0645\u0633\u062c\u0644\u0629 \u0641\u064a \u0647\u0630\u0627 \u0627\u0644\u0641\u0646\u062f\u0642." if language == "Arabic" else "I couldn't find a Duplex room in this hotel's records."
    if status == "clarify" and bedroom_count_filter is None:
        return "\u0647\u0644 \u064a\u0645\u0643\u0646\u0643 \u062a\u0648\u0636\u064a\u062d \u0627\u0633\u0645 \u0627\u0644\u063a\u0631\u0641\u0629 \u0627\u0644\u062a\u064a \u062a\u0642\u0635\u062f\u0647\u0627\u061f" if language == "Arabic" else "Which room did you mean?"
    if bedroom_count_filter is None and not named_ids and message_mentions_specific_room_name(message):
        return room_name_clarification_reply(language)

    context = get_booking_context(db, conversation_id) if conversation_id else {}
    text = normalize_text(message)
    asks_all = bool(re.search(r"\b(?:all|every|each)\b|\u0643\u0644|\u062c\u0645\u064a\u0639|\u0627\u0644\u063a\u0631\u0641|\u0627\u0646\u0648\u0627\u0639 \u0627\u0644\u063a\u0631\u0641", text))
    if bedroom_count_filter is not None and not named_ids:
        selected = [
            room for room in rooms
            if room.bedroom_count == bedroom_count_filter
        ]
    elif named_ids:
        selected = [room for room in rooms if room.id in set(named_ids)]
    elif not asks_all and context.get("current_room_type_id"):
        selected = [room for room in rooms if room.id == int(context["current_room_type_id"])]
    elif not asks_all and context.get("last_room_type_ids"):
        ids = set(context["last_room_type_ids"])
        singular_reference = bool(re.search(r"\b(?:it|its|that|this|that one)\b|\u0633\u0639\u0631\u0647\u0627|\u0633\u0639\u0631\u0647|\u062f\u064a|\u062f\u0647|\u0647\u064a", text))
        if len(ids) > 1 and singular_reference:
            return room_name_clarification_reply(language)
        selected = [room for room in rooms if room.id in ids]
    else:
        selected = rooms

    if conversation_id:
        update_booking_context(db, conversation_id, {
            "last_room_type_ids": [room.id for room in selected],
            "current_room_type_id": selected[0].id if len(selected) == 1 else None,
            "current_topic": "price",
            "requested_language": language,
        })
    if bedroom_count_filter is not None and not named_ids:
        if not selected:
            return (
                f"لا توجد غرف مسجلة تحتوي على {bedroom_count_filter} غرفة نوم في هذا الفرع."
                if language == "Arabic" else
                f"No room types with {bedroom_count_filter} bedrooms are registered at this branch."
            )
        return format_filtered_room_prices(db, selected, language)
    prices = format_room_base_prices(db, selected, language)
    if is_room_price_rationale_request(message) and len(selected) > 1:
        return format_room_price_rationale(selected, prices, language)
    arabic = language == "Arabic"
    # Show a currency only when it comes from a selected, eligible price record.
    confirmed_currencies = {
        room.base_price_currency_code
        for room in selected
        if room.id in prices and room.base_price_currency_code
    }
    currency_label = next(iter(confirmed_currencies)) if len(confirmed_currencies) == 1 else None
    if arabic:
        heading = f"\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a\u0629 \u0627\u0644\u0645\u0633\u062c\u0644\u0629 \u0641\u064a {get_hotel_display_name(hotel, language)}"
        if currency_label == "EGP":
            heading += " (بالجنيه المصري)"
    else:
        heading = f"Stored room base prices at {getattr(hotel, 'name', 'this hotel')}"
        if currency_label:
            heading += f" ({currency_label})"
    lines = [
        heading + ":"
    ]
    for room in selected:
        name = (getattr(room, "name_ar", None) or room.name) if arabic else room.name
        price = prices.get(room.id)
        value = format_money(price, arabic) if price is not None else ("\u063a\u064a\u0631 \u0645\u062a\u0648\u0641\u0631 \u062d\u0627\u0644\u064a\u064b\u0627" if arabic else "Not currently available")
        marker = ""
        lines.append(f"{name}: {value}{marker}")
    return "\n".join(lines)



# =========================================================
# 17. Actual price and availability search
# =========================================================





# =========================================================
# 18. Main message processing
# =========================================================

async def _process_customer_message_impl(
    db: Session,
    message: str,
    conversation_id: str | None = None,
):
    started = perf_counter()

    if not message or not message.strip():
        raise ValueError("Message cannot be empty.")

    # Keep the customer's submitted text intact; matching routines normalize a
    # private copy and should never rewrite stored/displayed conversation text.

    conversation = get_or_create_conversation(
        db=db,
        conversation_id=conversation_id,
    )

    customer_message = save_message(
        db=db,
        conversation=conversation,
        sender_type="CUSTOMER",
        content=message,
    )

    conversation_context = get_previous_conversation_context(
        db=db,
        conversation_id=conversation.id,
        current_message_id=customer_message.id,
    )

    # "اشرح المميزات": explained from the feature glossary in the database (deterministic, needs no model).
    _lang = infer_language(message, conversation_context)
    explanation = maybe_explain_features(db, message, _lang, get_booking_context(db, conversation.conversation_id))
    if explanation:
        assistant_message, explanation = _save_customer_reply(db, conversation, explanation, _lang)
        return {
            "conversation": conversation,
            "customer_message": customer_message,
            "assistant_message": assistant_message,
            "reply": explanation,
        }

    # Understanding by the model, facts from the database (falls through to the rule-based
    # pipeline below when the model is unavailable or no data lookup applies).
    try:
        agent_reply = await run_agent(
            db=db,
            message=message,
            conversation_id=conversation.conversation_id,
            conversation_context=conversation_context,
            booking_context=get_booking_context(db, conversation.conversation_id),
        )
    except Exception:
        logger.exception("agent_failed falling_back_to_pipeline")
        agent_reply = None
    if agent_reply:
        agent_language = infer_language(message, conversation_context)
        assistant_message, agent_reply = _save_customer_reply(
            db, conversation, agent_reply, agent_language
        )
        logger.info("chat_agent_short_circuit_complete duration_ms=%.1f", (perf_counter() - started) * 1000)
        return {
            "conversation": conversation,
            "customer_message": customer_message,
            "assistant_message": assistant_message,
            "reply": agent_reply,
        }

    return await _run_pipeline(db, message, conversation, customer_message, conversation_context, started)


def _save_customer_reply(db, conversation, reply: str, language: str):
    """Apply the final provenance guard before persisting any Chat response."""
    safe_reply = customer_safe_fallback(reply, language)
    saved_message = save_message(
        db=db,
        conversation=conversation,
        sender_type="ASSISTANT",
        content=safe_reply,
    )
    return saved_message, safe_reply


def _save_followup_entities(db, conversation, hotel, intent: str, message: str, language: str) -> None:
    """Persist the useful entity from a hotel turn for short follow-up questions."""
    if hotel is None:
        return
    from app.services.hotel_content_service import get_hotel_restaurants

    previous_context = get_booking_context(db, conversation.conversation_id)
    updates: dict[str, Any] = {"current_hotel_id": hotel.id, "current_city_id": hotel.city_id}
    if str(previous_context.get("current_hotel_id")) != str(hotel.id):
        updates["current_airport_code"] = None
        updates["current_vehicle_type"] = None
    topic_by_intent = {
        "HOTEL_GENERAL_INQUIRY": "hotel_overview",
        "HOTEL_FACILITY_INQUIRY": "hotel_facility",
        "HOTEL_MEAL_INQUIRY": "meal",
        "HOTEL_TRANSPORTATION_INQUIRY": "transportation",
        "HOTEL_POLICY_INQUIRY": "hotel_policy",
        "HOTEL_LOCATION_INQUIRY": "hotel_location",
        "HOTEL_CONTACT_INQUIRY": "hotel_contact",
        "HOTEL_SERVICE_INQUIRY": "hotel_service",
    }
    if intent in topic_by_intent:
        updates["current_topic"] = topic_by_intent[intent]
    if intent in {"HOTEL_FACILITY_INQUIRY", "HOTEL_SERVICE_INQUIRY"}:
        decision = resolve_requested_facility(message)
        if decision.status == "matched" and decision.candidate:
            updates["current_service_code"] = normalize_text(decision.candidate).replace(" ", "_").upper()
        updates["current_feature_query"] = message
    if intent == "HOTEL_MEAL_INQUIRY":
        meal = detect_meal_focus(message)
        if meal:
            updates["current_meal_type"] = meal
        restaurants = get_hotel_restaurants(db, hotel.id)
        if restaurants:
            restaurant_match = rank_entities(
                message,
                [(row["name"], [row["name"], row.get("cuisine") or "", row.get("venue_type") or ""])
                 for row in restaurants],
            )
            if restaurant_match.status == "matched" and restaurant_match.candidate:
                updates["current_restaurant_name"] = restaurant_match.candidate
    if intent == "HOTEL_TRANSPORTATION_INQUIRY":
        airports = get_hotel_airports(db, hotel.id)
        _scoped, airport_code, vehicle_type = resolve_transport_selection(
            airports, message, previous_context, hotel.id
        )
        updates["current_airport_code"] = airport_code
        updates["current_vehicle_type"] = vehicle_type
    if intent not in {"HOTEL_ROOM_INQUIRY", "HOTEL_PRICE_INQUIRY", "HOTEL_AVAILABILITY_INQUIRY"}:
        updates["requested_language"] = language
    update_booking_context(db, conversation.conversation_id, updates)


async def _run_pipeline(db, message, conversation, customer_message, conversation_context, started):
    """The rule-based pipeline (intent classification + dedicated handlers)."""
    hotel = None
    turn_booking_context = get_booking_context(db, conversation.conversation_id)
    comparison_rank = (
        branch_ordinal_index(message)
        if turn_booking_context.get("current_topic") == "hotel_recommendation"
        and turn_booking_context.get("last_hotel_ids")
        else None
    )
    comparison_followup = comparison_rank is not None
    pending_intent = turn_booking_context.get("pending_intent")
    pending_message = str(turn_booking_context.get("pending_message") or "").strip()
    room_confirmation_followup = is_room_confirmation_followup(message, conversation_context)
    location_request = is_hotel_location_request(message)
    social_act = None if location_request else detect_social_act(message)
    if social_act == "acknowledgement" and room_confirmation_followup:
        # A short "okay / تمام" after an explicit room-list offer accepts that
        # offer; continue the existing room task instead of answering as small talk.
        social_act = None
    standalone_greeting = social_act is not None

    contextual_short_count = (
        is_short_room_count_followup(message, conversation_context)
        and (
            turn_booking_context.get("current_hotel_id") is not None
            or turn_booking_context.get("current_city_id") is not None
            or bool(turn_booking_context.get("last_room_type_ids"))
        )
    )
    room_count_followup = is_room_count_request(message) or contextual_short_count
    room_catalog_followup = is_room_catalog_followup(message, conversation_context)
    prior_customer_message = next(
        (item.get("content", "") for item in reversed(conversation_context or [])
         if item.get("sender_type") == "CUSTOMER"),
        "",
    )
    explicit_city_for_turn = find_city_in_message(db, message)
    city_price_followup = bool(
        explicit_city_for_turn is not None
        and turn_booking_context.get("current_topic") in {"price", "price_comparison"}
        and len(normalize_text(message).split()) <= 8
        and not is_room_comparison_request(message, conversation_context)
        and not re.search(r"\b(?:best|recommend|cleanliness|clean|compare|features?|amenities?)\b|\u0627\u0641\u0636\u0644|\u0627\u062d\u0633\u0646|\u0646\u0638\u0627\u0641\u0629|\u0642\u0627\u0631\u0646", normalize_text(message))
    )
    city_room_count_followup = bool(
        explicit_city_for_turn is not None
        and is_room_count_request(prior_customer_message)
        and len(normalize_text(message).split()) <= 5
        and not message_mentions_room_type(message)
    )
    city_room_task_followup = bool(
        explicit_city_for_turn is not None
        and len(normalize_text(message).split()) <= 6
        and (
            is_room_count_request(prior_customer_message)
            or is_room_feature_listing_request(prior_customer_message)
            or is_room_comparison_request(prior_customer_message, conversation_context[:-1])
            or is_room_catalog_followup(prior_customer_message, conversation_context[:-1])
            or message_mentions_room_type(prior_customer_message)
        )
    )
    room_query_message = (
        prior_customer_message
        if city_room_task_followup and not city_room_count_followup
        else message
    )
    if (
        city_room_task_followup
        and not message_mentions_room_type(message)
        and is_room_feature_listing_request(prior_customer_message)
    ):
        # A short city switch inherits the previous all-room feature task, but
        # starts with the new city's complete room set rather than old room IDs.
        room_query_message = f"{prior_customer_message} all room types in this city"
    combined_room_price_request = is_room_price_comparison_request(message)
    explicit_location_hotel = (
        find_hotel_in_message(db, message)
        if location_request or pending_intent == "HOTEL_LOCATION_INQUIRY"
        else None
    )
    pending_location_clarification = bool(
        location_request
        and pending_intent == "HOTEL_LOCATION_INQUIRY"
        and pending_message
        and explicit_city_for_turn is None
        and explicit_location_hotel is None
    )
    pending_location_selection = bool(
        not location_request
        and pending_intent == "HOTEL_LOCATION_INQUIRY"
        and pending_message
        and (explicit_city_for_turn is not None or explicit_location_hotel is not None)
    )
    location_flow = location_request or pending_location_clarification or pending_location_selection
    classify_started = perf_counter()
    if location_flow:
        classification = {
            "intent": "HOTEL_LOCATION_INQUIRY",
            "category": "HOTEL",
            "language": infer_language(message, conversation_context),
            "hotel_reference": (
                "NONE"
                if pending_location_clarification
                or explicit_city_for_turn is not None
                or explicit_location_hotel is not None
                else "CURRENT" if turn_booking_context.get("current_hotel_id") is not None else "NONE"
            ),
        }
    elif room_confirmation_followup:
        classification = {
            "intent": "HOTEL_ROOM_INQUIRY",
            "category": "HOTEL",
            "language": infer_language(message, conversation_context),
            "hotel_reference": "CURRENT",
        }
    elif social_act:
        # No intent-model call needed (saves seconds); the branch below answers directly.
        classification = {"intent": "GENERAL_QUESTION", "category": "OUT_OF_SCOPE",
                          "language": "Arabic" if (is_arabic(message) or looks_like_arabizi(message)) else "English",
                          "hotel_reference": "NONE"}
    else:
        classification = await classify_customer_message(
            message=message,
            conversation_context=conversation_context,
        )
    logger.info("chat_classification_complete duration_ms=%.1f", (perf_counter() - classify_started) * 1000)

    # Room recommendations are a room task and should retain the active branch
    # instead of falling into the generic room catalog or hotel recommender.
    if not social_act and is_room_recommendation_request(message):
        classification["intent"] = "HOTEL_ROOM_INQUIRY"
        classification["category"] = "HOTEL"
        classification["hotel_reference"] = (
            "CURRENT" if turn_booking_context.get("current_hotel_id") is not None else "NONE"
        )
    elif not social_act and is_room_recommendation_followup(message, turn_booking_context):
        classification["intent"] = "HOTEL_ROOM_INQUIRY"
        classification["category"] = "HOTEL"
        classification["hotel_reference"] = "CURRENT"

    # A recommendation reason is a continuation of the saved ranking task.
    # A fresh best-property request should reach the same data-backed route
    # even when the intent classifier labels the short wording as unclear.
    recommendation_context = turn_booking_context.get("current_topic") == "hotel_recommendation"
    if is_hotel_recommendation_request(message) or comparison_followup or (
        recommendation_context and is_recommendation_reason_followup(message)
    ):
        classification["intent"] = "HOTEL_GENERAL_INQUIRY"
        classification["category"] = "HOTEL"
        classification["hotel_reference"] = "NONE"

    # A concrete room specification (beds / bedrooms / guests / view / private pool)
    # is a room request however the intent model labelled the dialect wording.
    spec_followup_turn = (
        not social_act
        and turn_booking_context.get("current_topic") in {"room_spec", "room_spec_search"}
        and is_spec_followup(message)
        and not parse_room_requirements(message).is_empty()
    )
    if (
        not social_act
        and (is_room_spec_request(message) or spec_followup_turn)
        and not is_hotel_recommendation_request(message)
        and classification.get("intent") not in {
            "HOTEL_ROOM_INQUIRY", "HOTEL_PRICE_INQUIRY", "HOTEL_AVAILABILITY_INQUIRY",
            "HOTEL_PROMOTION_INQUIRY", "HOTEL_BRANCH_LIST", "HOTEL_MEAL_INQUIRY",
        }
    ):
        classification["intent"] = "HOTEL_ROOM_INQUIRY"
        classification["category"] = "HOTEL"
        if spec_followup_turn:
            classification["hotel_reference"] = "CURRENT"
    # Short, context-dependent property questions are routed from the saved
    # entity state before a generic/branch-list classifier label can discard it.
    active_hotel = None
    active_hotel_id = turn_booking_context.get("current_hotel_id")
    if active_hotel_id is not None:
        active_hotel = get_hotel_by_id(db, int(active_hotel_id))
    explicit_hotel = find_hotel_in_message(db, message)
    explicit_city = explicit_city_for_turn

    # A new room-spec request without an explicit hotel or city is global.
    # Only a genuine spec follow-up may inherit the current hotel.
    global_room_spec_search = bool(
        not social_act
        and classification.get("intent") == "HOTEL_ROOM_INQUIRY"
        and not parse_room_requirements(message).is_empty()
        and explicit_hotel is None
        and explicit_city is None
        and not spec_followup_turn
    )

    global_branch_comparison = (
        is_hotel_recommendation_request(message)
        and explicit_hotel is None
        and explicit_city is None
    )
    city_candidates = (
        get_location_city_candidates(db, explicit_city, message, explicit_hotel)
        if explicit_city is not None and classification.get("intent") == "HOTEL_LOCATION_INQUIRY"
        else get_hotels_by_city(db, explicit_city.id) if explicit_city is not None else []
    )
    can_reuse_active_hotel = bool(
        active_hotel is not None
        and not global_room_spec_search
        and explicit_hotel is None
        and (
            explicit_city is None
            or (len(city_candidates) == 1 and city_candidates[0].id == active_hotel.id)
        )
        and classification.get("hotel_reference") != "OTHER_UNSPECIFIED"
    )
    has_resolvable_hotel_scope = explicit_hotel is not None or len(city_candidates) == 1 or can_reuse_active_hotel
    room_context_active = bool(
        turn_booking_context.get("current_room_type_id")
        or turn_booking_context.get("last_room_type_ids")
        or turn_booking_context.get("current_topic") in {
            "room_catalog", "room_details", "room_features", "room_comparison", "room_spec", "room_recommendation",
        }
    )
    if not social_act and has_resolvable_hotel_scope and not global_branch_comparison and not comparison_followup:
        if is_room_feature_question(message):
            classification.update({
                "intent": "HOTEL_ROOM_INQUIRY",
                "category": "HOTEL",
                "hotel_reference": "CURRENT" if can_reuse_active_hotel else classification.get("hotel_reference", "NONE"),
            })
        elif is_hotel_features_followup(message) and not room_context_active:
            classification.update({
                "intent": "HOTEL_FACILITY_INQUIRY",
                "category": "HOTEL",
                "hotel_reference": "CURRENT" if can_reuse_active_hotel else classification.get("hotel_reference", "NONE"),
            })
        elif (
            room_context_active
            and (
                is_room_feature_followup(message)
                or is_room_feature_listing_request(message)
                or is_room_explanation_followup(message, turn_booking_context)
            )
            and not re.search(r"\bhotel\b|الفندق|الفرع", normalize_text(message))
        ):
            classification.update({
                "intent": "HOTEL_ROOM_INQUIRY",
                "category": "HOTEL",
                "hotel_reference": "CURRENT" if can_reuse_active_hotel else classification.get("hotel_reference", "NONE"),
            })
        elif (
            turn_booking_context.get("current_topic") == "transportation"
            and (
                detect_transport_vehicle_type(message) is not None
                or re.search(r"distance|far|long|time|minutes?|hours?|price|fare|car|vehicle|كم|بعيد|المسافه|المسافة|وقت|بياخد|سعر|بكام", normalize_text(message))
            )
        ):
            classification.update({
                "intent": "HOTEL_TRANSPORTATION_INQUIRY",
                "category": "HOTEL",
                "hotel_reference": "CURRENT" if can_reuse_active_hotel else classification.get("hotel_reference", "NONE"),
            })
        elif (
            turn_booking_context.get("current_topic") in {"meal", "restaurant"}
            and re.search(r"hours?|time|when|where|مواعيد|فين|امتى|متى|يفتح|بيفتح", normalize_text(message))
        ):
            classification.update({
                "intent": "HOTEL_MEAL_INQUIRY",
                "category": "HOTEL",
                "hotel_reference": "CURRENT" if can_reuse_active_hotel else classification.get("hotel_reference", "NONE"),
            })
        elif re.search(r"airport|مطار|توصيل|استقبال", normalize_text(message)):
            classification.update({
                "intent": "HOTEL_TRANSPORTATION_INQUIRY",
                "category": "HOTEL",
                "hotel_reference": "CURRENT" if can_reuse_active_hotel else classification.get("hotel_reference", "NONE"),
            })
        elif resolve_requested_facility(message).status in {"matched", "clarify"}:
            classification.update({
                "intent": "HOTEL_FACILITY_INQUIRY",
                "category": "HOTEL",
                "hotel_reference": "CURRENT" if can_reuse_active_hotel else classification.get("hotel_reference", "NONE"),
            })
        elif is_meal_information_request(message):
            classification.update({
                "intent": "HOTEL_MEAL_INQUIRY",
                "category": "HOTEL",
                "hotel_reference": "CURRENT" if can_reuse_active_hotel else classification.get("hotel_reference", "NONE"),
            })

    # Ordinal branch references resolve only against the saved ordering.
    selected_city_hotel = None
    if comparison_rank is not None:
        index = comparison_rank
        ids = turn_booking_context.get("last_hotel_ids") or []
        if index is not None and index < len(ids):
            selected_city_hotel = get_hotel_by_id(db, int(ids[index]))
            if selected_city_hotel:
                classification["category"] = "HOTEL"
                if turn_booking_context.get("current_topic") in {"room_catalog", "room_count"}:
                    classification["intent"] = "HOTEL_ROOM_INQUIRY"
                    classification["hotel_reference"] = "CURRENT"

    # A short, explicit city change after a price answer carries the price
    # task to the new property while replacing only the city/branch scope.
    if city_price_followup and not is_hotel_location_request(message):
        classification["intent"] = "HOTEL_PRICE_INQUIRY"
        classification["category"] = "HOTEL"
        classification["hotel_reference"] = "CURRENT"

    # A branch clarification is a continuation of the customer's original
    # request. If the customer supplies a city/branch and room after we asked
    # them to choose, retain the pending task even if the classifier reads the
    # short answer as a new general or room question.
    pending_branch_followup = bool(
        pending_intent in HOTEL_INTENTS
        and pending_message
        and (explicit_city_for_turn is not None or find_hotel_in_message(db, message) is not None)
    )
    if pending_branch_followup and (
        classification.get("intent") not in {"HOTEL_PRICE_INQUIRY", "HOTEL_AVAILABILITY_INQUIRY"}
        or message_mentions_room_type(message)
    ):
        classification["intent"] = pending_intent
        classification["category"] = "HOTEL"
        classification["hotel_reference"] = "CURRENT"

    # The explicit location task remains authoritative after follow-up rules.
    # Ambiguous pending choices keep the hotel scope unset until the customer
    # names a branch or city.
    if location_flow:
        classification.update({
            "intent": "HOTEL_LOCATION_INQUIRY",
            "category": "HOTEL",
            "hotel_reference": (
                "NONE"
                if pending_location_clarification
                or explicit_city_for_turn is not None
                or explicit_location_hotel is not None
                else "CURRENT" if turn_booking_context.get("current_hotel_id") is not None else "NONE"
            ),
        })

    intent = classification["intent"]
    category = classification["category"]
    language = classification["language"]
    # The latest message always controls output language. Use script detection
    # for Arabic and English for every other script, independently of the
    # classifier's prior-turn context or language label.
    language = infer_language(message, conversation_context)
    hotel_reference = classification["hotel_reference"]

    # -----------------------------------------------------
    # 1. Out-of-scope requests
    # -----------------------------------------------------

    if social_act:
        # Greetings, thanks and goodbyes are conversation, not a hotel search.
        reply = await social_reply(
            social_act, message, language=language,
            conversation_context=conversation_context[-6:],
        )

    elif category == "OUT_OF_SCOPE":

        reply = await try_generate_grounded_reply(
            fallback_reply=generate_guard_reply(intent, language, message),
            customer_message=message,
            language=language,
            conversation_context=conversation_context,
            additional_data={"response_type": "out_of_scope_redirect"},
        )

    # -----------------------------------------------------
    # 2. Unclear requests
    # -----------------------------------------------------

    elif category == "UNCLEAR" or intent == "UNCLEAR_INTENT":

        reply = await try_generate_grounded_reply(
            fallback_reply=generate_guard_reply("UNCLEAR_INTENT", language),
            customer_message=message,
            language=language,
            conversation_context=conversation_context,
            additional_data={"response_type": "clarification"},
        )

    # -----------------------------------------------------
    # 3. Unsupported categories or intents
    # -----------------------------------------------------

    elif category != "HOTEL" or intent not in HOTEL_INTENTS:

        reply = await try_generate_grounded_reply(
            fallback_reply=generate_guard_reply("UNCLEAR_INTENT", language),
            customer_message=message,
            language=language,
            conversation_context=conversation_context,
            additional_data={"response_type": "clarification"},
        )

    # -----------------------------------------------------
    # 4. Hotel-related requests
    # -----------------------------------------------------

    else:

        # Detect brand in current message.
        brand_name = find_brand_in_message(
            db=db,
            message=message,
        )

        if pending_location_clarification:
            pending_city = find_city_in_message(db, pending_message)
            pending_city_hotels = (
                get_location_city_candidates(db, pending_city, pending_message)
                if pending_city is not None
                else []
            )
            if len(pending_city_hotels) > 1:
                reply = generate_branch_choices_reply(
                    hotels=pending_city_hotels,
                    language=language,
                    city_name=pending_city.name if pending_city is not None else None,
                )
            else:
                reply = (
                    "لسه محتاجة أعرف اسم الفندق أو الفرع عشان أبعث موقعه."
                    if language == "Arabic"
                    else "I still need the hotel or branch name before I can send its location."
                )

        elif classification.get("intent") == "HOTEL_BRANCH_LIST":
            brand_filter = None
            if not brand_name:
                current_hotel_id = turn_booking_context.get("current_hotel_id")
                if current_hotel_id:
                    current_hotel = get_hotel_by_id(db, int(current_hotel_id))
                    brand_filter = current_hotel.brand.name if current_hotel and current_hotel.brand else None
            reply = await generate_hotel_list_reply(
                db=db,
                language=language,
                message=message,
                conversation_context=conversation_context,
                brand_filter=brand_filter,
            )

        # Explicit request for another unnamed hotel.
        elif (
            hotel_reference == "OTHER_UNSPECIFIED"
            and brand_name is None
        ):

            update_booking_context(
                db=db,
                conversation_id=conversation.conversation_id,
                updates={"current_hotel_id": None},
            )

            reply = await try_generate_grounded_reply(
                fallback_reply=generate_unidentified_other_hotel_reply(language),
                customer_message=message,
                language=language,
                conversation_context=conversation_context,
                additional_data={"response_type": "branch_clarification"},
            )

        else:

            # -------------------------------------------------
            # 4.1 Find hotel explicitly mentioned in message
            # -------------------------------------------------

            requested_city_matches = []
            hotel = find_hotel_in_message(
                db=db,
                message=message,
            )
            if global_branch_comparison or comparison_followup:
                # Comparison scope comes from all active branches / saved ranking,
                # never from a hotel mentioned earlier in the conversation.
                hotel = None
            explicitly_named_hotel = hotel is not None
            if hotel is None and selected_city_hotel is not None and not comparison_followup:
                hotel = selected_city_hotel
            hotel_match_clarification = (
                get_hotel_match_clarification(db, message)
                if hotel is None
                else []
            )

            # An explicit city in the current message is a new location scope.
            # Resolve it before recovering an old hotel from conversation history;
            # otherwise a short follow-up such as “طب وشرم” can inherit a stale
            # property (for example, Alamein) from earlier turns.
            explicitly_mentioned_city = find_city_in_message(db, message)
            if explicitly_mentioned_city is not None:
                city_candidates = (
                    get_location_city_candidates(
                        db, explicitly_mentioned_city, message, hotel
                    )
                    if intent == "HOTEL_LOCATION_INQUIRY"
                    else get_hotels_by_city(
                        db=db,
                        city_id=explicitly_mentioned_city.id,
                    )
                )
                requested_city_matches = list(city_candidates)
                if intent == "HOTEL_LOCATION_INQUIRY":
                    hotel = select_location_hotel(
                        hotel,
                        requested_city_matches,
                        active_hotel,
                        explicit_city=True,
                        allow_context=False,
                    )
                    hotel_match_clarification = []
                else:
                    if (
                        hotel is not None
                        and hotel.city_id != explicitly_mentioned_city.id
                        and not explicitly_named_hotel
                    ):
                        hotel = None
                    if city_candidates:
                        if is_hotel_recommendation_request(message):
                            normalized_request = normalize_text(message)
                            explicitly_named_property = any(
                                normalize_text(candidate.name) in normalized_request
                                for candidate in city_candidates
                            )
                            if not explicitly_named_property:
                                hotel = None
                        # A city name should outrank a fuzzy property-name guess.
                        if hotel is not None and hotel.city_id != explicitly_mentioned_city.id:
                            hotel = None
                        if len(requested_city_matches) == 1 and not explicitly_named_hotel:
                            hotel = requested_city_matches[0]
                            hotel_match_clarification = []
                        elif hotel_match_clarification and any(
                            candidate.city_id != explicitly_mentioned_city.id
                            for candidate in hotel_match_clarification
                        ):
                            hotel_match_clarification = []

            # A customer may identify a unique property by its city alone,
            # including an Arabic city name (for example, “the Alexandria branch”).
            if hotel is None and not requested_city_matches and not hotel_match_clarification:
                requested_city_matches = [
                    candidate
                    for candidate in get_all_hotels(db=db)
                    if hotel_city_is_mentioned(candidate, normalize_text(message))
                ]
                if len(requested_city_matches) == 1:
                    hotel = requested_city_matches[0]

            # A city-wide count leaves the conversation scoped to that city,
            # not to whichever hotel happened to be mentioned earlier.
            if hotel is None and not requested_city_matches and not hotel_match_clarification:
                saved_context = get_booking_context(
                    db=db,
                    conversation_id=conversation.conversation_id,
                )
                if (
                    explicitly_mentioned_city is None
                    and
                    (saved_context.get("current_hotel_id") is None
                     or (saved_context.get("current_topic") == "hotel_recommendation"
                         and is_recommendation_reason_followup(message)))
                    and saved_context.get("current_city_id") is not None
                     and saved_context.get("current_topic") in {"room_count", "room_catalog", "room", "room_spec_search", "hotel_recommendation"}
                ):
                    requested_city_matches = get_hotels_by_city(
                        db=db,
                        city_id=int(saved_context["current_city_id"]),
                    )

            # -------------------------------------------------
            # 4.2 If the user explicitly refers to current hotel,
            #     recover the previously selected branch.
            # -------------------------------------------------

            if (
                intent == "HOTEL_LOCATION_INQUIRY"
                and hotel is None
                and explicitly_mentioned_city is None
            ):
                hotel = select_location_hotel(
                    None,
                    [],
                    active_hotel,
                    explicit_city=False,
                    allow_context=hotel_reference == "CURRENT",
                )

            if (
                hotel is None
                and hotel_reference == "CURRENT"
                and not requested_city_matches
                and explicitly_mentioned_city is None
            ):
                current_context = get_booking_context(
                    db=db,
                    conversation_id=conversation.conversation_id,
                )
                current_hotel_id = current_context.get("current_hotel_id")
                city_matches = []
                if current_hotel_id is not None:
                    active_hotel = get_hotel_by_id(
                        db=db,
                        hotel_id=int(current_hotel_id),
                    )
                    if active_hotel is not None and active_hotel.brand:
                        city_matches = get_brand_hotels_in_message_city(
                            db=db,
                            brand_name=active_hotel.brand.name,
                            message=message,
                        )
                        if len(city_matches) == 1:
                            hotel = city_matches[0]
                        elif not city_matches:
                            hotel = active_hotel
                if hotel is None and not city_matches:
                    hotel = find_hotel_in_conversation(
                        db=db,
                        conversation_id=conversation.id,
                    )

            # -------------------------------------------------
            # 4.3 Recover previous brand for follow-up messages.
            #     Examples:
            #     "What rooms are available?"
            #     "What are the prices?"
            #     "What facilities does the hotel have?"
            # -------------------------------------------------

            previous_brand = None

            if (hotel is None and brand_name is None and not requested_city_matches
                    and not global_branch_comparison and not comparison_followup
                    and not global_room_spec_search
                    and explicitly_mentioned_city is None):

                previous_brand = find_brand_in_conversation(
                    db=db,
                    conversation_id=conversation.id,
                ) or turn_booking_context.get("pending_brand_name")

                if previous_brand:
                    brand_name = previous_brand

            # -------------------------------------------------
            # 4.4 Recover previous branch for follow-up messages.
            #     A previous explicit branch takes priority over
            #     a brand-only context.
            # -------------------------------------------------

            if (hotel is None and brand_name is not None and explicitly_mentioned_city is None
                    and not global_branch_comparison and not comparison_followup
                    and not global_room_spec_search):

                previous_hotel = find_hotel_in_conversation(
                    db=db,
                    conversation_id=conversation.id,
                )

                if (
                    previous_hotel is not None
                    and previous_hotel.brand
                    and normalize_text(previous_hotel.brand.name)
                    == normalize_text(brand_name)
                ):

                    hotel = previous_hotel

            # -------------------------------------------------
            # 4.5 Find branches matching brand and current city
            # -------------------------------------------------

            city_branch_matches = list(requested_city_matches)

            if (hotel is None and brand_name is not None and not city_branch_matches
                    and not global_branch_comparison and not comparison_followup):

                city_branch_matches = get_brand_hotels_in_message_city(
                    db=db,
                    brand_name=brand_name,
                    message=message,
                )

                if len(city_branch_matches) == 1:
                    hotel = city_branch_matches[0]

            if hotel is not None:
                state = get_booking_context(
                    db=db,
                    conversation_id=conversation.conversation_id,
                )
                if state.get("current_hotel_id") != hotel.id:
                    keep_room_search_context = is_room_recommendation_followup(message, state)
                    update_booking_context(
                        db=db,
                        conversation_id=conversation.conversation_id,
                        updates={
                            "previous_hotel_id": state.get("current_hotel_id"),
                            "current_hotel_id": hotel.id,
                            "current_city_id": None,
                            "last_room_type_ids": None,
                            "last_hotel_ids": None,
                            "current_room_type_id": None,
                            "current_service_code": None,
                            "current_meal_type": None,
                            "current_restaurant_name": None,
                            "current_airport_code": None,
                            "current_feature_query": None,
                            "comparison_hotel_ids": [],
                            "current_topic": state.get("current_topic") if keep_room_search_context else None,
                            "pending_intent": None,
                            "pending_message": None,
                            "pending_brand_name": None,
                        },
                    )
                elif pending_branch_followup:
                    update_booking_context(db, conversation.conversation_id, {
                        "pending_intent": None,
                        "pending_message": None,
                        "pending_brand_name": None,
                    })

            # -------------------------------------------------
            # 4.6 Multiple branches in the requested city
            # -------------------------------------------------

            if (
                hotel_match_clarification
            ):
                update_booking_context(db, conversation.conversation_id, {
                    "pending_intent": intent if intent == "HOTEL_LOCATION_INQUIRY" else pending_intent or intent,
                    "pending_message": message if intent == "HOTEL_LOCATION_INQUIRY" else pending_message or message,
                    "pending_brand_name": (
                        brand_name if intent == "HOTEL_LOCATION_INQUIRY"
                        else turn_booking_context.get("pending_brand_name") or brand_name or previous_brand
                    ),
                })
                candidate_names = [
                    get_hotel_display_name(candidate, language)
                    for candidate in hotel_match_clarification
                ]
                if language == "Arabic":
                    reply = "هل تقصد أحد هذين الفندقين؟ " + " أو ".join(candidate_names) + "؟"
                else:
                    reply = "Which hotel did you mean: " + " or ".join(candidate_names) + "?"

            elif hotel is None and (
                is_hotel_recommendation_request(message)
                or comparison_followup
                or (recommendation_context and is_recommendation_reason_followup(message))
            ):
                recommendation_hotels = list(city_branch_matches)
                if comparison_followup:
                    recommendation_hotels = [
                        selected for hotel_id in (turn_booking_context.get("last_hotel_ids") or [])
                        if (selected := get_hotel_by_id(db, int(hotel_id))) is not None
                    ]
                if not recommendation_hotels and explicit_city_for_turn is not None:
                    recommendation_hotels = get_hotels_by_city(db, explicit_city_for_turn.id)
                if not recommendation_hotels and brand_name:
                    recommendation_hotels = get_hotels_for_brand(db, brand_name)
                if not recommendation_hotels:
                    recommendation_hotels = get_all_hotels(db=db)  # no city named: compare every branch
                reply = generate_hotel_recommendation_reply(
                    db=db,
                    hotels=recommendation_hotels,
                    language=language,
                    conversation_id=conversation.conversation_id,
                    reason_followup=is_recommendation_reason_followup(message),
                    message=message,
                    selected_rank=comparison_rank,
                )
                reply = await _polish_customer_reply(reply, message, language, protected_names=[h.name for h in recommendation_hotels[:4]], conversation_context=conversation_context)

            elif (
                hotel is None
                and len(city_branch_matches) > 1
                and intent == "HOTEL_ROOM_INQUIRY"
                and not combined_room_price_request
            ):

                current_room_requirements = parse_room_requirements(message)
                city_room_requirements = (
                    current_room_requirements
                    if not current_room_requirements.is_empty()
                    else parse_room_requirements(room_query_message or message)
                )
                if not (room_count_followup or city_room_count_followup) and not city_room_requirements.is_empty():
                    reply = await generate_spec_search_across_hotels(
                        db=db,
                        hotels=city_branch_matches,
                        req=city_room_requirements,
                        language=language,
                        message=room_query_message or message,
                        conversation_id=conversation.conversation_id,
                        conversation_context=conversation_context,
                        city_message=message,
                    )
                elif room_count_followup or city_room_count_followup:
                    reply = generate_city_room_count_reply(
                        db=db,
                        city_hotels=city_branch_matches,
                        language=language,
                        conversation_id=conversation.conversation_id,
                    )
                else:
                    reply = await generate_city_room_reply(
                        db=db,
                        city_hotels=city_branch_matches,
                        language=language,
                        message=room_query_message,
                        conversation_context=conversation_context,
                        conversation_id=conversation.conversation_id,
                    )

            elif (
                hotel is None
                and len(city_branch_matches) > 1
            ):

                city_name = (
                    city_branch_matches[0].city.name
                    if city_branch_matches[0].city
                    else None
                )

                fallback = generate_branch_choices_reply(
                    hotels=city_branch_matches,
                    language=language,
                    city_name=city_name,
                )

                update_booking_context(db, conversation.conversation_id, {
                    "pending_intent": intent if intent == "HOTEL_LOCATION_INQUIRY" else pending_intent or intent,
                    "pending_message": message if intent == "HOTEL_LOCATION_INQUIRY" else pending_message or message,
                    "pending_brand_name": (
                        brand_name if intent == "HOTEL_LOCATION_INQUIRY"
                        else turn_booking_context.get("pending_brand_name") or brand_name or previous_brand
                    ),
                })

                if (
                    intent == "HOTEL_LOCATION_INQUIRY"
                    or combined_room_price_request
                    or is_room_comparison_request(message, conversation_context)
                ):
                    reply = fallback
                else:
                    reply = await try_generate_grounded_reply(
                        fallback_reply=fallback,
                        customer_message=message,
                        language=language,
                        conversation_context=conversation_context,
                        additional_data={
                            "matching_branches": serialize_branch_list(
                                city_branch_matches
                            ),
                            "customer_must_select_branch": True,
                        },
                    )

            # -------------------------------------------------
            # 4.7 Brand known, but no specific branch selected
            # -------------------------------------------------

            elif (
                hotel is None
                and brand_name is not None
                and intent != "HOTEL_LOCATION_INQUIRY"
            ):

                update_booking_context(db, conversation.conversation_id, {
                    "pending_intent": pending_intent or intent,
                    "pending_message": pending_message or message,
                    "pending_brand_name": turn_booking_context.get("pending_brand_name") or brand_name,
                })

                reply = await generate_brand_hotels_reply(
                    db=db,
                    brand_name=brand_name,
                    language=language,
                    message=message,
                    conversation_context=conversation_context,
                )

            elif hotel is None and intent == "HOTEL_LOCATION_INQUIRY":
                reply = (
                    "قولي اسم الفندق أو الفرع اللي عايزة موقعه."
                    if language == "Arabic"
                    else "Tell me which hotel or branch you want the location for."
                )

            # -------------------------------------------------
            # 4.8 General hotel inquiry
            # -------------------------------------------------

            elif (
                hotel is None
                and brand_name is None
                and intent in {
                    "HOTEL_GENERAL_INQUIRY",
                    "HOTEL_LOCATION_INQUIRY",
                }
            ):

                reply = await generate_hotel_list_reply(
                    db=db,
                    language=language,
                    message=message,
                    conversation_context=conversation_context,
                )

            # -------------------------------------------------
            # 4.9 No hotel identified
            # -------------------------------------------------

            elif hotel is None and is_booking_intent(message):
                reply = format_booking_guidance(None, language)

            elif hotel is None and detect_accommodation_kind(message) and parse_room_requirements(message).is_empty():
                kind = detect_accommodation_kind(message)
                holders = []
                for other in get_all_hotels(db=db):
                    kinds = [r for r in get_room_types_by_hotel(db=db, hotel_id=other.id) if kind[0] in r.name.casefold()]
                    if kinds:
                        holders.append((get_hotel_display_name(other, language), kinds))
                if language == "Arabic":
                    lines = [f"{kind[1]} موجودة في {len(holders)} فروع:"] if holders else [f"مفيش {kind[1]} مسجلة في الفروع."]
                    lines += [f"• {name}: " + "، ".join(bilingual_room_name(r.name, language) for r in rs[:3]) for name, rs in holders]
                    if holders:
                        lines.append("قولي أي فرع وأفصّلك المواصفات والأسعار.")
                else:
                    lines = [f"{kind[0].title()}s are available at {len(holders)} branches:"] if holders else [f"No {kind[0]}s are registered."]
                    lines += [f"• {name}: " + ", ".join(r.name for r in rs[:3]) for name, rs in holders]
                    if holders:
                        lines.append("Tell me which branch and I'll give the details and prices.")
                reply = "\n".join(lines)

            elif hotel is None and intent == "HOTEL_TRANSPORTATION_INQUIRY":
                rows = [
                    (get_hotel_display_name(h, language), get_hotel_airports(db, h.id))
                    for h in get_all_hotels(db=db)
                ]
                reply = await try_generate_grounded_reply(
                    fallback_reply=format_transport_overview(rows, language),
                    customer_message=message,
                    language=language,
                    conversation_context=conversation_context,
                )

            elif (hotel is None and intent == "HOTEL_ROOM_INQUIRY"
                    and not parse_room_requirements(message).is_empty()
                    and not combined_room_price_request):
                reply = await generate_spec_search_across_hotels(
                    db=db,
                    hotels=(city_branch_matches or get_all_hotels(db=db)),
                    req=parse_room_requirements(message),
                    language=language,
                    message=message,
                    conversation_id=conversation.conversation_id,
                    conversation_context=conversation_context,
                    city_message=message,
                )

            elif hotel is None:
                if combined_room_price_request:
                    reply = generate_missing_hotel_reply(language)
                else:
                    reply = await try_generate_grounded_reply(
                        fallback_reply=generate_missing_hotel_reply(language),
                        customer_message=message,
                        language=language,
                        conversation_context=conversation_context,
                        additional_data={"response_type": "hotel_clarification"},
                    )

            # -------------------------------------------------
            # 4.10 Hotel identified: answer request
            # -------------------------------------------------

            elif (
                is_hotel_recommendation_request(message)
                and explicit_city_for_turn is not None
                and not any(
                    normalize_text(candidate.name) in normalize_text(message)
                    for candidate in get_hotels_by_city(db, explicit_city_for_turn.id)
                )
            ):
                properties = city_branch_matches or get_hotels_by_city(db, explicit_city_for_turn.id)
                if brand_name:
                    properties = [candidate for candidate in properties
                                  if candidate.brand and normalize_text(candidate.brand.name) == normalize_text(brand_name)]
                reply = generate_hotel_recommendation_reply(
                    db=db,
                    hotels=properties,
                    language=language,
                    conversation_id=conversation.conversation_id,
                    message=message,
                )
                reply = await _polish_customer_reply(reply, message, language, protected_names=[h.name for h in properties[:4]], conversation_context=conversation_context)

            elif intent == "HOTEL_FACILITY_INQUIRY":

                reply = await generate_facility_reply(
                    db=db,
                    message=message,
                    language=language,
                    hotel_name=hotel.name,
                    display_hotel_name=get_hotel_display_name(
                        hotel,
                        language,
                    ),
                    conversation_context=conversation_context,
                )

            elif intent == "HOTEL_PROMOTION_INQUIRY":

                reply = await generate_promotion_reply(
                    db=db,
                    hotel=hotel,
                    message=message,
                    language=language,
                    conversation_context=conversation_context,
                )

            elif intent in {"HOTEL_ROOM_INQUIRY", "HOTEL_MEAL_INQUIRY"}:
                if intent == "HOTEL_MEAL_INQUIRY" or is_meal_information_request(message):
                    meal_plan_facts = get_meal_plan_facts(db, hotel)
                    reply = await try_generate_grounded_reply(
                        fallback_reply=generate_meal_information_reply(db, hotel, language, message),
                        customer_message=message,
                        language=language,
                        conversation_context=conversation_context,
                        hotel=hotel,
                        additional_data={
                            "response_type": "meal_information",
                            "meal_plans": meal_plan_facts,
                            "meal_offerings": get_meal_offerings(db, hotel.id),
                        },
                    )
                elif room_confirmation_followup:
                    rooms = get_room_types_by_hotel(db, hotel.id)
                    update_booking_context(db, conversation.conversation_id, {
                        "last_room_type_ids": [room.id for room in rooms],
                        "current_room_type_id": None,
                        "current_topic": "room_catalog",
                        "requested_language": language,
                    })
                    reply = format_room_catalog_reply(rooms, hotel, language)
                elif combined_room_price_request:
                    reply = build_room_price_comparison_reply(
                        db=db,
                        hotel=hotel,
                        language=language,
                        conversation_id=conversation.conversation_id,
                        message=message,
                    )
                else:
                    reply = await generate_room_reply(
                        db=db,
                        hotel=hotel,
                        language=language,
                        message=(
                            f"{message} {pending_message}"
                            if pending_branch_followup and pending_message else room_query_message
                        ),
                        conversation_context=conversation_context,
                        conversation_id=conversation.conversation_id,
                    )

            elif intent in {
                "HOTEL_PRICE_INQUIRY",
                "HOTEL_AVAILABILITY_INQUIRY",
            }:
                resumed_message = f"{message} {pending_message}" if pending_branch_followup and pending_message else message
                if intent == "HOTEL_PRICE_INQUIRY":
                    reply = generate_base_price_reply(
                        db=db,
                        hotel=hotel,
                        message=resumed_message,
                        language=language,
                        conversation_id=conversation.conversation_id,
                    )
                else:
                    reply = (
                        "لا أقدم حاليًا فحص توافر الغرف. أستطيع مساعدتك بمعلومات الفندق والغرف والأسعار الأساسية."
                        if language == "Arabic"
                        else "Room availability checks are not offered right now. I can help with hotel and room information and basic prices."
                    )

            else:

                reply = await generate_hotel_information_reply(
                    db=db,
                    message=message,
                    language=language,
                    intent=intent,
                    hotel=hotel,
                    conversation_context=conversation_context,
                    booking_context=turn_booking_context,
                )

    # -----------------------------------------------------
    # 5. Save assistant response
    # -----------------------------------------------------

    if (
        category == "HOTEL"
        and intent in HOTEL_INTENTS
        and not is_hotel_recommendation_request(message)
        and not (
            turn_booking_context.get("current_topic") == "hotel_recommendation"
            and is_recommendation_reason_followup(message)
        )
    ):
        _save_followup_entities(db, conversation, hotel, intent, message, language)

    assistant_message, reply = _save_customer_reply(db, conversation, reply, language)

    logger.info(
        "chat_pipeline_complete intent=%s duration_ms=%.1f",
        intent,
        (perf_counter() - started) * 1000,
    )

    return {
        "conversation": conversation,
        "customer_message": customer_message,
        "assistant_message": assistant_message,
        "reply": reply,
    }


async def process_customer_message(
    db: Session,
    message: str,
    conversation_id: str | None = None,
):
    """Public request entry point with an end-to-end duration, including errors."""
    started = perf_counter()
    status = "error"
    try:
        result = await _process_customer_message_impl(db, message, conversation_id)
        status = "success"
        return result
    finally:
        logger.info("chat_request_complete status=%s duration_ms=%.1f",
                    status, (perf_counter() - started) * 1000)


