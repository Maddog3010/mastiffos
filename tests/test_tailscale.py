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


def self_signed(folder, name, prefix):
    crt, key = os.path.join(folder, prefix + ".crt"), os.path.join(folder, prefix + ".key")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-days", "90",
                    "-subj", "/CN=" + name, "-addext", "subjectAltName=DNS:" + name, "-keyout", key, "-out", crt],
                   check=True, capture_output=True)
    return crt, key


class TailscaleHttpsTests(unittest.TestCase):
    NAME = "nas.tail1234.ts.net"

    def setUp(self):
        self.base, _ = sandbox(self)
        self.folder = os.path.join(self.base, "tls")
        os.makedirs(self.folder, exist_ok=True)
        self.calls = []

    def fake_cert(self, rc=0, err=""):
        def run(args, **kw):
            if args[:2] == ["tailscale", "cert"]:
                self.calls.append(args)
                if rc == 0:
                    tmp = os.path.dirname(args[3])
                    crt, key = self_signed(tmp, args[-1], "x")
                    os.replace(crt, args[3]); os.replace(key, args[5])
                return subprocess.CompletedProcess(args, rc, stdout="", stderr=err)
            return subprocess.run(args, **kw)
        return run

    def test_fetch_and_keep(self):
        changed, message = tlscert.ensure_tailscale(self.folder, self.NAME, run=self.fake_cert())
        self.assertEqual((changed, message), (True, ""))
        self.assertTrue(os.path.isfile(os.path.join(self.folder, "tailscale.crt")))
        with open(os.path.join(self.folder, "tailscale.name")) as handle:
            self.assertEqual(handle.read().strip(), self.NAME)
        # noch lange gültig: nicht erneut holen
        self.assertEqual(tlscert.ensure_tailscale(self.folder, self.NAME, run=self.fake_cert()), (False, ""))
        self.assertEqual(len(self.calls), 1)
        info = tlscert.write_status(self.folder, os.path.join(self.base, "status"))
        self.assertEqual(info["tailscale_https"]["name"], self.NAME)
        # Zugang aus: Dateien weg
        tlscert.ensure_tailscale(self.folder, None)
        self.assertFalse(os.path.exists(os.path.join(self.folder, "tailscale.crt")))

    def test_https_disabled_gives_hint(self):
        changed, message = tlscert.ensure_tailscale(self.folder, self.NAME, run=self.fake_cert(1, "500 Internal Server Error: your Tailscale account does not support getting TLS certs; HTTPS is not enabled"))
        self.assertFalse(changed)
        self.assertIn("HTTPS Certificates", message)
        self.assertFalse(os.path.exists(os.path.join(self.folder, "tailscale.crt")))

    def test_foreign_names_refused(self):
        for name in ("evil.example.com", "a b.ts.net", "x.ts.net", "../x.y.ts.net"):
            self.assertEqual(tlscert.ensure_tailscale(self.folder, name, run=self.fake_cert()), (False, ""))
        self.assertEqual(self.calls, [])

    def test_sni_picks_tailscale_cert(self):
        import socket
        import ssl
        import threading
        self_signed(self.folder, "nas", "server")
        crt, _ = self_signed(self.folder, self.NAME, "tailscale")
        with open(os.path.join(self.folder, "tailscale.name"), "w") as handle:
            handle.write(self.NAME + "\n")
        tls = server.Tls(self.folder)

        def served_name(sni):
            a, b = socket.socketpair()
            done = threading.Thread(target=lambda: (tls.context().wrap_socket(a, server_side=True).close()))
            done.start()
            client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            client.check_hostname = False
            client.verify_mode = ssl.CERT_NONE
            with client.wrap_socket(b, server_hostname=sni) as s:
                der = s.getpeercert(binary_form=True)
            done.join(5)
            pem = ssl.DER_cert_to_PEM_cert(der)
            out = subprocess.run(["openssl", "x509", "-noout", "-subject"], input=pem, capture_output=True, text=True).stdout
            return out
        self.assertIn(self.NAME, served_name(self.NAME))
        self.assertIn("CN = nas", served_name("nas"))
        self.assertIn("CN = nas", served_name("anders"))


class HttpsApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login

    def test_status_and_retry(self):
        self.app.tailscale._run = fake_run(STATUS)
        self.login()
        self.assertEqual(self.call("POST", "/api/tailscale/zertifikat", {})[0].status, 409)
        self.app.tailscale.set_enabled(True)
        with open(os.path.join(self.app.cfg["status_dir"], "zertifikat.json"), "w") as handle:
            json.dump({"tailscale_https": {"name": "nas.tail1234.ts.net", "ablauf": 2000000000, "meldung": ""}}, handle)
        info = self.call("GET", "/api/tailscale")[1]
        self.assertEqual(info["https"], {"ok": True, "ablauf": 2000000000, "meldung": ""})
        before = open(self.app.tailscale.file).read()
        self.assertEqual(self.call("POST", "/api/tailscale/zertifikat", {})[0].status, 200)
        self.assertNotEqual(open(self.app.tailscale.file).read(), before)
        self.assertTrue(self.app.tailscale.enabled())
