"""Tarama işçisi: zamanı gelen ürünleri tarar, fiyatı kaydeder, alarmları gönderir.

Çalıştırma:  python -m app.worker
"""
from __future__ import annotations

import logging
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal, init_db
from app.models import Notification, PriceSnapshot, Product, utcnow
from app.notify import telegram
from app.rules import RuleInput, State, evaluate
from app.scrapers import ScrapeError, ScrapeResult, scrape

log = logging.getLogger("worker")

MAX_BACKOFF_MIN = 24 * 60


def apply_result(db, product: Product, result: ScrapeResult) -> list[Notification]:
    """Bir tarama sonucunu ürüne uygular, snapshot ekler, alarmları üretir."""
    old = State(product.current_price, product.in_stock) if product.last_checked_at else None
    new = State(result.price, result.in_stock)

    product.current_price = result.price
    product.in_stock = result.in_stock
    product.currency = result.currency or product.currency
    product.title = product.title or result.title
    product.image_url = product.image_url or result.image_url
    product.seller = result.seller or product.seller
    product.sku = product.sku or result.sku
    product.last_checked_at = utcnow()
    product.last_error = None
    product.fail_count = 0
    product.next_check_at = utcnow() + timedelta(minutes=product.check_interval_min)

    # Sadece değişim varsa ya da ilk ölçümse snapshot ekle (veritabanı şişmesin)
    if old is None or old.price != new.price or old.in_stock != new.in_stock:
        db.add(PriceSnapshot(product_id=product.id, price=result.price,
                             in_stock=result.in_stock, seller=result.seller))

    active_rules = [r for r in product.rules if r.active]
    rule_inputs = [RuleInput(r.id, r.rule_type, r.threshold, r.is_triggered) for r in active_rules]
    triggers, flag_updates = evaluate(rule_inputs, old, new, product.title or "")
    by_id = {r.id: r for r in active_rules}

    for rid, flag in flag_updates.items():
        by_id[rid].is_triggered = flag

    notes = []
    for t in triggers:
        rule = by_id[t.rule_id]
        rule.is_triggered = t.new_is_triggered
        rule.last_triggered_at = utcnow()
        n = Notification(user_id=product.user_id, product_id=product.id, channel="telegram", message=t.message)
        db.add(n)
        notes.append(n)
    return notes


def apply_error(product: Product, err: Exception) -> None:
    product.fail_count += 1
    product.last_error = str(err)[:500]
    product.last_checked_at = utcnow()
    backoff = min(product.check_interval_min * (2 ** min(product.fail_count, 6)), MAX_BACKOFF_MIN)
    product.next_check_at = utcnow() + timedelta(minutes=backoff)


def deliver(db, notes: list[Notification]) -> None:
    for n in notes:
        product = db.get(Product, n.product_id) if n.product_id else None
        user = product.user if product else None
        if user and user.telegram_chat_id:
            n.sent = telegram.send_message(user.telegram_chat_id, n.message, url=product.url if product else None)


def run_tick(scrape_fn=scrape) -> int:
    """Zamanı gelen ürünleri işler. Aynı URL birden çok kullanıcıda varsa tek kez taranır."""
    with SessionLocal() as db:
        due = db.scalars(
            select(Product).where(Product.active.is_(True), Product.next_check_at <= utcnow()).limit(500)
        ).all()
        if not due:
            return 0
        groups: dict[tuple[str, str | None], list[Product]] = defaultdict(list)
        for p in due:
            groups[(p.url, p.custom_selector)].append(p)

        def job(key):
            url, selector = key
            try:
                return key, scrape_fn(url, selector), None
            except (ScrapeError, Exception) as e:  # noqa: BLE001
                return key, None, e

        with ThreadPoolExecutor(max_workers=settings.worker_concurrency) as pool:
            results = list(pool.map(job, groups.keys()))

        all_notes = []
        for key, result, err in results:
            for product in groups[key]:
                if result is not None:
                    all_notes += apply_result(db, product, result)
                else:
                    apply_error(product, err)
                    log.info("Hata %s: %s", product.url, err)
        db.commit()
        deliver(db, all_notes)
        db.commit()
        return len(due)


def worker_loop(stop=None) -> None:
    tg_offset = 0
    log.info("İşçi başladı")
    while not (stop and stop.is_set()):
        try:
            n = run_tick()
            if n:
                log.info("%d ürün tarandı", n)
        except Exception:
            log.exception("Tarama turunda hata")
        if settings.telegram_bot_token:
            try:
                tg_offset = telegram.poll_link_requests(SessionLocal, tg_offset)
            except Exception as e:
                log.warning("Telegram poll hatası: %s", e)
        if stop:
            stop.wait(settings.worker_tick_seconds)
        else:
            time.sleep(settings.worker_tick_seconds)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    init_db()
    worker_loop()


if __name__ == "__main__":
    main()
