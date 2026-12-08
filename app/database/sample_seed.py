"""Idempotently expand the local concierge database with labeled sample data.

All generated operational records are marked SAMPLE. Official contacts and
official property websites remain null until supplied by the hotel.
"""
from __future__ import annotations

import re
import zlib
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.database.models import (
    HotelBrand, HotelContact, HotelFAQ, HotelFacility,
    HotelPolicy, HotelProfile, HotelProperty, HotelPropertyFacility,
    HotelRestaurant, Promotion, PromotionRatePlan,
    PromotionRoomType, RatePlan, RoomFeature, RoomType, RoomTypeFeature,
)
from app.database.session import SessionLocal

from app.database.hotel_data import SAMPLE, HOTEL_PROFILES, ROOM_RENAMES, EXTRA_ROOMS, HOTEL_MULTIPLIERS, FEATURES, SAMPLE_FACILITIES as FACILITIES, FACILITY_BY_HOTEL, RESTAURANTS, POLICY_TYPES, FAQ_PAIRS, FAQ_AR















def _upsert(db, model, keys: dict, values: dict):
    obj = db.scalar(select(model).filter_by(**keys))
    if obj is None:
        obj = model(**keys, **values)
        db.add(obj)
        db.flush()
    else:
        # Officially verified records always win over illustrative seed values.
        # This allows the seed command to remain safe after the official-data
        # replacement without erasing verified content on a later run.
        if getattr(obj, "data_status", None) == "VERIFIED":
            return obj
        for key, value in values.items():
            setattr(obj, key, value)
    return obj


def _room_specs(hotel_id: int, name: str, existing_category: str | None) -> dict:
    normalized = name.casefold()
    villa = "villa" in normalized or "residence" in normalized
    bungalow = "bungalow" in normalized or "chalet" in normalized
    suite = "suite" in normalized or "studio" in normalized
    accommodation = "VILLA" if villa else "BUNGALOW" if bungalow else "SUITE" if suite else "ROOM"
    category = existing_category
    if not category:
        category = next((value for token, value in [
            ("presidential", "PRESIDENTIAL"), ("royal", "ROYAL"),
            ("executive", "EXECUTIVE"), ("family", "FAMILY"),
            ("premium", "PREMIUM"), ("deluxe", "DELUXE"),
            ("superior", "SUPERIOR"), ("standard", "STANDARD"),
            ("junior", "JUNIOR_SUITE"), ("suite", "SUITE"),
            ("villa", "VILLA"), ("bungalow", "BUNGALOW"),
        ] if token in normalized), "DELUXE")
    bedroom_match = re.search(r"\b(one|two|three|four|1|2|3|4) bedroom\b", normalized)
    bedroom_count = {"one": 1, "two": 2, "three": 3, "four": 4}.get(bedroom_match.group(1), None) if bedroom_match else None
    if bedroom_match and bedroom_match.group(1).isdigit(): bedroom_count = int(bedroom_match.group(1))
    if bedroom_count is None: bedroom_count = 1
    crc = zlib.crc32(name.encode("utf-8"))
    base = 34 + crc % 13
    size = base + (18 if suite else 45 if villa else 0) + 14 * max(0, bedroom_count - 1)
    if category in {"PRESIDENTIAL", "ROYAL", "VILLA"}: size += 30
    adults = min(8, 2 + max(0, bedroom_count - 1) * 2 + (1 if category in {"FAMILY", "EXECUTIVE", "PRESIDENTIAL", "ROYAL"} else 0))
    children = min(5, 1 + max(0, bedroom_count - 1))
    view = next((label for token, label in [
        ("panoramic", "Panoramic Sea View"), ("sea view", "Sea View"),
        ("beach side", "Beach Side View"), ("garden view", "Garden View"),
        ("park view", "Park View"), ("pool view", "Pool View"),
        ("lagoon", "Lagoon View"), ("beach front", "Beachfront"),
    ] if token in normalized), "Resort View")
    if "twin" in normalized: bed = "2 Twin Beds"
    elif "king" in normalized: bed = "1 King Bed"
    elif villa and bedroom_count >= 2: bed = "1 King Bed and Twin Beds in Additional Bedrooms"
    elif bedroom_count >= 2: bed = "1 King Bed in Main Bedroom and Twin Beds in Second Bedroom"
    else: bed = "1 King Bed"
    has_private_pool = villa and ("pool" in normalized or hotel_id == 7)
    swim_up = "swim-up" in normalized or "swim up" in normalized
    terrace = villa or bungalow or swim_up
    balcony = not terrace and (crc % 5 != 0)
    max_occupancy = adults + children
    living = suite or villa or bungalow
    dining = villa or bedroom_count >= 2
    kitchenette = villa or (suite and bedroom_count >= 2)
    bathroom_count = max(1, bedroom_count if villa else 1 + (bedroom_count - 1))
    description = (
        f"{name} is a {category.replace('_', ' ').lower()} {accommodation.lower()} in the {HOTEL_PROFILES[hotel_id]['category'].lower()} portfolio. "
        f"The {size} m² layout has {bedroom_count} {'bedroom' if bedroom_count == 1 else 'bedrooms'} and {bathroom_count} {'bathroom' if bathroom_count == 1 else 'bathrooms'}, with {bed.lower()}. "
        f"It accommodates up to {adults} adults and {children} children ({max_occupancy} guests total), with a {view.lower()}. "
        f"The room includes {'a separate living area' if living else 'an open sleeping and sitting area'}"
        f"{' and a dining area' if dining else ''}{' with a kitchenette' if kitchenette else ''}. "
        f"{'A private pool is assigned to this villa.' if has_private_pool else 'Pool access, where offered, is through the linked facility or room feature.'} "
        f"Layout, views, and amenities should be confirmed directly with the hotel."
    )
    return {
        "description": description,
        "accommodation_type": accommodation,
        "room_category": category,
        "bedroom_count": bedroom_count,
        "max_adults": adults,
        "max_children": children,
        "max_occupancy": max_occupancy,
        "room_size_sqm": Decimal(size),
        "bed_type": bed,
        "view_type": view,
        "has_balcony": balcony,
        "has_terrace": terrace,
        "bathroom_count": bathroom_count,
        "has_living_area": living,
        "has_dining_area": dining,
        "has_kitchenette": kitchenette,
        "has_private_pool": has_private_pool,
        "pool_access_type": (
            "PRIVATE_POOL" if has_private_pool else "SWIM_UP_SHARED" if swim_up else None
        ),
        "pool_access_details": (
            "Indicative sample: private pool access assigned to this accommodation."
            if has_private_pool
            else "Indicative sample: direct access to a shared pool; not a private pool."
            if swim_up
            else None
        ),
        "data_source_reference": "SAMPLE_SEED:_room_specs; synthetic demo values, not official hotel data",
        "smoking_policy": "Non-smoking accommodation; smoking is limited to designated outdoor areas.",
        "accessibility_information": "Step-free entry and accessible bathroom features are listed only for designated accessible room types." if "accessible" in normalized else None,
        "included_services": ["Daily housekeeping", "In-room Wi-Fi", "Coffee and tea facilities"],
        "is_active": True,
        "data_status": SAMPLE,
    }


def _room_feature_codes(room: RoomType) -> set[str]:
    name = room.name.casefold()
    codes = {"WIFI", "AIR_CONDITIONING", "SMART_TV", "SAFE", "MINI_BAR", "COFFEE_TEA", "HAIR_DRYER", "WALK_IN_SHOWER"}
    if room.room_category in {"SUITE", "JUNIOR_SUITE", "EXECUTIVE", "PRESIDENTIAL", "ROYAL", "FAMILY"} or room.accommodation_type in {"SUITE", "VILLA", "BUNGALOW", "CHALET"}:
        codes |= {"ESPRESSO_MACHINE", "BATHROBES", "LIVING_AREA"}
    if room.has_dining_area: codes.add("DINING_AREA")
    if room.has_kitchenette: codes |= {"KITCHENETTE", "FULL_KITCHEN"} if room.accommodation_type == "VILLA" else {"KITCHENETTE"}
    if room.has_private_pool: codes.add("PRIVATE_POOL")
    if "swim-up" in name: codes.add("SWIM_UP")
    if "beach access" in name or "beachfront" in name or "beach front" in name: codes |= {"BEACH_ACCESS", "BEACHFRONT"}
    if room.view_type == "Sea View": codes.add("SEA_VIEW")
    if room.view_type == "Garden View": codes.add("GARDEN_VIEW")
    if room.view_type == "Pool View": codes.add("POOL_VIEW")
    if room.view_type == "Panoramic Sea View": codes |= {"SEA_VIEW", "PANORAMIC_VIEW"}
    if room.has_balcony: codes.add("BALCONY")
    if room.has_terrace: codes.add("TERRACE")
    if room.bedroom_count and room.bedroom_count >= 2: codes |= {"CONNECTING_ROOMS", "BABY_COT"}
    if "accessible" in name: codes |= {"ACCESSIBLE_BATHROOM", "STEP_FREE_ACCESS"}
    if room.accommodation_type == "VILLA": codes.add("WASHING_MACHINE")
    if "jacuzzi" in name: codes.add("JACUZZI")
    if zlib.crc32(room.name.encode("utf-8")) % 4 == 0: codes.add("BATHTUB")
    return codes


def _restaurant_description(hotel_name: str, name: str, venue_type: str, cuisine: str) -> str:
    return f"{name} is a {venue_type.lower()} venue at {hotel_name}, serving {cuisine.lower()} in a relaxed resort setting. Menu, service times, and inclusion in meal plans should be confirmed with the hotel."


def seed_sample_database() -> dict[str, int]:
    db = SessionLocal()
    stats = {"hotels": 0, "rooms": 0, "features": 0, "room_feature_links": 0,
             "facilities": 0, "facility_links": 0, "restaurants": 0, "policies": 0,
             "faqs": 0, "rate_plans": 0, "daily_rates": 0, "inventory": 0, "promotions": 0}
    try:
        hotels = {hotel.id: hotel for hotel in db.scalars(select(HotelProperty).where(HotelProperty.is_active.is_(True))).all()}
        if set(HOTEL_PROFILES) - set(hotels):
            raise RuntimeError(f"Expected active sample properties with ids {sorted(HOTEL_PROFILES)}; got {sorted(hotels)}")
        today = datetime.now(ZoneInfo("Africa/Cairo")).date()

        # Property profiles and sample/official contact separation.
        for hotel_id, config in HOTEL_PROFILES.items():
            hotel = hotels[hotel_id]
            if hotel.data_status != "VERIFIED":
                hotel.data_status = SAMPLE
            # Clearly non-routable examples let the UI demonstrate contact
            # handling without implying an official hotel contact channel.
            for contact_type, value in (
                ("PHONE", f"+20 000 000 {hotel_id:04d}"),
                ("EMAIL", f"concierge.property{hotel_id}@example.invalid"),
            ):
                contact = db.scalar(
                    select(HotelContact).where(
                        HotelContact.property_id == hotel_id,
                        HotelContact.contact_type == contact_type,
                        HotelContact.data_status == SAMPLE,
                    ).order_by(HotelContact.id)
                )
                if contact is None:
                    contact = HotelContact(
                        property_id=hotel_id,
                        contact_type=contact_type,
                        is_primary=True,
                        data_status=SAMPLE,
                    )
                    db.add(contact)
                contact.label = "Illustrative contact; not official"
                contact.contact_value = value
                contact.is_primary = True
                contact.data_status = SAMPLE
            profile = _upsert(db, HotelProfile, {"property_id": hotel_id}, {
                "description": config["description"], "hotel_category": config["category"],
                "star_rating": config["rating"], "highlights": config["highlights"],
                "check_in_time": config["checkin"], "check_out_time": config["checkout"],
                "reception_hours": config["reception"],
                "accessibility_information": config["accessibility"],
                "service_information": config["services"],
                "data_status": SAMPLE,
            })
            stats["hotels"] += 1

        # Convert clearly labelled placeholder room names to distinct sample
        # names, then complete the entire catalog with structured specs.
        for hotel_id, name_map in ROOM_RENAMES.items():
            for old_name, new_name in name_map.items():
                room = db.scalar(select(RoomType).where(RoomType.property_id == hotel_id, RoomType.name == old_name))
                if room is not None and room.data_status != "VERIFIED":
                    existing_target = db.scalar(select(RoomType).where(
                        RoomType.property_id == hotel_id, RoomType.name == new_name,
                    ))
                    if existing_target is not None:
                        # Keep the old row for audit/history, but don't expose a
                        # second active type under a name already in the catalog.
                        room.is_active = False
                    else:
                        room.name = new_name
        db.flush()
        for hotel_id, names in EXTRA_ROOMS.items():
            if hotels[hotel_id].data_status == "VERIFIED":
                continue
            for name in names:
                if db.scalar(select(RoomType.id).where(RoomType.property_id == hotel_id, RoomType.name == name)) is None:
                    room = RoomType(property_id=hotel_id, name=name, max_adults=2, max_children=1, data_status=SAMPLE)
                    db.add(room)
        db.flush()
        room_rows = db.scalars(select(RoomType).where(RoomType.is_active.is_(True)).order_by(RoomType.property_id, RoomType.name)).all()
        # Do not synthesize room sizes, occupancy, views, beds or amenities from
        # a room name. The old helper remains only for legacy compatibility; all
        # missing room facts must come from a sourced room record.

        # The dedicated feature catalog is explicitly SAMPLE and idempotent.
        # Verified room types are left untouched by its linker.
        from app.database.room_features_data import seed_room_features
        stats.update(seed_room_features(db))

        # Normalized room amenity dictionary and hotel-specific links.
        feature_records = {}
        for code, name, category, description in FEATURES:
            feature_records[code] = _upsert(db, RoomFeature, {"code": code}, {
                "name": name, "category": category, "description": description,
                "is_active": True, "data_status": SAMPLE,
            })
        db.flush()
        stats["features"] = len(feature_records)
        # Room feature links also need explicit source evidence. Do not infer
        # them from names (e.g. "Family", "Villa" or "Sea View").

        # Facility dictionary and property-level assignment details.
        facility_records = {}
        for code, name, category, description in FACILITIES:
            facility_records[code] = _upsert(db, HotelFacility, {"code": code}, {
                "name": name, "category": category, "description": description,
                "is_active": True, "data_status": SAMPLE,
            })
        db.flush()
        stats["facilities"] = len(facility_records)
        for hotel_id, codes in FACILITY_BY_HOTEL.items():
            if hotels[hotel_id].data_status == "VERIFIED":
                continue
            for code in codes:
                facility = facility_records[code]
                charge = code in {"SPA", "WATER_SPORTS", "AIRPORT_TRANSFER", "LAUNDRY"}
                hours = {"daily": "08:00-20:00"} if code in {"SWIMMING_POOL", "KIDS_POOL", "PRIVATE_BEACH", "BEACH_CLUB"} else {"daily": "09:00-18:00"}
                _upsert(db, HotelPropertyFacility, {"property_id": hotel_id, "facility_id": facility.id}, {
                    "description": f"Indicative {facility.name.lower()} service; operating arrangements vary seasonally.",
                    "location": "Resort grounds; exact location to be confirmed", "operating_hours": hours,
                    "reservation_required": code in {"SPA", "WATER_SPORTS", "MEETING_ROOMS"},
                    "additional_charge": charge, "is_available": True, "data_status": SAMPLE,
                })
                stats["facility_links"] += 1

        # Restaurant and dining venues.
        for hotel_id, venues in RESTAURANTS.items():
            if hotels[hotel_id].data_status == "VERIFIED":
                continue
            hotel_name = hotels[hotel_id].name
            for name, venue_type, cuisine in venues:
                _upsert(db, HotelRestaurant, {"property_id": hotel_id, "name": name}, {
                    "venue_type": venue_type, "cuisine": cuisine,
                    "description": _restaurant_description(hotel_name, name, venue_type, cuisine),
                    "location": "Resort dining area; exact venue location to be confirmed",
                    "operating_hours": {"breakfast": "07:00-10:30", "dinner": "18:30-22:00"},
                    "meal_periods": ["BREAKFAST", "DINNER"] if "Buffet" in venue_type or "All-Day" in venue_type else ["DINNER"],
                    "reservation_required": venue_type in {"À La Carte", "In-Villa Dining"},
                    "additional_charge": venue_type not in {"Buffet", "All-Day Dining"},
                    "dress_code": "Resort-smart attire",
                    "is_active": True, "data_status": SAMPLE,
                })
                stats["restaurants"] += 1

        # Property-specific policy records. Every record is explicitly sample.
        for hotel_id in HOTEL_PROFILES:
            if hotels[hotel_id].data_status == "VERIFIED":
                continue
            for policy_type, title, description, conditions in POLICY_TYPES:
                _upsert(db, HotelPolicy, {"property_id": hotel_id, "policy_type": policy_type, "title": title}, {
                    "description": description, "conditions": conditions,
                    "valid_from": None, "valid_to": None, "is_active": True, "data_status": SAMPLE,
                })
                stats["policies"] += 1

        # Bilingual property FAQs; they are background guidance only and do
        # not replace live rate, promotion, or inventory lookups.
        for hotel_id in HOTEL_PROFILES:
            if hotels[hotel_id].data_status == "VERIFIED":
                continue
            for language, pairs in (("en", FAQ_PAIRS), ("ar", FAQ_AR)):
                for category, question, answer in pairs:
                    _upsert(db, HotelFAQ, {"property_id": hotel_id, "language": language, "question": question}, {
                        "category": category, "answer": answer, "is_active": True, "data_status": SAMPLE,
                    })
                    stats["faqs"] += 1

        # Meal and cancellation information only. Prices and date-specific
        # rates are not generated by the sample seed.
        rate_plans_by_room = {}
        plan_definitions = [
            ("FLEX-BB", "Flexible Bed and Breakfast", "BREAKFAST", 168, "PERCENTAGE", Decimal("50"), False,
             "Breakfast is included. Indicative examples: eggs, cheese, bread, fruit, and hot or cold drinks. Flexible terms allow cancellation without charge until seven days before arrival."),
            ("NR-BB", "Advance Purchase Bed and Breakfast", "BREAKFAST", 0, "FULL_STAY", None, True,
             "Breakfast is included. This advance-purchase plan is non-refundable and requires prepayment."),
            ("FLEX-HB", "Flexible Half Board", "HALF_BOARD", 72, "PERCENTAGE", Decimal("50"), False,
             "Breakfast and dinner are included for registered guests. Indicative buffet examples include salads, soup, rice, pasta, grilled chicken or fish, vegetables, fruit, and desserts. Flexible cancellation terms apply."),
            ("FLEX-FB", "Flexible Full Board", "FULL_BOARD", 72, "PERCENTAGE", Decimal("50"), False,
             "Breakfast, lunch, and dinner are included. Indicative examples include eggs, bread, fruit, salads, soup, rice, pasta, grilled chicken or fish, vegetables, and desserts."),
            ("FLEX-AI", "Flexible All Inclusive", "ALL_INCLUSIVE", 72, "PERCENTAGE", Decimal("50"), False,
             "Meals and selected beverages are included. Indicative examples may include breakfast, lunch, dinner, snacks, fruit, desserts, and soft drinks; venue, time, and exclusion rules apply."),
        ]
        for room in room_rows:
            if room.data_status == "VERIFIED":
                continue
            plans = []
            for code, name, meal, free_hours, fee_type, fee_pct, prepay, desc in plan_definitions:
                plan = _upsert(db, RatePlan, {"room_type_id": room.id, "code": code}, {
                    "name": name, "description": desc, "meal_plan": meal,
                    "free_cancellation_before_hours": free_hours,
                    "cancellation_fee_type": fee_type,
                    "cancellation_fee_percentage": fee_pct,
                    "cancellation_fee_amount": None,
                    "no_show_fee_percentage": Decimal("100"),
                    "requires_prepayment": prepay,
                    "cancellation_policy": desc,
                    "minimum_stay_nights": 1 if code != "FLEX-AI" else 2,
                    "maximum_occupancy": room.max_occupancy,
                    "included_services": (
                        ["Breakfast", "Sample foods: eggs, cheese, bread, fruit, hot and cold drinks"] if meal == "BREAKFAST" else
                        ["Breakfast", "Dinner", "Sample foods: salads, soup, rice, pasta, grilled chicken or fish, vegetables, fruit, desserts"] if meal == "HALF_BOARD" else
                        ["Breakfast", "Lunch", "Dinner", "Sample foods: eggs, bread, salads, soup, rice, pasta, grilled chicken or fish, vegetables, fruit, desserts"] if meal == "FULL_BOARD" else
                        ["Meals", "Snacks", "Selected beverages", "Sample foods: salads, soup, grilled dishes, fruit, desserts"] if meal == "ALL_INCLUSIVE" else []
                    ),
                    "conditions": {"occupancy_max": room.max_occupancy, "meal_plan": meal},
                    "modification_policy": "Changes subject to availability and repricing.",
                    "is_active": True, "data_status": SAMPLE,
                })
                if plan.data_status == "VERIFIED":
                    continue
                plans.append(plan)
                stats["rate_plans"] += 1
            rate_plans_by_room[room.id] = plans

        db.flush()
        # Date-specific rates and inventory are intentionally not generated.


        # Hotel-, room-, and plan-scoped offers. At least one is active today;
        # all records remain explicitly SAMPLE and must be labelled indicative.
        for hotel_id in HOTEL_PROFILES:
            if hotels[hotel_id].data_status == "VERIFIED":
                continue
            property_rooms = [
                r for r in room_rows
                if r.property_id == hotel_id and r.data_status != "VERIFIED"
            ]
            property_room_ids = [r.id for r in property_rooms]
            early = _upsert(db, Promotion, {"code": f"SMP{hotel_id}EARLY"}, {
                "name": "Advance Stay Saving", "description": "Indicative 12% saving for bookings made at least 30 days before arrival.",
                "discount_type": "PERCENTAGE", "discount_value": Decimal("12"),
                "start_date": today - timedelta(days=7), "end_date": today + timedelta(days=180),
                "terms_and_conditions": "Minimum 2-night stay; eligible flexible breakfast and half-board plans; subject to room allocation.",
                "minimum_stay_nights": 2, "exclusions": ["Peak holiday dates", "Taxes and fees where applicable"],
                "combinable": False, "is_active": True, "data_status": SAMPLE,
            })
            longstay = _upsert(db, Promotion, {"code": f"SMP{hotel_id}LONG"}, {
                "name": "Extended Escape", "description": "Indicative 10% saving on stays of five nights or longer.",
                "discount_type": "PERCENTAGE", "discount_value": Decimal("10"),
                "start_date": today - timedelta(days=7), "end_date": today + timedelta(days=240),
                "terms_and_conditions": "Five consecutive nights minimum; selected room and rate combinations only.",
                "minimum_stay_nights": 5, "exclusions": ["Advance Stay Saving"],
                "combinable": False, "is_active": True, "data_status": SAMPLE,
            })
            family_rooms = [r for r in property_rooms if r.max_occupancy >= 4 or r.accommodation_type in {"VILLA", "BUNGALOW"}]
            family = _upsert(db, Promotion, {"code": f"SMP{hotel_id}FAMILY"}, {
                "name": "Family Dining Credit", "description": "Indicative EGP 1,500 dining credit on qualifying family stays.",
                "discount_type": "FIXED_AMOUNT", "discount_value": Decimal("1500"),
                "start_date": today + timedelta(days=1), "end_date": today + timedelta(days=120),
                "terms_and_conditions": "Minimum three-night stay; one dining credit per room; unused credit has no cash value.",
                "minimum_stay_nights": 3, "exclusions": ["Room service", "Alcoholic beverages"],
                "combinable": False, "is_active": True, "data_status": SAMPLE,
            })
            stats["promotions"] += 3
            room_sets = [(early, property_rooms), (longstay, property_rooms), (family, family_rooms)]
            for promotion, eligible_rooms in room_sets:
                for room in eligible_rooms:
                    _upsert(db, PromotionRoomType, {"promotion_id": promotion.id, "room_type_id": room.id}, {})
                    for plan in rate_plans_by_room[room.id]:
                        if plan.code in {"FLEX-BB", "FLEX-HB", "FLEX-AI"}:
                            _upsert(db, PromotionRatePlan, {"promotion_id": promotion.id, "rate_plan_id": plan.id}, {})

        # Existing legacy demo offers remain for audit, but are deactivated;
        # no record is deleted.
        for offer in db.scalars(select(Promotion).where(Promotion.code == "DEMO10")):
            if offer.data_status != "VERIFIED":
                offer.is_active = False
                offer.data_status = SAMPLE

        from app.services.base_price_service import ensure_sample_room_base_prices
        stats["sample_room_base_prices_added"] = ensure_sample_room_base_prices(db)

        db.commit()
        return stats
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    print(seed_sample_database())
