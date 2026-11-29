"""iCloud-Fotos auf das NAS laden, über das Programm icloudpd (optional, extra installiert).

Nur Herunterladen: es wird nie etwas in iCloud gelöscht oder verändert (kein --auto-delete, kein Hochladen).
Das Apple-Passwort wird nur für die kurze Anmeldung weitergereicht und nicht gespeichert; danach gilt die
Sitzung (Cookies im Statusordner, etwa zwei Monate). Läuft sie ab, muss man sich neu anmelden.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

from .files import FileError
from .zusatz import program_path

LOGIN_WAIT = 6            # so lange warten, ob sofort fertig oder ein Code verlangt wird
CODE_WAIT = 40
SYNC_LIMIT = 6 * 3600
PLANS = ("aus", "nachts")
CODE = re.compile(r"^[0-9]{6}$")
EMAIL = re.compile(r"^[^\s@]{1,64}@[^\s@]{1,128}$")


class ICloud:
    def __init__(self, cfg, store):
        self.cfg, self.store = cfg, store
        self.file = os.path.join(cfg["state_dir"], "icloud.json")
        self.cookies = os.path.join(cfg["state_dir"], "icloud", "sitzung")
        self._lock = threading.Lock()
        self._login = None
        self._sync = None
        self.progress = None

    # ---- Zustand ----
    def _load(self):
        try:
            with open(self.file, encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        data.setdefault("konto", None)
        data.setdefault("angemeldet", False)
        data.setdefault("ziel", "Fotos/iCloud")
        data.setdefault("nur_neue", True)
        data.setdefault("videos", True)
        data.setdefault("plan", "aus")
        data.setdefault("letzte", None)
        return data

    def _save(self, data):
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        with open(self.file + ".neu", "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        os.replace(self.file + ".neu", self.file)

    def binary(self):
        configured = self.cfg.get("icloudpd_pfad")
        if configured:
            return configured if os.access(configured, os.X_OK) else None
        found = shutil.which("icloudpd")
        own = program_path("icloudpd")
        return found or (own if os.access(own, os.X_OK) else None)

    def status(self):
        data = self._load()
        with self._lock:
            waiting = bool(self._login)
            running = bool(self._sync and self._sync["prozess"].poll() is None)
            progress = dict(self.progress) if self.progress else None
        return {"installiert": bool(self.binary()), "konto": data["konto"], "angemeldet": data["angemeldet"] and not waiting,
                "code_noetig": waiting, "ziel": data["ziel"], "nur_neue": data["nur_neue"], "videos": data["videos"],
                "plan": data["plan"], "laeuft": running, "fortschritt": progress, "letzte": data["letzte"]}

    # ---- Anmeldung ----
    def sign_in(self, apple_id, password):
        exe = self.binary()
        if not exe:
            raise FileError("icloudpd ist nicht installiert.", 409)
        apple_id = (apple_id or "").strip()
        if not EMAIL.match(apple_id) or not password or len(password) > 256 or "\0" in password:
            raise FileError("Bitte Apple-ID und Passwort eingeben.")
        self.cancel_login()
        os.makedirs(self.cookies, mode=0o700, exist_ok=True)
        try:
            process = subprocess.Popen([exe, "--username", apple_id, "--password", password, "--cookie-directory",
                                        self.cookies, "--auth-only", "--mfa-provider", "console"], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        except OSError:
            raise FileError("icloudpd konnte nicht gestartet werden.", 500) from None
        lines = []
        threading.Thread(target=self._collect, args=(process, lines, password), daemon=True).start()
        data = self._load()
        data.update(konto=apple_id, angemeldet=False)
        self._save(data)
        deadline = time.time() + LOGIN_WAIT
        while time.time() < deadline and process.poll() is None:
            time.sleep(0.1)
        if process.poll() is None:
            with self._lock:
                self._login = {"prozess": process, "zeilen": lines}
            threading.Timer(300, self.cancel_login).start()
            return "code"
        return self._finish_login(process, lines)

    def _finish_login(self, process, lines):
        time.sleep(0.2)
        if process.returncode == 0:
            data = self._load()
            data["angemeldet"] = True
            self._save(data)
            return "ok"
        raise FileError(self._reason(lines), 403)

    @staticmethod
    def _reason(lines):
        text = " ".join(lines[-5:]).lower()
        if any(word in text for word in ("password", "invalid", "incorrect", "credential")):
            return "Apple-ID oder Passwort stimmt nicht."
        return "Die Anmeldung bei Apple hat nicht geklappt."

    @staticmethod
    def _collect(process, lines, secret=""):
        for line in process.stdout:
            line = line.rstrip()
            if secret:
                line = line.replace(secret, "***")
            lines.append(line[:300])
            del lines[:-50]
        process.stdout.close()
        try:
            process.stdin.close()
        except OSError:
            pass

    def enter_code(self, code):
        code = (code or "").strip().replace(" ", "")
        if not CODE.match(code):
            raise FileError("Der Code hat sechs Ziffern.")
        with self._lock:
            login, self._login = self._login, None
        if not login or login["prozess"].poll() is not None:
            raise FileError("Die Anmeldung ist abgelaufen. Bitte noch einmal beginnen.", 409)
        process = login["prozess"]
        try:
            process.stdin.write(code + "\n")
            process.stdin.flush()
            process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(CODE_WAIT)
        except subprocess.TimeoutExpired:
            process.kill()
            raise FileError("Apple hat nicht rechtzeitig geantwortet.", 504) from None
        if process.returncode != 0:
            raise FileError("Der Code war falsch oder abgelaufen.", 403)
        data = self._load()
        data["angemeldet"] = True
        self._save(data)

    def cancel_login(self):
        with self._lock:
            login, self._login = self._login, None
        if login and login["prozess"].poll() is None:
            login["prozess"].kill()

    def sign_out(self):
        self.cancel_login()
        shutil.rmtree(self.cookies, ignore_errors=True)
        data = self._load()
        data.update(konto=None, angemeldet=False)
        self._save(data)

    # ---- Einstellungen ----
    def configure(self, target, only_new, videos, plan):
        target = (target or "").strip("/")
        if not target:
            raise FileError("Bitte einen Zielordner wählen.")
        self.store._directory(target)
        if plan not in PLANS:
            raise FileError("Ungültiger Zeitplan.")
        data = self._load()
        data.update(ziel=target, nur_neue=bool(only_new), videos=bool(videos), plan=plan)
        self._save(data)

    # ---- Herunterladen ----
    def start_sync(self):
        data = self._load()
        exe = self.binary()
        if not exe:
            raise FileError("icloudpd ist nicht installiert.", 409)
        if not data["konto"] or not data["angemeldet"]:
            raise FileError("Bitte zuerst bei iCloud anmelden.", 409)
        target = self.store._directory(data["ziel"])
        with self._lock:
            if self._sync and self._sync["prozess"].poll() is None:
                raise FileError("Es läuft schon ein Abruf.", 409)
            command = [exe, "--username", data["konto"], "--cookie-directory", self.cookies, "--directory", target,
                       "--folder-structure", "{:%Y/%m}"]
            if data["nur_neue"]:
                command += ["--until-found", "20"]
            if not data["videos"]:
                command += ["--skip-videos"]
            try:
                process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                           stderr=subprocess.STDOUT, text=True)
            except OSError:
                raise FileError("icloudpd konnte nicht gestartet werden.", 500) from None
            self._sync = {"prozess": process}
            self.progress = {"start": int(time.time()), "geladen": 0, "zeilen": []}
        threading.Thread(target=self._watch, args=(process,), daemon=True).start()

    def _watch(self, process):
        timer = threading.Timer(SYNC_LIMIT, process.kill)
        timer.start()
        try:
            for line in process.stdout:
                line = line.rstrip()[:200]
                with self._lock:
                    if re.search(r"\bDownloading\b", line):
                        self.progress["geladen"] += 1
                    self.progress["zeilen"] = (self.progress["zeilen"] + [line])[-5:]
            process.wait()
        finally:
            timer.cancel()
            process.stdout.close()
        data = self._load()
        failed = process.returncode != 0
        with self._lock:
            loaded = self.progress["geladen"]
            tail = " ".join(self.progress["zeilen"])
        data["letzte"] = {"zeit": int(time.time()), "ok": not failed, "geladen": loaded,
                          "text": "Fertig: %d neue Dateien." % loaded if not failed else
                          "Abruf abgebrochen. Vermutlich ist die Anmeldung abgelaufen – bitte neu anmelden."}
        if failed and re.search(r"(2fa|two-step|two-factor|authenticat|login|password|session)", tail, re.I):
            data["angemeldet"] = False
        self._save(data)
        with self._lock:
            self.progress = None

    def tick(self, now=None):
        """Einmal pro Wartungslauf: nachts den Abruf starten, höchstens alle 20 Stunden."""
        data = self._load()
        now = now or time.time()
        if data["plan"] != "nachts" or not data["angemeldet"] or not self.binary():
            return
        if not 2 <= time.localtime(now).tm_hour < 6:
            return
        if data["letzte"] and now - data["letzte"].get("zeit", 0) < 20 * 3600:
            return
        try:
            self.start_sync()
        except FileError:
            pass
