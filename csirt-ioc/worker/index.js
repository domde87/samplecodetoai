// Versione Cloudflare Workers di csirt_ioc.py: stessa interfaccia web e stesse EDL.
import ALLOWLIST_TEXT from "../allowlist.txt";
import { EDL, isAllowed, parseAllowlist } from "./normalize.js";
import { SOURCES, ensureSchema, getMeta, metaKey, sourceUrl, syncAll } from "./sync.js";

const ALLOWLIST = parseAllowlist(ALLOWLIST_TEXT); // un errore di sintassi blocca il deploy
const PAGE_SIZE = 100;
const EXPORT_PAGE = 5000;

class BadRequest extends Error {}

export default {
  async fetch(request, env, ctx) {
    let res;
    try {
      res = await route(request, env, ctx);
    } catch (e) {
      if (e instanceof BadRequest) res = text(`Richiesta non valida: ${e.message}\n`, 400);
      else {
        console.error(e.stack ?? e);
        res = text("Errore interno\n", 500);
      }
    }
    res = new Response(request.method === "HEAD" ? null : res.body, res);
    res.headers.set("Cache-Control", "no-store");
    res.headers.set("X-Content-Type-Options", "nosniff");
    res.headers.set("X-Frame-Options", "DENY");
    return res;
  },
  async scheduled(_event, env) {
    const { failed } = await syncAll(env);
    const errors = Object.entries(failed).map(([k, v]) => `${SOURCES[k]}: ${v}`);
    if (errors.length) throw new Error(errors.join("; ")); // visibile tra i Cron Events
  },
};

const text = (body, status = 200, headers = {}) =>
  new Response(body, { status, headers: { "Content-Type": "text/plain; charset=utf-8", ...headers } });

async function authorized(request, env) {
  if (!env.CSIRT_IOC_AUTH) return true;
  const bytes = new TextEncoder().encode(env.CSIRT_IOC_AUTH);
  const expected = "Basic " + btoa(String.fromCharCode(...bytes));
  // Il confronto tra hash ha lunghezza fissa e tempo costante.
  const [a, b] = await Promise.all([request.headers.get("Authorization") ?? "", expected]
    .map((s) => crypto.subtle.digest("SHA-256", new TextEncoder().encode(s))));
  return crypto.subtle.timingSafeEqual(a, b);
}

async function route(request, env, ctx) {
  if (!(await authorized(request, env)))
    return text("Autenticazione richiesta\n", 401, { "WWW-Authenticate": 'Basic realm="csirt-ioc"' });
  const url = new URL(request.url), path = url.pathname;
  const params = new Map(url.searchParams);

  if (request.method === "POST") return manualSync(request, env, path);
  if (request.method !== "GET" && request.method !== "HEAD")
    return text("Metodo non ammesso\n", 405, { Allow: "GET, HEAD, POST" });
  if (path === "/") return env.ASSETS.fetch(new Request(url, { headers: request.headers }));

  const isEdl = path.startsWith("/edl/");
  if (!isEdl && !["/api/status", "/api/iocs", "/api/iocs.csv"].includes(path))
    return text("Non trovato\n", 404);
  await ensureSchema(env.DB);
  if (isEdl) return edl(env, path, params);
  if (path === "/api/status") return status(env, ctx);
  if (path === "/api/iocs") return iocs(env, params);
  return exportCsv(env, params);
}

async function manualSync(request, env, path) {
  // L'header personalizzato impedisce richieste cross-site (CSRF).
  if (path !== "/api/sync" || request.headers.get("X-Requested-With") !== "csirt-ioc")
    return text("Non trovato\n", 404);
  // Senza credenziali il Worker è pubblico: chiunque potrebbe consumare risorse.
  if (!env.CSIRT_IOC_AUTH)
    return Response.json({ error: "disattivato senza password, i dati si aggiornano da soli ogni ora" }, { status: 403 });
  const { done, failed, busy } = await syncAll(env);
  if (busy) return Response.json({ error: "sincronizzazione già in corso" }, { status: 409 });
  const errors = Object.entries(failed).map(([k, v]) => `${SOURCES[k]}: ${v}`);
  return errors.length
    ? Response.json({ error: errors.join("; "), ...done }, { status: 502 })
    : Response.json(done);
}

// --- Ricerca --------------------------------------------------------------
function integer(value, name, min, max) {
  if (!/^\d{1,9}$/.test(value) || Number(value) < min || Number(value) > max)
    throw new BadRequest(`${name} deve essere un numero tra ${min} e ${max}`);
  return Number(value);
}

/** Filtri comuni a tabella, CSV ed EDL -> [clausola SQL, parametri]. */
function where(p) {
  const sql = ["1=1"], args = [];
  const add = (clause, ...values) => {
    sql.push(clause);
    args.push(...values);
  };
  if (p.get("type")) add("i.type=?", p.get("type"));
  if (p.get("source")) {
    if (!Object.hasOwn(SOURCES, p.get("source")))
      throw new BadRequest("fonte non valida: usare " + Object.keys(SOURCES).join(" o "));
    add("e.source=?", p.get("source"));
  }
  if (p.get("q")) {
    // instr e non LIKE: D1 limita i pattern LIKE a 50 byte, meno di uno SHA-256.
    const q = p.get("q");
    add("(" + ["i.value", "e.name", "i.note"].map((c) => `instr(lower(${c}),lower(?))>0`).join(" OR ") + ")", q, q, q);
  }
  for (const [key, op] of [["from", ">="], ["to", "<="]]) {
    const v = p.get(key);
    if (!v) continue;
    const d = new Date(v + "T00:00:00Z");
    if (!/^\d{4}-\d\d-\d\d$/.test(v) || isNaN(d) || d.toISOString().slice(0, 10) !== v)
      throw new BadRequest(`data non valida: ${key}`);
    add(`e.date${op}?`, v);
  }
  if (p.get("days")) {
    const days = integer(p.get("days"), "days", 1, 36500);
    add("e.updated>=?", new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10));
  }
  const words = (p.get("exclude") ?? "").split(",").map((w) => w.trim()).filter(Boolean);
  if (words.length > 50) throw new BadRequest("exclude accetta al massimo 50 parole");
  for (const w of words) add("instr(lower(e.name),lower(?))=0", w);
  if (p.get("ids") === "1") add("i.to_ids=1");
  return [sql.join(" AND "), args];
}

const FROM = " FROM iocs i JOIN events e ON e.uuid=i.event WHERE ";
const SORTS = { value: "i.value", type: "i.type", date: "e.date", event: "e.name", source: "e.source" };

function search(db, p, limit, offset) {
  const [cond, args] = where(p);
  const order = Object.hasOwn(SORTS, p.get("sort") ?? "") ? SORTS[p.get("sort")] : "e.date";
  const dir = p.get("dir") === "asc" ? "ASC" : "DESC";
  return db.prepare(
    "SELECT i.value,i.type,e.date,e.name AS event,i.to_ids,i.note,e.updated,e.source" + FROM + cond +
    ` ORDER BY ${order} ${dir}, i.value, i.type, i.event LIMIT ? OFFSET ?`).bind(...args, limit, offset);
}

async function iocs(env, p) {
  const page = integer(p.get("page") || "1", "page", 1, 1_000_000);
  const [cond, args] = where(p);
  const [count, rows] = await env.DB.batch([
    env.DB.prepare("SELECT count(*) AS n" + FROM + cond).bind(...args),
    search(env.DB, p, PAGE_SIZE, (page - 1) * PAGE_SIZE),
  ]);
  return Response.json({ total: count.results[0].n, page, page_size: PAGE_SIZE, rows: rows.results });
}

function csvCell(v) {
  let s = String(v ?? "");
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; // evita formule in Excel
  return /[",\r\n]/.test(s) ? `"${s.replaceAll('"', '""')}"` : s;
}

function exportCsv(env, p) {
  where(p); // valida i filtri prima di iniziare la risposta
  let offset = 0;
  const encoder = new TextEncoder();
  const body = new ReadableStream({ // a blocchi, per non tenere tutto in memoria
    async pull(controller) {
      const rows = await search(env.DB, p, EXPORT_PAGE, offset).raw();
      let out = offset ? "" : "ioc,tipologia,data,allerta,to_ids,note,aggiornato,fonte\r\n";
      out += rows.map((r) => r.map(csvCell).join(",") + "\r\n").join("");
      if (out) controller.enqueue(encoder.encode(out));
      offset += EXPORT_PAGE;
      if (rows.length < EXPORT_PAGE) controller.close();
    },
  });
  return new Response(body, { headers: {
    "Content-Type": "text/csv; charset=utf-8",
    "Content-Disposition": 'attachment; filename="csirt-ioc.csv"',
  } });
}

async function status(env, ctx) {
  const [counts, types] = await env.DB.batch([
    env.DB.prepare("SELECT e.source, count(*) AS n FROM iocs i JOIN events e ON e.uuid=i.event GROUP BY 1"),
    env.DB.prepare("SELECT type, count(*) AS n FROM iocs GROUP BY type ORDER BY 2 DESC"),
  ]);
  const meta = await getMeta(env.DB);
  const n = Object.fromEntries(counts.results.map((r) => [r.source, r.n]));
  const sources = Object.keys(SOURCES).filter((k) => sourceUrl(env, k)).map((k) => ({
    id: k, name: SOURCES[k], iocs: n[k] ?? 0,
    last_sync: meta[metaKey("last_sync", k)] ?? null,
    last_error: meta[metaKey("last_error", k)] ?? null,
  }));
  // Appena installato non si aspetta il primo Cron Trigger: la pagina avvia il caricamento.
  // Il lock e questa condizione impediscono di usarlo per forzare aggiornamenti.
  if (sources.some((s) => !s.last_sync && !s.last_error)) ctx.waitUntil(syncAll(env));
  return Response.json({ sources, types: Object.fromEntries(types.results.map((r) => [r.type, r.n])) });
}

// --- EDL ------------------------------------------------------------------
const EDL_OPTIONS = ["days", "ids", "q", "exclude", "max", "domains", "source"];

/** /edl/ip.txt, /edl/days=90/ids=0/url.txt (il "?" nella CLI PAN-OS apre l'help). */
async function edl(env, path, params) {
  const segments = path.slice("/edl/".length).split("/");
  const file = /^(\w+)\.txt$/.exec(segments.pop())?.[1] ?? "";
  if (!Object.hasOwn(EDL, file)) return text("EDL inesistente\n", 404);
  for (const s of segments) {
    const at = s.indexOf("=");
    if (at < 0) return text("EDL inesistente\n", 404);
    try {
      params.set(s.slice(0, at), decodeURIComponent(s.slice(at + 1)));
    } catch {
      throw new BadRequest("codifica non valida");
    }
  }
  const unknown = [...params.keys()].filter((k) => !EDL_OPTIONS.includes(k));
  if (unknown.length) throw new BadRequest("opzioni sconosciute: " + unknown.join(", "));
  const max = params.get("max") ? integer(params.get("max"), "max", 0, 999_999_999) : 0;
  params.set("ids", params.get("ids") === "0" ? "0" : "1");

  const [cond, args] = where(params);
  const types = file === "url" && params.get("domains") === "1" ? ["url", "domain"] : [file];
  // Mai una lista vuota prima della prima sync: con un errore il firewall
  // conserva l'ultima copia valida.
  const meta = await getMeta(env.DB);
  const wanted = params.get("source") ? [params.get("source")] : Object.keys(SOURCES);
  if (!wanted.some((s) => meta[metaKey("last_sync", s)])) return text("Dati non ancora sincronizzati\n", 503);

  // La voce EDL è già calcolata in fase di sync. Dalla più recente, così "max" tiene le ultime.
  const rows = await env.DB.prepare(
    "SELECT i.type, i.edl, CASE WHEN i.edl IS NULL THEN i.value END" + FROM + cond +
    ` AND i.type IN (${types.map(() => "?").join(",")}) ORDER BY e.updated DESC, i.value`)
    .bind(...args, ...types).raw();
  const entries = new Set(), skipped = new Set();
  for (const [type, value, invalid] of rows) {
    const entry = value && (type === "domain" && file === "url" ? value + "/" : value);
    if (!entry || isAllowed(file, entry, ALLOWLIST)) skipped.add(entry ?? invalid);
    else entries.add(entry);
  }
  const list = max ? [...entries].slice(0, max) : [...entries];
  return text(list.map((e) => e + "\n").join(""), 200,
    { "X-EDL-Entries": String(list.length), "X-EDL-Skipped": String(skipped.size) });
}
