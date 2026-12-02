import hashlib, http.client, json, lzma, os, plistlib, sys, tempfile, threading, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "flasher"))
import mastiffos_flasher as f  # noqa: E402

GB = 10 ** 9
SD = f.medium("sdb", "/dev/sdb", "SD", 32 * GB, "usb", True)
SYS = f.medium("sda", "/dev/sda", "SSD", 500 * GB, "sata", False, True)


class Parser(unittest.TestCase):
    def test_lsblk(self):
        text = json.dumps({"blockdevices": [
            {"name": "sda", "path": "/dev/sda", "size": 500 * GB, "rm": False, "hotplug": False, "tran": "sata", "type": "disk", "model": "SSD",
             "children": [{"mountpoints": ["/"]}]},
            {"name": "sdb", "path": "/dev/sdb", "size": 32 * GB, "rm": True, "tran": "usb", "type": "disk", "vendor": "SanDisk", "model": "Ultra", "children": []},
            {"name": "loop0", "type": "loop", "size": 1}]})
        m = f.aus_lsblk(text)
        self.assertEqual([x["id"] for x in m], ["sda", "sdb"])
        self.assertTrue(m[0]["system"]); self.assertFalse(m[1]["system"]); self.assertTrue(m[1]["entfernbar"])

    def test_diskutil_und_windows(self):
        m = f.aus_diskutil({"WholeDisks": ["disk0", "disk4"]}, {"disk0": {"TotalSize": 500 * GB, "Internal": True},
                           "disk4": {"TotalSize": 32 * GB, "BusProtocol": "USB", "Removable": True}}, "disk0")
        self.assertTrue(m[0]["system"]); self.assertTrue(m[1]["entfernbar"])
        w = f.aus_windows(json.dumps([{"Number": 0, "Size": 500 * GB, "BusType": "NVMe", "IsSystem": True, "IsBoot": True},
                                      {"Number": 3, "Size": 16 * GB, "BusType": "USB", "FriendlyName": "Stick"}]))
        self.assertEqual(w[1]["pfad"], r"\\.\PhysicalDrive3"); self.assertTrue(w[0]["system"]); self.assertTrue(w[1]["entfernbar"])
        self.assertEqual(f.aus_windows(""), [])

    def test_eignung(self):
        need = 4 * GB
        self.assertIsNone(f.ungeeignet(SD, need))
        self.assertIn("System", f.ungeeignet(SYS, need))
        self.assertIn("wechselbar", f.ungeeignet(f.medium("x", "/dev/x", "", 32 * GB, "sata", False), need))
        self.assertIn("klein", f.ungeeignet(f.medium("y", "/dev/y", "", 2 * GB, "usb", True), need))
        self.assertIn("2 TB", f.ungeeignet(f.medium("z", "/dev/z", "", 3 * 1024 ** 4, "usb", True), need))


class Bild(unittest.TestCase):
    def test_liste(self):
        liste = {"os_list": [{"name": "Andere", "subitems": [{"name": f.OS_NAME, "url": "https://x/y.img.xz", "extract_size": "100",
                 "extract_sha256": "a" * 64, "image_download_size": "10", "release_date": "2026-01-01"}]}]}
        i = f.finde_image(liste)
        self.assertEqual((i["extract_size"], i["download_size"]), (100, 10))
        with self.assertRaises(f.Fehler): f.finde_image({"os_list": []})
        liste["os_list"][0]["subitems"][0]["url"] = "http://x/y.xz"
        with self.assertRaises(f.Fehler): f.finde_image(liste)

    def test_schreiben_und_pruefen(self):
        tmp = tempfile.mkdtemp()
        raw = os.urandom(5 * 1024 * 1024 + 123)
        xz = os.path.join(tmp, "a.img.xz"); open(xz, "wb").write(lzma.compress(raw))
        dev = os.path.join(tmp, "dev"); sha = hashlib.sha256(raw).hexdigest()
        stand = []
        f.schreibe_image(xz, dev, sha, len(raw), lambda a, b: stand.append(a), lambda: False)
        self.assertEqual(open(dev, "rb").read(), raw); self.assertEqual(stand[-1], len(raw))
        f.pruefe_medium(dev, len(raw), sha, lambda a, b: None, lambda: False)
        with self.assertRaises(f.Fehler): f.schreibe_image(xz, dev, "0" * 64, len(raw), lambda a, b: None, lambda: False)
        with self.assertRaises(f.Fehler): f.schreibe_image(xz, dev, sha, len(raw) + 1, lambda a, b: None, lambda: False)
        open(dev, "r+b").write(b"X")
        with self.assertRaises(f.Fehler): f.pruefe_medium(dev, len(raw), sha, lambda a, b: None, lambda: False)
        with self.assertRaises(f.Abbruch): f.schreibe_image(xz, dev, sha, len(raw), lambda a, b: None, lambda: True)

    def test_nur_https(self):
        with self.assertRaises(f.Fehler): f.hole("http://example.com/")
        with self.assertRaises(f.Fehler): f.lade_datei("file:///etc/passwd", "/tmp/x", 0, lambda a, b: None, lambda: False)


class Boot(unittest.TestCase):
    def boot(self, first=None):
        b = tempfile.mkdtemp()
        open(os.path.join(b, "cmdline.txt"), "w").write("console=serial0 root=/dev/mmcblk0p2 rootwait\n")
        open(os.path.join(b, "config.txt"), "w").write("")
        if first: open(os.path.join(b, "firstrun.sh"), "w").write(first)
        return b

    def test_vorbereiten(self):
        b = self.boot()
        cfg = f.karte.pruefen({"name": "nas", "zeitzone": "Europe/Berlin", "wlan": {"ssid": "Heim", "passwort": "geheim1234", "land": "DE"}})
        f.bereite_boot_vor(b, cfg, None)
        o = os.path.join(b, "mastiffos")
        for n in ("name", "wlan.nmconnection", "haken.sh", "erststart.sh", "aktuell.sh", "mastiffos.tar.gz", "aktuell"):
            self.assertTrue(os.path.exists(os.path.join(o, n)), n)
        self.assertEqual(os.stat(os.path.join(o, "wlan.nmconnection")).st_mode & 0o777, 0o600)
        cmd = open(os.path.join(b, "cmdline.txt")).read()
        self.assertEqual(cmd.count("\n"), 1); self.assertIn("systemd.run=", cmd); self.assertIn("ieee80211_regdomain=DE", cmd)
        self.assertIn("haken.sh", open(os.path.join(b, "firstrun.sh")).read())
        f.bereite_boot_vor(b, cfg, None)          # zweimal ändert nichts
        self.assertEqual(open(os.path.join(b, "cmdline.txt")).read().count("systemd.run="), 1)
        self.assertEqual(open(os.path.join(b, "cmdline.txt")).read().count("ieee80211_regdomain"), 1)

    def test_imager_firstrun_bleibt(self):
        b = self.boot("#!/bin/bash\nset +e\necho imager\n")
        f.bereite_boot_vor(b, f.karte.pruefen({}), None)
        t = open(os.path.join(b, "firstrun.sh")).read().split("\n")
        self.assertIn("haken.sh", t[1]); self.assertIn("echo imager", t)

    def test_keine_bootpartition(self):
        with self.assertRaises(f.Fehler): f.bereite_boot_vor(tempfile.mkdtemp(), f.karte.pruefen({}), None)

    def test_mit_mastiffos_sh(self):
        b = self.boot(); sh = os.path.join(tempfile.mkdtemp(), "m.sh"); open(sh, "w").write("#!/bin/sh\n")
        f.bereite_boot_vor(b, f.karte.pruefen({}), sh)
        o = os.path.join(b, "mastiffos"); self.assertTrue(os.path.exists(os.path.join(o, "mastiffos.sh"))); self.assertFalse(os.path.exists(os.path.join(o, "mastiffos.tar.gz")))


class FakePlattform:
    def __init__(self, boot): self.boot, self.log = boot, []
    def freigeben(self, m): self.log.append("frei")
    def boot_finden(self, m): return self.boot, lambda: self.log.append("aus")


class Ablauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.raw = os.urandom(300000)
        self.xz = os.path.join(self.tmp, "cache", "img.img.xz"); os.makedirs(os.path.dirname(self.xz))
        open(self.xz, "wb").write(lzma.compress(self.raw))
        self.dev = os.path.join(self.tmp, "dev"); open(self.dev, "wb").close()
        self.boot = os.path.join(self.tmp, "boot"); os.makedirs(self.boot)
        open(os.path.join(self.boot, "cmdline.txt"), "w").write("a\n"); open(os.path.join(self.boot, "config.txt"), "w").write("")
        self.liste = {"os_list": [{"name": f.OS_NAME, "url": "https://x/img.img.xz", "extract_size": len(self.raw), "extract_sha256": hashlib.sha256(self.raw).hexdigest(),
                                   "image_download_size": os.path.getsize(self.xz)}]}
        self._hole, self._min = f.hole, f.MIN_RESERVE
        f.hole = lambda url, *a, **k: json.dumps(self.liste).encode()
        f.MIN_RESERVE = 0
        self.addCleanup(lambda: (setattr(f, "hole", self._hole), setattr(f, "MIN_RESERVE", self._min)))
        self.m = f.medium("fake1", self.dev, "Fake", 10 * GB, "usb", True)
        self.plat = FakePlattform(self.boot)

    def auftrag(self, admin=True, geraete=None):
        return f.Auftrag(self.plat, os.path.join(self.tmp, "cache"), geraete=geraete or (lambda: [self.m, SYS]), admin=lambda: admin)

    def test_voll(self):
        a = self.auftrag(); a.starten("fake1", "fake1", {"name": "nas"}, offline=True, synchron=True)
        s = a.status(); self.assertTrue(s["fertig"], s); self.assertIsNone(s["fehler"])
        self.assertEqual(open(self.dev, "rb").read(), self.raw)
        self.assertTrue(os.path.exists(os.path.join(self.boot, "mastiffos", "haken.sh"))); self.assertEqual(self.plat.log, ["frei", "aus"])

    def test_sicherheit(self):
        with self.assertRaises(f.Fehler): self.auftrag(admin=False).starten("fake1", "fake1", {}, synchron=True)
        with self.assertRaises(f.Fehler): self.auftrag().starten("fake1", "falsch", {}, synchron=True)
        a = self.auftrag(); a.starten("sda", "sda", {}, offline=True, synchron=True)       # Systemplatte
        self.assertIn("nicht beschrieben", a.status()["fehler"]); self.assertEqual(open(self.dev, "rb").read(), b"")
        a = self.auftrag(); a.starten("weg", "weg", {}, offline=True, synchron=True); self.assertIn("nicht mehr gefunden", a.status()["fehler"])
        with self.assertRaises(f.karte.Fehler): self.auftrag().starten("fake1", "fake1", {"name": "Falsch Name"}, synchron=True)

    def test_geraet_wechselt_vor_schreiben(self):
        stand = {"n": 0}
        def geraete():
            stand["n"] += 1
            return [self.m] if stand["n"] == 1 else [dict(self.m, system=True)]
        a = self.auftrag(geraete=geraete); a.starten("fake1", "fake1", {}, offline=True, synchron=True)
        self.assertIn("verändert", a.status()["fehler"]); self.assertEqual(open(self.dev, "rb").read(), b"")


class Web(unittest.TestCase):
    def setUp(self):
        self.a = f.Auftrag(Plat := FakePlattform(tempfile.mkdtemp()), tempfile.mkdtemp(), geraete=lambda: [SD, SYS], admin=lambda: True)
        self.s = f.server(self.a); threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.shutdown); self.addCleanup(self.s.server_close)

    def req(self, m, p, body=None, token=True, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.s.server_port); h = {"X-Token": self.s.token} if token else {}
        if host: h["Host"] = host
        c.request(m, p, json.dumps(body) if body is not None else None, h); r = c.getresponse(); d = r.read(); return r.status, d

    def test_seiten(self):
        st, d = self.req("GET", "/", token=False); self.assertEqual(st, 200); self.assertIn(self.s.token.encode(), d); self.assertNotIn(b"@TOKEN@", d)
        self.assertEqual(self.req("GET", "/api/medien", token=False)[0], 403)
        self.assertEqual(self.req("GET", "/api/medien", host="evil.example")[0], 403)
        st, d = self.req("GET", "/api/medien"); m = json.loads(d)["medien"]
        self.assertIsNone(m[0]["grund"]); self.assertTrue(m[1]["grund"])
        self.assertEqual(self.req("POST", "/api/pruefen", {"einstellungen": {"name": "Böse!"}})[0], 400)
        self.assertEqual(self.req("POST", "/api/pruefen", {"einstellungen": {"name": "nas"}})[0], 200)
        self.assertEqual(self.req("POST", "/api/start", {"ziel": "sdb", "bestaetigung": "x"})[0], 400)
        self.assertEqual(json.loads(self.req("GET", "/api/status")[1])["laeuft"], False)

    def test_html_ohne_innerhtml(self):
        self.assertNotIn("innerHTML", open(os.path.join(ROOT, "flasher", "flasher.html"), encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()


class X86(unittest.TestCase):
    def test_roh_und_datei_info(self):
        tmp = tempfile.mkdtemp(); raw = os.urandom(9 * 1024 * 1024 + 7)
        iso = os.path.join(tmp, "a.iso"); open(iso, "wb").write(raw); dev = os.path.join(tmp, "dev"); open(dev, "wb").close()
        i = f.datei_info(iso); self.assertEqual(i["extract_size"], len(raw))
        f.schreibe_roh(iso, dev, i["extract_sha256"], len(raw), lambda a, b: None, lambda: False)
        self.assertEqual(open(dev, "rb").read(), raw)
        with self.assertRaises(f.Fehler): f.schreibe_roh(iso, dev, "0" * 64, len(raw), lambda a, b: None, lambda: False)
        with self.assertRaises(f.Abbruch): f.schreibe_roh(iso, dev, i["extract_sha256"], len(raw), lambda a, b: None, lambda: True)

    def test_installer_json(self):
        orig = f.hole
        try:
            f.hole = lambda url, *a, **k: json.dumps({"produkt": "mastiffos-installer", "format": 1, "version": "0.50.0", "groesse": 5, "sha256": "b" * 64}).encode()
            i = f.finde_installer("https://x/y"); self.assertTrue(i["url"].endswith("/mastiffos-installer.iso")); self.assertEqual(i["extract_size"], 5)
            f.hole = lambda url, *a, **k: b'{"produkt": "anders"}'
            with self.assertRaises(f.Fehler): f.finde_installer("https://x/y")
        finally:
            f.hole = orig

    def test_auftrag_iso(self):
        tmp = tempfile.mkdtemp(); raw = os.urandom(200000); iso = os.path.join(tmp, "i.iso"); open(iso, "wb").write(raw)
        dev = os.path.join(tmp, "dev"); open(dev, "wb").close()
        m = f.medium("fake1", dev, "Fake", 10 * GB, "usb", True)
        plat = type("P", (), {"freigeben": lambda s, m: None, "auswerfen": lambda s, m: None})()
        a = f.Auftrag(plat, tmp, geraete=lambda: [m, SYS], admin=lambda: True)
        with self.assertRaises(f.Fehler): a.starten("fake1", "fake1", {}, typ="pi", iso=iso)
        a.starten("fake1", "fake1", {}, typ="x86", iso=iso, synchron=True)
        s = a.status(); self.assertTrue(s["fertig"], s); self.assertIn("Medium", s["text"]); self.assertEqual(open(dev, "rb").read(), raw)
        a.starten("sda", "sda", {}, typ="x86", iso=iso, synchron=True); self.assertIn("nicht beschrieben", a.status()["fehler"])
