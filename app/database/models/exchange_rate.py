
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ExchangeRate(Base):
    __tablename__ = "exchange_rates"

    __table_args__ = (
        UniqueConstraint(
            "base_currency_code",
            "quote_currency_code",
            "effective_at",
            name="uq_exchange_rate_pair_effective_at",
        ),
        CheckConstraint(
            "base_currency_code = 'USD' AND quote_currency_code = 'EGP'",
            name="ck_exchange_rate_usd_to_egp_only",
        ),
        CheckConstraint(
            "length(base_currency_code) = 3 AND base_currency_code = upper(base_currency_code)",
            name="ck_exchange_rate_base_currency_valid",
        ),
        CheckConstraint(
            "length(quote_currency_code) = 3 AND quote_currency_code = upper(quote_currency_code)",
            name="ck_exchange_rate_quote_currency_valid",
        ),
        CheckConstraint(
            "base_currency_code != quote_currency_code",
            name="ck_exchange_rate_currencies_different",
        ),
        CheckConstraint(
            "buy_rate > 0",
            name="ck_exchange_rate_buy_positive",
        ),
        CheckConstraint(
            "rate = ROUND((buy_rate + sell_rate) / 2, 8)",
            name="ck_exchange_rate_mid_rate_valid",
        ),
        CheckConstraint(
            "rate > 0",
            name="ck_exchange_rate_positive",
        ),
        CheckConstraint(
            "sell_rate > 0",
            name="ck_exchange_rate_sell_positive",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    base_currency_code: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
    )

    quote_currency_code: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
    )

    buy_rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
    )

    sell_rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
    )

    rate: Mapped[Decimal] = mapped_column(
        Numeric(18, 8),
        nullable=False,
    )

    source_name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    source_url: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )

    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
