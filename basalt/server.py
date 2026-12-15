"""Webdienst von MastiffOS. Nur Python-Standardbibliothek."""
import base64
import ipaddress
import json
import os
import re
import shutil
import socket
import ssl
import sys
import threading
import queue
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from . import backup, config, gesundheit, prognose, qr, system
from .access import Access
from .auth import Auth
from .checks import Checker
from .events import ARTEN, Events
from .files import CHUNK, FileError, Store
from .geraete import Geraete, pairing_uri
from .mail import Mailer
from .meldungen import Taeglich
from .platten import Platten
from .einrichtung import Einrichtung
from .netz import Netz
from .pool import Pool
from .power import Power
from .stickbau import Stick
from . import laufwerk
from .laufwerk import Laufwerke
from .dokumente import Dokumente
from .usb import Usb
from .fotos import Fotos
from .vorschau import Vorschau
from .sftp import Sftp
from .wireguard import WireGuard, WgError
from .paket import Pakete, PaketError
from .tailscale import Tailscale, is_tailscale as tailscale_net
from .webdav import PREFIX as DAV, Dav
from .icloud import ICloud
from .suche import Suche
from .auftraege import Auftraege
from .zusatz import Zusatz
from .shares import Shares
from .update import Updates
from .online import Search
from . import users
from .users import ADMIN, MAIN, USER, Users
from .zeitreise import Zeitreise

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/desktop.css": ("desktop.css", "text/css; charset=utf-8"),
          "/skala.js": ("skala.js", "text/javascript; charset=utf-8"),
          "/optik.js": ("optik.js", "text/javascript; charset=utf-8"),
          "/illu.js": ("illu.js", "text/javascript; charset=utf-8"),
          "/roboto.woff": ("roboto.woff", "font/woff"),
          "/hinweise.js": ("hinweise.js", "text/javascript; charset=utf-8"),
          "/widgets.js": ("widgets.js", "text/javascript; charset=utf-8"),
          "/desktop.js": ("desktop.js", "text/javascript; charset=utf-8"),
          "/intro.js": ("intro.js", "text/javascript; charset=utf-8"),
          "/intro/kopf.png": ("intro/kopf.png", "image/png"),
          "/intro/kiefer.png": ("intro/kiefer.png", "image/png"),
          "/intro/innen.png": ("intro/innen.png", "image/png"),
          "/icon.png": ("icon.png", "image/png"),
          "/icon-192.png": ("icon-192.png", "image/png"),
          "/icon-512.png": ("icon-512.png", "image/png"),
          "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
          "/logo.png": ("logo.png", "image/png")}
IMAGES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
          ".gif": "image/gif", ".webp": "image/webp"}
CSP = ("default-src 'self'; img-src 'self'; script-src 'self'; style-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-src 'self'; frame-ancestors 'self'")
LOCAL_SUFFIXES = ("local", "lan", "home", "fritz.box", "home.arpa", "speedport.ip", "internal")
SCAN_SECONDS = 300
ROLE_TEXT = {"admin": "Administrator", "benutzer": "Benutzer"}
CA_PATH = "/mastiffos-zertifikat.crt"        # öffentlich: nur das Zertifikat der Zertifizierungsstelle
# Nur das dürfen normale Benutzer. Alles andere ist Administratoren vorbehalten.
USER_GET = {"/api/home", "/api/files", "/api/search", "/api/trash", "/api/download", "/api/vorschau", "/api/zip", "/api/zeitreise/freigaben",
            "/api/zeitreise/punkte", "/api/zeitreise/ordner", "/api/zeitreise/unterschiede", "/api/zeitreise/datei", "/api/auftraege", "/api/upload/stand", "/api/sftp"}
USER_POST = {"/api/upload", "/api/folder", "/api/rename", "/api/delete", "/api/delete-many", "/api/move", "/api/copy", "/api/trash/restore",
             "/api/trash/net-restore", "/api/password", "/api/logout", "/api/zeitreise/zurueck", "/api/auftraege/abbrechen", "/api/zippen", "/api/upload/teil", "/api/kopieren/pruefen", "/api/sftp/schluessel", "/api/sftp/schluessel/loeschen"}


def _percent(part, whole):
    return round(part * 100 / whole) if whole else 0


def allowed_client(host, tailscale=False):
    """Heimnetz, dieser Rechner selbst und, wenn der Schalter an ist, das Tailnet (Tailscale)."""
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local or (tailscale and tailscale_net(host))


def allowed_host(header, hostname, extra=()):
    """Schutz vor fremden Namen, die auf diese Adresse zeigen (DNS-Rebinding)."""
    if not header:
        return False
    try:
        name = urlsplit("//" + header).hostname
    except ValueError:
        return False
    if not name:
        return False
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        pass
    name, own = name.rstrip("."), hostname.lower().split(".")[0]
    if name in ("localhost", own) or name in [e.lower() for e in extra]:
        return True
    return any(name == own + "." + suffix for suffix in LOCAL_SUFFIXES)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


class Tls:
    """Hält den TLS-Kontext. Ein erneuertes Zertifikat gilt für neue Verbindungen ohne Neustart.
    Gibt es ein Zertifikat von Tailscale (Let's Encrypt), bekommt der .ts.net-Name dieses (SNI)."""

    def __init__(self, folder):
        self.cert = os.path.join(folder, "server.crt")
        self.key = os.path.join(folder, "server.key")
        self.ca = os.path.join(folder, "ca.crt")
        self.ts_cert = os.path.join(folder, "tailscale.crt")
        self.ts_key = os.path.join(folder, "tailscale.key")
        self.ts_name = os.path.join(folder, "tailscale.name")
        self._context, self._stamp, self._lock = None, None, threading.Lock()

    @staticmethod
    def _stamp_of(*paths):
        out = []
        for path in paths:
            try:
                out.append(os.stat(path).st_mtime_ns)
            except OSError:
                out.append(None)
        return tuple(out)

    @staticmethod
    def _make(cert, key):
        fresh = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        fresh.minimum_version = ssl.TLSVersion.TLSv1_2
        fresh.load_cert_chain(cert, key)
        return fresh

    def _tailscale_context(self):
        try:
            with open(self.ts_name, encoding="utf-8") as handle:
                name = handle.read(200).strip().lower()
            return name, self._make(self.ts_cert, self.ts_key)
        except (ssl.SSLError, OSError, ValueError):
            return None, None

    def context(self):
        main = self._stamp_of(self.cert, self.key)
        if None in main:
            return self._context
        stamp = main + self._stamp_of(self.ts_cert, self.ts_key, self.ts_name)
        with self._lock:
            if stamp != self._stamp:
                try:
                    fresh = self._make(self.cert, self.key)
                except (ssl.SSLError, OSError):
                    return self._context        # Zertifikat und Schlüssel noch nicht zusammenpassend: später erneut
                name, other = self._tailscale_context()
                if other is not None:
                    def pick(sock, server_name, _ctx, name=name, other=other):
                        if server_name and server_name.lower().rstrip(".") == name:
                            sock.context = other
                    fresh.sni_callback = pick
                self._context, self._stamp = fresh, stamp
            return self._context

    def ready(self):
        return self.context() is not None

    def ca_certificate(self):
        try:
            with open(self.ca, "rb") as handle:
                return handle.read(65536)
        except OSError:
            return None


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.store = Store(cfg["data_dir"])
        self.users = Users(cfg["state_dir"], cfg["run_dir"])
        self.auth = Auth(os.path.join(cfg["state_dir"], "auth.json"), self.users)
        self.shares = Shares(self.store, cfg["state_dir"], cfg["status_dir"], self.users.rev)
        self.users.changed = self.shares.request_apply
        self.store.user_limit = lambda name: self.users.quota_bytes(name)
        self.store.limit_of = lambda name: next((s.get("grenze_gb", 0) for s in self.shares.load()["freigaben"] if s["name"] == name), 0) * 10 ** 9
        self.hostname = socket.gethostname()
        self.events = Events(os.path.join(cfg["state_dir"], "ereignisse.log"))
        self.mailer = Mailer(cfg["state_dir"], self.hostname, self.events)
        self.events.notify = self.mailer.notify
        self.updates = Updates(cfg, threading.Lock())
        self.online = Search(cfg, self.updates, log=self.events.add)
        self.checks = Checker(self.store, cfg["state_dir"], log=self.events.add)
        self.power = Power(cfg, self.updates)
        self.netz = Netz(cfg, self.hostname)
        self.pool = Pool(cfg, self.store)
        self.einrichtung = Einrichtung(cfg["state_dir"])
        self.platten = Platten(cfg)
        self.zeitreise = Zeitreise(cfg, self.store)
        self.verlauf = prognose.Verlauf(os.path.join(cfg["state_dir"], "speicherverlauf.json"))
        self.geraete = Geraete(cfg["state_dir"])
        self.usb = Usb(cfg, self.store)
        self.stick = Stick(cfg)
        self.laufwerke = Laufwerke(cfg)
        self.dokumente = Dokumente(cfg)
        self.fotos = Fotos(cfg, self.store)
        self.vorschau = Vorschau(cfg, self.store)
        self.dav = Dav(self)
        self.sftp = Sftp(cfg, self.shares)
        self.tailscale = Tailscale(cfg)
        self.wireguard = WireGuard(cfg)
        self.pakete = Pakete(cfg)
        self.icloud = ICloud(cfg, self.store)
        self.suche = Suche(cfg, self.store)
        self.auftraege = Auftraege(self.store, on_done=self._auftrag_fertig)
        self.zusatz = Zusatz(cfg)
        self.gemeldet = Taeglich(os.path.join(cfg["state_dir"], "gemeldet.json"))
        self.monitor = system.Monitor()
        self.tls = Tls(cfg["tls_dir"])
        self.encrypted = False              # setzt main(), sobald die verschlüsselte Oberfläche läuft
        self._scan = None
        self._scan_at = 0
        self._scan_lock = threading.Lock()
        self.dirty = True

    def scan(self):
        """Zwischengespeichert, damit große Ordner den Pi nicht dauernd beschäftigen."""
        with self._scan_lock:
            age = time.monotonic() - self._scan_at
            if self._scan is None or age > SCAN_SECONDS or (self.dirty and age > 10):
                self.dirty = False
                started = time.monotonic()
                self._scan = self.store.scan()
                self._scan_at = time.monotonic()
                if self._scan_at - started > 5:
                    print("Hinweis: Ordner zählen dauerte %.0f s" % (self._scan_at - started))
            return self._scan

    def storage(self):
        """Nur Anzeige. Im Container sind die echten Laufwerke nicht verlässlich sichtbar."""
        machine = system.machine()
        container = machine["art"] == "container"
        data = system.disk(self.store.root) if self.store.available() else None
        volumes = [{"zweck": "System", **(system.disk("/") or {})}]
        if data and data["eigenes"]:
            volumes.insert(0, {"zweck": "Daten", **data})
        elif data:
            volumes[0]["zweck"] = "System und Daten"
        return {"volumes": volumes, "container": container,
                "laufwerke": None if container else system.block_devices(),
                "datentraeger_da": self.store.available(),
                "platten": self.platten.overview(), "prognose": self.forecast(), "pool": self.pool.overview()}

    def forecast(self):
        disk = system.disk(self.store.root) if self.store.available() else None
        if not disk:
            return {"zustand": "unbekannt", "tage": None, "pro_tag": None}
        return prognose.forecast(self.verlauf.points(), disk["gesamt"])

    def extra_hosts(self):
        """Zusätzlich erlaubte Rechnernamen: aus der Einstellung und der Tailnet-Name, wenn der Zugang an ist."""
        name = self.tailscale.host_name()
        return list(self.cfg.get("hosts", ())) + ([name] if name else [])

    def tun_info(self):
        """Ohne /dev/net/tun startet Tailscale nicht (typisch: LXC-Container unter Proxmox)."""
        try:
            with open(self.cfg["container_file"], encoding="utf-8") as handle:
                container = handle.read(40).strip()
        except OSError:
            container = ""
        return {"tun": os.path.exists(self.cfg["tun_path"]), "container": container if re.fullmatch(r"[a-z0-9-]{1,30}", container) else ""}

    def tailscale_info(self):
        cert = _read_json(os.path.join(self.cfg["status_dir"], "zertifikat.json")) or {}
        https = cert.get("tailscale_https") if isinstance(cert.get("tailscale_https"), dict) else {}
        info = dict(self.tailscale.overview(cert.get("tailscale_zertifikat")), **self.tun_info())
        name = https.get("name") if isinstance(https.get("name"), str) else ""
        info["https"] = {"ok": bool(name) and name == info.get("name"), "ablauf": https.get("ablauf") if isinstance(https.get("ablauf"), int) else None,
                         "meldung": https.get("meldung")[:400] if isinstance(https.get("meldung"), str) else ""}
        return info

    def health(self):
        """Gesundheitsring: sammelt die Tatsachen und lässt gesundheit.py rechnen."""
        disk = system.disk(self.store.root) if self.store.available() else None
        cert = _read_json(os.path.join(self.cfg["status_dir"], "zertifikat.json")) or {}
        mail = self.mailer.configured()
        day_ago = time.time() - 86400
        errors = sum(1 for e in self.events.recent("fehler", 100) if e.get("t", 0) >= day_ago)
        zeit = self.zeitreise.overview(sizes=False)
        facts = {"container": system.machine()["art"] == "container", "platten": self.platten.overview(),
                 "zeitreise": zeit, "pruefung": self.checks.summary(),
                 "belegt_prozent": _percent(disk["belegt"], disk["gesamt"]) if disk else None,
                 "prognose": self.forecast(), "https": self.encrypted, "zertifikat_ablauf": cert.get("server_ablauf"),
                 "ungenutzte_geraete": len(self.geraete.unused()), "neue_version": self.online.available(),
                 "strom": self.monitor.power, "temperatur": system.temperature(),
                 "auto_suche": self.online.overview().get("auto"), "mail": mail, "fehler_24h": errors,
                 "pool": self.pool.state()}
        return gesundheit.bewerten(facts)

    def app_status(self):
        """Was die iOS-App sehen darf: nur Lesbares, keine Dateinamen."""
        health = self.health()
        disk = system.disk(self.store.root) if self.store.available() else None
        platten = self.platten.overview()
        zeit = self.zeitreise.overview(sizes=False)
        return {"version": config.VERSION, "hostname": self.hostname, "laufzeit": system.uptime(),
                "gesundheit": {"punkte": health["punkte"], "stufe": health["stufe"], "text": health["text"],
                               "offen": [{"stufe": c["stufe"], "titel": c["titel"], "text": c["text"]} for c in health["offen"]]},
                "speicher": {"gesamt": disk["gesamt"], "frei": disk["frei"], "belegt": disk["belegt"]} if disk else None,
                "prognose": self.forecast(),
                "platten": [{"modell": p.get("modell"), "art": p.get("art"), "zustand": p.get("zustand"),
                             "temperatur": p.get("temperatur")} for p in platten["platten"]],
                "zeitreise": {"aktiv": zeit["einstellungen"]["aktiv"],
                              "freigaben": [{"name": f["name"], "anzahl": f["anzahl"], "letzter": f["letzter"]}
                                            for f in zeit["freigaben"] if f["an"]]},
                "ereignisse": [e for e in self.events.recent(None, 20)]}

    # ---- Hintergrundarbeit: Verlauf festhalten, Platten und Zeitreise beobachten ----
    def _auftrag_fertig(self, job):
        self.dirty = True
        word = "Packen" if job["art"] == "packen" else "Kopieren"
        text = {"fertig": "gepackt" if job["art"] == "packen" else "kopiert", "abgebrochen": word + " abgebrochen", "fehler": word + " fehlgeschlagen"}[job["zustand"]]
        self.events.add("aenderung" if job["zustand"] == "fertig" else "warnung",
                        "%s: %s%s" % (job["titel"], text, " (" + job["fehler"] + ")" if job["fehler"] and job["zustand"] == "fehler" else ""),
                        user=job["benutzer"])

    def wartung(self):
        self.icloud.tick()
        if self.store.available() and self.suche.due():
            self.suche.start()
        if self.store.available():
            disk = system.disk(self.store.root)
            if disk:
                self.verlauf.add(disk["belegt"])
        keys = set()
        for disk in self.platten.overview()["platten"]:
            if disk.get("zustand") not in ("beobachten", "kritisch"):
                continue
            key = "platte:%s:%s" % (disk.get("kennung") or disk.get("geraet"), disk["zustand"])
            keys.add(key)
            critical = disk["zustand"] == "kritisch"
            if self.gemeldet.due(key, 12 if critical else 24):
                note = disk["hinweise"][0]["text"] if disk.get("hinweise") else ""
                self.events.add("fehler" if critical else "warnung",
                                "Platte %s: %s" % (disk.get("modell") or disk.get("geraet"), note), mail=True)
        self.gemeldet.keep_only("platte:", keys)
        keys = set()
        for key, text in laufwerk.fehlende(self.cfg):
            keys.add(key)
            if self.gemeldet.due(key, 12):
                self.events.add("fehler", text, mail=True)
        self.gemeldet.keep_only("laufwerk:", {k for k in keys if k.startswith("laufwerk:")})
        self.gemeldet.keep_only("ordner:", {k for k in keys if k.startswith("ordner:")})
        keys = set()
        try:
            fristen = self.dokumente.fristen()
        except Exception:
            fristen = []
        for key, text, spaet in fristen:
            keys.add(key)
            if self.gemeldet.due(key, 12 if spaet else 24):
                self.events.add("warnung", "Frist: " + " ".join(text.split()), mail=True)
        self.gemeldet.keep_only("dokument:", keys)
        keys = set()
        try:
            garantien = self.dokumente.garantien()
        except Exception:
            garantien = []
        for key, text in garantien:
            keys.add(key)
            if self.gemeldet.due(key, 24 * 7):
                self.events.add("warnung", text, mail=True)
        self.gemeldet.keep_only("garantie:", keys)
        keys = set()
        zeit = self.zeitreise.overview(sizes=False)
        for share in zeit["freigaben"]:
            if share["an"] and share.get("ergebnis") == "fehler":
                key = "zeit:" + share["name"]
                keys.add(key)
                if self.gemeldet.due(key, 24):
                    self.events.add("warnung", "Zeitreise für „%s“: %s" % (share["name"], share.get("meldung") or "Fehler"),
                                    mail=True)
        if zeit["veraltet"]:
            keys.add("zeit:lauf")
            if self.gemeldet.due("zeit:lauf", 24):
                self.events.add("warnung", "Zeitreise: Seit Stunden gab es keinen Lauf. Zeitgeber „basalt-zeitreise“ prüfen.",
                                mail=True)
        self.gemeldet.keep_only("zeit:", keys)

    def wartung_schleife(self):
        while True:
            try:
                self.wartung()
            except Exception as error:      # Wartung darf den Dienst nie beenden
                print("Wartungsfehler:", error, file=sys.stderr)
            time.sleep(300)

    def security(self):
        """Angaben zur verschlüsselten Verbindung für Einstellungen und Übersicht."""
        info = _read_json(os.path.join(self.cfg["status_dir"], "zertifikat.json")) or {}
        return {"https": self.encrypted, "https_port": self.cfg["https_port"],
                "zertifikat": {k: info.get(k) for k in ("ca_fingerabdruck", "ca_ablauf", "server_ablauf", "namen")}
                if info else None}

    def announce(self):
        """Beim Start ins Protokoll: Start, Ergebnis eines Updates, Zustand der Verschlüsselung."""
        marker = os.path.join(self.cfg["state_dir"], "ereignisse.stand")
        seen = _read_json(marker) or {}
        uptime = system.uptime()
        if isinstance(uptime, (int, float)) and uptime < 300:
            self.events.add("system", "System gestartet")
        self.events.add("system", "MastiffOS %s gestartet" % config.VERSION)
        status = self.updates.status() or {}
        if status.get("zustand") in ("fertig", "fehler") and status.get("zeit", 0) > seen.get("update", 0):
            good = status["zustand"] == "fertig"
            self.events.add("system" if good else "fehler", ("Update: " if good else "Update fehlgeschlagen: ")
                            + str(status.get("meldung", ""))[:200], mail=True)
            seen["update"] = status.get("zeit", 0)
            try:
                with open(marker, "w", encoding="utf-8") as handle:
                    json.dump(seen, handle)
            except OSError:
                pass
        if not self.encrypted:
            self.events.add("warnung", "Verschlüsselung nicht verfügbar: Die Oberfläche läuft unverschlüsselt. "
                            "Zertifikate prüfen: journalctl -u basalt-zertifikat", mail=True)

    def home(self, access):
        """Startseite eines Benutzers: nur seine eigenen Freigaben."""
        return {"version": config.VERSION, "hostname": self.hostname, "adresse": system.address(),
                "benutzer": access.name, "datentraeger_da": self.store.available(),
                "freigaben": [{"name": n, "recht": r} for n, r in access.visible()]}

    def net_shares(self, access, write=True):
        """Freigaben, deren Netzwerk-Papierkorb dieser Benutzer sehen darf."""
        if access.admin:
            if not self.store.available():
                return []
            return [e["name"] for e in self.store.listdir("") if e["ordner"]]
        return [n for n, r in access.visible() if r == "schreiben"]

    def accounts(self):
        shares = self.shares.overview()
        rows = self.users.listing()
        for row in rows:
            row["netz"] = "ok" if row["haupt"] else shares["konten"].get(row["name"])
        return {"benutzer": rows, "gruppen": self.users.groups(), "freigaben": shares["freigaben"], "uebernommen": shares["uebernommen"],
                "fehler": shares["fehler"]}

    def account_detail(self, name):
        user = self.users.get(name)
        if not user:
            raise FileError("Benutzer nicht gefunden.", 404)
        shares = self.shares.overview()["freigaben"]
        rights = [{"name": s["name"], "aktiv": s["aktiv"],
                   "recht": "schreiben" if user["rolle"] == "admin" else s["rechte"].get(name, ""),
                   "gesamt": "schreiben" if user["rolle"] == "admin" else Users.effective(s["rechte"], user)} for s in shares]
        events = [e for e in self.events.recent(None, 1000) if e.get("von") == name][:15]
        return {"name": name, "rolle": user["rolle"], "aktiv": user["aktiv"], "haupt": name == MAIN,
                "abgelaufen": self.users.expired(name), **self.users.profile(name), "rechte": rights, "ereignisse": events,
                "gruppen": user.get("gruppen", []), "alle_gruppen": [g["name"] for g in self.users.groups()], "aendern": user.get("aendern") is True,
                "belegt": self.store.user_bytes(name) if self.store.available() else 0}

    def status(self):
        ready = self.store.available()
        history = list(self.monitor.history)
        shares = self.shares.overview()
        return {"version": config.VERSION, "hostname": self.hostname, "adresse": system.address(),
                "geraet": system.machine(), "laufzeit": system.uptime(), "cpu": self.monitor.cpu,
                "kerne": self.monitor.cores, "update": self.updates.status(), "neue_version": self.online.available(),
                "ram": system.memory(), "pruefung": self.checks.summary(), "temperatur": system.temperature(), "strom": self.monitor.power,
                "datentraeger_da": ready, "https": self.encrypted,
                "datentraeger": system.disk(self.store.root) if ready else None,
                "netz": history, "netz_abstand": self.monitor.INTERVAL,
                "inhalt": self.scan() if ready else None, "freigaben": shares, "prognose": self.forecast() if ready else None,
                "einrichtung_offen": self.einrichtung.offen()}


def file_kind(entry):
    """Sortierschlüssel „Art“: Endung in Großbuchstaben, Ordner vorweg (wie in der Oberfläche)."""
    if entry["ordner"]:
        return "Ordner"
    name = entry["name"]
    return (name.rsplit(".", 1)[1].upper() if "." in name.strip(".") else "DATEI")


def file_page(entries, query, level):
    """Ordnerinhalt: ohne „groesse“ alles (wie bisher), sonst eine sortierte Seite.
    „namen=1“ liefert nur die Namen und die Summe aller Größen (für „alle auswählen“)."""
    if query.get("namen") == "1":
        return {"namen": [e["name"] for e in entries], "bytes": sum(e.get("groesse") or 0 for e in entries),
                "gesamt": len(entries), "recht": level}
    try:
        size = min(1000, int(query.get("groesse", "0")))
    except ValueError:
        size = 0
    if size <= 0:
        return {"eintraege": entries, "recht": level}
    key, back = query.get("sort", "name"), query.get("richtung") == "ab"
    keys = {"zeit": lambda e: e.get("zeit") or 0, "groesse": lambda e: e.get("groesse") or 0, "art": file_kind}
    pick = keys.get(key, lambda e: e["name"].casefold())
    ordered = sorted(sorted(entries, key=lambda e: e["name"].casefold()), key=pick, reverse=back)
    ordered.sort(key=lambda e: not e["ordner"])          # Ordner stehen immer oben (stabil)
    total = len(ordered)
    pages = max(1, -(-total // size))
    try:
        page = min(max(1, int(query.get("seite", "1"))), pages)
    except ValueError:
        page = 1
    return {"eintraege": ordered[(page - 1) * size:page * size], "recht": level,
            "gesamt": total, "seite": page, "seiten": pages}


class Handler(BaseHTTPRequestHandler):
    server_version = "MastiffOS"
    sys_version = ""
    timeout = 60

    @property
    def app(self):
        return self.server.app

    def log_message(self, fmt, *args):        # Zugriffe nicht protokollieren (Dateinamen!)
        pass

    @property
    def secure(self):
        return isinstance(self.connection, ssl.SSLSocket)

    def _cookie(self, value=""):
        """Sitzungs-Cookie. Über HTTPS zusätzlich „Secure“: es wandert nie unverschlüsselt."""
        base = "basalt=%s; HttpOnly; SameSite=Strict; Path=/" % value
        if not value:
            base = "basalt=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/"
        return base + ("; Secure" if self.secure else "")

    def audit(self, text, kind="aenderung", user=None, mail=False, once=None):
        self.app.events.add(kind, text, user=user, address=self.client_address[0], mail=mail, once=once)

    # ---- Antworten ---------------------------------------------------
    def _headers(self, status, kind, length, extra=()):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if not any(key == "Cache-Control" for key, _ in extra):
            self.send_header("Cache-Control", "no-store")
        for key, value in extra:
            self.send_header(key, value)
        self.end_headers()

    def json(self, data, status=200, extra=()):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body), extra)
        if self.command != "HEAD":
            self.wfile.write(body)

    STREAM_SECONDS = 300
    STREAM_BEAT = 15

    def _stream(self):
        """Server-Sent Events: neue Ereignisse kommen sofort. Nach fünf Minuten endet der Strom, der Browser verbindet neu."""
        channel = self.app.events.subscribe()
        if channel is None:
            self.fail("Es sind schon genug Ströme offen.", 503)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(b"retry: 5000\n\n")
            self.wfile.flush()
            end = time.monotonic() + self.STREAM_SECONDS
            while time.monotonic() < end:
                try:
                    entry = channel.get(timeout=self.STREAM_BEAT)
                    block = ("data: " + json.dumps(entry, ensure_ascii=False) + "\n\n").encode("utf-8")
                except queue.Empty:
                    block = b": ping\n\n"
                self.wfile.write(block)
                self.wfile.flush()
        except OSError:
            pass                           # der Browser hat die Verbindung geschlossen
        finally:
            self.app.events.unsubscribe(channel)

    def fail(self, message, status):
        self.json({"fehler": message}, status)

    # ---- Anfrage prüfen ----------------------------------------------
    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            return None
        return cookie["basalt"].value if "basalt" in cookie else None

    def _gate(self):
        if not allowed_client(self.client_address[0], self.app.tailscale.enabled()):
            self.fail("MastiffOS ist nur im Heimnetz erreichbar.", 403)
            return False
        if not allowed_host(self.headers.get("Host"), self.app.hostname, self.app.extra_hosts()):
            self.fail("Unbekannter Rechnername. Bitte die IP-Adresse verwenden.", 421)
            return False
        return True

    def _query(self):
        parts = urlsplit(self.path)
        return parts.path, {k: v[0] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}

    def _length(self):
        value = self.headers.get("Content-Length", "")
        if not value.isdigit():
            raise FileError("Länge der Daten fehlt.", 411)
        return int(value)

    def _body(self, limit=65536):
        length = self._length()
        if length > limit:
            raise FileError("Anfrage zu groß.", 413)
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except ValueError:
            raise FileError("Ungültige Anfrage.") from None
        if not isinstance(data, dict):
            raise FileError("Ungültige Anfrage.")
        return data

    @staticmethod
    def _text(data, key):
        value = data.get(key, "")
        if not isinstance(value, str):
            raise FileError("Ungültige Anfrage.")
        return value

    def _handle(self, method):
        try:
            if not self._gate():
                return
            path, query = self._query()
            method(path, query)
        except FileError as error:
            self.fail(error.message, error.status)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as error:
            print("Fehler bei %s: %r" % (urlsplit(self.path).path, error), file=sys.stderr)
            try:
                self.fail("Interner Fehler. Details im Systemprotokoll.", 500)
            except OSError:
                pass

    def _is_dav(self):
        path = urlsplit(self.path).path
        return path == DAV or path.startswith(DAV + "/")

    def _dav(self):
        """WebDAV: eigene Anmeldung (Basic) und eigene Antworten, deshalb außerhalb von _handle."""
        try:
            if not self._gate():
                return
            if not self._is_dav():
                return self.fail("Diese Methode gibt es hier nicht.", 405)
            self.app.dav.handle(self)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except Exception as error:
            print("Fehler bei WebDAV: %r" % (error,), file=sys.stderr)
            try:
                self.fail("Interner Fehler. Details im Systemprotokoll.", 500)
            except OSError:
                pass

    do_PUT = do_DELETE = do_PROPFIND = do_PROPPATCH = do_MKCOL = do_MOVE = do_COPY = do_LOCK = do_UNLOCK = do_OPTIONS = do_HEAD = _dav

    def do_GET(self):
        if self._is_dav():
            return self._dav()
        self._handle(self._get)

    def do_POST(self):
        self._handle(self._post)

    # ---- Lesen --------------------------------------------------------
    def _get(self, path, query):
        if path in STATIC:
            name, kind = STATIC[path]
            with open(os.path.join(WEB, name), "rb") as handle:
                body = handle.read()
            self._headers(200, kind, len(body))
            self.wfile.write(body)
        elif path == CA_PATH:
            send_certificate(self, self.app)
        elif path == "/api/session":
            user = self.app.auth.check(self.token())
            self.json({"angemeldet": bool(user), "hostname": self.app.hostname, "version": config.VERSION,
                       "benutzer": user["name"] if user else None, "rolle": user["rolle"] if user else None,
                       "passwort_aendern": bool(user and user.get("aendern")),
                       "verschluesselt": self.secure, "https": self.app.encrypted,
                       "https_port": self.app.cfg["https_port"]})
        elif path.startswith("/api/app/"):
            self._get_app(path)
        elif not path.startswith("/api/"):
            self.fail("Nicht gefunden.", 404)
        else:
            self._get_api(path, query)

    def _device(self):
        """Gekoppeltes Gerät (Geräteschlüssel im Kopf „Authorization“) oder None. Nur über HTTPS."""
        if not self.secure:
            raise FileError("Die App-Schnittstelle gibt es nur über die verschlüsselte Verbindung (HTTPS).", 403)
        header = self.headers.get("Authorization", "")
        return self.app.geraete.check(header[7:].strip() if header.startswith("Bearer ") else "")

    def _get_app(self, path):
        """Nur lesen, nur Zusammenfassungen, keine Dateinamen. Für die iOS-App."""
        device = self._device()
        if not device:
            self.fail("Dieses Gerät ist nicht gekoppelt.", 401)
        elif path == "/api/app/status":
            self.json(dict(self.app.app_status(), geraet=device["name"]))
        else:
            self.fail("Nicht gefunden.", 404)

    def _access(self):
        user = self.app.auth.check(self.token())
        self.app.store.actor.name = user["name"] if user else None
        return Access(user, self.app.shares.load()["freigaben"]) if user else None

    def _get_api(self, path, query):
        access = self._access()
        app = self.app
        if not access:
            self.fail("Bitte anmelden.", 401)
        elif access.must_change:
            self.fail("Bitte zuerst ein neues Passwort wählen.", 403)
        elif not access.admin and path not in USER_GET:
            self.fail("Das darf nur ein Administrator.", 403)
        elif path == "/api/home":
            self.json(app.home(access))
        elif path == "/api/users":
            self.json(app.accounts())
        elif path == "/api/users/detail":
            self.json(app.account_detail(query.get("name", "")))
        elif path == "/api/strom":
            self._stream()
        elif path == "/api/status":
            self.json(dict(self.app.status(), verschluesselt=self.secure, https_port=app.cfg["https_port"]))
        elif path == "/api/files":
            rel = query.get("pfad", "")
            top = not rel.strip("/")
            if query.get("stand") == "1" and not top:
                access.require(rel)
                self.json({"stand": app.store.stamp(rel)})
                return
            if top and not access.admin:       # nur die eigenen Freigaben zeigen
                mine = dict(access.visible())
                entries = [e for e in app.store.listdir("") if e["ordner"] and e["name"] in mine]
            else:
                access.require(rel)
                entries = app.store.listdir(rel)
            self.json(file_page(entries, query, access.level(rel) or "lesen"))
        elif path == "/api/upload/stand":
            rel = query.get("pfad", "")
            access.require(rel, write=True)
            self.json({"groesse": app.store.part_size(rel, query.get("id", ""))})
        elif path == "/api/auftraege":
            self.json({"auftraege": app.auftraege.listing(access.name, access.admin)})
        elif path == "/api/search":
            roots = None if access.admin else [n for n, _ in access.visible()]
            prefix = query.get("in", "").strip("/")
            if prefix:
                access.require(prefix)
            if app.suche.ready():
                hits, more = app.suche.find(query.get("q", ""), roots=roots, art=query.get("art", ""), prefix=prefix)
            else:
                hits, more = app.store.search(query.get("q", ""), roots=roots)
                if prefix:
                    hits = [h for h in hits if h["pfad"] == prefix or h["pfad"].startswith(prefix + "/")]
            self.json({"treffer": hits, "gekuerzt": more, "index": app.suche.status()})
        elif path == "/api/trash":
            net, cut, size = app.store.net_trash(app.net_shares(access))
            self.json({"eintraege": [e for e in app.store.trash_list()
                                     if access.allows(e["pfad"], write=True, inside=True)],
                       "netz": net, "netz_gekuerzt": cut, "netz_bytes": size,
                       "netz_aktiv": app.shares.overview()["netz_papierkorb"]})
        elif path == "/api/shares":
            self.json(self.app.shares.overview())
        elif path == "/api/events":
            kind = query.get("art") or None
            if kind is not None and kind not in ARTEN:
                raise FileError("Unbekannte Art.")
            limit = query.get("anzahl", "200")
            self.json({"eintraege": app.events.recent(kind, int(limit) if limit.isascii() and limit.isdigit() else 200)})
        elif path == "/api/security":
            self.json(dict(app.security(), verschluesselt=self.secure))
        elif path == "/api/mail":
            self.json(app.mailer.public())
        elif path == "/api/pool":
            self.json(app.pool.overview())
        elif path == "/api/sftp":
            self.json(app.sftp.overview(access.name, access.admin))
        elif path == "/api/tailscale":
            self.json(app.tailscale_info())
        elif path == "/api/paket":
            self.json(self._paket_status())
        elif path == "/api/wireguard":
            self.json(app.wireguard.overview())
        elif path == "/api/netz":
            self.json(dict(app.netz.overview(), einrichtung_offen=app.einrichtung.offen()))
        elif path == "/api/storage":
            self.json(self.app.storage())
        elif path == "/api/platten":
            self.json(app.platten.overview())
        elif path == "/api/gesundheit":
            self.json(app.health())
        elif path == "/api/icloud":
            self.json(dict(app.icloud.status(), installation=app.zusatz.status()))
        elif path == "/api/fotos":
            self.json(app.fotos.listing(query.get("ansicht", "monat"), query.get("art", "alle"), query.get("q", ""),
                                        query.get("album", "")))
        elif path == "/api/fotos/detail":
            self.json(app.fotos.detail(query.get("pfad", "")))
        elif path == "/api/fotos/doppelte":
            self.json(app.fotos.duplicates())
        elif path == "/api/fotos/vorschau":
            rel = query.get("pfad", "")
            thumb = app.fotos.thumbnail(rel) if query.get("klein") == "1" else None
            self._send_file(thumb or app.store.resolve(rel), True)
        elif path == "/api/dokumente":
            self.json(app.dokumente.overview(query.get("q", ""), query.get("art", ""), query.get("jahr", ""), query.get("abgelaufen") == "1"))
        elif path == "/api/dokumente/detail":
            self.json(app.dokumente.detail(query.get("id", "0")))
        elif path == "/api/dokumente/datei":
            real = app.dokumente.datei(query.get("id", "0"))
            self._send_file(real, query.get("ansicht") == "1")
        elif path == "/api/dokumente/export":
            folder, target, count = app.dokumente.export(query.get("jahr", ""), query.get("art", ""))
            try:
                self.audit("Dokumente exportiert (%d)" % count, user=access.name)
                self._send_file(target, False)
            finally:
                shutil.rmtree(folder, ignore_errors=True)
        elif path == "/api/usb":
            self.json(app.usb.overview())
        elif path == "/api/laufwerke":
            self.json(app.laufwerke.overview())
        elif path == "/api/stick":
            self.json(app.stick.overview())
        elif path == "/api/usb/ordner":
            self.json(app.usb.browse(query.get("geraet", ""), query.get("pfad", ""), query.get("ziel") if "ziel" in query else None))
        elif path == "/api/geraete":
            self.json({"geraete": app.geraete.listing(), "kopplung": app.geraete.pending()})
        elif path == "/api/zeitreise":
            self.json(app.zeitreise.overview())
        elif path == "/api/zeitreise/freigaben":
            mine = {n: r for n, r in access.visible()}
            overview = app.zeitreise.overview(sizes=False)
            self.json({"freigaben": [dict(f, recht="schreiben" if access.admin else mine[f["name"]])
                                     for f in overview["freigaben"] if f["anzahl"] and (access.admin or f["name"] in mine)]})
        elif path == "/api/zeitreise/punkte":
            access.require(query.get("freigabe", ""))
            self.json({"punkte": app.zeitreise.points(query.get("freigabe", ""))})
        elif path == "/api/zeitreise/ordner":
            access.require(query.get("freigabe", ""))
            self.json(app.zeitreise.browse(query.get("freigabe", ""), query.get("punkt", ""), query.get("pfad", "")))
        elif path == "/api/zeitreise/unterschiede":
            access.require(query.get("freigabe", ""))
            self.json(app.zeitreise.differences(query.get("freigabe", ""), query.get("punkt", "")))
        elif path == "/api/zeitreise/datei":
            access.require(query.get("freigabe", ""))
            real = app.zeitreise.file_path(query.get("freigabe", ""), query.get("punkt", ""), query.get("pfad", ""))
            self._send_file(real, query.get("ansicht") == "1")
        elif path == "/api/updates":
            self.json(dict(self.app.updates.overview(), suche=self.app.online.overview()))
        elif path == "/api/check":
            self.json(self.app.checks.overview())
        elif path == "/api/download":
            access.require(query.get("pfad", ""))
            self._download(query.get("pfad", ""), query.get("ansicht") == "1")
        elif path == "/api/vorschau":
            rel = query.get("pfad", "")
            access.require(rel)
            thumb = self.app.vorschau.thumbnail(rel, query.get("groesse", "mittel"))
            if not thumb:
                raise FileError("Keine Vorschau möglich.", 404)
            self._send_file(thumb, True, cache=True)
        elif path == "/api/zip":
            rels = self._paths(query.get("pfade", "").split("|") if query.get("pfade") else [])
            for rel in rels:
                access.require(rel, inside=True)
            self._send_zip(rels)
        else:
            self.fail("Nicht gefunden.", 404)

    @staticmethod
    def _paths(values, limit=500):
        """Prüft eine Liste von Pfaden aus der Anfrage (Text, nicht leer, nicht doppelt, höchstens limit)."""
        if not isinstance(values, list) or not values or len(values) > limit \
                or not all(isinstance(v, str) and v.strip("/") for v in values):
            raise FileError("Bitte mindestens eine Datei oder einen Ordner wählen.")
        seen = []
        for value in values:
            value = value.strip("/")
            if value not in seen:
                seen.append(value)
        return seen

    def _send_zip(self, rels):
        store = self.app.store
        for rel in rels:
            store.resolve(rel)                                   # Fehler vor dem ersten Byte melden
        name = (os.path.basename(rels[0]) if len(rels) == 1 else "MastiffOS-Auswahl") + ".zip"
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", "attachment; filename*=UTF-8''%s" % quote(name, safe=""))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            store.zip_to(rels, self.wfile)
        except (FileError, OSError):
            self.close_connection = True                         # Der Download bricht ab, ein halbes ZIP bleibt unbrauchbar

    def _download(self, rel, preview):
        self._send_file(self.app.store.resolve(rel), preview)

    def _send_file(self, real, preview, cache=False):
        if not os.path.isfile(real):
            raise FileError("Nur Dateien können heruntergeladen werden.")
        name = os.path.basename(real)
        kind, mode = "application/octet-stream", "attachment"
        if preview:                          # nur Bildformate dürfen angezeigt werden
            kind = IMAGES.get(os.path.splitext(name)[1].lower())
            if not kind:
                raise FileError("Für diese Datei gibt es keine Vorschau.")
            mode = "inline"
        try:
            handle = os.fdopen(os.open(real, os.O_RDONLY | os.O_NOFOLLOW), "rb")
        except PermissionError:
            raise FileError("Keine Leserechte für diese Datei.", 403) from None
        with handle:
            size = os.fstat(handle.fileno()).st_size
            extra = [("Content-Disposition", "%s; filename*=UTF-8''%s" % (mode, quote(name, safe="")))]
            if cache:                                  # Vorschaubilder ändern sich nur mit der Datei: kurz im Browser behalten
                extra.append(("Cache-Control", "private, max-age=600"))
            self._headers(200, kind, size, extra)
            left = size
            while left:
                block = handle.read(min(CHUNK, left))
                if not block:
                    break
                self.wfile.write(block)
                left -= len(block)

    # ---- Ändern -------------------------------------------------------
    def _post(self, path, query):
        origin = self.headers.get("Origin")
        if self.headers.get("X-Basalt") != "1" or (
                origin and urlsplit(origin).netloc != self.headers.get("Host")):
            raise FileError("Anfrage abgelehnt.", 403)
        app = self.app
        if path == "/api/login":
            body = self._body()
            password = self._text(body, "passwort")
            name = (self._text(body, "benutzer").strip().lower() or MAIN)[:64]
            address = self.client_address[0]
            wait = app.auth.locked_for(address, name)
            token = None if wait else app.auth.login(address, password[:1024], name)
            if token:
                self.audit("%s hat sich angemeldet" % name, "anmeldung", user=name)
                self.json({"ok": True}, extra=[("Set-Cookie", self._cookie(token))])
            elif app.auth.locked_for(address, name):
                if not wait:                 # gerade erst gesperrt worden
                    self.audit("Anmeldung für „%s“ vorübergehend gesperrt: zu viele falsche Passwörter" % name,
                               "warnung", mail=True, once=("sperre:" + address, 600))
                self.fail("Zu viele Versuche. Bitte %d Sekunden warten."
                          % app.auth.locked_for(address, name), 429)
            else:
                self.audit("Falsches Passwort für „%s“" % name, "anmeldung", once=("falsch:" + address, 10))
                self.fail("Benutzername oder Passwort stimmt nicht.", 401)
            return
        if path == "/api/app/koppeln":
            if not self.secure:
                raise FileError("Das Koppeln geht nur über die verschlüsselte Verbindung (HTTPS).", 403)
            body = self._body()
            token, ident, admin = app.geraete.pair(self._text(body, "code"), self._text(body, "name"))
            self.audit("Gerät „%s“ wurde gekoppelt" % self._text(body, "name").strip()[:40], user=admin, mail=True)
            self.json({"schluessel": token, "id": ident, "hostname": app.hostname, "version": config.VERSION})
            return
        access = self._access()
        if not access:
            raise FileError("Bitte anmelden.", 401)
        if access.must_change and path not in ("/api/password", "/api/logout"):
            raise FileError("Bitte zuerst ein neues Passwort wählen.", 403)
        if not access.admin and path not in USER_POST:
            raise FileError("Das darf nur ein Administrator.", 403)
        if path == "/api/upload":
            access.require(query.get("pfad", ""), write=True)
            final = app.store.save_upload(query.get("pfad", ""), query.get("name", ""),
                                          self.rfile, self._length())
            app.dirty = True
            self.json({"name": final})
            return
        if path == "/api/dokumente/hochladen":
            did = app.dokumente.aufnehmen(query.get("name", ""), self.rfile, self._length())
            self.audit("Dokument %s in den Dokumente-Eingang geladen" % query.get("name", "")[:80], user=access.name)
            self.json({"id": did})
            return
        if path in ("/api/dokumente/ablegen", "/api/dokumente/aendern", "/api/dokumente/loeschen", "/api/dokumente/regel/loeschen", "/api/dokumente/zusammenfuegen", "/api/dokumente/aufbewahrung"):
            body = self._body()
            if path.endswith("/ablegen"):
                name = app.dokumente.ablegen(body.get("id"), body)
                self.audit("Dokument abgelegt: %s" % name, user=access.name)
                self.json({"name": name})
            elif path.endswith("/aendern"):
                app.dokumente.aendern(body.get("id"), body)
                self.json({"ok": True})
            elif path.endswith("/aufbewahrung"):
                app.dokumente.aufbewahrung_setzen(body.get("art"), body.get("jahre"))
                self.json({"ok": True})
            elif path.endswith("/zusammenfuegen"):
                ids = body.get("ids")
                self.json({"id": app.dokumente.zusammenfuegen(ids if isinstance(ids, list) else [])})
            elif path.endswith("/regel/loeschen"):
                app.dokumente.regel_loeschen(self._text(body, "schluessel"))
                self.json({"ok": True})
            else:
                app.dokumente.loeschen(body.get("id"))
                self.audit("Dokument gelöscht (Nr. %s)" % body.get("id"), "warnung", user=access.name)
                self.json({"ok": True})
            return
        if path == "/api/upload/teil":
            rel = query.get("pfad", "")
            access.require(rel, write=True)
            try:
                offset, total = int(query.get("offset", "")), int(query.get("gesamt", ""))
            except ValueError:
                raise FileError("Ungültige Angaben zur Übertragung.") from None
            result = app.store.save_part(rel, query.get("name", ""), query.get("id", ""), offset, total, self.rfile, self._length())
            if result["fertig"]:
                app.dirty = True
            self.json(result)
            return
        if path == "/api/updates/upload":
            self.json(app.updates.save(self.rfile, self._length()))
            return
        data = self._body(786432 if path == "/api/backup/restore" else 65536)
        if path == "/api/updates/install":
            self._confirm(access, self._text(data, "passwort"))
            app.updates.request_install()
            self.audit("Installation der heruntergeladenen Version wurde angefordert", user=access.name)
            self.json({"ok": True})
            return
        if path in ("/api/sftp/schluessel", "/api/sftp/schluessel/loeschen"):
            self._confirm(access, self._text(data, "passwort"))
            if path.endswith("loeschen"):
                app.sftp.remove_key(access.name, self._text(data, "ende"))
                self.audit("SFTP-Schlüssel entfernt", "aenderung", user=access.name)
            else:
                app.sftp.add_key(access.name, self._text(data, "schluessel"))
                self.audit("SFTP-Schlüssel hinterlegt", "aenderung", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/sftp/einstellung":
            if not access.admin:
                raise FileError("Das darf nur ein Administrator.", 403)
            self._confirm(access, self._text(data, "passwort"))
            port = data.get("port")
            if port in (app.cfg["port"], app.cfg["https_port"], 445, 139):
                raise FileError("Dieser Port ist schon belegt.")
            app.sftp.configure(data.get("aktiv"), port)
            self.audit("SFTP %s (Port %s)" % ("eingeschaltet" if data.get("aktiv") else "ausgeschaltet", port), "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/logout":
            app.auth.logout(self.token())
            self.json({"ok": True}, extra=[("Set-Cookie", self._cookie())])
            return
        if path == "/api/password":
            self._confirm(access, self._text(data, "alt"))
            app.users.set_password(access.name, self._text(data, "neu"))
            self.audit("%s hat das eigene Passwort geändert" % access.name, user=access.name)
            self.json({"ok": True}, extra=[("Set-Cookie", self._cookie())])
            return
        if path in ("/api/gruppen/add", "/api/gruppen/remove", "/api/gruppen/rechte"):
            group = self._text(data, "name")
            if path == "/api/gruppen/add":
                app.users.add_group(group, data.get("info", ""))
                self.audit("Gruppe „%s“ angelegt" % group, user=access.name)
            elif path == "/api/gruppen/remove":
                app.users.remove_group(group)
                app.shares.forget_user(users.PREFIX + group)
                self.audit("Gruppe „%s“ gelöscht" % group, user=access.name)
            else:
                if group not in [g["name"] for g in app.users.groups()]:
                    raise FileError("Gruppe nicht gefunden.", 404)
                app.shares.set_right(self._text(data, "freigabe"), users.PREFIX + group, self._text(data, "recht"))
                self.audit("Recht der Gruppe „%s“ an „%s“: %s" % (group, self._text(data, "freigabe"),
                           {"lesen": "nur lesen", "schreiben": "lesen und schreiben"}.get(data.get("recht"), "kein Zugriff")), user=access.name)
            self.json({"ok": True})
            return
        if path.startswith("/api/users/"):
            self._change_user(access, path, data)
            self.json({"ok": True})
            return
        if path == "/api/updates/search":
            self.json(app.online.search())
            return
        if path == "/api/updates/download":
            info = app.online.download()
            self.audit("Version %s heruntergeladen und geprüft" % info["version"], user=access.name)
            self.json(info)
            return
        if path == "/api/updates/auto":
            app.online.set_auto(data.get("an"))
            self.audit("Automatische Update-Suche %s" % ("eingeschaltet" if data.get("an") else "ausgeschaltet"),
                       user=access.name)
            self.json({"ok": True})
            return
        if path.startswith(("/api/backup/", "/api/mail/", "/api/power", "/api/netz/", "/api/tailscale", "/api/wireguard", "/api/paket", "/api/pool/", "/api/einrichtung/", "/api/geraete/", "/api/usb/", "/api/stick/", "/api/laufwerke/", "/api/fotos/", "/api/icloud/", "/api/suche/")):
            self._admin_actions(access, path, data)
            return
        if path in ("/api/move", "/api/copy", "/api/delete-many"):
            rels = self._paths(data.get("pfade"))
            moving = path == "/api/move"
            if path != "/api/delete-many":
                target = self._text(data, "ziel").strip("/")
                access.require(target, write=True)
            for rel in rels:
                if path == "/api/copy":
                    access.require(rel, inside=True)
                else:
                    access.require(rel, write=True, inside=True)
                    shared = app.shares.protects(rel)
                    if shared:
                        raise FileError("„%s“ ist freigegeben. Bitte zuerst die Freigabe entfernen." % shared, 409)
            if path == "/api/delete-many":
                ids = [app.store.trash(rel) for rel in rels]
                self.audit("%d Element(e) in den Papierkorb gelegt" % len(rels), user=access.name)
                result = {"ok": True, "ids": ids}
            elif path == "/api/copy" and data.get("hintergrund"):
                mode = data.get("konflikt") if data.get("konflikt") in ("beide", "ueberspringen", "ersetzen") else "beide"
                ident = app.auftraege.copy(access.name, rels, target, mode=mode)
                self.audit("Kopieren im Hintergrund gestartet (%d Element(e))" % len(rels), user=access.name)
                result = {"ok": True, "auftrag": ident}
            else:
                done = [app.store.move(rel, target) if moving else app.store.copy(rel, target) for rel in rels]
                self.audit("%d Element(e) %s" % (len(rels), "verschoben" if moving else "kopiert"), user=access.name)
                result = {"ok": True, "neu": done}
            app.dirty = True
            self.json(result)
            return
        if path == "/api/kopieren/pruefen":
            rels = self._paths(data.get("pfade"))
            target = self._text(data, "ziel").strip("/")
            access.require(target, write=True)
            for rel in rels:
                access.require(rel, inside=True)
            self.json({"konflikte": app.store.conflicts(rels, target)})
            return
        if path == "/api/zippen":
            rels = self._paths(data.get("pfade"))
            target = self._text(data, "ziel").strip("/")
            access.require(target, write=True)
            for rel in rels:
                access.require(rel, inside=True)
            ident = app.auftraege.copy(access.name, rels, target, art="packen")
            self.audit("Packen im Hintergrund gestartet (%d Element(e))" % len(rels), user=access.name)
            self.json({"ok": True, "auftrag": ident})
            return
        if path == "/api/auftraege/abbrechen":
            if not app.auftraege.cancel(self._text(data, "id"), access.name, access.admin):
                raise FileError("Auftrag nicht gefunden.", 404)
            self.json({"ok": True})
            return
        if path == "/api/zeitreise/zurueck":
            share = self._text(data, "freigabe")
            access.require(share, write=True)
            result = app.zeitreise.restore(share, self._text(data, "punkt"), self._text(data, "pfad"))
            self.audit("Aus der Zeitreise zurückgeholt: %d Datei(en) in „%s“" % (result["dateien"], share), user=access.name)
            app.dirty = True
            self.json(dict(result, ok=True))
            return
        if path == "/api/zeitreise/einstellungen":
            app.zeitreise.save_settings(data)
            now = app.zeitreise.settings()
            self.audit("Zeitreise %s (%d Freigabe(n))" % ("eingeschaltet" if now["aktiv"] else "ausgeschaltet",
                                                          len(now["freigaben"])), user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/zeitreise/jetzt":
            app.zeitreise.request_now()
            self.audit("Schnappschuss von Hand angefordert", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/platten/test":
            app.platten.request_test(self._text(data, "art"))
            self.audit("Plattentest angefordert (%s)" % self._text(data, "art"), user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/platten/einstellungen":
            app.platten.save_settings(data)
            self.audit("Einstellungen der Plattenüberwachung geändert", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/updates/discard":
            if app.updates.running():
                raise FileError("Gerade läuft ein Update.", 409)
            app.updates.discard()
            self.audit("Bereitgestellte Update-Datei verworfen", user=access.name)
        elif path == "/api/check/start":
            app.checks.request()
            self.audit("Dateiprüfung von Hand gestartet", user=access.name)
        elif path == "/api/check/stop":
            app.checks.cancel()
            self.audit("Dateiprüfung abgebrochen", user=access.name)
        elif path == "/api/check/settings":
            app.checks.set_interval(data.get("intervall"))
            self.audit("Abstand der Dateiprüfung geändert (%s Tage)" % data.get("intervall"), user=access.name)
        elif path == "/api/check/accept":
            app.checks.accept(self._text(data, "pfad"))
            self.audit("Fund der Dateiprüfung verworfen", user=access.name)
        elif path == "/api/folder":
            access.require(self._text(data, "pfad"), write=True)
            app.store.mkdir(self._text(data, "pfad"), self._text(data, "name"))
        elif path in ("/api/rename", "/api/delete"):
            rel = self._text(data, "pfad")
            access.require(rel, write=True, inside=True)
            shared = app.shares.protects(rel)
            if shared:
                raise FileError("„%s“ ist freigegeben. Bitte zuerst die Freigabe entfernen." % shared, 409)
            if path == "/api/rename":
                app.store.rename(rel, self._text(data, "name"))
            else:
                app.store.trash(rel)
        elif path == "/api/trash/restore":
            ident = self._text(data, "id")
            if not access.admin and not any(e["id"] == ident and access.allows(e["pfad"], write=True, inside=True)
                                            for e in app.store.trash_list()):
                raise FileError("Nicht im Papierkorb.", 404)
            app.store.restore(ident)
        elif path == "/api/trash/net-restore":
            share = self._text(data, "freigabe")
            if share not in app.net_shares(access):
                raise FileError("Nicht im Papierkorb.", 404)
            app.store.net_restore(share, self._text(data, "pfad"))
        elif path == "/api/trash/empty":
            app.store.empty_trash()
            app.store.empty_net_trash(app.net_shares(access))
            self.audit("Papierkorb geleert", user=access.name)
        elif path == "/api/shares/rights":
            user = app.users.get(self._text(data, "benutzer"))
            if not user or user["rolle"] != USER:
                raise FileError("Rechte gibt es nur für normale Benutzer.", 404)
            app.shares.set_right(self._text(data, "freigabe"), user["name"], self._text(data, "recht"))
            self.audit("Recht für %s an „%s“: %s" % (user["name"], self._text(data, "freigabe"),
                       {"lesen": "nur lesen", "schreiben": "lesen und schreiben"}.get(data.get("recht"), "kein Zugriff")),
                       user=access.name)
        elif path == "/api/shares/add":
            app.shares.add(self._text(data, "name"))
            self.audit("Freigabe „%s“ angelegt" % self._text(data, "name"), user=access.name)
        elif path == "/api/shares/update":
            if data.get("nfs") is not None or data.get("nfs_schreiben") is not None:      # öffnet die Freigabe ohne Anmeldung für Rechner
                self._confirm(access, self._text(data, "passwort"))
            app.shares.update(self._text(data, "name"), data.get("aktiv"), data.get("nur_lesen"), data.get("zeitmaschine"), data.get("tm_gb"), data.get("grenze_gb"),
                              data.get("nfs"), data.get("nfs_schreiben"))
            self.audit("Freigabe „%s“ geändert%s" % (self._text(data, "name"), " (NFS-Zugriff)" if data.get("nfs") is not None else ""), "warnung" if data.get("nfs") else "aenderung", user=access.name)
        elif path == "/api/shares/remove":
            app.shares.remove(self._text(data, "name"))
            self.audit("Freigabe „%s“ entfernt" % self._text(data, "name"), user=access.name)
        else:
            raise FileError("Nicht gefunden.", 404)
        app.dirty = True
        self.json({"ok": True})


    def _admin_actions(self, access, path, data):
        """Sicherung, E-Mail, Neustart: nur für Administratoren (siehe USER_POST), immer mit Passwort."""
        app = self.app
        if path == "/api/backup/create":
            self._confirm(access, self._text(data, "passwort"))
            blob = backup.create(app, self._text(data, "phrase"))
            self.audit("Sicherung der Einstellungen erstellt", user=access.name)
            self._headers(200, "application/octet-stream", len(blob), [("Content-Disposition",
                          'attachment; filename="mastiffos-sicherung-%s.sicherung"' % time.strftime("%Y-%m-%d"))])
            self.wfile.write(blob)
            return
        if path == "/api/backup/restore":
            self._confirm(access, self._text(data, "passwort"))
            content = backup.decode(data.get("datei"), self._text(data, "phrase"))
            if data.get("nur_pruefen") is True:
                self.json({"benutzer": len(content["benutzer"]), "freigaben": len(content["freigaben"]),
                           "erstellt": content["erstellt"], "version": content["version"],
                           "rechnername": content["rechnername"]})
                return
            counts = backup.restore(app, content)
            self.audit("Sicherung zurückgespielt: %d Benutzer, %d Freigaben" % (counts["benutzer"], counts["freigaben"]),
                       "warnung", user=access.name, mail=True)
            app.dirty = True
            self.json(dict(counts, ok=True))
            return
        if path == "/api/mail/settings":
            self._confirm(access, self._text(data, "bestaetigung"))
            app.mailer.save(data)
            self.audit("E-Mail-Meldungen %s" % ("eingerichtet" if data.get("an") else "ausgeschaltet"), user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/mail/test":
            app.mailer.deliver("Testmeldung", "Das ist eine Testmeldung von MastiffOS. Die E-Mail-Einrichtung funktioniert.")
            self.audit("Test-E-Mail gesendet", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/power":
            self._confirm(access, self._text(data, "passwort"))
            action = self._text(data, "aktion")
            app.power.request(action)
            self.audit("%s wurde angefordert" % {"neustart": "Neustart", "herunterfahren": "Herunterfahren"}[action],
                       "warnung", user=access.name, mail=True)
            self.json({"ok": True})
            return
        if path == "/api/netz/aendern":
            self._confirm(access, self._text(data, "passwort"))
            name = data.get("rechnername") if isinstance(data.get("rechnername"), str) else None
            zone = data.get("zeitzone") if isinstance(data.get("zeitzone"), str) else None
            job = app.netz.request(name, zone)
            self.audit("Änderung angefordert: " + ", ".join(
                ("Rechnername " + job["name"]) if k == "name" else ("Zeitzone " + job["zone"]) for k in job),
                "warnung", user=access.name)
            self.json({"ok": True, "neustart_dienst": "name" in job})
            return
        if path == "/api/pool/einrichten":
            self._confirm(access, self._text(data, "passwort"))
            if data.get("verstanden") is not True:
                raise FileError("Bitte bestätige, dass die Daten auf den Laufwerken gelöscht werden.")
            names = data.get("laufwerke")
            job = app.pool.request_create(data.get("modus"), names if isinstance(names, list) else [], move=data.get("verschieben") is True)
            self.audit("Speicher-Pool wird eingerichtet (%s: %s)%s" % (job["modus"], ", ".join(job["geraete"]), ", Daten werden kopiert" if job.get("verschieben") else ""), "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path in ("/api/pool/hinzufuegen", "/api/pool/ersetzen"):
            self._confirm(access, self._text(data, "passwort"))
            if data.get("verstanden") is not True:
                raise FileError("Bitte bestätige, dass alle Daten auf dem neuen Laufwerk gelöscht werden.")
            if path.endswith("hinzufuegen"):
                job = app.pool.request_add(data.get("laufwerk"), data.get("spiegeln"))
                self.audit("Pool: Laufwerk %s wird hinzugefügt%s" % (job["geraet"], " (Spiegel)" if job["spiegeln"] else ""), "warnung", user=access.name)
            else:
                job = app.pool.request_replace(data.get("devid"), data.get("laufwerk"))
                self.audit("Pool: Laufwerk %d wird durch %s ersetzt" % (job["devid"], job["geraet"]), "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/pool/altkopie-loeschen":
            self._confirm(access, self._text(data, "passwort"))
            if data.get("verstanden") is not True:
                raise FileError("Bitte bestätige, dass deine Dateien im Pool vollständig sind.")
            app.pool.request_old_delete()
            self.audit("Pool: alte Kopie auf dem Systemlaufwerk wird gelöscht", "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/pool/abbrechen":
            job = app.pool.request_cancel(data.get("was"))
            self.audit("Pool: %s wird abgebrochen" % ("Austausch" if job["was"] == "austausch" else "Spiegelaufbau"), "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/paket":
            self._confirm(access, self._text(data, "passwort"))
            try:
                app.pakete.request(data.get("paket"))
            except PaketError as error:
                raise FileError(str(error), error.status)
            self.audit("Installation angefordert: %s" % data["paket"], "warnung", user=access.name)
            self.json(self._paket_status())
            return
        if path.startswith("/api/wireguard"):
            self._confirm(access, self._text(data, "passwort"))
            try:
                if path == "/api/wireguard/einstellung":
                    app.wireguard.configure(data.get("aktiv"), data.get("adresse"), data.get("port", 51820))
                    self.audit("WireGuard-Zugang %s" % ("eingeschaltet" if data.get("aktiv") else "ausgeschaltet"), "warnung", user=access.name)
                    self.json(app.wireguard.overview())
                elif path == "/api/wireguard/geraet":
                    device = app.wireguard.add_device(data.get("name"))
                    self.audit("WireGuard-Gerät „%s“ hinzugefügt" % device["name"], "warnung", user=access.name)
                    matrix = qr.encode(device["konfiguration"])
                    self.json(dict(device, qr=["".join("1" if cell else "0" for cell in row) for row in matrix]))
                elif path == "/api/wireguard/geraet/loeschen":
                    name = app.wireguard.remove_device(self._text(data, "id"))
                    self.audit("WireGuard-Gerät „%s“ entfernt" % name, "warnung", user=access.name)
                    self.json(app.wireguard.overview())
                else:
                    self.fail("Unbekannter Pfad.", 404)
            except WgError as error:
                raise FileError(str(error), error.status)
            return
        if path == "/api/tailscale/zertifikat":
            # Nur erneut anstoßen (z. B. nachdem HTTPS im Tailnet eingeschaltet wurde); geholt wird als root.
            if not app.tailscale.enabled():
                raise FileError("Schalte den Zugang über Tailscale zuerst ein.", 409)
            app.tailscale.set_enabled(True, retry=True)
            self.json(app.tailscale_info())
            return
        if path == "/api/tailscale":
            self._confirm(access, self._text(data, "passwort"))
            if not isinstance(data.get("aktiv"), bool):
                raise FileError("Bitte „an“ oder „aus“ angeben.")
            app.tailscale.set_enabled(data["aktiv"])
            self.audit("Zugang über Tailscale %s" % ("eingeschaltet" if data["aktiv"] else "ausgeschaltet"), "warnung", user=access.name)
            self.json(app.tailscale_info())
            return
        if path == "/api/pool/pruefen":
            app.pool.request_scrub()
            self.audit("Pool-Prüfung angefordert", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/einrichtung/fertig":
            app.einrichtung.fertig()
            self.audit("Einrichtungsassistent abgeschlossen", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/geraete/koppeln-start":
            self._confirm(access, self._text(data, "passwort"))
            if not app.encrypted:
                raise FileError("Koppeln geht nur mit verschlüsselter Oberfläche (HTTPS).", 409)
            code, expires = app.geraete.start(access.name)
            cert = _read_json(os.path.join(app.cfg["status_dir"], "zertifikat.json")) or {}
            uri = pairing_uri(app.hostname + ".local", system.address(), app.cfg["https_port"],
                              cert.get("ca_fingerabdruck") or "", code)
            matrix = qr.encode(uri)
            self.audit("Kopplungscode für ein neues Gerät erzeugt", user=access.name)
            self.json({"code": "%s-%s" % (code[:5], code[5:]), "ablauf": expires, "adresse": uri,
                       "qr": ["".join("1" if cell else "0" for cell in row) for row in matrix]})
            return
        if path == "/api/laufwerke/formatieren":
            self._confirm(access, self._text(data, "passwort"))
            app.laufwerke.formatieren(self._text(data, "laufwerk"), self._text(data, "format"), self._text(data, "name"), self._text(data, "bestaetigung"))
            self.audit("Laufwerk %s wird gelöscht und formatiert" % self._text(data, "laufwerk"), "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/laufwerke/einbinden":
            app.laufwerke.einbinden(self._text(data, "partition"), self._text(data, "name"))
            self.audit("Laufwerk %s wird eingebunden" % self._text(data, "partition"), user=access.name)
            self.json({"ok": True})
            return
        if path in ("/api/laufwerke/verlagern", "/api/laufwerke/zurueck", "/api/laufwerke/alle"):
            self._confirm(access, self._text(data, "passwort"))
            if path.endswith("verlagern"):
                app.laufwerke.verlagern(self._text(data, "ordner"), self._text(data, "laufwerk"))
            elif path.endswith("alle"):
                app.laufwerke.alle_verlagern(self._text(data, "laufwerk"))
            else:
                app.laufwerke.zurueck(self._text(data, "ordner"))
            self.audit("Ordner werden verlagert (%s)" % path.rsplit("/", 1)[1], "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/laufwerke/loesen":
            app.laufwerke.loesen(self._text(data, "name"))
            self.audit("Laufwerk %s wird ausgehängt" % self._text(data, "name"), user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/stick/start":
            self._confirm(access, self._text(data, "passwort"))
            app.stick.start(self._text(data, "geraet"), self._text(data, "bestaetigung"))
            self.audit("Installer-Stick wird auf %s geschrieben" % self._text(data, "geraet"), "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path in ("/api/usb/einbinden", "/api/usb/loesen", "/api/usb/auswerfen"):
            word = path.rsplit("/", 1)[1]
            app.usb.request(word, self._text(data, "geraet"))
            self.audit("USB-Datenträger %s: %s" % ({"einbinden": "einbinden", "loesen": "lösen", "auswerfen": "auswerfen"}[word],
                                                    self._text(data, "geraet")), user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/suche/aufbauen":
            started = app.suche.start()
            if started:
                self.audit("Suchindex wird neu aufgebaut", user=access.name)
            self.json({"ok": True, "gestartet": started})
            return
        if path == "/api/usb/abbrechen":
            app.usb.cancel()
            self.audit("USB-Import abgebrochen", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/usb/import":
            target = self._text(data, "ziel").strip("/")
            access.require(target, write=True, inside=True)
            if not target:
                raise FileError("Bitte einen Ordner in einer Freigabe wählen.")
            count, size = app.usb.start_import(self._text(data, "geraet"), data.get("pfade"), target,
                                               only_new=data.get("nur_neue") is not False,
                                               only_media=bool(data.get("nur_medien")))
            self.audit("USB-Import gestartet: %d Dateien nach /%s" % (count, target), user=access.name)
            self.json({"ok": True, "dateien": count, "bytes": size})
            return
        if path == "/api/icloud/anmelden":
            result = app.icloud.sign_in(self._text(data, "apple_id"), self._text(data, "passwort")[:256])
            self.audit("iCloud-Anmeldung %s" % ("braucht Code" if result == "code" else "erfolgreich"), user=access.name)
            self.json({"ok": True, "code_noetig": result == "code"})
            return
        if path == "/api/icloud/code":
            app.icloud.enter_code(self._text(data, "code"))
            self.audit("iCloud verbunden", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/icloud/einstellung":
            target = self._text(data, "ziel").strip("/")
            access.require(target, write=True)
            if not target:
                raise FileError("Bitte einen Ordner in einer Freigabe wählen.")
            number = data.get("neueste", 0)
            app.icloud.configure(target, data.get("nur_neue") is not False, data.get("videos") is not False,
                                 self._text(data, "plan") or "aus", number if isinstance(number, int) else -1,
                                 self._text(data, "ab"), self._text(data, "album"), data.get("live") is not False)
            self.json({"ok": True})
            return
        if path == "/api/icloud/installieren":
            app.zusatz.request("icloudpd")
            self.audit("Installation von icloudpd angefordert", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/icloud/abbrechen":
            app.icloud.cancel_login()
            self.json({"ok": True})
            return
        if path == "/api/icloud/stoppen":
            app.icloud.stop()
            self.audit("iCloud-Abruf abgebrochen", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/icloud/abrufen":
            app.icloud.start_sync()
            self.audit("iCloud-Abruf gestartet", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/icloud/abmelden":
            app.icloud.sign_out()
            self.audit("iCloud getrennt", "warnung", user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/fotos/einstellung":
            app.fotos.set_folder(self._text(data, "ordner"))
            self.audit("Foto-Ordner festgelegt: /%s" % self._text(data, "ordner").strip("/"), user=access.name)
            self.json({"ok": True})
            return
        if path == "/api/fotos/scannen":
            app.fotos.scan()
            self.json({"ok": True})
            return
        if path == "/api/fotos/favorit":
            app.fotos.favorite(self._text(data, "pfad"), bool(data.get("an")))
            self.json({"ok": True})
            return
        if path == "/api/fotos/album":
            app.fotos.album(self._text(data, "name"), self._paths(data.get("pfade")) if data.get("pfade") else [],
                            remove=bool(data.get("entfernen")), delete=bool(data.get("loeschen")))
            self.json({"ok": True})
            return
        if path == "/api/geraete/abbrechen":
            app.geraete.cancel()
            self.json({"ok": True})
            return
        if path == "/api/geraete/entfernen":
            name = app.geraete.remove(self._text(data, "id"))
            self.audit("Gerät „%s“ wurde entfernt" % name, "warnung", user=access.name, mail=True)
            self.json({"ok": True})
            return
        raise FileError("Nicht gefunden.", 404)

    def _paket_status(self):
        info = self.app.pakete.status()
        if info["link"]:
            info["qr"] = ["".join("1" if cell else "0" for cell in row) for row in qr.encode(info["link"])]
        return info

    def _confirm(self, access, password):
        """Heikle Schritte verlangen noch einmal das eigene Passwort."""
        address = self.client_address[0]
        if not self.app.auth.confirm(address, password[:1024], access.name):
            wait = self.app.auth.locked_for(address, access.name)
            if wait:
                raise FileError("Zu viele Versuche. Bitte %d Sekunden warten." % wait, 429)
            raise FileError("Das Passwort stimmt nicht.", 403)

    def _change_user(self, access, path, data):
        app = self.app
        name = self._text(data, "name")
        target = app.users.get(name)
        if path == "/api/users/add":
            role = self._text(data, "rolle")
            if role == ADMIN:
                self._confirm(access, self._text(data, "bestaetigung"))
            if target is None:
                app.shares.forget_user(name)           # alte Rechte nicht weitergeben
            app.users.add(name, self._text(data, "passwort"), role, data.get("aendern") is True)
            self.audit("Benutzer „%s“ angelegt (%s)" % (name, ROLE_TEXT.get(role, role)), user=access.name)
            return
        if name == access.name:
            raise FileError("Dein eigenes Konto änderst du über „Eigenes Passwort“; "
                            "Rolle und Sperre ändert ein anderer Administrator.", 403)
        if not target:
            raise FileError("Benutzer nicht gefunden.", 404)
        if name == MAIN:
            raise FileError("Den Hauptadministrator ändert nur er selbst.", 403)
        if path == "/api/users/update":
            role, active = data.get("rolle"), data.get("aktiv")
            if role is not None and not isinstance(role, str) or active is not None and not isinstance(active, bool):
                raise FileError("Ungültige Anfrage.")
            if role == ADMIN:
                self._confirm(access, self._text(data, "bestaetigung"))
            app.users.update(name, role, active)
            self.audit("Benutzer „%s“ geändert%s%s" % (name, ", Rolle: " + ROLE_TEXT.get(role, role) if role else "",
                       "" if active is None else (", aktiviert" if active else ", gesperrt")), user=access.name)
        elif path == "/api/users/password":
            if target["rolle"] == ADMIN:
                self._confirm(access, self._text(data, "bestaetigung"))
            app.users.set_password(name, self._text(data, "passwort"), data.get("aendern") is True)
            self.audit("Passwort von „%s“ neu gesetzt%s" % (name, ", muss beim nächsten Login geändert werden" if data.get("aendern") is True else ""), user=access.name)
        elif path == "/api/users/profil":
            app.users.set_profile(name, data.get("anzeige"), data.get("notiz"), data.get("ablauf"))
            self.audit("Profil von „%s“ geändert%s" % (name, ", Ablauf: " + data["ablauf"] if data.get("ablauf") else ""), user=access.name)
        elif path == "/api/users/gruppen":
            app.users.set_groups(name, data.get("gruppen"))
            self.audit("Gruppen von „%s“: %s" % (name, ", ".join(data["gruppen"]) or "keine"), user=access.name)
        elif path == "/api/users/kontingent":
            app.users.set_quota(name, data.get("gb"))
            self.audit("Kontingent von „%s“: %s" % (name, "%d GB" % data["gb"] if data["gb"] else "unbegrenzt"), user=access.name)
        elif path == "/api/users/aendern":
            if not isinstance(data.get("aendern"), bool):
                raise FileError("Ungültige Anfrage.")
            app.users.set_must_change(name, data["aendern"])
            self.audit("Passwortwechsel für „%s“ %s" % (name, "verlangt" if data["aendern"] else "nicht mehr verlangt"), user=access.name)
        elif path == "/api/users/abmelden":
            app.users.update(name)
            self.audit("Benutzer „%s“ überall abgemeldet" % name, user=access.name)
        elif path == "/api/users/rechte-kopieren":
            source = app.users.get(self._text(data, "von"))
            if not source or source["rolle"] != USER or target["rolle"] != USER:
                raise FileError("Rechte gibt es nur für normale Benutzer.", 404)
            if source["name"] == name:
                raise FileError("Quelle und Ziel sind gleich.")
            app.shares.copy_rights(source["name"], name)
            self.audit("Rechte von „%s“ auf „%s“ übertragen" % (source["name"], name), user=access.name)
        elif path == "/api/users/remove":
            app.users.remove(name)
            app.shares.forget_user(name)
            self.audit("Benutzer „%s“ gelöscht" % name, user=access.name)
        else:
            raise FileError("Nicht gefunden.", 404)


def send_certificate(handler, app):
    """Das Zertifikat der Zertifizierungsstelle zum Installieren auf PC und iPad. Öffentlich, kein Geheimnis."""
    data = app.tls.ca_certificate()
    if not data:
        handler.send_error(404)
        return
    handler.send_response(200)
    handler.send_header("Content-Type", "application/x-x509-ca-cert")
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Content-Disposition", 'attachment; filename="mastiffos-zertifikat.crt"')
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    if handler.command != "HEAD":
        handler.wfile.write(data)


class Redirect(BaseHTTPRequestHandler):
    """Port 8080 bei aktiver Verschlüsselung: nichts Eigenes, nur Weiterleitung auf HTTPS."""
    server_version = "MastiffOS"
    sys_version = ""
    timeout = 30

    def log_message(self, fmt, *args):
        pass

    def _refuse(self, status, text):
        body = (text + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _go(self):
        app = self.server.app
        if not allowed_client(self.client_address[0], app.tailscale.enabled()):
            return self._refuse(403, "MastiffOS ist nur im Heimnetz erreichbar.")
        if not allowed_host(self.headers.get("Host"), app.hostname, app.extra_hosts()):
            return self._refuse(421, "Unbekannter Rechnername. Bitte die IP-Adresse verwenden.")
        parts = urlsplit(self.path)
        if self.command in ("GET", "HEAD") and parts.path == CA_PATH:
            return send_certificate(self, app)
        if self.command not in ("GET", "HEAD"):
            return self._refuse(403, "Bitte https:// verwenden. Auf diesem Port werden keine Daten angenommen.")
        if parts.path == "/api/session":
            # Ältere Oberflächen warten nach einem Update auf diese Antwort und laden dann neu;
            # die Weiterleitung würde sie über die Portgrenze hinweg ins Leere schicken.
            body = json.dumps({"angemeldet": False, "hostname": app.hostname, "version": config.VERSION,
                               "benutzer": None, "rolle": None, "verschluesselt": False, "https": True,
                               "https_port": app.cfg["https_port"]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return
        host = urlsplit("//" + self.headers.get("Host", "")).hostname or ""
        host = "[%s]" % host if ":" in host else host
        path = parts.path if parts.path.startswith("/") else "/"
        target = "https://%s:%d%s%s" % (host, app.cfg["https_port"], quote(path, safe="/%:@+,;~-._"),
                                        "?" + quote(parts.query, safe="/%:@+,;~-._=&") if parts.query else "")
        self.send_response(307)          # vorläufig: ein altes Lesezeichen soll nicht ewig festgehalten werden
        self.send_header("Location", target)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        self._safe()

    do_HEAD = do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_GET

    def _safe(self):
        try:
            self._go()
        except (BrokenPipeError, ConnectionResetError, TimeoutError, ValueError):
            pass


class Server(ThreadingHTTPServer):
    daemon_threads = True
    MAX_PARALLEL = 24                    # begrenzt den Speicherbedarf

    def __init__(self, address, app, tls=None, handler=Handler):
        self.app = app
        self.tls = tls
        self._slots = threading.BoundedSemaphore(self.MAX_PARALLEL)
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(timeout=10):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            if self.tls:
                # Der Handschlag läuft hier im eigenen Thread: ein stummer Client hält nie den Annahme-Thread auf.
                try:
                    request.settimeout(10)
                    request = self.tls.context().wrap_socket(request, server_side=True)
                except (ssl.SSLError, OSError, AttributeError):
                    self.shutdown_request(request)
                    return
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def main():
    cfg = config.load()
    app = App(cfg)
    app.monitor.start()
    app.checks.start()                  # setzt auch unterbrochene Prüfungen fort
    app.online.start()                  # sucht täglich nach neuen Versionen, abschaltbar
    app.shares.request_apply()          # nach jedem Start Samba abgleichen
    threading.Thread(target=app.wartung_schleife, daemon=True).start()
    if app.tls.ready():
        app.encrypted = True
        server = Server((cfg["bind"], cfg["https_port"]), app, app.tls)
        redirect = Server((cfg["bind"], cfg["port"]), app, handler=Redirect)
        threading.Thread(target=redirect.serve_forever, daemon=True).start()
        where = "HTTPS auf Port %d, Weiterleitung von Port %d" % (cfg["https_port"], cfg["port"])
    else:
        server = Server((cfg["bind"], cfg["port"]), app)
        where = "OHNE Verschlüsselung auf Port %d (kein Zertifikat)" % cfg["port"]
    app.announce()
    print("MastiffOS %s läuft: %s" % (config.VERSION, where), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
