"""Indicatori, rischio e giornate anomale. Solo funzioni pure, senza rete."""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

TRADING_DAYS = 252
# Titoli che parlano di un movimento di prezzo, da preferire ai confronti generici.
MOVE_WORDS = re.compile(r"\b(why|surg|soar|jump|ris(e|ing)|rall|pop|fall|drop|sink|plung|tumbl|slid|crash|gain)", re.I)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """RSI con lo smoothing di Wilder."""
    delta = close.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    down = (-delta.clip(upper=0)).ewm(alpha=1 / n, min_periods=n, adjust=False).mean()
    return 100 * up / (up + down)


def build_frame(stock: pd.DataFrame, market: pd.DataFrame, sector: pd.DataFrame) -> pd.DataFrame:
    """Allinea le serie sulle sedute comuni e aggiunge gli indicatori."""
    df = stock[["close", "volume"]].copy()
    df["stock_adj"] = stock["adj_close"]
    df["market"] = market["adj_close"]
    df["sector"] = sector["adj_close"]
    df = df.dropna(subset=["stock_adj", "market", "sector"])
    df["sma20"] = df["close"].rolling(20).mean()
    df["sma50"] = df["close"].rolling(50).mean()
    df["rsi"] = rsi(df["close"])
    df["ret"] = df["stock_adj"].pct_change()
    df["ret_market"] = df["market"].pct_change()
    df["ret_sector"] = df["sector"].pct_change()
    # Media dei 20 giorni precedenti: il giorno stesso non diluisce il confronto.
    df["rel_volume"] = df["volume"] / df["volume"].rolling(20).mean().shift()
    return df


def period_return(series: pd.Series) -> float:
    return float(series.iloc[-1] / series.iloc[0] - 1)


def max_drawdown(series: pd.Series) -> tuple[float, pd.Timestamp, pd.Timestamp]:
    dd = series / series.cummax() - 1
    trough = dd.idxmin()
    return float(dd.min()), series.loc[:trough].idxmax(), trough


def market_model(ret: pd.Series, ref: pd.Series) -> tuple[float, float, float]:
    """(alpha giornaliero, beta, R²) della regressione ret = alpha + beta * ref."""
    beta = float(ret.cov(ref) / ref.var())
    return float(ret.mean() - beta * ref.mean()), beta, float(ret.corr(ref) ** 2)


def robust_z(s: pd.Series) -> pd.Series:
    """z-score su mediana e MAD: i giorni estremi non gonfiano la scala."""
    med = s.median()
    scale = 1.4826 * (s - med).abs().median()
    return (s - med) / scale if scale else s * np.nan


def add_abnormal(win: pd.DataFrame) -> pd.DataFrame:
    """Rendimento non spiegato dal Nasdaq (abnormal) e dal settore (specific), con z-score."""
    win = win.copy()
    for name, ref in (("abnormal", "ret_market"), ("specific", "ret_sector")):
        alpha, beta, _ = market_model(win["ret"], win[ref])
        win[name] = win["ret"] - alpha - beta * win[ref]
        win[f"z_{name}"] = robust_z(win[name])
    win["z_ret"] = robust_z(win["ret"])
    return win


def summary(win: pd.DataFrame) -> dict:
    """Metriche sulla finestra; i rendimenti partono dalla prima chiusura."""
    r = win["ret"].iloc[1:]
    _, beta, r2 = market_model(r, win["ret_market"].iloc[1:])
    _, beta_s, r2_s = market_model(r, win["ret_sector"].iloc[1:])
    dd, peak, trough = max_drawdown(win["stock_adj"])
    last = win.iloc[-1]
    return {
        "first_date": win.index[0], "last_date": win.index[-1], "sessions": len(win),
        "first_close": win["close"].iloc[0], "last_close": last["close"],
        "ret": period_return(win["stock_adj"]), "ret_market": period_return(win["market"]),
        "ret_sector": period_return(win["sector"]),
        "vol": float(r.std() * TRADING_DAYS ** .5),
        "vol_market": float(win["ret_market"].iloc[1:].std() * TRADING_DAYS ** .5),
        "drawdown": dd, "dd_peak": peak, "dd_trough": trough,
        "beta": beta, "r2": r2, "beta_sector": beta_s, "r2_sector": r2_s,
        "high": win["close"].max(), "high_date": win["close"].idxmax(),
        "low": win["close"].min(), "low_date": win["close"].idxmin(),
        "rsi": last["rsi"], "sma20": last["sma20"], "sma50": last["sma50"],
    }


def session_for(item: dict, sessions: pd.DatetimeIndex) -> pd.Timestamp | None:
    """Prima seduta che può reagire alla news (la successiva se esce a mercato chiuso)."""
    side = "right" if item.get("after_close") else "left"
    i = sessions.searchsorted(pd.Timestamp(item["date"]), side=side)
    return sessions[i] if i < len(sessions) else None


def driver(row: pd.Series, threshold: float) -> str:
    """Livello più ampio che basta a spiegare il movimento: mercato, settore o titolo."""
    if abs(row["z_abnormal"]) < threshold:
        return "market"
    return "company" if abs(row["z_specific"]) >= threshold else "sector"


def find_events(win: pd.DataFrame, news: list[dict], keywords: list[str], threshold: float = 2.5,
                limit: int = 12, per_event: int = 4) -> list[dict]:
    """Sedute estreme, in assoluto o rispetto al Nasdaq, con le news dello stesso giorno."""
    by_day: dict[pd.Timestamp, list[dict]] = {}
    for item in news:
        day = session_for(item, win.index)
        if day is not None:
            by_day.setdefault(day, []).append(item)
    hits = win.iloc[1:]
    size = hits[["z_ret", "z_abnormal"]].abs().max(axis=1)
    hits = hits.loc[size[size >= threshold].nlargest(limit).index].sort_index()
    words = [k.lower() for k in keywords]

    events = []
    for day, row in hits.iterrows():
        cause = driver(row, threshold)

        def rank(n: dict) -> tuple:
            named = any(w in n["title"].lower() for w in words)
            on_topic = n["category"] == "market" if cause == "market" else named
            return not n["curated"], not on_topic, not MOVE_WORDS.search(n["title"]), n["category"] != cause

        events.append({
            "date": day, "driver": cause, "news": sorted(by_day.get(day, []), key=rank)[:per_event],
            **{k: row[k] for k in ("close", "ret", "ret_market", "ret_sector", "abnormal", "specific",
                                   "z_ret", "z_abnormal", "z_specific", "rel_volume")},
        })
    return events
