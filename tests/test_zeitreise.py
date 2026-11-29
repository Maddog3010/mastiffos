import json
import os
import stat
import time
import unittest
from unittest import mock

from basalt import schnappschuss as snap
from basalt.files import FileError, Store
from basalt.zeitreise import Zeitreise
from .helpers import sandbox

T0 = 1_700_000_000


def write(path, text, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class SnapshotBase(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.share = os.path.join(self.cfg["data_dir"], "Familie")
        write(os.path.join(self.share, "a.txt"), "eins", T0)
        write(os.path.join(self.share, "Urlaub", "b.txt"), "zwei", T0)
        write(os.path.join(self.share, ".versteckt", "x.txt"), "geheim", T0)
        os.symlink("/etc/passwd", os.path.join(self.share, "link"))
        self.root = snap.snapshot_root(self.cfg)

    def point(self, name):
        return os.path.join(self.root, "Familie", name)


class EngineTests(SnapshotBase):
    def test_name_roundtrip(self):
        self.assertEqual(snap.parse_name(snap.make_name(T0)), T0)
        self.assertIsNone(snap.parse_name("../x"))
        self.assertIsNone(snap.parse_name("20261329-250000"))

    def test_first_snapshot_copies_only_visible_regular_files(self):
        self.assertEqual(snap.create(self.cfg, "Familie", T0), "neu")
        name = snap.make_name(T0)
        self.assertEqual(read(os.path.join(self.point(name), "a.txt")), "eins")
        self.assertEqual(read(os.path.join(self.point(name), "Urlaub", "b.txt")), "zwei")
        self.assertFalse(os.path.exists(os.path.join(self.point(name), ".versteckt")))
        self.assertFalse(os.path.lexists(os.path.join(self.point(name), "link")))
        mode = os.stat(os.path.join(self.point(name), "a.txt")).st_mode
        self.assertEqual(stat.S_IMODE(mode), 0o444)
        meta = json.loads(read(self.point(name) + ".json"))
        self.assertEqual((meta["dateien"], meta["bytes"]), (2, 8))

    def test_unchanged_share_makes_no_new_snapshot(self):
        snap.create(self.cfg, "Familie", T0)
        self.assertEqual(snap.create(self.cfg, "Familie", T0 + 3600), "unveraendert")
        self.assertEqual(len(snap.listing(os.path.join(self.root, "Familie"))), 1)

    def test_unchanged_files_are_hard_links_and_changes_are_kept_apart(self):
        snap.create(self.cfg, "Familie", T0)
        write(os.path.join(self.share, "a.txt"), "EINS-NEU", T0 + 100)
        os.unlink(os.path.join(self.share, "Urlaub", "b.txt"))
        write(os.path.join(self.share, "neu.txt"), "drei", T0 + 100)
        self.assertEqual(snap.create(self.cfg, "Familie", T0 + 7200), "neu")
        old, new = self.point(snap.make_name(T0)), self.point(snap.make_name(T0 + 7200))
        self.assertEqual(read(os.path.join(old, "a.txt")), "eins")
        self.assertEqual(read(os.path.join(new, "a.txt")), "EINS-NEU")
        self.assertTrue(os.path.exists(os.path.join(old, "Urlaub", "b.txt")))      # gelöscht, aber in alt noch da
        self.assertFalse(os.path.exists(os.path.join(new, "Urlaub", "b.txt")))
        write(os.path.join(self.share, "c.txt"), "vier", T0 + 200)
        snap.create(self.cfg, "Familie", T0 + 9000)
        newer = self.point(snap.make_name(T0 + 9000))
        self.assertEqual(os.stat(os.path.join(new, "a.txt")).st_ino, os.stat(os.path.join(newer, "a.txt")).st_ino)

    def test_snapshot_is_not_changed_by_later_edits_in_place(self):
        snap.create(self.cfg, "Familie", T0)
        with open(os.path.join(self.share, "a.txt"), "w") as handle:       # wie Samba: dieselbe Datei, neuer Inhalt
            handle.write("verschluesselt")
        self.assertEqual(read(os.path.join(self.point(snap.make_name(T0)), "a.txt")), "eins")

    def test_missing_share_and_bad_names_are_refused(self):
        for name in ("Gibt-es-nicht", "../x", ".zeitreise", "a/b", ""):
            with self.assertRaises(snap.SnapshotError):
                snap.create(self.cfg, name, T0)

    def test_share_symlink_is_not_followed(self):
        os.symlink("/etc", os.path.join(self.cfg["data_dir"], "Falle"))
        with self.assertRaises(snap.SnapshotError):
            snap.create(self.cfg, "Falle", T0)

    def test_too_little_space_stops_before_copying(self):
        real = os.statvfs(self.cfg["data_dir"])
        fake = mock.Mock(f_bavail=10, f_frsize=real.f_frsize)
        with mock.patch("basalt.schnappschuss.os.statvfs", return_value=fake):
            with self.assertRaises(snap.SnapshotError):
                snap.create(self.cfg, "Familie", T0)
        self.assertEqual(snap.listing(os.path.join(self.root, "Familie")), [])
        self.assertEqual([n for n in os.listdir(os.path.join(self.root, "Familie")) if n.startswith(".neu")], [])

    def test_failed_run_leaves_no_half_snapshot(self):
        with mock.patch("basalt.schnappschuss.shutil.copyfileobj", side_effect=OSError("voll")):
            with self.assertRaises(OSError):
                snap.create(self.cfg, "Familie", T0)
        parent = os.path.join(self.root, "Familie")
        self.assertEqual(snap.listing(parent), [])
        self.assertEqual([n for n in os.listdir(parent) if n.startswith(".neu")], [])


class RetentionTests(unittest.TestCase):
    KEEP = {"stuendlich": 24, "taeglich": 14, "woechentlich": 8}

    def test_keeps_newest_per_bucket_and_drops_old(self):
        now = 1_700_000_000
        times = [now - i * 600 for i in range(0, 6 * 24 * 40)]            # alle 10 Minuten, 40 Tage
        kept = snap.behalten(times, now, self.KEEP)
        self.assertIn(max(times), kept)
        self.assertLess(len(kept), 24 + 14 + 8 + 3)
        self.assertGreater(len(kept), 24)
        self.assertNotIn(min(times), kept)

    def test_single_snapshot_is_always_kept(self):
        self.assertEqual(snap.behalten([5], 10 ** 9, self.KEEP), {5})

    def test_zero_everything_keeps_only_newest(self):
        keep = {"stuendlich": 0, "taeglich": 0, "woechentlich": 0}
        self.assertEqual(snap.behalten([1, 2, 3], 1000, keep), {3})

    def test_prune_removes_folder_and_meta(self):
        base, cfg = sandbox(self)
        parent = os.path.join(snap.snapshot_root(cfg), "F")
        now = 1_700_000_000
        for age_days in (0, 100, 200):
            name = snap.make_name(now - age_days * 86400)
            os.makedirs(os.path.join(parent, name))
            write(os.path.join(parent, name + ".json"), "{}")
        removed = snap.prune(parent, now, {"stuendlich": 24, "taeglich": 14, "woechentlich": 8})
        self.assertEqual(removed, 2)
        self.assertEqual(len(snap.listing(parent)), 1)
        self.assertEqual(len([n for n in os.listdir(parent) if n.endswith(".json")]), 1)


class RunTests(SnapshotBase):
    def settings(self, **kw):
        data = {"aktiv": True, "freigaben": ["Familie"]}
        data.update(kw)
        with open(os.path.join(self.cfg["state_dir"], "zeitreise.json"), "w") as handle:
            json.dump(data, handle)

    def test_inactive_does_nothing(self):
        self.settings(aktiv=False)
        snap.run(self.cfg, lambda: T0)
        self.assertEqual(snap.listing(os.path.join(self.root, "Familie")), [])

    def test_active_creates_snapshot_and_writes_status(self):
        self.settings()
        message = snap.run(self.cfg, lambda: T0)
        self.assertIn("1 Freigabe", message)
        status = json.loads(read(os.path.join(self.cfg["status_dir"], "zeitreise.json")))
        self.assertEqual(status["ergebnisse"]["Familie"]["zustand"], "neu")

    def test_bad_settings_are_ignored(self):
        self.settings(freigaben=["../etc", ".zeitreise", 5, "Familie"], aufbewahrung={"stuendlich": -4, "taeglich": "x"})
        cfg = snap.read_settings(self.cfg["state_dir"])
        self.assertEqual(cfg["freigaben"], ["Familie"])
        self.assertEqual(cfg["aufbewahrung"], snap.KEEP_DEFAULT)

    def test_error_in_one_share_does_not_stop_the_others(self):
        write(os.path.join(self.cfg["data_dir"], "Zweite", "z.txt"), "z", T0)
        self.settings(freigaben=["Gibt-es-nicht", "Zweite"])
        snap.run(self.cfg, lambda: T0)
        status = json.loads(read(os.path.join(self.cfg["status_dir"], "zeitreise.json")))
        self.assertEqual(status["ergebnisse"]["Gibt-es-nicht"]["zustand"], "fehler")
        self.assertEqual(status["ergebnisse"]["Zweite"]["zustand"], "neu")

    def test_missing_disk_marker_stops_everything(self):
        os.unlink(os.path.join(self.cfg["data_dir"], ".basalt-daten"))
        self.settings()
        self.assertIn("nicht verfügbar", snap.run(self.cfg, lambda: T0))


class ServiceTests(SnapshotBase):
    def setUp(self):
        super().setUp()
        self.store = Store(self.cfg["data_dir"])
        self.zr = Zeitreise(self.cfg, self.store)
        snap.create(self.cfg, "Familie", T0)
        self.point_id = snap.make_name(T0)

    def test_points_and_browse_mark_changes(self):
        write(os.path.join(self.share, "a.txt"), "ganz anders und laenger", T0 + 50)
        os.unlink(os.path.join(self.share, "Urlaub", "b.txt"))
        points = self.zr.points("Familie")
        self.assertEqual(points[0]["id"], self.point_id)
        self.assertEqual(points[0]["dateien"], 2)
        top = {e["name"]: e["status"] for e in self.zr.browse("Familie", self.point_id, "")["eintraege"]}
        self.assertEqual(top, {"Urlaub": "gleich", "a.txt": "geaendert"})
        inner = {e["name"]: e["status"] for e in self.zr.browse("Familie", self.point_id, "Urlaub")["eintraege"]}
        self.assertEqual(inner, {"b.txt": "geloescht"})
        diff = self.zr.differences("Familie", self.point_id)
        self.assertEqual((diff["geloescht"], diff["geaendert"]), (1, 1))

    def test_restore_deleted_file_and_folder(self):
        os.unlink(os.path.join(self.share, "a.txt"))
        import shutil
        shutil.rmtree(os.path.join(self.share, "Urlaub"))
        result = self.zr.restore("Familie", self.point_id, "a.txt")
        self.assertEqual(result["dateien"], 1)
        self.assertEqual(read(os.path.join(self.share, "a.txt")), "eins")
        self.assertEqual(os.stat(os.path.join(self.share, "a.txt")).st_mtime, T0)
        result = self.zr.restore("Familie", self.point_id, "Urlaub")
        self.assertEqual(read(os.path.join(self.share, "Urlaub", "b.txt")), "zwei")
        self.assertEqual(result["dateien"], 1)
        # das Ergebnis ist normal veränderbar (nicht schreibgeschützt wie im Schnappschuss)
        self.assertTrue(os.access(os.path.join(self.share, "a.txt"), os.W_OK))

    def test_restore_never_overwrites(self):
        write(os.path.join(self.share, "a.txt"), "neuer Stand")
        result = self.zr.restore("Familie", self.point_id, "a.txt")
        self.assertEqual(result["kopien"], 1)
        self.assertEqual(read(os.path.join(self.share, "a.txt")), "neuer Stand")
        copies = [n for n in os.listdir(self.share) if n.startswith("a (Zeitreise")]
        self.assertEqual(len(copies), 1)
        self.assertEqual(read(os.path.join(self.share, copies[0])), "eins")
        again = self.zr.restore("Familie", self.point_id, "a.txt")
        self.assertEqual(len([n for n in os.listdir(self.share) if n.startswith("a (Zeitreise")]), 2)
        self.assertEqual(again["kopien"], 1)

    def test_identical_file_is_skipped(self):
        result = self.zr.restore("Familie", self.point_id, "a.txt")
        self.assertEqual((result["dateien"], result["gleich"]), (0, 1))

    def test_traversal_and_hidden_paths_are_refused(self):
        for rel in ("../a.txt", ".versteckt/x.txt", "Urlaub/../../a.txt", "a.txt\0"):
            with self.assertRaises(FileError):
                self.zr.browse("Familie", self.point_id, rel)
        for point in ("../Familie", "20260101-000000", ""):
            with self.assertRaises(FileError):
                self.zr.browse("Familie", point, "")
        for share in ("../Familie", ".zeitreise", "Gibt-es-nicht", ""):
            with self.assertRaises(FileError):
                self.zr.points(share)
        with self.assertRaises(FileError):
            self.zr.restore("Familie", self.point_id, "")

    def test_restore_creates_missing_parent_folders(self):
        import shutil
        shutil.rmtree(os.path.join(self.share, "Urlaub"))
        self.zr.restore("Familie", self.point_id, "Urlaub/b.txt")
        self.assertTrue(os.path.isfile(os.path.join(self.share, "Urlaub", "b.txt")))

    def test_restore_checks_free_space(self):
        os.unlink(os.path.join(self.share, "a.txt"))
        with mock.patch.object(Store, "free_bytes", return_value=0):
            with self.assertRaises(FileError) as caught:
                self.zr.restore("Familie", self.point_id, "a.txt")
        self.assertEqual(caught.exception.status, 507)
        self.assertFalse(os.path.exists(os.path.join(self.share, "a.txt")))

    def test_settings_roundtrip_and_validation(self):
        self.zr.save_settings({"aktiv": True, "freigaben": ["Familie"], "aufbewahrung": {"taeglich": 30}})
        current = self.zr.settings()
        self.assertTrue(current["aktiv"])
        self.assertEqual(current["aufbewahrung"]["taeglich"], 30)
        for bad in ({"freigaben": ["../x"]}, {"aktiv": "ja"}, {"aufbewahrung": {"taeglich": 9999}},
                    {"freigaben": []}):
            with self.assertRaises(FileError):
                self.zr.save_settings(bad)
        self.assertEqual(self.zr.settings()["freigaben"], ["Familie"])

    def test_overview_reports_state(self):
        data = self.zr.overview()
        row = [r for r in data["freigaben"] if r["name"] == "Familie"][0]
        self.assertEqual(row["anzahl"], 1)
        self.assertFalse(row["an"])
        self.assertGreater(data["platz_bytes"], 0)

    def test_request_now_writes_fixed_word(self):
        self.zr.request_now()
        self.assertEqual(read(os.path.join(self.cfg["state_dir"], "zeitreise-auftrag", "aktion")), "jetzt\n")


if __name__ == "__main__":
    unittest.main()
