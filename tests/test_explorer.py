import io
import os
import unittest
import zipfile

from . import test_api, test_users

PW = test_users.PW


class ExplorerTests(unittest.TestCase):
    call = test_api.ApiTests.call
    signin = test_users.PermissionTests.signin
    post = test_users.PermissionTests.post
    get = test_users.PermissionTests.get

    def setUp(self):
        test_api.ApiTests.setUp(self)
        self.signin()
        self.admin = self.cookie
        for share in ("Fotos", "Doku", "Privat"):
            self.post("/api/shares/add", {"name": share})
        self.data = self.cfg["data_dir"]
        self.put("Fotos/a.txt", "AAA")
        self.put("Fotos/b.txt", "BBB")
        self.put("Fotos/Album/c.txt", "CCC")
        self.put("Fotos/Album/Tief/d.txt", "DDD")
        self.put("Privat/geheim.txt", "XXX")
        self.put("Doku/lies.txt", "LLL")
        self.post("/api/users/add", {"name": "anna", "passwort": PW, "rolle": "benutzer"})
        self.post("/api/shares/rights", {"freigabe": "Fotos", "benutzer": "anna", "recht": "schreiben"})
        self.post("/api/shares/rights", {"freigabe": "Doku", "benutzer": "anna", "recht": "lesen"})
        self.signin("anna", PW)
        self.anna = self.cookie
        self.cookie = self.admin

    def put(self, rel, text):
        path = os.path.join(self.data, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def read(self, rel):
        with open(os.path.join(self.data, rel)) as handle:
            return handle.read()

    def exists(self, rel):
        return os.path.lexists(os.path.join(self.data, rel))

    # ---- verschieben ----
    def test_move_file_into_folder_and_keep_name_clash_apart(self):
        self.put("Fotos/Album/a.txt", "alt")
        result = self.post("/api/move", {"pfade": ["Fotos/a.txt"], "ziel": "Fotos/Album"})
        self.assertEqual(result["neu"], ["Fotos/Album/a (2).txt"])
        self.assertEqual(self.read("Fotos/Album/a.txt"), "alt")
        self.assertEqual(self.read("Fotos/Album/a (2).txt"), "AAA")
        self.assertFalse(self.exists("Fotos/a.txt"))

    def test_move_many_and_across_shares(self):
        self.post("/api/move", {"pfade": ["Fotos/a.txt", "Fotos/Album"], "ziel": "Doku"})
        self.assertEqual(self.read("Doku/a.txt"), "AAA")
        self.assertEqual(self.read("Doku/Album/Tief/d.txt"), "DDD")

    def test_move_folder_into_itself_is_refused(self):
        self.post("/api/move", {"pfade": ["Fotos/Album"], "ziel": "Fotos/Album"}, 400)
        self.post("/api/move", {"pfade": ["Fotos/Album"], "ziel": "Fotos/Album/Tief"}, 400)
        self.assertTrue(self.exists("Fotos/Album/c.txt"))

    def test_move_to_same_folder_changes_nothing(self):
        result = self.post("/api/move", {"pfade": ["Fotos/a.txt"], "ziel": "Fotos"})
        self.assertEqual(result["neu"], ["Fotos/a.txt"])
        self.assertEqual(self.read("Fotos/a.txt"), "AAA")

    def test_share_root_cannot_be_moved_or_deleted(self):
        self.post("/api/move", {"pfade": ["Fotos"], "ziel": "Doku"}, 409)
        self.post("/api/delete-many", {"pfade": ["Fotos"]}, 409)
        self.assertTrue(self.exists("Fotos/a.txt"))

    def test_bad_paths_are_refused(self):
        for bad in ("../etc", "Fotos/../../etc", ".papierkorb", "Fotos/.versteckt"):
            response, _ = self.call("POST", "/api/move", {"pfade": [bad], "ziel": "Doku"})
            self.assertIn(response.status, (400, 403, 404), bad)
        for pfade in ([], "Fotos/a.txt", [1], [""], ["/"]):
            self.post("/api/move", {"pfade": pfade, "ziel": "Doku"}, 400)
        self.post("/api/move", {"pfade": ["Fotos/a.txt"], "ziel": "Fotos/gibtsnicht"}, 404)
        self.post("/api/move", {"pfade": ["Fotos/a.txt"], "ziel": "Fotos/b.txt"}, 400)

    def test_user_rights_for_move(self):
        self.cookie = self.anna
        self.post("/api/move", {"pfade": ["Fotos/a.txt"], "ziel": "Fotos/Album"})
        self.post("/api/move", {"pfade": ["Fotos/b.txt"], "ziel": "Doku"}, 403)           # Ziel nur lesen
        self.post("/api/move", {"pfade": ["Doku/lies.txt"], "ziel": "Fotos"}, 403)        # Quelle nur lesen
        self.post("/api/move", {"pfade": ["Privat/geheim.txt"], "ziel": "Fotos"}, 404)    # kein Zugriff
        self.post("/api/move", {"pfade": ["Fotos/b.txt"], "ziel": "Privat"}, 404)
        self.assertTrue(self.exists("Privat/geheim.txt"))
        self.assertTrue(self.exists("Fotos/b.txt"))

    # ---- kopieren ----
    def test_copy_file_and_folder(self):
        result = self.post("/api/copy", {"pfade": ["Fotos/a.txt", "Fotos/Album"], "ziel": "Doku"})
        self.assertEqual(sorted(result["neu"]), ["Doku/Album", "Doku/a.txt"])
        self.assertEqual(self.read("Doku/Album/Tief/d.txt"), "DDD")
        self.assertEqual(self.read("Fotos/a.txt"), "AAA")

    def test_copy_into_same_folder_gets_suffix(self):
        result = self.post("/api/copy", {"pfade": ["Fotos/a.txt"], "ziel": "Fotos"})
        self.assertEqual(result["neu"], ["Fotos/a (2).txt"])
        self.assertEqual(self.read("Fotos/a (2).txt"), "AAA")

    def test_copy_folder_into_itself_is_refused_and_symlinks_are_skipped(self):
        self.post("/api/copy", {"pfade": ["Fotos/Album"], "ziel": "Fotos/Album/Tief"}, 400)
        os.symlink("/etc/passwd", os.path.join(self.data, "Fotos", "Album", "link"))
        self.post("/api/copy", {"pfade": ["Fotos/Album"], "ziel": "Doku"})
        self.assertFalse(self.exists("Doku/Album/link"))
        self.assertTrue(self.exists("Doku/Album/c.txt"))

    def test_user_may_copy_from_read_only_share_but_not_into_it(self):
        self.cookie = self.anna
        self.post("/api/copy", {"pfade": ["Doku/lies.txt"], "ziel": "Fotos"})
        self.assertEqual(self.read("Fotos/lies.txt"), "LLL")
        self.post("/api/copy", {"pfade": ["Fotos/a.txt"], "ziel": "Doku"}, 403)
        self.post("/api/copy", {"pfade": ["Privat/geheim.txt"], "ziel": "Fotos"}, 404)

    # ---- mehrfach löschen ----
    def test_delete_many_and_restore(self):
        result = self.post("/api/delete-many", {"pfade": ["Fotos/a.txt", "Fotos/Album"]})
        self.assertEqual(len(result["ids"]), 2)
        self.assertFalse(self.exists("Fotos/a.txt"))
        self.assertFalse(self.exists("Fotos/Album"))
        for ident in result["ids"]:
            self.post("/api/trash/restore", {"id": ident})
        self.assertEqual(self.read("Fotos/a.txt"), "AAA")
        self.assertEqual(self.read("Fotos/Album/Tief/d.txt"), "DDD")

    def test_user_cannot_delete_without_write_right(self):
        self.cookie = self.anna
        self.post("/api/delete-many", {"pfade": ["Doku/lies.txt"]}, 403)
        self.post("/api/delete-many", {"pfade": ["Privat/geheim.txt"]}, 404)
        self.post("/api/delete-many", {"pfade": ["Fotos/b.txt", "Doku/lies.txt"]}, 403)
        self.assertTrue(self.exists("Fotos/b.txt"))          # nichts passiert, wenn ein Pfad nicht erlaubt ist

    # ---- zip ----
    def zipped(self, pfade):
        response, body = self.call("GET", "/api/zip?pfade=" + pfade)
        self.assertEqual(response.status, 200, body[:200])
        self.assertEqual(response.getheader("Content-Type"), "application/zip")
        return zipfile.ZipFile(io.BytesIO(body))

    def test_zip_of_files_and_folders(self):
        archive = self.zipped("Fotos/a.txt|Fotos/Album")
        names = set(archive.namelist())
        self.assertIn("a.txt", names)
        self.assertIn("Album/c.txt", names)
        self.assertIn("Album/Tief/d.txt", names)
        self.assertEqual(archive.read("Album/Tief/d.txt"), b"DDD")
        self.assertIsNone(archive.testzip())

    def test_zip_skips_symlinks_and_hidden(self):
        os.symlink("/etc/passwd", os.path.join(self.data, "Fotos", "Album", "link"))
        self.put("Fotos/Album/.geheim", "x")
        names = self.zipped("Fotos/Album").namelist()
        self.assertFalse(any("link" in n or ".geheim" in n for n in names))

    def test_zip_rights_and_bad_input(self):
        self.cookie = self.anna
        self.assertIn("Doku/lies.txt".split("/")[-1], self.zipped("Doku/lies.txt").namelist())
        for bad in ("Privat/geheim.txt", "Fotos", "Doku", "..%2Fetc", "", "Fotos/gibtsnicht"):
            response, _ = self.call("GET", "/api/zip?pfade=" + bad)
            self.assertIn(response.status, (400, 403, 404), bad)


if __name__ == "__main__":
    unittest.main()
