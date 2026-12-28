# Analisi di un titolo Nasdaq

Scarica le quotazioni degli ultimi 6 mesi e le news dello stesso periodo (azienda, settore, mercato),
individua le sedute estreme e genera un report HTML autonomo. L'esempio è Palo Alto Networks (PANW):
[`output/PANW/report.html`](output/PANW/report.html).

## Uso

```bash
cd StockAnalysis
pip install -r requirements.txt
python -m stock_analysis PANW                    # ultimi 6 mesi da oggi
python -m stock_analysis PANW --end 2026-12-24   # periodo dell'esempio
python -m pytest
```

Altre opzioni: `--months`, `--threshold` (soglia |z|, 2,5 se omessa), `--out`.
In `output/<TICKER>/` trovi `report.html`, `prices.csv` e `news.json`.

## Un altro titolo

`python -m stock_analysis MSFT` funziona subito, con l'ETF tecnologico XLK come settore. Per risultati
migliori crea `config/<TICKER>.json` sul modello di `config/PANW.json`:

- `name`: nome dell'azienda, usato per cercare le news
- `sector`: simbolo ed etichetta dell'ETF di settore
- `queries`: ricerche per `company`, `sector` e `market`
- `news`: eventi scelti a mano con riassunto. `after_close: true` li assegna alla seduta successiva

## Fonti

- **Quotazioni:** Yahoo Finance, poi Nasdaq, poi Stooq se le precedenti non rispondono. Se falliscono
  tutte il programma si ferma: non usa mai dati simulati.
- **News:** Google News RSS, un mese alla volta, più gli eventi scelti a mano nella configurazione.
- **Rete:** servono `query1.finance.yahoo.com`, `api.nasdaq.com`, `stooq.com` e `news.google.com`.

## Metodo

- Rendimenti su prezzi rettificati; SMA e RSI usano 100 giorni di storico in più.
- Una seduta è estrema se il rendimento, totale o non spiegato dal Nasdaq, ha uno z-score robusto
  (mediana e MAD) oltre la soglia.
- Ogni seduta estrema è attribuita al livello più ampio che la spiega: mercato, settore o titolo.

- I pattern (giorno della settimana, memoria dei rendimenti, oscillazioni) sono confrontati con 5.000
  rimescolamenti casuali e con i 5 anni precedenti.

## Limiti

- News e movimento nello stesso giorno non dimostrano un rapporto di causa.
- Google News di solito indica solo il giorno, restituisce al massimo 100 titoli per ricerca e include
  articoli poco rilevanti.
- Il titolo può pesare nel proprio ETF di settore, quindi l'effetto settore è un po' sovrastimato.
- Il report descrive il passato e non è una raccomandazione di investimento.
