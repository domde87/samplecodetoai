// Conversione degli IOC in voci EDL. Deve dare gli stessi risultati di csirt_ioc.py:
// tests/formats.json contiene i casi verificati da entrambe le versioni.

// --- Indirizzi IP ---------------------------------------------------------
function parseV4(s) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(s);
  if (!m) return null;
  let n = 0n;
  for (const part of m.slice(1)) {
    if (Number(part) > 255 || (part.length > 1 && part[0] === "0")) return null;
    n = n * 256n + BigInt(part);
  }
  return n;
}

function canonicalV6(s) {
  if (!/^[0-9a-f:.]+$/i.test(s) || !s.includes(":")) return null;
  try {
    return new URL(`http://[${s}]/`).hostname.slice(1, -1);
  } catch {
    return null;
  }
}

function parseV6(s) {
  const text = canonicalV6(s);
  if (!text) return null;
  const [head, tail] = text.split("::");
  const a = head ? head.split(":") : [];
  const b = tail ? tail.split(":") : [];
  const groups = [...a, ...Array(8 - a.length - b.length).fill("0"), ...b];
  return groups.reduce((n, g) => n * 65536n + BigInt("0x" + g), 0n);
}

/** "1.2.3.4" o "1.2.3.0/24" -> {version, prefix, first, last}, oppure null. */
export function parseNet(value) {
  const m = /^([^/]+)(?:\/(\d{1,3}))?$/.exec(value);
  if (!m) return null;
  let version = 4, n = parseV4(m[1]);
  if (n === null) {
    version = 6;
    n = parseV6(m[1]);
  }
  if (n === null) return null;
  const bits = version === 4 ? 32 : 128;
  const prefix = m[2] === undefined ? bits : Number(m[2]);
  if (prefix > bits) return null;
  const size = 1n << BigInt(bits - prefix);
  const first = n - (n % size);
  return { version, prefix, bits, first, last: first + size - 1n };
}

function netToString(net) {
  let text;
  if (net.version === 4) {
    text = [24n, 16n, 8n, 0n].map((s) => (net.first >> s) & 255n).join(".");
  } else {
    const hex = net.first.toString(16).padStart(32, "0");
    text = canonicalV6(hex.match(/.{4}/g).join(":"));
  }
  return net.prefix === net.bits ? text : `${text}/${net.prefix}`;
}

export const overlaps = (a, b) =>
  a.version === b.version && a.first <= b.last && b.first <= a.last;

const NON_ROUTABLE = [
  "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16",
  "172.16.0.0/12", "192.0.0.0/24", "192.0.2.0/24", "192.168.0.0/16", "198.18.0.0/15",
  "198.51.100.0/24", "203.0.113.0/24", "224.0.0.0/3",
  "::/16", "64:ff9b:1::/48", "100::/64", "2001::/23", "2001:db8::/32", "2002::/16",
  "3fff::/20", "fc00::/7", "fe80::/10", "ff00::/8",
].map(parseNet);

/** IP/CIDR pubblico, oppure null (privati, riservati e reti enormi esclusi). */
export function edlIp(value) {
  const net = parseNet(value.trim());
  if (!net || net.prefix < (net.version === 4 ? 8 : 19)) return null;
  return NON_ROUTABLE.some((n) => overlaps(net, n)) ? null : netToString(net);
}

// --- Domini e URL ---------------------------------------------------------
export function edlDomain(value) {
  value = value.trim().replace(/\.+$/, "").toLowerCase();
  if (/[^\x00-\x7f]/.test(value)) {
    if (/[\s/:@?#\\]/.test(value)) return null;
    try {
      value = new URL(`http://${value}/`).hostname;
    } catch {
      return null;
    }
  }
  const labels = value.split(".");
  if (value.length > 253 || labels.length < 2 || /^\d+$/.test(labels.at(-1))) return null;
  return labels.every((x) => /^(?!-)[a-z0-9_-]{1,63}$/.test(x) && !x.endsWith("-")) ? value : null;
}

const encode = (text, unsafe) => text.replace(unsafe, (c) => encodeURIComponent(c));

/** URL nel formato PAN-OS: senza schema, host minuscolo, "/" finale se manca il path. */
export function edlUrl(value) {
  value = value.replace(/[\t\r\n]/g, "").trim();
  if (!value.includes("://")) value = "//" + value;
  const m = /^(?:([a-z][a-z0-9+.-]*):)?\/\/([^/?#]*)([^?#]*)(?:\?([^#]*))?/i.exec(value);
  if (!m) return null;
  const [, scheme = "", authority, path, query] = m;
  const h = /^(?:\[([^\]]*)\]|([^:[\]]*))(?::(\d*))?$/.exec(authority.split("@").at(-1));
  if (!h) return null;
  let host;
  const port = Number(h[3] || 0);
  if (port > 65535) return null;
  if (h[1] !== undefined) {
    host = h[1].includes(":") && !h[1].includes("/") ? edlIp(h[1]) : null;
    host = host && `[${host}]`;
  } else {
    host = parseV4(h[2]) !== null ? edlIp(h[2]) : edlDomain(h[2]);
  }
  if (!host) return null;
  if (port && port !== { http: 80, https: 443 }[scheme.toLowerCase()]) host += `:${port}`;
  try {
    let out = host + (encode(path, /[^A-Za-z0-9_.\-~/%:@!$&'()*+,;=^]/gu) || "/");
    if (query) out += "?" + encode(query, /[^A-Za-z0-9_.\-~/%:@!$&'()*+,;=?^]/gu);
    // "*" e "^" sono jolly in PAN-OS: allargherebbero il blocco. Massimo 255 caratteri.
    return out.length > 255 || /[*^]/.test(out) ? null : out;
  } catch {
    return null; // Unicode non valido
  }
}

export const EDL = { ip: edlIp, domain: edlDomain, url: edlUrl };

// --- Allowlist ------------------------------------------------------------
/** Un IP, CIDR o dominio per riga. Un dominio copre anche i suoi sottodomini. */
export function parseAllowlist(text) {
  const nets = [], domains = new Set();
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.split("#")[0].trim();
    if (!line) continue;
    const net = parseNet(line), domain = net ? null : edlDomain(line);
    if (net) nets.push(net);
    else if (domain) domains.add(domain);
    else throw new Error(`allowlist: voce non valida: ${line}`);
  }
  return { nets, domains };
}

export function isAllowed(kind, entry, { nets, domains }) {
  if (!nets.length && !domains.size) return false;
  if (kind === "url") {
    entry = entry[0] === "[" ? entry.slice(1, entry.indexOf("]")) : entry.split(/[/:]/, 1)[0];
  }
  const net = parseNet(entry);
  if (net) return nets.some((n) => overlaps(net, n));
  const labels = entry.split(".");
  return labels.some((_, i) => domains.has(labels.slice(i).join(".")));
}
