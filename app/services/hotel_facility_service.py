
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database.models import (
    HotelProperty,
    HotelPropertyFacility,
)


def get_hotel_facilities(
    db: Session,
    hotel_id: int,
):
    """
    Return all active facilities linked to a specific hotel.
    """

    statement = (
        select(HotelPropertyFacility)
        .options(
            selectinload(
                HotelPropertyFacility.facility
            )
        )
        .join(
            HotelProperty,
            HotelProperty.id
            == HotelPropertyFacility.property_id,
        )
        .where(
            HotelProperty.id == hotel_id,
            HotelProperty.is_active.is_(True),
            HotelPropertyFacility.facility.has(
                is_active=True
            ),
        )
        .order_by(
            HotelPropertyFacility.id
        )
    )

    return db.scalars(statement).all()


def get_hotel_facilities_by_name(
    db: Session,
    hotel_name: str,
):
    """
    Return a hotel's facilities using its exact name.
    """

    statement = (
        select(HotelProperty)
        .where(
            HotelProperty.name == hotel_name,
            HotelProperty.is_active.is_(True),
        )
    )

    hotel = db.scalars(statement).first()

    if hotel is None:
        return None

    facilities = get_hotel_facilities(
        db=db,
        hotel_id=hotel.id,
    )

    return {
        "hotel_id": hotel.id,
        "hotel_name": hotel.name,
        "facilities": [
            {
                "name": link.facility.name,
                "name_ar": link.facility.name_ar,
                "code": link.facility.code,
                "description": (
                    link.description
                    or link.facility.description
                ),
                "description_ar": link.facility.description_ar,
                "is_available": link.is_available,
                "category": link.facility.category,
                "location": link.location,
                "operating_hours": link.operating_hours,
                "reservation_required": link.reservation_required,
                "additional_charge": link.additional_charge,
                "attributes": link.attributes,
                "data_status": link.data_status,
            }
            for link in facilities
        ],
    }
