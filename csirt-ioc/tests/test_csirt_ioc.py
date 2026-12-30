import json
import sys
import tempfile
import threading
import time
import unittest
from argparse import Namespace
from contextlib import closing
from datetime import date
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import csirt_ioc as m

A, B = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


NOW = str(int(time.time()))


def attr(t, v, ids=True, **k):
    return {"type": t, "value": v, "to_ids": ids, **k}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.db = str(self.dir / "t.db")
        self.write({A: "100", B: NOW})
        self.event(A, "Phishing", "2020-01-02", [
            attr("ip-dst|port", "1.2.3.4|443"), attr("ip-src", "10.0.0.1"),
            attr("url", "hxxps://Evil[.]it/a?b=1"), attr("url", "http://evil.it"),
            attr("filename|sha256", "a.exe|" + "a" * 64), attr("comment", "x", False),
            attr("domain", "gone.it", deleted=True)])
        self.event(B, "Malware", date.today().isoformat(), [
            attr("domain|ip", "bad.com|5.6.7.8"), attr("hostname", "noids.com", False),
            attr("ip-dst", "1.2.3.4")], obj=[attr("domain", "obj.com")])

    def write(self, manifest):
        (self.dir / "manifest.json").write_text(
            json.dumps({u: {"timestamp": t} for u, t in manifest.items()}))

    def event(self, uuid, info, day, attrs, obj=()):
        (self.dir / f"{uuid}.json").write_text(json.dumps({"Event": {
            "info": info, "date": day, "Attribute": attrs, "Object": [{"Attribute": list(obj)}]}}))

    def sync(self):
        return m.sync(self.db, str(self.dir), log=lambda *_: None)

    def edl(self, kind, allow=((), ()), **o):
        with closing(m.connect(self.db)) as db:
            return m.build_edl(db, kind, o, allow)[0]


class SyncAndEdl(Base):
    def test_edl(self):
        self.sync()
        self.assertEqual(self.edl("ip"), ["1.2.3.4", "5.6.7.8"])
        self.assertEqual(self.edl("ip", max="1"), ["1.2.3.4"])
        self.assertEqual(self.edl("domain"), ["bad.com", "obj.com"])
        self.assertIn("noids.com", self.edl("domain", ids="0"))
        self.assertEqual(set(self.edl("url")), {"evil.it/a?b=1", "evil.it/"})
        self.assertEqual(self.edl("url", days="30"), [])
        self.assertIn("bad.com/", self.edl("url", domains="1"))

    def test_allowlist(self):
        self.sync()
        p = self.dir / "allow"
        p.write_text("1.2.3.0/24 # x\nevil.it\n")
        allow = m.load_allowlist(p)
        self.assertEqual(self.edl("ip", allow), ["5.6.7.8"])
        self.assertEqual(self.edl("url", allow), [])
        self.assertTrue(m.allowed("domain", "a.evil.it", allow))
        self.assertFalse(m.allowed("domain", "notevil.it", allow))

    def test_incremental_and_removal(self):
        self.sync()
        self.assertEqual(self.sync()["updated"], 0)
        # A è più vecchio di tutto il feed: uscito dalla finestra, resta in archivio.
        self.write({B: NOW + "0"})
        r = self.sync()
        self.assertEqual((r["updated"], r["removed"]), (1, 0))
        self.assertEqual(len(self.edl("url")), 2)

    def test_retracted_event_removed(self):
        self.sync()
        self.write({A: "100"})  # B era recente: ritirato
        self.assertEqual(self.sync()["removed"], 1)
        self.assertEqual(self.edl("domain"), [])

    def test_days_uses_update_and_exclude(self):
        self.write({A: NOW, B: NOW})  # pubblicato nel 2020 ma aggiornato oggi
        self.sync()
        self.assertEqual(len(self.edl("url", days="30")), 2)
        self.assertEqual(self.edl("url", exclude="tor, phish"), [])
        self.assertEqual(len(self.edl("domain", exclude="tor, phish")), 2)

    def test_failures_keep_data(self):
        self.sync()
        self.write({})
        with self.assertRaises(ValueError):
            self.sync()
        self.assertEqual(len(self.edl("ip")), 2)
        self.write({A: "200", B: NOW})
        (self.dir / f"{A}.json").write_text("{rotto")
        with self.assertRaises(RuntimeError):
            self.sync()
        self.assertEqual(len(self.edl("url")), 2)

    def test_bad_uuid_ignored(self):
        self.write({"../../etc/passwd": "1"})
        with self.assertRaises(ValueError):
            self.sync()


class Ios(Base):
    def setUp(self):
        super().setUp()
        d = self.ios = self.dir / "ios"
        d.mkdir()
        h = "value,type,role,detection,evidence,first_seen\n"
        self.hosts = h + ("evil.top,domain,exploit_delivery,yes,kit,2026-01-01\n"
                          "9.9.9.9,ipv4,c2,yes,c2,\nmaybe.top,domain,unclassified,no,?,\n"
                          "sdk.51.la,domain,legitimate_service,no,legit,\n")
        (d / "delivery-hosts.csv").write_text(self.hosts)
        (d / "historical-infrastructure.csv").write_text(
            h + "old.top,domain,historical_infrastructure,no,lure,2026-02-02\n")
        (d / "hashes.csv").write_text("sha256,role,detection,artifact,evidence\n"
                                      + "B" * 64 + ",malicious_file,yes,a.js,x\n")
        for n in ("confirmed", "observed", "reported", "historical"):
            (d / f"sites-{n}.csv").write_text(
                f"hostname,role,detection,evidence\nvittima-{n}.com,affected_site,yes,x\n"
                "evil.top,observed_site,no,x\n")

    def sync_ios(self):
        return m.sync(self.db, str(self.ios), log=lambda *_: None, kind="ios")

    def test_only_detectable_hosts_in_edl(self):
        self.assertEqual(self.sync_ios()["iocs"], 10)
        self.assertEqual(self.edl("domain", days="30"), ["evil.top"])
        self.assertEqual(self.edl("ip"), ["9.9.9.9"])
        # Vittime e servizi legittimi mai, neanche con le opzioni più permissive
        # e neanche se la fonte li marcasse per errore come rilevabili.
        self.assertEqual(set(self.edl("domain", ids="0")), {"evil.top", "maybe.top", "old.top"})
        self.assertEqual(set(self.edl("url", ids="0", domains="1")),
                         {"evil.top/", "maybe.top/", "old.top/"})

    def test_sources_are_independent(self):
        self.sync()
        self.sync_ios()
        self.assertEqual(self.sync()["removed"], 0)
        self.assertEqual(self.edl("ip", source="ios"), ["9.9.9.9"])
        self.assertEqual(self.edl("ip", source="csirt"), ["1.2.3.4", "5.6.7.8"])
        self.assertEqual(len(self.edl("ip")), 3)
        with self.assertRaises(ValueError):
            self.edl("ip", source="x")
        cfg = Namespace(db=self.db, source=str(self.dir / "manca"), ios_source=str(self.ios))
        done, failed = m.sync_all(cfg, log=lambda *_: None)
        self.assertEqual((list(done), list(failed)), (["ios"], ["csirt"]))
        self.assertEqual(len(self.edl("ip")), 3)

    def test_replace_and_bad_data(self):
        self.sync_ios()
        p = self.ios / "delivery-hosts.csv"
        for bad in ("", "altro,formato\n1,2\n"):
            p.write_text(bad)
            with self.assertRaises(ValueError):
                self.sync_ios()
            self.assertEqual(self.edl("domain"), ["evil.top"])
        p.write_text(self.hosts.replace("evil.top", "nuovo.top"))
        self.sync_ios()
        self.assertEqual(self.edl("domain"), ["nuovo.top"])

    def test_old_database_is_migrated(self):
        import sqlite3
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE events(uuid TEXT PRIMARY KEY, name TEXT, date TEXT,"
                       " timestamp TEXT, updated TEXT)")
            db.execute("INSERT INTO events VALUES('x','n','2020-01-01','1','2020-01-01')")
            db.commit()
        with closing(m.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT source FROM events").fetchone()[0], "csirt")


class Formats(unittest.TestCase):
    def test_csv_safe(self):
        self.assertEqual([m.csv_safe(v) for v in ("", "a", "=1+1", 0)], ["", "a", "'=1+1", "0"])

    def test_cases_shared_with_worker(self):
        cases = json.loads(Path(__file__).with_name("formats.json").read_text(encoding="utf-8"))
        for kind, pairs in cases.items():
            for value, expected in pairs:
                with self.subTest(kind=kind, value=value):
                    self.assertEqual(getattr(m, "edl_" + kind)(value), expected)

    def test_ip(self):
        for v in ("0.0.0.0/0", "127.0.0.1", "192.168.1.0/24", "224.0.0.1", "x", "::1"):
            self.assertIsNone(m.edl_ip(v), v)
        self.assertEqual(m.edl_ip("8.8.8.9/24"), "8.8.8.0/24")

    def test_domain(self):
        self.assertEqual(m.edl_domain("caffè.it"), "xn--caff-8oa.it")
        for v in ("1.2.3.4", "localhost", "a b.it", "http://a.it", "*.a.it"):
            self.assertIsNone(m.edl_domain(v), v)

    def test_url(self):
        self.assertEqual(m.edl_url("https://a.it:443/x y#f"), "a.it/x%20y")
        self.assertEqual(m.edl_url("http://1.2.3.4:8080/x"), "1.2.3.4:8080/x")
        for v in ("http://a.it/*", "http://10.0.0.1/x", "http://a.it/" + "x" * 300,
                  "http://a.it:bad/", "/solo/path"):
            self.assertIsNone(m.edl_url(v), v)


class Tls(unittest.TestCase):
    def test_untrusted_certificate_is_refused_with_help(self):
        err = m.URLError(m.ssl.SSLCertVerificationError(1, "unable to get local issuer"))
        with mock.patch.object(m, "urlopen", side_effect=err):
            with self.assertRaisesRegex(RuntimeError, "--ca-file"):
                m.read_source("https://x.invalid/", "manifest.json")

    def test_verification_always_on(self):
        ctx = m.tls_context()
        self.assertEqual(ctx.verify_mode, m.ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)


class Http(Base):
    def setUp(self):
        super().setUp()
        cfg = Namespace(db=self.db, source=str(self.dir), ios_source=None, allowlist=None, auth=None)
        handler = type("H", (m.Handler,), {"cfg": cfg, "log_message": lambda *a: None})
        self.cfg, self.srv = cfg, ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def get(self, path, **k):
        try:
            with urlopen(Request(f"http://127.0.0.1:{self.srv.server_port}{path}", **k)) as r:
                return r.status, r.read().decode()
        except HTTPError as e:
            with e:
                return e.code, e.read().decode()

    def test_http(self):
        self.assertEqual(self.get("/edl/ip.txt")[0], 503)
        self.assertEqual(self.get("/api/sync", method="POST")[0], 404)
        self.assertEqual(self.get("/api/sync", method="POST",
                                  headers={"X-Requested-With": "csirt-ioc"})[0], 200)
        self.assertEqual(self.get("/edl/ip.txt"), (200, "1.2.3.4\n5.6.7.8\n"))
        self.assertEqual(self.get("/edl/days=30/q=Malware/domain.txt")[1], "bad.com\nobj.com\n")
        for bad in ("/edl/days=x/ip.txt", "/edl/giorni=3/ip.txt", "/api/iocs?from=x"):
            self.assertEqual(self.get(bad)[0], 400, bad)
        self.assertEqual(self.get("/edl/hash.txt")[0], 404)
        d = json.loads(self.get("/api/iocs?type=sha256")[1])
        self.assertEqual((d["total"], d["rows"][0]["event"], d["rows"][0]["date"]),
                         (1, "Phishing", "2020-01-02"))
        self.assertIn("a.exe", self.get("/api/iocs.csv")[1])

    def test_auth(self):
        self.cfg.auth = "fw:pw"
        self.assertEqual(self.get("/")[0], 401)
        self.assertEqual(self.get("/", headers={"Authorization": "Basic Znc6cHc="})[0], 200)


if __name__ == "__main__":
    unittest.main()
