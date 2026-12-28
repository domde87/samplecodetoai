"""python -m stock_analysis PANW"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from . import analysis, news, patterns, prices, report

ROOT = Path(__file__).resolve().parent.parent
HISTORY_YEARS = 5  # solo per il titolo: controprova dei pattern
WARMUP_DAYS = 100  # storico extra perché SMA50 e RSI siano validi dal primo giorno


def load_config(ticker: str) -> dict:
    path = ROOT / "config" / f"{ticker}.json"
    cfg = json.loads(path.read_text("utf-8")) if path.exists() else {}
    name = cfg.get("name", ticker)
    return {
        "name": name,
        "market": {"symbol": "^IXIC", "label": "Nasdaq Composite"},
        "sector": {"symbol": "XLK", "label": "Tecnologia (XLK)"},
        "news": [], **cfg,
        "queries": {"company": f'"{name}" stock', "sector": "technology stocks sector",
                    "market": "Nasdaq Composite closes"} | cfg.get("queries", {}),
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="stock_analysis", description=__doc__)
    p.add_argument("ticker", nargs="?", default="PANW")
    p.add_argument("--months", type=int, default=6)
    p.add_argument("--end", type=date.fromisoformat, default=date.today(), help="AAAA-MM-GG")
    p.add_argument("--threshold", type=float, default=2.5, help="soglia |z| per le giornate anomale")
    p.add_argument("--out", type=Path, default=ROOT / "output")
    a = p.parse_args(argv)
    ticker = a.ticker.upper()
    if not ticker.replace(".", "").replace("-", "").isalnum():
        p.error("ticker non valido")
    cfg = load_config(ticker)
    start = (pd.Timestamp(a.end) - pd.DateOffset(months=a.months)).date()

    series, sources = [], {}
    try:
        for label, symbol in ((ticker, ticker), (cfg["market"]["label"], cfg["market"]["symbol"]),
                              (cfg["sector"]["label"], cfg["sector"]["symbol"])):
            since = (pd.Timestamp(start) - pd.DateOffset(years=HISTORY_YEARS)).date() if not series \
                else start - timedelta(days=WARMUP_DAYS)
            df, sources[label] = prices.fetch(symbol, since, a.end)
            print(f"{label}: {len(df)} sedute da {sources[label]}")
            series.append(df)
    except prices.PriceError as exc:
        print(exc, file=sys.stderr)
        return 1

    full = analysis.build_frame(*series)
    win = full.loc[pd.Timestamp(start):]
    if len(win) < 30:
        print(f"Solo {len(win)} sedute comuni: troppo poche per l'analisi", file=sys.stderr)
        return 1
    win = analysis.add_abnormal(win)

    curated = [n | {"curated": True} for n in cfg["news"] if start.isoformat() <= n["date"] <= a.end.isoformat()]
    fetched, failures = news.fetch(cfg["queries"], start, a.end)
    items = news.dedupe(curated + fetched)
    print(f"News: {len(items)} ({len(curated)} curate, richieste fallite: {failures})")

    stats = analysis.summary(win)
    found = patterns.analyse(series[0], win.index[0])
    events = analysis.find_events(win, items, [cfg["name"], ticker], a.threshold)
    out = a.out / ticker
    out.mkdir(parents=True, exist_ok=True)
    win.round(6).to_csv(out / "prices.csv")
    (out / "news.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), "utf-8")
    (out / "report.html").write_text(
        report.render(ticker, cfg, win, stats, found, events, items, sources, failures, a.threshold), "utf-8")
    print(f"Report: {out / 'report.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
