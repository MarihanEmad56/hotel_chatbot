
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.database.models import HotelProperty


def get_all_hotels(db: Session):
    statement = (
        select(HotelProperty)
        .options(
            joinedload(HotelProperty.brand),
            joinedload(HotelProperty.city),
            joinedload(HotelProperty.profile),
        )
        .where(HotelProperty.is_active.is_(True))
        .order_by(HotelProperty.name)
    )

    return db.scalars(statement).unique().all()


def get_hotel_by_id(db: Session, hotel_id: int):
    statement = (
        select(HotelProperty)
        .options(
            joinedload(HotelProperty.brand),
            joinedload(HotelProperty.city),
            joinedload(HotelProperty.profile),
        )
        .where(
            HotelProperty.id == hotel_id,
            HotelProperty.is_active.is_(True),
        )
    )

    return db.scalars(statement).unique().first()


def get_hotels_by_city(db: Session, city_id: int):
    statement = (
        select(HotelProperty)
        .options(
            joinedload(HotelProperty.brand),
            joinedload(HotelProperty.city),
            joinedload(HotelProperty.profile),
        )
        .where(
            HotelProperty.city_id == city_id,
            HotelProperty.is_active.is_(True),
        )
        .order_by(HotelProperty.name)
    )
    return db.scalars(statement).unique().all()


def get_hotel_by_name(db: Session, hotel_name: str):
    statement = (
        select(HotelProperty)
        .options(
            joinedload(HotelProperty.brand),
            joinedload(HotelProperty.city),
        )
        .where(
            HotelProperty.name == hotel_name,
            HotelProperty.is_active.is_(True),
        )
    )

    return db.scalars(statement).unique().first()

def get_hotel_information(db: Session, hotel_id: int):
    hotel = get_hotel_by_id(
        db=db,
        hotel_id=hotel_id,
    )

    if hotel is None:
        return None

    return {
        "id": hotel.id,
        "name": hotel.name,
        "brand": hotel.brand.name if hotel.brand else None,
        "city": hotel.city.name if hotel.city else None,
        "address": hotel.address,
        "phone": hotel.phone,
        "email": hotel.email,
        "official_website_url": hotel.official_website_url,
        "latitude": hotel.latitude,
        "longitude": hotel.longitude,
        "google_maps_url": hotel.google_maps_url,
        "sample_contacts": [
            {
                "contact_type": contact.contact_type,
                "contact_value": contact.contact_value,
                "data_status": contact.data_status,
            }
            for contact in (hotel.contacts or [])
            if contact.data_status == "SAMPLE"
        ],
        "data_status": hotel.data_status,
        "description": hotel.profile.description if hotel.profile else None,
        "hotel_category": hotel.profile.hotel_category if hotel.profile else None,
        "star_rating": hotel.profile.star_rating if hotel.profile else None,
        "highlights": hotel.profile.highlights if hotel.profile else [],
        "check_in_time": hotel.profile.check_in_time if hotel.profile else None,
        "check_out_time": hotel.profile.check_out_time if hotel.profile else None,
        "reception_hours": hotel.profile.reception_hours if hotel.profile else None,
        "accessibility_information": hotel.profile.accessibility_information if hotel.profile else None,
        "service_information": hotel.profile.service_information if hotel.profile else None,
        "profile_data_status": hotel.profile.data_status if hotel.profile else "UNVERIFIED",
    }
