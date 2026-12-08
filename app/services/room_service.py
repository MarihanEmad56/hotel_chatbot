
import logging
from time import perf_counter

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.database.models import HotelProperty, RoomType, RoomTypeFeature

logger = logging.getLogger(__name__)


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


def search_room_types_by_requirements(db: Session, hotel_id: int, requirements):
    """Apply supported, recorded room constraints in SQL before any ranking.

    Bed count has no dedicated column. It is matched only when bed_type
    explicitly encodes a count or a twin-bed pair; unquantified descriptions
    are not treated as proof of a requested number of beds.
    """
    started = perf_counter()
    statement = (
        select(RoomType)
        .where(RoomType.property_id == hotel_id, RoomType.is_active.is_(True))
    )
    if requirements.guests is not None:
        capacity = func.coalesce(RoomType.max_occupancy, RoomType.max_adults + RoomType.max_children)
        statement = statement.where(capacity >= requirements.guests)
    if requirements.adults is not None:
        statement = statement.where(RoomType.max_adults >= requirements.adults)
    if requirements.children is not None:
        statement = statement.where(RoomType.max_children >= requirements.children)
    if requirements.bedrooms is not None:
        statement = statement.where(RoomType.bedroom_count == requirements.bedrooms)
    if requirements.view:
        patterns = {
            "sea": ("%sea%", "%ocean%", "%beach%", "%بحر%", "%شاطئ%", "%شاطي%"),
            "garden": ("%garden%", "%park%", "%جنينه%", "%جنينة%", "%حديقه%", "%حديقة%"),
            "pool": ("%pool%", "%مسبح%", "%حمام سباحة%", "%حمام سباحه%"),
        }[requirements.view]
        statement = statement.where(or_(*(RoomType.view_type.ilike(p) for p in patterns)))
    if requirements.bed_kind:
        statement = statement.where(RoomType.bed_type.ilike(f"%{requirements.bed_kind}%"))
    if requirements.private_pool:
        statement = statement.where(or_(
            RoomType.has_private_pool.is_(True),
            RoomType.pool_access_type == "PRIVATE_POOL",
        ))
    if requirements.beds is not None:
        bed = func.lower(RoomType.bed_type)
        if requirements.beds == 1:
            statement = statement.where(or_(
                bed.like("1 %bed%"), bed.like("king bed%"), bed.like("% king bed%"),
                bed.like("queen bed%"), bed.like("% queen bed%"), bed.like("single bed%"),
                bed.like("% single bed%"), bed.like("double bed%"), bed.like("% double bed%"),
            ), ~bed.like("%twin bed%"))
        elif requirements.beds == 2:
            statement = statement.where(or_(bed.like("2 %bed%"), bed.like("%twin bed%")))
        else:
            statement = statement.where(bed.like(f"{requirements.beds} %bed%"))
    try:
        rooms = list(db.scalars(statement.order_by(RoomType.name)).all())
    except Exception:
        logger.exception("room_constraints_query_failed hotel_id=%s duration_ms=%.1f",
                         hotel_id, (perf_counter() - started) * 1000)
        raise
    logger.info("room_constraints_query_complete hotel_id=%s result_count=%s duration_ms=%.1f",
                hotel_id, len(rooms), (perf_counter() - started) * 1000)
    return rooms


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
