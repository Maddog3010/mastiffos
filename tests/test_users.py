import io
import json
import os
import re
import subprocess
import unittest
from urllib.parse import quote

from .helpers import PASSWORD, sandbox
from . import test_api
from basalt import accounts, apply, auth, server, users
from basalt.access import Access
from basalt.files import NET_TRASH, FileError, Store
from basalt.shares import Shares
from basalt.users import Users

PW = "benutzer-passwort"


def requests(cfg):
    rows = []
    for name in sorted(os.listdir(cfg["run_dir"])):
        with open(os.path.join(cfg["run_dir"], name)) as handle:
            rows.append((name, json.load(handle)))
    return rows


class UserTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        auth.set_password(os.path.join(self.cfg["state_dir"], "auth.json"), PASSWORD)
        self.changes = []
        self.users = Users(self.cfg["state_dir"], self.cfg["run_dir"], lambda: self.changes.append(1),
                           taken=lambda name: name in ("root", "www-data"))

    def test_add_and_handover(self):
        self.users.add("anna", PW, "benutzer")
        stored = os.path.join(self.cfg["state_dir"], "benutzer.json")
        self.assertEqual(os.stat(stored).st_mode & 0o777, 0o600)
        with open(stored) as handle:
            self.assertNotIn(PW, handle.read())
        (name, data), = requests(self.cfg)
        self.assertEqual(data, {"name": "anna", "passwort": PW})
        self.assertEqual(os.stat(os.path.join(self.cfg["run_dir"], name)).st_mode & 0o777, 0o600)
        self.assertEqual([u["name"] for u in self.users.listing()], ["basalt", "anna"])
        self.assertTrue(self.changes)

    def test_rejects(self):
        for name in ("basalt", "root", "www-data", "A", "a", "9a", "-x", "a b", "a;b", "a\nb", "x" * 32, "../x"):
            with self.assertRaises(FileError, msg=repr(name)):
                self.users.add(name, PW, "benutzer")
        for password in ("kurz", "mit\nzeile-zwei", "null\0byte-darin", "x" * 2000):
            with self.assertRaises(FileError, msg=repr(password[:20])):
                self.users.add("anna", password, "benutzer")
        with self.assertRaises(FileError):
            self.users.add("anna", PW, "root")
        self.users.add("anna", PW, "benutzer")
        with self.assertRaises(FileError):
            self.users.add("anna", PW, "benutzer")
        for action in (lambda: self.users.remove("basalt"), lambda: self.users.update("basalt", active=False),
                       lambda: self.users.remove("niemand")):
            with self.assertRaises(FileError):
                action()

    def test_nothing_changes_without_handover(self):
        self.users.add("anna", PW, "benutzer")
        before = self.users.get("anna")
        self.users.run_dir = os.path.join(self.base, "fehlt")
        with self.assertRaises(FileError):
            self.users.add("ben", PW, "benutzer")
        with self.assertRaises(FileError):
            self.users.set_password("anna", PW + "neu")
        with self.assertRaises(FileError):
            self.users.set_password("basalt", PW + "neu")
        self.assertEqual(self.users.get("anna"), before)
        self.assertIsNone(self.users.get("ben"))
        self.assertTrue(auth.Auth(self.users.main_file, self.users).login("a", PASSWORD))

    def test_broken_file_is_never_overwritten(self):
        with open(self.users.file, "w") as handle:
            handle.write("{kaputt")
        with self.assertRaises(FileError):
            self.users.add("anna", PW, "benutzer")
        with open(self.users.file) as handle:
            self.assertEqual(handle.read(), "{kaputt")
        self.assertTrue(auth.Auth(self.users.main_file, self.users).login("a", PASSWORD))

    def test_sessions(self):
        self.users.add("anna", PW, "benutzer")
        service = auth.Auth(self.users.main_file, self.users)
        token = service.login("a", PW, "anna")
        self.assertEqual(service.check(token), {"name": "anna", "rolle": "benutzer", "gruppen": [], "aendern": False})
        self.assertIsNone(service.login("a", PW, "basalt"))
        self.assertIsNone(service.login("a", PASSWORD, "anna"))
        admin = service.login("a", PASSWORD)
        for change in (lambda: self.users.update("anna", role="admin"),
                       lambda: self.users.set_password("anna", PW + "2")):
            change()
            self.assertIsNone(service.check(token))
            token = service.login("c", PW, "anna") or service.login("c", PW + "2", "anna")
        self.users.update("anna", active=False)
        self.assertIsNone(service.check(token))
        self.assertIsNone(service.login("d", PW + "2", "anna"))
        self.assertTrue(service.check(admin))               # andere bleiben angemeldet
        self.users.remove("anna")
        self.assertIsNone(service.login("e", PW + "2", "anna"))

    def test_own_account_does_not_lift_the_lock(self):
        self.users.add("kind", PW, "benutzer")
        now = [0.0]
        service = auth.Auth(self.users.main_file, self.users, clock=lambda: now[0])
        for _ in range(auth.MAX_FAILS - 1):
            service.login("x", "falsch-falsch")
        self.assertTrue(service.login("x", PW, "kind"))
        service.login("x", "falsch-falsch")
        self.assertIsNone(service.login("x", PASSWORD))
        self.assertTrue(service.login("x", PW, "kind"))
        # viele Namen von einer Adresse: irgendwann ist die Adresse gesperrt
        for number in range(auth.MAX_ADDRESS_FAILS):
            service.login("y", "falsch-falsch", "raten%d" % number)
        self.assertIsNone(service.login("y", PW, "kind"))
        now[0] += auth.FORGET_SECONDS + auth.LOCK_SECONDS + 1
        service.login("z", "falsch-falsch")
        self.assertEqual(len(service._fails), 2)


class AccessTests(unittest.TestCase):
    SHARES = [{"name": "Fotos", "aktiv": True, "nur_lesen": False, "rechte": {"anna": "schreiben", "ben": "lesen"}},
              {"name": "Archiv", "aktiv": True, "nur_lesen": True, "rechte": {"anna": "schreiben"}},
              {"name": "Aus", "aktiv": False, "nur_lesen": False, "rechte": {"anna": "schreiben"}}]

    def test_matrix(self):
        anna = Access({"name": "anna", "rolle": "benutzer"}, self.SHARES)
        self.assertEqual(anna.visible(), [("Fotos", "schreiben"), ("Archiv", "lesen")])
        self.assertTrue(anna.allows("Fotos/a", write=True, inside=True))
        self.assertFalse(anna.allows("Fotos", write=True, inside=True))
        self.assertFalse(anna.allows("Archiv/a", write=True))
        for rel in ("", "/", "Aus", "Privat", "fotos", "Fotos2"):
            self.assertFalse(anna.allows(rel), rel)
        ben = Access({"name": "ben", "rolle": "benutzer"}, self.SHARES)
        self.assertEqual(ben.visible(), [("Fotos", "lesen")])
        self.assertFalse(ben.allows("Fotos/a", write=True))
        self.assertTrue(Access({"name": "x", "rolle": "admin"}, []).allows("", write=True, inside=True))


class FakeSystem:
    def __init__(self, existing, managed):
        self.existing, self.own = set(existing) | set(managed), set(managed)

    def exists(self, name):
        return name in self.existing

    def managed(self):
        return set(self.own)

    def __call__(self, args, input=None, **kwargs):
        self.calls.append((args, input))
        if args[0] == "useradd":
            self.own.add(args[-1])
            self.existing.add(args[-1])
        if args[0] == "userdel":
            self.own.discard(args[-1])
        if args[:3] == ["smbpasswd", "-s", "-a"]:
            self.samba.add(args[-1])
        out = "".join("%s:100:\n" % n for n in self.samba) if args[0] == "pdbedit" else ""
        return subprocess.CompletedProcess(args, 0, out, "")


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        auth.set_password(os.path.join(self.cfg["state_dir"], "auth.json"), PASSWORD)
        self.users = Users(self.cfg["state_dir"], self.cfg["run_dir"], taken=lambda name: False)
        self.system = FakeSystem(["root", "pi", "basalt"], ["alt"])
        self.system.calls, self.system.samba = [], {"basalt", "alt"}

    def sync(self):
        return accounts.sync(self.cfg, self.system, self.system)

    def touched(self, tool):
        return [args[-1] for args, _ in self.system.calls if args[0] == tool]

    def forge(self, mapping):
        entry = {"rolle": "benutzer", "aktiv": True, "salt": "00", "hash": "00", "stand": "1"}
        with open(self.users.file, "w") as handle:
            json.dump({"rev": 3, "benutzer": {name: entry for name in mapping}}, handle)

    def request(self, name, password):
        with open(os.path.join(self.cfg["run_dir"], "auftrag-%s.json" % name), "w") as handle:
            json.dump({"name": name, "passwort": password}, handle)

    def test_creates_and_removes_only_own_accounts(self):
        self.users.add("anna", PW, "benutzer")
        result = self.sync()
        self.assertEqual(result["konten"], {"anna": "ok"})
        self.assertEqual(self.touched("useradd"), ["anna"])
        args = next(a for a, _ in self.system.calls if a[0] == "useradd")
        self.assertIn("/usr/sbin/nologin", args)
        self.assertEqual(self.touched("userdel"), ["alt"])
        self.assertIn((["smbpasswd", "-s", "-a", "anna"], PW + "\n" + PW + "\n"), self.system.calls)
        self.assertEqual(os.listdir(self.cfg["run_dir"]), [])

    def test_forged_list_cannot_touch_system_accounts(self):
        self.forge(["root", "pi", "basalt", "anna;rm", "-x"])
        for name in ("root", "pi", "niemand"):
            self.request(name, "boese-boese")
        result = self.sync()
        self.assertEqual(result["konten"], {"root": "belegt", "pi": "belegt"})
        self.assertEqual(self.touched("useradd"), [])
        self.assertEqual([a for a, _ in self.system.calls if a[0] == "smbpasswd" and a[-1] != "alt"], [])
        self.assertEqual(result["benutzer"], [])
        self.assertEqual(os.listdir(self.cfg["run_dir"]), [])

    def test_unreadable_list_deletes_nothing(self):
        def broken():
            with open(self.users.file, "w") as handle:
                handle.write("{")

        for prepare in (broken,
                        lambda: os.symlink("/etc/hostname", self.users.file), lambda: None):
            if os.path.lexists(self.users.file):
                os.unlink(self.users.file)
            prepare()
            self.sync()
        self.assertEqual(self.touched("userdel"), [])

    def test_bad_requests(self):
        self.users.add("anna", PW, "benutzer")
        for name in os.listdir(self.cfg["run_dir"]):
            os.unlink(os.path.join(self.cfg["run_dir"], name))
        self.request("anna", "zeile\nbasalt-neu")
        os.symlink(self.users.main_file, os.path.join(self.cfg["run_dir"], "auftrag-link"))
        os.mkfifo(os.path.join(self.cfg["run_dir"], "auftrag-rohr"))
        result = self.sync()
        self.assertEqual([a for a, _ in self.system.calls if a[:3] == ["smbpasswd", "-s", "-a"]], [])
        self.assertEqual(result["konten"], {"anna": "ohne_passwort"})
        self.assertTrue(os.path.exists(self.users.main_file))
        self.assertEqual(os.listdir(self.cfg["run_dir"]), [])

    def test_main_password(self):
        self.users.set_password("basalt", PW)
        self.sync()
        self.assertIn((["smbpasswd", "-s", "-a", "basalt"], PW + "\n" + PW + "\n"), self.system.calls)

    def test_share_rights_in_samba_config(self):
        store = Store(self.cfg["data_dir"])
        shares = Shares(store, self.cfg["state_dir"], self.cfg["status_dir"], self.users.rev)
        for name, role in (("anna", "benutzer"), ("ben", "benutzer"), ("chef", "admin"), ("weg", "benutzer")):
            self.users.add(name, PW, role)
        shares.add("Fotos")
        for name, right in (("anna", "schreiben"), ("ben", "lesen"), ("weg", "schreiben")):
            shares.set_right("Fotos", name, right)
        self.users.update("weg", active=False)

        def config():
            status = apply.run(self.cfg, command=self.system, system=self.system)
            self.assertIsNone(status["fehler"])
            with open(self.cfg["smb_conf"], encoding="utf-8") as handle:
                return handle.read()

        text = config()
        self.assertIn("valid users = basalt chef anna ben\n", text)
        self.assertIn("write list = basalt chef anna\n", text)
        self.assertIn("read only = yes", text)
        self.assertNotIn("weg", text)
        self.assertNotIn("recycle", text)
        self.assertTrue(shares.overview()["uebernommen"])
        self.assertFalse(shares.overview()["netz_papierkorb"])
        module = os.path.join(self.base, "recycle.so")
        open(module, "w").close()
        self.cfg["recycle_modules"] = [module]
        shares.update("Fotos", read_only=True)
        self.system.calls.clear()
        text = config()
        self.assertNotIn("write list", text)
        self.assertIn("vfs objects = recycle", text)
        self.assertIn("recycle:repository = " + NET_TRASH, text)
        self.assertIn((["smbcontrol", "smbd", "close-share", "Fotos"], None), self.system.calls)
        self.users.update("ben", active=False)
        self.assertFalse(shares.overview()["uebernommen"])      # erst nach dem Abgleich
        self.system.calls.clear()
        self.assertIn("valid users = basalt chef anna\n", config())
        self.assertIn((["smbcontrol", "smbd", "close-share", "Fotos"], None), self.system.calls)
        self.system.calls.clear()
        config()                                                # unverändert: niemanden trennen
        self.assertNotIn((["smbcontrol", "smbd", "close-share", "Fotos"], None), self.system.calls)


class NetTrashTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.store = Store(self.cfg["data_dir"])
        self.store.mkdir("", "Fotos")
        self.root = os.path.join(self.cfg["data_dir"], "Fotos")
        self.bin = os.path.join(self.root, NET_TRASH)
        os.makedirs(os.path.join(self.bin, "Urlaub"))
        self.put(os.path.join(self.bin, "Urlaub", "a.jpg"), "geloescht")

    def put(self, path, text="x"):
        with open(path, "w") as handle:
            handle.write(text)

    def test_list_and_restore(self):
        entries, cut, size = self.store.net_trash(["Fotos", "Fehlt"])
        self.assertEqual(([e["pfad"] for e in entries], cut, size), (["Urlaub/a.jpg"], False, 9))
        self.assertEqual(self.store.listdir("Fotos"), [])
        self.assertEqual(self.store.search("a.jpg")[0], [])
        os.mkdir(os.path.join(self.root, "Urlaub"))
        self.put(os.path.join(self.root, "Urlaub", "a.jpg"), "neu")
        self.assertEqual(self.store.net_restore("Fotos", "Urlaub/a.jpg"), "Fotos/Urlaub/a (2).jpg")
        self.assertEqual(os.listdir(self.bin), [])

    def test_no_escape(self):
        self.put(os.path.join(self.cfg["data_dir"], "geheim"))
        os.symlink(self.cfg["data_dir"], os.path.join(self.bin, "link"))
        for share, rel in (("Fotos", "../geheim"), ("Fotos", "link/geheim"), ("Fotos", "link"), ("Fotos", ""),
                           ("Fotos", "Urlaub"), ("..", "geheim"), ("Fotos/..", "x"), ("", "x")):
            with self.assertRaises(FileError, msg=(share, rel)):
                self.store.net_restore(share, rel)
        os.symlink("/tmp", os.path.join(self.root, "Urlaub"))
        with self.assertRaises(FileError):
            self.store.net_restore("Fotos", "Urlaub/a.jpg")
        self.assertEqual([e["pfad"] for e in self.store.net_trash(["Fotos"])[0]], ["Urlaub/a.jpg"])
        self.store.empty_net_trash(["Fotos"])
        self.assertFalse(os.path.exists(self.bin))
        self.assertTrue(os.path.exists(os.path.join(self.cfg["data_dir"], "geheim")))


class PermissionTests(unittest.TestCase):
    """Angriffe eines angemeldeten normalen Benutzers über die Schnittstelle."""
    call = test_api.ApiTests.call

    def setUp(self):
        test_api.ApiTests.setUp(self)
        app = self.server.app
        app.users.taken = lambda name: False
        self.signin()
        self.admin = self.cookie
        for share in ("Fotos", "Doku", "Privat"):
            self.post("/api/shares/add", {"name": share})
        for share in ("Fotos", "Doku", "Privat"):
            self.call("POST", "/api/upload?pfad=%s&name=%s.txt" % (share, share), raw=b"inhalt")
        self.post("/api/users/add", {"name": "anna", "passwort": PW, "rolle": "benutzer"})
        for share, right in (("Fotos", "schreiben"), ("Doku", "lesen")):
            self.post("/api/shares/rights", {"freigabe": share, "benutzer": "anna", "recht": right})
        self.signin("anna", PW)
        self.anna = self.cookie

    def signin(self, name="", password=PASSWORD, status=200):
        self.cookie = None
        response, data = self.call("POST", "/api/login", {"benutzer": name, "passwort": password})
        self.assertEqual(response.status, status, data)
        if status == 200:
            self.cookie = response.headers["Set-Cookie"].split(";")[0]

    def post(self, path, body, status=200):
        response, data = self.call("POST", path, body)
        self.assertEqual(response.status, status, (path, body, data))
        return data

    def get(self, path, status=200):
        response, data = self.call("GET", path)
        self.assertEqual(response.status, status, (path, data if status == 200 else ""))
        return data

    def test_every_other_route_is_admin_only(self):
        with open(server.__file__, encoding="utf-8") as handle:
            routes = set(re.findall(r'"(/api/[a-z/-]*[a-z])', handle.read()))
        routes -= {"/api/session", "/api/login"}
        self.assertTrue({"/api/status", "/api/users/add", "/api/shares/rights", "/api/updates/install",
                         "/api/check/start", "/api/trash/empty"} <= routes)
        for path in routes:
            if path not in server.USER_GET:
                self.assertIn(self.call("GET", path)[0].status, (403, 404), path)
            if path not in server.USER_POST:
                self.assertEqual(self.call("POST", path, {})[0].status, 403, path)
        self.assertEqual(server.USER_GET, {"/api/home", "/api/files", "/api/search", "/api/trash", "/api/download", "/api/vorschau", "/api/zip",
                                           "/api/zeitreise/freigaben", "/api/zeitreise/punkte", "/api/zeitreise/ordner",
                                           "/api/zeitreise/unterschiede", "/api/zeitreise/datei", "/api/auftraege", "/api/upload/stand", "/api/sftp"})
        self.assertEqual(server.USER_POST, {"/api/upload", "/api/folder", "/api/rename", "/api/delete", "/api/delete-many", "/api/move", "/api/copy", "/api/trash/restore",
                                            "/api/trash/net-restore", "/api/password", "/api/logout", "/api/zeitreise/zurueck", "/api/auftraege/abbrechen", "/api/zippen", "/api/upload/teil", "/api/kopieren/pruefen", "/api/sftp/schluessel", "/api/sftp/schluessel/loeschen"})

    def test_sees_only_own_shares(self):
        home = self.get("/api/home")
        self.assertEqual(home["freigaben"], [{"name": "Fotos", "recht": "schreiben"}, {"name": "Doku", "recht": "lesen"}])
        self.assertNotIn("Privat", json.dumps(home))
        self.assertEqual(sorted(e["name"] for e in self.get("/api/files")["eintraege"]), ["Doku", "Fotos"])
        self.assertEqual([h["pfad"] for h in self.get("/api/search?q=txt")["treffer"] if "Privat" in h["pfad"]], [])
        self.assertEqual(self.get("/api/search?q=Privat")["treffer"], [])
        self.get("/api/download?pfad=Doku/Doku.txt")
        for path in ("Privat", "Privat/Privat.txt", "Fotos/../Privat/Privat.txt", "/Privat/Privat.txt",
                     "Fotos//..//Privat", "..", "privat/Privat.txt"):
            for route in ("/api/files?pfad=", "/api/download?pfad="):
                response, data = self.call("GET", route + quote(path))
                self.assertIn(response.status, (400, 403, 404), (route, path))
                self.assertNotIn(b"inhalt", data if isinstance(data, bytes) else b"")

    def test_benutzerverwaltung_046(self):
        self.cookie = self.admin
        self.post("/api/users/add", {"name": "ben", "passwort": PW, "rolle": "benutzer"})
        d = self.get("/api/users/detail?name=anna")
        self.assertEqual({r["name"]: r["recht"] for r in d["rechte"]}, {"Fotos": "schreiben", "Doku": "lesen", "Privat": ""})
        self.assertTrue(d["zuletzt"]); self.assertTrue(d["erstellt"])
        self.get("/api/users/detail?name=nobody", 404)
        self.post("/api/users/profil", {"name": "anna", "anzeige": "Anna M.", "notiz": "Büro", "ablauf": "2099-12-31"})
        self.assertEqual(self.get("/api/users/detail?name=anna")["anzeige"], "Anna M.")
        self.post("/api/users/profil", {"name": "anna", "ablauf": "gestern"}, 400)
        self.post("/api/users/rechte-kopieren", {"name": "ben", "von": "anna"})
        self.assertEqual({r["name"]: r["recht"] for r in self.get("/api/users/detail?name=ben")["rechte"]}, {"Fotos": "schreiben", "Doku": "lesen", "Privat": ""})
        self.post("/api/users/rechte-kopieren", {"name": "ben", "von": "ben"}, 400)
        self.post("/api/users/rechte-kopieren", {"name": "ben", "von": "basalt"}, 404)
        self.post("/api/users/abmelden", {"name": "anna"})
        self.cookie = self.anna
        self.get("/api/home", 401)
        self.cookie = self.admin
        self.post("/api/users/profil", {"name": "anna", "ablauf": "2000-01-01"})
        self.signin("anna", PW, 401)
        self.cookie = self.admin
        self.assertTrue(self.get("/api/users")["benutzer"][1]["abgelaufen"])
        self.signin("ben", PW)
        self.get("/api/users/detail?name=anna", 403)
        self.post("/api/users/profil", {"name": "anna"}, 403)

    def test_gruppen_kontingent_passwortwechsel_047(self):
        self.cookie = self.admin
        self.post("/api/gruppen/add", {"name": "familie", "info": "Alle"})
        self.post("/api/gruppen/add", {"name": "familie"}, 409)
        self.post("/api/gruppen/add", {"name": "X!"}, 400)
        self.post("/api/users/add", {"name": "ben", "passwort": PW, "rolle": "benutzer", "aendern": True})
        self.post("/api/users/gruppen", {"name": "ben", "gruppen": ["nix"]}, 404)
        self.post("/api/users/gruppen", {"name": "ben", "gruppen": ["familie"]})
        self.post("/api/gruppen/rechte", {"freigabe": "Privat", "name": "familie", "recht": "lesen"})
        self.post("/api/gruppen/rechte", {"freigabe": "Privat", "name": "nix", "recht": "lesen"}, 404)
        self.assertEqual(self.get("/api/users")["gruppen"][0]["mitglieder"], ["ben"])
        d = self.get("/api/users/detail?name=ben")
        self.assertEqual([(r["name"], r["recht"], r["gesamt"]) for r in d["rechte"] if r["name"] == "Privat"], [("Privat", "", "lesen")])
        # Passwortwechsel verlangt: alles gesperrt außer Passwort
        self.signin("ben", PW)
        self.assertTrue(self.get("/api/session")["passwort_aendern"])
        self.get("/api/home", 403)
        self.post("/api/upload?pfad=Privat&name=x.txt", {}, 403)
        self.post("/api/password", {"alt": PW, "neu": "ganz-neues-passwort"})
        self.signin("ben", "ganz-neues-passwort")
        self.assertFalse(self.get("/api/session")["passwort_aendern"])
        self.assertEqual(self.get("/api/home")["freigaben"], [{"name": "Privat", "recht": "lesen"}])   # Recht über die Gruppe
        self.get("/api/files?pfad=Privat")
        self.call("POST", "/api/upload?pfad=Privat&name=n.txt", raw=b"x")  # nur lesen
        # Gruppe löschen entzieht das Recht
        self.cookie = self.admin
        self.post("/api/gruppen/remove", {"name": "familie"})
        self.signin("ben", "ganz-neues-passwort")
        self.assertEqual(self.get("/api/home")["freigaben"], [])
        # Kontingent
        self.cookie = self.admin
        self.post("/api/users/kontingent", {"name": "anna", "gb": -1}, 400)
        self.post("/api/users/kontingent", {"name": "anna", "gb": 5})
        self.assertEqual(self.get("/api/users/detail?name=anna")["kontingent_gb"], 5)
        self.server.app.store.user_limit = lambda name: 10 if name == "anna" else 0
        self.cookie = self.anna
        response, data = self.call("POST", "/api/upload?pfad=Fotos&name=gross.txt", raw=b"x" * 20)
        self.assertEqual(response.status, 507, data)
        response, data = self.call("POST", "/api/upload?pfad=Fotos&name=klein.txt", raw=b"x" * 5)
        self.assertEqual(response.status, 200, data)
        self.cookie = self.admin
        self.call("POST", "/api/upload?pfad=Fotos&name=admin.txt", raw=b"x" * 50)   # Admin ohne Kontingent
        self.post("/api/users/aendern", {"name": "anna", "aendern": True})
        self.post("/api/users/aendern", {"name": "anna", "aendern": "ja"}, 400)

    def test_write_rights(self):
        upload = lambda folder: self.call("POST", "/api/upload?pfad=%s&name=n.txt" % quote(folder), raw=b"x")[0].status
        self.assertEqual(upload("Fotos"), 200)
        for folder in ("Doku", "Privat", "", "Fotos/../Privat"):
            self.assertIn(upload(folder), (400, 403, 404), folder)
        self.post("/api/folder", {"pfad": "Fotos", "name": "neu"})
        self.post("/api/folder", {"pfad": "", "name": "neu"}, 404)
        self.post("/api/folder", {"pfad": "Doku", "name": "neu"}, 403)
        self.post("/api/folder", {"pfad": "Privat", "name": "neu"}, 404)
        self.post("/api/delete", {"pfad": "Fotos"}, 403)
        self.post("/api/rename", {"pfad": "Fotos", "name": "weg"}, 403)
        self.post("/api/delete", {"pfad": "Doku/Doku.txt"}, 403)
        self.post("/api/rename", {"pfad": "Doku/Doku.txt", "name": "x.txt"}, 403)
        self.post("/api/delete", {"pfad": "Privat/Privat.txt"}, 404)
        self.post("/api/rename", {"pfad": "Fotos/Fotos.txt", "name": "../x"}, 400)
        self.post("/api/rename", {"pfad": "Fotos/Fotos.txt", "name": "b.txt"})
        self.post("/api/delete", {"pfad": "Fotos/b.txt"})
        root = self.server.app.store.root
        self.assertEqual(sorted(os.listdir(os.path.join(root, "Privat"))), ["Privat.txt"])
        self.assertEqual(sorted(os.listdir(os.path.join(root, "Doku"))), ["Doku.txt"])

    def test_trash_is_filtered(self):
        root = self.server.app.store.root
        for share in ("Fotos", "Doku", "Privat"):
            os.makedirs(os.path.join(root, share, NET_TRASH))
            with open(os.path.join(root, share, NET_TRASH, "netz-%s" % share), "w") as handle:
                handle.write("x")
        self.cookie = self.admin
        for share in ("Doku", "Privat"):
            self.post("/api/delete", {"pfad": "%s/%s.txt" % (share, share)})
        self.assertEqual(len(self.get("/api/trash")["netz"]), 3)
        foreign = [e["id"] for e in self.get("/api/trash")["eintraege"]]
        self.cookie = self.anna
        seen = self.get("/api/trash")
        self.assertEqual((seen["eintraege"], [e["freigabe"] for e in seen["netz"]]), ([], ["Fotos"]))
        for ident in foreign:
            self.post("/api/trash/restore", {"id": ident}, 404)
        for share in ("Doku", "Privat"):
            self.post("/api/trash/net-restore", {"freigabe": share, "pfad": "netz-" + share}, 404)
        self.post("/api/trash/net-restore", {"freigabe": "Fotos", "pfad": "netz-Fotos"})
        self.post("/api/trash/empty", {}, 403)

    def test_changes_apply_at_once(self):
        self.cookie = self.admin
        self.post("/api/shares/rights", {"freigabe": "Fotos", "benutzer": "anna", "recht": ""})
        self.cookie = self.anna
        self.get("/api/files?pfad=Fotos", 404)
        self.cookie = self.admin
        self.post("/api/users/update", {"name": "anna", "aktiv": False})
        self.cookie = self.anna
        self.get("/api/home", 401)
        self.signin("anna", PW, 401)

    def test_own_password(self):
        self.post("/api/password", {"alt": "falsch-falsch", "neu": PW + "2"}, 403)
        self.post("/api/password", {"alt": PW, "neu": "kurz"}, 400)
        self.post("/api/password", {"alt": PW, "neu": PW + "2"})
        self.get("/api/home", 401)
        self.signin("anna", PW + "2")
        self.signin("ANNA ", PW + "2")
        self.signin("", PASSWORD)                    # Hauptadministrator unverändert

    def test_admin_rules(self):
        self.cookie = self.admin
        self.post("/api/users/add", {"name": "chef", "passwort": PW, "rolle": "admin"}, 403)
        self.post("/api/users/add", {"name": "chef", "passwort": PW, "rolle": "admin", "bestaetigung": "falsch"}, 403)
        self.post("/api/users/update", {"name": "anna", "rolle": "admin"}, 403)
        self.post("/api/users/add", {"name": "chef", "passwort": PW, "rolle": "admin", "bestaetigung": PASSWORD})
        for path in ("/api/users/update", "/api/users/remove"):
            self.post(path, {"name": "basalt", "aktiv": False}, 403)
        self.signin("chef", PW)
        self.get("/api/status")
        for path in ("/api/users/update", "/api/users/remove"):
            self.post(path, {"name": "basalt", "aktiv": False}, 403)
            self.post(path, {"name": "chef", "aktiv": False}, 403)
        self.post("/api/users/password", {"name": "basalt", "passwort": PW, "bestaetigung": PW}, 403)
        self.post("/api/shares/rights", {"freigabe": "Fotos", "benutzer": "basalt", "recht": "lesen"}, 404)
        self.post("/api/users/password", {"name": "anna", "passwort": PW + "9"})
        self.post("/api/users/remove", {"name": "anna"})
        self.assertNotIn("anna", json.dumps(self.server.app.shares.load()))
        self.post("/api/users/add", {"name": "anna", "passwort": PW, "rolle": "benutzer"})
        self.signin("anna", PW)
        self.assertEqual(self.get("/api/home")["freigaben"], [])


class Profil046(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        auth.set_password(os.path.join(self.cfg["state_dir"], "auth.json"), PASSWORD)
        self.users = Users(self.cfg["state_dir"], self.cfg["run_dir"], lambda: None, taken=lambda n: False)
        self.users.add("anna", PW, "benutzer")

    def test_neues_konto_hat_erstellt_und_leeres_profil(self):
        p = self.users.profile("anna")
        self.assertTrue(p["erstellt"]); self.assertEqual((p["anzeige"], p["notiz"], p["ablauf"]), ("", "", ""))

    def test_profil_setzen_und_loeschen(self):
        self.users.set_profile("anna", " Anna M. ", "Büro", "2099-01-31")
        p = self.users.profile("anna")
        self.assertEqual((p["anzeige"], p["notiz"], p["ablauf"]), ("Anna M.", "Büro", "2099-01-31"))
        self.users.set_profile("anna", "", "", "")
        self.assertEqual(self.users.profile("anna")["ablauf"], "")

    def test_ungueltige_werte(self):
        for kw in ({"expiry": "morgen"}, {"expiry": "2027-13-40"}, {"display": "x" * 61}, {"note": "x" * 301}):
            with self.assertRaises(FileError): self.users.set_profile("anna", **kw)
        with self.assertRaises(FileError): self.users.set_profile("basalt", "x")
        with self.assertRaises(FileError): self.users.set_profile("nobody", "x")

    def test_abgelaufen_sperrt_anmeldung(self):
        self.users.set_profile("anna", expiry="2000-01-01")
        self.assertTrue(self.users.expired("anna")); self.assertFalse(self.users.get("anna")["aktiv"])
        self.users.set_profile("anna", expiry="2099-01-01")
        self.assertTrue(self.users.get("anna")["aktiv"])

    def test_letzte_anmeldung_und_loeschen(self):
        self.users.touch("anna", 1000); self.assertEqual(self.users.profile("anna")["zuletzt"], 1000)
        self.users.touch("anna", 1030); self.assertEqual(self.users.profile("anna")["zuletzt"], 1000)
        self.users.touch("anna", 1100); self.assertEqual(self.users.profile("anna")["zuletzt"], 1100)
        self.users.remove("anna"); self.users.add("anna", PW, "benutzer")
        self.assertIsNone(self.users.profile("anna")["zuletzt"])

    def test_listing_hat_profil(self):
        row = [r for r in self.users.listing() if r["name"] == "anna"][0]
        self.assertIn("anzeige", row); self.assertFalse(row["abgelaufen"])


class Gruppen047(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        auth.set_password(os.path.join(self.cfg["state_dir"], "auth.json"), PASSWORD)
        self.users = Users(self.cfg["state_dir"], self.cfg["run_dir"], lambda: None, taken=lambda n: False)
        self.users.add("anna", PW, "benutzer"); self.users.add("ben", PW, "benutzer")

    def test_effective_nimmt_hoechstes(self):
        self.users.add_group("team"); self.users.add_group("gaeste")
        self.users.set_groups("anna", ["team", "gaeste"])
        entry = self.users.get("anna")
        rights = {"@team": "lesen", "@gaeste": "schreiben"}
        self.assertEqual(Users.effective(rights, entry), "schreiben")
        self.assertEqual(Users.effective({"anna": "schreiben", "@team": "lesen"}, entry), "schreiben")
        self.assertEqual(Users.effective({"@x": "lesen"}, entry), "")
        self.assertEqual(Users.effective(rights, self.users.get("ben")), "")

    def test_gruppe_loeschen_entfernt_mitglieder(self):
        self.users.add_group("team"); self.users.set_groups("anna", ["team"])
        self.assertEqual(self.users.groups()[0]["mitglieder"], ["anna"])
        self.users.remove_group("team")
        self.assertEqual(self.users.get("anna")["gruppen"], []); self.assertEqual(self.users.groups(), [])
        with self.assertRaises(FileError): self.users.remove_group("team")
        with self.assertRaises(FileError): self.users.set_groups("anna", ["weg"])

    def test_passwortwechsel_flag(self):
        self.users.add("cem", PW, "benutzer", True)
        self.assertTrue(self.users.get("cem")["aendern"]); self.assertFalse(self.users.get("anna")["aendern"])
        self.users.set_password("cem", "neues-passwort-1")
        self.assertFalse(self.users.get("cem")["aendern"])
        self.users.set_password("cem", "neues-passwort-2", True); self.assertTrue(self.users.get("cem")["aendern"])
        self.users.set_must_change("cem", False); self.assertFalse(self.users.get("cem")["aendern"])

    def test_kontingent(self):
        self.users.set_quota("anna", 3); self.assertEqual(self.users.quota_bytes("anna"), 3 * 10 ** 9)
        self.users.set_quota("anna", 0); self.assertEqual(self.users.quota_bytes("anna"), 0)
        for bad in (-1, 10 ** 7, "5", True, 1.5):
            with self.assertRaises(FileError): self.users.set_quota("anna", bad)
        with self.assertRaises(FileError): self.users.set_quota("basalt", 1)

    def test_apply_nutzt_gruppenrechte(self):
        from basalt import apply
        self.users.add_group("team"); self.users.set_groups("anna", ["team"])
        share = {"name": "F", "rechte": {"@team": "schreiben", "ben": "lesen"}}
        rows = [dict(self.users.get(n), name=n) for n in ("anna", "ben")]
        valid, writers = apply.access_lists(share, rows)
        self.assertIn("anna", writers); self.assertNotIn("ben", writers); self.assertIn("ben", valid)
