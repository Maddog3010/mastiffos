import json
import os
import stat
import subprocess
import unittest

from . import test_admin
from .helpers import PASSWORD, sandbox
from basalt import wireguard as wg

BASE = b"\x09" + b"\x00" * 31
KEY = "A" * 43 + "="


def fake_run(handler=None, has=True):
    calls = []

    def run(args, **kw):
        calls.append(list(args))
        if args[:2] == ["sh", "-c"]:
            return subprocess.CompletedProcess(args, 0 if has else 1, stdout="", stderr="")
        if args[:2] == ["systemctl", "is-active"]:
            return subprocess.CompletedProcess(args, 0, stdout=(handler or {}).get("active", "inactive"), stderr="")
        if args[0] == "wg":
            return subprocess.CompletedProcess(args, 0, stdout=(handler or {}).get("dump", ""), stderr="")
        return subprocess.CompletedProcess(args, (handler or {}).get("rc", 0), stdout="", stderr="")
    run.calls = calls
    return run


class KeyTests(unittest.TestCase):
    def test_rfc7748_vectors(self):
        alice = bytes.fromhex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
        bob = bytes.fromhex("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb")
        self.assertEqual(wg._x25519(alice, BASE).hex(), "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a")
        shared = "4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742"
        self.assertEqual(wg._x25519(alice, wg._x25519(bob, BASE)).hex(), shared)

    def test_genkey(self):
        private, public = wg.genkey()
        self.assertTrue(wg.valid_key(private) and wg.valid_key(public))
        self.assertNotEqual(private, public)
        self.assertEqual(wg.public_of(private), public)
        self.assertNotEqual(wg.genkey()[0], private)

    def test_invalid_keys(self):
        for bad in (None, 5, "", "abc", "A" * 44, "A" * 43 + "x", KEY[:-1] + "A", "!" * 43 + "="):
            self.assertFalse(wg.valid_key(bad), bad)


class StateTests(unittest.TestCase):
    def device(self, **over):
        item = {"id": "0123abcd", "name": "Handy", "public": KEY, "ip": "10.77.0.2", "erstellt": 1}
        item.update(over)
        return item

    def state(self, *devices, **over):
        data = {"aktiv": True, "adresse": "nas.example.org", "port": 51820, "geraete": list(devices)}
        data.update(over)
        return data

    def test_good(self):
        self.assertEqual(wg.clean_state(self.state(self.device()))["geraete"][0]["ip"], "10.77.0.2")

    def test_rejections(self):
        other = "B" * 43 + "="
        bad = [self.state(port=80), self.state(port="51820"), self.state(adresse="a b;rm"), self.state(adresse="x\nPostUp=id"),
               self.state(self.device(ip="10.77.0.1")), self.state(self.device(ip="10.78.0.2")), self.state(self.device(ip="10.77.0.255")),
               self.state(self.device(public="zzz")), self.state(self.device(name="")),
               self.state(self.device(id="../../x")), self.state(self.device(), self.device(id="11111111", public=other)),
               self.state(self.device(), self.device(id="11111111", ip="10.77.0.3")), "text", None, []]
        for item in bad:
            self.assertIsNone(wg.clean_state(item), item)

    def test_name_cannot_inject_lines(self):
        for evil in ("a\nb", "x\r\n[Peer]", "\u2028Zeile"):
            cleaned = wg.clean_state(self.state(self.device(name=evil)))
            conf = wg.render_server("PRIV", cleaned) if cleaned else ""
            self.assertEqual([l for l in conf.splitlines() if l.startswith("[Peer]")], ["[Peer]"] if cleaned else [], evil)
            self.assertEqual(len(conf.splitlines()), 10 if cleaned else 0, evil)

    def test_render(self):
        conf = wg.render_server("PRIV", wg.clean_state(self.state(self.device())))
        self.assertIn("ListenPort = 51820", conf)
        self.assertIn("AllowedIPs = 10.77.0.2/32", conf)
        client = wg.render_client("PRIV", "10.77.0.2", KEY, "nas.example.org", 51820)
        self.assertIn("AllowedIPs = 10.77.0.1/32", client)
        self.assertIn("Endpoint = nas.example.org:51820", client)
        self.assertIn("Endpoint = [2001:db8::1]:51820", wg.render_client("P", "10.77.0.2", KEY, "2001:db8::1", 51820))


class ManageTests(unittest.TestCase):
    def setUp(self):
        _, self.cfg = sandbox(self)
        self.wg = wg.WireGuard(self.cfg)

    def ready(self):
        self.wg.configure(True, "nas.example.org", 51820)
        with open(self.wg.status_file, "w") as handle:
            json.dump({"server_public": KEY, "laeuft": True, "installiert": True}, handle)

    def test_validation(self):
        for args in ((True, "", 51820), (True, "a b", 51820), (True, "x.org", 80), (True, "x.org", "1"), ("ja", "x.org", 51820)):
            with self.assertRaises(wg.WgError):
                self.wg.configure(*args)
        self.wg.configure(False, "", 51820)

    def test_add_needs_active_and_server_key(self):
        with self.assertRaises(wg.WgError):
            self.wg.add_device("Handy")
        self.wg.configure(True, "nas.example.org", 51820)
        with self.assertRaises(wg.WgError) as caught:
            self.wg.add_device("Handy")
        self.assertEqual(caught.exception.status, 409)

    def test_add_and_remove(self):
        self.ready()
        one = self.wg.add_device("Handy")
        two = self.wg.add_device("Laptop")
        self.assertEqual((one["ip"], two["ip"]), ("10.77.0.2", "10.77.0.3"))
        self.assertIn("PrivateKey = ", one["konfiguration"])
        with self.assertRaises(wg.WgError):
            self.wg.add_device("handy")
        private = one["konfiguration"].split("PrivateKey = ")[1].split("\n")[0]
        with open(self.wg.file) as handle:
            self.assertNotIn(private, handle.read())
        self.assertEqual(len(self.wg.overview()["geraete"]), 2)
        self.assertEqual(self.wg.remove_device(one["id"]), "Handy")
        self.assertEqual(self.wg._state()["geraete"][0]["name"], "Laptop")
        self.assertEqual(self.wg.add_device("Neu")["ip"], "10.77.0.2")
        with self.assertRaises(wg.WgError):
            self.wg.remove_device("00000000")

    def test_broken_files(self):
        with open(self.wg.file, "w") as handle:
            handle.write("{kaputt")
        self.assertFalse(self.wg.overview()["aktiv"])


class RootTests(unittest.TestCase):
    def setUp(self):
        _, self.cfg = sandbox(self)
        self.manage = wg.WireGuard(self.cfg)
        self.conf = os.path.join(self.cfg["wg_dir"], "basalt-wg0.conf")

    def status(self):
        with open(self.manage.status_file) as handle:
            return json.load(handle)

    def test_inactive_disables(self):
        run = fake_run()
        wg.sync(self.cfg, run)
        self.assertIn(["systemctl", "disable", "--now", "wg-quick@basalt-wg0"], run.calls)
        self.assertFalse(os.path.exists(self.conf))
        self.assertFalse(self.status()["aktiv"])

    def test_missing_wg_quick(self):
        self.manage.configure(True, "nas.example.org", 51820)
        run = fake_run(has=False)
        wg.sync(self.cfg, run)
        self.assertFalse(self.status()["installiert"])
        self.assertFalse(os.path.exists(self.conf))

    def test_writes_and_restarts_only_on_change(self):
        self.manage.configure(True, "nas.example.org", 51820)
        run = fake_run()
        wg.sync(self.cfg, run)
        self.assertEqual(stat.S_IMODE(os.stat(self.conf).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.cfg["wg_dir"], "basalt-wg0.key")).st_mode), 0o600)
        self.assertTrue(wg.valid_key(self.status()["server_public"]))
        self.assertIn(["systemctl", "start", "wg-quick@basalt-wg0"], run.calls)
        # unverändert und läuft: kein Neustart
        again = fake_run({"active": "active"})
        wg.sync(self.cfg, again)
        self.assertFalse([c for c in again.calls if c[:2] in (["systemctl", "restart"], ["systemctl", "start"])])
        # neue Liste: Neustart
        with open(self.conf) as handle:
            first = handle.read()
        self.manage.configure(True, "nas.example.org", 51821)
        third = fake_run({"active": "active"})
        wg.sync(self.cfg, third)
        self.assertIn(["systemctl", "restart", "wg-quick@basalt-wg0"], third.calls)
        with open(self.conf) as handle:
            self.assertNotEqual(first, handle.read())

    def test_key_is_kept_and_status_has_handshake(self):
        self.manage.configure(True, "nas.example.org", 51820)
        wg.sync(self.cfg, fake_run())
        public = self.status()["server_public"]
        self.manage.configure(True, "nas.example.org", 51820)
        self.status_ready = True
        with open(self.manage.status_file, "w") as handle:
            json.dump({"server_public": public}, handle)
        device = self.manage.add_device("Handy")
        peer = [l for l in device["konfiguration"].splitlines()]
        pub = self.manage._state()["geraete"][0]["public"]
        dump = "x\tx\t51820\toff\n%s\t(none)\t1.2.3.4:5\t10.77.0.2/32\t1700000000\t10\t20\toff\n" % pub
        wg.sync(self.cfg, fake_run({"active": "active", "dump": dump}))
        self.assertEqual(self.status()["server_public"], public)
        self.assertEqual(self.status()["geraete"][pub]["handshake"], 1700000000)
        self.assertEqual(self.manage.overview()["geraete"][0]["handshake"], 1700000000)

    def test_start_failure_is_reported(self):
        self.manage.configure(True, "nas.example.org", 51820)
        wg.sync(self.cfg, fake_run({"rc": 1}))
        self.assertFalse(self.status()["laeuft"])
        self.assertIn("journalctl", self.status()["meldung"])

    def test_hostile_state_is_ignored(self):
        with open(self.manage.file, "w") as handle:
            json.dump({"aktiv": True, "adresse": "x\nPostUp = id", "port": 51820, "geraete": []}, handle)
        wg.sync(self.cfg, fake_run())
        self.assertFalse(os.path.exists(self.conf))

    def test_parse_dump(self):
        self.assertEqual(wg.parse_dump("a\n" + KEY + "\t-\t-\t-\t5\t6\t7\toff\nkaputt\n"), {KEY: {"handshake": 5, "rx": 6, "tx": 7}})
        self.assertEqual(wg.parse_dump(""), {})


class ApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_flow(self):
        self.assertEqual(self.call("GET", "/api/wireguard")[0].status, 401)
        self.login()
        self.assertFalse(self.call("GET", "/api/wireguard")[1]["aktiv"])
        post = lambda path, body: self.call("POST", "/api/wireguard/" + path, body)
        self.assertEqual(post("einstellung", {"aktiv": True, "adresse": "nas.example.org", "port": 51820, "passwort": "falsch!!!!"})[0].status, 403)
        self.assertEqual(post("einstellung", {"aktiv": True, "adresse": "", "port": 51820, "passwort": PASSWORD})[0].status, 400)
        self.assertEqual(post("geraet", {"name": "Handy", "passwort": PASSWORD})[0].status, 409)
        self.assertTrue(post("einstellung", {"aktiv": True, "adresse": "nas.example.org", "port": 51820, "passwort": PASSWORD})[1]["aktiv"])
        with open(self.app.wireguard.status_file, "w") as handle:
            json.dump({"server_public": KEY}, handle)
        response, device = post("geraet", {"name": "Handy", "passwort": PASSWORD})
        self.assertEqual(response.status, 200)
        self.assertIn("[Interface]", device["konfiguration"])
        self.assertTrue(device["qr"] and set("".join(device["qr"])) <= {"0", "1"})
        self.assertEqual(post("geraet/loeschen", {"id": device["id"], "passwort": "falsch!!!!"})[0].status, 403)
        self.assertEqual(post("geraet/loeschen", {"id": "00000000", "passwort": PASSWORD})[0].status, 404)
        self.assertEqual(post("geraet/loeschen", {"id": device["id"], "passwort": PASSWORD})[1]["geraete"], [])

    def test_normal_user_cannot_touch_it(self):
        self.login()
        self.add_user("anna")
        self.cookie = None
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("GET", "/api/wireguard")[0].status, 403)
        self.assertEqual(self.call("POST", "/api/wireguard/geraet", {"name": "x", "passwort": "passwort-anna"})[0].status, 403)
