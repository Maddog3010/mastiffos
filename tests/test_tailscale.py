import json
import os
import subprocess
import unittest
from unittest import mock

from . import test_admin
from .helpers import PASSWORD, sandbox
from basalt import server, tailscale, tlscert

STATUS = json.dumps({"BackendState": "Running", "Self": {"DNSName": "Nas.Tail1234.ts.net.", "TailscaleIPs": ["100.101.102.103", "fd7a:115c:a1e0::1", "8.8.8.8"]}})


def fake_run(text, code=0):
    return lambda args, **kw: subprocess.CompletedProcess(args, code, stdout=text, stderr="")


class ParseTests(unittest.TestCase):
    def test_ranges(self):
        for host, expected in (("100.64.0.1", True), ("100.127.255.254", True), ("100.128.0.1", False), ("100.63.255.255", False),
                               ("fd7a:115c:a1e0::5", True), ("fd7a:115c:a1e1::5", False), ("8.8.8.8", False), ("quatsch", False)):
            self.assertEqual(tailscale.is_tailscale(host), expected, host)

    def test_status(self):
        info = tailscale.parse_status(STATUS)
        self.assertEqual(info, {"laeuft": True, "name": "nas.tail1234.ts.net", "adressen": ["100.101.102.103", "fd7a:115c:a1e0::1"]})

    def test_hostile_status_is_ignored(self):
        for text in ("", "[]", "null", "{", json.dumps({"BackendState": "Running", "Self": {"DNSName": "evil.example.com.", "TailscaleIPs": "x"}}),
                     json.dumps({"Self": {"DNSName": "a b.ts.net", "TailscaleIPs": [1, None]}})):
            info = tailscale.parse_status(text)
            self.assertIsNone(info["name"], text)
            self.assertEqual(info["adressen"], [], text)

    def test_not_installed_or_not_running(self):
        def missing(args, **kw):
            raise FileNotFoundError
        self.assertEqual(tailscale.read_status(missing)[0], False)
        installed, info = tailscale.read_status(fake_run(json.dumps({"BackendState": "NeedsLogin"})))
        self.assertEqual((installed, info["laeuft"]), (True, False))


class SwitchTests(unittest.TestCase):
    def setUp(self):
        _, self.cfg = sandbox(self)

    def test_default_off_and_persists(self):
        ts = tailscale.Tailscale(self.cfg, fake_run(STATUS))
        self.assertFalse(ts.enabled())
        self.assertIsNone(ts.host_name())
        ts.set_enabled(True)
        self.assertTrue(tailscale.Tailscale(self.cfg, fake_run(STATUS)).enabled())
        self.assertEqual(ts.host_name(), "nas.tail1234.ts.net")
        ts.set_enabled(False)
        self.assertIsNone(ts.host_name())

    def test_broken_file_means_off(self):
        with open(os.path.join(self.cfg["state_dir"], "tailscale.json"), "w") as handle:
            handle.write("{kaputt")
        self.assertFalse(tailscale.Tailscale(self.cfg).enabled())

    def test_gate(self):
        self.assertFalse(server.allowed_client("100.101.102.103"))
        self.assertTrue(server.allowed_client("100.101.102.103", True))
        self.assertFalse(server.allowed_client("8.8.8.8", True))
        self.assertFalse(server.allowed_client("100.128.0.1", True))
        self.assertTrue(server.allowed_client("192.168.1.5"))
        self.assertTrue(server.allowed_client("fd7a:115c:a1e0::9", True))

    def test_host_header(self):
        self.assertFalse(server.allowed_host("nas.tail1234.ts.net:8443", "nas"))
        self.assertTrue(server.allowed_host("nas.tail1234.ts.net:8443", "nas", ["nas.tail1234.ts.net"]))
        self.assertFalse(server.allowed_host("evil.ts.net", "nas", ["nas.tail1234.ts.net"]))


class ApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_switch(self):
        self.app.tailscale._run = fake_run(STATUS)
        self.assertEqual(self.call("GET", "/api/tailscale")[0].status, 401)
        self.login()
        info = self.call("GET", "/api/tailscale")[1]
        self.assertEqual((info["aktiv"], info["installiert"], info["laeuft"], info["name"]), (False, True, True, "nas.tail1234.ts.net"))
        self.assertEqual(self.call("POST", "/api/tailscale", {"aktiv": True, "passwort": "falsch!!!!"})[0].status, 403)
        self.assertEqual(self.call("POST", "/api/tailscale", {"aktiv": "ja", "passwort": PASSWORD})[0].status, 400)
        self.assertFalse(self.app.tailscale.enabled())
        response, body = self.call("POST", "/api/tailscale", {"aktiv": True, "passwort": PASSWORD})
        self.assertEqual(response.status, 200)
        self.assertTrue(body["aktiv"])
        self.assertTrue(self.app.tailscale.enabled())
        self.assertIn("nas.tail1234.ts.net", self.app.extra_hosts())
        self.call("POST", "/api/tailscale", {"aktiv": False, "passwort": PASSWORD})
        self.assertNotIn("nas.tail1234.ts.net", self.app.extra_hosts())

    def test_normal_user_cannot_touch_it(self):
        self.login()
        self.add_user("anna")
        self.cookie = None
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("GET", "/api/tailscale")[0].status, 403)
        self.assertEqual(self.call("POST", "/api/tailscale", {"aktiv": True, "passwort": "passwort-anna"})[0].status, 403)


class CertTests(unittest.TestCase):
    def setUp(self):
        self.base, _ = sandbox(self)
        self.folder = os.path.join(self.base, "tls")
        self.extra = (["100.101.102.103"], "nas.tail1234.ts.net")

    def names(self):
        return tlscert._read_san(os.path.join(self.folder, "server.crt"))

    def test_new_ca_signs_tailscale_names(self):
        tlscert.ensure(self.folder, "nas", ["192.168.1.5"], tailscale=self.extra)
        ca = os.path.join(self.folder, "ca.crt")
        self.assertTrue(tlscert.ca_allows_tailscale(ca))
        dns, ips = self.names()
        self.assertIn("nas.tail1234.ts.net", dns)
        self.assertIn("100.101.102.103", ips)
        subprocess.run(["openssl", "verify", "-CAfile", ca, os.path.join(self.folder, "server.crt")], check=True, capture_output=True)
        # ohne Tailscale verschwinden die Namen wieder
        self.assertTrue(tlscert.ensure(self.folder, "nas", ["192.168.1.5"]))
        self.assertNotIn("100.101.102.103", self.names()[1])

    def test_old_ca_keeps_working_and_gets_no_tailscale_names(self):
        with mock.patch.object(tlscert, "TAILSCALE_NETS", ()):
            tlscert.ensure(self.folder, "nas", ["192.168.1.5"])
        ca = os.path.join(self.folder, "ca.crt")
        self.assertFalse(tlscert.ca_allows_tailscale(ca))
        tlscert.ensure(self.folder, "nas", ["192.168.1.5"], tailscale=self.extra)
        dns, ips = self.names()
        self.assertNotIn("nas.tail1234.ts.net", dns)
        self.assertNotIn("100.101.102.103", ips)
        subprocess.run(["openssl", "verify", "-CAfile", ca, os.path.join(self.folder, "server.crt")], check=True, capture_output=True)

    def test_foreign_names_are_not_added(self):
        tlscert.ensure(self.folder, "nas", ["192.168.1.5"], tailscale=(["8.8.8.8", "100.101.102.103"], "evil.example.com"))
        dns, ips = self.names()
        self.assertNotIn("evil.example.com", dns)
        self.assertNotIn("8.8.8.8", ips)
        self.assertIn("100.101.102.103", ips)


class TunTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login

    def test_missing_tun_and_container(self):
        self.login()
        info = self.call("GET", "/api/tailscale")[1]
        self.assertEqual((info["tun"], info["container"]), (False, ""))
        with open(self.app.cfg["container_file"], "w") as handle:
            handle.write("lxc\n")
        open(self.app.cfg["tun_path"], "w").close()
        info = self.call("GET", "/api/tailscale")[1]
        self.assertEqual((info["tun"], info["container"]), (True, "lxc"))

    def test_hostile_container_name_dropped(self):
        self.login()
        with open(self.app.cfg["container_file"], "w") as handle:
            handle.write("<script>")
        self.assertEqual(self.call("GET", "/api/tailscale")[1]["container"], "")
