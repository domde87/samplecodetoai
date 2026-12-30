// Lettura dei formati delle due sorgenti (stessa logica di csirt_ioc.py).
import { EDL } from "./normalize.js";

// Attributi MISP di contesto: non sono indicatori, salvo flag to_ids esplicito.
const CONTEXT = new Set([
  "comment", "text", "link", "other", "attachment", "datetime", "float",
  "size-in-bytes", "counter", "boolean", "hex", "port", "mime-type",
  "threat-actor", "campaign-name", "vulnerability", "weakness", "cpe",
]);

const refang = (v) => v.trim().replace(/^hxxp/i, "http")
  .replaceAll("[.]", ".").replaceAll("(.)", ".").replaceAll("[:]", ":");

/** Attributo MISP -> [[tipologia, valore, nota]]; i tipi composti vengono separati. */
export function explode(type, value) {
  const v = value.trim();
  if (!v) return [];
  const at = v.lastIndexOf("|"), sep = at >= 0;
  const left = sep ? v.slice(0, at) : "", right = v.slice(at + 1);
  if (type === "ip-src|port" || type === "ip-dst|port")
    return sep ? [["ip", refang(left), `porta ${right}`]] : [["ip", refang(v), ""]];
  if (type === "domain|ip" && sep)
    return [["domain", refang(left).toLowerCase(), `IP ${right}`],
            ["ip", refang(right), `dominio ${left}`]];
  if (type === "hostname|port" && sep) return [["domain", refang(left).toLowerCase(), `porta ${right}`]];
  if (type === "malware-sample" && sep) return [["md5", right.toLowerCase(), left]];
  if (type.startsWith("filename|"))
    return sep ? [[type.slice(9), right, left]] : [["filename", v, ""]];
  if (type === "ip-src" || type === "ip-dst") return [["ip", refang(v), ""]];
  if (type === "domain" || type === "hostname") return [["domain", refang(v).toLowerCase(), ""]];
  if (type === "url" || type === "uri") return [["url", refang(v), ""]];
  if (["email", "email-src", "email-dst", "email-reply-to"].includes(type))
    return [["email", refang(v).toLowerCase(), ""]];
  return [[type, v, ""]];
}

/** Unisce i doppioni: rilevabile se lo è almeno uno, nota del primo che ne ha una. */
class Rows {
  map = new Map();
  add(type, value, ids, note) {
    const key = type + "\0" + value, old = this.map.get(key);
    this.map.set(key, [type, value, ids || old?.[2] || 0, old?.[3] || note]);
  }
  /** -> [[tipologia, valore, to_ids, nota, voce EDL o null]] */
  list() {
    return [...this.map.values()].map((r) => [...r, EDL[r[0]]?.(r[1]) ?? null]);
  }
}

export function parseEvent(uuid, doc) {
  const ev = doc.Event ?? doc;
  const attrs = [...(ev.Attribute ?? [])];
  for (const o of ev.Object ?? []) if (!o.deleted) attrs.push(...(o.Attribute ?? []));
  const rows = new Rows();
  for (const a of attrs) {
    const ids = [true, 1, "1"].includes(a.to_ids) ? 1 : 0;
    const type = String(a.type ?? "").toLowerCase();
    if (a.deleted || !type || (CONTEXT.has(type) && !ids)) continue;
    for (const [kind, value, note] of explode(type, String(a.value ?? "")))
      rows.add(kind, value, ids, [note, String(a.comment ?? "").trim()].filter(Boolean).join("; "));
  }
  return { name: String(ev.info || uuid), date: String(ev.date ?? ""), rows: rows.list() };
}

// --- iOS Exploit Delivery Tracker ------------------------------------------
export const IOS_FILES = { // file CSV -> colonna con il valore
  "delivery-hosts": "value", "hashes": "sha256", "historical-infrastructure": "value",
  "sites-confirmed": "hostname", "sites-observed": "hostname",
  "sites-reported": "hostname", "sites-historical": "hostname",
};
export const IOS_ROLES = {
  exploit_delivery: "distribuzione exploit", c2: "comando e controllo",
  operator_panel: "pannelli operatore", unclassified: "ruolo non accertato",
  reported_indicator: "indicatori segnalati", intermediate: "host intermedi",
  supporting_service: "servizi di supporto", legitimate_service: "servizi legittimi",
  historical_infrastructure: "infrastruttura storica", malicious_file: "file malevoli",
  operator_panel_file: "file dei pannelli operatore", rendered_dom: "pagine salvate",
  affected_site: "siti colpiti confermati", observed_site: "siti con script osservati",
  reported_site: "siti segnalati", historical_site: "osservazioni storiche",
};

/** CSV (RFC 4180) -> array di oggetti. */
export function parseCsv(text) {
  const rows = [];
  let row = [], cell = "", quoted = false;
  text = text.replace(/^\ufeff/, "");
  const endRow = () => {
    row.push(cell);
    if (row.length > 1 || row[0]) rows.push(row);
    row = [];
    cell = "";
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (text[i + 1] === '"') cell += text[++i];
      else quoted = false;
    } else if (c === '"') quoted = true;
    else if (c === ",") { row.push(cell); cell = ""; }
    else if (c === "\n") endRow();
    else if (c !== "\r") cell += c;
  }
  endRow();
  const [header = [], ...body] = rows;
  return body.map((r) => Object.fromEntries(header.map((h, i) => [h, r[i] ?? ""])));
}

export function readIosCsv(name, text) {
  const rows = parseCsv(text);
  const need = [IOS_FILES[name], "role", "detection"];
  if (name === "delivery-hosts" || name === "historical-infrastructure") need.push("type");
  if (!rows.length || need.some((k) => !(k in rows[0])))
    throw new Error(`${name}.csv vuoto o in formato inatteso: dati esistenti conservati`);
  return rows;
}

/**
 * -> [{key, name, date, rows}], un gruppo per ruolo e data.
 * to_ids segue la colonna "detection" della fonte. Siti colpiti e servizi legittimi
 * hanno una tipologia propria, così nessuna opzione può portarli in una EDL.
 */
export function parseIos(files) {
  const groups = new Map(), hosts = new Set();
  for (const [name, column] of Object.entries(IOS_FILES)) {
    for (const r of files[name]) {
      let value = r[column].trim(), ids = r.detection === "yes" ? 1 : 0, kind;
      if (name === "hashes") {
        kind = "sha256";
        value = value.toLowerCase();
        if (!/^[0-9a-f]{64}$/.test(value)) continue;
      } else if (column === "hostname") {
        if (hosts.has(value)) continue; // già presente come host di distribuzione
        kind = "affected-site";
        ids = 0;
      } else {
        kind = /^ipv[46]$/.test(r.type) ? "ip" : r.type;
        if (!Object.hasOwn(EDL, kind)) continue;
        hosts.add(value);
        if (r.role === "legitimate_service") {
          kind = "legitimate-service";
          ids = 0;
        }
      }
      if (!value) continue;
      const date = r.first_seen || "", key = `ios:${r.role}:${date}`;
      if (!groups.has(key)) {
        const role = Object.hasOwn(IOS_ROLES, r.role) ? IOS_ROLES[r.role] : r.role;
        groups.set(key, { key, name: "iOS Exploit Tracker: " + role, date, rows: new Rows() });
      }
      groups.get(key).rows.add(kind, value, ids,
        [r.artifact, r.organization, r.organization_or_group, r.evidence].filter(Boolean).join("; "));
    }
  }
  const out = [...groups.values()].map((g) => ({ ...g, rows: g.rows.list() }));
  if (!out.some((g) => g.rows.some((r) => r[2])))
    throw new Error("nessun indicatore rilevabile: dati esistenti conservati");
  return out;
}
