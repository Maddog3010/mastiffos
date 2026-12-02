"""Ereignisprotokoll: wer hat wann was geändert, wer hat sich angemeldet, was ist schiefgegangen.

Protokolliert werden Anmeldungen, Änderungen an Benutzern, Rechten, Freigaben und
Einstellungen, Updates, Neustarts und Fehler. Nie protokolliert werden Dateinamen
und Passwörter. Die Datei wächst nicht unbegrenzt: bei etwa 512 KB beginnt eine neue,
drei ältere bleiben erhalten.
"""
import json
import os
import queue
import re
import threading
import time

ARTEN = ("anmeldung", "aenderung", "system", "warnung", "fehler")
MAX_TEXT = 300
ROTATE_BYTES = 512 * 1024
KEEP = 3
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ]")


def clean(text, limit=MAX_TEXT):
    """Nur eine druckbare Zeile. Namen aus Anmeldeversuchen sind fremde Eingaben."""
    return CONTROL.sub(" ", str(text)).strip()[:limit]


class Events:
    def __init__(self, path, notify=None, clock=time.time):
        self.path = path
        self.notify = notify               # bekommt (Text) bei wichtigen Ereignissen, etwa für E-Mail
        self.clock = clock
        self._lock = threading.Lock()
        self._recent = {}                  # Schlüssel -> Zeitpunkt, gegen Flut gleicher Meldungen
        self._listeners = set()            # offene Ereignis-Ströme (Warteschlangen)

    def subscribe(self, limit=4):
        """Neue Warteschlange für einen Strom, oder None wenn schon zu viele offen sind."""
        with self._lock:
            if len(self._listeners) >= limit:
                return None
            channel = queue.Queue(maxsize=50)
            self._listeners.add(channel)
            return channel

    def unsubscribe(self, channel):
        with self._lock:
            self._listeners.discard(channel)

    def add(self, kind, text, user=None, address=None, mail=False, once=None):
        """Fügt eine Zeile an. once=(Schlüssel, Sekunden): gleiche Meldung nicht öfter."""
        if kind not in ARTEN:
            kind = "system"
        now = self.clock()
        with self._lock:
            if once:
                key, seconds = once
                self._recent = {k: t for k, t in self._recent.items() if now - t < 3600}
                if now - self._recent.get(key, -seconds) < seconds:
                    return False
                self._recent[key] = now
            entry = {"t": int(now), "art": kind, "text": clean(text),
                     "von": clean(user, 64) if user else None, "ip": clean(address, 64) if address else None}
            try:
                self._append(entry)
            except OSError:
                return False               # das Protokoll darf nie den eigentlichen Vorgang verhindern
            for channel in list(self._listeners):
                try:
                    channel.put_nowait(entry)
                except queue.Full:
                    pass                   # ein träger Empfänger holt sich alles beim nächsten Abruf
        if mail and self.notify:
            try:
                self.notify(entry["text"])
            except Exception:              # E-Mail ist Zugabe
                pass
        return True

    def _append(self, entry):
        try:
            if os.path.getsize(self.path) >= ROTATE_BYTES:
                self._rotate()
        except OSError:
            pass
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def _rotate(self):
        for number in range(KEEP, 0, -1):
            source = self.path if number == 1 else "%s.%d" % (self.path, number - 1)
            if os.path.exists(source):
                os.replace(source, "%s.%d" % (self.path, number))

    def _read(self, path):
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                lines = handle.read().splitlines()
        except OSError:
            return []
        result = []
        for line in lines:
            try:
                item = json.loads(line)
                if (isinstance(item, dict) and type(item.get("t")) is int and item.get("art") in ARTEN
                        and isinstance(item.get("text"), str)):
                    result.append({"t": item["t"], "art": item["art"], "text": clean(item["text"]),
                                   "von": item.get("von") if isinstance(item.get("von"), str) else None,
                                   "ip": item.get("ip") if isinstance(item.get("ip"), str) else None})
            except ValueError:
                continue                   # eine halbe Zeile nach Stromausfall
        return result

    def recent(self, kind=None, limit=200):
        """Neueste zuerst. kind: eine Art oder None für alle."""
        limit = max(1, min(int(limit), 1000))
        found = []
        with self._lock:
            for path in [self.path] + ["%s.%d" % (self.path, n) for n in range(1, KEEP + 1)]:
                found.extend(reversed([e for e in self._read(path) if kind in (None, e["art"])]))
                if len(found) >= limit:
                    break
        return found[:limit]
