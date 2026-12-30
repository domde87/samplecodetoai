import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { after, beforeEach, test } from "node:test";
import { Response } from "miniflare";
import { EDL, isAllowed, parseAllowlist } from "../worker/normalize.js";
import { parseCsv } from "../worker/parse.js";
import { start } from "./helpers.js";

test("casi condivisi con la versione Python", () => {
  const cases = JSON.parse(readFileSync(new URL("formats.json", import.meta.url)));
  for (const [kind, pairs] of Object.entries(cases))
    for (const [value, expected] of pairs) assert.equal(EDL[kind](value), expected, `${kind} ${value}`);
});

test("allowlist", () => {
  const a = parseAllowlist("1.2.3.0/24 # x\nevil.it\n2606:4700::/32\n");
  assert.ok(isAllowed("ip", "1.2.3.4", a) && isAllowed("ip", "1.2.0.0/16", a));
  assert.ok(isAllowed("domain", "a.evil.it", a) && !isAllowed("domain", "notevil.it", a));
  assert.ok(isAllowed("url", "evil.it:81/x", a) && isAllowed("url", "[2606:4700::1]/x", a));
  assert.throws(() => parseAllowlist("non valida"));
});

test("CSV con virgolette, virgole e a capo", () => {
  assert.deepEqual(parseCsv('\ufeffa,b\r\n"x, ""y""","1\n2"\r\n\r\n3,\n'),
    [{ a: 'x, "y"', b: "1\n2" }, { a: "3", b: "" }]);
});

// --- Integrazione in workerd ----------------------------------------------
const A = "11111111-1111-4111-8111-111111111111", B = "22222222-2222-4222-8222-222222222222";
const NOW = Math.floor(Date.now() / 1000), TODAY = new Date().toISOString().slice(0, 10);
const attr = (type, value, to_ids = true, extra = {}) => ({ type, value, to_ids, ...extra });
const HEAD = "value,type,role,detection,evidence,first_seen\n";
let files, mf;
const instances = [];
after(() => Promise.all(instances.map((i) => i.dispose())));

const manifest = (o) => {
  files["/feed/manifest.json"] = JSON.stringify(
    Object.fromEntries(Object.entries(o).map(([u, t]) => [u, { timestamp: String(t) }])));
};
const event = (u, info, date, Attribute, obj = []) => {
  files[`/feed/${u}.json`] = JSON.stringify({ Event: { info, date, Attribute, Object: [{ Attribute: obj }] } });
};

beforeEach(() => {
  files = {};
  manifest({ [A]: 100, [B]: NOW });
  event(A, "Phishing", "2020-01-02", [
    attr("ip-dst|port", "1.2.3.4|443"), attr("ip-src", "10.0.0.1"),
    attr("url", "hxxps://Evil[.]it/a?b=1"), attr("url", "http://evil.it"),
    attr("filename|sha256", "a.exe|" + "a".repeat(64)), attr("comment", "x", false),
    attr("domain", "gone.it", true, { deleted: true })]);
  event(B, "Malware", TODAY, [attr("domain|ip", "bad.com|5.6.7.8"),
    attr("hostname", "noids.com", false), attr("ip-dst", "1.2.3.4")], [attr("domain", "obj.com")]);
  files["/data/delivery-hosts.csv"] = HEAD + "evil.top,domain,exploit_delivery,yes,kit,2026-01-01\n" +
    "9.9.9.9,ipv4,c2,yes,c2,\nmaybe.top,domain,unclassified,no,?,\nsdk.51.la,domain,legitimate_service,yes,ok,\n";
  files["/data/historical-infrastructure.csv"] = HEAD + "old.top,domain,historical_infrastructure,no,x,2026-02-02\n";
  files["/data/hashes.csv"] = "sha256,role,detection,artifact,evidence\n" + "B".repeat(64) + ",malicious_file,yes,a.js,x\n";
  for (const n of ["confirmed", "observed", "reported", "historical"])
    files[`/data/sites-${n}.csv`] = `hostname,role,detection,evidence\nvittima-${n}.com,affected_site,yes,x\nevil.top,observed_site,no,x\n`;
});

function boot(bindings) {
  mf = start((req) => {
    const body = files[new URL(req.url).pathname];
    return body === undefined ? new Response("no", { status: 404 }) : new Response(body);
  }, bindings);
  instances.push(mf);
}
const AUTH = { Authorization: "Basic " + Buffer.from("fw:pàss").toString("base64") };
const get = async (path, init) => {
  const r = await mf.dispatchFetch("http://x" + path, init);
  return { status: r.status, headers: r.headers, body: await r.text() };
};
const lines = async (path, init) => (await get(path, init)).body.split("\n").filter(Boolean);
const cron = async () => (await mf.getWorker()).scheduled({ cron: "7 * * * *" });

test("sincronizzazione, EDL e ricerca", async () => {
  boot();
  assert.equal((await get("/edl/ip.txt")).status, 503);
  assert.equal((await cron()).outcome, "ok");
  assert.deepEqual((await lines("/edl/ip.txt")).sort(), ["1.2.3.4", "5.6.7.8", "9.9.9.9"]);
  assert.deepEqual(await lines("/edl/source=ios/ip.txt"), ["9.9.9.9"]);
  assert.equal((await lines("/edl/max=1/ip.txt")).length, 1);
  assert.deepEqual((await lines("/edl/source=csirt/url.txt")).sort(), ["evil.it/", "evil.it/a?b=1"]);
  assert.deepEqual(await lines("/edl/days=30/url.txt"), []);
  assert.deepEqual(await lines("/edl/exclude=tor%2C%20phish/url.txt"), []);
  assert.deepEqual(await lines("/edl/days=30/q=Malware/domain.txt"), ["bad.com", "obj.com"]);
  // Vittime e servizi legittimi mai, neanche con le opzioni più permissive.
  assert.deepEqual((await lines("/edl/source=ios/ids=0/domains=1/url.txt")).sort(),
    ["evil.top/", "maybe.top/", "old.top/"]);

  const r = JSON.parse((await get(`/api/iocs?q=${"a".repeat(64)}`)).body); // oltre il limite di LIKE
  assert.equal(r.total, 1);
  assert.deepEqual([r.rows[0].event, r.rows[0].date, r.rows[0].note], ["Phishing", "2020-01-02", "a.exe"]);
  const status = JSON.parse((await get("/api/status")).body);
  assert.deepEqual(status.sources.map((s) => [s.id, s.iocs, s.last_error]), [["csirt", 10, ""], ["ios", 10, ""]]);
  const csv = await get("/api/iocs.csv");
  assert.equal(csv.body.trim().split("\r\n").length, 21);

  for (const bad of ["/edl/days=x/ip.txt", "/edl/giorni=3/ip.txt", "/edl/q=%ff/ip.txt", "/edl/source=x/ip.txt",
    "/api/iocs?from=2026-02-31", "/api/iocs?page=0", "/api/iocs.csv?days=0"])
    assert.equal((await get(bad)).status, 400, bad);
  for (const missing of ["/edl/hash.txt", "/edl/constructor.txt", "/edl/x/ip.txt", "/altro"])
    assert.equal((await get(missing)).status, 404, missing);
  const head = await get("/edl/ip.txt", { method: "HEAD" });
  assert.deepEqual([head.status, head.body, head.headers.get("X-EDL-Entries")], [200, "", "3"]);
});

test("aggiornamenti: archivio, ritiri e dati anomali", async () => {
  boot({ IOS_SOURCE: "" });
  await cron();
  manifest({ [B]: NOW + 5 }); // A è più vecchio di tutto il feed: resta in archivio
  await cron();
  assert.equal((await lines("/edl/url.txt")).length, 2);
  manifest({ [A]: 100 }); // B era recente: ritirato
  await cron();
  assert.deepEqual(await lines("/edl/domain.txt"), []);
  for (const bad of ["{}", "{rotto", JSON.stringify({ "../../x": { timestamp: "1" } })]) {
    files["/feed/manifest.json"] = bad;
    assert.notEqual((await cron()).outcome, "ok", bad);
    assert.equal((await lines("/edl/url.txt")).length, 2);
  }
  const s = JSON.parse((await get("/api/status")).body).sources;
  assert.equal(s.length, 1);
  assert.ok(s[0].last_error);
});

test("una fonte in errore non blocca l'altra; le voci rimosse spariscono", async () => {
  boot();
  await cron();
  delete files["/feed/manifest.json"];
  files["/data/delivery-hosts.csv"] = files["/data/delivery-hosts.csv"].replace("evil.top", "nuovo.top");
  await cron();
  assert.deepEqual(await lines("/edl/source=ios/domain.txt"), ["nuovo.top"]);
  assert.equal((await lines("/edl/source=csirt/ip.txt")).length, 2);
  files["/data/delivery-hosts.csv"] = "altro,formato\n1,2\n";
  await cron();
  assert.deepEqual(await lines("/edl/source=ios/domain.txt"), ["nuovo.top"]);
});

test("autenticazione e sync manuale", async () => {
  const post = (h) => get("/api/sync", { method: "POST", headers: { "X-Requested-With": "csirt-ioc", ...h } });
  boot();
  const page = await get("/");
  assert.equal(page.status, 200);
  assert.match(page.body, /Crea EDL/);
  assert.equal(page.headers.get("X-Frame-Options"), "DENY");
  assert.equal((await post()).status, 403); // pubblico: sync manuale chiusa

  boot({ CSIRT_IOC_AUTH: "fw:pàss" });
  for (const p of ["/", "/index.html", "/edl/ip.txt", "/api/status"]) assert.equal((await get(p)).status, 401, p);
  assert.equal((await post()).status, 401);
  assert.equal((await get("/api/sync", { method: "POST", headers: AUTH })).status, 404); // CSRF
  assert.equal((await get("/", { headers: AUTH })).status, 200);
  const both = await Promise.all([post(AUTH), post(AUTH)]); // il lock ne lascia passare una
  assert.deepEqual(both.map((r) => r.status).sort(), [200, 409]);
  assert.equal((await lines("/edl/ip.txt", { headers: AUTH })).length, 3);
});

test("la prima visita avvia il caricamento iniziale", async () => {
  boot();
  await get("/api/status");
  for (let i = 0; i < 50; i++) {
    if ((await get("/edl/source=csirt/ip.txt")).status === 200) return;
    await new Promise((r) => setTimeout(r, 100));
  }
  assert.fail("nessun dato dopo 5 secondi");
});
