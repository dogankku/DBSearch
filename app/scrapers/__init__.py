from app.scrapers.base import ScrapeError, ScrapeResult
from app.scrapers.fetcher import fetch_html
from app.scrapers.sites import scraper_for


def scrape(url: str, custom_selector: str | None = None) -> ScrapeResult:
    """URL'yi indirip uygun adaptörle fiyatı çıkarır."""
    html = fetch_html(url)
    return scraper_for(url).parse(html, url, custom_selector)


__all__ = ["scrape", "scraper_for", "ScrapeError", "ScrapeResult"]
