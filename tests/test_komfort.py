"""Konflikte beim Kopieren, Hochladen mit Wiederaufnahme und Änderungsstand."""
import io
import os
import time
import unittest

from tests import test_api


class KomfortTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    tearDown = test_api.ApiTests.tearDown
    call = test_api.ApiTests.call
    login = test_api.ApiTests.login

    def prepare(self):
        self.login()
        base = os.path.join(self.cfg["data_dir"], "Fotos")
        os.makedirs(os.path.join(base, "Ziel"), exist_ok=True)
        with open(os.path.join(base, "a.txt"), "w") as handle:
            handle.write("neu")
        with open(os.path.join(base, "Ziel", "a.txt"), "w") as handle:
            handle.write("alt")
        return base

    def wait(self):
        for _ in range(100):
            jobs = self.call("GET", "/api/auftraege")[1]["auftraege"]
            if jobs and jobs[0]["zustand"] != "laeuft":
                return jobs[0]
            time.sleep(0.05)
        self.fail("Auftrag nicht fertig")

    def copy(self, mode):
        self.call("POST", "/api/copy", {"pfade": ["Fotos/a.txt"], "ziel": "Fotos/Ziel", "hintergrund": True, "konflikt": mode})
        return self.wait()

    def test_conflict_check(self):
        self.prepare()
        body = self.call("POST", "/api/kopieren/pruefen", {"pfade": ["Fotos/a.txt"], "ziel": "Fotos/Ziel"})[1]
        self.assertEqual(body["konflikte"], ["a.txt"])
        self.assertEqual(self.call("POST", "/api/kopieren/pruefen", {"pfade": ["Fotos/Ziel/a.txt"], "ziel": "Fotos/Ziel"})[1]["konflikte"], [])

    def test_skip(self):
        base = self.prepare()
        job = self.copy("ueberspringen")
        self.assertEqual((job["zustand"], job["uebersprungen"]), ("fertig", 1))
        self.assertEqual(open(os.path.join(base, "Ziel", "a.txt")).read(), "alt")
        self.assertEqual(sorted(os.listdir(os.path.join(base, "Ziel"))), ["a.txt"])

    def test_replace_moves_old_to_trash(self):
        base = self.prepare()
        job = self.copy("ersetzen")
        self.assertEqual((job["zustand"], job["ersetzt"]), ("fertig", 1))
        self.assertEqual(open(os.path.join(base, "Ziel", "a.txt")).read(), "neu")
        self.assertEqual(len(self.call("GET", "/api/trash")[1]["eintraege"]), 1)

    def test_keep_both(self):
        base = self.prepare()
        job = self.copy("beide")
        self.assertEqual(job["zustand"], "fertig")
        self.assertEqual(sorted(os.listdir(os.path.join(base, "Ziel"))), ["a (2).txt", "a.txt"])

    def part(self, ident, offset, total, data, name="gross.bin"):
        connection = __import__("http.client").client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        connection.request("POST", "/api/upload/teil?pfad=Fotos&name=%s&id=%s&offset=%d&gesamt=%d" % (name, ident, offset, total), data,
                           {"Cookie": self.cookie, "X-Basalt": "1", "Content-Length": str(len(data))})
        response = connection.getresponse()
        import json
        return response.status, json.loads(response.read() or b"{}")

    def test_resumable_upload(self):
        base = self.prepare()
        data = os.urandom(300000)
        ident = "abcdef0123456789"
        self.assertEqual(self.call("GET", "/api/upload/stand?pfad=Fotos&id=" + ident)[1]["groesse"], 0)
        status, body = self.part(ident, 0, len(data), data[:100000])
        self.assertEqual((status, body["fertig"], body["groesse"]), (200, False, 100000))
        self.assertEqual(self.call("GET", "/api/upload/stand?pfad=Fotos&id=" + ident)[1]["groesse"], 100000)
        self.assertEqual(self.part(ident, 50000, len(data), data[50000:100000])[0], 409)      # falscher Anschluss
        status, body = self.part(ident, 100000, len(data), data[100000:200000])
        self.assertEqual(body["groesse"], 200000)
        status, body = self.part(ident, 200000, len(data), data[200000:])
        self.assertEqual((status, body["fertig"], body["name"]), (200, True, "gross.bin"))
        self.assertEqual(open(os.path.join(base, "gross.bin"), "rb").read(), data)
        self.assertEqual([n for n in os.listdir(base) if n.startswith(".teil")], [])

    def test_part_rejects_bad_input(self):
        self.prepare()
        self.assertEqual(self.part("../x", 0, 10, b"x")[0], 400)
        self.assertEqual(self.part("abcdef0123456789", 0, 10, b"xxxxxxxxxxxxxxx")[0], 400)
        self.assertEqual(self.part("abcdef0123456789", 5, 10, b"xxxxx")[0], 409)

    def test_stamp_changes(self):
        base = self.prepare()
        first = self.call("GET", "/api/files?pfad=Fotos&stand=1")[1]["stand"]
        time.sleep(0.02)
        open(os.path.join(base, "neu.txt"), "w").close()
        self.assertNotEqual(self.call("GET", "/api/files?pfad=Fotos&stand=1")[1]["stand"], first)


if __name__ == "__main__":
    unittest.main()
