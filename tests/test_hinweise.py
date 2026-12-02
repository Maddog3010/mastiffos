"""0.40 Hinweise: gemeinsame Liste für Übersicht und Glocke. Die Logik (web/hinweise.js) läuft hier unter Node."""
import json
import os
import shutil
import subprocess
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
NODE = shutil.which("node")

SCRIPT = r"""
const store = {};
global.localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const H = require(process.argv[1]);
const out = {};
const bad = { datentraeger_da: false, verschluesselt: false, https: false, strom: { unterspannung_jetzt: true },
  freigaben: { fehler: "", netz_papierkorb: false }, pruefung: { funde: 2 }, neue_version: "9.9.9",
  datentraeger: { eigenes: false }, geraet: { art: "pi" }, update: { zustand: "fehler", zeit: 1000, meldung: "kaputt" } };
const now = 2000;
const items = H.list(bad, now);
out.ids = items.map(i => i.id);
out.stufen = Object.fromEntries(items.map(i => [i.id, i.stufe]));
out.gut = H.list({ datentraeger_da: true, verschluesselt: true, freigaben: {}, pruefung: { funde: 0 }, datentraeger: { eigenes: true } }, now).length;
out.leer = H.list(null).length;
// Erledigt
H.done("pruefung", "anna"); H.done("datentraeger", "anna");
let open = H.open(items, "anna", now).map(i => i.id);
out.nachErledigt = { pruefung: open.includes("pruefung"), kritisch: open.includes("datentraeger"), andererBenutzer: H.open(items, "ben", now).some(i => i.id === "pruefung") };
// Später
H.later("systemlaufwerk", "anna", now);
out.spaetVersteckt = !H.open(items, "anna", now + 100).some(i => i.id === "systemlaufwerk");
out.spaetWieder = H.open(items, "anna", now + 24 * 3600 + 1).some(i => i.id === "systemlaufwerk");
// kaputter Speicher
store["basalt-hinweise-x"] = "{kaputt";
out.kaputt = H.open(items, "x", now).length === items.length;
// jede Aktion hat einen Text und ein Ziel
out.aktionen = items.filter(i => i.aktion).every(i => i.aktion.text && /^#/.test(i.aktion.href));
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "Node.js nicht vorhanden")
class HinweiseLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "-e", SCRIPT, os.path.join(WEB, "hinweise.js")], capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, done.stderr
        cls.out = json.loads(done.stdout.strip().splitlines()[-1])

    def test_all_problems_listed(self):
        for key in ("datentraeger", "unterspannung", "unverschluesselt", "pruefung", "update-fehler", "neue-version-9.9.9", "systemlaufwerk", "netz-papierkorb"):
            self.assertIn(key, self.out["ids"])

    def test_levels(self):
        self.assertEqual(self.out["stufen"]["datentraeger"], "kritisch")
        self.assertEqual(self.out["stufen"]["unterspannung"], "kritisch")
        self.assertEqual(self.out["stufen"]["pruefung"], "wichtig")
        self.assertEqual(self.out["stufen"]["neue-version-9.9.9"], "hinweis")

    def test_healthy_system_has_no_hints(self):
        self.assertEqual(self.out["gut"], 0)
        self.assertEqual(self.out["leer"], 0)

    def test_done_is_per_user_and_never_hides_critical(self):
        r = self.out["nachErledigt"]
        self.assertFalse(r["pruefung"])
        self.assertTrue(r["kritisch"])
        self.assertTrue(r["andererBenutzer"])

    def test_later_comes_back_after_24h(self):
        self.assertTrue(self.out["spaetVersteckt"])
        self.assertTrue(self.out["spaetWieder"])

    def test_damaged_storage_is_ignored(self):
        self.assertTrue(self.out["kaputt"])

    def test_every_action_leads_somewhere(self):
        self.assertTrue(self.out["aktionen"])


class Wiring(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(WEB, name), encoding="utf-8") as handle:
            return handle.read()

    def test_scripts_loaded_before_app(self):
        page = self.read("index.html")
        self.assertLess(page.index("/hinweise.js"), page.index("/desktop.js"))

    def test_overview_shows_only_critical_as_box(self):
        script = self.read("app.js")
        body = script[script.index("function warnings(s)"):script.index("function chart(")]
        self.assertIn('stufe === "kritisch"', body)
        self.assertIn("hintStrip", body)

    def test_bell_has_done_and_later(self):
        script = self.read("desktop.js")
        self.assertIn("Erledigt", script)
        self.assertIn("Später", script)
        self.assertIn("hintRows", script)

    def test_vpn_cards_use_status_dots(self):
        script = self.read("app.js")
        for word in ('statusDot("ok", "läuft")', 'statusDot("off", "nicht installiert")', 'statusDot("warn", "nicht angemeldet")'):
            self.assertIn(word, script)


if __name__ == "__main__":
    unittest.main()
