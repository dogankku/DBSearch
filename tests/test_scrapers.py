from decimal import Decimal

import pytest

from app.scrapers import ScrapeError, scraper_for
from app.scrapers.sites import GenericScraper, HepsiburadaScraper, TrendyolScraper

JSONLD_PAGE = """
<html><head><title>Kulaklık</title>
<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[
  {"@type":"BreadcrumbList"},
  {"@type":"Product","name":"Kablosuz Kulaklık X","sku":"KX-1","image":["https://img/x.jpg"],
   "offers":[{"@type":"Offer","price":"1499.90","priceCurrency":"TRY",
              "availability":"https://schema.org/InStock","seller":{"name":"Mağaza A"}},
             {"@type":"Offer","price":"1399.00","priceCurrency":"TRY",
              "availability":"https://schema.org/InStock","seller":{"name":"Mağaza B"}}]}
]}
</script></head><body></body></html>
"""

META_PAGE = """
<html><head>
<meta property="og:title" content="Tedarikçi Ürünü">
<meta property="product:price:amount" content="2.450,00">
<meta property="product:price:currency" content="TRY">
<meta property="product:availability" content="out of stock">
</head><body></body></html>
"""

TRENDYOL_STATE_PAGE = """
<html><head></head><body>
<script>window.__PRODUCT_DETAIL_APP_INITIAL_STATE__ = {"product":{"name":"Spor Ayakkabı",
"productCode":"TY123","merchant":{"name":"Satıcı Z"},"inStock":true,
"price":{"sellingPrice":{"value":899.99},"discountedPrice":{"value":749.5,"text":"749,50 TL"}}}};
window.other = {};</script></body></html>
"""

SELECTOR_PAGE = '<html><head><title>B2B</title></head><body><span class="fiyat">3.200,75 ₺</span></body></html>'


def test_jsonld_picks_lowest_offer():
    r = GenericScraper().parse(JSONLD_PAGE, "https://ornek.com/p")
    assert r.price == Decimal("1399.00")
    assert r.seller == "Mağaza B"
    assert r.in_stock is True
    assert r.title == "Kablosuz Kulaklık X"
    assert r.image_url == "https://img/x.jpg"
    assert r.source == "jsonld"


def test_meta_tags():
    r = GenericScraper().parse(META_PAGE, "https://tedarikci.com/p")
    assert r.price == Decimal("2450.00")
    assert r.in_stock is False
    assert r.title == "Tedarikçi Ürünü"


def test_trendyol_state_fallback():
    r = TrendyolScraper().parse(TRENDYOL_STATE_PAGE, "https://www.trendyol.com/x-p-1")
    assert r.price == Decimal("749.50")
    assert r.seller == "Satıcı Z"
    assert r.in_stock is True
    assert r.sku == "TY123"


def test_custom_selector():
    r = GenericScraper().parse(SELECTOR_PAGE, "https://bayi.com/p", custom_selector=".fiyat")
    assert r.price == Decimal("3200.75")


def test_no_price_raises():
    with pytest.raises(ScrapeError):
        GenericScraper().parse("<html><body>yok</body></html>", "https://x.com")


def test_registry():
    assert isinstance(scraper_for("https://www.trendyol.com/abc-p-1"), TrendyolScraper)
    assert isinstance(scraper_for("https://hepsiburada.com/x"), HepsiburadaScraper)
    assert isinstance(scraper_for("https://faketrendyol.com.evil/x"), GenericScraper)
    assert scraper_for("https://www.n11.com/urun/x").name == "n11"
