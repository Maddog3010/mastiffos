import hashlib, json, os, time, unittest
from unittest import mock

from basalt import stickbau
from basalt.files import FileError

from . import helpers

LSBLK = {"blockdevices": [
    {"name": "sda", "size": 500 * 10 ** 9, "type": "disk", "tran": "sata", "rm": False, "hotplug": False,
     "children": [{"name": "sda1", "type": "part", "mountpoint": "/"}]},
    {"name": "sdb", "size": 16 * 10 ** 9, "type": "disk", "tran": "usb", "rm": True, "hotplug": True, "model": "Stick", "children": []},
    {"name": "sdc", "size": 16 * 10 ** 9, "type": "disk", "tran": "usb", "rm": True, "hotplug": True,
     "children": [{"name": "sdc1", "type": "part", "mountpoint": "/mnt/daten"}]},
    {"name": "sdd", "size": 1000, "type": "disk", "tran": "usb", "rm": True, "hotplug": True, "children": []}]}


def fake_run(args, **kw):
    fake_run.calls.append(args)
    return mock.Mock(returncode=0, stdout=json.dumps(LSBLK) if args[0] == "lsblk" else "")


class StickTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch("basalt.update.verify"); self.verify = p.start(); self.addCleanup(p.stop)
        base, self.cfg = helpers.sandbox(self)
        self.cfg["usb_dir"] = os.path.join(base, "usb")
        fake_run.calls = []
        self.folder = os.path.join(self.cfg["state_dir"], "stick-auftrag"); os.makedirs(self.folder)
        self.dev = os.path.join(base, "dev"); open(self.dev, "wb").close()
        self.raw = os.urandom(300000); self.sha = hashlib.sha256(self.raw).hexdigest()

    def auftrag(self, name="sdb", size=None, sha=None, text=None, alt=0):
        open(os.path.join(self.folder, "mastiffos-installer.iso"), "wb").write(self.raw)
        p = os.path.join(self.folder, "aktion")
        open(p, "w").write(text or "schreiben %s %d %s\n" % (name, size or len(self.raw), sha or self.sha))
        if alt: os.utime(p, (time.time() - alt,) * 2)

    def status(self):
        return json.load(open(os.path.join(self.cfg["status_dir"], "stick.json")))

    def test_liste(self):
        d = {x["name"]: x for x in stickbau.disks(self.cfg, fake_run)}
        self.assertEqual(set(d), {"sda", "sdb", "sdc", "sdd"})
        self.assertIn("USB", d["sda"]["grund"]); self.assertIsNone(d["sdb"]["grund"]); self.assertIn("System", d["sdc"]["grund"])

    def run_apply(self):
        real = open
        def fake_open(path, mode="r", *a, **k):
            return real(self.dev if str(path) == "/dev/sdb" else path, mode, *a, **k)
        with mock.patch("builtins.open", fake_open):
            return stickbau.apply(self.cfg, fake_run)

    def test_schreiben(self):
        self.auftrag(); self.assertEqual(self.run_apply(), "Fertig.")
        self.assertEqual(open(self.dev, "rb").read(), self.raw); self.assertEqual(self.status()["zustand"], "fertig")
        self.assertFalse(os.path.exists(os.path.join(self.folder, "mastiffos-installer.iso")))

    def test_verweigert(self):
        for name in ("sda", "sdc", "sdd", "sdz"):
            self.auftrag(name); self.run_apply()
            self.assertEqual(self.status()["zustand"], "fehler", name); self.assertEqual(open(self.dev, "rb").read(), b"", name)
        self.auftrag(sha="0" * 64); self.run_apply(); self.assertEqual(self.status()["zustand"], "fehler")
        self.auftrag(text="schreiben sdb/../x 5 " + self.sha); self.run_apply(); self.assertEqual(self.status()["zustand"], "fehler")
        self.auftrag(alt=2000); self.run_apply(); self.assertEqual(self.status()["zustand"], "fehler")
        self.assertEqual(open(self.dev, "rb").read(), b"")

    def test_kein_auftrag(self):
        self.assertEqual(stickbau.apply(self.cfg, fake_run), "Kein Auftrag.")

    def test_web_start(self):
        iso = self.raw; info = json.dumps({"produkt": "mastiffos-installer", "format": 1, "version": "1", "groesse": len(iso), "sha256": self.sha}).encode()
        calls = []
        def opener(url, limit, seconds):
            calls.append(url)
            return info if url.endswith(".json") else b"sig" if url.endswith(".sig") else iso
        s = stickbau.Stick(self.cfg, fake_run, opener)
        with mock.patch("basalt.stickbau.disks", return_value=[{"name": "sdb", "groesse": 16 * 10 ** 9, "grund": None, "bezeichnung": "x"}, {"name": "sda", "groesse": 1, "grund": "x", "bezeichnung": "y"}]):
            with self.assertRaises(FileError): s.start("sdb", "falsch")
            with self.assertRaises(FileError): s.start("sda", "sda")
            with self.assertRaises(FileError): s.start("../x", "../x")
            s.start("sdb", "sdb")
            for _ in range(200):
                if os.path.exists(os.path.join(self.folder, "aktion")): break
                time.sleep(0.02)
        aktion = open(os.path.join(self.folder, "aktion")).read().split()
        self.assertEqual(aktion, ["schreiben", "sdb", str(len(iso)), self.sha])
        self.assertEqual(open(os.path.join(self.folder, "mastiffos-installer.iso"), "rb").read(), iso)
        self.assertTrue(all(c.startswith("https://") for c in calls))

    def test_web_unterschrift_falsch(self):
        from basalt import update
        self.verify.side_effect = update.UpdateError("x")
        s = stickbau.Stick(self.cfg, fake_run, lambda url, l, t: b"{}")
        with mock.patch("basalt.stickbau.disks", return_value=[{"name": "sdb", "groesse": 16 * 10 ** 9, "grund": None, "bezeichnung": "x"}]):
            s.start("sdb", "sdb")
            for _ in range(100):
                if s.job["zustand"] != "laeuft": break
                time.sleep(0.02)
        self.assertEqual(s.job["zustand"], "fehler"); self.assertIn("unterschrieben", s.job["text"])
        self.assertFalse(os.path.exists(os.path.join(self.folder, "aktion")))

    def test_web_falsche_summe(self):
        info = json.dumps({"produkt": "mastiffos-installer", "format": 1, "version": "1", "groesse": 3, "sha256": "a" * 64}).encode()
        s = stickbau.Stick(self.cfg, fake_run, lambda url, l, t: info if url.endswith(".json") else b"sig" if url.endswith(".sig") else b"abc")
        with mock.patch("basalt.stickbau.disks", return_value=[{"name": "sdb", "groesse": 16 * 10 ** 9, "grund": None, "bezeichnung": "x"}]):
            s.start("sdb", "sdb")
            for _ in range(100):
                if s.job["zustand"] != "laeuft": break
                time.sleep(0.02)
        self.assertEqual(s.job["zustand"], "fehler"); self.assertIn("Prüfsumme", s.job["text"])
        self.assertFalse(os.path.exists(os.path.join(self.folder, "aktion")))


if __name__ == "__main__":
    unittest.main()
