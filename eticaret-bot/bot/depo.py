"""SQLite depo: Her çalışmada ürünleri kaydeder ve NE DEĞİŞTİ'ni bulur.

Pazaryerine sadece değişen fiyat/stok gönderilir; API limitlerine takılmazsın.
İleride Supabase/PostgreSQL'e geçmek kolay olsun diye SQL sade tutuldu.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from .fiyat import FiyatSonucu
from .tedarikci import Urun

SEMA = """
CREATE TABLE IF NOT EXISTS urunler (
    anahtar      TEXT PRIMARY KEY,
    tedarikci    TEXT, kod TEXT, barkod TEXT, ad TEXT, marka TEXT, kategori TEXT,
    alis         REAL, tedarikci_stok INTEGER,
    satis        REAL, taban REAL, net_kar REAL,
    stok         INTEGER, satista INTEGER,
    gorsel       TEXT,
    son_gorulme  TEXT, guncellendi TEXT
);
CREATE TABLE IF NOT EXISTS degisiklikler (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anahtar TEXT, tur TEXT, eski TEXT, yeni TEXT,
    zaman TEXT, gonderildi INTEGER DEFAULT 0
);
"""


class Depo:
    def __init__(self, yol: Path):
        self.db = sqlite3.connect(yol)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SEMA)
        self._goc()

    def _goc(self):
        """Eski veritabanlarına Modül 2 sütunlarını ekler."""
        ekler = {
            "degisiklikler": ["batch_id TEXT", "hata TEXT"],
            "urunler": ["gonderilen_satis REAL", "gonderilen_stok INTEGER"],
        }
        for tablo, sutunlar in ekler.items():
            mevcut = {r[1] for r in self.db.execute(f"PRAGMA table_info({tablo})")}
            for s in sutunlar:
                if s.split()[0] not in mevcut:
                    self.db.execute(f"ALTER TABLE {tablo} ADD COLUMN {s}")

    def kaydet(self, urun: Urun, fs: FiyatSonucu, zaman: str) -> list[tuple]:
        """Ürünü yazar, değişiklik listesini döner: (anahtar, tür, eski, yeni)."""
        eski = self.db.execute(
            "SELECT satis, stok, satista FROM urunler WHERE anahtar=?", (urun.anahtar,)
        ).fetchone()

        degisenler = []
        if eski is None:
            degisenler.append((urun.anahtar, "yeni_urun", "", f"{fs.satis}"))
        else:
            if abs(eski["satis"] - fs.satis) > 0.001:
                degisenler.append((urun.anahtar, "fiyat", f"{eski['satis']}", f"{fs.satis}"))
            if eski["stok"] != fs.gonderilecek_stok:
                degisenler.append((urun.anahtar, "stok", f"{eski['stok']}", f"{fs.gonderilecek_stok}"))

        self.db.execute(
            """INSERT INTO urunler (anahtar, tedarikci, kod, barkod, ad, marka, kategori, alis,
                 tedarikci_stok, satis, taban, net_kar, stok, satista, gorsel, son_gorulme, guncellendi)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(anahtar) DO UPDATE SET
                 ad=excluded.ad, marka=excluded.marka, kategori=excluded.kategori,
                 alis=excluded.alis, tedarikci_stok=excluded.tedarikci_stok,
                 satis=excluded.satis, taban=excluded.taban, net_kar=excluded.net_kar,
                 stok=excluded.stok, satista=excluded.satista, gorsel=excluded.gorsel,
                 son_gorulme=excluded.son_gorulme,
                 guncellendi=CASE WHEN urunler.satis<>excluded.satis OR urunler.stok<>excluded.stok
                                  THEN excluded.guncellendi ELSE urunler.guncellendi END""",
            (urun.anahtar, urun.tedarikci, urun.kod, urun.barkod, urun.ad, urun.marka,
             urun.kategori, urun.alis, urun.stok, fs.satis, fs.taban, fs.net_kar,
             fs.gonderilecek_stok, int(fs.satista), urun.gorsel, zaman, zaman),
        )
        for d in degisenler:
            self.db.execute(
                "INSERT INTO degisiklikler (anahtar, tur, eski, yeni, zaman) VALUES (?,?,?,?,?)",
                (*d, zaman),
            )
        return degisenler

    def kaybolanlari_kapat(self, tedarikci: str, zaman: str) -> list[tuple]:
        """XML'den kaybolan ürünler = tedarikçi satmayı bıraktı -> stoğu 0 yap."""
        satirlar = self.db.execute(
            "SELECT anahtar, stok FROM urunler WHERE tedarikci=? AND son_gorulme<>? AND stok>0",
            (tedarikci, zaman),
        ).fetchall()
        degisenler = []
        for r in satirlar:
            self.db.execute(
                "UPDATE urunler SET stok=0, satista=0, guncellendi=? WHERE anahtar=?",
                (zaman, r["anahtar"]),
            )
            d = (r["anahtar"], "stok", str(r["stok"]), "0")
            self.db.execute(
                "INSERT INTO degisiklikler (anahtar, tur, eski, yeni, zaman) VALUES (?,?,?,?,?)",
                (*d, zaman),
            )
            degisenler.append(d)
        return degisenler

    def kapat(self):
        self.db.commit()
        self.db.close()


def simdi() -> str:
    return datetime.now().isoformat(timespec="seconds")
