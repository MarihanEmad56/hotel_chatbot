from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database.models import Promotion, PromotionRatePlan, PromotionRoomType, RoomType


def get_hotel_promotions(
    db: Session,
    hotel_id: int,
    check_in: date | None = None,
    check_out: date | None = None,
) -> list[dict]:
    """Return active promotions explicitly linked to this hotel's rooms/plans."""
    today = date.today()
    effective_start = check_in or today
    effective_end = check_out or today
    statement = (
        select(Promotion)
        .options(
            selectinload(Promotion.room_type_links).selectinload(PromotionRoomType.room_type),
            selectinload(Promotion.rate_plan_links).selectinload(PromotionRatePlan.rate_plan),
        )
        .where(
            Promotion.is_active.is_(True),
            Promotion.start_date <= effective_start,
            Promotion.end_date >= effective_end,
        )
        .order_by(Promotion.start_date, Promotion.name)
    )
    promotions = db.scalars(statement).unique().all()
    records = []
    for promotion in promotions:
        eligible_rooms = {
            link.room_type.id: link.room_type
            for link in promotion.room_type_links
            if link.room_type
            and link.room_type.property_id == hotel_id
            and link.room_type.is_active
        }
        eligible_plans = {
            link.rate_plan.id: link.rate_plan
            for link in promotion.rate_plan_links
            if link.rate_plan
            and link.rate_plan.is_active
            and link.rate_plan.room_type
            and link.rate_plan.room_type.property_id == hotel_id
            and link.rate_plan.room_type.is_active
        }
        if not eligible_rooms and not eligible_plans:
            continue
        records.append({
            "name": promotion.name,
            "description": promotion.description,
            "discount_type": promotion.discount_type,
            "discount_value": str(promotion.discount_value),
            "start_date": promotion.start_date.isoformat(),
            "end_date": promotion.end_date.isoformat(),
            "terms_and_conditions": promotion.terms_and_conditions,
            "eligible_room_types": sorted({room.name for room in eligible_rooms.values()}),
            "eligible_rate_plans": sorted({plan.name for plan in eligible_plans.values()}),
            "minimum_stay_nights": promotion.minimum_stay_nights,
            "exclusions": promotion.exclusions,
            "combinable": promotion.combinable,
            "data_status": promotion.data_status,
        })
    return records
