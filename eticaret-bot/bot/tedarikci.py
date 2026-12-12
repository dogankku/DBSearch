"""Tedarikçi XML'lerini okuyup tek tip Urun listesine çevirir.

- Dosya yolu veya URL kabul eder.
- iterparse ile okur: 100 bin ürünlük XML'de bile bellek şişmez.
- Bozuk ürünleri atlar ve sebebini kaydeder, tüm işi durdurmaz.
"""
from __future__ import annotations

import io
import logging
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class Urun:
    tedarikci: str
    kod: str
    barkod: str
    ad: str
    marka: str
    kategori: str
    alis: float
    stok: int
    gorsel: str = ""
    aciklama: str = ""

    @property
    def anahtar(self) -> str:
        """Ürünün sistemdeki tekil kimliği."""
        return f"{self.tedarikci}:{self.kod}"


@dataclass
class OkumaSonucu:
    urunler: list[Urun] = field(default_factory=list)
    hatalar: list[str] = field(default_factory=list)


def sayi_coz(deger: str | None) -> float:
    """'1.249,90' / '1249.90' / '1,249.90' / '249,9 TL' -> float."""
    if deger is None:
        raise ValueError("boş değer")
    s = deger.strip().replace("TL", "").replace("₺", "").replace(" ", "")
    if not s:
        raise ValueError("boş değer")
    if "," in s and "." in s:
        # Hangisi sonda ise o ondalık ayracıdır
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def _kaynak_ac(kaynak: str, kok: Path):
    if kaynak.startswith(("http://", "https://")):
        istek = urllib.request.Request(kaynak, headers={"User-Agent": "eticaret-bot/1.0"})
        with urllib.request.urlopen(istek, timeout=60) as yanit:
            return io.BytesIO(yanit.read())
    return open(kok / kaynak, "rb")


def _metin(eleman: ET.Element, etiket: str) -> str:
    bulunan = eleman.find(etiket)
    if bulunan is None or bulunan.text is None:
        return ""
    return bulunan.text.strip()


def oku(tedarikci: dict, kok: Path = Path(".")) -> OkumaSonucu:
    ad = tedarikci["ad"]
    alanlar = tedarikci["alanlar"]
    urun_etiketi = tedarikci["urun_etiketi"]
    sonuc = OkumaSonucu()

    with _kaynak_ac(tedarikci["kaynak"], kok) as akis:
        for _, eleman in ET.iterparse(akis, events=("end",)):
            if eleman.tag != urun_etiketi:
                continue
            kod = _metin(eleman, alanlar["kod"]) or "?"
            try:
                urun = Urun(
                    tedarikci=ad,
                    kod=kod,
                    barkod=_metin(eleman, alanlar["barkod"]),
                    ad=_metin(eleman, alanlar["ad"]),
                    marka=_metin(eleman, alanlar["marka"]),
                    kategori=_metin(eleman, alanlar["kategori"]),
                    alis=sayi_coz(_metin(eleman, alanlar["alis"])),
                    stok=int(sayi_coz(_metin(eleman, alanlar["stok"]) or "0")),
                    gorsel=_metin(eleman, alanlar.get("gorsel", "")) if alanlar.get("gorsel") else "",
                    aciklama=_metin(eleman, alanlar.get("aciklama", "")) if alanlar.get("aciklama") else "",
                )
                if kod == "?" or not urun.ad:
                    raise ValueError("kod veya ad eksik")
                if urun.alis <= 0:
                    raise ValueError(f"geçersiz alış fiyatı: {urun.alis}")
                sonuc.urunler.append(urun)
            except (ValueError, KeyError) as e:
                sonuc.hatalar.append(f"[{ad}] {kod}: {e}")
            finally:
                eleman.clear()  # belleği serbest bırak

    log.info("%s: %d ürün okundu, %d hatalı", ad, len(sonuc.urunler), len(sonuc.hatalar))
    return sonuc
