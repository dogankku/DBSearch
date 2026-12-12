"""Botu çalıştırır.

Kullanım:
    python calistir.py                 # tüm aktif tedarikçiler
    python calistir.py --rapor         # sonuçları cikti/ klasörüne CSV olarak yaz
    python calistir.py --gonder        # hesapla + Trendyol'a gönder (Modül 2)

Zamanlama (her 15 dakikada bir), Linux/Mac crontab:
    */15 * * * * cd /yol/eticaret-bot && python3 calistir.py --gonder >> cikti/log.txt 2>&1
"""
from __future__ import annotations

import argparse
import csv
import logging
import tomllib
from pathlib import Path

from bot import fiyat, rakip, tedarikci
from bot.depo import Depo, simdi

KOK = Path(__file__).parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ayar", default="ayarlar.toml")
    ap.add_argument("--rapor", action="store_true", help="CSV raporu üret")
    ap.add_argument("--gonder", action="store_true", help="Hesapladıktan sonra Trendyol'a gönder")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("bot")

    ayar = tomllib.loads((KOK / args.ayar).read_text(encoding="utf-8"))
    (KOK / "cikti").mkdir(exist_ok=True)
    depo = Depo(KOK / "cikti" / "urunler.db")
    zaman = simdi()

    rakipler = rakip.yukle(ayar, KOK)
    tum_satirlar, tum_degisiklikler, tum_hatalar = [], [], []

    for t in ayar["tedarikci"]:
        if not t.get("aktif", True):
            continue
        try:
            sonuc = tedarikci.oku(t, KOK)
        except Exception as e:  # tedarikçi çöktüyse ürünlerini kapatma! sadece logla
            log.error("%s okunamadı: %s — bu tedarikçinin ürünlerine dokunulmadı", t["ad"], e)
            continue

        tum_hatalar += sonuc.hatalar
        for u in sonuc.urunler:
            rk = rakip.bul(u, rakipler)
            fs = fiyat.hesapla(u, ayar, rakip_fiyat=rk.fiyat if rk else None)
            tum_degisiklikler += depo.kaydet(u, fs, zaman)
            tum_satirlar.append((u, fs, rk))

        # Güvenlik: XML boş/yarım geldiyse toplu kapatma yapma
        if len(sonuc.urunler) > 0:
            tum_degisiklikler += depo.kaybolanlari_kapat(t["ad"], zaman)
        else:
            log.warning("%s: 0 ürün geldi, kaybolan ürün kontrolü atlandı", t["ad"])

    depo.kapat()

    satista = sum(1 for _, fs, _ in tum_satirlar if fs.satista)
    rakipli = sum(1 for *_, rk in tum_satirlar if rk)
    log.info("Toplam %d ürün | satışta %d | rakipli %d | %d değişiklik | %d hatalı kayıt",
             len(tum_satirlar), satista, rakipli, len(tum_degisiklikler), len(tum_hatalar))
    for h in tum_hatalar:
        log.warning(h)

    if args.rapor:
        yol = KOK / "cikti" / "fiyat_raporu.csv"
        with open(yol, "w", newline="", encoding="utf-8-sig") as f:  # Excel Türkçe karakter için BOM
            w = csv.writer(f, delimiter=";")
            w.writerow(["Tedarikçi", "Kod", "Barkod", "Ürün", "Kategori", "Alış", "Komisyon %",
                        "Rakip", "Rakip Satıcı", "Satış", "Taban", "Net Kâr", "Marj %", "Ted. Stok", "Gönderilen Stok", "Not"])
            tl = lambda x: f"{x:.2f}".replace(".", ",")
            for u, fs, rk in tum_satirlar:
                w.writerow([u.tedarikci, u.kod, u.barkod, u.ad, u.kategori,
                            f"{u.alis:.2f}".replace(".", ","),
                            f"{fs.komisyon_orani*100:.0f}",
                            tl(rk.fiyat) if rk else "", rk.satici if rk else "",
                            f"{fs.satis:.2f}".replace(".", ","),
                            f"{fs.taban:.2f}".replace(".", ","),
                            f"{fs.net_kar:.2f}".replace(".", ","),
                            f"{fs.kar_marji*100:.1f}".replace(".", ","),
                            u.stok, fs.gonderilecek_stok, fs.not_])
        log.info("Rapor: %s", yol)

    if args.gonder:
        from gonder import gonderim_yap
        gonderim_yap(ayar, KOK / "cikti" / "urunler.db")


if __name__ == "__main__":
    main()
