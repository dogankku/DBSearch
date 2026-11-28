"""Fiyat metinlerini Decimal'e çevirir.

Türkçe ("1.299,90 TL"), İngilizce ("1,299.90") ve sade ("1299.9") biçimleri destekler.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_NUM_RE = re.compile(r"\d[\d.,\s ]*")


def parse_price(value) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            d = Decimal(str(value))
        except InvalidOperation:
            return None
        return d.quantize(Decimal("0.01")) if d > 0 else None

    text = str(value)
    m = _NUM_RE.search(text)
    if not m:
        return None
    raw = re.sub(r"[\s ]", "", m.group(0)).strip(".,")
    if not raw:
        return None

    has_dot, has_comma = "." in raw, "," in raw
    if has_dot and has_comma:
        # Son görülen ayraç ondalık ayracıdır
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif has_comma:
        parts = raw.split(",")
        # "1,299" (binlik) ile "12,5" / "1299,90" (ondalık) ayrımı
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            raw = raw.replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif has_dot:
        parts = raw.split(".")
        # "1.299" / "1.299.000" Türkçe binlik; "12.5" / "1299.90" ondalık
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            raw = raw.replace(".", "")

    try:
        d = Decimal(raw)
    except InvalidOperation:
        return None
    return d.quantize(Decimal("0.01")) if d > 0 else None
