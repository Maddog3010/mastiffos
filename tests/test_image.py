import os, stat, subprocess, tarfile, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, "image")


def sh(*args, env=None, check=True):
    return subprocess.run(["bash", *args], capture_output=True, text=True, env=env, check=check)


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.tmp]))

    def test_syntax(self):
        for name in sorted(os.listdir(IMG)):
            if name.endswith(".sh"):
                self.assertEqual(sh("-n", os.path.join(IMG, name), check=False).returncode, 0, name)

    def test_paket(self):
        ziel = os.path.join(self.tmp, "m.tar.gz")
        sh(os.path.join(IMG, "paket.sh"), ziel)
        with tarfile.open(ziel) as tar:
            names = tar.getnames()
        self.assertIn("mastiffos/install.sh", names)
        self.assertFalse([n for n in names if "__pycache__" in n or "/tests" in n or "/.git/" in n or n.endswith("/.git")])

    def boot(self, firstrun=None):
        boot = os.path.join(self.tmp, "boot"); os.makedirs(boot)
        open(os.path.join(boot, "cmdline.txt"), "w").write("console=serial0,115200 root=PARTUUID=x rootwait\n")
        open(os.path.join(boot, "config.txt"), "w").write("")
        if firstrun:
            open(os.path.join(boot, "firstrun.sh"), "w").write(firstrun)
        return boot

    def test_pi_ohne_imager_skript(self):
        boot = self.boot()
        sh(os.path.join(IMG, "pi-vorbereiten.sh"), boot)
        cmd = open(os.path.join(boot, "cmdline.txt")).read()
        self.assertEqual(cmd.count("systemd.run="), 1)
        self.assertEqual(len(cmd.strip().splitlines()), 1)
        self.assertTrue(os.access(os.path.join(boot, "firstrun.sh"), os.X_OK))
        for f in ("mastiffos.tar.gz", "erststart.sh", "mastiffos-erststart.service", "haken.sh"):
            self.assertTrue(os.path.exists(os.path.join(boot, "mastiffos", f)), f)
        sh(os.path.join(IMG, "pi-vorbereiten.sh"), boot)       # zweimal ausführen ändert nichts
        self.assertEqual(open(os.path.join(boot, "cmdline.txt")).read().count("systemd.run="), 1)

    def test_pi_mit_imager_skript(self):
        boot = self.boot("#!/bin/bash\nset +e\nexit 0\n")
        open(os.path.join(boot, "cmdline.txt"), "a").write("")
        sh(os.path.join(IMG, "pi-vorbereiten.sh"), boot)
        sh(os.path.join(IMG, "pi-vorbereiten.sh"), boot)
        lines = open(os.path.join(boot, "firstrun.sh")).read().splitlines()
        self.assertEqual(lines[0], "#!/bin/bash")
        self.assertEqual(sum("haken.sh" in l for l in lines), 1)
        self.assertEqual(lines[1], "bash /boot/firmware/mastiffos/haken.sh || true")

    def test_pi_falsche_karte(self):
        r = sh(os.path.join(IMG, "pi-vorbereiten.sh"), self.tmp, check=False)
        self.assertNotEqual(r.returncode, 0)

    def test_erststart(self):
        start = os.path.join(self.tmp, "start"); os.makedirs(start)
        src = os.path.join(self.tmp, "src", "mastiffos"); os.makedirs(src)
        got = os.path.join(self.tmp, "pw.txt")
        open(os.path.join(src, "fake.sh"), "w").write('#!/bin/bash\nread -r pw; echo "$pw" > "%s"; echo "$@" >> "%s.args"\n' % (got, got))
        with tarfile.open(os.path.join(start, "mastiffos.tar.gz"), "w:gz") as tar:
            tar.add(src, arcname="mastiffos")
        fake = os.path.join(self.tmp, "bin"); os.makedirs(fake)
        open(os.path.join(fake, "ip"), "w").write("#!/bin/sh\necho 'default via 10.0.0.1 dev eth0'\n")
        os.chmod(os.path.join(fake, "ip"), 0o755)
        env = dict(os.environ, PATH=fake + ":" + os.environ["PATH"], MASTIFFOS_START=start, MASTIFFOS_MARKER=os.path.join(self.tmp, "ok"),
                   MASTIFFOS_LOG=os.path.join(self.tmp, "log"), MASTIFFOS_ISSUE=os.path.join(self.tmp, "issue"),
                   MASTIFFOS_ZUGANG=os.path.join(self.tmp, "zugang"), MASTIFFOS_BOOT=os.path.join(self.tmp, "boot"),
                   MASTIFFOS_INSTALLER="fake.sh", MASTIFFOS_WARTEN="3")
        os.makedirs(env["MASTIFFOS_BOOT"])
        r = sh(os.path.join(IMG, "erststart.sh"), env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        pw = open(got).read().strip()
        self.assertEqual(len(pw), 12)
        self.assertIn("--passwort-stdin", open(got + ".args").read())
        for pfad in ("zugang", "issue", "boot/MastiffOS-Zugang.txt"):
            self.assertIn(pw, open(os.path.join(self.tmp, pfad)).read())
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.tmp, "zugang")).st_mode), 0o600)
        self.assertFalse(os.path.exists(start))
        self.assertEqual(sh(os.path.join(IMG, "erststart.sh"), env=env).returncode, 0)   # läuft nur einmal

    def test_erststart_ohne_paket(self):
        fake = os.path.join(self.tmp, "bin"); os.makedirs(fake)
        open(os.path.join(fake, "ip"), "w").write("#!/bin/sh\necho 'default via 10.0.0.1 dev eth0'\n")
        os.chmod(os.path.join(fake, "ip"), 0o755)
        env = dict(os.environ, PATH=fake + ":" + os.environ["PATH"], MASTIFFOS_START=os.path.join(self.tmp, "leer"),
                   MASTIFFOS_MARKER=os.path.join(self.tmp, "ok"), MASTIFFOS_LOG=os.path.join(self.tmp, "log"), MASTIFFOS_WARTEN="3")
        r = sh(os.path.join(IMG, "erststart.sh"), env=env, check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "ok")))


if __name__ == "__main__":
    unittest.main()
