
# import re
# import logging
# from time import perf_counter

# from decimal import Decimal
# from typing import Any

# from sqlalchemy import func, select
# from sqlalchemy.orm import Session
# from app.database.models import RatePlan, RoomType

# from app.services.conversation_service import (
#     create_conversation,
#     get_active_conversation,
# )

# from app.services.chat_message_service import (
#     save_message,
#     get_conversation_messages,
# )

# from app.services.chat_guard_service import (
#     classify_customer_message,
# )

# from app.services.hotel_service import (
#     get_all_hotels,
#     get_hotel_by_id,
#     get_hotel_information,
#     get_hotels_by_city,
# )
# from app.services.hotel_content_service import (
#     get_hotel_policies,
#     get_hotel_restaurants,
#     search_hotel_faqs,
# )

# from app.services.hotel_facility_service import (
#     get_hotel_facilities_by_name,
# )

# from app.services.room_service import (
#     get_room_types_by_hotel,
#     get_room_types_by_city,
# )


# from app.services.booking_context_service import (
#     get_booking_context,
#     update_booking_context,
# )

# from app.services.promotion_service import get_hotel_promotions

# from app.services.llm_context_service import build_customer_response_context
# from app.services.fuzzy_matching_service import (
#     DUPLEX_ALIASES,
#     FUZZY_CLARIFY_THRESHOLD,
#     HOSPITALITY_ALIASES,
#     MatchDecision,
#     match_aliases,
#     normalize_search_text,
#     rank_entities,
# )

# from app.services.llm_response_service import (
#     generate_customer_response,
#     GroundedResponseValidationError,
# )


# logger = logging.getLogger(__name__)


# # =========================================================
# # 1. Hotel names and aliases
# # =========================================================

# HOTEL_NAME_ALIASES = {
#     "rixos premium seagate": [
#         "سيجيت", "سي جيت", "سيجيت بريميوم", "سي جيت بريميوم", "سيغيت",
#         "seagate", "rixos seagate", "seagate rixos", "seagate premium",
#     ],
#     "rixos radamis sharm el sheikh": [
#         "راداميس", "ريكسوس راداميس", "radamis sharm", "rixos radamis",
#     ],
#     "club prive by rixos sharm el sheikh": [
#         "كلوب بريفيه", "كلوب بريف", "club prive rixos", "club prive sharm",
#     ],
#     "rixos montaza alexandria": [
#         "ريكسوس منتزه",
#         "ريكسوس المنتزه",
#         "ريكسوس منتزه اسكندرية",
#         "ريكسوس المنتزه اسكندرية",
#         "ريكسوس الاسكندرية",
#         "ريكسوس اسكندرية",
#         "فندق ريكسوس منتزه",
#         "فندق ريكسوس المنتزه",
#         "فندق ريكسوس الاسكندرية",
#         "فندق ريكسوس اسكندرية",
#         "rixos montaza",
#         "rixos montaza alexandria",
#         "rixos montazah",
#         "rixos alexandria",
#     ],

#     "rixos sharm el sheikh": [
#         "ريكسوس شرم الشيخ",
#         "فندق ريكسوس شرم الشيخ",
#         "rixos sharm el sheikh",
#         "rixos sharm elsheikh",
#         "rixos sharm el-sheikh",
#     ],
# }


# HOTEL_DISPLAY_NAMES_AR = {
#     "rixos montaza alexandria": "ريكسوس المنتزه الإسكندرية",
#     "rixos premium alamein": "ريكسوس بريميوم العلمين الجديدة",
#     "rixos premium seagate": "ريكسوس بريميوم سيجيت",
#     "rixos premium magawish suites & villas": "ريكسوس بريميوم مجاويش سويتس آند فيلاس",
#     "rixos premium magawish suites and villas": "ريكسوس بريميوم مجاويش سويتس آند فيلاس",
#     "rixos radamis sharm el sheikh": "ريكسوس راداميس شرم الشيخ",
#     "rixos sharm el sheikh": "ريكسوس شرم الشيخ",
#     "club prive by rixos sharm el sheikh": "كلوب بريفيه باي ريكسوس شرم الشيخ",
#     "club privé by rixos sharm el sheikh": "كلوب بريفيه باي ريكسوس شرم الشيخ",
#     "rixos alamein": "ريكسوس العلمين",
# }


# CITY_ALIASES = {
#     "alexandria": [
#         "اسكندرية",
#         "الاسكندرية",
#         "الإسكندرية",
#         "اسكندلرية",
#         "اسكندرية",
#         "الاسكندريه",
#         "alexandria",
#     ],
#     "sharm el sheikh": [
#         "شرم الشيخ",
#         "شرم",
#         "sharm el sheikh",
#         "sharm",
#     ],
#     "hurghada": [
#         "الغردقة",
#         "الغردقه",
#         "hurghada",
#     ],
#     "alamein": [
#         "العلمين",
#         "alamein",
#     ],
#     "new alamein": [
#         "العلمين الجديدة",
#         "العلمين الجديده",
#         "new alamein",
#     ],
# }


# def is_standalone_greeting(message: str) -> bool:
#     """Keep a casual greeting from inheriting the previous hotel task."""
#     text = normalize_text(message).strip(" ؟?!.,،")
#     text = re.sub(r"^(?:ايه العبط ده|ايه الكلام ده|ايه ده|مش فاهم|مش فاهمة)\s+", "", text)
#     return bool(re.fullmatch(
#         r"(?:ازيك|ازيكم|عامل اي|عامل ايه|عامله اي|عامله ايه|عامل إيه|عاملة اي|عاملة ايه|عاملة إيه|اهلا|اهلا وسهلا|السلام عليكم|صباح الخير|مساء الخير|"
#         r"إزيك|إزيكم|hello|hi|hey|good morning|good evening)", text
#     ))


# def is_hotel_count_request(message: str) -> bool:
#     text = normalize_text(message)
#     return bool(re.search(
#         r"كم\s+(?:عدد\s+)?(?:فروع|فنادق|الفروع|الفنادق)|عدد\s+(?:فروع|فنادق)|"
#         r"how\s+many\s+(?:rixos\s+)?(?:branches|hotels|properties)", text
#     ))


# def is_meal_information_request(message: str) -> bool:
#     text = normalize_text(message)
#     return bool(re.search(
#         r"نوع\s+(?:ال)?وجبات|انواع\s+(?:ال)?وجبات|خطط\s+(?:ال)?وجبات|"
#         r"الوجبات\s+(?:المتاحة|الموجودة|عندكم)|(?:ايه|ما)\s+(?:هي\s+)?الوجبات|"
#         r"وجبات\s+(?:الفطار|الإفطار|الغدا|الغداء|العشا|العشاء)|meal\s+plans?|types?\s+of\s+meals?|what\s+meals?",
#         text,
#     ))


# def is_solo_room_recommendation_request(message: str) -> bool:
#     text = normalize_text(message)
#     asks_best = bool(re.search(r"احسن|أحسن|أفضل|افضل|أرشح|ارشح|recommend|best", text))
#     asks_solo = bool(re.search(r"\b(?:alone|by myself|solo|one person|single guest)\b|لوحدي|لوحدى|شخص واحد|لوحده", text))
#     return asks_best and asks_solo


# def is_hotel_recommendation_request(message: str) -> bool:
#     text = normalize_text(message)
#     asks_room = bool(re.search(
#         r"\b(?:room|rooms|suite|suites|villa|bungalow)\b|"
#         r"\u063a\u0631\u0641\u0629|\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627",
#         text,
#     ))
#     asks_property = bool(re.search(
#         r"\b(?:hotel|property|branch|resort)\b|\u0641\u0646\u062f\u0642|\u0641\u0631\u0639",
#         text,
#     ))
#     if asks_room and not asks_property:
#         return False
#     return bool(re.search(
#         r"\b(?:best|better|recommend|top\s+hotel|rank\s+(?:the\s+)?hotels?)\b|"
#         r"\u0627\u0641\u0636\u0644|\u0623\u0641\u0636\u0644|\u0627\u062d\u0633\u0646|\u0623\u062d\u0633\u0646|\u0627\u0631\u0634\u062d|\u0631\u0634\u062d|\u0631\u062a\u0628|"
#         r"\u0645\u064a\u0646\s+(?:\u0647\u0648\s+)?(?:\u0627\u0644)?(?:\u0627\u0641\u0636\u0644|\u0623\u0641\u0636\u0644|\u0627\u062d\u0633\u0646|\u0623\u062d\u0633\u0646)",
#         text,
#     ))


# def is_recommendation_reason_followup(message: str) -> bool:
#     text = normalize_text(message)
#     if text == "\u0627\u0634\u0645\u0639\u0646\u064a":
#         return True
#     return bool(re.fullmatch(
#         r"(?:why|how come|why is that|why is it better|\u0644\u064a\u0647|\u0627\u0634\u0645\u0639\u0646\u0649|\u0637\u0628\s+\u0644\u064a\u0647(?:\s+\u062f\u0647\s+\u0627\u062d\u0633\u0646)?)\s*[؟?!.]*",
#         text,
#     ))


# CITY_DISPLAY_NAMES_AR = {
#     "alexandria": "الإسكندرية",
#     "sharm el sheikh": "شرم الشيخ",
#     "hurghada": "الغردقة",
#     "alamein": "العلمين",
#     "new alamein": "العلمين الجديدة",
# }


# # =========================================================
# # 2. Facility names and keywords
# # =========================================================

# FACILITY_KEYWORDS = {
#     "private beach": [
#         "private beach",
#         "beach",
#         "شاطئ خاص",
#         "البحر الخاص",
#         "شاطئ",
#         "البحر",
#         "بحر",
#     ],

#     "indoor pool": [
#         "indoor pool",
#         "مسبح داخلي",
#         "حمام سباحة داخلي",
#         "بيسين داخلي",
#     ],

#     "swimming pool": [
#         "swimming pool",
#         "pool",
#         "مسبح",
#         "حمام سباحة",
#         "حمامات السباحة",
#         "بيسين",
#     ],

#     "restaurant": [
#         "restaurant",
#         "restaurants",
#         "مطعم",
#         "مطاعم",
#     ],

#     "spa": [
#         "spa",
#         "سبا",
#         "السبا",
#     ],

#     "gym": [
#         "gym",
#         "fitness center",
#         "جيم",
#         "صالة رياضية",
#     ],

#     "kids club": [
#         "kids club",
#         "نادي الأطفال",
#         "نادي الاطفال",
#         "منطقة الأطفال",
#         "منطقة الاطفال",
#         "kids area",
#     ],

#     "water sports": [
#         "water sports",
#         "رياضات مائية",
#         "الرياضات المائية",
#     ],

#     "conference facilities": [
#         "conference",
#         "meeting rooms",
#         "قاعات اجتماعات",
#         "قاعات مؤتمرات",
#     ],

#     "parking": [
#         "parking",
#         "موقف سيارات",
#         "جراج",
#         "ركن السيارات",
#     ],
# }


# FACILITY_NAMES_AR = {
#     "PRIVATE_BEACH": "الشاطئ الخاص",
#     "INDOOR_POOL": "حمام سباحة داخلي",
#     "SWIMMING_POOL": "حمام سباحة",
#     "RESTAURANT": "مطعم",
#     "RESTAURANTS": "مطاعم",
#     "SPA": "سبا",
#     "GYM": "صالة رياضية",
#     "KIDS_CLUB": "نادي الأطفال",
#     "WATER_SPORTS": "رياضات مائية",
#     "CONFERENCE_FACILITIES": "قاعات مؤتمرات",
#     "PARKING": "موقف سيارات",
# }


# FACILITY_NAMES_BY_KEY = {
#     "private beach": "الشاطئ الخاص",
#     "indoor pool": "حمام سباحة داخلي",
#     "swimming pool": "حمام سباحة",
#     "restaurant": "مطعم",
#     "spa": "سبا",
#     "gym": "صالة رياضية",
#     "kids club": "نادي الأطفال",
#     "water sports": "رياضات مائية",
#     "conference facilities": "قاعات مؤتمرات",
#     "parking": "موقف سيارات",
# }


# # =========================================================
# # 3. Supported hotel intents
# # =========================================================

# HOTEL_INTENTS = {
#     "HOTEL_BRANCH_LIST",
#     "HOTEL_MEAL_INQUIRY",
#     "HOTEL_GENERAL_INQUIRY",
#     "HOTEL_REVIEW_INQUIRY",
#     "HOTEL_FACILITY_INQUIRY",
#     "HOTEL_ROOM_INQUIRY",
#     "HOTEL_PRICE_INQUIRY",
#     "HOTEL_PROMOTION_INQUIRY",
#     "HOTEL_AVAILABILITY_INQUIRY",
#     "HOTEL_POLICY_INQUIRY",
#     "HOTEL_LOCATION_INQUIRY",
#     "HOTEL_CONTACT_INQUIRY",
#     "HOTEL_TRANSPORTATION_INQUIRY",
#     "HOTEL_SERVICE_INQUIRY",
#     "OTHER_HOTEL_INQUIRY",
# }


# def is_room_comparison_request(
#     message: str,
#     conversation_context: list[dict] | None = None,
# ) -> bool:
#     """Recognize explicit room comparisons without waiting on model classification."""
#     text = normalize_text(message)
#     if re.search(
#         r"\b(?:price|prices|rate|rates|cost|costs|budget|egp|currency)\b|"
#         r"\u0633\u0639\u0631|\u0627\u0633\u0639\u0627\u0631|\u0623\u0633\u0639\u0627\u0631|\u062a\u0643\u0644\u0641|\u062c\u0646\u064a\u0647",
#         text,
#     ):
#         return False
#     comparison = bool(re.search(
#         r"\b(?:compare|comparison|differences?|versus|vs)\b|"
#         r"\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629|\u0627\u0644\u0641\u0631\u0642|\u0641\u0631\u0648\u0642",
#         text,
#     ))
#     if not comparison:
#         return False
#     if re.search(r"\b(?:room|rooms|suite|villa|accommodation|type|types)\b|"
#                  r"\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627|\u0627\u0646\u0648\u0627\u0639", text):
#         return True
#     history = " ".join(str(item.get("content", "")) for item in (conversation_context or [])[-6:])
#     return bool(re.search(r"\b(?:room|rooms|suite|villa)\b|\u063a\u0631\u0641|\u062c\u0646\u0627\u062d", normalize_text(history)))


# def is_room_price_comparison_request(message: str) -> bool:
#     """Recognize a request to compare room differences and prices together."""
#     text = normalize_text(message)
#     has_comparison = bool(re.search(
#         r"\b(?:difference|differences|compare|comparison|versus|vs)\b|"
#         r"\u0641\u0631\u0642|\u0641\u0631\u0648\u0642|\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629",
#         text,
#     ))
#     has_price = bool(re.search(
#         r"\b(?:price|prices|rate|rates|cost|costs)\b|"
#         r"\u0633\u0639\u0631|\u0627\u0633\u0639\u0627\u0631|\u062a\u0643\u0644\u0641",
#         text,
#     ))
#     has_room_scope = bool(re.search(
#         r"\b(?:room|rooms|suite|suites|villa|villas|type|types)\b|"
#         r"\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627|\u0646\u0648\u0639|\u0627\u0646\u0648\u0627\u0639",
#         text,
#     ))
#     return has_comparison and has_price and has_room_scope


# def is_room_count_request(message: str) -> bool:
#     text = normalize_text(message)
#     return bool(re.search(
#         r"\bhow\s+many\s+(?:room\s+)?types?\b|\bnumber\s+of\s+room\s+types?\b|"
#         r"\bhow\s+many\s+rooms?\s+types?\b|"
#         r"\b\u0643\u0645\s+(?:\u0646\u0648\u0639|\u0627\u0646\u0648\u0627\u0639)\s+(?:\u063a\u0631\u0641|\u063a\u0631\u0641\u0629)\b|"
#         r"\b\u0643\u0627\u0645\s+(?:\u0646\u0648\u0639|\u0627\u0646\u0648\u0627\u0639)\s+(?:\u063a\u0631\u0641|\u063a\u0631\u0641\u0629)\b|"
#         r"\b\u0639\u062f\u062f\s+(?:\u0627\u0646\u0648\u0627\u0639|\u0623\u0646\u0648\u0627\u0639)\s+(?:\u0627\u0644\u063a\u0631\u0641|\u063a\u0631\u0641)\b|"
#         r"\b\u0643\u0645\s+\u0639\u062f\u062f\s+(?:\u0627\u0646\u0648\u0627\u0639\s+)?\u0627\u0644\u063a\u0631\u0641\b|"
#         r"\bكم\s+عدد\s+(?:انواع\s+)?الغرف\b|"
#         r"\bكل\s+فندق\b.*\bكم\s+عدد\s+الغرف\b|"
#         r"\bhow\s+many\s+rooms?\b",
#         text,
#     ))


# def is_short_room_count_followup(message: str, conversation_context: list[dict] | None) -> bool:
#     text = normalize_text(message).strip(" ?؟!.")
#     if not re.fullmatch(r"(?:طب\s*)?(?:كم|كام)\s+(?:نوع|عدد)(?:\s+(?:الغرفة|الغرف|غرفة|غرف))?", text):
#         return False
#     recent_history = " ".join(
#         normalize_text(str(item.get("content", "")))
#         for item in (conversation_context or [])[-6:]
#     )
#     return bool(re.search(r"room|rooms|suite|villa|غرف|غرفة|جناح|نوع", recent_history))


# def is_room_catalog_followup(message: str, conversation_context: list[dict] | None) -> bool:
#     text = normalize_text(message)
#     asks_for_types = bool(re.search(
#         r"\b(?:what\s+are\s+the\s+)?(?:their|those|these|available)?\s*(?:room\s+)?types\b|"
#         r"\bwhat\s+types\b|\b(?:tell\s+me\s+them|what\s+are\s+they|list\s+them)\b|"
#         r"\b(?:what\s+are\s+the\s+)?room\s+types\b|"
#         r"\u0627\u064a\u0647\s+(?:\u0627\u0646\u0648\u0627\u0639\u0647\u0645|\u0627\u0646\u0648\u0627\u0639\u0647\u0627|\u0627\u0646\u0648\u0627\u0639\s+\u0627\u0644\u063a\u0631\u0641|\u0647\u0645\u0627)|"
#         r"(?:\u0627\u064a\u0647|\u0645\u0627)\s+\u0627\u0646\u0648\u0627\u0639(?:\u0647\u0645|\u0647\u0627)?|\u0623\u0646\u0648\u0627\u0639\u0647\u0645|\u0623\u0646\u0648\u0627\u0639\u0647\u0627|"
#         r"\b(?:their|those|these)\b",
#         text,
#     ))
#     if not asks_for_types:
#         return False
#     history = conversation_context or []
#     return any(
#         item.get("sender_type") == "CUSTOMER"
#         and (is_room_count_request(str(item.get("content", "")))
#              or message_mentions_room_type(str(item.get("content", ""))))
#         for item in history[-8:]
#     )


# def requested_bedroom_count(message: str) -> int | None:
#     """Extract a bedroom count filter; never infer it from a room's name."""
#     text = normalize_text(message)
#     patterns = (
#         (1, r"\b(?:one|1|single)\s+bedrooms?\b|\bbedrooms?\s+(?:one|1)\b|\u063a\u0631\u0641\u0629\s+\u0646\u0648\u0645\s+(?:\u0648\u0627\u062d\u062f\u0629|\u0648\u0627\u062d\u062f|1)|\u063a\u0631\u0641\u0629\s+\u0646\u0648\u0645\u064a\u0629\s+\u0648\u0627\u062d\u062f\u0629"),
#         (2, r"\b(?:two|2|double)\s+bedrooms?\b|\bbedrooms?\s+(?:two|2)\b|\u063a\u0631\u0641\u062a\u064a\s+\u0646\u0648\u0645|\u063a\u0631\u0641\u062a\u0627\u0646\s+\u0646\u0648\u0645|\u063a\u0631\u0641\u062a\u064a\u0646\s+\u0646\u0648\u0645|\u063a\u0631\u0641\u062a\u064a\u0646\s+\u0646\u0648\u0645"),
#         (3, r"\b(?:three|3)\s+bedrooms?\b|\bbedrooms?\s+(?:three|3)\b|\u062b\u0644\u0627\u062b\s+\u063a\u0631\u0641\s+\u0646\u0648\u0645"),
#     )
#     for count, pattern in patterns:
#         if re.search(pattern, text):
#             return count
#     return None


# def is_room_price_rationale_request(message: str) -> bool:
#     text = normalize_text(message)
#     return bool(re.search(
#         r"\b(?:why|more expensive|higher priced?|costlier|costs? more|price difference)\b|"
#         r"\u0644\u064a\u0647|\u0628\u064a\u0647|\u0627\u063a\u0644\u0649|\u0627\u063a\u0644\u064a|\u0627\u0639\u0644\u0649 \u0633\u0639\u0631|\u0641\u0631\u0642 \u0627\u0644\u0633\u0639\u0631"
#     , text))


# def is_room_feature_listing_request(message: str) -> bool:
#     text = normalize_text(message)
#     return bool(re.search(
#         r"\b(?:what\s+are\s+the\s+)?(?:features|amenities)\s+(?:of|in|for)\b|"
#         r"\b(?:what\s+are\s+the\s+)?(?:advantages|benefits)\s+of\s+(?:each\s+)?(?:room\s+)?type\b|"
#         r"\b(?:advantages|benefits|features)\b.*\b(?:each|every|room|type)\b|"
#         r"\bwhat\s+does\s+(?:the\s+)?room\s+(?:include|have)\b|"
#         r"\broom\s+(?:features|amenities)\b|"
#         r"مميزات\s+(?:الغرفة|الغرف|الغرفتين|غرفتين|الاتنين|الاثنين)|مميزات\s+.*(?:غرفة|غرفتين)|"
#         r"ايه\s+.*مميزات\s+(?:الغرفة|الغرف)|"
#         r"مميزات\s+كل\s+غرفة|مميزات\s+كل\s+نوع|مميزات\s+الغرف\s+دي|مميزات\s+كل\s+غرفه|"
#         r"مميزات\s+(?:كل\s+)?نوع|(?:اشرح|ايه|ما)\s+(?:هي\s+)?المميزات(?:\s+بالعربي)?|"
#         r"(?:ممكن\s+)?(?:تشرح|اشرح|اشرحلي|اشرح\s+لي)\s*(?:لي\s*)?(?:هم|لهم|الغرفتين|الاتنين)?\s*(?:بالتفصيل)?\s*(?:المميزات|المميزات\s+بتاعتهم)?|"
#         r"(?:شرح|تفاصيل)\s+(?:مميزات\s+)?(?:الغرفتين|الغرف|الاتنين)|"
#         r"\b(?:explain|describe)\s+(?:the\s+)?(?:features|amenities)\s+(?:of\s+)?(?:both|them)\b|"
#         r"\b(?:explain|describe)\s+(?:both|them)\b|"
#         r"المميزات\s+بالعربي",
#         text,
#     ))


# def is_room_selection_reference(message: str) -> bool:
#     text = normalize_text(message).strip(" ؟?!.,،")
#     return bool(re.search(
#         r"\b(?:both|them|those two|the two|both rooms)\b|"
#         r"الاتنين|الاثنين|الأتنين|كلاهما|كلتاهما|دول|الغرفتين|غرفتين",
#         text,
#     ))


# def is_room_explanation_followup(message: str, booking_context: dict | None) -> bool:
#     room_ids = (booking_context or {}).get("last_room_type_ids") or []
#     topic = str((booking_context or {}).get("current_topic") or "")
#     if len(room_ids) < 2 or topic not in {"room_comparison", "room_features", "room_details"}:
#         return False
#     text = normalize_text(message)
#     return is_room_feature_listing_request(message) or is_room_selection_reference(message) or bool(
#         re.search(r"اشرح|شرح|تفصيل|مميزات|الفرق|الاتنين|الاثنين|كلاهما|\b(?:explain|describe|both|them)\b", text)
#     )


# def is_explicit_room_price_request(message: str) -> bool:
#     text = normalize_text(message)
#     return bool(re.search(
#         r"\b(?:price|prices|rate|rates|cost|costs|how\s+much|what\s+does\s+.*cost)\b|"
#         r"سعر|اسعار|تكلفة|بكام|بكم|كام\s+سعر",
#         text,
#     ))


# def message_mentions_room_type(message: str) -> bool:
#     return bool(re.search(
#         r"\b(?:room|rooms|suite|suites|villa|bungalow|duplex|deluxe|accessible|family|superior|junior)\b|"
#         r"غرف|غرفة|جناح|فيلا|دوبلكس|دبلوكس",
#         normalize_text(message),
#     ))


# def message_mentions_specific_room_name(message: str) -> bool:
#     return bool(re.search(
#         r"\b(?:duplex|deluxe|accessible|family|superior|junior|classic|bungalow|villa|studio|presidential|royal|garden|sea|swim\s*up)\b|\bpremium\s+(?:room|suite|villa)\b|"
#         r"دوبلكس|دبلوكس|ديلوكس|عائلي|حديقة|بحر|فيلا|جناح",
#         normalize_text(message),
#     ))


# def room_name_clarification_reply(language: str) -> str:
#     return (
#         "تقصد أي نوع غرفة تحديدًا؟ اكتب الاسم أو الإطلالة لأعرض سعر الغرفة الصحيحة."
#         if language == "Arabic"
#         else "Which room type do you mean? Please include its name or view so I can retrieve the correct rate."
#     )


# def is_room_confirmation_followup(message: str, conversation_context: list[dict] | None) -> bool:
#     text = normalize_text(message)
#     if text not in {"yes", "yeah", "yep", "sure", "ok", "okay", "اه", "اها", "ايوه", "أيوه", "تمام", "ماشي", "حاضر"}:
#         return False
#     history = conversation_context or []
#     last_assistant_index = next((i for i in range(len(history) - 1, -1, -1)
#                                  if history[i].get("sender_type") == "ASSISTANT"), None)
#     if last_assistant_index is None:
#         return False
#     assistant_text = normalize_text(history[last_assistant_index].get("content", ""))
#     offer = bool(re.search(
#         r"\b(?:would you like|do you want|shall i|if you(?:'d| would) like|i can show|i can list)\b|"
#         r"هل تحب|تحب اعرض|اقدر اعرض|استطيع ان اعرض|لو تحب|هل ترغب",
#         assistant_text,
#     ))
#     previous_room_request = any(
#         item.get("sender_type") == "CUSTOMER"
#         and (match_aliases(item.get("content", ""), DUPLEX_ALIASES).status != "none"
#              or re.search(r"\b(?:room|rooms|suite|villa)\b|غرف|غرفة|جناح", normalize_text(item.get("content", ""))))
#         for item in history[:last_assistant_index]
#     )
#     return offer and previous_room_request


# # =========================================================
# # 4. Text normalization
# # =========================================================

# def normalize_text(value: str) -> str:
#     # Keep the original message untouched for display; normalize only the
#     # ephemeral search copy. Ta marbuta (ة) remains distinct from ه.
#     return normalize_search_text(value)






# MEAL_PLAN_CODES = {
#     "room_only": "ROOM_ONLY",
#     "breakfast": "BREAKFAST",
#     "half_board": "HALF_BOARD",
#     "full_board": "FULL_BOARD",
#     "all_inclusive": "ALL_INCLUSIVE",
# }


# def resolve_requested_meal_plan(message: str) -> MatchDecision:
#     matches = []
#     clarifications = []
#     for concept, aliases in HOSPITALITY_ALIASES.items():
#         if concept not in MEAL_PLAN_CODES:
#             continue
#         decision = match_aliases(message, aliases)
#         if decision.status == "matched":
#             matches.append(MEAL_PLAN_CODES[concept])
#         elif decision.status == "clarify":
#             clarifications.append(MEAL_PLAN_CODES[concept])
#     matches = list(dict.fromkeys(matches))
#     if len(matches) == 1:
#         return MatchDecision("matched", matches[0], 0.99, "alias")
#     if len(matches) > 1:
#         return MatchDecision("clarify", None, 0.8, "ambiguous", tuple(matches))
#     if len(clarifications) == 1:
#         return MatchDecision("clarify", clarifications[0], 0.8, "fuzzy", tuple(clarifications))
#     if len(clarifications) > 1:
#         return MatchDecision("clarify", None, 0.76, "ambiguous", tuple(clarifications))
#     return MatchDecision("none")


# def generate_meal_information_reply(db: Session, hotel, language: str) -> str:
#     plans = db.scalars(select(RatePlan).join(RoomType, RoomType.id == RatePlan.room_type_id).where(
#         RoomType.property_id == hotel.id, RoomType.is_active.is_(True), RatePlan.is_active.is_(True)
#     ).order_by(RatePlan.meal_plan)).all()
#     unique = {}
#     for plan in plans:
#         unique.setdefault(plan.meal_plan, plan)
#     labels = {
#         "ROOM_ONLY": "بدون وجبات", "BREAKFAST": "إفطار", "HALF_BOARD": "إفطار وعشاء",
#         "FULL_BOARD": "إفطار وغداء وعشاء", "ALL_INCLUSIVE": "إقامة شاملة",
#     }
#     if language == "Arabic":
#         if not unique:
#             return "لا توجد خطط وجبات مسجلة لهذا الفندق حاليًا."
#         result = ["خطط الوجبات المسجلة:"]
#         result.extend(f"• {labels.get(code, code)}" for code in unique)
#         sample_items = next((
#             str(value).removeprefix("Sample foods: ")
#             for plan in unique.values()
#             for value in (plan.included_services or [])
#             if str(value).startswith("Sample foods:")
#         ), None)
#         if sample_items:
#             result.append("أمثلة استرشادية من البيانات: " + sample_items)
#         result.append("خطط البيانات التجريبية استرشادية؛ الأصناف الفعلية وأي طلبات غذائية خاصة يلزم تأكيدها مع الفندق.")
#         return "\n".join(result)
#     labels_en = {"ROOM_ONLY": "Room only", "BREAKFAST": "Breakfast", "HALF_BOARD": "Breakfast and dinner", "FULL_BOARD": "Breakfast, lunch, and dinner", "ALL_INCLUSIVE": "All inclusive"}
#     samples = next((str(value).removeprefix("Sample foods: ") for plan in unique.values()
#                     for value in (plan.included_services or []) if str(value).startswith("Sample foods:")), None)
#     sample_line = f"\nIndicative food examples: {samples}." if samples else ""
#     return "Meal plans currently listed (indicative sample data):\n" + "\n".join(f"• {labels_en.get(code, code)}" for code in unique) + sample_line + "\nActual dishes and dietary requests should be confirmed with the hotel."


# def get_meal_plan_facts(db: Session, hotel) -> list[dict[str, Any]]:
#     plans = db.scalars(select(RatePlan).join(RoomType, RoomType.id == RatePlan.room_type_id).where(
#         RoomType.property_id == hotel.id, RoomType.is_active.is_(True), RatePlan.is_active.is_(True)
#     ).order_by(RatePlan.meal_plan, RatePlan.name)).all()
#     seen = set()
#     facts = []
#     for plan in plans:
#         key = plan.meal_plan
#         if key in seen:
#             continue
#         seen.add(key)
#         facts.append({
#             "meal_plan": plan.meal_plan,
#             "name": plan.name,
#             "description": plan.description,
#             "included_services": plan.included_services or [],
#             "data_status": plan.data_status,
#         })
#     return facts


# def get_hotel_display_name(
#     hotel,
#     language: str,
# ) -> str:

#     if language != "Arabic":
#         return hotel.name

#     normalized_name = normalize_text(hotel.name)

#     return HOTEL_DISPLAY_NAMES_AR.get(
#         normalized_name,
#         hotel.name,
#     )


# def get_city_display_name(
#     city_name: str | None,
#     language: str,
# ) -> str:

#     if not city_name:

#         return (
#             "مدينة غير محددة"
#             if language == "Arabic"
#             else "City not specified"
#         )

#     if language != "Arabic":
#         return city_name

#     return CITY_DISPLAY_NAMES_AR.get(
#         normalize_text(city_name),
#         city_name,
#     )


# def get_city_aliases(city_name: str) -> list[str]:

#     normalized_city = normalize_text(city_name)

#     aliases = [city_name]

#     for canonical_city, city_aliases in CITY_ALIASES.items():

#         if normalized_city == normalize_text(canonical_city):

#             aliases.extend(city_aliases)

#             break

#     return [
#         normalize_text(item)
#         for item in aliases
#         if item
#     ]


# def _city_alias_mentioned(message: str, alias: str) -> bool:
#     """Match a city alias as a token, allowing Arabic conjunction waw (وشرم)."""
#     if not alias:
#         return False
#     return bool(re.search(
#         rf"(?<![\w])(?:و)?{re.escape(alias)}(?![\w])",
#         message,
#         flags=re.IGNORECASE,
#     ))


# def find_city_in_message(db: Session, message: str):
#     from app.database.models import City
#     normalized_message = normalize_text(message)
#     message_words = f" {normalized_message} "
#     cities = db.query(City).order_by(City.name).all()
#     # prefer more specific city matches first (New Alamein before Alamein)
#     cities = sorted(cities, key=lambda c: len(normalize_text(c.name_en or c.name or "")), reverse=True)
#     for city in cities:
#         names = [getattr(city, "name", None), getattr(city, "name_en", None)]
#         aliases = set()
#         for name in names:
#             if not name:
#                 continue
#             aliases.add(normalize_text(name))
#             for alias in get_city_aliases(name):
#                 aliases.add(normalize_text(alias))
#         aliases.discard("")
#         city_en = normalize_text(getattr(city, "name_en", "") or "")
#         if city_en == "alamein" and (" new alamein " in message_words or " العلمين الجديدة " in message_words or " العلمين الجديده " in message_words):
#             continue
#         if any(_city_alias_mentioned(normalized_message, alias) for alias in aliases):
#             return city
#     decision = rank_entities(
#         message,
#         [
#             (
#                 str(city.id),
#                 [
#                     city.name,
#                     city.name_en,
#                     *get_city_aliases(city.name_en),
#                     *CITY_ALIASES.get(normalize_text(city.name_en), []),
#                 ],
#             )
#             for city in cities
#         ],
#     )
#     if decision.status == "matched" and decision.candidate:
#         return next((city for city in cities if str(city.id) == decision.candidate), None)
#     return None


# def hotel_city_is_mentioned(
#     hotel,
#     normalized_message: str,
# ) -> bool:

#     if not hotel.city:
#         return False

#     city_names = {
#         getattr(hotel.city, "name", None),
#         getattr(hotel.city, "name_en", None),
#     }
#     aliases = {
#         alias
#         for city_name in city_names
#         if city_name
#         for alias in get_city_aliases(city_name)
#         if alias
#     }
#     # A specific New Alamein mention must not match Alamein by substring.
#     city_name_en = normalize_text(getattr(hotel.city, "name_en", ""))
#     message_words = f" {normalized_message} "
#     if city_name_en == "alamein" and (
#         " new alamein " in message_words
#         or " العلمين الجديدة " in message_words
#         or " العلمين الجديده " in message_words
#     ):
#         return False

#     if any(_city_alias_mentioned(normalized_message, alias) for alias in aliases):
#         return True
#     decision = rank_entities(
#         normalized_message,
#         [(normalize_text(getattr(hotel.city, "name_en", "") or hotel.city.name), aliases)],
#     )
#     return decision.status == "matched"


# # =========================================================
# # 5. Guard replies
# # =========================================================

# def generate_guard_reply(
#     intent: str,
#     language: str,
# ) -> str:

#     if language == "Arabic":

#         if intent == "UNCLEAR_INTENT":

#             return (
#                 "ممكن توضح لي استفسارك بشكل أكبر؟ "
#                 "أقدر أساعدك في معلومات فنادق ريكسوس والغرف والأسعار "
#                 "والتوافر والمرافق والخدمات والسياسات."
#             )

#         return (
#             "أقدر أساعدك في الاستفسارات المتعلقة بالفنادق "
#             "والغرف والأسعار والتوافر والمرافق والخدمات والسياسات. "
#             "لكن لا أستطيع تنفيذ طلبات خارج نطاق خدمات الفنادق."
#         )

#     if intent == "UNCLEAR_INTENT":

#         return (
#             "Could you clarify your question? "
#             "I can help with Rixos hotel information, rooms, prices, "
#             "availability, facilities, and hotel policies."
#         )

#     return (
#         "I can help with hotel-related questions about hotel "
#         "information, rooms, prices, availability, facilities, "
#         "and policies. I cannot handle requests outside the "
#         "hotel service scope."
#     )


# # =========================================================
# # 6. Conversation management
# # =========================================================

# def get_or_create_conversation(
#     db: Session,
#     conversation_id: str | None,
# ):

#     if conversation_id:

#         conversation = get_active_conversation(
#             db=db,
#             conversation_id=conversation_id,
#         )

#         if conversation is not None:
#             return conversation

#         # Never silently move a caller onto a fresh conversation: doing so
#         # makes a stale or mistyped identifier look like lost chat context.
#         raise ValueError("Conversation not found or no longer active.")

#     return create_conversation(db=db)


# def get_previous_conversation_context(
#     db: Session,
#     conversation_id: int,
#     current_message_id: int,
# ) -> list[dict]:

#     messages = get_conversation_messages(
#         db=db,
#         conversation_id=conversation_id,
#     )

#     context = []

#     for item in messages:

#         if item.id == current_message_id:
#             continue

#         context.append({
#             "sender_type": item.sender_type,
#             "content": item.content,
#         })

#     # Preserve enough turns for follow-ups in long concierge conversations.
#     return context[-30:]


# def format_conversation_context(
#     conversation_context: list[dict] | None,
# ) -> str:

#     if not conversation_context:
#         return ""

#     lines = []

#     for item in conversation_context:

#         sender = item.get(
#             "sender_type",
#             "UNKNOWN",
#         )

#         content = item.get(
#             "content",
#             "",
#         )

#         if sender == "CUSTOMER":
#             role = "Customer"

#         elif sender == "ASSISTANT":
#             role = "Assistant"

#         else:
#             role = sender

#         lines.append(
#             f"{role}: {content}"
#         )

#     return "\n".join(lines)


# # =========================================================
# # 7. LLM grounded response generation
# # =========================================================

# async def generate_grounded_customer_reply(
#     *,
#     customer_message: str,
#     language: str,
#     conversation_context: list[dict] | None = None,
#     booking_context: dict | None = None,
#     hotel: Any = None,
#     room_results: list | None = None,
#     hotel_facilities: list | None = None,
#     additional_data: dict | None = None,
# ) -> str:

#     context = build_customer_response_context(
#         customer_message=customer_message,
#         conversation_history=conversation_context,
#         booking_context=booking_context,
#         hotel=hotel,
#         room_results=room_results,
#         hotel_facilities=hotel_facilities,
#         additional_data=additional_data,
#     )

#     return await generate_customer_response(
#         customer_message=customer_message,
#         context=context,
#         language=language,
#     )


# async def try_generate_grounded_reply(
#     *,
#     fallback_reply: str,
#     customer_message: str,
#     language: str,
#     conversation_context: list[dict] | None = None,
#     booking_context: dict | None = None,
#     hotel: Any = None,
#     room_results: list | None = None,
#     hotel_facilities: list | None = None,
#     additional_data: dict | None = None,
# ) -> str:

#     try:
#         response_context = build_customer_response_context(
#             customer_message=customer_message,
#             conversation_history=conversation_context,
#             booking_context=booking_context,
#             hotel=hotel,
#             room_results=room_results,
#             hotel_facilities=hotel_facilities,
#             additional_data=additional_data,
#         )
#         import json
#         sample_data_present = bool(json.loads(response_context).get("sample_data_present"))
#     except Exception:
#         sample_data_present = False

#     if sample_data_present:
#         sample_qualification = (
#             "هذه التفاصيل استرشادية ويجب تأكيدها مع الفندق."
#             if language == "Arabic"
#             else "These indicative details should be confirmed with the hotel."
#         )
#         fallback_reply = f"{fallback_reply.strip()}\n\n{sample_qualification}"

#     try:

#         reply = await generate_grounded_customer_reply(
#             customer_message=customer_message,
#             language=language,
#             conversation_context=conversation_context,
#             booking_context=booking_context,
#             hotel=hotel,
#             room_results=room_results,
#             hotel_facilities=hotel_facilities,
#             additional_data=additional_data,
#         )

#         if not reply or not reply.strip():
#             raise ValueError("The language model returned an empty response.")

#         return reply.strip()

#     except GroundedResponseValidationError as error:

#         logger.warning("llm_customer_response_rejected reason=%s", error)
#         logger.warning("llm_customer_response_fallback reason=validation_rejected")

#         if language == "Arabic":
#             notice = "تعذّر اعتماد صياغة الرد الذكي لأنها لم تجتز التحقق من المعلومات. هذه هي المعلومات المؤكدة من قاعدة بيانات الفندق:"
#         else:
#             notice = "The AI-generated reply did not pass factual validation. Here is the verified information available from the hotel database:"

#         return fallback_reply.strip()

#     except Exception:

#         logger.exception(
#             "Grounded LLM response generation failed. "
#             "Returning an explicit degraded-mode response."
#         )
#         logger.warning("llm_customer_response_fallback reason=generation_failed")

#         if language == "Arabic":
#             notice = "خدمة صياغة الردود الذكية غير متاحة مؤقتًا. هذه هي المعلومات المؤكدة المتاحة من قاعدة بيانات الفندق:"
#         else:
#             notice = "My conversational response service is temporarily unavailable. Here is the verified information available from the hotel database:"
#         return fallback_reply.strip()


# # =========================================================
# # 8. Hotel retrieval
# # =========================================================

# def find_hotel_in_message(
#     db: Session,
#     message: str,
# ):

#     normalized_message = normalize_text(message)

#     hotels = get_all_hotels(db=db)

#     exact_matches = []

#     for hotel in hotels:

#         normalized_name = normalize_text(hotel.name)

#         if (
#             normalized_name
#             and f" {normalized_name} " in f" {normalized_message} "
#         ):

#             exact_matches.append((len(normalized_name), hotel))

#     if exact_matches:
#         # Property names can contain another property's name, e.g. "Club
#         # Privé by Rixos Sharm El Sheikh" contains "Rixos Sharm El Sheikh".
#         # Prefer the most specific full name and reject only an equal-length
#         # collision, instead of losing the explicit property selection.
#         longest = max(length for length, _hotel in exact_matches)
#         best = {hotel.id: hotel for length, hotel in exact_matches if length == longest}
#         return next(iter(best.values())) if len(best) == 1 else None

#     alias_matches = []

#     for hotel in hotels:

#         aliases = HOTEL_NAME_ALIASES.get(
#             normalize_text(hotel.name),
#             [],
#         )

#         if any(
#             normalize_text(alias)
#             and f" {normalize_text(alias)} " in f" {normalized_message} "
#             for alias in aliases
#         ):

#             alias_matches.append(hotel)

#     unique_alias_matches = {
#         hotel.id: hotel
#         for hotel in alias_matches
#     }

#     if len(unique_alias_matches) == 1:
#         return next(iter(unique_alias_matches.values()))

#     if len(unique_alias_matches) > 1:
#         return None

#     # Last resort: spelling-tolerant matching against canonical names and
#     # explicit bilingual aliases. A medium-confidence result is never used to
#     # pick a hotel silently.
#     decision = rank_entities(
#         message,
#         [
#             (
#                 str(hotel.id),
#                 [
#                     hotel.name,
#                     *HOTEL_NAME_ALIASES.get(normalize_text(hotel.name), []),
#                     HOTEL_DISPLAY_NAMES_AR.get(normalize_text(hotel.name), ""),
#                 ],
#             )
#             for hotel in hotels
#         ],
#     )
#     if decision.status == "matched" and decision.candidate:
#         return next((hotel for hotel in hotels if str(hotel.id) == decision.candidate), None)

#     brand_name = find_brand_in_message(
#         db=db,
#         message=message,
#     )

#     if brand_name:

#         brand_matches = get_hotels_for_brand(
#             db=db,
#             brand_name=brand_name,
#         )

#         city_matches = [
#             hotel
#             for hotel in brand_matches
#             if hotel_city_is_mentioned(
#                 hotel,
#                 normalized_message,
#             )
#         ]

#         if len(city_matches) == 1:
#             return city_matches[0]

#     return None


# def get_hotel_match_clarification(db: Session, message: str) -> list:
#     """Return candidate properties when fuzzy spelling is not decisive."""
#     hotels = get_all_hotels(db=db)
#     decision = rank_entities(
#         message,
#         [
#             (
#                 str(hotel.id),
#                 [
#                     hotel.name,
#                     *HOTEL_NAME_ALIASES.get(normalize_text(hotel.name), []),
#                     HOTEL_DISPLAY_NAMES_AR.get(normalize_text(hotel.name), ""),
#                 ],
#             )
#             for hotel in hotels
#         ],
#     )
#     if decision.status != "clarify":
#         return []
#     ids = set(decision.alternatives or ((decision.candidate,) if decision.candidate else ()))
#     return [hotel for hotel in hotels if str(hotel.id) in ids]


# def find_hotel_in_conversation(
#     db: Session,
#     conversation_id: int,
# ):

#     messages = get_conversation_messages(
#         db=db,
#         conversation_id=conversation_id,
#     )

#     for item in reversed(messages):

#         if item.sender_type != "CUSTOMER":
#             continue

#         hotel = find_hotel_in_message(
#             db=db,
#             message=item.content,
#         )

#         if hotel is not None:
#             return hotel

#     return None


# # =========================================================
# # 9. Brand detection and branch selection
# # =========================================================

# def find_brand_in_message(
#     db: Session,
#     message: str,
# ):

#     normalized_message = normalize_text(message)

#     hotels = get_all_hotels(db=db)

#     brands = {}

#     for hotel in hotels:

#         if hotel.brand:

#             normalized_brand = normalize_text(
#                 hotel.brand.name
#             )

#             if normalized_brand:

#                 brands[normalized_brand] = hotel.brand.name

#     for normalized_brand, original_brand in brands.items():

#         if normalized_brand in normalized_message:
#             return original_brand

#     if "ريكسوس" in normalized_message:
#         return "Rixos"

#     if "rixos" in normalized_message:
#         return "Rixos"

#     return None


# def find_brand_in_conversation(
#     db: Session,
#     conversation_id: int,
# ):

#     messages = get_conversation_messages(
#         db=db,
#         conversation_id=conversation_id,
#     )

#     for item in reversed(messages):

#         if item.sender_type != "CUSTOMER":
#             continue

#         brand_name = find_brand_in_message(
#             db=db,
#             message=item.content,
#         )

#         if brand_name:
#             return brand_name

#     return None


# def get_hotels_for_brand(
#     db: Session,
#     brand_name: str,
# ):

#     hotels = get_all_hotels(db=db)

#     normalized_brand = normalize_text(brand_name)

#     return [
#         hotel
#         for hotel in hotels
#         if (
#             hotel.brand
#             and normalize_text(hotel.brand.name) == normalized_brand
#         )
#     ]


# def get_brand_hotels_in_message_city(
#     db: Session,
#     brand_name: str,
#     message: str,
# ):

#     normalized_message = normalize_text(message)

#     return [
#         hotel
#         for hotel in get_hotels_for_brand(
#             db=db,
#             brand_name=brand_name,
#         )
#         if hotel_city_is_mentioned(
#             hotel,
#             normalized_message,
#         )
#     ]


# def serialize_branch_list(
#     hotels: list,
# ) -> list[dict]:

#     return [
#         {
#             "name": hotel.name,
#             "brand": hotel.brand.name if hotel.brand else None,
#             "city": hotel.city.name if hotel.city else None,
#             "address": hotel.address,
#         }
#         for hotel in hotels
#     ]


# def generate_branch_choices_reply(
#     hotels: list,
#     language: str,
#     city_name: str | None = None,
# ) -> str:

#     if language == "Arabic":

#         heading = (
#             f"لقيت أكتر من فرع في "
#             f"{get_city_display_name(city_name, language)}:"
#             if city_name
#             else "لقيت أكتر من فرع مطابق لطلبك:"
#         )

#         lines = [
#             heading,
#             "",
#         ]

#         for index, hotel in enumerate(
#             hotels,
#             start=1,
#         ):
#             city = hotel.city.name if hotel.city else None
#             branch_name = get_hotel_display_name(hotel, language)
#             if city:
#                 branch_name = f"{branch_name} - {get_city_display_name(city, language)}"
#             lines.append(
#                 f"{index}. {branch_name}"
#             )

#         lines.extend([
#             "",
#             "تقصد أنهي فرع؟",
#         ])

#         return "\n".join(lines)

#     heading = (
#         f"I found more than one branch in {city_name}:"
#         if city_name
#         else "I found more than one matching branch:"
#     )

#     lines = [
#         heading,
#         "",
#     ]

#     for index, hotel in enumerate(
#         hotels,
#         start=1,
#     ):

#         city = (
#             hotel.city.name
#             if hotel.city
#             else "City not specified"
#         )

#         lines.append(
#             f"{index}. {hotel.name} - {city}"
#         )

#     lines.extend([
#         "",
#         "Which branch do you mean?",
#     ])

#     return "\n".join(lines)


# async def generate_brand_hotels_reply(
#     db: Session,
#     brand_name: str,
#     language: str,
#     message: str,
#     conversation_context: list[dict] | None = None,
# ) -> str:

#     hotels = get_hotels_for_brand(
#         db=db,
#         brand_name=brand_name,
#     )

#     if not hotels:

#         return (
#             f"مش لاقي فروع مسجلة لعلامة {brand_name} حاليًا."
#             if language == "Arabic"
#             else f"No registered branches were found for {brand_name}."
#         )

#     fallback = generate_branch_choices_reply(
#         hotels,
#         language,
#     )
#     if any(normalize_text(getattr(hotel, "data_status", "")) == "sample" for hotel in hotels):
#         qualification = (
#             "\n\nأسماء الفروع مسجلة في النظام، لكن بعض بياناتها استرشادية ويجب تأكيد التفاصيل مع الفندق."
#             if language == "Arabic"
#             else "\n\nBranch names are listed in the system; some details are indicative and should be confirmed with the hotel."
#         )
#         return fallback + qualification
#     return fallback


# # =========================================================
# # 10. Hotel selection replies
# # =========================================================

# def generate_missing_hotel_reply(
#     language: str,
# ) -> str:

#     if language == "Arabic":

#         return (
#             "تقصد أنهي فندق من فنادق ريكسوس؟ "
#             "لو تقصد الفرع اللي كنا بنتكلم عنه، وضّح لي المدينة."
#         )

#     return (
#         "Which Rixos hotel do you mean? "
#         "If you mean the branch discussed earlier, please specify the city."
#     )


# def generate_unidentified_other_hotel_reply(
#     language: str,
# ) -> str:

#     if language == "Arabic":

#         return (
#             "أكيد. تقصد أنهي فندق تاني؟ "
#             "اكتب اسمه أو المدينة."
#         )

#     return (
#         "Which other hotel do you mean? "
#         "Please provide its name or city."
#     )



# async def generate_hotel_list_reply(
#     db: Session,
#     language: str,
#     message: str,
#     conversation_context: list[dict] | None = None,
#     brand_filter: str | None = None,
# ) -> str:
#     requested_city = find_city_in_message(db=db, message=message)
#     if requested_city:
#         hotels = get_hotels_by_city(db=db, city_id=requested_city.id)
#     else:
#         hotels = get_all_hotels(db=db)

#     if brand_filter:
#         normalized_brand = normalize_text(brand_filter)
#         hotels = [hotel for hotel in hotels if getattr(hotel, "brand", None)
#                   and normalize_text(hotel.brand.name) == normalized_brand]
#     elif re.search(r"rixos|ريكسوس|ركسوس", normalize_text(message)):
#         # Unit-level records may omit the joined brand relation; preserve those
#         # supplied rows rather than dropping them without evidence.
#         if all(hasattr(hotel, "brand") for hotel in hotels):
#             hotels = [hotel for hotel in hotels if hotel.brand and any(
#                 token in normalize_text(hotel.brand.name) for token in ("rixos", "ريكسوس", "ركسوس")
#             )]

#     if is_hotel_count_request(message):
#         scope = get_city_display_name(requested_city.name, language) if requested_city else ("مصر" if language == "Arabic" else "Egypt")
#         count = len({hotel.id for hotel in hotels})
#         if language == "Arabic":
#             return f"المسجل حاليًا في قاعدة البيانات: {count} فندقًا/فرعًا في {scope}. هذه بيانات استرشادية وليست تأكيدًا رسميًا."
#         return f"There are {count} hotel/branch records listed for {scope}. This is indicative database data, not official confirmation."

#     if not hotels:
#         return (
#             "قائمة فنادق ريكسوس غير متاحة حاليًا."
#             if language == "Arabic"
#             else "The Rixos hotel list is not currently available."
#         )

#     # This is a data-list request: render exactly the active PostgreSQL rows.
#     # Sending the list through an LLM risks omission or invented properties.
#     fallback_lines = [
#         "الفنادق المسجلة حاليًا:" if language == "Arabic" else "Rixos hotels currently listed:"
#     ]
#     if any(str(getattr(hotel, "data_status", "")).upper() == "SAMPLE" for hotel in hotels):
#         fallback_lines.append(
#             "هذه قائمة استرشادية من البيانات الحالية وليست تأكيدًا رسميًا لأسماء الفروع."
#             if language == "Arabic"
#             else "This is an indicative list from current records, not official confirmation of the branches."
#         )
#     for hotel in hotels:
#         city = None
#         if hotel.city:
#             city = hotel.city.name if language == "Arabic" else (hotel.city.name_en or hotel.city.name)
#         displayed_name = get_hotel_display_name(hotel, language)
#         if displayed_name != hotel.name:
#             displayed_name = f"{displayed_name} ({hotel.name})"
#         fallback_lines.append(f"- {displayed_name}" + (f" — {city}" if city else ""))
#     return "\n".join(fallback_lines)


# # =========================================================
# # 11. Facility matching
# # =========================================================

# def resolve_requested_facility(message: str) -> MatchDecision:
#     normalized_message = normalize_text(message)
#     matches = []
#     for facility_name, keywords in FACILITY_KEYWORDS.items():
#         for keyword in keywords:
#             normalized_keyword = normalize_text(keyword)
#             if f" {normalized_keyword} " in f" {normalized_message} ":
#                 matches.append((len(normalized_keyword), facility_name))
#     if matches:
#         matches.sort(reverse=True)
#         return MatchDecision("matched", matches[0][1], 0.99, "phrase")
#     return rank_entities(
#         message,
#         [(name, keywords) for name, keywords in FACILITY_KEYWORDS.items()],
#     )


# def find_requested_facility(message: str):
#     decision = resolve_requested_facility(message)
#     return decision.candidate if decision.status == "matched" else None


# def get_facility_code(
#     facility: dict,
# ) -> str:

#     return normalize_text(
#         facility.get("code", "")
#     ).replace(
#         " ",
#         "_",
#     )


# def get_facility_arabic_name(
#     facility: dict,
#     requested_facility: str | None = None,
# ) -> str:

#     code = get_facility_code(facility).upper()

#     if code in FACILITY_NAMES_AR:
#         return FACILITY_NAMES_AR[code]

#     if requested_facility:

#         return FACILITY_NAMES_BY_KEY.get(
#             requested_facility,
#             requested_facility,
#         )

#     normalized_name = normalize_text(
#         facility.get("name", "")
#     )

#     for facility_key, arabic_name in FACILITY_NAMES_BY_KEY.items():

#         if normalized_name == normalize_text(facility_key):
#             return arabic_name

#     return "مرفق الفندق"


# # =========================================================
# # 12. Facility replies
# # =========================================================

# async def generate_facility_reply(
#     db: Session,
#     message: str,
#     language: str,
#     hotel_name: str,
#     display_hotel_name: str | None = None,
#     conversation_context: list[dict] | None = None,
# ) -> str:

#     display_name = display_hotel_name or hotel_name

#     result = get_hotel_facilities_by_name(
#         db=db,
#         hotel_name=hotel_name,
#     )

#     if result is None:

#         return (
#             "لم أتمكن من العثور على بيانات الفندق المطلوبة."
#             if language == "Arabic"
#             else "I could not find the requested hotel's information."
#         )

#     facilities = result["facilities"]

#     requested_facility_decision = resolve_requested_facility(message)
#     if requested_facility_decision.status == "clarify":
#         alternatives = requested_facility_decision.alternatives or (
#             (requested_facility_decision.candidate,)
#             if requested_facility_decision.candidate else ()
#         )
#         option_names = [
#             FACILITY_NAMES_BY_KEY.get(item, item)
#             if language == "Arabic" else item
#             for item in alternatives
#         ]
#         choices = " أو ".join(option_names) if language == "Arabic" else " or ".join(option_names)
#         if language == "Arabic":
#             return f"هل تقصد {choices}؟ لم أتمكن من مطابقة الكلمة بثقة كافية."
#         return f"Did you mean {choices}? I could not match that spelling with enough confidence."
#     requested_facility = requested_facility_decision.candidate if requested_facility_decision.status == "matched" else None

#     if requested_facility:

#         expected_code = normalize_text(
#             requested_facility.replace(" ", "_")
#         )

#         matching_facilities = [
#             facility
#             for facility in facilities
#             if get_facility_code(facility) == expected_code
#         ]

#         if not matching_facilities:

#             fallback = (
#                 f"لا تتوفر لدي معلومات مؤكدة عن "
#                 f"{FACILITY_NAMES_BY_KEY.get(requested_facility, requested_facility)} "
#                 f"في {display_name}."
#                 if language == "Arabic"
#                 else f"I do not have confirmed information about "
#                 f"{requested_facility} at {hotel_name}."
#             )

#             return await try_generate_grounded_reply(
#                 fallback_reply=fallback,
#                 customer_message=message,
#                 language=language,
#                 conversation_context=conversation_context,
#                 additional_data={
#                     "requested_facility": requested_facility,
#                     "facility_information_found": False,
#                 },
#                 hotel_facilities=facilities,
#             )

#     if language == "Arabic":

#         fallback_lines = [
#             f"المرافق المسجلة في {display_name}:"
#         ]

#         for facility in facilities:

#             name = get_facility_arabic_name(facility)

#             status = (
#                 "متاح"
#                 if facility["is_available"]
#                 else "غير متاح"
#             )

#             fallback_lines.append(
#                 f"- {name}: {status}"
#             )

#     else:

#         fallback_lines = [
#             f"Recorded facilities at {hotel_name}:"
#         ]

#         for facility in facilities:

#             status = (
#                 "Available"
#                 if facility["is_available"]
#                 else "Not available"
#             )

#             fallback_lines.append(
#                 f"- {facility['name']}: {status}"
#             )

#     fallback = "\n".join(fallback_lines)

#     return await try_generate_grounded_reply(
#         fallback_reply=fallback,
#         customer_message=message,
#         language=language,
#         conversation_context=conversation_context,
#         hotel_facilities=facilities,
#         additional_data={
#             "requested_facility": requested_facility,
#             "facility_information_found": True,
#         },
#     )


# # =========================================================
# # 13. Hotel information replies
# # =========================================================

# async def generate_hotel_information_reply(
#     db: Session,
#     message: str,
#     language: str,
#     intent: str,
#     hotel,
#     conversation_context: list[dict] | None = None,
# ) -> str:

#     hotel_info = get_hotel_information(
#         db=db,
#         hotel_id=hotel.id,
#     )

#     if hotel_info is None:

#         return (
#             "لم أتمكن من العثور على بيانات الفندق."
#             if language == "Arabic"
#             else "I could not find the hotel's information."
#         )

#     # These normalized records are supplied as structured facts, not copied
#     # into code or used as answers without the grounded response validator.
#     hotel_content = {
#         "hotel_policies": get_hotel_policies(db, hotel.id),
#         "restaurants": get_hotel_restaurants(db, hotel.id),
#         "faqs": search_hotel_faqs(
#             db,
#             hotel.id,
#             "ar" if language == "Arabic" else "en",
#             limit=20,
#         ),
#     }
#     restaurant_match = rank_entities(
#         message,
#         [
#             (restaurant["name"], [restaurant["name"]])
#             for restaurant in hotel_content["restaurants"]
#         ],
#     )
#     if restaurant_match.status == "clarify":
#         candidates = restaurant_match.alternatives or (
#             (restaurant_match.candidate,) if restaurant_match.candidate else ()
#         )
#         if language == "Arabic":
#             return "هل تقصد مطعم " + " أم ".join(candidates) + "؟"
#         return "Which restaurant did you mean: " + " or ".join(candidates) + "?"
#     if restaurant_match.status == "matched" and restaurant_match.candidate:
#         hotel_content["matched_restaurant_record"] = next(
#             (row for row in hotel_content["restaurants"] if row["name"] == restaurant_match.candidate),
#             None,
#         )

#     if intent == "HOTEL_TRANSPORTATION_INQUIRY":

#         fallback = (
#             "لا تتوفر لدي حاليًا بيانات مؤكدة عن المواصلات أو خدمات الانتقال الخاصة بالفندق."
#             if language == "Arabic"
#             else "I do not currently have confirmed information about the hotel's transportation or transfer services."
#         )

#         additional_data = {
#             "requested_information": "transportation",
#             "verified_transportation_data_available": False,
#             **hotel_content,
#         }

#     elif intent == "HOTEL_POLICY_INQUIRY":

#         fallback = (
#             "لا تتوفر لدي سياسة موثقة ومحددة للإجابة عن هذا الاستفسار حاليًا. "
#             "ممكن تحدد هل تقصد تسجيل الوصول أو المغادرة أو الأطفال أو الإلغاء؟"
#             if language == "Arabic"
#             else "I do not currently have verified policy information for this question. "
#             "Do you mean check-in, check-out, children, or cancellation?"
#         )

#         additional_data = {
#             "requested_information": "hotel_policy",
#             "verified_policy_data_available": bool(hotel_content["hotel_policies"]),
#             **hotel_content,
#         }

#     elif intent in {
#         "HOTEL_REVIEW_INQUIRY",
#         "HOTEL_SERVICE_INQUIRY",
#         "OTHER_HOTEL_INQUIRY",
#     }:

#         fallback = (
#             "لا تتوفر لدي معلومات موثقة كافية للإجابة عن هذا الاستفسار حاليًا."
#             if language == "Arabic"
#             else "I do not currently have enough verified information to answer this question."
#         )

#         additional_data = {
#             "requested_information": intent,
#             "verified_information_available": False,
#             **hotel_content,
#         }

#     else:
#         labels = (
#             [("العلامة التجارية", "brand"), ("المدينة", "city"), ("العنوان", "address"),
#              ("الهاتف", "phone"), ("البريد الإلكتروني", "email")]
#             if language == "Arabic" else
#             [("Brand", "brand"), ("City", "city"), ("Address", "address"),
#              ("Phone", "phone"), ("Email", "email")]
#         )
#         name = hotel_info.get("name") or getattr(hotel, "name", "")
#         lines = [f"{name}"]
#         lines.extend(f"{label}: {hotel_info[field]}" for label, field in labels if hotel_info.get(field))
#         fallback = "\n".join(lines)

#         additional_data = {
#             "requested_information": intent,
#             **hotel_content,
#         }

#         if intent == "HOTEL_LOCATION_INQUIRY":

#             additional_data["google_maps_url"] = hotel_info.get(
#                 "google_maps_url"
#             )

#         if intent == "HOTEL_CONTACT_INQUIRY":

#             additional_data["phone"] = hotel_info.get("phone")

#             additional_data["email"] = hotel_info.get("email")

#     return await try_generate_grounded_reply(
#         fallback_reply=fallback,
#         customer_message=message,
#         language=language,
#         conversation_context=conversation_context,
#         hotel=hotel_info,
#         additional_data=additional_data,
#     )


# # =========================================================
# # 14. Room replies
# # =========================================================

# def build_room_information_results(
#     hotel,
#     rooms: list,
# ) -> list[dict]:

#     results = []

#     for room in rooms:

#         features = []

#         for link in getattr(room, "feature_links", []) or []:

#             # A relationship row alone is not evidence that the feature is
#             # currently offered. Keep the same active/available semantics as
#             # room search and the database-backed feature query.
#             if (
#                 link.is_available
#                 and link.feature
#                 and link.feature.is_active
#             ):
#                 features.append(link.feature)

#         room_hotel = hotel or room.property
#         results.append({
#             "room_type": room,
#             "hotel": room_hotel,
#             "city": room_hotel.city if room_hotel else None,
#             "brand": room_hotel.brand if room_hotel else None,
#             "features": features,
#             "availability": None,
#             "prices": [],
#         })

#     return results


# def _feature_name_tokens(room) -> list[str]:
#     names = []
#     for link in (getattr(room, "feature_links", []) or []):
#         if not getattr(link, "is_available", False):
#             continue
#         feature = getattr(link, "feature", None)
#         if not feature or not getattr(feature, "is_active", False):
#             continue
#         names.append(str(getattr(feature, "name", "") or "").strip())
#     return [n for n in names if n]


# def format_room_details_fallback(rooms: list, language: str, base_prices_by_room: dict[int, Any] | None = None) -> str:
#     """Render registered room facts and persisted prices only."""
#     arabic = language == "Arabic"
#     label = lambda en, ar: ar if arabic else en
#     lines = [label(f"Room options ({len(rooms)})", f"\u062e\u064a\u0627\u0631\u0627\u062a \u0627\u0644\u063a\u0631\u0641 ({len(rooms)})"), ""]
#     for room in rooms:
#         translated_name = (getattr(room, "name_ar", None) or translate_room_name(room.name)) if arabic else None
#         name = room.name if not arabic or not translated_name else f"{room.name} ({translated_name})"
#         lines.append(f"\u2022 {name}")
#         fields = [
#             ("Size", "\u0627\u0644\u0645\u0633\u0627\u062d\u0629", getattr(room, "room_size_sqm", None), " m\u00b2"),
#             ("Maximum occupancy", "\u0627\u0644\u0633\u0639\u0629 \u0627\u0644\u0642\u0635\u0648\u0649", getattr(room, "max_occupancy", None) or getattr(room, "max_adults", None), ""),
#             ("Bed configuration", "\u062a\u0643\u0648\u064a\u0646 \u0627\u0644\u0623\u0633\u0631\u0651\u0629", getattr(room, "bed_type", None), ""),
#             ("View", "\u0627\u0644\u0625\u0637\u0644\u0627\u0644\u0629", getattr(room, "view_type", None), ""),
#             ("Bedrooms", "\u063a\u0631\u0641 \u0627\u0644\u0646\u0648\u0645", getattr(room, "bedroom_count", None), ""),
#             ("Bathrooms", "\u0627\u0644\u062d\u0645\u0627\u0645\u0627\u062a", getattr(room, "bathroom_count", None), ""),
#         ]
#         for en, ar, val, suffix in fields:
#             if val is not None and val != "": lines.append(f"  {label(en, ar)}: {val}{suffix}")
#         if getattr(room, "has_balcony", None) is True: lines.append(label("  Balcony", "  \u0634\u0631\u0641\u0629"))
#         if getattr(room, "has_terrace", None) is True: lines.append(label("  Terrace", "  \u062a\u0631\u0627\u0633"))
#         pool = {"PRIVATE_POOL": label("Private pool", "\u0645\u0633\u0628\u062d \u062e\u0627\u0635"), "SWIM_UP_SHARED": label("Swim-up access", "\u062f\u062e\u0648\u0644 \u0645\u0628\u0627\u0634\u0631 \u0644\u0644\u0645\u0633\u0628\u062d"), "SHARED_POOL_ACCESS": label("Shared pool access", "\u062f\u062e\u0648\u0644 \u0625\u0644\u0649 \u0645\u0633\u0628\u062d \u0645\u0634\u062a\u0631\u0643")}.get(getattr(room, "pool_access_type", None))
#         if pool: lines.append(f"  {label('Pool access', '\u0627\u0644\u0648\u0635\u0648\u0644 \u0625\u0644\u0649 \u0627\u0644\u0645\u0633\u0628\u062d')}: {pool}")
#         amenities = list(getattr(room, "indoor_amenities", None) or []) + list(getattr(room, "outdoor_amenities", None) or []) + _feature_name_tokens(room)
#         if amenities: lines.append(f"  {label('Highlights', '\u0627\u0644\u0645\u0645\u064a\u0632\u0627\u062a')}: {', '.join(dict.fromkeys(map(str, amenities)))}")
#         if base_prices_by_room is not None:
#             price = base_prices_by_room.get(room.id)
#             if price is None:
#                 lines.append(label("  Base price: not available in the database", "  \u0627\u0644\u0633\u0639\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a \u063a\u064a\u0631 \u0645\u062a\u0627\u062d \u0641\u064a \u0642\u0627\u0639\u062f\u0629 \u0627\u0644\u0628\u064a\u0627\u0646\u0627\u062a \u062d\u0627\u0644\u064a\u064b\u0627"))
#             else:
#                 sample = getattr(room, "base_price_data_status", None) == "SAMPLE"
#                 marker = (" (SAMPLE ? \u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a \u0648\u062a\u062c\u0631\u064a\u0628\u064a \u0648\u063a\u064a\u0631 \u0631\u0633\u0645\u064a)" if arabic else " (SAMPLE - indicative, experimental, not official)") if sample else ""
#                 lines.append(("  \u0627\u0644\u0633\u0639\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a \u0644\u0644\u063a\u0631\u0641\u0629: " if arabic else "  Room base price: ") + format_egp(price) + marker)
#         lines.append("")
#     if base_prices_by_room is not None:
#         lines.append("\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a\u0629 \u062a\u062c\u0631\u064a\u0628\u064a\u0629 \u0648\u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a\u0629 \u0648\u063a\u064a\u0631 \u0631\u0633\u0645\u064a\u0629\u060c \u0648\u0642\u062f \u062a\u062a\u063a\u064a\u0631 \u062d\u0633\u0628 \u0627\u0644\u0639\u0631\u0648\u0636 \u0648\u0627\u0644\u062e\u0635\u0648\u0645 \u0648\u0627\u0644\u0645\u0648\u0633\u0645 \u0648\u0633\u064a\u0627\u0633\u0627\u062a \u0627\u0644\u0641\u0646\u062f\u0642." if arabic else "Displayed base prices are experimental estimates, not official rates. They may change with offers, discounts, season, and hotel policies.")
#     return "\n".join(lines).rstrip()

# def translate_room_name(name: str) -> str:
#     """Translate common room-name terms while retaining proper names."""
#     replacements = (
#         (r"\bOne Bedroom\b", "غرفة نوم واحدة"), (r"\bTwo Bedroom\b", "غرفتا نوم"),
#         (r"\bThree Bedroom\b", "ثلاث غرف نوم"), (r"\bFour Bedroom\b", "أربع غرف نوم"),
#         (r"\bRoyal\b", "ملكي"), (r"\bPresidential\b", "رئاسي"),
#         (r"\bFamily\b", "عائلي"), (r"\bJunior Suite\b", "جناح جونيور"),
#         (r"\bSuite\b", "جناح"), (r"\bVilla\b", "فيلا"), (r"\bRoom\b", "غرفة"),
#         (r"\bGarden View\b", "بإطلالة على الحديقة"), (r"\bSea View\b", "بإطلالة على البحر"),
#         (r"\bPool View\b", "بإطلالة على المسبح"), (r"\bPanoramic Sea View\b", "بإطلالة بانورامية على البحر"),
#         (r"\bDeluxe\b", "ديلوكس"), (r"\bSuperior\b", "سوبيريور"),
#         (r"\bStandard\b", "قياسية"), (r"\bPremium\b", "مميزة"),
#         (r"\bAccessible\b", "مهيأة لسهولة الوصول"), (r"\bSwim-Up\b", "بمدخل مباشر للمسبح"),
#         (r"\bPrivate Pool\b", "بمسبح خاص"), (r"\bSignature\b", "سيجنتشر"),
#     )
#     translated = name
#     for pattern, replacement in sorted(replacements, key=lambda item: len(item[0]), reverse=True):
#         translated = re.sub(pattern, replacement, translated, flags=re.IGNORECASE)
#     return translated


# def format_room_base_prices(db: Session, rooms: list, language: str) -> dict[int, Any]:
#     """Return persisted, provenance-labelled room base prices from PostgreSQL."""
#     room_ids = [room.id for room in rooms]
#     if not room_ids:
#         return {}
#     records = db.scalars(select(RoomType).where(
#         RoomType.id.in_(room_ids),
#         RoomType.base_price.is_not(None),
#         RoomType.base_price_currency_code == "EGP",
#         RoomType.base_price_source.is_not(None),
#         RoomType.base_price_data_status.in_(["SAMPLE", "VERIFIED"]),
#         RoomType.base_price_verified_at.is_not(None),
#     )).all()
#     return {room.id: room.base_price for room in records}


# def format_room_price_rationale(rooms: list, prices: dict[int, Any], language: str) -> str:
#     """Explain observable room differences without inventing hotel pricing rules."""
#     priced = [room for room in rooms if prices.get(room.id) is not None]
#     if len(priced) < 2:
#         return "I need two registered room prices to compare them." if language != "Arabic" else "أحتاج سعرين مسجلين للمقارنة بينهما."
#     high = max(priced, key=lambda room: prices[room.id])
#     low = min(priced, key=lambda room: prices[room.id])
#     arabic = language == "Arabic"
#     high_name = getattr(high, "name_ar", None) or high.name if arabic else high.name
#     low_name = getattr(low, "name_ar", None) or low.name if arabic else low.name
#     delta = Decimal(str(prices[high.id])) - Decimal(str(prices[low.id]))
#     facts = []
#     high_area, low_area = getattr(high, "room_size_sqm", None), getattr(low, "room_size_sqm", None)
#     if high_area is not None and low_area is not None and high_area != low_area:
#         facts.append(
#             (f"مساحة {high_name} {high_area} م² مقابل {low_area} م²" if arabic
#              else f"{high_name} has {high_area} m² versus {low_area} m²")
#         )
#     high_beds, low_beds = getattr(high, "bedroom_count", None), getattr(low, "bedroom_count", None)
#     if high_beds is not None and low_beds is not None and high_beds != low_beds:
#         facts.append(
#             (f"{high_name}: {high_beds} غرف نوم، مقابل {low_name}: {low_beds}" if arabic
#              else f"{high_name} has {high_beds} bedrooms versus {low_name}'s {low_beds}")
#         )
#     high_view, low_view = getattr(high, "view_type", None), getattr(low, "view_type", None)
#     if high_view and low_view and normalize_text(str(high_view)) != normalize_text(str(low_view)):
#         facts.append(
#             (f"الإطلالة المسجلة {high_view} مقابل {low_view}" if arabic
#              else f"the recorded views are {high_view} versus {low_view}")
#         )
#     high_pool, low_pool = getattr(high, "pool_access_type", None), getattr(low, "pool_access_type", None)
#     if high_pool and low_pool and high_pool != low_pool:
#         facts.append(
#             (f"وصول المسبح المسجل مختلف ({high_pool} مقابل {low_pool})" if arabic
#              else f"their recorded pool access differs ({high_pool} versus {low_pool})")
#         )
#     comparison = "; ".join(facts) if facts else (
#         "لا توجد فروق مواصفات مسجلة تفسر فرق السعر." if arabic
#         else "No registered room-specification differences explain the price gap."
#     )
#     if arabic:
#         return (
#             f"سعر {high_name} هو {format_egp(prices[high.id])}، وسعر {low_name} هو {format_egp(prices[low.id])}؛ "
#             f"الفرق {format_egp(delta)}. المسجل عن الغرف: {comparison}. "
#             "قاعدة البيانات لا تسجل سبب التسعير الرسمي، لذلك لا أقدر أنسب فرق السعر لسبب آخر."
#         )
#     return (
#         f"{high_name} is {format_egp(prices[high.id])}, compared with {low_name} at {format_egp(prices[low.id])} "
#         f"(a {format_egp(delta)} difference). The registered room differences are: {comparison}. "
#         "The database does not record the hotel's official pricing rationale, so I can't attribute the gap to an unrecorded factor."
#     )

# def deduplicate_rate_plans(plans: list) -> list:
#     """Collapse duplicate rows only when price and booking terms are identical."""
#     unique = []
#     seen = set()
#     for plan in plans:
#         key = (
#             plan.meal_plan,
#             str(plan.base_price),
#             plan.free_cancellation_before_hours,
#             bool(plan.requires_prepayment),
#             str(getattr(plan, "base_price_data_status", None) or getattr(plan, "data_status", "SAMPLE")).upper(),
#         )
#         if key not in seen:
#             seen.add(key)
#             unique.append(plan)
#     return unique


# def format_meal_plan_name(meal_plan: str | None, language: str) -> str:
#     if language != "Arabic":
#         return str(meal_plan or "Rate plan")
#     return {
#         "ROOM_ONLY": "إقامة بدون وجبات",
#         "BREAKFAST": "إفطار",
#         "HALF_BOARD": "إفطار وعشاء",
#         "FULL_BOARD": "إفطار وغداء وعشاء",
#         "ALL_INCLUSIVE": "إقامة شاملة",
#     }.get(str(meal_plan or "").upper(), "خطة الوجبات المسجلة")


# def format_rate_plan_terms(plan, language: str) -> str | None:
#     name_and_description = normalize_text(f"{getattr(plan, 'name', '') or ''} {getattr(plan, 'description', '') or ''}")
#     requires_prepayment = bool(getattr(plan, "requires_prepayment", False))
#     cancellation_hours = getattr(plan, "free_cancellation_before_hours", None)
#     if language == "Arabic":
#         if requires_prepayment:
#             if "non refundable" in name_and_description or "nonrefundable" in name_and_description or "غير قابل للاسترداد" in name_and_description:
#                 return "شراء مسبق، غير قابل للاسترداد ويتطلب الدفع المسبق"
#             return "يتطلب الدفع المسبق"
#         if cancellation_hours:
#             return f"مرن مع إلغاء مجاني قبل الوصول بـ{cancellation_hours} ساعة"
#         return None
#     if requires_prepayment:
#         if "non refundable" in name_and_description or "nonrefundable" in name_and_description:
#             return "Advance purchase, non-refundable, prepayment required"
#         return "Prepayment required"
#     if cancellation_hours:
#         return f"Flexible; free cancellation until {cancellation_hours} hours before arrival"
#     return None


# def build_room_price_comparison_reply(db: Session, hotel, language: str, conversation_id: str | None = None, message: str = "") -> str:
#     """Compare only named or context-selected rooms using fixed base prices."""
#     rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
#     if not rooms:
#         return "?? ??? ????? ??? ????? ???? ??????." if language == "Arabic" else "I couldn't find any listed room types at this hotel."
#     named_ids, status, _concept = resolve_named_room_types(message, rooms)
#     if status == "clarify":
#         return room_name_clarification_reply(language)
#     state = get_booking_context(db, conversation_id) if conversation_id else {}
#     text = normalize_text(message)
#     asks_all = bool(re.search(r"\b(?:all|every|each)\b|\u0643\u0644|\u062c\u0645\u064a\u0639", text))
#     if named_ids:
#         selected = [room for room in rooms if room.id in set(named_ids)]
#     elif not asks_all and state.get("last_room_type_ids"):
#         ids = set(state["last_room_type_ids"])
#         selected = [room for room in rooms if room.id in ids]
#     else:
#         selected = rooms
#     if conversation_id:
#         update_booking_context(db, conversation_id, {
#             "last_room_type_ids": [room.id for room in selected],
#             "current_room_type_id": selected[0].id if len(selected) == 1 else None,
#             "current_topic": "price_comparison",
#             "requested_language": language,
#         })
#     prices = format_room_base_prices(db, selected, language)
#     return format_room_details_fallback(selected, language, prices)


# def _room_feature_tokens(room) -> list[str]:
#     tokens = []
#     for link in (getattr(room, "feature_links", []) or []):
#         if not getattr(link, "is_available", False):
#             continue
#         feature = getattr(link, "feature", None)
#         if not feature or not getattr(feature, "is_active", False):
#             continue
#         tokens.append(normalize_text(" ".join((
#             str(getattr(feature, "name", "") or ""),
#             str(getattr(feature, "code", "") or ""),
#             str(getattr(feature, "description", "") or ""),
#         ))))
#     return tokens


# def _room_has_private_pool(room) -> bool:
#     access_type = getattr(room, "pool_access_type", None)
#     if access_type is not None:
#         return access_type == "PRIVATE_POOL"
#     if getattr(room, "has_private_pool", None) is True:
#         return True
#     for token in _room_feature_tokens(room):
#         if "swim up" in token or "swimup" in token or "سباحه مباشره" in token or "\u0633\u0628\u0627\u062d\u0629 \u0645\u0628\u0627\u0634\u0631\u0629" in token:
#             continue
#         if "private pool" in token or "private swimming pool" in token or "مسبح خاص" in token or "حمام سباحه خاص" in token or "\u062d\u0645\u0627\u0645 \u0633\u0628\u0627\u062d\u0629 \u062e\u0627\u0635" in token:
#             return True
#     return False


# def _room_has_swim_up(room) -> bool:
#     access_type = getattr(room, "pool_access_type", None)
#     if access_type is not None:
#         return access_type == "SWIM_UP_SHARED"
#     for token in _room_feature_tokens(room):
#         if "swim up" in token or "swimup" in token or "direct pool access" in token or "وصول مباشر للمسبح" in token or "سباحه مباشره" in token or "\u0633\u0628\u0627\u062d\u0629 \u0645\u0628\u0627\u0634\u0631\u0629" in token:
#             return True
#     return False


# def _matches_hospitality_term(message: str, concept: str) -> bool:
#     aliases = HOSPITALITY_ALIASES.get(concept, ())
#     return match_aliases(message, aliases).status == "matched"


# def _room_feature_values(room) -> list[str]:
#     values = _feature_name_tokens(room)
#     values.extend(
#         str(getattr(room, field))
#         for field in ("view_type", "bed_type", "pool_access_type", "pool_access_details", "pool_access_details_ar")
#         if getattr(room, field, None)
#     )
#     boolean_features = {
#         "has_balcony": "balcony",
#         "has_terrace": "terrace",
#         "has_living_area": "living area",
#         "has_dining_area": "dining area",
#         "has_kitchenette": "kitchenette",
#         "has_private_pool": "private pool",
#     }
#     values.extend(
#         label for field, label in boolean_features.items()
#         if getattr(room, field, None) is True
#     )
#     for field in ("indoor_amenities", "outdoor_amenities", "family_features", "distinguishing_features", "included_services"):
#         raw = getattr(room, field, None) or []
#         if isinstance(raw, (list, tuple)):
#             values.extend(str(item) for item in raw if item)
#     return list(dict.fromkeys(value.strip() for value in values if value and value.strip()))


# def resolve_room_feature_request(message: str, rooms: list) -> tuple[MatchDecision, list[str]]:
#     terms = list(dict.fromkeys(
#         term
#         for room in rooms
#         for term in _room_feature_values(room)
#     ))
#     matched = []
#     clarifications = []
#     for term in terms:
#         normalized_term = normalize_text(term)
#         aliases = [term]
#         for concept, concept_aliases in HOSPITALITY_ALIASES.items():
#             if any(
#                 normalize_text(alias) == normalized_term
#                 or normalize_text(concept.replace("_", " ")) == normalized_term
#                 for alias in concept_aliases
#             ):
#                 aliases.extend(concept_aliases)
#                 aliases.append(concept.replace("_", " "))
#         decision = match_aliases(message, aliases)
#         if decision.status == "matched":
#             matched.append(term)
#         elif decision.status == "clarify":
#             clarifications.append(term)
#     if matched:
#         return MatchDecision("matched", matched[0], 0.99, "phrase", tuple(matched)), matched
#     if clarifications:
#         return MatchDecision("clarify", None, FUZZY_CLARIFY_THRESHOLD, "fuzzy", tuple(dict.fromkeys(clarifications))), []
#     decision = rank_entities(message, [(term, [term]) for term in terms])

    


# def format_room_catalog_reply(rooms: list, hotel, language: str) -> str:
#     arabic = language == "Arabic"
#     hotel_name = get_hotel_display_name(hotel, language) if arabic else hotel.name
#     names = [((room.name_ar or room.name) if arabic else room.name) for room in rooms]
#     if arabic:
#         return f"أنواع الغرف المسجلة في {hotel_name} ({len(rooms)}):\n" + "\n".join(f"• {name}" for name in names)
#     return f"Room types listed at {hotel_name} ({len(rooms)}):\n" + "\n".join(f"• {name}" for name in names)


# def format_filtered_room_prices(db: Session, rooms: list, language: str) -> str:
#     """List only matched room types and their persisted base prices."""
#     prices = format_room_base_prices(db, rooms, language)
#     arabic = language == "Arabic"
#     lines = ["أسعار الغرف المطابقة لعدد غرف النوم:" if arabic else "Base prices for matching bedroom counts:"]
#     for room in rooms:
#         name = (getattr(room, "name_ar", None) or room.name) if arabic else room.name
#         price = prices.get(room.id)
#         if price is None:
#             value = "غير متوفر حاليًا" if arabic else "Not currently available"
#         else:
#             marker = " (تجريبي، استرشادي وغير رسمي)" if arabic and room.base_price_data_status == "SAMPLE" else " (SAMPLE: indicative, experimental, not official)" if room.base_price_data_status == "SAMPLE" else ""
#             value = format_egp(price) + marker
#         lines.append(f"• {name}: {value}")
#     return "\n".join(lines)


# def translate_room_feature(value: str, language: str) -> str:
#     if language != "Arabic" or re.search(r"[\u0600-\u06ff]", str(value)):
#         return str(value)
#     normalized = normalize_text(value)
#     translations = {
#         "garden view": "إطلالة على الحديقة", "sea view": "إطلالة بحرية",
#         "pool view": "إطلالة على المسبح", "park view": "إطلالة على المنتزه",
#         "lagoon view": "إطلالة على البحيرة الشاطئية", "resort view": "إطلالة على المنتجع",
#         "beach side view": "إطلالة باتجاه الشاطئ", "beachfront": "موقع أمام الشاطئ",
#         "panoramic sea view": "إطلالة بانورامية على البحر", "private pool": "مسبح خاص",
#         "swim up": "دخول مباشر إلى المسبح المشترك", "swim up shared": "دخول مباشر إلى المسبح المشترك",
#         "shared pool access": "دخول إلى مسبح مشترك", "wifi": "واي فاي",
#         "in room wifi": "واي فاي داخل الغرفة", "air conditioning": "تكييف",
#         "minibar": "ميني بار", "balcony": "شرفة", "terrace": "تراس",
#         "kitchenette": "مطبخ صغير", "espresso machine": "آلة إسبريسو",
#         "connecting rooms": "غرف متصلة", "room service": "خدمة الغرف",
#         "private beach": "شاطئ خاص", "garden": "حديقة", "sea": "البحر",
#     }
#     return translations.get(normalized, str(value))


# ROOM_FEATURE_AR = {
#     "WIFI": ("واي فاي", "اتصال لاسلكي بالإنترنت داخل مكان الإقامة."),
#     "AIR_CONDITIONING": ("تكييف بتحكم فردي", "يمكن للنزيل ضبط درجة تبريد الغرفة."),
#     "SMART_TV": ("تلفزيون ذكي", "تلفزيون يدعم وظائف الترفيه المتصلة."),
#     "SAFE": ("خزنة داخل الغرفة", "لحفظ المتعلقات الشخصية بأمان."),
#     "MINI_BAR": ("ميني بار", "مشروبات ومأكولات مبردة داخل الغرفة؛ وقد تختلف الرسوم حسب الخطة."),
#     "COFFEE_TEA": ("مرافق إعداد القهوة والشاي", "لتحضير القهوة أو الشاي داخل الغرفة."),
#     "ESPRESSO_MACHINE": ("ماكينة إسبريسو", "لتحضير قهوة الإسبريسو داخل الغرفة."),
#     "WORK_DESK": ("مكتب للعمل", "مساحة مخصصة للكتابة أو استخدام الحاسوب المحمول."),
#     "BATHROBES": ("أرواب وشباشب", "متوفرة للاستخدام أثناء الإقامة."),
#     "HAIR_DRYER": ("مجفف شعر", "متوفر في الحمام."),
#     "WALK_IN_SHOWER": ("دش واسع دون حوض", "مساحة دش منفصلة يسهل الدخول إليها."),
#     "BATHTUB": ("حوض استحمام", "حوض استحمام داخل الحمام."),
#     "JACUZZI": ("جاكوزي", "جاكوزي ضمن تجهيزات الغرفة المسجلة."),
#     "BALCONY": ("شرفة", "شرفة خاصة متصلة بالغرفة."),
#     "TERRACE": ("تراس", "مساحة خارجية خاصة متصلة بالغرفة."),
#     "SEA_VIEW": ("إطلالة على البحر", "تطل الغرفة على البحر وفقًا للبيانات المسجلة."),
#     "GARDEN_VIEW": ("إطلالة على الحديقة", "تطل الغرفة على الحدائق وفقًا للبيانات المسجلة."),
#     "POOL_VIEW": ("إطلالة على المسبح", "تطل الغرفة على منطقة المسبح."),
#     "PANORAMIC_VIEW": ("إطلالة بانورامية", "إطلالة واسعة على الساحل أو المنتجع بحسب وصف الغرفة."),
#     "BEACH_ACCESS": ("الوصول إلى الشاطئ", "مسار وصول إلى شاطئ المنتجع."),
#     "BEACHFRONT": ("موقع أمام الشاطئ", "تقع الوحدة مباشرة بجوار منطقة الشاطئ بحسب وصفها."),
#     "SWIM_UP": ("دخول مباشر إلى مسبح مشترك", "يمكن الوصول إلى المسبح المشترك من التراس؛ المسبح ليس خاصًا."),
#     "PRIVATE_POOL": ("مسبح خاص", "مسبح خاص مخصص لمكان الإقامة."),
#     "LIVING_AREA": ("منطقة معيشة منفصلة", "مساحة جلوس منفصلة داخل مكان الإقامة."),
#     "DINING_AREA": ("منطقة لتناول الطعام", "مساحة مخصصة لتناول الطعام."),
#     "KITCHENETTE": ("مطبخ صغير", "مساحة بسيطة لتحضير الطعام."),
#     "FULL_KITCHEN": ("مطبخ كامل", "مطبخ مجهز لتحضير الوجبات."),
#     "WASHING_MACHINE": ("غسالة ملابس", "متوفرة في بعض وحدات الفيلات المسجلة."),
#     "CONNECTING_ROOMS": ("غرف متصلة", "يمكن طلب ترتيب غرف متصلة، ويعتمد تأكيده على التوافر."),
#     "BABY_COT": ("سرير طفل رضيع عند الطلب", "يحتاج الطلب إلى تأكيد التوافر من الفندق."),
#     "ACCESSIBLE_BATHROOM": ("حمام مهيأ لسهولة الوصول", "تتوفر تجهيزات مخصصة لسهولة الاستخدام في هذه الغرفة."),
#     "STEP_FREE_ACCESS": ("مدخل دون درجات", "مسار دخول دون درجات وفقًا للتجهيز المسجل."),
# }


# def _room_feature_records(room, language: str) -> list[tuple[str, str]]:
#     records: list[tuple[str, str]] = []
#     seen: set[str] = set()
#     for link in (getattr(room, "feature_links", []) or []):
#         feature = getattr(link, "feature", None)
#         if not getattr(link, "is_available", False) or not feature or not getattr(feature, "is_active", False):
#             continue
#         code = str(getattr(feature, "code", "") or "").upper()
#         name = str(getattr(feature, "name", "") or "").strip()
#         description = str(getattr(feature, "description", "") or "").strip()
#         if language == "Arabic" and code in ROOM_FEATURE_AR:
#             name, description = ROOM_FEATURE_AR[code]
#         elif language == "Arabic":
#             name = translate_room_feature(name, language)
#             description = description if re.search(r"[\u0600-\u06ff]", description) else ""
#         key = normalize_text(name)
#         if name and key not in seen:
#             records.append((name, description))
#             seen.add(key)

#     for value in ((getattr(room, "indoor_amenities", None) or []) + (getattr(room, "outdoor_amenities", None) or [])):
#         name = translate_room_feature(str(value), language).strip()
#         key = normalize_text(name)
#         if name and key not in seen:
#             description = next((desc for label, desc in ROOM_FEATURE_AR.values() if normalize_text(label) == key), "") if language == "Arabic" else ""
#             records.append((name, description))
#             seen.add(key)
#     return records


# def format_room_feature_reply(rooms: list, hotel, language: str, feature_query: dict | None = None) -> str:
#     arabic = language == "Arabic"
#     if feature_query:
#         requested = [normalize_text(item) for item in str(feature_query.get("requested_feature", "")).split(",") if item.strip()]
#         lines = ["الغرف والميزة المسجلة:" if arabic else "Recorded room features:"]
#         for room in rooms:
#             room_name = room.name
#             matched = []
#             for link in (getattr(room, "feature_links", []) or []):
#                 feature_record = getattr(link, "feature", None)
#                 if not getattr(link, "is_available", False) or not feature_record or not getattr(feature_record, "is_active", False):
#                     continue
#                 code = str(getattr(feature_record, "code", "") or "").upper()
#                 source_name = str(getattr(feature_record, "name", "") or "").strip()
#                 source_description = str(getattr(feature_record, "description", "") or "").strip()
#                 source_terms = {normalize_text(source_name), normalize_text(code.replace("_", " ")),
#                                 normalize_text(source_description)}
#                 if not any(query and any(query in term for term in source_terms) for query in requested):
#                     continue
#                 if arabic and code in ROOM_FEATURE_AR:
#                     matched.append(ROOM_FEATURE_AR[code])
#                 else:
#                     matched.append((source_name, source_description))
#             if not matched:
#                 continue
#             lines.append(f"\n{room_name}")
#             lines.extend(f"• {name}: {description}" if description else f"• {name}" for name, description in matched)
#         return "\n".join(lines)

#     hotel_name = get_hotel_display_name(hotel, language) if arabic else hotel.name
#     lines = [f"مميزات الغرف المسجلة في {hotel_name}:" if arabic else f"Recorded room features at {hotel_name}:"]
#     for room in rooms:
#         name = room.name
#         lines.append(f"\n{name}")
#         values = _room_feature_records(room, language)
#         if getattr(room, "view_type", None):
#             view = translate_room_feature(str(room.view_type), language)
#             values.append(("الإطلالة" if arabic else "View", view))
#         if getattr(room, "pool_access_type", None):
#             pool = {"PRIVATE_POOL": ("مسبح خاص" if arabic else "Private pool"),
#                     "SWIM_UP_SHARED": ("دخول مباشر إلى مسبح مشترك" if arabic else "Direct access to a shared pool"),
#                     "SHARED_POOL_ACCESS": ("دخول إلى مسبح مشترك" if arabic else "Shared pool access")}.get(room.pool_access_type)
#             if pool:
#                 values.append(("الوصول للمسبح" if arabic else "Pool access", pool))
#         unique_values = list(dict.fromkeys((label, desc) for label, desc in values if label))
#         if unique_values:
#             lines.extend(f"• {label}: {description}" if description else f"• {label}" for label, description in unique_values)
#         else:
#             lines.append("لا توجد مميزات مؤكدة في السجلات لهذه الغرفة." if arabic else "No room features are confirmed in the records for this room.")
#     return "\n".join(lines)


# def format_room_comparison_fallback(rooms: list, language: str) -> str:
#     """Compare only the supplied room rows and their linked features."""
#     if len(rooms) < 2:
#         return format_room_details_fallback(rooms, language)
#     arabic = language == "Arabic"
#     labels = {
#         "area": "المساحة" if arabic else "Area",
#         "capacity": "السعة القصوى" if arabic else "Maximum capacity",
#         "bed": "السرير" if arabic else "Bed",
#         "view": "الإطلالة" if arabic else "View",
#         "bedrooms": "غرف النوم" if arabic else "Bedrooms",
#         "bathrooms": "الحمامات" if arabic else "Bathrooms",
#     }
#     details = []
#     feature_sets = []
#     for room in rooms:
#         room_name = room.name
#         specs = []
#         values = (
#             ("area", getattr(room, "room_size_sqm", None), " m²"),
#             ("capacity", getattr(room, "max_occupancy", None) or getattr(room, "max_adults", None), ""),
#             ("bed", getattr(room, "bed_type", None), ""),
#             ("view", translate_room_feature(str(room.view_type), language) if getattr(room, "view_type", None) else None, ""),
#             ("bedrooms", getattr(room, "bedroom_count", None), ""),
#             ("bathrooms", getattr(room, "bathroom_count", None), ""),
#         )
#         for key, value, suffix in values:
#             if value is not None and value != "":
#                 specs.append(f"• {labels[key]}: {value}{suffix}")
#         details.append((room_name, specs))
#         feature_sets.append({name: description for name, description in _room_feature_records(room, language)})

#     lines = ["مقارنة الغرفتين حسب البيانات المسجلة:" if arabic else "Room comparison from recorded details:"]
#     for name, specs in details:
#         lines.append(f"\n{name}")
#         lines.extend(specs or (["• لا توجد تفاصيل إضافية مسجلة." ] if arabic else ["• No additional details are recorded."]))

#     common = set(feature_sets[0]).intersection(*(set(features) for features in feature_sets[1:]))
#     if common:
#         lines.append("\nالمميزات المشتركة:" if arabic else "\nShared features:")
#         for name in sorted(common):
#             description = next((features.get(name) for features in feature_sets if features.get(name)), "")
#             lines.append(f"• {name}: {description}" if description else f"• {name}")
#     for (room_name, _), features in zip(details, feature_sets):
#         unique = set(features) - common
#         if unique:
#             lines.append(f"\nمميزات {room_name} المسجلة فقط:" if arabic else f"\nFeatures recorded only for {room_name}:")
#             lines.extend(f"• {name}: {features[name]}" if features[name] else f"• {name}" for name in sorted(unique))
#     varied = []
#     for label in labels.values():
#         entries = []
#         for room_name, specs in details:
#             value = next((item.split(": ", 1)[1] for item in specs if item.startswith(f"\u2022 {label}: ")), None)
#             if value is not None:
#                 entries.append((room_name, value))
#         if len({value for _, value in entries}) > 1:
#             varied.append((label, entries))
#     if varied:
#         summary = []
#         for label, entries in varied:
#             summary.append(f"{label}: " + "; ".join(f"{name}: {value}" for name, value in entries))
#         heading = "\u062e\u0644\u0627\u0635\u0629 \u0627\u0644\u0641\u0631\u0648\u0642" if arabic else "Summary of differences"
#         lines.append(f"\n{heading}: " + " | ".join(summary))
#     return "\n".join(lines)


# async def generate_room_reply(
#     db: Session,
#     hotel,
#     language: str,
#     message: str,
#     conversation_context: list[dict] | None = None,
#     conversation_id: str | None = None,
# ) -> str:
#     rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
#     saved_room_context = get_booking_context(db, conversation_id) if conversation_id else {}
#     if is_room_count_request(message) or is_short_room_count_followup(message, conversation_context):
#         unique_rooms = {room.id: room for room in rooms}
#         count = len(unique_rooms)
#         if conversation_id:
#             update_booking_context(db, conversation_id, {
#                 "last_room_type_ids": list(unique_rooms),
#                 "current_room_type_id": None,
#                 "current_topic": "room_catalog",
#                 "requested_language": language,
#             })
#         if language == "Arabic":
#             return f"المسجل في {get_hotel_display_name(hotel, language)} هو {count} نوع غرفة."
#         return f"There are {count} room types listed at {hotel.name}."
#     catalog_followup = (
#         is_room_catalog_followup(message, conversation_context)
#         and saved_room_context.get("current_topic") in {"room_catalog", "room_count"}
#     )
#     normalized_message = normalize_text(message)
#     details_requested = bool(re.search(
#         r"\b(?:explain|describe|details?|features?|advantages?|benefits?|specifications?|compare|comparison|difference|differences|tell\s+me\s+more|more\s+about)\b|\u062a\u0641\u0627\u0635\u064a\u0644|\u0645\u0648\u0627\u0635\u0641\u0627\u062a|\u0645\u064a\u0632\u0627\u062a|\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629|\u0627\u0644\u0641\u0631\u0642|\u0645\u0632\u064a\u062f|\u0627\u062e\u0628\u0631",
#         normalized_message,
#     ))
#     comparison_requested = bool(re.search(
#         r"\b(?:compare|comparison|difference|differences|vs\.?|versus)\b|\u0642\u0627\u0631\u0646|\u0645\u0642\u0627\u0631\u0646\u0629|\u0627\u0644\u0641\u0631\u0642|\u0641\u0631\u0642",
#         normalized_message,
#     ))

#     named_ids, room_match_status, requested_room_concept = resolve_named_room_types(message, rooms)
#     if room_match_status == "missing" and requested_room_concept == "Duplex":
#         if language == "Arabic":
#             return "لم أجد فئة دوبلكس مسجلة في هذا الفندق. هل تريد أن أعرض أنواع الغرف الأخرى المتاحة؟"
#         return "I couldn't find a Duplex category in this hotel's records. Would you like me to show the other available room types?"
#     if room_match_status == "clarify" and requested_room_concept == "Duplex":
#         if language == "Arabic":
#             return "هل تقصد غرفة Duplex؟ لم أتمكن من مطابقة كتابة الاسم بثقة كافية."
#         return "Did you mean a Duplex room? I could not match that spelling with enough confidence."

#     selected_by_reference = False
#     if named_ids:
#         selected_rooms = [r for r in rooms if r.id in set(named_ids)]
#         selected_by_reference = True
#     elif re.search(r"\b(?:first|second|third|both|two|2|these|those|them|it)\b|\u0627\u0644\u0627\u0648\u0644|\u0627\u0644\u062b\u0627\u0646\u064a|\u0627\u0644\u062a\u0627\u0644\u062a|\u0643\u0644\u0627\u0647\u0645\u0627|\u062f\u0648\u0644|\u0627\u0644\u0627\u062a\u0646\u064a\u0646|\u0627\u0644\u0627\u062b\u0646\u064a\u0646|\u0627\u0644\u063a\u0631\u0641\u062a\u064a\u0646", normalized_message):
#         referenced_ids = get_referenced_room_ids(
#             db=db,
#             hotel_id=hotel.id,
#             conversation_context=(conversation_context or []) + [
#                 {"sender_type": "CUSTOMER", "content": message}
#             ],
#         )
#         saved = get_booking_context(db, conversation_id) if conversation_id else {}
#         saved_room_ids = saved.get("last_room_type_ids") or []
#         if (saved.get("current_topic") in {"room_comparison", "room_features", "room_details"}
#                 and len(saved_room_ids) > 1):
#             referenced_ids = saved_room_ids
#         if referenced_ids:
#             selected_rooms = [room for room in rooms if room.id in set(referenced_ids)]
#             selected_by_reference = True
#         else:
#             selected_rooms = rooms
#     else:
#         selected_rooms = rooms

#     if catalog_followup and saved_room_context.get("last_room_type_ids"):
#         previous_ids = set(saved_room_context["last_room_type_ids"])
#         selected_rooms = [room for room in rooms if room.id in previous_ids]
#         selected_by_reference = bool(selected_rooms)

#     bedroom_count_filter = requested_bedroom_count(message)
#     if bedroom_count_filter is not None:
#         selected_rooms = [
#             room for room in rooms
#             if room.bedroom_count == bedroom_count_filter
#         ]
#         selected_by_reference = True

#     family_room_request = bool(re.search(
#         r"\b(?:family|families|family[- ]friendly)\b|\u0639\u0627\u0626\u0644\u064a|\u0639\u0627\u0626\u0644\u0647|\u0644\u0644\u0639\u0627\u0626\u0644|\u0623\u0633\u0631\u064a|\u0627\u0633\u0631\u064a",
#         normalized_message,
#     ))
#     if family_room_request:
#         def has_registered_family_data(room):
#             category = normalize_text(getattr(room, "room_category", ""))
#             name = normalize_text(getattr(room, "name", ""))
#             features = getattr(room, "family_features", None) or []
#             return category == "family" or "family" in name or bool(features)
#         selected_rooms = [room for room in rooms if has_registered_family_data(room)]
#         selected_by_reference = True

#     feature_listing_requested = is_room_feature_listing_request(message) or is_room_explanation_followup(message, saved_room_context)
#     feature_selection_needed = False
#     asks_all_room_features = bool(re.search(r"\b(?:all|every|each)\b|كل|جميع", normalized_message))
#     if feature_listing_requested and not named_ids and not selected_by_reference and not asks_all_room_features:
#         saved = saved_room_context
#         current_room_id = saved.get("current_room_type_id")
#         saved_room_ids = saved.get("last_room_type_ids") or []
#         if (saved.get("current_topic") in {"room_comparison", "room_features", "room_details"}
#                 and len(saved_room_ids) > 1):
#             selected_rooms = [room for room in rooms if room.id in set(saved_room_ids)]
#             selected_by_reference = bool(selected_rooms)
#         else:
#             if not current_room_id and len(saved_room_ids) == 1:
#                 current_room_id = saved_room_ids[0]
#         if current_room_id and not selected_by_reference:
#             selected_rooms = [room for room in rooms if room.id == int(current_room_id)]
#             selected_by_reference = bool(selected_rooms)
#         elif not selected_by_reference and len(rooms) > 1:
#             feature_selection_needed = True

#     solo_recommendation = is_solo_room_recommendation_request(message)
#     verified_prices = []
#     if solo_recommendation and selected_rooms and not named_ids:
#         eligible_ids = [room.id for room in selected_rooms if (room.max_occupancy or room.max_adults or 1) >= 1]
#         eligible = [room for room in selected_rooms if room.id in set(eligible_ids)]
#         verified_prices = [room for room in eligible if getattr(room, "base_price", None) is not None
#                            and getattr(room, "base_price_currency_code", None) == "EGP"
#                            and getattr(room, "base_price_source", None)
#                            and getattr(room, "base_price_verified_at", None)]
#         picked = min(verified_prices, key=lambda room: room.base_price) if verified_prices else None
#         selected_rooms = [picked or min(selected_rooms, key=lambda room: (room.max_occupancy or room.max_adults or 99, room.name))]

#     private_pool_requested = _matches_hospitality_term(message, "private_pool") or any(
#         phrase in normalized_message
#         for phrase in ("private pool", "private swimming pool", "مسبح خاص", "حمام سباحه خاص")
#     )
#     swim_up_requested = _matches_hospitality_term(message, "swim_up") or any(
#         phrase in normalized_message
#         for phrase in ("swim up", "swim-up", "swimup", "direct pool access", "وصول مباشر للمسبح", "مسبح مباشر")
#     )

#     room_feature_query = None
#     if not private_pool_requested and not swim_up_requested and not feature_listing_requested:
#         feature_decision, matched_feature_terms = resolve_room_feature_request(message, rooms)
#         if feature_decision.status == "clarify":
#             options = feature_decision.alternatives or (
#                 (feature_decision.candidate,) if feature_decision.candidate else ()
#             )
#             if language == "Arabic":
#                 return "هل تقصد الميزة " + " أو ".join(options) + "؟ لم أتمكن من مطابقة الكلمة بثقة كافية."
#             return "Did you mean " + " or ".join(options) + "? I could not match that amenity with enough confidence."
#         if matched_feature_terms:
#             if not named_ids and not selected_by_reference and conversation_id:
#                 saved = get_booking_context(db, conversation_id)
#                 current_room_id = saved.get("current_room_type_id")
#                 if current_room_id:
#                     selected_rooms = [room for room in rooms if room.id == int(current_room_id)]
#                     selected_by_reference = bool(selected_rooms)
#             matched_feature_norms = {normalize_text(term) for term in matched_feature_terms}
#             selected_rooms = [
#                 room for room in selected_rooms
#                 if any(normalize_text(term) in matched_feature_norms for term in _room_feature_values(room))
#             ]
#             room_feature_query = {
#                 "requested_feature": ", ".join(matched_feature_terms),
#                 "status": "confirmed_matches" if selected_rooms else "no_confirmed_matches",
#                 "matching_room_count": len(selected_rooms),
#             }
#     if private_pool_requested or swim_up_requested:
#         if private_pool_requested and not swim_up_requested:
#             feature_label = "Private Pool"
#             matcher = _room_has_private_pool
#         elif swim_up_requested and not private_pool_requested:
#             feature_label = "Swim-up Access"
#             matcher = _room_has_swim_up
#         else:
#             feature_label = "Private Pool / Swim-up Access"
#             matcher = lambda r: _room_has_private_pool(r) or _room_has_swim_up(r)
#         matched = [room for room in (selected_rooms if selected_by_reference else rooms) if matcher(room)]
#         selected_rooms = matched
#         room_feature_query = {
#             "requested_feature": feature_label,
#             "status": "confirmed_matches" if selected_rooms else "no_confirmed_matches",
#             "matching_room_count": len(selected_rooms),
#         }

#     if (room_match_status == "clarify" and requested_room_concept != "Duplex"
#             and not room_feature_query and message_mentions_specific_room_name(message)):
#         return room_name_clarification_reply(language)

#     if comparison_requested:
#         details_requested = True
#     if family_room_request:
#         details_requested = True

#     explicit_price_request = is_explicit_room_price_request(message)
#     all_room_comparison = comparison_requested and (
#         bool(re.search(r"\b(?:all|every)\b|كل|جميع", normalized_message))
#         or (selected_by_reference and len(selected_rooms) > 2)
#     )
#     feature_only_query = bool(room_feature_query and not details_requested and not explicit_price_request)
#     show_room_prices = explicit_price_request or bedroom_count_filter is not None

#     if rooms:
#         if all_room_comparison:
#             all_room_prices = format_room_base_prices(db, selected_rooms, language) if explicit_price_request else None
#             fallback = format_room_details_fallback(selected_rooms, language, all_room_prices)
#         elif comparison_requested and len(selected_rooms) > 1:
#             if explicit_price_request:
#                 fallback = format_room_details_fallback(
#                     selected_rooms, language, format_room_base_prices(db, selected_rooms, language)
#                 )
#             else:
#                 fallback = format_room_comparison_fallback(selected_rooms, language)
#         elif catalog_followup:
#             fallback = format_room_catalog_reply(selected_rooms, hotel, language)
#         elif bedroom_count_filter is not None:
#             if selected_rooms:
#                 fallback = format_filtered_room_prices(db, selected_rooms, language)
#             else:
#                 fallback = (
#                     f"لا توجد غرف مسجلة تحتوي على {bedroom_count_filter} غرفة نوم في هذا الفرع."
#                     if language == "Arabic" else
#                     f"No room types with {bedroom_count_filter} bedrooms are registered at this branch."
#                 )
#         elif feature_selection_needed:
#             names = [room.name_ar or translate_room_name(room.name) for room in rooms] if language == "Arabic" else [room.name for room in rooms]
#             fallback = (
#                 "تقصد مميزات أي غرفة؟ اختر نوعًا من القائمة المسجلة: " + "، ".join(names)
#                 if language == "Arabic" else
#                 "Which room type do you mean? Choose one from the listed rooms: " + ", ".join(names)
#             )
#         elif room_feature_query and not selected_rooms:
#             feature_label = room_feature_query.get("requested_feature", "requested feature")
#             if language == "Arabic":
#                 fallback = (
#                     f"السجلات الحالية لفندق {hotel.name} لا تؤكد وجود ميزة {feature_label} في أي غرفة مسجلة. "
#                     "إذا تحب، أقدر أراجع أنواع الغرف المسجلة ومميزاتها المؤكدة."
#                 )
#             else:
#                 fallback = (
#                     f"Current records for {hotel.name} do not confirm {feature_label} for any listed room type. "
#                     "I can review the listed room types and their confirmed features if you'd like."
#                 )
#         elif feature_listing_requested:
#             fallback = format_room_feature_reply(selected_rooms, hotel, language)
#         elif feature_only_query:
#             fallback = format_room_feature_reply(selected_rooms, hotel, language, room_feature_query)
#         elif solo_recommendation and selected_rooms:
#             recommended = selected_rooms[0]
#             name = (recommended.name_ar or translate_room_name(recommended.name)) if language == "Arabic" else recommended.name
#             has_verified_price = recommended in verified_prices
#             fallback = (
#                 f"أرشح لك {name} كخيار لشخص واحد؛ قدرته المسجلة مناسبة. "
#                 + ("وهو الأقل سعرًا بين الخيارات المسجلة." if has_verified_price else "السعر الأساسي غير متاح حاليًا.")
#                 if language == "Arabic" else
#                 f"I recommend {name} for one guest because its recorded capacity fits. "
#                 + ("It has the lowest verified base price among the listed options." if has_verified_price else "Its base price is not currently available.")
#             )
#         elif details_requested or selected_by_reference or explicit_price_request:
#             prices_by_room = format_room_base_prices(db, selected_rooms, language) if show_room_prices else None
#             fallback = format_room_details_fallback(selected_rooms, language, prices_by_room)
#         elif language == "Arabic":
#             fallback = (
#                 f"أنواع الغرف المسجلة في {get_hotel_display_name(hotel, language)}: "
#                 + "، ".join(room.name for room in selected_rooms)
#                 + "."
#             )
#         else:
#             fallback = (
#                 f"Room types listed at {hotel.name}: "
#                 + ", ".join(room.name for room in selected_rooms)
#                 + "."
#             )
#     else:
#         fallback = (
#             f"لا توجد أنواع غرف نشطة مسجلة حاليًا لفندق {get_hotel_display_name(hotel, language)} في قاعدة البيانات."
#             if language == "Arabic"
#             else f"There are no active room types currently listed for {hotel.name} in the database."
#         )

#     if conversation_id:
#         update_booking_context(
#             db,
#             conversation_id,
#             {
#                 "last_room_type_ids": [room.id for room in selected_rooms],
#                 "current_room_type_id": selected_rooms[0].id if len(selected_rooms) == 1 else None,
#                 "current_topic": (
#                     "room_comparison" if comparison_requested else
#                     "room_features" if feature_listing_requested or feature_only_query else
#                     "room_details" if details_requested else "room"
#                 ),
#                 "requested_language": language,
#             },
#         )

#     if (solo_recommendation
#             or all_room_comparison
#             or (feature_listing_requested and len(selected_rooms) > 2)
#             or (selected_by_reference and details_requested and not feature_listing_requested and not comparison_requested)
#             or is_room_catalog_followup(message, conversation_context)
#             or is_room_count_request(message)
#             or bedroom_count_filter is not None):
#         # Comparisons are deterministic and complete: build the customer reply
#         # from every selected PostgreSQL row, avoiding a large, lossy prompt and
#         # model retries that can time out on multi-room responses.
#         logger.info(
#             "room_comparison_complete hotel_id=%s returned_room_count=%s",
#             hotel.id,
#             len(selected_rooms),
#         )
#         return fallback

#     return await try_generate_grounded_reply(
#         fallback_reply=fallback,
#         customer_message=message,
#         language=language,
#         conversation_context=conversation_context,
#         hotel=hotel,
#         room_results=build_room_information_results(hotel, selected_rooms),
#         additional_data={
#             "answer_type": "room_comparison" if comparison_requested else ("room_features" if feature_listing_requested or feature_only_query else ("room_details" if details_requested else "room_catalog")),
#             "catalog_only": feature_selection_needed or (not details_requested and not comparison_requested and not room_feature_query and not feature_listing_requested),
#             "response_type": "clarify_room_features" if feature_selection_needed else ("room_features" if feature_listing_requested or feature_only_query else None),
#             "comparison_requested": comparison_requested,
#             "registered_room_count": len(selected_rooms),
#             "facts_retrieved_from_database": True,
#             "room_feature_query": room_feature_query,
#         },
#     )

# def generate_city_room_count_reply(
#     db: Session,
#     city_hotels: list,
#     language: str,
#     conversation_id: str,
# ) -> str:
#     """Give deterministic counts for every property in an explicitly named city."""
#     city = city_hotels[0].city
#     branch_counts = []
#     all_room_ids = set()
#     for hotel in city_hotels:
#         rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
#         room_ids = {room.id for room in rooms}
#         all_room_ids.update(room_ids)
#         branch_counts.append((hotel, len(room_ids)))

#     update_booking_context(db, conversation_id, {
#         "current_hotel_id": None,
#         "current_city_id": city.id,
#         "last_hotel_ids": [hotel.id for hotel, _ in branch_counts],
#         # The city can contain several properties; don't leave one property's
#         # room list as the implied referent for the next comparison question.
#         "last_room_type_ids": None,
#         "current_topic": "room_count",
#         "requested_language": language,
#     })

#     if language == "Arabic":
#         lines = [f"في {get_city_display_name(city.name, language)} سجلت أنواع الغرف التالية حسب الفرع:"]
#         lines.extend(
#             f"- {get_hotel_display_name(hotel, language)}: {count} نوع غرفة"
#             for hotel, count in branch_counts
#         )
#         lines.append(f"الإجمالي: {len(all_room_ids)} نوع غرفة مسجل عبر {len(branch_counts)} فروع.")
#         lines.append("لو تحب أقارن الغرف، حدّد الفرع المقصود.")
#         return "\n".join(lines)

#     lines = [f"Room types registered in {city.name} by property:"]
#     lines.extend(f"- {hotel.name}: {count} room types" for hotel, count in branch_counts)
#     lines.append(f"Total: {len(all_room_ids)} registered room types across {len(branch_counts)} properties.")
#     lines.append("Tell me which property you want compared.")
#     return "\n".join(lines)


# async def generate_city_room_reply(
#     db: Session,
#     city_hotels: list,
#     language: str,
#     message: str,
#     conversation_context: list[dict] | None,
#     conversation_id: str,
# ) -> str:
#     """Answer room questions across all active properties in the requested city."""
#     city = city_hotels[0].city
#     rooms = get_room_types_by_city(db, city.id)
#     normalized = normalize_text(message)
#     details_requested = bool(re.search(
#         r"\b(?:explain|describe|details?|features?|advantages?|benefits?|specifications?|compare|comparison|difference|differences)\b|تفاصيل|مواصفات|ميزات|مميزات|الفرق|قارن",
#         normalized,
#     ))
#     if re.search(r"\b(?:first|1st)\s+(?:two|2)\b|\b(?:both|the two)\s+rooms?\b", normalized):
#         rooms = rooms[:2]
#     elif re.search(r"\b(?:first|1st)\s+room\b", normalized):
#         rooms = rooms[:1]
#     elif re.search(r"\b(?:second|2nd)\s+room\b", normalized):
#         rooms = rooms[1:2]
#     elif re.search(r"\b(?:third|3rd)\s+room\b", normalized):
#         rooms = rooms[2:3]

#     update_booking_context(db, conversation_id, {
#         "current_hotel_id": None,
#         "current_city_id": city.id,
#         "last_hotel_ids": [hotel.id for hotel in city_hotels],
#         "last_room_type_ids": [room.id for room in rooms],
#         "current_topic": "room_catalog",
#         "requested_language": language,
#     })
#     branch_records = [{
#         "name": hotel.name,
#         "city": hotel.city.name if hotel.city else None,
#         "brand": hotel.brand.name if hotel.brand else None,
#         "data_status": hotel.data_status,
#     } for hotel in city_hotels]
#     grouped = {}
#     for room in rooms:
#         property_name = room.property.name if room.property else ""
#         grouped.setdefault(property_name, []).append(room)
#     if details_requested:
#         fallback = "\n\n".join(
#             f"{property_name}:\n{format_room_details_fallback(items, language)}"
#             for property_name, items in grouped.items()
#         )
#     else:
#         fallback = "\n".join(
#             f"{property_name}: " + ", ".join(room.name for room in items)
#             for property_name, items in grouped.items()
#         )
#     # City-wide room lists and comparisons are already assembled from the
#     # complete database result. Returning this deterministic answer prevents
#     # the model from replacing it with a stale hotel or claiming fields are absent.
#     return fallback


# def generate_hotel_recommendation_reply(
#     db: Session,
#     hotels: list,
#     language: str,
#     conversation_id: str | None = None,
#     reason_followup: bool = False,
# ) -> str:
#     """Rank properties from registered room-area and sea-view data only."""
#     metrics = []
#     for hotel in hotels:
#         rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
#         areas = [Decimal(str(room.room_size_sqm)) for room in rooms if room.room_size_sqm]
#         sea_rooms = []
#         for room in rooms:
#             view = normalize_text(str(getattr(room, "view_type", "") or ""))
#             feature_codes = {
#                 str(getattr(getattr(link, "feature", None), "code", "") or "").upper()
#                 for link in (getattr(room, "feature_links", None) or [])
#                 if getattr(link, "is_available", False)
#                 and getattr(getattr(link, "feature", None), "is_active", False)
#             }
#             if "sea" in view or "beach" in view or "SEA_VIEW" in feature_codes or "BEACHFRONT" in feature_codes:
#                 sea_rooms.append(room)
#         average_area = sum(areas) / len(areas) if areas else None
#         sea_share = Decimal(len(sea_rooms)) / Decimal(len(rooms)) if rooms else Decimal(0)
#         metrics.append({
#             "hotel": hotel,
#             "room_count": len(rooms),
#             "areas": areas,
#             "average_area": average_area,
#             "sea_count": len(sea_rooms),
#             "sea_share": sea_share,
#         })

#     max_area = max((row["average_area"] or Decimal(0) for row in metrics), default=Decimal(0))
#     max_sea_share = max((row["sea_share"] for row in metrics), default=Decimal(0))
#     for row in metrics:
#         area_score = row["average_area"] / max_area if row["average_area"] and max_area else Decimal(0)
#         sea_score = row["sea_share"] / max_sea_share if max_sea_share else Decimal(0)
#         row["score"] = (area_score + sea_score) / Decimal(2)
#     metrics.sort(key=lambda row: (-row["score"], row["hotel"].name.casefold()))
#     if not metrics:
#         return "لم أجد بيانات كافية لترشيح فرع." if language == "Arabic" else "I couldn't find enough registered data to recommend a property."

#     chosen = metrics[0]
#     if conversation_id:
#         update_booking_context(db, conversation_id, {
#             "current_hotel_id": chosen["hotel"].id,
#             "current_city_id": None,
#             "last_room_type_ids": None,
#             "current_room_type_id": None,
#             "current_topic": "hotel_recommendation",
#             "current_city_id": chosen["hotel"].city_id,
#             "last_hotel_ids": [row["hotel"].id for row in metrics],
#             "requested_language": language,
#         })

#     if reason_followup:
#         area = (
#             f"{chosen['average_area']:.1f} m² average room area"
#             if chosen["average_area"] is not None else "registered room-area data"
#         )
#         sea = f"recorded sea views in {chosen['sea_count']} of {chosen['room_count']} room types"
#         if language == "Arabic":
#             return (
#                 f"\u0631\u0634\u062d\u062a {chosen['hotel'].name} \u0644\u0623\u0646\u0647 "
#                 f"\u064a\u0642\u062f\u0645 \u062a\u0648\u0627\u0632\u0646\u064b\u0627 \u0623\u0641\u0636\u0644 "
#                 f"\u0628\u064a\u0646 \u0645\u062a\u0648\u0633\u0637 \u0645\u0633\u0627\u062d\u0629 "
#                 f"{chosen['average_area']:.1f} \u0645\u00b2 \u0648\u0625\u0637\u0644\u0627\u0644\u0627\u062a "
#                 f"\u0627\u0644\u0628\u062d\u0631 \u0627\u0644\u0645\u0633\u062c\u0644\u0629 \u0641\u064a "
#                 f"{chosen['sea_count']} \u0645\u0646 {chosen['room_count']} \u0646\u0648\u0639 \u063a\u0631\u0641\u0629. "
#                 "\u0628\u064a\u0627\u0646\u0627\u062a \u0627\u0644\u0646\u0638\u0627\u0641\u0629 \u063a\u064a\u0631 "
#                 "\u0645\u0633\u062c\u0644\u0629\u060c \u0644\u0630\u0644\u0643 \u0644\u0645 \u0623\u062f\u062e\u0644\u0647\u0627 "
#                 "\u0641\u064a \u0627\u0644\u0645\u0642\u0627\u0631\u0646\u0629."
#             )
#         return (
#             f"I recommended {chosen['hotel'].name} because its recorded room data gives a stronger balance: "
#             f"{area} and {sea}. Cleanliness data is not recorded, so I did not use it."
#         )

#     def metrics_text(row):
#         area_text = (
#             f"{row['average_area']:.1f} m² average"
#             if row["average_area"] is not None else "room area not recorded"
#         )
#         if row["areas"]:
#             area_text += f" (range {min(row['areas']):g}–{max(row['areas']):g} m²)"
#         sea_text = f"{row['sea_count']}/{row['room_count']} room types with a recorded sea view"
#         return area_text, sea_text

#     if language == "Arabic":
#         lines = [
#             f"حسب بيانات الغرف المسجلة، أرشح {chosen['hotel'].name} كأفضل توازن بين المساحة والإطلالة البحرية.",
#         ]
#         for index, row in enumerate(metrics, 1):
#             area_text, sea_text = metrics_text(row)
#             lines.append(f"{index}. {row['hotel'].name}: متوسط المساحة {area_text}؛ والإطلالة البحرية مسجلة في {row['sea_count']} من {row['room_count']} أنواع الغرف.")
#         lines.append("بيانات النظافة غير مسجلة في قاعدة البيانات، لذلك لم أستخدمها في الترشيح.")
#         return "\n".join(lines)

#     lines = [
#         f"Based on the registered room data, {chosen['hotel'].name} is the strongest balance of room size and sea views.",
#     ]
#     for index, row in enumerate(metrics, 1):
#         area_text, sea_text = metrics_text(row)
#         lines.append(f"{index}. {row['hotel'].name}: {area_text}; sea views are recorded for {row['sea_count']} of {row['room_count']} room types.")
#     lines.append("Cleanliness scores are not recorded, so they are not included in this ranking.")
#     return "\n".join(lines)


# async def generate_promotion_reply(
#     db: Session,
#     hotel,
#     message: str,
#     language: str,
#     conversation_context: list[dict] | None = None,
# ) -> str:
#     promotions = get_hotel_promotions(db=db, hotel_id=hotel.id)
#     if promotions:
#         fallback = "Current applicable offers:\n" + "\n".join(
#             f"- {item['name']}: {item['discount_value']} {item['discount_type'].lower()}"
#             for item in promotions
#         )
#     else:
#         fallback = (
#             "I couldn't confirm an active offer for this hotel right now."
#             if language != "Arabic"
#             else "لم أتمكن من تأكيد عرض ساري لهذا الفندق حاليًا."
#         )
#     return await try_generate_grounded_reply(
#         fallback_reply=fallback,
#         customer_message=message,
#         language=language,
#         conversation_context=conversation_context,
#         hotel=hotel,
#         additional_data={
#             "answer_type": "promotions",
#             "promotions": promotions,
#             "promotions_checked": True,
#         },
#     )

# # =========================================================
# # 15. Booking context and missing information
# # =========================================================





# def get_referenced_room_ids(
#     db: Session,
#     hotel_id: int,
#     conversation_context: list[dict] | None,
# ) -> list[int] | None:
#     """Resolve ordinal room references against this hotel's current catalog.

#     Customer wording supplies the reference; room identity and ordering always
#     come from the active PostgreSQL catalog for the selected property.
#     """
#     reference = None
#     for item in reversed(conversation_context or []):
#         if item.get("sender_type") != "CUSTOMER":
#             continue
#         text = normalize_text(item.get("content", ""))
#         if re.search(r"\b(?:first|1st)\s+(?:two|2)\b|\b(?:both|the two)\s+rooms?\b", text):
#             reference = 2
#             break
#         if re.search(r"\b(?:first|1st)\s+room\b", text):
#             reference = 1
#             break
#         if re.search(r"\b(?:second|2nd)\s+room\b", text):
#             reference = 2
#             break
#         if re.search(r"\b(?:third|3rd)\s+room\b", text):
#             reference = 3
#             break

#     if reference is None:
#         return None
#     rooms = get_room_types_by_hotel(db=db, hotel_id=hotel_id)
#     return [room.id for room in rooms[:reference]]


# def get_named_room_ids(db: Session, hotel_id: int, message: str) -> list[int] | None:
#     """Resolve room mentions conservatively against this hotel's active catalog."""
#     rooms = get_room_types_by_hotel(db=db, hotel_id=hotel_id)
#     matches, _status, _label = resolve_named_room_types(message, rooms)
#     return matches or None


# def _room_search_aliases(room) -> list[str]:
#     aliases = [room.name, getattr(room, "name_ar", None)]
#     normalized_name = normalize_text(room.name)
#     normalized_category = normalize_text(getattr(room, "room_category", ""))
#     if _is_duplex_room(room):
#         aliases.extend(DUPLEX_ALIASES)
#     # Individual descriptive tokens support partial room references; generic
#     # accommodation/category terms are omitted to prevent broad false matches.
#     generic = {
#         "room", "rooms", "suite", "suites", "villa", "family",
#         "premium", "superior", "junior", "bedroom", "view", "sea", "garden",
#         "pool", "resort", "standard", "classic", "king", "twin",
#     }
#     aliases.extend(
#         token for token in normalized_name.split()
#         if len(token) >= 5 and token not in generic
#     )
#     return [alias for alias in aliases if alias]


# def _is_duplex_room(room) -> bool:
#     if "duplex" in normalize_text(getattr(room, "name", "")):
#         return True
#     if normalize_text(getattr(room, "room_category", "")) == "duplex":
#         return True
#     return match_aliases(getattr(room, "name_ar", "") or "", DUPLEX_ALIASES).status == "matched"


# def resolve_named_room_types(message: str, rooms: list) -> tuple[list[int], str, str | None]:
#     """Return (room ids, status, requested concept) without guessing records."""
#     normalized_message = normalize_text(message)
#     # Arabic conjunctions are commonly attached to the following English name
#     # ("وDeluxe Suite"). Separate script boundaries before exact matching so
#     # the second entity in a comparison is not silently dropped.
#     normalized_message = re.sub(r"(?<=[\u0600-\u06ff])(?=[A-Za-z0-9])|(?<=[A-Za-z0-9])(?=[\u0600-\u06ff])", " ", normalized_message)

#     # A complete stored name is decisive. Multiple complete names are allowed
#     # for a comparison; partial and fuzzy matches are evaluated afterwards.
#     exact_ids = [
#         room.id for room in rooms
#         if any(
#             normalize_text(alias)
#             and f" {normalize_text(alias)} " in f" {normalized_message} "
#             for alias in (room.name, getattr(room, "name_ar", None))
#             if alias
#         )
#     ]
#     if exact_ids:
#         return list(dict.fromkeys(exact_ids)), "matched", None

#     duplex = match_aliases(message, DUPLEX_ALIASES)
#     if duplex.status in {"matched", "clarify"}:
#         matches = [
#             room.id for room in rooms
#             if _is_duplex_room(room)
#         ]
#         if duplex.status == "clarify":
#             return [], "clarify", "Duplex"
#         if matches:
#             return matches, "matched", "Duplex"
#         return [], "missing", "Duplex"

#     ranked = rank_entities(
#         message,
#         [(str(room.id), _room_search_aliases(room)) for room in rooms],
#     )
#     if ranked.status == "matched" and ranked.candidate:
#         return [int(ranked.candidate)], "matched", None
#     if ranked.status == "clarify":
#         return [], "clarify", ranked.candidate
#     return [], "none", None




# # =========================================================
# # 16. Price formatting and search result fallbacks
# # =========================================================

# def format_egp(
#     value: Any,
# ) -> str:

#     amount = Decimal(str(value))

#     return f"{amount:,.2f} EGP"




# def generate_base_price_reply(db: Session, hotel, message: str, language: str, conversation_id: str) -> str:
#     """Answer from a persisted room base price, independent of stay dates."""
#     rooms = get_room_types_by_hotel(db, hotel.id)
#     if not rooms:
#         return "\u0644\u0645 \u0623\u062c\u062f \u0623\u0646\u0648\u0627\u0639 \u063a\u0631\u0641 \u0645\u0633\u062c\u0644\u0629 \u0644\u0647\u0630\u0627 \u0627\u0644\u0641\u0646\u062f\u0642." if language == "Arabic" else "I couldn't find any listed room types at this hotel."
#     named_ids, status, concept = resolve_named_room_types(message, rooms)
#     bedroom_count_filter = requested_bedroom_count(message)
#     if status == "missing" and concept == "Duplex":
#         return "\u0644\u0645 \u0623\u062c\u062f \u063a\u0631\u0641\u0629 Duplex \u0645\u0633\u062c\u0644\u0629 \u0641\u064a \u0647\u0630\u0627 \u0627\u0644\u0641\u0646\u062f\u0642." if language == "Arabic" else "I couldn't find a Duplex room in this hotel's records."
#     if status == "clarify" and bedroom_count_filter is None:
#         return "\u0647\u0644 \u064a\u0645\u0643\u0646\u0643 \u062a\u0648\u0636\u064a\u062d \u0627\u0633\u0645 \u0627\u0644\u063a\u0631\u0641\u0629 \u0627\u0644\u062a\u064a \u062a\u0642\u0635\u062f\u0647\u0627\u061f" if language == "Arabic" else "Which room did you mean?"
#     if bedroom_count_filter is None and not named_ids and message_mentions_specific_room_name(message):
#         return room_name_clarification_reply(language)

#     context = get_booking_context(db, conversation_id) if conversation_id else {}
#     text = normalize_text(message)
#     asks_all = bool(re.search(r"\b(?:all|every|each)\b|\u0643\u0644|\u062c\u0645\u064a\u0639|\u0627\u0644\u063a\u0631\u0641|\u0627\u0646\u0648\u0627\u0639 \u0627\u0644\u063a\u0631\u0641", text))
#     if bedroom_count_filter is not None:
#         selected = [
#             room for room in rooms
#             if room.bedroom_count == bedroom_count_filter
#         ]
#     elif named_ids:
#         selected = [room for room in rooms if room.id in set(named_ids)]
#     elif not asks_all and context.get("current_room_type_id"):
#         selected = [room for room in rooms if room.id == int(context["current_room_type_id"])]
#     elif not asks_all and context.get("last_room_type_ids"):
#         ids = set(context["last_room_type_ids"])
#         singular_reference = bool(re.search(r"\b(?:it|its|that|this|that one)\b|\u0633\u0639\u0631\u0647\u0627|\u0633\u0639\u0631\u0647|\u062f\u064a|\u062f\u0647|\u0647\u064a", text))
#         if len(ids) > 1 and singular_reference:
#             return room_name_clarification_reply(language)
#         selected = [room for room in rooms if room.id in ids]
#     else:
#         selected = rooms

#     if conversation_id:
#         update_booking_context(db, conversation_id, {
#             "last_room_type_ids": [room.id for room in selected],
#             "current_room_type_id": selected[0].id if len(selected) == 1 else None,
#             "current_topic": "price",
#             "requested_language": language,
#         })
#     if bedroom_count_filter is not None:
#         if not selected:
#             return (
#                 f"لا توجد غرف مسجلة تحتوي على {bedroom_count_filter} غرفة نوم في هذا الفرع."
#                 if language == "Arabic" else
#                 f"No room types with {bedroom_count_filter} bedrooms are registered at this branch."
#             )
#         return format_filtered_room_prices(db, selected, language)
#     prices = format_room_base_prices(db, selected, language)
#     if is_room_price_rationale_request(message) and len(selected) > 1:
#         return format_room_price_rationale(selected, prices, language)
#     arabic = language == "Arabic"
#     lines = [
#         (f"\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a\u0629 \u0627\u0644\u0645\u0633\u062c\u0644\u0629 \u0641\u064a {get_hotel_display_name(hotel, language)} (EGP):" if arabic
#          else f"Stored room base prices at {getattr(hotel, 'name', 'this hotel')} (EGP):")
#     ]
#     for room in selected:
#         name = (getattr(room, "name_ar", None) or room.name) if arabic else room.name
#         price = prices.get(room.id)
#         value = format_egp(price) if price is not None else ("\u063a\u064a\u0631 \u0645\u062a\u0648\u0641\u0631 \u062d\u0627\u0644\u064a\u064b\u0627" if arabic else "Not currently available")
#         marker = (" - SAMPLE: \u0633\u0639\u0631 \u062a\u062c\u0631\u064a\u0628\u064a \u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a \u0648\u063a\u064a\u0631 \u0631\u0633\u0645\u064a" if arabic else " - SAMPLE: indicative, experimental estimate, not official") if getattr(room, "base_price_data_status", None) == "SAMPLE" else ""
#         lines.append(f"{name}: {value}{marker}")
#     lines.append("\u0627\u0644\u0633\u0639\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a \u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a \u0648\u062a\u062c\u0631\u064a\u0628\u064a \u0648\u063a\u064a\u0631 \u0631\u0633\u0645\u064a\u060c \u0648\u0642\u062f \u064a\u062a\u063a\u064a\u0631 \u062d\u0633\u0628 \u0627\u0644\u0639\u0631\u0648\u0636 \u0648\u0627\u0644\u062e\u0635\u0648\u0645 \u0648\u0627\u0644\u0645\u0648\u0633\u0645 \u0648\u0633\u064a\u0627\u0633\u0627\u062a \u0627\u0644\u0641\u0646\u062f\u0642." if arabic else "Base prices are indicative experimental estimates, not official rates, and may change with offers, discounts, season, and hotel policies.")
#     return "\n".join(lines)



# # =========================================================
# # 17. Actual price and availability search
# # =========================================================





# # =========================================================
# # 18. Main message processing
# # =========================================================

# async def process_customer_message(
#     db: Session,
#     message: str,
#     conversation_id: str | None = None,
# ):
#     started = perf_counter()

#     if not message or not message.strip():
#         raise ValueError("Message cannot be empty.")

#     # Keep the customer's submitted text intact; matching routines normalize a
#     # private copy and should never rewrite stored/displayed conversation text.

#     conversation = get_or_create_conversation(
#         db=db,
#         conversation_id=conversation_id,
#     )

#     customer_message = save_message(
#         db=db,
#         conversation=conversation,
#         sender_type="CUSTOMER",
#         content=message,
#     )

#     conversation_context = get_previous_conversation_context(
#         db=db,
#         conversation_id=conversation.id,
#         current_message_id=customer_message.id,
#     )

#     standalone_greeting = is_standalone_greeting(message)

#     room_confirmation_followup = is_room_confirmation_followup(message, conversation_context)
#     turn_booking_context = get_booking_context(db, conversation.conversation_id)
#     pending_intent = turn_booking_context.get("pending_intent")
#     pending_message = str(turn_booking_context.get("pending_message") or "").strip()
#     contextual_short_count = (
#         is_short_room_count_followup(message, conversation_context)
#         and (
#             turn_booking_context.get("current_hotel_id") is not None
#             or turn_booking_context.get("current_city_id") is not None
#             or bool(turn_booking_context.get("last_room_type_ids"))
#         )
#     )
#     room_count_followup = is_room_count_request(message) or contextual_short_count
#     room_catalog_followup = is_room_catalog_followup(message, conversation_context)
#     prior_customer_message = next(
#         (item.get("content", "") for item in reversed(conversation_context or [])
#          if item.get("sender_type") == "CUSTOMER"),
#         "",
#     )
#     explicit_city_for_turn = find_city_in_message(db, message)
#     city_price_followup = bool(
#         explicit_city_for_turn is not None
#         and turn_booking_context.get("current_topic") in {"price", "price_comparison"}
#         and len(normalize_text(message).split()) <= 8
#         and not is_room_comparison_request(message, conversation_context)
#         and not re.search(r"\b(?:best|recommend|cleanliness|clean|compare|features?|amenities?)\b|\u0627\u0641\u0636\u0644|\u0627\u062d\u0633\u0646|\u0646\u0638\u0627\u0641\u0629|\u0642\u0627\u0631\u0646", normalize_text(message))
#     )
#     city_room_count_followup = bool(
#         explicit_city_for_turn is not None
#         and is_room_count_request(prior_customer_message)
#         and len(normalize_text(message).split()) <= 5
#         and not message_mentions_room_type(message)
#     )
#     city_room_task_followup = bool(
#         explicit_city_for_turn is not None
#         and len(normalize_text(message).split()) <= 6
#         and (
#             is_room_count_request(prior_customer_message)
#             or is_room_feature_listing_request(prior_customer_message)
#             or is_room_comparison_request(prior_customer_message, conversation_context[:-1])
#             or is_room_catalog_followup(prior_customer_message, conversation_context[:-1])
#             or message_mentions_room_type(prior_customer_message)
#         )
#     )
#     room_query_message = (
#         prior_customer_message
#         if city_room_task_followup and not city_room_count_followup
#         else message
#     )
#     if (
#         city_room_task_followup
#         and not message_mentions_room_type(message)
#         and is_room_feature_listing_request(prior_customer_message)
#     ):
#         # A short city switch inherits the previous all-room feature task, but
#         # starts with the new city's complete room set rather than old room IDs.
#         room_query_message = f"{prior_customer_message} all room types in this city"
#     combined_room_price_request = is_room_price_comparison_request(message)
#     classify_started = perf_counter()
#     classification = await classify_customer_message(
#         message=message,
#         conversation_context=conversation_context,
#     )
#     logger.info("chat_classification_complete duration_ms=%.1f", (perf_counter() - classify_started) * 1000)

#     # A recommendation reason is a continuation of the saved ranking task.
#     # A fresh best-property request should reach the same data-backed route
#     # even when the intent classifier labels the short wording as unclear.
#     recommendation_context = turn_booking_context.get("current_topic") == "hotel_recommendation"
#     if is_hotel_recommendation_request(message) or (
#         recommendation_context and is_recommendation_reason_followup(message)
#     ):
#         classification["intent"] = "HOTEL_GENERAL_INQUIRY"
#         classification["category"] = "HOTEL"
#         classification["hotel_reference"] = "NONE"

#     # Ordinal branch references follow a city-wide room/count/recommendation
#     # answer. Resolve only against the ordered property IDs saved for that turn.
#     ordinal = re.search(
#         r"\b(first|1st|second|2nd|third|3rd|fourth|4th)\s+(?:hotel|property|branch)\b|"
#         r"\u0627\u0644(?:\u0641\u0646\u062f\u0642|\u0641\u0631\u0639)\s+(\u0627\u0644\u0623\u0648\u0644|\u0627\u0644\u062b\u0627\u0646\u064a|\u0627\u0644\u062b\u0627\u0644\u062b|\u0627\u0644\u0631\u0627\u0628\u0639)",
#         normalize_text(message),
#     )
#     selected_city_hotel = None
#     if ordinal and turn_booking_context.get("last_hotel_ids"):
#         word = (ordinal.group(1) or ordinal.group(2) or "").casefold()
#         index = ({"first": 0, "1st": 0, "second": 1, "2nd": 1,
#                   "third": 2, "3rd": 2, "fourth": 3, "4th": 3,
#                   "\u0627\u0644\u0623\u0648\u0644": 0, "\u0627\u0644\u062b\u0627\u0646\u064a": 1,
#                   "\u0627\u0644\u062b\u0627\u0644\u062b": 2, "\u0627\u0644\u0631\u0627\u0628\u0639": 3}.get(word))
#         ids = turn_booking_context.get("last_hotel_ids") or []
#         if index is not None and index < len(ids):
#             selected_city_hotel = get_hotel_by_id(db, int(ids[index]))
#             if selected_city_hotel:
#                 classification["category"] = "HOTEL"
#                 if turn_booking_context.get("current_topic") in {"room_catalog", "room_count"}:
#                     classification["intent"] = "HOTEL_ROOM_INQUIRY"
#                     classification["hotel_reference"] = "CURRENT"

#     # A short, explicit city change after a price answer carries the price
#     # task to the new property while replacing only the city/branch scope.
#     if city_price_followup:
#         classification["intent"] = "HOTEL_PRICE_INQUIRY"
#         classification["category"] = "HOTEL"
#         classification["hotel_reference"] = "CURRENT"

#     # A branch clarification is a continuation of the customer's original
#     # request. If the customer supplies a city/branch and room after we asked
#     # them to choose, retain the pending task even if the classifier reads the
#     # short answer as a new general or room question.
#     pending_branch_followup = bool(
#         pending_intent in HOTEL_INTENTS
#         and pending_message
#         and (explicit_city_for_turn is not None or find_hotel_in_message(db, message) is not None)
#     )
#     if pending_branch_followup and (
#         classification.get("intent") not in {"HOTEL_PRICE_INQUIRY", "HOTEL_AVAILABILITY_INQUIRY"}
#         or message_mentions_room_type(message)
#     ):
#         classification["intent"] = pending_intent
#         classification["category"] = "HOTEL"
#         classification["hotel_reference"] = "CURRENT"

#     intent = classification["intent"]
#     category = classification["category"]
#     language = classification["language"]
#     # The latest message always controls output language. Use script detection
#     # for Arabic and English for every other script, independently of the
#     # classifier's prior-turn context or language label.
#     language = "Arabic" if re.search(r"[\u0600-\u06ff]", message) else "English"
#     hotel_reference = classification["hotel_reference"]

#     # -----------------------------------------------------
#     # 1. Out-of-scope requests
#     # -----------------------------------------------------

#     if standalone_greeting:
#         reply = await try_generate_grounded_reply(
#             fallback_reply=("أهلًا! كيف أقدر أساعدك في معلومات الفنادق؟" if language == "Arabic"
#                             else "Hello! What hotel information can I help you with?"),
#             customer_message=message,
#             language=language,
#             # A greeting is a fresh conversational act, not a follow-up to the
#             # last hotel query. Do not let old branch or room details steer it.
#             conversation_context=[],
#             booking_context={},
#             hotel=None,
#             additional_data={"response_type": "greeting"},
#         )

#     elif category == "OUT_OF_SCOPE":

#         reply = await try_generate_grounded_reply(
#             fallback_reply=generate_guard_reply(intent, language),
#             customer_message=message,
#             language=language,
#             conversation_context=conversation_context,
#             additional_data={"response_type": "out_of_scope_redirect"},
#         )

#     # -----------------------------------------------------
#     # 2. Unclear requests
#     # -----------------------------------------------------

#     elif category == "UNCLEAR" or intent == "UNCLEAR_INTENT":

#         reply = await try_generate_grounded_reply(
#             fallback_reply=generate_guard_reply("UNCLEAR_INTENT", language),
#             customer_message=message,
#             language=language,
#             conversation_context=conversation_context,
#             additional_data={"response_type": "clarification"},
#         )

#     # -----------------------------------------------------
#     # 3. Unsupported categories or intents
#     # -----------------------------------------------------

#     elif category != "HOTEL" or intent not in HOTEL_INTENTS:

#         reply = await try_generate_grounded_reply(
#             fallback_reply=generate_guard_reply("UNCLEAR_INTENT", language),
#             customer_message=message,
#             language=language,
#             conversation_context=conversation_context,
#             additional_data={"response_type": "clarification"},
#         )

#     # -----------------------------------------------------
#     # 4. Hotel-related requests
#     # -----------------------------------------------------

#     else:

#         # Detect brand in current message.
#         brand_name = find_brand_in_message(
#             db=db,
#             message=message,
#         )

#         if classification.get("intent") == "HOTEL_BRANCH_LIST":
#             brand_filter = None
#             if not brand_name:
#                 current_hotel_id = turn_booking_context.get("current_hotel_id")
#                 if current_hotel_id:
#                     current_hotel = get_hotel_by_id(db, int(current_hotel_id))
#                     brand_filter = current_hotel.brand.name if current_hotel and current_hotel.brand else None
#             reply = await generate_hotel_list_reply(
#                 db=db,
#                 language=language,
#                 message=message,
#                 conversation_context=conversation_context,
#                 brand_filter=brand_filter,
#             )

#         # Explicit request for another unnamed hotel.
#         elif (
#             hotel_reference == "OTHER_UNSPECIFIED"
#             and brand_name is None
#         ):

#             update_booking_context(
#                 db=db,
#                 conversation_id=conversation.conversation_id,
#                 updates={"current_hotel_id": None},
#             )

#             reply = await try_generate_grounded_reply(
#                 fallback_reply=generate_unidentified_other_hotel_reply(language),
#                 customer_message=message,
#                 language=language,
#                 conversation_context=conversation_context,
#                 additional_data={"response_type": "branch_clarification"},
#             )

#         else:

#             # -------------------------------------------------
#             # 4.1 Find hotel explicitly mentioned in message
#             # -------------------------------------------------

#             requested_city_matches = []
#             hotel = find_hotel_in_message(
#                 db=db,
#                 message=message,
#             )
#             if hotel is None and selected_city_hotel is not None:
#                 hotel = selected_city_hotel
#             hotel_match_clarification = (
#                 get_hotel_match_clarification(db, message)
#                 if hotel is None
#                 else []
#             )

#             # An explicit city in the current message is a new location scope.
#             # Resolve it before recovering an old hotel from conversation history;
#             # otherwise a short follow-up such as “طب وشرم” can inherit a stale
#             # property (for example, Alamein) from earlier turns.
#             explicitly_mentioned_city = find_city_in_message(db, message)
#             if explicitly_mentioned_city is not None:
#                 city_candidates = get_hotels_by_city(
#                     db=db,
#                     city_id=explicitly_mentioned_city.id,
#                 )
#                 if city_candidates:
#                     requested_city_matches = list(city_candidates)
#                     if is_hotel_recommendation_request(message):
#                         normalized_request = normalize_text(message)
#                         explicitly_named_property = any(
#                             normalize_text(candidate.name) in normalized_request
#                             for candidate in city_candidates
#                         )
#                         if not explicitly_named_property:
#                             hotel = None
#                     # A city name should outrank a fuzzy property-name guess.
#                     if hotel is not None and hotel.city_id != explicitly_mentioned_city.id:
#                         hotel = None
#                     if len(requested_city_matches) == 1:
#                         hotel = requested_city_matches[0]
#                         hotel_match_clarification = []
#                     elif hotel_match_clarification and any(
#                         candidate.city_id != explicitly_mentioned_city.id
#                         for candidate in hotel_match_clarification
#                     ):
#                         hotel_match_clarification = []

#             # A customer may identify a unique property by its city alone,
#             # including an Arabic city name (for example, “the Alexandria branch”).
#             if hotel is None and not requested_city_matches and not hotel_match_clarification:
#                 requested_city_matches = [
#                     candidate
#                     for candidate in get_all_hotels(db=db)
#                     if hotel_city_is_mentioned(candidate, normalize_text(message))
#                 ]
#                 if len(requested_city_matches) == 1:
#                     hotel = requested_city_matches[0]

#             # A city-wide count leaves the conversation scoped to that city,
#             # not to whichever hotel happened to be mentioned earlier.
#             if hotel is None and not requested_city_matches and not hotel_match_clarification:
#                 saved_context = get_booking_context(
#                     db=db,
#                     conversation_id=conversation.conversation_id,
#                 )
#                 if (
#                     (saved_context.get("current_hotel_id") is None
#                      or (saved_context.get("current_topic") == "hotel_recommendation"
#                          and is_recommendation_reason_followup(message)))
#                     and saved_context.get("current_city_id") is not None
#             and saved_context.get("current_topic") in {"room_count", "room_catalog", "room", "hotel_recommendation"}
#                 ):
#                     requested_city_matches = get_hotels_by_city(
#                         db=db,
#                         city_id=int(saved_context["current_city_id"]),
#                     )

#             # -------------------------------------------------
#             # 4.2 If the user explicitly refers to current hotel,
#             #     recover the previously selected branch.
#             # -------------------------------------------------

#             if (
#                 hotel is None
#                 and hotel_reference == "CURRENT"
#                 and not requested_city_matches
#             ):
#                 current_context = get_booking_context(
#                     db=db,
#                     conversation_id=conversation.conversation_id,
#                 )
#                 current_hotel_id = current_context.get("current_hotel_id")
#                 city_matches = []
#                 if current_hotel_id is not None:
#                     active_hotel = get_hotel_by_id(
#                         db=db,
#                         hotel_id=int(current_hotel_id),
#                     )
#                     if active_hotel is not None and active_hotel.brand:
#                         city_matches = get_brand_hotels_in_message_city(
#                             db=db,
#                             brand_name=active_hotel.brand.name,
#                             message=message,
#                         )
#                         if len(city_matches) == 1:
#                             hotel = city_matches[0]
#                         elif not city_matches:
#                             hotel = active_hotel
#                 if hotel is None and not city_matches:
#                     hotel = find_hotel_in_conversation(
#                         db=db,
#                         conversation_id=conversation.id,
#                     )

#             # -------------------------------------------------
#             # 4.3 Recover previous brand for follow-up messages.
#             #     Examples:
#             #     "What rooms are available?"
#             #     "What are the prices?"
#             #     "What facilities does the hotel have?"
#             # -------------------------------------------------

#             previous_brand = None

#             if hotel is None and brand_name is None and not requested_city_matches:

#                 previous_brand = find_brand_in_conversation(
#                     db=db,
#                     conversation_id=conversation.id,
#                 ) or turn_booking_context.get("pending_brand_name")

#                 if previous_brand:
#                     brand_name = previous_brand

#             # -------------------------------------------------
#             # 4.4 Recover previous branch for follow-up messages.
#             #     A previous explicit branch takes priority over
#             #     a brand-only context.
#             # -------------------------------------------------

#             if hotel is None and brand_name is not None:

#                 previous_hotel = find_hotel_in_conversation(
#                     db=db,
#                     conversation_id=conversation.id,
#                 )

#                 if (
#                     previous_hotel is not None
#                     and previous_hotel.brand
#                     and normalize_text(previous_hotel.brand.name)
#                     == normalize_text(brand_name)
#                 ):

#                     hotel = previous_hotel

#             # -------------------------------------------------
#             # 4.5 Find branches matching brand and current city
#             # -------------------------------------------------

#             city_branch_matches = list(requested_city_matches)

#             if hotel is None and brand_name is not None and not city_branch_matches:

#                 city_branch_matches = get_brand_hotels_in_message_city(
#                     db=db,
#                     brand_name=brand_name,
#                     message=message,
#                 )

#                 if len(city_branch_matches) == 1:
#                     hotel = city_branch_matches[0]

#             if hotel is not None:
#                 state = get_booking_context(
#                     db=db,
#                     conversation_id=conversation.conversation_id,
#                 )
#                 if state.get("current_hotel_id") != hotel.id:
#                     update_booking_context(
#                         db=db,
#                         conversation_id=conversation.conversation_id,
#                         updates={
#                             "current_hotel_id": hotel.id,
#                             "current_city_id": None,
#                             "last_room_type_ids": None,
#                             "pending_intent": None,
#                             "pending_message": None,
#                             "pending_brand_name": None,
#                         },
#                     )
#                 elif pending_branch_followup:
#                     update_booking_context(db, conversation.conversation_id, {
#                         "pending_intent": None,
#                         "pending_message": None,
#                         "pending_brand_name": None,
#                     })

#             # -------------------------------------------------
#             # 4.6 Multiple branches in the requested city
#             # -------------------------------------------------

#             if (
#                 hotel_match_clarification
#             ):
#                 update_booking_context(db, conversation.conversation_id, {
#                     "pending_intent": pending_intent or intent,
#                     "pending_message": pending_message or message,
#                     "pending_brand_name": turn_booking_context.get("pending_brand_name") or brand_name or previous_brand,
#                 })
#                 candidate_names = [
#                     get_hotel_display_name(candidate, language)
#                     for candidate in hotel_match_clarification
#                 ]
#                 if language == "Arabic":
#                     reply = "هل تقصد أحد هذين الفندقين؟ " + " أو ".join(candidate_names) + "؟"
#                 else:
#                     reply = "Which hotel did you mean: " + " or ".join(candidate_names) + "?"

#             elif hotel is None and (
#                 is_hotel_recommendation_request(message)
#                 or (recommendation_context and is_recommendation_reason_followup(message))
#             ):
#                 recommendation_hotels = list(city_branch_matches)
#                 if not recommendation_hotels and explicit_city_for_turn is not None:
#                     recommendation_hotels = get_hotels_by_city(db, explicit_city_for_turn.id)
#                 if not recommendation_hotels and brand_name:
#                     recommendation_hotels = get_hotels_for_brand(db, brand_name)
#                 reply = generate_hotel_recommendation_reply(
#                     db=db,
#                     hotels=recommendation_hotels,
#                     language=language,
#                     conversation_id=conversation.conversation_id,
#                     reason_followup=is_recommendation_reason_followup(message),
#                 )

#             elif (
#                 hotel is None
#                 and len(city_branch_matches) > 1
#                 and intent == "HOTEL_ROOM_INQUIRY"
#                 and not combined_room_price_request
#             ):

#                 if room_count_followup or city_room_count_followup:
#                     reply = generate_city_room_count_reply(
#                         db=db,
#                         city_hotels=city_branch_matches,
#                         language=language,
#                         conversation_id=conversation.conversation_id,
#                     )
#                 else:
#                     reply = await generate_city_room_reply(
#                         db=db,
#                         city_hotels=city_branch_matches,
#                         language=language,
#                         message=room_query_message,
#                         conversation_context=conversation_context,
#                         conversation_id=conversation.conversation_id,
#                     )

#             elif (
#                 hotel is None
#                 and len(city_branch_matches) > 1
#             ):

#                 city_name = (
#                     city_branch_matches[0].city.name
#                     if city_branch_matches[0].city
#                     else None
#                 )

#                 fallback = generate_branch_choices_reply(
#                     hotels=city_branch_matches,
#                     language=language,
#                     city_name=city_name,
#                 )

#                 update_booking_context(db, conversation.conversation_id, {
#                     "pending_intent": pending_intent or intent,
#                     "pending_message": pending_message or message,
#                     "pending_brand_name": turn_booking_context.get("pending_brand_name") or brand_name or previous_brand,
#                 })

#                 if combined_room_price_request or is_room_comparison_request(message, conversation_context):
#                     reply = fallback
#                 else:
#                     reply = await try_generate_grounded_reply(
#                         fallback_reply=fallback,
#                         customer_message=message,
#                         language=language,
#                         conversation_context=conversation_context,
#                         additional_data={
#                             "matching_branches": serialize_branch_list(
#                                 city_branch_matches
#                             ),
#                             "customer_must_select_branch": True,
#                         },
#                     )

#             # -------------------------------------------------
#             # 4.7 Brand known, but no specific branch selected
#             # -------------------------------------------------

#             elif (
#                 hotel is None
#                 and brand_name is not None
#             ):

#                 update_booking_context(db, conversation.conversation_id, {
#                     "pending_intent": pending_intent or intent,
#                     "pending_message": pending_message or message,
#                     "pending_brand_name": turn_booking_context.get("pending_brand_name") or brand_name,
#                 })

#                 reply = await generate_brand_hotels_reply(
#                     db=db,
#                     brand_name=brand_name,
#                     language=language,
#                     message=message,
#                     conversation_context=conversation_context,
#                 )

#             # -------------------------------------------------
#             # 4.8 General hotel inquiry
#             # -------------------------------------------------

#             elif (
#                 hotel is None
#                 and brand_name is None
#                 and intent in {
#                     "HOTEL_GENERAL_INQUIRY",
#                     "HOTEL_LOCATION_INQUIRY",
#                 }
#             ):

#                 reply = await generate_hotel_list_reply(
#                     db=db,
#                     language=language,
#                     message=message,
#                     conversation_context=conversation_context,
#                 )

#             # -------------------------------------------------
#             # 4.9 No hotel identified
#             # -------------------------------------------------

#             elif hotel is None:
#                 if combined_room_price_request:
#                     reply = generate_missing_hotel_reply(language)
#                 else:
#                     reply = await try_generate_grounded_reply(
#                         fallback_reply=generate_missing_hotel_reply(language),
#                         customer_message=message,
#                         language=language,
#                         conversation_context=conversation_context,
#                         additional_data={"response_type": "hotel_clarification"},
#                     )

#             # -------------------------------------------------
#             # 4.10 Hotel identified: answer request
#             # -------------------------------------------------

#             elif (
#                 is_hotel_recommendation_request(message)
#                 and explicit_city_for_turn is not None
#                 and not any(
#                     normalize_text(candidate.name) in normalize_text(message)
#                     for candidate in get_hotels_by_city(db, explicit_city_for_turn.id)
#                 )
#             ):
#                 properties = city_branch_matches or get_hotels_by_city(db, explicit_city_for_turn.id)
#                 if brand_name:
#                     properties = [candidate for candidate in properties
#                                   if candidate.brand and normalize_text(candidate.brand.name) == normalize_text(brand_name)]
#                 reply = generate_hotel_recommendation_reply(
#                     db=db,
#                     hotels=properties,
#                     language=language,
#                     conversation_id=conversation.conversation_id,
#                 )

#             elif intent == "HOTEL_FACILITY_INQUIRY":

#                 reply = await generate_facility_reply(
#                     db=db,
#                     message=message,
#                     language=language,
#                     hotel_name=hotel.name,
#                     display_hotel_name=get_hotel_display_name(
#                         hotel,
#                         language,
#                     ),
#                     conversation_context=conversation_context,
#                 )

#             elif intent == "HOTEL_PROMOTION_INQUIRY":

#                 reply = await generate_promotion_reply(
#                     db=db,
#                     hotel=hotel,
#                     message=message,
#                     language=language,
#                     conversation_context=conversation_context,
#                 )

#             elif intent in {"HOTEL_ROOM_INQUIRY", "HOTEL_MEAL_INQUIRY"}:
#                 if intent == "HOTEL_MEAL_INQUIRY" or is_meal_information_request(message):
#                     meal_plan_facts = get_meal_plan_facts(db, hotel)
#                     reply = await try_generate_grounded_reply(
#                         fallback_reply=generate_meal_information_reply(db, hotel, language),
#                         customer_message=message,
#                         language=language,
#                         conversation_context=conversation_context,
#                         hotel=hotel,
#                         additional_data={
#                             "response_type": "meal_information",
#                             "meal_plans": meal_plan_facts,
#                         },
#                     )
#                 elif room_confirmation_followup:
#                     rooms = get_room_types_by_hotel(db, hotel.id)
#                     update_booking_context(db, conversation.conversation_id, {
#                         "last_room_type_ids": [room.id for room in rooms],
#                         "current_room_type_id": None,
#                         "current_topic": "room_catalog",
#                         "requested_language": language,
#                     })
#                     reply = format_room_catalog_reply(rooms, hotel, language)
#                 elif combined_room_price_request:
#                     reply = build_room_price_comparison_reply(
#                         db=db,
#                         hotel=hotel,
#                         language=language,
#                         conversation_id=conversation.conversation_id,
#                         message=message,
#                     )
#                 else:
#                     reply = await generate_room_reply(
#                         db=db,
#                         hotel=hotel,
#                         language=language,
#                         message=(
#                             f"{message} {pending_message}"
#                             if pending_branch_followup and pending_message else room_query_message
#                         ),
#                         conversation_context=conversation_context,
#                         conversation_id=conversation.conversation_id,
#                     )

#             elif intent in {
#                 "HOTEL_PRICE_INQUIRY",
#                 "HOTEL_AVAILABILITY_INQUIRY",
#             }:
#                 resumed_message = f"{message} {pending_message}" if pending_branch_followup and pending_message else message
#                 if intent == "HOTEL_PRICE_INQUIRY":
#                     reply = generate_base_price_reply(
#                         db=db,
#                         hotel=hotel,
#                         message=resumed_message,
#                         language=language,
#                         conversation_id=conversation.conversation_id,
#                     )
#                 else:
#                     reply = (
#                         "لا أقدم حاليًا فحص توافر الغرف. أستطيع مساعدتك بمعلومات الفندق والغرف والأسعار الأساسية."
#                         if language == "Arabic"
#                         else "Room availability checks are not offered right now. I can help with hotel and room information and basic prices."
#                     )

#             else:

#                 reply = await generate_hotel_information_reply(
#                     db=db,
#                     message=message,
#                     language=language,
#                     intent=intent,
#                     hotel=hotel,
#                     conversation_context=conversation_context,
#                 )

#     # -----------------------------------------------------
#     # 5. Save assistant response
#     # -----------------------------------------------------

#     assistant_message = save_message(
#         db=db,
#         conversation=conversation,
#         sender_type="ASSISTANT",
#         content=reply,
#     )

#     logger.info(
#         "chat_request_complete intent=%s duration_ms=%.1f",
#         intent,
#         (perf_counter() - started) * 1000,
#     )

#     return {
#         "conversation": conversation,
#         "customer_message": customer_message,
#         "assistant_message": assistant_message,
#         "reply": reply,
#     }




import os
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
)


from app.services.booking_context_service import (
    get_booking_context,
    update_booking_context,
)

from app.services.promotion_service import get_hotel_promotions

from app.services.llm_context_service import build_customer_response_context
from app.services.rag_service import rag_answer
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
)


logger = logging.getLogger(__name__)


# =========================================================
# 1. Hotel names and aliases
# =========================================================

HOTEL_NAME_ALIASES = {
    "rixos premium seagate": [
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


HOTEL_DISPLAY_NAMES_AR = {
    "rixos montaza alexandria": "ريكسوس المنتزه الإسكندرية",
    "rixos premium alamein": "ريكسوس بريميوم العلمين الجديدة",
    "rixos premium seagate": "ريكسوس بريميوم سيجيت",
    "rixos premium magawish suites & villas": "ريكسوس بريميوم مجاويش سويتس آند فيلاس",
    "rixos premium magawish suites and villas": "ريكسوس بريميوم مجاويش سويتس آند فيلاس",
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


def is_meal_information_request(message: str) -> bool:
    text = normalize_text(message)
    return bool(re.search(
        r"نوع\s+(?:ال)?وجبات|انواع\s+(?:ال)?وجبات|خطط\s+(?:ال)?وجبات|"
        r"الوجبات\s+(?:المتاحة|الموجودة|عندكم)|(?:ايه|ما)\s+(?:هي\s+)?الوجبات|"
        r"وجبات\s+(?:الفطار|الإفطار|الغدا|الغداء|العشا|العشاء)|meal\s+plans?|types?\s+of\s+meals?|what\s+meals?",
        text,
    ))


def is_solo_room_recommendation_request(message: str) -> bool:
    text = normalize_text(message)
    asks_best = bool(re.search(r"احسن|أحسن|أفضل|افضل|أرشح|ارشح|recommend|best", text))
    asks_solo = bool(re.search(r"\b(?:alone|by myself|solo|one person|single guest)\b|لوحدي|لوحدى|شخص واحد|لوحده", text))
    return asks_best and asks_solo


def is_hotel_recommendation_request(message: str) -> bool:
    text = normalize_text(message)
    asks_room = bool(re.search(
        r"\b(?:room|rooms|suite|suites|villa|bungalow)\b|"
        r"\u063a\u0631\u0641\u0629|\u063a\u0631\u0641|\u062c\u0646\u0627\u062d|\u0641\u064a\u0644\u0627",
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
        r"(?:why|how come|why is that|why is it better|\u0644\u064a\u0647|\u0627\u0634\u0645\u0639\u0646\u0649|\u0637\u0628\s+\u0644\u064a\u0647(?:\s+\u062f\u0647\s+\u0627\u062d\u0633\u0646)?)\s*[؟?!.]*",
        text,
    ))


CITY_DISPLAY_NAMES_AR = {
    "alexandria": "الإسكندرية",
    "sharm el sheikh": "شرم الشيخ",
    "hurghada": "الغردقة",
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
    "WATER_SPORTS": "رياضات مائية",
    "CONFERENCE_FACILITIES": "قاعات مؤتمرات",
    "PARKING": "موقف سيارات",
}


FACILITY_NAMES_BY_KEY = {
    "private beach": "الشاطئ الخاص",
    "indoor pool": "حمام سباحة داخلي",
    "swimming pool": "حمام سباحة",
    "restaurant": "مطعم",
    "spa": "سبا",
    "gym": "صالة رياضية",
    "kids club": "نادي الأطفال",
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
        r"\bhow\s+many\s+rooms?\b",
        text,
    ))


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
        r"مميزات\s+(?:الغرفة|الغرف|الغرفتين|غرفتين|الاتنين|الاثنين)|مميزات\s+.*(?:غرفة|غرفتين)|"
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
        r"\b(?:both|them|those two|the two|both rooms)\b|"
        r"الاتنين|الاثنين|الأتنين|كلاهما|كلتاهما|دول|الغرفتين|غرفتين",
        text,
    ))


def is_room_explanation_followup(message: str, booking_context: dict | None) -> bool:
    room_ids = (booking_context or {}).get("last_room_type_ids") or []
    topic = str((booking_context or {}).get("current_topic") or "")
    if len(room_ids) < 2 or topic not in {"room_comparison", "room_features", "room_details"}:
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


def generate_meal_information_reply(db: Session, hotel, language: str) -> str:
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
            result.append("أمثلة استرشادية من البيانات: " + sample_items)
        result.append("خطط البيانات التجريبية استرشادية؛ الأصناف الفعلية وأي طلبات غذائية خاصة يلزم تأكيدها مع الفندق.")
        return "\n".join(result)
    labels_en = {"ROOM_ONLY": "Room only", "BREAKFAST": "Breakfast", "HALF_BOARD": "Breakfast and dinner", "FULL_BOARD": "Breakfast, lunch, and dinner", "ALL_INCLUSIVE": "All inclusive"}
    samples = next((str(value).removeprefix("Sample foods: ") for plan in unique.values()
                    for value in (plan.included_services or []) if str(value).startswith("Sample foods:")), None)
    sample_line = f"\nIndicative food examples: {samples}." if samples else ""
    return "Meal plans currently listed (indicative sample data):\n" + "\n".join(f"• {labels_en.get(code, code)}" for code in unique) + sample_line + "\nActual dishes and dietary requests should be confirmed with the hotel."


def get_meal_plan_facts(db: Session, hotel) -> list[dict[str, Any]]:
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
) -> str:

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
        import json
        sample_data_present = bool(json.loads(response_context).get("sample_data_present"))
    except Exception:
        sample_data_present = False

    if sample_data_present:
        sample_qualification = (
            "هذه التفاصيل استرشادية ويجب تأكيدها مع الفندق."
            if language == "Arabic"
            else "These indicative details should be confirmed with the hotel."
        )
        fallback_reply = f"{fallback_reply.strip()}\n\n{sample_qualification}"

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

        return reply.strip()

    except GroundedResponseValidationError as error:

        logger.warning("llm_customer_response_rejected reason=%s", error)
        logger.warning("llm_customer_response_fallback reason=validation_rejected")

        if language == "Arabic":
            notice = "تعذّر اعتماد صياغة الرد الذكي لأنها لم تجتز التحقق من المعلومات. هذه هي المعلومات المؤكدة من قاعدة بيانات الفندق:"
        else:
            notice = "The AI-generated reply did not pass factual validation. Here is the verified information available from the hotel database:"

        return fallback_reply.strip()

    except Exception:

        logger.exception(
            "Grounded LLM response generation failed. "
            "Returning an explicit degraded-mode response."
        )
        logger.warning("llm_customer_response_fallback reason=generation_failed")

        if language == "Arabic":
            notice = "خدمة صياغة الردود الذكية غير متاحة مؤقتًا. هذه هي المعلومات المؤكدة المتاحة من قاعدة بيانات الفندق:"
        else:
            notice = "My conversational response service is temporarily unavailable. Here is the verified information available from the hotel database:"
        return fallback_reply.strip()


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
            normalize_text(hotel.name),
            [],
        )

        if any(
            normalize_text(alias)
            and f" {normalize_text(alias)} " in f" {normalized_message} "
            for alias in aliases
        ):

            alias_matches.append(hotel)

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
    decision = rank_entities(
        message,
        [
            (
                str(hotel.id),
                [
                    hotel.name,
                    *HOTEL_NAME_ALIASES.get(normalize_text(hotel.name), []),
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


def get_hotel_match_clarification(db: Session, message: str) -> list:
    """Return candidate properties when fuzzy spelling is not decisive."""
    hotels = get_all_hotels(db=db)
    decision = rank_entities(
        message,
        [
            (
                str(hotel.id),
                [
                    hotel.name,
                    *HOTEL_NAME_ALIASES.get(normalize_text(hotel.name), []),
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
    if any(normalize_text(getattr(hotel, "data_status", "")) == "sample" for hotel in hotels):
        qualification = (
            "\n\nأسماء الفروع مسجلة في النظام، لكن بعض بياناتها استرشادية ويجب تأكيد التفاصيل مع الفندق."
            if language == "Arabic"
            else "\n\nBranch names are listed in the system; some details are indicative and should be confirmed with the hotel."
        )
        return fallback + qualification
    return fallback


# =========================================================
# 10. Hotel selection replies
# =========================================================

def generate_missing_hotel_reply(
    language: str,
) -> str:

    if language == "Arabic":

        return (
            "تقصد أنهي فندق من فنادق ريكسوس؟ "
            "لو تقصد الفرع اللي كنا بنتكلم عنه، وضّح لي المدينة."
        )

    return (
        "Which Rixos hotel do you mean? "
        "If you mean the branch discussed earlier, please specify the city."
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
            return f"المسجل حاليًا في قاعدة البيانات: {count} فندقًا/فرعًا في {scope}. هذه بيانات استرشادية وليست تأكيدًا رسميًا."
        return f"There are {count} hotel/branch records listed for {scope}. This is indicative database data, not official confirmation."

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
    if any(str(getattr(hotel, "data_status", "")).upper() == "SAMPLE" for hotel in hotels):
        fallback_lines.append(
            "هذه قائمة استرشادية من البيانات الحالية وليست تأكيدًا رسميًا لأسماء الفروع."
            if language == "Arabic"
            else "This is an indicative list from current records, not official confirmation of the branches."
        )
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

    if code in FACILITY_NAMES_AR:
        return FACILITY_NAMES_AR[code]

    if requested_facility:

        return FACILITY_NAMES_BY_KEY.get(
            requested_facility,
            requested_facility,
        )

    normalized_name = normalize_text(
        facility.get("name", "")
    )

    for facility_key, arabic_name in FACILITY_NAMES_BY_KEY.items():

        if normalized_name == normalize_text(facility_key):
            return arabic_name

    return "مرفق الفندق"


# =========================================================
# 12. Facility replies
# =========================================================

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

async def generate_hotel_information_reply(
    db: Session,
    message: str,
    language: str,
    intent: str,
    hotel,
    conversation_context: list[dict] | None = None,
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
    }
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

        fallback = (
            "لا تتوفر لدي حاليًا بيانات مؤكدة عن المواصلات أو خدمات الانتقال الخاصة بالفندق."
            if language == "Arabic"
            else "I do not currently have confirmed information about the hotel's transportation or transfer services."
        )

        additional_data = {
            "requested_information": "transportation",
            "verified_transportation_data_available": False,
            **hotel_content,
        }

    elif intent == "HOTEL_POLICY_INQUIRY":

        fallback = (
            "لا تتوفر لدي سياسة موثقة ومحددة للإجابة عن هذا الاستفسار حاليًا. "
            "ممكن تحدد هل تقصد تسجيل الوصول أو المغادرة أو الأطفال أو الإلغاء؟"
            if language == "Arabic"
            else "I do not currently have verified policy information for this question. "
            "Do you mean check-in, check-out, children, or cancellation?"
        )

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
        labels = (
            [("العلامة التجارية", "brand"), ("المدينة", "city"), ("العنوان", "address"),
             ("الهاتف", "phone"), ("البريد الإلكتروني", "email")]
            if language == "Arabic" else
            [("Brand", "brand"), ("City", "city"), ("Address", "address"),
             ("Phone", "phone"), ("Email", "email")]
        )
        name = hotel_info.get("name") or getattr(hotel, "name", "")
        lines = [f"{name}"]
        lines.extend(f"{label}: {hotel_info[field]}" for label, field in labels if hotel_info.get(field))
        fallback = "\n".join(lines)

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
            ("Size", "\u0627\u0644\u0645\u0633\u0627\u062d\u0629", getattr(room, "room_size_sqm", None), " m\u00b2"),
            ("Maximum occupancy", "\u0627\u0644\u0633\u0639\u0629 \u0627\u0644\u0642\u0635\u0648\u0649", getattr(room, "max_occupancy", None) or getattr(room, "max_adults", None), ""),
            ("Bed configuration", "\u062a\u0643\u0648\u064a\u0646 \u0627\u0644\u0623\u0633\u0631\u0651\u0629", getattr(room, "bed_type", None), ""),
            ("View", "\u0627\u0644\u0625\u0637\u0644\u0627\u0644\u0629", getattr(room, "view_type", None), ""),
            ("Bedrooms", "\u063a\u0631\u0641 \u0627\u0644\u0646\u0648\u0645", getattr(room, "bedroom_count", None), ""),
            ("Bathrooms", "\u0627\u0644\u062d\u0645\u0627\u0645\u0627\u062a", getattr(room, "bathroom_count", None), ""),
        ]
        for en, ar, val, suffix in fields:
            if val is not None and val != "": lines.append(f"  {label(en, ar)}: {val}{suffix}")
        if getattr(room, "has_balcony", None) is True: lines.append(label("  Balcony", "  \u0634\u0631\u0641\u0629"))
        if getattr(room, "has_terrace", None) is True: lines.append(label("  Terrace", "  \u062a\u0631\u0627\u0633"))
        pool = {"PRIVATE_POOL": label("Private pool", "\u0645\u0633\u0628\u062d \u062e\u0627\u0635"), "SWIM_UP_SHARED": label("Swim-up access", "\u062f\u062e\u0648\u0644 \u0645\u0628\u0627\u0634\u0631 \u0644\u0644\u0645\u0633\u0628\u062d"), "SHARED_POOL_ACCESS": label("Shared pool access", "\u062f\u062e\u0648\u0644 \u0625\u0644\u0649 \u0645\u0633\u0628\u062d \u0645\u0634\u062a\u0631\u0643")}.get(getattr(room, "pool_access_type", None))
        if pool: lines.append(f"  {label('Pool access', '\u0627\u0644\u0648\u0635\u0648\u0644 \u0625\u0644\u0649 \u0627\u0644\u0645\u0633\u0628\u062d')}: {pool}")
        amenities = list(getattr(room, "indoor_amenities", None) or []) + list(getattr(room, "outdoor_amenities", None) or []) + _feature_name_tokens(room)
        if amenities: lines.append(f"  {label('Highlights', '\u0627\u0644\u0645\u0645\u064a\u0632\u0627\u062a')}: {', '.join(dict.fromkeys(map(str, amenities)))}")
        if base_prices_by_room is not None:
            price = base_prices_by_room.get(room.id)
            if price is None:
                lines.append(label("  Base price: not available in the database", "  \u0627\u0644\u0633\u0639\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a \u063a\u064a\u0631 \u0645\u062a\u0627\u062d \u0641\u064a \u0642\u0627\u0639\u062f\u0629 \u0627\u0644\u0628\u064a\u0627\u0646\u0627\u062a \u062d\u0627\u0644\u064a\u064b\u0627"))
            else:
                sample = getattr(room, "base_price_data_status", None) == "SAMPLE"
                marker = (" (SAMPLE ? \u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a \u0648\u062a\u062c\u0631\u064a\u0628\u064a \u0648\u063a\u064a\u0631 \u0631\u0633\u0645\u064a)" if arabic else " (SAMPLE - indicative, experimental, not official)") if sample else ""
                lines.append(("  \u0627\u0644\u0633\u0639\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a \u0644\u0644\u063a\u0631\u0641\u0629: " if arabic else "  Room base price: ") + format_egp(price) + marker)
        lines.append("")
    if base_prices_by_room is not None:
        lines.append("\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a\u0629 \u062a\u062c\u0631\u064a\u0628\u064a\u0629 \u0648\u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a\u0629 \u0648\u063a\u064a\u0631 \u0631\u0633\u0645\u064a\u0629\u060c \u0648\u0642\u062f \u062a\u062a\u063a\u064a\u0631 \u062d\u0633\u0628 \u0627\u0644\u0639\u0631\u0648\u0636 \u0648\u0627\u0644\u062e\u0635\u0648\u0645 \u0648\u0627\u0644\u0645\u0648\u0633\u0645 \u0648\u0633\u064a\u0627\u0633\u0627\u062a \u0627\u0644\u0641\u0646\u062f\u0642." if arabic else "Displayed base prices are experimental estimates, not official rates. They may change with offers, discounts, season, and hotel policies.")
    return "\n".join(lines).rstrip()

def translate_room_name(name: str) -> str:
    """Translate common room-name terms while retaining proper names."""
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
            f"سعر {high_name} هو {format_egp(prices[high.id])}، وسعر {low_name} هو {format_egp(prices[low.id])}؛ "
            f"الفرق {format_egp(delta)}. المسجل عن الغرف: {comparison}. "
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
    names = [((room.name_ar or room.name) if arabic else room.name) for room in rooms]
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
            marker = " (تجريبي، استرشادي وغير رسمي)" if arabic and room.base_price_data_status == "SAMPLE" else " (SAMPLE: indicative, experimental, not official)" if room.base_price_data_status == "SAMPLE" else ""
            value = format_egp(price) + marker
        lines.append(f"• {name}: {value}")
    return "\n".join(lines)


def translate_room_feature(value: str, language: str) -> str:
    if language != "Arabic" or re.search(r"[\u0600-\u06ff]", str(value)):
        return str(value)
    normalized = normalize_text(value)
    translations = {
        "garden view": "إطلالة على الحديقة", "sea view": "إطلالة بحرية",
        "pool view": "إطلالة على المسبح", "park view": "إطلالة على المنتزه",
        "lagoon view": "إطلالة على البحيرة الشاطئية", "resort view": "إطلالة على المنتجع",
        "beach side view": "إطلالة باتجاه الشاطئ", "beachfront": "موقع أمام الشاطئ",
        "panoramic sea view": "إطلالة بانورامية على البحر", "private pool": "مسبح خاص",
        "swim up": "دخول مباشر إلى المسبح المشترك", "swim up shared": "دخول مباشر إلى المسبح المشترك",
        "shared pool access": "دخول إلى مسبح مشترك", "wifi": "واي فاي",
        "in room wifi": "واي فاي داخل الغرفة", "air conditioning": "تكييف",
        "minibar": "ميني بار", "balcony": "شرفة", "terrace": "تراس",
        "kitchenette": "مطبخ صغير", "espresso machine": "آلة إسبريسو",
        "connecting rooms": "غرف متصلة", "room service": "خدمة الغرف",
        "private beach": "شاطئ خاص", "garden": "حديقة", "sea": "البحر",
    }
    return translations.get(normalized, str(value))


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
        name = str(getattr(feature, "name", "") or "").strip()
        description = str(getattr(feature, "description", "") or "").strip()
        if language == "Arabic" and code in ROOM_FEATURE_AR:
            name, description = ROOM_FEATURE_AR[code]
        elif language == "Arabic":
            name = translate_room_feature(name, language)
            description = description if re.search(r"[\u0600-\u06ff]", description) else ""
        key = normalize_text(name)
        if name and key not in seen:
            records.append((name, description))
            seen.add(key)

    for value in ((getattr(room, "indoor_amenities", None) or []) + (getattr(room, "outdoor_amenities", None) or [])):
        name = translate_room_feature(str(value), language).strip()
        key = normalize_text(name)
        if name and key not in seen:
            description = next((desc for label, desc in ROOM_FEATURE_AR.values() if normalize_text(label) == key), "") if language == "Arabic" else ""
            records.append((name, description))
            seen.add(key)
    return records


def format_room_feature_reply(rooms: list, hotel, language: str, feature_query: dict | None = None) -> str:
    arabic = language == "Arabic"
    if feature_query:
        requested = [normalize_text(item) for item in str(feature_query.get("requested_feature", "")).split(",") if item.strip()]
        lines = ["الغرف والميزة المسجلة:" if arabic else "Recorded room features:"]
        for room in rooms:
            room_name = room.name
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
                if arabic and code in ROOM_FEATURE_AR:
                    matched.append(ROOM_FEATURE_AR[code])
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
        name = room.name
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
    """Compare only the supplied room rows and their linked features."""
    if len(rooms) < 2:
        return format_room_details_fallback(rooms, language)
    arabic = language == "Arabic"
    labels = {
        "area": "المساحة" if arabic else "Area",
        "capacity": "السعة القصوى" if arabic else "Maximum capacity",
        "bed": "السرير" if arabic else "Bed",
        "view": "الإطلالة" if arabic else "View",
        "bedrooms": "غرف النوم" if arabic else "Bedrooms",
        "bathrooms": "الحمامات" if arabic else "Bathrooms",
    }
    details = []
    feature_sets = []
    for room in rooms:
        room_name = room.name
        specs = []
        values = (
            ("area", getattr(room, "room_size_sqm", None), " m²"),
            ("capacity", getattr(room, "max_occupancy", None) or getattr(room, "max_adults", None), ""),
            ("bed", getattr(room, "bed_type", None), ""),
            ("view", translate_room_feature(str(room.view_type), language) if getattr(room, "view_type", None) else None, ""),
            ("bedrooms", getattr(room, "bedroom_count", None), ""),
            ("bathrooms", getattr(room, "bathroom_count", None), ""),
        )
        for key, value, suffix in values:
            if value is not None and value != "":
                specs.append(f"• {labels[key]}: {value}{suffix}")
        details.append((room_name, specs))
        feature_sets.append({name: description for name, description in _room_feature_records(room, language)})

    lines = ["مقارنة الغرفتين حسب البيانات المسجلة:" if arabic else "Room comparison from recorded details:"]
    for name, specs in details:
        lines.append(f"\n{name}")
        lines.extend(specs or (["• لا توجد تفاصيل إضافية مسجلة." ] if arabic else ["• No additional details are recorded."]))

    common = set(feature_sets[0]).intersection(*(set(features) for features in feature_sets[1:]))
    if common:
        lines.append("\nالمميزات المشتركة:" if arabic else "\nShared features:")
        for name in sorted(common):
            description = next((features.get(name) for features in feature_sets if features.get(name)), "")
            lines.append(f"• {name}: {description}" if description else f"• {name}")
    for (room_name, _), features in zip(details, feature_sets):
        unique = set(features) - common
        if unique:
            lines.append(f"\nمميزات {room_name} المسجلة فقط:" if arabic else f"\nFeatures recorded only for {room_name}:")
            lines.extend(f"• {name}: {features[name]}" if features[name] else f"• {name}" for name in sorted(unique))
    varied = []
    for label in labels.values():
        entries = []
        for room_name, specs in details:
            value = next((item.split(": ", 1)[1] for item in specs if item.startswith(f"\u2022 {label}: ")), None)
            if value is not None:
                entries.append((room_name, value))
        if len({value for _, value in entries}) > 1:
            varied.append((label, entries))
    if varied:
        summary = []
        for label, entries in varied:
            summary.append(f"{label}: " + "; ".join(f"{name}: {value}" for name, value in entries))
        heading = "\u062e\u0644\u0627\u0635\u0629 \u0627\u0644\u0641\u0631\u0648\u0642" if arabic else "Summary of differences"
        lines.append(f"\n{heading}: " + " | ".join(summary))
    return "\n".join(lines)


async def generate_room_reply(
    db: Session,
    hotel,
    language: str,
    message: str,
    conversation_context: list[dict] | None = None,
    conversation_id: str | None = None,
) -> str:
    rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
    saved_room_context = get_booking_context(db, conversation_id) if conversation_id else {}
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
        if language == "Arabic":
            return f"المسجل في {get_hotel_display_name(hotel, language)} هو {count} نوع غرفة."
        return f"There are {count} room types listed at {hotel.name}."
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
        selected_rooms = [r for r in rooms if r.id in set(named_ids)]
        selected_by_reference = True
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
        if (saved.get("current_topic") in {"room_comparison", "room_features", "room_details"}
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
    asks_all_room_features = bool(re.search(r"\b(?:all|every|each)\b|كل|جميع", normalized_message))
    if feature_listing_requested and not named_ids and not selected_by_reference and not asks_all_room_features:
        saved = saved_room_context
        current_room_id = saved.get("current_room_type_id")
        saved_room_ids = saved.get("last_room_type_ids") or []
        if (saved.get("current_topic") in {"room_comparison", "room_features", "room_details"}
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
            def _match_count(room):
                return len(matched_feature_norms & {normalize_text(t) for t in _room_feature_values(room)})
            best = max((_match_count(r) for r in selected_rooms), default=0)
            selected_rooms = [r for r in selected_rooms if best and _match_count(r) == best]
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
        if all_room_comparison:
            all_room_prices = format_room_base_prices(db, selected_rooms, language) if explicit_price_request else None
            fallback = format_room_details_fallback(selected_rooms, language, all_room_prices)
        elif comparison_requested and len(selected_rooms) > 1:
            if explicit_price_request:
                fallback = format_room_details_fallback(
                    selected_rooms, language, format_room_base_prices(db, selected_rooms, language)
                )
            else:
                fallback = format_room_comparison_fallback(selected_rooms, language)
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
            fallback = format_room_feature_reply(selected_rooms, hotel, language)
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
                f"أنواع الغرف المسجلة في {get_hotel_display_name(hotel, language)}: "
                + "، ".join(room.name for room in selected_rooms)
                + "."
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
                    "room_details" if details_requested else "room"
                ),
                "requested_language": language,
            },
        )

    if (solo_recommendation
            or all_room_comparison
            or (feature_listing_requested and len(selected_rooms) > 2)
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
    all_room_ids = set()
    for hotel in city_hotels:
        rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
        room_ids = {room.id for room in rooms}
        all_room_ids.update(room_ids)
        branch_counts.append((hotel, len(room_ids)))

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
            for hotel, count in branch_counts
        )
        lines.append(f"الإجمالي: {len(all_room_ids)} نوع غرفة مسجل عبر {len(branch_counts)} فروع.")
        lines.append("لو تحب أقارن الغرف، حدّد الفرع المقصود.")
        return "\n".join(lines)

    lines = [f"Room types registered in {city.name} by property:"]
    lines.extend(f"- {hotel.name}: {count} room types" for hotel, count in branch_counts)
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


def generate_hotel_recommendation_reply(
    db: Session,
    hotels: list,
    language: str,
    conversation_id: str | None = None,
    reason_followup: bool = False,
) -> str:
    """Rank properties from registered room-area and sea-view data only."""
    metrics = []
    for hotel in hotels:
        rooms = get_room_types_by_hotel(db=db, hotel_id=hotel.id)
        areas = [Decimal(str(room.room_size_sqm)) for room in rooms if room.room_size_sqm]
        sea_rooms = []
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
        average_area = sum(areas) / len(areas) if areas else None
        sea_share = Decimal(len(sea_rooms)) / Decimal(len(rooms)) if rooms else Decimal(0)
        metrics.append({
            "hotel": hotel,
            "room_count": len(rooms),
            "areas": areas,
            "average_area": average_area,
            "sea_count": len(sea_rooms),
            "sea_share": sea_share,
        })

    max_area = max((row["average_area"] or Decimal(0) for row in metrics), default=Decimal(0))
    max_sea_share = max((row["sea_share"] for row in metrics), default=Decimal(0))
    for row in metrics:
        area_score = row["average_area"] / max_area if row["average_area"] and max_area else Decimal(0)
        sea_score = row["sea_share"] / max_sea_share if max_sea_share else Decimal(0)
        row["score"] = (area_score + sea_score) / Decimal(2)
    metrics.sort(key=lambda row: (-row["score"], row["hotel"].name.casefold()))
    if not metrics:
        return "لم أجد بيانات كافية لترشيح فرع." if language == "Arabic" else "I couldn't find enough registered data to recommend a property."

    chosen = metrics[0]
    if conversation_id:
        update_booking_context(db, conversation_id, {
            "current_hotel_id": chosen["hotel"].id,
            "current_city_id": None,
            "last_room_type_ids": None,
            "current_room_type_id": None,
            "current_topic": "hotel_recommendation",
            "current_city_id": chosen["hotel"].city_id,
            "last_hotel_ids": [row["hotel"].id for row in metrics],
            "requested_language": language,
        })

    if reason_followup:
        area = (
            f"{chosen['average_area']:.1f} m² average room area"
            if chosen["average_area"] is not None else "registered room-area data"
        )
        sea = f"recorded sea views in {chosen['sea_count']} of {chosen['room_count']} room types"
        if language == "Arabic":
            return (
                f"\u0631\u0634\u062d\u062a {chosen['hotel'].name} \u0644\u0623\u0646\u0647 "
                f"\u064a\u0642\u062f\u0645 \u062a\u0648\u0627\u0632\u0646\u064b\u0627 \u0623\u0641\u0636\u0644 "
                f"\u0628\u064a\u0646 \u0645\u062a\u0648\u0633\u0637 \u0645\u0633\u0627\u062d\u0629 "
                f"{chosen['average_area']:.1f} \u0645\u00b2 \u0648\u0625\u0637\u0644\u0627\u0644\u0627\u062a "
                f"\u0627\u0644\u0628\u062d\u0631 \u0627\u0644\u0645\u0633\u062c\u0644\u0629 \u0641\u064a "
                f"{chosen['sea_count']} \u0645\u0646 {chosen['room_count']} \u0646\u0648\u0639 \u063a\u0631\u0641\u0629. "
                "\u0628\u064a\u0627\u0646\u0627\u062a \u0627\u0644\u0646\u0638\u0627\u0641\u0629 \u063a\u064a\u0631 "
                "\u0645\u0633\u062c\u0644\u0629\u060c \u0644\u0630\u0644\u0643 \u0644\u0645 \u0623\u062f\u062e\u0644\u0647\u0627 "
                "\u0641\u064a \u0627\u0644\u0645\u0642\u0627\u0631\u0646\u0629."
            )
        return (
            f"I recommended {chosen['hotel'].name} because its recorded room data gives a stronger balance: "
            f"{area} and {sea}. Cleanliness data is not recorded, so I did not use it."
        )

    def metrics_text(row):
        area_text = (
            f"{row['average_area']:.1f} m² average"
            if row["average_area"] is not None else "room area not recorded"
        )
        if row["areas"]:
            area_text += f" (range {min(row['areas']):g}–{max(row['areas']):g} m²)"
        sea_text = f"{row['sea_count']}/{row['room_count']} room types with a recorded sea view"
        return area_text, sea_text

    if language == "Arabic":
        lines = [
            f"حسب بيانات الغرف المسجلة، أرشح {chosen['hotel'].name} كأفضل توازن بين المساحة والإطلالة البحرية.",
        ]
        for index, row in enumerate(metrics, 1):
            area_text, sea_text = metrics_text(row)
            lines.append(f"{index}. {row['hotel'].name}: متوسط المساحة {area_text}؛ والإطلالة البحرية مسجلة في {row['sea_count']} من {row['room_count']} أنواع الغرف.")
        lines.append("بيانات النظافة غير مسجلة في قاعدة البيانات، لذلك لم أستخدمها في الترشيح.")
        return "\n".join(lines)

    lines = [
        f"Based on the registered room data, {chosen['hotel'].name} is the strongest balance of room size and sea views.",
    ]
    for index, row in enumerate(metrics, 1):
        area_text, sea_text = metrics_text(row)
        lines.append(f"{index}. {row['hotel'].name}: {area_text}; sea views are recorded for {row['sea_count']} of {row['room_count']} room types.")
    lines.append("Cleanliness scores are not recorded, so they are not included in this ranking.")
    return "\n".join(lines)


async def generate_promotion_reply(
    db: Session,
    hotel,
    message: str,
    language: str,
    conversation_context: list[dict] | None = None,
) -> str:
    promotions = get_hotel_promotions(db=db, hotel_id=hotel.id)
    if promotions:
        fallback = "Current applicable offers:\n" + "\n".join(
            f"- {item['name']}: {item['discount_value']} {item['discount_type'].lower()}"
            for item in promotions
        )
    else:
        fallback = (
            "I couldn't confirm an active offer for this hotel right now."
            if language != "Arabic"
            else "لم أتمكن من تأكيد عرض ساري لهذا الفندق حاليًا."
        )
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
    if bedroom_count_filter is not None:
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
    if bedroom_count_filter is not None:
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
    lines = [
        (f"\u0627\u0644\u0623\u0633\u0639\u0627\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a\u0629 \u0627\u0644\u0645\u0633\u062c\u0644\u0629 \u0641\u064a {get_hotel_display_name(hotel, language)} (EGP):" if arabic
         else f"Stored room base prices at {getattr(hotel, 'name', 'this hotel')} (EGP):")
    ]
    for room in selected:
        name = (getattr(room, "name_ar", None) or room.name) if arabic else room.name
        price = prices.get(room.id)
        value = format_egp(price) if price is not None else ("\u063a\u064a\u0631 \u0645\u062a\u0648\u0641\u0631 \u062d\u0627\u0644\u064a\u064b\u0627" if arabic else "Not currently available")
        marker = (" - SAMPLE: \u0633\u0639\u0631 \u062a\u062c\u0631\u064a\u0628\u064a \u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a \u0648\u063a\u064a\u0631 \u0631\u0633\u0645\u064a" if arabic else " - SAMPLE: indicative, experimental estimate, not official") if getattr(room, "base_price_data_status", None) == "SAMPLE" else ""
        lines.append(f"{name}: {value}{marker}")
    lines.append("\u0627\u0644\u0633\u0639\u0631 \u0627\u0644\u0623\u0633\u0627\u0633\u064a \u0627\u0633\u062a\u0631\u0634\u0627\u062f\u064a \u0648\u062a\u062c\u0631\u064a\u0628\u064a \u0648\u063a\u064a\u0631 \u0631\u0633\u0645\u064a\u060c \u0648\u0642\u062f \u064a\u062a\u063a\u064a\u0631 \u062d\u0633\u0628 \u0627\u0644\u0639\u0631\u0648\u0636 \u0648\u0627\u0644\u062e\u0635\u0648\u0645 \u0648\u0627\u0644\u0645\u0648\u0633\u0645 \u0648\u0633\u064a\u0627\u0633\u0627\u062a \u0627\u0644\u0641\u0646\u062f\u0642." if arabic else "Base prices are indicative experimental estimates, not official rates, and may change with offers, discounts, season, and hotel policies.")
    return "\n".join(lines)



# =========================================================
# 17. Actual price and availability search
# =========================================================





# =========================================================
# 18. Main message processing
# =========================================================

async def process_customer_message(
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

    standalone_greeting = is_standalone_greeting(message)

    room_confirmation_followup = is_room_confirmation_followup(message, conversation_context)
    turn_booking_context = get_booking_context(db, conversation.conversation_id)
    pending_intent = turn_booking_context.get("pending_intent")
    pending_message = str(turn_booking_context.get("pending_message") or "").strip()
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
    classify_started = perf_counter()
    classification = await classify_customer_message(
        message=message,
        conversation_context=conversation_context,
    )
    logger.info("chat_classification_complete duration_ms=%.1f", (perf_counter() - classify_started) * 1000)

    # A recommendation reason is a continuation of the saved ranking task.
    # A fresh best-property request should reach the same data-backed route
    # even when the intent classifier labels the short wording as unclear.
    recommendation_context = turn_booking_context.get("current_topic") == "hotel_recommendation"
    if is_hotel_recommendation_request(message) or (
        recommendation_context and is_recommendation_reason_followup(message)
    ):
        classification["intent"] = "HOTEL_GENERAL_INQUIRY"
        classification["category"] = "HOTEL"
        classification["hotel_reference"] = "NONE"

    # Ordinal branch references follow a city-wide room/count/recommendation
    # answer. Resolve only against the ordered property IDs saved for that turn.
    ordinal = re.search(
        r"\b(first|1st|second|2nd|third|3rd|fourth|4th)\s+(?:hotel|property|branch)\b|"
        r"\u0627\u0644(?:\u0641\u0646\u062f\u0642|\u0641\u0631\u0639)\s+(\u0627\u0644\u0623\u0648\u0644|\u0627\u0644\u062b\u0627\u0646\u064a|\u0627\u0644\u062b\u0627\u0644\u062b|\u0627\u0644\u0631\u0627\u0628\u0639)",
        normalize_text(message),
    )
    selected_city_hotel = None
    if ordinal and turn_booking_context.get("last_hotel_ids"):
        word = (ordinal.group(1) or ordinal.group(2) or "").casefold()
        index = ({"first": 0, "1st": 0, "second": 1, "2nd": 1,
                  "third": 2, "3rd": 2, "fourth": 3, "4th": 3,
                  "\u0627\u0644\u0623\u0648\u0644": 0, "\u0627\u0644\u062b\u0627\u0646\u064a": 1,
                  "\u0627\u0644\u062b\u0627\u0644\u062b": 2, "\u0627\u0644\u0631\u0627\u0628\u0639": 3}.get(word))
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
    if city_price_followup:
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

    intent = classification["intent"]
    category = classification["category"]
    language = classification["language"]
    # The latest message always controls output language. Use script detection
    # for Arabic and English for every other script, independently of the
    # classifier's prior-turn context or language label.
    language = "Arabic" if re.search(r"[\u0600-\u06ff]", message) else "English"
    hotel_reference = classification["hotel_reference"]

    rag_reply = None
    if os.getenv("RAG_ENABLED", "1") == "1" and not standalone_greeting:
        rag_reply = await rag_answer(
            message=message,
            history=conversation_context,
            hotel_id=turn_booking_context.get("current_hotel_id"),
        )

    # -----------------------------------------------------
    # 1. Out-of-scope requests
    # -----------------------------------------------------

    if rag_reply:
        reply = rag_reply

    elif standalone_greeting:
        reply = await try_generate_grounded_reply(
            fallback_reply=("أهلًا! كيف أقدر أساعدك في معلومات الفنادق؟" if language == "Arabic"
                            else "Hello! What hotel information can I help you with?"),
            customer_message=message,
            language=language,
            # A greeting is a fresh conversational act, not a follow-up to the
            # last hotel query. Do not let old branch or room details steer it.
            conversation_context=[],
            booking_context={},
            hotel=None,
            additional_data={"response_type": "greeting"},
        )

    elif category == "OUT_OF_SCOPE":

        reply = await try_generate_grounded_reply(
            fallback_reply=generate_guard_reply(intent, language),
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

        if classification.get("intent") == "HOTEL_BRANCH_LIST":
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
            if hotel is None and selected_city_hotel is not None:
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
                city_candidates = get_hotels_by_city(
                    db=db,
                    city_id=explicitly_mentioned_city.id,
                )
                if city_candidates:
                    requested_city_matches = list(city_candidates)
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
                    if len(requested_city_matches) == 1:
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
                    (saved_context.get("current_hotel_id") is None
                     or (saved_context.get("current_topic") == "hotel_recommendation"
                         and is_recommendation_reason_followup(message)))
                    and saved_context.get("current_city_id") is not None
            and saved_context.get("current_topic") in {"room_count", "room_catalog", "room", "hotel_recommendation"}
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
                hotel is None
                and hotel_reference == "CURRENT"
                and not requested_city_matches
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

            if hotel is None and brand_name is None and not requested_city_matches:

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

            if hotel is None and brand_name is not None:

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

            if hotel is None and brand_name is not None and not city_branch_matches:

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
                    update_booking_context(
                        db=db,
                        conversation_id=conversation.conversation_id,
                        updates={
                            "current_hotel_id": hotel.id,
                            "current_city_id": None,
                            "last_room_type_ids": None,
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
                    "pending_intent": pending_intent or intent,
                    "pending_message": pending_message or message,
                    "pending_brand_name": turn_booking_context.get("pending_brand_name") or brand_name or previous_brand,
                })
                candidate_names = [
                    get_hotel_display_name(candidate, language)
                    for candidate in hotel_match_clarification
                ]
                if language == "Arabic":
                    reply = "هل تقصد أحد هذين الفندقين؟ " + " أو ".join(candidate_names) + "؟"
                else:
                    reply = "Which hotel did you mean: " + " or ".join(candidate_names) + "?"

            elif (hotel is None or is_hotel_recommendation_request(message)) and (
                is_hotel_recommendation_request(message)
                or (recommendation_context and is_recommendation_reason_followup(message))
            ):
                recommendation_hotels = list(city_branch_matches)
                if not recommendation_hotels and explicit_city_for_turn is not None:
                    recommendation_hotels = get_hotels_by_city(db, explicit_city_for_turn.id)
                if not recommendation_hotels and brand_name:
                    recommendation_hotels = get_hotels_for_brand(db, brand_name)
                if not recommendation_hotels:
                    recommendation_hotels = get_all_hotels(db=db)
                reply = generate_hotel_recommendation_reply(
                    db=db,
                    hotels=recommendation_hotels,
                    language=language,
                    conversation_id=conversation.conversation_id,
                    reason_followup=is_recommendation_reason_followup(message),
                )

            elif (
                hotel is None
                and len(city_branch_matches) > 1
                and intent == "HOTEL_ROOM_INQUIRY"
                and not combined_room_price_request
            ):

                if room_count_followup or city_room_count_followup:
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
                    "pending_intent": pending_intent or intent,
                    "pending_message": pending_message or message,
                    "pending_brand_name": turn_booking_context.get("pending_brand_name") or brand_name or previous_brand,
                })

                if combined_room_price_request or is_room_comparison_request(message, conversation_context):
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
                )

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
                        fallback_reply=generate_meal_information_reply(db, hotel, language),
                        customer_message=message,
                        language=language,
                        conversation_context=conversation_context,
                        hotel=hotel,
                        additional_data={
                            "response_type": "meal_information",
                            "meal_plans": meal_plan_facts,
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
                )

    # -----------------------------------------------------
    # 5. Save assistant response
    # -----------------------------------------------------

    assistant_message = save_message(
        db=db,
        conversation=conversation,
        sender_type="ASSISTANT",
        content=reply,
    )

    logger.info(
        "chat_request_complete intent=%s duration_ms=%.1f",
        intent,
        (perf_counter() - started) * 1000,
    )

    return {
        "conversation": conversation,
        "customer_message": customer_message,
        "assistant_message": assistant_message,
        "reply": reply,
    }


