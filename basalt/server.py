"""Webdienst von MastiffOS. Nur Python-Standardbibliothek."""
import base64
import ipaddress
import json
import os
import socket
import ssl
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from . import backup, config, system
from .access import Access
from .auth import Auth
from .checks import Checker
from .events import ARTEN, Events
from .files import CHUNK, FileError, Store
from .mail import Mailer
from .power import Power
from .shares import Shares
from .update import Updates
from .online import Search
from .users import ADMIN, MAIN, USER, Users

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.css": ("app.css", "text/css; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/icon.png": ("icon.png", "image/png"),
          "/logo.png": ("logo.png", "image/png")}
IMAGES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
          ".gif": "image/gif", ".webp": "image/webp"}
CSP = ("default-src 'self'; img-src 'self'; script-src 'self'; style-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
LOCAL_SUFFIXES = ("local", "lan", "home", "fritz.box", "home.arpa", "speedport.ip", "internal")
SCAN_SECONDS = 300
ROLE_TEXT = {"admin": "Administrator", "benutzer": "Benutzer"}
CA_PATH = "/mastiffos-zertifikat.crt"        # öffentlich: nur das Zertifikat der Zertifizierungsstelle
# Nur das dürfen normale Benutzer. Alles andere ist Administratoren vorbehalten.
USER_GET = {"/api/home", "/api/files", "/api/search", "/api/trash", "/api/download"}
USER_POST = {"/api/upload", "/api/folder", "/api/rename", "/api/delete", "/api/trash/restore",
             "/api/trash/net-restore", "/api/password", "/api/logout"}


def allowed_client(host):
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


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
    """Hält den TLS-Kontext. Ein erneuertes Zertifikat gilt für neue Verbindungen ohne Neustart."""

    def __init__(self, folder):
        self.cert = os.path.join(folder, "server.crt")
        self.key = os.path.join(folder, "server.key")
        self.ca = os.path.join(folder, "ca.crt")
        self._context, self._stamp, self._lock = None, None, threading.Lock()

    def context(self):
        try:
            stamp = (os.stat(self.cert).st_mtime_ns, os.stat(self.key).st_mtime_ns)
        except OSError:
            return self._context
        with self._lock:
            if stamp != self._stamp:
                try:
                    fresh = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    fresh.minimum_version = ssl.TLSVersion.TLSv1_2
                    fresh.load_cert_chain(self.cert, self.key)
                except (ssl.SSLError, OSError):
                    return self._context        # Zertifikat und Schlüssel noch nicht zusammenpassend: später erneut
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
        self.hostname = socket.gethostname()
        self.events = Events(os.path.join(cfg["state_dir"], "ereignisse.log"))
        self.mailer = Mailer(cfg["state_dir"], self.hostname, self.events)
        self.events.notify = self.mailer.notify
        self.updates = Updates(cfg, threading.Lock())
        self.online = Search(cfg, self.updates, log=self.events.add)
        self.checks = Checker(self.store, cfg["state_dir"], log=self.events.add)
        self.power = Power(cfg, self.updates)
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
                "datentraeger_da": self.store.available()}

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
        return {"benutzer": rows, "freigaben": shares["freigaben"], "uebernommen": shares["uebernommen"],
                "fehler": shares["fehler"]}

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
                "inhalt": self.scan() if ready else None, "freigaben": shares}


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
        self.send_header("Cache-Control", "no-store")
        for key, value in extra:
            self.send_header(key, value)
        self.end_headers()

    def json(self, data, status=200, extra=()):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._headers(status, "application/json; charset=utf-8", len(body), extra)
        if self.command != "HEAD":
            self.wfile.write(body)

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
        if not allowed_client(self.client_address[0]):
            self.fail("MastiffOS ist nur im Heimnetz erreichbar.", 403)
            return False
        if not allowed_host(self.headers.get("Host"), self.app.hostname,
                            self.app.cfg.get("hosts", ())):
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

    def do_GET(self):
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
                       "verschluesselt": self.secure, "https": self.app.encrypted,
                       "https_port": self.app.cfg["https_port"]})
        elif not path.startswith("/api/"):
            self.fail("Nicht gefunden.", 404)
        else:
            self._get_api(path, query)

    def _access(self):
        user = self.app.auth.check(self.token())
        return Access(user, self.app.shares.load()["freigaben"]) if user else None

    def _get_api(self, path, query):
        access = self._access()
        app = self.app
        if not access:
            self.fail("Bitte anmelden.", 401)
        elif not access.admin and path not in USER_GET:
            self.fail("Das darf nur ein Administrator.", 403)
        elif path == "/api/home":
            self.json(app.home(access))
        elif path == "/api/users":
            self.json(app.accounts())
        elif path == "/api/status":
            self.json(dict(self.app.status(), verschluesselt=self.secure, https_port=app.cfg["https_port"]))
        elif path == "/api/files":
            rel = query.get("pfad", "")
            top = not rel.strip("/")
            if top and not access.admin:       # nur die eigenen Freigaben zeigen
                mine = dict(access.visible())
                entries = [e for e in app.store.listdir("") if e["ordner"] and e["name"] in mine]
            else:
                access.require(rel)
                entries = app.store.listdir(rel)
            self.json({"eintraege": entries, "recht": access.level(rel) or "lesen"})
        elif path == "/api/search":
            roots = None if access.admin else [n for n, _ in access.visible()]
            hits, more = app.store.search(query.get("q", ""), roots=roots)
            self.json({"treffer": hits, "gekuerzt": more})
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
        elif path == "/api/storage":
            self.json(self.app.storage())
        elif path == "/api/updates":
            self.json(dict(self.app.updates.overview(), suche=self.app.online.overview()))
        elif path == "/api/check":
            self.json(self.app.checks.overview())
        elif path == "/api/download":
            access.require(query.get("pfad", ""))
            self._download(query.get("pfad", ""), query.get("ansicht") == "1")
        else:
            self.fail("Nicht gefunden.", 404)

    def _download(self, rel, preview):
        real = self.app.store.resolve(rel)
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
            self._headers(200, kind, size, [("Content-Disposition",
                          "%s; filename*=UTF-8''%s" % (mode, quote(name, safe="")))])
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
        access = self._access()
        if not access:
            raise FileError("Bitte anmelden.", 401)
        if not access.admin and path not in USER_POST:
            raise FileError("Das darf nur ein Administrator.", 403)
        if path == "/api/upload":
            access.require(query.get("pfad", ""), write=True)
            final = app.store.save_upload(query.get("pfad", ""), query.get("name", ""),
                                          self.rfile, self._length())
            app.dirty = True
            self.json({"name": final})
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
        if path.startswith(("/api/backup/", "/api/mail/", "/api/power")):
            self._admin_actions(access, path, data)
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
            app.shares.update(self._text(data, "name"), data.get("aktiv"), data.get("nur_lesen"))
            self.audit("Freigabe „%s“ geändert" % self._text(data, "name"), user=access.name)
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
        raise FileError("Nicht gefunden.", 404)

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
            app.users.add(name, self._text(data, "passwort"), role)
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
            app.users.set_password(name, self._text(data, "passwort"))
            self.audit("Passwort von „%s“ neu gesetzt" % name, user=access.name)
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
        if not allowed_client(self.client_address[0]):
            return self._refuse(403, "MastiffOS ist nur im Heimnetz erreichbar.")
        if not allowed_host(self.headers.get("Host"), app.hostname, app.cfg.get("hosts", ())):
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
