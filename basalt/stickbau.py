"""Installer-Stick aus dem laufenden NAS: Der Webdienst lädt die Installer-ISO von GitHub und prüft sie, der root-Dienst
(bin/basalt-stick) schreibt sie auf einen USB-Stick und liest sie zur Kontrolle zurück.

Sicherheit: nur ganze USB-Datenträger (sdX), nie ein Datenträger mit Einhängepunkt außerhalb von usb_dir, Bestätigung durch
Eintippen der Kennung plus Passwort. Der root-Dienst rechnet die Prüfsumme der Datei selbst nach.
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request

from . import update
from .files import FileError
from .usb import _flat, _lsblk, _removable

DISK = re.compile(r"^sd[a-z]{1,2}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
FRESH_SECONDS = 600
BLOCK = 4 * 1024 * 1024
MAX_ISO = 4 * 1024 ** 3
MAX_DISK = 2 * 1024 ** 4


def disks(cfg, run=subprocess.run):
    """Ganze USB-Datenträger mit der Auskunft, ob sie beschrieben werden dürfen. None, wenn lsblk fehlt."""
    nodes = _lsblk(run)
    if nodes is None:
        return None
    result = []
    for node, parent in _flat(nodes):
        name = node.get("name")
        if parent is not None or node.get("type") != "disk" or not isinstance(name, str) or not DISK.match(name):
            continue
        mounts = [n.get("mountpoint") for n, _ in _flat([node]) if n.get("mountpoint")]
        fremd = [m for m in mounts if not str(m).startswith(cfg["usb_dir"].rstrip("/") + "/")]
        try:
            size = int(node.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        grund = None
        if not _removable(node, None):
            grund = "kein USB-Datenträger"
        elif fremd:
            grund = "wird vom System benutzt (%s)" % fremd[0]
        elif size > MAX_DISK:
            grund = "zu groß für einen Stick"
        result.append({"name": name, "bezeichnung": " ".join(x for x in (node.get("model"),) if x) or name, "groesse": size, "grund": grund})
    return result


def _write_json(path, data):
    tmp = path + ".neu"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(tmp, path)


# ------------------------------------------------------------------ root-Dienst
def apply(cfg, run=subprocess.run, now=time.time, opener=None):
    """Liest den Auftrag "schreiben sdX GROESSE SHA256" und schreibt die ISO. Gibt einen Text zurück."""
    folder = os.path.join(cfg["state_dir"], "stick-auftrag")
    status = os.path.join(cfg["status_dir"], "stick.json")
    iso = os.path.join(folder, "mastiffos-installer.iso")

    def melden(**werte):
        _write_json(status, dict(werte, zeit=now()))

    try:
        fd = os.open(os.path.join(folder, "aktion"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return "Kein Auftrag."
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        raw = handle.read(256) if stat.S_ISREG(info.st_mode) else b""
    try:
        os.unlink(os.path.join(folder, "aktion"))
    except OSError:
        pass
    parts = raw.decode("ascii", "replace").split()
    if now() - info.st_mtime > FRESH_SECONDS or len(parts) != 4 or parts[0] != "schreiben" or not DISK.match(parts[1]) \
            or not parts[2].isdigit() or not SHA.match(parts[3]):
        melden(zustand="fehler", text="Ungültiger Auftrag.")
        return "Ungültiger Auftrag."
    name, size, sha = parts[1], int(parts[2]), parts[3]
    known = {d["name"]: d for d in (disks(cfg, run) or [])}
    if name not in known or known[name]["grund"]:
        text = "Dieser Datenträger darf nicht beschrieben werden: %s." % (known[name]["grund"] if name in known else "nicht gefunden")
        melden(zustand="fehler", text=text)
        return text
    if size <= 0 or size > MAX_ISO or known[name]["groesse"] < size:
        melden(zustand="fehler", text="Der Stick ist zu klein.")
        return "Der Stick ist zu klein."
    try:
        st = os.lstat(iso)
        if not stat.S_ISREG(st.st_mode) or st.st_size != size:
            raise OSError
        summe = hashlib.sha256()
        with open(iso, "rb") as handle:
            for block in iter(lambda: handle.read(BLOCK), b""):
                summe.update(block)
        if summe.hexdigest() != sha:
            raise OSError
    except OSError:
        melden(zustand="fehler", text="Die Installer-Datei ist nicht in Ordnung.")
        return "Datei ungültig."
    for node, _ in _flat([n for n in (_lsblk(run) or []) if n.get("name") == name]):
        point = os.path.join(cfg["usb_dir"], str(node.get("name", "")))
        if os.path.ismount(point):
            run(["umount", point], capture_output=True, timeout=60)
    device = "/dev/" + name
    try:
        melden(zustand="schreiben", prozent=0, text="Schreibe …")
        done = 0
        with open(iso, "rb") as quelle, open(device, "r+b", buffering=0) as ziel:
            for block in iter(lambda: quelle.read(BLOCK), b""):
                ziel.write(block)
                done += len(block)
                melden(zustand="schreiben", prozent=int(done * 90 / size), text="Schreibe …")
            os.fsync(ziel.fileno())
        melden(zustand="pruefen", prozent=90, text="Prüfe …")
        summe, gelesen = hashlib.sha256(), 0
        with open(device, "rb", buffering=0) as handle:
            while gelesen < size:
                block = handle.read(min(BLOCK, size - gelesen))
                if not block:
                    break
                summe.update(block)
                gelesen += len(block)
        if gelesen != size or summe.hexdigest() != sha:
            melden(zustand="fehler", text="Beim Zurücklesen stimmt etwas nicht. Der Stick ist wahrscheinlich defekt.")
            return "Prüfung fehlgeschlagen."
    except OSError as error:
        melden(zustand="fehler", text="Schreiben ging nicht: %s" % error.strerror)
        return "Schreiben fehlgeschlagen."
    finally:
        try:
            os.unlink(iso)
        except OSError:
            pass
    run(["sync"], timeout=120)
    melden(zustand="fertig", prozent=100, text="Fertig. Den Stick abziehen und am PC davon starten.")
    return "Fertig."


# ------------------------------------------------------------------ Webdienst
class Stick:
    def __init__(self, cfg, run=subprocess.run, opener=None):
        self.cfg, self.run = cfg, run
        self.folder = os.path.join(cfg["state_dir"], "stick-auftrag")
        self.status_file = os.path.join(cfg["status_dir"], "stick.json")
        self.url = cfg["update_url"].rstrip("/") + "/"
        self.opener = opener or (lambda url, limit, seconds: _hole(url, limit, seconds))
        self._lock = threading.Lock()
        self.job = None

    def overview(self):
        found = disks(self.cfg, self.run)
        last = None
        try:
            with open(self.status_file, encoding="utf-8") as handle:
                last = json.load(handle)
        except (OSError, ValueError):
            pass
        if last and time.time() - last.get("zeit", 0) > 3600:
            last = None
        with self._lock:
            job = dict(self.job) if self.job else None
        return {"erkennung": found is not None, "geraete": found or [], "auftrag": job, "root": last}

    def start(self, name, bestaetigung):
        if not isinstance(name, str) or not DISK.match(name):
            raise FileError("Ungültige Angabe.")
        if bestaetigung != name:
            raise FileError("Die Bestätigung stimmt nicht. Bitte die Kennung genau eintippen.")
        entry = next((d for d in (disks(self.cfg, self.run) or []) if d["name"] == name), None)
        if not entry or entry["grund"]:
            raise FileError("Dieser Datenträger darf nicht beschrieben werden." + (" (%s)" % entry["grund"] if entry else ""), 409)
        with self._lock:
            if self.job and self.job["zustand"] == "laeuft":
                raise FileError("Es läuft schon ein Vorgang.", 409)
            self.job = {"zustand": "laeuft", "text": "Installer wird geladen …", "prozent": 0, "geraet": name}
        threading.Thread(target=self._run, args=(name, entry["groesse"]), daemon=True).start()

    def _set(self, **werte):
        with self._lock:
            self.job.update(werte)

    def _run(self, name, disk_size):
        try:
            raw = self.opener(self.url + "installer.json", 65536, 30)
            try:
                update.verify(raw, self.opener(self.url + "installer.json.sig", 4096, 30), self.cfg["key_file"])
            except update.UpdateError:
                raise FileError("Die Installer-Beschreibung ist nicht mit deinem Update-Schlüssel unterschrieben.") from None
            info = json.loads(raw.decode("utf-8"))
            size = int(info["groesse"])
            if info["produkt"] != "mastiffos-installer" or info["format"] != 1 or not SHA.match(info["sha256"]) or not 0 < size <= MAX_ISO:
                raise ValueError
            if disk_size < size:
                raise FileError("Der Stick ist zu klein (mindestens %d GB)." % -(-size // 10 ** 9))
            os.makedirs(self.folder, mode=0o700, exist_ok=True)
            ziel = os.path.join(self.folder, "mastiffos-installer.iso")
            self._set(text="Installer-ISO wird geladen …")
            data = self.opener(self.url + "mastiffos-installer.iso", size + 1, 900)
            if len(data) != size or hashlib.sha256(data).hexdigest() != info["sha256"]:
                raise FileError("Die Prüfsumme der Installer-ISO stimmt nicht.")
            fd = os.open(ziel, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            del data
            try:
                os.unlink(self.status_file)
            except OSError:
                pass
            fd = os.open(os.path.join(self.folder, "aktion"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as handle:
                handle.write("schreiben %s %d %s\n" % (name, size, info["sha256"]))
            self._set(text="Der Stick wird beschrieben …", prozent=5)
            ende = time.time() + 3600
            while time.time() < ende:
                time.sleep(2)
                try:
                    with open(self.status_file, encoding="utf-8") as handle:
                        s = json.load(handle)
                except (OSError, ValueError):
                    continue
                self._set(text=s.get("text", ""), prozent=int(s.get("prozent", 0)))
                if s.get("zustand") == "fertig":
                    self._set(zustand="fertig", prozent=100)
                    return
                if s.get("zustand") == "fehler":
                    raise FileError(s.get("text") or "Fehler.")
            raise FileError("Der root-Dienst hat nicht geantwortet.")
        except FileError as error:
            self._set(zustand="fehler", text=str(error))
        except (ValueError, KeyError, TypeError):
            self._set(zustand="fehler", text="Die Installer-Beschreibung auf GitHub fehlt oder ist fehlerhaft.")
        except OSError as error:
            self._set(zustand="fehler", text="Nicht erreichbar oder nicht schreibbar: %s" % (getattr(error, "reason", None) or error))


def _hole(url, limit, seconds):
    if not url.startswith("https://"):
        raise FileError("Nur https-Adressen sind erlaubt.")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MastiffOS"}), timeout=seconds) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise FileError("Die Antwort ist zu groß.")
    return data
