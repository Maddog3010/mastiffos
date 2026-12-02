import json
import os
import subprocess
import unittest

from . import test_admin
from .helpers import PASSWORD, sandbox
from basalt import paket


def fake(rc=0, out=""):
    calls = []

    def run(args, **kw):
        calls.append((list(args), kw.get("env")))
        return subprocess.CompletedProcess(args, rc, stdout=out, stderr="boese" if rc else "")
    run.calls = calls
    return run


class RequestTests(unittest.TestCase):
    def setUp(self):
        _, self.cfg = sandbox(self)
        self.p = paket.Pakete(self.cfg)

    def test_only_known_names(self):
        for bad in ("curl", "wireguard-tools; rm -rf /", "", None, 5, "../x"):
            with self.assertRaises(paket.PaketError):
                self.p.request(bad)
        self.assertFalse(os.path.exists(self.p.request_file))

    def test_request_written_and_clean(self):
        self.p.request("wireguard")
        with open(self.p.request_file) as handle:
            data = json.load(handle)
        self.assertEqual(paket.clean_request(data)["paket"], "wireguard")

    def test_hostile_request_ignored(self):
        for data in ({"paket": "bash", "id": "0" * 16}, {"paket": "wireguard", "id": "zz"}, [], None, {"paket": ["wireguard"], "id": "0" * 16}):
            self.assertIsNone(paket.clean_request(data))
        with open(self.p.request_file, "w") as handle:
            json.dump({"paket": "bash", "id": "0" * 16}, handle)
        run = fake()
        paket.install(self.cfg, run)
        self.assertEqual(run.calls, [])

    def test_no_second_request_while_running(self):
        with open(self.p.status_file, "w") as handle:
            json.dump({"paket": "wireguard", "laeuft": True, "zeit": 1000}, handle)
        with self.assertRaises(paket.PaketError):
            self.p.request("tailscale", now=lambda: 1100)
        self.assertEqual(self.p.status(now=lambda: 1100)["laeuft"], True)
        # alte Meldung gilt als abgebrochen
        self.assertFalse(self.p.status(now=lambda: 1000 + paket.STALE + 1)["laeuft"])
        self.p.request("tailscale", now=lambda: 1000 + paket.STALE + 1)


class InstallTests(unittest.TestCase):
    def setUp(self):
        _, self.cfg = sandbox(self)
        self.p = paket.Pakete(self.cfg)

    def test_wireguard_ok(self):
        self.p.request("wireguard")
        run = fake()
        paket.install(self.cfg, run)
        commands = [c[0] for c in run.calls]
        self.assertIn(["apt-get", "install", "-y", "--no-install-recommends", "wireguard-tools"], commands)
        self.assertIn(["systemctl", "start", "--no-block", "basalt-wireguard.service"], commands)
        self.assertEqual(run.calls[0][1]["DEBIAN_FRONTEND"], "noninteractive")
        status = self.p.status()
        self.assertEqual((status["paket"], status["laeuft"], status["ok"]), ("wireguard", False, True))
        # dieselbe Anfrage nicht zweimal ausführen
        again = fake()
        paket.install(self.cfg, again)
        self.assertEqual(again.calls, [])

    def test_wireguard_failure_reported(self):
        self.p.request("wireguard")
        paket.install(self.cfg, fake(rc=100))
        status = self.p.status()
        self.assertFalse(status["ok"])
        self.assertIn("boese", status["meldung"])

    def test_tailscale_uses_script_file(self):
        self.p.request("tailscale")
        run = fake()
        paket.install(self.cfg, run, fetch=lambda url: "#!/bin/sh\necho hi\n")
        args = run.calls[0][0]
        self.assertEqual(args[0], "sh")
        self.assertTrue(args[1].endswith("install.sh"))
        self.assertTrue(self.p.status()["ok"])

    def test_tailscale_bad_download(self):
        self.p.request("tailscale")
        run = fake()
        paket.install(self.cfg, run, fetch=lambda url: "<html>nein</html>")
        self.assertEqual(run.calls, [])
        self.assertFalse(self.p.status()["ok"])
        self.assertIn("laden", self.p.status()["meldung"])

    def test_download_error_is_reported(self):
        self.p.request("tailscale")

        def broken(url):
            raise OSError("kein Netz")
        paket.install(self.cfg, fake(), fetch=broken)
        self.assertFalse(self.p.status()["ok"])


class ApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_flow(self):
        self.assertEqual(self.call("GET", "/api/paket")[0].status, 401)
        self.login()
        self.assertIsNone(self.call("GET", "/api/paket")[1]["paket"])
        self.assertEqual(self.call("POST", "/api/paket", {"paket": "wireguard", "passwort": "falsch!!!!"})[0].status, 403)
        self.assertEqual(self.call("POST", "/api/paket", {"paket": "vim", "passwort": PASSWORD})[0].status, 400)
        self.assertFalse(os.path.exists(self.app.pakete.request_file))
        self.assertEqual(self.call("POST", "/api/paket", {"paket": "wireguard", "passwort": PASSWORD})[0].status, 200)
        self.assertTrue(os.path.exists(self.app.pakete.request_file))

    def test_normal_user_cannot(self):
        self.login()
        self.add_user("anna")
        self.cookie = None
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("GET", "/api/paket")[0].status, 403)
        self.assertEqual(self.call("POST", "/api/paket", {"paket": "wireguard", "passwort": "passwort-anna"})[0].status, 403)
