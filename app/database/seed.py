
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.database.session import SessionLocal

from app.database.hotel_data import cities_data, properties_data, room_types_data, features_data, room_feature_mapping, facilities_data, hotel_facility_mapping

from app.database.models import (
    HotelBrand,
    City,
    HotelProperty,
    HotelFacility,
    HotelPropertyFacility,
    RoomType,
    RatePlan,
    Promotion,
    PromotionRoomType,
    PromotionRatePlan,
    RoomFeature,
    RoomTypeFeature,
)


# ==================================================
# 1. Reusable database helper
# ==================================================

def get_or_create(db, model, lookup, values=None):
    """
    Get an existing record or create it.
    Update its values if it already exists.
    """

    statement = select(model).filter_by(**lookup)

    record = db.scalar(statement)

    if record is None:
        record = model(
            **lookup,
            **(values or {}),
        )

        db.add(record)
        db.flush()

    else:
        if getattr(record, "data_status", None) == "VERIFIED":
            return record
        for key, value in (values or {}).items():
            setattr(record, key, value)

    return record


# ==================================================
# 2. Seed database
# ==================================================

def seed_database():

    db = SessionLocal()

    try:

        # ------------------------------------------
        # A. Hotel brand
        # ------------------------------------------

        rixos_brand = get_or_create(
            db,
            HotelBrand,
            lookup={
                "name": "Rixos",
            },
            values={
                "description": (
                    "Rixos hotel brand in Egypt. "
                    "Some database records are demo data."
                ),
                "website_url": "https://www.rixos.com/",
                "is_active": True,
            },
        )

        # ------------------------------------------
        # B. Egyptian cities
        # ------------------------------------------


        cities = {}

        for city_name, city_name_en in cities_data:

            city = get_or_create(
                db,
                City,
                lookup={
                    "name": city_name,
                },
                values={
                    "name_en": city_name_en,
                    "is_active": True,
                },
            )

            cities[city_name_en] = city

        # ------------------------------------------
        # C. Rixos hotels and locations
        # ------------------------------------------


        properties = {}

        for property_data in properties_data:

            city = cities[property_data["city"]]

            hotel_property = get_or_create(
                db,
                HotelProperty,
                lookup={
                    "brand_id": rixos_brand.id,
                    "city_id": city.id,
                    "name": property_data["name"],
                },
                values={
                    "address": property_data["address"],
                    "latitude": property_data["latitude"],
                    "longitude": property_data["longitude"],
                    "google_maps_url": property_data["google_maps_url"],
                    "phone": property_data["phone"],
                    "email": property_data["email"],
                    "is_active": True,
                },
            )

            properties[property_data["name"]] = hotel_property

        # ------------------------------------------
        # D. Room types
        # ------------------------------------------


        room_type_records = []

        for property_name, room_names in room_types_data.items():

            hotel_property = properties[property_name]

            for room_name in room_names:

                room_type = get_or_create(
                    db,
                    RoomType,
                    lookup={
                        "property_id": hotel_property.id,
                        "name": room_name,
                    },
                    values={
                        "description": (
                            "DEMO DATA - Room specifications "
                            "must be verified with the hotel."
                        ),
                        "max_adults": 2,
                        "max_children": 1,
                        "room_size_sqm": None,
                        "bed_type": None,
                        "view_type": None,
                        "has_balcony": False,
                        "has_terrace": False,
                        "is_active": True,
                    },
                )

                room_type_records.append(room_type)

        # ------------------------------------------
        # E. Room features
        # ------------------------------------------


        feature_records = {}

        for feature_data in features_data:

            feature = get_or_create(
                db,
                RoomFeature,
                lookup={
                    "code": feature_data["code"],
                },
                values={
                    "name": feature_data["name"],
                    "description": feature_data["description"],
                    "is_active": True,
                },
            )

            feature_records[feature.code] = feature

        # ------------------------------------------
        # F. Link clearly identified room features
        # ------------------------------------------


        for room_type in room_type_records:

            feature_codes = room_feature_mapping.get(
                room_type.name,
                [],
            )

            for feature_code in feature_codes:

                feature = feature_records[feature_code]

                get_or_create(
                    db,
                    RoomTypeFeature,
                    lookup={
                        "room_type_id": room_type.id,
                        "feature_id": feature.id,
                    },
                    values={
                        "is_available": True,
                    },
                )

        # ------------------------------------------
        # G. Hotel facilities
        # ------------------------------------------


        facility_records = {}

        for facility_data in facilities_data:

            facility = get_or_create(
                db,
                HotelFacility,
                lookup={
                    "code": facility_data["code"],
                },
                values={
                    "name": facility_data["name"],
                    "description": facility_data["description"],
                    "is_active": True,
                },
            )

            facility_records[facility.code] = facility

        # ------------------------------------------
        # H. Link facilities to hotels
        # ------------------------------------------
        #
        # These assignments are sample development
        # data used to test hotel facility queries.
        #
        # Replace them with verified hotel data
        # before production.
        # ------------------------------------------


        hotel_facility_links_count = 0

        for property_name, facility_codes in hotel_facility_mapping.items():

            hotel_property = properties[property_name]

            for facility_code in facility_codes:

                facility = facility_records[facility_code]

                get_or_create(
                    db,
                    HotelPropertyFacility,
                    lookup={
                        "property_id": hotel_property.id,
                        "facility_id": facility.id,
                    },
                    values={
                        "description": None,
                        "is_available": True,
                    },
                )

                hotel_facility_links_count += 1

        # ------------------------------------------
        # I. Demo rate plans
        # ------------------------------------------

        rate_plans = []

        for room_type in room_type_records:

            flexible_plan = get_or_create(
                db,
                RatePlan,
                lookup={
                    "room_type_id": room_type.id,
                    "code": "DEMO-FLEX",
                },
                values={
                    "name": "DEMO - Flexible Rate",
                    "description": (
                        "DEMO DATA - Flexible rate plan. "
                        "Not an official hotel policy."
                    ),
                    "meal_plan": "BREAKFAST",
                    "free_cancellation_before_hours": 168,
                    "cancellation_fee_type": "PERCENTAGE",
                    "cancellation_fee_percentage": Decimal("50"),
                    "cancellation_fee_amount": None,
                    "no_show_fee_percentage": Decimal("100"),
                    "requires_prepayment": False,
                    "cancellation_policy": (
                        "DEMO ONLY - Free cancellation until "
                        "7 days before arrival. Demo fees may "
                        "apply after that deadline."
                    ),
                    "is_active": True,
                },
            )

            non_refundable_plan = get_or_create(
                db,
                RatePlan,
                lookup={
                    "room_type_id": room_type.id,
                    "code": "DEMO-NRF",
                },
                values={
                    "name": "DEMO - Non-Refundable Rate",
                    "description": (
                        "DEMO DATA - Non-refundable rate plan. "
                        "Not an official hotel policy."
                    ),
                    "meal_plan": "BREAKFAST",
                    "free_cancellation_before_hours": 0,
                    "cancellation_fee_type": "FULL_STAY",
                    "cancellation_fee_percentage": None,
                    "cancellation_fee_amount": None,
                    "no_show_fee_percentage": Decimal("100"),
                    "requires_prepayment": True,
                    "cancellation_policy": (
                        "DEMO ONLY - This demo plan is "
                        "non-refundable."
                    ),
                    "is_active": True,
                },
            )

            rate_plans.append(
                (room_type, flexible_plan, non_refundable_plan)
            )

        today = date.today()

        # ------------------------------------------
        # Date-specific sample rates and inventory are no longer seeded.


        # ------------------------------------------

        demo_promotion = get_or_create(
            db,
            Promotion,
            lookup={
                "code": "DEMO10",
            },
            values={
                "name": "DEMO - Rixos 10% Offer",
                "description": (
                    "DEMO DATA - Temporary 10% demo promotion. "
                    "Not an official Rixos offer."
                ),
                "discount_type": "PERCENTAGE",
                "discount_value": Decimal("10"),
                "start_date": today,
                "end_date": today + timedelta(days=30),
                "terms_and_conditions": (
                    "DEMO ONLY - Replace these terms with "
                    "official hotel promotion terms."
                ),
                "is_active": True,
            },
        )

        for room_type, flexible_plan, non_refundable_plan in rate_plans:

            get_or_create(
                db,
                PromotionRoomType,
                lookup={
                    "promotion_id": demo_promotion.id,
                    "room_type_id": room_type.id,
                },
            )

            get_or_create(
                db,
                PromotionRatePlan,
                lookup={
                    "promotion_id": demo_promotion.id,
                    "rate_plan_id": flexible_plan.id,
                },
            )

            get_or_create(
                db,
                PromotionRatePlan,
                lookup={
                    "promotion_id": demo_promotion.id,
                    "rate_plan_id": non_refundable_plan.id,
                },
            )

        # ------------------------------------------
        # L. Commit all changes
        # ------------------------------------------

        from app.services.base_price_service import ensure_sample_room_base_prices
        sample_prices_added = ensure_sample_room_base_prices(db)

        db.commit()

        print("===================================")
        print("RIXOS DATABASE SEED COMPLETED")
        print("===================================")

        print(f"Brand: {rixos_brand.name}")
        print(f"Cities: {len(cities)}")
        print(f"Hotels: {len(properties)}")
        print(f"Room types: {len(room_type_records)}")
        print(f"Room features: {len(feature_records)}")
        print("Room feature links: 3")
        print(f"Hotel facilities: {len(facility_records)}")
        print(
            f"Hotel facility links: "
            f"{hotel_facility_links_count}"
        )
        print(f"Rate plans: {len(rate_plans) * 2}")
        print(f"Missing sample room base prices added: {sample_prices_added}")
        print("Promotion: DEMO10")
        print("Currency: EGP")
        print("===================================")

        print(
            "WARNING: Some hotel facility assignments, "
            "prices, inventory, policies and promotions "
            "are sample development data."
        )

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


# ==================================================
# 3. Run seed file directly
# ==================================================

if __name__ == "__main__":
    seed_database()
