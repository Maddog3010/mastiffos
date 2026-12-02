import os, shutil, stat, subprocess, tarfile, tempfile, unittest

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
        sh(os.path.join(IMG, "pi-vorbereiten.sh"), boot, "--offline")
        cmd = open(os.path.join(boot, "cmdline.txt")).read()
        self.assertEqual(cmd.count("systemd.run="), 1)
        self.assertEqual(len(cmd.strip().splitlines()), 1)
        self.assertTrue(os.access(os.path.join(boot, "firstrun.sh"), os.X_OK))
        for f in ("mastiffos.tar.gz", "erststart.sh", "mastiffos-erststart.service", "haken.sh"):
            self.assertTrue(os.path.exists(os.path.join(boot, "mastiffos", f)), f)
        sh(os.path.join(IMG, "pi-vorbereiten.sh"), boot, "--offline")       # zweimal ausführen ändert nichts
        self.assertEqual(open(os.path.join(boot, "cmdline.txt")).read().count("systemd.run="), 1)

    def test_pi_mit_imager_skript(self):
        boot = self.boot("#!/bin/bash\nset +e\nexit 0\n")
        open(os.path.join(boot, "cmdline.txt"), "a").write("")
        sh(os.path.join(IMG, "pi-vorbereiten.sh"), boot, "--offline")
        sh(os.path.join(IMG, "pi-vorbereiten.sh"), boot, "--offline")
        lines = open(os.path.join(boot, "firstrun.sh")).read().splitlines()
        self.assertEqual(lines[0], "#!/bin/bash")
        self.assertEqual(sum("haken.sh" in l for l in lines), 1)
        self.assertEqual(lines[1], "bash /boot/firmware/mastiffos/haken.sh || true")

    def test_pi_falsche_karte(self):
        r = sh(os.path.join(IMG, "pi-vorbereiten.sh"), self.tmp, "--offline", check=False)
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


import hashlib, json, sys
sys.path.insert(0, IMG)
import karte


def release(folder, key, version="9.9.9", payload=b"#!/bin/bash\necho installiert \"$@\"\n", bad_sha=False, bad_sig=False):
    """Legt neueste.json, .sig und mastiffos.sh wie auf GitHub ab."""
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "mastiffos.sh"), "wb").write(payload)
    info = {"produkt": "mastiffos", "format": 1, "version": version, "datum": "2026-12-02", "groesse": len(payload),
            "sha256": "0" * 64 if bad_sha else hashlib.sha256(payload).hexdigest(), "neu": ["x"]}
    manifest = os.path.join(folder, "neueste.json")
    open(manifest, "w").write(json.dumps(info))
    subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", manifest, "-out", manifest + ".sig"], check=True, capture_output=True)
    if bad_sig:
        open(manifest + ".sig", "wb").write(b"x" * 64)


class Aktuell048(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.tmp]))
        self.key = os.path.join(self.tmp, "k.pem")
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", self.key], check=True, capture_output=True)
        self.pub = os.path.join(self.tmp, "update.pub")
        open(self.pub, "wb").write(subprocess.run(["openssl", "pkey", "-in", self.key, "-pubout"], check=True, capture_output=True).stdout)
        self.rel = os.path.join(self.tmp, "rel")
        self.env = dict(os.environ, MASTIFFOS_TEST="1")

    def hole(self, *args, url=None):
        url = url or "file://" + self.rel
        return subprocess.run(["bash", os.path.join(IMG, "aktuell.sh"), os.path.join(self.tmp, "ziel"), "--quelle", url, *args],
                              capture_output=True, text=True, env=self.env)

    def test_ok_mit_signatur(self):
        release(self.rel, self.key)
        r = self.hole("--schluessel", self.pub)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Signatur geprüft", r.stdout)
        self.assertEqual(open(os.path.join(self.tmp, "ziel", "VERSION")).read().strip(), "9.9.9")
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, "ziel", "mastiffos.sh")))

    def test_ohne_schluessel_warnt(self):
        release(self.rel, self.key)
        r = self.hole()
        self.assertEqual(r.returncode, 0); self.assertIn("Signatur wird nicht geprüft", r.stderr)

    def test_falsche_pruefsumme_signatur_und_schluessel(self):
        release(self.rel, self.key, bad_sha=True)
        self.assertNotEqual(self.hole("--schluessel", self.pub).returncode, 0)
        release(self.rel, self.key, bad_sig=True)
        self.assertNotEqual(self.hole("--schluessel", self.pub).returncode, 0)
        other = os.path.join(self.tmp, "o.pem")
        subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", other], check=True, capture_output=True)
        release(self.rel, other)                  # mit fremdem Schlüssel unterschrieben
        self.assertNotEqual(self.hole("--schluessel", self.pub).returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "ziel")))      # nichts bleibt zurück

    def test_nur_https_ohne_testschalter(self):
        release(self.rel, self.key)
        env = dict(os.environ); env.pop("MASTIFFOS_TEST", None)
        for url in ("file://" + self.rel, "http://example.org/x/"):
            r = subprocess.run(["bash", os.path.join(IMG, "aktuell.sh"), os.path.join(self.tmp, "z2"), "--quelle", url], capture_output=True, text=True, env=env)
            self.assertNotEqual(r.returncode, 0, url)

    def test_fehlende_beschreibung(self):
        self.assertNotEqual(self.hole().returncode, 0)

    def start(self, aktuell=None, karte_paket=False):
        start = os.path.join(self.tmp, "start"); os.makedirs(start)
        for f in ("aktuell.sh",):
            subprocess.run(["cp", os.path.join(IMG, f), start], check=True)
        subprocess.run(["cp", self.pub, start], check=True)
        if aktuell is not None:
            open(os.path.join(start, "aktuell"), "w").write(aktuell)
        if karte_paket:
            open(os.path.join(start, "mastiffos.sh"), "w").write('#!/bin/bash\nread -r pw; echo "$pw" > "%s/pw"; echo "karte $@" > "%s/args"\n' % (self.tmp, self.tmp))
        fake = os.path.join(self.tmp, "bin"); os.makedirs(fake, exist_ok=True)
        open(os.path.join(fake, "ip"), "w").write("#!/bin/sh\necho 'default via 10.0.0.1 dev eth0'\n")
        os.chmod(os.path.join(fake, "ip"), 0o755)
        env = dict(self.env, PATH=fake + ":" + os.environ["PATH"], MASTIFFOS_START=start, MASTIFFOS_MARKER=os.path.join(self.tmp, "ok"),
                   MASTIFFOS_LOG=os.path.join(self.tmp, "log"), MASTIFFOS_ISSUE=os.path.join(self.tmp, "issue"), MASTIFFOS_ZUGANG=os.path.join(self.tmp, "zugang"),
                   MASTIFFOS_BOOT=os.path.join(self.tmp, "boot"), MASTIFFOS_WARTEN="3", MASTIFFOS_QUELLE="file://" + self.rel)
        os.makedirs(env["MASTIFFOS_BOOT"], exist_ok=True)
        return env

    def test_erststart_nimmt_github(self):
        release(self.rel, self.key, payload=b'#!/bin/bash\nread -r pw; echo "$pw" > "%s/pw"; echo "github $@" > "%s/args"\n' % (self.tmp.encode(), self.tmp.encode()))
        env = self.start()
        r = sh(os.path.join(IMG, "erststart.sh"), env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Neueste Version von GitHub: 9.9.9", r.stdout)
        self.assertEqual(open(os.path.join(self.tmp, "args")).read().strip(), "github --direkt --passwort-stdin")
        self.assertEqual(len(open(os.path.join(self.tmp, "pw")).read().strip()), 12)

    def test_erststart_ohne_netz_nimmt_karte(self):
        env = self.start(karte_paket=True)               # auf „GitHub“ liegt nichts
        r = sh(os.path.join(IMG, "erststart.sh"), env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(open(os.path.join(self.tmp, "args")).read().strip(), "karte --direkt --passwort-stdin")

    def test_erststart_falsche_signatur_nimmt_karte(self):
        release(self.rel, self.key, bad_sig=True)
        env = self.start(karte_paket=True)
        r = sh(os.path.join(IMG, "erststart.sh"), env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("karte", open(os.path.join(self.tmp, "args")).read())

    def test_erststart_offline_karte_fragt_github_nicht(self):
        release(self.rel, self.key)
        env = self.start(aktuell="0\n", karte_paket=True)
        r = sh(os.path.join(IMG, "erststart.sh"), env=env, check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("GitHub", r.stdout); self.assertIn("karte", open(os.path.join(self.tmp, "args")).read())

    def test_vorbereiten_laedt_aktuelle_version_auf_die_karte(self):
        release(self.rel, self.key)
        boot = os.path.join(self.tmp, "boot2"); os.makedirs(boot)
        open(os.path.join(boot, "cmdline.txt"), "w").write("console=serial0,115200 rootwait\n"); open(os.path.join(boot, "config.txt"), "w").write("")
        kopie = os.path.join(self.tmp, "imgkopie"); shutil.copytree(IMG, kopie, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(self.pub, os.path.join(kopie, "update.pub"))       # Testschlüssel statt echtem Schlüssel
        r = subprocess.run(
            ["bash", os.path.join(kopie, "pi-vorbereiten.sh"), boot, "--name", "nas1", "--zeitzone", "Europe/Berlin"],
            capture_output=True, text=True, env=dict(self.env, MASTIFFOS_QUELLE="file://" + self.rel))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        d = os.path.join(boot, "mastiffos")
        self.assertTrue(os.path.isfile(os.path.join(d, "mastiffos.sh")))
        self.assertFalse(os.path.exists(os.path.join(d, "mastiffos.tar.gz")))       # kein Quellpaket nötig
        self.assertEqual(open(os.path.join(d, "name")).read().strip(), "nas1")
        self.assertEqual(open(os.path.join(d, "aktuell")).read().strip(), "1")
        self.assertTrue(os.path.isfile(os.path.join(d, "aktuell.sh")))
        r = subprocess.run(["bash", os.path.join(IMG, "pi-vorbereiten.sh"), boot, "--bogus"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def test_vorbereiten_ohne_github_nimmt_quellpaket(self):
        boot = os.path.join(self.tmp, "boot3"); os.makedirs(boot)
        open(os.path.join(boot, "cmdline.txt"), "w").write("rootwait\n"); open(os.path.join(boot, "config.txt"), "w").write("")
        r = subprocess.run(["bash", os.path.join(IMG, "pi-vorbereiten.sh"), boot], capture_output=True, text=True,
                           env=dict(self.env, MASTIFFOS_QUELLE="file://" + os.path.join(self.tmp, "gibtsnicht")))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("nicht erreichbar", r.stdout)
        self.assertTrue(os.path.isfile(os.path.join(boot, "mastiffos", "mastiffos.tar.gz")))


class Karte048(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.tmp]))
        self.boot = os.path.join(self.tmp, "boot"); os.makedirs(self.boot)
        open(os.path.join(self.boot, "cmdline.txt"), "w").write("console=serial0,115200 rootwait\n")
        self.d = os.path.join(self.boot, "mastiffos")

    def run_karte(self, *args):
        return karte.main([self.d, *args])

    def test_wlan_und_name(self):
        self.assertEqual(self.run_karte("--name", "nas-1", "--wlan", "Heim", "--wlan-passwort", "geheim-123", "--land", "AT", "--zeitzone", "Europe/Vienna"), 0)
        con = os.path.join(self.d, "wlan.nmconnection")
        self.assertEqual(stat.S_IMODE(os.stat(con).st_mode), 0o600)
        text = open(con).read()
        self.assertIn("ssid=Heim", text); self.assertIn("psk=geheim-123", text); self.assertIn("key-mgmt=wpa-psk", text)
        self.assertEqual(open(os.path.join(self.d, "name")).read().strip(), "nas-1")
        self.assertEqual(open(os.path.join(self.d, "land")).read().strip(), "AT")
        cmd = open(os.path.join(self.boot, "cmdline.txt")).read()
        self.assertEqual(cmd.count("regdomain=AT"), 1); self.assertEqual(len(cmd.strip().splitlines()), 1)
        self.run_karte("--wlan", "Heim", "--wlan-passwort", "geheim-123", "--land", "DE")
        self.assertEqual(open(os.path.join(self.boot, "cmdline.txt")).read().count("regdomain="), 1)

    def test_offenes_wlan_und_kabel(self):
        self.run_karte("--wlan", "Cafe")
        self.assertNotIn("wifi-security", open(os.path.join(self.d, "wlan.nmconnection")).read())
        self.run_karte("--name", "x1")                       # ohne WLAN: alte Verbindung wird entfernt
        self.assertFalse(os.path.exists(os.path.join(self.d, "wlan.nmconnection")))

    def test_ungueltige_angaben(self):
        for args in (["--name", "Gross"], ["--name", "a b"], ["--name=-x"], ["--wlan", "a;b"], ["--wlan", "a\\b"],
                     ["--wlan", "x", "--wlan-passwort", "kurz"], ["--wlan", "x", "--wlan-passwort", "x" * 64], ["--wlan", "x", "--wlan-passwort", "abc\\defgh"],
                     ["--wlan", "x\ny"], ["--wlan", "x", "--land", "de"], ["--zeitzone", "../etc"], ["--zeitzone", "Europe/Berlin;rm"],
                     ["--quelle", "http://x/"], ["--quelle", "file:///etc/"], ["--wlan", "x" * 33]):
            self.assertEqual(self.run_karte(*args), 1, args)
        self.assertFalse(os.path.exists(os.path.join(self.d, "name")))

    def test_konfig_datei_und_offline(self):
        konfig = os.path.join(self.tmp, "k.json")
        json.dump({"name": "nas2", "offline": True, "wlan": {"ssid": "Heim", "passwort": "geheim-123", "land": "DE"}}, open(konfig, "w"))
        self.assertEqual(self.run_karte("--konfig", konfig), 0)
        self.assertEqual(open(os.path.join(self.d, "aktuell")).read().strip(), "0")
        open(konfig, "w").write("[1]")
        self.assertEqual(self.run_karte("--konfig", konfig), 1)
        self.assertEqual(self.run_karte("--konfig", os.path.join(self.tmp, "weg.json")), 1)

    def test_assistent_json_passt(self):
        cfg = {"name": "mastiff-nas", "zeitzone": "Europe/Berlin", "offline": False, "wlan": {"ssid": "Heim", "passwort": "geheim-123", "land": "DE"}}
        self.assertEqual(karte.pruefen(cfg)["wlan"]["ssid"], "Heim")
        html = open(os.path.join(IMG, "assistent.html"), encoding="utf-8").read()
        for key in ("name", "zeitzone", "offline", "wlan", "ssid", "passwort", "land"):
            self.assertIn(key, html)
        self.assertNotIn("fetch(", html); self.assertNotIn("XMLHttpRequest", html)      # nichts wird gesendet


if __name__ == "__main__":
    unittest.main()
