"""Suchindex: Aufbau, Treffer mit Filtern, Rechte und Ausweichen auf die alte Suche."""
import os
import time
import unittest

from basalt import suche
from tests import test_api


class SucheTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    tearDown = test_api.ApiTests.tearDown
    call = test_api.ApiTests.call
    login = test_api.ApiTests.login

    def files(self):
        base = os.path.join(self.cfg["data_dir"], "Fotos")
        os.makedirs(os.path.join(base, "Urlaub"), exist_ok=True)
        for name in ("Urlaub/strand.jpg", "Urlaub/film.mp4", "notiz-strand.txt", "x_y.txt", "50%.txt"):
            with open(os.path.join(base, name), "w") as handle:
                handle.write("abc")

    def index(self):
        self.login()
        self.files()
        index = self.server.app.suche
        index._build()
        self.assertTrue(index.ready())
        return index

    def test_find_and_filters(self):
        index = self.index()
        hits, more = index.find("strand")
        self.assertEqual(sorted(h["pfad"] for h in hits), ["Fotos/Urlaub/strand.jpg", "Fotos/notiz-strand.txt"])
        self.assertFalse(more)
        self.assertEqual([h["pfad"] for h in index.find("strand", art="bild")[0]], ["Fotos/Urlaub/strand.jpg"])
        self.assertEqual([h["pfad"] for h in index.find("urlaub", art="ordner")[0]], ["Fotos/Urlaub"])
        self.assertEqual([h["pfad"] for h in index.find("strand", prefix="Fotos/Urlaub")[0]], ["Fotos/Urlaub/strand.jpg"])

    def test_special_characters_are_literal(self):
        index = self.index()
        self.assertEqual([h["name"] for h in index.find("50%")[0]], ["50%.txt"])
        self.assertEqual([h["name"] for h in index.find("x_y")[0]], ["x_y.txt"])
        self.assertEqual(index.find("%")[0][0]["name"], "50%.txt")

    def test_roots_limit_and_empty(self):
        index = self.index()
        self.assertEqual(index.find("strand", roots=[])[0], [])
        self.assertEqual(index.find("strand", roots=["Doku"])[0], [])
        self.assertEqual(len(index.find("strand", roots=["Fotos"])[0]), 2)
        self.assertEqual(index.find("   ")[0], [])

    def test_deleted_files_drop_out(self):
        index = self.index()
        os.remove(os.path.join(self.cfg["data_dir"], "Fotos", "notiz-strand.txt"))
        self.assertEqual([h["pfad"] for h in index.find("strand")[0]], ["Fotos/Urlaub/strand.jpg"])

    def test_api_uses_index_and_reports_state(self):
        index = self.index()
        body = self.call("GET", "/api/search?q=strand&art=bild")[1]
        self.assertEqual([h["pfad"] for h in body["treffer"]], ["Fotos/Urlaub/strand.jpg"])
        self.assertTrue(body["index"]["bereit"])
        body = self.call("GET", "/api/search?q=strand&in=Fotos/Urlaub")[1]
        self.assertEqual(len(body["treffer"]), 1)
        self.assertEqual(self.call("GET", "/api/search?q=strand&in=Gibtsnicht")[1]["treffer"], [])

    def test_fallback_without_index(self):
        self.login()
        self.files()
        body = self.call("GET", "/api/search?q=strand")[1]
        self.assertFalse(body["index"]["bereit"])
        self.assertEqual(len(body["treffer"]), 2)

    def test_rebuild_route_and_due(self):
        self.login()
        self.files()
        response, body = self.call("POST", "/api/suche/aufbauen", {})
        self.assertEqual(response.status, 200)
        for _ in range(50):
            if self.server.app.suche.ready() and not self.server.app.suche.job["laeuft"]:
                break
            time.sleep(0.1)
        self.assertTrue(self.server.app.suche.ready())
        self.assertFalse(self.server.app.suche.due())
        self.assertTrue(self.server.app.suche.due(now=time.time() + suche.REBUILD_HOURS * 3600 + 5))


if __name__ == "__main__":
    unittest.main()
