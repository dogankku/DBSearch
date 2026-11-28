"""Veritabanı modelleri.

User 1─* Product 1─* PriceSnapshot
                 1─* AlertRule
User 1─* Notification
"""
from __future__ import annotations

import enum
import secrets
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    plan: Mapped[str] = mapped_column(String(32), default="free")
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_link_code: Mapped[str] = mapped_column(
        String(32), default=lambda: secrets.token_hex(8), unique=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    products: Mapped[list[Product]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(Text)
    site: Mapped[str] = mapped_column(String(64), default="generic")
    custom_selector: Mapped[str | None] = mapped_column(String(255), nullable=True)

    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    image_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    sku: Mapped[str | None] = mapped_column(String(128), nullable=True)
    currency: Mapped[str] = mapped_column(String(8), default="TRY")
    current_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    in_stock: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    seller: Mapped[str | None] = mapped_column(String(255), nullable=True)

    check_interval_min: Mapped[int] = mapped_column(Integer, default=60)
    next_check_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    fail_count: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user: Mapped[User] = relationship(back_populates="products")
    snapshots: Mapped[list[PriceSnapshot]] = relationship(
        back_populates="product", cascade="all, delete-orphan", order_by="PriceSnapshot.checked_at"
    )
    rules: Mapped[list[AlertRule]] = relationship(back_populates="product", cascade="all, delete-orphan")


class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    in_stock: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    seller: Mapped[str | None] = mapped_column(String(255), nullable=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    product: Mapped[Product] = relationship(back_populates="snapshots")


class RuleType(str, enum.Enum):
    TARGET_PRICE = "target_price"      # fiyat <= eşik
    PRICE_ABOVE = "price_above"        # fiyat >= eşik (zam takibi)
    PERCENT_DROP = "percent_drop"      # bir önceki fiyata göre %X+ düşüş
    PERCENT_RISE = "percent_rise"      # bir önceki fiyata göre %X+ artış
    ANY_CHANGE = "any_change"          # herhangi bir fiyat değişimi
    BACK_IN_STOCK = "back_in_stock"
    OUT_OF_STOCK = "out_of_stock"


RULE_LABELS = {
    RuleType.TARGET_PRICE: "Hedef fiyata düşünce",
    RuleType.PRICE_ABOVE: "Fiyat şu değeri geçince",
    RuleType.PERCENT_DROP: "% ani düşüş",
    RuleType.PERCENT_RISE: "% ani artış (zam)",
    RuleType.ANY_CHANGE: "Her fiyat değişiminde",
    RuleType.BACK_IN_STOCK: "Stoğa girince",
    RuleType.OUT_OF_STOCK: "Stok bitince",
}


class AlertRule(Base):
    __tablename__ = "alert_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    rule_type: Mapped[RuleType] = mapped_column(Enum(RuleType, native_enum=False, length=32))
    threshold: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Hedef fiyat gibi durum kurallarında aynı alarmın tekrar tekrar gitmemesi için
    is_triggered: Mapped[bool] = mapped_column(Boolean, default=False)
    last_triggered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    product: Mapped[Product] = relationship(back_populates="rules")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    channel: Mapped[str] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(Text)
    sent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
