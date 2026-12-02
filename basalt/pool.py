"""Speicher-Pool (btrfs): freie Laufwerke erkennen, einrichten, Zustand und Prüfung.

Wie bei Platten (SMART) und Neustart: Der Webdienst bittet nur (Auftragsdatei), ein root-Dienst
(``bin/basalt-pool``) prüft alles noch einmal und führt aus. Er schreibt außerdem regelmäßig den
Zustand in den Statusordner. Gelöscht wird nur auf Laufwerken, die der root-Dienst selbst gerade
als leer erkannt hat: ohne Partitionen, ohne Dateisystem, nicht eingebunden, nicht das Systemlaufwerk.

Einrichten geht bei leerem Datenordner sofort; liegen schon Dateien dort, werden sie auf Wunsch auf den neuen
Pool kopiert (Dienste stehen dabei kurz still, bei jedem Fehler bleibt alles beim Alten). Danach lassen sich Laufwerke hinzufügen (auch um aus einer
einzelnen Platte einen Spiegel zu machen) und ersetzen. Speichergrenzen kommen später.
"""
import json
import os
import re
import shutil
import secrets
import stat
import subprocess
import time

from .files import FileError

LABEL = "MastiffOS-Daten"
# Betriebsart -> (kleinste, größte Zahl Laufwerke)
MODES = {"einzeln": (1, 1), "spiegel": (2, 2), "spiegel3": (3, 3), "raid10": (4, 12), "raid5": (3, 12), "raid6": (4, 12)}
MODE_TEXT = {"einzeln": "Einzelne Platte", "spiegel": "Spiegel (zwei Platten)", "spiegel3": "Dreifach-Spiegel (drei Platten)",
             "raid10": "RAID 10 (ab vier Platten)", "raid5": "RAID 5 (ab drei Platten)", "raid6": "RAID 6 (ab vier Platten)"}
# Betriebsart -> Profil für Daten und Metadaten (bei RAID 5/6 liegen die Metadaten gespiegelt, wie von btrfs empfohlen)
PROFILES = {"einzeln": ("single", None), "spiegel": ("raid1", "raid1"), "spiegel3": ("raid1c3", "raid1c3"),
            "raid10": ("raid10", "raid10"), "raid5": ("raid5", "raid1"), "raid6": ("raid6", "raid1c3")}
# Verbünde, bei denen ein späteres Hinzufügen einer Platte noch nicht angeboten wird (Ersetzen geht immer)
NO_ADD = ("spiegel3", "raid10", "raid5", "raid6")


def mode_of(profile):
    """Betriebsart aus dem btrfs-Profil der Daten („RAID1C3“, „RAID10“ …)."""
    return {"RAID1": "spiegel", "RAID1C3": "spiegel3", "RAID10": "raid10", "RAID5": "raid5", "RAID6": "raid6"}.get((profile or "").upper(), "einzeln")


def count_ok(mode, names):
    low, high = MODES[mode]
    return isinstance(names, list) and low <= len(set(names)) == len(names) <= high


def count_text(mode):
    low, high = MODES[mode]
    return "genau %d" % low if low == high else "mindestens %d (höchstens %d)" % (low, high)
DEVICE = re.compile(r"^[a-z][a-z0-9]{1,15}$")
FRESH_SECONDS = 120
STALE_SECONDS = 3600
LSBLK = ["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,TYPE,MODEL,SERIAL,FSTYPE,LABEL,MOUNTPOINTS,MOUNTPOINT,RM,ROTA"]
SYSTEM_MOUNTS = ("/", "[SWAP]")


def _flag(value):
    return value in (True, 1, "1", "true")


def _nodes(node):
    yield node
    for child in node.get("children") or []:
        yield from _nodes(child)


def _mounts(node):
    found = []
    value = node.get("mountpoints")
    if isinstance(value, list):
        found += [m for m in value if isinstance(m, str)]
    if isinstance(node.get("mountpoint"), str):
        found.append(node["mountpoint"])
    return found


def classify(data):
    """lsblk-JSON -> Liste der Laufwerke mit Zustand: system, pool, eingebunden, belegt oder frei."""
    result = []
    for disk in (data.get("blockdevices") or []) if isinstance(data, dict) else []:
        if not isinstance(disk, dict) or disk.get("type") != "disk":
            continue
        name, size = disk.get("name"), disk.get("size")
        try:
            size = int(size)
        except (TypeError, ValueError):
            continue
        if not isinstance(name, str) or not DEVICE.match(name) or size <= 0 or name.startswith(("zram", "ram", "loop", "nbd", "fd")):
            continue
        nodes = list(_nodes(disk))
        mounts = [m for node in nodes for m in _mounts(node)]
        if any(m in SYSTEM_MOUNTS or m == "/boot" or m.startswith("/boot/") for m in mounts):
            state, reason = "system", "Systemlaufwerk"
        elif any(n.get("label") == LABEL and n.get("fstype") == "btrfs" for n in nodes):
            state, reason = "pool", "Gehört zum MastiffOS-Pool"
        elif mounts:
            state, reason = "eingebunden", "Ist eingebunden (" + mounts[0] + ")"
        elif disk.get("children") or disk.get("fstype"):
            state, reason = "belegt", "Enthält schon Partitionen oder Daten"
        else:
            state, reason = "frei", "Leer"
        result.append({"name": name, "groesse": size, "modell": (disk.get("model") or "").strip() or None,
                       "seriennummer": (disk.get("serial") or "").strip() or None,
                       "art": "USB/austauschbar" if _flag(disk.get("rm")) else "SSD" if disk.get("rota") in (False, 0, "0") else "Festplatte",
                       "zustand": state, "grund": reason})
    return result


def _run_lsblk(run=subprocess.run):
    try:
        out = run(LSBLK, capture_output=True, text=True, timeout=15)
        return json.loads(out.stdout or "{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def data_bytes(path):
    """Summe der Dateigrößen unter path (ohne Symlinks)."""
    total = 0
    for base, _, names in os.walk(path):
        for name in names:
            try:
                total += os.lstat(os.path.join(base, name)).st_size
            except OSError:
                pass
    return total


def capacity(drives, names, mode):
    sizes = sorted(d["groesse"] for d in drives if d["name"] in names)
    if not sizes:
        return 0
    smallest, count = sizes[0], len(sizes)
    return {"einzeln": sizes[-1], "spiegel": smallest, "spiegel3": smallest, "raid10": count // 2 * smallest,
            "raid5": (count - 1) * smallest, "raid6": (count - 2) * smallest}.get(mode, 0)


def too_big(used, drives, names, mode):
    """Passen die Daten (mit etwas Reserve) auf den Pool?"""
    return used * 1.1 + (1 << 30) > capacity(drives, names, mode)


def _write_flag(path, data):
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _old_copy(path):
    """{"bytes": Zahl} wenn nach dem Verschieben noch eine alte Kopie gemerkt ist, sonst None."""
    data = _read_json(path)
    if isinstance(data, dict) and isinstance(data.get("bytes"), int) and not isinstance(data.get("bytes"), bool) and data["bytes"] >= 0:
        return {"bytes": data["bytes"]}
    return None


def data_dir_empty(path):
    """Leer heißt: keine Dateien. Der Merker und leere Freigabe-Ordner sind erlaubt."""
    try:
        for _, _, names in os.walk(path):
            if any(n != ".basalt-daten" for n in names):
                return False
    except OSError:
        return False
    return True


class Pool:
    def __init__(self, cfg, store):
        self.cfg = cfg
        self.store = store
        self.dir = os.path.join(cfg["state_dir"], "pool-auftrag")
        self.file = os.path.join(self.dir, "auftrag.json")
        self.status_file = os.path.join(cfg["status_dir"], "pool.json")
        self.old_file = os.path.join(cfg["status_dir"], "pool-alt.json")
        self.result_file = os.path.join(cfg["status_dir"], "pool-ergebnis.json")

    def overview(self, run=subprocess.run):
        import basalt.system as system          # spät: Tests ersetzen system.machine
        container = system.machine()["art"] == "container"
        status = _read_json(self.status_file)
        if status is not None and time.time() - status.get("zeit", 0) > STALE_SECONDS:
            status["veraltet"] = True
        disk = system.disk(self.store.root) if self.store.available() else None
        own = bool(disk and disk.get("eigenes"))
        empty = data_dir_empty(self.store.root)
        drives = [] if container else classify(_run_lsblk(run))
        free = [d for d in drives if d["zustand"] == "frei"]
        pool_exists = bool(status and status.get("vorhanden"))
        if container:
            reason = "Im Container sieht MastiffOS die echten Laufwerke nicht. Das richtet man auf dem Host ein."
        elif pool_exists:
            reason = "Es gibt schon einen Pool."
        elif own:
            reason = "Es ist schon ein eigenes Datenlaufwerk eingebunden."
        elif not empty:
            reason = "Der Datenordner enthält schon Dateien. Das Verschieben auf einen Pool kommt in einer späteren Version."
        elif not free:
            reason = "Es gibt kein freies, leeres Laufwerk."
        else:
            reason = None
        try:
            with open(self.result_file, encoding="utf-8") as handle:
                last = json.load(handle)
        except (OSError, ValueError):
            last = None
        movable = not container and not pool_exists and not own and not empty and bool(free)
        change = None
        if container or not pool_exists:
            change = "Es gibt keinen Pool."
        elif busy(status):
            change = "Es läuft gerade ein Umbau. Warte, bis er fertig ist."
        elif not free:
            change = "Es gibt kein freies, leeres Laufwerk."
        return {"container": container, "laufwerke": drives, "pool": status if pool_exists else None,
                "aendern_moeglich": change is None, "aendern_grund": change,
                "einrichten_moeglich": reason is None, "grund": reason, "verschieben_moeglich": movable, "letzte": last if isinstance(last, dict) else None,
                "auftrag_offen": os.path.exists(self.file), "altkopie": _old_copy(self.old_file) if pool_exists else None}

    def state(self):
        """Nur der gespeicherte Zustand (ohne lsblk), für den Gesundheitsring."""
        status = _read_json(self.status_file)
        return status.get("zustand") if status and status.get("vorhanden") else None

    def _write(self, job):
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        fd = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(job, handle)

    def request_create(self, mode, names, run=subprocess.run, move=False):
        info = self.overview(run)
        move = move is True and info["verschieben_moeglich"]
        if not info["einrichten_moeglich"] and not move:
            raise FileError(info["grund"], 409)
        if mode not in MODES:
            raise FileError("Unbekannte Betriebsart.")
        if not count_ok(mode, names) or not all(isinstance(n, str) for n in names):
            raise FileError("Für „%s“ brauchst du %s Laufwerk(e)." % (MODE_TEXT[mode], count_text(mode)))
        free = {d["name"] for d in info["laufwerke"] if d["zustand"] == "frei"}
        if not set(names) <= free:
            raise FileError("Eines der Laufwerke ist nicht frei und leer.", 409)
        job = {"art": "einrichten", "modus": mode, "geraete": sorted(names), "id": secrets.token_hex(4)}
        if move:
            if too_big(data_bytes(self.store.root), info["laufwerke"], names, mode):
                raise FileError("Die vorhandenen Daten passen nicht auf die gewählten Laufwerke.", 409)
            job["verschieben"] = True
        self._write(job)
        return job

    def _check_change(self, name, run):
        info = self.overview(run)
        if not info["aendern_moeglich"]:
            raise FileError(info["aendern_grund"], 409)
        if not isinstance(name, str) or name not in {d["name"] for d in info["laufwerke"] if d["zustand"] == "frei"}:
            raise FileError("Dieses Laufwerk ist nicht frei und leer.", 409)
        return info

    def request_add(self, name, mirror, run=subprocess.run):
        info = self._check_change(name, run)
        if info["pool"].get("modus") in NO_ADD:
            raise FileError("Bei diesem Verbund lässt sich noch keine Platte hinzufügen. Ersetzen geht.", 409)
        if mirror is True and info["pool"].get("modus") != "einzeln":
            raise FileError("Der Pool ist schon ein Spiegel.", 409)
        job = {"art": "hinzufuegen", "geraet": name, "spiegeln": mirror is True, "id": secrets.token_hex(4)}
        self._write(job)
        return job

    def request_replace(self, devid, name, run=subprocess.run):
        info = self._check_change(name, run)
        old = next((g for g in info["pool"].get("geraete") or [] if g.get("devid") == devid), None) \
            if isinstance(devid, int) and not isinstance(devid, bool) else None
        if not old:
            raise FileError("Dieses Laufwerk gehört nicht zum Pool.", 409)
        new = next(d for d in info["laufwerke"] if d["name"] == name)
        if not old["fehlt"] and new["groesse"] < old["groesse"]:
            raise FileError("Das neue Laufwerk ist kleiner als das, das es ersetzen soll.", 409)
        job = {"art": "ersetzen", "devid": devid, "geraet": name, "id": secrets.token_hex(4)}
        self._write(job)
        return job

    def request_old_delete(self):
        """Die nach dem Verschieben verdeckt gebliebene alte Kopie auf dem Systemlaufwerk löschen."""
        status = _read_json(self.status_file)
        if not status or not status.get("vorhanden"):
            raise FileError("Es gibt keinen Pool.", 409)
        if busy(status):
            raise FileError("Es läuft gerade ein Umbau. Warte, bis er fertig ist.", 409)
        if not _old_copy(self.old_file):
            raise FileError("Es gibt keine alte Kopie zum Löschen.", 409)
        job = {"art": "altkopie", "id": secrets.token_hex(4)}
        self._write(job)
        return job

    def request_cancel(self, what):
        """Einen laufenden Austausch („austausch“) oder Spiegelaufbau („ausgleich“) anhalten."""
        if what not in ("austausch", "ausgleich"):
            raise FileError("Unbekannte Angabe.")
        status = _read_json(self.status_file)
        if not status or not status.get("vorhanden"):
            raise FileError("Es gibt noch keinen Pool.", 409)
        running = (status.get("ausgleich") or {}).get("laeuft") if what == "ausgleich" else (status.get("austausch") or {}).get("zustand") == "laeuft"
        if not running:
            raise FileError("Da läuft gerade nichts, das sich abbrechen ließe.", 409)
        job = {"art": "abbrechen", "was": what, "id": secrets.token_hex(4)}
        self._write(job)
        return job

    def request_scrub(self):
        status = _read_json(self.status_file)
        if not status or not status.get("vorhanden"):
            raise FileError("Es gibt noch keinen Pool.", 409)
        job = {"art": "pruefen", "id": secrets.token_hex(4)}
        self._write(job)
        return job


# ------------------------------------------------------------------ root-Seite
def parse_show(text):
    """Ausgabe von ``btrfs filesystem show --raw`` -> Geräte und fehlende Geräte."""
    devices, missing = [], False
    uuid = None
    for line in text.splitlines():
        match = re.search(r"uuid:\s*([0-9a-fA-F-]{36})", line)
        if match:
            uuid = match.group(1)
        dev = re.match(r"\s*devid\s+(\d+)\s+size\s+(\d+)\s+used\s+(\d+)\s+path\s+(\S+)(.*)", line)
        if dev:
            gone = "missing" in dev.group(5).lower() or dev.group(4).lower() == "<missing disk>"
            devices.append({"devid": int(dev.group(1)), "pfad": dev.group(4), "groesse": int(dev.group(2)), "fehlt": gone})
        if "devices missing" in line.lower():
            missing = True
    return {"uuid": uuid, "geraete": devices, "fehlend": missing or any(d["fehlt"] for d in devices)}


def parse_df(text):
    """``btrfs filesystem df`` -> Profil der Daten (z. B. RAID1, single)."""
    for line in text.splitlines():
        match = re.match(r"\s*Data,\s*([A-Za-z0-9]+)", line)
        if match:
            return match.group(1)
    return None


def parse_stats(text):
    """``btrfs device stats`` -> Summen der Fehlerzähler."""
    total = {"lesen": 0, "schreiben": 0, "pruefsumme": 0, "andere": 0}
    for line in text.splitlines():
        match = re.search(r"\.(\w+)\s+(\d+)\s*$", line)
        if not match:
            continue
        key = {"read_io_errs": "lesen", "write_io_errs": "schreiben", "corruption_errs": "pruefsumme"}.get(match.group(1), "andere")
        total[key] += int(match.group(2))
    return total


def parse_scrub(text):
    """``btrfs scrub status`` -> {"zustand": nie|laeuft|fertig|abgebrochen, "fehler": Anzahl oder None}."""
    if not text.strip() or "no stats available" in text.lower():
        return {"zustand": "nie", "fehler": None}
    state = "fertig"
    low = text.lower()
    if re.search(r"status:\s*running", low):
        state = "laeuft"
    elif re.search(r"status:\s*(aborted|interrupted|canceled|cancelled)", low):
        state = "abgebrochen"
    errors = None
    summary = re.search(r"error summary:\s*(.*)", low)
    if summary:
        errors = 0 if "no errors found" in summary.group(1) else sum(int(n) for n in re.findall(r"=(\d+)", summary.group(1)))
    return {"zustand": state, "fehler": errors}


def parse_balance(text):
    """``btrfs balance status`` -> {"laeuft": bool, "text": Fortschritt oder None}."""
    low = text.lower()
    if "is running" in low or "balance on" in low and "running" in low:
        progress = re.search(r"(\d+ out of about \d+ chunks balanced[^\n]*)", text)
        return {"laeuft": True, "text": progress.group(1) if progress else "läuft"}
    if "paused" in low:
        return {"laeuft": True, "text": "pausiert"}
    return {"laeuft": False, "text": None}


def parse_replace(text):
    """``btrfs replace status`` -> {"zustand": nie|laeuft|fertig|fehler, "prozent": Zahl oder None}."""
    low = text.lower()
    if not low.strip() or "never started" in low:
        return {"zustand": "nie", "prozent": None}
    percent = re.search(r"(\d+(?:\.\d+)?)\s*%\s*done", low)
    if "finished" in low:
        return {"zustand": "fertig", "prozent": 100.0}
    if "started" in low and ("canceled" in low or "cancelled" in low):
        return {"zustand": "abgebrochen", "prozent": float(percent.group(1)) if percent else None}
    if percent:
        return {"zustand": "laeuft", "prozent": float(percent.group(1))}
    return {"zustand": "fertig", "prozent": None}


def busy(status):
    """Läuft gerade ein Umbau? Dann ist keine weitere Änderung erlaubt."""
    status = status or {}
    return bool((status.get("ausgleich") or {}).get("laeuft") or (status.get("austausch") or {}).get("zustand") == "laeuft")


def condition(status):
    if not status or not status.get("vorhanden"):
        return "keiner"
    if status.get("fehlend"):
        return "eingeschraenkt"
    errors = status.get("fehler") or {}
    if sum(errors.get(k, 0) for k in ("lesen", "schreiben", "pruefsumme")):
        return "auffaellig"
    scrub = status.get("pruefung") or {}
    if scrub.get("fehler"):
        return "auffaellig"
    return "gesund"


def gather(cfg, run=subprocess.run, now=time.time):
    """root: schreibt den Poolzustand. Ist der Datenordner kein btrfs-Pool von MastiffOS, steht „vorhanden: falsch“."""
    root = cfg["data_dir"]

    def sh(args):
        try:
            return run(args, capture_output=True, text=True, timeout=30).stdout or ""
        except (OSError, subprocess.SubprocessError):
            return ""
    status = {"zeit": int(now()), "vorhanden": False}
    fs = sh(["findmnt", "-n", "-o", "FSTYPE", "-T", root]).strip()
    if fs == "btrfs":
        label = sh(["btrfs", "filesystem", "label", root]).strip()
        if label == LABEL:
            shown = parse_show(sh(["btrfs", "filesystem", "show", "--raw", root]))
            profile = parse_df(sh(["btrfs", "filesystem", "df", root]))
            status.update(vorhanden=True, profil=profile, uuid=shown["uuid"], geraete=shown["geraete"], fehlend=shown["fehlend"],
                          fehler=parse_stats(sh(["btrfs", "device", "stats", root])),
                          pruefung=parse_scrub(sh(["btrfs", "scrub", "status", "-R", root])),
                          ausgleich=parse_balance(sh(["btrfs", "balance", "status", root])),
                          austausch=parse_replace(sh(["btrfs", "replace", "status", root])),
                          modus=mode_of(profile))
            status["zustand"] = condition(status)
    os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
    path = os.path.join(cfg["status_dir"], "pool.json")
    tmp = path + ".neu"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(status, handle)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    return status


def _result(cfg, ok, text, now=time.time):
    os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
    path = os.path.join(cfg["status_dir"], "pool-ergebnis.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"ok": ok, "meldung": text, "zeit": int(now())}, handle)
    os.chmod(path, 0o644)
    return text


def _fstab_has(path, mountpoint):
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                parts = line.split()
                if len(parts) >= 2 and not parts[0].startswith("#") and parts[1].rstrip("/") == mountpoint.rstrip("/"):
                    return True
    except OSError:
        pass
    return False


def _add_fstab(path, uuid, mountpoint):
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        text = ""
    if text and not text.endswith("\n"):
        text += "\n"
    text += "UUID=%s %s btrfs noatime,nofail 0 0\n" % (uuid, mountpoint)
    tmp = path + ".basalt-neu"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def apply(cfg, run=subprocess.run, now=time.time, isblk=None, fstab="/etc/fstab", owner=None):
    """root: Auftrag lesen, prüfen, ausführen. Ohne Auftrag nur den Zustand aktualisieren."""
    isblk = isblk or (lambda p: stat.S_ISBLK(os.stat(p).st_mode))
    job = None
    try:
        folder = os.open(os.path.join(cfg["state_dir"], "pool-auftrag"), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        folder = None
    if folder is not None:
        try:
            try:
                fd = os.open("auftrag.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
            except OSError:
                fd = None
            if fd is not None:
                with os.fdopen(fd, "rb") as handle:
                    info = os.fstat(handle.fileno())
                    raw = handle.read(2048) if stat.S_ISREG(info.st_mode) else b""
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
        finally:
            os.close(folder)
    if job is None:
        gather(cfg, run, now)
        return None, "Zustand aktualisiert."
    if not isinstance(job, dict) or job.get("art") not in ("einrichten", "pruefen", "hinzufuegen", "ersetzen", "abbrechen", "altkopie"):
        return None, "Unbekannter Auftrag wurde verworfen."
    root = cfg["data_dir"]
    if job["art"] == "pruefen":
        status = gather(cfg, run, now)
        if not status.get("vorhanden"):
            return job, _result(cfg, False, "Es gibt keinen Pool, der geprüft werden könnte.", now)
        run(["btrfs", "scrub", "start", root], check=False, timeout=60)
        gather(cfg, run, now)
        return job, _result(cfg, True, "Prüfung gestartet.", now)
    if job["art"] == "altkopie":
        return job, _remove_old(cfg, run, now)
    if job["art"] == "abbrechen":
        return job, _cancel(cfg, job, run, now)
    if job["art"] in ("hinzufuegen", "ersetzen"):
        return job, _change(cfg, job, run, now, isblk)
    return job, _create(cfg, job, run, now, isblk, fstab, owner)


def _cancel(cfg, job, run, now):
    """Hält einen laufenden Umbau an. Bereits Kopiertes bleibt, der Pool bleibt benutzbar."""
    root = cfg["data_dir"]
    status = gather(cfg, run, now)
    if not status.get("vorhanden"):
        return _result(cfg, False, "Es gibt keinen Pool, nichts verändert.", now)
    if job.get("was") == "austausch":
        if (status.get("austausch") or {}).get("zustand") != "laeuft":
            return _result(cfg, False, "Es läuft kein Austausch.", now)
        run(["btrfs", "replace", "cancel", root], check=False, capture_output=True, timeout=120)
        text = "Austausch abgebrochen. Das alte Laufwerk bleibt im Pool."
    elif job.get("was") == "ausgleich":
        if not (status.get("ausgleich") or {}).get("laeuft"):
            return _result(cfg, False, "Es läuft kein Spiegelaufbau.", now)
        run(["btrfs", "balance", "cancel", root], check=False, capture_output=True, timeout=120)
        text = "Spiegelaufbau angehalten. Er lässt sich später über „Laufwerk hinzufügen“ nicht fortsetzen, die Daten sind aber nicht verloren."
    else:
        return _result(cfg, False, "Unbekannter Auftrag, nichts verändert.", now)
    gather(cfg, run, now)
    return _result(cfg, True, text, now)


def _change(cfg, job, run, now, isblk):
    """Laufwerk zum Pool hinzufügen (optional als Spiegel) oder eines ersetzen. Alles wird hier noch einmal geprüft."""
    root = cfg["data_dir"]
    name = job.get("geraet")
    if not isinstance(name, str) or not DEVICE.match(name):
        return _result(cfg, False, "Ungültiger Auftrag, nichts verändert.", now)
    status = gather(cfg, run, now)
    if not status.get("vorhanden"):
        return _result(cfg, False, "Es gibt keinen Pool, nichts verändert.", now)
    if busy(status):
        return _result(cfg, False, "Es läuft gerade ein Umbau, nichts verändert.", now)
    state = {d["name"]: d for d in classify(_run_lsblk(run))}
    if (state.get(name) or {}).get("zustand") != "frei":
        return _result(cfg, False, "/dev/%s ist nicht frei und leer, nichts verändert." % name, now)
    try:
        if not isblk("/dev/" + name):
            raise OSError
    except OSError:
        return _result(cfg, False, "/dev/%s ist kein Laufwerk, nichts verändert." % name, now)
    device = "/dev/" + name
    if job["art"] == "hinzufuegen":
        mirror = job.get("spiegeln") is True
        if status.get("modus") in NO_ADD:
            return _result(cfg, False, "Bei diesem Verbund lässt sich noch keine Platte hinzufügen, nichts verändert.", now)
        if mirror and status.get("modus") != "einzeln":
            return _result(cfg, False, "Der Pool ist schon ein Spiegel, nichts verändert.", now)
        added = run(["btrfs", "device", "add", "-f", device, root], capture_output=True, text=True, timeout=300)
        if getattr(added, "returncode", 1) != 0:
            return _result(cfg, False, "Das Laufwerk ließ sich nicht hinzufügen.", now)
        if mirror:
            run(["btrfs", "balance", "start", "--background", "-dconvert=raid1", "-mconvert=raid1", root], check=False, timeout=60)
        gather(cfg, run, now)
        return _result(cfg, True, "Laufwerk hinzugefügt. Der Spiegel wird jetzt aufgebaut, das dauert je nach Datenmenge Stunden." if mirror
                       else "Laufwerk hinzugefügt.", now)
    devid = job.get("devid")
    old = next((g for g in status.get("geraete") or [] if g.get("devid") == devid), None) \
        if isinstance(devid, int) and not isinstance(devid, bool) else None
    if not old:
        return _result(cfg, False, "Das zu ersetzende Laufwerk gehört nicht zum Pool, nichts verändert.", now)
    if not old.get("fehlt") and state[name]["groesse"] < old["groesse"]:
        return _result(cfg, False, "Das neue Laufwerk ist kleiner, nichts verändert.", now)
    started = run(["btrfs", "replace", "start", "-f", str(devid), device, root], capture_output=True, text=True, timeout=120)
    if getattr(started, "returncode", 1) != 0:
        return _result(cfg, False, "Der Austausch ließ sich nicht starten. Das Laufwerk ist unverändert im Pool.", now)
    gather(cfg, run, now)
    return _result(cfg, True, "Austausch gestartet. Das Kopieren dauert je nach Datenmenge Stunden.", now)


def _create(cfg, job, run, now, isblk, fstab, owner):
    root = cfg["data_dir"]
    mode, names = job.get("modus"), job.get("geraete")
    if mode not in MODES or not count_ok(mode, names) \
            or not all(isinstance(n, str) and DEVICE.match(n) for n in names):
        return _result(cfg, False, "Ungültiger Auftrag, nichts verändert.", now)
    if gather(cfg, run, now).get("vorhanden"):
        return _result(cfg, False, "Es gibt schon einen Pool, nichts verändert.", now)
    move = job.get("verschieben") is True and not data_dir_empty(root)
    if not data_dir_empty(root) and not move:
        return _result(cfg, False, "Der Datenordner enthält Dateien, nichts verändert.", now)
    if move and os.path.ismount(root):
        return _result(cfg, False, "Der Datenordner ist schon ein eigenes Laufwerk, nichts verändert.", now)
    if _fstab_has(fstab, root):
        return _result(cfg, False, "Für den Datenordner gibt es schon einen Eintrag in /etc/fstab, nichts verändert.", now)
    state = {d["name"]: d["zustand"] for d in classify(_run_lsblk(run))}
    for name in names:
        if state.get(name) != "frei":
            return _result(cfg, False, "/dev/%s ist nicht frei und leer, nichts verändert." % name, now)
        try:
            if not isblk("/dev/" + name):
                raise OSError
        except OSError:
            return _result(cfg, False, "/dev/%s ist kein Laufwerk, nichts verändert." % name, now)
    used = data_bytes(root) if move else 0
    if move and too_big(used, classify(_run_lsblk(run)), names, mode):
        return _result(cfg, False, "Die vorhandenen Daten passen nicht auf die gewählten Laufwerke, nichts verändert.", now)
    keep = []
    try:
        keep = [n for n in os.listdir(root) if os.path.isdir(os.path.join(root, n)) and not os.path.islink(os.path.join(root, n))]
    except OSError:
        pass
    devices = ["/dev/" + n for n in names]
    args = ["mkfs.btrfs", "-f", "-L", LABEL] + (["-d", PROFILES[mode][0]] + (["-m", PROFILES[mode][1]] if PROFILES[mode][1] else [])) + devices
    made = run(args, capture_output=True, text=True, timeout=600)
    if getattr(made, "returncode", 1) != 0:
        return _result(cfg, False, "Das Formatieren ist fehlgeschlagen. Die Laufwerke wurden möglicherweise verändert.", now)
    run(["udevadm", "settle"], check=False, timeout=60)
    uuid = (run(["blkid", "-s", "UUID", "-o", "value", devices[0]], capture_output=True, text=True, timeout=30).stdout or "").strip()
    if not re.match(r"^[0-9a-fA-F-]{36}$", uuid):
        return _result(cfg, False, "Das Laufwerk wurde formatiert, die Kennung ließ sich aber nicht lesen. Bitte neu starten und prüfen.", now)
    if move:
        failure = _copy_over(cfg, run, uuid, root)
        if failure:
            return _result(cfg, False, failure, now)
    _add_fstab(fstab, uuid, root)
    run(["systemctl", "daemon-reload"], check=False, timeout=60)
    mounted = run(["mount", root], capture_output=True, text=True, timeout=120)
    if getattr(mounted, "returncode", 1) != 0:
        return _result(cfg, False, "Der Pool wurde angelegt, ließ sich aber nicht einbinden. Bitte Gerät neu starten.", now)
    try:
        import pwd
        user = owner or pwd.getpwnam("basalt")
        uid, gid = user.pw_uid, user.pw_gid
    except (KeyError, ImportError):
        uid = gid = None
    for folder in [""] + sorted(keep):
        path = os.path.join(root, folder)
        os.makedirs(path, exist_ok=True)
        if uid is not None:
            os.chown(path, uid, gid)
        os.chmod(path, 0o770)
    marker = os.path.join(root, ".basalt-daten")
    open(marker, "a").close()
    if uid is not None:
        os.chown(marker, uid, gid)
    gather(cfg, run, now)
    run(["systemctl", "restart", "--no-block", "basalt.service"], check=False, timeout=30)
    text = "Pool eingerichtet (%s)." % MODE_TEXT[mode]
    if move:
        _write_flag(os.path.join(cfg["status_dir"], "pool-alt.json"), {"bytes": used, "zeit": int(now())})
        text += " Deine Dateien wurden kopiert. Die alte Kopie liegt verdeckt auf dem Systemlaufwerk. Du kannst sie auf der Pool-Karte löschen, wenn alles stimmt."
    return _result(cfg, True, text, now)


SERVICES = ["smbd", "basalt.service"]


def _mount_point(path):
    path = os.path.abspath(path)
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def _devof(path):
    return os.stat(path).st_dev


def _remove_old(cfg, run, now):
    """Löscht die alte, vom Pool verdeckte Kopie. Dazu wird das Systemlaufwerk ohne Untereinhängungen noch einmal
    eingebunden. Vorher wird geprüft: dort ist wirklich ein anderes Dateisystem als der Pool, und jede Datei der
    alten Kopie gibt es im Pool. Sonst wird nichts gelöscht."""
    root = cfg["data_dir"]
    flag = os.path.join(cfg["status_dir"], "pool-alt.json")
    if not _old_copy(flag):
        return _result(cfg, False, "Es gibt keine alte Kopie zum Löschen.", now)
    status = gather(cfg, run, now)
    if not status.get("vorhanden") or not os.path.ismount(root) or busy(status):
        return _result(cfg, False, "Der Pool ist gerade nicht bereit, nichts gelöscht.", now)
    parent = _mount_point(os.path.dirname(root))
    relative = os.path.relpath(root, parent)
    temp = os.path.join(cfg["state_dir"], "pool-alt")
    os.makedirs(temp, mode=0o700, exist_ok=True)
    if os.path.ismount(temp):
        return _result(cfg, False, "Ein früherer Löschversuch hängt noch. Starte das NAS neu und versuche es erneut.", now)
    mounted = run(["mount", "--bind", parent, temp], capture_output=True, text=True, timeout=60)
    if getattr(mounted, "returncode", 1) != 0:
        return _result(cfg, False, "Das Systemlaufwerk ließ sich nicht einbinden, nichts gelöscht.", now)
    try:
        old = os.path.join(temp, relative)
        if not os.path.isdir(old) or os.path.islink(old):
            return _result(cfg, False, "Die alte Kopie wurde nicht gefunden, nichts gelöscht.", now)
        if _devof(old) == _devof(root):
            return _result(cfg, False, "Die alte Kopie liegt auf dem Pool selbst. Aus Sicherheitsgründen nichts gelöscht.", now)
        check = run(["rsync", "-rn", "--ignore-existing", "--itemize-changes", old.rstrip("/") + "/", root.rstrip("/") + "/"],
                    capture_output=True, text=True, timeout=3600)
        lines = [l for l in (getattr(check, "stdout", "") or "").splitlines() if l.strip()]
        if getattr(check, "returncode", 1) != 0:
            return _result(cfg, False, "Der Vergleich mit dem Pool ist fehlgeschlagen, nichts gelöscht.", now)
        if lines:
            return _result(cfg, False, "%d Datei(en) der alten Kopie gibt es nicht im Pool. Aus Sicherheitsgründen nichts gelöscht." % len(lines), now)
        freed = data_bytes(old)
        for name in os.listdir(old):
            item = os.path.join(old, name)
            try:
                if os.path.islink(item) or not os.path.isdir(item):
                    os.unlink(item)
                elif _devof(item) == _devof(old):
                    shutil.rmtree(item)
            except OSError:
                return _result(cfg, False, "Das Löschen wurde unterbrochen. Es kann etwas übrig geblieben sein; du kannst es erneut versuchen.", now)
    finally:
        run(["umount", temp], check=False, capture_output=True, timeout=60)
        try:
            os.rmdir(temp)
        except OSError:
            pass
    try:
        os.unlink(flag)
    except OSError:
        pass
    return _result(cfg, True, "Alte Kopie gelöscht (%.1f GB frei geworden)." % (freed / 1e9), now)


def _copy_over(cfg, run, uuid, root):
    """Pool vorübergehend einbinden, Daten kopieren, wieder lösen. Gibt eine Fehlermeldung zurück oder None.
    Bei jedem Fehler bleibt der alte Datenordner unverändert; die Dienste laufen danach wieder."""
    temp = os.path.join(cfg["state_dir"], "pool-neu")
    os.makedirs(temp, exist_ok=True)
    mounted = run(["mount", "-t", "btrfs", "UUID=" + uuid, temp], capture_output=True, text=True, timeout=120)
    if getattr(mounted, "returncode", 1) != 0:
        return "Der neue Pool ließ sich nicht einbinden, die Daten wurden nicht kopiert. Dein Datenordner ist unverändert."
    for name in SERVICES:
        run(["systemctl", "stop", name], check=False, timeout=60)
    try:
        copied = run(["rsync", "-aHAX", "--numeric-ids", root.rstrip("/") + "/", temp + "/"], capture_output=True, text=True, timeout=6 * 3600)
        ok = getattr(copied, "returncode", 1) == 0
    except (OSError, subprocess.SubprocessError):
        ok = False
    run(["umount", temp], check=False, timeout=120)
    for name in reversed(SERVICES):
        if not ok:
            run(["systemctl", "start", name], check=False, timeout=60)
    if not ok:
        return "Das Kopieren ist fehlgeschlagen. Dein Datenordner ist unverändert, der Pool bleibt leer angelegt."
    return None
