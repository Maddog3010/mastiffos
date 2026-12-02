import io
import json
import os
import subprocess
import unittest

from .helpers import PASSWORD, sandbox
from basalt import apply, auth, system
from basalt.files import FileError, Store
from basalt.shares import Shares, sanitize, valid_name


class FileTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.root = self.cfg["data_dir"]
        self.store = Store(self.root)
        self.store.mkdir("", "Fotos")

    def put(self, folder, name, data=b"abc"):
        return self.store.save_upload(folder, name, io.BytesIO(data), len(data))

    def test_no_escape(self):
        outside = os.path.join(self.base, "geheim")
        open(outside, "w").close()
        os.symlink(self.base, os.path.join(self.root, "raus"))
        for bad in ("..", "../geheim", "Fotos/../../geheim", "raus", "raus/geheim", ".papierkorb",
                    ".basalt-daten", "a\0b", "Fotos/."):
            with self.assertRaises(FileError, msg=bad):
                self.store.resolve(bad)
        self.assertEqual([e["name"] for e in self.store.listdir("")], ["Fotos"])
        self.assertTrue(self.store.resolve("/Fotos").startswith(self.root + "/"))

    def test_bad_names(self):
        for bad in ("", ".", "..", ".x", "a/b", "a\\b", "x ", "a\nb", "x" * 300):
            with self.assertRaises(FileError, msg=repr(bad)):
                self.store.mkdir("Fotos", bad)
        self.assertNotIn("/", self.put("Fotos", "../../x.txt"))
        self.assertLessEqual(len(self.put("Fotos", "ü" * 300 + ".jpg").encode()), 240)

    def test_upload_never_overwrites_and_cleans_up(self):
        self.assertEqual(self.put("Fotos", "a.txt", b"eins"), "a.txt")
        self.assertEqual(self.put("Fotos", "a.txt", b"zwei"), "a (2).txt")
        with open(self.store.resolve("Fotos/a.txt"), "rb") as handle:
            self.assertEqual(handle.read(), b"eins")
        with self.assertRaises(FileError):
            self.store.save_upload("Fotos", "halb.bin", io.BytesIO(b"x"), 10)
        with self.assertRaises(FileError):
            self.store.save_upload("Fotos", "riesig.bin", io.BytesIO(), 10 ** 18)
        self.assertEqual(sorted(os.listdir(os.path.join(self.root, "Fotos"))), ["a (2).txt", "a.txt"])

    def test_trash(self):
        self.put("Fotos", "a.txt")
        self.store.trash("Fotos/a.txt")
        self.assertEqual(self.store.listdir("Fotos"), [])
        entry = self.store.trash_list()[0]
        self.put("Fotos", "a.txt", b"neu")
        self.assertEqual(self.store.restore(entry["id"]), "Fotos/a (2).txt")
        self.store.trash("Fotos/a.txt")
        self.store.empty_trash()
        self.assertEqual(self.store.trash_list(), [])
        with self.assertRaises(FileError):
            self.store.trash("")

    def test_restore_blocked_by_file(self):
        self.store.mkdir("Fotos", "alt")
        self.put("Fotos/alt", "a.txt")
        self.store.trash("Fotos/alt/a.txt")
        self.store.trash("Fotos/alt")
        self.put("Fotos", "alt")
        inner = next(e for e in self.store.trash_list() if e["pfad"].endswith("a.txt"))
        with self.assertRaises(FileError):
            self.store.restore(inner["id"])

    def test_missing_disk_writes_nothing(self):
        os.unlink(os.path.join(self.root, ".basalt-daten"))
        for action in (lambda: self.put("Fotos", "a"), lambda: self.store.mkdir("", "Neu"),
                       self.store.trash_list):
            with self.assertRaises(FileError):
                action()
        self.assertFalse(os.path.exists(os.path.join(self.root, ".papierkorb")))
        self.assertEqual(self.store.scan()["ordner"], {})

    def test_search_and_scan(self):
        self.put("Fotos", "Urlaub.jpg", b"12345")
        hits, more = self.store.search("urlaub")
        self.assertEqual((hits[0]["pfad"], more), ("Fotos/Urlaub.jpg", False))
        self.assertEqual(self.store.scan()["ordner"], {"Fotos": 5})


class AuthTests(unittest.TestCase):
    def test_login_lock_and_password_change(self):
        base, cfg = sandbox(self)
        path = os.path.join(cfg["state_dir"], "auth.json")
        with self.assertRaises(ValueError):
            auth.set_password(path, "kurz")
        auth.set_password(path, PASSWORD)
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
        now = [1000.0]
        service = auth.Auth(path, clock=lambda: now[0])
        token = service.login("a", PASSWORD)
        self.assertTrue(service.check(token))
        self.assertFalse(service.check("x"))
        for _ in range(auth.MAX_FAILS):
            self.assertIsNone(service.login("b", "falsch"))
        self.assertIsNone(service.login("b", PASSWORD))
        self.assertGreater(service.locked_for("b"), 0)
        now[0] += auth.LOCK_SECONDS + 1
        self.assertTrue(service.login("b", PASSWORD))
        auth.set_password(path, PASSWORD + "2")
        self.assertFalse(service.check(token))
        token = service.login("a", PASSWORD + "2")
        now[0] += auth.SESSION_SECONDS + 1
        self.assertFalse(service.check(token))


class ShareTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.store = Store(self.cfg["data_dir"])
        self.shares = Shares(self.store, self.cfg["state_dir"], self.cfg["status_dir"])
        self.calls = []

    def command(self, args, **kwargs):
        self.calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    def test_names(self):
        for bad in ("global", "Homes", "a]", "a\n[x]", "..", "a/b", " a", "a ", "x" * 41, 5, ""):
            self.assertFalse(valid_name(bad), repr(bad))
        self.assertTrue(valid_name("Küche 2"))
        cleaned = sanitize({"rev": 1, "freigaben": [{"name": "ok", "path": "/etc", "aktiv": "ja"},
                                                   {"name": "a\npath=/"}, 7]})
        self.assertEqual(cleaned["freigaben"], [{"name": "ok", "aktiv": False, "nur_lesen": False, "zeitmaschine": False, "tm_gb": 0, "grenze_gb": 0, "nfs": [], "nfs_schreiben": False, "rechte": {}}])

    def test_apply(self):
        self.shares.add("Fotos")
        self.shares.add("Alt")
        self.shares.update("Alt", active=False)
        status = apply.run(self.cfg, command=self.command)
        self.assertIsNone(status["fehler"])
        with open(self.cfg["smb_conf"], encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("[Fotos]", text)
        self.assertNotIn("[Alt]", text)
        self.assertIn("guest ok = no", text)
        order = [c[0] for c in self.calls]
        self.assertLess(order.index("testparm"), order.index("smbcontrol"))
        self.assertIn(["smbcontrol", "smbd", "close-share", "Alt"], self.calls)
        self.assertTrue(self.shares.overview()["uebernommen"])
        self.assertTrue(self.shares.protects("Fotos/"))
        self.assertIsNone(self.shares.protects("Fotos/x"))

    def test_removed_share_is_disconnected(self):
        self.shares.add("Fotos")
        apply.run(self.cfg, command=self.command)
        self.shares.remove("Fotos")
        self.calls.clear()
        apply.run(self.cfg, command=self.command)
        self.assertIn(["smbcontrol", "smbd", "close-share", "Fotos"], self.calls)

    def test_apply_keeps_old_config_on_error(self):
        with open(self.cfg["smb_conf"], "w") as handle:
            handle.write("alt")
        self.shares.add("Fotos")

        def broken(args, **kwargs):
            raise OSError("testparm fehlt")

        self.assertIsNotNone(apply.run(self.cfg, command=broken)["fehler"])
        with open(self.cfg["smb_conf"]) as handle:
            self.assertEqual(handle.read(), "alt")

    def test_apply_ignores_links(self):
        self.shares.add("Fotos")
        os.rmdir(os.path.join(self.cfg["data_dir"], "Fotos"))
        os.symlink("/etc", os.path.join(self.cfg["data_dir"], "Fotos"))
        self.assertIn("Fotos", apply.run(self.cfg, command=self.command)["probleme"])
        os.unlink(self.shares.file)
        os.symlink("/etc/hostname", self.shares.file)
        self.assertIsNotNone(apply.run(self.cfg, command=self.command)["fehler"])

    def test_missing_disk(self):
        self.shares.add("Fotos")
        os.unlink(os.path.join(self.cfg["data_dir"], ".basalt-daten"))
        status = apply.run(self.cfg, command=self.command)
        self.assertEqual(status["probleme"]["Fotos"], "Datenträger nicht verfügbar")


class SystemTests(unittest.TestCase):
    def test_power_flags(self):
        flags = system.power_flags("throttled=0x50000\n")
        self.assertEqual((flags["unterspannung_jetzt"], flags["unterspannung_frueher"]), (False, True))
        self.assertIsNone(system.power_flags("unsinn"))
