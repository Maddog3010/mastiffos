"""Fotoverwaltung: sieht einen Ordner des NAS als Mediathek an. Die Originale bleiben unverändert.

Index, Favoriten und Alben liegen im Statusordner, Vorschaubilder ebenfalls (nur mit Pillow, sonst Original).
EXIF wird für JPEG selbst gelesen (ohne Fremdpaket). Der Standort wird nur als „vorhanden“ gemeldet.
"""
import hashlib
import json
import os
import re
import stat
import struct
import threading
import time
from datetime import datetime

from .files import CHUNK, FileError

PHOTO = re.compile(r"\.(jpe?g|png|gif|webp|heic|heif|tiff?|dng|cr2|cr3|nef|arw|raf|orf|rw2|bmp)$", re.I)
VIDEO = re.compile(r"\.(mp4|mov|m4v|avi|mkv|3gp|webm)$", re.I)
STALE = 600
LIMIT = 200000
EXIF_TAGS = {0x010F: "hersteller", 0x0110: "modell", 0x0112: "ausrichtung", 0xA002: "breite", 0xA003: "hoehe",
             0x9003: "aufgenommen", 0x829A: "belichtung", 0x829D: "blende", 0x8827: "iso", 0x920A: "brennweite",
             0xA434: "objektiv"}
TYPES = {1: (1, "B"), 2: (1, "s"), 3: (2, "H"), 4: (4, "I"), 5: (8, "RR"), 7: (1, "B"), 9: (4, "i"), 10: (8, "rr")}


def read_exif(path):
    """Liest die wichtigsten EXIF-Felder eines JPEG. Gibt {} zurück, wenn es keine gibt oder die Datei defekt ist."""
    try:
        with open(path, "rb") as handle:
            if handle.read(2) != b"\xff\xd8":
                return {}
            while True:
                marker = handle.read(4)
                if len(marker) < 4 or marker[0] != 0xFF:
                    return {}
                length = struct.unpack(">H", marker[2:])[0]
                if marker[1] == 0xE1:
                    block = handle.read(length - 2)
                    if block.startswith(b"Exif\0\0"):
                        return _tiff(block[6:])
                elif marker[1] in (0xDA, 0xD9):
                    return {}
                else:
                    handle.seek(length - 2, 1)
    except (OSError, struct.error, ValueError):
        return {}


def _tiff(data):
    order = {b"II": "<", b"MM": ">"}.get(data[:2])
    if not order:
        return {}
    result = {}

    def value(kind, count, offset_field, at):
        size, code = TYPES.get(kind, (1, "B"))
        total = size * count
        if code in ("RR", "rr"):
            total = 8 * count
        start = at if total <= 4 else struct.unpack(order + "I", offset_field)[0]
        if total > 4:
            raw = data[start:start + total]
        else:
            raw = data[at:at + total]
        if kind == 2:
            return raw.split(b"\0")[0].decode("latin-1").strip()
        if code in ("RR", "rr"):
            num, den = struct.unpack(order + ("II" if code == "RR" else "ii"), raw[:8])
            return num / den if den else None
        return struct.unpack(order + code * count, raw[:size * count])[0]

    def walk(offset, depth=0):
        count = struct.unpack(order + "H", data[offset:offset + 2])[0]
        for i in range(min(count, 200)):
            at = offset + 2 + 12 * i
            tag, kind, n = struct.unpack(order + "HHI", data[at:at + 8])
            field = data[at + 8:at + 12]
            if tag == 0x8769 and depth < 2:
                walk(struct.unpack(order + "I", field)[0], depth + 1)
            elif tag == 0x8825:
                result["standort"] = True
            elif tag in EXIF_TAGS and n < 1000:
                try:
                    result[EXIF_TAGS[tag]] = value(kind, n, field, at + 8)
                except (struct.error, IndexError, UnicodeDecodeError):
                    pass

    try:
        walk(struct.unpack(order + "I", data[4:8])[0])
    except (struct.error, IndexError):
        pass
    return result


def taken(exif, mtime):
    text = exif.get("aufgenommen")
    if isinstance(text, str):
        try:
            return int(datetime.strptime(text, "%Y:%m:%d %H:%M:%S").timestamp())
        except ValueError:
            pass
    return int(mtime)


class Fotos:
    def __init__(self, cfg, store):
        self.cfg, self.store = cfg, store
        self.file = os.path.join(cfg["state_dir"], "fotos.json")
        self.index_file = os.path.join(cfg["state_dir"], "fotos-index.json")
        self.thumbs = os.path.join(cfg["state_dir"], "fotos-vorschau")
        self._lock = threading.Lock()
        self._scanning = False

    # ---- Einstellungen, Favoriten, Alben ----
    def _load(self):
        try:
            with open(self.file, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("ordner", "Fotos")
        data.setdefault("favoriten", [])
        data.setdefault("alben", {})
        return data

    def _save(self, data):
        os.makedirs(self.cfg["state_dir"], exist_ok=True)
        with open(self.file + ".neu", "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        os.replace(self.file + ".neu", self.file)

    def settings(self):
        return {"ordner": self._load()["ordner"], "pillow": self.has_pillow()}

    def set_folder(self, rel):
        rel = (rel or "").strip("/")
        self.store._directory(rel)
        data = self._load()
        data["ordner"] = rel
        self._save(data)
        self.scan()

    def favorite(self, rel, on):
        self._known(rel)
        data = self._load()
        favs = [f for f in data["favoriten"] if f != rel]
        if on:
            favs.append(rel)
        data["favoriten"] = favs
        self._save(data)

    def album(self, name, rels=None, remove=False, delete=False):
        name = (name or "").strip()
        if not name or len(name) > 60 or "\0" in name or not name.isprintable():
            raise FileError("Bitte einen Albumnamen angeben.")
        data = self._load()
        albums = data["alben"]
        if delete:
            albums.pop(name, None)
        else:
            for rel in rels or []:
                self._known(rel)
            current = [r for r in albums.get(name, []) if r not in (rels or [])] if remove else \
                list(dict.fromkeys(albums.get(name, []) + list(rels or [])))
            albums[name] = current
            if len(albums) > 500:
                raise FileError("Zu viele Alben.")
        self._save(data)

    # ---- Index ----
    def _index(self):
        try:
            with open(self.index_file, encoding="utf-8") as handle:
                data = json.load(handle)
            if isinstance(data, dict) and isinstance(data.get("eintraege"), list):
                return data
        except (OSError, ValueError):
            pass
        return None

    def scan(self):
        """Durchsucht den Foto-Ordner. Verändert nichts, liest nur Dateiköpfe (EXIF)."""
        with self._lock:
            if self._scanning:
                return
            self._scanning = True
        try:
            root_rel = self._load()["ordner"]
            try:
                root = self.store._directory(root_rel)
            except FileError:
                self._write_index(root_rel, [], "Der Foto-Ordner „%s“ existiert nicht." % root_rel)
                return
            old = {e["pfad"]: e for e in (self._index() or {}).get("eintraege", [])}
            entries, stack = [], [root]
            while stack and len(entries) < LIMIT:
                folder = stack.pop()
                try:
                    items = list(os.scandir(folder))
                except OSError:
                    continue
                for item in items:
                    if item.name.startswith(".") or item.is_symlink():
                        continue
                    if item.is_dir(follow_symlinks=False):
                        if not item.name.startswith("@") and item.name != ".zeitreise":
                            stack.append(item.path)
                        continue
                    video = bool(VIDEO.search(item.name))
                    if not (video or PHOTO.search(item.name)):
                        continue
                    try:
                        info = item.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    rel = os.path.relpath(item.path, self.store.root).replace(os.sep, "/")
                    prev = old.get(rel)
                    if prev and prev["groesse"] == info.st_size and prev["zeit"] == int(info.st_mtime):
                        entries.append(prev)
                        continue
                    exif = read_exif(item.path) if re.search(r"\.jpe?g$", item.name, re.I) else {}
                    entries.append({"pfad": rel, "name": item.name, "video": video, "groesse": info.st_size,
                                    "zeit": int(info.st_mtime), "datum": taken(exif, info.st_mtime),
                                    "kamera": (" ".join(x for x in (exif.get("hersteller"), exif.get("modell")) if x) or None)})
            self._write_index(root_rel, entries, None)
        finally:
            self._scanning = False

    def _write_index(self, root_rel, entries, problem):
        os.makedirs(self.cfg["state_dir"], exist_ok=True)
        with open(self.index_file + ".neu", "w", encoding="utf-8") as handle:
            json.dump({"ordner": root_rel, "stand": int(time.time()), "problem": problem, "eintraege": entries}, handle)
        os.replace(self.index_file + ".neu", self.index_file)

    def _ensure(self):
        index = self._index()
        wanted = self._load()["ordner"]
        if not index or index.get("ordner") != wanted or time.time() - index.get("stand", 0) > STALE:
            self.scan()
            index = self._index()
        return index or {"eintraege": [], "stand": 0, "problem": None}

    def _known(self, rel):
        if not any(e["pfad"] == rel for e in self._ensure()["eintraege"]):
            raise FileError("Nicht gefunden.", 404)

    # ---- Ansichten ----
    def listing(self, view="monat", kind="alle", query="", album="", visible=lambda rel: True):
        index = self._ensure()
        data = self._load()
        favs = set(data["favoriten"])
        wanted = set(data["alben"].get(album, [])) if album else None
        text = (query or "").casefold().strip()
        rows = []
        for e in index["eintraege"]:
            if not visible(e["pfad"]):
                continue
            if kind == "fotos" and e["video"] or kind == "videos" and not e["video"] or kind == "favoriten" and e["pfad"] not in favs:
                continue
            if wanted is not None and e["pfad"] not in wanted:
                continue
            if text and text not in e["name"].casefold() and text not in e["pfad"].casefold() \
                    and text not in (e.get("kamera") or "").casefold():
                continue
            rows.append(dict(e, favorit=e["pfad"] in favs))
        rows.sort(key=lambda e: e["datum"], reverse=True)
        fmt = {"tag": "%Y-%m-%d", "jahr": "%Y"}.get(view, "%Y-%m")
        groups, order = {}, []
        for e in rows[:5000]:
            key = datetime.fromtimestamp(e["datum"]).strftime(fmt)
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(e)
        return {"gruppen": [{"schluessel": k, "eintraege": groups[k]} for k in order], "anzahl": len(rows),
                "gekuerzt": len(rows) > 5000, "stand": index.get("stand"), "problem": index.get("problem"),
                "ordner": data["ordner"], "pillow": self.has_pillow(),
                "alben": [{"name": n, "anzahl": len(v)} for n, v in sorted(data["alben"].items())]}

    def detail(self, rel):
        self._known(rel)
        path = self.store.resolve(rel)
        info = os.lstat(path)
        exif = read_exif(path) if re.search(r"\.jpe?g$", rel, re.I) else {}
        entry = next(e for e in self._ensure()["eintraege"] if e["pfad"] == rel)
        data = self._load()
        return {"pfad": rel, "name": entry["name"], "groesse": info.st_size, "geaendert": int(info.st_mtime),
                "aufgenommen": entry["datum"], "video": entry["video"], "exif": exif,
                "favorit": rel in data["favoriten"], "alben": [n for n, v in data["alben"].items() if rel in v]}

    def duplicates(self, visible=lambda rel: True):
        """Gleiche Größe und gleicher SHA-256 = gleiche Datei. Nichts wird gelöscht."""
        by_size = {}
        for e in self._ensure()["eintraege"]:
            if visible(e["pfad"]):
                by_size.setdefault(e["groesse"], []).append(e["pfad"])
        groups = []
        for size, rels in by_size.items():
            if len(rels) < 2 or size == 0:
                continue
            by_hash = {}
            for rel in rels:
                digest = hashlib.sha256()
                try:
                    with open(self.store.resolve(rel), "rb") as handle:
                        for block in iter(lambda: handle.read(CHUNK), b""):
                            digest.update(block)
                except (OSError, FileError):
                    continue
                by_hash.setdefault(digest.hexdigest(), []).append(rel)
            groups.extend({"groesse": size, "pfade": sorted(v)} for v in by_hash.values() if len(v) > 1)
        groups.sort(key=lambda g: -g["groesse"] * len(g["pfade"]))
        return {"gruppen": groups[:200], "ueberfluessig_bytes": sum(g["groesse"] * (len(g["pfade"]) - 1) for g in groups)}

    # ---- Vorschaubilder ----
    @staticmethod
    def has_pillow():
        try:
            import PIL.Image  # noqa: F401
            return True
        except ImportError:
            return False

    def thumbnail(self, rel):
        """Pfad zu einem kleinen JPEG im Cache oder None, wenn Pillow fehlt oder das Bild nicht lesbar ist."""
        self._known(rel)
        if not self.has_pillow() or VIDEO.search(rel):
            return None
        source = self.store.resolve(rel)
        info = os.stat(source)
        key = hashlib.sha256(("%s|%d|%d" % (rel, info.st_size, info.st_mtime)).encode()).hexdigest()[:32]
        target = os.path.join(self.thumbs, key + ".jpg")
        if os.path.isfile(target):
            return target
        from PIL import Image, ImageOps
        try:
            os.makedirs(self.thumbs, mode=0o700, exist_ok=True)
            with Image.open(source) as image:
                image = ImageOps.exif_transpose(image)
                image.thumbnail((360, 360))
                image.convert("RGB").save(target + ".tmp", "JPEG", quality=78, format="JPEG")
            os.replace(target + ".tmp", target)
        except Exception:                      # defekte oder unbekannte Bilder bekommen einfach kein Vorschaubild
            return None
        return target
