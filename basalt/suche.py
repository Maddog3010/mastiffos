"""Suchindex: eine kleine SQLite-Datei mit allen Namen, damit „Überall suchen“ in Sekundenbruchteilen geht.

Der Index wird im Hintergrund aufgebaut (Wartung, alle paar Stunden oder auf Knopfdruck) und erst nach dem
Fertigstellen ausgetauscht. Bis dahin sucht der Server wie bisher direkt im Dateisystem."""
import os
import re
import sqlite3
import threading
import time

REBUILD_HOURS = 6
BATCH = 2000
MAX_FILES = 3_000_000
ARTEN = {
    "bild": re.compile(r"\.(jpe?g|png|gif|webp|heic|heif|tiff?|bmp)$", re.I),
    "video": re.compile(r"\.(mp4|m4v|mkv|mov|avi|webm|3gp)$", re.I),
    "audio": re.compile(r"\.(mp3|m4a|flac|wav|ogg|aac)$", re.I),
    "archiv": re.compile(r"\.(zip|rar|7z|tar|gz|tgz|bz2)$", re.I),
    "text": re.compile(r"\.(txt|md|pdf|docx?|xlsx?|pptx?|odt|csv|rtf)$", re.I),
}


def art_of(name, folder):
    if folder:
        return "ordner"
    for key, pattern in ARTEN.items():
        if pattern.search(name):
            return key
    return "datei"


class Suche:
    def __init__(self, cfg, store):
        self.store = store
        self.path = os.path.join(cfg["state_dir"], "suche.sqlite")
        self.lock = threading.Lock()
        self.job = {"laeuft": False, "anzahl": 0, "fehler": ""}
        self.stand = 0
        self.anzahl = 0
        self.cancel = False
        if os.path.exists(self.path):
            try:
                with sqlite3.connect(self.path) as db:
                    row = db.execute("SELECT value FROM meta WHERE key='stand'").fetchone()
                    count = db.execute("SELECT value FROM meta WHERE key='anzahl'").fetchone()
                self.stand, self.anzahl = int(row[0]), int(count[0])
            except (sqlite3.Error, TypeError, ValueError):
                self.stand = 0

    def ready(self):
        return self.stand > 0 and os.path.exists(self.path)

    def status(self):
        return {"bereit": self.ready(), "stand": self.stand, "anzahl": self.anzahl,
                "laeuft": self.job["laeuft"], "gezaehlt": self.job["anzahl"], "fehler": self.job["fehler"]}

    def due(self, now=None):
        now = time.time() if now is None else now
        return not self.job["laeuft"] and (not self.ready() or now - self.stand > REBUILD_HOURS * 3600)

    def start(self):
        """Startet den Aufbau im Hintergrund. Gibt False zurück, wenn schon einer läuft."""
        with self.lock:
            if self.job["laeuft"]:
                return False
            self.job = {"laeuft": True, "anzahl": 0, "fehler": ""}
        threading.Thread(target=self._build, daemon=True).start()
        return True

    def _build(self):
        temp = self.path + ".neu"
        try:
            if os.path.exists(temp):
                os.remove(temp)
            db = sqlite3.connect(temp)
            db.execute("CREATE TABLE dateien (pfad TEXT PRIMARY KEY, name TEXT, top TEXT, ordner INTEGER, groesse INTEGER, zeit INTEGER, art TEXT)")
            db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            rows, count = [], 0
            import stat as _stat
            for rel, info in self.store._walk(("",)):
                folder = _stat.S_ISDIR(info.st_mode)
                if not folder and not _stat.S_ISREG(info.st_mode):
                    continue
                name = rel.rsplit("/", 1)[-1]
                rows.append((rel, name.casefold(), rel.split("/", 1)[0], int(folder), 0 if folder else info.st_size, int(info.st_mtime), art_of(name, folder)))
                count += 1
                if len(rows) >= BATCH:
                    db.executemany("INSERT OR REPLACE INTO dateien VALUES (?,?,?,?,?,?,?)", rows)
                    rows = []
                    self.job["anzahl"] = count
                if count >= MAX_FILES:
                    break
            if rows:
                db.executemany("INSERT OR REPLACE INTO dateien VALUES (?,?,?,?,?,?,?)", rows)
            now = int(time.time())
            db.execute("INSERT INTO meta VALUES ('stand', ?)", (str(now),))
            db.execute("INSERT INTO meta VALUES ('anzahl', ?)", (str(count),))
            db.commit()
            db.close()
            os.replace(temp, self.path)
            self.stand, self.anzahl = now, count
            self.job.update(anzahl=count)
        except (OSError, sqlite3.Error) as error:
            self.job["fehler"] = str(error)
            try:
                os.remove(temp)
            except OSError:
                pass
        finally:
            self.job["laeuft"] = False

    def find(self, query, roots=None, art="", prefix="", limit=200):
        """Treffer aus dem Index. Gibt (Liste, gekürzt) zurück; Einträge, die es nicht mehr gibt, fallen heraus."""
        query = query.casefold().strip()
        if not query or not self.ready():
            return [], False
        where, args = ["name LIKE ? ESCAPE '\\'"], ["%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"]
        if roots is not None:
            if not roots:
                return [], False
            where.append("top IN (%s)" % ",".join("?" * len(roots)))
            args += list(roots)
        if art in ARTEN or art in ("ordner", "datei"):
            where.append("art = ?")
            args.append(art)
        if prefix:
            where.append("(pfad = ? OR pfad LIKE ? ESCAPE '\\')")
            args += [prefix, prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"]
        try:
            with sqlite3.connect(self.path) as db:
                rows = db.execute("SELECT pfad, ordner, groesse, zeit FROM dateien WHERE " + " AND ".join(where)
                                  + " ORDER BY zeit DESC LIMIT ?", args + [limit + 1]).fetchall()
        except sqlite3.Error:
            return [], False
        more = len(rows) > limit
        hits = []
        for pfad, folder, groesse, zeit in rows[:limit]:
            if not os.path.lexists(os.path.join(self.store.root, pfad)):
                continue
            hits.append({"name": pfad.rsplit("/", 1)[-1], "pfad": pfad, "ordner": bool(folder), "groesse": groesse, "zeit": zeit})
        return hits, more
