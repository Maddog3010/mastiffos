"""Neustart und Herunterfahren. Der Webdienst bittet nur darum, ein root-Dienst führt aus.

Der root-Dienst nimmt ausschließlich die beiden festen Wörter an, nur wenn die Anfrage
frisch ist, und folgt keiner Verknüpfung. Die Anfrage wird vor der Ausführung gelöscht,
damit ein Neustart nicht erneut einen Neustart auslöst.
"""
import json
import os
import stat
import subprocess
import time

from .files import FileError

ACTIONS = {"neustart": ["systemctl", "reboot"], "herunterfahren": ["systemctl", "poweroff"]}
FRESH_SECONDS = 120


class Power:
    def __init__(self, cfg, updates=None):
        self.dir = os.path.join(cfg["state_dir"], "strom-auftrag")
        self.file = os.path.join(self.dir, "aktion")
        self.updates = updates

    def request(self, action):
        if action not in ACTIONS:
            raise FileError("Unbekannte Aktion.")
        if self.updates is not None and self.updates.running():
            raise FileError("Gerade läuft ein Update. Bitte warten.", 409)
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        # direkt schreiben und schließen: darauf reagiert die systemd-Path-Unit
        fd = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(action + "\n")


def apply(cfg, run=subprocess.run, now=time.time):
    """root: liest die Anfrage und führt sie aus. Gibt (Aktion oder None, Meldung) zurück."""
    try:
        folder = os.open(os.path.join(cfg["state_dir"], "strom-auftrag"), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return None, "Kein Auftrag."
    try:
        try:
            fd = os.open("aktion", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except OSError:
            return None, "Kein Auftrag."
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            raw = handle.read(64) if stat.S_ISREG(info.st_mode) else b""
        try:
            os.unlink("aktion", dir_fd=folder)
        except OSError:
            pass
        action = raw.decode("ascii", "replace").strip()
        if action not in ACTIONS:
            return None, "Unbekannter Auftrag wurde verworfen."
        if now() - info.st_mtime > FRESH_SECONDS:
            return None, "Veralteter Auftrag wurde verworfen."
        os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
        path = os.path.join(cfg["status_dir"], "strom.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"aktion": action, "zeit": int(now())}, handle)
        os.chmod(path, 0o644)
        run(ACTIONS[action], check=False, timeout=60)
        return action, "Ausgeführt: " + action
    finally:
        os.close(folder)
