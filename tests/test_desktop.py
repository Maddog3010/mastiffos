import unittest
from tests import test_api


class DesktopTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    call = test_api.ApiTests.call

    def test_dateien_und_rahmen(self):
        for path in ("/desktop.js", "/skala.js", "/optik.js", "/hinweise.js", "/illu.js", "/roboto.woff", "/widgets.js", "/desktop.css", "/logo.png", "/icon.png", "/app.js"):
            response, _ = self.call("GET", path)
            self.assertEqual(response.status, 200, path)
        response, _ = self.call("GET", "/")
        csp = response.headers["Content-Security-Policy"]
        self.assertIn("frame-ancestors 'self'", csp)
        self.assertIn("frame-src 'self'", csp)
        self.assertNotIn("unsafe-inline", csp)

    def test_kein_fremdes_framing(self):
        response, _ = self.call("GET", "/")
        self.assertNotIn("frame-ancestors *", response.headers["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()
