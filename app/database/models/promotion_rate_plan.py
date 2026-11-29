
from sqlalchemy import (
    ForeignKey,
    Integer,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class PromotionRatePlan(Base):
    __tablename__ = "promotion_rate_plans"

    __table_args__ = (
        UniqueConstraint(
            "promotion_id",
            "rate_plan_id",
            name="uq_promotion_rate_plan",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    promotion_id: Mapped[int] = mapped_column(
        ForeignKey("promotions.id"),
        nullable=False,
        index=True,
    )

    rate_plan_id: Mapped[int] = mapped_column(
        ForeignKey("rate_plans.id"),
        nullable=False,
        index=True,
    )

    promotion = relationship(
        "Promotion",
        back_populates="rate_plan_links",
    )

    rate_plan = relationship(
        "RatePlan",
        back_populates="promotion_links",
    )
