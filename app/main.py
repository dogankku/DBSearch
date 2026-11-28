"""Web paneli.  Çalıştırma:  uvicorn app.main:app --reload"""
from __future__ import annotations

from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.auth import LoginRequired, current_user, hash_password, owned_or_404, verify_password
from app.config import settings
from app.db import get_session, init_db
from app.models import RULE_LABELS, AlertRule, Notification, Product, RuleType, User, utcnow
from app.notify import telegram
from app.rules import fmt_tl
from app.scrapers import scraper_for
from app.scrapers.price_parse import parse_price

PLAN_LIMITS = {"free": 10, "pro": 500, "business": 5000}
PLAN_MIN_INTERVAL = {"free": 1440, "pro": 60, "business": 15}

@asynccontextmanager
async def lifespan(_app):
    init_db()
    stop = None
    if settings.run_worker_in_web:
        # Tek sunuculu kurulum (Render vb.): tarama işçisi web süreciyle birlikte çalışır
        import logging
        import threading

        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

        from app.worker import worker_loop

        stop = threading.Event()
        threading.Thread(target=worker_loop, args=(stop,), daemon=True, name="worker").start()
    yield
    if stop:
        stop.set()


app = FastAPI(title="DBSearch Fiyat Takip", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, max_age=60 * 60 * 24 * 30)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
templates.env.filters["tl"] = fmt_tl
templates.env.globals["RULE_LABELS"] = RULE_LABELS


@app.get("/saglik")
def health():
    """Sunucu ayakta mı? (Uyku modunu önlemek için dışarıdan düzenli çağrılabilir.)"""
    return {"ok": True}


@app.exception_handler(LoginRequired)
def _login_redirect(request: Request, exc: LoginRequired):
    return RedirectResponse("/giris", status_code=303)


def render(request: Request, name: str, **ctx):
    return templates.TemplateResponse(request, name, ctx)


def to_decimal(v: str | None) -> Decimal | None:
    # "1.500" → 1500, "1.299,90" → 1299.90, "7,5" → 7.50 (Türkçe yazımı destekler)
    return parse_price(v) if v and v.strip() else None


# ---------------- Kimlik ----------------

@app.get("/giris", response_class=HTMLResponse)
def login_page(request: Request):
    return render(request, "login.html", mode="giris")


@app.post("/giris")
def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_session)):
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if not user or not verify_password(password, user.password_hash):
        return render(request, "login.html", mode="giris", error="E-posta veya şifre hatalı")
    request.session["uid"] = user.id
    return RedirectResponse("/", status_code=303)


@app.get("/kayit", response_class=HTMLResponse)
def register_page(request: Request):
    return render(request, "login.html", mode="kayit")


@app.post("/kayit")
def register(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_session)):
    email = email.strip().lower()
    if len(password) < 8:
        return render(request, "login.html", mode="kayit", error="Şifre en az 8 karakter olmalı")
    if db.scalar(select(User).where(User.email == email)):
        return render(request, "login.html", mode="kayit", error="Bu e-posta zaten kayıtlı")
    user = User(email=email, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    request.session["uid"] = user.id
    return RedirectResponse("/", status_code=303)


@app.get("/cikis")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/giris", status_code=303)


# ---------------- Panel ----------------

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, user: User = Depends(current_user), db: Session = Depends(get_session)):
    products = db.scalars(select(Product).where(Product.user_id == user.id).order_by(Product.created_at.desc())).all()
    notes = db.scalars(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(10)
    ).all()
    return render(request, "dashboard.html", user=user, products=products, notes=notes,
                  limit=PLAN_LIMITS.get(user.plan, 10), tg_link=telegram.link_url(user.telegram_link_code),
                  error=request.query_params.get("hata"))


@app.post("/urun/ekle")
def add_product(
    url: str = Form(...),
    target_price: str = Form(""),
    drop_pct: str = Form(""),
    custom_selector: str = Form(""),
    user: User = Depends(current_user),
    db: Session = Depends(get_session),
):
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        return RedirectResponse("/?hata=Geçerli+bir+link+girin", status_code=303)
    count = db.query(Product).filter_by(user_id=user.id).count()
    if count >= PLAN_LIMITS.get(user.plan, 10):
        return RedirectResponse("/?hata=Paket+ürün+limitine+ulaştınız", status_code=303)

    interval = max(settings.default_check_interval_min, PLAN_MIN_INTERVAL.get(user.plan, 1440))
    p = Product(user_id=user.id, url=url, site=scraper_for(url).name, check_interval_min=interval,
                custom_selector=custom_selector.strip() or None, next_check_at=utcnow())
    db.add(p)
    db.flush()
    if (t := to_decimal(target_price)) is not None:
        db.add(AlertRule(product_id=p.id, rule_type=RuleType.TARGET_PRICE, threshold=t))
    pct = to_decimal(drop_pct) or Decimal("10")
    db.add(AlertRule(product_id=p.id, rule_type=RuleType.PERCENT_DROP, threshold=pct))
    db.add(AlertRule(product_id=p.id, rule_type=RuleType.PERCENT_RISE, threshold=pct))
    db.add(AlertRule(product_id=p.id, rule_type=RuleType.BACK_IN_STOCK, threshold=None))
    db.commit()
    return RedirectResponse(f"/urun/{p.id}", status_code=303)


@app.get("/urun/{pid}", response_class=HTMLResponse)
def product_detail(pid: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_session)):
    p = owned_or_404(db.get(Product, pid), user)
    prices = [float(s.price) for s in p.snapshots if s.price is not None]
    stats = {"min": min(prices), "max": max(prices), "avg": sum(prices) / len(prices)} if prices else None
    return render(request, "product.html", user=user, p=p, stats=stats, rule_types=list(RuleType))


@app.get("/urun/{pid}/gecmis.json")
def product_history(pid: int, user: User = Depends(current_user), db: Session = Depends(get_session)):
    p = owned_or_404(db.get(Product, pid), user)
    return JSONResponse([
        {"t": s.checked_at.isoformat(), "price": float(s.price) if s.price is not None else None,
         "in_stock": s.in_stock}
        for s in p.snapshots
    ])


@app.post("/urun/{pid}/kural")
def add_rule(pid: int, rule_type: str = Form(...), threshold: str = Form(""),
             user: User = Depends(current_user), db: Session = Depends(get_session)):
    p = owned_or_404(db.get(Product, pid), user)
    try:
        rt = RuleType(rule_type)
    except ValueError:
        return RedirectResponse(f"/urun/{pid}", status_code=303)
    db.add(AlertRule(product_id=p.id, rule_type=rt, threshold=to_decimal(threshold)))
    db.commit()
    return RedirectResponse(f"/urun/{pid}", status_code=303)


@app.post("/kural/{rid}/sil")
def delete_rule(rid: int, user: User = Depends(current_user), db: Session = Depends(get_session)):
    rule = db.get(AlertRule, rid)
    if rule is None or rule.product.user_id != user.id:
        return RedirectResponse("/", status_code=303)
    pid = rule.product_id
    db.delete(rule)
    db.commit()
    return RedirectResponse(f"/urun/{pid}", status_code=303)


@app.post("/urun/{pid}/simdi-tara")
def check_now(pid: int, user: User = Depends(current_user), db: Session = Depends(get_session)):
    p = owned_or_404(db.get(Product, pid), user)
    p.next_check_at = utcnow()
    db.commit()
    return RedirectResponse(f"/urun/{pid}", status_code=303)


@app.post("/urun/{pid}/durum")
def toggle_product(pid: int, user: User = Depends(current_user), db: Session = Depends(get_session)):
    p = owned_or_404(db.get(Product, pid), user)
    p.active = not p.active
    db.commit()
    return RedirectResponse(f"/urun/{pid}", status_code=303)


@app.post("/urun/{pid}/sil")
def delete_product(pid: int, user: User = Depends(current_user), db: Session = Depends(get_session)):
    p = owned_or_404(db.get(Product, pid), user)
    db.delete(p)
    db.commit()
    return RedirectResponse("/", status_code=303)
