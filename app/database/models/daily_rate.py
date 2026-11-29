
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class DailyRate(Base):
    __tablename__ = "daily_rates"

    __table_args__ = (
        UniqueConstraint(
            "rate_plan_id",
            "rate_date",
            "currency_code",
            name="uq_daily_rate_plan_date_currency",
        ),
        CheckConstraint(
            "price > 0",
            name="ck_daily_rate_price_positive",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    rate_plan_id: Mapped[int] = mapped_column(
        ForeignKey("rate_plans.id"),
        nullable=False,
        index=True,
    )

    rate_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
    )

    currency_code: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="EGP",
    )

    season_code: Mapped[str | None] = mapped_column(String(40))
    data_status: Mapped[str] = mapped_column(String(20), nullable=False, default="SAMPLE")

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    rate_plan = relationship(
        "RatePlan",
        back_populates="daily_rates",
    )
