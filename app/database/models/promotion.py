
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Promotion(Base):
    __tablename__ = "promotions"

    __table_args__ = (
        CheckConstraint(
            """
            (
                discount_type = 'PERCENTAGE'
                AND discount_value > 0
                AND discount_value <= 100
            )
            OR
            (
                discount_type = 'FIXED_AMOUNT'
                AND discount_value > 0
            )
            """,
            name="ck_promotion_discount_value_valid",
        ),
        CheckConstraint(
            "discount_type IN ('PERCENTAGE', 'FIXED_AMOUNT')",
            name="ck_promotion_discount_type_valid",
        ),
        CheckConstraint(
            "end_date >= start_date",
            name="ck_promotion_date_range_valid",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    code: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        unique=True,
        index=True,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    discount_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    discount_value: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    start_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    end_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    terms_and_conditions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    minimum_stay_nights: Mapped[int | None] = mapped_column(SmallInteger)
    exclusions: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    combinable: Mapped[bool | None] = mapped_column(Boolean)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    room_type_links = relationship(
        "PromotionRoomType",
        back_populates="promotion",
        cascade="all, delete-orphan",
    )

    rate_plan_links = relationship(
        "PromotionRatePlan",
        back_populates="promotion",
        cascade="all, delete-orphan",
    )
