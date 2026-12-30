// Database D1 e sincronizzazione delle sorgenti.
import { IOS_FILES, parseEvent, parseIos, readIosCsv } from "./parse.js";

export const SOURCES = { csirt: "CSIRT Italia", ios: "iOS Exploit Delivery Tracker" };
export const metaKey = (key, source) => (source === "csirt" ? key : `${key}_${source}`);
export const sourceUrl = (env, kind) => (kind === "csirt" ? env.CSIRT_SOURCE : env.IOS_SOURCE);

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
const MAX_BYTES = 30 * 1024 * 1024; // un Worker ha 128 MB di memoria
const LOCK_MS = 120_000;
const today = () => new Date().toISOString().slice(0, 10);

let schemaReady;
/** Crea le tabelle al primo uso, così il deploy non richiede un passo di migrazione. */
export function ensureSchema(db) {
  schemaReady ??= db.batch([
    `CREATE TABLE IF NOT EXISTS events(uuid TEXT PRIMARY KEY, name TEXT, date TEXT,
       timestamp TEXT, updated TEXT, source TEXT NOT NULL) WITHOUT ROWID`,
    `CREATE TABLE IF NOT EXISTS iocs(event TEXT, type TEXT, value TEXT, to_ids INTEGER,
       note TEXT, edl TEXT, PRIMARY KEY(event, type, value)) WITHOUT ROWID`,
    "CREATE INDEX IF NOT EXISTS iocs_type ON iocs(type)",
    "CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID",
  ].map((s) => db.prepare(s))).catch((e) => {
    schemaReady = undefined;
    throw e;
  });
  return schemaReady;
}

export async function getMeta(db) {
  const { results } = await db.prepare("SELECT key, value FROM meta").all();
  return Object.fromEntries(results.map((r) => [r.key, r.value]));
}

const setMeta = (db, key, value) =>
  db.prepare("INSERT OR REPLACE INTO meta VALUES(?,?)").bind(key, value).run();

// --- Lock: un solo aggiornamento alla volta tra tutte le istanze -----------
class Lock {
  constructor(db) {
    this.db = db;
    this.id = crypto.randomUUID();
  }
  // Scade da solo se il Worker viene interrotto a metà.
  async acquire() {
    const r = await this.db.prepare(
      `INSERT INTO meta VALUES('lock', ?1) ON CONFLICT(key) DO UPDATE SET value=?1
       WHERE CAST(value AS INTEGER) < ?2`).bind(`${Date.now() + LOCK_MS}:${this.id}`, Date.now()).run();
    this.renewed = Date.now();
    return r.meta.changes > 0;
  }
  async renew() {
    if (Date.now() - this.renewed < LOCK_MS / 4) return;
    this.renewed = Date.now();
    await this.db.prepare("UPDATE meta SET value=? WHERE key='lock' AND instr(value,?)>0")
      .bind(`${Date.now() + LOCK_MS}:${this.id}`, this.id).run();
  }
  release() {
    return this.db.prepare("DELETE FROM meta WHERE key='lock' AND instr(value,?)>0").bind(this.id).run();
  }
}

/** Aggiorna tutte le sorgenti: un errore su una non blocca le altre. */
export async function syncAll(env) {
  const db = env.DB;
  await ensureSchema(db);
  const lock = new Lock(db);
  if (!(await lock.acquire())) return { done: {}, failed: {}, busy: true };
  const done = {}, failed = {};
  try {
    await Promise.all(Object.keys(SOURCES).filter((k) => sourceUrl(env, k)).map(async (kind) => {
      try {
        const run = kind === "csirt" ? syncCsirt : syncIos;
        const r = await run(db, sourceUrl(env, kind), lock);
        done[kind] = r;
        await setMeta(db, metaKey("last_sync", kind), new Date().toISOString().slice(0, 19) + "Z");
        await setMeta(db, metaKey("last_error", kind), r.errors ? `${r.errors} eventi non scaricati` : "");
        console.log(kind, JSON.stringify(r));
      } catch (e) {
        failed[kind] = e.message;
        console.error(kind, e.stack ?? e);
        await setMeta(db, metaKey("last_error", kind), e.message);
      }
    }));
  } finally {
    await lock.release();
  }
  return { done, failed };
}

async function read(base, name) {
  const r = await fetch(`${base.replace(/\/+$/, "")}/${name}`, {
    headers: { "User-Agent": "csirt-ioc-viewer/1.0" },
    signal: AbortSignal.timeout(60_000),
  });
  if (!r.ok) {
    await r.body?.cancel();
    throw new Error(`${name}: HTTP ${r.status}`);
  }
  if (Number(r.headers.get("Content-Length")) > MAX_BYTES) {
    await r.body?.cancel();
    throw new Error(`${name}: file troppo grande`);
  }
  return r.text();
}

/**
 * Istruzioni per inserire molte righe: ogni blocco è un solo parametro JSON, perché
 * D1 ammette 100 parametri per query e 2 MB per stringa.
 */
export function bulkInsert(db, table, columns, rows, maxChars = 400_000) {
  const cols = Array.from({ length: columns }, (_, i) => `json_extract(value,'$[${i}]')`).join(",");
  const sql = `INSERT OR REPLACE INTO ${table} SELECT ${cols} FROM json_each(?)`;
  const out = [];
  let chunk = [], size = 0;
  const flush = () => {
    if (chunk.length) out.push(db.prepare(sql).bind(`[${chunk.join(",")}]`));
    chunk = [];
    size = 0;
  };
  for (const row of rows) {
    const s = JSON.stringify(row);
    if (size + s.length > maxChars) flush();
    chunk.push(s);
    size += s.length + 1;
  }
  flush();
  return out;
}

const removeEvents = (db, ids) => ["iocs WHERE event", "events WHERE uuid"].map((t) =>
  db.prepare(`DELETE FROM ${t} IN (SELECT value FROM json_each(?))`).bind(JSON.stringify(ids)));

async function syncCsirt(db, base, lock) {
  const manifest = JSON.parse(await read(base, "manifest.json"));
  // Gli UUID finiscono negli URL: si accettano solo quelli ben formati.
  // Un manifest vuoto o anomalo non deve svuotare le EDL sui firewall.
  const remote = new Map(Object.entries(manifest ?? {}).filter(([u]) => UUID.test(u))
    .map(([u, m]) => [u, String(m?.timestamp ?? "")]));
  if (!remote.size) throw new Error("manifest vuoto o non valido: dati esistenti conservati");
  const { results } = await db.prepare("SELECT uuid, timestamp FROM events WHERE source='csirt'").all();
  const local = new Map(results.map((r) => [r.uuid, r.timestamp]));
  const todo = [...remote].filter(([u, ts]) => !ts || local.get(u) !== ts).map(([u]) => u);
  // Il feed espone solo gli eventi più recenti. Un evento sparito più vecchio della
  // finestra resta in archivio; uno che dovrebbe ancora esserci è stato ritirato.
  const oldest = Math.min(...[...remote.values()].map(Number));
  const gone = [...local].filter(([u, ts]) => !remote.has(u) && Number(ts) > oldest).map(([u]) => u);

  let errors = 0, next = 0;
  const work = async () => {
    while (next < todo.length) {
      const uuid = todo[next++];
      try {
        const ev = parseEvent(uuid, JSON.parse(await read(base, uuid + ".json")));
        const ts = Number(remote.get(uuid));
        const date = ev.date || String(manifest[uuid]?.date ?? "");
        const updated = ts ? new Date(ts * 1000).toISOString().slice(0, 10) : date;
        await db.batch([ // transazione: un evento non è mai visibile a metà
          ...removeEvents(db, [uuid]),
          ...bulkInsert(db, "events", 6,
            [[uuid, ev.name, date, remote.get(uuid), updated > date ? updated : date, "csirt"]]),
          ...bulkInsert(db, "iocs", 6, ev.rows.map((r) => [uuid, ...r])),
        ]);
      } catch (e) { // un evento difettoso non deve bloccare gli altri
        errors++;
        console.warn(`evento ${uuid} saltato: ${e.message}`);
      }
      await lock.renew();
    }
  };
  await Promise.all(Array.from({ length: 4 }, work)); // al massimo 6 connessioni per Worker
  if (todo.length && errors === todo.length)
    throw new Error(`nessuno dei ${errors} eventi da aggiornare è stato scaricato`);
  if (gone.length) await db.batch(removeEvents(db, gone));
  return { updated: todo.length - errors, removed: gone.length, errors };
}

async function digest(text) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(d, 0, 16), (b) => b.toString(16).padStart(2, "0")).join("");
}

async function syncIos(db, base) {
  const files = Object.fromEntries(await Promise.all(Object.keys(IOS_FILES).map(async (name) =>
    [name, readIosCsv(name, await read(base, name + ".csv"))])));
  const groups = parseIos(files);
  // D1 si paga a righe scritte: si riscrivono solo i gruppi cambiati.
  for (const g of groups) g.hash = await digest(JSON.stringify([g.name, g.rows]));
  const { results } = await db.prepare("SELECT uuid, timestamp FROM events WHERE source='ios'").all();
  const local = new Map(results.map((r) => [r.uuid, r.timestamp]));
  const keys = new Set(groups.map((g) => g.key));
  const changed = groups.filter((g) => local.get(g.key) !== g.hash);
  const gone = [...local.keys()].filter((k) => !keys.has(k));
  const day = today();
  await db.batch([
    ...removeEvents(db, [...gone, ...changed.map((g) => g.key)]),
    ...bulkInsert(db, "events", 6, changed.map((g) => [g.key, g.name, g.date, g.hash, day, "ios"])),
    ...bulkInsert(db, "iocs", 6, changed.flatMap((g) => g.rows.map((r) => [g.key, ...r]))),
    // Una voce ancora elencata dalla fonte vale come aggiornata oggi.
    db.prepare("UPDATE events SET updated=?1 WHERE source='ios' AND updated<>?1").bind(day),
  ]);
  return { updated: changed.length, removed: gone.length, errors: 0 };
}
