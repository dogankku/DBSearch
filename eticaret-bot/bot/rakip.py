"""DBSearch'ün takip ettiği rakip fiyatlarını okur.

Eşleştirme iki yolla yapılır:
  1. Otomatik: DBSearch ürününün `sku` alanı (çoğunlukla barkod) == bizim barkod/kod
  2. Elle:     veri/rakip_eslestirme.csv  ->  barkod_veya_kod;url

Bir ürünün birden çok rakibi varsa: stokta olan, güncel ve bizim mağazamız
olmayan rakipler arasından EN DÜŞÜK fiyat alınır.
"""
from __future__ import annotations

import csv
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class RakipFiyat:
    fiyat: float
    url: str
    satici: str


def _db_url(ayar_url: str, kok: Path) -> str:
    url = ayar_url or os.environ.get("DATABASE_URL", "")
    if not url:
        # DBSearch'ün varsayılan yerel veritabanı (repo kökünde)
        url = f"sqlite:///{(kok.parent / 'fiyattakip.db').as_posix()}"
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def _eslestirme_oku(yol: Path) -> dict[str, list[str]]:
    """url -> [barkod/kod, ...]"""
    harita: dict[str, list[str]] = {}
    if not yol.exists():
        return harita
    with open(yol, encoding="utf-8-sig", newline="") as f:
        for satir in csv.reader(f, delimiter=";"):
            if len(satir) < 2 or not satir[0].strip() or satir[0].startswith("#"):
                continue
            anahtar, url = satir[0].strip(), satir[1].strip()
            if anahtar.lower() in ("barkod", "barkod_veya_kod"):
                continue  # başlık satırı
            harita.setdefault(url, []).append(anahtar)
    return harita


def eslestir(satirlar, eslestirme: dict[str, list[str]], kendi_saticilar: set[str],
             max_yas: timedelta, simdi: datetime) -> dict[str, RakipFiyat]:
    """Saf fonksiyon (test edilebilir). satirlar: (url, sku, fiyat, stokta, satici, son_kontrol)."""
    sonuc: dict[str, RakipFiyat] = {}
    for url, sku, fiyat, stokta, satici, son_kontrol in satirlar:
        if fiyat is None or stokta is False or son_kontrol is None:
            continue
        if isinstance(son_kontrol, str):
            son_kontrol = datetime.fromisoformat(son_kontrol)
        if simdi - son_kontrol > max_yas:
            continue  # bayat veri ile fiyat kırma
        if satici and satici.strip().lower() in kendi_saticilar:
            continue  # kendimizle yarışmayalım
        anahtarlar = list(eslestirme.get(url, []))
        if sku:
            anahtarlar.append(str(sku).strip())
        for a in anahtarlar:
            f = float(fiyat)
            if a not in sonuc or f < sonuc[a].fiyat:
                sonuc[a] = RakipFiyat(f, url, satici or "")
    return sonuc


def yukle(ayar: dict, kok: Path) -> dict[str, RakipFiyat]:
    """{barkod veya kod: RakipFiyat}. Hata olursa boş döner, bot rakipsiz devam eder."""
    r = ayar.get("rakip", {})
    if not r.get("aktif", False):
        return {}
    try:
        from sqlalchemy import create_engine, text
    except ImportError:
        log.error("Rakip fiyat için sqlalchemy gerekli: pip install -r ../requirements.txt")
        return {}

    url = _db_url(r.get("veritabani", ""), kok)
    if url.startswith("sqlite:///") and not Path(url[len("sqlite:///"):]).exists():
        log.info("DBSearch veritabanı bulunamadı (%s) — rakip fiyatsız devam ediliyor", url)
        return {}  # yoksa SQLite boş dosya oluşturur, onu istemiyoruz
    try:
        motor = create_engine(url)
        with motor.connect() as baglanti:
            satirlar = baglanti.execute(text(
                "SELECT url, sku, current_price, in_stock, seller, last_checked_at "
                "FROM products WHERE active = :aktif"
            ), {"aktif": True}).all()
    except Exception as e:
        log.error("DBSearch veritabanı okunamadı (%s): %s — rakip fiyatsız devam ediliyor", url.split("@")[-1], e)
        return {}

    eslestirme = _eslestirme_oku(kok / r.get("eslestirme_dosyasi", "veri/rakip_eslestirme.csv"))
    kendi = {s.strip().lower() for s in r.get("kendi_saticilar", []) if s.strip()}
    simdi = datetime.now(timezone.utc).replace(tzinfo=None)  # DBSearch UTC saklar
    sonuc = eslestir(satirlar, eslestirme, kendi, timedelta(hours=r.get("max_yas_saat", 24)), simdi)
    log.info("DBSearch: %d takip edilen ürün, %d anahtar için rakip fiyat bulundu", len(satirlar), len(sonuc))
    return sonuc


def bul(urun, rakipler: dict[str, RakipFiyat]) -> RakipFiyat | None:
    adaylar = [rakipler[a] for a in (urun.barkod, urun.kod) if a and a in rakipler]
    return min(adaylar, key=lambda x: x.fiyat) if adaylar else None
