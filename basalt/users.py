"""Benutzerkonten der Weboberfläche. Netzwerkkonten legt ein root-Dienst danach an.

Der Hauptadministrator „basalt“ steht weiter in auth.json, alle anderen in
benutzer.json. Passwörter für Samba werden nur über ein Verzeichnis im
Arbeitsspeicher (run_dir) an den root-Dienst übergeben und dort sofort gelöscht.
"""
import copy
import datetime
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
MAX_GROUPS = 30
PREFIX = "@"                      # Rechte einer Gruppe stehen unter „@name“ bei der Freigabe
MAX_QUOTA_GB = 1000000
RIGHT_ORDER = {"": 0, "lesen": 1, "schreiben": 2}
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
            member = item.get("gruppen")
            users[name] = {"rolle": item["rolle"], "aktiv": item.get("aktiv") is True,
                           "salt": item["salt"], "hash": item["hash"], "stand": item["stand"],
                           "aendern": item.get("aendern") is True,
                           "gruppen": sorted({g for g in member if valid_name(g)})[:MAX_GROUPS] if isinstance(member, list) else []}
    groups = {}
    raw = data.get("gruppen")
    for name, item in list((raw if isinstance(raw, dict) else {}).items())[:MAX_GROUPS]:
        if valid_name(name):
            info = item.get("info") if isinstance(item, dict) else ""
            groups[name] = {"info": info[:120] if isinstance(info, str) else ""}
    rev = data.get("rev")
    return {"rev": rev if isinstance(rev, int) else 0, "benutzer": users, "gruppen": groups}


class Users:
    def __init__(self, state_dir, run_dir=None, changed=lambda: None, taken=system_name_taken):
        self.main_file = os.path.join(state_dir, "auth.json")
        self.file = os.path.join(state_dir, "benutzer.json")
        self.info_file = os.path.join(state_dir, "benutzer-info.json")
        self._info_cache = (None, {})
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
            return {"rev": 0, "benutzer": {}, "gruppen": {}}

    def load(self):
        try:
            return self._load()
        except (OSError, ValueError):
            return {"rev": 0, "benutzer": {}, "gruppen": {}}   # dann kann sich nur der Hauptadministrator anmelden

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
        if not entry:
            return None
        entry = dict(entry, name=name)
        if self.expired(name):
            entry["aktiv"] = False
        return entry

    def listing(self):
        rows = [dict({"name": MAIN, "rolle": ADMIN, "aktiv": True, "haupt": True, "abgelaufen": False}, **self.profile(MAIN))]
        for name, item in sorted(self.load()["benutzer"].items()):
            rows.append(dict({"name": name, "rolle": item["rolle"], "aktiv": item["aktiv"], "haupt": False,
                              "abgelaufen": self.expired(name), "gruppen": item["gruppen"], "aendern": item["aendern"]}, **self.profile(name)))
        return rows

    # ---- Profil (Anzeigename, Notiz, Ablauf, letzte Anmeldung) ---------
    def _info(self):
        """Eigene Datei ohne Versionszähler: Profiländerungen betreffen den root-Dienst nicht."""
        try:
            stamp = os.stat(self.info_file).st_mtime_ns
        except OSError:
            return {}
        if self._info_cache[0] == stamp:
            return self._info_cache[1]
        try:
            with open(self.info_file, encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError):
            raw = {}
        data = {}
        if isinstance(raw, dict):
            for name, item in raw.items():
                if isinstance(item, dict) and (name == MAIN or valid_name(name)):
                    data[name] = {k: item[k] for k in ("anzeige", "notiz", "ablauf") if isinstance(item.get(k), str)}
                    for k in ("zuletzt", "erstellt", "kontingent_gb"):
                        if isinstance(item.get(k), int) and not isinstance(item.get(k), bool):
                            data[name][k] = item[k]
        self._info_cache = (stamp, data)
        return data

    def _write_info(self, data):
        tmp = self.info_file + ".neu"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, self.info_file)

    def profile(self, name):
        item = self._info().get(name, {})
        return {"anzeige": item.get("anzeige", ""), "notiz": item.get("notiz", ""), "ablauf": item.get("ablauf", ""),
                "zuletzt": item.get("zuletzt"), "erstellt": item.get("erstellt"), "kontingent_gb": item.get("kontingent_gb", 0)}

    def expired(self, name, today=None):
        day = self._info().get(name, {}).get("ablauf")
        if not day or name == MAIN:
            return False
        return day < (today or datetime.date.today().isoformat())

    def set_profile(self, name, display=None, note=None, expiry=None):
        if name == MAIN:
            raise FileError("Der Hauptadministrator lässt sich nicht ändern.", 403)
        if display is not None and (not isinstance(display, str) or len(display.strip()) > 60 or any(ord(c) < 32 for c in display)):
            raise FileError("Der Anzeigename darf höchstens 60 Zeichen haben.")
        if note is not None and (not isinstance(note, str) or len(note) > 300 or any(ord(c) < 32 and c not in "\n" for c in note)):
            raise FileError("Die Notiz darf höchstens 300 Zeichen haben.")
        if expiry:
            try:
                if not isinstance(expiry, str) or len(expiry) != 10:
                    raise ValueError
                datetime.date.fromisoformat(expiry)
            except ValueError:
                raise FileError("Ablaufdatum: Jahr-Monat-Tag, zum Beispiel 2027-06-30.") from None
        with self._lock:
            if name not in self._load()["benutzer"]:
                raise FileError("Benutzer nicht gefunden.", 404)
            data = copy.deepcopy(self._info())
            item = data.setdefault(name, {})
            for key, value in (("anzeige", display.strip() if isinstance(display, str) else None), ("notiz", note), ("ablauf", expiry)):
                if value is None:
                    continue
                if value:
                    item[key] = value
                else:
                    item.pop(key, None)
            self._write_info(data)

    def touch(self, name, now=None):
        """Merkt sich die letzte Anmeldung (höchstens einmal je Minute geschrieben)."""
        now = int(now or time.time())
        with self._lock:
            data = copy.deepcopy(self._info())
            item = data.setdefault(name, {})
            if now - item.get("zuletzt", 0) < 60:
                return
            item["zuletzt"] = now
            try:
                self._write_info(data)
            except OSError:
                pass

    def _forget_info(self, name):
        data = copy.deepcopy(self._info())
        if data.pop(name, None) is not None:
            self._write_info(data)

    # ---- Gruppen ------------------------------------------------------
    def groups(self):
        data = self.load()
        return [{"name": g, "info": item["info"], "mitglieder": sorted(n for n, u in data["benutzer"].items() if g in u["gruppen"])}
                for g, item in sorted(data["gruppen"].items())]

    def add_group(self, name, info=""):
        if not valid_name(name):
            raise FileError("Gruppenname: 2 bis 31 Zeichen, Kleinbuchstaben, Ziffern, - und _, beginnt mit Buchstabe.")
        if not isinstance(info, str) or len(info) > 120:
            raise FileError("Die Beschreibung darf höchstens 120 Zeichen haben.")
        with self._lock:
            data = self._open()
            if name in data["gruppen"]:
                raise FileError("Diese Gruppe gibt es schon.", 409)
            if len(data["gruppen"]) >= MAX_GROUPS:
                raise FileError("Mehr als %d Gruppen sind nicht möglich." % MAX_GROUPS)
            data["gruppen"][name] = {"info": info.strip()}
            self._save(data)
            self.changed()

    def remove_group(self, name):
        with self._lock:
            data = self._open()
            if name not in data["gruppen"]:
                raise FileError("Gruppe nicht gefunden.", 404)
            del data["gruppen"][name]
            for item in data["benutzer"].values():
                if name in item["gruppen"]:
                    item["gruppen"].remove(name)
            self._save(data)
            self.changed()

    def set_groups(self, name, groups):
        if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
            raise FileError("Ungültige Gruppenliste.")
        with self._lock:
            data = self._open()
            entry = self._entry(data, name)
            unknown = [g for g in groups if g not in data["gruppen"]]
            if unknown:
                raise FileError("Unbekannte Gruppe: %s." % unknown[0], 404)
            entry["gruppen"] = sorted(set(groups))
            self._save(data)
            self.changed()

    @staticmethod
    def effective(rights, entry):
        """Höchstes Recht aus eigenem Eintrag und den Gruppen. rights: share["rechte"], entry: Benutzer mit "name"/"gruppen"."""
        best = rights.get(entry["name"], "")
        for group in entry.get("gruppen") or ():
            other = rights.get(PREFIX + group, "")
            if RIGHT_ORDER.get(other, 0) > RIGHT_ORDER.get(best, 0):
                best = other
        return best

    # ---- Kontingent (nur Anzeige und Prüfung, keine Passwortdatei) ---------
    def set_quota(self, name, gb):
        if name == MAIN:
            raise FileError("Der Hauptadministrator hat kein Kontingent.", 403)
        if isinstance(gb, bool) or not isinstance(gb, int) or not 0 <= gb <= MAX_QUOTA_GB:
            raise FileError("Das Kontingent ist eine ganze Zahl von 0 bis %d GB (0 = unbegrenzt)." % MAX_QUOTA_GB)
        with self._lock:
            if name not in self._load()["benutzer"]:
                raise FileError("Benutzer nicht gefunden.", 404)
            data = copy.deepcopy(self._info())
            item = data.setdefault(name, {})
            if gb:
                item["kontingent_gb"] = gb
            else:
                item.pop("kontingent_gb", None)
            self._write_info(data)

    def quota_bytes(self, name):
        gb = self._info().get(name, {}).get("kontingent_gb", 0)
        return gb * 1000 ** 3 if isinstance(gb, int) else 0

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

    def add(self, name, password, role, must_change=False):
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
            data["benutzer"][name] = dict(self._secret(password), rolle=role, aktiv=True, aendern=must_change is True, gruppen=[])
            self._save_with_password(data, previous, name, password)
            info = copy.deepcopy(self._info())
            info[name] = {"erstellt": int(time.time())}       # ein neues Konto erbt kein altes Profil
            try:
                self._write_info(info)
            except OSError:
                pass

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

    def set_password(self, name, password, must_change=False):
        check_password(password)
        with self._lock:
            if name == MAIN:
                self._handover(name, password)
                auth.set_password(self.main_file, password)
                self.changed()
                return
            data = self._open()
            previous = copy.deepcopy(data)
            self._entry(data, name).update(self._secret(password), aendern=must_change is True)
            self._save_with_password(data, previous, name, password)

    def set_must_change(self, name, value):
        if name == MAIN:
            raise FileError("Der Hauptadministrator lässt sich nicht ändern.", 403)
        with self._lock:
            data = self._open()
            self._entry(data, name)["aendern"] = value is True
            self._save(data)
            self.changed()

    def remove(self, name):
        if name == MAIN:
            raise FileError("Der Hauptadministrator lässt sich nicht löschen.", 403)
        with self._lock:
            data = self._open()
            self._entry(data, name)
            del data["benutzer"][name]
            self._save(data)
            try:
                self._forget_info(name)
            except OSError:
                pass
            self.changed()
