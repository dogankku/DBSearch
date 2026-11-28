"""HTTP indirici.

Not: Trendyol/Hepsiburada gibi siteler bot korumalıdır. Canlıda burası
proxy havuzu ve gerekirse Playwright (headless tarayıcı) ile genişletilecek.
"""
from __future__ import annotations

import random
import time

import httpx

from app.scrapers.base import ScrapeError

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_6) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.6 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36",
]


def fetch_html(url: str, retries: int = 2, timeout: float = 20.0) -> str:
    last_err: Exception | None = None
    for attempt in range(retries + 1):
        headers = {
            "User-Agent": random.choice(USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.7",
        }
        try:
            with httpx.Client(follow_redirects=True, timeout=timeout, headers=headers) as client:
                resp = client.get(url)
            if resp.status_code == 200 and resp.text:
                return resp.text
            last_err = ScrapeError(f"HTTP {resp.status_code}")
            if resp.status_code in (403, 404, 410):
                break
        except httpx.HTTPError as e:
            last_err = e
        time.sleep(1.5 * (attempt + 1) + random.random())
    raise ScrapeError(f"Sayfa indirilemedi: {last_err}")
