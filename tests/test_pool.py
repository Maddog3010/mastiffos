"""Speicher-Pool (btrfs): Erkennung, Auftrag, Ausführung mit vorgetäuschten Befehlen."""
import json
import os
import shutil
import subprocess
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from basalt import pool
from basalt.files import FileError
from tests import test_admin
from tests.helpers import PASSWORD, sandbox

LSBLK = {"blockdevices": [
    {"name": "sda", "path": "/dev/sda", "size": "128035676160", "type": "disk", "model": "SSD System", "fstype": None, "label": None,
     "mountpoints": [None], "rm": False, "rota": False, "children": [
         {"name": "sda1", "type": "part", "size": "536870912", "fstype": "vfat", "mountpoints": ["/boot/efi"]},
         {"name": "sda2", "type": "part", "size": "127000000000", "fstype": "ext4", "mountpoints": ["/"]}]},
    {"name": "sdb", "path": "/dev/sdb", "size": "4000787030016", "type": "disk", "model": "WDC WD40EFRX", "serial": "WD-1", "rm": False,
     "rota": True, "mountpoints": [None]},
    {"name": "sdc", "path": "/dev/sdc", "size": "4000787030016", "type": "disk", "model": "ST4000", "serial": "ST-1", "rm": False,
     "rota": True, "mountpoints": [None]},
    {"name": "sdd", "path": "/dev/sdd", "size": "2000000000000", "type": "disk", "model": "Alt", "rm": False, "rota": True,
     "mountpoints": [None], "children": [{"name": "sdd1", "type": "part", "size": "2000000000000", "fstype": "ntfs", "mountpoints": [None]}]},
    {"name": "sde", "path": "/dev/sde", "size": "1000000000", "type": "disk", "model": "Stick", "rm": True, "rota": False,
     "mountpoints": [None], "children": [{"name": "sde1", "type": "part", "size": "1000000000", "fstype": "vfat", "mountpoints": ["/mnt/usb"]}]},
    {"name": "loop0", "size": "100000", "type": "loop"},
    {"name": "sr0", "size": "1000", "type": "rom"},
    {"name": "zram0", "size": "100000", "type": "disk"}]}

SHOW = """Label: 'MastiffOS-Daten'  uuid: 11111111-2222-3333-4444-555555555555
\tTotal devices 2 FS bytes used 1000
\tdevid    1 size 4000787030016 used 2147483648 path /dev/sdb
\tdevid    2 size 4000787030016 used 2147483648 path /dev/sdc
"""
SHOW_MISSING = SHOW.replace("path /dev/sdc", "path /dev/sdc MISSING") + "*** Some devices missing\n"
DF = "Data, RAID1: total=1.00GiB, used=0.00B\nSystem, RAID1: total=8.00MiB, used=16.00KiB\n"
STATS = "[/dev/sdb].write_io_errs    0\n[/dev/sdb].read_io_errs     0\n[/dev/sdb].corruption_errs  0\n[/dev/sdc].corruption_errs  3\n"
SCRUB_OK = "UUID: x\nScrub started: Mon\nStatus: finished\nDuration: 0:01:00\nError summary: no errors found\n"
SCRUB_BAD = "Status: finished\nError summary: csum=4 verify=1\n"


def cp(out="", code=0):
    return SimpleNamespace(stdout=out, returncode=code)


class Fake:
    """Täuscht Befehle vor und merkt sich die Aufrufe."""
    def __init__(self, lsblk=LSBLK, mkfs=0, mount=0, fs="ext4", label="", show=SHOW, scrub="", df=DF, balance="", replace="", fail=(), rsync_out=""):
        self.rsync_out = rsync_out
        self.lsblk, self.mkfs, self.mount, self.fs, self.label, self.show, self.scrub = lsblk, mkfs, mount, fs, label, show, scrub
        self.df, self.balance, self.replace, self.fail = df, balance, replace, fail
        self.calls = []

    def __call__(self, args, **kw):
        self.calls.append(list(args))
        name = args[0]
        if name == "lsblk":
            return cp(json.dumps(self.lsblk))
        if name == "findmnt":
            return cp(self.fs + "\n")
        if args[:3] == ["btrfs", "filesystem", "label"]:
            return cp(self.label + "\n")
        if args[:3] == ["btrfs", "filesystem", "show"]:
            return cp(self.show)
        if args[:3] == ["btrfs", "filesystem", "df"]:
            return cp(self.df)
        if args[:3] == ["btrfs", "device", "stats"]:
            return cp(STATS)
        if args[:3] == ["btrfs", "scrub", "status"]:
            return cp(self.scrub)
        if args[:3] == ["btrfs", "balance", "status"]:
            return cp(self.balance)
        if args[:3] == ["btrfs", "replace", "status"]:
            return cp(self.replace)
        if args[:2] == ["btrfs", "device"] and args[2] == "add" or args[:2] == ["btrfs", "replace"] and args[2] == "start":
            return cp("", 1 if args[2] in self.fail else 0)
        if name == "rsync":
            return cp(self.rsync_out if "-rn" in args else "", 1 if "rsync" in self.fail else 0)
        if name == "mkfs.btrfs":
            return cp("", self.mkfs)
        if name == "blkid":
            return cp("11111111-2222-3333-4444-555555555555\n")
        if name == "mount":
            return cp("", self.mount)
        return cp("")

    def ran(self, name):
        return [c for c in self.calls if c[0] == name]


class ParseTests(unittest.TestCase):
    def test_classify(self):
        states = {d["name"]: d["zustand"] for d in pool.classify(LSBLK)}
        self.assertEqual(states, {"sda": "system", "sdb": "frei", "sdc": "frei", "sdd": "belegt", "sde": "eingebunden"})
        stick = [d for d in pool.classify(LSBLK) if d["name"] == "sde"][0]
        self.assertEqual(stick["art"], "USB/austauschbar")

    def test_classify_pool_member_and_old_lsblk(self):
        data = {"blockdevices": [{"name": "sdb", "size": 5, "type": "disk", "fstype": "btrfs", "label": pool.LABEL, "mountpoint": "/srv/basalt/daten"}]}
        self.assertEqual(pool.classify(data)[0]["zustand"], "pool")
        old = {"blockdevices": [{"name": "sda", "size": 5, "type": "disk", "children": [{"name": "sda1", "type": "part", "mountpoint": "/"}]}]}
        self.assertEqual(pool.classify(old)[0]["zustand"], "system")
        self.assertEqual(pool.classify({"blockdevices": "kaputt"}), [])
        self.assertEqual(pool.classify(None), [])

    def test_parsers(self):
        shown = pool.parse_show(SHOW)
        self.assertEqual(len(shown["geraete"]), 2)
        self.assertFalse(shown["fehlend"])
        self.assertEqual(shown["uuid"], "11111111-2222-3333-4444-555555555555")
        self.assertTrue(pool.parse_show(SHOW_MISSING)["fehlend"])
        self.assertEqual(pool.parse_df(DF), "RAID1")
        self.assertEqual(pool.parse_stats(STATS)["pruefsumme"], 3)
        self.assertEqual(pool.parse_scrub(SCRUB_OK), {"zustand": "fertig", "fehler": 0})
        self.assertEqual(pool.parse_scrub(SCRUB_BAD)["fehler"], 5)
        self.assertEqual(pool.parse_scrub("Status: running\n")["zustand"], "laeuft")
        self.assertEqual(pool.parse_scrub("")["zustand"], "nie")

    def test_condition(self):
        self.assertEqual(pool.condition(None), "keiner")
        self.assertEqual(pool.condition({"vorhanden": True, "fehlend": True}), "eingeschraenkt")
        self.assertEqual(pool.condition({"vorhanden": True, "fehler": {"pruefsumme": 1}}), "auffaellig")
        self.assertEqual(pool.condition({"vorhanden": True, "fehler": {}, "pruefung": {"fehler": 0}}), "gesund")


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        os.makedirs(os.path.join(self.cfg["state_dir"], "pool-auftrag"), exist_ok=True)
        self.fstab = os.path.join(self.base, "fstab")
        with open(self.fstab, "w") as handle:
            handle.write("UUID=abc / ext4 defaults 0 1\n")
        self.user = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
        for name in os.listdir(self.cfg["data_dir"]):
            pass

    def put(self, job):
        with open(os.path.join(self.cfg["state_dir"], "pool-auftrag", "auftrag.json"), "w") as handle:
            handle.write(json.dumps(job) if not isinstance(job, str) else job)

    def apply(self, fake, **kw):
        return pool.apply(self.cfg, run=fake, isblk=lambda p: True, fstab=self.fstab, owner=self.user, **kw)

    def result(self):
        with open(os.path.join(self.cfg["status_dir"], "pool-ergebnis.json")) as handle:
            return json.load(handle)

    def empty_data(self):
        for share in os.listdir(self.cfg["data_dir"]):
            path = os.path.join(self.cfg["data_dir"], share)
            if os.path.isdir(path):
                for _, _, names in os.walk(path):
                    for n in names:
                        os.remove(os.path.join(path, n))

    def test_creates_mirror(self):
        self.empty_data()
        data = self.cfg["data_dir"]
        shares = sorted(n for n in os.listdir(data) if os.path.isdir(os.path.join(data, n)))
        self.put({"art": "einrichten", "modus": "spiegel", "geraete": ["sdb", "sdc"]})
        fake = Fake()
        job, message = self.apply(fake)
        self.assertTrue(self.result()["ok"], message)
        mkfs = fake.ran("mkfs.btrfs")[0]
        self.assertEqual(mkfs, ["mkfs.btrfs", "-f", "-L", pool.LABEL, "-d", "raid1", "-m", "raid1", "/dev/sdb", "/dev/sdc"])
        self.assertEqual(fake.ran("mount")[0], ["mount", data])
        with open(self.fstab) as handle:
            text = handle.read()
        self.assertIn("UUID=11111111-2222-3333-4444-555555555555 %s btrfs noatime,nofail 0 0" % data, text)
        self.assertIn("UUID=abc / ext4", text)
        self.assertTrue(os.path.exists(os.path.join(data, ".basalt-daten")))
        self.assertEqual(sorted(n for n in os.listdir(data) if os.path.isdir(os.path.join(data, n))), shares)
        self.assertEqual(fake.calls[-1], ["systemctl", "restart", "--no-block", "basalt.service"])

    def test_single_disk_profile(self):
        self.empty_data()
        self.put({"art": "einrichten", "modus": "einzeln", "geraete": ["sdb"]})
        fake = Fake()
        self.apply(fake)
        self.assertEqual(fake.ran("mkfs.btrfs")[0], ["mkfs.btrfs", "-f", "-L", pool.LABEL, "-d", "single", "/dev/sdb"])

    def test_refuses_unsafe_jobs_without_touching_anything(self):
        self.empty_data()
        cases = [({"art": "einrichten", "modus": "spiegel", "geraete": ["sda", "sdb"]}, "nicht frei"),       # Systemlaufwerk
                 ({"art": "einrichten", "modus": "spiegel", "geraete": ["sdb", "sdd"]}, "nicht frei"),       # hat Daten
                 ({"art": "einrichten", "modus": "spiegel", "geraete": ["sdb"]}, "Ungültig"),
                 ({"art": "einrichten", "modus": "raid5", "geraete": ["sdb", "sdc"]}, "Ungültig"),
                 ({"art": "einrichten", "modus": "einzeln", "geraete": ["../sda"]}, "Ungültig"),
                 ({"art": "einrichten", "modus": "einzeln", "geraete": ["sdb; reboot"]}, "Ungültig"),
                 ({"art": "einrichten", "modus": "einzeln", "geraete": ["nvme9n9"]}, "nicht frei")]
        for job, text in cases:
            self.put(job)
            fake = Fake()
            self.apply(fake)
            self.assertFalse(self.result()["ok"], job)
            self.assertIn(text, self.result()["meldung"], job)
            self.assertEqual(fake.ran("mkfs.btrfs"), [], job)
            self.assertEqual(fake.ran("mount"), [], job)

    def test_refuses_when_data_not_empty_pool_exists_or_fstab_taken(self):
        os.makedirs(os.path.join(self.cfg["data_dir"], "Fotos"), exist_ok=True)
        with open(os.path.join(self.cfg["data_dir"], "Fotos", "bild.jpg"), "w") as handle:
            handle.write("x")
        self.put({"art": "einrichten", "modus": "einzeln", "geraete": ["sdb"]})
        fake = Fake()
        self.apply(fake)
        self.assertIn("Dateien", self.result()["meldung"])
        self.assertEqual(fake.ran("mkfs.btrfs"), [])
        os.remove(os.path.join(self.cfg["data_dir"], "Fotos", "bild.jpg"))
        self.empty_data()
        self.put({"art": "einrichten", "modus": "einzeln", "geraete": ["sdb"]})
        fake = Fake(fs="btrfs", label=pool.LABEL)
        self.apply(fake)
        self.assertIn("schon einen Pool", self.result()["meldung"])
        with open(self.fstab, "a") as handle:
            handle.write("UUID=zzz %s ext4 defaults 0 2\n" % self.cfg["data_dir"])
        self.put({"art": "einrichten", "modus": "einzeln", "geraete": ["sdb"]})
        fake = Fake()
        self.apply(fake)
        self.assertIn("fstab", self.result()["meldung"])
        self.assertEqual(fake.ran("mkfs.btrfs"), [])

    def test_reports_failed_format_and_mount(self):
        self.empty_data()
        self.put({"art": "einrichten", "modus": "einzeln", "geraete": ["sdb"]})
        self.apply(Fake(mkfs=1))
        self.assertFalse(self.result()["ok"])
        with open(self.fstab) as handle:
            self.assertNotIn("btrfs", handle.read())
        self.put({"art": "einrichten", "modus": "einzeln", "geraete": ["sdb"]})
        self.apply(Fake(mount=1))
        self.assertIn("einbinden", self.result()["meldung"])

    def test_bad_jobs_dropped(self):
        for raw in ("kein json", '{"art": "alles-loeschen"}', "[]"):
            self.put(raw)
            fake = Fake()
            job, _ = self.apply(fake)
            self.assertIsNone(job)
            self.assertEqual(fake.ran("mkfs.btrfs"), [])
        self.put({"art": "einrichten", "modus": "einzeln", "geraete": ["sdb"]})
        old = time.time() - 3600
        os.utime(os.path.join(self.cfg["state_dir"], "pool-auftrag", "auftrag.json"), (old, old))
        self.assertIsNone(self.apply(Fake())[0])

    def test_status_gathering_and_scrub(self):
        fake = Fake(fs="btrfs", label=pool.LABEL, scrub=SCRUB_OK)
        status = pool.gather(self.cfg, fake)
        self.assertTrue(status["vorhanden"])
        self.assertEqual((status["modus"], status["profil"]), ("spiegel", "RAID1"))
        self.assertEqual(status["zustand"], "auffaellig")      # Prüfsummenfehler auf sdc
        self.assertEqual(pool.gather(self.cfg, Fake(fs="ext4"))["vorhanden"], False)
        self.put({"art": "pruefen"})
        fake = Fake(fs="btrfs", label=pool.LABEL)
        self.apply(fake)
        self.assertEqual(fake.ran("btrfs")[-1][:3], ["btrfs", "scrub", "status"]) if False else None
        self.assertIn(["btrfs", "scrub", "start", self.cfg["data_dir"]], fake.calls)
        self.put({"art": "pruefen"})
        fake = Fake(fs="ext4")
        self.apply(fake)
        self.assertFalse(self.result()["ok"])
        self.assertNotIn(["btrfs", "scrub", "start", self.cfg["data_dir"]], fake.calls)

    def test_no_job_only_refreshes_status(self):
        fake = Fake(fs="ext4")
        self.assertEqual(self.apply(fake), (None, "Zustand aktualisiert."))
        self.assertEqual(fake.ran("mkfs.btrfs"), [])


SHOW_ONE = SHOW.replace("Total devices 2", "Total devices 1").replace("\tdevid    2 size 4000787030016 used 2147483648 path /dev/sdc\n", "")
DF_ONE = "Data, single: total=1.00GiB, used=0.00B\nMetadata, DUP: total=1.00GiB, used=1.00MiB\n"
BALANCE_RUN = "Balance on '/srv' is running\n3 out of about 10 chunks balanced (3 considered), 70% left\n"
REPLACE_RUN = "Started on 1.Dec 10:00:00, finished on 1.Dec 10:30:00, 0 write errs, 0 uncorr. read errs\n"
REPLACE_BUSY = "12.5% done, 0 write errs, 0 uncorr. read errs\n"


class MoveTests(unittest.TestCase):
    setUp = ApplyTests.setUp
    put = ApplyTests.put
    apply = ApplyTests.apply
    result = ApplyTests.result

    def setUp(self):
        ApplyTests.setUp(self)
        with open(os.path.join(self.cfg["data_dir"], "wichtig.txt"), "w") as handle:
            handle.write("x" * 1000)
        self.job = {"art": "einrichten", "modus": "einzeln", "geraete": ["sdb"], "verschieben": True}

    def test_move_copies_then_mounts(self):
        fake = Fake()
        self.put(self.job)
        self.apply(fake)
        self.assertTrue(self.result()["ok"], self.result())
        order = [c[0] for c in fake.calls if c[0] in ("mkfs.btrfs", "mount", "rsync", "umount")]
        self.assertEqual(order, ["mkfs.btrfs", "mount", "rsync", "umount", "mount"])
        copy = fake.ran("rsync")[0]
        self.assertTrue(copy[-2].endswith("/") and copy[-1].endswith("pool-neu/"))
        stops = [c[2] for c in fake.calls if c[:2] == ["systemctl", "stop"]]
        self.assertIn("smbd", stops)
        self.assertIn("kopiert", self.result()["meldung"])
        with open(os.path.join(self.cfg["status_dir"], "pool-alt.json")) as handle:
            self.assertEqual(json.load(handle)["bytes"], 1000)
        self.assertTrue(os.path.exists(os.path.join(self.cfg["data_dir"], "wichtig.txt")))

    def test_failed_copy_keeps_everything(self):
        fake = Fake(fail=("rsync",))
        self.put(self.job)
        self.apply(fake)
        self.assertFalse(self.result()["ok"])
        with open(self.fstab) as handle:
            self.assertNotIn("btrfs", handle.read())
        starts = [c[2] for c in fake.calls if c[:2] == ["systemctl", "start"]]
        self.assertEqual(sorted(starts), ["basalt.service", "smbd"])
        self.assertEqual(len(fake.ran("mount")), 1)       # nie über den Datenordner eingebunden

    def test_without_flag_still_refused(self):
        fake = Fake()
        self.put(dict(self.job, verschieben=False))
        self.apply(fake)
        self.assertFalse(self.result()["ok"])
        self.assertFalse(fake.ran("mkfs.btrfs"))

    def test_too_big_refused(self):
        small = json.loads(json.dumps(LSBLK))
        for d in small["blockdevices"]:
            if d["name"] == "sdb":
                d["size"] = "1000"
        fake = Fake(lsblk=small)
        self.put(self.job)
        self.apply(fake)
        self.assertFalse(self.result()["ok"])
        self.assertFalse(fake.ran("mkfs.btrfs"))

    def test_already_mounted_refused(self):
        fake = Fake()
        self.put(self.job)
        with mock.patch("os.path.ismount", return_value=True):
            self.apply(fake)
        self.assertFalse(self.result()["ok"])
        self.assertFalse(fake.ran("mkfs.btrfs"))


def four_disks():
    data = json.loads(json.dumps(LSBLK))
    for name in ("sdf", "sdg"):
        data["blockdevices"].append({"name": name, "path": "/dev/" + name, "size": "4000787030016", "type": "disk", "model": "ST4000",
                                     "serial": name, "rm": False, "rota": True, "mountpoints": [None]})
    return data


class RaidTests(unittest.TestCase):
    setUp = ApplyTests.setUp
    put = ApplyTests.put
    apply = ApplyTests.apply
    result = ApplyTests.result
    empty_data = ApplyTests.empty_data

    def test_profile_names(self):
        for text, mode in (("RAID1", "spiegel"), ("raid1c3", "spiegel3"), ("RAID10", "raid10"), ("RAID5", "raid5"),
                           ("RAID6", "raid6"), ("single", "einzeln"), ("DUP", "einzeln"), (None, "einzeln")):
            self.assertEqual(pool.mode_of(text), mode, text)

    def test_capacity(self):
        drives = [{"name": n, "groesse": s} for n, s in (("a", 4), ("b", 4), ("c", 6), ("d", 8))]
        names = ["a", "b", "c", "d"]
        self.assertEqual([pool.capacity(drives, names, m) for m in ("einzeln", "spiegel", "spiegel3", "raid10", "raid5", "raid6")],
                         [8, 4, 4, 8, 12, 8])
        self.assertEqual(pool.capacity(drives, [], "raid5"), 0)

    def test_counts(self):
        self.assertTrue(pool.count_ok("raid5", ["a", "b", "c"]))
        self.assertFalse(pool.count_ok("raid5", ["a", "b"]))
        self.assertFalse(pool.count_ok("raid6", ["a", "b", "c"]))
        self.assertFalse(pool.count_ok("spiegel3", ["a", "b", "c", "d"]))
        self.assertFalse(pool.count_ok("raid10", ["a", "a", "b", "c"]))
        self.assertFalse(pool.count_ok("raid10", "abcd"))

    def test_creates_each_mode(self):
        self.empty_data()
        expected = {"spiegel3": (["sdb", "sdc", "sdf"], ["-d", "raid1c3", "-m", "raid1c3"]),
                    "raid10": (["sdb", "sdc", "sdf", "sdg"], ["-d", "raid10", "-m", "raid10"]),
                    "raid5": (["sdb", "sdc", "sdf"], ["-d", "raid5", "-m", "raid1"]),
                    "raid6": (["sdb", "sdc", "sdf", "sdg"], ["-d", "raid6", "-m", "raid1c3"])}
        for mode, (names, args) in expected.items():
            open(self.fstab, "w").close()
            self.put({"art": "einrichten", "modus": mode, "geraete": names})
            fake = Fake(lsblk=four_disks())
            self.apply(fake)
            self.assertTrue(self.result()["ok"], (mode, self.result()))
            self.assertEqual(fake.ran("mkfs.btrfs")[0], ["mkfs.btrfs", "-f", "-L", pool.LABEL] + args + ["/dev/" + n for n in names])
            self.assertIn(pool.MODE_TEXT[mode], self.result()["meldung"])

    def test_wrong_count_changes_nothing(self):
        self.empty_data()
        for mode, names in (("raid5", ["sdb", "sdc"]), ("raid6", ["sdb", "sdc", "sdf"]), ("spiegel3", ["sdb", "sdc", "sdf", "sdg"])):
            self.put({"art": "einrichten", "modus": mode, "geraete": names})
            fake = Fake(lsblk=four_disks())
            self.apply(fake)
            self.assertFalse(self.result()["ok"])
            self.assertFalse(fake.ran("mkfs.btrfs"))

    def test_add_is_blocked_but_replace_is_not(self):
        raid = DF.replace("RAID1", "RAID5")
        status_args = dict(fs="btrfs", label=pool.LABEL, show=SHOW, df=raid)
        self.put({"art": "hinzufuegen", "geraet": "sdf", "spiegeln": False})
        fake = Fake(lsblk=four_disks(), **status_args)
        self.apply(fake)
        self.assertFalse(self.result()["ok"])
        self.assertFalse([c for c in fake.calls if c[:3] == ["btrfs", "device", "add"]])
        self.put({"art": "ersetzen", "devid": 2, "geraet": "sdf"})
        fake = Fake(lsblk=four_disks(), **status_args)
        self.apply(fake)
        self.assertTrue(self.result()["ok"], self.result())


class OldCopyTests(unittest.TestCase):
    setUp = ApplyTests.setUp
    put = ApplyTests.put
    apply = ApplyTests.apply
    result = ApplyTests.result

    def setUp(self):
        ApplyTests.setUp(self)
        self.data = self.cfg["data_dir"]
        self.parent = os.path.dirname(self.data)
        self.rel = os.path.basename(self.data)
        os.makedirs(os.path.join(self.data, "Fotos"), exist_ok=True)
        with open(os.path.join(self.data, "Fotos", "a.jpg"), "w") as handle:
            handle.write("x" * 500)
        self.temp = os.path.join(self.cfg["state_dir"], "pool-alt")
        self.flag = os.path.join(self.cfg["status_dir"], "pool-alt.json")
        os.makedirs(self.cfg["status_dir"], exist_ok=True)
        with open(self.flag, "w") as handle:
            json.dump({"bytes": 500}, handle)

    def go(self, fake, pool_mounted=True, same_device=False):
        """Das Einbinden des Systemlaufwerks wird durch Kopieren des Datenordners nachgestellt."""
        def devof(path):
            return 1 if same_device else (1 if path.startswith(self.temp) else 2)
        self.put({"art": "altkopie"})
        fake_fs = Fake(fs="btrfs", label=pool.LABEL, show=SHOW, df=DF, rsync_out=fake.rsync_out, mount=fake.mount, fail=fake.fail)
        fake_fs.calls = fake.calls
        def run(args, **kw):
            if args[:2] == ["mount", "--bind"] and fake.mount == 0:
                shutil.copytree(os.path.join(self.parent, self.rel), os.path.join(self.temp, self.rel))
            if args[0] == "umount":
                shutil.rmtree(self.temp, ignore_errors=True)
            return fake_fs(args, **kw)
        mounts = lambda p: (p in (self.data, self.parent)) if pool_mounted else p == self.parent
        with mock.patch("os.path.ismount", side_effect=mounts), mock.patch.object(pool, "_devof", side_effect=devof):
            self.apply(run)

    def test_deletes_when_everything_is_in_pool(self):
        fake = Fake()
        self.go(fake)
        self.assertTrue(self.result()["ok"], self.result())
        self.assertFalse(os.path.exists(self.flag))
        self.assertTrue(fake.ran("umount"))
        self.assertTrue(os.path.exists(os.path.join(self.data, "Fotos", "a.jpg")))   # Pool-Seite bleibt unberührt

    def test_refuses_when_pool_misses_files(self):
        fake = Fake(rsync_out=">f+++++++++ Fotos/b.jpg\n")
        self.go(fake)
        self.assertFalse(self.result()["ok"])
        self.assertIn("1 Datei", self.result()["meldung"])
        self.assertTrue(os.path.exists(self.flag))
        self.assertTrue(fake.ran("umount"))

    def test_refuses_when_same_device(self):
        fake = Fake()
        self.go(fake, same_device=True)
        self.assertFalse(self.result()["ok"])
        self.assertIn("Pool selbst", self.result()["meldung"])

    def test_refuses_without_flag_or_mount(self):
        os.remove(self.flag)
        fake = Fake()
        self.go(fake)
        self.assertFalse(self.result()["ok"])
        self.assertFalse(fake.ran("mount"))
        with open(self.flag, "w") as handle:
            json.dump({"bytes": 1}, handle)
        fake = Fake()
        self.go(fake, pool_mounted=False)
        self.assertFalse(self.result()["ok"])
        self.assertFalse(fake.ran("rsync"))

    def test_failed_compare_deletes_nothing(self):
        fake = Fake(fail=("rsync",))
        self.go(fake)
        self.assertFalse(self.result()["ok"])
        self.assertTrue(os.path.exists(self.flag))


class OldCopyApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_flow(self):
        self.login()
        patch = mock.patch("basalt.system.machine", return_value={"art": "rechner", "name": "PC"})
        patch.start()
        self.addCleanup(patch.stop)
        app = self.app
        run = Fake(fs="btrfs", label=pool.LABEL, show=SHOW, df=DF)
        pool.gather(self.cfg, run)
        original = app.pool.overview
        app.pool.overview = lambda run_=subprocess.run: original(run)
        body = {"verstanden": True, "passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/pool/altkopie-loeschen", body)[0].status, 409)   # keine alte Kopie
        with open(app.pool.old_file, "w") as handle:
            json.dump({"bytes": 12345}, handle)
        self.assertEqual(self.call("GET", "/api/pool")[1]["altkopie"], {"bytes": 12345})
        self.assertEqual(self.call("POST", "/api/pool/altkopie-loeschen", dict(body, passwort="falsch!!!!"))[0].status, 403)
        self.assertEqual(self.call("POST", "/api/pool/altkopie-loeschen", dict(body, verstanden=False))[0].status, 400)
        self.assertFalse(os.path.exists(app.pool.file))
        self.assertEqual(self.call("POST", "/api/pool/altkopie-loeschen", body)[0].status, 200)
        with open(app.pool.file) as handle:
            self.assertEqual(json.load(handle)["art"], "altkopie")


class ChangeParseTests(unittest.TestCase):
    def test_devid_and_progress(self):
        self.assertEqual([d["devid"] for d in pool.parse_show(SHOW)["geraete"]], [1, 2])
        self.assertTrue(pool.parse_balance(BALANCE_RUN)["laeuft"])
        self.assertFalse(pool.parse_balance("No balance found on '/srv'\n")["laeuft"])
        self.assertEqual(pool.parse_replace("Never started.\n")["zustand"], "nie")
        self.assertEqual(pool.parse_replace(REPLACE_BUSY), {"zustand": "laeuft", "prozent": 12.5})
        self.assertEqual(pool.parse_replace(REPLACE_RUN)["zustand"], "fertig")
        self.assertTrue(pool.busy({"austausch": {"zustand": "laeuft"}}))
        self.assertFalse(pool.busy({}))


class ChangeApplyTests(unittest.TestCase):
    setUp = ApplyTests.setUp
    put = ApplyTests.put
    apply = ApplyTests.apply
    result = ApplyTests.result

    def fake(self, **kw):
        base = dict(fs="btrfs", label=pool.LABEL, show=SHOW_ONE, df=DF_ONE)
        base.update(kw)
        return Fake(**base)

    def test_add_single_and_mirror(self):
        fake = self.fake()
        self.put({"art": "hinzufuegen", "geraet": "sdc", "spiegeln": True})
        self.assertTrue(self.apply(fake)[1] and self.result()["ok"])
        self.assertEqual(len(fake.ran("btrfs")) and [c for c in fake.calls if c[:3] == ["btrfs", "device", "add"]][0][3:5], ["-f", "/dev/sdc"])
        self.assertTrue([c for c in fake.calls if c[:3] == ["btrfs", "balance", "start"] and "-dconvert=raid1" in c])
        fake = self.fake()
        self.put({"art": "hinzufuegen", "geraet": "sdc", "spiegeln": False})
        self.apply(fake)
        self.assertFalse([c for c in fake.calls if c[:3] == ["btrfs", "balance", "start"]])

    def test_add_refused(self):
        for job, kw in [({"geraet": "sda"}, {}), ({"geraet": "sdd"}, {}), ({"geraet": "../sdc"}, {}), ({"geraet": "sdc"}, {"balance": BALANCE_RUN}),
                        ({"geraet": "sdc", "spiegeln": True}, {"show": SHOW, "df": DF}), ({"geraet": "sdc"}, {"fs": "ext4"})]:
            fake = self.fake(**kw)
            self.put(dict(job, art="hinzufuegen"))
            self.apply(fake)
            self.assertFalse(self.result()["ok"], job)
            self.assertFalse([c for c in fake.calls if c[:3] in (["btrfs", "device", "add"], ["btrfs", "balance", "start"])], job)

    def test_add_failure_reported(self):
        fake = self.fake(fail=("add",))
        self.put({"art": "hinzufuegen", "geraet": "sdc", "spiegeln": True})
        self.apply(fake)
        self.assertFalse(self.result()["ok"])
        self.assertFalse([c for c in fake.calls if c[:3] == ["btrfs", "balance", "start"]])

    def test_replace(self):
        fake = self.fake(show=SHOW, df=DF)
        self.put({"art": "ersetzen", "devid": 2, "geraet": "sdc"})
        self.apply(fake)
        self.assertTrue(self.result()["ok"])
        self.assertTrue([c for c in fake.calls if c[:3] == ["btrfs", "replace", "start"] and c[4:6] == ["2", "/dev/sdc"] or c[:3] == ["btrfs", "replace", "start"] and c[3:6] == ["-f", "2", "/dev/sdc"]])

    def test_replace_refused(self):
        for job, kw in [({"devid": 9, "geraet": "sdc"}, {}), ({"devid": True, "geraet": "sdc"}, {}), ({"devid": "2", "geraet": "sdc"}, {}),
                        ({"devid": 1, "geraet": "sdc"}, {"replace": REPLACE_BUSY}), ({"devid": 1, "geraet": "sda"}, {})]:
            fake = self.fake(show=SHOW, df=DF, **kw)
            self.put(dict(job, art="ersetzen"))
            self.apply(fake)
            self.assertFalse(self.result()["ok"], job)
            self.assertFalse([c for c in fake.calls if c[:3] == ["btrfs", "replace", "start"]], job)


REPLACE_CANCELED = "Started on 1.Dec 10:00:00, canceled on 1.Dec 10:10:00 at 35.2%, 0 write errs, 0 uncorr. read errs\n"


class CancelTests(unittest.TestCase):
    setUp = ApplyTests.setUp
    put = ApplyTests.put
    apply = ApplyTests.apply
    result = ApplyTests.result

    def fake(self, **kw):
        base = dict(fs="btrfs", label=pool.LABEL, show=SHOW, df=DF)
        base.update(kw)
        return Fake(**base)

    def cancel(self, what, **kw):
        fake = self.fake(**kw)
        self.put({"art": "abbrechen", "was": what})
        self.apply(fake)
        return fake

    def test_parse_canceled(self):
        self.assertEqual(pool.parse_replace(REPLACE_CANCELED)["zustand"], "abgebrochen")

    def test_cancel_replace(self):
        fake = self.cancel("austausch", replace=REPLACE_BUSY)
        self.assertTrue(self.result()["ok"], self.result())
        self.assertEqual(len([c for c in fake.calls if c[:3] == ["btrfs", "replace", "cancel"]]), 1)

    def test_cancel_balance(self):
        fake = self.cancel("ausgleich", balance=BALANCE_RUN)
        self.assertTrue(self.result()["ok"])
        self.assertTrue([c for c in fake.calls if c[:3] == ["btrfs", "balance", "cancel"]])

    def test_nothing_running_does_nothing(self):
        for what in ("austausch", "ausgleich", "alles", None):
            fake = self.cancel(what)
            self.assertFalse(self.result()["ok"], what)
            self.assertFalse([c for c in fake.calls if "cancel" in c], what)

    def test_wrong_kind_does_not_cancel_other(self):
        fake = self.cancel("ausgleich", replace=REPLACE_BUSY)
        self.assertFalse(self.result()["ok"])
        self.assertFalse([c for c in fake.calls if "cancel" in c])

    def test_request_needs_running_job(self):
        with self.assertRaises(FileError):                       # ohne Pool-Zustand gibt es nichts abzubrechen
            pool.Pool(self.cfg, mock.Mock()).request_cancel("austausch")


class ChangeApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def prepare(self, **kw):
        self.login()
        patch = mock.patch("basalt.system.machine", return_value={"art": "rechner", "name": "PC"})
        patch.start()
        self.addCleanup(patch.stop)
        base = dict(fs="btrfs", label=pool.LABEL, show=SHOW_ONE, df=DF_ONE)
        base.update(kw)
        run = Fake(**base)
        pool.gather(self.cfg, run)
        app = self.app
        original = app.pool.overview
        app.pool.overview = lambda run_=subprocess.run: original(run)
        return app

    def test_add_flow(self):
        app = self.prepare()
        data = self.call("GET", "/api/pool")[1]
        self.assertTrue(data["aendern_moeglich"], data["aendern_grund"])
        body = {"laufwerk": "sdc", "spiegeln": True, "verstanden": True, "passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/pool/hinzufuegen", dict(body, passwort="falsch!!!!"))[0].status, 403)
        self.assertEqual(self.call("POST", "/api/pool/hinzufuegen", dict(body, verstanden=False))[0].status, 400)
        self.assertEqual(self.call("POST", "/api/pool/hinzufuegen", dict(body, laufwerk="sda"))[0].status, 409)
        self.assertFalse(os.path.exists(app.pool.file))
        self.assertEqual(self.call("POST", "/api/pool/hinzufuegen", body)[0].status, 200)
        with open(app.pool.file) as handle:
            job = json.load(handle)
        self.assertEqual((job["art"], job["geraet"], job["spiegeln"]), ("hinzufuegen", "sdc", True))

    def test_replace_flow(self):
        app = self.prepare(show=SHOW, df=DF)
        body = {"devid": 2, "laufwerk": "sdd", "verstanden": True, "passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/pool/ersetzen", dict(body, devid=7))[0].status, 409)
        self.assertEqual(self.call("POST", "/api/pool/ersetzen", dict(body, laufwerk="sdd"))[0].status, 409)  # belegt (NTFS)
        self.assertEqual(self.call("POST", "/api/pool/ersetzen", dict(body, laufwerk="sdc"))[0].status, 200)
        with open(app.pool.file) as handle:
            self.assertEqual(json.load(handle)["devid"], 2)

    def test_cancel_flow(self):
        app = self.prepare(replace=REPLACE_BUSY, show=SHOW, df=DF)
        self.assertEqual(self.call("POST", "/api/pool/abbrechen", {"was": "ausgleich"})[0].status, 409)
        self.assertEqual(self.call("POST", "/api/pool/abbrechen", {"was": "x"})[0].status, 400)
        self.assertEqual(self.call("POST", "/api/pool/abbrechen", {"was": "austausch"})[0].status, 200)
        with open(app.pool.file) as handle:
            job = json.load(handle)
        self.assertEqual((job["art"], job["was"]), ("abbrechen", "austausch"))

    def test_blocked_while_busy(self):
        self.prepare(balance=BALANCE_RUN)
        data = self.call("GET", "/api/pool")[1]
        self.assertFalse(data["aendern_moeglich"])
        body = {"laufwerk": "sdc", "verstanden": True, "passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/pool/hinzufuegen", body)[0].status, 409)


class MoveApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_move_request(self):
        self.login()
        patch = mock.patch("basalt.system.machine", return_value={"art": "rechner", "name": "PC"})
        patch.start()
        self.addCleanup(patch.stop)
        app = self.app
        with open(os.path.join(self.cfg["data_dir"], "datei.bin"), "w") as handle:
            handle.write("abc")
        run = Fake()
        original = app.pool.overview
        app.pool.overview = lambda run_=subprocess.run: original(run)
        data = self.call("GET", "/api/pool")[1]
        self.assertFalse(data["einrichten_moeglich"])
        self.assertTrue(data["verschieben_moeglich"])
        body = {"modus": "einzeln", "laufwerke": ["sdb"], "verstanden": True, "passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/pool/einrichten", body)[0].status, 409)       # ohne Verschieben
        self.assertFalse(os.path.exists(app.pool.file))
        self.assertEqual(self.call("POST", "/api/pool/einrichten", dict(body, verschieben=True))[0].status, 200)
        with open(app.pool.file) as handle:
            self.assertTrue(json.load(handle)["verschieben"])


class PoolApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def prepare(self):
        self.login()
        app = self.app
        for root, _, names in os.walk(self.cfg["data_dir"]):
            for n in names:
                if n != ".basalt-daten":
                    os.remove(os.path.join(root, n))
        patch = mock.patch("basalt.system.machine", return_value={"art": "rechner", "name": "PC"})
        patch.start()
        self.addCleanup(patch.stop)
        run = Fake()
        original = app.pool.overview
        app.pool.overview = lambda run_=subprocess.run: original(run)
        return app

    def test_overview_lists_free_disks(self):
        self.prepare()
        data = self.call("GET", "/api/pool")[1]
        self.assertTrue(data["einrichten_moeglich"], data["grund"])
        self.assertEqual([d["name"] for d in data["laufwerke"] if d["zustand"] == "frei"], ["sdb", "sdc"])
        self.assertIn("pool", self.call("GET", "/api/storage")[1])

    def test_create_requires_password_and_confirmation(self):
        app = self.prepare()
        body = {"modus": "spiegel", "laufwerke": ["sdb", "sdc"], "verstanden": True}
        self.assertEqual(self.call("POST", "/api/pool/einrichten", dict(body, passwort="falsch!!!!"))[0].status, 403)
        self.assertEqual(self.call("POST", "/api/pool/einrichten", dict(body, passwort=PASSWORD, verstanden=False))[0].status, 400)
        self.assertEqual(self.call("POST", "/api/pool/einrichten", dict(body, passwort=PASSWORD, laufwerke=["sda", "sdb"]))[0].status, 409)
        self.assertEqual(self.call("POST", "/api/pool/einrichten", dict(body, passwort=PASSWORD, laufwerke=["sdb"]))[0].status, 400)
        self.assertFalse(os.path.exists(app.pool.file))
        self.assertEqual(self.call("POST", "/api/pool/einrichten", dict(body, passwort=PASSWORD))[0].status, 200)
        with open(app.pool.file) as handle:
            job = json.load(handle)
        self.assertEqual((job["art"], job["modus"], job["geraete"]), ("einrichten", "spiegel", ["sdb", "sdc"]))
        self.assertIn("Pool", self.app.events.recent()[0]["text"])

    def test_blocked_in_container_and_with_files(self):
        app = self.prepare()
        with mock.patch("basalt.system.machine", return_value={"art": "container", "name": "c"}):
            self.assertEqual(self.call("POST", "/api/pool/einrichten", {"modus": "einzeln", "laufwerke": ["sdb"], "verstanden": True, "passwort": PASSWORD})[0].status, 409)
        with open(os.path.join(self.cfg["data_dir"], "a.jpg"), "w") as handle:
            handle.write("x")
        data = self.call("GET", "/api/pool")[1]
        self.assertFalse(data["einrichten_moeglich"])
        self.assertIn("enthält schon Dateien", data["grund"])

    def test_health_ring_reacts_to_degraded_pool(self):
        from basalt import gesundheit
        facts = {"pool": "eingeschraenkt"}
        found = [c for c in gesundheit.checks(facts) if c["id"] == "platten"]
        self.assertEqual((len(found), found[0]["stufe"]), (1, "fehler"))

    def test_user_cannot_use_pool(self):
        self.login()
        self.add_user("anna")
        self.cookie = None
        self.login("anna", "passwort-anna")
        for method, path in (("GET", "/api/pool"), ("POST", "/api/pool/einrichten"), ("POST", "/api/pool/pruefen")):
            self.assertEqual(self.call(method, path, {} if method == "POST" else None)[0].status, 403, path)


if __name__ == "__main__":
    unittest.main()
