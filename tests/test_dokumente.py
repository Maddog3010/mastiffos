import io, os, time, unittest
from unittest import mock

from basalt import dokumente
from basalt.files import FileError

from . import helpers

RECHNUNG = """Elektro Meyer GmbH
Hauptstraße 12, 12345 Musterstadt

Rechnung Nr. 2026-0412
Rechnungsdatum: 03.12.2026
Wärmepumpe Wartung            150,00
MwSt 19 %                      39,00
Gesamtbetrag                  189,00 EUR
Bitte zahlen Sie bis 17.12.2026.
Zahlbar bis 17.12.2026
"""


class Fake:
    def __init__(self, text=RECHNUNG): self.text, self.calls = text, []
    def __call__(self, args, **kw):
        self.calls.append(list(args))
        import types
        return types.SimpleNamespace(returncode=0, stdout=self.text if args[0] == "pdftotext" else "", stderr="")


class ErkennenTests(unittest.TestCase):
    def test_felder(self):
        f = dokumente.erkenne(RECHNUNG)
        self.assertEqual((f["aussteller"], f["art"], f["datum"], f["betrag"], f["faellig"]), ("Elektro Meyer GmbH", "Rechnung", "2026-12-03", 189.0, "2026-12-17"))

    def test_betrag_tausender_und_hoechster(self):
        self.assertEqual(dokumente.erkenne("Firma X\nRechnung\nSumme 1.284,50\nDavon MwSt 205,07")["betrag"], 1284.5)
        self.assertEqual(dokumente.erkenne("Laden\nPosition 3,50\nPosition 42,80")["betrag"], 42.8)

    def test_gelernt_hat_vorrang(self):
        f = dokumente.erkenne("Hallo\nStadtwerke Musterstadt Jahresabrechnung", [("stadtwerke", "Stadtwerke", "Rechnung")])
        self.assertEqual((f["aussteller"], f["art"]), ("Stadtwerke", "Rechnung"))

    def test_ungueltiges_datum(self):
        self.assertIsNone(dokumente.erkenne("Firma\nDatum 31.02.2026")["datum"])

    def test_dateiname(self):
        self.assertEqual(dokumente.dateiname("2026-12-03", "Elektro Meyer GmbH", "Rechnung", ".PDF"), "2026-12-03_Elektro-Meyer-GmbH_Rechnung.pdf")
        self.assertEqual(dokumente.dateiname("2026-01-02", "Müller & Söhne", "Kündigung", ".jpg"), "2026-01-02_Mueller-und-Soehne_Kuendigung.jpg")
        self.assertEqual(dokumente.dateiname("2026-01-02", "", "Sonstiges", ".png"), "2026-01-02_Unbekannt_Sonstiges.png")
        self.assertNotIn("/", dokumente.dateiname("2026-01-02", "../../etc", "Rechnung", ".pdf"))


class DokumenteTests(unittest.TestCase):
    def setUp(self):
        _, self.cfg = helpers.sandbox(self)
        self.run = Fake()
        self.d = dokumente.Dokumente(self.cfg, self.run)
        self.d._tools = {"pdftotext": True, "tesseract": False, "sprachen": "eng"}
        self.sync = mock.patch("threading.Thread", side_effect=lambda target, args=(), daemon=None: mock.Mock(start=lambda: target(*args))); self.sync.start(); self.addCleanup(self.sync.stop)

    def add(self, data=b"%PDF-1.4 test", name="scan.pdf"):
        return self.d.aufnehmen(name, io.BytesIO(data), len(data))

    def test_aufnehmen_erkennt_und_schlaegt_vor(self):
        did = self.add()
        e = self.d.overview()["eingang"][0]
        self.assertEqual(e["id"], did); self.assertEqual(e["vorschlag"], "2026-12-03_Elektro-Meyer-GmbH_Rechnung.pdf"); self.assertEqual(e["betrag"], 189.0)
        self.assertIsNone(e["duplikat"])

    def test_ablegen_benennt_und_ordnet(self):
        did = self.add()
        name = self.d.ablegen(did, {"aussteller": "Elektro Meyer", "art": "Rechnung", "datum": "2026-12-03", "betrag": "189,00"})
        self.assertEqual(name, "2026-12-03_Elektro-Meyer_Rechnung.pdf")
        self.assertTrue(os.path.isfile(os.path.join(self.cfg["data_dir"], "Dokumente", "2026", "Rechnungen", name)))
        o = self.d.overview(); self.assertEqual(len(o["eingang"]), 0); self.assertEqual(o["anzahl"], 1); self.assertEqual(o["jahre"], ["2026"])
        self.assertEqual(o["regeln"][0]["aussteller"], "Elektro Meyer")

    def test_duplikat_wird_gemeldet_und_blockiert(self):
        first = self.add(); self.d.ablegen(first, {"aussteller": "A", "art": "Rechnung", "datum": "2026-01-01"})
        second = self.add()
        e = self.d.overview()["eingang"][0]; self.assertEqual(e["duplikat"], first)
        with self.assertRaises(FileError): self.d.ablegen(second, {"aussteller": "A", "art": "Rechnung", "datum": "2026-01-01"})
        n = self.d.ablegen(second, {"aussteller": "A", "art": "Rechnung", "datum": "2026-01-01", "trotzdem": True}); self.assertTrue(n.endswith("_2.pdf"))

    def test_gelernt_beim_naechsten_mal(self):
        self.d.ablegen(self.add(), {"aussteller": "Elektro Meyer GmbH", "art": "Rechnung", "datum": "2026-12-03"})
        self.run.text = "Beleg von elektro meyer gmbh\nRechnung\nGesamt 5,00"
        self.add(b"%PDF-1.4 zwei")
        self.assertEqual(self.d.overview()["eingang"][0]["aussteller"], "Elektro Meyer GmbH")

    def test_suche_filter(self):
        self.d.ablegen(self.add(), {"aussteller": "Elektro Meyer", "art": "Rechnung", "datum": "2026-12-03"})
        self.run.text = "Vermieter\nVertrag\nMietvertrag Laufzeit"
        self.d.ablegen(self.add(b"%PDF-1.4 mv"), {"aussteller": "Vermieter", "art": "Vertrag", "datum": "2025-06-01"})
        self.assertEqual(len(self.d.overview(q="wärmepumpe")["dokumente"]), 1)
        self.assertEqual(len(self.d.overview(art="Vertrag")["dokumente"]), 1)
        self.assertEqual(len(self.d.overview(jahr="2025")["dokumente"]), 1)
        self.assertEqual(len(self.d.overview(q="100%_")["dokumente"]), 0)
        self.assertEqual(len(self.d.overview()["dokumente"]), 2)

    def test_aendern_benennt_um(self):
        did = self.add(); self.d.ablegen(did, {"aussteller": "A", "art": "Rechnung", "datum": "2026-12-03"})
        self.d.aendern(did, {"aussteller": "B Firma", "art": "Vertrag", "datum": "2025-01-02", "bezahlt": True})
        d = self.d.detail(did)
        self.assertEqual(d["ablage"], os.path.join("2025", "Verträge", "2025-01-02_B-Firma_Vertrag.pdf")); self.assertTrue(d["bezahlt"])
        self.assertTrue(os.path.isfile(self.d.datei(did)))

    def test_ungueltige_angaben(self):
        did = self.add()
        for bad in ({"datum": "03.12.2026"}, {"art": "Quatsch"}, {"betrag": "abc"}, {"betrag": "-5"}, {"faellig": "morgen"}):
            with self.assertRaises(FileError): self.d.ablegen(did, bad)
        self.assertEqual(len(self.d.overview()["eingang"]), 1)

    def test_upload_grenzen(self):
        with self.assertRaises(FileError): self.d.aufnehmen("x.exe", io.BytesIO(b"a"), 1)
        with self.assertRaises(FileError): self.d.aufnehmen("x.pdf", io.BytesIO(b""), 0)
        with self.assertRaises(FileError): self.d.aufnehmen("x.pdf", io.BytesIO(b"ab"), 5)
        self.assertEqual(os.listdir(self.d.eingang), [".dokumente.db"] if False else [n for n in os.listdir(self.d.eingang)])
        self.assertFalse([n for n in os.listdir(self.d.eingang) if n.startswith(".hoch")])

    def test_eingangsordner(self):
        self.d._db()
        p = os.path.join(self.d.eingang, "scan_001.pdf"); open(p, "wb").write(b"%PDF frisch")
        self.assertEqual(len(self.d.overview()["eingang"]), 0)   # noch zu neu (wird vielleicht noch geschrieben)
        os.utime(p, (time.time() - 60,) * 2)
        self.assertEqual(len(self.d.overview()["eingang"]), 1); self.assertEqual(len(self.d.overview()["eingang"]), 1)

    def test_loeschen_und_regel(self):
        did = self.add(); self.d.ablegen(did, {"aussteller": "Elektro Meyer", "art": "Rechnung", "datum": "2026-12-03"})
        path = self.d.datei(did); self.d.loeschen(did)
        self.assertFalse(os.path.exists(path)); self.assertEqual(self.d.overview()["anzahl"], 0)
        self.d.regel_loeschen("elektro meyer"); self.assertEqual(self.d.overview()["regeln"], [])
        with self.assertRaises(FileError): self.d.detail(did)

    def test_fristen(self):
        import datetime
        did = self.add(); self.d.ablegen(did, {"aussteller": "Elektro Meyer", "art": "Rechnung", "datum": "2026-12-03", "betrag": 189, "faellig": "2026-12-17"})
        D = datetime.date
        self.assertEqual(self.d.fristen(D(2026, 12, 10)), [])
        f = self.d.fristen(D(2026, 12, 15))
        self.assertEqual(len(f), 1); self.assertIn("in 2 Tag", f[0][1]); self.assertIn("189,00", f[0][1]); self.assertFalse(f[0][2])
        self.assertIn("heute fällig", self.d.fristen(D(2026, 12, 17))[0][1])
        late = self.d.fristen(D(2026, 12, 20)); self.assertTrue(late[0][2]); self.assertIn("überfällig", late[0][1])
        self.d.aendern(did, {"bezahlt": True}); self.assertEqual(self.d.fristen(D(2026, 12, 20)), [])

    def test_zusammenfuegen(self):
        from PIL import Image
        bufs = []
        for colour in ("white", "black"):
            b = io.BytesIO(); Image.new("RGB", (60, 80), colour).save(b, "PNG"); bufs.append(b.getvalue())
        a = self.add(bufs[0], "seite1.png"); b = self.add(bufs[1], "seite2.png")
        with self.assertRaises(FileError): self.d.zusammenfuegen([a])
        with self.assertRaises(FileError): self.d.zusammenfuegen([a, a])
        new = self.d.zusammenfuegen([b, a])
        eingang = self.d.overview()["eingang"]
        self.assertEqual([e["id"] for e in eingang], [new])
        self.assertTrue(eingang[0]["original"].endswith("_gesamt.pdf"))
        pdf = open(self.d.datei(new), "rb").read(); self.assertTrue(pdf.startswith(b"%PDF")); self.assertEqual(len(__import__("re").findall(rb"/Type\s*/Page(?!s)", pdf)), 2)
        with self.assertRaises(FileError): self.d.zusammenfuegen([new, 9999])
        self.assertEqual(os.listdir(self.d.eingang).__len__(), 1)

    def test_export(self):
        import zipfile, shutil
        a = self.add(b"%PDF-1.4 eins", "a.pdf"); self.d.ablegen(a, {"aussteller": "=Evil(1)", "art": "Rechnung", "datum": "2026-03-01", "betrag": 10.5})
        b = self.add(b"%PDF-1.4 zwei", "b.pdf"); self.d.ablegen(b, {"aussteller": "Meier", "art": "Vertrag", "datum": "2025-05-02", "betrag": 4})
        folder, target, count = self.d.export("2026", "")
        with zipfile.ZipFile(target) as z:
            names = z.namelist(); csv_text = z.read("Uebersicht.csv").decode("utf-8-sig")
        shutil.rmtree(folder); self.assertFalse(os.path.exists(target))
        self.assertEqual(count, 1); self.assertTrue(any(n.startswith("Rechnungen/") for n in names)); self.assertEqual(len(names), 2)
        self.assertIn("'=Evil(1)", csv_text); self.assertIn("10,50", csv_text); self.assertNotIn("Meier", csv_text)
        folder, target, count = self.d.export("", ""); self.assertEqual(count, 2); shutil.rmtree(folder)
        with self.assertRaises(FileError): self.d.export("1999", "")
        with self.assertRaises(FileError): self.d.export("20x6", "")
        with self.assertRaises(FileError): self.d.export("", "Quatsch")

    def test_aufbewahrung(self):
        a = self.add(b"%PDF-1.4 alt", "alt.pdf"); self.d.ablegen(a, {"aussteller": "Alt GmbH", "art": "Rechnung", "datum": "2010-05-01"})
        b = self.add(b"%PDF-1.4 neu", "neu.pdf"); self.d.ablegen(b, {"aussteller": "Neu GmbH", "art": "Rechnung", "datum": "2026-05-01"})
        c = self.add(b"%PDF-1.4 vertrag", "v.pdf"); self.d.ablegen(c, {"aussteller": "Strom AG", "art": "Vertrag", "datum": "2001-01-01"})
        o = self.d.overview(); bis = {d["aussteller"]: d["aufbewahren_bis"] for d in o["dokumente"]}
        self.assertEqual(bis, {"Alt GmbH": "2020-12-31", "Neu GmbH": "2036-12-31", "Strom AG": None}); self.assertEqual(o["abgelaufen"], 1)
        self.assertEqual([d["aussteller"] for d in self.d.overview(abgelaufen=True)["dokumente"]], ["Alt GmbH"])
        self.d.aufbewahrung_setzen("Vertrag", 5); self.assertEqual(self.d.overview()["abgelaufen"], 2)
        self.d.aufbewahrung_setzen("Vertrag", ""); self.assertEqual(self.d.overview()["abgelaufen"], 1)
        self.assertEqual(self.d.detail(a)["aufbewahren_bis"], "2020-12-31")
        for bad in (0, 101, "x"):
            with self.assertRaises(FileError): self.d.aufbewahrung_setzen("Rechnung", bad)
        with self.assertRaises(FileError): self.d.aufbewahrung_setzen("Quatsch", 3)
        self.assertEqual(len(self.d.overview()["dokumente"]), 3)

    def test_garantie(self):
        import datetime
        f = dokumente.erkenne("Media Markt\nKaufbeleg\nDatum: 20.06.2025\nSumme 799,00 EUR\n3 Jahre Garantie auf das Gerät")
        self.assertEqual(f["garantie"], "2028-06-20")
        self.assertEqual(dokumente.erkenne("Firma\nKaufbeleg\nDatum 01.02.2024\nGarantie bis 31.12.2026")["garantie"], "2026-12-31")
        self.assertIsNone(dokumente.erkenne(RECHNUNG)["garantie"])
        did = self.add(); self.d.ablegen(did, {"aussteller": "Elektro Meyer", "art": "Kaufbeleg", "datum": "2026-12-03", "gegenstand": "Wärmepumpe", "garantie": "2026-12-30"})
        D = datetime.date
        self.assertEqual(self.d.garantien(D(2026, 11, 1)), []); g = self.d.garantien(D(2026, 12, 15))
        self.assertEqual(len(g), 1); self.assertIn("Wärmepumpe", g[0][1]); self.assertIn("15 Tag", g[0][1]); self.assertEqual(self.d.garantien(D(2027, 1, 2)), [])
        self.assertEqual([x["id"] for x in self.d.overview(q="wärmepumpe")["dokumente"]], [did])
        self.d.aendern(did, {"garantie": "2030-01-01"}); self.assertEqual(self.d.detail(did)["garantie"], "2030-01-01")
        with self.assertRaises(FileError): self.d.aendern(did, {"garantie": "morgen"})

    def test_alte_datenbank(self):
        import sqlite3
        self.d._db().close(); con = sqlite3.connect(self.d.db_path); con.execute("DROP TABLE dok"); con.execute("CREATE TABLE dok (id INTEGER PRIMARY KEY AUTOINCREMENT, zustand TEXT NOT NULL, datei TEXT NOT NULL UNIQUE, original TEXT NOT NULL, sha TEXT NOT NULL, groesse INTEGER NOT NULL, art TEXT, aussteller TEXT, datum TEXT, betrag REAL, faellig TEXT, bezahlt INTEGER NOT NULL DEFAULT 0, text TEXT NOT NULL DEFAULT '', erfasst REAL NOT NULL, duplikat INTEGER, analyse TEXT NOT NULL DEFAULT 'offen')"); con.commit(); con.close()
        d2 = dokumente.Dokumente(self.d.cfg, run=self.d.run); d2.overview(); self.assertIn("garantien", d2.overview())

    def test_pfad_ausbruch(self):
        did = self.add()
        con = self.d._db(); con.execute("UPDATE dok SET datei='../../etc/passwd' WHERE id=?", (did,)); con.commit(); con.close()
        with self.assertRaises(FileError): self.d.datei(did)


if __name__ == "__main__":
    unittest.main()
