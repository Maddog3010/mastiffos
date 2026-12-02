"""NFS: Adressprüfung, Exportliste, Übernahme und Sicherheitsgrenzen."""
import os
import types
import unittest
from unittest import mock

from basalt import nfs, shares
from basalt.files import FileError
from tests import test_admin
from tests.helpers import PASSWORD, sandbox

IDS = types.SimpleNamespace(pw_uid=990, pw_gid=991)


class ClientTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(shares.clean_clients(["192.168.1.20", "192.168.1.0/24", " 10.0.0.7/32 ", "192.168.1.20", "fd00::5", "192.168.5.9/24"]),
                         ["192.168.1.20", "192.168.1.0/24", "10.0.0.7", "fd00::5", "192.168.5.0/24"])
        self.assertEqual(shares.clean_clients([]), [])

    def test_invalid(self):
        for bad in (["*"], ["pc.fritz.box"], ["192.168.1.0/24(rw,no_root_squash)"], ["0.0.0.0/0"], ["10.0.0.0/8"], ["::/0"], ["1.2.3.4 5.6.7.8"],
                    [""], [5], "192.168.1.1", ["a"] * 17, ["192.168.1.1\n/ *(rw)"]):
            with self.assertRaises(FileError, msg=repr(bad)):
                shares.clean_clients(bad)

    def test_sanitize_drops_bad_values(self):
        data = shares.sanitize({"freigaben": [{"name": "A", "nfs": ["*", "192.168.1.5"]}, {"name": "B", "nfs": ["192.168.1.5"], "nfs_schreiben": "ja"}]})
        self.assertEqual(data["freigaben"][0]["nfs"], [])
        self.assertEqual(data["freigaben"][1]["nfs"], ["192.168.1.5"])
        self.assertFalse(data["freigaben"][1]["nfs_schreiben"])


class RootTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        for name in ("Fotos", "Film", "Aus"):
            os.makedirs(os.path.join(self.cfg["data_dir"], name))
        os.makedirs(os.path.join(self.base, "geheim"))
        os.symlink(os.path.join(self.base, "geheim"), os.path.join(self.cfg["data_dir"], "Link"))
        self.calls = []
        self.wishes = {"rev": 1, "freigaben": [
            {"name": "Fotos", "aktiv": True, "nur_lesen": False, "nfs": ["192.168.1.0/24"], "nfs_schreiben": False, "rechte": {}},
            {"name": "Film", "aktiv": True, "nur_lesen": False, "nfs": ["192.168.1.20", "192.168.1.21"], "nfs_schreiben": True, "rechte": {}},
            {"name": "Aus", "aktiv": False, "nur_lesen": False, "nfs": ["192.168.1.20"], "nfs_schreiben": False, "rechte": {}},
            {"name": "Link", "aktiv": True, "nur_lesen": False, "nfs": ["192.168.1.20"], "nfs_schreiben": False, "rechte": {}}]}
        open(self.cfg["exportfs"], "w").close()
        os.chmod(self.cfg["exportfs"], 0o755)

    def run_(self, args, **kw):
        self.calls.append(list(args))
        return mock.Mock(returncode=0)

    def sync(self):
        return nfs.sync(self.cfg, self.run_, shares.sanitize(self.wishes), IDS)

    def text(self):
        with open(self.cfg["nfs_datei"]) as handle:
            return handle.read()

    def test_export_list(self):
        result = self.sync()
        self.assertEqual(result["freigaben"], ["Fotos", "Film"])
        lines = [l for l in self.text().splitlines() if not l.startswith("#")]
        data = self.cfg["data_dir"]
        self.assertEqual(lines[0], "%s/Fotos 192.168.1.0/24(ro,sync,no_subtree_check,all_squash,anonuid=990,anongid=991,secure)" % data)
        self.assertIn("%s/Film 192.168.1.20(rw,sync" % data, lines[1])
        self.assertIn(" 192.168.1.21(rw,sync", lines[1])
        self.assertNotIn("Link", self.text())          # Verknüpfungen werden nie exportiert
        self.assertNotIn("Aus", self.text())
        self.assertNotIn("no_root_squash", self.text())
        self.assertEqual([c[-1] for c in self.calls if c[0] == self.cfg["exportfs"]], ["-ra"])

    def test_read_only_share_never_writable(self):
        self.wishes["freigaben"][1]["nur_lesen"] = True
        self.sync()
        self.assertNotIn("(rw", self.text())

    def test_removing_all_deletes_file(self):
        self.sync()
        for share in self.wishes["freigaben"]:
            share["nfs"] = []
        self.sync()
        self.assertFalse(os.path.exists(self.cfg["nfs_datei"]))

    def test_nothing_configured_touches_nothing(self):
        for share in self.wishes["freigaben"]:
            share["nfs"] = []
        result = self.sync()
        self.assertEqual((self.calls, result["fehler"]), ([], None))

    def test_missing_package_reported(self):
        os.unlink(self.cfg["exportfs"])
        result = self.sync()
        self.assertFalse(result["moeglich"])
        self.assertIn("nfs-kernel-server", result["fehler"])
        self.assertFalse(os.path.exists(self.cfg["nfs_datei"]))

    def test_unmounted_data_exports_nothing(self):
        from basalt.files import MARKER
        os.unlink(os.path.join(self.cfg["data_dir"], MARKER))
        self.assertEqual(self.sync()["freigaben"], [])

    def test_forged_wish_file_values_are_not_exported(self):
        raw = {"rev": 1, "freigaben": [{"name": "Fotos", "aktiv": True, "nfs": ["*(rw,no_root_squash)"]},
                                       {"name": "Film", "aktiv": True, "nfs": ["0.0.0.0/0"]}]}
        text, names = nfs.render(self.cfg["data_dir"], shares.sanitize(raw), 1, 1)
        self.assertEqual((text, names), ("", []))
        text, names = nfs.render(self.cfg["data_dir"], raw, 1, 1)                 # selbst ungeprüft kommt nichts durch
        self.assertEqual((text, names), ("", []))


class ApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_update_needs_password_and_valid_addresses(self):
        self.login()
        self.call("POST", "/api/shares/add", {"name": "Fotos"})
        body = {"name": "Fotos", "nfs": ["192.168.1.0/24"], "nfs_schreiben": False, "passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/shares/update", dict(body, passwort="falsch-falsch"))[0].status, 403)
        self.assertEqual(self.call("POST", "/api/shares/update", dict(body, nfs=["*"]))[0].status, 400)
        self.assertEqual(self.call("POST", "/api/shares/update", dict(body, nfs=["10.0.0.0/8"]))[0].status, 400)
        self.assertEqual(self.call("POST", "/api/shares/update", body)[0].status, 200)
        share = self.call("GET", "/api/shares")[1]["freigaben"][0]
        self.assertEqual((share["nfs"], share["nfs_schreiben"]), (["192.168.1.0/24"], False))

    def test_user_cannot_set_nfs(self):
        self.login()
        self.call("POST", "/api/shares/add", {"name": "Fotos"})
        self.add_user("anna")
        self.cookie = None
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("POST", "/api/shares/update", {"name": "Fotos", "nfs": ["192.168.1.5"], "passwort": "passwort-anna"})[0].status, 403)


if __name__ == "__main__":
    unittest.main()
