from decimal import Decimal

import pytest

from app.scrapers.price_parse import parse_price


@pytest.mark.parametrize("text,expected", [
    ("1.299,90 TL", "1299.90"),
    ("₺1.299", "1299.00"),
    ("12.345.678,5", "12345678.50"),
    ("1,299.90", "1299.90"),
    ("1299.9", "1299.90"),
    ("1299,90", "1299.90"),
    ("  899 TL ", "899.00"),
    (499.5, "499.50"),
    ("49,99", "49.99"),
    ("1,299", "1299.00"),
])
def test_parse(text, expected):
    assert parse_price(text) == Decimal(expected)


@pytest.mark.parametrize("text", [None, "", "Tükendi", "0", 0])
def test_parse_none(text):
    assert parse_price(text) is None
