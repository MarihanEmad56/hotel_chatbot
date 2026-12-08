"""Detailed meal services and airport-transfer details for every branch (all SAMPLE).

Run after ``sample_seed`` and ``sample_seed_extended``::

    python -m app.database.sample_seed_meals_transfers

Every figure (hours, prices, waiting time, surcharges) is a plausible placeholder for development.
Replace with the hotel's real information and set ``data_status = 'VERIFIED'``; VERIFIED rows are
never overwritten by this script.
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select

from app.database.hotel_data import ALL, LUNCH_PLANS, DINNER_PLANS, VEG, OFFERINGS, VEHICLE_DETAIL

from app.database.models import (
    HotelAirport, HotelMealOffering, HotelProperty, HotelRestaurant, HotelTransferOption,
)
from app.database.sample_seed import SAMPLE, _upsert
from app.database.session import SessionLocal


# --------------------------------------------------------------------------- #
# Meal offerings. (meal_type, style, name, name_ar, hours, days, description, description_ar,
#                  highlights_en, highlights_ar, dietary, plans, charge, reservation, age_en, age_ar)
# --------------------------------------------------------------------------- #

# --------------------------------------------------------------------------- #
# Transfer details. Prices come from sample_seed_extended; here we add the operational detail.
# --------------------------------------------------------------------------- #


def _seed_offerings(db, hotels) -> int:
    count = 0
    for hotel in hotels:
        restaurants = list(db.scalars(select(HotelRestaurant).where(HotelRestaurant.property_id == hotel.id).order_by(HotelRestaurant.id)))
        buffet = next((r for r in restaurants if r.venue_type in ("Buffet", "All-Day Dining")), None)
        alacarte = [r for r in restaurants if r.venue_type in ("À La Carte", "Seafood Grill", "Grill", "Beach Grill")]
        lounge = next((r for r in restaurants if r.venue_type == "Lounge"), None)
        for (meal, style, name, name_ar, hours, days, desc, desc_ar, items, items_ar, diet, plans, charge, reserve, age, age_ar) in OFFERINGS:
            venue = None
            if style == "BUFFET" or meal in ("KIDS", "THEMED_NIGHTS") or name.startswith("Special"):
                venue = buffet
            elif name.startswith("À La Carte"):
                venue = alacarte[0] if alacarte else None
            elif meal == "LATE_NIGHT":
                venue = lounge
            description, description_ar = desc, desc_ar
            if name.startswith("À La Carte") and alacarte:
                names = ", ".join(r.name for r in alacarte[:4])
                description = f"{desc} Venues: {names}."
                description_ar = f"{desc_ar} المطاعم: {names}."
                items = [f"{r.name} ({r.cuisine or r.venue_type})" for r in alacarte[:4]] or items
                items_ar = [f"{r.name} ({r.cuisine_ar or r.venue_type_ar or r.venue_type})" for r in alacarte[:4]] or items_ar
            if hotel.id == 7 and meal == "BREAKFAST" and style == "BUFFET":
                name, name_ar = "Private Breakfast Service", "إفطار خاص"
                description = "Breakfast served in your villa or at the club restaurant, prepared to your order."
                description_ar = "إفطار يُقدَّم في الفيلا أو في مطعم النادي، ويُجهَّز حسب طلبك."
                venue = None
            _upsert(db, HotelMealOffering, {"property_id": hotel.id, "meal_type": meal, "name": name}, dict(
                restaurant_id=venue.id if venue else None, service_style=style, name_ar=name_ar,
                description=description, description_ar=description_ar, serving_hours=hours, serving_days=days,
                menu_highlights=items, menu_highlights_ar=items_ar, dietary_tags=diet, included_in_plans=plans,
                additional_charge=charge, reservation_required=reserve, age_note=age, age_note_ar=age_ar,
                is_active=True, data_status=SAMPLE,
            ))
            count += 1
    return count


def _seed_transfers(db, hotels) -> int:
    count = 0
    for hotel in hotels:
        phone_hint = "the concierge desk"
        for airport in db.scalars(select(HotelAirport).where(HotelAirport.property_id == hotel.id)):
            km = float(airport.distance_km or 20)
            airport.taxi_fare_min = Decimal(int(round((200 + 11 * km) / 50) * 50))
            airport.taxi_fare_max = Decimal(int(round((300 + 15 * km) / 50) * 50))
            airport.notes_ar = "المسافة والوقت تقريبيان، والأفضل تأكيدهم مع الفندق."
            for option in db.scalars(select(HotelTransferOption).where(HotelTransferOption.airport_id == airport.id)):
                detail = VEHICLE_DETAIL.get(option.vehicle_type)
                if detail is None or option.data_status == "VERIFIED":
                    continue
                price = float(option.price_amount or 0)
                option.vehicle_name_ar = detail["name_ar"]
                option.description, option.description_ar = detail["desc"], detail["desc_ar"]
                option.round_trip_price = Decimal(int(round(price * detail["round_trip_factor"] / 50) * 50)) if price else None
                option.free_waiting_minutes = detail["free_wait"]
                option.night_surcharge_percent = detail["night"] or None
                option.night_surcharge_hours = "22:00-06:00" if detail["night"] else None
                option.flight_tracking = detail["track"]
                option.departure_lead_minutes = detail["lead"]
                if option.vehicle_type == "SHARED_SHUTTLE":
                    option.meeting_point = "Meet the shuttle representative at the airport arrivals hall exit."
                    option.meeting_point_ar = "قابل مندوب الشاتل عند مخرج صالة الوصول في المطار."
                else:
                    option.meeting_point = "The driver waits in the arrivals hall holding a sign with your name."
                    option.meeting_point_ar = "السائق بيستناك في صالة الوصول ومعاه لوحة باسمك."
                option.cancellation_policy = "Free cancellation up to 24 hours before pick-up; after that the transfer may be charged."
                option.cancellation_policy_ar = "الإلغاء مجاني لحد 24 ساعة قبل موعد الاستقبال، وبعد كده ممكن تتحاسب على التوصيل."
                option.booking_instructions = (
                    f"Book through {phone_hint} at least {option.advance_notice_hours or 24} hours before arrival. "
                    "Send your flight number, arrival time, number of guests and number of suitcases."
                )
                option.booking_instructions_ar = (
                    f"احجز من خلال مكتب الكونسيرج قبل الوصول بـ {option.advance_notice_hours or 24} ساعة على الأقل، "
                    "وابعت رقم الرحلة وموعد الوصول وعدد الأفراد وعدد الشنط."
                )
                option.payment_methods = "Cash (EGP) or card at the concierge desk, or charged to the room"
                option.payment_methods_ar = "كاش بالجنيه أو كارت عند مكتب الكونسيرج، أو على حساب الغرفة"
                count += 1
    return count


def seed_meals_and_transfers() -> dict[str, int]:
    db = SessionLocal()
    try:
        hotels = list(db.scalars(select(HotelProperty).where(HotelProperty.is_active.is_(True)).order_by(HotelProperty.id)))
        stats = {"hotels": len(hotels), "meal_offerings": _seed_offerings(db, hotels), "transfer_options_detailed": _seed_transfers(db, hotels)}
        db.commit()
        return stats
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    print(seed_meals_and_transfers())
