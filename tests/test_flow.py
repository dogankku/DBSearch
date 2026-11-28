"""Uçtan uca: kayıt → ürün ekle → worker iki tur tarar → alarm oluşur."""
import os
from decimal import Decimal

os.environ["DATABASE_URL"] = "sqlite:///./test_flow.db"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import worker  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Notification, Product, utcnow  # noqa: E402
from app.scrapers import ScrapeResult  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    engine.dispose()
    if os.path.exists("test_flow.db"):
        os.remove("test_flow.db")


def test_full_flow():
    c = TestClient(app)
    r = c.post("/kayit", data={"email": "a@b.com", "password": "12345678"}, follow_redirects=False)
    assert r.status_code == 303

    r = c.post("/urun/ekle", data={"url": "https://www.trendyol.com/x-p-1", "target_price": "900"},
               follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/urun/")

    prices = iter([Decimal("1000"), Decimal("850")])
    calls = []

    def fake_scrape(url, selector):
        calls.append(url)
        return ScrapeResult(price=next(prices), in_stock=True, title="Spor Ayakkabı")

    assert worker.run_tick(fake_scrape) == 1
    with SessionLocal() as db:
        p = db.query(Product).one()
        assert p.current_price == Decimal("1000.00")
        p.next_check_at = utcnow()  # bir sonraki turu zorla
        db.commit()

    assert worker.run_tick(fake_scrape) == 1
    with SessionLocal() as db:
        msgs = [n.message for n in db.query(Notification).all()]
    # %15 düşüş + hedef fiyat (900) iki ayrı alarm
    assert any("Ani düşüş" in m for m in msgs)
    assert any("hedef fiyatına" in m for m in msgs)

    page = c.get(r.headers["location"])
    assert page.status_code == 200 and "Spor Ayakkabı" in page.text
    hist = c.get(r.headers["location"] + "/gecmis.json").json()
    assert [h["price"] for h in hist] == [1000.0, 850.0]


def test_same_url_scraped_once_for_many_users():
    for i in range(3):
        c = TestClient(app)
        c.post("/kayit", data={"email": f"u{i}@b.com", "password": "12345678"})
        c.post("/urun/ekle", data={"url": "https://site.com/p"})
    calls = []

    def fake_scrape(url, selector):
        calls.append(url)
        return ScrapeResult(price=Decimal("10"))

    assert worker.run_tick(fake_scrape) == 3
    assert calls == ["https://site.com/p"]


def test_requires_login():
    r = TestClient(app).get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/giris"


def test_cannot_see_others_product():
    a, b = TestClient(app), TestClient(app)
    a.post("/kayit", data={"email": "a@b.com", "password": "12345678"})
    r = a.post("/urun/ekle", data={"url": "https://site.com/p"}, follow_redirects=False)
    b.post("/kayit", data={"email": "b@b.com", "password": "12345678"})
    assert b.get(r.headers["location"]).status_code == 404


def test_turkish_number_input():
    c = TestClient(app)
    c.post("/kayit", data={"email": "tr@b.com", "password": "12345678"})
    c.post("/urun/ekle", data={"url": "https://site.com/p", "target_price": "1.500", "drop_pct": "7,5"})
    from app.models import AlertRule, RuleType
    with SessionLocal() as db:
        rules = {r.rule_type: r.threshold for r in db.query(AlertRule).all()}
    assert rules[RuleType.TARGET_PRICE] == Decimal("1500.00")
    assert rules[RuleType.PERCENT_DROP] == Decimal("7.50")


def test_health_and_db_url_normalization():
    assert TestClient(app).get("/saglik").json() == {"ok": True}
    from app.config import Settings
    s = Settings(database_url="postgres://u:p@h:5432/d")
    assert s.database_url == "postgresql+psycopg://u:p@h:5432/d"
