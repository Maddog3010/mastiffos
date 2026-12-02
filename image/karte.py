#!/usr/bin/env python3
"""Legt die Einstellungen für den ersten Start auf die Boot-Partition einer Raspberry-Pi-Karte.

    python3 karte.py BOOT_ORDNER_MASTIFFOS [--konfig datei.json] [--name N] [--wlan SSID] [--wlan-passwort P]
                     [--land DE] [--zeitzone Europe/Berlin] [--quelle https://…/] [--offline]

Die Angaben werden streng geprüft. Es entstehen nur kleine Textdateien (name, zeitzone, wlan.nmconnection, aktuell, quelle),
die der erste Start auf dem Pi übernimmt und danach löscht. Das WLAN-Passwort steht auf der Karte im Klartext, wie beim Raspberry Pi Imager.
"""
import argparse
import json
import os
import re
import sys
import uuid

NAME = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
ZONE = re.compile(r"[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+){0,2}")
LAND = re.compile(r"[A-Z]{2}")


class Fehler(Exception):
    pass


def sauber(text, was, minimum, maximum, verboten=""):
    if not isinstance(text, str) or any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise Fehler("%s enthält ungültige Zeichen." % was)
    n = len(text.encode("utf-8"))
    if not minimum <= n <= maximum:
        raise Fehler("%s: %d bis %d Zeichen erlaubt." % (was, minimum, maximum))
    if any(c in text for c in verboten):
        raise Fehler("%s darf keines dieser Zeichen enthalten: %s" % (was, " ".join(verboten)))
    return text


def pruefen(opt):
    """Gibt bereinigte Einstellungen zurück oder wirft Fehler."""
    out = {}
    if opt.get("name"):
        if not isinstance(opt["name"], str) or not NAME.fullmatch(opt["name"]):
            raise Fehler("Rechnername: nur Kleinbuchstaben, Ziffern und -, höchstens 63 Zeichen.")
        out["name"] = opt["name"]
    if opt.get("zeitzone"):
        if not isinstance(opt["zeitzone"], str) or not ZONE.fullmatch(opt["zeitzone"]) or ".." in opt["zeitzone"]:
            raise Fehler("Zeitzone zum Beispiel Europe/Berlin.")
        out["zeitzone"] = opt["zeitzone"]
    wlan = opt.get("wlan") or {}
    if isinstance(wlan, str):
        wlan = {"ssid": wlan, "passwort": opt.get("wlan_passwort", ""), "land": opt.get("land", "")}
    if not isinstance(wlan, dict):
        raise Fehler("WLAN-Angaben ungültig.")
    if wlan.get("ssid"):
        ssid = sauber(wlan["ssid"], "WLAN-Name", 1, 32, ";\\")
        passwort = wlan.get("passwort") or ""
        if passwort:
            passwort = sauber(passwort, "WLAN-Passwort", 8, 63, "\\")
        land = wlan.get("land") or "DE"
        if not isinstance(land, str) or not LAND.fullmatch(land):
            raise Fehler("Land als zwei Großbuchstaben, zum Beispiel DE.")
        out["wlan"] = {"ssid": ssid, "passwort": passwort, "land": land}
    if opt.get("quelle"):
        if not isinstance(opt["quelle"], str) or not opt["quelle"].startswith("https://") or len(opt["quelle"]) > 300 or re.search(r"\s", opt["quelle"]):
            raise Fehler("Die Quelle muss eine https://-Adresse sein.")
        out["quelle"] = opt["quelle"]
    out["offline"] = opt.get("offline") is True
    return out


def verbindung(w):
    zeilen = ["[connection]", "id=mastiffos-wlan", "uuid=%s" % uuid.uuid4(), "type=wifi", "autoconnect=true", "",
              "[wifi]", "mode=infrastructure", "ssid=%s" % w["ssid"], ""]
    if w["passwort"]:
        zeilen += ["[wifi-security]", "key-mgmt=wpa-psk", "psk=%s" % w["passwort"], ""]
    zeilen += ["[ipv4]", "method=auto", "", "[ipv6]", "method=auto", ""]
    return "\n".join(zeilen)


def schreiben(ordner, cfg):
    os.makedirs(ordner, exist_ok=True)

    def datei(name, text, mode=0o644):
        pfad = os.path.join(ordner, name)
        fd = os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.chmod(pfad, mode)

    for alt in ("name", "zeitzone", "wlan.nmconnection", "land", "quelle", "aktuell"):
        try:
            os.unlink(os.path.join(ordner, alt))
        except FileNotFoundError:
            pass
    if "name" in cfg:
        datei("name", cfg["name"] + "\n")
    if "zeitzone" in cfg:
        datei("zeitzone", cfg["zeitzone"] + "\n")
    if "wlan" in cfg:
        datei("wlan.nmconnection", verbindung(cfg["wlan"]), 0o600)
        datei("land", cfg["wlan"]["land"] + "\n")
    if "quelle" in cfg:
        datei("quelle", cfg["quelle"] + "\n")
    datei("aktuell", "0\n" if cfg["offline"] else "1\n")


def regdomain(boot, land):
    """Funkregion in cmdline.txt (eine Zeile), damit das WLAN beim ersten Start schon funkt."""
    pfad = os.path.join(boot, "cmdline.txt")
    with open(pfad, encoding="utf-8") as handle:
        zeile = handle.read().strip()
    zeile = re.sub(r" cfg80211\.ieee80211_regdomain=\S+", "", zeile)
    with open(pfad, "w", encoding="utf-8") as handle:
        handle.write(zeile + " cfg80211.ieee80211_regdomain=" + land + "\n")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("ordner")
    p.add_argument("--konfig")
    p.add_argument("--name")
    p.add_argument("--wlan")
    p.add_argument("--wlan-passwort", dest="wlan_passwort")
    p.add_argument("--land")
    p.add_argument("--zeitzone")
    p.add_argument("--quelle")
    p.add_argument("--offline", action="store_true")
    a = p.parse_args(argv)
    opt = {}
    if a.konfig:
        try:
            with open(a.konfig, encoding="utf-8") as handle:
                opt = json.load(handle)
            if not isinstance(opt, dict):
                raise ValueError
        except (OSError, ValueError):
            print("ABBRUCH: Die Konfigurationsdatei ist nicht lesbar oder kein gültiges JSON.", file=sys.stderr)
            return 1
    for key in ("name", "wlan", "wlan_passwort", "land", "zeitzone", "quelle"):
        if getattr(a, key):
            opt[key] = getattr(a, key)
    if a.offline:
        opt["offline"] = True
    try:
        cfg = pruefen(opt)
    except Fehler as fehler:
        print("ABBRUCH: %s" % fehler, file=sys.stderr)
        return 1
    schreiben(a.ordner, cfg)
    boot = os.path.dirname(os.path.abspath(a.ordner))
    if "wlan" in cfg and os.path.isfile(os.path.join(boot, "cmdline.txt")):
        regdomain(boot, cfg["wlan"]["land"])
    print("Einstellungen geschrieben: " + ", ".join(k for k in ("name", "zeitzone", "wlan", "quelle") if k in cfg) or "keine")
    return 0


if __name__ == "__main__":
    sys.exit(main())
