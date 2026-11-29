"""Sucht auf GitHub nach neuen Versionen.

Gelesen wird eine kleine, signierte Beschreibung (neueste.json). Heruntergeladen wird nur
auf Wunsch eines Administrators; geprüft und installiert wird wie bei einer von Hand
gewählten Datei. Nichts wird von selbst installiert.
"""
import hashlib
import io
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.request

from . import config, update
from .files import CHUNK, FileError

MANIFEST, SIGNATURE, PACKAGE = "neueste.json", "neueste.json.sig", "mastiffos.sh"
MAX_MANIFEST, MAX_SIGNATURE = 64 * 1024, 1024
INTERVAL = 24 * 3600          # automatisch einmal täglich
RETRY = 6 * 3600              # nach einem Fehlschlag früher
FRESH = 48 * 3600             # länger gilt „aktuell“ nicht
SHA = re.compile(r"[0-9a-f]{64}")


class SearchError(Exception):
    pass


class HttpsOnly(urllib.request.HTTPRedirectHandler):
    """GitHub leitet auf seinen Dateispeicher um. Unverschlüsselt wird nie weitergefolgt."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise SearchError("Die Antwort verweist auf eine unverschlüsselte Adresse.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit, seconds=300):
    if not url.lower().startswith("https://"):
        raise SearchError("Die Update-Adresse muss mit https:// beginnen.")
    opener = urllib.request.build_opener(HttpsOnly)
    request = urllib.request.Request(url, headers={"User-Agent": "MastiffOS", "Cache-Control": "no-cache"})
    stop = time.monotonic() + seconds
    try:
        with opener.open(request, timeout=20) as response:
            data = bytearray()
            while len(data) <= limit:
                block = response.read1(min(CHUNK, limit + 1 - len(data)))
                if not block:
                    break
                data += block
                if time.monotonic() > stop:
                    raise SearchError("Das Herunterladen hat zu lange gedauert.")
            if len(data) <= limit and response.length:        # angekündigte Länge nicht erreicht
                raise SearchError("Die Übertragung wurde abgebrochen.")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise SearchError("Auf GitHub ist noch keine Version veröffentlicht.") from None
        raise SearchError("GitHub hat mit Fehler %d geantwortet." % error.code) from None
    except SearchError:
        raise
    except Exception as error:               # Netz, DNS, TLS, abgebrochene Übertragung
        if isinstance(getattr(error, "reason", error), ssl.SSLCertVerificationError):
            raise SearchError("Die sichere Verbindung zu GitHub ließ sich nicht prüfen. "
                              "Uhrzeit des Systems kontrollieren.") from None
        raise SearchError("GitHub ist nicht erreichbar. Internetverbindung prüfen.") from None
    if len(data) > limit:
        raise SearchError("Die Antwort ist größer als erlaubt.")
    return bytes(data)


def read_manifest(data):
    """Streng: unbekannte oder falsche Angaben werden nicht benutzt."""
    try:
        info = json.loads(data.decode("utf-8"))
        if info["produkt"] != "mastiffos" or info["format"] != 1:
            raise ValueError
        update.version_tuple(info["version"])
        size, checksum, notes = info["groesse"], info["sha256"], info["neu"]
        if type(size) is not int or not 0 < size <= update.MAX_SIZE:
            raise ValueError
        if not isinstance(checksum, str) or not SHA.fullmatch(checksum) or not isinstance(notes, list):
            raise ValueError
        date = info.get("datum", "")
        if not isinstance(date, str) or not re.fullmatch(r"(\d{4}-\d\d-\d\d)?", date):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError, update.UpdateError, RecursionError):
        raise SearchError("Die Angaben auf GitHub sind fehlerhaft.") from None
    return {"version": info["version"], "groesse": size, "sha256": checksum, "datum": date,
            "neu": [str(n)[:200] for n in notes][:20]}


class Search:
    def __init__(self, cfg, updates, get=fetch, clock=time.time, log=None):
        self.updates = updates
        self.log = log or (lambda kind, text, **kw: None)
        self.url = cfg["update_url"].rstrip("/") + "/"
        self.key = cfg["key_file"]
        self.path = os.path.join(cfg["state_dir"], "update-suche.json")
        self.get, self.clock = get, clock
        self._file = threading.Lock()
        self._busy = threading.Lock()

    # -------------------------------------------------------------- Zustand
    def _load(self):
        return update._read_json(self.path) or {}

    def _change(self, **values):
        with self._file:
            state = self._load()
            state.update(values)
            with open(self.path + ".neu", "w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False)
            os.replace(self.path + ".neu", self.path)

    @staticmethod
    def _newer(offer):
        try:
            return update.version_tuple(offer["version"]) > update.version_tuple(config.VERSION)
        except (TypeError, KeyError, update.UpdateError):
            return False

    def overview(self):
        state, now = self._load(), self.clock()
        offer = state.get("angebot")
        success, error = state.get("erfolg"), state.get("fehler")
        if self._newer(offer):
            kind = "neu"
        elif success and not error and 0 <= now - success < FRESH:
            kind = "aktuell"                 # nur nach einer wirklich gelungenen, frischen Suche
        else:
            kind = "unbekannt"
        return {"auto": state.get("auto", True) is not False, "zustand": kind, "erfolg": success,
                "fehler": error, "angebot": offer if kind == "neu" else None,
                "veroeffentlicht": offer["version"] if offer else None}

    def available(self):
        offer = self._load().get("angebot")
        return offer["version"] if self._newer(offer) else None

    def set_auto(self, on):
        if not isinstance(on, bool):
            raise FileError("Ungültige Angabe.")
        self._change(auto=on)

    # -------------------------------------------------------------- Suchen
    def search(self):
        if not self._busy.acquire(blocking=False):
            raise FileError("Die Suche läuft schon.", 409)
        try:
            self._change(versucht=int(self.clock()))
            try:
                data = self.get(self.url + MANIFEST, MAX_MANIFEST)
                signature = self.get(self.url + SIGNATURE, MAX_SIGNATURE)
                try:
                    update.verify(data, signature, self.key)
                except update.UpdateError:
                    raise SearchError("Die Angaben auf GitHub sind nicht mit deinem Schlüssel unterschrieben.") from None
                offer = read_manifest(data)
            except SearchError as failed:
                self._change(fehler=str(failed))
                self.log("warnung", "Update-Suche fehlgeschlagen: " + str(failed), once=("suche-fehler", 6 * 3600))
            else:
                known = self._load().get("gemeldet")
                self._change(angebot=offer, erfolg=int(self.clock()), fehler=None)
                self.log("system", "Update-Suche erfolgreich")
                if self._newer(offer) and known != offer["version"]:
                    self._change(gemeldet=offer["version"])
                    self.log("system", "Neue Version %s ist verfügbar" % offer["version"], mail=True)
        finally:
            self._busy.release()
        return self.overview()

    def download(self):
        """Lädt die angebotene Version und legt sie wie eine hochgeladene Datei bereit."""
        offer = self._load().get("angebot")
        if not self._newer(offer):
            raise FileError("Es ist keine neuere Version bekannt. Bitte zuerst suchen.", 409)
        if not self._busy.acquire(blocking=False):
            raise FileError("Die Suche läuft schon.", 409)
        try:
            try:
                data = self.get(self.url + PACKAGE, offer["groesse"])
            except SearchError as failed:
                raise FileError(str(failed), 502) from None
            if len(data) != offer["groesse"] or hashlib.sha256(data).hexdigest() != offer["sha256"]:
                raise FileError("Die geladene Datei passt nicht zur Beschreibung. Bitte erneut suchen.", 502)
            info = self.updates.save(io.BytesIO(data), len(data))      # prüft Signatur und Version
            if info["version"] != offer["version"]:
                self.updates.discard()
                raise FileError("Die geladene Datei enthält eine andere Version. Bitte erneut suchen.", 502)
            return info
        finally:
            self._busy.release()

    # -------------------------------------------------------------- täglich
    def due(self):
        state = self._load()
        if state.get("auto", True) is False:
            return False
        tried = state.get("versucht")
        if not tried:
            return True
        age = self.clock() - tried
        return age < 0 or age >= (RETRY if state.get("fehler") else INTERVAL)

    def start(self, delay=60, pause=900):
        def loop():
            time.sleep(delay)
            while True:
                try:
                    if self.due():
                        self.search()
                except FileError:
                    pass
                except Exception as error:   # die Suche darf den Dienst nie mitreißen
                    print("Update-Suche fehlgeschlagen:", type(error).__name__, flush=True)
                time.sleep(pause)
        threading.Thread(target=loop, daemon=True).start()
