"""E-Mail-Meldungen (optional). Ohne Einrichtung wird nie etwas gesendet.

Gesendet wird nur verschlüsselt (SSL oder STARTTLS, mit Prüfung des Zertifikats des
Mailservers). Das Passwort liegt in /var/lib/basalt/mail.json (nur lesbar für den Dienst)
und ist nicht in der Sicherung enthalten. Höchstens 6 Mails pro Stunde: eine Flut von
Ereignissen darf weder dein Postfach noch den Mailserver überfordern.
"""
import ipaddress
import json
import os
import re
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage

from .files import FileError

LIMIT_PER_HOUR = 6
MODES = ("ssl", "starttls")
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
ADDRESS = re.compile(r"[^@\s<>,;\"'\\]{1,64}@[^@\s<>,;\"'\\]{1,190}\.[^@\s<>,;\"'\\]{2,}")
DEFAULTS = {"an": False, "server": "", "port": 465, "sicherung": "ssl", "benutzer": "",
            "absender": "", "empfaenger": ""}


def valid_host(value):
    if not isinstance(value, str) or not value or len(value) > 253:
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return bool(HOST.fullmatch(value))


class Mailer:
    def __init__(self, state_dir, hostname="mastiff-nas", events=None, send=None, clock=time.time):
        self.path = os.path.join(state_dir, "mail.json")
        self.hostname = hostname
        self.events = events
        self._send = send or self._smtp
        self.clock = clock
        self._lock = threading.Lock()
        self._sent = []                        # Zeitpunkte der letzten Stunde
        self._dropped = 0

    # ------------------------------------------------------------ Einstellungen
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def settings(self):
        data = self._load()
        result = dict(DEFAULTS)
        for key in DEFAULTS:
            if key in data and type(data[key]) is type(DEFAULTS[key]):
                result[key] = data[key]
        result["passwort"] = data.get("passwort") if isinstance(data.get("passwort"), str) else ""
        return result

    def public(self, keep_secret=True):
        """Für Oberfläche und Sicherung: nie das Passwort selbst."""
        data = self.settings()
        secret = bool(data.pop("passwort"))
        if keep_secret:
            data["passwort_gesetzt"] = secret
        return data

    def configured(self):
        data = self.settings()
        return bool(data["an"] and data["server"] and data["absender"] and data["empfaenger"])

    @staticmethod
    def _text(value, limit, what):
        if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value) or len(value) > limit:
            raise FileError("%s ist ungültig." % what)
        return value.strip()

    def save(self, values):
        """Prüft streng. Leeres Passwort-Feld behält das bisherige."""
        if not isinstance(values, dict):
            raise FileError("Ungültige Anfrage.")
        new = dict(DEFAULTS)
        if values.get("an") is not True and values.get("an") is not False:
            raise FileError("Ungültige Anfrage.")
        new["an"] = values["an"]
        new["server"] = self._text(values.get("server", ""), 253, "Der Server")
        port = values.get("port")
        if type(port) is not int or not 1 <= port <= 65535:
            raise FileError("Der Port ist ungültig.")
        new["port"] = port
        if values.get("sicherung") not in MODES:
            raise FileError("Bitte SSL oder STARTTLS wählen. Unverschlüsselt wird nicht gesendet.")
        new["sicherung"] = values["sicherung"]
        new["benutzer"] = self._text(values.get("benutzer", ""), 254, "Der Benutzername")
        for key, label in (("absender", "Die Absenderadresse"), ("empfaenger", "Die Empfängeradresse")):
            new[key] = self._text(values.get(key, ""), 254, label)
        if new["an"]:
            if not valid_host(new["server"]):
                raise FileError("Der Server ist ungültig.")
            for key, label in (("absender", "Die Absenderadresse"), ("empfaenger", "Die Empfängeradresse")):
                if not ADDRESS.fullmatch(new[key]):
                    raise FileError("%s ist ungültig." % label)
        password = values.get("passwort", "")
        if not isinstance(password, str) or len(password) > 1024 or any(ord(c) < 32 for c in password):
            raise FileError("Das Passwort ist ungültig.")
        with self._lock:
            new["passwort"] = password or self.settings()["passwort"]
            if not new["benutzer"]:
                new["passwort"] = ""
            self._write(new)

    def restore(self, values):
        """Aus einer Sicherung: ohne Passwort, ein vorhandenes bleibt."""
        if not isinstance(values, dict):
            return
        try:
            self.save(dict(values, passwort="", an=bool(values.get("an"))))
        except FileError:
            pass

    def _write(self, data):
        tmp = self.path + ".neu"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)
        os.replace(tmp, self.path)

    # ------------------------------------------------------------ Senden
    def _smtp(self, cfg, message):
        context = ssl.create_default_context()
        if cfg["sicherung"] == "ssl":
            server = smtplib.SMTP_SSL(cfg["server"], cfg["port"], timeout=20, context=context)
        else:
            server = smtplib.SMTP(cfg["server"], cfg["port"], timeout=20)
        with server:
            if cfg["sicherung"] == "starttls":
                server.starttls(context=context)
            if cfg["benutzer"]:
                server.login(cfg["benutzer"], cfg["passwort"])
            server.send_message(message)

    def _message(self, cfg, subject, text):
        message = EmailMessage()
        message["From"] = cfg["absender"]
        message["To"] = cfg["empfaenger"]
        message["Subject"] = "[MastiffOS %s] %s" % (self.hostname, " ".join(subject.split())[:120])
        message.set_content(text + "\n\n-- \nMastiffOS auf %s" % self.hostname)
        return message

    def deliver(self, subject, text):
        """Sendet sofort. Wirft FileError mit lesbarem Grund (für den Test-Knopf)."""
        cfg = self.settings()
        if not (cfg["server"] and cfg["absender"] and cfg["empfaenger"]):
            raise FileError("Die E-Mail-Einrichtung ist unvollständig.", 409)
        try:
            self._send(cfg, self._message(cfg, subject, text))
        except smtplib.SMTPAuthenticationError:
            raise FileError("Der Mailserver hat Benutzername oder Passwort abgelehnt.", 502) from None
        except ssl.SSLError:
            raise FileError("Die verschlüsselte Verbindung zum Mailserver ließ sich nicht prüfen.", 502) from None
        except (OSError, smtplib.SMTPException) as error:
            raise FileError("Die E-Mail konnte nicht gesendet werden (%s)." % type(error).__name__, 502) from None

    def notify(self, text):
        """Meldung im Hintergrund senden, begrenzt auf wenige je Stunde."""
        if not self.configured():
            return
        now = self.clock()
        with self._lock:
            self._sent = [t for t in self._sent if now - t < 3600]
            if len(self._sent) >= LIMIT_PER_HOUR:
                self._dropped += 1
                return
            self._sent.append(now)
        threading.Thread(target=self._background, args=(text,), daemon=True).start()

    def _background(self, text):
        try:
            self.deliver(text, text)
        except FileError as error:
            if self.events:                       # Fehler werden eingetragen, aber nie selbst gemailt
                self.events.add("fehler", "E-Mail nicht gesendet: " + error.message, once=("mail-fehler", 900))
