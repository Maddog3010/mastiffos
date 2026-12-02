"""Passwortprüfung (scrypt) und Sitzungen im Arbeitsspeicher."""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time

N, R, P = 2 ** 14, 8, 1          # braucht rund 16 MB je Prüfung
MIN_LENGTH = 8
SESSION_SECONDS = 12 * 3600
MAX_FAILS = 5                    # je Adresse und Benutzername
MAX_ADDRESS_FAILS = 20           # je Adresse über alle Namen
FORGET_SECONDS = 15 * 60
LOCK_SECONDS = 60


def _hash(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=32)


def set_password(path, password):
    if len(password) < MIN_LENGTH:
        raise ValueError("Das Passwort braucht mindestens %d Zeichen." % MIN_LENGTH)
    salt = os.urandom(16)
    data = {"salt": salt.hex(), "hash": _hash(password, salt).hex()}
    tmp = path + ".neu"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        json.dump(data, handle)
    os.replace(tmp, path)


class Auth:
    def __init__(self, path, users=None, clock=time.monotonic):
        if users is None:
            from .users import Users           # hier, weil users dieses Modul benutzt
            users = Users(os.path.dirname(path))
        self.users = users
        self.clock = clock
        self._sessions = {}      # Token -> (Ablauf, Name, Stand des Kontos)
        self._fails = {}         # (Adresse, Name|None) -> (Anzahl, gesperrt bis, zuletzt)
        self._lock = threading.Lock()
        self._hashing = threading.Lock()

    def locked_for(self, address, name="basalt"):
        with self._lock:
            until = max(self._fails.get(key, (0, 0, 0))[1] for key in ((address, name), (address, None)))
            return max(0, int(until - self.clock() + 0.999))

    def _failed(self, address, name):
        now = self.clock()
        self._fails = {k: v for k, v in self._fails.items() if max(v[1], v[2] + FORGET_SECONDS) > now}
        for key, limit in (((address, name), MAX_FAILS), ((address, None), MAX_ADDRESS_FAILS)):
            count = self._fails.get(key, (0, 0, 0))[0] + 1
            until = now + LOCK_SECONDS if count >= limit else 0
            self._fails[key] = (0 if until else count, until, now)

    def confirm(self, address, password, name="basalt"):
        """Prüft das Passwort erneut, mit derselben Sperre bei Fehlversuchen."""
        token = self.login(address, password, name)
        self.logout(token)
        return token is not None

    def login(self, address, password, name="basalt"):
        """Gibt ein Sitzungs-Token zurück oder None."""
        with self._hashing:      # nie mehrere teure Prüfungen gleichzeitig
            if self.locked_for(address, name):
                return None
            user = self.users.get(name)
            try:
                # auch bei unbekanntem Namen rechnen, damit die Dauer nichts verrät
                salt = bytes.fromhex(user["salt"]) if user else bytes(16)
                expected = bytes.fromhex(user["hash"]) if user else bytes(32)
                good = hmac.compare_digest(_hash(password, salt), expected) and bool(user and user["aktiv"])
            except (ValueError, UnicodeError):
                good = False
            with self._lock:
                if not good:
                    self._failed(address, name)
                    return None
                # nur der eigene Zähler: ein fremdes Konto hebt keine Sperre auf
                self._fails.pop((address, name), None)
                now = self.clock()
                self._sessions = {k: v for k, v in self._sessions.items() if v[0] > now}
                token = secrets.token_urlsafe(32)
                self._sessions[token] = (now + SESSION_SECONDS, name, user["stand"])
            touch = getattr(self.users, "touch", None)
            if touch:
                try:
                    touch(name)
                except Exception:               # Anzeige, darf die Anmeldung nie verhindern
                    pass
            return token

    def check(self, token):
        """{"name", "rolle"} der Sitzung oder None. Änderungen am Konto melden ab."""
        with self._lock:
            entry = self._sessions.get(token or "")
        if not entry or entry[0] <= self.clock():
            return None
        user = self.users.get(entry[1])
        if not user or not user["aktiv"] or user["stand"] != entry[2]:
            return None
        return {"name": user["name"], "rolle": user["rolle"], "gruppen": user.get("gruppen", []), "aendern": user.get("aendern") is True}

    def logout(self, token):
        with self._lock:
            self._sessions.pop(token or "", None)
