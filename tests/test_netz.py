"""Rechnername, Zeitzone und Einrichtungsassistent."""
import json
import os
import time
import unittest
from unittest import mock

from basalt import netz
from tests import test_admin, test_api
from tests.helpers import PASSWORD, sandbox


class Rec:
    def __init__(self):
        self.calls = []

    def __call__(self, args, **kw):
        self.calls.append(args)


class NetzApiTests(unittest.TestCase):
    setUp = test_api.ApiTests.setUp
    tearDown = test_api.ApiTests.tearDown
    call = test_api.ApiTests.call
    login = test_api.ApiTests.login

    def test_overview_and_wizard_flag(self):
        self.login()
        data = self.call("GET", "/api/netz")[1]
        self.assertIn("rechnername", data)
        self.assertIn("UTC", data["zonen"])
        self.assertFalse(data["einrichtung_offen"])           # ältere Installation: kein Assistent von selbst
        with open(os.path.join(self.cfg["state_dir"], "einrichtung.json"), "w") as handle:
            json.dump({"offen": True}, handle)
        self.assertTrue(self.call("GET", "/api/status")[1]["einrichtung_offen"])
        self.assertEqual(self.call("POST", "/api/einrichtung/fertig", {})[0].status, 200)
        self.assertFalse(self.call("GET", "/api/status")[1]["einrichtung_offen"])

    def test_change_needs_password_and_valid_values(self):
        self.login()
        body = {"zeitzone": "UTC", "passwort": "falsch!!!"}
        self.assertEqual(self.call("POST", "/api/netz/aendern", body)[0].status, 403)
        self.assertEqual(self.call("POST", "/api/netz/aendern", {"zeitzone": "Mars/Olymp", "passwort": PASSWORD})[0].status, 400)
        with mock.patch("basalt.netz.current_zone", return_value="Europe/Berlin"), \
                mock.patch("basalt.system.machine", return_value={"art": "rechner", "name": "x"}):
            for bad in ("-x", "a b", "a" * 40, "x;reboot"):
                self.assertEqual(self.call("POST", "/api/netz/aendern", {"rechnername": bad, "passwort": PASSWORD})[0].status, 400, bad)
            self.assertFalse(os.path.exists(self.server.app.netz.file))
            response, data = self.call("POST", "/api/netz/aendern", {"rechnername": "tresor", "zeitzone": "UTC", "passwort": PASSWORD})
            self.assertEqual(response.status, 200)
            self.assertTrue(data["neustart_dienst"])
        with open(self.server.app.netz.file, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle), {"name": "tresor", "zone": "UTC"})
        self.assertIn("Rechnername tresor", self.server.app.events.recent()[0]["text"])

    def test_container_cannot_rename(self):
        self.login()
        with mock.patch("basalt.system.machine", return_value={"art": "container", "name": "c"}):
            self.assertEqual(self.call("POST", "/api/netz/aendern", {"rechnername": "neu", "passwort": PASSWORD})[0].status, 409)
            self.assertFalse(self.call("GET", "/api/netz")[1]["name_aenderbar"])


class NetzRightsTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_user_cannot_use_routes(self):
        self.login()
        self.add_user("anna")
        self.cookie = None
        self.login("anna", "passwort-anna")
        for method, path in (("GET", "/api/netz"), ("POST", "/api/netz/aendern"), ("POST", "/api/einrichtung/fertig")):
            self.assertEqual(self.call(method, path, {} if method == "POST" else None)[0].status, 403, path)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.dir = os.path.join(self.cfg["state_dir"], "netz-auftrag")
        os.makedirs(self.dir)
        self.hosts = os.path.join(self.base, "hosts")
        with open(self.hosts, "w") as handle:
            handle.write("127.0.0.1\tlocalhost\n127.0.1.1\talt\n::1\tlocalhost\n")
        self.root = os.path.join(self.base, "zoneinfo")
        os.makedirs(os.path.join(self.root, "Europe"))
        open(os.path.join(self.root, "Europe", "Berlin"), "w").close()
        self.run = Rec()

    def put(self, job, raw=None):
        with open(os.path.join(self.dir, "auftrag.json"), "w") as handle:
            handle.write(raw if raw is not None else json.dumps(job))

    def apply(self, **kw):
        return netz.apply(self.cfg, run=self.run, hosts=self.hosts, root=self.root, **kw)

    def test_applies_name_and_zone(self):
        self.put({"name": "tresor", "zone": "Europe/Berlin"})
        job, message = self.apply()
        self.assertEqual(job, {"name": "tresor", "zone": "Europe/Berlin"})
        self.assertIn(["timedatectl", "set-timezone", "Europe/Berlin"], self.run.calls)
        self.assertIn(["hostnamectl", "set-hostname", "tresor"], self.run.calls)
        self.assertEqual(self.run.calls[-1], ["systemctl", "restart", "--no-block", "basalt.service"])
        with open(self.hosts) as handle:
            text = handle.read()
        self.assertIn("127.0.1.1\ttresor\n", text)
        self.assertNotIn("alt", text)
        self.assertIn("::1\tlocalhost", text)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "auftrag.json")))
        with open(os.path.join(self.cfg["status_dir"], "netz.json")) as handle:
            self.assertTrue(json.load(handle)["ok"])

    def test_zone_only_keeps_service_running(self):
        self.put({"zone": "Europe/Berlin"})
        self.apply()
        self.assertEqual(self.run.calls, [["timedatectl", "set-timezone", "Europe/Berlin"]])

    def test_rejects_bad_jobs(self):
        for raw in ('{"name": "X Y"}', '{"zone": "../../etc/passwd"}', '{"name": "ok", "extra": 1}', "kein json", '["liste"]',
                    '{"name": "-x"}'):
            self.put(None, raw)
            job, _ = self.apply()
            self.assertIsNone(job, raw)
        self.assertEqual(self.run.calls, [])
        with open(self.hosts) as handle:
            self.assertIn("alt", handle.read())

    def test_stale_and_symlinked_jobs_are_dropped(self):
        self.put({"zone": "Europe/Berlin"})
        old = time.time() - 3600
        os.utime(os.path.join(self.dir, "auftrag.json"), (old, old))
        self.assertIsNone(self.apply()[0])
        target = os.path.join(self.base, "ziel.json")
        with open(target, "w") as handle:
            handle.write('{"zone": "Europe/Berlin"}')
        os.symlink(target, os.path.join(self.dir, "auftrag.json"))
        self.assertIsNone(self.apply()[0])
        self.assertEqual(self.run.calls, [])

    def test_no_job(self):
        self.assertEqual(self.apply(), (None, "Kein Auftrag."))

    def test_helpers(self):
        self.assertTrue(netz.valid_name("tresor-1"))
        self.assertFalse(netz.valid_name("Tresor"))
        self.assertIn("Europe/Berlin", netz.zones(self.root))
        etc = os.path.join(self.base, "etc")
        os.makedirs(etc)
        with open(os.path.join(etc, "timezone"), "w") as handle:
            handle.write("Europe/Berlin\n")
        self.assertEqual(netz.current_zone(etc), "Europe/Berlin")
        resolv = os.path.join(self.base, "resolv.conf")
        with open(resolv, "w") as handle:
            handle.write("# x\nnameserver 192.168.1.1\nnameserver 192.168.1.1\nnameserver 1.1.1.1\n")
        self.assertEqual(netz.nameservers(resolv), ["192.168.1.1", "1.1.1.1"])


if __name__ == "__main__":
    unittest.main()
