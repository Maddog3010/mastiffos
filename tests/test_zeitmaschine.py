import os
import subprocess
import unittest

from basalt import apply
from basalt.files import FileError, Store
from basalt.shares import Shares, sanitize
from tests.helpers import sandbox


class ZeitmaschineTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.cfg["avahi_datei"] = os.path.join(self.base, "avahi", "mastiffos-zeitmaschine.service")
        os.makedirs(os.path.dirname(self.cfg["avahi_datei"]))
        self.fruit = os.path.join(self.base, "fruit.so")
        open(self.fruit, "w").close()
        self.cfg["fruit_modules"] = [self.fruit]
        self.store = Store(self.cfg["data_dir"])
        self.shares = Shares(self.store, self.cfg["state_dir"], self.cfg["status_dir"])
        self.calls = []

    def command(self, args, **kwargs):
        self.calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    def conf(self):
        with open(self.cfg["smb_conf"], encoding="utf-8") as handle:
            return handle.read()

    def test_einstellungen_werden_geprueft(self):
        self.shares.add("Mac")
        self.shares.update("Mac", zeitmaschine=True, tm_gb=500)
        share = self.shares.load()["freigaben"][0]
        self.assertEqual((share["zeitmaschine"], share["tm_gb"]), (True, 500))
        for bad in (-1, 100001, 1.5, "5", True):
            with self.assertRaises(FileError):
                self.shares.update("Mac", tm_gb=bad)
        self.shares.update("Mac", read_only=True, zeitmaschine=False)
        with self.assertRaises(FileError):
            self.shares.update("Mac", zeitmaschine=True)           # nur lesen und Backup passen nicht zusammen
        self.assertEqual(sanitize({"freigaben": [{"name": "x", "zeitmaschine": "ja", "tm_gb": "9"}]})["freigaben"][0]["tm_gb"], 0)

    def test_samba_und_bonjour(self):
        self.shares.add("Mac")
        self.shares.add("Dokumente")
        self.shares.update("Mac", zeitmaschine=True, tm_gb=250)
        status = apply.run(self.cfg, command=self.command)
        self.assertIsNone(status["fehler"])
        text = self.conf()
        sections = {block.split("]")[0]: block for block in text.split("[")[1:]}
        part = sections["Mac"]
        self.assertIn("vfs objects = catia fruit streams_xattr", part)
        self.assertIn("fruit:time machine = yes", part)
        self.assertIn("fruit:time machine max size = 250G", part)
        self.assertNotIn("fruit", sections["Dokumente"])
        with open(self.cfg["avahi_datei"], encoding="utf-8") as handle:
            xml = handle.read()
        self.assertIn("dk0=adVN=Mac,adVF=0x82", xml)
        self.assertIn("_adisk._tcp", xml)
        self.assertEqual(status["zeitmaschine"], {"moeglich": True, "freigaben": ["Mac"]})
        overview = self.shares.overview()
        self.assertTrue(overview["zeitmaschine_moeglich"])
        self.assertTrue(next(s for s in overview["freigaben"] if s["name"] == "Mac")["tm_aktiv"])

    def test_ohne_unbegrenzt_und_wieder_aus(self):
        self.shares.add("Mac")
        self.shares.update("Mac", zeitmaschine=True)
        apply.run(self.cfg, command=self.command)
        self.assertNotIn("max size", self.conf())
        self.shares.update("Mac", zeitmaschine=False)
        apply.run(self.cfg, command=self.command)
        self.assertNotIn("fruit", self.conf())
        self.assertFalse(os.path.exists(self.cfg["avahi_datei"]))             # Bonjour-Eintrag verschwindet

    def test_ohne_samba_erweiterung(self):
        self.cfg["fruit_modules"] = [os.path.join(self.base, "gibtsnicht.so")]
        self.shares.add("Mac")
        self.shares.update("Mac", zeitmaschine=True)
        status = apply.run(self.cfg, command=self.command)
        self.assertIsNone(status["fehler"])
        self.assertNotIn("fruit", self.conf())                                # normale Freigabe, kein kaputtes Samba
        self.assertFalse(status["zeitmaschine"]["moeglich"])
        self.assertFalse(os.path.exists(self.cfg["avahi_datei"]))
        self.assertFalse(self.shares.overview()["zeitmaschine_moeglich"])

    def test_namen_im_bonjour_eintrag_sind_sicher(self):
        xml = apply.avahi_xml(["A&B", "x<y"])
        self.assertIn("A&amp;B", xml)
        self.assertIn("x&lt;y", xml)
        self.assertIn("dk1=", xml)


if __name__ == "__main__":
    unittest.main()
