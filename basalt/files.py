"""Alle Zugriffe auf den Datenordner laufen über diese Klasse."""
import json
import os
import re
import secrets
import shutil
import stat
import threading
import time
import zipfile

MARKER = ".basalt-daten"
TRASH = ".papierkorb"
NET_TRASH = ".papierkorb-netz"     # je Freigabe, von Samba gefüllt
CHUNK = 256 * 1024
FORBIDDEN = '<>:"/\\|?*'
RESERVE = 200 * 1024 * 1024      # so viel bleibt beim Hochladen mindestens frei


class FileError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _printable(name):
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def check_new_name(name):
    if not isinstance(name, str) or not name or not _printable(name):
        raise FileError("Der Name fehlt oder ist ungültig.")
    if name.startswith(".") or name.endswith((".", " ")) or name.startswith(" "):
        raise FileError("Der Name darf nicht mit Punkt oder Leerzeichen beginnen oder enden.")
    if any(c in FORBIDDEN or ord(c) < 32 or ord(c) == 127 for c in name):
        raise FileError("Diese Zeichen sind nicht erlaubt: " + FORBIDDEN)
    if len(name.encode("utf-8")) > 240:
        raise FileError("Der Name ist zu lang.")
    return name


def clean_upload_name(name):
    name = "".join("_" if c in FORBIDDEN or ord(c) < 32 or ord(c) == 127 else c for c in str(name))
    name = name.strip(" .")
    while len(name.encode("utf-8", "replace")) > 240:
        stem, ext = os.path.splitext(name)
        if not stem:
            name = name[:-1]
        else:
            name = stem[:-1] + ext
    return check_new_name(name)


class Store:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        self._lock = threading.Lock()
        self._active_parts = set()
        self.actor = threading.local()         # wer gerade handelt (für das Kontingent); der Server setzt name
        self._owned = (0, {})

    # ---- Grundlagen -------------------------------------------------
    def available(self):
        """Falsch, wenn z. B. die Festplatte nicht eingebunden ist."""
        return os.path.isfile(os.path.join(self.root, MARKER))

    def resolve(self, rel):
        """Relativer Pfad -> echter Pfad. Keine Ausbrüche, keine Verknüpfungen."""
        if not self.available():
            raise FileError("Der Datenträger ist nicht verfügbar.", 503)
        if not isinstance(rel, str) or "\0" in rel or not _printable(rel):
            raise FileError("Ungültiger Pfad.")
        path = self.root
        for part in [p for p in rel.split("/") if p != ""]:
            if part.startswith("."):
                raise FileError("Ungültiger Pfad.")
            path = os.path.join(path, part)
            try:
                info = os.lstat(path)
            except OSError:
                raise FileError("Nicht gefunden.", 404) from None
            if stat.S_ISLNK(info.st_mode):
                raise FileError("Verknüpfungen werden nicht geöffnet.", 403)
        return path

    def _directory(self, rel):
        path = self.resolve(rel)
        if not os.path.isdir(path):
            raise FileError("Das ist kein Ordner.")
        return path

    @staticmethod
    def _entry(name, info):
        folder = stat.S_ISDIR(info.st_mode)
        return {"name": name, "ordner": folder,
                "groesse": None if folder else info.st_size, "zeit": int(info.st_mtime)}

    def listdir(self, rel):
        path = self._directory(rel)
        entries = []
        try:
            with os.scandir(path) as items:
                for item in items:
                    if item.name.startswith(".") or not _printable(item.name) or item.is_symlink():
                        continue
                    try:
                        entries.append(self._entry(item.name, item.stat(follow_symlinks=False)))
                    except OSError:
                        continue
        except PermissionError:
            raise FileError("Keine Berechtigung für diesen Ordner.", 403) from None
        entries.sort(key=lambda e: (not e["ordner"], e["name"].casefold()))
        return entries

    def mkdir(self, rel, name):
        target = os.path.join(self._directory(rel), check_new_name(name))
        try:
            os.mkdir(target, 0o770)
        except FileExistsError:
            raise FileError("Der Name ist schon vergeben.", 409) from None
        except OSError as error:
            raise FileError("Ordner konnte nicht angelegt werden: %s" % error.strerror) from None

    def rename(self, rel, name):
        source = self.resolve(rel)
        if source == self.root:
            raise FileError("Der Hauptordner kann nicht umbenannt werden.")
        target = os.path.join(os.path.dirname(source), check_new_name(name))
        with self._lock:
            if os.path.lexists(target):
                raise FileError("Der Name ist schon vergeben.", 409)
            try:
                os.rename(source, target)
            except OSError as error:
                raise FileError("Umbenennen fehlgeschlagen: %s" % error.strerror) from None

    @staticmethod
    def _free_name(folder, name):
        stem, ext = os.path.splitext(name)
        candidate, number = name, 1
        while os.path.lexists(os.path.join(folder, candidate)):
            number += 1
            candidate = "%s (%d)%s" % (stem, number, ext)
        return candidate

    QUOTA_TTL = 30

    def limit_of(self, share):
        """Speichergrenze einer Freigabe in Bytes (0 = keine). Der Server setzt hier eine Funktion ein."""
        return 0

    def limits_changed(self):
        with self._lock:
            self._used = {}

    def share_bytes(self, share, fresh=False):
        """Belegter Platz einer Freigabe (ohne Papierkorb und Zwischendateien), kurz zwischengespeichert."""
        now = time.time()
        with self._lock:
            used = self.__dict__.setdefault("_used", {})
            known = used.get(share)
            if known and not fresh and now - known[0] < self.QUOTA_TTL:
                return known[1]
        total = 0
        base = os.path.join(self.root, share)
        for folder, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in names:
                if name.startswith(".upload-"):
                    continue
                try:
                    total += os.lstat(os.path.join(folder, name)).st_size
                except OSError:
                    pass
        with self._lock:
            self.__dict__.setdefault("_used", {})[share] = (now, total)
        return total

    OWNER_ATTR = "user.mastiff.von"

    def user_limit(self, name):
        """Kontingent eines Benutzers in Bytes (0 = keins). Der Server setzt hier eine Funktion ein."""
        return 0

    def tag(self, path):
        """Merkt sich, wer eine Datei angelegt hat (Dateiattribut). Ohne Unterstützung des Dateisystems bleibt es beim Besitzer."""
        who = getattr(self.actor, "name", None)
        if who and hasattr(os, "setxattr"):
            try:
                os.setxattr(path, self.OWNER_ATTR, who.encode(), follow_symlinks=False)
            except OSError:
                pass

    def owned_bytes(self, fresh=False):
        """{Benutzer: Bytes} über alle Freigaben. Besitzer = Dateiattribut, sonst das Linux-Konto. Kurz zwischengespeichert."""
        now = time.time()
        with self._lock:
            stamp, known = self._owned
            if known and not fresh and now - stamp < self.QUOTA_TTL:
                return dict(known)
        import pwd
        names, totals = {}, {}
        for share in sorted(os.listdir(self.root)) if os.path.isdir(self.root) else []:
            base = os.path.join(self.root, share)
            if share.startswith(".") or not os.path.isdir(base) or os.path.islink(base):
                continue
            for folder, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if not d.startswith(".")]
                for name in files:
                    if name.startswith(".upload-"):
                        continue
                    path = os.path.join(folder, name)
                    try:
                        info = os.lstat(path)
                    except OSError:
                        continue
                    who = None
                    if hasattr(os, "getxattr"):
                        try:
                            who = os.getxattr(path, self.OWNER_ATTR, follow_symlinks=False).decode()
                        except OSError:
                            who = None
                    if not who:
                        if info.st_uid not in names:
                            try:
                                names[info.st_uid] = pwd.getpwuid(info.st_uid).pw_name
                            except KeyError:
                                names[info.st_uid] = None
                        who = names[info.st_uid]
                    if who:
                        totals[who] = totals.get(who, 0) + info.st_size
        with self._lock:
            self._owned = (now, totals)
        return dict(totals)

    def user_bytes(self, name):
        return self.owned_bytes().get(name, 0)

    def quota_check(self, rel, extra):
        """Passt „extra“ Bytes noch in die Freigabe, in die rel zeigt?"""
        share = rel.strip("/").split("/")[0] if rel else ""
        limit = self.limit_of(share) if share else 0
        if limit and self.share_bytes(share) + max(0, extra) > limit:
            raise FileError("Die Freigabe „%s“ hat ihre Speichergrenze erreicht." % share, 507)
        who = getattr(self.actor, "name", None)
        mine = self.user_limit(who) if who else 0
        if mine and self.user_bytes(who) + max(0, extra) > mine:
            raise FileError("Dein Speicherkontingent ist aufgebraucht.", 507)

    def quota_add(self, rel, extra):
        share = rel.strip("/").split("/")[0] if rel else ""
        who = getattr(self.actor, "name", None)
        with self._lock:
            if who and self._owned[0]:
                stamp, known = self._owned
                self._owned = (stamp, dict(known, **{who: known.get(who, 0) + max(0, extra)}))
            known = self.__dict__.setdefault("_used", {}).get(share)
            if known:
                self._used[share] = (known[0], known[1] + max(0, extra))

    def free_bytes(self):
        info = os.statvfs(self.root)
        return info.f_bavail * info.f_frsize

    PART_RE = re.compile(r"^[0-9a-f]{8,40}$")
    PART_STALE = 7 * 86400

    def _part_path(self, folder, ident):
        if not self.PART_RE.match(ident or ""):
            raise FileError("Ungültige Übertragungs-Kennung.")
        return os.path.join(folder, ".teil-" + ident)

    def conflicts(self, rels, target_rel):
        """Namen aus rels, die im Zielordner schon vorkommen (außer dem Eintrag selbst)."""
        folder = self._directory(target_rel)
        result = []
        for rel in rels:
            name = rel.rsplit("/", 1)[-1]
            if os.path.lexists(os.path.join(folder, name)) and os.path.join(folder, name) != self.resolve(rel):
                result.append(name)
        return result

    def stamp(self, rel):
        """Kennzahl, die sich ändert, wenn im Ordner etwas hinzukommt, wegfällt oder umbenannt wird."""
        try:
            return str(os.stat(self._directory(rel)).st_mtime_ns)
        except OSError:
            return "0"

    def part_size(self, rel, ident):
        """Wie viele Bytes einer angefangenen Übertragung schon da sind (0 = nichts)."""
        part = self._part_path(self._directory(rel), ident)
        try:
            return os.stat(part).st_size
        except OSError:
            return 0

    def save_part(self, rel, name, ident, offset, total, stream, length):
        """Ein Stück einer großen Datei anhängen. Das erste Stück (offset 0) beginnt neu, jedes weitere muss genau
        an der bisherigen Größe anschließen. Mit dem letzten Stück wird die Datei unter freiem Namen abgelegt."""
        folder = self._directory(rel)
        name = clean_upload_name(name)
        part = self._part_path(folder, ident)
        if total <= 0 or offset < 0 or length < 0 or offset + length > total:
            raise FileError("Ungültige Angaben zur Übertragung.")
        with self._lock:
            if ident in self._active_parts:
                raise FileError("Diese Übertragung läuft schon.", 409)
            self._active_parts.add(ident)
        try:
            have = self.part_size(rel, ident)
            if offset == 0:
                if total > self.free_bytes() - RESERVE:
                    raise FileError("Nicht genug freier Speicher.", 507)
                self.quota_check(rel, total)
                have = 0
                self._clean_parts(folder)
            elif have != offset:
                raise FileError("Die Übertragung passt nicht mehr (schon %d Bytes da)." % have, 409)
            flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if offset == 0 else 0)
            try:
                fd = os.open(part, flags, 0o660)
                with os.fdopen(fd, "r+b" if offset else "wb") as handle:
                    handle.seek(offset)
                    left = length
                    while left:
                        block = stream.read(min(CHUNK, left))
                        if not block:
                            raise FileError("Die Übertragung wurde abgebrochen.")
                        handle.write(block)
                        left -= len(block)
                    handle.flush()
                    os.fsync(handle.fileno())
                size = os.stat(part).st_size
                if size == total:
                    with self._lock:
                        final = self._free_name(folder, name)
                        os.rename(part, os.path.join(folder, final))
                    self.tag(os.path.join(folder, final))
                    self.quota_add(rel, total)
                    return {"fertig": True, "name": final, "groesse": total}
                return {"fertig": False, "groesse": size}
            except PermissionError:
                raise FileError("Keine Schreibrechte in diesem Ordner.", 403) from None
            except OSError as error:
                raise FileError("Speichern fehlgeschlagen: %s" % error.strerror, 500) from None
        finally:
            with self._lock:
                self._active_parts.discard(ident)

    def _clean_parts(self, folder):
        """Räumt angefangene Übertragungen weg, die seit einer Woche nicht weitergingen."""
        now = time.time()
        try:
            for item in os.scandir(folder):
                if item.name.startswith(".teil-") and now - item.stat().st_mtime > self.PART_STALE:
                    os.unlink(item.path)
        except OSError:
            pass

    def save_upload(self, rel, name, stream, length):
        """Erst in eine Zwischendatei schreiben, dann umbenennen. Überschreibt nie."""
        folder = self._directory(rel)
        name = clean_upload_name(name)
        if length > self.free_bytes() - RESERVE:
            raise FileError("Nicht genug freier Speicher.", 507)
        self.quota_check(rel, length)
        temp = os.path.join(folder, ".upload-" + secrets.token_hex(8))
        try:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o660)
            with os.fdopen(fd, "wb") as handle:
                left = length
                while left:
                    block = stream.read(min(CHUNK, left))
                    if not block:
                        raise FileError("Die Übertragung wurde abgebrochen.")
                    handle.write(block)
                    left -= len(block)
                handle.flush()
                os.fsync(handle.fileno())
            with self._lock:
                final = self._free_name(folder, name)
                os.rename(temp, os.path.join(folder, final))
            self.tag(os.path.join(folder, final))
            self.quota_add(rel, length)
            return final
        except PermissionError:
            raise FileError("Keine Schreibrechte in diesem Ordner.", 403) from None
        except OSError as error:
            raise FileError("Speichern fehlgeschlagen: %s" % error.strerror, 500) from None
        finally:
            if os.path.lexists(temp):
                os.unlink(temp)

    # ---- Papierkorb -------------------------------------------------
    def _trash_dir(self):
        self.resolve("")
        path = os.path.join(self.root, TRASH)
        os.makedirs(path, mode=0o770, exist_ok=True)
        return path

    def trash(self, rel):
        source = self.resolve(rel)
        if source == self.root:
            raise FileError("Der Hauptordner kann nicht gelöscht werden.")
        ident = "%d-%s" % (time.time(), secrets.token_hex(4))
        box = os.path.join(self._trash_dir(), ident)
        os.mkdir(box, 0o770)
        meta = {"pfad": os.path.relpath(source, self.root), "zeit": int(time.time())}
        try:
            with open(os.path.join(box, "info.json"), "w", encoding="utf-8") as handle:
                json.dump(meta, handle)
            os.rename(source, os.path.join(box, "inhalt"))
        except OSError as error:
            shutil.rmtree(box, ignore_errors=True)
            raise FileError("Löschen fehlgeschlagen: %s" % error.strerror) from None
        return ident

    # ---- Verschieben, Kopieren, ZIP -----------------------------------
    MAX_COPY_ITEMS = 20000

    def _inside(self, folder, source):
        """Liegt folder in source (oder ist es source selbst)?"""
        return folder == source or folder.startswith(source.rstrip("/") + "/")

    def move(self, rel, target_rel):
        """Verschiebt in einen anderen Ordner. Bei gleichem Namen kommt ein Zusatz an den Namen. Gibt den neuen Pfad zurück."""
        source = self.resolve(rel)
        if source == self.root or len([p for p in rel.split("/") if p]) < 1:
            raise FileError("Der Hauptordner kann nicht verschoben werden.")
        folder = self._directory(target_rel)
        if self._inside(folder, source):
            raise FileError("Ein Ordner lässt sich nicht in sich selbst verschieben.")
        with self._lock:
            if os.path.dirname(source) == folder:
                return os.path.relpath(source, self.root)       # schon dort
            name = self._free_name(folder, os.path.basename(source))
            try:
                os.rename(source, os.path.join(folder, name))
            except OSError as error:
                raise FileError("Verschieben fehlgeschlagen: %s" % error.strerror) from None
        return os.path.relpath(os.path.join(folder, name), self.root)

    def _walk_copy(self, source):
        """Zählt Einträge und Bytes, die ein Kopieren bräuchte (ohne Verknüpfungen und versteckte Dateien)."""
        count, total = 0, 0
        stack = [source]
        while stack:
            path = stack.pop()
            info = os.lstat(path)
            if stat.S_ISLNK(info.st_mode):
                continue
            count += 1
            if count > self.MAX_COPY_ITEMS:
                raise FileError("Das sind zu viele Dateien für einmal Kopieren.", 413)
            if stat.S_ISDIR(info.st_mode):
                with os.scandir(path) as items:
                    stack.extend(os.path.join(path, i.name) for i in items if not i.name.startswith("."))
            elif stat.S_ISREG(info.st_mode):
                total += info.st_size
        return count, total

    def copy(self, rel, target_rel, progress=None, cancelled=None):
        """Kopiert in einen Ordner (auch in denselben: dann mit Zusatz im Namen). Gibt den neuen Pfad zurück.
        Mit „progress“ (Aufruf mit Bytes) und „cancelled“ (liefert True bei Abbruch) läuft das lange Kopieren
        außerhalb der Sperre, damit andere Zugriffe nicht warten."""
        source = self.resolve(rel)
        if source == self.root:
            raise FileError("Der Hauptordner kann nicht kopiert werden.")
        folder = self._directory(target_rel)
        if os.path.isdir(source) and self._inside(folder, source):
            raise FileError("Ein Ordner lässt sich nicht in sich selbst kopieren.")
        count, total = self._walk_copy(source)
        if total > self.free_bytes() - RESERVE:
            raise FileError("Nicht genug freier Speicher.", 507)
        self.quota_check(target_rel, total)
        slow = progress is not None or cancelled is not None
        with self._lock:
            name = self._free_name(folder, os.path.basename(source))
            target = os.path.join(folder, name)
            if slow:                                   # Namen belegen, danach ohne Sperre kopieren
                if os.path.isdir(source):
                    os.mkdir(target, 0o770)
                else:
                    open(target, "xb").close()
            else:
                try:
                    self._copy_tree(source, target)
                except OSError as error:
                    shutil.rmtree(target, ignore_errors=True) if os.path.isdir(target) else None
                    raise FileError("Kopieren fehlgeschlagen: %s" % (error.strerror or "Fehler")) from None
        if slow:
            try:
                self._copy_tree(source, target, progress, cancelled, reserved=True)
            except FileError:
                self._discard(target)
                raise
            except OSError as error:
                self._discard(target)
                raise FileError("Kopieren fehlgeschlagen: %s" % (error.strerror or "Fehler")) from None
        return os.path.relpath(target, self.root)

    @staticmethod
    def _discard(target):
        if os.path.isdir(target) and not os.path.islink(target):
            shutil.rmtree(target, ignore_errors=True)
        else:
            try:
                os.remove(target)
            except OSError:
                pass

    def _copy_tree(self, source, target, progress=None, cancelled=None, reserved=False):
        info = os.lstat(source)
        if stat.S_ISDIR(info.st_mode):
            if not reserved:
                os.mkdir(target, 0o770)
            with os.scandir(source) as items:
                for item in sorted(items, key=lambda i: i.name):
                    if item.name.startswith(".") or item.is_symlink():
                        continue
                    self._copy_tree(os.path.join(source, item.name), os.path.join(target, item.name), progress, cancelled)
        elif stat.S_ISREG(info.st_mode):
            fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as src, open(target, "wb" if reserved else "xb") as dst:
                if progress is None and cancelled is None:
                    shutil.copyfileobj(src, dst, CHUNK)
                else:
                    while True:
                        if cancelled and cancelled():
                            raise FileError("Abgebrochen.", 499)
                        block = src.read(CHUNK)
                        if not block:
                            break
                        dst.write(block)
                        if progress:
                            progress(len(block))
            os.chmod(target, 0o660)

    def zip_make(self, rels, folder_rel, progress=None, cancelled=None):
        """Packt die Pfade als ZIP-Datei in den Ordner (ohne Komprimierung). Gibt den neuen Pfad zurück.
        Geschrieben wird erst in eine versteckte Datei, dann umbenannt; bei Abbruch bleibt nichts liegen."""
        folder = self._directory(folder_rel)
        sources = []
        for rel in rels:
            path = self.resolve(rel)
            if path == self.root:
                raise FileError("Der Hauptordner lässt sich nicht packen.")
            sources.append(path)
        count = total = 0
        for path in sources:
            c, b = self._walk_copy(path)
            count += c
            total += b
        if total > self.free_bytes() - RESERVE:
            raise FileError("Nicht genug freier Speicher.", 507)
        base_name = os.path.basename(sources[0]) if len(sources) == 1 else "Archiv"
        temp = os.path.join(folder, ".zip-%d-%d.tmp" % (os.getpid(), int(time.time() * 1000)))
        try:
            with zipfile.ZipFile(temp, "w", zipfile.ZIP_STORED, allowZip64=True) as archive:
                for path in sources:
                    base = os.path.dirname(path)
                    stack = [path]
                    while stack:
                        current = stack.pop()
                        info = os.lstat(current)
                        if stat.S_ISLNK(info.st_mode):
                            continue
                        arcname = os.path.relpath(current, base)
                        if stat.S_ISDIR(info.st_mode):
                            archive.writestr(arcname + "/", b"")
                            with os.scandir(current) as items:
                                stack.extend(sorted((os.path.join(current, i.name) for i in items if not i.name.startswith(".")), reverse=True))
                        elif stat.S_ISREG(info.st_mode):
                            try:
                                src = open(current, "rb")
                            except PermissionError:
                                continue
                            with src, archive.open(zipfile.ZipInfo.from_file(current, arcname), "w", force_zip64=True) as dst:
                                while True:
                                    if cancelled and cancelled():
                                        raise FileError("Abgebrochen.", 499)
                                    block = src.read(CHUNK)
                                    if not block:
                                        break
                                    dst.write(block)
                                    if progress:
                                        progress(len(block))
            with self._lock:
                name = self._free_name(folder, base_name + ".zip")
                target = os.path.join(folder, name)
                os.replace(temp, target)
            os.chmod(target, 0o660)
        except BaseException as error:
            try:
                os.remove(temp)
            except OSError:
                pass
            if isinstance(error, OSError):
                raise FileError("Packen fehlgeschlagen: %s" % (error.strerror or "Fehler")) from None
            raise
        return os.path.relpath(target, self.root)

    def zip_to(self, rels, out):
        """Schreibt die Pfade als ZIP (ohne Komprimierung, schont den Prozessor) in einen Strom. Ohne Verknüpfungen."""
        sources = []
        for rel in rels:
            path = self.resolve(rel)
            if path == self.root:
                raise FileError("Der Hauptordner lässt sich nicht als ZIP laden.")
            sources.append(path)
        count = 0
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as archive:
            for path in sources:
                base = os.path.dirname(path)
                stack = [path]
                while stack:
                    current = stack.pop()
                    info = os.lstat(current)
                    if stat.S_ISLNK(info.st_mode):
                        continue
                    arcname = os.path.relpath(current, base)
                    if stat.S_ISDIR(info.st_mode):
                        archive.writestr(arcname + "/", b"")
                        with os.scandir(current) as items:
                            stack.extend(sorted((os.path.join(current, i.name) for i in items if not i.name.startswith(".")), reverse=True))
                    elif stat.S_ISREG(info.st_mode):
                        count += 1
                        if count > 50000:
                            raise FileError("Das sind zu viele Dateien für ein ZIP.", 413)
                        try:
                            archive.write(current, arcname)
                        except PermissionError:
                            continue

    def trash_list(self):
        result = []
        folder = self._trash_dir()
        for ident in os.listdir(folder):
            try:
                with open(os.path.join(folder, ident, "info.json"), encoding="utf-8") as handle:
                    meta = json.load(handle)
                info = os.lstat(os.path.join(folder, ident, "inhalt"))
            except (OSError, ValueError):
                continue
            result.append({"id": ident, "pfad": meta["pfad"], "zeit": meta["zeit"],
                           "ordner": stat.S_ISDIR(info.st_mode)})
        result.sort(key=lambda e: e["zeit"], reverse=True)
        return result

    def restore(self, ident):
        entry = next((e for e in self.trash_list() if e["id"] == ident), None)
        if not entry:
            raise FileError("Nicht im Papierkorb.", 404)
        parts = entry["pfad"].split("/")
        if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
            raise FileError("Ungültiger Eintrag.")
        folder = self.root
        for part in parts[:-1]:            # fehlende Ordner wieder anlegen
            folder = os.path.join(folder, part)
            if os.path.islink(folder):
                raise FileError("Wiederherstellen nicht möglich.", 403)
            if not os.path.isdir(folder):
                if os.path.exists(folder):
                    raise FileError("Wiederherstellen nicht möglich: Eine Datei ist im Weg.", 409)
                os.mkdir(folder, 0o770)
        box = os.path.join(self._trash_dir(), ident)
        with self._lock:
            name = self._free_name(folder, parts[-1])
            os.rename(os.path.join(box, "inhalt"), os.path.join(folder, name))
        shutil.rmtree(box, ignore_errors=True)
        return os.path.relpath(os.path.join(folder, name), self.root)

    def empty_trash(self):
        folder = self._trash_dir()
        failed = 0
        for ident in os.listdir(folder):
            try:
                shutil.rmtree(os.path.join(folder, ident))
            except OSError:
                failed += 1
        if failed:
            raise FileError("%d Einträge konnten nicht gelöscht werden." % failed, 500)

    # ---- Netzwerk-Papierkorb ----------------------------------------
    def _net_base(self, share):
        """Pfad des Netzwerk-Papierkorbs einer Freigabe oder None."""
        if not share or "/" in share:
            raise FileError("Ungültiger Pfad.")
        base = os.path.join(self.resolve(share), NET_TRASH)
        return base if os.path.isdir(base) and not os.path.islink(base) else None

    def net_trash(self, shares, limit=500):
        """(Einträge, gekürzt, Bytes) aller über das Netzwerk gelöschten Dateien."""
        entries, total, cut, count = [], 0, False, 0
        for share in shares:
            try:
                base = self._net_base(share)
            except FileError:
                continue
            stack = [""] if base else []
            while stack and not cut:
                rel = stack.pop()
                try:
                    with os.scandir(os.path.join(base, rel)) as items:
                        for item in items:
                            if item.is_symlink() or not _printable(item.name):
                                continue
                            child = rel + "/" + item.name if rel else item.name
                            info = item.stat(follow_symlinks=False)
                            if stat.S_ISDIR(info.st_mode):
                                stack.append(child)
                                continue
                            count += 1
                            cut = count > 100000
                            total += info.st_size
                            # Samba setzt beim Löschen die Zugriffszeit
                            entries.append({"freigabe": share, "pfad": child, "groesse": info.st_size,
                                            "zeit": int(info.st_atime)})
                except OSError:
                    continue
        entries.sort(key=lambda e: e["zeit"], reverse=True)
        return entries[:limit], cut or len(entries) > limit, total

    def net_restore(self, share, rel):
        base = self._net_base(share)
        parts = rel.split("/")
        if not base or "\0" in rel or not _printable(rel) or any(p in ("", ".", "..") for p in parts):
            raise FileError("Nicht im Papierkorb.", 404)
        source = base
        for part in parts:
            source = os.path.join(source, part)
            if os.path.islink(source):
                raise FileError("Wiederherstellen nicht möglich.", 403)
        if not os.path.isfile(source):
            raise FileError("Nicht im Papierkorb.", 404)
        folder = os.path.dirname(base)
        for part in parts[:-1]:
            folder = os.path.join(folder, part)
            if os.path.islink(folder) or (os.path.exists(folder) and not os.path.isdir(folder)):
                raise FileError("Wiederherstellen nicht möglich.", 409)
            if not os.path.isdir(folder):
                os.mkdir(folder, 0o770)
        try:
            with self._lock:
                name = self._free_name(folder, parts[-1])
                os.rename(source, os.path.join(folder, name))
        except OSError as error:
            raise FileError("Wiederherstellen fehlgeschlagen: %s" % error.strerror, 500) from None
        parent = os.path.dirname(source)
        while parent != base:                   # leere Ordner im Papierkorb aufräumen
            try:
                os.rmdir(parent)
            except OSError:
                break
            parent = os.path.dirname(parent)
        return "/".join([share] + parts[:-1] + [name])

    def empty_net_trash(self, shares):
        failed = 0
        for share in shares:
            try:
                base = self._net_base(share)
                if base:
                    shutil.rmtree(base)
            except (OSError, FileError):
                failed += 1
        if failed:
            raise FileError("Nicht alles ließ sich löschen.", 500)

    # ---- Suchen und zählen ------------------------------------------
    def _walk(self, starts=("",)):
        """Liefert (relativer Pfad, stat) aller sichtbaren Dateien und Ordner."""
        stack = list(starts)
        while stack:
            rel = stack.pop()
            try:
                with os.scandir(os.path.join(self.root, rel)) as items:
                    for item in items:
                        if item.name.startswith(".") or not _printable(item.name) or item.is_symlink():
                            continue
                        child = rel + "/" + item.name if rel else item.name
                        try:
                            info = item.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        yield child, info
                        if stat.S_ISDIR(info.st_mode):
                            stack.append(child)
            except OSError:
                continue

    def search(self, query, limit=100, seconds=8, roots=None):
        """roots: nur diese Hauptordner durchsuchen (None = alles)."""
        self.resolve("")
        if roots is not None:
            roots = [r for r in roots if os.path.isdir(os.path.join(self.root, r))
                     and not os.path.islink(os.path.join(self.root, r))]
        query = query.casefold().strip()
        hits, deadline = [], time.monotonic() + seconds
        if not query:
            return hits, False
        for rel, info in self._walk(("",) if roots is None else roots):
            if query in rel.rsplit("/", 1)[-1].casefold():
                entry = self._entry(rel.rsplit("/", 1)[-1], info)
                entry["pfad"] = rel
                hits.append(entry)
            if len(hits) >= limit or time.monotonic() > deadline:
                return hits, True
        return hits, False

    def scan(self, recent=6, limit=200000):
        """Größe je Hauptordner und zuletzt geänderte Dateien."""
        if not self.available():
            return {"ordner": {}, "neu": [], "unvollstaendig": False}
        sizes = {e["name"]: 0 for e in self.listdir("") if e["ordner"]}
        newest, count = [], 0
        for rel, info in self._walk():
            count += 1
            if count > limit:
                break
            if stat.S_ISREG(info.st_mode):
                top = rel.split("/", 1)[0]
                if top in sizes:
                    sizes[top] += info.st_size
                newest.append((info.st_mtime, rel, info.st_size))
                if len(newest) > 500:
                    newest = sorted(newest, reverse=True)[:recent]
        newest = sorted(newest, reverse=True)[:recent]
        return {"ordner": sizes, "unvollstaendig": count > limit,
                "neu": [{"pfad": r, "groesse": s, "zeit": int(t)} for t, r, s in newest]}
