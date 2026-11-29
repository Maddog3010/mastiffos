"""Sicherung der Einstellungen: Benutzer, Rechte, Freigaben und Einstellungen in einer Datei.

Nicht enthalten: deine Dateien, das Passwort des Hauptadministrators „basalt“, die
Netzwerkpasswörter (sie liegen nur bei Samba) und das E-Mail-Passwort. Die Datei enthält
die Passwort-Prüfwerte der Benutzer und ist deshalb verschlüsselt:

  Schlüssel  = scrypt(Passphrase, Salz)            64 Byte: 32 zum Verschlüsseln, 32 zum Beglaubigen
  Verschl.   = Klartext XOR HMAC-SHA256(Schlüssel1, Nonce || Zähler)   (HMAC als Zufallsfunktion)
  Beglaub.   = HMAC-SHA256(Schlüssel2, alles davor)    erst prüfen, dann entschlüsseln

Nur die Python-Standardbibliothek, damit nichts nachinstalliert werden muss.
"""
import base64
import binascii
import hashlib
import hmac
import json
import os
import threading
import time

from . import config, shares, users
from .files import FileError

MAGIC = b"MASTIFFOS-SICHERUNG\x01"
N, R, P = 2 ** 15, 8, 1                  # rund 32 MB Arbeitsspeicher
MIN_PHRASE = 10
MAX_FILE = 512 * 1024
FORMAT = 1
_kdf = threading.Lock()                  # nie mehrere teure Ableitungen gleichzeitig


class BackupError(FileError):
    pass


def _keys(phrase, salt):
    with _kdf:
        raw = hashlib.scrypt(phrase.encode("utf-8"), salt=salt, n=N, r=R, p=P, dklen=64, maxmem=2 ** 26)
    return raw[:32], raw[32:]


def _stream(key, nonce, length):
    blocks = bytearray()
    counter = 0
    while len(blocks) < length:
        blocks += hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        counter += 1
    return bytes(blocks[:length])


def _xor(data, pad):
    return (int.from_bytes(data, "big") ^ int.from_bytes(pad, "big")).to_bytes(len(data), "big") if data else b""


def check_phrase(phrase):
    if not isinstance(phrase, str) or len(phrase) < MIN_PHRASE or len(phrase) > 1024:
        raise BackupError("Die Passphrase braucht mindestens %d Zeichen." % MIN_PHRASE)


def seal(data, phrase):
    check_phrase(phrase)
    salt, nonce = os.urandom(16), os.urandom(16)
    enc, mac = _keys(phrase, salt)
    cipher = _xor(data, _stream(enc, nonce, len(data)))
    head = MAGIC + salt + nonce + cipher
    return head + hmac.new(mac, head, hashlib.sha256).digest()


def unseal(blob, phrase):
    if not isinstance(phrase, str) or len(blob) < len(MAGIC) + 16 + 16 + 32 or not blob.startswith(MAGIC):
        raise BackupError("Das ist keine MastiffOS-Sicherung.")
    start = len(MAGIC)
    salt, nonce = blob[start:start + 16], blob[start + 16:start + 32]
    cipher, tag = blob[start + 32:-32], blob[-32:]
    enc, mac = _keys(phrase, salt)
    if not hmac.compare_digest(hmac.new(mac, blob[:-32], hashlib.sha256).digest(), tag):
        raise BackupError("Passphrase falsch oder Datei beschädigt. Es wurde nichts verändert.")
    return _xor(cipher, _stream(enc, nonce, len(cipher)))


# ------------------------------------------------------------------ Inhalt
def collect(app):
    """Alles, was gesichert wird. Das Passwort der E-Mail-Einrichtung bleibt draußen."""
    return {"format": FORMAT, "produkt": "mastiffos", "version": config.VERSION, "erstellt": int(time.time()),
            "rechnername": app.hostname,
            "benutzer": app.users.load()["benutzer"],
            "freigaben": app.shares.load()["freigaben"],
            "einstellungen": {"update_suche": app.online.overview()["auto"],
                              "pruefung_tage": app.checks.interval(),
                              "mail": app.mailer.public(keep_secret=False)}}


def create(app, phrase):
    check_phrase(phrase)
    data = json.dumps(collect(app), ensure_ascii=False).encode("utf-8")
    return seal(data, phrase)


def decode(text_b64, phrase):
    """Datei -> geprüfter Inhalt. Wirft BackupError, ändert nichts."""
    try:
        blob = base64.b64decode(text_b64, validate=True) if isinstance(text_b64, str) else b""
    except (binascii.Error, ValueError):
        raise BackupError("Die Datei ist beschädigt.") from None
    if not 0 < len(blob) <= MAX_FILE:
        raise BackupError("Die Datei ist ungültig oder zu groß.")
    try:
        data = json.loads(unseal(blob, phrase).decode("utf-8"))
    except (ValueError, UnicodeError):
        raise BackupError("Der Inhalt der Sicherung ist beschädigt.") from None
    if not isinstance(data, dict) or data.get("produkt") != "mastiffos" or type(data.get("format")) is not int:
        raise BackupError("Das ist keine MastiffOS-Sicherung.")
    if data["format"] > FORMAT:
        raise BackupError("Die Sicherung stammt von einer neueren MastiffOS-Version. Bitte zuerst aktualisieren.")
    try:
        people = users.sanitize({"rev": 0, "benutzer": data.get("benutzer")})["benutzer"]
        folders = shares.sanitize({"rev": 0, "freigaben": data.get("freigaben")})["freigaben"]
    except (ValueError, TypeError, KeyError, AttributeError):
        raise BackupError("Benutzer oder Freigaben in der Sicherung sind ungültig.") from None
    if len(people) != len(data.get("benutzer") or {}):
        raise BackupError("Die Sicherung enthält ungültige Benutzer. Es wurde nichts verändert.")
    settings = data.get("einstellungen") if isinstance(data.get("einstellungen"), dict) else {}
    return {"benutzer": people, "freigaben": folders, "einstellungen": settings,
            "erstellt": data.get("erstellt") if type(data.get("erstellt")) is int else None,
            "version": str(data.get("version", ""))[:20], "rechnername": str(data.get("rechnername", ""))[:64]}


def restore(app, content):
    """Schreibt Benutzer, Freigaben und Einstellungen. Geht etwas schief, kommt der alte Stand zurück."""
    with app.users._lock:                              # Benutzerliste und Freigaben nicht gleichzeitig ändern
        with app.shares._lock:
            old_users, old_shares = app.users._open(), app.shares.load()
            try:
                new_users = {"rev": old_users["rev"], "benutzer": content["benutzer"]}
                app.users._save(new_users)             # erhöht die Nummer, damit der root-Dienst es merkt
                new_shares = {"rev": old_shares["rev"], "freigaben": content["freigaben"]}
                app.shares._save(new_shares)           # stößt auch den root-Dienst an
            except Exception:
                app.users._save(dict(old_users))
                app.shares._save(dict(old_shares, rev=app.shares.load()["rev"]))
                raise
    settings = content["einstellungen"]
    try:
        if isinstance(settings.get("update_suche"), bool):
            app.online.set_auto(settings["update_suche"])
        if type(settings.get("pruefung_tage")) is int:
            app.checks.set_interval(settings["pruefung_tage"])
        if isinstance(settings.get("mail"), dict):
            app.mailer.restore(settings["mail"])
    except FileError:
        pass                                           # ein unpassender Einzelwert ändert nicht den Rest
    return {"benutzer": len(content["benutzer"]), "freigaben": len(content["freigaben"])}
