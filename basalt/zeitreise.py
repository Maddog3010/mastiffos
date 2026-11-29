"""Zeitreise im Webdienst: Schnappschüsse ansehen und Dateien zurückholen.

Der Webdienst darf Schnappschüsse nur lesen (sie gehören root). Zurückgeholt wird immer als Kopie in
die Freigabe: Vorhandenes wird nie überschrieben. Weicht eine vorhandene Datei ab, bekommt die
zurückgeholte Datei einen eigenen Namen mit dem Zeitpunkt.
"""
import json
import os
import secrets
import stat
import time

from . import schnappschuss as snap
from .files import CHUNK, RESERVE, FileError

MAX_ENTRIES = 5000
DIFF_LIMIT = 50000
RESTORE_LIMIT = 100000
STALE_SECONDS = 3 * 3600


def _load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _printable(name):
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


class Zeitreise:
    def __init__(self, cfg, store):
        self.cfg = cfg
        self.store = store
        self.root = snap.snapshot_root(cfg)
        self.state_dir = cfg["state_dir"]
        self.status_file = os.path.join(cfg["status_dir"], "zeitreise.json")
        self.folder = os.path.join(cfg["state_dir"], "zeitreise-auftrag")

    # ---- Einstellungen ------------------------------------------------
    def shares_available(self):
        if not self.store.available():
            return []
        return [e["name"] for e in self.store.listdir("") if e["ordner"]]

    def settings(self):
        return snap.read_settings(self.state_dir)

    def save_settings(self, data):
        current = self.settings()
        if "aktiv" in data:
            if not isinstance(data["aktiv"], bool):
                raise FileError("Ungültige Anfrage.")
            current["aktiv"] = data["aktiv"]
        if "freigaben" in data:
            shares = data["freigaben"]
            known = self.shares_available()
            if not isinstance(shares, list) or any(not isinstance(s, str) or s not in known for s in shares):
                raise FileError("Unbekannte Freigabe.")
            current["freigaben"] = sorted(set(shares))
        if "aufbewahrung" in data:
            given = data["aufbewahrung"]
            if not isinstance(given, dict):
                raise FileError("Ungültige Anfrage.")
            for key, (low, high) in snap.KEEP_LIMITS.items():
                if key in given:
                    value = given[key]
                    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                        raise FileError("Die Aufbewahrung muss zwischen %d und %d liegen." % (low, high))
                    current["aufbewahrung"][key] = value
        if current["aktiv"] and not current["freigaben"]:
            raise FileError("Wähle mindestens eine Freigabe.")
        path = os.path.join(self.state_dir, "zeitreise.json")
        tmp = path + ".neu"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(current, handle)
        os.replace(tmp, path)
        return current

    def request_now(self):
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(self.folder, "aktion"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write("jetzt\n")

    # ---- Übersicht -----------------------------------------------------
    def _share_dir(self, share):
        if not isinstance(share, str) or not share or share.startswith(".") or "/" in share or "\0" in share:
            raise FileError("Nicht gefunden.", 404)
        path = os.path.join(self.root, share)
        try:
            info = os.lstat(path)
        except OSError:
            raise FileError("Für diese Freigabe gibt es noch keine Schnappschüsse.", 404) from None
        if not stat.S_ISDIR(info.st_mode):
            raise FileError("Nicht gefunden.", 404)
        return path

    def points(self, share):
        """Schnappschüsse einer Freigabe, neueste zuerst."""
        base = self._share_dir(share)
        result = []
        for ts, name in reversed(snap.listing(base)[-500:]):
            meta = _load(os.path.join(base, name + ".json"))
            result.append({"id": name, "zeit": ts, "dateien": meta.get("dateien"), "bytes": meta.get("bytes"),
                           "neu_bytes": meta.get("neu_bytes")})
        return result

    def overview(self, now=time.time, sizes=True):
        status = _load(self.status_file)
        settings = self.settings()
        shares = []
        for name in self.shares_available():
            try:
                items = snap.listing(self._share_dir(name))
            except FileError:
                items = []
            result = (status.get("ergebnisse") or {}).get(name) or {}
            shares.append({"name": name, "an": name in settings["freigaben"], "anzahl": len(items),
                           "letzter": items[-1][0] if items else None,
                           "ergebnis": result.get("zustand"), "meldung": result.get("meldung")})
        age = now() - status.get("zeit", 0) if status else None
        return {"einstellungen": settings, "freigaben": shares, "lauf": status.get("zeit") if status else None,
                "veraltet": settings["aktiv"] and (age is None or age > STALE_SECONDS),
                "platz_bytes": self.used_bytes() if sizes else None}

    def used_bytes(self, now=time.monotonic):
        """Summe der Größe aller Schnappschüsse. Harte Verknüpfungen zählen nur einmal.
        Das Zählen dauert bei vielen Dateien, deshalb wird das Ergebnis 10 Minuten behalten."""
        cached = getattr(self, "_used", None)
        if cached and now() - cached[0] < 600:
            return cached[1]
        total = self._count_used()
        self._used = (now(), total)
        return total

    def _count_used(self):
        seen, total = set(), 0
        try:
            shares = os.listdir(self.root)
        except OSError:
            return 0
        for share in shares:
            base = os.path.join(self.root, share)
            if share.startswith(".") or not os.path.isdir(base):
                continue
            stack = [base]
            while stack:
                folder = stack.pop()
                try:
                    with os.scandir(folder) as items:
                        for item in items:
                            if item.is_dir(follow_symlinks=False):
                                stack.append(item.path)
                            elif item.is_file(follow_symlinks=False):
                                info = item.stat(follow_symlinks=False)
                                key = (info.st_dev, info.st_ino)
                                if key not in seen:
                                    seen.add(key)
                                    total += info.st_blocks * 512
                except OSError:
                    continue
        return total

    # ---- Ansehen --------------------------------------------------------
    def _resolve(self, share, point, rel):
        base = self._share_dir(share)
        if not snap.NAME.match(point or "") or not os.path.isdir(os.path.join(base, point)):
            raise FileError("Diesen Zeitpunkt gibt es nicht.", 404)
        path = os.path.join(base, point)
        parts = []
        if not isinstance(rel, str) or "\0" in rel or not _printable(rel):
            raise FileError("Ungültiger Pfad.")
        for part in [p for p in rel.split("/") if p]:
            if part.startswith("."):
                raise FileError("Ungültiger Pfad.")
            parts.append(part)
            path = os.path.join(path, part)
            try:
                info = os.lstat(path)
            except OSError:
                raise FileError("Nicht gefunden.", 404) from None
            if stat.S_ISLNK(info.st_mode):
                raise FileError("Verknüpfungen werden nicht geöffnet.", 403)
        return path, parts

    def _live(self, share, parts):
        """Pfad in der Freigabe (ohne Prüfung, ob es ihn gibt) und lstat oder None."""
        path = os.path.join(self.store.root, share, *parts)
        try:
            return path, os.lstat(path)
        except OSError:
            return path, None

    def browse(self, share, point, rel):
        path, parts = self._resolve(share, point, rel)
        if not os.path.isdir(path):
            raise FileError("Das ist kein Ordner.")
        entries = []
        with os.scandir(path) as items:
            for item in items:
                if item.name.startswith(".") or not _printable(item.name) or item.is_symlink():
                    continue
                try:
                    info = item.stat(follow_symlinks=False)
                except OSError:
                    continue
                folder = stat.S_ISDIR(info.st_mode)
                _, live = self._live(share, parts + [item.name])
                if live is None:
                    state = "geloescht"
                elif folder:
                    state = "gleich" if stat.S_ISDIR(live.st_mode) else "geaendert"
                elif not stat.S_ISREG(live.st_mode) or live.st_size != info.st_size \
                        or int(live.st_mtime) != int(info.st_mtime):
                    state = "geaendert"
                else:
                    state = "gleich"
                entries.append({"name": item.name, "ordner": folder, "groesse": None if folder else info.st_size,
                                "zeit": int(info.st_mtime), "status": state})
                if len(entries) >= MAX_ENTRIES:
                    break
        entries.sort(key=lambda e: (not e["ordner"], e["name"].casefold()))
        return {"eintraege": entries, "gekuerzt": len(entries) >= MAX_ENTRIES}

    def file_path(self, share, point, rel):
        path, _ = self._resolve(share, point, rel)
        if not os.path.isfile(path):
            raise FileError("Nur Dateien können geöffnet werden.")
        return path

    def differences(self, share, point):
        """Wie viel ist seit dem Zeitpunkt anders? Zählt höchstens DIFF_LIMIT Einträge."""
        base, _ = self._resolve(share, point, "")
        deleted = changed = count = 0
        stack = [("", base)]
        while stack:
            rel, folder = stack.pop()
            try:
                with os.scandir(folder) as items:
                    for item in items:
                        if item.name.startswith(".") or item.is_symlink():
                            continue
                        count += 1
                        if count > DIFF_LIMIT:
                            return {"geloescht": deleted, "geaendert": changed, "unvollstaendig": True}
                        child = rel + "/" + item.name if rel else item.name
                        _, live = self._live(share, [p for p in child.split("/")])
                        if item.is_dir(follow_symlinks=False):
                            if live is None:
                                deleted += 1
                            else:
                                stack.append((child, item.path))
                        elif live is None:
                            deleted += 1
                        else:
                            info = item.stat(follow_symlinks=False)
                            if not stat.S_ISREG(live.st_mode) or live.st_size != info.st_size \
                                    or int(live.st_mtime) != int(info.st_mtime):
                                changed += 1
            except OSError:
                continue
        return {"geloescht": deleted, "geaendert": changed, "unvollstaendig": False}

    # ---- Zurückholen -----------------------------------------------------
    def restore(self, share, point, rel):
        """Holt eine Datei oder einen Ordner zurück. Gibt Zahlen für die Rückmeldung zurück."""
        path, parts = self._resolve(share, point, rel)
        if not parts:
            raise FileError("Bitte eine Datei oder einen Ordner wählen.")
        if not self.store.available():
            raise FileError("Der Datenträger ist nicht verfügbar.", 503)
        share_path = os.path.join(self.store.root, share)
        if not os.path.isdir(share_path) or os.path.islink(share_path):
            raise FileError("Die Freigabe gibt es nicht mehr.", 404)
        stamp = time.strftime("%Y-%m-%d %H-%M", time.localtime(snap.parse_name(point)))
        result = {"dateien": 0, "bytes": 0, "gleich": 0, "kopien": 0}
        work = []
        self._collect(path, parts, work, share_path)
        need = sum(size for _, _, size in work)
        if need > self.store.free_bytes() - RESERVE:
            raise FileError("Nicht genug freier Speicher (nötig: %d MB)." % (need // 1000000 + 1), 507)
        for source, target_parts, size in work:
            self._copy(share_path, source, target_parts, stamp, result)
        return result

    def _collect(self, path, parts, work, share_path):
        info = os.lstat(path)
        if stat.S_ISREG(info.st_mode):
            work.append((path, parts, info.st_size))
        elif stat.S_ISDIR(info.st_mode):
            stack = [(path, parts)]
            while stack:
                folder, here = stack.pop()
                with os.scandir(folder) as items:
                    for item in items:
                        if item.name.startswith(".") or item.is_symlink():
                            continue
                        if len(work) > RESTORE_LIMIT:
                            raise FileError("Zu viele Dateien auf einmal. Bitte einen kleineren Ordner wählen.")
                        if item.is_dir(follow_symlinks=False):
                            stack.append((item.path, here + [item.name]))
                        elif item.is_file(follow_symlinks=False):
                            work.append((item.path, here + [item.name], item.stat(follow_symlinks=False).st_size))
            if not work:
                self._make_dirs(share_path, parts)         # leerer Ordner: nur anlegen

    def _make_dirs(self, base, parts):
        path = base
        for part in parts:
            path = os.path.join(path, part)
            try:
                os.mkdir(path, 0o770)
            except FileExistsError:
                if os.path.islink(path) or not os.path.isdir(path):
                    raise FileError("Am Zielort liegt eine Datei mit dem Namen des Ordners.", 409) from None
            except PermissionError:
                raise FileError("Keine Schreibrechte im Zielordner.", 403) from None

    def _copy(self, share_path, source, parts, stamp, result):
        folder_parts, name = parts[:-1], parts[-1]
        self._make_dirs(share_path, folder_parts)
        folder = os.path.join(share_path, *folder_parts) if folder_parts else share_path
        target = os.path.join(folder, name)
        before = os.lstat(source)
        try:
            live = os.lstat(target)
        except OSError:
            live = None
        if live is not None:
            if stat.S_ISREG(live.st_mode) and live.st_size == before.st_size \
                    and int(live.st_mtime) == int(before.st_mtime):
                result["gleich"] += 1
                return
            stem, ext = os.path.splitext(name)
            number, candidate = 0, "%s (Zeitreise %s)%s" % (stem, stamp, ext)
            while os.path.lexists(os.path.join(folder, candidate)):
                number += 1
                candidate = "%s (Zeitreise %s, %d)%s" % (stem, stamp, number + 1, ext)
            target = os.path.join(folder, candidate)
            result["kopien"] += 1
        temp = os.path.join(folder, ".zeitreise-" + secrets.token_hex(6))
        try:
            fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as src:
                out = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o660)
                with os.fdopen(out, "wb") as dst:
                    while True:
                        block = src.read(CHUNK)
                        if not block:
                            break
                        dst.write(block)
                    dst.flush()
                    os.fsync(dst.fileno())
            os.utime(temp, ns=(before.st_atime_ns, before.st_mtime_ns))
            os.rename(temp, target)
        except PermissionError:
            raise FileError("Keine Schreibrechte im Zielordner.", 403) from None
        except OSError as error:
            raise FileError("Zurückholen fehlgeschlagen: %s" % error.strerror, 500) from None
        finally:
            if os.path.lexists(temp):
                os.unlink(temp)
        result["dateien"] += 1
        result["bytes"] += before.st_size
