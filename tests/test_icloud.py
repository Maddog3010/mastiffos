import os
import stat
import sys
import time
import unittest

from . import test_api, test_users

FAKE = r'''#!%s
import os, sys
args = sys.argv[1:]
if "--help" in args:
    print("--recent --skip-created-before --album --skip-live-photos --skip-videos"); sys.exit(0)
def opt(name):
    return args[args.index(name) + 1] if name in args else None
open(os.environ.get("FAKE_LOG", "/dev/null"), "a").write(" ".join(a if a != opt("--password") else "***" for a in args) + "\n")
cookies = opt("--cookie-directory")
os.makedirs(cookies, exist_ok=True)
if "--auth-only" in args:
    if opt("--password") == "falsch":
        print("Invalid email/password combination"); sys.exit(1)
    if opt("--password") == "direkt":
        open(os.path.join(cookies, "ok"), "w").close(); sys.exit(0)
    print("Two-step authentication required. Enter the code:", flush=True)
    if sys.stdin.readline().strip() == "123456":
        open(os.path.join(cookies, "ok"), "w").close(); sys.exit(0)
    print("Wrong code"); sys.exit(1)
if not os.path.exists(os.path.join(cookies, "ok")):
    print("Session expired, 2FA required"); sys.exit(1)
target = os.path.join(opt("--directory"), "2024", "05")
os.makedirs(target, exist_ok=True)
open(os.path.join(target, "IMG_1.JPG"), "w").write("x")
print("Downloading", target + "/IMG_1.JPG", flush=True)
import time
time.sleep(float(os.environ.get("FAKE_SLOW", "0")))
'''


class ICloudTests(unittest.TestCase):
    call = test_api.ApiTests.call
    signin = test_users.PermissionTests.signin
    post = test_users.PermissionTests.post
    get = test_users.PermissionTests.get

    def setUp(self):
        test_api.ApiTests.setUp(self)
        self.cfg["icloudpd_pfad"] = os.path.join(os.path.dirname(self.cfg["state_dir"]), "icloudpd")
        with open(self.cfg["icloudpd_pfad"], "w") as handle:
            handle.write(FAKE % sys.executable)
        os.chmod(self.cfg["icloudpd_pfad"], 0o755)
        self.log = os.path.join(os.path.dirname(self.cfg["state_dir"]), "aufrufe.log")
        os.environ["FAKE_LOG"] = self.log
        self.addCleanup(os.environ.pop, "FAKE_LOG", None)
        self.signin()
        self.post("/api/shares/add", {"name": "Fotos"})
        os.makedirs(os.path.join(self.cfg["data_dir"], "Fotos", "iCloud"))

    def wait(self):
        for _ in range(100):
            if not self.get("/api/icloud")["laeuft"]:
                return self.get("/api/icloud")
            time.sleep(0.1)
        self.fail("hängt")

    def test_wrong_password_is_reported(self):
        self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "falsch"}, status=403)
        self.assertFalse(self.get("/api/icloud")["angemeldet"])

    def test_full_flow_code_then_download(self):
        self.assertTrue(self.get("/api/icloud")["installiert"])
        first = self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "geheim"})
        self.assertTrue(first["code_noetig"])
        self.post("/api/icloud/code", {"code": "000000"}, status=403)
        self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "geheim"})
        self.post("/api/icloud/code", {"code": "123456"})
        status = self.get("/api/icloud")
        self.assertTrue(status["angemeldet"])
        self.post("/api/icloud/abrufen", {})
        self.assertEqual(self.wait()["letzte"]["geladen"], 1)
        self.assertTrue(os.path.exists(os.path.join(self.cfg["data_dir"], "Fotos", "iCloud", "2024", "05", "IMG_1.JPG")))

    def test_password_is_never_stored_and_nothing_is_deleted(self):
        self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "direkt"})
        self.post("/api/icloud/abrufen", {})
        self.wait()
        stored = ""
        for folder, _, names in os.walk(self.cfg["state_dir"]):
            for name in names:
                with open(os.path.join(folder, name), errors="ignore") as handle:
                    stored += handle.read()
        self.assertNotIn("direkt", stored)
        with open(self.log) as handle:
            calls = handle.read()
        self.assertNotIn("delete", calls)
        self.assertNotIn("--password", calls.split("\n")[-2])      # der Abruf selbst braucht kein Passwort

    def test_expired_session_asks_for_new_login(self):
        self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "direkt"})
        os.remove(os.path.join(self.cfg["state_dir"], "icloud", "sitzung", "ok"))
        self.post("/api/icloud/abrufen", {})
        status = self.wait()
        self.assertFalse(status["angemeldet"])
        self.assertFalse(status["letzte"]["ok"])

    def test_sync_refused_without_login_and_bad_input(self):
        self.post("/api/icloud/abrufen", {}, status=409)
        self.post("/api/icloud/anmelden", {"apple_id": "keine-mail", "passwort": "x"}, status=400)
        self.post("/api/icloud/einstellung", {"ziel": "Gibt/es/nicht", "plan": "aus"}, status=404)
        self.post("/api/icloud/einstellung", {"ziel": "Fotos/iCloud", "plan": "stuendlich"}, status=400)

    def test_target_subfolder_is_created_but_missing_share_is_explained(self):
        self.post("/api/icloud/einstellung", {"ziel": "Fotos/Neu/Unter", "plan": "aus"}, status=404)
        self.post("/api/icloud/einstellung", {"ziel": "Fotos/Handy", "plan": "nachts"})
        self.assertTrue(os.path.isdir(os.path.join(self.cfg["data_dir"], "Fotos", "Handy")))
        self.assertEqual(self.get("/api/icloud")["plan"], "nachts")
        response, body = self.call("POST", "/api/icloud/einstellung", {"ziel": "Videos/iCloud", "plan": "aus"})
        self.assertEqual(response.status, 404)
        self.assertIn("gibt es nicht", body["fehler"])

    def test_selection_options_are_passed_and_validated(self):
        self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "direkt"})
        self.post("/api/icloud/einstellung", {"ziel": "Fotos/iCloud", "plan": "aus", "neueste": 50, "ab": "2024-01-31", "album": "Urlaub", "live": False, "videos": False})
        self.post("/api/icloud/abrufen", {})
        self.wait()
        with open(self.log) as handle:
            call = handle.read().strip().split("\n")[-1]
        for part in ("--recent 50", "--skip-created-before 2024-01-31", "--album Urlaub", "--skip-live-photos", "--skip-videos"):
            self.assertIn(part, call)
        for bad in ({"neueste": -1}, {"neueste": "x"}, {"ab": "gestern"}, {"album": "a" * 200}):
            self.post("/api/icloud/einstellung", dict({"ziel": "Fotos/iCloud", "plan": "aus"}, **bad), status=400)

    def test_download_can_be_cancelled(self):
        os.environ["FAKE_SLOW"] = "30"
        self.addCleanup(os.environ.pop, "FAKE_SLOW", None)
        self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "direkt"})
        self.post("/api/icloud/abrufen", {})
        self.assertTrue(self.get("/api/icloud")["laeuft"])
        self.post("/api/icloud/stoppen", {})
        status = self.wait()
        self.assertIn("Abgebrochen", status["letzte"]["text"])
        self.assertTrue(status["angemeldet"])
        self.post("/api/icloud/stoppen", {}, status=409)

    def test_sign_out_removes_session(self):
        self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "direkt"})
        self.post("/api/icloud/abmelden", {})
        self.assertFalse(os.path.exists(os.path.join(self.cfg["state_dir"], "icloud", "sitzung")))
        self.assertIsNone(self.get("/api/icloud")["konto"])

    def test_missing_program_is_reported(self):
        os.remove(self.cfg["icloudpd_pfad"])
        self.assertFalse(self.get("/api/icloud")["installiert"])
        self.post("/api/icloud/anmelden", {"apple_id": "a@b.de", "passwort": "x"}, status=409)


class ZusatzTests(unittest.TestCase):
    def setUp(self):
        from . import helpers
        base, self.cfg = helpers.sandbox(self)
        self.base, self.links = os.path.join(base, "opt"), os.path.join(base, "bin")
        os.makedirs(self.links)

    def request(self, word):
        from basalt import zusatz
        zusatz.Zusatz(self.cfg).request(word)

    def apply(self, fail_on=None):
        from unittest import mock
        from basalt import zusatz
        calls = []

        def run(args, **kwargs):
            calls.append(args)
            return mock.Mock(returncode=1 if fail_on and fail_on in " ".join(args) else 0, stdout="", stderr="boese")
        return zusatz.apply(self.cfg, run=run, base=self.base, link_dir=self.links, retry_wait=0), calls

    def status(self):
        from basalt import zusatz
        return zusatz.Zusatz(self.cfg).status()

    def test_installs_into_own_venv_and_links(self):
        self.request("icloudpd")
        text, calls = self.apply()
        self.assertEqual(text, "Installiert.")
        self.assertEqual(self.status()["zustand"], "fertig")
        self.assertTrue(any(c[-1] == "icloudpd" and "pip" in c[0] for c in calls))
        self.assertTrue(os.path.islink(os.path.join(self.links, "icloudpd")))

    def test_pip_is_retried_after_a_dropped_download(self):
        from unittest import mock
        from basalt import zusatz
        self.request("icloudpd")
        pips = []

        def run(args, **kwargs):
            if "pip" in args[0]:
                pips.append(args)
                return mock.Mock(returncode=1 if len(pips) < 3 else 0, stdout="", stderr="netz")
            return mock.Mock(returncode=0, stdout="", stderr="")
        self.assertEqual(zusatz.apply(self.cfg, run=run, base=self.base, link_dir=self.links, retry_wait=0), "Installiert.")
        self.assertEqual(len(pips), 3)

    def test_failure_is_reported(self):
        self.request("icloudpd")
        self.apply(fail_on="pip")
        self.assertEqual(self.status()["zustand"], "fehler")

    def test_only_known_words_and_fresh_requests(self):
        from basalt import zusatz
        with self.assertRaises(Exception):
            self.request("rm -rf /")
        folder = os.path.join(self.cfg["state_dir"], "zusatz-auftrag")
        os.makedirs(folder)
        path = os.path.join(folder, "aktion")
        for content, age in (("icloudpd", 1000), ("anderes", 0)):
            open(path, "w").write(content)
            os.utime(path, (time.time() - age,) * 2)
            self.assertEqual(self.apply()[1], [])
            self.assertIsNone(self.status())


if __name__ == "__main__":
    unittest.main()
