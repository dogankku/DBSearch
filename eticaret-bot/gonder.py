"""Trendyol'a stok & fiyat gönderir (Modül 2).

Kullanım:
    python gonder.py                   # bekleyenleri gönder (ayarlarda kuru_calisma=true ise sadece göster)
    python gonder.py --durum           # gönderim durumu özeti
    python gonder.py --onayla 869...   # bekletilen (çok değişen) fiyatı onayla
    python gonder.py --onayla-hepsi

Tek komutla hesapla + gönder:
    python calistir.py --gonder
"""
from __future__ import annotations

import argparse
import logging
import sqlite3
import tomllib
from pathlib import Path

from bot import gonderici
from bot.trendyol import Kimlik, TrendyolIstemci

KOK = Path(__file__).parent
log = logging.getLogger("gonder")


def gonderim_yap(ayar: dict, db_yol: Path) -> gonderici.Rapor | None:
    g = ayar["gonderim"]
    kimlik = Kimlik.ortamdan()
    istemci = None
    if not g.get("kuru_calisma", True):
        if kimlik is None:
            log.error("kuru_calisma=false ama TRENDYOL_SELLER_ID / API_KEY / API_SECRET tanımlı değil. "
                      "Kuru çalışma yapılıyor.")
        else:
            istemci = TrendyolIstemci(kimlik, g.get("ortam", "prod"))

    db = sqlite3.connect(db_yol)
    try:
        rapor = gonderici.calis(db, ayar, istemci)
    finally:
        db.close()

    if istemci is None:
        log.info("KURU ÇALIŞMA: %d ürün gönderilecekti (hiçbir şey gönderilmedi)", len(rapor.kuru))
        if rapor.kuru:
            print(gonderici.kuru_ozet(rapor.kuru))
    else:
        log.info("Gönderilen %d | önceki işlemlerden başarılı %d, reddedilen %d | işlem no: %s",
                 rapor.gonderilen, rapor.basarili, len(rapor.basarisiz), ", ".join(rapor.batch_idler) or "-")
        for b in rapor.basarisiz:
            log.warning("Reddedildi: %s", b)
    for b in rapor.bekletilen:
        log.warning("ONAY BEKLİYOR: %s  ->  python gonder.py --onayla %s", b, b.split(":")[0])
    return rapor


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ayar", default="ayarlar.toml")
    ap.add_argument("--durum", action="store_true")
    ap.add_argument("--onayla", metavar="BARKOD")
    ap.add_argument("--onayla-hepsi", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    ayar = tomllib.loads((KOK / args.ayar).read_text(encoding="utf-8"))
    db_yol = KOK / "cikti" / "urunler.db"
    if not db_yol.exists():
        log.error("Önce 'python calistir.py' ile ürünleri hesapla.")
        return

    if args.durum or args.onayla or args.onayla_hepsi:
        from bot.depo import Depo
        Depo(db_yol).kapat()  # şema güncel olsun
        db = sqlite3.connect(db_yol)
        if args.onayla or args.onayla_hepsi:
            n = gonderici.onayla(db, None if args.onayla_hepsi else args.onayla)
            log.info("%d ürünün fiyatı onaylandı, sıradaki gönderimde gidecek", n)
        for ad, n in gonderici.durum_ozeti(db).items():
            print(f"{ad:>18}: {n}")
        db.close()
        return

    gonderim_yap(ayar, db_yol)


if __name__ == "__main__":
    main()
