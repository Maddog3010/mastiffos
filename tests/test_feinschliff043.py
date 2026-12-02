"""0.43 Feinschliff: Manifest und Symbole für den Home-Bildschirm, Platzhalter, Animation, Ziehen zum Aktualisieren, Anmeldeseite."""
import json
import os
import unittest

from tests import test_api

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as handle:
        return handle.read()


class HomeScreenApp(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    call = test_api.ApiTests.call

    def test_manifest_and_icons_are_served_without_login(self):
        for path, kind in (("/manifest.webmanifest", "application/manifest+json"), ("/icon-192.png", "image/png"),
                           ("/icon-512.png", "image/png"), ("/apple-touch-icon.png", "image/png")):
            response, _ = self.call("GET", path)
            self.assertEqual(response.status, 200, path)
            self.assertTrue(response.getheader("Content-Type").startswith(kind), path)

    def test_manifest_content(self):
        manifest = json.loads(read("manifest.webmanifest"))
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/")
        sizes = {icon["sizes"] for icon in manifest["icons"]}
        self.assertEqual(sizes, {"192x192", "512x512"})
        for icon in manifest["icons"]:
            self.assertTrue(os.path.exists(os.path.join(WEB, icon["src"].lstrip("/"))))

    def test_page_links_manifest_and_touch_icon(self):
        page = read("index.html")
        for word in ('rel="manifest"', 'rel="apple-touch-icon"', "apple-mobile-web-app-capable"):
            self.assertIn(word, page)


class Polish(unittest.TestCase):
    def test_window_animation_respects_plain_and_reduced_motion(self):
        script = read("desktop.js")
        self.assertIn("prefers-reduced-motion", script)
        self.assertIn('classList.contains("plain")', script)
        css = read("desktop.css")
        self.assertIn("@keyframes winin", css)
        self.assertIn(".win.closing", css)

    def test_skeleton_waits_before_showing(self):
        script, css = read("app.js"), read("app.css")
        self.assertIn("skeleton(key)", script)
        self.assertIn(".skeleton { opacity: 0; animation: skin .2s ease-out .15s forwards; }", css)

    def test_pull_to_refresh_only_on_phone(self):
        script = read("app.js")
        self.assertIn("if (phone) pullToRefresh();", script)
        self.assertIn("Loslassen zum Aktualisieren", script)

    def test_login_has_password_toggle_and_capslock_hint(self):
        script = read("app.js")
        for word in ("Passwort anzeigen", "Feststelltaste ist an"):
            self.assertIn(word, script)


if __name__ == "__main__":
    unittest.main()


class PhoneWidth(unittest.TestCase):
    def test_span2_only_on_wide_screens_and_phone_is_one_column(self):
        css = read("app.css")
        self.assertIn("@media (min-width: 700px) { .dash.custom > .span2 { grid-column: span 2; } }", css)
        self.assertIn("html.mobile .dash { grid-template-columns: minmax(0, 1fr); }", css)


class TouchInputs(unittest.TestCase):
    def test_inputs_never_below_16px_on_touch(self):
        self.assertIn("@media (hover: none) and (pointer: coarse) { input, select, textarea, .field, .search input, .msearch input { font-size: max(1rem, 16px); } }", read("app.css"))
