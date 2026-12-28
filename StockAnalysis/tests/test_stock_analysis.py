"""Test senza rete. Le serie sono sintetiche e servono solo a verificare i calcoli."""
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd
import pytest
import requests

from stock_analysis import __main__ as cli
from stock_analysis import analysis, news, patterns, prices, report


def ohlc(close, index):
    return pd.DataFrame({c: close for c in prices.COLUMNS}, index=index)


@pytest.fixture
def series():
    """Titolo = 1,5 volte il mercato più rumore, con un salto del 12% in una seduta nota."""
    rng = np.random.default_rng(1)
    idx = pd.bdate_range("2026-03-02", "2026-12-24")
    m = rng.normal(0, .01, len(idx))
    s = 1.5 * m + rng.normal(0, .005, len(idx))
    s[idx.get_loc("2026-11-19")] += .12
    price = lambda r: 100 * np.cumprod(1 + r)
    return ohlc(price(s), idx), ohlc(price(m), idx), ohlc(price(1.1 * m), idx)


def item(day, **kw):
    return {"date": day, "after_close": False, "category": "company", "title": "t", "source": "s",
            "url": "https://example.com", "curated": True} | kw


def test_event_matches_after_close_news(series):
    win = analysis.add_abnormal(analysis.build_frame(*series).loc["2026-06-26":])
    events = analysis.find_events(win, [item("2026-11-18", after_close=True), item("2026-11-18", title="prima")], ["PANW"])
    jump = next(e for e in events if e["date"] == pd.Timestamp("2026-11-19"))
    assert jump["abnormal"] == pytest.approx(.12, abs=.02)
    assert [n["title"] for n in jump["news"]] == ["t"] and jump["driver"] == "company"


def test_market_crash_is_attributed_to_market(series):
    stock, market, sector = (s.copy() for s in series)
    for df, r in ((stock, .925), (market, .95), (sector, .945)):
        df.loc["2026-11-05":] *= r
    win = analysis.add_abnormal(analysis.build_frame(stock, market, sector).loc["2026-06-26":])
    news_items = [item("2026-11-05"), item("2026-11-05", category="market", title="crash")]
    crash = next(e for e in analysis.find_events(win, news_items, ["PANW"])
                 if e["date"] == pd.Timestamp("2026-11-05"))
    assert crash["driver"] == "market" and crash["news"][0]["title"] == "crash"


def test_weekend_news_moves_to_monday():
    idx = pd.bdate_range("2026-11-16", "2026-11-27")
    assert analysis.session_for(item("2026-11-21"), idx) == pd.Timestamp("2026-11-23")
    assert analysis.session_for(item("2026-11-28"), idx) is None


def test_beta_drawdown_rsi(series):
    s = analysis.summary(analysis.build_frame(*series).loc["2026-06-26":])
    assert s["beta"] == pytest.approx(1.5, abs=.35)
    dd, peak, trough = analysis.max_drawdown(pd.Series([10., 20., 15., 5., 30.]))
    assert (dd, peak, trough) == (-.75, 1, 3)
    assert analysis.rsi(pd.Series(np.arange(1., 40))).iloc[-1] == 100


def test_parsers_and_open_session():
    y = prices.parse_yahoo({"chart": {"result": [{"timestamp": [1798122600, 1798209000], "indicators": {
        "quote": [{k: [1.0, None] for k in ("open", "high", "low", "close", "volume")}]}}]}})
    assert list(prices.clean(y).index) == [pd.Timestamp("2026-12-24")]
    n = prices.parse_nasdaq({"data": {"tradesTable": {"rows": [
        {"date": "12/24/2026", "close": "$1,500.95", "volume": "1,000", "open": "$1", "high": "$1", "low": "$1"}]}}})
    assert n["close"].iloc[0] == 1500.95
    midday = datetime(2026, 12, 24, 17, tzinfo=timezone.utc)
    assert prices.clean(n, midday).empty
    with pytest.raises(prices.PriceError):
        prices.parse_stooq("<html>")


def test_rss_dates_and_dedupe():
    xml = ("<rss><channel><item><title>Big news - CNBC</title><link>https://x.y</link>"
           "<pubDate>Wed, 18 Nov 2026 21:30:00 GMT</pubDate><source>CNBC</source></item></channel></rss>")
    got = news.parse_rss(xml, "company")
    assert (got[0]["title"], got[0]["date"], got[0]["after_close"]) == ("Big news", "2026-11-18", True)
    day_only = news.parse_rss(xml.replace("21:30:00", "08:00:00"), "company")[0]
    assert day_only["date"] == "2026-11-18" and day_only["after_close"] is None
    assert news.dedupe(got + [item("2026-11-18", title="BIG news")])[0]["curated"]
    windows = list(news.month_windows(date(2026, 6, 26), date(2026, 12, 26)))
    assert windows[0][0] == date(2026, 6, 26) and windows[-1][1] == date(2026, 12, 26)


def test_cli_end_to_end_escapes_news(series, tmp_path, monkeypatch):
    data = dict(zip(("PANW", "^IXIC", "CIBR"), series))
    monkeypatch.setattr(prices, "fetch", lambda s, a, b: (data[s], "Test"))
    monkeypatch.setattr(news, "fetch", lambda *a: ([item(
        "2026-11-19", curated=False, title="<script>x</script> {{DATA}}", url="javascript:x")], 0))
    assert cli.main(["PANW", "--end", "2026-12-26", "--out", str(tmp_path)]) == 0
    html = (tmp_path / "PANW" / "report.html").read_text("utf-8")
    assert "<script>x" not in html and "javascript:x" not in html
    assert "19 nov 2026" in html


def test_cli_fails_without_prices(monkeypatch, tmp_path, capsys):
    def down(*a, **k):
        raise requests.ConnectionError("giù")
    monkeypatch.setattr(prices.requests, "get", down)
    assert cli.main(["PANW", "--out", str(tmp_path)]) == 1
    assert not list(tmp_path.iterdir()) and "Stooq" in capsys.readouterr().err


def test_swings_find_turning_points():
    close = pd.Series([100., 90, 120, 118, 95, 99, 130])
    assert [v for _, v in patterns.swings(close)] == [90, 120, 95, 130]
    assert patterns.swings(pd.Series([100., 101, 102])) == []


def weekday_series(seed, bonus):
    idx = pd.bdate_range("2025-06-01", "2026-12-24")
    noise = np.random.default_rng(seed).normal(0, .01, len(idx))
    return ohlc(100 * np.cumprod(1 + noise + bonus * (idx.dayofweek == 2)), idx)


def test_real_weekday_pattern_is_detected():
    p = patterns.analyse(weekday_series(0, .03), pd.Timestamp("2026-06-24"), trials=200)
    assert p["best"] == 2 and p["p_family"] < .05 and p["past_t"] > 5


def test_random_series_rarely_raise_false_alarms():
    """Una singola serie casuale può sembrare significativa: conta la frequenza."""
    alarms = [patterns.analyse(weekday_series(s, 0), pd.Timestamp("2026-06-24"), trials=100)["p_family"] < .05
              for s in range(60)]
    assert np.mean(alarms) <= .10


def test_italian_numbers():
    assert report.num(1234.5) == "1.234,50" and report.pct(-.051) == "−5,1%"
