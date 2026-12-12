"""Değişiklikleri Trendyol'a gönderir ve sonuçlarını takip eder.

degisiklikler.gonderildi durumları:
   0  bekliyor         -> sıradaki gönderimde gider
   1  gönderildi       -> Trendyol sonucu bekleniyor (batch_id dolu)
   2  başarılı
  -1  Trendyol reddetti (hata sütununda sebep)
  -2  onay bekliyor    -> fiyat bir anda çok değişti, sen onaylayana kadar gitmez
"""
from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass, field

from .trendyol import TrendyolHata, TrendyolIstemci

log = logging.getLogger(__name__)


@dataclass
class Rapor:
    gonderilen: int = 0
    bekletilen: list[str] = field(default_factory=list)
    basarili: int = 0
    basarisiz: list[str] = field(default_factory=list)
    batch_idler: list[str] = field(default_factory=list)
    kuru: list[dict] = field(default_factory=list)


def _liste_fiyat(satis: float, oran: float) -> float:
    # listPrice >= salePrice olmalı; oran 1.0 ise üstü çizili fiyat gösterilmez
    return round(max(satis, satis * oran), 2)


def bekleyenleri_hazirla(db: sqlite3.Connection, ayar: dict, rapor: Rapor) -> tuple[list[dict], dict]:
    g = ayar["gonderim"]
    satirlar = db.execute("""
        SELECT u.anahtar, u.barkod, u.satis, u.stok, u.gonderilen_satis, GROUP_CONCAT(d.id) AS idler
        FROM degisiklikler d JOIN urunler u ON u.anahtar = d.anahtar
        WHERE d.gonderildi = 0
        GROUP BY u.anahtar
    """).fetchall()

    kalemler, id_haritasi = [], {}
    for r in satirlar:
        idler = [int(x) for x in r["idler"].split(",")]
        if not r["barkod"]:
            db.executemany("UPDATE degisiklikler SET gonderildi=-1, hata='barkod yok' WHERE id=?",
                           [(i,) for i in idler])
            continue
        # Güvenlik freni: tedarikçi XML'inde virgül hatası vs. -> fiyat bir anda uçmasın
        if r["gonderilen_satis"]:
            oran = abs(r["satis"] - r["gonderilen_satis"]) / r["gonderilen_satis"]
            if oran > g["max_fiyat_degisimi"]:
                msj = f"fiyat %{oran*100:.0f} değişti ({r['gonderilen_satis']} -> {r['satis']}), onay gerekli"
                db.executemany("UPDATE degisiklikler SET gonderildi=-2, hata=? WHERE id=?",
                               [(msj, i) for i in idler])
                rapor.bekletilen.append(f"{r['barkod']}: {msj}")
                continue
        kalemler.append({
            "barcode": r["barkod"],
            "quantity": int(r["stok"]),
            "salePrice": round(r["satis"], 2),
            "listPrice": _liste_fiyat(r["satis"], g["liste_fiyat_orani"]),
        })
        id_haritasi[r["barkod"]] = idler
    return kalemler, id_haritasi


def sonuclari_isle(db: sqlite3.Connection, istemci: TrendyolIstemci, rapor: Rapor) -> None:
    batchler = [r[0] for r in db.execute(
        "SELECT DISTINCT batch_id FROM degisiklikler WHERE gonderildi=1 AND batch_id IS NOT NULL")]
    for bid in batchler:
        try:
            sonuc = istemci.islem_sonucu(bid)
        except TrendyolHata as e:
            log.warning("İşlem %s sorgulanamadı: %s", bid, e)
            continue
        if sonuc.get("status") != "COMPLETED":
            log.info("İşlem %s henüz bitmedi (%s)", bid, sonuc.get("status"))
            continue
        for kalem in sonuc.get("items", []):
            istek = kalem.get("requestItem", {})
            barkod = istek.get("barcode")
            if kalem.get("status") == "SUCCESS":
                db.execute("UPDATE degisiklikler SET gonderildi=2 WHERE batch_id=? AND gonderildi=1 AND anahtar IN "
                           "(SELECT anahtar FROM urunler WHERE barkod=?)", (bid, barkod))
                db.execute("UPDATE urunler SET gonderilen_satis=?, gonderilen_stok=? WHERE barkod=?",
                           (istek.get("salePrice"), istek.get("quantity"), barkod))
                rapor.basarili += 1
            else:
                sebep = "; ".join(str(x) for x in kalem.get("failureReasons", [])) or kalem.get("status", "?")
                db.execute("UPDATE degisiklikler SET gonderildi=-1, hata=? WHERE batch_id=? AND gonderildi=1 "
                           "AND anahtar IN (SELECT anahtar FROM urunler WHERE barkod=?)", (sebep, bid, barkod))
                rapor.basarisiz.append(f"{barkod}: {sebep}")
        # Trendyol'un listede döndürmediği kalan kayıtlar
        db.execute("UPDATE degisiklikler SET gonderildi=-1, hata='sonuçta yok' WHERE batch_id=? AND gonderildi=1",
                   (bid,))
    db.commit()


def calis(db: sqlite3.Connection, ayar: dict, istemci: TrendyolIstemci | None) -> Rapor:
    """istemci None ise KURU ÇALIŞMA: ne gönderileceğini gösterir, hiçbir şey göndermez."""
    rapor = Rapor()
    db.row_factory = sqlite3.Row

    if istemci:
        sonuclari_isle(db, istemci, rapor)

    kalemler, id_haritasi = bekleyenleri_hazirla(db, ayar, rapor)

    if not istemci:
        rapor.kuru = kalemler
        db.rollback()  # kuru çalışmada hiçbir durumu değiştirme
        return rapor

    db.commit()
    if not kalemler:
        return rapor

    try:
        idler = istemci.stok_fiyat_gonder(kalemler)
    except TrendyolHata as e:
        log.error("Gönderim başarısız, değişiklikler sırada kaldı: %s", e)
        return rapor

    # 1000'lik parçalar sırayla gönderilir: hangi barkod hangi işlemde?
    for i, bid in enumerate(idler):
        for k in kalemler[i * 1000:(i + 1) * 1000]:
            db.executemany("UPDATE degisiklikler SET gonderildi=1, batch_id=? WHERE id=?",
                           [(bid, x) for x in id_haritasi[k["barcode"]]])
    db.commit()
    rapor.gonderilen = len(kalemler)
    rapor.batch_idler = idler
    return rapor


def onayla(db: sqlite3.Connection, barkod: str | None) -> int:
    """Bekletilen fiyatları onaylar. barkod None ise hepsini."""
    kosul, param = ("", ()) if barkod is None else (" AND anahtar IN (SELECT anahtar FROM urunler WHERE barkod=?)", (barkod,))
    anahtarlar = [r[0] for r in db.execute(f"SELECT DISTINCT anahtar FROM degisiklikler WHERE gonderildi=-2{kosul}", param)]
    for a in anahtarlar:
        db.execute("UPDATE urunler SET gonderilen_satis=NULL WHERE anahtar=?", (a,))  # freni bu ürün için kaldır
        db.execute("UPDATE degisiklikler SET gonderildi=0, hata=NULL WHERE gonderildi=-2 AND anahtar=?", (a,))
    db.commit()
    return len(anahtarlar)


def durum_ozeti(db: sqlite3.Connection) -> dict:
    adlar = {0: "bekliyor", 1: "sonuç bekleniyor", 2: "başarılı", -1: "reddedildi", -2: "onay bekliyor"}
    return {adlar.get(k, str(k)): n for k, n in
            db.execute("SELECT gonderildi, COUNT(*) FROM degisiklikler GROUP BY gonderildi")}


def kuru_ozet(kalemler: list[dict], ilk: int = 10) -> str:
    return "\n".join(json.dumps(k, ensure_ascii=False) for k in kalemler[:ilk]) + (
        f"\n... ve {len(kalemler) - ilk} ürün daha" if len(kalemler) > ilk else "")
