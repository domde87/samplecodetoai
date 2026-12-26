"""News: archivio curato (config) più Google News RSS, interrogato mese per mese."""
from __future__ import annotations

import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from email.utils import parsedate_to_datetime

import requests

from .prices import HEADERS, NEW_YORK

RSS = "https://news.google.com/rss/search"
DATE_ONLY = ("07:00:00", "08:00:00")
ATTEMPTS = 4
CATEGORIES = {"company": "Azienda", "sector": "Settore", "market": "Mercato"}


def parse_rss(xml: str, category: str) -> list[dict]:
    items = []
    for node in ET.fromstring(xml).iter("item"):
        source = (node.findtext("source") or "").strip()
        title = (node.findtext("title") or "").strip().removesuffix(f" - {source}")
        published = parsedate_to_datetime(node.findtext("pubDate")).astimezone(NEW_YORK)
        items.append({
            "date": published.date().isoformat(),
            # Google indica le 07:00 o 08:00 GMT esatte quando conosce solo il giorno.
            "after_close": None if (node.findtext("pubDate") or "")[-12:-4] in DATE_ONLY
            else published.hour >= 16,
            "category": category, "title": title, "source": source,
            "url": node.findtext("link") or "", "curated": False,
        })
    return items


def month_windows(start: date, end: date):
    while start <= end:
        stop = min(start + timedelta(days=30), end)
        yield start, stop
        start = stop + timedelta(days=1)


def dedupe(items: list[dict]) -> list[dict]:
    """Un titolo compare una volta sola; le voci curate hanno la precedenza."""
    seen, out = set(), []
    for item in sorted(items, key=lambda n: not n["curated"]):
        key = "".join(c for c in item["title"].lower() if c.isalnum())
        if key and key not in seen:
            seen.add(key)
            out.append(item)
    return sorted(out, key=lambda n: (n["date"], not n["curated"]))


def fetch_window(category: str, query: str, a: date, b: date) -> list[dict] | None:
    """News di una finestra, o None se la richiesta fallisce dopo i nuovi tentativi."""
    # after:/before: di Google escludono gli estremi.
    q = f"{query} after:{a - timedelta(days=1)} before:{b + timedelta(days=1)}"
    for attempt in range(ATTEMPTS):
        try:
            r = requests.get(RSS, params={"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"},
                             headers=HEADERS, timeout=20)
            r.raise_for_status()
            return parse_rss(r.text, category)
        except (requests.RequestException, ET.ParseError, TypeError, ValueError) as exc:
            error = f"{type(exc).__name__}: {exc}".split(" for url")[0]
        if attempt < ATTEMPTS - 1:
            time.sleep(2 ** attempt)
    print(f"  news {category} {a}: {error}", file=sys.stderr)
    return None


def fetch(queries: dict[str, str], start: date, end: date) -> tuple[list[dict], int]:
    """Restituisce (news, richieste fallite): un feed mancante non blocca l'analisi."""
    jobs = [(c, q, a, b) for c, q in queries.items() for a, b in month_windows(start, end)]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda j: fetch_window(*j), jobs))
    lo, hi = start.isoformat(), end.isoformat()
    items = [n for r in results if r for n in r if lo <= n["date"] <= hi]
    return items, sum(r is None for r in results)
