"""Kleine Vorschaubilder für den Dateien-Bereich. Das Original wird nie verändert; verkleinerte JPEGs liegen in einem Zwischenspeicher."""
import hashlib
import os
import threading
import time

SIZES = {"klein": 96, "mittel": 320, "gross": 1024}   # längste Kante in Pixeln: Liste, Kacheln, Detailansicht
MAX_SOURCE = 80 * 1024 * 1024                 # größere Dateien werden nicht verkleinert
MAX_CACHE = 400 * 1024 * 1024                 # Obergrenze des Zwischenspeichers
FORMATS = (".jpg", ".jpeg", ".png", ".gif", ".webp")


class Vorschau:
    def __init__(self, cfg, store):
        self.store = store
        self.dir = os.path.join(cfg["state_dir"], "vorschau")
        self._gate = threading.BoundedSemaphore(2)    # höchstens zwei Bilder gleichzeitig verkleinern
        self._pruned = 0.0

    @staticmethod
    def has_pillow():
        try:
            import PIL.Image  # noqa: F401
            return True
        except ImportError:
            return False

    def thumbnail(self, rel, size="mittel"):
        """Pfad zu einem verkleinerten JPEG oder None, wenn Pillow fehlt, die Datei zu groß ist oder nicht gelesen werden kann."""
        edge = SIZES.get(size)
        if not edge or not rel.lower().endswith(FORMATS) or not self.has_pillow():
            return None
        source = self.store.resolve(rel)
        try:
            info = os.stat(source)
        except OSError:
            return None
        if not os.path.isfile(source) or info.st_size > MAX_SOURCE:
            return None
        key = hashlib.sha256(("%s|%d|%d|%d" % (rel, info.st_size, info.st_mtime_ns, edge)).encode()).hexdigest()[:40]
        target = os.path.join(self.dir, key + ".jpg")
        if os.path.isfile(target):
            try:
                os.utime(target)                       # zuletzt benutzt, damit das Aufräumen Altes zuerst löscht
            except OSError:
                pass
            return target
        with self._gate:
            if os.path.isfile(target):
                return target
            from PIL import Image, ImageOps
            tmp = target + ".%d.tmp" % threading.get_ident()
            try:
                os.makedirs(self.dir, mode=0o700, exist_ok=True)
                with Image.open(source) as image:
                    image.draft("RGB", (edge * 2, edge * 2))      # JPEG: beim Lesen schon grob verkleinern (schnell, wenig Speicher)
                    image = ImageOps.exif_transpose(image)
                    image.thumbnail((edge, edge))
                    if image.mode in ("RGBA", "LA", "P"):
                        image = image.convert("RGBA")
                        back = Image.new("RGB", image.size, (255, 255, 255))
                        back.paste(image, mask=image.getchannel("A"))
                        image = back
                    image.convert("RGB").save(tmp, format="JPEG", quality=80)
                os.replace(tmp, target)
            except Exception:                           # defekt, zu groß (Dekompressionsbombe) oder unbekannt: kein Vorschaubild
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                return None
        self._prune()
        return target

    def _prune(self):
        now = time.time()
        if now - self._pruned < 300:
            return
        self._pruned = now
        try:
            files = []
            for name in os.listdir(self.dir):
                path = os.path.join(self.dir, name)
                if name.endswith(".jpg"):
                    info = os.stat(path)
                    files.append((info.st_mtime, info.st_size, path))
            total = sum(f[1] for f in files)
            for _, size, path in sorted(files):
                if total <= MAX_CACHE * 0.8:
                    break
                os.remove(path)
                total -= size
        except OSError:
            pass

    def status(self):
        try:
            names = [n for n in os.listdir(self.dir) if n.endswith(".jpg")]
            used = sum(os.path.getsize(os.path.join(self.dir, n)) for n in names)
        except OSError:
            names, used = [], 0
        return {"pillow": self.has_pillow(), "anzahl": len(names), "belegt": used}
