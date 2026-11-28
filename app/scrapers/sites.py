"""Site adaptörleri.

Önce JSON-LD/meta (çoğu sitede yeterli), olmazsa sitenin sayfaya gömdüğü
durum JSON'undan fiyat aranır. Sitelerin yapısı değiştikçe burası güncellenir;
testler tests/fixtures altındaki örnek sayfalarla çalışır.
"""
from __future__ import annotations

import json
import re

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from app.scrapers.base import BaseScraper, ScrapeResult, availability_to_bool
from app.scrapers.price_parse import parse_price


def extract_js_object(html: str, var_name: str):
    """`window.X = {...};` biçimindeki gömülü JSON'u parantez eşleştirerek çıkarır."""
    idx = html.find(var_name)
    if idx == -1:
        return None
    start = html.find("{", idx)
    if start == -1:
        return None
    depth, in_str, esc = 0, False, False
    for i in range(start, min(len(html), start + 3_000_000)):
        ch = html[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(html[start : i + 1])
                except json.JSONDecodeError:
                    return None
    return None


def find_key(data, keys: tuple[str, ...]):
    """İç içe yapıda verilen anahtarlardan ilk bulunanın değerini döndürür."""
    stack = [data]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k in keys:
                if k in cur and cur[k] not in (None, "", {}):
                    return cur[k]
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None


def _price_from(value):
    if isinstance(value, dict):
        value = value.get("value") or value.get("amount") or value.get("text")
    return parse_price(value)


class TrendyolScraper(BaseScraper):
    name = "trendyol"
    domains = ("trendyol.com",)

    def strategies(self):
        return [*super().strategies(), self._from_state]

    def parse(self, html, url, custom_selector=None):
        self._html = html
        return super().parse(html, url, custom_selector)

    def _from_state(self, tree: HTMLParser) -> ScrapeResult | None:
        state = extract_js_object(self._html, "__PRODUCT_DETAIL_APP_INITIAL_STATE__")
        if not state:
            return None
        product = state.get("product", state)
        price = None
        for key in ("discountedPrice", "sellingPrice", "price"):  # öncelik sırası: indirimli fiyat önce
            price = _price_from(find_key(product, (key,)))
            if price is not None:
                break
        if price is None:
            return None
        in_stock = find_key(product, ("inStock", "isSellable"))
        merchant = find_key(product, ("merchant",))
        return ScrapeResult(
            price=price,
            in_stock=bool(in_stock) if in_stock is not None else None,
            title=find_key(product, ("name",)),
            seller=merchant.get("name") if isinstance(merchant, dict) else None,
            sku=str(find_key(product, ("productCode", "barcode")) or "") or None,
            source="trendyol_state",
        )


class HepsiburadaScraper(BaseScraper):
    name = "hepsiburada"
    domains = ("hepsiburada.com",)

    def strategies(self):
        return [*super().strategies(), self._from_dom]

    def _from_dom(self, tree: HTMLParser) -> ScrapeResult | None:
        for sel in ('[data-test-id="price-current-price"]', '[data-bind*="currentPriceBeforePoint"]',
                    "#offering-price", '[itemprop="price"]'):
            node = tree.css_first(sel)
            if node:
                price = parse_price(node.attributes.get("content") or node.text())
                if price:
                    title = tree.css_first("h1")
                    return ScrapeResult(
                        price=price,
                        title=title.text(strip=True) if title else None,
                        source="hepsiburada_dom",
                    )
        return None


class N11Scraper(BaseScraper):
    name = "n11"
    domains = ("n11.com",)

    def strategies(self):
        return [*super().strategies(), self._from_dom]

    def _from_dom(self, tree: HTMLParser) -> ScrapeResult | None:
        for sel in (".newPrice ins", ".unf-p-summary-price", '[itemprop="price"]'):
            node = tree.css_first(sel)
            if node:
                price = parse_price(node.attributes.get("content") or node.text())
                if price:
                    stock = tree.css_first('link[itemprop="availability"]')
                    return ScrapeResult(
                        price=price,
                        in_stock=availability_to_bool(stock.attributes.get("href")) if stock else None,
                        source="n11_dom",
                    )
        return None


class GenericScraper(BaseScraper):
    name = "generic"


SCRAPERS: list[BaseScraper] = [TrendyolScraper(), HepsiburadaScraper(), N11Scraper()]
_GENERIC = GenericScraper()


def scraper_for(url: str) -> BaseScraper:
    host = re.sub(r"^https?://", "", url.lower()).split("/")[0]
    for s in SCRAPERS:
        if any(host == d or host.endswith("." + d) for d in s.domains):
            return s
    return _GENERIC
