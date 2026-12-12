"""Modül 2 testleri. Gerçek Trendyol'a bağlanmaz; yerel sahte sunucu kullanır.
Çalıştır: python testler/test_trendyol.py
"""
import base64
import json
import sqlite3
import sys
import tempfile
import threading
import tomllib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))

from bot import fiyat, gonderici, tedarikci, trendyol  # noqa: E402
from bot.depo import Depo  # noqa: E402

AYAR = tomllib.loads((KOK / "ayarlar.toml").read_text(encoding="utf-8"))
KIMLIK = trendyol.Kimlik("12345", "anahtar", "gizli")


# ---------------- sahte Trendyol sunucusu ----------------
class SahteTrendyol(BaseHTTPRequestHandler):
    istekler: list = []
    reddedilecek: set = set()
    sayac = 0

    def log_message(self, *a):
        pass

    def _yaz(self, kod, veri):
        ham = json.dumps(veri).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(ham)))
        self.end_headers()
        self.wfile.write(ham)

    def do_POST(self):
        govde = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SahteTrendyol.istekler.append((self.path, dict(self.headers), govde))
        SahteTrendyol.sayac += 1
        bid = f"batch-{SahteTrendyol.sayac}"
        SahteTrendyol.batchler[bid] = govde["items"]
        self._yaz(200, {"batchRequestId": bid})

    def do_GET(self):
        bid = self.path.rsplit("/", 1)[-1]
        items = [{
            "requestItem": it,
            "status": "FAILED" if it["barcode"] in SahteTrendyol.reddedilecek else "SUCCESS",
            "failureReasons": ["Ürün bulunamadı"] if it["barcode"] in SahteTrendyol.reddedilecek else [],
        } for it in SahteTrendyol.batchler.get(bid, [])]
        self._yaz(200, {"batchRequestId": bid, "status": "COMPLETED", "items": items})


SahteTrendyol.batchler = {}


def _sunucu():
    s = HTTPServer(("127.0.0.1", 0), SahteTrendyol)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def _istemci(sunucu):
    ist = trendyol.TrendyolIstemci(KIMLIK, "prod", bekleme=0)
    ist.taban = f"http://127.0.0.1:{sunucu.server_port}/integration"
    return ist


def _depo_hazirla(urunler):
    yol = Path(tempfile.mkdtemp()) / "u.db"
    d = Depo(yol)
    for u in urunler:
        d.kaydet(u, fiyat.hesapla(u, AYAR), "z1")
    d.kapat()
    return yol


def _u(kod, barkod, alis, stok=20):
    return tedarikci.Urun("t", kod, barkod, kod, "", "Elektronik", alis, stok)


# ---------------- testler ----------------
def test_basliklar_ve_1000_parca():
    giden = []

    def sahte(metot, url, bas, govde):
        giden.append((url, bas, json.loads(govde)))
        return trendyol.Yanit(200, {"batchRequestId": f"b{len(giden)}"})

    ist = trendyol.TrendyolIstemci(KIMLIK, tasiyici=sahte, bekleme=0)
    kalemler = [{"barcode": str(i), "quantity": 1, "salePrice": 10, "listPrice": 10} for i in range(2500)]
    assert ist.stok_fiyat_gonder(kalemler) == ["b1", "b2", "b3"]
    assert [len(g[2]["items"]) for g in giden] == [1000, 1000, 500]
    url, bas, _ = giden[0]
    assert url == "https://apigw.trendyol.com/integration/inventory/sellers/12345/products/price-and-inventory"
    assert bas["Authorization"] == "Basic " + base64.b64encode(b"anahtar:gizli").decode()
    assert bas["User-Agent"] == "12345 - SelfIntegration"


def test_429_tekrar_dener_401_durur():
    cevaplar = [trendyol.Yanit(429, {}), trendyol.Yanit(200, {"batchRequestId": "ok"})]
    ist = trendyol.TrendyolIstemci(KIMLIK, tasiyici=lambda *a: cevaplar.pop(0), bekleme=0)
    assert ist.stok_fiyat_gonder([{"barcode": "1"}]) == ["ok"]
    ist = trendyol.TrendyolIstemci(KIMLIK, tasiyici=lambda *a: trendyol.Yanit(401, {}), bekleme=0)
    try:
        ist.stok_fiyat_gonder([{"barcode": "1"}])
        raise AssertionError("401 hata vermeliydi")
    except trendyol.TrendyolHata as e:
        assert "401" in str(e)


def test_kuru_calisma_hicbir_sey_degistirmez():
    yol = _depo_hazirla([_u("A", "111", 100), _u("B", "222", 200)])
    db = sqlite3.connect(yol)
    r = gonderici.calis(db, AYAR, None)
    assert {k["barcode"] for k in r.kuru} == {"111", "222"}
    assert gonderici.durum_ozeti(db) == {"bekliyor": 2}


def test_tam_akis_gonder_sonuc_fren_onay():
    SahteTrendyol.istekler.clear()
    SahteTrendyol.reddedilecek = {"222"}
    s = _sunucu()
    ist = _istemci(s)
    a, b, c = _u("A", "111", 100), _u("B", "222", 200), _u("C", "", 50)  # C barkodsuz
    yol = _depo_hazirla([a, b, c])

    # 1) gönder
    db = sqlite3.connect(yol)
    r = gonderici.calis(db, AYAR, ist)
    assert r.gonderilen == 2 and len(SahteTrendyol.istekler) == 1
    kalem = next(k for k in SahteTrendyol.istekler[0][2]["items"] if k["barcode"] == "111")
    assert kalem["salePrice"] == fiyat.hesapla(a, AYAR).satis and kalem["quantity"] == 20
    assert kalem["listPrice"] >= kalem["salePrice"]
    assert gonderici.durum_ozeti(db) == {"reddedildi": 1, "sonuç bekleniyor": 2}  # C: barkod yok
    db.close()

    # 2) sonraki turda sonuçlar işlenir; değişiklik yoksa yeni istek gitmez
    db = sqlite3.connect(yol)
    r = gonderici.calis(db, AYAR, ist)
    assert r.basarili == 1 and r.basarisiz == ["222: Ürün bulunamadı"] and r.gonderilen == 0
    assert len(SahteTrendyol.istekler) == 1
    gs = db.execute("SELECT gonderilen_satis FROM urunler WHERE barkod='111'").fetchone()[0]
    assert gs == fiyat.hesapla(a, AYAR).satis
    db.close()

    # 3) tedarikçi XML hatası: alış 100 -> 1000 (virgül kayması) => fren
    d = Depo(yol)
    a.alis = 1000
    d.kaydet(a, fiyat.hesapla(a, AYAR), "z2")
    d.kapat()
    db = sqlite3.connect(yol)
    r = gonderici.calis(db, AYAR, ist)
    assert r.gonderilen == 0 and len(r.bekletilen) == 1 and r.bekletilen[0].startswith("111")
    assert len(SahteTrendyol.istekler) == 1

    # 4) onayla -> gönderilir
    assert gonderici.onayla(db, "111") == 1
    r = gonderici.calis(db, AYAR, ist)
    assert r.gonderilen == 1 and len(SahteTrendyol.istekler) == 2
    db.close()

    # 5) küçük değişim (fren altında) doğrudan gider
    db = sqlite3.connect(yol)
    gonderici.calis(db, AYAR, ist)  # sonucu işle
    db.close()
    d = Depo(yol)
    a.stok = 5
    d.kaydet(a, fiyat.hesapla(a, AYAR), "z3")
    d.kapat()
    db = sqlite3.connect(yol)
    r = gonderici.calis(db, AYAR, ist)
    assert r.gonderilen == 1 and SahteTrendyol.istekler[-1][2]["items"][0]["quantity"] == 5
    s.shutdown()


def test_liste_fiyati():
    assert gonderici._liste_fiyat(100, 1.0) == 100
    assert gonderici._liste_fiyat(100, 1.25) == 125


if __name__ == "__main__":
    for ad, fn in list(globals().items()):
        if ad.startswith("test_"):
            fn()
            print("✓", ad)
    print("Tüm testler geçti.")
