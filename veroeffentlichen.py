#!/usr/bin/env python3
"""Veröffentlicht MastiffOS auf GitHub. Läuft bei dir: auf dem Proxmox-Host oder am PC.

    python3 veroeffentlichen.py schluessel     einmalig: deinen Signaturschlüssel erzeugen
    python3 veroeffentlichen.py pubkey         einmalig: öffentlichen Schlüssel nach image/update.pub schreiben (einchecken)
    python3 veroeffentlichen.py alles          Version bauen, unterschreiben, hochladen
    python3 veroeffentlichen.py bauen          nur bauen und unterschreiben
    python3 veroeffentlichen.py hochladen      nur hochladen

Der private Schlüssel bleibt auf diesem Rechner. Er gehört nie auf GitHub.
Gebraucht werden Python 3 und openssl.
"""
import argparse
import datetime
import getpass
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

import build
from basalt.config import VERSION

ROOT = os.path.dirname(os.path.abspath(__file__))
REPOSITORY = "Maddog3010/mastiffos"
KEY = os.path.join(os.path.expanduser("~"), "mastiffos-schluessel", "release.key")
TARGET = os.path.join(ROOT, "dist", "veroeffentlichung")
FILES = ["mastiffos.sh", "neueste.json", "neueste.json.sig"]      # in dieser Reihenfolge hochladen
INSTALLER = ["mastiffos-installer.iso", "installer.json", "installer.json.sig"]   # optional, nur wenn gebaut
API = "https://api.github.com"
UPLOADS = "https://uploads.github.com/"


class Abort(Exception):
    pass


def openssl(*args):
    try:
        return subprocess.run(["openssl", *args], check=True, capture_output=True).stdout
    except FileNotFoundError:
        raise Abort("openssl fehlt auf diesem Rechner.") from None
    except subprocess.CalledProcessError as error:
        raise Abort("openssl meldet einen Fehler: " + error.stderr.decode(errors="replace").strip()) from None


def create_key(path=KEY):
    if os.path.exists(path):
        raise Abort("Es gibt schon einen Schlüssel: %s\nEr wird nie überschrieben." % path)
    folder = os.path.dirname(os.path.abspath(path))
    if (folder + os.sep).startswith(ROOT + os.sep):
        raise Abort("Der Schlüssel darf nicht im Quellordner liegen.")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    old = os.umask(0o077)
    try:
        openssl("genpkey", "-algorithm", "ed25519", "-out", path)
    finally:
        os.umask(old)
    return openssl("pkey", "-in", path, "-pubout").decode()


def sign(key, source, target):
    openssl("pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", source, "-out", target)


def prepare(key=KEY, target=TARGET, version=VERSION, notes=None):
    """Baut die drei Dateien einer Veröffentlichung."""
    if not os.path.isfile(key):
        raise Abort("Kein Schlüssel unter %s\nZuerst: python3 veroeffentlichen.py schluessel" % key)
    notes = list(notes or build.NOTES)
    shutil.rmtree(target, ignore_errors=True)
    os.makedirs(target)
    package = os.path.join(target, "mastiffos.sh")
    build.build(key, version, notes, package)
    with open(package, "rb") as handle:
        data = handle.read()
    description = {"produkt": "mastiffos", "format": 1, "version": version,
                   "datum": datetime.date.today().isoformat(), "groesse": len(data),
                   "sha256": hashlib.sha256(data).hexdigest(), "neu": notes}
    manifest = os.path.join(target, "neueste.json")
    with open(manifest, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(description, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    sign(key, manifest, manifest + ".sig")
    return description


def add_installer(key, folder, target=TARGET):
    """Legt ISO und Beschreibung des Installer-Sticks (image/stick-bauen.sh) zur Veröffentlichung und unterschreibt die Beschreibung."""
    for name in INSTALLER[:2]:
        if not os.path.isfile(os.path.join(folder, name)):
            raise Abort("%s fehlt in %s. Zuerst: bash image/stick-bauen.sh --ziel %s" % (name, folder, folder))
    with open(os.path.join(folder, "installer.json"), encoding="utf-8") as handle:
        info = json.load(handle)
    if info.get("produkt") != "mastiffos-installer" or info.get("version") != VERSION:
        raise Abort("Die Installer-ISO gehört nicht zu Version %s. Bitte neu bauen." % VERSION)
    for name in INSTALLER[:2]:
        shutil.copyfile(os.path.join(folder, name), os.path.join(target, name))
    sign(key, os.path.join(target, "installer.json"), os.path.join(target, "installer.json.sig"))


def request(method, url, token, body=None, content="application/json"):
    headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "MastiffOS"}
    if body is not None:
        headers["Content-Type"] = content
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers, method=method),
                                    timeout=120) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        return error.code, None
    except (OSError, ValueError) as error:
        raise Abort("GitHub ist nicht erreichbar (%s)." % type(error).__name__) from None


def explain(status, doing):
    hints = {401: "Der Zugangsschlüssel (Token) ist ungültig oder abgelaufen.",
             403: "Der Token darf das nicht. Er braucht für dieses Repository „Contents: Read and write“.",
             404: "Repository nicht gefunden oder der Token hat keinen Zugriff darauf.",
             422: "GitHub lehnt die Angaben ab. Gibt es diese Version oder einen Entwurf davon schon?"}
    raise Abort("%s fehlgeschlagen (Fehler %d). %s" % (doing, status, hints.get(status, "")))


def upload(token, target=TARGET, repository=REPOSITORY, call=request):
    names = FILES + (INSTALLER if all(os.path.isfile(os.path.join(target, n)) for n in INSTALLER) else [])
    paths = [os.path.join(target, name) for name in names]
    if not all(os.path.isfile(p) for p in paths):
        raise Abort("Es ist noch nichts gebaut. Zuerst: python3 veroeffentlichen.py bauen")
    with open(paths[1], encoding="utf-8") as handle:
        description = json.load(handle)
    version = description["version"]
    base = "%s/repos/%s/releases" % (API, repository)
    status, _ = call("GET", "%s/tags/v%s" % (base, version), token)
    if status == 200:
        raise Abort("Version %s ist schon veröffentlicht. Für Änderungen braucht es eine neue Nummer." % version)
    if status != 404:
        explain(status, "Nachsehen")
    notes = "\n".join("- " + n for n in description["neu"])
    status, release = call("POST", base, token, json.dumps(
        {"tag_name": "v" + version, "target_commitish": "main", "name": "MastiffOS " + version,
         "body": notes, "draft": True}).encode("utf-8"))
    if status != 201:
        explain(status, "Anlegen der Veröffentlichung")
    address = release["upload_url"].split("{")[0]
    try:
        if not address.startswith(UPLOADS):
            raise Abort("GitHub nennt eine unerwartete Upload-Adresse.")
        for name, path in zip(names, paths):
            print("  lade", name, "hoch …")
            with open(path, "rb") as handle:
                data = handle.read()
            status, _ = call("POST", "%s?name=%s" % (address, urllib.parse.quote(name)), token, data,
                             "application/octet-stream")
            if status != 201:
                explain(status, "Hochladen von " + name)
        # Erst jetzt sichtbar machen: so sieht nie jemand eine halbe Veröffentlichung.
        status, _ = call("PATCH", "%s/%d" % (base, release["id"]), token,
                         json.dumps({"draft": False, "make_latest": "true"}).encode("utf-8"))
        if status != 200:
            explain(status, "Veröffentlichen")
    except BaseException:
        try:
            call("DELETE", "%s/%d" % (base, release["id"]), token)      # den eigenen Entwurf entfernen
        except Abort:
            print("Der Entwurf blieb auf GitHub liegen. Bitte dort unter „Releases“ löschen.")
        raise
    return "https://github.com/%s/releases/tag/v%s" % (repository, version)


def main(argv=None):
    parser = argparse.ArgumentParser(description="MastiffOS veröffentlichen")
    parser.add_argument("befehl", choices=["schluessel", "pubkey", "bauen", "hochladen", "alles"])
    parser.add_argument("--schluessel", default=KEY, help="Pfad zum privaten Schlüssel")
    parser.add_argument("--installer", metavar="ORDNER", help="Ordner mit mastiffos-installer.iso und installer.json (aus stick-bauen.sh) mitveröffentlichen")
    options = parser.parse_args(argv)
    try:
        if options.befehl == "schluessel":
            print(create_key(options.schluessel))
            print("Neuer Schlüssel: %s\nSichere diese Datei an einem zweiten Ort (USB-Stick).\n"
                  "Wer sie hat, kann Updates für dein System erstellen. Ohne sie kannst du keine veröffentlichen."
                  % options.schluessel)
            return 0
        if options.befehl == "pubkey":
            if not os.path.isfile(options.schluessel):
                raise Abort("Kein Schlüssel unter %s" % options.schluessel)
            target = os.path.join(ROOT, "image", "update.pub")
            with open(target, "wb") as handle:
                handle.write(openssl("pkey", "-in", options.schluessel, "-pubout"))
            print("Öffentlicher Schlüssel geschrieben: %s\nDiese Datei in Git übernehmen. Dann prüfen Karten und VMs die Signatur beim Laden von GitHub." % target)
            return 0
        if options.befehl in ("bauen", "alles"):
            if not os.path.isfile(os.path.join(ROOT, "image", "update.pub")):
                print("Hinweis: image/update.pub fehlt. Mit  python3 veroeffentlichen.py pubkey  anlegen und einchecken, damit Installationsmedien die Signatur prüfen.")
            info = prepare(options.schluessel)
            if options.installer:
                add_installer(options.schluessel, options.installer)
                print("Installer-ISO ist beigelegt und unterschrieben.")
            print("Version %s ist gebaut und unterschrieben: %s" % (info["version"], TARGET))
        if options.befehl in ("hochladen", "alles"):
            print("\nGitHub-Token für %s (Eingabe bleibt unsichtbar, wird nicht gespeichert)." % REPOSITORY)
            token = os.environ.get("GITHUB_TOKEN") or getpass.getpass("Token: ").strip()
            if not token:
                raise Abort("Ohne Token wird nichts hochgeladen.")
            print("Veröffentlicht:", upload(token))
        return 0
    except Abort as error:
        print("ABBRUCH:", error, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nAbgebrochen.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
