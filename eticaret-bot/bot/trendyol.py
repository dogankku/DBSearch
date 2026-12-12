"""Trendyol Satıcı API istemcisi (stok & fiyat).

Belgeler: https://developers.trendyol.com
  POST /integration/inventory/sellers/{sellerId}/products/price-and-inventory
       -> {"batchRequestId": "..."}   (en fazla 1000 ürün / istek)
  GET  /integration/product/sellers/{sellerId}/products/batch-requests/{id}
       -> işlemin sonucu (ürün başına SUCCESS / FAILED)

Kimlik bilgileri ASLA koda/ayar dosyasına yazılmaz; ortam değişkeninden okunur:
  TRENDYOL_SELLER_ID, TRENDYOL_API_KEY, TRENDYOL_API_SECRET
(Satıcı Paneli > Hesap Bilgilerim > Entegrasyon Bilgileri)
"""
from __future__ import annotations

import base64
import json
import logging
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)

TABAN = {
    "prod": "https://apigw.trendyol.com/integration",
    "stage": "https://stageapigw.trendyol.com/integration",
}
MAX_URUN = 1000


class TrendyolHata(Exception):
    pass


@dataclass
class Yanit:
    durum: int
    govde: dict


# (metot, url, başlıklar, gövde_bytes|None) -> Yanit ; testlerde sahte taşıyıcı verilebilir
Tasiyici = Callable[[str, str, dict, bytes | None], Yanit]


def urllib_tasiyici(metot: str, url: str, basliklar: dict, govde: bytes | None) -> Yanit:
    istek = urllib.request.Request(url, data=govde, headers=basliklar, method=metot)
    try:
        with urllib.request.urlopen(istek, timeout=60) as y:
            ham = y.read()
            return Yanit(y.status, json.loads(ham) if ham else {})
    except urllib.error.HTTPError as e:
        ham = e.read()
        try:
            veri = json.loads(ham) if ham else {}
        except ValueError:
            veri = {"ham": ham.decode("utf-8", "replace")[:500]}
        return Yanit(e.code, veri)


@dataclass
class Kimlik:
    seller_id: str
    api_key: str
    api_secret: str

    @classmethod
    def ortamdan(cls) -> "Kimlik | None":
        s, k, g = (os.environ.get(x, "").strip() for x in
                   ("TRENDYOL_SELLER_ID", "TRENDYOL_API_KEY", "TRENDYOL_API_SECRET"))
        return cls(s, k, g) if s and k and g else None


class TrendyolIstemci:
    def __init__(self, kimlik: Kimlik, ortam: str = "prod",
                 tasiyici: Tasiyici = urllib_tasiyici, deneme: int = 4, bekleme: float = 2.0):
        self.k = kimlik
        self.taban = TABAN[ortam]
        self.tasiyici = tasiyici
        self.deneme = deneme
        self.bekleme = bekleme

    def _basliklar(self) -> dict:
        token = base64.b64encode(f"{self.k.api_key}:{self.k.api_secret}".encode()).decode()
        return {
            "Authorization": f"Basic {token}",
            "User-Agent": f"{self.k.seller_id} - SelfIntegration",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def _istek(self, metot: str, yol: str, veri: dict | None = None) -> dict:
        url = self.taban + yol
        govde = json.dumps(veri, ensure_ascii=False).encode() if veri is not None else None
        for i in range(self.deneme):
            y = self.tasiyici(metot, url, self._basliklar(), govde)
            if y.durum < 300:
                return y.govde
            if y.durum == 401:
                raise TrendyolHata("401: Satıcı ID / API Key / API Secret hatalı")
            if y.durum in (429, 500, 502, 503, 504) and i < self.deneme - 1:
                bekle = self.bekleme * (2 ** i)
                log.warning("Trendyol %s döndü, %.0f sn sonra tekrar denenecek", y.durum, bekle)
                time.sleep(bekle)
                continue
            raise TrendyolHata(f"{y.durum}: {json.dumps(y.govde, ensure_ascii=False)[:300]}")
        raise TrendyolHata("deneme hakkı bitti")

    def stok_fiyat_gonder(self, kalemler: list[dict]) -> list[str]:
        """kalemler: [{"barcode","quantity","salePrice","listPrice"}] -> batchRequestId listesi"""
        idler = []
        for i in range(0, len(kalemler), MAX_URUN):
            parca = kalemler[i:i + MAX_URUN]
            yanit = self._istek(
                "POST", f"/inventory/sellers/{self.k.seller_id}/products/price-and-inventory",
                {"items": parca},
            )
            bid = yanit.get("batchRequestId")
            if not bid:
                raise TrendyolHata(f"batchRequestId gelmedi: {yanit}")
            log.info("Trendyol'a %d ürün gönderildi, işlem no: %s", len(parca), bid)
            idler.append(bid)
        return idler

    def islem_sonucu(self, batch_id: str) -> dict:
        return self._istek("GET", f"/product/sellers/{self.k.seller_id}/products/batch-requests/{batch_id}")
