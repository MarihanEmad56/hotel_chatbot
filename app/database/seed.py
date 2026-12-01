
# from datetime import date, timedelta
# from decimal import Decimal

# from sqlalchemy import select

# from app.database.session import SessionLocal

# from app.database.models import (
#     HotelBrand,
#     City,
#     HotelProperty,
#     HotelFacility,
#     HotelPropertyFacility,
#     RoomType,
#     RatePlan,
#     Promotion,
#     PromotionRoomType,
#     PromotionRatePlan,
#     RoomFeature,
#     RoomTypeFeature,
# )


# # ==================================================
# # 1. Reusable database helper
# # ==================================================

# def get_or_create(db, model, lookup, values=None):
#     """
#     Get an existing record or create it.
#     Update its values if it already exists.
#     """

#     statement = select(model).filter_by(**lookup)

#     record = db.scalar(statement)

#     if record is None:
#         record = model(
#             **lookup,
#             **(values or {}),
#         )

#         db.add(record)
#         db.flush()

#     else:
#         for key, value in (values or {}).items():
#             setattr(record, key, value)

#     return record


# # ==================================================
# # 2. Seed database
# # ==================================================

# def seed_database():

#     db = SessionLocal()

#     try:

#         # ------------------------------------------
#         # A. Hotel brand
#         # ------------------------------------------

#         rixos_brand = get_or_create(
#             db,
#             HotelBrand,
#             lookup={
#                 "name": "Rixos",
#             },
#             values={
#                 "description": (
#                     "Rixos hotel brand in Egypt. "
#                     "Some database records are demo data."
#                 ),
#                 "website_url": "https://www.rixos.com/",
#                 "is_active": True,
#             },
#         )

#         # ------------------------------------------
#         # B. Egyptian cities
#         # ------------------------------------------

#         cities_data = [
#             ("الإسكندرية", "Alexandria"),
#             ("العلمين", "Alamein"),
#             ("العلمين الجديدة", "New Alamein"),
#             ("شرم الشيخ", "Sharm El Sheikh"),
#             ("الغردقة", "Hurghada"),
#         ]

#         cities = {}

#         for city_name, city_name_en in cities_data:

#             city = get_or_create(
#                 db,
#                 City,
#                 lookup={
#                     "name": city_name,
#                 },
#                 values={
#                     "name_en": city_name_en,
#                     "is_active": True,
#                 },
#             )

#             cities[city_name_en] = city

#         # ------------------------------------------
#         # C. Rixos hotels and locations
#         # ------------------------------------------

#         properties_data = [

#             {
#                 "name": "Rixos Montaza Alexandria",
#                 "city": "Alexandria",
#                 "address": (
#                     "Montaza, Alexandria, El Montaza Palace Gardens, "
#                     "Alexandria Governorate, 21919, Egypt"
#                 ),
#                 "latitude": Decimal("31.2870090"),
#                 "longitude": Decimal("30.0213790"),
#                 "google_maps_url": (
#                     "https://www.google.com/maps/search/?api=1"
#                     "&query=31.2870090,30.0213790"
#                 ),
#                 "phone": "+20 17888",
#                 "email": "rixos.montazaalexandria@accor.com",
#             },

#             {
#                 "name": "Rixos Premium Alamein",
#                 "city": "New Alamein",
#                 "address": (
#                     "Kilo 107 North Coastal Road, "
#                     "New City Alamein, 51718, Egypt"
#                 ),
#                 "latitude": Decimal("30.8563296"),
#                 "longitude": Decimal("28.9520377"),
#                 "google_maps_url": (
#                     "https://www.google.com/maps/search/?api=1"
#                     "&query=30.8563296,28.9520377"
#                 ),
#                 "phone": "+20 11 11171305",
#                 "email": "rixos.premiumalamein@accor.com",
#             },

#             {
#                 "name": "Rixos Premium Seagate",
#                 "city": "Sharm El Sheikh",
#                 "address": (
#                     "South Sinai, Nabq Bay, "
#                     "46628 Sharm El Sheikh, Egypt"
#                 ),
#                 "latitude": Decimal("28.0382366483"),
#                 "longitude": Decimal("34.4313179836"),
#                 "google_maps_url": (
#                     "https://www.google.com/maps/search/?api=1"
#                     "&query=28.0382366483,34.4313179836"
#                 ),
#                 "phone": "+20 69 3710130",
#                 "email": "rixos.premiumseagate@accor.com",
#             },

#             {
#                 "name": "Rixos Premium Magawish Suites & Villas",
#                 "city": "Hurghada",
#                 "address": (
#                     "Safaga Road Km 12, Hurghada, "
#                     "Red Sea, 84517, Egypt"
#                 ),
#                 "latitude": Decimal("27.1466395"),
#                 "longitude": Decimal("33.8299530"),
#                 "google_maps_url": (
#                     "https://www.google.com/maps/search/?api=1"
#                     "&query=27.1466395,33.8299530"
#                 ),
#                 "phone": "+20 11 03250000",
#                 "email": "rixos.premiummagawish@accor.com",
#             },

#             {
#                 "name": "Rixos Radamis Sharm El Sheikh",
#                 "city": "Sharm El Sheikh",
#                 "address": (
#                     "Nabq Bay, 46619 Sharm El Sheikh, "
#                     "South Sinai, Egypt"
#                 ),
#                 "latitude": Decimal("28.0073922"),
#                 "longitude": Decimal("34.4275792"),
#                 "google_maps_url": (
#                     "https://www.google.com/maps/search/?api=1"
#                     "&query=28.0073922,34.4275792"
#                 ),
#                 "phone": "+20 69 3710077",
#                 "email": "rixos.radamis@accor.com",
#             },

#             {
#                 "name": "Rixos Sharm El Sheikh",
#                 "city": "Sharm El Sheikh",
#                 "address": (
#                     "South Sinai, Nabq Bay, "
#                     "46628 Sharm El Sheikh, Egypt"
#                 ),
#                 "latitude": Decimal("28.0296300"),
#                 "longitude": Decimal("34.4380500"),
#                 "google_maps_url": (
#                     "https://www.google.com/maps/search/?api=1"
#                     "&query=28.0296300,34.4380500"
#                 ),
#                 "phone": "+20 69 3710210",
#                 "email": "rixos.sharmelsheikh@accor.com",
#             },

#             {
#                 "name": "Club Privé by Rixos Sharm El Sheikh",
#                 "city": "Sharm El Sheikh",
#                 "address": (
#                     "Nabq Bay, 41669 Sharm El Sheikh, "
#                     "South Sinai, Egypt"
#                 ),
#                 "latitude": Decimal("28.0072645"),
#                 "longitude": Decimal("34.4275720"),
#                 "google_maps_url": (
#                     "https://www.google.com/maps/search/?api=1"
#                     "&query=28.0072645,34.4275720"
#                 ),
#                 "phone": "+20 69 3710077",
#                 "email": "rixos.radamis@accor.com",
#             },

#             {
#                 "name": "Rixos Alamein",
#                 "city": "Alamein",
#                 "address": None,
#                 "latitude": None,
#                 "longitude": None,
#                 "google_maps_url": None,
#                 "phone": None,
#                 "email": None,
#             },
#         ]

#         properties = {}

#         for property_data in properties_data:

#             city = cities[property_data["city"]]

#             hotel_property = get_or_create(
#                 db,
#                 HotelProperty,
#                 lookup={
#                     "brand_id": rixos_brand.id,
#                     "city_id": city.id,
#                     "name": property_data["name"],
#                 },
#                 values={
#                     "address": property_data["address"],
#                     "latitude": property_data["latitude"],
#                     "longitude": property_data["longitude"],
#                     "google_maps_url": property_data["google_maps_url"],
#                     "phone": property_data["phone"],
#                     "email": property_data["email"],
#                     "is_active": True,
#                 },
#             )

#             properties[property_data["name"]] = hotel_property

#         # ------------------------------------------
#         # D. Room types
#         # ------------------------------------------

#         room_types_data = {

#             "Rixos Montaza Alexandria": [
#                 "Club Superior Room",
#                 "Deluxe Room Park View (Nariman)",
#                 "Deluxe Room Sea View (Nariman)",
#                 "Premium Room Beach Access",
#                 "King Fouad Premium Room Sea View",
#                 "Deluxe Suite Park View",
#                 "Deluxe Suite Sea View",
#                 "Family Duplex Suite",
#                 "Salamlek Palace Grand Suite",
#                 "Salamlek Palace Royal Suite",
#                 "One Bedroom Bungalow",
#                 "Two Bedroom Bungalow",
#                 "Three Bedroom Bungalow",
#             ],

#             "Rixos Premium Alamein": [
#                 "Deluxe Room King Bed",
#                 "Deluxe Room Twin Beds",
#                 "Premium Room Panoramic View",
#                 "Club Superior Room",
#                 "Chalet Beach Front",
#                 "Junior Suite",
#                 "Deluxe Suite",
#                 "Premium Suite Panoramic View",
#                 "Family Suite",
#                 "Presidential Suite",
#                 "Royal Suite",
#                 "Club Junior Suite",
#                 "One Bedroom Suite",
#                 "Two Bedroom Suite",
#                 "Studio",
#             ],

#             "Rixos Premium Seagate": [
#                 "Superior Room (DEMO)",
#                 "Deluxe Room (DEMO)",
#                 "Premium Room (DEMO)",
#                 "Family Room (DEMO)",
#                 "Suite (DEMO)",
#             ],

#             "Rixos Premium Magawish Suites & Villas": [
#                 "Deluxe Room Garden View King Bed",
#                 "Deluxe Room Garden View Twin Bed",
#                 "Suite King Bed",
#                 "Suite Twin Beds",
#                 "Lagoon Deluxe Suite",
#                 "Lagoon Swim-up Suite",
#                 "Superior Suite",
#                 "Executive Family Suite",
#                 "Pool Villa",
#                 "Royal Villa",
#             ],

#             "Rixos Radamis Sharm El Sheikh": [
#                 "Superior Room Tirana",
#                 "Family Room Tirana",
#                 "Junior Suite Tirana",
#                 "Superior Room Blue Planet",
#                 "Family Room Blue Planet",
#                 "Junior Suite Blue Planet",
#                 "Senior Suite Blue Planet",
#                 "2 Bedroom Deluxe Suite",
#                 "Superior Room Beach Side",
#                 "Deluxe Room Beach Side",
#                 "Premium Room Beach Side",
#                 "Junior Suite Beach Side",
#                 "Senior Suite Beach Side",
#                 "Executive Suite Beach Side",
#                 "Queen Suite Beach Side",
#                 "Presidential Suite Beach Side",
#                 "Royal Suite Beach Side",
#             ],

#             "Rixos Sharm El Sheikh": [
#                 "Standard Room (DEMO)",
#                 "Deluxe Room (DEMO)",
#                 "Premium Room (DEMO)",
#                 "Suite (DEMO)",
#             ],

#             "Club Privé by Rixos Sharm El Sheikh": [
#                 "Private Villa (DEMO)",
#                 "One Bedroom Villa (DEMO)",
#                 "Two Bedroom Villa (DEMO)",
#                 "Three Bedroom Villa (DEMO)",
#             ],

#             "Rixos Alamein": [
#                 "Standard Room (DEMO)",
#                 "Deluxe Room (DEMO)",
#                 "Sea View Room (DEMO)",
#                 "Suite (DEMO)",
#             ],
#         }

#         room_type_records = []

#         for property_name, room_names in room_types_data.items():

#             hotel_property = properties[property_name]

#             for room_name in room_names:

#                 room_type = get_or_create(
#                     db,
#                     RoomType,
#                     lookup={
#                         "property_id": hotel_property.id,
#                         "name": room_name,
#                     },
#                     values={
#                         "description": (
#                             "DEMO DATA - Room specifications "
#                             "must be verified with the hotel."
#                         ),
#                         "max_adults": 2,
#                         "max_children": 1,
#                         "room_size_sqm": None,
#                         "bed_type": None,
#                         "view_type": None,
#                         "has_balcony": False,
#                         "has_terrace": False,
#                         "is_active": True,
#                     },
#                 )

#                 room_type_records.append(room_type)

#         # ------------------------------------------
#         # E. Room features
#         # ------------------------------------------

#         features_data = [

#             {
#                 "name": "Wi-Fi",
#                 "code": "WIFI",
#                 "description": "Wireless internet access.",
#             },

#             {
#                 "name": "Mini Bar",
#                 "code": "MINI_BAR",
#                 "description": "Mini bar available inside the room.",
#             },

#             {
#                 "name": "Jacuzzi",
#                 "code": "JACUZZI",
#                 "description": "Jacuzzi available in the room.",
#             },

#             {
#                 "name": "Private Pool",
#                 "code": "PRIVATE_POOL",
#                 "description": "Private swimming pool.",
#             },

#             {
#                 "name": "Beach Access",
#                 "code": "BEACH_ACCESS",
#                 "description": "Direct or designated beach access.",
#             },

#             {
#                 "name": "Beach Front",
#                 "code": "BEACH_FRONT",
#                 "description": "Room or accommodation located directly by the beach.",
#             },

#             {
#                 "name": "Swim-up Access",
#                 "code": "SWIM_UP",
#                 "description": "Direct access from the accommodation to a swimming pool.",
#             },

#             {
#                 "name": "Kitchenette",
#                 "code": "KITCHENETTE",
#                 "description": "Small kitchen area inside the accommodation.",
#             },

#             {
#                 "name": "Living Area",
#                 "code": "LIVING_AREA",
#                 "description": "Separate or designated living area.",
#             },

#             {
#                 "name": "Dining Area",
#                 "code": "DINING_AREA",
#                 "description": "Dedicated dining area.",
#             },

#             {
#                 "name": "Washing Machine",
#                 "code": "WASHING_MACHINE",
#                 "description": "Washing machine available inside the accommodation.",
#             },

#             {
#                 "name": "Coffee Machine",
#                 "code": "COFFEE_MACHINE",
#                 "description": "Coffee machine available inside the accommodation.",
#             },
#         ]

#         feature_records = {}

#         for feature_data in features_data:

#             feature = get_or_create(
#                 db,
#                 RoomFeature,
#                 lookup={
#                     "code": feature_data["code"],
#                 },
#                 values={
#                     "name": feature_data["name"],
#                     "description": feature_data["description"],
#                     "is_active": True,
#                 },
#             )

#             feature_records[feature.code] = feature

#         # ------------------------------------------
#         # F. Link clearly identified room features
#         # ------------------------------------------

#         room_feature_mapping = {
#             "Premium Room Beach Access": [
#                 "BEACH_ACCESS",
#             ],

#             "Chalet Beach Front": [
#                 "BEACH_FRONT",
#             ],

#             "Lagoon Swim-up Suite": [
#                 "SWIM_UP",
#             ],
#         }

#         for room_type in room_type_records:

#             feature_codes = room_feature_mapping.get(
#                 room_type.name,
#                 [],
#             )

#             for feature_code in feature_codes:

#                 feature = feature_records[feature_code]

#                 get_or_create(
#                     db,
#                     RoomTypeFeature,
#                     lookup={
#                         "room_type_id": room_type.id,
#                         "feature_id": feature.id,
#                     },
#                     values={
#                         "is_available": True,
#                     },
#                 )

#         # ------------------------------------------
#         # G. Hotel facilities
#         # ------------------------------------------

#         facilities_data = [

#             {
#                 "name": "Private Beach",
#                 "code": "PRIVATE_BEACH",
#                 "description": "Private beach facility.",
#             },

#             {
#                 "name": "Swimming Pool",
#                 "code": "SWIMMING_POOL",
#                 "description": "Swimming pool facility.",
#             },

#             {
#                 "name": "Restaurant",
#                 "code": "RESTAURANT",
#                 "description": "Restaurant facility.",
#             },

#             {
#                 "name": "Spa",
#                 "code": "SPA",
#                 "description": "Spa and wellness facility.",
#             },

#             {
#                 "name": "Gym",
#                 "code": "GYM",
#                 "description": "Fitness center facility.",
#             },

#             {
#                 "name": "Kids Club",
#                 "code": "KIDS_CLUB",
#                 "description": "Children's club and activities.",
#             },

#             {
#                 "name": "Water Sports",
#                 "code": "WATER_SPORTS",
#                 "description": "Water sports activities.",
#             },

#             {
#                 "name": "Indoor Swimming Pool",
#                 "code": "INDOOR_POOL",
#                 "description": "Indoor swimming pool facility.",
#             },

#             {
#                 "name": "Conference Facilities",
#                 "code": "CONFERENCE_FACILITIES",
#                 "description": "Meeting and conference facilities.",
#             },

#             {
#                 "name": "Parking",
#                 "code": "PARKING",
#                 "description": "Guest parking facility.",
#             },
#         ]

#         facility_records = {}

#         for facility_data in facilities_data:

#             facility = get_or_create(
#                 db,
#                 HotelFacility,
#                 lookup={
#                     "code": facility_data["code"],
#                 },
#                 values={
#                     "name": facility_data["name"],
#                     "description": facility_data["description"],
#                     "is_active": True,
#                 },
#             )

#             facility_records[facility.code] = facility

#         # ------------------------------------------
#         # H. Link facilities to hotels
#         # ------------------------------------------
#         #
#         # These assignments are sample development
#         # data used to test hotel facility queries.
#         #
#         # Replace them with verified hotel data
#         # before production.
#         # ------------------------------------------

#         hotel_facility_mapping = {

#             "Rixos Montaza Alexandria": [
#                 "PRIVATE_BEACH",
#                 "SWIMMING_POOL",
#                 "RESTAURANT",
#                 "SPA",
#                 "GYM",
#                 "KIDS_CLUB",
#                 "PARKING",
#             ],

#             "Rixos Premium Alamein": [
#                 "PRIVATE_BEACH",
#                 "SWIMMING_POOL",
#                 "RESTAURANT",
#                 "SPA",
#                 "GYM",
#                 "KIDS_CLUB",
#                 "WATER_SPORTS",
#                 "PARKING",
#             ],

#             "Rixos Premium Seagate": [
#                 "PRIVATE_BEACH",
#                 "SWIMMING_POOL",
#                 "RESTAURANT",
#                 "SPA",
#                 "GYM",
#                 "KIDS_CLUB",
#                 "WATER_SPORTS",
#                 "CONFERENCE_FACILITIES",
#                 "PARKING",
#             ],

#             "Rixos Premium Magawish Suites & Villas": [
#                 "PRIVATE_BEACH",
#                 "SWIMMING_POOL",
#                 "RESTAURANT",
#                 "SPA",
#                 "GYM",
#                 "KIDS_CLUB",
#                 "WATER_SPORTS",
#                 "PARKING",
#             ],

#             "Rixos Radamis Sharm El Sheikh": [
#                 "PRIVATE_BEACH",
#                 "SWIMMING_POOL",
#                 "RESTAURANT",
#                 "SPA",
#                 "GYM",
#                 "KIDS_CLUB",
#                 "WATER_SPORTS",
#                 "CONFERENCE_FACILITIES",
#                 "PARKING",
#             ],

#             "Rixos Sharm El Sheikh": [
#                 "PRIVATE_BEACH",
#                 "SWIMMING_POOL",
#                 "RESTAURANT",
#                 "SPA",
#                 "GYM",
#                 "KIDS_CLUB",
#                 "WATER_SPORTS",
#                 "PARKING",
#             ],

#             "Club Privé by Rixos Sharm El Sheikh": [
#                 "PRIVATE_BEACH",
#                 "SWIMMING_POOL",
#                 "RESTAURANT",
#                 "SPA",
#                 "GYM",
#                 "PARKING",
#             ],

#             "Rixos Alamein": [
#                 "PRIVATE_BEACH",
#                 "SWIMMING_POOL",
#                 "RESTAURANT",
#                 "SPA",
#                 "GYM",
#                 "KIDS_CLUB",
#                 "PARKING",
#             ],
#         }

#         hotel_facility_links_count = 0

#         for property_name, facility_codes in hotel_facility_mapping.items():

#             hotel_property = properties[property_name]

#             for facility_code in facility_codes:

#                 facility = facility_records[facility_code]

#                 get_or_create(
#                     db,
#                     HotelPropertyFacility,
#                     lookup={
#                         "property_id": hotel_property.id,
#                         "facility_id": facility.id,
#                     },
#                     values={
#                         "description": None,
#                         "is_available": True,
#                     },
#                 )

#                 hotel_facility_links_count += 1

#         # ------------------------------------------
#         # I. Demo rate plans
#         # ------------------------------------------

#         rate_plans = []

#         for room_type in room_type_records:

#             flexible_plan = get_or_create(
#                 db,
#                 RatePlan,
#                 lookup={
#                     "room_type_id": room_type.id,
#                     "code": "DEMO-FLEX",
#                 },
#                 values={
#                     "name": "DEMO - Flexible Rate",
#                     "description": (
#                         "DEMO DATA - Flexible rate plan. "
#                         "Not an official hotel policy."
#                     ),
#                     "meal_plan": "BREAKFAST",
#                     "free_cancellation_before_hours": 168,
#                     "cancellation_fee_type": "PERCENTAGE",
#                     "cancellation_fee_percentage": Decimal("50"),
#                     "cancellation_fee_amount": None,
#                     "no_show_fee_percentage": Decimal("100"),
#                     "requires_prepayment": False,
#                     "cancellation_policy": (
#                         "DEMO ONLY - Free cancellation until "
#                         "7 days before arrival. Demo fees may "
#                         "apply after that deadline."
#                     ),
#                     "is_active": True,
#                 },
#             )

#             non_refundable_plan = get_or_create(
#                 db,
#                 RatePlan,
#                 lookup={
#                     "room_type_id": room_type.id,
#                     "code": "DEMO-NRF",
#                 },
#                 values={
#                     "name": "DEMO - Non-Refundable Rate",
#                     "description": (
#                         "DEMO DATA - Non-refundable rate plan. "
#                         "Not an official hotel policy."
#                     ),
#                     "meal_plan": "BREAKFAST",
#                     "free_cancellation_before_hours": 0,
#                     "cancellation_fee_type": "FULL_STAY",
#                     "cancellation_fee_percentage": None,
#                     "cancellation_fee_amount": None,
#                     "no_show_fee_percentage": Decimal("100"),
#                     "requires_prepayment": True,
#                     "cancellation_policy": (
#                         "DEMO ONLY - This demo plan is "
#                         "non-refundable."
#                     ),
#                     "is_active": True,
#                 },
#             )

#             rate_plans.append(
#                 (room_type, flexible_plan, non_refundable_plan)
#             )

#         today = date.today()

#         # ------------------------------------------
#         # Date-specific sample rates and inventory are no longer seeded.


#         # ------------------------------------------

#         demo_promotion = get_or_create(
#             db,
#             Promotion,
#             lookup={
#                 "code": "DEMO10",
#             },
#             values={
#                 "name": "DEMO - Rixos 10% Offer",
#                 "description": (
#                     "DEMO DATA - Temporary 10% demo promotion. "
#                     "Not an official Rixos offer."
#                 ),
#                 "discount_type": "PERCENTAGE",
#                 "discount_value": Decimal("10"),
#                 "start_date": today,
#                 "end_date": today + timedelta(days=30),
#                 "terms_and_conditions": (
#                     "DEMO ONLY - Replace these terms with "
#                     "official hotel promotion terms."
#                 ),
#                 "is_active": True,
#             },
#         )

#         for room_type, flexible_plan, non_refundable_plan in rate_plans:

#             get_or_create(
#                 db,
#                 PromotionRoomType,
#                 lookup={
#                     "promotion_id": demo_promotion.id,
#                     "room_type_id": room_type.id,
#                 },
#             )

#             get_or_create(
#                 db,
#                 PromotionRatePlan,
#                 lookup={
#                     "promotion_id": demo_promotion.id,
#                     "rate_plan_id": flexible_plan.id,
#                 },
#             )

#             get_or_create(
#                 db,
#                 PromotionRatePlan,
#                 lookup={
#                     "promotion_id": demo_promotion.id,
#                     "rate_plan_id": non_refundable_plan.id,
#                 },
#             )

#         # ------------------------------------------
#         # L. Commit all changes
#         # ------------------------------------------

#         from app.services.base_price_service import ensure_sample_room_base_prices
#         sample_prices_added = ensure_sample_room_base_prices(db)

#         db.commit()

#         print("===================================")
#         print("RIXOS DATABASE SEED COMPLETED")
#         print("===================================")

#         print(f"Brand: {rixos_brand.name}")
#         print(f"Cities: {len(cities)}")
#         print(f"Hotels: {len(properties)}")
#         print(f"Room types: {len(room_type_records)}")
#         print(f"Room features: {len(feature_records)}")
#         print("Room feature links: 3")
#         print(f"Hotel facilities: {len(facility_records)}")
#         print(
#             f"Hotel facility links: "
#             f"{hotel_facility_links_count}"
#         )
#         print(f"Rate plans: {len(rate_plans) * 2}")
#         print(f"Missing sample room base prices added: {sample_prices_added}")
#         print("Promotion: DEMO10")
#         print("Currency: EGP")
#         print("===================================")

#         print(
#             "WARNING: Some hotel facility assignments, "
#             "prices, inventory, policies and promotions "
#             "are sample development data."
#         )

#     except Exception:
#         db.rollback()
#         raise

#     finally:
#         db.close()


# # ==================================================
# # 3. Run seed file directly
# # ==================================================

# if __name__ == "__main__":
#     seed_database()
