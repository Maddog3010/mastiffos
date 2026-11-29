"""Updates: eine signierte Datei prüfen und installieren.

Der Webdienst nimmt die Datei nur entgegen. Installiert wird von einem root-Dienst,
der selbst prüft: gültige Signatur und neuere Version. Nur der signierte Inhalt wird
ausgeführt, nie das Skript drumherum.
"""
import base64
import binascii
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import time

from . import config
from .files import CHUNK, FileError

MAX_SIZE = 20 * 1024 * 1024
BEGIN, END = b"\n__PAKET__\n", b"\n__SIGNATUR__\n"
VERSION = re.compile(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})")
STALE_SECONDS = 30 * 60


class UpdateError(Exception):
    pass


def version_tuple(text):
    match = VERSION.fullmatch(text) if isinstance(text, str) else None
    if not match:
        raise UpdateError("Die Versionsnummer ist ungültig.")
    return tuple(int(part) for part in match.groups())


def split(data):
    """Trennt eine Update-Datei in Paket und Signatur."""
    start = data.find(BEGIN)
    stop = data.find(END, start + len(BEGIN) - 1) if start >= 0 else -1
    if start < 0 or stop < 0:
        raise UpdateError("Das ist keine signierte MastiffOS-Datei.")
    try:
        payload = base64.b64decode(b"".join(data[start + len(BEGIN):stop].split()), validate=True)
        signature = base64.b64decode(b"".join(data[stop + len(END):].split()), validate=True)
    except binascii.Error:
        raise UpdateError("Die Datei ist beschädigt.") from None
    return payload, signature


def verify(payload, signature, key_file, run=subprocess.run):
    if not os.path.isfile(key_file):
        raise UpdateError("Auf diesem System ist kein Update-Schlüssel hinterlegt.")
    with tempfile.TemporaryDirectory() as tmp:
        data, sig = os.path.join(tmp, "paket"), os.path.join(tmp, "signatur")
        with open(data, "wb") as handle:
            handle.write(payload)
        with open(sig, "wb") as handle:
            handle.write(signature)
        try:
            result = run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", key_file,
                          "-rawin", "-in", data, "-sigfile", sig], capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            raise UpdateError("Die Signatur konnte nicht geprüft werden (openssl).") from None
    if result.returncode != 0:
        raise UpdateError("Die Signatur stimmt nicht. Die Datei wird nicht installiert.")


def manifest(payload):
    try:
        with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
            member = archive.getmember("paket.json")
            if not member.isreg() or member.size > 65536:
                raise UpdateError("Die Paketbeschreibung ist ungültig.")
            info = json.load(archive.extractfile(member))
        if info.get("name") != "basaltos":
            raise UpdateError("Das Paket gehört nicht zu MastiffOS.")
        version_tuple(info.get("version"))
        notes = [str(n)[:200] for n in info.get("neu", [])][:20]
    except (tarfile.TarError, KeyError, ValueError, TypeError, AttributeError, OSError, EOFError):
        raise UpdateError("Das Paket ist beschädigt.") from None
    return {"version": info["version"], "neu": notes}


def inspect(data, key_file):
    """Erst die Signatur prüfen, dann den Inhalt lesen."""
    payload, signature = split(data)
    verify(payload, signature, key_file)
    return payload, manifest(payload)


def extract(payload, target):
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        members = archive.getmembers()
        for member in members:
            parts = member.name.split("/")
            if not (member.isreg() or member.isdir()) or member.name.startswith("/") or ".." in parts:
                raise UpdateError("Das Paket enthält unerlaubte Einträge.")
        extra = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        archive.extractall(target, members, **extra)


def read_file(path, dir_fd=None):
    """Liest die abgelegte Datei, ohne Verknüpfungen zu folgen."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    except OSError:
        raise UpdateError("Es liegt keine Update-Datei bereit.") from None
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise UpdateError("Die Update-Datei ist ungültig.")
        data = handle.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise UpdateError("Die Update-Datei ist zu groß.")
    return data


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- Webdienst
class Updates:
    def __init__(self, cfg, lock):
        self.dir = os.path.join(cfg["state_dir"], "update")
        self.file = os.path.join(self.dir, "datei")
        self.info = os.path.join(self.dir, "datei.json")
        self.trigger = os.path.join(self.dir, "installieren")
        self.status_file = os.path.join(cfg["status_dir"], "update.json")
        self.key = cfg["key_file"]
        self._lock = lock

    def status(self):
        status = _read_json(self.status_file)
        if status and status.get("zustand") == "laeuft" and time.time() - status.get("zeit", 0) > STALE_SECONDS:
            status.update(zustand="fehler", meldung="Das letzte Update wurde unterbrochen.")
        if status and isinstance(status.get("meldung"), str):
            # Das Update auf 0.3.0 meldet noch das alte Programm unter dem früheren Namen.
            status["meldung"] = status["meldung"].replace("Basalt" + "OS", "MastiffOS")
        return status

    def running(self):
        status = self.status() or {}
        if status.get("zustand") == "laeuft":
            return True
        try:
            asked = os.path.getmtime(self.trigger)
        except OSError:
            return False
        if status.get("zeit", 0) >= int(asked):      # darauf gibt es schon ein Ergebnis
            return False
        return time.time() - asked < 60             # angefordert, aber noch nicht begonnen

    def overview(self):
        ready = _read_json(self.info) if os.path.isfile(self.file) else None
        return {"installiert": config.VERSION, "bereit": ready, "laeuft": self.running(),
                "stand": self.status()}

    def save(self, stream, length):
        if not 0 < length <= MAX_SIZE:
            raise FileError("Die Update-Datei darf höchstens 20 MB groß sein.", 413)
        with self._lock:
            if self.running():
                raise FileError("Gerade läuft ein Update.", 409)
            os.makedirs(self.dir, mode=0o700, exist_ok=True)
            self.discard()
            parts, left = [], length
            while left:
                block = stream.read(min(CHUNK, left))
                if not block:
                    raise FileError("Die Übertragung wurde abgebrochen.")
                parts.append(block)
                left -= len(block)
            data = b"".join(parts)
            try:
                _, info = inspect(data, self.key)
                newer = version_tuple(info["version"]) > version_tuple(config.VERSION)
            except UpdateError as error:
                raise FileError(str(error)) from None
            if not newer:
                raise FileError("Diese Datei enthält Version %s. Installiert ist schon %s."
                                % (info["version"], config.VERSION), 409)
            with open(self.file, "wb") as handle:
                handle.write(data)
            with open(self.info, "w", encoding="utf-8") as handle:
                json.dump(info, handle, ensure_ascii=False)
            return info

    def discard(self):
        for path in (self.file, self.info):
            if os.path.lexists(path):
                os.unlink(path)

    def request_install(self):
        with self._lock:
            if self.running():
                raise FileError("Gerade läuft ein Update.", 409)
            if not os.path.isfile(self.file):
                raise FileError("Bitte zuerst eine Update-Datei auswählen.", 409)
            with open(self.trigger, "w") as handle:       # darauf reagiert systemd
                handle.write("1\n")


# ---------------------------------------------------------------- root-Dienst
def _write_status(cfg, state, version, message):
    os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
    path = os.path.join(cfg["status_dir"], "update.json")
    with open(path + ".neu", "w", encoding="utf-8") as handle:
        json.dump({"zustand": state, "version": version, "von": config.VERSION,
                   "meldung": message, "zeit": int(time.time())}, handle, ensure_ascii=False)
    os.chmod(path + ".neu", 0o644)
    os.replace(path + ".neu", path)


def _installer(folder, log, run):
    log.write("\n== %s ==\n" % folder)
    log.flush()
    try:
        return run(["bash", os.path.join(folder, "install.sh"), "--aktualisieren"], stdin=subprocess.DEVNULL,
                   stdout=log, stderr=subprocess.STDOUT, timeout=600).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def apply(cfg, run=subprocess.run):
    """Installiert die bereitliegende Datei; stellt bei Fehlern die alte Version wieder her."""
    # Der Ordner gehört dem Webdienst. root öffnet ihn einmal und folgt keiner Verknüpfung.
    try:
        folder = os.open(os.path.join(cfg["state_dir"], "update"), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return ("fehler", "Der Update-Ordner fehlt oder ist ungültig.")
    try:
        return _apply(cfg, folder, run)
    finally:
        os.close(folder)


def _apply(cfg, folder, run):
    try:
        os.stat("datei", dir_fd=folder, follow_symlinks=False)
    except OSError:               # kein Auftrag: das letzte Ergebnis bleibt stehen
        return ("fehler", "Es liegt keine Update-Datei bereit.")
    version = None
    try:
        payload, info = inspect(read_file("datei", folder), cfg["key_file"])
        version = info["version"]
        if version_tuple(version) <= version_tuple(config.VERSION):
            raise UpdateError("Die Datei ist nicht neuer als die installierte Version.")
        _write_status(cfg, "laeuft", version, "Update wird installiert.")
        app, backup = cfg["app_dir"], cfg["app_dir"] + ".alt"
        os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp, \
                open(os.path.join(cfg["status_dir"], "update.log"), "w", encoding="utf-8") as log:
            extract(payload, tmp)
            shutil.rmtree(backup, ignore_errors=True)
            shutil.copytree(app, backup, symlinks=True)
            if _installer(tmp, log, run):
                result = ("fertig", "MastiffOS %s ist installiert." % version)
            elif _installer(backup, log, run):
                result = ("fehler", "Das Update ist fehlgeschlagen. Version %s wurde wiederhergestellt."
                          % config.VERSION)
            else:
                result = ("fehler", "Update und Wiederherstellung sind fehlgeschlagen. Bitte die "
                                    "Installationsdatei per Konsole ausführen.")
    except UpdateError as error:
        result = ("fehler", str(error))
    except (OSError, shutil.Error, tarfile.TarError) as error:
        result = ("fehler", "Das Update konnte nicht ausgeführt werden (%s)." % type(error).__name__)
    for name in ("datei", "datei.json"):
        try:
            os.unlink(name, dir_fd=folder)
        except OSError:
            pass
    _write_status(cfg, result[0], version, result[1])
    return result
