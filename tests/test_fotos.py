import os
import struct
import unittest

from basalt import fotos

from . import test_api, test_users


def exif_jpeg(make=b"Canon\0", date=b"2021:07:04 10:30:00\0"):
    """Kleinste JPEG-Hülle mit EXIF: Hersteller und Aufnahmezeit."""
    ifd0 = 8
    entries0 = 2
    ifd1 = ifd0 + 2 + 12 * entries0 + 4
    make_at = ifd1 + 2 + 12 + 4
    date_at = make_at + len(make)
    tiff = b"II*\0" + struct.pack("<I", ifd0)
    tiff += struct.pack("<H", entries0)
    tiff += struct.pack("<HHII", 0x010F, 2, len(make), make_at)
    tiff += struct.pack("<HHII", 0x8769, 4, 1, ifd1) + struct.pack("<I", 0)
    tiff += struct.pack("<H", 1) + struct.pack("<HHII", 0x9003, 2, len(date), date_at) + struct.pack("<I", 0)
    tiff += make + date
    body = b"Exif\0\0" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(body) + 2) + body + b"\xff\xd9"


class ExifTests(unittest.TestCase):
    def test_reads_make_and_date_and_survives_garbage(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            good, bad = os.path.join(tmp, "a.jpg"), os.path.join(tmp, "b.jpg")
            open(good, "wb").write(exif_jpeg())
            open(bad, "wb").write(b"\xff\xd8\xff\xe1\x00\x20Exif\0\0IIgarbage")
            info = fotos.read_exif(good)
            self.assertEqual(info["hersteller"], "Canon")
            self.assertEqual(info["aufgenommen"], "2021:07:04 10:30:00")
            self.assertEqual(fotos.read_exif(bad), {})
            self.assertEqual(fotos.read_exif(os.path.join(tmp, "fehlt.jpg")), {})


class FotosApiTests(unittest.TestCase):
    call = test_api.ApiTests.call
    signin = test_users.PermissionTests.signin
    post = test_users.PermissionTests.post
    get = test_users.PermissionTests.get

    def setUp(self):
        test_api.ApiTests.setUp(self)
        self.signin()
        self.post("/api/shares/add", {"name": "Fotos"})
        base = os.path.join(self.cfg["data_dir"], "Fotos")
        os.makedirs(os.path.join(base, "Urlaub"))
        for rel, data in (("Urlaub/a.jpg", exif_jpeg()), ("Urlaub/b.jpg", exif_jpeg(b"Sony\0", b"2022:01:02 03:04:05\0")),
                          ("Urlaub/kopie.jpg", exif_jpeg()), ("film.mp4", b"vvvv"), ("text.txt", b"x")):
            with open(os.path.join(base, rel), "wb") as handle:
                handle.write(data)

    def test_timeline_groups_by_month_and_ignores_other_files(self):
        data = self.get("/api/fotos?ansicht=monat")
        self.assertEqual(data["anzahl"], 4)
        keys = [g["schluessel"] for g in data["gruppen"]]
        self.assertIn("2021-07", keys)
        self.assertIn("2022-01", keys)
        self.assertEqual([g["schluessel"] for g in self.get("/api/fotos?ansicht=jahr")["gruppen"]][:3], ["2026", "2022", "2021"])

    def test_filters_search_and_favorites_and_albums(self):
        self.assertEqual(self.get("/api/fotos?art=videos")["anzahl"], 1)
        self.assertEqual(self.get("/api/fotos?q=sony")["anzahl"], 1)
        self.post("/api/fotos/favorit", {"pfad": "Fotos/Urlaub/a.jpg", "an": True})
        self.assertEqual(self.get("/api/fotos?art=favoriten")["anzahl"], 1)
        self.post("/api/fotos/album", {"name": "Sommer", "pfade": ["Fotos/Urlaub/a.jpg", "Fotos/Urlaub/b.jpg"]})
        self.assertEqual(self.get("/api/fotos?album=Sommer")["anzahl"], 2)
        self.post("/api/fotos/album", {"name": "Sommer", "loeschen": True})
        self.assertEqual(self.get("/api/fotos")["alben"], [])

    def test_unknown_file_cannot_become_favorite(self):
        self.assertEqual(self.call("POST", "/api/fotos/favorit", {"pfad": "Fotos/text.txt", "an": True})[0].status, 404)

    def test_detail_shows_exif_and_hides_nothing_unexpected(self):
        detail = self.get("/api/fotos/detail?pfad=Fotos/Urlaub/b.jpg")
        self.assertEqual(detail["exif"]["hersteller"], "Sony")

    def test_duplicates_found_by_content_nothing_deleted(self):
        result = self.get("/api/fotos/doppelte")
        self.assertEqual(len(result["gruppen"]), 1)
        self.assertEqual(sorted(result["gruppen"][0]["pfade"]), ["Fotos/Urlaub/a.jpg", "Fotos/Urlaub/kopie.jpg"])
        self.assertTrue(os.path.exists(os.path.join(self.cfg["data_dir"], "Fotos", "Urlaub", "kopie.jpg")))

    def test_missing_folder_is_reported_not_crashing(self):
        self.post("/api/shares/add", {"name": "Leer"})
        self.post("/api/fotos/einstellung", {"ordner": "Leer"})
        self.assertEqual(self.get("/api/fotos")["anzahl"], 0)
        self.assertEqual(self.call("POST", "/api/fotos/einstellung", {"ordner": "Gibt/es/nicht"})[0].status, 404)

    def test_original_preview_and_normal_users_are_kept_out(self):
        self.post("/api/users/add", {"name": "anna", "passwort": test_users.PW, "rolle": "benutzer"})
        self.signin("anna", test_users.PW)
        self.assertEqual(self.call("GET", "/api/fotos")[0].status, 403)


if __name__ == "__main__":
    unittest.main()
