"""Alarm motoru: eski ve yeni duruma bakıp tetiklenen kuralları belirler.

Saf fonksiyonlardır, veritabanına dokunmaz; bu sayede kolayca test edilir.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.models import RuleType


@dataclass
class State:
    price: Decimal | None
    in_stock: bool | None


@dataclass
class RuleInput:
    id: int
    rule_type: RuleType
    threshold: Decimal | None
    is_triggered: bool = False


@dataclass
class Trigger:
    rule_id: int
    message: str
    # Durum kuralları için yeni "tetiklendi" bayrağı (tekrar alarm göndermemek için)
    new_is_triggered: bool


def fmt_tl(v: Decimal | None) -> str:
    if v is None:
        return "-"
    s = f"{v:,.2f}"  # 1,234.50
    return s.replace(",", "X").replace(".", ",").replace("X", ".") + " TL"


def pct_change(old: Decimal, new: Decimal) -> Decimal:
    return (new - old) / old * Decimal(100)


def evaluate(rules: list[RuleInput], old: State | None, new: State, title: str) -> tuple[list[Trigger], dict[int, bool]]:
    """Tetiklenen alarmları ve güncellenmesi gereken is_triggered bayraklarını döndürür."""
    triggers: list[Trigger] = []
    flag_updates: dict[int, bool] = {}
    name = (title or "Ürün")[:80]

    for r in rules:
        t = r.rule_type
        thr = r.threshold

        # --- Durum kuralları: koşul sağlandığında bir kez, bozulunca sıfırlanır
        if t in (RuleType.TARGET_PRICE, RuleType.PRICE_ABOVE):
            if new.price is None or thr is None:
                continue
            ok = new.price <= thr if t == RuleType.TARGET_PRICE else new.price >= thr
            if ok and not r.is_triggered:
                verb = "hedef fiyatına düştü 🎯" if t == RuleType.TARGET_PRICE else "eşiği geçti ⚠️"
                triggers.append(Trigger(r.id, f"{name}\n{verb}\nŞu an: {fmt_tl(new.price)} (eşik {fmt_tl(thr)})", True))
            elif not ok and r.is_triggered:
                flag_updates[r.id] = False
            continue

        # --- Değişim kuralları: önceki ölçüm gerekir
        if old is None:
            continue

        if t in (RuleType.PERCENT_DROP, RuleType.PERCENT_RISE, RuleType.ANY_CHANGE):
            if old.price is None or new.price is None or old.price == new.price:
                continue
            change = pct_change(old.price, new.price)
            arrow = "📉" if change < 0 else "📈"
            msg = f"{name}\n{arrow} {fmt_tl(old.price)} → {fmt_tl(new.price)} ({change:+.1f}%)"
            if t == RuleType.ANY_CHANGE:
                triggers.append(Trigger(r.id, msg, False))
            elif t == RuleType.PERCENT_DROP and thr is not None and change <= -thr:
                triggers.append(Trigger(r.id, "Ani düşüş!\n" + msg, False))
            elif t == RuleType.PERCENT_RISE and thr is not None and change >= thr:
                triggers.append(Trigger(r.id, "Ani artış / zam!\n" + msg, False))

        elif t == RuleType.BACK_IN_STOCK:
            if old.in_stock is False and new.in_stock is True:
                triggers.append(Trigger(r.id, f"{name}\n✅ Tekrar stokta! Fiyat: {fmt_tl(new.price)}", False))

        elif t == RuleType.OUT_OF_STOCK:
            if old.in_stock is True and new.in_stock is False:
                triggers.append(Trigger(r.id, f"{name}\n❌ Stok tükendi.", False))

    return triggers, flag_updates
