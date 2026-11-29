"""Zustand der Platten (SMART) in Klartext.

Zwei Seiten:
  * ``sammeln`` läuft als root (Zeitgeber, ``bin/basalt-platten``): ruft ``smartctl`` auf, wertet aus,
    schreibt ``platten.json`` in den Statusordner und startet fällige Selbsttests.
  * ``Platten`` läuft im Webdienst: liest nur diese Datei und nimmt Wünsche des Administrators an.

Die Auswertung (``bewerten``) kennt keine Hardware, sie liest nur die JSON-Ausgabe von
``smartctl -j``. So lässt sie sich mit Beispieldaten prüfen.
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import time

from .files import FileError

STATES = ("gesund", "beobachten", "kritisch")
RANK = {"unbekannt": 0, "gesund": 1, "beobachten": 2, "kritisch": 3}
HOURS_PER_YEAR = 24 * 365
OLD_YEARS = 5
DEFAULTS = {"warn_temp": 50, "kurztest_tage": 7, "langtest_tage": 28}
LIMITS = {"warn_temp": (35, 70), "kurztest_tage": (1, 60), "langtest_tage": (7, 180)}
STALE_SECONDS = 3 * 3600
FRESH_SECONDS = 120
TEST_KINDS = ("kurz", "lang")


def _get(data, *path, default=None):
    for key in path:
        if not isinstance(data, dict) or key not in data:
            return default
        data = data[key]
    return data


def _int(value, default=0):
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _attributes(data):
    table = _get(data, "ata_smart_attributes", "table", default=[])
    result = {}
    for row in table if isinstance(table, list) else []:
        if isinstance(row, dict) and isinstance(row.get("id"), int):
            result[row["id"]] = _int(_get(row, "raw", "value"))
    return result


def _tests(data, hours):
    """Letzter Kurz- und Langtest: {"kurz": {"ok", "vor_stunden"}, "lang": {...}}."""
    rows = _get(data, "ata_smart_self_test_log", "standard", "table", default=[])
    found = {}
    for row in rows if isinstance(rows, list) else []:
        text = str(_get(row, "type", "string", default="")).lower()
        kind = "kurz" if "short" in text else "lang" if "extended" in text else None
        passed = _get(row, "status", "passed")
        if kind is None or kind in found or not isinstance(passed, bool):
            continue            # die Tabelle beginnt mit dem neuesten Eintrag
        ago = hours - _int(row.get("lifetime_hours"), hours) if isinstance(hours, int) else None
        found[kind] = {"ok": passed, "vor_stunden": max(0, ago) if ago is not None else None}
    return found


def _running(data):
    value = _get(data, "ata_smart_data", "self_test", "status", "value")
    return isinstance(value, int) and 240 <= value <= 250       # 0xF0-0xFA: Test läuft


def kind_of(data):
    protocol = str(_get(data, "device", "protocol", default="")).upper()
    if protocol == "NVME" or "nvme_smart_health_information_log" in data:
        return "NVMe"
    rate = _get(data, "rotation_rate")
    if isinstance(rate, int):
        return "SSD" if rate == 0 else "Festplatte"
    return "Laufwerk"


def bewerten(data, warn_temp=DEFAULTS["warn_temp"]):
    """Macht aus der Ausgabe von ``smartctl -j -a`` eine verständliche Einschätzung."""
    if not isinstance(data, dict):
        return None
    notes, state = [], "gesund"

    def raise_to(level, text):
        nonlocal state
        notes.append((level, text))
        if RANK[level] > RANK[state]:
            state = level

    kind = kind_of(data)
    nvme = _get(data, "nvme_smart_health_information_log")
    values, hours, temperature = {}, None, _get(data, "temperature", "current")
    hours = _get(data, "power_on_time", "hours")
    if isinstance(nvme, dict):
        hours = nvme.get("power_on_hours", hours)
        temperature = nvme.get("temperature", temperature)
        values = {"kritische_warnung": _int(nvme.get("critical_warning")),
                  "verbraucht_prozent": _int(nvme.get("percentage_used")),
                  "reserve_prozent": _int(nvme.get("available_spare"), 100),
                  "medienfehler": _int(nvme.get("media_errors"))}
        if values["kritische_warnung"]:
            raise_to("kritisch", "Die Platte meldet eine kritische Warnung. Sichere jetzt alle Daten und tausche sie.")
        if values["verbraucht_prozent"] >= 90:
            raise_to("kritisch", "Der Speicher ist zu %d %% verbraucht. Plane den Tausch jetzt." % values["verbraucht_prozent"])
        elif values["verbraucht_prozent"] >= 80:
            raise_to("beobachten", "Der Speicher ist zu %d %% verbraucht. Plane einen Ersatz." % values["verbraucht_prozent"])
        if values["medienfehler"]:
            raise_to("beobachten", "Es gab %d Lesefehler im Speicher. Sichere deine Daten." % values["medienfehler"])
    else:
        attrs = _attributes(data)
        values = {"neu_zugeordnet": attrs.get(5, 0), "wartend": attrs.get(197, 0),
                  "nicht_korrigierbar": attrs.get(198, 0), "gemeldete_fehler": attrs.get(187, 0),
                  "kabelfehler": attrs.get(199, 0)}
        if values["neu_zugeordnet"] >= 50:
            raise_to("kritisch", "Die Platte hat schon %d defekte Stellen ersetzt. Sichere jetzt und tausche sie."
                     % values["neu_zugeordnet"])
        elif values["neu_zugeordnet"]:
            raise_to("beobachten", "Die Platte hat %d defekte Stellen ersetzt. Das kann sich fortsetzen. Sichere deine Daten."
                     % values["neu_zugeordnet"])
        bad = values["wartend"] + values["nicht_korrigierbar"]
        if bad >= 10:
            raise_to("kritisch", "Die Platte hat %d Stellen, die sie nicht mehr lesen kann. Sichere jetzt und tausche sie." % bad)
        elif bad:
            raise_to("beobachten", "Die Platte hat %d Stellen, die sie nicht mehr sicher lesen kann. "
                     "Sichere jetzt und plane einen Tausch." % bad)
        if values["gemeldete_fehler"]:
            raise_to("beobachten", "Die Platte meldet %d nicht behebbare Lesefehler." % values["gemeldete_fehler"])
        if values["kabelfehler"]:
            raise_to("beobachten", "Es gab Übertragungsfehler (%d). Prüfe Kabel und Anschluss." % values["kabelfehler"])
    if _get(data, "smart_status", "passed") is False:
        raise_to("kritisch", "Die Platte meldet selbst einen Fehler. Sichere sofort alle Daten und tausche sie.")
    if isinstance(temperature, int):
        if temperature >= warn_temp + 10:
            raise_to("kritisch", "Die Platte ist mit %d °C viel zu heiß. Sorge sofort für Luft." % temperature)
        elif temperature >= warn_temp:
            raise_to("beobachten", "Die Platte ist mit %d °C zu heiß. Öffne die Schranktür oder stelle das NAS luftiger auf."
                     % temperature)
    years = hours / HOURS_PER_YEAR if isinstance(hours, int) else None
    if years is not None and years >= OLD_YEARS:
        raise_to("beobachten", "Die Platte ist seit %d Jahren in Betrieb. Plane einen Ersatz." % int(years))
    tests = _tests(data, hours)
    for name, label in (("kurz", "Kurztest"), ("lang", "Langtest")):
        if name in tests and not tests[name]["ok"]:
            raise_to("kritisch", "Der letzte %s ist fehlgeschlagen. Sichere deine Daten und tausche die Platte." % label)
    if not notes and state == "gesund":
        notes.append(("gesund", "Keine Auffälligkeiten."))
    capacity = _get(data, "user_capacity", "bytes")
    serial = str(data.get("serial_number") or "")
    return {"modell": str(data.get("model_name") or data.get("model_family") or "")[:60] or None,
            "kennung": hashlib.sha256(serial.encode()).hexdigest()[:10] if serial else None,
            "seriennummer_ende": serial[-4:] if len(serial) >= 4 else None,
            "art": kind, "groesse": capacity if isinstance(capacity, int) else None,
            "temperatur": temperature if isinstance(temperature, int) else None,
            "stunden": hours if isinstance(hours, int) else None,
            "jahre": round(years, 1) if years is not None else None,
            "zustand": state, "hinweise": [{"stufe": s, "text": t} for s, t in notes],
            "werte": values, "tests": tests, "test_laeuft": _running(data)}


# ---------- root: Messen und Selbsttests ----------
def _write(path, data):
    tmp = path + ".neu"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def _load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def read_settings(state_dir):
    """Einstellungen des Administrators. Zahlen werden immer in den erlaubten Bereich gezwungen."""
    raw = _load(os.path.join(state_dir, "platten-einstellungen.json"))
    result = {}
    for key, default in DEFAULTS.items():
        value = raw.get(key, default)
        low, high = LIMITS[key]
        result[key] = value if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high else default
    return result


def _smartctl(args, run):
    """Führt smartctl aus und gibt (JSON oder None, Rückgabewert) zurück."""
    try:
        done = run(["smartctl", "-j"] + args, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None, None
    try:
        data = json.loads(done.stdout)
    except ValueError:
        return None, done.returncode
    return (data if isinstance(data, dict) else None), done.returncode


_DEVICE = re.compile(r"^/dev/[A-Za-z0-9/_-]{1,40}$")


def sammeln(cfg, run=subprocess.run, now=time.time, hour=lambda: time.localtime().tm_hour):
    """root: misst alle Platten, schreibt platten.json, startet fällige Tests."""
    status_dir = cfg["status_dir"]
    os.makedirs(status_dir, mode=0o755, exist_ok=True)
    path = os.path.join(status_dir, "platten.json")
    previous = {p["geraet"]: p for p in _load(path).get("platten", []) if isinstance(p, dict) and "geraet" in p}
    settings = read_settings(cfg["state_dir"])
    stamps_path = os.path.join(status_dir, "platten-tests.json")
    stamps = _load(stamps_path)
    scan, _ = _smartctl(["--scan"], run)
    if scan is None:
        _write(path, {"zeit": int(now()), "smartctl": False, "platten": []})
        return "smartctl fehlt oder lässt sich nicht starten."
    request = take_request(cfg, now)
    result = []
    for entry in scan.get("devices", []) if isinstance(scan.get("devices"), list) else []:
        name = entry.get("name")
        if not isinstance(name, str) or not _DEVICE.match(name):
            continue
        extra = ["-d", entry["type"]] if isinstance(entry.get("type"), str) and re.match(r"^[a-z0-9,+]{1,20}$", entry["type"]) else []
        data, code = _smartctl(["-a", "-n", "standby"] + extra + [name], run)
        if data is None or (code is not None and code & 2 and not _get(data, "smartctl", "messages")):
            result.append(dict(previous.get(name, {}), geraet=name, lesbar=False))
            continue
        messages = " ".join(str(m.get("string", "")) for m in _get(data, "smartctl", "messages", default=[])
                            if isinstance(m, dict)).lower()
        if "standby" in messages and not data.get("model_name"):
            old = dict(previous.get(name, {"geraet": name}))
            old.update(lesbar=True, schlaeft=True)
            result.append(old)
            continue
        rating = bewerten(data, settings["warn_temp"])
        if rating is None:
            continue
        rating.update(geraet=name, lesbar=True, schlaeft=False)
        key = rating["kennung"] or name
        mine = stamps.setdefault(key, {})
        for kind, days in (("kurz", settings["kurztest_tage"]), ("lang", settings["langtest_tage"])):
            due = now() - mine.get(kind, 0) > days * 86400
            wanted = request in (kind, "alle") if request else False
            if kind == "lang" and due and not wanted and not 1 <= hour() <= 5:
                continue                  # lange Tests nur nachts beginnen
            if (due or wanted) and not rating["test_laeuft"]:
                _smartctl(["-t", "short" if kind == "kurz" else "long"] + extra + [name], run)
                mine[kind] = int(now())
                rating["test_laeuft"] = True
                break
        result.append(rating)
    _write(stamps_path, stamps)
    _write(path, {"zeit": int(now()), "smartctl": True, "platten": result})
    return "%d Platte(n) geprüft." % len(result)


def take_request(cfg, now=time.time):
    """root: liest und löscht einen frischen Testwunsch. Gibt "kurz", "lang", "alle" oder None zurück."""
    folder = os.path.join(cfg["state_dir"], "platten-auftrag")
    try:
        fd = os.open(os.path.join(folder, "aktion"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        raw = handle.read(32) if stat.S_ISREG(info.st_mode) else b""
    try:
        os.unlink(os.path.join(folder, "aktion"))
    except OSError:
        pass
    word = raw.decode("ascii", "replace").strip()
    if now() - info.st_mtime > FRESH_SECONDS or word not in ("kurz", "lang", "alle"):
        return None
    return word


# ---------- Webdienst ----------
class Platten:
    def __init__(self, cfg):
        self.state_dir = cfg["state_dir"]
        self.status = os.path.join(cfg["status_dir"], "platten.json")
        self.folder = os.path.join(cfg["state_dir"], "platten-auftrag")

    def settings(self):
        return read_settings(self.state_dir)

    def save_settings(self, data):
        current = self.settings()
        for key, value in data.items():
            if key not in DEFAULTS:
                continue
            low, high = LIMITS[key]
            if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                raise FileError("Der Wert für „%s“ muss zwischen %d und %d liegen." % (key, low, high))
            current[key] = value
        _write(os.path.join(self.state_dir, "platten-einstellungen.json"), current)
        return current

    def overview(self, now=time.time):
        raw = _load(self.status)
        age = now() - raw.get("zeit", 0) if raw else None
        disks = [p for p in raw.get("platten", []) if isinstance(p, dict)]
        worst = max((RANK.get(p.get("zustand", "unbekannt"), 0) for p in disks), default=0)
        name = {v: k for k, v in RANK.items()}[worst]
        return {"vorhanden": bool(raw), "smartctl": raw.get("smartctl", False) if raw else False,
                "zeit": raw.get("zeit") if raw else None, "veraltet": age is None or age > STALE_SECONDS,
                "platten": disks, "schlechteste": name if disks else "unbekannt", "einstellungen": self.settings()}

    def request_test(self, kind):
        if kind not in TEST_KINDS:
            raise FileError("Unbekannte Testart.")
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(self.folder, "aktion"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as handle:
            handle.write(kind + "\n")
