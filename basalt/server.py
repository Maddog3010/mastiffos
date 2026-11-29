"""Webdienst von MastiffOS. Nur Python-Standardbibliothek."""
import ipaddress
import json
import os
import socket
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from . import config, system
from .access import Access
from .auth import Auth
from .checks import Checker
from .files import CHUNK, FileError, Store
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


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.store = Store(cfg["data_dir"])
        self.users = Users(cfg["state_dir"], cfg["run_dir"])
        self.auth = Auth(os.path.join(cfg["state_dir"], "auth.json"), self.users)
        self.shares = Shares(self.store, cfg["state_dir"], cfg["status_dir"], self.users.rev)
        self.users.changed = self.shares.request_apply
        self.updates = Updates(cfg, threading.Lock())
        self.online = Search(cfg, self.updates)
        self.checks = Checker(self.store, cfg["state_dir"])
        self.monitor = system.Monitor()
        self.hostname = socket.gethostname()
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
                "datentraeger_da": ready,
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

    def _body(self):
        length = self._length()
        if length > 65536:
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
        elif path == "/api/session":
            user = self.app.auth.check(self.token())
            self.json({"angemeldet": bool(user), "hostname": self.app.hostname, "version": config.VERSION,
                       "benutzer": user["name"] if user else None, "rolle": user["rolle"] if user else None})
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
            self.json(self.app.status())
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
                self.json({"ok": True}, extra=[("Set-Cookie",
                          "basalt=%s; HttpOnly; SameSite=Strict; Path=/" % token)])
            elif app.auth.locked_for(address, name):
                self.fail("Zu viele Versuche. Bitte %d Sekunden warten."
                          % app.auth.locked_for(address, name), 429)
            else:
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
        data = self._body()
        if path == "/api/updates/install":
            self._confirm(access, self._text(data, "passwort"))
            app.updates.request_install()
            self.json({"ok": True})
            return
        if path == "/api/logout":
            app.auth.logout(self.token())
            self.json({"ok": True}, extra=[("Set-Cookie",
                      "basalt=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/")])
            return
        if path == "/api/password":
            self._confirm(access, self._text(data, "alt"))
            app.users.set_password(access.name, self._text(data, "neu"))
            self.json({"ok": True}, extra=[("Set-Cookie",
                      "basalt=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/")])
            return
        if path.startswith("/api/users/"):
            self._change_user(access, path, data)
            self.json({"ok": True})
            return
        if path == "/api/updates/search":
            self.json(app.online.search())
            return
        if path == "/api/updates/download":
            self.json(app.online.download())
            return
        if path == "/api/updates/auto":
            app.online.set_auto(data.get("an"))
            self.json({"ok": True})
            return
        if path == "/api/updates/discard":
            if app.updates.running():
                raise FileError("Gerade läuft ein Update.", 409)
            app.updates.discard()
        elif path == "/api/check/start":
            app.checks.request()
        elif path == "/api/check/stop":
            app.checks.cancel()
        elif path == "/api/check/settings":
            app.checks.set_interval(data.get("intervall"))
        elif path == "/api/check/accept":
            app.checks.accept(self._text(data, "pfad"))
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
        elif path == "/api/shares/rights":
            user = app.users.get(self._text(data, "benutzer"))
            if not user or user["rolle"] != USER:
                raise FileError("Rechte gibt es nur für normale Benutzer.", 404)
            app.shares.set_right(self._text(data, "freigabe"), user["name"], self._text(data, "recht"))
        elif path == "/api/shares/add":
            app.shares.add(self._text(data, "name"))
        elif path == "/api/shares/update":
            app.shares.update(self._text(data, "name"), data.get("aktiv"), data.get("nur_lesen"))
        elif path == "/api/shares/remove":
            app.shares.remove(self._text(data, "name"))
        else:
            raise FileError("Nicht gefunden.", 404)
        app.dirty = True
        self.json({"ok": True})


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
        elif path == "/api/users/password":
            if target["rolle"] == ADMIN:
                self._confirm(access, self._text(data, "bestaetigung"))
            app.users.set_password(name, self._text(data, "passwort"))
        elif path == "/api/users/remove":
            app.users.remove(name)
            app.shares.forget_user(name)
        else:
            raise FileError("Nicht gefunden.", 404)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    MAX_PARALLEL = 24                    # begrenzt den Speicherbedarf

    def __init__(self, address, app):
        self.app = app
        self._slots = threading.BoundedSemaphore(self.MAX_PARALLEL)
        super().__init__(address, Handler)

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
    server = Server((cfg["bind"], cfg["port"]), app)
    print("MastiffOS %s läuft auf Port %d" % (config.VERSION, cfg["port"]), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
