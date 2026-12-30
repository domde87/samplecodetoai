# IOC CSIRT Italia e iOS Exploit Tracker, con EDL per Palo Alto

Mostra gli IOC pubblicati da CSIRT Italia e da iOS Exploit Delivery Tracker (valore, tipologia, data, nome
dell'allerta) e li espone come External Dynamic List per i firewall Palo Alto.

Richiede Python 3.9 o successivo, senza altre dipendenze.

```bash
python3 csirt_ioc.py serve          # http://127.0.0.1:8080
```

All'avvio scarica i feed (circa 30 secondi la prima volta), poi li aggiorna ogni
60 minuti (`--refresh`). Dalla pagina si cercano e filtrano gli IOC, si esportano
in CSV e si genera l'indirizzo della EDL con i relativi comandi PAN-OS.

## Sorgenti e limiti

### CSIRT Italia

I dati arrivano dal [feed MISP pubblico](https://www.acn.gov.it/portale/csirt-italia/misp)
di CSIRT Italia, `https://www.csirt.gov.it/feed-misp/`.

- **Il feed contiene solo gli eventi più recenti**: 200 a dicembre 2026, circa sei
  settimane. Il tool conserva in `iocs.db` quelli che escono dal feed, quindi lo
  storico cresce da quando lo si avvia. Gli eventi ritirati vengono rimossi.
- Gli IOC allegati in CSV ai vecchi avvisi del portale ACN non sono inclusi.

### iOS Exploit Delivery Tracker

Host, hash e siti legati ai kit di exploit iOS (Coruna, DarkSword, GhostWave), dai
CSV di [netsec-it/ios-exploit-delivery-tracker](https://github.com/netsec-it/ios-exploit-delivery-tracker),
licenza [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), qui rielaborati.

La fonte avverte di non importare tutto in una blocklist. Il tool quindi importa
tutto per la consultazione, ma tratta le voci in modo diverso:

| Voci | Nelle EDL |
|---|---|
| Distribuzione exploit e C2 (`detection=yes`) | Sì |
| Ruolo non accertato, pannelli operatore, infrastruttura storica | Solo con `ids=0` |
| Siti colpiti (aziende vittima) e servizi legittimi | Mai |

- Una voce ancora elencata dalla fonte vale come aggiornata oggi per l'opzione
  `days`. Quando la fonte la rimuove, sparisce anche dalle EDL.
- Molte voci non hanno una data: nella tabella compare "n.d.".
- `relationships.csv` non è importato: sono piste che la fonte stessa segna da verificare.
- Per disattivare questa sorgente: `--ios-source ''` prima del comando.

## Errore CERTIFICATE_VERIFY_FAILED

Python non riconosce la CA del certificato ricevuto. La causa tipica è un firewall o
proxy aziendale che ispeziona il traffico TLS. Il tool usa già l'archivio certificati
di Windows e macOS quando può; se non basta:

```bash
python3 -m pip install truststore                  # usa i certificati del sistema
python3 csirt_ioc.py --ca-file azienda.pem serve   # oppure indica la CA aziendale (PEM)
```

Su macOS, con Python scaricato da python.org, eseguire anche
`Install Certificates.command` nella cartella di Python in Applicazioni.

## Configurare il firewall

Il firewall deve raggiungere il server, quindi va messo in ascolto sulla rete,
preferibilmente con TLS e credenziali:

```bash
CSIRT_IOC_AUTH='utente:password' python3 csirt_ioc.py serve \
  --host 0.0.0.0 --port 8443 --cert server.pem --key server.key
```

Senza `--cert` traffico e credenziali viaggiano in chiaro. Per autenticarsi a una
EDL, PAN-OS richiede HTTPS e un Certificate Profile. In alternativa, limitare
l'accesso alla porta agli indirizzi dei firewall.

In **Objects > External Dynamic Lists** creare una lista per tipo:

| Tipo PAN-OS | Indirizzo | Dove si usa |
|---|---|---|
| IP List | `/edl/ip.txt` | Origine o destinazione in una Security policy |
| Domain List | `/edl/domain.txt` | Profilo Anti-Spyware, DNS Policies |
| URL List | `/edl/url.txt` | Profilo URL Filtering o URL Category |

Le opzioni stanno nel percorso, in qualsiasi ordine:
`/edl/days=90/exclude=TOR,Proxy/ip.txt`

| Opzione | Effetto |
|---|---|
| `source=csirt` o `source=ios` | Una sola fonte (default: tutte) |
| `days=N` | Solo allerte pubblicate o aggiornate negli ultimi N giorni |
| `max=N` | Al massimo N voci, le più recenti |
| `q=testo` | Solo IOC che contengono il testo nel valore, nome o nota |
| `exclude=a,b` | Scarta le allerte con queste parole nel nome |
| `ids=0` | Include anche gli IOC non marcati per il blocco (`to_ids`) |
| `domains=1` | Solo `url`: aggiunge anche i domini |

Prima di mettere le liste in blocco:

- **Provarle in modalità alert.** A dicembre 2026 tutti gli IP del feed CSIRT vengono
  dalle allerte "AI Attacks" (proxy aperti, nodi Tor, piattaforme AI): liste molto
  ampie che possono dare falsi positivi.
- Nella Domain List lasciare disattivata l'opzione di espansione ai sottodomini: alcune
  voci stanno su servizi condivisi (pages.dev, sslip.io, bucket cloud).
- Confrontare il numero di voci con la capacità EDL del proprio modello.
- Senza decrittazione TLS il firewall vede solo l'host, quindi le voci URL con un
  percorso non hanno effetto sul traffico HTTPS.
- Le EDL non supportano gli hash: usare l'esportazione CSV per EDR o antivirus.

## Protezioni

- IP privati o riservati, reti enormi e URL con caratteri jolly non entrano nelle EDL.
- Le voci in `allowlist.txt` non entrano mai nelle EDL.
- Se il feed non risponde o è vuoto restano validi i dati precedenti. Prima della
  prima sincronizzazione le EDL rispondono 503 invece di una lista vuota.

## Senza server

Per pubblicare le liste su un web server esistente, ad esempio da cron:

```bash
python3 csirt_ioc.py sync && python3 csirt_ioc.py edl ip --days 90 -o /var/www/html/ip.txt
```

## Test

```bash
python3 -m unittest discover -s tests
```
