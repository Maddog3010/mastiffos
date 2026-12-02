import hashlib
import json
import os
import subprocess
import tempfile
import threading
import unittest
import urllib.request

from .helpers import sandbox
from . import test_api
from .test_update import NEXT, keypair, package
import build
import veroeffentlichen as publish
from basalt import config, online, update
from basalt.files import FileError


class Fake:
    """Ersetzt GitHub: Dateinamen und ihre Inhalte; eine Ausnahme steht für einen Fehler."""

    def __init__(self):
        self.files, self.asked = {}, []

    def __call__(self, url, limit):
        name = url.rsplit("/", 1)[1]
        self.asked.append(url)
        value = self.files.get(name, online.SearchError("Auf GitHub ist noch keine Version veröffentlicht."))
        if isinstance(value, Exception):
            raise value
        if len(value) > limit:
            raise online.SearchError("Die Antwort ist größer als erlaubt.")
        return value


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.data = package(self.base, self.cfg)          # legt auch Schlüsselpaar und update.pub an
        self.key = os.path.join(self.base, "release.key")
        self.now = 1_000_000
        self.github = Fake()
        self.web = update.Updates(self.cfg, threading.Lock())
        self.search = online.Search(self.cfg, self.web, get=self.github, clock=lambda: self.now)

    def release(self, version=NEXT, key=None, change=None, signed=None):
        target = os.path.join(self.base, "veroeffentlichung")
        publish.prepare(key or self.key, target, version, ["Neu & gut"])
        for name in publish.FILES:
            with open(os.path.join(target, name), "rb") as handle:
                self.github.files[name] = handle.read()
        if change:
            info = json.loads(self.github.files["neueste.json"])
            info.update(change)
            raw = json.dumps(info).encode()
            self.github.files["neueste.json"] = raw
            if signed:
                path = os.path.join(target, "neueste.json")
                with open(path, "wb") as handle:
                    handle.write(raw)
                publish.sign(self.key, path, path + ".sig")
                with open(path + ".sig", "rb") as handle:
                    self.github.files["neueste.json.sig"] = handle.read()

    def test_neue_version_suchen_laden_bereit(self):
        self.assertEqual(self.search.overview()["zustand"], "unbekannt")
        self.release()
        found = self.search.search()
        self.assertEqual((found["zustand"], found["angebot"]["version"], found["angebot"]["neu"]), ("neu", NEXT, ["Neu & gut"]))
        self.assertEqual(self.search.available(), NEXT)
        self.assertTrue(self.github.asked[0].startswith("https://github.com/Maddog3010/mastiffos/releases/latest/download/"))
        self.assertIsNone(self.web.overview()["bereit"])          # Suchen lädt nichts herunter
        self.assertEqual(self.search.download()["version"], NEXT)
        self.assertEqual(self.web.overview()["bereit"]["version"], NEXT)
        self.assertFalse(os.path.exists(self.web.trigger))        # installiert wird nie von selbst

    def test_aktuell_nur_nach_gelungener_frischer_suche(self):
        self.release(config.VERSION)
        self.assertEqual(self.search.search()["zustand"], "aktuell")
        self.now += online.FRESH + 1
        self.assertEqual(self.search.overview()["zustand"], "unbekannt")
        self.search.search()
        self.github.files["neueste.json"] = online.SearchError("GitHub ist nicht erreichbar.")
        result = self.search.search()
        self.assertEqual((result["zustand"], result["fehler"]), ("unbekannt", "GitHub ist nicht erreichbar."))
        with self.assertRaises(FileError):
            self.search.download()

    def test_noch_nichts_veroeffentlicht(self):
        result = self.search.search()
        self.assertEqual(result["zustand"], "unbekannt")
        self.assertIn("noch keine Version", result["fehler"])

    def test_aeltere_version_wird_nicht_angeboten(self):
        self.release("0.0.1")
        result = self.search.search()
        self.assertIsNone(result["angebot"])
        self.assertIsNone(self.search.available())
        with self.assertRaises(FileError):
            self.search.download()

    def test_fremder_schluessel_und_veraenderte_angaben(self):
        self.release(key=keypair(self.base, "fremd"))
        self.assertIn("nicht mit deinem Schlüssel", self.search.search()["fehler"])
        self.release(change={"version": "9.9.9"})
        self.assertIn("nicht mit deinem Schlüssel", self.search.search()["fehler"])
        self.assertIsNone(self.search.available())

    def test_fehlerhafte_aber_unterschriebene_angaben(self):
        for change in ({"produkt": "anderes"}, {"version": "neu"}, {"groesse": -1}, {"groesse": True},
                       {"groesse": 10 ** 9}, {"sha256": "x"}, {"neu": "text"}, {"datum": "<b>"}, {"format": 2}):
            self.release(change=change, signed=True)
            self.assertEqual(self.search.search()["fehler"], "Die Angaben auf GitHub sind fehlerhaft.", change)
        for raw in (b"[]", b"null", b"[" * 5000, b"\xff"):
            with self.assertRaises(online.SearchError):
                online.read_manifest(raw)

    def test_ausgetauschtes_paket(self):
        self.release()
        self.search.search()
        good = self.github.files["mastiffos.sh"]
        for bad in (good[:-1], good[:-1] + b"x", good + b"x"):
            self.github.files["mastiffos.sh"] = bad
            with self.assertRaises(FileError):
                self.search.download()
            self.assertIsNone(self.web.overview()["bereit"])

    def test_paket_mit_fremder_signatur_trotz_passender_pruefsumme(self):
        self.release()
        evil = package(self.base, self.cfg, key=keypair(self.base, "fremd"))
        self.release(change={"groesse": len(evil), "sha256": hashlib.sha256(evil).hexdigest()}, signed=True)
        self.github.files["mastiffos.sh"] = evil
        self.search.search()
        with self.assertRaises(FileError):
            self.search.download()
        self.assertIsNone(self.web.overview()["bereit"])

    def test_taeglich_und_abschaltbar(self):
        self.assertTrue(self.search.overview()["auto"])
        self.assertTrue(self.search.due())
        self.release(config.VERSION)
        self.search.search()
        self.assertFalse(self.search.due())
        self.now += online.INTERVAL
        self.assertTrue(self.search.due())
        self.search.set_auto(False)
        self.assertFalse(self.search.due())
        self.assertFalse(self.search.overview()["auto"])
        with self.assertRaises(FileError):
            self.search.set_auto("ja")
        self.search.set_auto(True)
        self.github.files.clear()
        self.search.search()
        self.now += online.RETRY
        self.assertTrue(self.search.due())

    def test_nur_https(self):
        for url in ("http://github.com/x", "file:///etc/passwd", "ftp://x/y"):
            with self.assertRaises(online.SearchError):
                online.fetch(url, 10)
        with self.assertRaises(online.SearchError):
            online.HttpsOnly().redirect_request(urllib.request.Request("https://a/b"), None, 302, "", {}, "http://a/b")


class PublishTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = folder.name
        self.key = os.path.join(self.base, "geheim", "release.key")

    def test_schluessel_wird_nie_ueberschrieben_oder_im_quellordner_angelegt(self):
        public = publish.create_key(self.key)
        self.assertIn("BEGIN PUBLIC KEY", public)
        self.assertEqual(os.stat(self.key).st_mode & 0o077, 0)
        with open(self.key, "rb") as handle:
            before = handle.read()
        with self.assertRaises(publish.Abort):
            publish.create_key(self.key)
        with open(self.key, "rb") as handle:
            self.assertEqual(handle.read(), before)
        with self.assertRaises(publish.Abort):
            publish.create_key(os.path.join(publish.ROOT, "release.key"))

    def test_paket_traegt_den_eigenen_schluessel_und_keinen_privaten(self):
        public = publish.create_key(self.key)
        target = os.path.join(self.base, "aus")
        publish.prepare(self.key, target, "1.2.3", ["a"])
        pub = os.path.join(self.base, "update.pub")
        with open(pub, "w") as handle:
            handle.write(public)
        with open(os.path.join(target, "mastiffos.sh"), "rb") as handle:
            payload, info = update.inspect(handle.read(), pub)
        self.assertEqual(info["version"], "1.2.3")
        out = os.path.join(self.base, "inhalt")
        update.extract(payload, out)
        with open(os.path.join(out, "update.pub")) as handle:
            self.assertEqual(handle.read(), public)
        for folder, _, names in os.walk(out):
            for name in names:
                with open(os.path.join(folder, name), "rb") as handle:
                    self.assertNotIn(b"PRIVATE KEY-----\n", handle.read(), name)
        self.assertTrue(os.path.isfile(os.path.join(out, "veroeffentlichen.py")))

    def github(self, fail=None):
        calls = []

        def call(method, url, token, body=None, content="application/json"):
            calls.append((method, url, body))
            if method == "GET":
                return (200 if fail == "vorhanden" else 404), None
            if url.endswith("/releases"):
                return 201, {"id": 7, "upload_url": "https://uploads.github.com/repos/a/b/releases/7/assets{?name,label}"}
            if "uploads.github.com" in url:
                return (500 if fail and url.endswith(fail) else 201), {}
            return (204, None) if method == "DELETE" else (200, {})
        return calls, call

    def test_installer_beilegen_und_hochladen(self):
        from basalt.config import VERSION
        publish.create_key(self.key)
        target = os.path.join(self.base, "aus"); publish.prepare(self.key, target, VERSION, ["a"])
        stick = os.path.join(self.base, "stick"); os.makedirs(stick)
        open(os.path.join(stick, "mastiffos-installer.iso"), "wb").write(b"iso")
        with self.assertRaises(publish.Abort): publish.add_installer(self.key, stick, target)         # json fehlt
        json.dump({"produkt": "mastiffos-installer", "version": "0.0.1"}, open(os.path.join(stick, "installer.json"), "w"))
        with self.assertRaises(publish.Abort): publish.add_installer(self.key, stick, target)         # falsche Version
        json.dump({"produkt": "mastiffos-installer", "version": VERSION}, open(os.path.join(stick, "installer.json"), "w"))
        publish.add_installer(self.key, stick, target)
        for name in publish.INSTALLER: self.assertTrue(os.path.isfile(os.path.join(target, name)), name)
        calls, call = self.github()
        publish.upload("t", target, "a/b", call)
        self.assertEqual([c[1].split("name=")[1] for c in calls[2:-1]], publish.FILES + publish.INSTALLER)

    def test_hochladen_erst_entwurf_dann_sichtbar(self):
        publish.create_key(self.key)
        target = os.path.join(self.base, "aus")
        publish.prepare(self.key, target, "1.2.3", ["a"])
        calls, call = self.github()
        self.assertIn("releases/tag/v1.2.3", publish.upload("t", target, "a/b", call))
        self.assertEqual([c[0] for c in calls], ["GET", "POST", "POST", "POST", "POST", "PATCH"])
        self.assertTrue(json.loads(calls[1][2])["draft"])
        self.assertEqual([c[1].split("name=")[1] for c in calls[2:5]], publish.FILES)
        self.assertEqual(json.loads(calls[5][2]), {"draft": False, "make_latest": "true"})
        calls, call = self.github(fail="neueste.json")
        with self.assertRaises(publish.Abort):
            publish.upload("t", target, "a/b", call)
        self.assertEqual(calls[-1][0], "DELETE")
        self.assertNotIn("PATCH", [c[0] for c in calls])
        calls, call = self.github(fail="vorhanden")
        with self.assertRaises(publish.Abort):
            publish.upload("t", target, "a/b", call)
        self.assertEqual(len(calls), 1)


class UpdateApiTests(unittest.TestCase):
    call = test_api.ApiTests.call
    login = test_api.ApiTests.login

    def setUp(self):
        test_api.ApiTests.setUp(self)
        self.data = package(self.base, self.cfg)
        target = os.path.join(self.base, "veroeffentlichung")
        publish.prepare(os.path.join(self.base, "release.key"), target, NEXT, ["Neu"])
        self.github = Fake()
        for name in publish.FILES:
            with open(os.path.join(target, name), "rb") as handle:
                self.github.files[name] = handle.read()
        self.server.app.online.get = self.github

    def test_ablauf_und_rechte(self):
        paths = ("/api/updates/search", "/api/updates/download", "/api/updates/auto")
        for path in paths:
            self.assertEqual(self.call("POST", path, {})[0].status, 401, path)
        self.login()
        for path in paths:
            self.assertEqual(self.call("POST", path, {}, {"X-Basalt": "0"})[0].status, 403, path)
        self.server.app.users.taken = lambda name: False
        self.server.app.users.add("anna", "annas-passwort", "benutzer")
        admin, self.cookie = self.cookie, None
        response, _ = self.call("POST", "/api/login", {"benutzer": "anna", "passwort": "annas-passwort"})
        self.cookie = response.headers["Set-Cookie"].split(";")[0]
        for path in paths:
            self.assertEqual(self.call("POST", path, {})[0].status, 403, path)
        self.assertEqual(self.call("GET", "/api/updates")[0].status, 403)
        self.assertEqual(self.github.asked, [])
        self.cookie = admin
        self.assertEqual(self.call("POST", "/api/updates/download", {})[0].status, 409)
        self.assertEqual(self.call("POST", "/api/updates/search", {})[1]["zustand"], "neu")
        self.assertEqual(self.call("GET", "/api/status")[1]["neue_version"], NEXT)
        self.assertEqual(self.call("POST", "/api/updates/download", {})[1]["version"], NEXT)
        overview = self.call("GET", "/api/updates")[1]
        self.assertEqual((overview["bereit"]["version"], overview["suche"]["zustand"]), (NEXT, "neu"))
        self.assertEqual(self.call("POST", "/api/updates/auto", {"an": False})[0].status, 200)
        self.assertFalse(self.call("GET", "/api/updates")[1]["suche"]["auto"])
        self.assertEqual(self.call("POST", "/api/updates/auto", {"an": 0})[0].status, 400)


if __name__ == "__main__":
    unittest.main()
