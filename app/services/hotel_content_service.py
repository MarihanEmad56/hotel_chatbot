from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import HotelFAQ, HotelPolicy, HotelRestaurant


def get_hotel_restaurants(db: Session, hotel_id: int) -> list[dict]:
    rows = db.scalars(
        select(HotelRestaurant)
        .where(HotelRestaurant.property_id == hotel_id, HotelRestaurant.is_active.is_(True))
        .order_by(HotelRestaurant.venue_type, HotelRestaurant.name)
    ).all()
    return [{
        "name": row.name,
        "venue_type": row.venue_type,
        "cuisine": row.cuisine,
        "venue_type_ar": row.venue_type_ar,
        "cuisine_ar": row.cuisine_ar,
        "description": row.description,
        "location": row.location,
        "operating_hours": row.operating_hours,
        "meal_periods": row.meal_periods,
        "reservation_required": row.reservation_required,
        "additional_charge": row.additional_charge,
        "dress_code": row.dress_code,
        "data_status": row.data_status,
    } for row in rows]


def get_hotel_policies(
    db: Session,
    hotel_id: int,
    policy_type: str | None = None,
) -> list[dict]:
    statement = select(HotelPolicy).where(
        HotelPolicy.property_id == hotel_id,
        HotelPolicy.is_active.is_(True),
    )
    if policy_type:
        statement = statement.where(HotelPolicy.policy_type == policy_type)
    rows = db.scalars(statement.order_by(HotelPolicy.policy_type, HotelPolicy.title)).all()
    return [{
        "policy_type": row.policy_type,
        "title": row.title,
        "description": row.description,
        "title_ar": row.title_ar,
        "description_ar": row.description_ar,
        "conditions": row.conditions,
        "valid_from": row.valid_from,
        "valid_to": row.valid_to,
        "data_status": row.data_status,
    } for row in rows]


def search_hotel_faqs(
    db: Session,
    hotel_id: int,
    language: str,
    category: str | None = None,
    limit: int = 10,
) -> list[dict]:
    statement = select(HotelFAQ).where(
        HotelFAQ.property_id == hotel_id,
        HotelFAQ.language == language,
        HotelFAQ.is_active.is_(True),
    )
    if category:
        statement = statement.where(HotelFAQ.category == category)
    rows = db.scalars(statement.order_by(HotelFAQ.category, HotelFAQ.id).limit(limit)).all()
    return [{
        "category": row.category,
        "question": row.question,
        "answer": row.answer,
        "data_status": row.data_status,
    } for row in rows]
