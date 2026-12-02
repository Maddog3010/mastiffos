import gzip, os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, "image")
sys.path.insert(0, IMG)
import karte, stick  # noqa: E402


class Stick(unittest.TestCase):
    def test_preseed(self):
        t = stick.preseed("nas-1", "Europe/Vienna")
        self.assertIn("netcfg/get_hostname string nas-1", t); self.assertIn("time/zone string Europe/Vienna", t); self.assertNotIn("@", t.replace("@", "", 0) if False else "".join(c for c in t if c == "@"))

    def test_sicher_kein_laufwerk_vorbelegt(self):
        t = stick.preseed()
        for verboten in ("partman-auto/disk", "partman/confirm", "partman-auto/method", "partman-partitioning", "debconf/priority", "passwd/user", "passwd/root-password"):
            self.assertNotIn(verboten + " ", t.replace("passwd/root-login", ""), verboten)
        self.assertIn("late_command", t)

    def test_eingaben_geprueft(self):
        for args in (("Falsch Name",), ("ok", "../x"), ("ok", "Europe/Berlin", "xx"), ("ok", "Europe/Berlin", "de_DE.UTF-8", "DE!")):
            with self.assertRaises(karte.Fehler): stick.preseed(*args)

    def test_cpio_format(self):
        c = stick.cpio_newc([("preseed.cfg", b"abc", 0o100644)])
        self.assertTrue(c.startswith(b"070701")); self.assertIn(b"TRAILER!!!", c); self.assertEqual(len(c) % 4, 0)
        self.assertEqual(c[110:110 + 12], b"preseed.cfg\0")
        self.assertEqual(c[int(c[54:62], 16) * 0 + 124:127], b"abc")       # Daten nach Name, auf 4 Byte ausgerichtet

    def test_initrd_anhaengen(self):
        alt = gzip.compress(b"altes archiv")
        neu = stick.initrd_mit(alt, [("preseed.cfg", b"x", 0o100644)])
        self.assertTrue(neu.startswith(alt))
        import io
        self.assertIn(b"preseed.cfg", gzip.decompress(neu[len(alt):]))
        self.assertTrue(gzip.decompress(neu).startswith(b"altes archiv"))      # aneinandergehängte gzip-Teile

    def test_cpio_mit_system_cpio(self):
        import shutil
        if not shutil.which("cpio"):
            self.skipTest("cpio fehlt")
        d = tempfile.mkdtemp(); open(os.path.join(d, "a.cpio"), "wb").write(stick.cpio_newc([("preseed.cfg", b"hallo", 0o100644)]))
        r = subprocess.run(["cpio", "-it", "-F", os.path.join(d, "a.cpio")], capture_output=True, text=True)
        self.assertIn("preseed.cfg", r.stdout)

    def test_cli_und_skript(self):
        d = tempfile.mkdtemp(); p = os.path.join(d, "p.cfg")
        self.assertEqual(subprocess.run([sys.executable, os.path.join(IMG, "stick.py"), "preseed", p, "--name", "x y"], capture_output=True).returncode, 1)
        self.assertEqual(subprocess.run([sys.executable, os.path.join(IMG, "stick.py"), "preseed", p], capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run(["bash", "-n", os.path.join(IMG, "stick-bauen.sh")]).returncode, 0)
        r = subprocess.run(["bash", os.path.join(IMG, "stick-bauen.sh"), "--bogus"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def test_haken_quellordner_ueberschreibbar(self):
        self.assertIn("MASTIFFOS_QUELLE_DIR", open(os.path.join(IMG, "haken.sh")).read())


if __name__ == "__main__":
    unittest.main()
