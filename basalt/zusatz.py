"""Zusatzprogramme installieren (bisher nur icloudpd), ohne dass der Webdienst root-Rechte braucht.

Der Webdienst schreibt ein festes Wort in den Auftragsordner, ein root-Dienst (bin/basalt-zusatz) installiert dann
in ein eigenes venv unter /opt/basalt-zusatz und verlinkt das Programm nach /usr/local/bin. Nichts davon läuft bei Updates.
"""
import json
import os
import stat
import subprocess
import time

from .files import FileError

FRESH_SECONDS = 120
WORDS = {"icloudpd": ("icloudpd", "icloudpd")}          # Wort -> (venv-Name, Paket)
BASE = "/opt/basalt-zusatz"
LINK_DIR = "/usr/local/bin"


def program_path(name):
    return os.path.join(BASE, name, "bin", name)


class Zusatz:
    def __init__(self, cfg):
        self.folder = os.path.join(cfg["state_dir"], "zusatz-auftrag")
        self.status_file = os.path.join(cfg["status_dir"], "zusatz.json")

    def request(self, word):
        if word not in WORDS:
            raise FileError("Unbekanntes Zusatzprogramm.")
        if (self.status() or {}).get("zustand") == "laeuft":
            raise FileError("Die Installation läuft schon.", 409)
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(self.folder, "aktion"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(word + "\n")

    def status(self):
        try:
            with open(self.status_file, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        if data.get("zustand") == "laeuft" and time.time() - data.get("zeit", 0) > 1200:
            return dict(data, zustand="fehler", text="Die Installation wurde nicht beendet.")
        return data


def _write(cfg, state, text, word=""):
    os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
    path = os.path.join(cfg["status_dir"], "zusatz.json")
    with open(path + ".neu", "w", encoding="utf-8") as handle:
        json.dump({"zeit": int(time.time()), "wort": word, "zustand": state, "text": text}, handle, ensure_ascii=False)
    os.chmod(path + ".neu", 0o644)
    os.replace(path + ".neu", path)


def _run(run, args, limit=600):
    try:
        result = run(args, capture_output=True, text=True, timeout=limit)
    except (OSError, subprocess.SubprocessError) as error:
        return False, str(error)
    return result.returncode == 0, (result.stderr or result.stdout or "")[-300:]


def apply(cfg, run=subprocess.run, now=time.time, base=BASE, link_dir=LINK_DIR, retry_wait=15):
    """root: liest den Auftrag und installiert das Programm."""
    try:
        folder = os.open(os.path.join(cfg["state_dir"], "zusatz-auftrag"), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return "Kein Auftrag."
    try:
        try:
            fd = os.open("aktion", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except OSError:
            return "Kein Auftrag."
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            raw = handle.read(64) if stat.S_ISREG(info.st_mode) else b""
        try:
            os.unlink("aktion", dir_fd=folder)
        except OSError:
            pass
    finally:
        os.close(folder)
    word = raw.decode("ascii", "replace").strip()
    if now() - info.st_mtime > FRESH_SECONDS or word not in WORDS:
        return "Ungültiger Auftrag."
    name, package = WORDS[word]
    venv = os.path.join(base, name)
    _write(cfg, "laeuft", "Wird installiert … (kann einige Minuten dauern)", word)
    os.makedirs(base, mode=0o755, exist_ok=True)
    ok, out = _run(run, ["python3", "-m", "venv", venv])
    if not ok:                                       # auf Debian fehlt oft das Paket python3-venv
        _run(run, ["apt-get", "install", "-y", "--no-install-recommends", "python3-venv"], 300)
        ok, out = _run(run, ["python3", "-m", "venv", "--clear", venv])
    if ok:
        pip = [os.path.join(venv, "bin", "pip"), "install", "--disable-pip-version-check", "--retries", "10", "--timeout", "60", package]
        for _ in range(3):                           # große Pakete brechen bei schwachem Netz gern mitten im Laden ab
            ok, out = _run(run, pip)
            if ok:
                break
            time.sleep(retry_wait)
    if ok:
        target = os.path.join(venv, "bin", name)
        link = os.path.join(link_dir, name)
        try:
            if os.path.islink(link):
                os.unlink(link)
            if not os.path.exists(link):
                os.symlink(target, link)
        except OSError as error:
            ok, out = False, str(error)
    if ok:
        _write(cfg, "fertig", "Installiert.", word)
        return "Installiert."
    _write(cfg, "fehler", "Installation fehlgeschlagen: " + " ".join(out.split())[-200:], word)
    return "Fehlgeschlagen."
