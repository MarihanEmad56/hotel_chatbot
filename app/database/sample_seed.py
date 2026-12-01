# """Idempotently expand the local concierge database with labeled sample data.

# All generated operational records are marked SAMPLE. Official contacts and
# official property websites remain null until supplied by the hotel.
# """
# from __future__ import annotations

# import re
# import zlib
# from datetime import date, datetime, time, timedelta
# from decimal import Decimal
# from zoneinfo import ZoneInfo

# from sqlalchemy import select
# from sqlalchemy.dialects.postgresql import insert

# from app.database.models import (
#     HotelBrand, HotelContact, HotelFAQ, HotelFacility,
#     HotelPolicy, HotelProfile, HotelProperty, HotelPropertyFacility,
#     HotelRestaurant, Promotion, PromotionRatePlan,
#     PromotionRoomType, RatePlan, RoomFeature, RoomType, RoomTypeFeature,
# )
# from app.database.session import SessionLocal


# SAMPLE = "SAMPLE"

# HOTEL_PROFILES = {
#     1: {
#         "description": "A coastal city retreat set within landscaped historic gardens in Alexandria, with heritage-inspired public spaces, Mediterranean dining, beach access, and a choice of contemporary rooms and suites.",
#         "category": "Luxury coastal city resort", "rating": 5,
#         "highlights": ["Mediterranean setting", "Landscaped gardens", "Heritage-inspired architecture", "Beach access"],
#         "checkin": time(15), "checkout": time(12), "reception": "24-hour reception",
#         "accessibility": "Step-free routes and selected accessible room features are listed; confirm arrangements with the hotel.",
#         "services": "Concierge, dining, leisure, and family services.",
#     },
#     2: {
#         "description": "A modern Mediterranean beachfront resort in New Alamein, with a varied suite portfolio, family accommodation, swimming pools, and dining venues designed around the North Coast setting.",
#         "category": "Luxury beachfront resort", "rating": 5,
#         "highlights": ["Mediterranean beachfront setting", "Suites and family accommodation", "Pools", "Dining venues"],
#         "checkin": time(15), "checkout": time(12), "reception": "24-hour reception",
#         "accessibility": "Selected accessible routes and room attributes are listed; confirm exact arrangements.",
#         "services": "Concierge, family, dining, and leisure services.",
#     },
#     3: {
#         "description": "A family-oriented resort concept in Nabq Bay, Sharm El Sheikh, with a broad room mix, pool areas, children’s activities, water-based recreation, and a range of dining styles.",
#         "category": "Luxury family beach resort", "rating": 5,
#         "highlights": ["Nabq Bay setting", "Family accommodation", "Pool and water recreation", "Multiple dining styles"],
#         "checkin": time(15), "checkout": time(12), "reception": "24-hour reception",
#         "accessibility": "Accessibility information is listed for selected accommodation; confirm the route and room before travel.",
#         "services": "Family, concierge, dining, and recreation services.",
#     },
#     4: {
#         "description": "An all-suite and villa resort concept in Hurghada, organized around gardens, lagoon-style pools, outdoor living, and relaxed Red Sea dining.",
#         "category": "Luxury suites and villas resort", "rating": 5,
#         "highlights": ["Suites and villas", "Lagoon-style pool setting", "Outdoor living", "Red Sea dining"],
#         "checkin": time(15), "checkout": time(12), "reception": "24-hour reception",
#         "accessibility": "Accessibility features vary by room type; confirm before booking.",
#         "services": "Concierge, villa, dining, and leisure services.",
#     },
#     5: {
#         "description": "A multi-zone resort concept in Sharm El Sheikh with accommodation suited to couples and families, a mix of pool and beach settings, and distinct dining and entertainment areas.",
#         "category": "Luxury resort", "rating": 5,
#         "highlights": ["Multiple resort zones", "Couple and family room options", "Beach and pool settings", "Dining and entertainment"],
#         "checkin": time(15), "checkout": time(12), "reception": "24-hour reception",
#         "accessibility": "Accessibility arrangements differ by zone and room; confirm the specific route and accommodation.",
#         "services": "Concierge, dining, family, and entertainment services.",
#     },
#     6: {
#         "description": "A Red Sea resort concept in Nabq Bay with contemporary rooms and suites, landscaped pool areas, beach recreation, wellness, and evening entertainment.",
#         "category": "Luxury Red Sea resort", "rating": 5,
#         "highlights": ["Nabq Bay setting", "Pool and beach recreation", "Wellness", "Evening entertainment"],
#         "checkin": time(15), "checkout": time(12), "reception": "24-hour reception",
#         "accessibility": "Accessibility features vary by accommodation; contact the hotel to confirm requirements.",
#         "services": "Concierge, wellness, dining, and recreation services.",
#     },
#     7: {
#         "description": "A private villa retreat concept within Sharm El Sheikh, with multi-bedroom layouts, personal outdoor space, dedicated host-style service, and access to selected resort facilities.",
#         "category": "Luxury private villa retreat", "rating": 5,
#         "highlights": ["Private villa layouts", "Multi-bedroom accommodation", "Outdoor living", "Dedicated host service"],
#         "checkin": time(15), "checkout": time(12), "reception": "24-hour resort reception",
#         "accessibility": "Villa access and step-free layouts vary; confirm the specific villa configuration.",
#         "services": "Villa host, dining, and resort-access services.",
#     },
#     8: {
#         "description": "A relaxed North Coast resort concept near Alamein, combining garden and sea-view accommodation with family suites, pools, dining, and beach activities.",
#         "category": "Luxury coastal resort", "rating": 5,
#         "highlights": ["North Coast setting", "Garden and sea-view rooms", "Family suites", "Pools and beach activities"],
#         "checkin": time(15), "checkout": time(12), "reception": "24-hour reception",
#         "accessibility": "Accessibility information varies by room type and public area; confirm before arrival.",
#         "services": "Family, concierge, dining, and beach services.",
#     },
# }

# ROOM_RENAMES = {
#     3: {
#         "Superior Room (DEMO)": "Superior Room Garden View",
#         "Deluxe Room (DEMO)": "Deluxe Room Sea View",
#         "Premium Room (DEMO)": "Premium Room Pool View",
#         "Family Room (DEMO)": "Family Room Garden View",
#         "Suite (DEMO)": "Junior Suite Sea View",
#     },
#     6: {
#         "Standard Room (DEMO)": "Standard Room Garden View",
#         "Deluxe Room (DEMO)": "Deluxe Room Sea View",
#         "Premium Room (DEMO)": "Premium Room Pool View",
#         "Suite (DEMO)": "Junior Suite Sea View",
#     },
#     7: {
#         "Private Villa (DEMO)": "Signature Private Pool Villa",
#         "One Bedroom Villa (DEMO)": "One Bedroom Pool Villa",
#         "Two Bedroom Villa (DEMO)": "Two Bedroom Pool Villa",
#         "Three Bedroom Villa (DEMO)": "Three Bedroom Garden Villa",
#     },
#     8: {
#         "Standard Room (DEMO)": "Standard Room Garden View",
#         "Deluxe Room (DEMO)": "Deluxe Room Sea View",
#         "Sea View Room (DEMO)": "Premium Room Panoramic Sea View",
#         "Suite (DEMO)": "One Bedroom Suite Garden View",
#     },
# }

# EXTRA_ROOMS = {
#     3: ["One Bedroom Family Suite", "Swim-Up Junior Suite", "Two Bedroom Family Suite"],
#     6: ["One Bedroom Garden Suite", "Family Pool View Suite", "Accessible Deluxe Room", "Two Bedroom Family Suite"],
#     7: ["Four Bedroom Signature Villa", "Family Pool Villa", "Garden Residence Villa", "Accessible One Bedroom Villa"],
#     8: ["Junior Suite Sea View", "Family Suite Garden View", "Accessible Deluxe Room", "Two Bedroom Family Suite"],
# }

# HOTEL_MULTIPLIERS = {1: 1.05, 2: 1.35, 3: 1.25, 4: 1.20, 5: 1.10, 6: 1.15, 7: 1.70, 8: 1.0}

# FEATURES = [
#     ("WIFI", "Wi-Fi", "Connectivity", "Wireless internet access in the accommodation."),
#     ("AIR_CONDITIONING", "Individually Controlled Air Conditioning", "Comfort", "Guest-controlled cooling for the room."),
#     ("SMART_TV", "Smart Television", "Entertainment", "Television with connected entertainment functions."),
#     ("SAFE", "In-Room Safe", "Comfort", "Secure storage for personal belongings."),
#     ("MINI_BAR", "Minibar", "Refreshments", "In-room chilled refreshments; consumption conditions vary by rate."),
#     ("COFFEE_TEA", "Coffee and Tea Facilities", "Refreshments", "In-room coffee and tea preparation facilities."),
#     ("ESPRESSO_MACHINE", "Espresso Machine", "Refreshments", "Espresso machine in selected accommodation."),
#     ("WORK_DESK", "Work Desk", "Work", "Dedicated writing or laptop work surface."),
#     ("BATHROBES", "Bathrobes and Slippers", "Bathroom", "Bathrobes and slippers supplied in the accommodation."),
#     ("HAIR_DRYER", "Hair Dryer", "Bathroom", "Hair dryer provided in the bathroom."),
#     ("WALK_IN_SHOWER", "Walk-In Shower", "Bathroom", "Separate walk-in shower area."),
#     ("BATHTUB", "Bathtub", "Bathroom", "Bathtub in the bathroom."),
#     ("JACUZZI", "Jacuzzi", "Bathroom", "Jacuzzi in selected accommodation."),
#     ("BALCONY", "Balcony", "Outdoor Space", "Private balcony connected to the accommodation."),
#     ("TERRACE", "Terrace", "Outdoor Space", "Private terrace connected to the accommodation."),
#     ("SEA_VIEW", "Sea View", "View", "Sea-facing outlook from the accommodation."),
#     ("GARDEN_VIEW", "Garden View", "View", "Outlook over landscaped gardens."),
#     ("POOL_VIEW", "Pool View", "View", "Outlook over a pool area."),
#     ("PANORAMIC_VIEW", "Panoramic View", "View", "Wide coastal or resort outlook, as described for the room."),
#     ("BEACH_ACCESS", "Beach Access", "Location", "Access to the resort beach area."),
#     ("BEACHFRONT", "Beachfront Setting", "Location", "Accommodation positioned directly beside the beach area."),
#     ("SWIM_UP", "Swim-Up Access", "Pool", "Direct access from the terrace to a shared pool area."),
#     ("PRIVATE_POOL", "Private Pool", "Pool", "Private pool assigned to the accommodation."),
#     ("LIVING_AREA", "Separate Living Area", "Layout", "Separate sitting area within the accommodation."),
#     ("DINING_AREA", "Dining Area", "Layout", "Dedicated dining space within the accommodation."),
#     ("KITCHENETTE", "Kitchenette", "Kitchen", "Compact food preparation area."),
#     ("FULL_KITCHEN", "Full Kitchen", "Kitchen", "Full kitchen for self-catering."),
#     ("WASHING_MACHINE", "Washing Machine", "Laundry", "Washing machine within selected villa accommodation."),
#     ("CONNECTING_ROOMS", "Connecting Rooms", "Family", "Connecting-room configuration on request, subject to allocation."),
#     ("BABY_COT", "Baby Cot on Request", "Family", "Baby cot request subject to confirmation and availability."),
#     ("ACCESSIBLE_BATHROOM", "Accessible Bathroom", "Accessibility", "Accessible bathroom features in selected room types."),
#     ("STEP_FREE_ACCESS", "Step-Free Access", "Accessibility", "Step-free route or entry for the selected accommodation."),
# ]

# FACILITIES = [
#     ("SWIMMING_POOL", "Swimming Pools", "Pool", "Outdoor leisure pools with family and relaxation zones."),
#     ("KIDS_POOL", "Children's Pool", "Pool", "Shallow pool area for younger guests, with adult supervision required."),
#     ("PRIVATE_BEACH", "Private Beach", "Beach", "Resort beach area with loungers and seasonal beach service."),
#     ("BEACH_CLUB", "Beach Club", "Beach", "Beachside seating and refreshments during operating hours."),
#     ("SPA", "Spa and Wellness Centre", "Wellness", "Treatment rooms, relaxation areas, and selected wellness facilities."),
#     ("GYM", "Fitness Centre", "Fitness", "Fitness equipment and exercise space for hotel guests."),
#     ("KIDS_CLUB", "Kids' Club", "Family", "Supervised activities for children during scheduled sessions."),
#     ("WATER_SPORTS", "Water Sports Centre", "Recreation", "Selected non-motorized and motorized water activities; charges may apply."),
#     ("ENTERTAINMENT", "Evening Entertainment", "Entertainment", "Scheduled music and entertainment activities."),
#     ("AQUA_PARK", "Water Park", "Recreation", "Water slides and splash areas with posted height and supervision rules."),
#     ("RESTAURANT", "Restaurants and Bars", "Dining", "A selection of buffet, à la carte, and lounge venues."),
#     ("ROOM_SERVICE", "In-Room Dining", "Dining", "In-room dining service during published operating hours."),
#     ("CONCIERGE", "Concierge Desk", "Guest Service", "Guest assistance for hotel services and local arrangements."),
#     ("LAUNDRY", "Laundry Service", "Guest Service", "Laundry and pressing service; additional charges may apply."),
#     ("AIRPORT_TRANSFER", "Airport Transfers", "Transport", "Pre-arranged airport transfers; subject to availability and charge."),
#     ("PARKING", "Guest Parking", "Transport", "Guest parking area subject to capacity and local arrangements."),
#     ("MEETING_ROOMS", "Meeting Rooms", "Business", "Meeting spaces with configurable layouts and event support."),
#     ("SHUTTLE", "Resort Shuttle", "Transport", "Internal resort shuttle on selected routes and operating hours."),
#     ("SPORTS_COURTS", "Sports Courts", "Recreation", "Outdoor courts for scheduled recreational use."),
#     ("LIBRARY_LOUNGE", "Library Lounge", "Guest Service", "Quiet lounge space for reading and relaxation."),
# ]

# FACILITY_BY_HOTEL = {
#     1: ["SWIMMING_POOL", "KIDS_POOL", "PRIVATE_BEACH", "SPA", "GYM", "RESTAURANT", "ROOM_SERVICE", "CONCIERGE", "LAUNDRY", "PARKING", "MEETING_ROOMS", "ENTERTAINMENT"],
#     2: ["SWIMMING_POOL", "KIDS_POOL", "PRIVATE_BEACH", "BEACH_CLUB", "SPA", "GYM", "KIDS_CLUB", "WATER_SPORTS", "RESTAURANT", "ROOM_SERVICE", "CONCIERGE", "AIRPORT_TRANSFER", "PARKING", "ENTERTAINMENT", "SPORTS_COURTS"],
#     3: ["SWIMMING_POOL", "KIDS_POOL", "PRIVATE_BEACH", "BEACH_CLUB", "SPA", "GYM", "KIDS_CLUB", "WATER_SPORTS", "AQUA_PARK", "RESTAURANT", "ROOM_SERVICE", "CONCIERGE", "LAUNDRY", "AIRPORT_TRANSFER", "PARKING", "ENTERTAINMENT", "SHUTTLE", "SPORTS_COURTS"],
#     4: ["SWIMMING_POOL", "KIDS_POOL", "SPA", "GYM", "KIDS_CLUB", "WATER_SPORTS", "RESTAURANT", "ROOM_SERVICE", "CONCIERGE", "LAUNDRY", "AIRPORT_TRANSFER", "PARKING", "ENTERTAINMENT", "SHUTTLE", "SPORTS_COURTS"],
#     5: ["SWIMMING_POOL", "KIDS_POOL", "PRIVATE_BEACH", "BEACH_CLUB", "SPA", "GYM", "KIDS_CLUB", "WATER_SPORTS", "AQUA_PARK", "RESTAURANT", "ROOM_SERVICE", "CONCIERGE", "LAUNDRY", "AIRPORT_TRANSFER", "PARKING", "ENTERTAINMENT", "SHUTTLE", "SPORTS_COURTS"],
#     6: ["SWIMMING_POOL", "KIDS_POOL", "PRIVATE_BEACH", "SPA", "GYM", "KIDS_CLUB", "WATER_SPORTS", "RESTAURANT", "ROOM_SERVICE", "CONCIERGE", "AIRPORT_TRANSFER", "PARKING", "ENTERTAINMENT", "SPORTS_COURTS"],
#     7: ["SWIMMING_POOL", "PRIVATE_BEACH", "SPA", "GYM", "RESTAURANT", "ROOM_SERVICE", "CONCIERGE", "LAUNDRY", "AIRPORT_TRANSFER", "PARKING", "ENTERTAINMENT", "LIBRARY_LOUNGE"],
#     8: ["SWIMMING_POOL", "KIDS_POOL", "PRIVATE_BEACH", "BEACH_CLUB", "SPA", "GYM", "KIDS_CLUB", "RESTAURANT", "ROOM_SERVICE", "CONCIERGE", "AIRPORT_TRANSFER", "PARKING", "ENTERTAINMENT", "SPORTS_COURTS"],
# }

# RESTAURANTS = {
#     1: [
#         ("The Garden Table", "All-Day Dining", "International and Egyptian"),
#         ("Nariman Pavilion", "À La Carte", "Levantine"),
#         ("Azure Coast", "Seafood Grill", "Mediterranean seafood"),
#         ("The Palace Lounge", "Lounge", "Tea, coffee, and patisserie"),
#     ],
#     2: [
#         ("Salt & Shore", "All-Day Dining", "Mediterranean"),
#         ("Olive Grove", "À La Carte", "Italian"),
#         ("Blue Waters Grill", "Seafood Grill", "Seafood"),
#         ("Dune Lounge", "Lounge", "Light bites and refreshments"),
#         ("The Market", "Buffet", "International"),
#     ],
#     3: [
#         ("Turquoise Kitchen", "Buffet", "International"),
#         ("Sakura Pavilion", "À La Carte", "Japanese-inspired"),
#         ("Anatolia Table", "À La Carte", "Turkish"),
#         ("Citrus Beach Grill", "Beach Grill", "Mediterranean grill"),
#         ("Nabq Lounge", "Lounge", "Drinks and light snacks"),
#     ],
#     4: [
#         ("Lagoon Table", "All-Day Dining", "International"),
#         ("La Brise", "À La Carte", "Mediterranean"),
#         ("Fuego Grill", "Grill", "Open-fire grill"),
#         ("Palma Café", "Café", "Coffee and pastries"),
#     ],
#     5: [
#         ("Tirana Market", "Buffet", "International"),
#         ("Blue Planet Kitchen", "All-Day Dining", "International and family favourites"),
#         ("Lotus Room", "À La Carte", "Asian-inspired"),
#         ("Saffron House", "À La Carte", "Middle Eastern"),
#         ("Beachside Ember", "Beach Grill", "Grilled seafood and vegetables"),
#     ],
#     6: [
#         ("The Reef Table", "Buffet", "International"),
#         ("Lalezar Kitchen", "À La Carte", "Turkish and Mediterranean"),
#         ("Coral Grill", "Grill", "Seafood and grill"),
#         ("Sunset Lounge", "Lounge", "Drinks and light bites"),
#     ],
#     7: [
#         ("Villa Dining Room", "In-Villa Dining", "International and Egyptian"),
#         ("The Courtyard", "À La Carte", "Mediterranean"),
#         ("Palm Pavilion", "Lounge", "Tea, coffee, and refreshments"),
#         ("Private Beach Grill", "Beach Grill", "Seafood and grill"),
#     ],
#     8: [
#         ("Alamein Market", "Buffet", "International"),
#         ("Coastal Olive", "À La Carte", "Mediterranean"),
#         ("Sea Glass Grill", "Seafood Grill", "Seafood"),
#         ("North Coast Café", "Café", "Coffee and pastries"),
#     ],
# }

# POLICY_TYPES = [
#     ("CHECK_IN", "Arrival and departure", "Check-in begins at 15:00 and check-out is by 12:00. Early arrival and late departure are subject to availability and may carry a charge.", {"check_in": "15:00", "check_out": "12:00"}),
#     ("CANCELLATION", "Cancellation", "Flexible-rate bookings may be cancelled without charge until seven days before arrival. Later cancellation may incur a one-night charge; the booked rate terms take precedence.", {"free_cancellation_until_days": 7, "late_fee": "one night", "rate_plan_overrides": True}),
#     ("MODIFICATION", "Reservation changes", "Reservation changes are subject to availability and the conditions of the selected rate. A change may alter the nightly price.", {"subject_to_availability": True}),
#     ("CHILDREN", "Children and occupancy", "Children are welcome. Maximum occupancy and child capacity vary by room type; each room category has its own listed capacity.", {"capacity_source": "room_type"}),
#     ("EXTRA_BED", "Extra beds and baby cots", "Extra-bed and cot requests must be made in advance and are subject to room layout, availability, and any applicable charge.", {"pre_request": True}),
#     ("PETS", "Pets", "Pets are not accommodated, except where applicable law requires otherwise. Confirm service-animal arrangements directly with the hotel.", {"pets_allowed": False, "service_animal_confirmation": True}),
#     ("SMOKING", "Smoking", "Guest rooms are non-smoking. Smoking is permitted only in designated outdoor areas where provided.", {"guest_rooms_smoking": False}),
#     ("DEPOSIT", "Deposit and payment", "A payment card may be requested to guarantee the stay, and a pre-authorisation may be taken at arrival. Actual requirements depend on the selected rate.", {"pre_authorisation": True, "rate_plan_overrides": True}),
#     ("IDENTIFICATION", "Guest identification", "Each adult guest should present valid identification at check-in. Requirements for international guests may differ.", {"adult_identification": True}),
#     ("POOL", "Pool and beach safety", "Children must be supervised by a responsible adult in pool and beach areas. Facility hours and seasonal access are subject to posted notices.", {"children_supervision": True}),
#     ("DRESS_CODE", "Restaurant dress", "Resort-smart attire is requested in evening à la carte venues; swimwear is not suitable in indoor dining rooms.", {"evening_venues": "resort-smart"}),
#     ("ACCESSIBILITY", "Accessibility requests", "Accessibility needs should be shared before arrival so the hotel can confirm the most suitable route, room, and assistance.", {"advance_notice_recommended": True}),
# ]

# FAQ_PAIRS = [
#     ("rooms", "Which room types can I compare?", "I can compare the room categories, occupancy, layout, outlook, and registered amenities shown for this property."),
#     ("family", "Which rooms suit a family?", "Room suitability depends on the registered adult and child capacity. Share your party size and I can narrow the options."),
#     ("rates", "What is included in the rate?", "Inclusions depend on the selected rate plan. The plan lists its meal basis, included services, and conditions."),
#     ("availability", "Can you check availability?", "Yes. Please share your check-in and check-out dates, number of adults, children, and rooms required."),
#     ("policies", "What time is check-in?", "The listed check-in time is indicative; please confirm current arrangements with the hotel."),
#     ("facilities", "What facilities are available?", "Facilities vary by property. I can share the facilities linked to the hotel you select."),
#     ("dining", "Do I need to reserve a restaurant?", "Reservation conditions vary by venue and are shown with each restaurant where specified."),
#     ("offers", "Can an offer be combined with another offer?", "Combination rules are shown on each offer when the hotel has supplied them."),
#     ("contact", "Can you give me the official hotel contact?", "Official contact details are not yet confirmed. Please use a contact channel published by the hotel."),
#     ("transport", "Can you arrange airport transportation?", "Transport options depend on the selected property. Service information is indicative and should be confirmed with the hotel."),
# ]

# FAQ_AR = [
#     ("rooms", "ما أنواع الغرف التي يمكنني مقارنتها؟", "يمكنني مقارنة فئات الغرف والسعة والتصميم والإطلالة والميزات المسجلة لهذا الفندق."),
#     ("family", "ما الغرف المناسبة للعائلات؟", "تعتمد ملاءمة الغرفة على السعة المسجلة للبالغين والأطفال. اذكر عدد أفراد مجموعتك لأساعدك في تحديد الخيارات."),
#     ("rates", "ما الذي يشمله السعر؟", "تختلف المزايا حسب خطة السعر. توضح الخطة نوع الوجبات والخدمات المشمولة والشروط."),
#     ("availability", "هل يمكنكم التحقق من التوافر؟", "نعم. أرسل تاريخي الوصول والمغادرة وعدد البالغين والأطفال والغرف المطلوبة."),
#     ("policies", "ما موعد تسجيل الوصول؟", "موعد تسجيل الوصول المدرج إرشادي؛ يُرجى تأكيد الترتيبات الحالية مع الفندق."),
#     ("facilities", "ما المرافق المتاحة؟", "تختلف المرافق حسب الفندق. يمكنني عرض المرافق المرتبطة بالفرع الذي تختاره."),
#     ("dining", "هل أحتاج إلى حجز المطعم؟", "تختلف شروط الحجز حسب المطعم، وتظهر عند توفرها في معلومات كل مطعم."),
#     ("offers", "هل يمكن الجمع بين عرضين؟", "تُعرض قواعد الجمع ضمن كل عرض عندما تكون مسجلة لدى الفندق."),
#     ("contact", "هل يمكنكم تزويدي بجهة الاتصال الرسمية؟", "بيانات الاتصال الرسمية غير مؤكدة بعد. يُرجى استخدام وسيلة اتصال منشورة من الفندق."),
#     ("transport", "هل يمكن ترتيب النقل من المطار؟", "تختلف خيارات النقل حسب الفندق. معلومات الخدمة إرشادية ويجب تأكيدها مع الفندق."),
# ]


# def _upsert(db, model, keys: dict, values: dict):
#     obj = db.scalar(select(model).filter_by(**keys))
#     if obj is None:
#         obj = model(**keys, **values)
#         db.add(obj)
#         db.flush()
#     else:
#         # Officially verified records always win over illustrative seed values.
#         # This allows the seed command to remain safe after the official-data
#         # replacement without erasing verified content on a later run.
#         if getattr(obj, "data_status", None) == "VERIFIED":
#             return obj
#         for key, value in values.items():
#             setattr(obj, key, value)
#     return obj


# def _room_specs(hotel_id: int, name: str, existing_category: str | None) -> dict:
#     normalized = name.casefold()
#     villa = "villa" in normalized or "residence" in normalized
#     bungalow = "bungalow" in normalized or "chalet" in normalized
#     suite = "suite" in normalized or "studio" in normalized
#     accommodation = "VILLA" if villa else "BUNGALOW" if bungalow else "SUITE" if suite else "ROOM"
#     category = existing_category
#     if not category:
#         category = next((value for token, value in [
#             ("presidential", "PRESIDENTIAL"), ("royal", "ROYAL"),
#             ("executive", "EXECUTIVE"), ("family", "FAMILY"),
#             ("premium", "PREMIUM"), ("deluxe", "DELUXE"),
#             ("superior", "SUPERIOR"), ("standard", "STANDARD"),
#             ("junior", "JUNIOR_SUITE"), ("suite", "SUITE"),
#             ("villa", "VILLA"), ("bungalow", "BUNGALOW"),
#         ] if token in normalized), "DELUXE")
#     bedroom_match = re.search(r"\b(one|two|three|four|1|2|3|4) bedroom\b", normalized)
#     bedroom_count = {"one": 1, "two": 2, "three": 3, "four": 4}.get(bedroom_match.group(1), None) if bedroom_match else None
#     if bedroom_match and bedroom_match.group(1).isdigit(): bedroom_count = int(bedroom_match.group(1))
#     if bedroom_count is None: bedroom_count = 1
#     crc = zlib.crc32(name.encode("utf-8"))
#     base = 34 + crc % 13
#     size = base + (18 if suite else 45 if villa else 0) + 14 * max(0, bedroom_count - 1)
#     if category in {"PRESIDENTIAL", "ROYAL", "VILLA"}: size += 30
#     adults = min(8, 2 + max(0, bedroom_count - 1) * 2 + (1 if category in {"FAMILY", "EXECUTIVE", "PRESIDENTIAL", "ROYAL"} else 0))
#     children = min(5, 1 + max(0, bedroom_count - 1))
#     view = next((label for token, label in [
#         ("panoramic", "Panoramic Sea View"), ("sea view", "Sea View"),
#         ("beach side", "Beach Side View"), ("garden view", "Garden View"),
#         ("park view", "Park View"), ("pool view", "Pool View"),
#         ("lagoon", "Lagoon View"), ("beach front", "Beachfront"),
#     ] if token in normalized), "Resort View")
#     if "twin" in normalized: bed = "2 Twin Beds"
#     elif "king" in normalized: bed = "1 King Bed"
#     elif villa and bedroom_count >= 2: bed = "1 King Bed and Twin Beds in Additional Bedrooms"
#     elif bedroom_count >= 2: bed = "1 King Bed in Main Bedroom and Twin Beds in Second Bedroom"
#     else: bed = "1 King Bed"
#     has_private_pool = villa and ("pool" in normalized or hotel_id == 7)
#     swim_up = "swim-up" in normalized or "swim up" in normalized
#     terrace = villa or bungalow or swim_up
#     balcony = not terrace and (crc % 5 != 0)
#     max_occupancy = adults + children
#     living = suite or villa or bungalow
#     dining = villa or bedroom_count >= 2
#     kitchenette = villa or (suite and bedroom_count >= 2)
#     bathroom_count = max(1, bedroom_count if villa else 1 + (bedroom_count - 1))
#     description = (
#         f"{name} is a {category.replace('_', ' ').lower()} {accommodation.lower()} in the {HOTEL_PROFILES[hotel_id]['category'].lower()} portfolio. "
#         f"The {size} m² layout has {bedroom_count} {'bedroom' if bedroom_count == 1 else 'bedrooms'} and {bathroom_count} {'bathroom' if bathroom_count == 1 else 'bathrooms'}, with {bed.lower()}. "
#         f"It accommodates up to {adults} adults and {children} children ({max_occupancy} guests total), with a {view.lower()}. "
#         f"The room includes {'a separate living area' if living else 'an open sleeping and sitting area'}"
#         f"{' and a dining area' if dining else ''}{' with a kitchenette' if kitchenette else ''}. "
#         f"{'A private pool is assigned to this villa.' if has_private_pool else 'Pool access, where offered, is through the linked facility or room feature.'} "
#         f"Layout, views, and amenities should be confirmed directly with the hotel."
#     )
#     return {
#         "description": description,
#         "accommodation_type": accommodation,
#         "room_category": category,
#         "bedroom_count": bedroom_count,
#         "max_adults": adults,
#         "max_children": children,
#         "max_occupancy": max_occupancy,
#         "room_size_sqm": Decimal(size),
#         "bed_type": bed,
#         "view_type": view,
#         "has_balcony": balcony,
#         "has_terrace": terrace,
#         "bathroom_count": bathroom_count,
#         "has_living_area": living,
#         "has_dining_area": dining,
#         "has_kitchenette": kitchenette,
#         "has_private_pool": has_private_pool,
#         "pool_access_type": (
#             "PRIVATE_POOL" if has_private_pool else "SWIM_UP_SHARED" if swim_up else None
#         ),
#         "pool_access_details": (
#             "Indicative sample: private pool access assigned to this accommodation."
#             if has_private_pool
#             else "Indicative sample: direct access to a shared pool; not a private pool."
#             if swim_up
#             else None
#         ),
#         "data_source_reference": "SAMPLE_SEED:_room_specs; synthetic demo values, not official hotel data",
#         "smoking_policy": "Non-smoking accommodation; smoking is limited to designated outdoor areas.",
#         "accessibility_information": "Step-free entry and accessible bathroom features are listed only for designated accessible room types." if "accessible" in normalized else None,
#         "included_services": ["Daily housekeeping", "In-room Wi-Fi", "Coffee and tea facilities"],
#         "is_active": True,
#         "data_status": SAMPLE,
#     }


# def _room_feature_codes(room: RoomType) -> set[str]:
#     name = room.name.casefold()
#     codes = {"WIFI", "AIR_CONDITIONING", "SMART_TV", "SAFE", "MINI_BAR", "COFFEE_TEA", "HAIR_DRYER", "WALK_IN_SHOWER"}
#     if room.room_category in {"SUITE", "JUNIOR_SUITE", "EXECUTIVE", "PRESIDENTIAL", "ROYAL", "FAMILY"} or room.accommodation_type in {"SUITE", "VILLA", "BUNGALOW", "CHALET"}:
#         codes |= {"ESPRESSO_MACHINE", "BATHROBES", "LIVING_AREA"}
#     if room.has_dining_area: codes.add("DINING_AREA")
#     if room.has_kitchenette: codes |= {"KITCHENETTE", "FULL_KITCHEN"} if room.accommodation_type == "VILLA" else {"KITCHENETTE"}
#     if room.has_private_pool: codes.add("PRIVATE_POOL")
#     if "swim-up" in name: codes.add("SWIM_UP")
#     if "beach access" in name or "beachfront" in name or "beach front" in name: codes |= {"BEACH_ACCESS", "BEACHFRONT"}
#     if room.view_type == "Sea View": codes.add("SEA_VIEW")
#     if room.view_type == "Garden View": codes.add("GARDEN_VIEW")
#     if room.view_type == "Pool View": codes.add("POOL_VIEW")
#     if room.view_type == "Panoramic Sea View": codes |= {"SEA_VIEW", "PANORAMIC_VIEW"}
#     if room.has_balcony: codes.add("BALCONY")
#     if room.has_terrace: codes.add("TERRACE")
#     if room.bedroom_count and room.bedroom_count >= 2: codes |= {"CONNECTING_ROOMS", "BABY_COT"}
#     if "accessible" in name: codes |= {"ACCESSIBLE_BATHROOM", "STEP_FREE_ACCESS"}
#     if room.accommodation_type == "VILLA": codes.add("WASHING_MACHINE")
#     if "jacuzzi" in name: codes.add("JACUZZI")
#     if zlib.crc32(room.name.encode("utf-8")) % 4 == 0: codes.add("BATHTUB")
#     return codes


# def _restaurant_description(hotel_name: str, name: str, venue_type: str, cuisine: str) -> str:
#     return f"{name} is a {venue_type.lower()} venue at {hotel_name}, serving {cuisine.lower()} in a relaxed resort setting. Menu, service times, and inclusion in meal plans should be confirmed with the hotel."


# def seed_sample_database() -> dict[str, int]:
#     db = SessionLocal()
#     stats = {"hotels": 0, "rooms": 0, "features": 0, "room_feature_links": 0,
#              "facilities": 0, "facility_links": 0, "restaurants": 0, "policies": 0,
#              "faqs": 0, "rate_plans": 0, "daily_rates": 0, "inventory": 0, "promotions": 0}
#     try:
#         hotels = {hotel.id: hotel for hotel in db.scalars(select(HotelProperty).where(HotelProperty.is_active.is_(True))).all()}
#         if set(HOTEL_PROFILES) - set(hotels):
#             raise RuntimeError(f"Expected active sample properties with ids {sorted(HOTEL_PROFILES)}; got {sorted(hotels)}")
#         today = datetime.now(ZoneInfo("Africa/Cairo")).date()

#         # Property profiles and sample/official contact separation.
#         for hotel_id, config in HOTEL_PROFILES.items():
#             hotel = hotels[hotel_id]
#             if hotel.data_status != "VERIFIED":
#                 hotel.data_status = SAMPLE
#             # Clearly non-routable examples let the UI demonstrate contact
#             # handling without implying an official hotel contact channel.
#             for contact_type, value in (
#                 ("PHONE", f"+20 000 000 {hotel_id:04d}"),
#                 ("EMAIL", f"concierge.property{hotel_id}@example.invalid"),
#             ):
#                 contact = db.scalar(
#                     select(HotelContact).where(
#                         HotelContact.property_id == hotel_id,
#                         HotelContact.contact_type == contact_type,
#                         HotelContact.data_status == SAMPLE,
#                     ).order_by(HotelContact.id)
#                 )
#                 if contact is None:
#                     contact = HotelContact(
#                         property_id=hotel_id,
#                         contact_type=contact_type,
#                         is_primary=True,
#                         data_status=SAMPLE,
#                     )
#                     db.add(contact)
#                 contact.label = "Illustrative contact; not official"
#                 contact.contact_value = value
#                 contact.is_primary = True
#                 contact.data_status = SAMPLE
#             profile = _upsert(db, HotelProfile, {"property_id": hotel_id}, {
#                 "description": config["description"], "hotel_category": config["category"],
#                 "star_rating": config["rating"], "highlights": config["highlights"],
#                 "check_in_time": config["checkin"], "check_out_time": config["checkout"],
#                 "reception_hours": config["reception"],
#                 "accessibility_information": config["accessibility"],
#                 "service_information": config["services"],
#                 "data_status": SAMPLE,
#             })
#             stats["hotels"] += 1

#         # Convert clearly labelled placeholder room names to distinct sample
#         # names, then complete the entire catalog with structured specs.
#         for hotel_id, name_map in ROOM_RENAMES.items():
#             for old_name, new_name in name_map.items():
#                 room = db.scalar(select(RoomType).where(RoomType.property_id == hotel_id, RoomType.name == old_name))
#                 if room is not None and room.data_status != "VERIFIED":
#                     room.name = new_name
#                     room.description = None
#         db.flush()
#         for hotel_id, names in EXTRA_ROOMS.items():
#             if hotels[hotel_id].data_status == "VERIFIED":
#                 continue
#             for name in names:
#                 if db.scalar(select(RoomType.id).where(RoomType.property_id == hotel_id, RoomType.name == name)) is None:
#                     room = RoomType(property_id=hotel_id, name=name, max_adults=2, max_children=1, data_status=SAMPLE)
#                     db.add(room)
#         db.flush()
#         room_rows = db.scalars(select(RoomType).where(RoomType.is_active.is_(True)).order_by(RoomType.property_id, RoomType.name)).all()
#         for room in room_rows:
#             if room.data_status == "VERIFIED":
#                 continue
#             values = _room_specs(room.property_id, room.name, room.room_category)
#             for key, value in values.items(): setattr(room, key, value)
#             stats["rooms"] += 1

#         # Normalized room amenity dictionary and hotel-specific links.
#         feature_records = {}
#         for code, name, category, description in FEATURES:
#             feature_records[code] = _upsert(db, RoomFeature, {"code": code}, {
#                 "name": name, "category": category, "description": description,
#                 "is_active": True, "data_status": SAMPLE,
#             })
#         db.flush()
#         stats["features"] = len(feature_records)
#         for room in room_rows:
#             if room.data_status == "VERIFIED":
#                 continue
#             for code in _room_feature_codes(room):
#                 feature = feature_records[code]
#                 link = _upsert(db, RoomTypeFeature, {"room_type_id": room.id, "feature_id": feature.id}, {
#                     "is_available": True, "data_status": SAMPLE,
#                     "conditions": "Confirm availability and any charge with the hotel.",
#                 })
#                 stats["room_feature_links"] += 1

#         # Facility dictionary and property-level assignment details.
#         facility_records = {}
#         for code, name, category, description in FACILITIES:
#             facility_records[code] = _upsert(db, HotelFacility, {"code": code}, {
#                 "name": name, "category": category, "description": description,
#                 "is_active": True, "data_status": SAMPLE,
#             })
#         db.flush()
#         stats["facilities"] = len(facility_records)
#         for hotel_id, codes in FACILITY_BY_HOTEL.items():
#             if hotels[hotel_id].data_status == "VERIFIED":
#                 continue
#             for code in codes:
#                 facility = facility_records[code]
#                 charge = code in {"SPA", "WATER_SPORTS", "AIRPORT_TRANSFER", "LAUNDRY"}
#                 hours = {"daily": "08:00-20:00"} if code in {"SWIMMING_POOL", "KIDS_POOL", "PRIVATE_BEACH", "BEACH_CLUB"} else {"daily": "09:00-18:00"}
#                 _upsert(db, HotelPropertyFacility, {"property_id": hotel_id, "facility_id": facility.id}, {
#                     "description": f"Indicative {facility.name.lower()} service; operating arrangements vary seasonally.",
#                     "location": "Resort grounds; exact location to be confirmed", "operating_hours": hours,
#                     "reservation_required": code in {"SPA", "WATER_SPORTS", "MEETING_ROOMS"},
#                     "additional_charge": charge, "is_available": True, "data_status": SAMPLE,
#                 })
#                 stats["facility_links"] += 1

#         # Restaurant and dining venues.
#         for hotel_id, venues in RESTAURANTS.items():
#             if hotels[hotel_id].data_status == "VERIFIED":
#                 continue
#             hotel_name = hotels[hotel_id].name
#             for name, venue_type, cuisine in venues:
#                 _upsert(db, HotelRestaurant, {"property_id": hotel_id, "name": name}, {
#                     "venue_type": venue_type, "cuisine": cuisine,
#                     "description": _restaurant_description(hotel_name, name, venue_type, cuisine),
#                     "location": "Resort dining area; exact venue location to be confirmed",
#                     "operating_hours": {"breakfast": "07:00-10:30", "dinner": "18:30-22:00"},
#                     "meal_periods": ["BREAKFAST", "DINNER"] if "Buffet" in venue_type or "All-Day" in venue_type else ["DINNER"],
#                     "reservation_required": venue_type in {"À La Carte", "In-Villa Dining"},
#                     "additional_charge": venue_type not in {"Buffet", "All-Day Dining"},
#                     "dress_code": "Resort-smart attire",
#                     "is_active": True, "data_status": SAMPLE,
#                 })
#                 stats["restaurants"] += 1

#         # Property-specific policy records. Every record is explicitly sample.
#         for hotel_id in HOTEL_PROFILES:
#             if hotels[hotel_id].data_status == "VERIFIED":
#                 continue
#             for policy_type, title, description, conditions in POLICY_TYPES:
#                 _upsert(db, HotelPolicy, {"property_id": hotel_id, "policy_type": policy_type, "title": title}, {
#                     "description": description, "conditions": conditions,
#                     "valid_from": None, "valid_to": None, "is_active": True, "data_status": SAMPLE,
#                 })
#                 stats["policies"] += 1

#         # Bilingual property FAQs; they are background guidance only and do
#         # not replace live rate, promotion, or inventory lookups.
#         for hotel_id in HOTEL_PROFILES:
#             if hotels[hotel_id].data_status == "VERIFIED":
#                 continue
#             for language, pairs in (("en", FAQ_PAIRS), ("ar", FAQ_AR)):
#                 for category, question, answer in pairs:
#                     _upsert(db, HotelFAQ, {"property_id": hotel_id, "language": language, "question": question}, {
#                         "category": category, "answer": answer, "is_active": True, "data_status": SAMPLE,
#                     })
#                     stats["faqs"] += 1

#         # Meal and cancellation information only. Prices and date-specific
#         # rates are not generated by the sample seed.
#         rate_plans_by_room = {}
#         plan_definitions = [
#             ("FLEX-BB", "Flexible Bed and Breakfast", "BREAKFAST", 168, "PERCENTAGE", Decimal("50"), False,
#              "Breakfast is included. Indicative examples: eggs, cheese, bread, fruit, and hot or cold drinks. Flexible terms allow cancellation without charge until seven days before arrival."),
#             ("NR-BB", "Advance Purchase Bed and Breakfast", "BREAKFAST", 0, "FULL_STAY", None, True,
#              "Breakfast is included. This advance-purchase plan is non-refundable and requires prepayment."),
#             ("FLEX-HB", "Flexible Half Board", "HALF_BOARD", 72, "PERCENTAGE", Decimal("50"), False,
#              "Breakfast and dinner are included for registered guests. Indicative buffet examples include salads, soup, rice, pasta, grilled chicken or fish, vegetables, fruit, and desserts. Flexible cancellation terms apply."),
#             ("FLEX-FB", "Flexible Full Board", "FULL_BOARD", 72, "PERCENTAGE", Decimal("50"), False,
#              "Breakfast, lunch, and dinner are included. Indicative examples include eggs, bread, fruit, salads, soup, rice, pasta, grilled chicken or fish, vegetables, and desserts."),
#             ("FLEX-AI", "Flexible All Inclusive", "ALL_INCLUSIVE", 72, "PERCENTAGE", Decimal("50"), False,
#              "Meals and selected beverages are included. Indicative examples may include breakfast, lunch, dinner, snacks, fruit, desserts, and soft drinks; venue, time, and exclusion rules apply."),
#         ]
#         for room in room_rows:
#             if room.data_status == "VERIFIED":
#                 continue
#             plans = []
#             for code, name, meal, free_hours, fee_type, fee_pct, prepay, desc in plan_definitions:
#                 plan = _upsert(db, RatePlan, {"room_type_id": room.id, "code": code}, {
#                     "name": name, "description": desc, "meal_plan": meal,
#                     "free_cancellation_before_hours": free_hours,
#                     "cancellation_fee_type": fee_type,
#                     "cancellation_fee_percentage": fee_pct,
#                     "cancellation_fee_amount": None,
#                     "no_show_fee_percentage": Decimal("100"),
#                     "requires_prepayment": prepay,
#                     "cancellation_policy": desc,
#                     "minimum_stay_nights": 1 if code != "FLEX-AI" else 2,
#                     "maximum_occupancy": room.max_occupancy,
#                     "included_services": (
#                         ["Breakfast", "Sample foods: eggs, cheese, bread, fruit, hot and cold drinks"] if meal == "BREAKFAST" else
#                         ["Breakfast", "Dinner", "Sample foods: salads, soup, rice, pasta, grilled chicken or fish, vegetables, fruit, desserts"] if meal == "HALF_BOARD" else
#                         ["Breakfast", "Lunch", "Dinner", "Sample foods: eggs, bread, salads, soup, rice, pasta, grilled chicken or fish, vegetables, fruit, desserts"] if meal == "FULL_BOARD" else
#                         ["Meals", "Snacks", "Selected beverages", "Sample foods: salads, soup, grilled dishes, fruit, desserts"] if meal == "ALL_INCLUSIVE" else []
#                     ),
#                     "conditions": {"occupancy_max": room.max_occupancy, "meal_plan": meal},
#                     "modification_policy": "Changes subject to availability and repricing.",
#                     "is_active": True, "data_status": SAMPLE,
#                 })
#                 if plan.data_status == "VERIFIED":
#                     continue
#                 plans.append(plan)
#                 stats["rate_plans"] += 1
#             rate_plans_by_room[room.id] = plans

#         db.flush()
#         # Date-specific rates and inventory are intentionally not generated.


#         # Hotel-, room-, and plan-scoped offers. At least one is active today;
#         # all records remain explicitly SAMPLE and must be labelled indicative.
#         for hotel_id in HOTEL_PROFILES:
#             if hotels[hotel_id].data_status == "VERIFIED":
#                 continue
#             property_rooms = [
#                 r for r in room_rows
#                 if r.property_id == hotel_id and r.data_status != "VERIFIED"
#             ]
#             property_room_ids = [r.id for r in property_rooms]
#             early = _upsert(db, Promotion, {"code": f"SMP{hotel_id}EARLY"}, {
#                 "name": "Advance Stay Saving", "description": "Indicative 12% saving for bookings made at least 30 days before arrival.",
#                 "discount_type": "PERCENTAGE", "discount_value": Decimal("12"),
#                 "start_date": today - timedelta(days=7), "end_date": today + timedelta(days=180),
#                 "terms_and_conditions": "Minimum 2-night stay; eligible flexible breakfast and half-board plans; subject to room allocation.",
#                 "minimum_stay_nights": 2, "exclusions": ["Peak holiday dates", "Taxes and fees where applicable"],
#                 "combinable": False, "is_active": True, "data_status": SAMPLE,
#             })
#             longstay = _upsert(db, Promotion, {"code": f"SMP{hotel_id}LONG"}, {
#                 "name": "Extended Escape", "description": "Indicative 10% saving on stays of five nights or longer.",
#                 "discount_type": "PERCENTAGE", "discount_value": Decimal("10"),
#                 "start_date": today - timedelta(days=7), "end_date": today + timedelta(days=240),
#                 "terms_and_conditions": "Five consecutive nights minimum; selected room and rate combinations only.",
#                 "minimum_stay_nights": 5, "exclusions": ["Advance Stay Saving"],
#                 "combinable": False, "is_active": True, "data_status": SAMPLE,
#             })
#             family_rooms = [r for r in property_rooms if r.max_occupancy >= 4 or r.accommodation_type in {"VILLA", "BUNGALOW"}]
#             family = _upsert(db, Promotion, {"code": f"SMP{hotel_id}FAMILY"}, {
#                 "name": "Family Dining Credit", "description": "Indicative EGP 1,500 dining credit on qualifying family stays.",
#                 "discount_type": "FIXED_AMOUNT", "discount_value": Decimal("1500"),
#                 "start_date": today + timedelta(days=1), "end_date": today + timedelta(days=120),
#                 "terms_and_conditions": "Minimum three-night stay; one dining credit per room; unused credit has no cash value.",
#                 "minimum_stay_nights": 3, "exclusions": ["Room service", "Alcoholic beverages"],
#                 "combinable": False, "is_active": True, "data_status": SAMPLE,
#             })
#             stats["promotions"] += 3
#             room_sets = [(early, property_rooms), (longstay, property_rooms), (family, family_rooms)]
#             for promotion, eligible_rooms in room_sets:
#                 for room in eligible_rooms:
#                     _upsert(db, PromotionRoomType, {"promotion_id": promotion.id, "room_type_id": room.id}, {})
#                     for plan in rate_plans_by_room[room.id]:
#                         if plan.code in {"FLEX-BB", "FLEX-HB", "FLEX-AI"}:
#                             _upsert(db, PromotionRatePlan, {"promotion_id": promotion.id, "rate_plan_id": plan.id}, {})

#         # Existing legacy demo offers remain for audit, but are deactivated;
#         # no record is deleted.
#         for offer in db.scalars(select(Promotion).where(Promotion.code == "DEMO10")):
#             if offer.data_status != "VERIFIED":
#                 offer.is_active = False
#                 offer.data_status = SAMPLE

#         from app.services.base_price_service import ensure_sample_room_base_prices
#         stats["sample_room_base_prices_added"] = ensure_sample_room_base_prices(db)

#         db.commit()
#         return stats
#     except Exception:
#         db.rollback()
#         raise
#     finally:
#         db.close()


# if __name__ == "__main__":
#     print(seed_sample_database())
