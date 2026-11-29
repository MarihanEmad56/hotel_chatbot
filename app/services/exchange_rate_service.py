from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import ExchangeRate


RATE_PRECISION = Decimal("0.00000001")
MONEY_PRECISION = Decimal("0.01")


def to_decimal(value) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid numeric value.")

    if not result.is_finite():
        raise ValueError("Numeric value must be finite.")

    return result


def calculate_mid_rate(
    buy_rate: Decimal,
    sell_rate: Decimal,
) -> Decimal:
    buy_rate = to_decimal(buy_rate)
    sell_rate = to_decimal(sell_rate)

    if buy_rate <= 0 or sell_rate <= 0:
        raise ValueError("Exchange rates must be greater than zero.")

    mid_rate = (buy_rate + sell_rate) / Decimal("2")

    return mid_rate.quantize(
        RATE_PRECISION,
        rounding=ROUND_HALF_UP,
    )


def save_exchange_rate(
    db: Session,
    buy_rate: Decimal,
    sell_rate: Decimal,
    effective_at: datetime,
    source_name: str,
    source_url: str | None = None,
):
    buy_rate = to_decimal(buy_rate)
    sell_rate = to_decimal(sell_rate)

    if buy_rate <= 0 or sell_rate <= 0:
        raise ValueError("Exchange rates must be greater than zero.")

    if effective_at.tzinfo is None or effective_at.utcoffset() is None:
        raise ValueError("effective_at must include a timezone.")

    if not source_name or not source_name.strip():
        raise ValueError("Source name is required.")

    if source_url is not None and len(source_url) > 500:
        raise ValueError("Source URL must not exceed 500 characters.")

    buy_rate = buy_rate.quantize(
        RATE_PRECISION,
        rounding=ROUND_HALF_UP,
    )

    sell_rate = sell_rate.quantize(
        RATE_PRECISION,
        rounding=ROUND_HALF_UP,
    )

    mid_rate = calculate_mid_rate(buy_rate, sell_rate)

    statement = select(ExchangeRate).where(
        ExchangeRate.base_currency_code == "USD",
        ExchangeRate.quote_currency_code == "EGP",
        ExchangeRate.effective_at == effective_at,
    )

    try:
        existing_rate = db.scalars(statement).first()

        if existing_rate:
            existing_rate.buy_rate = buy_rate
            existing_rate.sell_rate = sell_rate
            existing_rate.rate = mid_rate
            existing_rate.source_name = source_name.strip()
            existing_rate.source_url = source_url

            exchange_rate = existing_rate

        else:
            exchange_rate = ExchangeRate(
                base_currency_code="USD",
                quote_currency_code="EGP",
                buy_rate=buy_rate,
                sell_rate=sell_rate,
                rate=mid_rate,
                effective_at=effective_at,
                source_name=source_name.strip(),
                source_url=source_url,
            )

            db.add(exchange_rate)

        db.commit()
        db.refresh(exchange_rate)

        return exchange_rate

    except Exception:
        db.rollback()
        raise


def get_latest_exchange_rate(
    db: Session,
    max_age_hours: int = 24,
):
    if max_age_hours <= 0:
        raise ValueError("max_age_hours must be greater than zero.")

    now = datetime.now(timezone.utc)
    minimum_valid_time = now - timedelta(hours=max_age_hours)

    statement = (
        select(ExchangeRate)
        .where(
            ExchangeRate.base_currency_code == "USD",
            ExchangeRate.quote_currency_code == "EGP",
            ExchangeRate.effective_at >= minimum_valid_time,
            ExchangeRate.effective_at <= now,
        )
        .order_by(ExchangeRate.effective_at.desc())
        .limit(1)
    )

    return db.scalars(statement).first()


def convert_currency(
    amount: Decimal,
    from_currency: str,
    to_currency: str,
    exchange_rate: Decimal,
) -> Decimal:
    amount = to_decimal(amount)
    exchange_rate = to_decimal(exchange_rate)

    if not isinstance(from_currency, str) or not isinstance(to_currency, str):
        raise ValueError("Currency codes must be strings.")

    from_currency = from_currency.strip().upper()
    to_currency = to_currency.strip().upper()

    if amount < 0:
        raise ValueError("Amount cannot be negative.")

    if exchange_rate <= 0:
        raise ValueError("Exchange rate must be greater than zero.")

    if from_currency == to_currency:
        return amount.quantize(
            MONEY_PRECISION,
            rounding=ROUND_HALF_UP,
        )

    if from_currency == "USD" and to_currency == "EGP":
        converted_amount = amount * exchange_rate

    elif from_currency == "EGP" and to_currency == "USD":
        converted_amount = amount / exchange_rate

    else:
        raise ValueError("Only EGP and USD conversion is supported.")

    return converted_amount.quantize(
        MONEY_PRECISION,
        rounding=ROUND_HALF_UP,
    )