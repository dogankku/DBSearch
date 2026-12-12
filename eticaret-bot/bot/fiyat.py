"""Fiyat motoru.

Mantık:
  Pazaryeri komisyonu SATIŞ fiyatı üzerinden kesilir. Bu yüzden:

      satis - satis*komisyon - alis - kargo - hizmet = kar
  =>  satis = (alis + kargo + hizmet + kar) / (1 - komisyon)

  kar = max(min_kar_tl, alis * kar_orani)

  "taban" fiyat: min_kar_tl ile hesaplanan, altına inilmeyecek fiyat.
  Rakip fiyatı verilirse: rakibin biraz altına iner ama tabanı asla delmez.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .tedarikci import Urun


@dataclass
class FiyatSonucu:
    satis: float          # Pazaryerine gönderilecek fiyat
    taban: float          # Zarar etmemek için en düşük fiyat
    net_kar: float        # Bu satış fiyatıyla cebe kalan
    kar_marji: float      # net_kar / satis
    komisyon_orani: float
    gonderilecek_stok: int
    satista: bool
    not_: str = ""


def komisyon_bul(kategori: str, komisyonlar: dict) -> float:
    # Tam eşleşme, sonra "Elektronik > Telefon" gibi yollarda ilk parça
    if kategori in komisyonlar:
        return float(komisyonlar[kategori])
    ana = kategori.split(">")[0].strip()
    return float(komisyonlar.get(ana, komisyonlar["varsayilan"]))


def yuvarla(fiyat: float, mod: str) -> float:
    """Fiyatı YUKARI yuvarlar (kârdan yemesin diye)."""
    if mod == "tam":
        return float(math.ceil(fiyat))
    kurus = int(mod) / 100           # "90" -> 0.90
    tam = math.floor(fiyat)
    aday = tam + kurus
    if aday < fiyat - 1e-9:
        aday += 1
    return round(aday, 2)


def net_kar_hesapla(satis: float, urun: Urun, komisyon: float, f: dict) -> float:
    return satis * (1 - komisyon) - urun.alis - f["kargo_tl"] - f["hizmet_bedeli_tl"]


def hesapla(urun: Urun, ayar: dict, rakip_fiyat: float | None = None) -> FiyatSonucu:
    f, s = ayar["fiyat"], ayar["stok"]
    komisyon = komisyon_bul(urun.kategori, ayar["komisyon"])
    maliyet = urun.alis + f["kargo_tl"] + f["hizmet_bedeli_tl"]
    payda = 1 - komisyon

    hedef_kar = max(f["min_kar_tl"], urun.alis * f["kar_orani"])
    hedef = yuvarla((maliyet + hedef_kar) / payda, f["yuvarlama"])
    taban = yuvarla((maliyet + f["min_kar_tl"]) / payda, f["yuvarlama"])

    satis, not_ = hedef, ""
    if rakip_fiyat is not None:
        rakip_alti = rakip_fiyat - f["rakip_alti_tl"]
        if rakip_alti < hedef:
            if rakip_alti >= taban:
                satis, not_ = round(rakip_alti, 2), "rakibe göre indirildi"
            else:
                satis, not_ = taban, "rakip tabanın altında, tabanda kalındı"

    # Stok güvenliği
    if urun.stok < s["guvenlik_esigi"]:
        stok, satista = 0, False
        not_ = (not_ + "; " if not_ else "") + "stok eşiğin altında, satışa kapalı"
    else:
        stok, satista = min(urun.stok, s["max_gosterilen"]), True

    kar = net_kar_hesapla(satis, urun, komisyon, f)
    return FiyatSonucu(
        satis=satis,
        taban=taban,
        net_kar=round(kar, 2),
        kar_marji=round(kar / satis, 4),
        komisyon_orani=komisyon,
        gonderilecek_stok=stok,
        satista=satista,
        not_=not_,
    )
