"""Schnappschüsse der Freigaben („Zeitreise“). Läuft als root, nie im Webdienst.

Ein Schnappschuss ist ein vollständiger, schreibgeschützter Ordnerbaum unter ``<Datenordner>/.zeitreise``.
Unveränderte Dateien sind harte Verknüpfungen auf den vorigen Schnappschuss und brauchen keinen Platz,
geänderte und neue Dateien werden kopiert. Alle Dateien im Schnappschuss gehören root und sind
schreibgeschützt: auch ein gekaperter Webdienst oder ein Verschlüsselungstrojaner im Netz kann sie nicht
ändern oder löschen.

Die Freigaben selbst werden nur gelesen, und zwar über Dateideskriptoren ohne Verknüpfungen zu folgen,
damit niemand root eine fremde Datei unterschieben kann.
"""
import calendar
import fcntl
import json
import os
import re
import shutil
import stat
import time

from .files import MARKER

DIR = ".zeitreise"
NAME = re.compile(r"^\d{8}-\d{6}$")
KEEP_DEFAULT = {"stuendlich": 24, "taeglich": 14, "woechentlich": 8}
KEEP_LIMITS = {"stuendlich": (0, 72), "taeglich": (0, 90), "woechentlich": (0, 52)}
RESERVE = 1024 ** 3          # so viel Platz bleibt immer frei
BLOCK = 1024 * 1024
HOUR, DAY, WEEK = 3600, 86400, 7 * 86400


class SnapshotError(Exception):
    pass


def snapshot_root(cfg):
    return os.path.join(cfg["data_dir"], DIR)


def make_name(ts):
    return time.strftime("%Y%m%d-%H%M%S", time.gmtime(ts))


def parse_name(name):
    """Zeit (Sekunden seit 1970, UTC) eines Schnappschuss-Namens oder None."""
    if not isinstance(name, str) or not NAME.match(name):
        return None
    try:
        return calendar.timegm(time.strptime(name, "%Y%m%d-%H%M%S"))
    except (ValueError, OverflowError):
        return None


def listing(share_dir):
    """[(Zeit, Name)] aufsteigend."""
    try:
        names = os.listdir(share_dir)
    except OSError:
        return []
    found = [(parse_name(n), n) for n in names if NAME.match(n) and os.path.isdir(os.path.join(share_dir, n))]
    return sorted((t, n) for t, n in found if t is not None)


def behalten(times, now, keep):
    """Welche Schnappschüsse bleiben? Der neueste je Stunde, Tag und Woche, soweit eingestellt."""
    result = set()
    ordered = sorted(times, reverse=True)
    if ordered:
        result.add(ordered[0])
    for window, size, count in (("stuendlich", HOUR, keep["stuendlich"]), ("taeglich", DAY, keep["taeglich"]),
                                ("woechentlich", WEEK, keep["woechentlich"])):
        seen = set()
        for t in ordered:                      # neueste zuerst
            if now - t > count * size:
                continue
            bucket = t // size
            if bucket not in seen:
                seen.add(bucket)
                result.add(t)
    return result


def prune(share_dir, now, keep):
    """Löscht, was nicht mehr gebraucht wird. Gibt die Zahl gelöschter Schnappschüsse zurück."""
    items = listing(share_dir)
    keepers = behalten([t for t, _ in items], now, keep)
    removed = 0
    for t, name in items:
        if t in keepers:
            continue
        shutil.rmtree(os.path.join(share_dir, name), ignore_errors=True)
        try:
            os.unlink(os.path.join(share_dir, name + ".json"))
        except OSError:
            pass
        removed += 1
    for name in os.listdir(share_dir) if os.path.isdir(share_dir) else []:
        if name.startswith(".neu-"):               # Reste eines abgebrochenen Laufs
            shutil.rmtree(os.path.join(share_dir, name), ignore_errors=True)
    return removed


class _Pass:
    """Ein Durchlauf über eine Freigabe: erst zählen (dry), dann kopieren."""

    def __init__(self, previous, target):
        self.previous = previous          # Ordner des vorigen Schnappschusses oder None
        self.target = target              # Zielordner oder None beim Zählen
        self.files = self.bytes = self.copy_bytes = self.copies = 0

    def run(self, fd, rel):
        with os.scandir(fd) as items:
            entries = sorted(item.name for item in items)
        for name in entries:
            if name.startswith("."):
                continue
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except OSError:
                continue
            here = os.path.join(rel, name) if rel else name
            if stat.S_ISDIR(info.st_mode):
                try:
                    child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                except OSError:
                    continue
                try:
                    if self.target:
                        os.mkdir(os.path.join(self.target, here), 0o755)
                    self.run(child, here)
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode):
                self.file(fd, name, here, info)

    def file(self, fd, name, rel, info):
        self.files += 1
        self.bytes += info.st_size
        old = os.path.join(self.previous, rel) if self.previous else None
        same = False
        if old:
            try:
                before = os.lstat(old)
                same = stat.S_ISREG(before.st_mode) and before.st_size == info.st_size \
                    and before.st_mtime_ns == info.st_mtime_ns
            except OSError:
                pass
        if self.target is None:
            if not same:
                self.copy_bytes += info.st_size
                self.copies += 1
            return
        dest = os.path.join(self.target, rel)
        if same:
            try:
                os.link(old, dest)
                return
            except OSError:
                pass
        self.copy(fd, name, dest)

    def copy(self, fd, name, dest):
        try:
            source = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        except OSError:
            return
        with os.fdopen(source, "rb") as src:
            info = os.fstat(src.fileno())
            if not stat.S_ISREG(info.st_mode):
                return
            out = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(out, "wb") as dst:
                shutil.copyfileobj(src, dst, BLOCK)
        os.utime(dest, ns=(info.st_atime_ns, info.st_mtime_ns))
        os.chmod(dest, 0o444)
        self.copies += 1


def _open_share(data_dir, share):
    """Öffnet den Ordner einer Freigabe, ohne einer Verknüpfung zu folgen."""
    if not isinstance(share, str) or not share or share.startswith(".") or "/" in share or "\0" in share:
        raise SnapshotError("Ungültiger Freigabename.")
    root = os.open(data_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        return os.open(share, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root)
    except OSError:
        raise SnapshotError("Die Freigabe „%s“ gibt es nicht." % share) from None
    finally:
        os.close(root)


def create(cfg, share, now):
    """Legt einen Schnappschuss an. Gibt "neu" oder "unveraendert" zurück."""
    parent = os.path.join(snapshot_root(cfg), share)
    os.makedirs(parent, mode=0o755, exist_ok=True)
    os.chmod(parent, 0o755)
    items = listing(parent)
    previous = os.path.join(parent, items[-1][1]) if items else None
    meta = {}
    if previous:
        try:
            with open(previous + ".json", encoding="utf-8") as handle:
                meta = json.load(handle)
        except (OSError, ValueError):
            meta = {}
    fd = _open_share(cfg["data_dir"], share)
    try:
        count = _Pass(previous, None)
        count.run(fd, "")
        if previous and count.copies == 0 and meta.get("dateien") == count.files and meta.get("bytes") == count.bytes:
            return "unveraendert"
        info = os.statvfs(parent)
        if info.f_bavail * info.f_frsize < count.copy_bytes + RESERVE:
            raise SnapshotError("Zu wenig freier Platz für einen Schnappschuss (nötig: %d MB plus Reserve)."
                                % (count.copy_bytes // 1000000 + 1))
        name = make_name(now)
        if os.path.exists(os.path.join(parent, name)):
            return "unveraendert"
        temp = os.path.join(parent, ".neu-" + name)
        shutil.rmtree(temp, ignore_errors=True)
        os.mkdir(temp, 0o755)
        work = _Pass(previous, temp)
        try:
            work.run(fd, "")
            os.chmod(temp, 0o755)
            with open(os.path.join(parent, name + ".json"), "w", encoding="utf-8") as handle:
                json.dump({"zeit": int(now), "dateien": work.files, "bytes": work.bytes,
                           "neu_bytes": count.copy_bytes, "neu_dateien": count.copies}, handle)
            os.rename(temp, os.path.join(parent, name))
        except BaseException:
            shutil.rmtree(temp, ignore_errors=True)
            raise
        return "neu"
    finally:
        os.close(fd)


def read_settings(state_dir):
    """Einstellungen des Administrators, geprüft. Alles Unbekannte wird verworfen."""
    try:
        with open(os.path.join(state_dir, "zeitreise.json"), encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    shares = raw.get("freigaben")
    shares = [s for s in shares if isinstance(s, str) and s and not s.startswith(".") and "/" not in s
              and "\0" not in s and len(s) <= 64][:64] if isinstance(shares, list) else []
    keep = dict(KEEP_DEFAULT)
    given = raw.get("aufbewahrung") if isinstance(raw.get("aufbewahrung"), dict) else {}
    for key, (low, high) in KEEP_LIMITS.items():
        value = given.get(key, keep[key])
        if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
            keep[key] = value
    return {"aktiv": raw.get("aktiv") is True, "freigaben": shares, "aufbewahrung": keep}


def run(cfg, now=time.time):
    """root: legt Schnappschüsse an und räumt auf. Gibt eine kurze Meldung zurück."""
    data = cfg["data_dir"]
    if not os.path.isfile(os.path.join(data, MARKER)):
        return "Datenträger nicht verfügbar."
    root = snapshot_root(cfg)
    os.makedirs(root, mode=0o755, exist_ok=True)
    os.chmod(root, 0o755)
    lock = os.open(os.path.join(root, ".sperre"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return "Es läuft schon ein Lauf."
        settings = read_settings(cfg["state_dir"])
        stamp = int(now())
        results = {}
        if settings["aktiv"]:
            for share in settings["freigaben"]:
                try:
                    results[share] = {"zustand": create(cfg, share, stamp)}
                except (SnapshotError, OSError) as error:
                    results[share] = {"zustand": "fehler", "meldung": str(error)[:200]}
        for share in os.listdir(root):                   # auch abgeschaltete Freigaben altern aus
            folder = os.path.join(root, share)
            if not share.startswith(".") and os.path.isdir(folder) and not os.path.islink(folder):
                prune(folder, stamp, settings["aufbewahrung"])
        os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
        path = os.path.join(cfg["status_dir"], "zeitreise.json")
        with open(path + ".neu", "w", encoding="utf-8") as handle:
            json.dump({"zeit": stamp, "aktiv": settings["aktiv"], "ergebnisse": results}, handle, ensure_ascii=False)
        os.chmod(path + ".neu", 0o644)
        os.replace(path + ".neu", path)
        failed = [s for s, r in results.items() if r["zustand"] == "fehler"]
        return "%d Freigabe(n) bearbeitet%s." % (len(results), ", Fehler bei: " + ", ".join(failed) if failed else "")
    finally:
        os.close(lock)
