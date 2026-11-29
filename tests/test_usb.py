import json
import os
import time
import unittest
from unittest import mock

from basalt import usb
from basalt.files import FileError, Store

from . import helpers

LSBLK = {"blockdevices": [
    {"name": "sda", "size": 100, "type": "disk", "tran": "sata", "rm": False, "hotplug": False, "children": [
        {"name": "sda1", "size": 100, "type": "part", "fstype": "ext4", "rm": False, "hotplug": False}]},
    {"name": "sdb", "size": 64000, "type": "disk", "tran": "usb", "rm": True, "hotplug": True, "model": "Stick", "children": [
        {"name": "sdb1", "size": 64000, "type": "part", "fstype": "vfat", "label": "KAMERA", "rm": True, "hotplug": True}]}]}


def fake_run(output):
    def run(args, **kwargs):
        run.calls.append(args)
        return mock.Mock(returncode=0, stdout=json.dumps(output) if args[0] == "lsblk" else "")
    run.calls = []
    return run


class UsbTests(unittest.TestCase):
    def setUp(self):
        base, self.cfg = helpers.sandbox(self)
        self.cfg["usb_dir"] = os.path.join(base, "usb")
        self.mount = os.path.join(self.cfg["usb_dir"], "sdb1")
        os.makedirs(os.path.join(self.mount, "DCIM", "100"))
        for name, text in (("DCIM/100/a.jpg", "AAAA"), ("DCIM/100/b.jpg", "BB"), ("notiz.txt", "N")):
            with open(os.path.join(self.mount, name), "w") as handle:
                handle.write(text)
        os.symlink("/etc", os.path.join(self.mount, "link"))
        os.makedirs(os.path.join(self.cfg["data_dir"], "Fotos"))
        self.store = Store(self.cfg["data_dir"])
        self.usb = usb.Usb(self.cfg, self.store, run=fake_run(LSBLK))
        patcher = mock.patch("os.path.ismount", lambda p: p == self.mount)
        patcher.start()
        self.addCleanup(patcher.stop)

    def wait(self):
        for _ in range(100):
            if self.usb.progress()["zustand"] != "laeuft":
                return self.usb.progress()
            time.sleep(0.05)
        self.fail("Import hängt")

    def test_only_usb_partitions_are_listed(self):
        found = usb.devices(self.cfg, fake_run(LSBLK))
        self.assertEqual([d["name"] for d in found], ["sdb1"])
        self.assertEqual(found[0]["bezeichnung"], "KAMERA")
        self.assertTrue(found[0]["eingebunden"])

    def test_without_lsblk_detection_is_off(self):
        def broken(*a, **k):
            raise OSError
        self.assertIsNone(usb.devices(self.cfg, broken))

    def test_browse_hides_links_and_sorts_folders_first(self):
        names = [e["name"] for e in self.usb.browse("sdb1", "")["eintraege"]]
        self.assertEqual(names, ["DCIM", "notiz.txt"])
        self.assertEqual(len(self.usb.browse("sdb1", "DCIM/100")["eintraege"]), 2)

    def test_browse_marks_files_that_are_already_in_the_target(self):
        self.usb.start_import("sdb1", ["DCIM"], "Fotos")
        self.wait()
        marks = {e["name"]: e["vorhanden"] for e in self.usb.browse("sdb1", "DCIM/100", "Fotos")["eintraege"]}
        self.assertEqual(marks, {"a.jpg": True, "b.jpg": True})
        self.assertEqual(self.usb.browse("sdb1", "", "Fotos")["eintraege"][1]["vorhanden"], False)

    def test_browse_refuses_links_traversal_and_unknown_devices(self):
        for device, rel in (("sdb1", "link"), ("sdb1", "../x"), ("sdb1", "DCIM/../.."), ("sdc1", ""), ("../etc", "")):
            with self.assertRaises(FileError):
                self.usb.browse(device, rel)

    def test_import_copies_verifies_and_keeps_stick_untouched(self):
        self.usb.start_import("sdb1", ["DCIM"], "Fotos")
        job = self.wait()
        self.assertEqual(job["zustand"], "fertig")
        self.assertEqual(job["fertig_dateien"], 2)
        with open(os.path.join(self.cfg["data_dir"], "Fotos", "DCIM", "100", "a.jpg")) as handle:
            self.assertEqual(handle.read(), "AAAA")
        self.assertTrue(os.path.exists(os.path.join(self.mount, "DCIM", "100", "a.jpg")))
        self.assertEqual([n for n in os.listdir(os.path.join(self.cfg["data_dir"], "Fotos", "DCIM", "100")) if n.startswith(".")], [])

    def test_second_import_skips_what_is_already_there(self):
        self.usb.start_import("sdb1", ["DCIM"], "Fotos")
        self.wait()
        self.usb.start_import("sdb1", ["DCIM"], "Fotos")
        job = self.wait()
        self.assertEqual(job["uebersprungen"], 2)

    def test_without_skipping_names_stay_apart_and_nothing_is_overwritten(self):
        self.usb.start_import("sdb1", ["DCIM"], "Fotos")
        self.wait()
        self.usb.start_import("sdb1", ["DCIM"], "Fotos", only_new=False)
        self.wait()
        self.assertTrue(os.path.exists(os.path.join(self.cfg["data_dir"], "Fotos", "DCIM", "100", "a (2).jpg")))

    def test_only_media_filter(self):
        self.usb.start_import("sdb1", ["notiz.txt", "DCIM"], "Fotos", only_media=True)
        job = self.wait()
        self.assertEqual(job["gesamt_dateien"], 2)

    def test_import_can_be_cancelled(self):
        self.usb.start_import("sdb1", ["DCIM"], "Fotos")
        self.usb.cancel()
        job = self.wait()
        self.assertIn(job["zustand"], ("abgebrochen", "fertig"))
        with self.assertRaises(FileError):
            self.usb.cancel()

    def test_empty_selection_and_bad_target_are_refused(self):
        for args in ((["notiz.txt"], "Gibt/es/nicht"), ([], "Fotos"), ("x", "Fotos")):
            with self.assertRaises(FileError):
                self.usb.start_import("sdb1", *args)

    def test_request_accepts_only_fixed_words_and_device_names(self):
        self.usb.request("einbinden", "sdb1")
        for word, name in (("rm", "sdb1"), ("einbinden", "../sda"), ("einbinden", "sdb1; reboot"), ("einbinden", "nvme0n1")):
            with self.assertRaises(FileError):
                self.usb.request(word, name)

    def test_root_helper_mounts_read_only_with_safe_options(self):
        self.usb.request("einbinden", "sdb1")
        run = fake_run(LSBLK)
        with mock.patch("os.path.ismount", lambda p: False):
            text = usb.apply(self.cfg, run=run, uid_of=lambda n: mock.Mock(pw_uid=5, pw_gid=6))
        mount = [c for c in run.calls if c[0] == "mount"][0]
        options = mount[mount.index("-o") + 1]
        for needed in ("ro", "nosuid", "nodev", "noexec", "uid=5"):
            self.assertIn(needed, options)
        self.assertIn("nur lesend", text)
        self.assertFalse(os.path.exists(os.path.join(self.cfg["state_dir"], "usb-auftrag", "aktion")))

    def test_root_helper_rejects_internal_disks_old_and_malformed_requests(self):
        folder = os.path.join(self.cfg["state_dir"], "usb-auftrag")
        os.makedirs(folder)
        for content, age in (("einbinden sda1", 0), ("einbinden sdb1", 1000), ("mount sdb1", 0), ("einbinden", 0)):
            path = os.path.join(folder, "aktion")
            with open(path, "w") as handle:
                handle.write(content)
            os.utime(path, (time.time() - age,) * 2)
            run = fake_run(LSBLK)
            usb.apply(self.cfg, run=run)
            self.assertEqual([c for c in run.calls if c[0] in ("mount", "umount")], [], content)

    def test_eject_while_importing_is_refused(self):
        self.usb.job = {"zustand": "laeuft"}
        with self.assertRaises(FileError):
            self.usb.request("auswerfen", "sdb1")


if __name__ == "__main__":
    unittest.main()
