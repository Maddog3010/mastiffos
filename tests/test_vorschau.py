import io
import os
import unittest

from tests import test_admin
from tests.helpers import PASSWORD

try:
    from PIL import Image
except ImportError:          # ohne Pillow gibt es keine Vorschaubilder; die Tests laufen dann nicht
    Image = None


def png(size, mode="RGB"):
    buffer = io.BytesIO()
    Image.new(mode, size, (200, 30, 40, 255) if mode == "RGBA" else (200, 30, 40)).save(buffer, "PNG")
    return buffer.getvalue()


@unittest.skipUnless(Image, "Pillow fehlt")
class VorschauTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def put(self, rel, data):
        path = os.path.join(self.cfg["data_dir"], rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)

    def test_verkleinert_und_merkt_sich(self):
        self.login()
        self.put("Fotos/gross.png", png((1200, 800)))
        for groesse, kante in (("klein", 96), ("mittel", 320)):
            response, body = self.call("GET", "/api/vorschau?groesse=%s&pfad=Fotos/gross.png" % groesse)
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Content-Type"], "image/jpeg")
            image = Image.open(io.BytesIO(body))
            self.assertEqual(max(image.size), kante)
            self.assertIn("max-age", response.headers["Cache-Control"])
        files = os.listdir(self.app.vorschau.dir)
        self.assertEqual(len(files), 2)
        self.call("GET", "/api/vorschau?groesse=klein&pfad=Fotos/gross.png")
        self.assertEqual(len(os.listdir(self.app.vorschau.dir)), 2)           # aus dem Zwischenspeicher
        self.assertEqual(open(os.path.join(self.cfg["data_dir"], "Fotos/gross.png"), "rb").read(), png((1200, 800)))   # Original unverändert

    def test_durchsichtige_bilder_und_ungueltige_dateien(self):
        self.login()
        self.put("Fotos/alpha.png", png((50, 50), "RGBA"))
        self.put("Fotos/kaputt.jpg", b"kein bild")
        self.put("Fotos/text.txt", b"hallo")
        self.assertEqual(self.call("GET", "/api/vorschau?pfad=Fotos/alpha.png")[0].status, 200)
        self.assertEqual(self.call("GET", "/api/vorschau?pfad=Fotos/kaputt.jpg")[0].status, 404)
        self.assertEqual(self.call("GET", "/api/vorschau?pfad=Fotos/text.txt")[0].status, 404)
        self.assertEqual(self.call("GET", "/api/vorschau?pfad=Fotos/gibtsnicht.png")[0].status, 404)
        self.assertEqual(self.call("GET", "/api/vorschau?groesse=riesig&pfad=Fotos/alpha.png")[0].status, 404)
        self.assertEqual(self.call("GET", "/api/vorschau?pfad=../etc/passwd")[0].status, 404)

    def test_rechte_wie_beim_herunterladen(self):
        self.login()
        self.add_user("anna")
        self.call("POST", "/api/shares/add", {"name": "Fotos"})
        self.call("POST", "/api/shares/add", {"name": "Privat"})
        self.call("POST", "/api/shares/rights", {"freigabe": "Fotos", "benutzer": "anna", "recht": "lesen"})
        self.put("Fotos/a.png", png((300, 200)))
        self.put("Privat/b.png", png((300, 200)))
        self.cookie = None
        self.assertEqual(self.call("GET", "/api/vorschau?pfad=Fotos/a.png")[0].status, 401)
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("GET", "/api/vorschau?pfad=Fotos/a.png")[0].status, 200)
        self.assertEqual(self.call("GET", "/api/vorschau?pfad=Privat/b.png")[0].status, 404)

    def test_aufraeumen(self):
        from basalt import vorschau
        self.login()
        for i in range(3):
            self.put("Fotos/%d.png" % i, png((400, 400)))
            self.call("GET", "/api/vorschau?pfad=Fotos/%d.png" % i)
        old = vorschau.MAX_CACHE
        vorschau.MAX_CACHE = 1
        self.addCleanup(lambda: setattr(vorschau, "MAX_CACHE", old))
        self.app.vorschau._pruned = 0
        self.app.vorschau._prune()
        self.assertEqual(self.app.vorschau.status()["anzahl"], 0)


if __name__ == "__main__":
    unittest.main()
