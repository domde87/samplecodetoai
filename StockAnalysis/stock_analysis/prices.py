"""Quotazioni giornaliere, con tre fonti provate in ordine."""
from __future__ import annotations

import io
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import requests

HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json,text/csv,*/*"}
COLUMNS = ["open", "high", "low", "close", "adj_close", "volume"]
NEW_YORK = ZoneInfo("America/New_York")
# Lo stesso indice ha un simbolo diverso su ogni fonte.
STOOQ_ALIAS = {"^IXIC": "^ndq", "^NDX": "^ndx", "^GSPC": "^spx"}
NASDAQ_ALIAS = {"^IXIC": "COMP", "^NDX": "NDX"}


class PriceError(RuntimeError):
    pass


def _get(url: str, params: dict) -> requests.Response:
    r = requests.get(url, params=params, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r


def parse_yahoo(payload: dict) -> pd.DataFrame:
    result = payload["chart"]["result"][0]
    quote = result["indicators"]["quote"][0]
    df = pd.DataFrame({c: quote[c] for c in ("open", "high", "low", "close", "volume")})
    adj = result["indicators"].get("adjclose")
    df["adj_close"] = adj[0]["adjclose"] if adj else df["close"]
    stamps = pd.to_datetime(result["timestamp"], unit="s", utc=True)
    df.index = stamps.tz_convert(NEW_YORK).tz_localize(None).normalize()
    return df


def from_yahoo(symbol: str, start: date, end: date) -> pd.DataFrame:
    def epoch(d: date) -> int:
        return int(datetime.combine(d, time(), timezone.utc).timestamp())

    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol)}"
    return parse_yahoo(_get(url, {
        "period1": epoch(start), "period2": epoch(end + timedelta(days=1)), "interval": "1d",
    }).json())


def parse_nasdaq(payload: dict) -> pd.DataFrame:
    rows = payload["data"]["tradesTable"]["rows"]
    df = pd.DataFrame(rows).set_index("date")
    df.index = pd.to_datetime(df.index, format="%m/%d/%Y")
    df = df.apply(lambda s: pd.to_numeric(s.str.replace(r"[$,]", "", regex=True), errors="coerce"))
    df["adj_close"] = df["close"]
    if "volume" not in df:
        df["volume"] = float("nan")
    return df


def from_nasdaq(symbol: str, start: date, end: date) -> pd.DataFrame:
    kinds = ["index"] if symbol.startswith("^") else ["stocks", "etf"]
    ticker = NASDAQ_ALIAS.get(symbol, symbol)
    for kind in kinds:
        payload = _get(f"https://api.nasdaq.com/api/quote/{ticker}/historical", {
            "assetclass": kind, "fromdate": start.isoformat(), "todate": end.isoformat(), "limit": 9999,
        }).json()
        if payload.get("data") and (payload["data"].get("tradesTable") or {}).get("rows"):
            return parse_nasdaq(payload)
    raise PriceError("nessuna riga")


def parse_stooq(text: str) -> pd.DataFrame:
    if not text.startswith("Date,"):
        raise PriceError("risposta non CSV")
    df = pd.read_csv(io.StringIO(text), parse_dates=["Date"], index_col="Date")
    df.columns = df.columns.str.lower()
    df["adj_close"] = df["close"]
    if "volume" not in df:
        df["volume"] = float("nan")
    return df


def from_stooq(symbol: str, start: date, end: date) -> pd.DataFrame:
    ticker = STOOQ_ALIAS.get(symbol, f"{symbol.lower()}.us")
    return parse_stooq(_get("https://stooq.com/q/d/l/", {
        "s": ticker, "i": "d", "d1": f"{start:%Y%m%d}", "d2": f"{end:%Y%m%d}",
    }).text)


PROVIDERS = {"Yahoo Finance": from_yahoo, "Nasdaq": from_nasdaq, "Stooq": from_stooq}


def clean(df: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """Ordina, scarta i buchi e la seduta di oggi se non è ancora chiusa."""
    df = df[COLUMNS].astype(float).dropna(subset=["close", "adj_close"]).sort_index()
    df = df[~df.index.duplicated(keep="last")]
    now = (now or datetime.now(timezone.utc)).astimezone(NEW_YORK)
    if now.time() < time(16, 30):
        df = df[df.index < pd.Timestamp(now.date())]
    df.index.name = "date"
    return df


def fetch(symbol: str, start: date, end: date) -> tuple[pd.DataFrame, str]:
    """Restituisce (dati, fonte). Non inventa mai valori: se tutto fallisce, solleva."""
    errors = []
    for name, provider in PROVIDERS.items():
        try:
            df = clean(provider(symbol, start, end))
            if df.empty:
                raise PriceError("nessuna riga")
            return df, name
        except (requests.RequestException, PriceError, KeyError, IndexError, TypeError, ValueError) as exc:
            errors.append(f"{name}: {type(exc).__name__}: {exc}")
    raise PriceError(f"Nessuna quotazione per {symbol}\n  " + "\n  ".join(errors))
