"""Netzwerkfreigaben: Die Oberfläche beschreibt sie, ein root-Dienst setzt sie um."""
import json
import os
import re
import threading
import time

from . import users
from .files import FileError

NAME = re.compile(r"[A-Za-zÄÖÜäöüß0-9](?:[A-Za-zÄÖÜäöüß0-9 _-]{0,38}[A-Za-zÄÖÜäöüß0-9_-])?")
RESERVED = {"global", "homes", "printers", "print$", "ipc$"}
DEFAULT_FOLDERS = ("Fotos", "Videos", "Dokumente", "Backups")
RIGHTS = ("lesen", "schreiben")


def _gb(value):
    """Höchstgröße für Mac-Backups in GB, 0 = unbegrenzt."""
    return value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100000 else 0


def clean_clients(values):
    """Liste erlaubter Rechner für NFS: nur IP-Adressen oder Netze (kein Name, kein Platzhalter), sonst FileError."""
    import ipaddress
    if not isinstance(values, list) or len(values) > 16:
        raise FileError("Bitte höchstens 16 Rechner oder Netze angeben.")
    out = []
    for value in values:
        if not isinstance(value, str) or not value.strip() or len(value) > 64:
            raise FileError("Ungültige Adresse.")
        try:
            net = ipaddress.ip_network(value.strip(), strict=False)
        except ValueError:
            raise FileError("„%s“ ist keine IP-Adresse und kein Netz wie 192.168.1.0/24." % value.strip()[:40]) from None
        if net.prefixlen < (16 if net.version == 4 else 48):
            raise FileError("Das Netz „%s“ ist zu groß. Erlaubt sind höchstens /16 (IPv4) bzw. /48 (IPv6)." % net)
        text = str(net.network_address) if net.prefixlen == net.max_prefixlen else str(net)
        if text not in out:
            out.append(text)
    return out


def _clients(values):
    try:
        return clean_clients(values)
    except FileError:
        return []


def valid_name(name):
    return isinstance(name, str) and bool(NAME.fullmatch(name)) and name.casefold() not in RESERVED


def sanitize(data):
    """Nimmt nur an, was genau dem erwarteten Aufbau entspricht."""
    result, seen = [], set()
    items = data.get("freigaben") if isinstance(data, dict) else None
    for item in (items if isinstance(items, list) else [])[:64]:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not valid_name(name) or name.casefold() in seen:
            continue
        seen.add(name.casefold())
        rights = item.get("rechte") if isinstance(item.get("rechte"), dict) else {}
        result.append({"name": name, "aktiv": item.get("aktiv") is True,
                       "nur_lesen": item.get("nur_lesen") is True,
                       "zeitmaschine": item.get("zeitmaschine") is True,
                       "tm_gb": _gb(item.get("tm_gb")),
                       "grenze_gb": _gb(item.get("grenze_gb")),
                       "nfs": _clients(item.get("nfs")),
                       "nfs_schreiben": item.get("nfs_schreiben") is True,
                       "rechte": {u: r for u, r in list(rights.items())[:users.MAX_USERS]
                                  if (users.valid_name(u[1:] if u.startswith(users.PREFIX) else u) and u != users.MAIN) and r in RIGHTS}})
    rev = data.get("rev") if isinstance(data, dict) else 0
    return {"rev": rev if isinstance(rev, int) else 0, "freigaben": result}


class Shares:
    def __init__(self, store, state_dir, status_dir, users_rev=lambda: 0):
        self.store = store
        self.users_rev = users_rev
        self.file = os.path.join(state_dir, "freigaben.json")
        self.trigger = os.path.join(state_dir, "anwenden")
        self.status_file = os.path.join(status_dir, "freigaben.json")
        self._lock = threading.Lock()

    def load(self):
        try:
            with open(self.file, encoding="utf-8") as handle:
                return sanitize(json.load(handle))
        except (OSError, ValueError):
            return {"rev": 0, "freigaben": []}

    def _save(self, data):
        data["rev"] += 1
        tmp = self.file + ".neu"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        os.replace(tmp, self.file)
        self.request_apply()

    def request_apply(self):
        # direkt schreiben und schließen: darauf reagiert die systemd-Path-Unit
        with open(self.trigger, "w") as handle:
            handle.write("1\n")

    def status(self):
        try:
            with open(self.status_file, encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, ValueError):
            return None

    def overview(self):
        data, status = self.load(), self.status() or {}
        applied = status.get("rev") == data["rev"] and status.get("benutzer_rev", 0) == self.users_rev()
        problems = status.get("probleme") or {}
        if not applied:
            self._retry()
        for share in data["freigaben"]:
            share["vorhanden"] = os.path.isdir(os.path.join(self.store.root, share["name"]))
            share["problem"] = problems.get(share["name"])
            share["belegt"] = self.store.share_bytes(share["name"]) if share["vorhanden"] else 0
            share["tm_aktiv"] = applied and share["name"] in (status.get("zeitmaschine") or {}).get("freigaben", [])
        return {"freigaben": data["freigaben"], "nfs_moeglich": (status.get("nfs") or {}).get("moeglich") if applied else None,
                "nfs_fehler": (status.get("nfs") or {}).get("fehler") if applied else None,
                "zeitmaschine_moeglich": (status.get("zeitmaschine") or {}).get("moeglich") if applied else None, "uebernommen": applied,
                "fehler": status.get("fehler") if applied else None,
                "konten": status.get("konten") or {} if applied else {},
                "netz_papierkorb": status.get("netz_papierkorb") if applied else None}

    def _retry(self, after=10):
        try:
            if time.time() - os.path.getmtime(self.trigger) > after:
                self.request_apply()
        except OSError:
            pass

    def protects(self, rel):
        """Name der Freigabe, falls rel ihr Hauptordner ist."""
        rel = rel.strip("/")
        return next((s["name"] for s in self.load()["freigaben"] if s["name"] == rel), None)

    def add(self, name):
        if not valid_name(name):
            raise FileError("Erlaubt sind Buchstaben, Ziffern, Leerzeichen, - und _ (höchstens 40).")
        with self._lock:
            data = self.load()
            if any(s["name"].casefold() == name.casefold() for s in data["freigaben"]):
                raise FileError("Diese Freigabe gibt es schon.", 409)
            self.store.resolve("")
            path = os.path.join(self.store.root, name)
            if os.path.islink(path) or (os.path.exists(path) and not os.path.isdir(path)):
                raise FileError("Unter diesem Namen liegt schon eine Datei.", 409)
            if not os.path.isdir(path):
                self.store.mkdir("", name)
            data["freigaben"].append({"name": name, "aktiv": True, "nur_lesen": False, "zeitmaschine": False, "tm_gb": 0, "rechte": {}})
            self._save(data)

    def update(self, name, active=None, read_only=None, zeitmaschine=None, tm_gb=None, grenze_gb=None, nfs=None, nfs_schreiben=None):
        with self._lock:
            data = self.load()
            share = next((s for s in data["freigaben"] if s["name"] == name), None)
            if not share:
                raise FileError("Freigabe nicht gefunden.", 404)
            if active is not None:
                share["aktiv"] = active is True
            if read_only is not None:
                share["nur_lesen"] = read_only is True
            if zeitmaschine is not None:
                if zeitmaschine is True and share["nur_lesen"]:
                    raise FileError("Ein Mac kann auf eine Freigabe „nur lesen“ nichts sichern. Schalte „Nur lesen“ zuerst aus.")
                share["zeitmaschine"] = zeitmaschine is True
            if tm_gb is not None:
                if _gb(tm_gb) != tm_gb:
                    raise FileError("Die Höchstgröße muss eine ganze Zahl von 0 bis 100000 GB sein (0 = unbegrenzt).")
                share["tm_gb"] = tm_gb
            if grenze_gb is not None:
                if _gb(grenze_gb) != grenze_gb:
                    raise FileError("Die Speichergrenze muss eine ganze Zahl von 0 bis 100000 GB sein (0 = keine Grenze).")
                share["grenze_gb"] = grenze_gb
            if nfs is not None:
                share["nfs"] = clean_clients(nfs)
            if nfs_schreiben is not None:
                share["nfs_schreiben"] = nfs_schreiben is True
            self._save(data)
        self.store.limits_changed()

    def set_right(self, name, user, right):
        if right not in RIGHTS + ("",):
            raise FileError("Unbekanntes Recht.")
        with self._lock:
            data = self.load()
            share = next((s for s in data["freigaben"] if s["name"] == name), None)
            if not share:
                raise FileError("Freigabe nicht gefunden.", 404)
            if right:
                share["rechte"][user] = right
            else:
                share["rechte"].pop(user, None)
            self._save(data)

    def rights_of(self, user):
        """{Freigabe: Recht} eines Benutzers."""
        return {s["name"]: s["rechte"][user] for s in self.load()["freigaben"] if user in s["rechte"]}

    def copy_rights(self, source, target):
        """Alle Rechte von source auf target übertragen (bisherige Rechte von target werden ersetzt)."""
        with self._lock:
            data = self.load()
            for share in data["freigaben"]:
                if source in share["rechte"]:
                    share["rechte"][target] = share["rechte"][source]
                else:
                    share["rechte"].pop(target, None)
            self._save(data)

    def forget_user(self, user):
        """Damit ein neues Konto mit gleichem Namen nichts erbt."""
        with self._lock:
            data = self.load()
            found = False
            for share in data["freigaben"]:
                found = share["rechte"].pop(user, None) is not None or found
            if found:
                self._save(data)

    def remove(self, name):
        """Hebt nur die Freigabe auf. Die Dateien bleiben."""
        with self._lock:
            data = self.load()
            rest = [s for s in data["freigaben"] if s["name"] != name]
            if len(rest) == len(data["freigaben"]):
                raise FileError("Freigabe nicht gefunden.", 404)
            data["freigaben"] = rest
            self._save(data)
