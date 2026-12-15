"""Dokumente: Archiv für Rechnungen, Verträge, Garantien und Belege.

Neue Dateien landen im Eingang (Hochladen, Foto, oder eine Datei im Ordner Dokumente/Eingang, z. B. per Scanner "Scan to Folder").
MastiffOS liest den Text (pdftotext, bei Bildern und Scans Tesseract, wenn installiert), schlägt Aussteller, Art, Datum, Betrag und
Fälligkeit vor und baut den Dateinamen JJJJ-MM-TT_Aussteller_Art.ext. Erst nach deiner Bestätigung wird abgelegt: Dokumente/JJJJ/Art/.
Das Original bleibt unverändert, nur sein Name im Archiv folgt dem Schema. Alles liegt im Datenordner und ist damit von Zeitreise
und Sicherung abgedeckt. Die Datenbank (SQLite) liegt als versteckte Datei daneben.
"""
import csv
import datetime
import io
import hashlib
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import zipfile

from .files import FileError

ARTEN = ("Rechnung", "Kaufbeleg", "Kassenbon", "Vertrag", "Garantie", "Bescheid", "Versicherung", "Kündigung", "Kontoauszug", "Sonstiges")
ORDNER = {"Rechnung": "Rechnungen", "Kaufbeleg": "Kaufbelege", "Kassenbon": "Kassenbons", "Vertrag": "Verträge", "Garantie": "Garantien", "Bescheid": "Bescheide",
          "Versicherung": "Versicherungen", "Kündigung": "Kündigungen", "Kontoauszug": "Kontoauszüge", "Sonstiges": "Sonstiges"}
# Vorschlag für die Aufbewahrung in Jahren (ab Ende des Jahres der Ausstellung); None = unbegrenzt. Keine Rechtsberatung, jede Zahl ist änderbar.
AUFBEWAHRUNG = {"Rechnung": 10, "Kaufbeleg": 3, "Kassenbon": 3, "Vertrag": None, "Garantie": None, "Bescheid": 10, "Versicherung": None,
                "Kündigung": 3, "Kontoauszug": 10, "Sonstiges": None}
ENDUNGEN = (".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp")
MAX_BYTES = 120 * 2 ** 20
SCHLUESSEL = (("Kassenbon", r"kassenbon|kassenbeleg|\bbon\b"), ("Kaufbeleg", r"kaufbeleg|kaufvertrag|garantiekarte|lieferschein"), ("Kündigung", r"kündigung"),
              ("Kontoauszug", r"kontoauszug"), ("Versicherung", r"versicherungsschein|police|versicherungsnummer"), ("Bescheid", r"bescheid"),
              ("Vertrag", r"\bvertrag|vereinbarung"), ("Garantie", r"garantie"), ("Rechnung", r"rechnung|invoice|abrechnung|rechnungsnummer"))
GEWICHT = re.compile(r"gesamt|summe|endbetrag|rechnungsbetrag|zu zahlen|zahlbetrag|brutto|total|betrag", re.I)
FAELLIG = re.compile(r"fällig|zahlbar bis|zahlungsziel|zahlen bis", re.I)
DATUM_PUNKT = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})\b")
DATUM_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
BETRAG = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})*|\d+),(\d{2})(?!\d)")
FUELL = {"rechnung", "invoice", "kassenbon", "beleg", "seite", "datum", "kunde", "kundennummer", "betreff", "angebot", "lieferschein"}


def _umschreiben(text):
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("Ö", "Oe"), ("Ü", "Ue"), ("ß", "ss"), ("&", "und")):
        text = text.replace(a, b)
    return re.sub(r"-{2,}", "-", re.sub(r"[^A-Za-z0-9]+", "-", text)).strip("-")


def dateiname(datum, aussteller, art, endung):
    """JJJJ-MM-TT_Aussteller_Art.ext, ohne Leerzeichen und Umlaute."""
    return "%s_%s_%s%s" % (datum, (_umschreiben(aussteller or "")[:40].strip("-") or "Unbekannt"), _umschreiben(art or "Sonstiges") or "Sonstiges", endung.lower())


def _datum(match, punkt):
    try:
        d = datetime.date(int(match.group(3)), int(match.group(2)), int(match.group(1))) if punkt else datetime.date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None
    return d if 1990 <= d.year <= datetime.date.today().year + 2 else None


def _daten(zeile):
    found = [_datum(m, True) for m in DATUM_PUNKT.finditer(zeile)] + [_datum(m, False) for m in DATUM_ISO.finditer(zeile)]
    return [d for d in found if d]


def _betrag(text):
    try:
        return float(text.group(1).replace(".", "") + "." + text.group(2))
    except ValueError:
        return None


def erkenne(text, regeln=()):
    """Schlägt Felder aus dem erkannten Text vor. Alles ist nur ein Vorschlag, der Mensch bestätigt."""
    result = {"aussteller": None, "art": None, "datum": None, "betrag": None, "faellig": None, "garantie": None}
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    low = (text or "").lower()
    for key, art in SCHLUESSEL:
        if re.search(art, low):
            result["art"] = key
            break
    for schluessel, aussteller, art in regeln:        # gelernte Aussteller haben Vorrang
        if schluessel and schluessel in low:
            result["aussteller"] = aussteller
            if art:
                result["art"] = art
            break
    if not result["aussteller"]:
        for line in lines[:10]:
            words = re.findall(r"[A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß&.\-]+", line)
            if len(words) >= 1 and len(line) >= 3 and sum(c.isalpha() for c in line) >= 3 and not (set(w.lower().strip(".") for w in words) <= FUELL) and not DATUM_PUNKT.search(line):
                result["aussteller"] = " ".join(line.split())[:40]
                break
    for line in lines:
        if re.search(r"rechnungsdatum|belegdatum|datum", line, re.I):
            found = _daten(line)
            if found:
                result["datum"] = found[0]
                break
    if not result["datum"]:
        for line in lines:
            found = _daten(line)
            if found and not FAELLIG.search(line):
                result["datum"] = found[0]
                break
    for index, line in enumerate(lines):
        if FAELLIG.search(line):
            found = _daten(line) or (_daten(lines[index + 1]) if index + 1 < len(lines) else [])
            if found:
                result["faellig"] = found[0]
                break
    best = None
    for index, line in enumerate(lines):
        if GEWICHT.search(line):
            values = [_betrag(m) for m in BETRAG.finditer(line)] or ([_betrag(m) for m in BETRAG.finditer(lines[index + 1])] if index + 1 < len(lines) else [])
            values = [v for v in values if v is not None]
            if values:
                best = values[-1] if best is None else max(best, values[-1])
    if best is None:
        values = [v for v in (_betrag(m) for m in BETRAG.finditer(text or "")) if v is not None]
        best = max(values) if values else None
    result["betrag"] = best
    result["garantie"] = None
    m = re.search(r"garantie\s*(?:bis|:)?\s*(\d{1,2}\.\d{1,2}\.\d{4})", low)
    if m and _daten(m.group(1)):
        result["garantie"] = _daten(m.group(1))[0]
    else:
        m = re.search(r"(\d{1,2})\s*jahre?\s*(?:hersteller)?(?:garantie|gewährleistung)", low)
        if m and result["datum"] and 1 <= int(m.group(1)) <= 30:
            d = result["datum"]
            try:
                result["garantie"] = d.replace(year=d.year + int(m.group(1)))
            except ValueError:
                result["garantie"] = d.replace(year=d.year + int(m.group(1)), day=28)
    for key in ("datum", "faellig", "garantie"):
        if result[key]:
            result[key] = result[key].isoformat()
    return result


class Dokumente:
    def __init__(self, cfg, run=subprocess.run):
        self.cfg, self.run = cfg, run
        self.base = os.path.join(cfg["data_dir"], "Dokumente")
        self.eingang = os.path.join(self.base, "Eingang")
        self.db_path = os.path.join(self.base, ".dokumente.db")
        self._lock = threading.RLock()
        self._ready = False
        self._tools = None
        self._tools_zeit = 0.0

    # ------------------------------------------------------------ Grundlage
    def _db(self):
        if not self._ready:
            os.makedirs(self.eingang, exist_ok=True)
            con = sqlite3.connect(self.db_path)
            con.executescript("""CREATE TABLE IF NOT EXISTS dok (id INTEGER PRIMARY KEY AUTOINCREMENT, zustand TEXT NOT NULL, datei TEXT NOT NULL UNIQUE,
                original TEXT NOT NULL, sha TEXT NOT NULL, groesse INTEGER NOT NULL, art TEXT, aussteller TEXT, datum TEXT, betrag REAL, faellig TEXT,
                bezahlt INTEGER NOT NULL DEFAULT 0, text TEXT NOT NULL DEFAULT '', erfasst REAL NOT NULL, duplikat INTEGER, analyse TEXT NOT NULL DEFAULT 'offen');
                CREATE INDEX IF NOT EXISTS dok_sha ON dok(sha);
                CREATE TABLE IF NOT EXISTS regel (schluessel TEXT PRIMARY KEY, aussteller TEXT NOT NULL, art TEXT);
                CREATE TABLE IF NOT EXISTS aufbewahrung (art TEXT PRIMARY KEY, jahre INTEGER);""")
            have = {r[1] for r in con.execute("PRAGMA table_info(dok)")}
            for column in ("gegenstand", "garantie"):
                if column not in have:
                    con.execute("ALTER TABLE dok ADD COLUMN %s TEXT" % column)
            con.commit()
            con.close()
            self._ready = True
        con = sqlite3.connect(self.db_path, timeout=20)
        con.row_factory = sqlite3.Row
        return con

    def werkzeuge(self):
        if self._tools is None or time.time() - self._tools_zeit > 30:
            langs = ""
            if shutil.which("tesseract"):
                try:
                    langs = self.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=20).stdout
                except (OSError, subprocess.SubprocessError):
                    langs = ""
            self._tools_zeit = time.time()
            self._tools = {"pdftotext": bool(shutil.which("pdftotext")), "tesseract": bool(shutil.which("tesseract")), "sprachen": "deu+eng" if "deu" in langs else "eng"}
        return self._tools

    def _pfad(self, rel):
        real = os.path.realpath(os.path.join(self.base, rel))
        if not real.startswith(os.path.realpath(self.base) + os.sep):
            raise FileError("Ungültiger Pfad.")
        return real

    # ------------------------------------------------------------ Aufnehmen
    def aufnehmen(self, name, stream, length):
        ext = os.path.splitext(str(name or ""))[1].lower()
        if ext not in ENDUNGEN:
            raise FileError("Erlaubt sind PDF und Bilder (JPG, PNG, TIFF, WEBP).")
        if length <= 0 or length > MAX_BYTES:
            raise FileError("Die Datei ist leer oder größer als 120 MB.")
        self._db()
        if shutil.disk_usage(self.base).free < length + 200 * 2 ** 20:
            raise FileError("Nicht genug freier Speicher.", 507)
        temp = os.path.join(self.eingang, ".hoch-" + secrets.token_hex(8))
        digest = hashlib.sha256()
        try:
            with open(temp, "wb") as handle:
                left = length
                while left:
                    block = stream.read(min(1 << 20, left))
                    if not block:
                        raise FileError("Die Übertragung wurde abgebrochen.")
                    digest.update(block)
                    handle.write(block)
                    left -= len(block)
                handle.flush()
                os.fsync(handle.fileno())
            final = os.path.join(self.eingang, secrets.token_hex(6) + ext)
            os.rename(temp, final)
        except OSError as error:
            raise FileError("Speichern fehlgeschlagen: %s" % error.strerror, 500) from None
        finally:
            if os.path.exists(temp):
                os.unlink(temp)
        return self._eintragen(final, os.path.basename(str(name)), digest.hexdigest(), length)

    def einlesen(self):
        """Dateien, die direkt im Eingangsordner liegen (Scanner, Netzwerkordner), übernehmen."""
        self._db()
        new = []
        con = self._db()
        known = {r["datei"] for r in con.execute("SELECT datei FROM dok WHERE zustand='eingang'")}
        con.close()
        for entry in sorted(os.listdir(self.eingang)):
            path = os.path.join(self.eingang, entry)
            rel = os.path.relpath(path, self.base)
            if entry.startswith(".") or rel in known or not os.path.isfile(path) or os.path.islink(path):
                continue
            if os.path.splitext(entry)[1].lower() not in ENDUNGEN or time.time() - os.path.getmtime(path) < 10:
                continue
            digest = hashlib.sha256()
            with open(path, "rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
            new.append(self._eintragen(path, entry, digest.hexdigest(), os.path.getsize(path)))
        return new

    def _eintragen(self, path, original, sha, size):
        con = self._db()
        try:
            dup = con.execute("SELECT id FROM dok WHERE sha=? AND zustand != 'eingang' ORDER BY id LIMIT 1", (sha,)).fetchone() \
                or con.execute("SELECT id FROM dok WHERE sha=? ORDER BY id LIMIT 1", (sha,)).fetchone()
            cur = con.execute("INSERT INTO dok (zustand, datei, original, sha, groesse, erfasst, duplikat) VALUES ('eingang', ?, ?, ?, ?, ?, ?)",
                              (os.path.relpath(path, self.base), original[:200], sha, size, time.time(), dup["id"] if dup else None))
            con.commit()
            did = cur.lastrowid
        finally:
            con.close()
        threading.Thread(target=self.analysieren, args=(did,), daemon=True).start()
        return did

    # ------------------------------------------------------------ Lesen
    def _text(self, path):
        tools = self.werkzeuge()
        text = ""
        if path.lower().endswith(".pdf") and tools["pdftotext"]:
            done = self.run(["pdftotext", "-layout", "-l", "6", path, "-"], capture_output=True, text=True, timeout=120)
            text = done.stdout or ""
        if len(text.strip()) < 30 and tools["tesseract"]:
            images = [path]
            temp = None
            if path.lower().endswith(".pdf"):
                if not shutil.which("pdftoppm"):
                    return text
                temp = tempfile.mkdtemp(prefix="dok-")
                self.run(["pdftoppm", "-r", "200", "-l", "3", "-png", path, os.path.join(temp, "s")], capture_output=True, timeout=180)
                images = sorted(os.path.join(temp, n) for n in os.listdir(temp))
            parts = []
            try:
                for image in images:
                    done = self.run(["tesseract", image, "stdout", "-l", tools["sprachen"]], capture_output=True, text=True, timeout=180)
                    parts.append(done.stdout or "")
            finally:
                if temp:
                    shutil.rmtree(temp, ignore_errors=True)
            text = "\n".join(parts)
        return text

    def analysieren(self, did):
        con = self._db()
        try:
            row = con.execute("SELECT * FROM dok WHERE id=?", (did,)).fetchone()
            if not row:
                return
            try:
                text = self._text(self._pfad(row["datei"]))[:200000]
                ok = "fertig" if text.strip() else "ohne-text"
            except (OSError, subprocess.SubprocessError, FileError):
                text, ok = "", "fehler"
            rules = [(r["schluessel"], r["aussteller"], r["art"]) for r in con.execute("SELECT * FROM regel")]
            found = erkenne(text + "\n" + row["original"], rules) if text.strip() else erkenne(row["original"], rules)
            con.execute("UPDATE dok SET text=?, analyse=?, art=?, aussteller=?, datum=?, betrag=?, faellig=?, garantie=? WHERE id=?",
                        (text, ok, found["art"], found["aussteller"], found["datum"], found["betrag"], found["faellig"], found["garantie"], did))
            con.commit()
        finally:
            con.close()

    # ------------------------------------------------------------ Ansicht
    def garantien(self, heute=None, vorlauf=30):
        """Garantien, die in den nächsten Tagen enden: [(Schlüssel, Text)]."""
        heute = heute or datetime.date.today()
        con = self._db()
        try:
            rows = con.execute("SELECT id, aussteller, gegenstand, garantie FROM dok WHERE zustand='abgelegt' AND garantie IS NOT NULL AND garantie>=? AND garantie<=? ORDER BY garantie",
                               (heute.isoformat(), (heute + datetime.timedelta(days=vorlauf)).isoformat())).fetchall()
        finally:
            con.close()
        out = []
        for r in rows:
            tage = (datetime.date.fromisoformat(r["garantie"]) - heute).days
            was = r["gegenstand"] or r["aussteller"] or "Dokument"
            out.append(("garantie:%d" % r["id"], "Garantie für %s endet am %s (%s)." % (was, r["garantie"], "heute" if tage == 0 else "in %d Tag(en)" % tage)))
        return out

    def aufbewahrung(self):
        """Art -> Jahre (None = unbegrenzt), Vorschläge mit eigenen Änderungen."""
        werte = dict(AUFBEWAHRUNG)
        con = self._db()
        try:
            for r in con.execute("SELECT art, jahre FROM aufbewahrung"):
                if r["art"] in werte:
                    werte[r["art"]] = r["jahre"]
        finally:
            con.close()
        return werte

    def aufbewahrung_setzen(self, art, jahre):
        if art not in ARTEN:
            raise FileError("Ungültige Art.")
        if jahre in (None, ""):
            jahre = None
        else:
            try:
                jahre = int(jahre)
            except (TypeError, ValueError):
                raise FileError("Bitte die Jahre als Zahl angeben.") from None
            if not 1 <= jahre <= 100:
                raise FileError("Die Aufbewahrung muss zwischen 1 und 100 Jahren liegen.")
        con = self._db()
        try:
            con.execute("INSERT INTO aufbewahrung (art, jahre) VALUES (?, ?) ON CONFLICT(art) DO UPDATE SET jahre=excluded.jahre", (art, jahre))
            con.commit()
        finally:
            con.close()

    @staticmethod
    def _bis(datum, art, werte):
        """Ende der Aufbewahrung (31.12. des Jahres Datum + Jahre) oder None."""
        jahre = werte.get(art)
        if not datum or jahre is None:
            return None
        return "%04d-12-31" % (int(datum[:4]) + jahre)

    def _zeile(self, row, name=None, werte=None):
        ext = os.path.splitext(row["datei"])[1]
        datum = row["datum"] or datetime.date.fromtimestamp(row["erfasst"]).isoformat()
        return {"id": row["id"], "zustand": row["zustand"], "datei": os.path.basename(row["datei"]), "original": row["original"], "art": row["art"], "aussteller": row["aussteller"],
                "datum": row["datum"], "betrag": row["betrag"], "faellig": row["faellig"], "bezahlt": bool(row["bezahlt"]), "groesse": row["groesse"], "analyse": row["analyse"],
                "gegenstand": row["gegenstand"], "garantie": row["garantie"], "duplikat": row["duplikat"], "aufbewahren_bis": self._bis(row["datum"], row["art"], werte) if werte is not None and row["zustand"] == "abgelegt" else None,
                "vorschlag": dateiname(datum, row["aussteller"], row["art"] or "Sonstiges", ext), "bild": ext.lower() != ".pdf", "erfasst": row["erfasst"]}

    def fristen(self, heute=None, vorlauf=3):
        """Unbezahlte Dokumente mit Frist in den nächsten Tagen oder überfällig: [(Schlüssel, Text, überfällig)]."""
        heute = heute or datetime.date.today()
        grenze = (heute + datetime.timedelta(days=vorlauf)).isoformat()
        con = self._db()
        try:
            rows = con.execute("SELECT id, aussteller, art, betrag, faellig FROM dok WHERE zustand='abgelegt' AND bezahlt=0 "
                               "AND faellig IS NOT NULL AND faellig<=? ORDER BY faellig", (grenze,)).fetchall()
        finally:
            con.close()
        out = []
        for r in rows:
            tage = (datetime.date.fromisoformat(r["faellig"]) - heute).days
            betrag = (" über %s €" % ("%.2f" % r["betrag"]).replace(".", ",")) if r["betrag"] is not None else ""
            wann = "ist seit %d Tag(en) überfällig" % -tage if tage < 0 else ("ist heute fällig" if tage == 0 else "ist in %d Tag(en) fällig" % tage)
            out.append(("dokument:%d" % r["id"], "%s %s%s (%s) %s." % (r["art"] or "Dokument", "von " + r["aussteller"] if r["aussteller"] else "", betrag, r["faellig"], wann), tage < 0))
        return out

    def overview(self, q="", art="", jahr="", abgelaufen=False):
        self.einlesen()
        werte = self.aufbewahrung()
        heute = datetime.date.today().isoformat()
        con = self._db()
        try:
            eingang = [self._zeile(r) for r in con.execute("SELECT * FROM dok WHERE zustand='eingang' ORDER BY id")]
            sql, args = "SELECT * FROM dok WHERE zustand='abgelegt'", []
            if art in ARTEN:
                sql += " AND art=?"; args.append(art)
            if re.fullmatch(r"\d{4}", jahr or ""):
                sql += " AND substr(coalesce(datum, ''), 1, 4)=?"; args.append(jahr)
            for word in re.findall(r"\S+", q or "")[:6]:
                sql += " AND (lower(coalesce(aussteller,'')||' '||coalesce(gegenstand,'')||' '||coalesce(art,'')||' '||datei||' '||text) LIKE ? ESCAPE '\\')"
                args.append("%" + word.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
            docs = [self._zeile(r, werte=werte) for r in con.execute(sql + " ORDER BY coalesce(datum, '') DESC, id DESC LIMIT 300", args)]
            alle = [self._bis(r["datum"], r["art"], werte) for r in con.execute("SELECT datum, art FROM dok WHERE zustand='abgelegt'")]
            vorbei = sum(1 for b in alle if b and b < heute)
            if abgelaufen:
                docs = [d for d in docs if d["aufbewahren_bis"] and d["aufbewahren_bis"] < heute]
            years = [r[0] for r in con.execute("SELECT DISTINCT substr(datum,1,4) FROM dok WHERE zustand='abgelegt' AND datum IS NOT NULL ORDER BY 1 DESC")]
            count = con.execute("SELECT count(*) FROM dok WHERE zustand='abgelegt'").fetchone()[0]
            rules = [{"schluessel": r["schluessel"], "aussteller": r["aussteller"], "art": r["art"]} for r in con.execute("SELECT * FROM regel ORDER BY aussteller")]
        finally:
            con.close()
        t = self.werkzeuge()
        return {"eingang": eingang, "dokumente": docs, "jahre": years, "anzahl": count, "arten": list(ARTEN), "regeln": rules,
                "fristen": len(self.fristen()), "abgelaufen": vorbei, "garantien": len(self.garantien()), "aufbewahrung": werte, "ocr": {"pdf": t["pdftotext"], "bilder": t["tesseract"], "deutsch": t["sprachen"] == "deu+eng"}, "ordner": "Dokumente"}

    def row(self, did):
        con = self._db()
        try:
            row = con.execute("SELECT * FROM dok WHERE id=?", (int(did),)).fetchone()
        finally:
            con.close()
        if not row:
            raise FileError("Dokument nicht gefunden.", 404)
        return row

    def detail(self, did):
        row = self.row(did)
        data = self._zeile(row, werte=self.aufbewahrung())
        data["text"] = (row["text"] or "")[:6000]
        data["ablage"] = row["datei"] if row["zustand"] == "abgelegt" else None
        return data

    def datei(self, did):
        return self._pfad(self.row(did)["datei"])

    # ------------------------------------------------------------ Ändern
    def _felder(self, data, row):
        art = data.get("art") or row["art"] or "Sonstiges"
        if art not in ARTEN:
            raise FileError("Unbekannte Art.")
        aussteller = " ".join(str(data.get("aussteller", row["aussteller"]) or "").split())[:40] or None
        datum = str(data.get("datum", row["datum"]) or "") or None
        if datum:
            try:
                datetime.date.fromisoformat(datum)
            except ValueError:
                raise FileError("Das Datum ist ungültig (Jahr-Monat-Tag).") from None
        faellig = str(data.get("faellig", row["faellig"]) or "") or None
        if faellig:
            try:
                datetime.date.fromisoformat(faellig)
            except ValueError:
                raise FileError("Die Fälligkeit ist ungültig.") from None
        betrag = data.get("betrag", row["betrag"])
        if betrag in ("", None):
            betrag = None
        else:
            try:
                betrag = round(float(str(betrag).replace(",", ".")), 2)
            except ValueError:
                raise FileError("Der Betrag ist ungültig.") from None
            if not 0 <= betrag <= 10 ** 9:
                raise FileError("Der Betrag ist ungültig.")
        return art, aussteller, datum, betrag, faellig

    @staticmethod
    def _zusatz(data, row):
        gegenstand = " ".join(str(data.get("gegenstand", row["gegenstand"]) or "").split())[:60] or None
        garantie = str(data.get("garantie", row["garantie"]) or "") or None
        if garantie:
            try:
                datetime.date.fromisoformat(garantie)
            except ValueError:
                raise FileError("Das Garantieende ist ungültig.") from None
        return gegenstand, garantie

    def _ziel(self, datum, art, aussteller, ext, skip=None):
        year = (datum or datetime.date.today().isoformat())[:4]
        folder = os.path.join(self.base, year, ORDNER[art])
        os.makedirs(folder, exist_ok=True)
        name = dateiname(datum or datetime.date.today().isoformat(), aussteller, art, ext)
        stem, end = os.path.splitext(name)
        n = 1
        while os.path.exists(os.path.join(folder, name)) and os.path.join(folder, name) != skip:
            n += 1
            name = "%s_%d%s" % (stem, n, end)
        return os.path.join(folder, name)

    def ablegen(self, did, data):
        with self._lock:
            row = self.row(did)
            if row["zustand"] != "eingang":
                raise FileError("Dieses Dokument ist schon abgelegt.", 409)
            if row["duplikat"] and not data.get("trotzdem"):
                raise FileError("Dieses Dokument gibt es schon. Zum Ablegen „trotzdem behalten“ wählen.", 409)
            art, aussteller, datum, betrag, faellig = self._felder(data, row)
            gegenstand, garantie = self._zusatz(data, row)
            src = self._pfad(row["datei"])
            target = self._ziel(datum, art, aussteller, os.path.splitext(src)[1])
            os.rename(src, target)
            con = self._db()
            try:
                con.execute("UPDATE dok SET zustand='abgelegt', datei=?, art=?, aussteller=?, datum=?, betrag=?, faellig=?, gegenstand=?, garantie=? WHERE id=?",
                            (os.path.relpath(target, self.base), art, aussteller, datum, betrag, faellig, gegenstand, garantie, row["id"]))
                if aussteller and len(aussteller) >= 3 and aussteller.lower() != "unbekannt":
                    con.execute("INSERT INTO regel (schluessel, aussteller, art) VALUES (?, ?, ?) ON CONFLICT(schluessel) DO UPDATE SET aussteller=excluded.aussteller, art=excluded.art",
                                (aussteller.lower(), aussteller, art))
                con.commit()
            finally:
                con.close()
            return os.path.basename(target)

    def aendern(self, did, data):
        with self._lock:
            row = self.row(did)
            art, aussteller, datum, betrag, faellig = self._felder(data, row)
            gegenstand, garantie = self._zusatz(data, row)
            path = self._pfad(row["datei"])
            target = path
            if row["zustand"] == "abgelegt":
                target = self._ziel(datum, art, aussteller, os.path.splitext(path)[1], skip=path)
                if target != path:
                    os.rename(path, target)
            bezahlt = int(bool(data["bezahlt"])) if "bezahlt" in data else row["bezahlt"]
            con = self._db()
            try:
                con.execute("UPDATE dok SET datei=?, art=?, aussteller=?, datum=?, betrag=?, faellig=?, bezahlt=?, gegenstand=?, garantie=? WHERE id=?",
                            (os.path.relpath(target, self.base), art, aussteller, datum, betrag, faellig, bezahlt, gegenstand, garantie, row["id"]))
                con.commit()
            finally:
                con.close()

    def loeschen(self, did):
        with self._lock:
            row = self.row(did)
            try:
                os.unlink(self._pfad(row["datei"]))
            except FileNotFoundError:
                pass
            except OSError as error:
                raise FileError("Löschen ging nicht: %s" % error.strerror, 500) from None
            con = self._db()
            try:
                con.execute("DELETE FROM dok WHERE id=?", (row["id"],))
                con.commit()
            finally:
                con.close()

    def zusammenfuegen(self, ids):
        """Mehrere Eingangsdateien (Seiten, in der gewählten Reihenfolge) zu einer PDF verbinden."""
        try:
            ids = [int(i) for i in ids]
        except (TypeError, ValueError):
            raise FileError("Ungültige Auswahl.") from None
        if len(ids) < 2 or len(set(ids)) != len(ids) or len(ids) > 60:
            raise FileError("Bitte mindestens zwei verschiedene Seiten wählen (höchstens 60).")
        with self._lock:
            rows = [self.row(i) for i in ids]
            if any(r["zustand"] != "eingang" for r in rows):
                raise FileError("Nur Dateien aus dem Eingang lassen sich zusammenfügen.")
            paths = [self._pfad(r["datei"]) for r in rows]
            if any(p.lower().endswith(".pdf") for p in paths) and not shutil.which("pdfunite"):
                raise FileError("Zum Zusammenfügen von PDFs fehlt „pdfunite“ (Paket poppler-utils).", 501)
            try:
                from PIL import Image
            except ImportError:
                raise FileError("Zum Zusammenfügen von Bildern fehlt Pillow (Paket python3-pil).", 501) from None
            temp = tempfile.mkdtemp(prefix=".dokm-", dir=self.eingang)
            final = os.path.join(self.eingang, secrets.token_hex(6) + ".pdf")
            try:
                teile, bilder = [], []

                def leeren():
                    if bilder:
                        pdf = os.path.join(temp, "t%d.pdf" % len(teile))
                        bilder[0].save(pdf, "PDF", save_all=True, append_images=bilder[1:], resolution=200.0)
                        teile.append(pdf)
                        bilder.clear()

                for path in paths:
                    if path.lower().endswith(".pdf"):
                        leeren()
                        teile.append(path)
                    else:
                        with Image.open(path) as img:
                            for frame in range(getattr(img, "n_frames", 1)):
                                img.seek(frame)
                                bilder.append(img.convert("RGB"))
                leeren()
                if len(teile) == 1:
                    shutil.copyfile(teile[0], final)
                else:
                    done = self.run(["pdfunite"] + teile + [final], capture_output=True, text=True, timeout=300)
                    if done.returncode != 0:
                        raise FileError("Zusammenfügen fehlgeschlagen.", 500)
                digest = hashlib.sha256()
                with open(final, "rb") as handle:
                    for block in iter(lambda: handle.read(1 << 20), b""):
                        digest.update(block)
                size = os.path.getsize(final)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                if os.path.exists(final):
                    os.unlink(final)
                raise FileError("Zusammenfügen fehlgeschlagen: %s" % error, 500) from None
            except FileError:
                if os.path.exists(final):
                    os.unlink(final)
                raise
            finally:
                shutil.rmtree(temp, ignore_errors=True)
            name = os.path.splitext(rows[0]["original"])[0] + "_gesamt.pdf"
            new = self._eintragen(final, name, digest.hexdigest(), size)
            for row, path in zip(rows, paths):
                try:
                    os.unlink(path)
                except OSError:
                    pass
            con = self._db()
            try:
                con.executemany("DELETE FROM dok WHERE id=?", [(r["id"],) for r in rows])
                con.commit()
            finally:
                con.close()
            return new

    def export(self, jahr="", art=""):
        """ZIP für den Steuerberater: Übersicht.csv (Excel-tauglich) und die Dokumente nach Art sortiert.
        Gibt (Ordner, Zipdatei, Anzahl) zurück; der Aufrufer löscht den Ordner nach dem Senden."""
        if jahr and not re.fullmatch(r"\d{4}", jahr):
            raise FileError("Ungültiges Jahr.")
        if art and art not in ARTEN:
            raise FileError("Ungültige Art.")
        sql, args = "SELECT * FROM dok WHERE zustand='abgelegt'", []
        if jahr:
            sql += " AND substr(coalesce(datum, ''), 1, 4)=?"; args.append(jahr)
        if art:
            sql += " AND art=?"; args.append(art)
        con = self._db()
        try:
            rows = con.execute(sql + " ORDER BY coalesce(datum, ''), id", args).fetchall()
        finally:
            con.close()
        if not rows:
            raise FileError("Dazu gibt es keine Dokumente.", 404)

        def zelle(value):
            text = "" if value is None else str(value)
            return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text

        out = io.StringIO()
        writer = csv.writer(out, delimiter=";", lineterminator="\r\n")
        writer.writerow(["Datum", "Aussteller", "Art", "Betrag (EUR)", "Fällig am", "Bezahlt", "Datei"])
        total, folder = 0.0, tempfile.mkdtemp(prefix=".export-", dir=self.base)
        name = "Dokumente-%s%s.zip" % (jahr or "alle", "-" + art if art else "")
        target = os.path.join(folder, name)
        try:
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as archive:
                count = 0
                for row in rows:
                    try:
                        real = self._pfad(row["datei"])
                    except FileError:
                        continue
                    if not os.path.isfile(real):
                        continue
                    inner = "%s/%s" % (ORDNER.get(row["art"], "Sonstiges"), os.path.basename(real))
                    archive.write(real, inner)
                    count += 1
                    total += row["betrag"] or 0
                    writer.writerow([row["datum"] or "", zelle(row["aussteller"]), zelle(row["art"]),
                                     ("%.2f" % row["betrag"]).replace(".", ",") if row["betrag"] is not None else "",
                                     row["faellig"] or "", "ja" if row["bezahlt"] else "nein", inner])
                writer.writerow([])
                writer.writerow(["Summe", "", "", ("%.2f" % total).replace(".", ","), "", "", "%d Dokumente" % count])
                archive.writestr("Uebersicht.csv", "\ufeff" + out.getvalue())
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return folder, target, count

    def regel_loeschen(self, schluessel):
        con = self._db()
        try:
            con.execute("DELETE FROM regel WHERE schluessel=?", (str(schluessel),))
            con.commit()
        finally:
            con.close()
