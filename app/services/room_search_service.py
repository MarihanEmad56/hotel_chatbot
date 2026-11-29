from sqlalchemy import and_, select
from sqlalchemy.orm import Session, selectinload

from app.database.models import HotelProperty, RoomFeature, RoomType, RoomTypeFeature


def search_rooms(
    db: Session,
    city_id: int | None = None,
    hotel_id: int | None = None,
    room_type_ids: list[int] | None = None,
    accommodation_type: str | None = None,
    room_category: str | None = None,
    bedroom_count: int | None = None,
    feature_codes: list[str] | None = None,
    limit: int = 50,
    offset: int = 0,
):
    """Search the room catalog only; this function does not inspect dates or stock."""
    if limit < 1 or limit > 100:
        raise ValueError("Limit must be between 1 and 100.")
    if offset < 0:
        raise ValueError("Offset cannot be negative.")
    if bedroom_count is not None and bedroom_count < 1:
        raise ValueError("Bedroom count must be at least 1.")

    statement = (
        select(RoomType)
        .join(RoomType.property)
        .options(
            selectinload(RoomType.property).selectinload(HotelProperty.city),
            selectinload(RoomType.property).selectinload(HotelProperty.brand),
            selectinload(RoomType.feature_links).selectinload(RoomTypeFeature.feature),
        )
        .where(
            RoomType.is_active.is_(True),
            ~RoomType.name.ilike("%demo%"),
            HotelProperty.is_active.is_(True),
        )
    )
    if city_id is not None:
        statement = statement.where(HotelProperty.city_id == city_id)
    if hotel_id is not None:
        statement = statement.where(RoomType.property_id == hotel_id)
    if room_type_ids is not None:
        if not room_type_ids:
            return []
        statement = statement.where(RoomType.id.in_(room_type_ids))
    if accommodation_type:
        statement = statement.where(RoomType.accommodation_type == accommodation_type.strip().upper())
    if room_category:
        statement = statement.where(RoomType.room_category == room_category.strip().upper())
    if bedroom_count is not None:
        statement = statement.where(RoomType.bedroom_count == bedroom_count)
    for code in {code.strip().upper() for code in (feature_codes or []) if code and code.strip()}:
        statement = statement.where(RoomType.feature_links.any(and_(
            RoomTypeFeature.is_available.is_(True),
            RoomTypeFeature.feature.has(and_(RoomFeature.code == code, RoomFeature.is_active.is_(True))),
        )))

    rooms = db.scalars(statement.order_by(HotelProperty.name, RoomType.name).limit(limit).offset(offset)).all()
    results = []
    for room in rooms:
        hotel = room.property
        results.append({
            "room_type": room,
            "hotel": hotel,
            "city": hotel.city,
            "brand": hotel.brand,
            "features": [link.feature for link in room.feature_links
                         if link.is_available and link.feature and link.feature.is_active],
            "availability": None,
            "prices": [],
        })
    return results
