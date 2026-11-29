"""Benutzerkonten der Weboberfläche. Netzwerkkonten legt ein root-Dienst danach an.

Der Hauptadministrator „basalt“ steht weiter in auth.json, alle anderen in
benutzer.json. Passwörter für Samba werden nur über ein Verzeichnis im
Arbeitsspeicher (run_dir) an den root-Dienst übergeben und dort sofort gelöscht.
"""
import copy
import grp
import json
import os
import pwd
import re
import secrets
import threading
import time

from . import auth
from .files import FileError

NAME = re.compile(r"[a-z][a-z0-9_-]{1,30}")
MAIN = "basalt"
ADMIN, USER = "admin", "benutzer"
ROLES = (ADMIN, USER)
MAX_USERS = 50
GROUP = "mastiff-netz"                 # Kennzeichen der von MastiffOS angelegten Linux-Konten
GECOS = "MastiffOS-Benutzer"


def valid_name(name):
    return isinstance(name, str) and bool(NAME.fullmatch(name))


def usable_password(password):
    return (isinstance(password, str) and auth.MIN_LENGTH <= len(password) <= 1024
            and not any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in password))


def check_password(password):
    if not usable_password(password):
        raise FileError("Das Passwort braucht mindestens %d Zeichen und darf keine Steuerzeichen enthalten."
                        % auth.MIN_LENGTH)


def system_name_taken(name):
    """Gehört der Name schon einem Konto oder einer Gruppe, die MastiffOS nicht angelegt hat?"""
    try:
        entry = pwd.getpwnam(name)
    except KeyError:
        try:
            grp.getgrnam(name)
        except KeyError:
            return False
        return True
    return entry.pw_gecos.split(",")[0] != GECOS


def sanitize(data):
    """Nur Einträge mit erwartetem Aufbau. ValueError, wenn die Datei als Ganzes nicht stimmt."""
    if not isinstance(data, dict) or not isinstance(data.get("benutzer"), dict):
        raise ValueError("Aufbau unbekannt")
    users = {}
    for name, item in list(data["benutzer"].items())[:MAX_USERS]:
        if (valid_name(name) and name != MAIN and isinstance(item, dict) and item.get("rolle") in ROLES
                and all(isinstance(item.get(k), str) for k in ("salt", "hash", "stand"))):
            users[name] = {"rolle": item["rolle"], "aktiv": item.get("aktiv") is True,
                           "salt": item["salt"], "hash": item["hash"], "stand": item["stand"]}
    rev = data.get("rev")
    return {"rev": rev if isinstance(rev, int) else 0, "benutzer": users}


class Users:
    def __init__(self, state_dir, run_dir=None, changed=lambda: None, taken=system_name_taken):
        self.main_file = os.path.join(state_dir, "auth.json")
        self.file = os.path.join(state_dir, "benutzer.json")
        self.run_dir = run_dir
        self.changed = changed             # stößt den root-Dienst an
        self.taken = taken
        self._lock = threading.Lock()

    # ---- Lesen --------------------------------------------------------
    def _load(self):
        try:
            with open(self.file, encoding="utf-8") as handle:
                return sanitize(json.load(handle))
        except FileNotFoundError:
            return {"rev": 0, "benutzer": {}}

    def load(self):
        try:
            return self._load()
        except (OSError, ValueError):
            return {"rev": 0, "benutzer": {}}   # dann kann sich nur der Hauptadministrator anmelden

    def rev(self):
        return self.load()["rev"]

    def get(self, name):
        if name == MAIN:
            try:
                info = os.stat(self.main_file)
                with open(self.main_file, encoding="utf-8") as handle:
                    data = json.load(handle)
                return {"name": MAIN, "rolle": ADMIN, "aktiv": True, "salt": data["salt"], "hash": data["hash"],
                        "stand": "%d-%d" % (info.st_ino, info.st_mtime_ns)}
            except (OSError, ValueError, KeyError, TypeError):
                return None
        entry = self.load()["benutzer"].get(name) if isinstance(name, str) else None
        return dict(entry, name=name) if entry else None

    def listing(self):
        rows = [{"name": MAIN, "rolle": ADMIN, "aktiv": True, "haupt": True}]
        for name, item in sorted(self.load()["benutzer"].items()):
            rows.append({"name": name, "rolle": item["rolle"], "aktiv": item["aktiv"], "haupt": False})
        return rows

    # ---- Ändern -------------------------------------------------------
    def _open(self):
        try:
            return self._load()
        except (OSError, ValueError):      # nie eine unlesbare Datei überschreiben
            raise FileError("Die Benutzerdatei ist beschädigt. Es wird nichts geändert.", 500) from None

    def _save(self, data):
        data["rev"] += 1
        tmp = self.file + ".neu"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, self.file)

    def _save_with_password(self, data, previous, name, password):
        """Erst die Liste, dann das Passwort: der root-Dienst soll den Namen schon kennen."""
        self._save(data)
        try:
            self._handover(name, password)
        except FileError:
            self._save(dict(previous, rev=data["rev"]))
            raise
        self.changed()

    def _handover(self, name, password):
        """Passwort für das Netzwerkkonto an den root-Dienst übergeben (nur im Arbeitsspeicher)."""
        if not self.run_dir:
            return
        target = os.path.join(self.run_dir, "auftrag-%020d-%s.json" % (time.time_ns(), secrets.token_hex(4)))
        temp = os.path.join(self.run_dir, ".neu-" + secrets.token_hex(8))
        try:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"name": name, "passwort": password}, handle)
            os.rename(temp, target)
        except OSError:
            raise FileError("Das Netzwerkpasswort konnte nicht übergeben werden. Nichts wurde geändert.", 500) from None

    @staticmethod
    def _secret(password):
        salt = os.urandom(16)
        return {"salt": salt.hex(), "hash": auth._hash(password, salt).hex(), "stand": secrets.token_hex(8)}

    @staticmethod
    def _entry(data, name):
        entry = data["benutzer"].get(name)
        if not entry:
            raise FileError("Benutzer nicht gefunden.", 404)
        return entry

    def add(self, name, password, role):
        if not valid_name(name):
            raise FileError("Name: 2 bis 31 Zeichen, Kleinbuchstaben, Ziffern, - und _, beginnt mit Buchstabe.")
        if role not in ROLES:
            raise FileError("Unbekannte Rolle.")
        check_password(password)
        with self._lock:
            data = self._open()
            if name == MAIN or name in data["benutzer"]:
                raise FileError("Diesen Benutzer gibt es schon.", 409)
            if len(data["benutzer"]) >= MAX_USERS:
                raise FileError("Mehr als %d Benutzer sind nicht möglich." % MAX_USERS)
            if self.taken(name):
                raise FileError("Diesen Namen benutzt das System selbst. Bitte einen anderen wählen.", 409)
            previous = copy.deepcopy(data)
            data["benutzer"][name] = dict(self._secret(password), rolle=role, aktiv=True)
            self._save_with_password(data, previous, name, password)

    def update(self, name, role=None, active=None):
        if role is not None and role not in ROLES:
            raise FileError("Unbekannte Rolle.")
        if name == MAIN:
            raise FileError("Der Hauptadministrator lässt sich nicht ändern.", 403)
        with self._lock:
            data = self._open()
            entry = self._entry(data, name)
            if role is not None:
                entry["rolle"] = role
            if active is not None:
                entry["aktiv"] = active is True
            entry["stand"] = secrets.token_hex(8)      # meldet den Benutzer ab
            self._save(data)
            self.changed()

    def set_password(self, name, password):
        check_password(password)
        with self._lock:
            if name == MAIN:
                self._handover(name, password)
                auth.set_password(self.main_file, password)
                self.changed()
                return
            data = self._open()
            previous = copy.deepcopy(data)
            self._entry(data, name).update(self._secret(password))
            self._save_with_password(data, previous, name, password)

    def remove(self, name):
        if name == MAIN:
            raise FileError("Der Hauptadministrator lässt sich nicht löschen.", 403)
        with self._lock:
            data = self._open()
            self._entry(data, name)
            del data["benutzer"][name]
            self._save(data)
            self.changed()
