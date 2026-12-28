"""Report HTML autonomo (nessuna risorsa esterna)."""
from __future__ import annotations

import json
from html import escape
from pathlib import Path

import pandas as pd

from .news import CATEGORIES

TEMPLATE = Path(__file__).with_name("template.html")
DAYS = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì"]
MONTHS = "gen feb mar apr mag giu lug ago set ott nov dic".split()


def num(x: float, d: int = 2) -> str:
    if pd.isna(x):
        return "n.d."
    return f"{x:,.{d}f}".translate(str.maketrans(",.", ".,")).replace("-", "−")


def pct(x: float, d: int = 1, sign: bool = True) -> str:
    if pd.isna(x):
        return "n.d."
    x = round(100 * x, d) + 0.0  # + 0.0 elimina lo zero negativo
    return ("+" if sign and x > 0 else "") + num(x, d) + "%"


def day(d) -> str:
    d = pd.Timestamp(d)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


DRIVERS = {
    "company": "Movimento del titolo: né il Nasdaq né il settore bastano a spiegarlo",
    "sector": "Movimento di settore: va oltre il Nasdaq e il settore lo spiega in gran parte",
    "market": "Movimento di mercato: il Nasdaq lo spiega in gran parte",
}


def link(item: dict) -> str:
    title, url = escape(item["title"]), item["url"]
    return f'<a href="{escape(url)}" rel="noopener">{title}</a>' if url.startswith("https://") else title


def table(head: list[str], rows: list[list[str]], text_cols: int = 1) -> str:
    def cells(tag, row):
        return "".join(f'<{tag}{"" if i < text_cols else " class=n"}>{c}</{tag}>' for i, c in enumerate(row))
    return ("<div class=scroll><table><thead><tr>" + cells("th", head) + "</tr></thead><tbody>"
            + "".join(f"<tr>{cells('td', r)}</tr>" for r in rows) + "</tbody></table></div>")


def more(points: float) -> str:
    return f"{num(abs(points), 1)} punti percentuali in {'più' if points >= 0 else 'meno'}"


def overview(ticker: str, cfg: dict, s: dict) -> str:
    gap = 100 * (s["ret"] - s["ret_market"])
    gap_s = 100 * (s["ret"] - s["ret_sector"])
    trend = ("sopra entrambe le medie mobili (20 e 50 sedute)" if s["last_close"] > max(s["sma20"], s["sma50"])
             else "sotto entrambe le medie mobili (20 e 50 sedute)" if s["last_close"] < min(s["sma20"], s["sma50"])
             else "tra le medie mobili a 20 e 50 sedute")
    zone = ("sopra 70, zona di ipercomprato" if s["rsi"] > 70 else
            "sotto 30, zona di ipervenduto" if s["rsi"] < 30 else "in zona neutra")
    return (f"<p>Tra il {day(s['first_date'])} e il {day(s['last_date'])} {escape(ticker)} è passato da "
            f"{num(s['first_close'])} a {num(s['last_close'])} dollari ({pct(s['ret'])}). Sono "
            f"{more(gap)} rispetto al {escape(cfg['market']['label'])} e {more(gap_s)} rispetto al settore, "
            f"{escape(cfg['sector']['label'])}.</p><p>L'ultima chiusura è {trend}. "
            f"L'RSI a 14 sedute vale {num(s['rsi'], 0)}, {zone}. Il Nasdaq spiega il {pct(s['r2'], 0, False)} "
            f"della varianza giornaliera del titolo, il settore il {pct(s['r2_sector'], 0, False)}.</p>")


def tiles(s: dict) -> str:
    data = [
        ("Rendimento nel periodo", pct(s["ret"]), f"Nasdaq {pct(s['ret_market'])}, settore {pct(s['ret_sector'])}"),
        ("Volatilità annualizzata", pct(s["vol"], 0, False), f"Nasdaq {pct(s['vol_market'], 0, False)}"),
        ("Calo massimo", pct(s["drawdown"]), f"{day(s['dd_peak'])} – {day(s['dd_trough'])}"),
        ("Beta sul Nasdaq", num(s["beta"]), f"sul settore {num(s['beta_sector'])}"),
        ("Chiusura massima", num(s["high"]), day(s["high_date"])),
        ("Chiusura minima", num(s["low"]), day(s["low_date"])),
    ]
    return "".join(f"<div class=tile><span>{a}</span><b>{b}</b><small>{c}</small></div>" for a, b, c in data)


def event_block(events: list[dict]) -> str:
    out = []
    for i, e in enumerate(events, 1):
        news = "".join(f"<li><span class=tag>{CATEGORIES[n['category']]}</span> {link(n)}"
                       + (f"<br><small>{escape(n['summary'])}</small>" if n.get("summary") else "") + "</li>"
                       for n in e["news"]) or "<li>Nessuna news trovata per questa seduta.</li>"
        out.append(
            f"<article><h3>{i}. {day(e['date'])}: {pct(e['ret'])}</h3>"
            f"<p class=meta>Nasdaq {pct(e['ret_market'])} · settore {pct(e['ret_sector'])} · "
            f"non spiegato dal Nasdaq {pct(e['abnormal'])}, dal settore {pct(e['specific'])} · "
            f"volume {num(e['rel_volume'], 1)}× la media</p><p>{DRIVERS[e['driver']]}.</p><ul>{news}</ul></article>")
    return "".join(out) or "<p>Nessuna giornata supera la soglia.</p>"


def pattern_block(ticker: str, p: dict) -> str:
    name, now = DAYS[p["best"]], p["now"][p["best"]]
    rows = [[DAYS[i].capitalize(), str(a["n"]), pct(a["mean"], 2), pct(a["median"], 2), pct(a["up"], 0, False),
             pct(a["compound"]), pct(b["mean"], 2), pct(b["up"], 0, False)]
            for i, (a, b) in enumerate(zip(p["now"], p["past"]))]
    luck = ("un risultato difficile da attribuire al caso" if p["p_family"] < .05 else
            "quindi sui soli dati del periodo può essere un caso")
    out = [
        f"<h3>Il giorno più anomalo è il {name}</h3>",
        f"<p>Il {name} {escape(ticker)} ha reso in media {pct(now['mean'], 2)} e ha chiuso in rialzo nel "
        f"{pct(now['up'], 0, False)} dei casi ({now['n']} sedute). Componendo i rendimenti di quei soli giorni si ottiene "
        f"{pct(now['compound'])}; tutti gli altri insieme danno {pct(p['others'])}. Senza i tre {name} più estremi "
        f"la media scende a {pct(p['without_top3'], 2)}. In media {pct(p['gap'], 2)} arriva già all'apertura e "
        f"{pct(p['session'], 2)} durante la seduta.</p>",
        table(["Giorno", "Sedute", "Media", "Mediana", "In rialzo", "Composto", "Media prima", "In rialzo prima"], rows),
        f"<p><small>«Prima» indica le sedute dal {day(p['past_start'])} all'inizio del periodo.</small></p>",
        f"<p><b>Quanto è solido.</b> Rimescolando a caso i rendimenti, uno scarto così forte in uno qualsiasi dei "
        f"{p['tests']} test provati compare nel {pct(p['p_family'], 0, False)} delle simulazioni: {luck}.",
    ]
    if sum(b["n"] for b in p["past"]) >= 250:
        same = [y for y, d in p["past_years"].items() if d * (now["mean"] - p["now_mean"]) > 0]
        out.append(f" Negli anni precedenti lo stesso scarto ha statistica t {num(p['past_t'], 1)} (di solito serve "
                   f"almeno 2) e ha lo stesso segno in {len(same)} anni solari su {len(p['past_years'])}, "
                   "contando anche quelli parziali.")
    out.append("</p><h3>Oscillazioni ampie</h3>")
    moves = [[f"{day(a[0])} – {day(b[0])}", num(a[1]), num(b[1]), pct(b[1] / a[1] - 1)]
             for a, b in zip(p["swings"], p["swings"][1:])]
    if moves:
        out.append(f"<p>Movimenti di almeno il 15% tra un punto di svolta e l'altro, l'ultimo ancora aperto.</p>"
                   + table(["Periodo", "Da ($)", "A ($)", "Variazione"], moves) +
                   f"<p>Con gli stessi rendimenti in ordine casuale, almeno altrettante svolte compaiono nel "
                   f"{pct(p['p_swings'], 0, False)} dei casi.</p>")
    else:
        out.append("<p>Nessun movimento di almeno il 15%.</p>")
    memory = "" if p["lag_z"] < 2.9 else f" L'eccezione è il ritardo di {p['max_lag']} sedute."
    out.append("<h3>Inerzia e cicli brevi</h3><p>Per ritardi da 1 a 10 sedute, il rendimento di un giorno "
               f"{'non aiuta' if not memory else 'in genere non aiuta'} a prevedere quelli successivi.{memory}</p>")
    return "".join(out)


def news_block(items: list[dict]) -> str:
    parts = []
    for key, label in CATEGORIES.items():
        group = [n for n in items if n["category"] == key]
        main = [n for n in group if n["curated"]]
        rest = [n for n in group if not n["curated"]]
        parts.append(f"<h3>{label}</h3>")
        if main:
            parts.append("<ul>" + "".join(
                f"<li><time>{day(n['date'])}</time> {link(n)}<br><small>{escape(n.get('summary', ''))}</small></li>"
                for n in main) + "</ul>")
        if rest:
            parts.append(f"<details><summary>Altre {len(rest)} notizie da Google News</summary><ul>" + "".join(
                f"<li><time>{day(n['date'])}</time> {link(n)} <small>{escape(n['source'])}</small></li>"
                for n in rest) + "</ul></details>")
        if not group:
            parts.append("<p>Nessuna news.</p>")
    return "".join(parts)


def render(ticker, cfg, win, stats, found, events, items, sources, failures, threshold) -> str:
    def col(name, base=False):
        s = win[name] / win[name].iloc[0] * 100 if base else win[name]
        return [None if pd.isna(v) else round(float(v), 3) for v in s]

    marks = [{"i": int(win.index.get_loc(e["date"])), "n": n} for n, e in enumerate(events, 1)]
    data = {
        "dates": [d.strftime("%Y-%m-%d") for d in win.index], "marks": marks,
        "labels": {"stock": ticker, "market": cfg["market"]["label"], "sector": cfg["sector"]["label"]},
        "close": col("close"), "sma20": col("sma20"), "sma50": col("sma50"), "rsi": col("rsi"),
        "volume": col("volume"), "bStock": col("stock_adj", True), "bMarket": col("market", True),
        "bSector": col("sector", True),
    }
    rows = [[day(d), num(r["close"]), pct(r["ret"], 2), num(r["volume"] / 1e6, 1), num(r["sma20"]), num(r["sma50"]),
             num(r["rsi"], 0), num(100 * r["market"] / win["market"].iloc[0], 1),
             num(100 * r["sector"] / win["sector"].iloc[0], 1)] for d, r in win.iloc[::-1].iterrows()]
    src = "; ".join(f"{escape(k)}: {escape(v)}" for k, v in sources.items())
    note = (f" {failures} richieste a Google News non sono riuscite, quindi l'elenco automatico è incompleto."
            if failures else "")
    values = {
        "TITLE": f"{escape(cfg['name'])} ({escape(ticker)})",
        "SUB": f"{day(stats['first_date'])} – {day(stats['last_date'])}, {stats['sessions']} sedute",
        "OVERVIEW": overview(ticker, cfg, stats), "TILES": tiles(stats), "EVENTS": event_block(events),
        "PATTERNS": pattern_block(ticker, found),
        "NEWS": news_block(items), "THRESHOLD": num(threshold, 1), "SOURCES": src + "." + note,
        "TABLE": table(["Data", "Chiusura ($)", "Var.", "Volume (mln)", "SMA20", "SMA50", "RSI", "Nasdaq (base 100)",
                        "Settore (base 100)"], rows),
        "DATA": json.dumps(data).replace("<", "\\u003c"),
    }
    html = TEMPLATE.read_text("utf-8")
    # Una sola passata: il testo delle news non può essere scambiato per un segnaposto.
    head, *chunks = html.split("{{")
    return head + "".join(values[k] + tail for k, tail in (c.split("}}", 1) for c in chunks))
