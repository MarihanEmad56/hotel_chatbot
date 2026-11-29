
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class RatePlan(Base):
    __tablename__ = "rate_plans"

    __table_args__ = (
        UniqueConstraint(
            "room_type_id",
            "code",
            name="uq_rate_plan_room_type_code",
        ),
        CheckConstraint(
            """
            (
                cancellation_fee_type = 'PERCENTAGE'
                AND cancellation_fee_percentage IS NOT NULL
                AND cancellation_fee_percentage BETWEEN 0 AND 100
                AND cancellation_fee_amount IS NULL
            )
            OR
            (
                cancellation_fee_type = 'FIXED_AMOUNT'
                AND cancellation_fee_amount IS NOT NULL
                AND cancellation_fee_amount > 0
                AND cancellation_fee_percentage IS NULL
            )
            OR
            (
                cancellation_fee_type IN ('ONE_NIGHT', 'FULL_STAY')
                AND cancellation_fee_percentage IS NULL
                AND cancellation_fee_amount IS NULL
            )
            """,
            name="ck_rate_plan_cancellation_fee_values_valid",
        ),
        CheckConstraint(
            "cancellation_fee_type IN ('PERCENTAGE', 'ONE_NIGHT', 'FIXED_AMOUNT', 'FULL_STAY')",
            name="ck_rate_plan_cancellation_fee_type_valid",
        ),
        CheckConstraint(
            "meal_plan IN ('ROOM_ONLY', 'BREAKFAST', 'HALF_BOARD', 'FULL_BOARD', 'ALL_INCLUSIVE')",
            name="ck_rate_plan_meal_plan_valid",
        ),
        CheckConstraint(
            "base_price IS NULL OR base_price > 0",
            name="ck_rate_plan_base_price_positive",
        ),
        CheckConstraint(
            "base_price IS NULL OR (base_price_currency_code = 'EGP' AND base_price_source IS NOT NULL AND base_price_data_status IN ('SAMPLE', 'VERIFIED') AND base_price_created_at IS NOT NULL)",
            name="ck_rate_plan_base_price_provenance",
        ),
        CheckConstraint(
            "free_cancellation_before_hours >= 0",
            name="ck_rate_plan_free_cancellation_hours_non_negative",
        ),
        CheckConstraint(
            "length(trim(code)) > 0",
            name="ck_rate_plan_code_not_empty",
        ),
        CheckConstraint(
            "length(trim(name)) > 0",
            name="ck_rate_plan_name_not_empty",
        ),
        CheckConstraint(
            "no_show_fee_percentage BETWEEN 0 AND 100",
            name="ck_rate_plan_no_show_percentage_valid",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    room_type_id: Mapped[int] = mapped_column(
        ForeignKey("room_types.id"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    meal_plan: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    # Optional room- and plan-specific indicative base price. PostgreSQL keeps
    # this stable; date-specific prices remain in daily_rates.
    base_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    base_price_currency_code: Mapped[str | None] = mapped_column(String(3), nullable=True)
    base_price_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    base_price_data_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    base_price_created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    free_cancellation_before_hours: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    cancellation_fee_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    cancellation_fee_percentage: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )

    cancellation_fee_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2),
        nullable=True,
    )

    no_show_fee_percentage: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        default=100,
    )

    requires_prepayment: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    cancellation_policy: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    minimum_stay_nights: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    maximum_occupancy: Mapped[int | None] = mapped_column(SmallInteger)
    included_services: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    conditions: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    modification_policy: Mapped[str | None] = mapped_column(Text)
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    room_type = relationship(
        "RoomType",
        back_populates="rate_plans",
    )

    daily_rates = relationship(
        "DailyRate",
        back_populates="rate_plan",
    )

    promotion_links = relationship(
        "PromotionRatePlan",
        back_populates="rate_plan",
    )
