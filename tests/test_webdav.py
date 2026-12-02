"""WebDAV: Anmeldung, Rechte, Lesen, Schreiben, Verschieben, Papierkorb."""
import base64
import http.client
import os
import re
import unittest
from unittest import mock

from basalt import server
from tests import test_admin
from tests.helpers import PASSWORD


class DavTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def prepare(self):
        patch = mock.patch.object(server.Handler, "secure", new_callable=mock.PropertyMock, return_value=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.login()
        self.call("POST", "/api/shares/add", {"name": "Fotos"})
        self.call("POST", "/api/shares/add", {"name": "Privat"})
        self.add_user("anna")
        self.add_user("bert")
        self.call("POST", "/api/shares/update", {"name": "Fotos", "aktiv": True})
        self.call("POST", "/api/shares/rights", {"freigabe": "Fotos", "benutzer": "anna", "recht": "schreiben"})
        self.call("POST", "/api/shares/rights", {"freigabe": "Fotos", "benutzer": "bert", "recht": "lesen"})

    def dav(self, method, path, body=None, user="basalt", password=PASSWORD, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=15)
        head = {}
        if user:
            head["Authorization"] = "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode()).decode()
        head.update(headers or {})
        connection.request(method, path, body, head)
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        return response, payload

    def real(self, *parts):
        return os.path.join(self.cfg["data_dir"], *parts)

    def test_needs_https_and_login(self):
        self.login()
        self.assertEqual(self.dav("PROPFIND", "/dav/")[0].status, 403)           # ohne https
        self.prepare()
        response, _ = self.dav("PROPFIND", "/dav/", user=None)
        self.assertEqual(response.status, 401)
        self.assertIn("Basic", response.headers["WWW-Authenticate"])
        self.assertEqual(self.dav("PROPFIND", "/dav/", password="falsch-falsch")[0].status, 401)
        self.assertEqual(self.dav("PROPFIND", "/dav/", user="gibtsnicht", password="x")[0].status, 401)
        self.assertEqual(self.dav("OPTIONS", "/dav/", user=None)[0].status, 200)

    def test_root_lists_only_visible_shares(self):
        self.prepare()
        text = self.dav("PROPFIND", "/dav/", headers={"Depth": "1"})[1].decode()
        self.assertIn("/dav/Fotos/", text)
        self.assertIn("/dav/Privat/", text)
        anna = self.dav("PROPFIND", "/dav/", user="anna", password="passwort-anna", headers={"Depth": "1"})[1].decode()
        self.assertIn("/dav/Fotos/", anna)
        self.assertNotIn("Privat", anna)
        self.assertEqual(self.dav("PROPFIND", "/dav/Privat/", user="anna", password="passwort-anna")[0].status, 404)

    def test_put_get_propfind_range_delete(self):
        self.prepare()
        self.assertEqual(self.dav("PUT", "/dav/Fotos/a%20b.txt", b"hallo welt")[0].status, 201)
        self.assertEqual(self.dav("PUT", "/dav/Fotos/a%20b.txt", b"neu!")[0].status, 204)        # überschreibt
        self.assertEqual(open(self.real("Fotos", "a b.txt"), "rb").read(), b"neu!")
        response, body = self.dav("GET", "/dav/Fotos/a%20b.txt")
        self.assertEqual((response.status, body), (200, b"neu!"))
        response, body = self.dav("GET", "/dav/Fotos/a%20b.txt", headers={"Range": "bytes=1-2"})
        self.assertEqual((response.status, body), (206, b"eu"))
        self.assertEqual(self.dav("HEAD", "/dav/Fotos/a%20b.txt")[0].headers["Content-Length"], "4")
        listing = self.dav("PROPFIND", "/dav/Fotos/", headers={"Depth": "1"})[1].decode()
        self.assertIn("a%20b.txt", listing)
        self.assertIn("<D:getcontentlength>4</D:getcontentlength>", listing)
        self.assertEqual(self.dav("DELETE", "/dav/Fotos/a%20b.txt")[0].status, 204)
        self.assertFalse(os.path.exists(self.real("Fotos", "a b.txt")))
        self.assertTrue(any(e["pfad"] == "Fotos/a b.txt" for e in self.app.store.trash_list()))     # im Papierkorb
        self.assertEqual(self.dav("GET", "/dav/Fotos/a%20b.txt")[0].status, 404)

    def test_chunked_put(self):
        self.prepare()
        connection = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=15)
        token = base64.b64encode(("basalt:" + PASSWORD).encode()).decode()
        connection.putrequest("PUT", "/dav/Fotos/chunk.bin")
        connection.putheader("Authorization", "Basic " + token)
        connection.putheader("Transfer-Encoding", "chunked")
        connection.endheaders()
        connection.send(b"5\r\nhallo\r\n6\r\n welt!\r\n0\r\n\r\n")
        self.assertEqual(connection.getresponse().status, 201)
        connection.close()
        self.assertEqual(open(self.real("Fotos", "chunk.bin"), "rb").read(), b"hallo welt!")

    def test_rights(self):
        self.prepare()
        anna, bert = ("anna", "passwort-anna"), ("bert", "passwort-bert")
        self.assertEqual(self.dav("PUT", "/dav/Fotos/x.txt", b"1", user=anna[0], password=anna[1])[0].status, 201)
        self.assertEqual(self.dav("GET", "/dav/Fotos/x.txt", user=bert[0], password=bert[1])[0].status, 200)
        for method, path in (("PUT", "/dav/Fotos/y.txt"), ("DELETE", "/dav/Fotos/x.txt"), ("MKCOL", "/dav/Fotos/neu")):
            self.assertEqual(self.dav(method, path, b"1" if method == "PUT" else None, user=bert[0], password=bert[1])[0].status, 403, method)
        self.assertTrue(os.path.exists(self.real("Fotos", "x.txt")))
        self.assertEqual(self.dav("PUT", "/dav/Privat/z.txt", b"1", user=anna[0], password=anna[1])[0].status, 404)

    def test_folders_move_copy(self):
        self.prepare()
        self.assertEqual(self.dav("MKCOL", "/dav/Fotos/Urlaub")[0].status, 201)
        self.assertEqual(self.dav("MKCOL", "/dav/Fotos/Urlaub")[0].status, 405)
        self.assertEqual(self.dav("MKCOL", "/dav/Fotos/a/b/c")[0].status, 409)
        self.dav("PUT", "/dav/Fotos/a.txt", b"eins")
        host = "http://127.0.0.1:%d" % self.srv.server_port
        self.assertEqual(self.dav("MOVE", "/dav/Fotos/a.txt", headers={"Destination": host + "/dav/Fotos/Urlaub/b.txt"})[0].status, 201)
        self.assertEqual(open(self.real("Fotos", "Urlaub", "b.txt"), "rb").read(), b"eins")
        self.assertEqual(self.dav("COPY", "/dav/Fotos/Urlaub/b.txt", headers={"Destination": host + "/dav/Fotos/c.txt"})[0].status, 201)
        self.assertTrue(os.path.exists(self.real("Fotos", "c.txt")) and os.path.exists(self.real("Fotos", "Urlaub", "b.txt")))
        self.assertEqual(self.dav("MOVE", "/dav/Fotos/c.txt", headers={"Destination": host + "/dav/Fotos/Urlaub/b.txt", "Overwrite": "F"})[0].status, 412)
        self.assertEqual(self.dav("MOVE", "/dav/Fotos/c.txt", headers={"Destination": host + "/dav/Fotos/Urlaub/b.txt"})[0].status, 204)   # ersetzt
        self.assertEqual(self.dav("MOVE", "/dav/Fotos/Urlaub", headers={"Destination": host + "/dav/Fotos/Urlaub/in/sich"})[0].status, 403)
        self.assertEqual(self.dav("MOVE", "/dav/Fotos/Urlaub", headers={"Destination": "http://anderer.example/dav/Fotos/x"})[0].status, 502)

    def test_shares_are_protected(self):
        self.prepare()
        host = "http://127.0.0.1:%d" % self.srv.server_port
        self.assertEqual(self.dav("DELETE", "/dav/Fotos")[0].status, 403)
        self.assertEqual(self.dav("DELETE", "/dav/")[0].status, 403)
        self.assertEqual(self.dav("MOVE", "/dav/Fotos", headers={"Destination": host + "/dav/Neu"})[0].status, 403)
        self.assertEqual(self.dav("MKCOL", "/dav/Neu")[0].status, 403)
        self.assertEqual(self.dav("PUT", "/dav/datei.txt", b"x")[0].status, 403)
        self.assertTrue(os.path.isdir(self.real("Fotos")))

    def test_paths_cannot_escape_or_touch_hidden(self):
        self.prepare()
        for path in ("/dav/Fotos/../../etc/passwd", "/dav/%2e%2e/etc", "/dav/Fotos/.papierkorb", "/dav/.papierkorb/x"):
            status = self.dav("PUT", path, b"x")[0].status
            self.assertIn(status, (400, 403, 404), path)
            self.assertIn(self.dav("GET", path)[0].status, (400, 403, 404), path)
        self.assertEqual(self.dav("PUT", "/dav/Fotos/.versteckt", b"x")[0].status, 403)
        os.symlink("/etc/hostname", self.real("Fotos", "link"))
        self.assertEqual(self.dav("GET", "/dav/Fotos/link")[0].status, 403)
        self.assertEqual(self.dav("PUT", "/dav/Fotos/link", b"x")[0].status, 405)

    def test_finder_junk_is_accepted_but_not_stored(self):
        self.prepare()
        self.assertEqual(self.dav("PUT", "/dav/Fotos/.DS_Store", b"muell")[0].status, 201)
        self.assertEqual(self.dav("PUT", "/dav/Fotos/._a.txt", b"muell")[0].status, 201)
        self.assertEqual(os.listdir(self.real("Fotos")), [])
        self.assertEqual(self.dav("GET", "/dav/Fotos/.DS_Store")[0].status, 404)

    def test_lock_unlock_are_pretended(self):
        self.prepare()
        self.dav("PUT", "/dav/Fotos/l.txt", b"1")
        response, body = self.dav("LOCK", "/dav/Fotos/l.txt", b"<x/>")
        self.assertEqual(response.status, 200)
        self.assertTrue(re.search(r"<opaquelocktoken:", response.headers["Lock-Token"]))
        self.assertEqual(self.dav("UNLOCK", "/dav/Fotos/l.txt", headers={"Lock-Token": response.headers["Lock-Token"]})[0].status, 204)
        self.call("POST", "/api/shares/update", {"name": "Fotos", "nur_lesen": True})
        self.assertEqual(self.dav("LOCK", "/dav/Fotos/l.txt", b"<x/>", user="bert", password="passwort-bert")[0].status, 403)

    def test_quota_applies(self):
        self.prepare()
        self.app.store.limit_of = lambda name: 100 if name == "Fotos" else 0
        self.app.store.limits_changed()
        self.assertEqual(self.dav("PUT", "/dav/Fotos/klein.bin", b"x" * 60)[0].status, 201)
        self.assertEqual(self.dav("PUT", "/dav/Fotos/gross.bin", b"x" * 60)[0].status, 507)
        self.assertEqual(self.dav("PUT", "/dav/Fotos/klein.bin", b"x" * 90)[0].status, 204)    # Ersetzen zählt nur den Zuwachs
        self.assertFalse(os.path.exists(self.real("Fotos", "gross.bin")))
        self.assertEqual([n for n in os.listdir(self.real("Fotos")) if n.startswith(".upload")], [])

    def test_web_api_unaffected(self):
        self.login()
        self.assertEqual(self.call("GET", "/api/session")[0].status, 200)
        self.assertEqual(self.call("PUT", "/api/home")[0].status, 405)


if __name__ == "__main__":
    unittest.main()
