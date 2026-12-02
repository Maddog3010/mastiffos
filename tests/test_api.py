import http.client
import json
import os
import threading
import unittest
from urllib.parse import quote

from .helpers import PASSWORD, sandbox
from basalt import auth, server


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        auth.set_password(os.path.join(self.cfg["state_dir"], "auth.json"), PASSWORD)
        app = server.App(self.cfg)
        self.server = server.Server(("127.0.0.1", 0), app)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.cookie = None

    def call(self, method, path, body=None, headers=None, raw=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        head = {"X-Basalt": "1"} if method == "POST" else {}
        if self.cookie:
            head["Cookie"] = self.cookie
        head.update(headers or {})
        data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
        try:
            connection.request(method, path, data, head)
        except (BrokenPipeError, ConnectionResetError):
            pass          # Server hat schon geantwortet (z. B. 401) und die Verbindung geschlossen
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        if response.headers.get_content_type() == "application/json":
            payload = json.loads(payload)
        return response, payload

    def login(self):
        response, _ = self.call("POST", "/api/login", {"passwort": PASSWORD})
        self.assertEqual(response.status, 200)
        header = response.headers["Set-Cookie"]
        self.assertIn("HttpOnly", header)
        self.assertIn("SameSite=Strict", header)
        self.cookie = header.split(";")[0]

    def test_everything_needs_login(self):
        for path in ("/api/status", "/api/files", "/api/search?q=a", "/api/trash", "/api/shares",
                     "/api/download?pfad=x"):
            self.assertEqual(self.call("GET", path)[0].status, 401, path)
        for path in ("/api/folder", "/api/upload?pfad=&name=a", "/api/delete", "/api/trash/empty",
                     "/api/shares/add"):
            self.assertEqual(self.call("POST", path, {})[0].status, 401, path)

    def test_file_check(self):
        for path in ("/api/check",):
            self.assertEqual(self.call("GET", path)[0].status, 401)
        for path in ("/api/check/start", "/api/check/stop", "/api/check/settings", "/api/check/accept"):
            self.assertEqual(self.call("POST", path, {})[0].status, 401, path)
        self.login()
        self.assertEqual(self.call("POST", "/api/check/start", {}, {"X-Basalt": "0"})[0].status, 403)
        self.call("POST", "/api/upload?pfad=&name=a.txt", raw=b"abc")
        for expected in ("erfasst", "bewiesen"):
            self.assertEqual(self.call("POST", "/api/check/start", {})[0].status, 200)
            self.server.app.checks.tick()
            self.assertEqual(self.call("GET", "/api/check")[1]["zustand"], expected)
        self.assertEqual(self.call("GET", "/api/status")[1]["pruefung"]["zustand"], "bewiesen")
        self.assertEqual(self.call("POST", "/api/check/settings", {"intervall": 30})[0].status, 200)
        self.assertEqual(self.call("GET", "/api/check")[1]["intervall"], 30)
        self.assertEqual(self.call("POST", "/api/check/settings", {"intervall": 3})[0].status, 400)
        self.assertEqual(self.call("POST", "/api/check/accept", {"pfad": "a.txt"})[0].status, 404)
        self.assertEqual(self.call("POST", "/api/check/stop", {})[0].status, 200)

    def test_static_and_traversal(self):
        for path in ("/", "/app.js", "/app.css", "/desktop.js", "/skala.js", "/optik.js", "/hinweise.js", "/illu.js", "/roboto.woff", "/widgets.js", "/desktop.css", "/icon.png", "/logo.png"):
            response, _ = self.call("GET", path)
            self.assertEqual(response.status, 200)
            self.assertIn("script-src 'self'", response.headers["Content-Security-Policy"])
        for path in ("/../basalt/auth.py", "/web/app.js", "/%2e%2e/etc/passwd", "//etc/passwd"):
            self.assertEqual(self.call("GET", path)[0].status, 404, path)

    def test_foreign_requests(self):
        self.assertEqual(self.call("GET", "/", headers={"Host": "boese.example"})[0].status, 421)
        body = {"passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/login", body, {"X-Basalt": "0"})[0].status, 403)
        for origin in ("http://boese.example", "null"):
            self.assertEqual(self.call("POST", "/api/login", body, {"Origin": origin})[0].status, 403)
        self.assertFalse(server.allowed_client("8.8.8.8"))
        self.assertFalse(server.allowed_client("100.100.1.1"))
        self.assertTrue(server.allowed_client("192.168.178.20"))

    def test_lockout(self):
        codes = [self.call("POST", "/api/login", {"passwort": "falsch"})[0].status for _ in range(6)]
        self.assertEqual(codes, [401] * 4 + [429] * 2)

    def test_files(self):
        self.login()
        self.assertEqual(self.call("POST", "/api/shares/add", {"name": "Fotos"})[0].status, 200)
        name = "Bild ä&?.png"
        response, data = self.call("POST", "/api/upload?pfad=Fotos&name=" + quote(name), raw=b"\x89PNG123")
        self.assertEqual((response.status, data["name"]), (200, "Bild ä&_.png"))
        target = quote("Fotos/" + data["name"])
        response, payload = self.call("GET", "/api/download?pfad=" + target)
        self.assertEqual(payload, b"\x89PNG123")
        self.assertTrue(response.headers["Content-Disposition"].startswith("attachment"))
        response, _ = self.call("GET", "/api/download?ansicht=1&pfad=" + target)
        self.assertEqual(response.headers["Content-Type"], "image/png")
        self.call("POST", "/api/upload?pfad=Fotos&name=x.html", raw=b"<script>1</script>")
        self.assertEqual(self.call("GET", "/api/download?ansicht=1&pfad=Fotos/x.html")[0].status, 400)
        response, _ = self.call("GET", "/api/download?pfad=Fotos/x.html")
        self.assertEqual(response.headers["Content-Type"], "application/octet-stream")
        self.assertEqual(self.call("GET", "/api/download?pfad=../state/auth.json")[0].status, 400)
        self.assertEqual(self.call("POST", "/api/delete", {"pfad": "Fotos"})[0].status, 409)
        self.assertEqual(self.call("POST", "/api/delete", {"pfad": "Fotos/x.html"})[0].status, 200)
        entry = self.call("GET", "/api/trash")[1]["eintraege"][0]
        self.assertEqual(self.call("POST", "/api/trash/restore", {"id": entry["id"]})[0].status, 200)
        self.assertEqual(len(self.call("GET", "/api/files?pfad=Fotos")[1]["eintraege"]), 2)
        status = self.call("GET", "/api/status")[1]
        self.assertTrue(status["datentraeger_da"])
        self.assertEqual(status["freigaben"]["freigaben"][0]["name"], "Fotos")
        self.assertIn("Fotos", status["inhalt"]["ordner"])

    def test_bad_input(self):
        self.login()
        self.assertEqual(self.call("POST", "/api/folder", raw=b"nix")[0].status, 400)
        self.assertEqual(self.call("POST", "/api/folder", raw=b"[1]")[0].status, 400)
        self.assertEqual(self.call("POST", "/api/folder", {"pfad": 5, "name": "a"})[0].status, 400)
        self.assertEqual(self.call("POST", "/api/folder", raw=b"x" * 70000 )[0].status, 413)
        self.assertEqual(self.call("POST", "/api/nichts", {})[0].status, 404)

    def test_logout(self):
        self.login()
        self.call("POST", "/api/logout", {})
        self.assertEqual(self.call("GET", "/api/status")[0].status, 401)


if __name__ == "__main__":
    unittest.main()
