import http.client
import json
import os
import ssl
import threading
import unittest

from .helpers import PASSWORD, sandbox
from basalt import auth, server, tlscert


def read(*parts):
    with open(os.path.join(*parts), "rb") as handle:
        return handle.read()


class TlsTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        auth.set_password(os.path.join(self.cfg["state_dir"], "auth.json"), PASSWORD)
        tlscert.ensure(self.cfg["tls_dir"], hostname="mastiff-test", ips=[])
        tlscert.write_status(self.cfg["tls_dir"], self.cfg["status_dir"])
        self.app = server.App(self.cfg)
        self.app.encrypted = self.app.tls.ready()
        self.https = server.Server(("127.0.0.1", 0), self.app, self.app.tls)
        self.http = server.Server(("127.0.0.1", 0), self.app, handler=server.Redirect)
        for srv in (self.https, self.http):
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            self.addCleanup(srv.server_close)
            self.addCleanup(srv.shutdown)
        self.cfg["https_port"] = 8443

    def secure(self, method, path, body=None, headers=None, cafile=True):
        context = ssl.create_default_context(cafile=os.path.join(self.cfg["tls_dir"], "ca.crt") if cafile else None)
        connection = http.client.HTTPSConnection("127.0.0.1", self.https.server_port, timeout=10, context=context)
        head = {"X-Basalt": "1"} if method == "POST" else {}
        head.update(headers or {})
        connection.request(method, path, None if body is None else json.dumps(body).encode(), head)
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        return response, json.loads(payload) if response.headers.get_content_type() == "application/json" else payload

    def plain(self, method, path, headers=None, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.http.server_port, timeout=10)
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        return response, payload

    def test_certificate_chain_is_valid_for_a_strict_client(self):
        response, data = self.secure("GET", "/api/session")
        self.assertEqual(response.status, 200)
        self.assertTrue(data["verschluesselt"])

    def test_unknown_authority_is_refused(self):
        with self.assertRaises(ssl.SSLError):
            self.secure("GET", "/api/session", cafile=False)

    def test_old_tls_versions_are_not_offered(self):
        self.assertGreaterEqual(self.app.tls.context().minimum_version, ssl.TLSVersion.TLSv1_2)

    def test_cookie_is_secure_only_over_https(self):
        response, _ = self.secure("POST", "/api/login", {"passwort": PASSWORD})
        cookie = response.headers["Set-Cookie"]
        self.assertEqual(response.status, 200)
        self.assertIn("Secure", cookie)
        self.assertIn("HttpOnly", cookie)
        response, _ = self.secure("POST", "/api/logout", {}, {"Cookie": cookie.split(";")[0]})
        self.assertIn("Secure", response.headers["Set-Cookie"])

    def test_http_port_only_redirects(self):
        response, _ = self.plain("GET", "/api/status?a=1", {"Host": "192.168.1.5:8080"})
        self.assertEqual(response.status, 307)
        self.assertEqual(response.headers["Location"], "https://192.168.1.5:8443/api/status?a=1")
        response, _ = self.plain("GET", "/", {"Host": "[fe80::1]:8080"})
        self.assertEqual(response.headers["Location"], "https://[fe80::1]:8443/")
        # nie wird ein Anmeldeversuch über den unverschlüsselten Port angenommen
        response, payload = self.plain("POST", "/api/login", {"Host": "127.0.0.1", "X-Basalt": "1",
                                                              "Content-Length": "2"}, "{}")
        self.assertEqual(response.status, 403)
        self.assertNotIn("Set-Cookie", response.headers)

    def test_old_pages_waiting_for_a_restart_get_an_answer_instead_of_a_redirect(self):
        response, payload = self.plain("GET", "/api/session", {"Host": "192.168.1.5:8080"})
        data = json.loads(payload)
        self.assertEqual(response.status, 200)
        self.assertFalse(data["angemeldet"])
        self.assertTrue(data["https"])
        self.assertEqual(self.plain("GET", "/api/status", {"Host": "192.168.1.5:8080"})[0].status, 307)

    def test_redirect_cannot_be_aimed_at_a_foreign_site(self):
        self.assertEqual(self.plain("GET", "/", {"Host": "boese.example"})[0].status, 421)
        for path in ("http://boese.example/x", "//boese.example/x"):
            response, _ = self.plain("GET", path, {"Host": "192.168.1.5"})
            self.assertTrue(response.headers["Location"].startswith("https://192.168.1.5:8443/"), path)
            self.assertNotIn("boese", response.headers["Location"].split("/")[2])

    def test_authority_certificate_is_public_and_only_that(self):
        for fetch in (lambda: self.plain("GET", "/mastiffos-zertifikat.crt", {"Host": "127.0.0.1"}),
                      lambda: self.secure("GET", "/mastiffos-zertifikat.crt")):
            response, body = fetch()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Content-Type"], "application/x-x509-ca-cert")
            self.assertIn(b"BEGIN CERTIFICATE", body)
            self.assertNotIn(b"PRIVATE", body)
        for secret in ("ca.key", "server.key"):
            self.assertEqual(self.secure("GET", "/" + secret)[0].status, 404)

    def test_security_page_needs_login_and_shows_fingerprint(self):
        self.assertEqual(self.secure("GET", "/api/security")[0].status, 401)
        response, _ = self.secure("POST", "/api/login", {"passwort": PASSWORD})
        cookie = {"Cookie": response.headers["Set-Cookie"].split(";")[0]}
        info = self.secure("GET", "/api/security", headers=cookie)[1]
        self.assertTrue(info["https"] and info["verschluesselt"])
        self.assertRegex(info["zertifikat"]["ca_fingerabdruck"], r"^([0-9A-F]{2}:){31}[0-9A-F]{2}$")

    def test_silent_client_does_not_block_others(self):
        import socket
        silent = socket.create_connection(("127.0.0.1", self.https.server_port))
        self.addCleanup(silent.close)
        self.assertEqual(self.secure("GET", "/api/session")[0].status, 200)

    def test_renewed_certificate_is_used_without_restart(self):
        before = self.app.tls.context()
        tlscert.ensure(self.cfg["tls_dir"], hostname="mastiff-test", ips=["192.168.7.7"])
        self.assertIsNot(self.app.tls.context(), before)
        self.assertEqual(self.secure("GET", "/api/session")[0].status, 200)


class CertificateTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.folder = self.cfg["tls_dir"]

    def test_created_once_and_kept(self):
        self.assertTrue(tlscert.ensure(self.folder, "mastiff-test", ["192.168.1.9"]))
        self.assertFalse(tlscert.ensure(self.folder, "mastiff-test", ["192.168.1.9"]))
        self.assertEqual(oct(os.stat(os.path.join(self.folder, "ca.key")).st_mode & 0o777), "0o600")
        self.assertEqual(oct(os.stat(os.path.join(self.folder, "server.key")).st_mode & 0o777), "0o640")

    def test_new_address_gets_new_server_certificate_but_same_authority(self):
        tlscert.ensure(self.folder, "mastiff-test", ["192.168.1.9"])
        ca = read(self.folder, "ca.crt")
        self.assertTrue(tlscert.ensure(self.folder, "mastiff-test", ["192.168.1.10"]))
        self.assertEqual(read(self.folder, "ca.crt"), ca)
        names = tlscert.write_status(self.folder, self.cfg["status_dir"])["namen"]
        self.assertIn("192.168.1.10", names)
        self.assertNotIn("192.168.1.9", names)

    def test_authority_only_signs_for_this_host_and_private_addresses(self):
        import subprocess
        tlscert.ensure(self.folder, "mastiff-test", [])
        extension = os.path.join(self.base, "ext")
        with open(extension, "w") as handle:
            handle.write("basicConstraints=CA:FALSE\nsubjectAltName=DNS:www.example.com\n")
        key = os.path.join(self.base, "k")
        subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", key],
                       check=True, capture_output=True)
        request = subprocess.run(["openssl", "req", "-new", "-key", key, "-subj", "/CN=x"], check=True,
                                 capture_output=True).stdout
        csr = os.path.join(self.base, "c.csr")
        with open(csr, "wb") as handle:
            handle.write(request)
        crt = os.path.join(self.base, "evil.crt")
        subprocess.run(["openssl", "x509", "-req", "-in", csr, "-CA", os.path.join(self.folder, "ca.crt"), "-CAkey",
                        os.path.join(self.folder, "ca.key"), "-set_serial", "5", "-days", "5", "-extfile", extension,
                        "-out", crt], check=True, capture_output=True)
        result = subprocess.run(["openssl", "verify", "-CAfile", os.path.join(self.folder, "ca.crt"), crt],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("permitted subtree violation", result.stdout + result.stderr)

    def test_public_addresses_never_end_up_in_the_certificate(self):
        # Provider-IPv6 (2001:…) und öffentliche IPv4 sind auf einem Heim-NAS normal; sie dürfen nichts verhindern.
        tlscert.ensure(self.folder, "mastiff-test", ["192.168.1.9", "2001:db8::5", "203.0.113.7", "fd00::5", "fe80::1"])
        names = tlscert.write_status(self.folder, self.cfg["status_dir"])["namen"]
        self.assertIn("192.168.1.9", names)
        self.assertIn("fd00:0:0:0:0:0:0:5", [n.lower() for n in names])
        for foreign in ("2001:db8:0:0:0:0:0:5", "203.0.113.7"):
            self.assertNotIn(foreign, [n.lower() for n in names])

    def test_usual_local_names_are_covered(self):
        tlscert.ensure(self.folder, "mastiff-test", [])
        names = tlscert.write_status(self.folder, self.cfg["status_dir"])["namen"]
        for name in ("mastiff-test", "mastiff-test.local", "mastiff-test.fritz.box", "mastiff-test.lan", "localhost"):
            self.assertIn(name, names)

    def test_hostname_with_domain_uses_short_name(self):
        tlscert.ensure(self.folder, "Mastiff-Test.fritz.box", [])
        self.assertIn("mastiff-test", tlscert.write_status(self.folder, self.cfg["status_dir"])["namen"])

    def test_new_hostname_means_new_authority(self):
        tlscert.ensure(self.folder, "alt", [])
        before = read(self.folder, "ca.crt")
        tlscert.ensure(self.folder, "neu", [])
        self.assertNotEqual(read(self.folder, "ca.crt"), before)

    def test_odd_hostname_falls_back(self):
        self.assertEqual(tlscert.wanted_names("böse name;rm", [])[0][0], "mastiff-nas")


if __name__ == "__main__":
    unittest.main()
