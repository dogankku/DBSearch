"""Çalıştır: python -m pytest testler -q   (veya: python testler/test_bot.py)"""
import sys
import tomllib
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))

from bot import fiyat, tedarikci  # noqa: E402
from bot.depo import Depo  # noqa: E402

AYAR = tomllib.loads((KOK / "ayarlar.toml").read_text(encoding="utf-8"))


def _urun(alis=100.0, stok=20, kategori="Elektronik"):
    return tedarikci.Urun("t", "K1", "", "Test", "", kategori, alis, stok)


def test_sayi_coz():
    assert tedarikci.sayi_coz("1.249,90") == 1249.90
    assert tedarikci.sayi_coz("1,249.90") == 1249.90
    assert tedarikci.sayi_coz("249,9 TL") == 249.9
    assert tedarikci.sayi_coz("89.50") == 89.5


def test_yuvarla_yukari():
    assert fiyat.yuvarla(249.10, "90") == 249.90
    assert fiyat.yuvarla(249.95, "90") == 250.90
    assert fiyat.yuvarla(249.10, "tam") == 250.0


def test_her_zaman_min_kar_kalir():
    for alis in [10, 55.5, 249.9, 1249, 9999]:
        for kat in ["Elektronik", "Giyim", "Bilinmeyen"]:
            fs = fiyat.hesapla(_urun(alis, kategori=kat), AYAR)
            assert fs.net_kar >= AYAR["fiyat"]["min_kar_tl"] - 0.01, (alis, kat, fs)


def test_rakip_tabani_delmez():
    u = _urun(500)
    fs_normal = fiyat.hesapla(u, AYAR)
    fs = fiyat.hesapla(u, AYAR, rakip_fiyat=1.0)  # saçma ucuz rakip
    assert fs.satis == fs_normal.taban
    assert fs.net_kar >= AYAR["fiyat"]["min_kar_tl"] - 0.01


def test_rakibe_gore_iner():
    u = _urun(500)
    hedef = fiyat.hesapla(u, AYAR)
    rakip = (hedef.satis + hedef.taban) / 2
    fs = fiyat.hesapla(u, AYAR, rakip_fiyat=rakip)
    assert fs.taban <= fs.satis < hedef.satis


def test_dusuk_stok_kapanir():
    fs = fiyat.hesapla(_urun(stok=2), AYAR)
    assert fs.gonderilecek_stok == 0 and not fs.satista


def test_kategori_yolu():
    assert fiyat.komisyon_bul("Elektronik > Kulaklık", AYAR["komisyon"]) == 0.12
    assert fiyat.komisyon_bul("Bahçe", AYAR["komisyon"]) == 0.20


def test_xml_okuma_ve_hatali_atlama():
    s = tedarikci.oku(AYAR["tedarikci"][0], KOK)
    assert len(s.urunler) == 3 and len(s.hatalar) == 1
    s2 = tedarikci.oku(AYAR["tedarikci"][1], KOK)
    assert {u.kod for u in s2.urunler} == {"A-77", "A-78"}


def test_depo_degisiklik_ve_kaybolan(tmp_path=None):
    import tempfile
    yol = Path(tmp_path or tempfile.mkdtemp()) / "t.db"
    d = Depo(yol)
    u1, u2 = _urun(100), tedarikci.Urun("t", "K2", "", "B", "", "Giyim", 50, 30)
    assert d.kaydet(u1, fiyat.hesapla(u1, AYAR), "z1")[0][1] == "yeni_urun"
    d.kaydet(u2, fiyat.hesapla(u2, AYAR), "z1")
    assert d.kaydet(u1, fiyat.hesapla(u1, AYAR), "z2") == []        # değişmedi
    u1.alis = 150
    assert d.kaydet(u1, fiyat.hesapla(u1, AYAR), "z3")[0][1] == "fiyat"
    kapananlar = d.kaybolanlari_kapat("t", "z3")                     # u2 z3'te görülmedi
    assert kapananlar == [("t:K2", "stok", "30", "0")]
    d.kapat()


def test_rakip_eslestirme():
    from datetime import datetime, timedelta
    from bot import rakip
    simdi = datetime(2026, 12, 12, 12, 0)
    taze, bayat = simdi - timedelta(hours=1), simdi - timedelta(hours=48)
    satirlar = [
        ("u1", "8690000000035", 1650, True, "RakipA", taze),
        ("u2", "8690000000035", 1600, True, "RakipB", taze),        # daha ucuz -> seçilmeli
        ("u3", "8690000000035", 1000, False, "RakipC", taze),       # stokta yok
        ("u4", "8690000000035", 900, True, "RakipD", bayat),        # bayat
        ("u5", "8690000000035", 800, True, "Benim Mağazam", taze),  # kendimiz
        ("u6", None, 230, True, "RakipE", taze.isoformat()),        # elle eşleşme (sqlite str tarih)
    ]
    sonuc = rakip.eslestir(satirlar, {"u6": ["TK-1002"]}, {"benim mağazam"}, timedelta(hours=24), simdi)
    assert sonuc["8690000000035"].fiyat == 1600 and sonuc["8690000000035"].satici == "RakipB"
    assert sonuc["TK-1002"].fiyat == 230
    u = tedarikci.Urun("t", "TK-1002", "", "x", "", "", 10, 10)
    assert rakip.bul(u, sonuc).fiyat == 230


def test_rakip_kapaliysa_bos():
    from bot import rakip
    assert rakip.yukle({"rakip": {"aktif": False}}, KOK) == {}


if __name__ == "__main__":
    for ad, fn in list(globals().items()):
        if ad.startswith("test_"):
            fn()
            print("✓", ad)
    print("Tüm testler geçti.")
