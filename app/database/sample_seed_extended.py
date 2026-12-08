"""Idempotently add richer operational data to every branch.

Run AFTER ``app.database.sample_seed``::

    python -m app.database.sample_seed
    python -m app.database.sample_seed_extended

Everything here is labelled SAMPLE. The numbers (distances, prices, room totals,
pool depths) are plausible placeholders chosen for development and demos; they are
NOT official hotel data. Replace them with the hotel's figures and set
``data_status = 'VERIFIED'``; a later run of this script never overwrites VERIFIED rows.

Adds, for all 8 branches:
  * Children's pool + airport transfer facility links (with structured attributes)
  * Nearest airports, distance/drive time and transfer options with indicative prices
  * Meal plans (breakfast / half board / full board / all inclusive) with real detail
  * Policies and bilingual FAQs for transport, children's pool and meals
  * Sourced aggregate room counts where available; no fabricated room units
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.database.hotel_data import SAMPLE, AIRPORTS, VEHICLES, KIDS_POOL, KIDS_POOL_AR, MEAL_TIMES, DIETARY, DIETARY_AR, CHILD_POLICY_AR, CHILD_POLICY, MEAL_PLANS, STANDARD_MEAL_PLAN_TYPES, AR_TEXT, PROFILE_AR, VENUE_AR, CUISINE_AR, POLICY_AR, FEATURES_AR, FACILITIES_AR

from app.database.models import (
    HotelAirport, HotelFAQ, HotelFacility, HotelMealPlan, HotelPolicy, MealPlanType,
    HotelProperty, HotelPropertyFacility, HotelTransferOption,
)
from app.database.sample_seed import _upsert
from app.database.session import SessionLocal

# --------------------------------------------------------------------------- #
# 1. Physical room totals (illustrative). Hotels are far bigger than their number
#    of room *types*: one type such as "Deluxe Room Sea View" is many real rooms.
# --------------------------------------------------------------------------- #

# --------------------------------------------------------------------------- #
# 2. Airports (approximate distances, SAMPLE). (iata, name, name_ar, km, primary)
# --------------------------------------------------------------------------- #

# vehicle_type, label, passengers, luggage, price multiplier, per_person?, notice_h, meet&greet

# --------------------------------------------------------------------------- #
# 3. Children's pool details per branch (SAMPLE)
# --------------------------------------------------------------------------- #


# --------------------------------------------------------------------------- #
# 4. Meal plans (same structure for every branch; wording is generic and SAMPLE)
# --------------------------------------------------------------------------- #


# Standard definitions are not hotel availability. Their meal content describes
# the category only; drinks are deliberately empty unless hotel data verifies them.


def _seed_standard_meal_plan_types(db) -> int:
    inserted = 0
    for code, name, name_ar, description, description_ar, meals in STANDARD_MEAL_PLAN_TYPES:
        existing = db.scalar(select(MealPlanType).where(MealPlanType.code == code))
        if existing is None:
            db.add(MealPlanType(
                code=code, name=name, name_ar=name_ar, description=description,
                description_ar=description_ar, included_meals=meals,
                included_drinks=[], notes="Standard category only; this does not confirm availability at any hotel.",
            ))
            inserted += 1
    db.flush()
    return inserted


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _round50(value: float) -> Decimal:
    return Decimal(int(round(value / 50.0) * 50))


# --------------------------------------------------------------------------- #
# Seeders
# --------------------------------------------------------------------------- #

def _seed_facilities(db, hotels) -> dict[str, int]:
    facilities = {f.code: f for f in db.scalars(select(HotelFacility))}
    added = 0
    for hotel in hotels:
        for code in ("KIDS_POOL", "AIRPORT_TRANSFER"):
            facility = facilities.get(code)
            if facility is None:
                continue
            link = db.scalar(select(HotelPropertyFacility).filter_by(property_id=hotel.id, facility_id=facility.id))
            if link is None:
                added += 1
            details = KIDS_POOL[hotel.id]
            if code == "KIDS_POOL":
                low, high = details["depth"]
                _upsert(db, HotelPropertyFacility, {"property_id": hotel.id, "facility_id": facility.id}, dict(
                    description=(
                        f"Shallow children's pool ({low:g}-{high:g} m deep) for children {details['ages']}, "
                        f"with {details['extra']}. Children must be supervised by a responsible adult."
                    ),
                    is_available=True,
                    location=details["location"],
                    operating_hours={"daily": details["hours"]},
                    reservation_required=False,
                    additional_charge=False,
                    attributes={
                        "depth_min_m": low, "depth_max_m": high, "age_range": details["ages"],
                        "heated": details["heated"], "adult_supervision_required": True,
                        "lifeguard_on_duty": True, "extras": details["extra"],
                        "location_ar": KIDS_POOL_AR[hotel.id][0], "extras_ar": KIDS_POOL_AR[hotel.id][1],
                    },
                    data_status=SAMPLE,
                ))
            else:
                primary = AIRPORTS[hotel.id][0]
                _upsert(db, HotelPropertyFacility, {"property_id": hotel.id, "facility_id": facility.id}, dict(
                    description=(
                        f"Pre-arranged transfers from {primary[1]} (about {primary[3]} km). "
                        "Advance booking is required; charges apply."
                    ),
                    is_available=True,
                    location="Arranged through the concierge desk",
                    operating_hours={"daily": "24 hours with advance booking"},
                    reservation_required=True,
                    additional_charge=True,
                    attributes={"airports": [a[0] for a in AIRPORTS[hotel.id]], "advance_booking_required": True},
                    data_status=SAMPLE,
                ))
    return {"facility_links_added": added}


def _seed_airports(db, hotels) -> dict[str, int]:
    airports = options = 0
    for hotel in hotels:
        for iata, name, name_ar, km, primary in AIRPORTS[hotel.id]:
            minutes = int(round(km / 65 * 60 + 8))  # average speed plus a little margin
            airport = _upsert(db, HotelAirport, {"property_id": hotel.id, "iata_code": iata}, dict(
                name=name, name_ar=name_ar, distance_km=Decimal(km), drive_time_minutes=minutes,
                is_primary=primary, data_status=SAMPLE,
                notes="Approximate road distance and time; confirm with the hotel.",
            ))
            airports += 1
            car_price = 250 + 18 * km
            for vehicle, seats, luggage, multiplier, basis, notice, greet in VEHICLES:
                if basis == "PER_PERSON" and km > 60:
                    continue  # no shared shuttle on very long runs
                price = _round50(car_price * multiplier) if basis == "PER_VEHICLE" else _round50(max(150, 0.35 * car_price))
                _upsert(db, HotelTransferOption, {"airport_id": airport.id, "vehicle_type": vehicle}, dict(
                    passenger_capacity=seats, luggage_capacity=luggage, price_amount=price, currency_code="EGP",
                    pricing_basis=basis, one_way=True, advance_notice_hours=notice, available_24h=True,
                    meet_and_greet=greet, child_seat_on_request=(vehicle != "SHARED_SHUTTLE"),
                    notes="Indicative one-way price; confirm the final price when booking.",
                    is_active=True, data_status=SAMPLE,
                ))
                options += 1
    return {"airports": airports, "transfer_options": options}


def _seed_meal_plans(db, hotels) -> dict[str, int]:
    count = 0
    for hotel in hotels:
        for plan in MEAL_PLANS:
            _upsert(db, HotelMealPlan, {"property_id": hotel.id, "meal_plan_code": plan["code"]}, dict(
                name=plan["name"], name_ar=plan["name_ar"], description=plan["description"],
                meals_included=plan["meals"], beverages_included=plan["beverages"], meal_times=plan["times"],
                restaurants_access=plan["access"], children_policy=CHILD_POLICY, dietary_options=DIETARY,
                not_included=plan["not_included"], is_active=True, data_status=SAMPLE,
                description_ar=AR_TEXT[plan["code"]][0], beverages_included_ar=AR_TEXT[plan["code"]][1],
                restaurants_access_ar=AR_TEXT[plan["code"]][2], not_included_ar=AR_TEXT[plan["code"]][3],
                children_policy_ar=CHILD_POLICY_AR, dietary_options_ar=DIETARY_AR,
            ))
            count += 1
    return {"meal_plans": count}


def _seed_policies_and_faqs(db, hotels) -> dict[str, int]:
    policies = faqs = 0
    for hotel in hotels:
        airport = AIRPORTS[hotel.id][0]
        rows = [
            ("AIRPORT_TRANSFER", "Airport transfers",
             "Airport transfers are arranged in advance through the hotel. Please share your flight number and arrival time at least 24 hours before arrival. Prices are one-way and indicative.",
             {"advance_notice_hours": 24, "flight_details_required": True}),
            ("KIDS_POOL", "Children's pool",
             "The children's pool is shallow and intended for young guests. A responsible adult must stay with children at all times; opening hours follow posted notices.",
             {"adult_supervision_required": True}),
            ("DIETARY", "Dietary requirements",
             "Vegetarian and halal options are available. Vegan, gluten-free and allergy-related requests should be made in advance so the kitchen can prepare.",
             {"advance_request_recommended": True}),
            ("CHILD_MEALS", "Children's meals",
             "Children's meal terms depend on age and the selected rate. Children's menu items, high chairs and baby-food warming are available on request.",
             {"depends_on": ["age", "rate_plan"]}),
        ]
        for policy_type, title, description, conditions in rows:
            _upsert(db, HotelPolicy, {"property_id": hotel.id, "policy_type": policy_type, "title": title},
                    dict(description=description, conditions=conditions, is_active=True, data_status=SAMPLE))
            policies += 1
        faq_rows = [
            ("en", "transport", "How far is the airport?",
             f"The nearest airport is {airport[1]}. Distances and drive times are listed for this hotel; please confirm them with the hotel."),
            ("ar", "transport", "كم تبعد المسافة من المطار؟",
             f"أقرب مطار هو {airport[2]}. المسافات وأوقات القيادة مسجلة لهذا الفندق ويُفضل تأكيدها مع الفندق."),
            ("en", "transport", "Does the hotel offer airport pick-up?",
             "Yes, transfers can be pre-arranged. Please give your flight details at least 24 hours before arrival."),
            ("ar", "transport", "هل يوفر الفندق توصيل من المطار؟",
             "نعم، يمكن ترتيب التوصيل مسبقًا. برجاء إرسال بيانات الرحلة قبل الوصول بـ 24 ساعة على الأقل."),
            ("en", "facilities", "Is there a children's pool?",
             "Yes, the hotel has a shallow children's pool. Children must be supervised by an adult."),
            ("ar", "facilities", "هل يوجد مسبح للأطفال؟",
             "نعم، يوجد مسبح أطفال قليل العمق، ويجب أن يكون الأطفال برفقة شخص بالغ."),
            ("en", "dining", "What meal plans are offered?",
             "Breakfast, half board, full board and all inclusive. Each plan lists what is included and the meal times."),
            ("ar", "dining", "ما خطط الوجبات المتاحة؟",
             "إفطار، ونصف إقامة، وإقامة كاملة، وشامل كل شيء. وتوضح كل خطة ما تشمله وأوقات الوجبات."),
            ("en", "dining", "Can you cater for dietary requirements?",
             "Vegetarian and halal options are available; please request vegan, gluten-free or allergy needs in advance."),
            ("ar", "dining", "هل تتوفر وجبات لمتطلبات غذائية خاصة؟",
             "تتوفر خيارات نباتية وحلال، ويُرجى طلب الوجبات الخالية من الجلوتين أو النباتية الصرفة أو الحساسية مسبقًا."),
            ("en", "rooms", "How many rooms does the hotel have?",
             "The hotel has many rooms spread across its room types. Ask me for the total or for a specific room type."),
            ("ar", "rooms", "كم عدد غرف الفندق؟",
             "يضم الفندق عددًا كبيرًا من الغرف موزعة على أنواع الغرف. اسألني عن الإجمالي أو عن نوع غرفة معين."),
        ]
        for language, category, question, answer in faq_rows:
            _upsert(db, HotelFAQ, {"property_id": hotel.id, "language": language, "question": question},
                    dict(category=category, answer=answer, is_active=True, data_status=SAMPLE))
            faqs += 1
    return {"policies": policies, "faqs": faqs}


def _seed_rooms(db, hotels) -> dict[str, int]:
    """Never invent physical room IDs, room totals, floors, or building names.

    Existing SAMPLE HotelRoom rows are retained for audit compatibility, but
    authoritative inventory must come from hotel supplied identifiers or a
    documented aggregate count on RoomType.
    """
    return {"rooms_created": 0}


# --------------------------------------------------------------------------- #
# 5. Arabic text for content that only existed in English (SAMPLE translations)
# --------------------------------------------------------------------------- #






def _seed_arabic_content(db, hotels) -> dict[str, int]:
    from app.database.models import HotelProfile, HotelRestaurant, RoomFeature
    profiles = restaurants = 0
    for feature in db.scalars(select(RoomFeature)):
        if feature.code in FEATURES_AR and feature.data_status != "VERIFIED":
            feature.name_ar, feature.description_ar = FEATURES_AR[feature.code]
    for facility in db.scalars(select(HotelFacility)):
        if facility.code in FACILITIES_AR and facility.data_status != "VERIFIED":
            facility.name_ar, facility.description_ar = FACILITIES_AR[facility.code]
    for hotel in hotels:
        profile = db.scalar(select(HotelProfile).where(HotelProfile.property_id == hotel.id))
        if profile is not None and hotel.id in PROFILE_AR and profile.data_status != "VERIFIED":
            profile.description_ar, profile.highlights_ar = PROFILE_AR[hotel.id][0], PROFILE_AR[hotel.id][1]
            profiles += 1
        for policy in db.scalars(select(HotelPolicy).where(HotelPolicy.property_id == hotel.id)):
            if policy.data_status != "VERIFIED" and policy.policy_type in POLICY_AR:
                policy.title_ar, policy.description_ar = POLICY_AR[policy.policy_type]
        for row in db.scalars(select(HotelRestaurant).where(HotelRestaurant.property_id == hotel.id)):
            if row.data_status == "VERIFIED":
                continue
            row.venue_type_ar = VENUE_AR.get(row.venue_type)
            row.cuisine_ar = CUISINE_AR.get(row.cuisine or "")
            restaurants += 1
    return {"profiles_arabic": profiles, "restaurants_arabic": restaurants}


def seed_extended_data() -> dict[str, int]:
    db = SessionLocal()
    try:
        hotels = list(db.scalars(select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)))
        hotels = [h for h in hotels if h.id in AIRPORTS]
        stats: dict[str, int] = {"hotels": len(hotels)}
        from app.database.verified_room_data import apply_reported_room_counts
        stats.update(apply_reported_room_counts(db, hotels, verified_at=datetime.now(timezone.utc)))
        stats["standard_meal_plan_types_added"] = _seed_standard_meal_plan_types(db)
        for step in (_seed_facilities, _seed_airports, _seed_policies_and_faqs, _seed_rooms, _seed_arabic_content):
            stats.update(step(db, hotels))
        db.commit()
        return stats
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    print(seed_extended_data())
