"""Rechnername und Zeitzone ändern, Netzwerk und Uhrzeit anzeigen.

Der Webdienst bittet nur darum (Auftragsdatei), ein root-Dienst prüft alles noch einmal und
führt aus. Wie bei Neustart/Herunterfahren: feste Felder, frische Anfrage, keine Verknüpfungen.
Die Adresse wird hier nur angezeigt; feste Adressen kommen erst nach dem Test auf echter Hardware.
"""
import json
import os
import re
import stat
import subprocess
import time

from . import system
from .files import FileError

FRESH_SECONDS = 120
LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")
AREAS = ("Africa", "America", "Antarctica", "Asia", "Atlantic", "Australia", "Europe", "Indian", "Pacific")
ZONEINFO = "/usr/share/zoneinfo"


def valid_name(name):
    return isinstance(name, str) and bool(LABEL.match(name)) and not name.startswith("-")


def zones(root=ZONEINFO):
    found = {"UTC"}
    for area in AREAS:
        folder = os.path.join(root, area)
        try:
            for dirpath, _, names in os.walk(folder):
                for name in names:
                    found.add(os.path.relpath(os.path.join(dirpath, name), root))
        except OSError:
            continue
    return found


def current_zone(etc="/etc"):
    try:
        with open(os.path.join(etc, "timezone"), encoding="utf-8") as handle:
            value = handle.read().strip()
            if value:
                return value
    except OSError:
        pass
    try:
        target = os.readlink(os.path.join(etc, "localtime"))
        if "zoneinfo/" in target:
            return target.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return None


def nameservers(path="/etc/resolv.conf"):
    found = []
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                parts = line.split()
                if len(parts) >= 2 and parts[0] == "nameserver" and parts[1] not in found:
                    found.append(parts[1])
    except OSError:
        pass
    return found[:3]


def _clock_synced(run=subprocess.run):
    try:
        out = run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True, text=True, timeout=3)
        return {"yes": True, "no": False}.get(out.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        return None


class Netz:
    def __init__(self, cfg, hostname):
        self.dir = os.path.join(cfg["state_dir"], "netz-auftrag")
        self.file = os.path.join(self.dir, "auftrag.json")
        self.status_file = os.path.join(cfg["status_dir"], "netz.json")
        self.hostname = hostname

    def overview(self):
        kind = system.machine()["art"]
        container = kind == "container"
        try:
            with open(self.status_file, encoding="utf-8") as handle:
                last = json.load(handle)
        except (OSError, ValueError):
            last = None
        return {"rechnername": self.hostname, "adresse": system.address(), "dns": nameservers(),
                "zeitzone": current_zone(), "zeit": int(time.time()), "uhr_synchron": _clock_synced(),
                "zonen": sorted(zones() | ({current_zone()} - {None})), "container": container,
                "name_aenderbar": not container, "letzte": last if isinstance(last, dict) else None}

    def request(self, name=None, zone=None):
        job = {}
        if name not in (None, "", self.hostname):
            if system.machine()["art"] == "container":
                raise FileError("Im Container ändert man den Namen in Proxmox (Container → Optionen → Hostname).", 409)
            name = str(name).strip().lower()
            if not valid_name(name):
                raise FileError("Der Name darf nur Kleinbuchstaben, Ziffern und Bindestriche enthalten (höchstens 32 Zeichen).")
            job["name"] = name
        if zone not in (None, "", current_zone()):
            if zone not in zones():
                raise FileError("Diese Zeitzone ist nicht bekannt.")
            job["zone"] = zone
        if not job:
            raise FileError("Es gibt nichts zu ändern.")
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        fd = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(job, handle)
        return job


def _set_hosts(path, name):
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
    except OSError:
        lines = ["127.0.0.1\tlocalhost"]
    done, out = False, []
    for line in lines:
        if line.split()[:1] == ["127.0.1.1"]:
            if not done:
                out.append("127.0.1.1\t" + name)
            done = True
        else:
            out.append(line)
    if not done:
        out.append("127.0.1.1\t" + name)
    tmp = path + ".basalt-neu"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write("\n".join(out) + "\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def apply(cfg, run=subprocess.run, now=time.time, hosts="/etc/hosts", root=ZONEINFO):
    """root: liest den Auftrag und führt ihn aus. Gibt (Auftrag oder None, Meldung) zurück."""
    try:
        folder = os.open(os.path.join(cfg["state_dir"], "netz-auftrag"), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return None, "Kein Auftrag."
    try:
        try:
            fd = os.open("auftrag.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
        except OSError:
            return None, "Kein Auftrag."
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            raw = handle.read(1024) if stat.S_ISREG(info.st_mode) else b""
        try:
            os.unlink("auftrag.json", dir_fd=folder)
        except OSError:
            pass
        if now() - info.st_mtime > FRESH_SECONDS:
            return None, "Veralteter Auftrag wurde verworfen."
        try:
            job = json.loads(raw.decode("utf-8"))
        except ValueError:
            return None, "Unlesbarer Auftrag wurde verworfen."
        if not isinstance(job, dict) or not set(job) <= {"name", "zone"}:
            return None, "Unbekannter Auftrag wurde verworfen."
        name, zone = job.get("name"), job.get("zone")
        if name is not None and not valid_name(name):
            return None, "Ungültiger Name wurde verworfen."
        if zone is not None and zone not in zones(root):
            return None, "Unbekannte Zeitzone wurde verworfen."
        done = []
        if zone:
            run(["timedatectl", "set-timezone", zone], check=False, timeout=30)
            done.append("Zeitzone " + zone)
        if name:
            run(["hostnamectl", "set-hostname", name], check=False, timeout=30)
            _set_hosts(hosts, name)
            run(["systemctl", "try-restart", "smbd.service"], check=False, timeout=60)
            run(["systemctl", "restart", "basalt-zertifikat.service"], check=False, timeout=60)
            done.append("Rechnername " + name)
        os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
        path = os.path.join(cfg["status_dir"], "netz.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"ok": True, "meldung": ", ".join(done), "zeit": int(now())}, handle)
        os.chmod(path, 0o644)
        if name:
            run(["systemctl", "restart", "--no-block", "basalt.service"], check=False, timeout=30)
        return job, "Ausgeführt: " + ", ".join(done)
    finally:
        os.close(folder)
