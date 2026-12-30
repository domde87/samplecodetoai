#!/usr/bin/env python3
"""Visualizzatore di IOC con generazione di EDL per Palo Alto.

Sorgenti: feed MISP pubblico di CSIRT Italia (ACN) e iOS Exploit Delivery Tracker
(netsec-it, CC BY 4.0). Solo libreria standard.

    python3 csirt_ioc.py sync
    python3 csirt_ioc.py serve
    python3 csirt_ioc.py edl ip -o ip.txt
"""
import argparse
import base64
import csv
import hmac
import io
import ipaddress
import json
import os
import re
import sqlite3
import ssl
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit
from urllib.error import URLError
from urllib.request import Request, urlopen

BASE = Path(__file__).resolve().parent
DEFAULT_SOURCE = "https://www.csirt.gov.it/feed-misp/"
IOS_SOURCE = "https://raw.githubusercontent.com/netsec-it/ios-exploit-delivery-tracker/main/data/"
SOURCES = {"csirt": "CSIRT Italia", "ios": "iOS Exploit Delivery Tracker"}
MAX_BYTES = 100 * 1024 * 1024
EDL_KINDS = ("ip", "domain", "url")
PAGE_SIZE = 100

UUID_RE = re.compile(r"^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
LABEL_RE = re.compile(r"^(?!-)[a-z0-9_-]{1,63}(?<!-)$")
HASHES = {
    "md5", "sha1", "sha224", "sha256", "sha384", "sha512", "sha512/224",
    "sha512/256", "sha3-224", "sha3-256", "sha3-384", "sha3-512", "ssdeep",
    "imphash", "tlsh", "authentihash", "pehash", "impfuzzy", "vhash", "cdhash",
}
# Attributi MISP di contesto: non sono indicatori, salvo flag to_ids esplicito.
CONTEXT = {
    "comment", "text", "link", "other", "attachment", "datetime", "float",
    "size-in-bytes", "counter", "boolean", "hex", "port", "mime-type",
    "threat-actor", "campaign-name", "vulnerability", "weakness", "cpe",
}


# --------------------------------------------------------------------------
# Normalizzazione
# --------------------------------------------------------------------------
def refang(value):
    value = value.strip()
    value = re.sub(r"^hxxp", "http", value, flags=re.I)
    return value.replace("[.]", ".").replace("(.)", ".").replace("[:]", ":")


def explode(misp_type, value):
    """Attributo MISP -> lista di (tipologia, valore, nota).

    I tipi composti (domain|ip, ip-dst|port, filename|sha256) vengono separati.
    """
    t, v = misp_type.lower(), value.strip()
    if not v:
        return []
    left, sep, right = v.rpartition("|")
    if t in ("ip-src|port", "ip-dst|port"):
        return [("ip", refang(left), f"porta {right}")] if sep else [("ip", refang(v), "")]
    if t == "domain|ip" and sep:
        return [("domain", refang(left).lower(), f"IP {right}"),
                ("ip", refang(right), f"dominio {left}")]
    if t == "hostname|port" and sep:
        return [("domain", refang(left).lower(), f"porta {right}")]
    if t == "malware-sample" and sep:
        return [("md5", right.lower(), left)]
    if t.startswith("filename|"):
        return [(t.split("|", 1)[1], right, left)] if sep else [("filename", v, "")]
    if t in ("ip-src", "ip-dst"):
        return [("ip", refang(v), "")]
    if t in ("domain", "hostname"):
        return [("domain", refang(v).lower(), "")]
    if t in ("url", "uri"):
        return [("url", refang(v), "")]
    if t in ("email", "email-src", "email-dst", "email-reply-to"):
        return [("email", refang(v).lower(), "")]
    return [(t, v, "")]


def parse_event(uuid, doc):
    """Evento MISP -> (nome, data, [(tipologia, valore, to_ids, nota)])."""
    ev = doc.get("Event", doc)
    attrs = list(ev.get("Attribute") or [])
    for obj in ev.get("Object") or []:
        if not obj.get("deleted"):
            attrs += obj.get("Attribute") or []
    rows = {}
    for a in attrs:
        to_ids = a.get("to_ids") in (True, 1, "1")
        misp_type = str(a.get("type") or "").lower()
        if a.get("deleted") or not misp_type or (misp_type in CONTEXT and not to_ids):
            continue
        for kind, value, note in explode(misp_type, str(a.get("value") or "")):
            note = "; ".join(x for x in (note, str(a.get("comment") or "").strip()) if x)
            old = rows.get((kind, value))
            if old:
                to_ids, note = to_ids or old[0], old[1] or note
            rows[kind, value] = (to_ids, note)
    out = [(k, v, int(ids), note) for (k, v), (ids, note) in rows.items()]
    return str(ev.get("info") or uuid), str(ev.get("date") or ""), out


# --------------------------------------------------------------------------
# Database e sincronizzazione
# --------------------------------------------------------------------------
def connect(path):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS events(
            uuid TEXT PRIMARY KEY, name TEXT, date TEXT, timestamp TEXT, updated TEXT);
        CREATE TABLE IF NOT EXISTS iocs(
            event TEXT, type TEXT, value TEXT, to_ids INTEGER, note TEXT,
            PRIMARY KEY(event, type, value));
        CREATE INDEX IF NOT EXISTS iocs_type ON iocs(type);
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
    """)
    if "source" not in {r["name"] for r in db.execute("PRAGMA table_info(events)")}:
        try:
            db.execute("ALTER TABLE events ADD COLUMN source TEXT NOT NULL DEFAULT 'csirt'")
        except sqlite3.OperationalError as e:  # aggiunta nel frattempo da un altro thread
            if "duplicate column" not in str(e):
                raise
    return db


def get_meta(db, key):
    row = db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(db, key, value):
    db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, value))


CA_HELP = """certificato del feed non verificabile.
  - Se la rete ispeziona il traffico TLS (firewall o proxy aziendale), indicare la CA
    aziendale in formato PEM: --ca-file azienda.pem prima del comando (sync, serve)
  - Altrimenti: python3 -m pip install truststore
  - Su macOS con Python di python.org: eseguire Install Certificates.command"""


def tls_context(ca_file=None):
    """Contesto TLS che usa l'archivio certificati del sistema operativo, se possibile.

    truststore delega la verifica a Windows/macOS, dove di solito è già installata
    la CA aziendale; pip ne include una copia. La verifica non viene mai disattivata.
    """
    if ca_file:
        ctx = ssl.create_default_context()
        ctx.load_verify_locations(ca_file)  # si aggiunge alle CA predefinite
        return ctx
    try:
        try:
            import truststore
        except ImportError:
            from pip._vendor import truststore
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except Exception:  # assente o non supportato da questa versione di Python
        return ssl.create_default_context()


TLS = {"ca_file": None}


def read_source(source, name):
    """Legge un file JSON del feed."""
    return json.loads(read_bytes(source, name))


def read_bytes(source, name):
    """Legge un file da URL http(s) o da una cartella locale."""
    if source.startswith(("http://", "https://")):
        req = Request(source.rstrip("/") + "/" + name,
                      headers={"User-Agent": "csirt-ioc-viewer/1.0"})
        try:
            with urlopen(req, timeout=60, context=tls_context(TLS["ca_file"])) as r:
                data = r.read(MAX_BYTES + 1)
        except URLError as e:
            if isinstance(e.reason, ssl.SSLCertVerificationError):
                raise RuntimeError(f"{CA_HELP}\n  Dettaglio: {e.reason}") from e
            raise
        if len(data) > MAX_BYTES:
            raise ValueError(f"{name}: file troppo grande")
    else:
        data = (Path(source) / name).read_bytes()
    return data


SYNC_LOCK = threading.Lock()


def meta_key(key, source):
    return key if source == "csirt" else f"{key}_{source}"


def sync(db_path, source, log=print, kind="csirt"):
    """Aggiorna una sorgente. Solleva se non è leggibile, conservando i dati esistenti."""
    if not SYNC_LOCK.acquire(blocking=False):
        raise RuntimeError("sincronizzazione già in corso")
    try:
        with closing(connect(db_path)) as db:
            try:
                result = {"csirt": _sync, "ios": _sync_ios}[kind](db, source, log)
                set_meta(db, meta_key("last_sync", kind),
                         time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
                log(f"{SOURCES[kind]}: {result}")
                set_meta(db, meta_key("last_error", kind),
                         f"{result['errors']} eventi non scaricati" if result["errors"] else "")
                return result
            except Exception as e:
                db.rollback()
                set_meta(db, meta_key("last_error", kind), f"{type(e).__name__}: {e}")
                raise
            finally:
                db.commit()
    finally:
        SYNC_LOCK.release()


def sync_all(cfg, log=print):
    """Aggiorna tutte le sorgenti: un errore su una non blocca le altre."""
    done, failed = {}, {}
    for kind, src in (("csirt", cfg.source), ("ios", cfg.ios_source)):
        if not src:
            continue
        try:
            done[kind] = sync(cfg.db, src, log, kind)
        except Exception as e:
            failed[kind] = str(e)
    return done, failed


def _sync(db, source, log):
    manifest = read_source(source, "manifest.json")
    # Un manifest vuoto o anomalo non deve svuotare le EDL sui firewall.
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError("manifest vuoto o non valido: dati esistenti conservati")
    # Gli UUID finiscono in URL e percorsi: si accettano solo quelli ben formati.
    remote = {u: str((m or {}).get("timestamp", "")) for u, m in manifest.items()
              if UUID_RE.match(u)}
    if not remote:
        raise ValueError("nessun evento valido nel manifest: dati esistenti conservati")
    local = {r["uuid"]: r["timestamp"] for r in db.execute(
        "SELECT uuid,timestamp FROM events WHERE source='csirt'")}
    todo = [u for u, ts in remote.items() if u not in local or not ts or local[u] != ts]
    # Il feed espone solo gli eventi più recenti (200 a fine 2026). Un evento sparito
    # più vecchio della finestra è solo uscito dal feed e resta in archivio; uno che
    # dovrebbe ancora esserci è stato ritirato da CSIRT Italia e va rimosso.
    oldest = min(int(ts or 0) for ts in remote.values())
    gone = [u for u, ts in local.items() if u not in remote and int(ts or 0) > oldest]

    def fetch(uuid):
        try:
            return uuid, parse_event(uuid, read_source(source, uuid + ".json")), None
        except Exception as e:  # un evento difettoso non deve bloccare gli altri
            return uuid, None, e

    errors = 0
    with ThreadPoolExecutor(4) as pool:
        for n, (uuid, parsed, err) in enumerate(pool.map(fetch, todo), 1):
            if err:
                errors += 1
                log(f"  evento {uuid} saltato: {err}")
                continue
            name, day, rows = parsed
            day = day or str((manifest[uuid] or {}).get("date", ""))
            db.execute("DELETE FROM iocs WHERE event=?", (uuid,))
            ts = int(remote[uuid] or 0)
            updated = time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else day
            db.execute("INSERT OR REPLACE INTO events VALUES(?,?,?,?,?,'csirt')",
                       (uuid, name, day, remote[uuid], max(day, updated)))
            db.executemany("INSERT INTO iocs VALUES(?,?,?,?,?)", [(uuid, *r) for r in rows])
            if n % 100 == 0:
                db.commit()
                log(f"  {n}/{len(todo)} eventi")
    for u in gone:
        db.execute("DELETE FROM iocs WHERE event=?", (u,))
        db.execute("DELETE FROM events WHERE uuid=?", (u,))
    if todo and errors == len(todo):
        raise RuntimeError(f"nessuno dei {errors} eventi da aggiornare è stato scaricato")
    return {"updated": len(todo) - errors, "removed": len(gone), "errors": errors,
            "iocs": count_iocs(db, "csirt")}


def count_iocs(db, source):
    return db.execute("SELECT count(*) FROM iocs i JOIN events e ON e.uuid=i.event"
                      " WHERE e.source=?", (source,)).fetchone()[0]


IOS_FILES = {  # file CSV -> colonna con il valore
    "delivery-hosts": "value", "hashes": "sha256", "historical-infrastructure": "value",
    "sites-confirmed": "hostname", "sites-observed": "hostname",
    "sites-reported": "hostname", "sites-historical": "hostname",
}
IOS_ROLES = {
    "exploit_delivery": "distribuzione exploit", "c2": "comando e controllo",
    "operator_panel": "pannelli operatore", "unclassified": "ruolo non accertato",
    "reported_indicator": "indicatori segnalati", "intermediate": "host intermedi",
    "supporting_service": "servizi di supporto", "legitimate_service": "servizi legittimi",
    "historical_infrastructure": "infrastruttura storica", "malicious_file": "file malevoli",
    "operator_panel_file": "file dei pannelli operatore", "rendered_dom": "pagine salvate",
    "affected_site": "siti colpiti confermati", "observed_site": "siti con script osservati",
    "reported_site": "siti segnalati", "historical_site": "osservazioni storiche",
}


def parse_ios(files):
    """CSV del tracker -> {(ruolo, data): {(tipologia, valore): (to_ids, nota)}}.

    to_ids segue la colonna 'detection' della fonte. Siti colpiti e servizi legittimi
    hanno una tipologia propria, così nessuna opzione può portarli in una EDL.
    """
    groups, hosts = {}, set()
    for name, column in IOS_FILES.items():
        for r in files[name]:
            value, role = (r[column] or "").strip(), r["role"]
            detect = r["detection"] == "yes"
            if name == "hashes":
                kind, value = "sha256", value.lower()
                if not re.fullmatch("[0-9a-f]{64}", value):
                    continue
            elif column == "hostname":
                kind, detect = "affected-site", False
                if value in hosts:  # già presente come host di distribuzione
                    continue
            else:
                kind = {"ipv4": "ip", "ipv6": "ip"}.get(r["type"], r["type"])
                if kind not in EDL_KINDS:
                    continue
                hosts.add(value)
                if role == "legitimate_service":
                    kind, detect = "legitimate-service", False
            if not value:
                continue
            note = "; ".join(x for x in (r.get("artifact"), r.get("organization"),
                                         r.get("organization_or_group"), r.get("evidence")) if x)
            rows = groups.setdefault((role, r.get("first_seen") or ""), {})
            old = rows.get((kind, value), (False, ""))
            rows[kind, value] = (detect or old[0], old[1] or note)
    return groups


def _sync_ios(db, source, log):
    def load(name):
        text = read_bytes(source, name + ".csv").decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        need = {IOS_FILES[name], "role", "detection"}
        if name in ("delivery-hosts", "historical-infrastructure"):
            need.add("type")
        if not rows or not need <= set(rows[0]):
            raise ValueError(f"{name}.csv vuoto o in formato inatteso: dati esistenti conservati")
        return name, rows

    with ThreadPoolExecutor(4) as pool:
        groups = parse_ios(dict(pool.map(load, IOS_FILES)))
    if not any(ids for rows in groups.values() for ids, _ in rows.values()):
        raise ValueError("nessun indicatore rilevabile: dati esistenti conservati")
    # La fonte pubblica lo stato attuale completo: si sostituisce tutto in una transazione.
    # Una voce ancora elencata vale come aggiornata oggi, una rimossa sparisce dalle EDL.
    today = time.strftime("%Y-%m-%d", time.gmtime())
    db.execute("DELETE FROM iocs WHERE event IN (SELECT uuid FROM events WHERE source='ios')")
    db.execute("DELETE FROM events WHERE source='ios'")
    for (role, day), rows in groups.items():
        key = f"ios:{role}:{day}"
        db.execute("INSERT INTO events VALUES(?,?,?,?,?,'ios')",
                   (key, "iOS Exploit Tracker: " + IOS_ROLES.get(role, role), day, "", today))
        db.executemany("INSERT INTO iocs VALUES(?,?,?,?,?)",
                       [(key, k, v, int(ids), note) for (k, v), (ids, note) in rows.items()])
    return {"errors": 0, "iocs": count_iocs(db, "ios")}


# --------------------------------------------------------------------------
# Ricerca
# --------------------------------------------------------------------------
def where(f):
    """Filtri comuni a tabella, CSV ed EDL -> (clausola SQL, parametri)."""
    sql, args = ["1=1"], []
    if f.get("type"):
        sql.append("i.type=?")
        args.append(f["type"])
    if f.get("source"):
        if f["source"] not in SOURCES:
            raise ValueError("fonte non valida: usare " + " o ".join(SOURCES))
        sql.append("e.source=?")
        args.append(f["source"])
    if f.get("q"):
        like = "%" + re.sub(r"([\\%_])", r"\\\1", f["q"]) + "%"
        sql.append(r"(i.value LIKE ? ESCAPE '\' OR e.name LIKE ? ESCAPE '\' OR i.note LIKE ? ESCAPE '\')")
        args += [like] * 3
    for key, op in (("from", ">="), ("to", "<=")):
        if f.get(key):
            sql.append(f"e.date{op}?")
            args.append(date.fromisoformat(f[key]).isoformat())
    if f.get("days"):
        days = int(f["days"])
        if not 1 <= days <= 36500:
            raise ValueError("days deve essere tra 1 e 36500")
        # Sull'aggiornamento, non sulla pubblicazione: le liste mantenute nel tempo
        # (es. nodi Tor) hanno data vecchia ma contenuto attuale.
        sql.append("e.updated>=?")
        args.append((date.today() - timedelta(days=days)).isoformat())
    if f.get("exclude"):
        for word in filter(None, (w.strip() for w in f["exclude"].split(","))):
            sql.append("instr(lower(e.name),lower(?))=0")
            args.append(word)
    if f.get("ids") == "1":
        sql.append("i.to_ids=1")
    return " AND ".join(sql), args


FROM = " FROM iocs i JOIN events e ON e.uuid=i.event WHERE "
SORTS = {"value": "i.value", "type": "i.type", "date": "e.date", "event": "e.name",
         "source": "e.source"}


def search(db, f, limit=None, offset=0):
    cond, args = where(f)
    order = SORTS.get(f.get("sort"), "e.date")
    direction = "ASC" if f.get("dir") == "asc" else "DESC"
    return db.execute(
        "SELECT i.value,i.type,e.date,e.name AS event,i.to_ids,i.note,e.updated,e.source" + FROM + cond
        + f" ORDER BY {order} {direction}, i.value LIMIT ? OFFSET ?",
        (*args, -1 if limit is None else limit, offset))


# --------------------------------------------------------------------------
# EDL Palo Alto
# --------------------------------------------------------------------------
NON_ROUTABLE = [ipaddress.ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
    "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15",
    "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/3",
    "::/16", "64:ff9b:1::/48", "100::/64", "2001::/23", "2001:db8::/32", "2002::/16",
    "3fff::/20", "fc00::/7", "fe80::/10", "ff00::/8")]


def edl_ip(value):
    """IP/CIDR pubblico, oppure None (privati, riservati e reti enormi esclusi)."""
    try:
        net = ipaddress.ip_network(value, strict=False)
    except ValueError:
        return None
    if net.prefixlen < (8 if net.version == 4 else 19):
        return None
    # Si controlla la sovrapposizione: 172.0.0.0/8 contiene la rete privata 172.16.0.0/12.
    if any(net.version == n.version and net.overlaps(n) for n in NON_ROUTABLE):
        return None
    return str(net[0]) if net.num_addresses == 1 else str(net)


def edl_domain(value):
    value = value.strip().rstrip(".").lower()
    try:
        value = value.encode("idna").decode() if not value.isascii() else value
    except UnicodeError:
        return None
    labels = value.split(".")
    if len(value) > 253 or len(labels) < 2 or labels[-1].isdigit():
        return None
    return value if all(LABEL_RE.match(x) for x in labels) else None


def edl_url(value):
    """URL nel formato PAN-OS: senza schema, host minuscolo, '/' finale se manca il path."""
    try:
        u = urlsplit(value if "://" in value else "//" + value)
        host, port = u.hostname or "", u.port
    except ValueError:
        return None
    try:
        addr = ipaddress.ip_address(host)
        host = edl_ip(host)
        if host and addr.version == 6:
            host = f"[{host}]"
    except ValueError:
        host = edl_domain(host)
    if not host:
        return None
    if port and port != {"http": 80, "https": 443}.get(u.scheme.lower()):
        host += f":{port}"
    out = host + (quote(u.path, safe="/%:@!$&'()*+,;=~^") or "/")
    if u.query:
        out += "?" + quote(u.query, safe="/%:@!$&'()*+,;=~?^")
    # '*' e '^' sono jolly in PAN-OS: allargherebbero il blocco. Massimo 255 caratteri.
    return None if len(out) > 255 or "*" in out or "^" in out else out


def load_allowlist(path):
    """-> (reti, domini). Un dominio copre anche i suoi sottodomini."""
    nets, domains = [], set()
    if path and Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            if not line:
                continue
            try:
                nets.append(ipaddress.ip_network(line, strict=False))
            except ValueError:
                d = edl_domain(line)
                if not d:
                    raise ValueError(f"allowlist: voce non valida: {line!r}")
                domains.add(d)
    return nets, domains


def allowed(kind, entry, allowlist):
    nets, domains = allowlist
    if kind == "url":
        entry = urlsplit("//" + entry).hostname
    try:
        net = ipaddress.ip_network(entry)
        return any(net.version == n.version and net.overlaps(n) for n in nets)
    except ValueError:
        labels = entry.split(".")
        return any(".".join(labels[i:]) in domains for i in range(len(labels)))


def build_edl(db, kind, opts, allowlist=((), ())):
    """-> (voci, scartati). Dalla più recente, così 'max' conserva le ultime."""
    if kind not in EDL_KINDS:
        raise ValueError(f"tipo EDL non valido: {kind}")
    limit = int(opts.get("max") or 0)
    if limit < 0:
        raise ValueError("max non può essere negativo")
    f = {k: opts.get(k) for k in ("q", "days", "exclude", "source")}
    f["ids"] = "0" if opts.get("ids") == "0" else "1"
    types = ["url", "domain"] if kind == "url" and opts.get("domains") == "1" else [kind]
    rows = [r for t in types for r in search(db, {**f, "type": t})]
    rows.sort(key=lambda r: r["updated"], reverse=True)
    fmt = {"ip": edl_ip, "domain": edl_domain, "url": edl_url}[kind]
    out, skipped = {}, set()
    for r in rows:
        entry = fmt(r["value"])
        if not entry or allowed(kind, entry, allowlist):
            skipped.add(r["value"])
        else:
            out[entry] = None
    entries = list(out)
    return (entries[:limit] if limit else entries), len(skipped)


# --------------------------------------------------------------------------
# Server web
# --------------------------------------------------------------------------
def csv_safe(v):
    v = str(v)
    return "'" + v if v.startswith(tuple("=+-@\t\r")) else v  # evita formule in Excel


class Handler(BaseHTTPRequestHandler):
    cfg = None
    timeout = 60

    def send(self, code, body, ctype="text/plain; charset=utf-8", **headers):
        body = body if isinstance(body, bytes) else body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, data, code=200):
        self.send(code, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")

    def authorized(self):
        if not self.cfg.auth:
            return True
        expected = "Basic " + base64.b64encode(self.cfg.auth.encode()).decode()
        if hmac.compare_digest(self.headers.get("Authorization", "").encode(), expected.encode()):
            return True
        self.send(401, "Autenticazione richiesta\n", WWW_Authenticate='Basic realm="csirt-ioc"')
        return False

    def do_GET(self):
        if not self.authorized():
            return
        u = urlsplit(self.path)
        params = dict(parse_qsl(u.query))
        try:
            if u.path == "/":
                return self.send(200, (BASE / "web/index.html").read_bytes(), "text/html; charset=utf-8")
            with closing(connect(self.cfg.db)) as db:
                if u.path == "/api/status":
                    return self.status(db)
                if u.path == "/api/iocs":
                    return self.iocs(db, params)
                if u.path == "/api/iocs.csv":
                    return self.export(db, params)
                if u.path.startswith("/edl/"):
                    return self.edl(db, u.path, params)
            self.send(404, "Non trovato\n")
        except (ValueError, OverflowError) as e:
            self.send(400, f"Richiesta non valida: {e}\n")

    do_HEAD = do_GET

    def do_POST(self):
        if not self.authorized():
            return
        # L'header personalizzato impedisce richieste cross-site (CSRF).
        if self.path != "/api/sync" or self.headers.get("X-Requested-With") != "csirt-ioc":
            return self.send(404, "Non trovato\n")
        done, failed = sync_all(self.cfg)
        if failed:
            error = "; ".join(f"{SOURCES[k]}: {v}" for k, v in failed.items())
            return self.json({"error": error, **done}, 502)
        self.json(done)

    def status(self, db):
        self.json({
            "sources": [{"id": k, "name": name, "iocs": count_iocs(db, k),
                         "last_sync": get_meta(db, meta_key("last_sync", k)),
                         "last_error": get_meta(db, meta_key("last_error", k))}
                        for k, name in SOURCES.items()
                        if k != "ios" or self.cfg.ios_source],
            "types": {r[0]: r[1] for r in db.execute(
                "SELECT type,count(*) FROM iocs GROUP BY type ORDER BY 2 DESC")},
        })

    def iocs(self, db, p):
        page = max(1, int(p.get("page") or 1))
        cond, args = where(p)
        total = db.execute("SELECT count(*)" + FROM + cond, args).fetchone()[0]
        rows = [dict(r) for r in search(db, p, PAGE_SIZE, (page - 1) * PAGE_SIZE)]
        self.json({"total": total, "page": page, "page_size": PAGE_SIZE, "rows": rows})

    def export(self, db, p):
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["ioc", "tipologia", "data", "allerta", "to_ids", "note", "aggiornato", "fonte"])
        w.writerows([csv_safe(x) for x in r] for r in search(db, p))
        self.send(200, buf.getvalue(), "text/csv; charset=utf-8",
                  Content_Disposition='attachment; filename="csirt-ioc.csv"')

    def edl(self, db, path, params):
        """/edl/ip.txt, /edl/days=90/ids=0/url.txt

        Le opzioni stanno nel percorso perché '?' nella CLI PAN-OS apre l'help.
        """
        *segments, last = path[len("/edl/"):].split("/")
        opts = dict(params)
        for s in segments:
            k, sep, v = s.partition("=")
            if not sep:
                return self.send(404, "EDL inesistente\n")
            opts[k] = unquote(v)
        unknown = set(opts) - {"days", "ids", "q", "exclude", "max", "domains", "source"}
        if unknown:
            raise ValueError("opzioni sconosciute: " + ", ".join(sorted(unknown)))
        if not last.endswith(".txt") or last[:-4] not in EDL_KINDS:
            return self.send(404, "EDL inesistente\n")
        # Mai una lista vuota prima della prima sync: con un errore il firewall
        # conserva l'ultima copia valida.
        if not synced(db, opts.get("source")):
            return self.send(503, "Dati non ancora sincronizzati\n")
        entries, skipped = build_edl(db, last[:-4], opts, load_allowlist(self.cfg.allowlist))
        self.send(200, "".join(e + "\n" for e in entries),
                  X_EDL_Entries=str(len(entries)), X_EDL_Skipped=str(skipped))


def synced(db, source=None):
    return any(get_meta(db, meta_key("last_sync", s)) for s in ([source] if source else SOURCES))


def serve(cfg):
    load_allowlist(cfg.allowlist)  # errori di sintassi subito, non alla prima richiesta
    Handler.cfg = cfg
    server = ThreadingHTTPServer((cfg.host, cfg.port), Handler)
    if cfg.cert:
        ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        ctx.load_cert_chain(cfg.cert, cfg.key)
        # Handshake nel thread della richiesta, così un client lento non blocca gli altri.
        server.socket = ctx.wrap_socket(server.socket, server_side=True,
                                        do_handshake_on_connect=False)

    def refresher():
        while True:
            for k, err in sync_all(cfg)[1].items():
                print(f"Sincronizzazione fallita, {SOURCES[k]}: {err}", file=sys.stderr)
            time.sleep(cfg.refresh * 60)

    if cfg.refresh > 0:
        threading.Thread(target=refresher, daemon=True).start()
    print(f"In ascolto su {'https' if cfg.cert else 'http'}://{cfg.host}:{cfg.port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def main(argv=None):
    p = argparse.ArgumentParser(description="IOC di CSIRT Italia e iOS Exploit Tracker, EDL per Palo Alto")
    p.add_argument("--db", default=str(BASE / "iocs.db"))
    p.add_argument("--source", default=DEFAULT_SOURCE,
                   help="URL del feed MISP o cartella locale (default: %(default)s)")
    p.add_argument("--ios-source", default=IOS_SOURCE,
                   help="URL o cartella dei CSV di iOS Exploit Delivery Tracker, '' per disattivarlo")
    p.add_argument("--allowlist", default=str(BASE / "allowlist.txt"))
    p.add_argument("--ca-file", help="CA aggiuntiva (PEM) per scaricare il feed, es. quella aziendale")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sync", help="scarica o aggiorna gli IOC")
    s = sub.add_parser("serve", help="avvia interfaccia web ed EDL")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8080)
    s.add_argument("--refresh", type=int, default=60, help="minuti tra le sync, 0 = mai")
    s.add_argument("--cert", help="certificato TLS (PEM)")
    s.add_argument("--key", help="chiave TLS (PEM)")
    e = sub.add_parser("edl", help="scrive una EDL su file")
    e.add_argument("kind", choices=EDL_KINDS)
    e.add_argument("-o", "--output", help="file di destinazione (default: stdout)")
    e.add_argument("--fonte", choices=SOURCES, help="solo una fonte (default: tutte)")
    e.add_argument("--days", help="solo allerte aggiornate negli ultimi N giorni")
    e.add_argument("--max", help="numero massimo di voci")
    e.add_argument("--q", help="testo da cercare")
    e.add_argument("--exclude", help="scarta le allerte con queste parole nel nome (separate da virgola)")
    e.add_argument("--all", action="store_true", help="includi IOC senza flag to_ids")
    e.add_argument("--domains", action="store_true", help="aggiungi i domini alla lista URL")
    a = p.parse_args(argv)
    if a.ca_file:
        try:
            tls_context(a.ca_file)
        except OSError as err:  # include ssl.SSLError
            p.error(f"--ca-file {a.ca_file}: {err}")
    TLS["ca_file"] = a.ca_file

    if a.cmd == "serve":
        a.auth = os.environ.get("CSIRT_IOC_AUTH")  # utente:password
        return serve(a)
    try:
        if a.cmd == "sync":
            done, failed = sync_all(a)
            for k, err in failed.items():
                print(f"Errore, {SOURCES[k]}: {err}", file=sys.stderr)
            return 1 if failed or any(r["errors"] for r in done.values()) else 0
        with closing(connect(a.db)) as db:
            if not synced(db, a.fonte):
                raise RuntimeError("nessun dato: eseguire prima 'sync'")
            entries, skipped = build_edl(db, a.kind, {
                "days": a.days, "max": a.max, "q": a.q, "exclude": a.exclude, "source": a.fonte, "ids": "0" if a.all else "1",
                "domains": "1" if a.domains else "0"}, load_allowlist(a.allowlist))
        text = "".join(x + "\n" for x in entries)
        if a.output:
            tmp = Path(a.output + ".tmp")
            tmp.write_text(text)
            tmp.replace(a.output)  # il firewall non vede mai un file a metà
        else:
            sys.stdout.write(text)
        print(f"{len(entries)} voci, {skipped} scartate", file=sys.stderr)
    except (OSError, ValueError, RuntimeError) as err:
        print(f"Errore: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
