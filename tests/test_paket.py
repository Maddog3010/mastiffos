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


def fake_stream(lines=(), rc=0):
    calls = []

    def stream(args, env, timeout, on_line):
        calls.append((list(args), env))
        for line in lines:
            on_line(line)
        return rc, ["boese"] if rc else []
    stream.calls = calls
    return stream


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

    def test_pending_request_shows_as_running_then_expires(self):
        import time as _t
        self.p.request("wireguard")
        status = self.p.status()
        self.assertEqual((status["laeuft"], status["paket"], status["schritt"]), (True, "wireguard", "Wird gestartet"))
        with self.assertRaises(paket.PaketError):
            self.p.request("tailscale")
        self.assertFalse(self.p.status(now=lambda: _t.time() + paket.PICKUP + 5)["laeuft"])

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

    def test_dokumente_ocr(self):
        self.p.request("dokumente-ocr")
        run = fake(); stream = fake_stream(["dlstatus:1:100.0:x", "pmstatus:tesseract-ocr:100.0:Installed"])
        paket.install(self.cfg, run, stream=stream)
        self.assertIn(["apt-get", "-o", "APT::Status-Fd=1", "install", "-y", "--no-install-recommends", "poppler-utils", "tesseract-ocr", "tesseract-ocr-deu"], [c[0] for c in stream.calls])
        self.assertNotIn(["systemctl", "start", "--no-block", "basalt-wireguard.service"], [c[0] for c in run.calls])
        status = self.p.status()
        self.assertEqual((status["paket"], status["laeuft"], status["ok"]), ("dokumente-ocr", False, True))

    def test_wireguard_ok_with_progress(self):
        self.p.request("wireguard")
        run, seen = fake(), []
        lines = ["dlstatus:1:20.0:x", "dlstatus:1:100.0:x", "pmstatus:wireguard-tools:10.0:Preparing", "pmstatus:wireguard-tools:100.0:Installed", "Unsinn", "pmstatus:x:abc:y"]
        original = paket._write

        def spy(path, data):
            seen.append(data.get("prozent"))
            original(path, data)
        paket._write = spy
        try:
            stream = fake_stream(lines)
            paket.install(self.cfg, run, stream=stream)
        finally:
            paket._write = original
        self.assertIn(["apt-get", "-o", "APT::Status-Fd=1", "install", "-y", "--no-install-recommends", "wireguard-tools"], [c[0] for c in stream.calls])
        self.assertEqual(stream.calls[0][1]["DEBIAN_FRONTEND"], "noninteractive")
        self.assertEqual(seen, sorted(seen))   # Fortschritt geht nie zurück
        self.assertEqual(seen[-1], 100)
        self.assertIn(55, seen)
        self.assertIn(["systemctl", "start", "--no-block", "basalt-wireguard.service"], [c[0] for c in run.calls])
        status = self.p.status()
        self.assertEqual((status["paket"], status["laeuft"], status["ok"], status["prozent"]), ("wireguard", False, True, 100))
        again = fake_stream()
        paket.install(self.cfg, run, stream=again)
        self.assertEqual(again.calls, [])

    def test_wireguard_failure_reported(self):
        self.p.request("wireguard")
        paket.install(self.cfg, fake(), stream=fake_stream(["dlstatus:1:40.0:x"], rc=100))
        status = self.p.status()
        self.assertFalse(status["ok"])
        self.assertIn("boese", status["meldung"])
        self.assertEqual(status["prozent"], 20)

    def test_tailscale_uses_script_file_and_estimates(self):
        self.p.request("tailscale")
        clock = iter(range(0, 1000, 20))
        stream = fake_stream(["a", "b", "c"])
        paket.install(self.cfg, fake(), now=lambda: next(clock), fetch=lambda url: "#!/bin/sh\necho hi\n", stream=stream)
        args = stream.calls[0][0]
        self.assertEqual(args[0], "sh")
        self.assertTrue(args[1].endswith("install.sh"))
        self.assertTrue(self.p.status()["ok"])

    def test_tailscale_bad_download(self):
        self.p.request("tailscale")
        stream = fake_stream()
        paket.install(self.cfg, fake(), fetch=lambda url: "<html>nein</html>", stream=stream)
        self.assertEqual(stream.calls, [])
        self.assertFalse(self.p.status()["ok"])
        self.assertIn("laden", self.p.status()["meldung"])

    def test_download_error_is_reported(self):
        self.p.request("tailscale")

        def broken(url):
            raise OSError("kein Netz")
        paket.install(self.cfg, fake(), fetch=broken, stream=fake_stream())
        self.assertFalse(self.p.status()["ok"])

    def test_apt_percent(self):
        self.assertEqual(paket.apt_percent("dlstatus:1:50.0:Laden", None), 25)
        self.assertEqual(paket.apt_percent("pmstatus:p:50.0:x", None), 75)
        for bad in ("", "x", "dlstatus:1", "dlstatus:1:nan:x", "other:1:5:x", "pmstatus:p:-5:x"):
            self.assertIn(paket.apt_percent(bad, None), (None, 50, 0))

    def test_stream_reads_lines(self):
        seen = []
        code, tail = paket._stream(["sh", "-c", "echo eins; echo zwei; exit 3"], None, 30, seen.append)
        self.assertEqual((code, seen), (3, ["eins", "zwei"]))
        self.assertEqual(tail, ["eins", "zwei"])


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


class LoginTests(unittest.TestCase):
    def setUp(self):
        _, self.cfg = sandbox(self)
        self.p = paket.Pakete(self.cfg)
        open(self.cfg["tun_path"], "w").close()

    def test_missing_tun_fails_fast(self):
        os.remove(self.cfg["tun_path"])
        self.p.request("tailscale-anmeldung")
        stream = fake_stream()
        paket.install(self.cfg, fake(), stream=stream, sleep=lambda s: None)
        self.assertEqual(stream.calls, [])
        self.assertIn("/dev/net/tun", self.p.status()["meldung"])

    def test_login_link_is_reported_and_validated(self):
        self.p.request("tailscale-anmeldung")
        seen = []
        original = paket._write

        def spy(path, data):
            seen.append(dict(data))
            original(path, data)
        paket._write = spy
        try:
            stream = fake_stream(["", "To authenticate, visit:", "\thttps://login.tailscale.com/a/1a2b3c4d5e", "boese https://evil.example/a/1"])
            run = fake()
            paket.install(self.cfg, run, stream=stream, sleep=lambda s: None)
        finally:
            paket._write = original
        self.assertEqual(stream.calls[0][0], ["tailscale", "up", "--timeout=10m"])
        self.assertIn(["systemctl", "enable", "--now", "tailscaled"], [c[0] for c in run.calls])
        links = [d["link"] for d in seen if d.get("link")]
        self.assertEqual(links, ["https://login.tailscale.com/a/1a2b3c4d5e"])
        self.assertTrue(self.p.status()["ok"])
        self.assertEqual(self.p.status()["link"], "")   # nach dem Ende kein Link mehr

    def test_login_failure_says_anmeldung(self):
        self.p.request("tailscale-anmeldung")
        paket.install(self.cfg, fake(), stream=fake_stream(rc=1), sleep=lambda s: None)
        self.assertTrue(self.p.status()["meldung"].startswith("Die Anmeldung ist fehlgeschlagen"))

    def test_waits_for_backend_and_restarts(self):
        self.p.request("tailscale-anmeldung")
        waited = []
        run = fake(rc=2)
        paket.install(self.cfg, run, stream=fake_stream(), sleep=waited.append)
        self.assertIn(["systemctl", "restart", "tailscaled"], [c[0] for c in run.calls])
        self.assertEqual(len(waited), 60)
        self.assertTrue(self.p.status()["ok"])

    def test_backend_ready_no_wait(self):
        self.p.request("tailscale-anmeldung")
        waited = []
        run = fake(out='{"BackendState": "NeedsLogin"}')
        paket.install(self.cfg, run, stream=fake_stream(), sleep=waited.append)
        self.assertEqual(waited, [])
        self.assertNotIn(["systemctl", "restart", "tailscaled"], [c[0] for c in run.calls])

    def test_retries_on_no_backend(self):
        self.p.request("tailscale-anmeldung")
        tries = []

        def stream(args, env, timeout, on_line):
            tries.append(1)
            if len(tries) < 3:
                return 1, ["failed to connect to local tailscaled (which appears to be running). Got error: 503 Service Unavailable: no backend"]
            on_line("https://login.tailscale.com/a/abc")
            return 0, []
        paket.install(self.cfg, fake(out='{"BackendState": "NoState"}'), stream=stream, sleep=lambda s: None)
        self.assertEqual(len(tries), 3)
        self.assertTrue(self.p.status()["ok"])

    def test_gives_up_with_hint(self):
        self.p.request("tailscale-anmeldung")
        tries = []

        def stream(args, env, timeout, on_line):
            tries.append(1)
            return 1, ["503 Service Unavailable: no backend"]
        paket.install(self.cfg, fake(out='{"BackendState": "NoState"}\nlogin: tun not available'), stream=stream, sleep=lambda s: None)
        self.assertEqual(len(tries), 4)
        message = self.p.status()["meldung"]
        self.assertIn("nicht fertig", message)
        self.assertIn("journalctl -u tailscaled", message)

    def test_other_errors_no_retry(self):
        self.p.request("tailscale-anmeldung")
        tries = []

        def stream(args, env, timeout, on_line):
            tries.append(1)
            return 1, ["Error: changing settings via 'tailscale up' requires mentioning all non-default flags"]
        paket.install(self.cfg, fake(out='{"BackendState": "NeedsLogin"}'), stream=stream, sleep=lambda s: None)
        self.assertEqual(len(tries), 1)
        self.assertIn("non-default", self.p.status()["meldung"])

    def test_status_drops_foreign_links(self):
        for link in ("https://evil.example/a/x", "http://login.tailscale.com/a/x", "https://login.tailscale.com/a/x?y=1", "javascript:alert(1)", 5):
            with open(self.p.status_file, "w") as handle:
                json.dump({"paket": "tailscale-anmeldung", "id": "x", "laeuft": True, "zeit": int(__import__("time").time()), "link": link}, handle)
            self.assertEqual(self.p.status()["link"], "", link)


class LoginApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login

    def test_qr(self):
        import time
        self.login()
        with open(self.app.pakete.status_file, "w") as handle:
            json.dump({"paket": "tailscale-anmeldung", "id": "x", "laeuft": True, "zeit": int(time.time()), "link": "https://login.tailscale.com/a/abc123"}, handle)
        info = self.call("GET", "/api/paket")[1]
        self.assertEqual(info["link"], "https://login.tailscale.com/a/abc123")
        self.assertTrue(info["qr"] and set("".join(info["qr"])) <= {"0", "1"})
        self.assertEqual(self.call("POST", "/api/paket", {"paket": "tailscale-anmeldung", "passwort": "x" * 10})[0].status, 403)
