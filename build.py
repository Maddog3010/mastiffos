#!/usr/bin/env python3
"""Baut aus den Quellen die eine, signierte Datei zum Installieren und Aktualisieren.

    python3 build.py --schluessel /pfad/release.key [--version 0.2.1 --neu "Text" ...]

Der private Schlüssel gehört nie in den Projektordner. Der passende öffentliche
Schlüssel wird beim Bauen daraus erzeugt und mit ins Paket gelegt.
"""
import argparse
import base64
import io
import json
import os
import subprocess
import tarfile
import tempfile

from basalt.config import VERSION

ROOT = os.path.dirname(os.path.abspath(__file__))
PARTS = ["basalt", "web", "bin", "systemd", "install.sh", "uninstall.sh", "README.md", "tests", "installer", "build.py",
         "veroeffentlichen.py"]
NOTES = [
    "Neu: Dokumente. Rechnungen, Verträge und Garantien ablegen (Upload, Foto oder Scanner-Ordner), Aussteller, Datum und Betrag werden erkannt, Dateiname JJJJ-MM-TT_Aussteller_Art",
    "Dokumente: Dubletten-Warnung, mehrseitige Dokumente zusammenfügen, Suche, Fristen- und Garantie-Erinnerung, Aufbewahrungsfristen, Export für den Steuerberater",
    "Texterkennung (poppler-utils, tesseract-ocr, tesseract-ocr-deu) lässt sich auf der Dokumente-Seite per Klick installieren",
    "Laufwerke verwalten: jede Platte außer der Systemplatte formatieren, dauerhaft einbinden und Ordner darauf verlagern",
    "Start-Animation nach der Anmeldung (Tippen überspringt, „Bewegung reduzieren“ schaltet sie ab)"]


def keep(info):
    if "__pycache__" in info.name or info.name.endswith(".pyc"):
        return None
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    return info


def add_bytes(archive, name, data):
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(data), 0o644
    archive.addfile(info, io.BytesIO(data))


def build(key, version=VERSION, notes=NOTES, target=None):
    public = subprocess.run(["openssl", "pkey", "-in", key, "-pubout"], check=True, capture_output=True).stdout

    def source(info):
        if info.name == "basalt/config.py" and version != VERSION:
            return None                      # wird unten mit neuer Nummer ergänzt
        return keep(info)

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        add_bytes(archive, "paket.json", json.dumps(
            {"name": "basaltos", "version": version, "neu": notes}, ensure_ascii=False).encode("utf-8"))
        add_bytes(archive, "update.pub", public)
        for part in PARTS:
            archive.add(os.path.join(ROOT, part), arcname=part, filter=source)
        if version != VERSION:
            with open(os.path.join(ROOT, "basalt", "config.py"), encoding="utf-8") as handle:
                text = handle.read().replace('VERSION = "%s"' % VERSION, 'VERSION = "%s"' % version)
            add_bytes(archive, "basalt/config.py", text.encode("utf-8"))
    payload = buffer.getvalue()
    with tempfile.TemporaryDirectory() as tmp:
        data, sig = os.path.join(tmp, "paket"), os.path.join(tmp, "sig")
        with open(data, "wb") as handle:
            handle.write(payload)
        subprocess.run(["openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", data, "-out", sig], check=True)
        with open(sig, "rb") as handle:
            signature = handle.read()
    with open(os.path.join(ROOT, "installer", "start.sh"), encoding="utf-8") as handle:
        script = handle.read().replace("@VERSION@", version)
    target = target or os.path.join(ROOT, "dist", "mastiffos-%s.sh" % version)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(script + base64.encodebytes(payload).decode("ascii") + "__SIGNATUR__\n"
                     + base64.encodebytes(signature).decode("ascii"))
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--schluessel", required=True)
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--neu", action="append")
    options = parser.parse_args()
    path = build(options.schluessel, options.version, options.neu or NOTES)
    print(path, os.path.getsize(path), "Bytes")
