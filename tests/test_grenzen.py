"""Speichergrenzen je Freigabe: Prüfung beim Hochladen und Kopieren, Samba-Anzeige."""
import io
import os
import unittest

from basalt import apply
from basalt.files import FileError, Store
from basalt.shares import Shares, sanitize
from tests.helpers import sandbox


class GrenzenTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.store = Store(self.cfg["data_dir"])
        self.shares = Shares(self.store, self.cfg["state_dir"], self.cfg["status_dir"])
        self.shares.add("Foto")
        self.shares.add("Frei")
        self.limit = {"Foto": 1000}
        self.store.limit_of = lambda name: self.limit.get(name, 0)
        self.store.limits_changed()

    def upload(self, share, size, name="a.bin"):
        return self.store.save_upload(share, name, io.BytesIO(b"x" * size), size)

    def test_einstellung_wird_geprueft(self):
        self.shares.update("Foto", grenze_gb=5)
        self.assertEqual(self.shares.load()["freigaben"][0]["grenze_gb"], 5)
        for bad in (-1, 100001, 1.5, "5", True):
            with self.assertRaises(FileError):
                self.shares.update("Foto", grenze_gb=bad)
        self.assertEqual(sanitize({"freigaben": [{"name": "x", "grenze_gb": "9"}]})["freigaben"][0]["grenze_gb"], 0)

    def test_upload_bis_zur_grenze(self):
        self.upload("Foto", 600, "a.bin")
        self.upload("Foto", 400, "b.bin")            # genau 1000: erlaubt
        with self.assertRaises(FileError) as error:
            self.upload("Foto", 1, "c.bin")
        self.assertEqual(error.exception.status, 507)
        self.assertIn("Speichergrenze", str(error.exception))
        self.assertFalse(os.path.exists(os.path.join(self.cfg["data_dir"], "Foto", "c.bin")))

    def test_andere_freigabe_ohne_grenze(self):
        self.upload("Frei", 5000)
        self.upload("Frei", 5000, "b.bin")

    def test_unterordner_zaehlt_zur_freigabe(self):
        os.makedirs(os.path.join(self.cfg["data_dir"], "Foto", "sub"))
        self.upload("Foto/sub", 900)
        with self.assertRaises(FileError):
            self.upload("Foto", 200)

    def test_grosse_datei_in_teilen(self):
        with self.assertRaises(FileError):
            self.store.save_part("Foto", "gross.bin", "a" * 12, 0, 5000, io.BytesIO(b"x" * 100), 100)
        result = self.store.save_part("Foto", "ok.bin", "b" * 12, 0, 800, io.BytesIO(b"x" * 800), 800)
        self.assertTrue(result["fertig"])
        with self.assertRaises(FileError):
            self.upload("Foto", 300)

    def test_kopieren_prueft_ziel(self):
        self.upload("Frei", 700, "gross.bin")
        self.upload("Foto", 500, "klein.bin")
        with self.assertRaises(FileError) as error:
            self.store.copy("Frei/gross.bin", "Foto")
        self.assertEqual(error.exception.status, 507)
        self.store.copy("Frei/gross.bin", "Frei")                 # ohne Grenze geht es

    def test_grenze_aenderung_gilt_sofort(self):
        self.upload("Foto", 900)
        self.limit["Foto"] = 5000
        self.store.limits_changed()
        self.upload("Foto", 2000, "b.bin")
        self.limit["Foto"] = 100
        self.store.limits_changed()
        with self.assertRaises(FileError):
            self.upload("Foto", 1, "c.bin")

    def test_samba_zeigt_die_grenze(self):
        self.shares.update("Foto", active=True, grenze_gb=2)
        self.shares.update("Frei", active=True)
        text = apply.render(self.cfg["data_dir"], self.shares.load())[0]
        self.assertIn("max disk size = 2000", text)
        self.assertEqual(text.count("max disk size"), 1)

    def test_belegt_in_der_uebersicht(self):
        self.upload("Foto", 123)
        item = [s for s in self.shares.overview()["freigaben"] if s["name"] == "Foto"][0]
        self.assertEqual(item["belegt"], 123)


if __name__ == "__main__":
    unittest.main()
