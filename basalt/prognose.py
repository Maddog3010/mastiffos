"""Verlauf des belegten Speichers und die Vorhersage „voll in etwa …“.

Einmal am Tag wird die Belegung festgehalten (höchstens 400 Werte). Die Vorhersage ist eine einfache
Gerade durch die letzten Wochen. Sie ist eine Schätzung und wird nur gezeigt, wenn genug Werte da sind.
"""
import json
import os
import threading
import time

MAX_POINTS = 400
MIN_POINTS = 5
MIN_SPAN_DAYS = 5
WINDOW_DAYS = 60
MAX_FORECAST_DAYS = 5 * 365
DAY = 86400


def forecast(points, total, now=None):
    """points: [(Zeit, belegt)]. Gibt {"zustand", "tage", "pro_tag"} zurück."""
    now = now if now is not None else time.time()
    recent = [(t, u) for t, u in points if now - t <= WINDOW_DAYS * DAY]
    if len(recent) < MIN_POINTS or recent[-1][0] - recent[0][0] < MIN_SPAN_DAYS * DAY:
        return {"zustand": "zu_wenig_daten", "tage": None, "pro_tag": None}
    n = len(recent)
    mean_t = sum(t for t, _ in recent) / n
    mean_u = sum(u for _, u in recent) / n
    spread = sum((t - mean_t) ** 2 for t, _ in recent)
    if spread == 0:
        return {"zustand": "zu_wenig_daten", "tage": None, "pro_tag": None}
    slope = sum((t - mean_t) * (u - mean_u) for t, u in recent) / spread * DAY      # Bytes je Tag
    if slope <= 0:
        return {"zustand": "waechst_nicht", "tage": None, "pro_tag": 0}
    left = total - recent[-1][1]
    if left <= 0:
        return {"zustand": "voll", "tage": 0, "pro_tag": int(slope)}
    days = left / slope
    if days > MAX_FORECAST_DAYS:
        return {"zustand": "waechst_nicht", "tage": None, "pro_tag": int(slope)}
    return {"zustand": "ok", "tage": int(days), "pro_tag": int(slope)}


class Verlauf:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return []
        rows = data.get("punkte") if isinstance(data, dict) else None
        return [(int(t), int(u)) for t, u in rows if isinstance(t, int) and isinstance(u, int)] \
            if isinstance(rows, list) and all(isinstance(r, list) and len(r) == 2 for r in rows) else []

    def points(self):
        with self._lock:
            return self._load()

    def add(self, used, now=None):
        """Hält die Belegung fest, aber höchstens einmal in 20 Stunden. Gibt True zurück, wenn gespeichert."""
        now = int(now if now is not None else time.time())
        with self._lock:
            rows = self._load()
            if rows and now - rows[-1][0] < 20 * 3600 and now >= rows[-1][0]:
                return False
            rows = (rows + [(now, int(used))])[-MAX_POINTS:]
            tmp = self.path + ".neu"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump({"punkte": rows}, handle)
            os.replace(tmp, self.path)
            return True
