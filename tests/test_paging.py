"""Ordnerinhalt seitenweise: Sortierung, Seiten und „alle Namen“ kommen vom Server."""
import os
import unittest

from basalt import server
from tests import test_api


class PagingTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    tearDown = test_api.ApiTests.tearDown
    call = test_api.ApiTests.call
    login = test_api.ApiTests.login

    def make(self, count=25):
        if not self.cookie:
            self.login()
        folder = os.path.join(self.cfg["data_dir"], "Fotos")
        os.makedirs(os.path.join(folder, "Zeta"), exist_ok=True)
        for i in range(count):
            with open(os.path.join(folder, "f%03d.txt" % i), "w") as handle:
                handle.write("x" * (i + 1))

    def page(self, extra):
        response, body = self.call("GET", "/api/files?pfad=Fotos&" + extra)
        self.assertEqual(response.status, 200)
        return body

    def test_without_size_everything_as_before(self):
        self.make(5)
        body = self.page("")
        self.assertNotIn("gesamt", body)
        self.assertGreaterEqual(len(body["eintraege"]), 6)

    def test_pages_and_folders_first(self):
        self.make(25)
        first = self.page("groesse=10&seite=1&sort=name&richtung=auf")
        self.assertGreaterEqual(first["gesamt"], 26)
        self.assertEqual(first["seite"], 1)
        self.assertGreaterEqual(first["seiten"], 3)
        self.assertEqual(len(first["eintraege"]), 10)
        self.assertTrue(first["eintraege"][0]["ordner"])
        names = [e["name"] for e in first["eintraege"] if not e["ordner"]]
        self.assertEqual(names, sorted(names))
        last = self.page("groesse=10&seite=99")
        self.assertEqual(last["seite"], last["seiten"])
        self.assertTrue(last["eintraege"])

    def test_sort_by_size_descending(self):
        self.make(12)
        body = self.page("groesse=5&seite=1&sort=groesse&richtung=ab")
        sizes = [e["groesse"] for e in body["eintraege"] if not e["ordner"]]
        self.assertEqual(sizes, sorted(sizes, reverse=True))

    def test_all_names(self):
        self.make(30)
        body = self.page("namen=1")
        self.assertEqual(len(body["namen"]), body["gesamt"])
        self.assertGreaterEqual(body["bytes"], sum(range(1, 31)))

    def test_bad_values_do_not_break(self):
        self.make(3)
        self.assertEqual(self.page("groesse=abc")["eintraege"][0]["name"] is not None, True)
        self.assertTrue(self.page("groesse=5&seite=x")["eintraege"])
        self.assertLessEqual(len(self.page("groesse=99999")["eintraege"]), 1000)


if __name__ == "__main__":
    unittest.main()
