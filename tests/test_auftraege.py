"""Kopieren im Hintergrund: Fortschritt, Abbruch, Aufräumen und Rechte."""
import os
import time
import unittest

from basalt.files import FileError
from tests import test_api


class AuftraegeTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    tearDown = test_api.ApiTests.tearDown
    call = test_api.ApiTests.call
    login = test_api.ApiTests.login

    def make(self):
        self.login()
        base = os.path.join(self.cfg["data_dir"], "Fotos")
        os.makedirs(os.path.join(base, "Quelle", "unter"), exist_ok=True)
        os.makedirs(os.path.join(base, "Ziel"), exist_ok=True)
        for name in ("a.bin", "unter/b.bin"):
            with open(os.path.join(base, "Quelle", name), "wb") as handle:
                handle.write(b"x" * 300000)
        return base

    def wait(self, state="fertig"):
        for _ in range(100):
            jobs = self.call("GET", "/api/auftraege")[1]["auftraege"]
            if jobs and jobs[0]["zustand"] != "laeuft":
                return jobs[0]
            time.sleep(0.05)
        self.fail("Auftrag wurde nicht fertig")

    def test_background_copy(self):
        base = self.make()
        response, body = self.call("POST", "/api/copy", {"pfade": ["Fotos/Quelle"], "ziel": "Fotos/Ziel", "hintergrund": True})
        self.assertEqual(response.status, 200)
        self.assertIn("auftrag", body)
        job = self.wait()
        self.assertEqual(job["zustand"], "fertig")
        self.assertEqual(job["fertig_bytes"], 600000)
        self.assertEqual(job["gesamt_bytes"], 600000)
        self.assertTrue(os.path.exists(os.path.join(base, "Ziel", "Quelle", "unter", "b.bin")))
        self.assertEqual(job["neu"], ["Fotos/Ziel/Quelle"])

    def test_sync_copy_still_works(self):
        base = self.make()
        response, body = self.call("POST", "/api/copy", {"pfade": ["Fotos/Quelle"], "ziel": "Fotos/Ziel"})
        self.assertEqual(response.status, 200)
        self.assertNotIn("auftrag", body)
        self.assertTrue(os.path.exists(os.path.join(base, "Ziel", "Quelle", "a.bin")))

    def test_cancel_removes_partial_target(self):
        base = self.make()
        store = self.server.app.store
        with self.assertRaises(FileError):
            store.copy("Fotos/Quelle", "Fotos/Ziel", progress=lambda n: None, cancelled=lambda: True)
        self.assertEqual(os.listdir(os.path.join(base, "Ziel")), [])

    def test_cancel_route(self):
        self.make()
        self.assertEqual(self.call("POST", "/api/auftraege/abbrechen", {"id": "gibtsnicht"})[0].status, 404)
        ident = self.call("POST", "/api/copy", {"pfade": ["Fotos/Quelle"], "ziel": "Fotos/Ziel", "hintergrund": True})[1]["auftrag"]
        self.assertEqual(self.call("POST", "/api/auftraege/abbrechen", {"id": ident})[0].status, 200)
        self.assertIn(self.wait()["zustand"], ("fertig", "abgebrochen"))

    def test_error_is_reported(self):
        self.make()
        response, body = self.call("POST", "/api/copy", {"pfade": ["Fotos/Quelle"], "ziel": "Fotos/Quelle", "hintergrund": True})
        self.assertIn(response.status, (200, 400, 409))
        if response.status == 200:
            self.assertEqual(self.wait()["zustand"], "fehler")

    def test_permission_checked_before_start(self):
        self.make()
        self.assertGreaterEqual(self.call("POST", "/api/copy", {"pfade": ["../etc"], "ziel": "Fotos/Ziel", "hintergrund": True})[0].status, 400)


if __name__ == "__main__":
    unittest.main()
