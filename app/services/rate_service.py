from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import RatePlan


def get_rate_plans_by_room(db: Session, room_type_id: int):
    """Return active meal/cancellation plans; prices are stored on RoomType."""
    statement = (
        select(RatePlan)
        .where(
            RatePlan.room_type_id == room_type_id,
            RatePlan.is_active.is_(True),
            ~RatePlan.name.ilike("%demo%"),
            ~RatePlan.code.ilike("%demo%"),
            (RatePlan.description.is_(None) | ~RatePlan.description.ilike("%demo data%")),
        )
        .order_by(RatePlan.name)
    )
    return db.scalars(statement).all()
