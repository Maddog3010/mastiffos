"""0.42 Dateien: Schnellzugriff, Symbol-Werkzeugleiste, Vorschau-Leiste, leere Zustände (Verdrahtung im Code)."""
import os
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as handle:
        return handle.read()


class FilesUi(unittest.TestCase):
    def test_quick_access_has_favorites_and_recents(self):
        script = read("app.js")
        for word in ('"Schnellzugriff"', "basalt-zuletzt", "recents.add(path)", "Mit ★ oben heftest du Ordner hier an"):
            self.assertIn(word, script)

    def test_toolbar_buttons_keep_names_for_icon_only_mode(self):
        script = read("app.js")
        self.assertIn('title: label, "aria-label": label, "aria-haspopup": "menu"', script)
        self.assertIn(".xtool.menus .mb .lbl", read("app.css"))

    def test_preview_pane_can_be_toggled_and_remembered(self):
        script = read("app.js")
        for word in ("basalt-vorschau", "Vorschau-Leiste", "Als ZIP laden", "Wähle eine Datei"):
            self.assertIn(word, script)

    def test_empty_folder_and_drop_counter(self):
        script, css = read("app.js"), read("app.css")
        self.assertIn("Dateien hinzufügen", script)
        self.assertIn("hier ablegen", script)
        self.assertIn("attr(data-hint)", css)


if __name__ == "__main__":
    unittest.main()
