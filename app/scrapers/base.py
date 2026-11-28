from __future__ import annotations

import json
import re
from dataclasses import dataclass
from decimal import Decimal

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from app.scrapers.price_parse import parse_price


class ScrapeError(Exception):
    pass


@dataclass
class ScrapeResult:
    price: Decimal | None
    currency: str = "TRY"
    in_stock: bool | None = None
    title: str | None = None
    image_url: str | None = None
    seller: str | None = None
    sku: str | None = None
    source: str = ""  # hangi yöntemle bulundu (jsonld, meta, selector, ...)


_IN_STOCK = ("instock", "instoreonly", "limitedavailability", "onlineonly", "presale", "preorder")
_OUT_STOCK = ("outofstock", "soldout", "discontinued")


def availability_to_bool(value) -> bool | None:
    if not value:
        return None
    v = re.sub(r"[\s_\-]", "", str(value).lower().rsplit("/", 1)[-1])
    if any(k in v for k in _OUT_STOCK):
        return False
    if any(k in v for k in _IN_STOCK):
        return True
    return None


def _iter_jsonld_nodes(data):
    """JSON-LD içindeki tüm nesneleri (@graph, listeler dahil) dolaşır."""
    if isinstance(data, list):
        for item in data:
            yield from _iter_jsonld_nodes(item)
    elif isinstance(data, dict):
        yield data
        if "@graph" in data:
            yield from _iter_jsonld_nodes(data["@graph"])


def _is_type(node: dict, name: str) -> bool:
    t = node.get("@type")
    if isinstance(t, list):
        return any(str(x).lower() == name.lower() for x in t)
    return str(t).lower() == name.lower()


def _first(value):
    if isinstance(value, list):
        return value[0] if value else None
    return value


def extract_jsonld_product(tree: HTMLParser) -> ScrapeResult | None:
    for script in tree.css('script[type="application/ld+json"]'):
        raw = script.text(strip=True)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for node in _iter_jsonld_nodes(data):
            if not _is_type(node, "Product"):
                continue
            offers = node.get("offers")
            offer_nodes = []
            for o in _iter_jsonld_nodes(offers) if offers else []:
                offer_nodes.append(o)
            price = None
            currency = "TRY"
            in_stock = None
            seller = None
            for o in offer_nodes:
                p = parse_price(o.get("price") or o.get("lowPrice"))
                if p is None and isinstance(o.get("priceSpecification"), dict):
                    p = parse_price(o["priceSpecification"].get("price"))
                if p is not None and (price is None or p < price):
                    price = p
                    currency = o.get("priceCurrency") or currency
                    in_stock = availability_to_bool(o.get("availability"))
                    s = o.get("seller")
                    if isinstance(s, dict):
                        seller = s.get("name")
            if price is None:
                continue
            image = _first(node.get("image"))
            if isinstance(image, dict):
                image = image.get("url")
            return ScrapeResult(
                price=price,
                currency=str(currency).upper().replace("TL", "TRY"),
                in_stock=in_stock,
                title=node.get("name"),
                image_url=image,
                seller=seller,
                sku=str(node.get("sku") or node.get("gtin13") or node.get("mpn") or "") or None,
                source="jsonld",
            )
    return None


def extract_meta_price(tree: HTMLParser) -> ScrapeResult | None:
    def meta(*names):
        for n in names:
            node = tree.css_first(f'meta[property="{n}"]') or tree.css_first(f'meta[name="{n}"]') \
                or tree.css_first(f'meta[itemprop="{n}"]')
            if node and node.attributes.get("content"):
                return node.attributes["content"]
        return None

    price = parse_price(meta("product:price:amount", "og:price:amount", "price"))
    if price is None:
        node = tree.css_first('[itemprop="price"]')
        if node:
            price = parse_price(node.attributes.get("content") or node.text())
    if price is None:
        return None
    return ScrapeResult(
        price=price,
        currency=(meta("product:price:currency", "og:price:currency", "priceCurrency") or "TRY").upper(),
        in_stock=availability_to_bool(meta("product:availability", "og:availability", "availability")),
        title=meta("og:title") or (tree.css_first("title").text(strip=True) if tree.css_first("title") else None),
        image_url=meta("og:image"),
        source="meta",
    )


def extract_by_selector(tree: HTMLParser, selector: str) -> ScrapeResult | None:
    node = tree.css_first(selector)
    if not node:
        return None
    price = parse_price(node.attributes.get("content") or node.text())
    if price is None:
        return None
    title_node = tree.css_first("title")
    return ScrapeResult(
        price=price,
        title=title_node.text(strip=True) if title_node else None,
        source="selector",
    )


class BaseScraper:
    """Her site adaptörü bunu genişletir. Varsayılan: seçici → JSON-LD → meta."""

    name = "generic"
    domains: tuple[str, ...] = ()

    def parse(self, html: str, url: str, custom_selector: str | None = None) -> ScrapeResult:
        tree = HTMLParser(html)
        if custom_selector:
            r = extract_by_selector(tree, custom_selector)
            if r:
                return self._enrich(r, tree)
        for fn in self.strategies():
            r = fn(tree)
            if r and r.price is not None:
                return self._enrich(r, tree)
        raise ScrapeError("Sayfada fiyat bulunamadı")

    def strategies(self):
        return [extract_jsonld_product, extract_meta_price]

    def _enrich(self, r: ScrapeResult, tree: HTMLParser) -> ScrapeResult:
        if not r.title:
            m = tree.css_first('meta[property="og:title"]')
            if m:
                r.title = m.attributes.get("content")
        if not r.image_url:
            m = tree.css_first('meta[property="og:image"]')
            if m:
                r.image_url = m.attributes.get("content")
        return r
