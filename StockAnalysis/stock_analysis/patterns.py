"""Pattern ricorrenti: giorno della settimana, memoria dei rendimenti, oscillazioni.

Ogni candidato è confrontato con gli stessi rendimenti rimescolati a caso: chi prova molti
pattern su poche sedute ne trova sempre qualcuno.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

LAGS = range(1, 11)
SWING = 0.15


def swings(close: pd.Series, threshold: float = SWING) -> list[tuple]:
    """Punti di svolta (data, prezzo) tra movimenti di almeno `threshold`; l'ultimo è provvisorio."""
    values = close.to_numpy()
    pivots, hi, lo, up = [], 0, 0, None
    for i, v in enumerate(values):
        if v > values[hi]:
            hi = i
        if v < values[lo]:
            lo = i
        if up is not False and v <= values[hi] * (1 - threshold):
            pivots.append(hi)
            up, lo = False, i
        elif up is not True and v >= values[lo] * (1 + threshold):
            pivots.append(lo)
            up, hi = True, i
    if up is not None:
        pivots.append(hi if up else lo)
    return [(close.index[i], float(values[i])) for i in pivots]


def _scores(r: np.ndarray, weekday: np.ndarray) -> np.ndarray:
    """z-score di 5 giorni della settimana e 10 autocorrelazioni."""
    z, n = (r - r.mean()) / r.std(), len(r)
    days = [z[weekday == d].sum() / np.sqrt((weekday == d).sum() * (1 - (weekday == d).mean())) for d in range(5)]
    lags = [(z[k:] * z[:-k]).sum() / np.sqrt(n - k) for k in LAGS]
    return np.array(days + lags)


def analyse(stock: pd.DataFrame, start: pd.Timestamp, trials: int = 5000) -> dict:
    """`stock` contiene anche gli anni precedenti a `start`, usati come controprova."""
    price = stock["adj_close"]
    ret = price.pct_change().dropna()
    now, past = ret.loc[start:].iloc[1:], ret.loc[:start].iloc[:-1]
    wd = now.index.dayofweek.to_numpy()
    r = now.to_numpy()
    rng = np.random.default_rng(0)

    observed = _scores(r, wd)
    best = int(np.nanargmax(np.abs(observed[:5])))
    turns = swings(price.loc[start:])
    day_hits = family_hits = swing_hits = 0
    for _ in range(trials):
        s = rng.permutation(r)
        fake = np.abs(_scores(s, wd))
        day_hits += fake[best] >= abs(observed[best])
        family_hits += np.nanmax(fake) >= abs(observed[best])
        swing_hits += len(swings(pd.Series(np.cumprod(np.r_[1, 1 + s])))) >= len(turns)

    def by_day(x: pd.Series) -> list[dict]:
        groups = [x[x.index.dayofweek == d] for d in range(5)]
        return [{"n": len(g), "mean": g.mean(), "median": g.median(), "up": (g > 0).mean(),
                 "compound": (1 + g).prod() - 1} for g in groups]

    target = now[wd == best]
    past_days = past.index.dayofweek == best
    a, b = past[past_days], past[~past_days]
    full = stock.loc[now.index]
    gap = full["open"] / stock["close"].shift().loc[now.index] - 1
    session = full["close"] / full["open"] - 1
    years = past.groupby(past.index.year)
    return {
        "best": best, "now_mean": float(r.mean()), "now": by_day(now), "past": by_day(past), "past_start": past.index[0],
        "p_day": (day_hits + 1) / (trials + 1), "p_family": (family_hits + 1) / (trials + 1),
        "tests": len(observed), "trials": trials,
        "others": float((1 + now[wd != best]).prod() - 1),
        "without_top3": float(target.drop(target.abs().nlargest(3).index).mean()),
        "gap": float(gap[wd == best].mean()), "session": float(session[wd == best].mean()),
        "past_t": float((a.mean() - b.mean()) / np.sqrt(a.var() / len(a) + b.var() / len(b))),
        "past_years": {int(y): float(g[g.index.dayofweek == best].mean() - g[g.index.dayofweek != best].mean())
                       for y, g in years},
        "max_lag": max(LAGS, key=lambda k: abs(observed[4 + k])),
        "lag_z": float(np.abs(observed[5:]).max()),
        "swings": turns, "p_swings": (swing_hits + 1) / (trials + 1),
    }
