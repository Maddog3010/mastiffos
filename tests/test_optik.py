"""0.39 Optik: Hell/Dunkel/System und Akzentfarben. Prüft die Farbtabellen im Stylesheet auf Kontrast (WCAG)
und dass keine festen Farben mehr in Skripten und Regeln stecken, die dem Thema folgen müssen."""
import os
import re
import unittest

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


def read(name):
    with open(os.path.join(WEB, name), encoding="utf-8") as handle:
        return handle.read()


def luminance(color):
    if len(color) == 4:
        color = "#" + "".join(ch * 2 for ch in color[1:])
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4 for c in channels]
    return .2126 * lin[0] + .7152 * lin[1] + .0722 * lin[2]


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + .05) / (lb + .05)


def variables(block):
    return {k: v.strip() for k, v in re.findall(r"(--[a-z0-9-]+):\s*([^;]+);", block)}


def tables():
    css = read("app.css")
    dark = variables(re.search(r":root \{(.*?)\n\}", css, re.S).group(1))
    light = dict(dark)
    light.update(variables(re.search(r'html\[data-thema="hell"\] \{(.*?)\n\}', css, re.S).group(1)))
    accents = {"rot": {}}
    for name in ("blau", "gruen", "violett", "orange", "tuerkis"):
        accents[name] = variables(re.search(r'html\[data-akzent="%s"\] \{([^}]*)\}' % name, css).group(1))
    light_accents = {}
    for name in ("rot", "blau", "gruen", "violett", "orange", "tuerkis"):
        light_accents[name] = variables(re.search(r'html\[data-thema="hell"\]\[data-akzent="%s"\] \{([^}]*)\}' % name, css).group(1))
    return dark, light, accents, light_accents


class ContrastTests(unittest.TestCase):
    def check(self, theme, name, ground, extra):
        values = dict(theme)
        values.update(extra)
        for fore, back, need in (("--text", "--bg", 4.5), ("--text", "--card", 4.5), ("--muted", "--bg", 4.5), ("--muted", "--card", 4.5),
                                 ("--accent", "--bg", 4.5), ("--accent", "--card", 4.5), ("--on-fill", "--fill", 4.5),
                                 ("--ok", "--card", 4.5), ("--warn", "--card", 4.5), ("--bad", "--card", 4.5), ("--info", "--card", 4.5),
                                 ("--ok-text", "--ok-bg", 4.5), ("--warn-text", "--warn-bg", 4.5), ("--bad", "--bad-bg", 4.5)):
            ratio = contrast(values[fore], values[back])
            self.assertGreaterEqual(ratio, need, "%s %s: %s auf %s nur %.2f:1" % (ground, name, fore, back, ratio))

    def test_dark_every_accent(self):
        dark, _light, accents, _la = tables()
        for name, extra in accents.items():
            self.check(dark, name, "dunkel", extra)

    def test_light_every_accent(self):
        _dark, light, _accents, light_accents = tables()
        for name, extra in light_accents.items():
            self.check(light, name, "hell", extra)

    def test_five_accents_and_three_modes_exist(self):
        script = read("optik.js")
        for key in ("rot", "blau", "gruen", "violett", "orange", "tuerkis", "system", "hell", "dunkel"):
            self.assertIn('"%s"' % key, script)
        for hexa in ("#d0161e", "#3b6fd4", "#1f8f6a", "#8a4fd0", "#d98200", "#2dd4bf"):
            self.assertIn(hexa, script)


class NoHardColorsTests(unittest.TestCase):
    def test_canvas_and_donut_follow_theme(self):
        script = read("app.js")
        for old in ('"#ff434b"', '"#d9d9e0"', '"#ff6a5e"', '"#25252d"', '"#55555f"'):
            self.assertNotIn(old, script)
        self.assertIn("themeColor(", script)

    def test_buttons_text_uses_roles(self):
        css = read("app.css")
        body = css.split("/* ---------- 2. Grundlagen")[1]
        self.assertNotIn("#fff;", body.replace("#ffffff", ""))
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("outline: 3px solid var(--accent)", css)

    def test_status_colors_not_overridden_by_accent(self):
        css = read("app.css")
        for name in ("blau", "gruen", "violett", "orange", "tuerkis"):
            block = re.search(r'html\[data-akzent="%s"\] \{([^}]*)\}' % name, css).group(1)
            for status in ("--ok", "--warn", "--bad", "--info"):
                self.assertNotIn(status + ":", block)



class IconStile044(unittest.TestCase):
    def test_optik_js_has_icon_styles(self):
        js = read("optik.js")
        for key in ("standard", "kraeftig", "voll", "basalt-icons", "dataset.icons"):
            self.assertIn(key, js)

    def test_css_defines_both_styles(self):
        css = read("app.css")
        self.assertIn('html[data-icons="kraeftig"]', css)
        self.assertIn('html[data-icons="voll"]', css)

    def test_panel_offers_icons(self):
        js = read("desktop.js")
        self.assertIn("O.ICONS", js)


class StilStromWaerme045(unittest.TestCase):
    def blocks(self):
        css = read("app.css")
        dark = dict(variables(re.search(r':root \{(.*?)\n\}', css, re.S).group(1)))
        dark.update(variables(re.search(r'html\[data-stil="sw"\] \{(.*?)\n\}', css, re.S).group(1)))
        light = dict(dark)
        light.update(variables(re.search(r'html\[data-thema="hell"\] \{(.*?)\n\}', css, re.S).group(1)))
        light.update(variables(re.search(r'html\[data-stil="sw"\]\[data-thema="hell"\] \{(.*?)\n\}', css, re.S).group(1)))
        return css, dark, light

    def test_contrast_every_accent_in_both_modes(self):
        css, dark, light = self.blocks()
        ContrastTests().check(dark, "sw-dunkel", "dunkel", {})
        _d, _l, accents, light_accents = tables()
        for name, extra in accents.items():
            ContrastTests().check(dark, name, "sw-dunkel", extra)
        for name, extra in light_accents.items():
            ContrastTests().check(light, name, "sw-hell", extra)

    def test_order_dark_block_before_light_block(self):
        css = read("app.css")
        self.assertLess(css.index('html[data-stil="sw"] {'), css.index('html[data-thema="hell"] {'))
        self.assertGreater(css.index('html[data-stil="sw"][data-thema="hell"] {'), css.index('html[data-thema="hell"] {'))

    def test_optik_has_style_switch_and_defaults(self):
        js = read("optik.js")
        for key in ("basalt-stil", "dataset.stil", '"sw"', '"mastiff"', "STILE", '"illu"'):
            self.assertIn(key, js)
        self.assertIn("O.STILE", read("desktop.js"))

    def test_illustrations_cover_all_apps(self):
        art = read("illu.js")
        apps = re.findall(r"^  (\w+): \{ t: ", read("desktop.js"), re.M)
        self.assertGreaterEqual(len(apps), 10)
        for key in apps:
            self.assertRegex(art, r"\n  %s: \"" % key, key)
        self.assertIn('"data-sym": name', read("desktop.js"))

    def test_font_is_shipped_and_small(self):
        size = os.path.getsize(os.path.join(WEB, "roboto.woff"))
        self.assertTrue(10_000 < size < 150_000, size)
        self.assertTrue(os.path.exists(os.path.join(WEB, "roboto-OFL.txt")))
        self.assertIn('url("/roboto.woff")', read("app.css"))


if __name__ == "__main__":
    unittest.main()
