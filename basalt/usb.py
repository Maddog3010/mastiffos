"""USB-Datenträger: erkennen, nur lesend einbinden (root-Dienst), durchsuchen und Dateien auf das NAS importieren.

Der Webdienst bittet nur darum. Der root-Dienst (bin/basalt-usb) nimmt feste Wörter an, prüft den Gerätenamen
gegen lsblk und bindet nur lesend, ohne Programme und ohne Gerätedateien ein. Importiert wird mit
Zwischendatei, Prüfsumme und Gegenprüfung. Auf dem Stick wird nie etwas verändert.
"""
import hashlib
import json
import os
import re
import secrets
import stat
import subprocess
import threading
import time

from .files import CHUNK, RESERVE, FileError, _printable

FRESH_SECONDS = 120
DEVICE = re.compile(r"^(sd[a-z]{1,2}[0-9]{0,2}|mmcblk[0-9]{1,2}(p[0-9]{1,2})?)$")
REQUEST_WORDS = ("einbinden", "loesen", "auswerfen")
HIDDEN = {"System Volume Information", "$RECYCLE.BIN", "lost+found", "Thumbs.db"}
MEDIA = re.compile(r"\.(jpe?g|png|gif|webp|heic|heif|tiff?|dng|cr2|cr3|nef|arw|raf|orf|rw2|mp4|mov|m4v|avi|mkv|3gp)$", re.I)


def _lsblk(run=subprocess.run):
    try:
        result = run(["lsblk", "-J", "-b", "-o", "NAME,SIZE,FSTYPE,LABEL,MODEL,TRAN,RM,HOTPLUG,TYPE,MOUNTPOINT,PKNAME"],
                     capture_output=True, text=True, timeout=10)
        data = json.loads(result.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return data.get("blockdevices") if isinstance(data.get("blockdevices"), list) else None


def _flat(nodes, parent=None):
    for node in nodes or []:
        if isinstance(node, dict):
            yield node, parent
            yield from _flat(node.get("children"), node)


def _removable(node, parent):
    def flag(value):
        return value in (True, 1, "1")
    for item in (node, parent or {}):
        if item.get("tran") == "usb" or flag(item.get("rm")) or flag(item.get("hotplug")):
            return True
    return False


def devices(cfg, run=subprocess.run):
    """Liste der USB-Partitionen: {name, bezeichnung, groesse, format, eingebunden}. None, wenn lsblk fehlt."""
    nodes = _lsblk(run)
    if nodes is None:
        return None
    base = cfg["usb_dir"]
    result = []
    for node, parent in _flat(nodes):
        name = node.get("name")
        if not isinstance(name, str) or not DEVICE.match(name) or not _removable(node, parent):
            continue
        has_children = bool(node.get("children"))
        if node.get("type") == "disk" and (has_children or not node.get("fstype")):
            continue                              # nur Partitionen oder Datenträger ohne Partitionstabelle
        mounted = os.path.ismount(os.path.join(base, name))
        title = node.get("label") or (parent or {}).get("model") or node.get("model") or name
        result.append({"name": name, "bezeichnung": str(title).strip()[:60], "groesse": _int(node.get("size")),
                       "format": node.get("fstype") or None, "eingebunden": mounted,
                       "modell": str((parent or node).get("model") or "").strip()[:60] or None})
    return result


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ---------- root: Einbinden und Lösen ----------
def _run_ok(run, args):
    try:
        return run(args, capture_output=True, text=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def apply(cfg, run=subprocess.run, now=time.time, uid_of=None):
    """root: liest die Anfrage ("einbinden sdb1", "loesen sdb1", "auswerfen sdb") und führt sie aus."""
    folder_path = os.path.join(cfg["state_dir"], "usb-auftrag")
    try:
        folder = os.open(folder_path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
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
    parts = raw.decode("ascii", "replace").split()
    if now() - info.st_mtime > FRESH_SECONDS or len(parts) != 2 or parts[0] not in REQUEST_WORDS or not DEVICE.match(parts[1]):
        return _result(cfg, now, "?", False, "Ungültiger Auftrag.")
    word, name = parts
    known = {d["name"]: d for d in (devices(cfg, run) or [])}
    if name not in known and not (word == "auswerfen" and any(n.startswith(name) for n in known)):
        return _result(cfg, now, word, False, "Das ist kein USB-Datenträger.")
    mount_point = os.path.join(cfg["usb_dir"], name)
    if word == "einbinden":
        if os.path.ismount(mount_point):
            return _result(cfg, now, word, True, "Schon eingebunden.")
        os.makedirs(cfg["usb_dir"], mode=0o755, exist_ok=True)
        os.makedirs(mount_point, mode=0o755, exist_ok=True)
        ok = _run_ok(run, ["mount"] + _mount_options(known[name].get("format"), cfg, uid_of) + ["/dev/" + name, mount_point])
        if not ok:
            try:
                os.rmdir(mount_point)
            except OSError:
                pass
        return _result(cfg, now, word, ok, "Eingebunden (nur lesend)." if ok else "Einbinden ging nicht. Dateisystem unbekannt oder beschädigt?")
    targets = [name] if word == "loesen" else [n for n in known if n.startswith(name)]
    ok = True
    for target in targets:
        point = os.path.join(cfg["usb_dir"], target)
        if os.path.ismount(point):
            ok = _run_ok(run, ["umount", point]) and ok
        if ok:
            try:
                os.rmdir(point)
            except OSError:
                pass
    if word == "auswerfen" and ok:
        _run_ok(run, ["udisksctl", "power-off", "-b", "/dev/" + name])        # falls vorhanden; sonst reicht das Lösen
    return _result(cfg, now, word, ok, "Kann jetzt abgezogen werden." if ok else "Wird noch benutzt. Import beenden und erneut versuchen.")


def _mount_options(fstype, cfg, uid_of):
    import pwd
    try:
        user = (uid_of or pwd.getpwnam)(cfg.get("dienst_benutzer", "basalt"))
        uid, gid = user.pw_uid, user.pw_gid
    except KeyError:
        uid = gid = 0
    base = "ro,nosuid,nodev,noexec"
    if fstype in ("vfat", "exfat", "ntfs", "ntfs3", "msdos"):
        extra = ",uid=%d,gid=%d,umask=0222" % (uid, gid)
        if fstype == "ntfs":
            return ["-t", "ntfs3", "-o", base + extra]
        return ["-t", fstype, "-o", base + extra]
    if fstype in ("ext2", "ext3", "ext4"):
        return ["-t", fstype, "-o", base + ",noload" if fstype != "ext2" else base]
    return ["-o", base]


def _result(cfg, now, word, ok, text):
    os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
    path = os.path.join(cfg["status_dir"], "usb.json")
    with open(path + ".neu", "w", encoding="utf-8") as handle:
        json.dump({"zeit": int(now()), "aktion": word, "ok": ok, "text": text}, handle, ensure_ascii=False)
    os.chmod(path + ".neu", 0o644)
    os.replace(path + ".neu", path)
    return text


# ---------- Webdienst ----------
def _printable_name(name):
    return _printable(name) and "\0" not in name and "/" not in name and name not in ("", ".", "..")


class Usb:
    def __init__(self, cfg, store, run=subprocess.run):
        self.cfg, self.store, self.run = cfg, store, run
        self.base = cfg["usb_dir"]
        self.folder = os.path.join(cfg["state_dir"], "usb-auftrag")
        self.status_file = os.path.join(cfg["status_dir"], "usb.json")
        self._lock = threading.Lock()
        self.job = None

    # ---- Anfragen an den root-Dienst ----
    def request(self, word, name):
        if word not in REQUEST_WORDS or not isinstance(name, str) or not DEVICE.match(name):
            raise FileError("Ungültige Angabe.")
        if word != "einbinden" and self.job and self.job["zustand"] == "laeuft":
            raise FileError("Gerade läuft ein Import.", 409)
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(self.folder, "aktion"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write("%s %s\n" % (word, name))

    def overview(self):
        found = devices(self.cfg, self.run)
        try:
            with open(self.status_file, encoding="utf-8") as handle:
                last = json.load(handle)
        except (OSError, ValueError):
            last = None
        return {"erkennung": found is not None, "geraete": found or [], "letzte_aktion": last, "import": self.progress()}

    # ---- Durchsuchen ----
    def _resolve(self, name, rel):
        if not isinstance(name, str) or not DEVICE.match(name):
            raise FileError("Nicht gefunden.", 404)
        root = os.path.join(self.base, name)
        if not os.path.ismount(root):
            raise FileError("Der Datenträger ist nicht eingebunden.", 409)
        path = root
        parts = [p for p in str(rel).split("/") if p]
        for part in parts:
            if not _printable_name(part) or part in HIDDEN:
                raise FileError("Ungültiger Pfad.")
            path = os.path.join(path, part)
            try:
                info = os.lstat(path)
            except OSError:
                raise FileError("Nicht gefunden.", 404) from None
            if stat.S_ISLNK(info.st_mode):
                raise FileError("Verknüpfungen werden nicht geöffnet.", 403)
        return path, parts

    def browse(self, name, rel, target_rel=None):
        """target_rel: Zielordner auf dem NAS; Dateien, die dort mit gleicher Größe liegen, sind „schon da“."""
        path, parts = self._resolve(name, rel)
        target = None
        if target_rel is not None:
            try:
                target = os.path.join(self.store._directory(target_rel), *parts)
            except FileError:
                target = None
        if not os.path.isdir(path):
            raise FileError("Das ist kein Ordner.")
        entries = []
        try:
            with os.scandir(path) as items:
                for item in items:
                    if item.name.startswith(".") or item.name in HIDDEN or not _printable_name(item.name) or item.is_symlink():
                        continue
                    try:
                        info = item.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    folder = stat.S_ISDIR(info.st_mode)
                    if not folder and not stat.S_ISREG(info.st_mode):
                        continue
                    there = None
                    if target is not None and not folder:
                        candidate = os.path.join(target, item.name)
                        there = os.path.isfile(candidate) and not os.path.islink(candidate) and os.path.getsize(candidate) == info.st_size
                    entries.append({"name": item.name, "ordner": folder, "groesse": None if folder else info.st_size,
                                    "zeit": int(info.st_mtime), "medien": bool(not folder and MEDIA.search(item.name)),
                                    "vorhanden": there})
        except PermissionError:
            raise FileError("Keine Berechtigung für diesen Ordner.", 403) from None
        entries.sort(key=lambda e: (not e["ordner"], e["name"].casefold()))
        return {"eintraege": entries[:5000], "gekuerzt": len(entries) > 5000}

    # ---- Import ----
    def progress(self):
        with self._lock:
            return dict(self.job, fehler=list(self.job["fehler"])) if self.job else None

    def start_import(self, name, rels, target_rel, only_new=True, only_media=False):
        if not isinstance(rels, list) or not rels or len(rels) > 2000 or not all(isinstance(r, str) and r.strip("/") for r in rels):
            raise FileError("Bitte Dateien oder Ordner wählen.")
        target = self.store._directory(target_rel)
        sources = [self._resolve(name, r)[0] for r in rels]
        files, total = [], 0
        for source in sources:
            for path, relative in self._walk(source):
                size = os.lstat(path).st_size
                if only_media and not MEDIA.search(path):
                    continue
                files.append((path, relative, size))
                total += size
                if len(files) > 50000:
                    raise FileError("Das sind zu viele Dateien für einmal.", 413)
        if not files:
            raise FileError("Es gibt nichts zu importieren.")
        with self._lock:
            if self.job and self.job["zustand"] == "laeuft":
                raise FileError("Es läuft schon ein Import.", 409)
            self.job = {"zustand": "laeuft", "gesamt_dateien": len(files), "gesamt_bytes": total, "fertig_dateien": 0,
                        "fertig_bytes": 0, "uebersprungen": 0, "fehler": [], "abbruch": False, "ziel": target_rel.strip("/"), "start": int(time.time())}
        threading.Thread(target=self._run, args=(files, target, only_new), daemon=True).start()
        return len(files), total

    def cancel(self):
        with self._lock:
            if not self.job or self.job["zustand"] != "laeuft":
                raise FileError("Es läuft kein Import.", 409)
            self.job["abbruch"] = True

    @staticmethod
    def _walk(source):
        base = os.path.basename(source)
        if os.path.isfile(source):
            yield source, base
            return
        stack = [(source, base)]
        while stack:
            path, relative = stack.pop()
            try:
                with os.scandir(path) as items:
                    for item in sorted(items, key=lambda i: i.name, reverse=True):
                        if item.name.startswith(".") or item.name in HIDDEN or not _printable_name(item.name) or item.is_symlink():
                            continue
                        child = relative + "/" + item.name
                        if item.is_dir(follow_symlinks=False):
                            stack.append((item.path, child))
                        elif item.is_file(follow_symlinks=False):
                            yield item.path, child
            except OSError:
                continue

    def _run(self, files, target, only_new):
        try:
            for path, relative, size in files:
                if self.job["abbruch"]:
                    break
                dest_dir = os.path.join(target, *relative.split("/")[:-1])
                dest = os.path.join(dest_dir, relative.split("/")[-1])
                try:
                    if only_new and os.path.isfile(dest) and os.path.getsize(dest) == size:
                        self._tick(skipped=1, size=size)
                        continue
                    if size > self.store.free_bytes() - RESERVE:
                        raise FileError("Nicht genug freier Speicher.")
                    os.makedirs(dest_dir, mode=0o770, exist_ok=True)
                    self._copy(path, dest_dir, relative.split("/")[-1])
                    self._tick(size=size)
                except (OSError, FileError) as error:
                    self._tick(error="%s: %s" % (relative, getattr(error, "message", None) or error.strerror or "Fehler"), size=size)
            with self._lock:
                self.job["zustand"] = "abgebrochen" if self.job["abbruch"] else "fertig" if not self.job["fehler"] else "mit_fehlern"
        except Exception as error:                      # der Import darf nie hängen bleiben
            with self._lock:
                self.job["zustand"] = "fehler"
                self.job["fehler"].append(str(error)[:200])

    def _tick(self, skipped=0, error=None, size=0):
        with self._lock:
            self.job["fertig_dateien"] += 1
            self.job["fertig_bytes"] += size
            self.job["uebersprungen"] += skipped
            if error and len(self.job["fehler"]) < 20:
                self.job["fehler"].append(error)

    def _copy(self, source, folder, name):
        """Kopiert mit Prüfsumme in eine Zwischendatei, prüft sie nach dem Schreiben und benennt sie um. Überschreibt nie."""
        temp = os.path.join(folder, ".upload-" + secrets.token_hex(8))
        digest = hashlib.sha256()
        try:
            with open(source, "rb") as src, open(temp, "xb") as dst:
                while True:
                    block = src.read(CHUNK)
                    if not block:
                        break
                    digest.update(block)
                    dst.write(block)
                dst.flush()
                os.fsync(dst.fileno())
            check = hashlib.sha256()
            with open(temp, "rb") as handle:
                for block in iter(lambda: handle.read(CHUNK), b""):
                    check.update(block)
            if check.digest() != digest.digest():
                raise FileError("Die Kopie stimmt nicht mit dem Original überein.")
            os.chmod(temp, 0o660)
            with self.store._lock:
                final = os.path.join(folder, self.store._free_name(folder, name))
                os.rename(temp, final)
            try:
                st = os.stat(source)
                os.utime(final, (st.st_atime, st.st_mtime))      # Aufnahmezeit bleibt erhalten
            except OSError:
                pass
        finally:
            if os.path.lexists(temp):
                os.unlink(temp)
