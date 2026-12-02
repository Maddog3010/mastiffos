"""WebDAV unter /dav/: Netzlaufwerk für Windows, Mac, iOS und Linux ohne Samba.

Läuft nur über HTTPS und mit denselben Freigaben und Rechten wie die Weboberfläche (Basic-Anmeldung).
Gelöscht wird in den Papierkorb. Überschrieben wird beim Speichern (so arbeiten WebDAV-Programme).
Gesperrt (LOCK) wird nur zum Schein: Mac und Office verlangen es, ein echtes Sperren gibt es nicht.
"""
import base64
import hashlib
import os
import re
import secrets
import stat
import time
from email.utils import formatdate
from urllib.parse import quote, unquote, urlsplit
from xml.sax.saxutils import escape

from .files import FileError, check_new_name

PREFIX = "/dav"
JUNK = re.compile(r"^(\.DS_Store|\._.*|Thumbs\.db|desktop\.ini|\.Spotlight-V100|\.Trashes|\.fseventsd)$")
CACHE_SECONDS = 300
CHUNK = 1 << 20
MAX_XML = 1 << 16
METHODS = "OPTIONS, GET, HEAD, PUT, DELETE, MKCOL, MOVE, COPY, PROPFIND, PROPPATCH, LOCK, UNLOCK"


class Chunked:
    """Liest einen mit „Transfer-Encoding: chunked“ gesendeten Rumpf (der Mac-Finder macht das)."""
    def __init__(self, stream):
        self.stream, self.left, self.done = stream, 0, False

    def read(self, count):
        out = b""
        while count > len(out) and not self.done:
            if self.left == 0:
                line = self.stream.readline(80).strip()
                try:
                    self.left = int(line.split(b";")[0], 16)
                except ValueError:
                    raise FileError("Ungültige Datenübertragung.") from None
                if self.left == 0:
                    while self.stream.readline(80).strip():
                        pass
                    self.done = True
                    break
            part = self.stream.read(min(count - len(out), self.left))
            if not part:
                raise FileError("Die Übertragung wurde abgebrochen.")
            out += part
            self.left -= len(part)
            if self.left == 0:
                self.stream.readline(4)
        return out


def href(rel, folder):
    text = PREFIX + "/" + "/".join(quote(p, safe="") for p in rel.split("/") if p)
    return text + ("/" if folder and not text.endswith("/") else "")


def http_date(timestamp):
    return formatdate(timestamp, usegmt=True)


class Dav:
    def __init__(self, app):
        self.app = app
        self._known = {}

    # ---- Anmeldung -------------------------------------------------------
    def login(self, handler):
        """Access des angemeldeten Benutzers oder None. Erfolgreiche Anmeldungen werden kurz gemerkt,
        weil WebDAV-Programme bei jeder Anfrage das Passwort mitsenden und die Prüfung absichtlich langsam ist."""
        header = handler.headers.get("Authorization", "")
        if not header.startswith("Basic "):
            return None
        try:
            name, _, password = base64.b64decode(header[6:].strip(), validate=True).decode("utf-8").partition(":")
        except (ValueError, UnicodeError):
            return None
        name = name.strip().lower()[:64]
        password = password[:1024]
        key = hashlib.sha256(("%s\0%s" % (name, password)).encode("utf-8")).hexdigest()
        secret = self._known.get(key)
        now = time.monotonic()
        if secret and secret[0] > now:
            user = self.app.auth.check(secret[1])
            if user:
                return self._access(user)
        address = handler.client_address[0]
        if self.app.auth.locked_for(address, name):
            return None
        token = self.app.auth.login(address, password, name)
        if not token:
            return None
        self._known = {k: v for k, v in self._known.items() if v[0] > now}
        if len(self._known) < 256:
            self._known[key] = (now + CACHE_SECONDS, token)
        user = self.app.auth.check(token)
        self.app.store.actor.name = user["name"] if user else None
        return self._access(user) if user else None

    def _access(self, user):
        from .access import Access
        return Access(user, self.app.shares.load()["freigaben"])

    # ---- Pfade -----------------------------------------------------------
    @staticmethod
    def rel_of(url_path):
        path = unquote(url_path)
        if path != PREFIX and not path.startswith(PREFIX + "/"):
            raise FileError("Nicht gefunden.", 404)
        parts = [p for p in path[len(PREFIX):].split("/") if p]
        if any(p in (".", "..") for p in parts):
            raise FileError("Ungültiger Pfad.", 400)
        return "/".join(parts)

    def _need(self, access, rel, write=False, inside=False):
        access.require(rel, write=write, inside=inside)

    # ---- Antworten -------------------------------------------------------
    def respond(self, handler, status, body=b"", kind="application/xml; charset=utf-8", extra=()):
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(body)))
        if body:
            handler.send_header("Content-Type", kind)
        handler.send_header("DAV", "1, 2")
        handler.send_header("MS-Author-Via", "DAV")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        for key, value in extra:
            handler.send_header(key, value)
        handler.end_headers()
        if body and handler.command != "HEAD":
            handler.wfile.write(body)

    def challenge(self, handler):
        self.respond(handler, 401, extra=[("WWW-Authenticate", 'Basic realm="MastiffOS", charset="UTF-8"')])

    def error(self, handler, error):
        text = error.message.encode("utf-8")
        self.respond(handler, error.status if 400 <= error.status < 600 else 400, text, "text/plain; charset=utf-8")

    # ---- Einstieg --------------------------------------------------------
    def handle(self, handler):
        """Beantwortet eine WebDAV-Anfrage. Der Aufrufer fängt FileError nicht ab: das passiert hier."""
        method = handler.command
        if not handler.secure:
            return self.respond(handler, 403, "WebDAV gibt es nur über https.".encode("utf-8"), "text/plain; charset=utf-8")
        if method == "OPTIONS":
            return self.respond(handler, 200, extra=[("Allow", METHODS)])
        access = self.login(handler)
        if not access:
            return self.challenge(handler)
        try:
            rel = self.rel_of(urlsplit(handler.path).path)
            call = getattr(self, "do_" + method.lower(), None)
            if not call:
                return self.respond(handler, 405, extra=[("Allow", METHODS)])
            call(handler, access, rel)
        except FileError as error:
            self.error(handler, error)

    def _store(self):
        return self.app.store

    def _junk(self, rel):
        return bool(rel) and bool(JUNK.match(rel.rsplit("/", 1)[-1]))

    # ---- Lesen -----------------------------------------------------------
    def _props(self, rel, real, info):
        folder = stat.S_ISDIR(info.st_mode)
        name = rel.rsplit("/", 1)[-1] if rel else ""
        out = ["<D:response><D:href>%s</D:href><D:propstat><D:prop>" % escape(href(rel, folder)),
               "<D:displayname>%s</D:displayname>" % escape(name),
               "<D:resourcetype>%s</D:resourcetype>" % ("<D:collection/>" if folder else ""),
               "<D:getlastmodified>%s</D:getlastmodified>" % http_date(info.st_mtime),
               "<D:creationdate>%s</D:creationdate>" % time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(info.st_ctime))]
        if not folder:
            out.append("<D:getcontentlength>%d</D:getcontentlength>" % info.st_size)
            out.append("<D:getetag>\"%x-%x\"</D:getetag>" % (int(info.st_mtime * 1000), info.st_size))
        else:
            try:
                free = self._store().free_bytes()
                out.append("<D:quota-available-bytes>%d</D:quota-available-bytes>" % free)
            except OSError:
                pass
        out.append("<D:supportedlock><D:lockentry><D:lockscope><D:exclusive/></D:lockscope><D:locktype><D:write/></D:locktype></D:lockentry></D:supportedlock>")
        out.append("</D:prop><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>")
        return "".join(out)

    def do_propfind(self, handler, access, rel):
        length = handler.headers.get("Content-Length", "0")
        if length.isdigit() and 0 < int(length) <= MAX_XML:
            handler.rfile.read(int(length))               # Inhalt ist egal: es gibt immer dieselben Eigenschaften
        elif handler.headers.get("Transfer-Encoding", "").lower() == "chunked":
            Chunked(handler.rfile).read(MAX_XML)
        depth = handler.headers.get("Depth", "1")
        body = ['<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:">']
        store = self._store()
        if not rel:                                        # Wurzel: die Freigaben dieses Benutzers
            now = os.stat(store.root)
            body.append(self._props("", store.root, now))
            if depth != "0":
                for name, _ in access.visible():
                    path = os.path.join(store.root, name)
                    if os.path.isdir(path) and not os.path.islink(path):
                        body.append(self._props(name, path, os.lstat(path)))
        else:
            self._need(access, rel)
            real = store.resolve(rel)
            info = os.lstat(real)
            body.append(self._props(rel, real, info))
            if stat.S_ISDIR(info.st_mode) and depth != "0":
                for entry in store.listdir(rel):
                    child = rel + "/" + entry["name"]
                    try:
                        body.append(self._props(child, None, os.lstat(os.path.join(real, entry["name"]))))
                    except OSError:
                        continue
        body.append("</D:multistatus>")
        self.respond(handler, 207, "".join(body).encode("utf-8"))

    def do_proppatch(self, handler, access, rel):
        length = handler.headers.get("Content-Length", "0")
        if length.isdigit() and int(length) <= MAX_XML:
            handler.rfile.read(int(length))
        self._need(access, rel, write=True)
        body = ('<?xml version="1.0" encoding="utf-8"?><D:multistatus xmlns:D="DAV:"><D:response><D:href>%s</D:href>'
                '<D:propstat><D:prop/><D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response></D:multistatus>' % escape(href(rel, False)))
        self.respond(handler, 207, body.encode("utf-8"))

    def do_get(self, handler, access, rel):
        if not rel:
            return self.respond(handler, 200, "MastiffOS WebDAV. Binde diese Adresse als Netzlaufwerk ein.".encode("utf-8"), "text/plain; charset=utf-8")
        self._need(access, rel)
        if self._junk(rel):
            raise FileError("Nicht gefunden.", 404)
        real = self._store().resolve(rel)
        if not os.path.isfile(real):
            raise FileError("Das ist ein Ordner. Mit WebDAV öffnen.", 405)
        try:
            handle = os.fdopen(os.open(real, os.O_RDONLY | os.O_NOFOLLOW), "rb")
        except PermissionError:
            raise FileError("Keine Leserechte für diese Datei.", 403) from None
        with handle:
            info = os.fstat(handle.fileno())
            size, start, end, status = info.st_size, 0, info.st_size - 1, 200
            match = re.match(r"^bytes=(\d*)-(\d*)$", handler.headers.get("Range", "").strip())
            extra = [("Accept-Ranges", "bytes"), ("Last-Modified", http_date(info.st_mtime)),
                     ("ETag", '"%x-%x"' % (int(info.st_mtime * 1000), size))]
            if match and (match.group(1) or match.group(2)):
                if match.group(1):
                    start = int(match.group(1))
                    end = min(int(match.group(2)), size - 1) if match.group(2) else size - 1
                else:
                    start = max(0, size - int(match.group(2)))
                if start >= size or start > end:
                    return self.respond(handler, 416, extra=[("Content-Range", "bytes */%d" % size)])
                status = 206
                extra.append(("Content-Range", "bytes %d-%d/%d" % (start, end, size)))
            count = end - start + 1 if size else 0
            handler.send_response(status)
            handler.send_header("Content-Type", "application/octet-stream")
            handler.send_header("Content-Length", str(count))
            handler.send_header("X-Content-Type-Options", "nosniff")
            handler.send_header("Cache-Control", "no-store")
            for key, value in extra:
                handler.send_header(key, value)
            handler.end_headers()
            if handler.command == "HEAD":
                return
            handle.seek(start)
            while count:
                block = handle.read(min(CHUNK, count))
                if not block:
                    break
                handler.wfile.write(block)
                count -= len(block)

    do_head = do_get

    # ---- Ändern ----------------------------------------------------------
    @staticmethod
    def _drain(handler):
        length = handler.headers.get("Content-Length", "")
        if length.isdigit():
            left = int(length)
            while left:
                block = handler.rfile.read(min(CHUNK, left))
                if not block:
                    break
                left -= len(block)
        elif handler.headers.get("Transfer-Encoding", "").lower() == "chunked":
            reader = Chunked(handler.rfile)
            while reader.read(CHUNK):
                pass

    def do_put(self, handler, access, rel):
        parts = rel.split("/")
        if len(parts) < 2:
            raise FileError("Hier lassen sich nur Freigaben, keine Dateien ablegen.", 403)
        self._need(access, rel, write=True, inside=True)
        if self._junk(rel):                                  # Finder- und Windows-Müll: annehmen, aber nicht speichern
            self._drain(handler)
            return self.respond(handler, 201)
        if parts[-1].startswith(".") or "\\" in parts[-1]:
            raise FileError("Dieser Name ist nicht erlaubt.", 403)
        name = check_new_name(parts[-1])
        store = self._store()
        folder_rel = "/".join(parts[:-1])
        folder = self._folder(folder_rel, "Der Ordner fehlt.")
        target = os.path.join(folder, name)
        existed = os.path.lexists(target)
        if existed and (os.path.isdir(target) or os.path.islink(target)):
            raise FileError("Das ist ein Ordner.", 405)
        chunked = handler.headers.get("Transfer-Encoding", "").lower() == "chunked"
        if chunked:
            stream, length = Chunked(handler.rfile), None
        else:
            length = handler._length()
            stream = handler.rfile
        if length is not None:
            if length > store.free_bytes() - 256 * 1024 * 1024:
                raise FileError("Nicht genug freier Speicher.", 507)
            replaced = os.lstat(target).st_size if existed else 0
            store.quota_check(folder_rel, length - replaced)
        temp = os.path.join(folder, ".upload-" + secrets.token_hex(8))
        written = 0
        try:
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o660)
            with os.fdopen(fd, "wb") as out:
                left = length
                while left is None or left:
                    block = stream.read(CHUNK if left is None else min(CHUNK, left))
                    if not block:
                        if left is None:
                            break
                        raise FileError("Die Übertragung wurde abgebrochen.")
                    out.write(block)
                    written += len(block)
                    if left is not None:
                        left -= len(block)
                    elif written > store.free_bytes():
                        raise FileError("Nicht genug freier Speicher.", 507)
                out.flush()
                os.fsync(out.fileno())
            if length is None:
                store.quota_check(folder_rel, written - (os.lstat(target).st_size if existed else 0))
            with store._lock:
                os.replace(temp, target)
        except PermissionError:
            raise FileError("Keine Schreibrechte in diesem Ordner.", 403) from None
        except OSError as error:
            raise FileError("Speichern fehlgeschlagen: %s" % (error.strerror or "Fehler"), 500) from None
        finally:
            try:
                os.unlink(temp)
            except OSError:
                pass
        store.limits_changed()
        self.app.dirty = True
        self.respond(handler, 204 if existed else 201)

    def do_mkcol(self, handler, access, rel):
        self._drain(handler)
        parts = rel.split("/")
        if len(parts) < 2:
            raise FileError("Neue Freigaben legt man in der Weboberfläche an.", 403)
        self._need(access, rel, write=True, inside=True)
        if self._junk(rel):
            raise FileError("Dieser Name ist nicht erlaubt.", 403)
        store = self._store()
        parent = "/".join(parts[:-1])
        self._folder(parent, "Der übergeordnete Ordner fehlt.")
        try:
            store.mkdir(parent, parts[-1])
        except FileError as error:
            if error.status == 409:
                raise FileError("Es gibt hier schon etwas mit diesem Namen.", 405) from None
            raise
        self.app.dirty = True
        self.respond(handler, 201)

    def _folder(self, rel, missing):
        """Echter Pfad eines Ordners. Fehlt er, antwortet WebDAV mit 409 statt 404."""
        try:
            path = self._store().resolve(rel)
        except FileError as error:
            if error.status == 404:
                raise FileError(missing, 409) from None
            raise
        if not os.path.isdir(path):
            raise FileError(missing, 409)
        return path

    def _protected(self, rel):
        shared = self.app.shares.protects(rel)
        if shared:
            raise FileError("„%s“ ist freigegeben. Bitte zuerst die Freigabe entfernen." % shared, 403)

    def do_delete(self, handler, access, rel):
        if not rel:
            raise FileError("Das geht hier nicht.", 403)
        self._need(access, rel, write=True, inside=True)
        self._protected(rel)
        if self._junk(rel):
            return self.respond(handler, 204)
        self._store().trash(rel)
        self.app.dirty = True
        self.respond(handler, 204)

    def _destination(self, handler):
        value = handler.headers.get("Destination", "")
        parts = urlsplit(value)
        if parts.netloc and parts.netloc != handler.headers.get("Host"):
            raise FileError("Verschieben auf einen anderen Server geht nicht.", 502)
        return self.rel_of(parts.path)

    def _transfer(self, handler, access, rel, move):
        if not rel or "/" not in rel:
            raise FileError("Freigaben lassen sich hier nicht verschieben oder kopieren.", 403)
        dest = self._destination(handler)
        if "/" not in dest:
            raise FileError("Das Ziel muss in einer Freigabe liegen.", 403)
        self._need(access, rel, write=move, inside=True)
        self._need(access, dest, write=True, inside=True)
        if move:
            self._protected(rel)
        if dest == rel:
            raise FileError("Quelle und Ziel sind gleich.", 403)
        if dest.startswith(rel + "/"):
            raise FileError("Ein Ordner lässt sich nicht in sich selbst ablegen.", 403)
        if self._junk(dest):
            raise FileError("Dieser Name ist nicht erlaubt.", 403)
        store = self._store()
        store.resolve(rel)
        dest_parent, dest_name = dest.rsplit("/", 1)
        check_new_name(dest_name)
        existed = os.path.lexists(os.path.join(self._folder(dest_parent, "Der Zielordner fehlt."), dest_name))
        if existed:
            if handler.headers.get("Overwrite", "T").upper() == "F":
                raise FileError("Das Ziel gibt es schon.", 412)
            self._protected(dest)
            store.trash(dest)
        src_parent, src_name = rel.rsplit("/", 1)
        if move:
            if src_parent == dest_parent:
                store.rename(rel, dest_name)
            else:
                new = store.move(rel, dest_parent)
                if new.rsplit("/", 1)[-1] != dest_name:
                    store.rename(new, dest_name)
        else:
            new = store.copy(rel, dest_parent)
            if new.rsplit("/", 1)[-1] != dest_name:
                store.rename(new, dest_name)
        store.limits_changed()
        self.app.dirty = True
        self.respond(handler, 204 if existed else 201)

    def do_move(self, handler, access, rel):
        self._transfer(handler, access, rel, True)

    def do_copy(self, handler, access, rel):
        self._transfer(handler, access, rel, False)

    # ---- Scheinsperren ---------------------------------------------------
    def do_lock(self, handler, access, rel):
        self._drain(handler)
        if rel:
            self._need(access, rel, write=True)
        token = "opaquelocktoken:" + secrets.token_hex(16)
        body = ('<?xml version="1.0" encoding="utf-8"?><D:prop xmlns:D="DAV:"><D:lockdiscovery><D:activelock>'
                '<D:locktype><D:write/></D:locktype><D:lockscope><D:exclusive/></D:lockscope><D:depth>0</D:depth>'
                '<D:timeout>Second-600</D:timeout><D:locktoken><D:href>%s</D:href></D:locktoken>'
                '</D:activelock></D:lockdiscovery></D:prop>' % token)
        self.respond(handler, 200, body.encode("utf-8"), extra=[("Lock-Token", "<%s>" % token)])

    def do_unlock(self, handler, access, rel):
        self.respond(handler, 204)
