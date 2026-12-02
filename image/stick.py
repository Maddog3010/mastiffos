#!/usr/bin/env python3
"""Hilfen für den x86-Installer-Stick (Stufe 3): Preseed erzeugen und in ein initrd.gz einbauen, ohne cpio.

    python3 stick.py preseed AUS.cfg [--name N] [--zeitzone Z] [--locale L] [--tastatur T]
    python3 stick.py initrd EIN.gz AUS.gz --datei /preseed.cfg=AUS.cfg

Der Debian-Installer lädt /preseed.cfg aus dem Wurzelverzeichnis seines initrd automatisch.
Das Laufwerk wird nie vorbelegt: der Installer fragt danach und verlangt vor dem Löschen eine Bestätigung.
"""
import argparse
import gzip
import os
import re
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import karte  # noqa: E402

LOCALE = re.compile(r"[a-z]{2,3}_[A-Z]{2}\.UTF-8")
TASTATUR = re.compile(r"[a-z]{2,3}(-[a-z0-9]+)?")


def preseed(name="mastiffos", zeitzone="Europe/Berlin", locale="de_DE.UTF-8", tastatur="de"):
    cfg = karte.pruefen({"name": name, "zeitzone": zeitzone})
    if not LOCALE.fullmatch(locale) or not TASTATUR.fullmatch(tastatur):
        raise karte.Fehler("Sprache oder Tastatur ungültig.")
    text = open(os.path.join(HIER, "preseed.cfg"), encoding="utf-8").read()
    for key, wert in (("@NAME@", cfg.get("name", "mastiffos")), ("@ZEITZONE@", cfg.get("zeitzone", "Europe/Berlin")),
                      ("@LOCALE@", locale), ("@TASTATUR@", tastatur)):
        text = text.replace(key, wert)
    return text


def cpio_newc(dateien):
    """dateien: [(pfad ohne führenden /, bytes, modus)] -> cpio-Archiv im Format newc."""
    out, ino = bytearray(), 1

    def eintrag(name, daten, modus):
        nonlocal ino
        n = name.encode() + b"\0"
        kopf = "070701" + "".join("%08X" % v for v in (ino, modus, 0, 0, 1, 0, len(daten), 0, 0, 0, 0, len(n), 0))
        ino += 1
        out.extend(kopf.encode() + n)
        out.extend(b"\0" * (-len(out) % 4))
        out.extend(daten)
        out.extend(b"\0" * (-len(out) % 4))
    for pfad, daten, modus in dateien:
        eintrag(pfad.lstrip("/"), daten, modus)
    eintrag("TRAILER!!!", b"", 0)
    return bytes(out)


def initrd_mit(initrd_gz, dateien):
    """Hängt ein weiteres gzip-cpio an. Der Linux-Kernel entpackt aneinandergehängte Archive nacheinander."""
    return initrd_gz + gzip.compress(cpio_newc(dateien), 9, mtime=0)


def main(argv=None):
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    a = s.add_parser("preseed"); a.add_argument("aus")
    for k, d in (("name", "mastiffos"), ("zeitzone", "Europe/Berlin"), ("locale", "de_DE.UTF-8"), ("tastatur", "de")):
        a.add_argument("--" + k, default=d)
    b = s.add_parser("initrd"); b.add_argument("ein"); b.add_argument("aus"); b.add_argument("--datei", action="append", required=True)
    o = p.parse_args(argv)
    try:
        if o.cmd == "preseed":
            open(o.aus, "w", encoding="utf-8").write(preseed(o.name, o.zeitzone, o.locale, o.tastatur))
        else:
            dateien = []
            for spec in o.datei:
                ziel, _, quelle = spec.partition("=")
                dateien.append((ziel, open(quelle, "rb").read(), 0o100644))
            open(o.aus, "wb").write(initrd_mit(open(o.ein, "rb").read(), dateien))
    except (karte.Fehler, OSError) as fehler:
        print("ABBRUCH: %s" % fehler, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
