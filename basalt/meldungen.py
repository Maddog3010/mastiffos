"""Merkt sich, welche Meldung zuletzt wann gesendet wurde, damit dasselbe Problem nicht stündlich eine Mail auslöst.

Die Merkliste liegt auf der Platte, damit ein Neustart nicht alles erneut meldet.
"""
import json
import os
import threading
import time


class Taeglich:
    def __init__(self, path, clock=time.time):
        self.path = path
        self.clock = clock
        self._lock = threading.Lock()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, (int, float))} \
            if isinstance(data, dict) else {}

    def _save(self, data):
        tmp = self.path + ".neu"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, self.path)

    def due(self, key, hours=24):
        """True, wenn diese Meldung jetzt gesendet werden soll. Merkt sich den Zeitpunkt."""
        with self._lock:
            data = self._load()
            now = self.clock()
            if now - data.get(key, -10 ** 12) < hours * 3600:
                return False
            data[key] = now
            self._save(data)
            return True

    def keep_only(self, prefix, keys):
        """Vergisst Meldungen mit diesem Vorfix, die nicht mehr zutreffen (Problem behoben)."""
        with self._lock:
            data = self._load()
            left = {k: v for k, v in data.items() if not k.startswith(prefix) or k in keys}
            if left != data:
                self._save(left)
