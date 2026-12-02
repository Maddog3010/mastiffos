"""0.41 Widgets der Übersicht: Layout-Logik (web/widgets.js) unter Node und Verdrahtung im Code."""
import json
import os
import shutil
import subprocess
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
NODE = shutil.which("node")

SCRIPT = r"""
const store = {};
global.localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } };
const W = require(process.argv[1]);
const out = {};
let l = W.load("anna");
out.standard = W.visible(l); out.istStandard = W.isDefault(l); out.breit = W.sizeOf(l, "speicher");
l = W.move(l, "netzwerk", -1); out.vorn = W.visible(l).slice(0, 3);
out.anfangStaysFirst = W.visible(W.move(W.load("anna"), "system", -1))[0];
out.endeStays = W.visible(W.move(W.load("anna"), "geaendert", 1)).slice(-1)[0];
l = W.hide(l, "freigaben"); out.versteckt = !W.visible(l).includes("freigaben");
l = W.show(l, "schnell"); out.neuAmEnde = W.visible(l).slice(-1)[0];
l = W.resize(l, "system", 2); out.groesse = W.sizeOf(l, "system");
out.nichtMehrStandard = !W.isDefault(l);
W.save("anna", l); const again = W.load("anna");
out.gespeichert = JSON.stringify(W.visible(again)) === JSON.stringify(W.visible(l)) && W.sizeOf(again, "system") === 2;
out.andererBenutzer = W.isDefault(W.load("ben"));
W.reset("anna"); out.zurueck = W.isDefault(W.load("anna"));
// kaputte Daten
store["basalt-widgets-x"] = "{kaputt"; out.kaputt = W.isDefault(W.load("x"));
const junk = W.normalize({ order: ["gibtsnicht", "speicher", "speicher", 5], hidden: ["x", "system", "system"], size: { speicher: 7, system: 2 } });
out.junkOrder = junk.order; out.junkHidden = junk.hidden; out.junkSize = junk.size;
// altes Layout ohne neue Widgets: neue bleiben versteckt
const old = W.normalize({ order: ["system", "prozessor", "netzwerk", "pruefung", "speicher", "freigaben", "geaendert"], hidden: [] });
out.altVersteckt = old.hidden.sort();
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "Node.js nicht vorhanden")
class WidgetLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        done = subprocess.run([NODE, "-e", SCRIPT, os.path.join(WEB, "widgets.js")], capture_output=True, text=True, timeout=30)
        assert done.returncode == 0, done.stderr
        cls.out = json.loads(done.stdout.strip().splitlines()[-1])

    def test_default_layout(self):
        o = self.out
        self.assertEqual(o["standard"], ["system", "prozessor", "netzwerk", "pruefung", "speicher", "freigaben", "geaendert"])
        self.assertTrue(o["istStandard"])
        self.assertEqual(o["breit"], 2)

    def test_move_stays_inside(self):
        self.assertEqual(self.out["vorn"], ["system", "netzwerk", "prozessor"])
        self.assertEqual(self.out["anfangStaysFirst"], "system")
        self.assertEqual(self.out["endeStays"], "geaendert")

    def test_hide_show_resize(self):
        o = self.out
        self.assertTrue(o["versteckt"])
        self.assertEqual(o["neuAmEnde"], "schnell")
        self.assertEqual(o["groesse"], 2)
        self.assertTrue(o["nichtMehrStandard"])

    def test_saved_per_user_and_reset(self):
        o = self.out
        self.assertTrue(o["gespeichert"])
        self.assertTrue(o["andererBenutzer"])
        self.assertTrue(o["zurueck"])

    def test_broken_data_is_harmless(self):
        o = self.out
        self.assertTrue(o["kaputt"])
        self.assertEqual(o["junkOrder"][0], "speicher")
        self.assertEqual(sorted(o["junkOrder"]), sorted(["system", "prozessor", "netzwerk", "pruefung", "speicher", "freigaben", "geaendert", "freier", "schnell"]))
        self.assertEqual(o["junkHidden"], ["system", "freier", "schnell"])
        self.assertEqual(o["junkSize"], {"system": 2})

    def test_new_widgets_stay_hidden_for_old_layouts(self):
        self.assertEqual(self.out["altVersteckt"], ["freier", "schnell"])


class Wiring(unittest.TestCase):
    def test_overview_uses_widgets(self):
        with open(os.path.join(WEB, "app.js"), encoding="utf-8") as handle:
            script = handle.read()
        for word in ("window.Widgets", "Widget hinzufügen", "Zurücksetzen", "Nach vorn", "Anpassen", "Schnellzugriff", "Freier Speicher"):
            self.assertIn(word, script)

    def test_loaded_before_app(self):
        with open(os.path.join(WEB, "index.html"), encoding="utf-8") as handle:
            page = handle.read()
        self.assertLess(page.index("/widgets.js"), page.index("/app.js"))


if __name__ == "__main__":
    unittest.main()
