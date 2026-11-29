
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database.session import get_db
from app.database.models import (
    Promotion,
    PromotionRoomType,
    PromotionRatePlan,
)


router = APIRouter(
    prefix="/promotions",
    tags=["Promotions"],
)


def serialize_promotion(promotion):
    return {
        "id": promotion.id,
        "name": promotion.name,
        "code": promotion.code,
        "description": promotion.description,
        "discount_type": promotion.discount_type,
        "discount_value": promotion.discount_value,
        "start_date": promotion.start_date,
        "end_date": promotion.end_date,
        "terms_and_conditions": promotion.terms_and_conditions,
        "applicable_room_types": [
            {
                "id": link.room_type.id,
                "name": link.room_type.name,
            }
            for link in promotion.room_type_links
        ],
        "applicable_rate_plans": [
            {
                "id": link.rate_plan.id,
                "name": link.rate_plan.name,
            }
            for link in promotion.rate_plan_links
        ],
    }


def is_internal_promotion(promotion) -> bool:
    text = " ".join(filter(None, (
        promotion.name,
        promotion.description,
        promotion.terms_and_conditions,
    ))).casefold()
    return "demo" in text or "sample" in text or "test record" in text


def get_promotion_query():
    return (
        select(Promotion)
        .options(
            selectinload(Promotion.room_type_links)
            .selectinload(PromotionRoomType.room_type),
            selectinload(Promotion.rate_plan_links)
            .selectinload(PromotionRatePlan.rate_plan),
        )
    )


@router.get("/")
def list_active_promotions(
    db: Session = Depends(get_db),
):
    today = date.today()

    statement = (
        get_promotion_query()
        .where(
            Promotion.is_active.is_(True),
            Promotion.start_date <= today,
            Promotion.end_date >= today,
        )
        .order_by(Promotion.start_date)
    )

    promotions = [
        promotion for promotion in db.scalars(statement).all()
        if not is_internal_promotion(promotion)
    ]

    return {
        "total_promotions": len(promotions),
        "promotions": [
            serialize_promotion(promotion)
            for promotion in promotions
        ],
    }


@router.get("/{promotion_id}")
def get_promotion_details(
    promotion_id: int,
    db: Session = Depends(get_db),
):
    today = date.today()

    statement = get_promotion_query().where(
        Promotion.id == promotion_id,
        Promotion.is_active.is_(True),
        Promotion.start_date <= today,
        Promotion.end_date >= today,
    )

    promotion = db.scalars(statement).first()

    if promotion is None or is_internal_promotion(promotion):
        raise HTTPException(
            status_code=404,
            detail="Active promotion not found.",
        )

    return serialize_promotion(promotion)
