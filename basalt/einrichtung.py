"""Merker für den Einrichtungsassistenten: nur eine frisch installierte Version zeigt ihn von selbst."""
import json
import os
import time


class Einrichtung:
    def __init__(self, state_dir):
        self.path = os.path.join(state_dir, "einrichtung.json")

    def offen(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                return json.load(handle).get("offen") is True
        except (OSError, ValueError, AttributeError):
            return False       # fehlt die Datei, ist es eine ältere Installation: nichts aufdrängen

    def fertig(self):
        tmp = self.path + ".neu"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump({"offen": False, "zeit": int(time.time())}, handle)
        os.replace(tmp, self.path)
