
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database.models import HotelProperty, RoomType, RoomTypeFeature


def get_room_types_by_hotel(db: Session, hotel_id: int):
    statement = (
        select(RoomType)
        .options(
            selectinload(RoomType.feature_links)
            .selectinload(RoomTypeFeature.feature)
        )
        .where(
            RoomType.property_id == hotel_id,
            RoomType.is_active.is_(True),
        )
        .order_by(RoomType.name)
    )

    return list(db.scalars(statement).all())


def get_room_types_by_city(db: Session, city_id: int):
    """Return every active, non-placeholder room across active city properties.

    Property identity is eagerly loaded so city-wide results remain explicitly
    scoped to their branch when they are serialized for the concierge.
    """
    statement = (
        select(RoomType)
        .join(RoomType.property)
        .options(
            joinedload(RoomType.property).joinedload(HotelProperty.city),
            joinedload(RoomType.property).joinedload(HotelProperty.brand),
            selectinload(RoomType.feature_links)
            .selectinload(RoomTypeFeature.feature),
        )
        .where(
            HotelProperty.city_id == city_id,
            HotelProperty.is_active.is_(True),
            RoomType.is_active.is_(True),
        )
        .order_by(HotelProperty.name, RoomType.name)
    )
    return list(db.scalars(statement).unique().all())


def get_room_type_by_id(
    db: Session,
    hotel_id: int,
    room_type_id: int,
):
    statement = (
        select(RoomType)
        .options(
            selectinload(RoomType.feature_links)
            .selectinload(RoomTypeFeature.feature)
        )
        .where(
            RoomType.id == room_type_id,
            RoomType.property_id == hotel_id,
            RoomType.is_active.is_(True),
        )
    )

    return db.scalars(statement).first()
