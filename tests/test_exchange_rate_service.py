
from decimal import Decimal

import pytest

from app.services.exchange_rate_service import (
    calculate_mid_rate,
    convert_currency,
    to_decimal,
)


def test_calculate_mid_rate():
    result = calculate_mid_rate(
        buy_rate=Decimal("49.90"),
        sell_rate=Decimal("50.10"),
    )

    assert result == Decimal("50.00000000")


def test_convert_egp_to_usd():
    result = convert_currency(
        amount=Decimal("13500.00"),
        from_currency="EGP",
        to_currency="USD",
        exchange_rate=Decimal("50.00"),
    )

    assert result == Decimal("270.00")


def test_convert_usd_to_egp():
    result = convert_currency(
        amount=Decimal("270.00"),
        from_currency="USD",
        to_currency="EGP",
        exchange_rate=Decimal("50.00"),
    )

    assert result == Decimal("13500.00")


def test_convert_same_currency():
    result = convert_currency(
        amount=Decimal("13500"),
        from_currency="EGP",
        to_currency="EGP",
        exchange_rate=Decimal("50.00"),
    )

    assert result == Decimal("13500.00")


def test_calculate_mid_rate_with_invalid_values():
    with pytest.raises(ValueError):
        calculate_mid_rate(
            buy_rate=Decimal("0"),
            sell_rate=Decimal("50.00"),
        )


def test_convert_currency_with_invalid_exchange_rate():
    with pytest.raises(ValueError):
        convert_currency(
            amount=Decimal("13500"),
            from_currency="EGP",
            to_currency="USD",
            exchange_rate=Decimal("0"),
        )


def test_convert_currency_with_unsupported_currency():
    with pytest.raises(ValueError):
        convert_currency(
            amount=Decimal("13500"),
            from_currency="EGP",
            to_currency="EUR",
            exchange_rate=Decimal("50.00"),
        )


def test_convert_currency_with_negative_amount():
    with pytest.raises(ValueError):
        convert_currency(
            amount=Decimal("-100"),
            from_currency="EGP",
            to_currency="USD",
            exchange_rate=Decimal("50.00"),
        )


def test_to_decimal_with_invalid_value():
    with pytest.raises(ValueError):
        to_decimal("not-a-number")
