import json
import os
import shutil
import unittest
from urllib.parse import quote

from basalt import schnappschuss as snap
from . import test_api, test_users
from .helpers import PASSWORD

PW = test_users.PW


class ZeitApiTests(unittest.TestCase):
    """Zeitreise über die Schnittstelle: Rechte, Pfade, Zurückholen."""
    call = test_api.ApiTests.call
    signin = test_users.PermissionTests.signin
    post = test_users.PermissionTests.post
    get = test_users.PermissionTests.get

    def setUp(self):
        test_api.ApiTests.setUp(self)
        self.server.app.users.taken = lambda name: False
        self.signin()
        self.admin = self.cookie
        for share in ("Fotos", "Doku", "Privat"):
            self.post("/api/shares/add", {"name": share})
            self.call("POST", "/api/upload?pfad=%s&name=%s.txt" % (share, share), raw=b"inhalt-" + share.encode())
        self.post("/api/users/add", {"name": "anna", "passwort": PW, "rolle": "benutzer"})
        for share, right in (("Fotos", "schreiben"), ("Doku", "lesen")):
            self.post("/api/shares/rights", {"freigabe": share, "benutzer": "anna", "recht": right})
        self.signin("anna", PW)
        self.anna = self.cookie
        self.cookie = self.admin
        for share in ("Fotos", "Doku", "Privat"):
            snap.create(self.cfg, share, 1_700_000_000)
        self.point = snap.make_name(1_700_000_000)

    def as_(self, who):
        self.cookie = who

    def test_user_sees_snapshots_of_own_shares_only(self):
        self.as_(self.anna)
        names = sorted(f["name"] for f in self.get("/api/zeitreise/freigaben")["freigaben"])
        self.assertEqual(names, ["Doku", "Fotos"])
        rights = {f["name"]: f["recht"] for f in self.get("/api/zeitreise/freigaben")["freigaben"]}
        self.assertEqual(rights, {"Fotos": "schreiben", "Doku": "lesen"})
        self.assertEqual(len(self.get("/api/zeitreise/punkte?freigabe=Fotos")["punkte"]), 1)
        for route in ("punkte?freigabe=Privat", "ordner?freigabe=Privat&punkt=" + self.point,
                      "unterschiede?freigabe=Privat&punkt=" + self.point,
                      "datei?freigabe=Privat&punkt=%s&pfad=Privat.txt" % self.point):
            self.get("/api/zeitreise/" + route, 404)

    def test_user_downloads_file_from_a_snapshot(self):
        self.as_(self.anna)
        response, data = self.call("GET", "/api/zeitreise/datei?freigabe=Doku&punkt=%s&pfad=Doku.txt" % self.point)
        self.assertEqual((response.status, data), (200, b"inhalt-Doku"))
        for bad in ("../Privat/Privat.txt", "..%2F..%2Fetc%2Fpasswd", ".zeitreise", "Doku.txt%00"):
            response, _ = self.call("GET", "/api/zeitreise/datei?freigabe=Doku&punkt=%s&pfad=%s" % (self.point, bad))
            self.assertIn(response.status, (400, 403, 404), bad)
        for bad_point in ("../Fotos", "20260101-000000", ""):
            response, _ = self.call("GET", "/api/zeitreise/ordner?freigabe=Doku&punkt=%s" % quote(bad_point))
            self.assertIn(response.status, (400, 404), bad_point)
        response, _ = self.call("GET", "/api/zeitreise/ordner?freigabe=..&punkt=" + self.point)
        self.assertIn(response.status, (403, 404))

    def test_restore_needs_write_right(self):
        os.unlink(os.path.join(self.cfg["data_dir"], "Fotos", "Fotos.txt"))
        os.unlink(os.path.join(self.cfg["data_dir"], "Doku", "Doku.txt"))
        self.as_(self.anna)
        result = self.post("/api/zeitreise/zurueck", {"freigabe": "Fotos", "punkt": self.point, "pfad": "Fotos.txt"})
        self.assertEqual(result["dateien"], 1)
        self.assertTrue(os.path.exists(os.path.join(self.cfg["data_dir"], "Fotos", "Fotos.txt")))
        self.post("/api/zeitreise/zurueck", {"freigabe": "Doku", "punkt": self.point, "pfad": "Doku.txt"}, 403)
        self.post("/api/zeitreise/zurueck", {"freigabe": "Privat", "punkt": self.point, "pfad": "Privat.txt"}, 404)
        self.assertFalse(os.path.exists(os.path.join(self.cfg["data_dir"], "Doku", "Doku.txt")))
        self.as_(self.admin)
        self.post("/api/zeitreise/zurueck", {"freigabe": "Privat", "punkt": self.point, "pfad": "Privat.txt"})

    def test_restore_is_logged_without_file_names(self):
        os.unlink(os.path.join(self.cfg["data_dir"], "Fotos", "Fotos.txt"))
        self.as_(self.anna)
        self.post("/api/zeitreise/zurueck", {"freigabe": "Fotos", "punkt": self.point, "pfad": "Fotos.txt"})
        self.as_(self.admin)
        entries = self.get("/api/events")["eintraege"]
        line = [e for e in entries if "Zeitreise" in e["text"]][0]
        self.assertEqual(line["von"], "anna")
        self.assertNotIn("Fotos.txt", json.dumps(entries))

    def test_only_admin_changes_settings_and_runs(self):
        self.as_(self.anna)
        for path in ("/api/zeitreise/einstellungen", "/api/zeitreise/jetzt", "/api/platten/test",
                     "/api/platten/einstellungen", "/api/geraete/koppeln-start"):
            self.post(path, {}, 403)
        for path in ("/api/zeitreise", "/api/platten", "/api/gesundheit", "/api/geraete"):
            self.get(path, 403)

    def test_admin_settings_and_overview(self):
        self.post("/api/zeitreise/einstellungen", {"aktiv": True, "freigaben": ["Fotos", "Privat"]})
        data = self.get("/api/zeitreise")
        self.assertTrue(data["einstellungen"]["aktiv"])
        self.assertEqual({f["name"] for f in data["freigaben"] if f["an"]}, {"Fotos", "Privat"})
        self.post("/api/zeitreise/einstellungen", {"freigaben": ["../etc"]}, 400)
        self.post("/api/zeitreise/einstellungen", {"aktiv": True, "freigaben": []}, 400)
        self.post("/api/zeitreise/jetzt", {})
        self.assertTrue(os.path.exists(os.path.join(self.cfg["state_dir"], "zeitreise-auftrag", "aktion")))

    def test_platten_and_health_endpoints(self):
        platten = self.get("/api/platten")
        self.assertIn("einstellungen", platten)
        self.post("/api/platten/test", {"art": "kurz"})
        self.post("/api/platten/test", {"art": "alle"}, 400)
        self.post("/api/platten/einstellungen", {"warn_temp": 46})
        self.assertEqual(self.get("/api/platten")["einstellungen"]["warn_temp"], 46)
        self.post("/api/platten/einstellungen", {"warn_temp": 1}, 400)
        health = self.get("/api/gesundheit")
        self.assertTrue(0 <= health["punkte"] <= 100)
        self.assertEqual(sum(a["max"] for a in health["bereiche"]), 100)
        self.assertEqual([a["id"] for a in health["bereiche"]], ["daten", "zugang", "system", "warnung"])

    def test_storage_contains_forecast_and_disks(self):
        data = self.get("/api/storage")
        self.assertIn("prognose", data)
        self.assertIn("platten", data)

    def test_status_has_forecast_key(self):
        self.assertIn("prognose", self.get("/api/status"))

    def test_status_contains_nothing_new_that_leaks(self):
        text = json.dumps(self.get("/api/status"))
        self.assertNotIn(PASSWORD, text)


if __name__ == "__main__":
    unittest.main()
