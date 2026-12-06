import json, os, time, unittest
from unittest import mock

from basalt import laufwerk
from basalt.files import FileError

from . import helpers

LSBLK = {"blockdevices": [
    {"name": "mmcblk0", "size": 128 * 10 ** 9, "type": "disk", "children": [{"name": "mmcblk0p2", "type": "part", "mountpoint": "/", "fstype": "ext4"}]},
    {"name": "sda", "size": 123 * 10 ** 9, "type": "disk", "tran": "usb", "rm": True, "model": "SanDisk", "children": [
        {"name": "sda1", "size": 120 * 10 ** 9, "type": "part", "fstype": "exfat", "label": "STICK", "uuid": "AAAA-1111"}]},
    {"name": "sdb", "size": 2 * 10 ** 12, "type": "disk", "tran": "sata", "rm": False, "model": "Platte", "children": []},
    {"name": "sdc", "size": 2 * 10 ** 12, "type": "disk", "tran": "sata", "children": [
        {"name": "sdc1", "type": "part", "fstype": "btrfs", "label": "MastiffOS-Daten", "uuid": "p1"}]},
    {"name": "sdd", "size": 10 ** 12, "type": "disk", "tran": "sata", "children": [
        {"name": "sdd1", "type": "part", "fstype": "ext4", "uuid": "u-sys", "mountpoint": "/mnt/fremd"}]}]}


class Fake:
    def __init__(self, cfg, mount_ok=True):
        self.cfg, self.calls, self.mount_ok = cfg, [], mount_ok
        self.lsblk = json.loads(json.dumps(LSBLK))

    def __call__(self, args, **kw):
        self.calls.append(list(args))
        if args[0] == "lsblk":
            return mock.Mock(returncode=0, stdout=json.dumps(self.lsblk), stderr="")
        if args[0] == "mount":
            return mock.Mock(returncode=0 if self.mount_ok else 32, stdout="", stderr="" if self.mount_ok else "kaputt")
        if args[0] == "mkfs.ext4" or args[0] == "mkfs.btrfs":
            for d in self.lsblk["blockdevices"]:
                if d["name"] == "sdb":
                    d["children"] = [{"name": "sdb1", "type": "part", "fstype": args[0].split(".")[1], "label": "neu", "uuid": "new-uuid", "size": 1}]
        return mock.Mock(returncode=0, stdout="", stderr="")


class LaufwerkTests(unittest.TestCase):
    def setUp(self):
        base, self.cfg = helpers.sandbox(self)
        self.cfg["fstab"] = os.path.join(base, "fstab")
        open(self.cfg["fstab"], "w").write("proc /proc proc defaults 0 0\n")
        self.run = Fake(self.cfg)
        self.folder = os.path.join(self.cfg["state_dir"], "laufwerk-auftrag"); os.makedirs(self.folder)

    def auftrag(self, text, alt=0):
        p = os.path.join(self.folder, "aktion"); open(p, "w").write(text + "\n")
        if alt: os.utime(p, (time.time() - alt,) * 2)

    def status(self):
        return json.load(open(os.path.join(self.cfg["status_dir"], "laufwerk.json")))

    def go(self, text, alt=0):
        self.auftrag(text, alt)
        return laufwerk.apply(self.cfg, self.run)

    def test_liste_schuetzt_system_und_pool(self):
        d = {x["name"]: x for x in laufwerk.laufwerke(self.cfg, self.run)}
        self.assertNotIn("mmcblk0", d)
        self.assertTrue(d["sda"]["formatierbar"] and d["sdb"]["formatierbar"])
        self.assertIn("Pool", d["sdc"]["grund"]); self.assertFalse(d["sdc"]["formatierbar"])
        self.assertIn("System", d["sdd"]["grund"]); self.assertFalse(d["sdd"]["partitionen"][0]["einbindbar"])
        self.assertTrue(d["sda"]["partitionen"][0]["einbindbar"])

    def test_einbinden_schreibt_fstab_und_bindet(self):
        with mock.patch("os.chown"):
            self.go("einbinden sda1 Stick")
        self.assertEqual(self.status()["zustand"], "fertig")
        tab = open(self.cfg["fstab"]).read()
        self.assertIn("UUID=AAAA-1111", tab); self.assertIn("nofail", tab); self.assertIn("uid=", tab); self.assertIn("# basalt-laufwerk", tab)
        self.assertIn(["mount", os.path.join(self.cfg["data_dir"], "Laufwerke", "Stick")], self.run.calls)

    def test_einbinden_fehler_rollt_zurueck(self):
        self.run = Fake(self.cfg, mount_ok=False)
        with mock.patch("os.chown"):
            self.go("einbinden sda1 Stick")
        self.assertEqual(self.status()["zustand"], "fehler")
        self.assertEqual(open(self.cfg["fstab"]).read(), "proc /proc proc defaults 0 0\n")
        self.assertFalse(os.path.exists(os.path.join(self.cfg["data_dir"], "Laufwerke", "Stick")))

    def test_systempartition_wird_abgelehnt(self):
        self.go("einbinden sdd1 X"); self.assertEqual(self.status()["zustand"], "fehler")
        self.go("einbinden sdc1 X"); self.assertEqual(self.status()["zustand"], "fehler")
        self.assertNotIn("mount", [c[0] for c in self.run.calls])

    def test_doppelter_name(self):
        with mock.patch("os.chown"):
            self.go("einbinden sda1 Stick"); self.go("einbinden sda1 Stick")
        self.assertEqual(self.status()["zustand"], "fehler")
        self.assertEqual(open(self.cfg["fstab"]).read().count("basalt-laufwerk"), 1)

    def test_loesen(self):
        with mock.patch("os.chown"):
            self.go("einbinden sda1 Stick")
        with mock.patch("os.path.ismount", return_value=True):
            self.go("loesen Stick")
        self.assertEqual(self.status()["zustand"], "fertig")
        self.assertNotIn("basalt-laufwerk", open(self.cfg["fstab"]).read())
        self.assertIn("proc /proc", open(self.cfg["fstab"]).read())
        self.go("loesen Fremd"); self.assertEqual(self.status()["zustand"], "fehler")

    def test_formatieren(self):
        with mock.patch("os.chown"):
            self.go("formatieren sdb ext4 Daten")
        self.assertEqual(self.status()["zustand"], "fertig", self.status())
        names = [c[0] for c in self.run.calls]
        self.assertLess(names.index("wipefs"), names.index("sfdisk")); self.assertLess(names.index("sfdisk"), names.index("mkfs.ext4"))
        self.assertIn(["mkfs.ext4", "-F", "-L", "Daten", "/dev/sdb1"], self.run.calls)
        self.assertIn("UUID=new-uuid", open(self.cfg["fstab"]).read())

    def test_formatieren_schuetzt(self):
        for ziel in ("sdc", "sdd", "mmcblk0", "sdx"):
            self.go("formatieren %s ext4 Daten" % ziel)
            self.assertEqual(self.status()["zustand"], "fehler", ziel)
        self.assertNotIn("wipefs", [c[0] for c in self.run.calls])

    def test_ungueltige_auftraege(self):
        for text in ("formatieren sdb ntfs Daten", "formatieren sdb ext4 ../x", "formatieren ../etc ext4 a", "rm -rf /", "einbinden sda1", "loesen a b", ""):
            self.go(text); self.assertEqual(self.status()["zustand"], "fehler", text)
        self.go("einbinden sda1 Stick", alt=3600); self.assertEqual(self.status()["zustand"], "fehler")
        self.assertEqual(laufwerk.apply(self.cfg, self.run), "Kein Auftrag.")
        self.assertEqual([c[0] for c in self.run.calls if c[0] not in ("lsblk",)], [])

    def test_web_formatieren(self):
        w = laufwerk.Laufwerke(self.cfg, self.run)
        with self.assertRaises(FileError): w.formatieren("sdb", "ext4", "Daten", "falsch")
        with self.assertRaises(FileError): w.formatieren("sdc", "ext4", "Daten", "sdc")
        with self.assertRaises(FileError): w.formatieren("sdb", "ntfs", "Daten", "sdb")
        with self.assertRaises(FileError): w.formatieren("sdb", "ext4", "../Daten", "sdb")
        self.assertFalse(os.path.exists(os.path.join(self.folder, "aktion")))
        w.formatieren("sdb", "ext4", "Daten", "sdb")
        self.assertEqual(open(os.path.join(self.folder, "aktion")).read().strip(), "formatieren sdb ext4 Daten")

    def test_web_einbinden_und_loesen(self):
        w = laufwerk.Laufwerke(self.cfg, self.run)
        with self.assertRaises(FileError): w.einbinden("sdd1", "X")
        w.einbinden("sda1", "Stick"); self.assertIn("einbinden sda1 Stick", open(os.path.join(self.folder, "aktion")).read())
        w.loesen("Stick"); self.assertIn("loesen Stick", open(os.path.join(self.folder, "aktion")).read())
        self.assertTrue(w.overview()["erkennung"])


if __name__ == "__main__":
    unittest.main()
