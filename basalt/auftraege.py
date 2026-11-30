"""Lange Aufträge im Hintergrund (Kopieren, Packen): mit Fortschritt, Abbruch und Ergebnis.

Aufträge liegen nur im Arbeitsspeicher. Nach einem Neustart sind sie weg; halb kopierte Ziele werden beim
Abbruch oder Fehler wieder entfernt."""
import threading
import time
import uuid

from .files import FileError

KEEP_SECONDS = 600
MAX_JOBS = 50


class Auftraege:
    def __init__(self, store, on_done=None):
        self.store = store
        self.on_done = on_done
        self.jobs = {}
        self.lock = threading.Lock()

    def copy(self, owner, rels, target, art="kopieren", mode="beide"):
        count = total = 0
        for rel in rels:
            c, b = self.store._walk_copy(self.store.resolve(rel))
            count += c
            total += b
        job = {"id": uuid.uuid4().hex[:12], "benutzer": owner, "art": art, "ziel": target,
               "titel": ("%d Elemente" % len(rels)) if len(rels) != 1 else rels[0].rsplit("/", 1)[-1],
               "zustand": "laeuft", "gesamt_bytes": total, "fertig_bytes": 0, "elemente": len(rels), "fertig_elemente": 0,
               "fehler": "", "neu": [], "uebersprungen": 0, "ersetzt": 0, "_modus": mode, "beginn": int(time.time()), "ende": 0, "_abbruch": False}
        with self.lock:
            self._clean()
            self.jobs[job["id"]] = job
        threading.Thread(target=self._run, args=(job, list(rels), target), daemon=True).start()
        return job["id"]

    def _run(self, job, rels, target):
        def progress(n):
            job["fertig_bytes"] += n

        try:
            if job["art"] == "packen":
                job["neu"].append(self.store.zip_make(rels, target, progress=progress, cancelled=lambda: job["_abbruch"]))
                job["fertig_elemente"] = len(rels)
            else:
                for rel in rels:
                    if job["_abbruch"]:
                        raise FileError("Abgebrochen.", 499)
                    name = rel.rsplit("/", 1)[-1]
                    clash = name in self.store.conflicts([rel], target)
                    if clash and job["_modus"] == "ueberspringen":
                        job["uebersprungen"] += 1
                        job["fertig_elemente"] += 1
                        continue
                    if clash and job["_modus"] == "ersetzen":
                        self.store.trash((target + "/" + name).strip("/"))     # Altes landet im Papierkorb
                        job["ersetzt"] += 1
                    job["neu"].append(self.store.copy(rel, target, progress=progress, cancelled=lambda: job["_abbruch"]))
                    job["fertig_elemente"] += 1
            job["zustand"] = "fertig"
        except FileError as error:
            job["zustand"] = "abgebrochen" if job["_abbruch"] else "fehler"
            job["fehler"] = str(error)
        except Exception as error:      # unerwartet: Auftrag meldet den Fehler, der Dienst läuft weiter
            job["zustand"] = "fehler"
            job["fehler"] = str(error)
        job["ende"] = int(time.time())
        if self.on_done:
            try:
                self.on_done(job)
            except Exception:
                pass

    def cancel(self, ident, user, admin):
        job = self.jobs.get(ident)
        if not job or (job["benutzer"] != user and not admin):
            return False
        if job["zustand"] == "laeuft":
            job["_abbruch"] = True
        return True

    def listing(self, user, admin):
        with self.lock:
            self._clean()
            return [{k: v for k, v in job.items() if not k.startswith("_")}
                    for job in sorted(self.jobs.values(), key=lambda j: j["beginn"], reverse=True)
                    if admin or job["benutzer"] == user]

    def _clean(self):
        now = time.time()
        for ident in [i for i, j in self.jobs.items() if j["ende"] and now - j["ende"] > KEEP_SECONDS]:
            del self.jobs[ident]
        while len(self.jobs) > MAX_JOBS:
            del self.jobs[min(self.jobs, key=lambda i: self.jobs[i]["beginn"])]
