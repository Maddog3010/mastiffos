import os
import time
import unittest

from tests.helpers import sandbox
from basalt.checks import VALID_DAYS, Checker, Stopped
from basalt.files import MARKER, FileError, Store

NIGHT = time.mktime((2026, 12, 1, 3, 0, 0, 0, 0, -1))


class CheckTest(unittest.TestCase):
    def setUp(self):
        _, self.cfg = sandbox(self)
        self.root = self.cfg["data_dir"]
        self.now = NIGHT
        self.checker = Checker(Store(self.root), self.cfg["state_dir"], clock=lambda: self.now)

    def path(self, rel):
        return os.path.join(self.root, rel)

    def write(self, rel, data=b"inhalt"):
        os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
        with open(self.path(rel), "wb") as handle:
            handle.write(data)

    def corrupt(self, rel):
        """Inhalt ändern, Größe und Datum behalten – wie ein defekter Datenträger."""
        info = os.stat(self.path(rel))
        with open(self.path(rel), "r+b") as handle:
            first = handle.read(1)
            handle.seek(0)
            handle.write(bytes([first[0] ^ 1]))
        os.utime(self.path(rel), ns=(info.st_atime_ns, info.st_mtime_ns))

    def check(self):
        self.checker.run(self.checker.request())
        return self.checker.overview()

    def test_green_only_after_a_comparison(self):
        self.assertEqual(self.checker.summary()["zustand"], "offen")
        self.write("Fotos/a.jpg")
        self.write("b.txt", b"zwei")
        first = self.check()
        self.assertEqual((first["zustand"], first["letzter"]["neu"], first["letzter"]["verglichen"]), ("erfasst", 2, 0))
        second = self.check()
        self.assertEqual((second["zustand"], second["letzter"]["verglichen"]), ("bewiesen", 2))
        self.assertEqual(second["gueltig_bis"], int(self.now) + VALID_DAYS * 86400)

    def test_proof_expires(self):
        self.write("a")
        self.check()
        self.check()
        self.now += VALID_DAYS * 86400 + 1
        self.assertEqual(self.checker.summary()["zustand"], "abgelaufen")

    def test_empty_folder_is_not_green(self):
        self.check()
        self.assertEqual(self.check()["zustand"], "offen")

    def test_silent_damage_is_found_and_stays_until_repaired(self):
        self.write("Fotos/a.jpg", b"original")
        self.write("b")
        self.check()
        self.corrupt("Fotos/a.jpg")
        for _ in range(2):
            result = self.check()
            self.assertEqual(result["zustand"], "gebrochen")
            self.assertEqual([(p["pfad"], p["art"]) for p in result["probleme"]], [("Fotos/a.jpg", "beschaedigt")])
        self.corrupt("Fotos/a.jpg")                       # zurückgekippt = wieder wie gemerkt
        self.assertEqual(self.check()["zustand"], "bewiesen")

    def test_damage_does_not_vanish_by_moving_or_deleting(self):
        self.write("a", b"original")
        self.write("b", b"zwei")
        self.check()
        self.corrupt("a")
        self.check()
        os.rename(self.path("a"), self.path("anders"))
        for _ in range(2):
            result = self.check()
            self.assertEqual((result["zustand"], result["probleme"][0]["pfad"]), ("gebrochen", "a"))
        self.write("a", b"original")                       # Kopie zurück an dieselbe Stelle
        self.assertEqual(self.check()["funde"], 0)

    def test_unusable_database_does_not_stop_the_service(self):
        os.unlink(self.checker.path)
        os.mkdir(self.checker.path)
        broken = Checker(Store(self.root), self.cfg["state_dir"])
        self.assertEqual(broken.summary()["zustand"], "stoerung")

    def test_restored_copy_with_new_date_clears_the_finding(self):
        self.write("a", b"original")
        self.check()
        self.corrupt("a")
        self.check()
        self.write("a", b"original")
        os.utime(self.path("a"), (self.now + 5, self.now + 5))
        result = self.check()
        self.assertEqual((result["funde"], result["letzter"]["verglichen"]), (0, 1))

    def test_normal_changes_are_no_alarm(self):
        for name in ("a", "b", "c", "d"):
            self.write(name, name.encode())
        self.check()
        self.write("a", b"bearbeitet und laenger")
        os.unlink(self.path("b"))
        os.rename(self.path("c"), self.path("umbenannt"))
        self.write("neu", b"neu")
        run = self.check()["letzter"]
        self.assertEqual([run[k] for k in ("verglichen", "geaendert", "neu", "entfernt", "funde")], [2, 1, 1, 1, 0])

    def test_mostly_changed_is_not_green(self):
        for name in "abc":
            self.write(name)
        self.check()
        for name in "ab":
            self.write(name, b"alles anders " + name.encode())
        self.assertEqual(self.check()["zustand"], "erfasst")

    def test_accept(self):
        self.write("a", b"original")
        self.check()
        self.corrupt("a")
        self.check()
        self.checker.accept("a")
        self.assertEqual(self.checker.summary()["funde"], 0)
        self.assertEqual(self.check()["letzter"]["neu"], 1)
        with self.assertRaises(FileError):
            self.checker.accept("a")

    @unittest.skipIf(os.geteuid() == 0, "root darf alles lesen")
    def test_unreadable_as_user(self):
        self.write("zu/a")
        self.check()
        os.chmod(self.path("zu"), 0)
        self.addCleanup(os.chmod, self.path("zu"), 0o770)
        self.assertEqual(self.check()["zustand"], "gebrochen")

    def test_read_error_and_unreadable_folder(self):
        self.write("a")
        self.write("ordner/b")
        self.check()
        real_open, real_scan = os.open, os.scandir

        def broken_open(path, *args, **kwargs):
            if str(path).endswith("/a"):
                raise OSError(5, "Lesefehler")
            return real_open(path, *args, **kwargs)

        def broken_scan(path="."):
            if str(path).endswith("ordner"):
                raise PermissionError(13, "zu")
            return real_scan(path)
        os.open, os.scandir = broken_open, broken_scan
        try:
            result = self.check()
        finally:
            os.open, os.scandir = real_open, real_scan
        self.assertEqual(sorted((p["pfad"], p["art"]) for p in result["probleme"]),
                         [("a", "unlesbar"), ("ordner", "ordner")])
        self.assertEqual(result["letzter"]["entfernt"], 0)
        healed = self.check()                              # beides wird wieder verglichen
        self.assertEqual((healed["funde"], healed["letzter"]["verglichen"]), (0, 2))

    def test_vanished_drive_aborts_without_conclusions(self):
        self.write("a")
        self.check()
        ident = self.checker.request()
        os.unlink(self.path(MARKER))
        self.checker.run(ident)
        result = self.checker.overview()
        self.assertEqual(result["verlauf"][0]["zustand"], "abgebrochen")
        self.assertEqual(result["funde"], 0)
        open(self.path(MARKER), "w").close()
        self.assertEqual(self.check()["letzter"]["verglichen"], 1)

    def test_interrupted_run_resumes_without_double_counting(self):
        for name in "abcd":
            self.write(name)
        self.check()
        ident = self.checker.request()
        original, seen = self.checker._fingerprint, []

        def power_cut(run, rel):
            if len(seen) == 2:
                raise KeyboardInterrupt
            seen.append(rel)
            return original(run, rel)
        self.checker._fingerprint = power_cut
        with self.assertRaises(KeyboardInterrupt):
            self.checker.run(ident)
        fresh = Checker(Store(self.root), self.cfg["state_dir"], clock=lambda: self.now)
        fresh.tick()
        run = fresh.overview()["letzter"]
        self.assertEqual((run["id"], run["verglichen"], run["fertig_dateien"], run["entfernt"]), (ident, 4, 4, 0))

    def test_cancel_and_double_start(self):
        self.write("a")
        ident = self.checker.request()
        with self.assertRaises(FileError):
            self.checker.request()
        self.checker.cancel()
        self.checker.run(ident)
        self.assertEqual(self.checker.overview()["verlauf"][0]["zustand"], "abgebrochen")
        self.assertIsNone(self.checker.summary()["letzter"])

    def test_cancel_while_reading(self):
        self.write("a")
        ident = self.checker.request()
        original = self.checker._fingerprint

        def cancel_then_read(run, rel):
            self.checker.cancel()
            return original(run, rel)
        self.checker._fingerprint = cancel_then_read
        self.checker.run(ident)
        self.assertEqual(self.checker.overview()["verlauf"][0]["zustand"], "abgebrochen")
        with self.assertRaises(Stopped):
            self.checker._check_stop(ident)

    def test_file_changing_while_read_is_skipped(self):
        self.write("a", b"x" * 10)
        self.check()
        original = self.checker._check_stop
        calls = []

        def grow(ident):
            calls.append(1)
            if len(calls) == 3:
                with open(self.path("a"), "ab") as handle:
                    handle.write(b"mehr")
            original(ident)
        self.checker._check_stop = grow
        run = self.check()["letzter"]
        self.assertEqual((run["uebersprungen"], run["funde"]), (1, 0))

    def test_hidden_links_and_trash_are_ignored(self):
        self.write("a")
        self.write(".papierkorb/x/inhalt")
        os.symlink("/etc/hostname", self.path("link"))
        self.assertEqual(self.check()["letzter"]["dateien"], 1)

    def test_schedule(self):
        self.write("a")
        self.assertTrue(self.checker.due())
        self.now += 12 * 3600                               # nachmittags
        self.assertFalse(self.checker.due())
        self.now = NIGHT
        self.checker.tick()
        self.now += 86400
        self.assertFalse(self.checker.due())
        self.now = NIGHT + 7 * 86400
        self.assertTrue(self.checker.due())
        self.checker.set_interval(0)
        self.assertFalse(self.checker.due())
        for wrong in (1, "7", True, None):
            with self.assertRaises(FileError):
                self.checker.set_interval(wrong)

    def test_broken_database_starts_over(self):
        self.write("a")
        self.check()
        self.check()
        for suffix in ("-wal", "-shm"):
            if os.path.exists(self.checker.path + suffix):
                os.unlink(self.checker.path + suffix)
        with open(self.checker.path, "wb") as handle:
            handle.write(b"kaputt" * 1000)
        fresh = Checker(Store(self.root), self.cfg["state_dir"])
        self.assertEqual(fresh.summary()["zustand"], "offen")

    def test_never_writes_into_the_data_folder(self):
        self.write("a")
        before = {n: os.stat(self.path(n)).st_mtime_ns for n in os.listdir(self.root)}
        self.check()
        self.check()
        self.assertEqual({n: os.stat(self.path(n)).st_mtime_ns for n in os.listdir(self.root)}, before)


if __name__ == "__main__":
    unittest.main()
