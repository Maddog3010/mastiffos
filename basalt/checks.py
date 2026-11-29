"""Dateiprüfung: Fingerabdruck je Datei merken und später durch erneutes Lesen vergleichen.

Behauptet wird nur, was gelesen und verglichen wurde. Der erste Durchgang merkt sich
die Fingerabdrücke, beweisen kann erst ein späterer. Eine Datei gilt als beschädigt,
wenn sich ihr Inhalt geändert hat, Größe und Änderungsdatum aber gleich geblieben sind.
Der Dienst liest nur; er verändert nie eine Datei im Datenordner.
"""
import contextlib
import hashlib
import os
import sqlite3
import stat
import sys
import threading
import time

from .files import FileError, _printable

BLOCK = 1024 * 1024
VALID_DAYS = 35                  # so lange zählt eine Prüfung
INTERVALS = (0, 7, 30)           # Tage zwischen automatischen Prüfungen, 0 = aus
NIGHT = range(2, 6)              # automatische Prüfungen beginnen nachts
RESUME_LIMIT = 3 * 86400         # ältere unterbrochene Prüfungen beginnen neu
SHOWN_PROBLEMS = 200
COUNTERS = ("verglichen", "neu", "geaendert", "entfernt", "uebersprungen", "funde")

SCHEMA = """
CREATE TABLE IF NOT EXISTS dateien (
  pfad TEXT PRIMARY KEY, groesse INTEGER, mtime INTEGER, hash BLOB,
  geprueft INTEGER, lauf INTEGER, problem TEXT, gefunden INTEGER);
CREATE INDEX IF NOT EXISTS dateien_hash ON dateien (hash);
CREATE INDEX IF NOT EXISTS dateien_problem ON dateien (problem) WHERE problem IS NOT NULL;
CREATE TABLE IF NOT EXISTS laeufe (
  id INTEGER PRIMARY KEY, beginn INTEGER, ende INTEGER, zustand TEXT, grund TEXT,
  dateien INTEGER DEFAULT 0, bytes INTEGER DEFAULT 0,
  fertig_dateien INTEGER DEFAULT 0, fertig_bytes INTEGER DEFAULT 0,
  verglichen INTEGER DEFAULT 0, neu INTEGER DEFAULT 0, geaendert INTEGER DEFAULT 0,
  entfernt INTEGER DEFAULT 0, uebersprungen INTEGER DEFAULT 0, funde INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS einstellungen (name TEXT PRIMARY KEY, wert INTEGER);
"""


class Stopped(Exception):
    """Abgebrochen oder Datenlaufwerk weg."""


class Checker:
    def __init__(self, store, state_dir, clock=time.time, log=None):
        self.store = store
        self.log = log or (lambda kind, text, **kw: None)
        self.path = os.path.join(state_dir, "pruefung.db")
        self.clock = clock
        self._lock = threading.Lock()          # Starten und Abbrechen
        self._wake = threading.Event()
        self._cancelled = set()
        self._current = (None, 0)              # (Lauf, gelesene Bytes der offenen Datei)
        self._thread = None
        try:
            self._prepare()
        except (sqlite3.Error, OSError) as error:   # die Oberfläche soll trotzdem starten
            print("Prüfdatenbank nicht nutzbar: %s" % error, file=sys.stderr)

    # ---- Datenbank ----------------------------------------------------
    @contextlib.contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA synchronous=NORMAL")
            with db:                           # eine Transaktion
                yield db
        finally:
            db.close()

    def _create(self):
        with self._db() as db:
            db.executescript(SCHEMA)
        db = sqlite3.connect(self.path, timeout=30)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check")
        finally:
            db.close()

    def _prepare(self):
        try:
            self._create()
        except sqlite3.OperationalError:
            raise
        except sqlite3.DatabaseError as error:
            # Lieber neu beginnen (und wieder „offen“ zeigen) als falschen Werten trauen.
            print("Prüfdatenbank beschädigt, wird neu angelegt: %s" % error, file=sys.stderr)
            os.replace(self.path, self.path + ".defekt")
            for suffix in ("-wal", "-shm"):
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(self.path + suffix)
            self._create()

    # ---- Einstellungen und Steuerung ----------------------------------
    def interval(self):
        with self._db() as db:
            row = db.execute("SELECT wert FROM einstellungen WHERE name='intervall'").fetchone()
        return row[0] if row else 7

    def set_interval(self, days):
        if type(days) is not int or days not in INTERVALS:
            raise FileError("Ungültiger Abstand.")
        with self._db() as db:
            db.execute("INSERT OR REPLACE INTO einstellungen VALUES ('intervall', ?)", (days,))

    def request(self):
        """Neue Prüfung anmelden. Gearbeitet wird im Hintergrund."""
        if not self.store.available():
            raise FileError("Der Datenträger ist nicht verfügbar.", 503)
        with self._lock, self._db() as db:
            if db.execute("SELECT 1 FROM laeufe WHERE zustand='laeuft'").fetchone():
                raise FileError("Es läuft schon eine Prüfung.", 409)
            ident = db.execute("INSERT INTO laeufe (beginn, zustand) VALUES (?, 'laeuft')",
                               (int(self.clock()),)).lastrowid
        self._wake.set()
        return ident

    def cancel(self):
        with self._lock, self._db() as db:
            for row in db.execute("SELECT id FROM laeufe WHERE zustand='laeuft'").fetchall():
                self._cancelled.add(row[0])
                self._end(db, row[0], "abgebrochen", "Von Hand abgebrochen.")

    def _end(self, db, ident, state, reason=None):
        db.execute("UPDATE laeufe SET zustand=?, grund=?, ende=? WHERE id=? AND zustand='laeuft'",
                   (state, reason, int(self.clock()), ident))

    def accept(self, rel):
        """Fund quittieren: Eintrag wird bei der nächsten Prüfung neu erfasst."""
        with self._db() as db:
            row = db.execute("SELECT 1 FROM dateien WHERE pfad=? AND problem IS NOT NULL", (rel,)).fetchone()
            if not row:
                raise FileError("Zu dieser Datei gibt es keinen Fund.", 404)
            db.execute("DELETE FROM dateien WHERE pfad=?", (rel,))

    # ---- Hintergrund --------------------------------------------------
    def start(self):
        if not self._thread:
            self._thread = threading.Thread(target=self._loop, name="pruefung", daemon=True)
            self._thread.start()

    def _loop(self):
        with contextlib.suppress(OSError):
            os.nice(10)                        # gilt unter Linux nur für diesen Faden
        while True:
            try:
                self.tick()
            except Exception as error:         # der Dienst muss weiterlaufen
                print("Prüfung fehlgeschlagen: %r" % error, file=sys.stderr)
                with contextlib.suppress(Exception), self._db() as db:
                    for row in db.execute("SELECT id FROM laeufe WHERE zustand='laeuft'").fetchall():
                        self._end(db, row[0], "abgebrochen", "Interner Fehler, siehe Systemprotokoll.")
            self._wake.wait(60)
            self._wake.clear()

    def due(self):
        days = self.interval()
        if not days or not self.store.available() or time.localtime(self.clock()).tm_hour not in NIGHT:
            return False
        now = self.clock()
        with self._db() as db:
            tried = db.execute("SELECT MAX(beginn) FROM laeufe").fetchone()[0]
            done = db.execute("SELECT MAX(ende) FROM laeufe WHERE zustand='fertig'").fetchone()[0]
        if tried and now - tried < 20 * 3600:
            return False
        # einige Stunden Spielraum, damit „jede Woche“ nicht jedes Mal einen Tag wandert
        return not done or now - done >= days * 86400 - 6 * 3600

    def tick(self):
        """Offene Prüfung bearbeiten oder eine fällige beginnen."""
        with self._db() as db:
            row = db.execute("SELECT id, beginn FROM laeufe WHERE zustand='laeuft'").fetchone()
            if row and self.clock() - row["beginn"] > RESUME_LIMIT:
                self._end(db, row["id"], "abgebrochen", "Zu lange unterbrochen.")
                row = None
        if row:
            self.run(row["id"])
        elif self.due():
            self.run(self.request())

    # ---- Prüfen -------------------------------------------------------
    def _walk(self, errors):
        """Alle sichtbaren Dateien. Nicht lesbare Ordner landen in errors."""
        stack = [""]
        while stack:
            rel = stack.pop()
            try:
                with os.scandir(os.path.join(self.store.root, rel)) as items:
                    entries = sorted(items, key=lambda e: e.name)
            except FileNotFoundError:
                continue
            except OSError:
                errors.append(rel)
                continue
            for item in entries:
                if item.name.startswith(".") or not _printable(item.name):
                    continue
                child = rel + "/" + item.name if rel else item.name
                try:
                    info = item.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                except OSError:
                    errors.append(child)
                    continue
                if stat.S_ISDIR(info.st_mode):
                    stack.append(child)
                elif stat.S_ISREG(info.st_mode):
                    yield child, info

    def _check_stop(self, ident):
        if ident in self._cancelled:
            raise Stopped("Von Hand abgebrochen.")

    def _check_drive(self):
        if not self.store.available():
            raise Stopped("Das Datenlaufwerk ist nicht mehr verfügbar.")

    def _fingerprint(self, ident, rel):
        """(Größe, Änderungszeit, Hash) oder None, wenn sich die Datei gerade ändert."""
        fd = os.open(os.path.join(self.store.root, rel), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb", buffering=0) as handle:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode):
                return None
            # Möglichst vom Laufwerk lesen und nicht aus dem Arbeitsspeicher.
            with contextlib.suppress(OSError, AttributeError):
                os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
            digest, done = hashlib.sha256(), 0
            while True:
                self._check_stop(ident)
                block = handle.read(BLOCK)
                if not block:
                    break
                digest.update(block)
                done += len(block)
                self._current = (ident, done)
            after = os.fstat(fd)
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or done != after.st_size:
            return None
        return after.st_size, after.st_mtime_ns, digest.digest()

    def _one(self, ident, rel, info):
        with self._db() as db:
            old = db.execute("SELECT * FROM dateien WHERE pfad=?", (rel,)).fetchone()
        if old and old["lauf"] == ident:
            return                             # vor einer Unterbrechung schon erledigt
        try:
            new = self._fingerprint(ident, rel)
            failed = False
        except FileNotFoundError:
            return                             # inzwischen gelöscht oder verschoben
        except OSError:
            self._check_drive()
            new, failed = None, True
        now = int(self.clock())
        with self._db() as db:
            self._check_stop(ident)
            count = {}
            if failed:
                db.execute("INSERT INTO dateien (pfad, lauf, problem, gefunden) VALUES (?, ?, 'unlesbar', ?) "
                           "ON CONFLICT(pfad) DO UPDATE SET lauf=excluded.lauf, problem='unlesbar', "
                           "gefunden=COALESCE(gefunden, excluded.gefunden)", (rel, ident, now))
                count["funde"] = 1
            elif new is None:
                if old:
                    db.execute("UPDATE dateien SET lauf=? WHERE pfad=?", (ident, rel))
                count["uebersprungen"] = 1
            else:
                size, mtime, digest = new
                same = bool(old) and old["hash"] == digest
                damaged = (bool(old) and old["hash"] is not None and not same
                           and (old["groesse"], old["mtime"]) == (size, mtime))
                if damaged:                    # alten Fingerabdruck behalten
                    db.execute("UPDATE dateien SET lauf=?, problem='beschaedigt', "
                               "gefunden=COALESCE(gefunden, ?) WHERE pfad=?", (ident, now, rel))
                    count["funde"] = 1
                else:
                    checked = now if same else None
                    if same:
                        count["verglichen"] = 1
                    elif old and old["hash"] is not None:
                        count["geaendert"] = 1
                    elif self._moved(db, ident, digest):
                        count["verglichen"], checked = 1, now
                    else:
                        count["neu"] = 1
                    db.execute("INSERT OR REPLACE INTO dateien VALUES (?, ?, ?, ?, ?, ?, NULL, NULL)",
                               (rel, size, mtime, digest, checked, ident))
            count.update(fertig_dateien=1, fertig_bytes=info.st_size)
            self._count(db, ident, count)
        self._current = (ident, 0)

    def _moved(self, db, ident, digest):
        """Gleicher Inhalt unter einem Namen, den es nicht mehr gibt: verschoben oder umbenannt."""
        rows = db.execute("SELECT pfad FROM dateien WHERE hash=? AND problem IS NULL AND lauf<>?",
                          (digest, ident)).fetchall()
        for row in rows:
            if not os.path.lexists(os.path.join(self.store.root, row["pfad"])):
                db.execute("DELETE FROM dateien WHERE pfad=?", (row["pfad"],))
                return True
        return False

    @staticmethod
    def _count(db, ident, values):
        names = list(values)                   # feste Spaltennamen aus diesem Modul
        db.execute("UPDATE laeufe SET %s WHERE id=?" % ", ".join("%s=%s+?" % (n, n) for n in names),
                   [values[n] for n in names] + [ident])

    def run(self, ident):
        try:
            self._check_drive()
            files, size = 0, 0
            for _, info in self._walk([]):
                self._check_stop(ident)
                files, size = files + 1, size + info.st_size
            with self._db() as db:
                db.execute("UPDATE laeufe SET dateien=?, bytes=? WHERE id=?", (files, size, ident))
            errors = []
            for rel, info in self._walk(errors):
                self._check_stop(ident)
                self._one(ident, rel, info)
            self._check_drive()
            self._finish(ident, errors)
        except Stopped as stop:
            with self._db() as db:
                self._end(db, ident, "abgebrochen", str(stop))
        finally:
            self._current = (None, 0)

    def _finish(self, ident, errors):
        now = int(self.clock())
        with self._db() as db:
            self._check_stop(ident)
            for rel in errors:
                db.execute("INSERT INTO dateien (pfad, lauf, problem, gefunden) VALUES (?, ?, 'ordner', ?) "
                           "ON CONFLICT(pfad) DO UPDATE SET lauf=excluded.lauf, problem='ordner'",
                           (rel, ident, now))
                # Dateien darin sind nicht weg, sondern nur nicht erreichbar.
                prefix = rel + "/" if rel else ""
                db.execute("UPDATE dateien SET lauf=? WHERE substr(pfad, 1, ?)=?", (ident, len(prefix), prefix))
            db.execute("DELETE FROM dateien WHERE problem='ordner' AND pfad NOT IN (%s)"
                       % ",".join("?" * len(errors)), errors) if errors else \
                db.execute("DELETE FROM dateien WHERE problem='ordner'")
            # Ein Schadensfund bleibt, auch wenn die Datei verschoben oder gelöscht wurde.
            gone = db.execute("DELETE FROM dateien WHERE lauf<>? AND problem IS NOT 'beschaedigt'",
                              (ident,)).rowcount
            self._count(db, ident, {"entfernt": gone, "funde": len(errors)})
            self._end(db, ident, "fertig")
            found = db.execute("SELECT COUNT(*) FROM dateien WHERE problem IS NOT NULL").fetchone()[0]
        if found:
            self.log("warnung", "Dateiprüfung abgeschlossen: %d Fund%s. Bitte unter „Prüfung“ ansehen."
                     % (found, "" if found == 1 else "e"), mail=True)
        else:
            self.log("system", "Dateiprüfung abgeschlossen: keine Funde")

    # ---- Ergebnis -----------------------------------------------------
    def summary(self):
        """Stand für die Oberfläche. Grün („bewiesen“) nur nach echtem Vergleich."""
        try:
            return self._summary()
        except sqlite3.Error as error:
            print("Prüfdatenbank nicht lesbar: %s" % error, file=sys.stderr)
            return {"zustand": "stoerung", "funde": 0, "lauf": None, "letzter": None, "gueltig_bis": None}

    def _summary(self):
        with self._db() as db:
            running = db.execute("SELECT * FROM laeufe WHERE zustand='laeuft'").fetchone()
            last = db.execute("SELECT * FROM laeufe WHERE zustand='fertig' ORDER BY id DESC").fetchone()
            problems = db.execute("SELECT COUNT(*) FROM dateien WHERE problem IS NOT NULL").fetchone()[0]
        running, last = dict(running) if running else None, dict(last) if last else None
        valid = last["ende"] + VALID_DAYS * 86400 if last else None
        if problems:
            state = "gebrochen"
        elif not last or not last["dateien"]:
            state = "offen"
        elif not last["verglichen"] or last["verglichen"] < last["neu"] + last["geaendert"]:
            state = "erfasst"                  # das meiste ist noch nie verglichen worden
        elif self.clock() > valid:
            state = "abgelaufen"
        else:
            state = "bewiesen"
        if running:
            ident, partial = self._current
            if ident == running["id"]:
                running["fertig_bytes"] += partial
        return {"zustand": state, "funde": problems, "lauf": running, "letzter": last, "gueltig_bis": valid}

    def overview(self):
        result = self.summary()
        with self._db() as db:
            result["probleme"] = [dict(r) for r in db.execute(
                "SELECT pfad, problem AS art, gefunden, geprueft FROM dateien "
                "WHERE problem IS NOT NULL ORDER BY gefunden DESC, pfad LIMIT ?", (SHOWN_PROBLEMS,))]
            result["verlauf"] = [dict(r) for r in db.execute(
                "SELECT * FROM laeufe WHERE zustand<>'laeuft' ORDER BY id DESC LIMIT 8")]
        result.update(intervall=self.interval(), gueltig_tage=VALID_DAYS)
        return result
