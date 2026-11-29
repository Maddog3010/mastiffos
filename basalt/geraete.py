"""Gekoppelte Geräte (zum Beispiel die iOS-App).

Ablauf: Ein Administrator erzeugt am PC einen Kopplungscode (gilt 5 Minuten, ein Mal). Die App
tauscht ihn gegen einen eigenen Schlüssel, der nur auf dem Gerät liegt. Im NAS steht nur ein
Fingerabdruck (SHA-256) des Schlüssels. Jedes Gerät lässt sich einzeln sperren. Geräteschlüssel
dürfen nur lesen und gelten nur für die Seiten unter /api/app/.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time

from .files import FileError

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"     # ohne 0, O, 1, I
CODE_LENGTH = 10
CODE_SECONDS = 300
MAX_TRIES = 5
MAX_DEVICES = 20
TOUCH_SECONDS = 300
NAME = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class Geraete:
    def __init__(self, state_dir, clock=time.time):
        self.path = os.path.join(state_dir, "geraete.json")
        self.clock = clock
        self._lock = threading.Lock()
        self._code = None            # {"hash", "ablauf", "versuche", "von"}
        self._touched = {}

    # ---- Datei -----------------------------------------------------------
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return []
        rows = data.get("geraete") if isinstance(data, dict) else None
        good = []
        for row in rows if isinstance(rows, list) else []:
            if isinstance(row, dict) and all(isinstance(row.get(k), str) for k in ("id", "name", "hash")):
                good.append(row)
        return good

    def _save(self, rows):
        tmp = self.path + ".neu"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"geraete": rows}, handle)
        os.replace(tmp, self.path)

    # ---- Kopplung ----------------------------------------------------------
    def start(self, admin):
        """Neuer Code; ein älterer wird ungültig. Gibt (Code, Ablaufzeit) zurück."""
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        expires = int(self.clock()) + CODE_SECONDS
        with self._lock:
            if len(self._load()) >= MAX_DEVICES:
                raise FileError("Es sind schon %d Geräte gekoppelt. Bitte erst eines entfernen." % MAX_DEVICES, 409)
            self._code = {"hash": _digest(code), "ablauf": expires, "versuche": 0, "von": admin}
        return code, expires

    def cancel(self):
        with self._lock:
            self._code = None

    def pending(self):
        with self._lock:
            if self._code and self._code["ablauf"] > self.clock():
                return {"ablauf": self._code["ablauf"]}
            self._code = None
            return None

    def pair(self, code, name):
        """Tauscht den Code gegen einen Geräteschlüssel. Gibt (Schlüssel, Gerätekennung, Admin) zurück."""
        if not isinstance(code, str) or not isinstance(name, str):
            raise FileError("Ungültige Anfrage.")
        name = NAME.sub(" ", name).strip()[:40]
        if not name:
            raise FileError("Bitte dem Gerät einen Namen geben.")
        code = code.replace("-", "").replace(" ", "").upper()
        with self._lock:
            entry = self._code
            if not entry or entry["ablauf"] <= self.clock():
                self._code = None
                raise FileError("Der Kopplungscode ist abgelaufen oder wurde nicht erzeugt.", 403)
            entry["versuche"] += 1
            if not hmac.compare_digest(_digest(code), entry["hash"]):
                if entry["versuche"] >= MAX_TRIES:
                    self._code = None
                    raise FileError("Zu viele falsche Eingaben. Bitte einen neuen Code erzeugen.", 403)
                raise FileError("Der Kopplungscode stimmt nicht.", 403)
            self._code = None                       # gilt nur ein Mal
            rows = self._load()
            if len(rows) >= MAX_DEVICES:
                raise FileError("Es sind schon %d Geräte gekoppelt." % MAX_DEVICES, 409)
            token = secrets.token_urlsafe(32)
            ident = secrets.token_hex(4)
            now = int(self.clock())
            rows.append({"id": ident, "name": name, "hash": _digest(token), "erstellt": now, "zuletzt": now,
                         "von": entry["von"]})
            self._save(rows)
            return token, ident, entry["von"]

    # ---- Benutzung -----------------------------------------------------------
    def check(self, token):
        """Das Gerät zum Schlüssel (ohne Hash) oder None."""
        if not isinstance(token, str) or not 20 <= len(token) <= 100:
            return None
        wanted = _digest(token)
        with self._lock:
            for row in self._load():
                if hmac.compare_digest(row["hash"], wanted):
                    now = self.clock()
                    if now - self._touched.get(row["id"], 0) > TOUCH_SECONDS:
                        self._touched[row["id"]] = now
                        rows = self._load()
                        for other in rows:
                            if other["id"] == row["id"]:
                                other["zuletzt"] = int(now)
                        self._save(rows)
                    return {k: v for k, v in row.items() if k != "hash"}
        return None

    def listing(self):
        with self._lock:
            return [{k: v for k, v in row.items() if k != "hash"} for row in self._load()]

    def remove(self, ident):
        with self._lock:
            rows = self._load()
            left = [r for r in rows if r["id"] != ident]
            if len(left) == len(rows):
                raise FileError("Gerät nicht gefunden.", 404)
            self._save(left)
            self._touched.pop(ident, None)
        return next(r["name"] for r in rows if r["id"] == ident)

    def unused(self, days=90):
        """Geräte, die sich seit langem nicht gemeldet haben."""
        limit = self.clock() - days * 86400
        return [r for r in self.listing() if r.get("zuletzt", 0) < limit]


def pairing_uri(host, address, port, fingerprint, code):
    """Inhalt des QR-Codes. Der Fingerabdruck der eigenen Zertifizierungsstelle schützt vor falschen Geräten."""
    from urllib.parse import quote
    parts = [("h", host), ("a", address), ("p", str(port)), ("f", fingerprint), ("c", code)]
    return "mastiffos://koppeln?" + "&".join("%s=%s" % (k, quote(v, safe="")) for k, v in parts if v)
