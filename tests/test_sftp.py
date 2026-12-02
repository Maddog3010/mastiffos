"""SFTP: Schlüsselverwaltung im Webdienst und die root-Seite (mit vorgetäuschten Befehlen)."""
import json
import os
import unittest
from unittest import mock

from basalt import apply, sftp
from tests import test_admin
from tests.helpers import PASSWORD, sandbox

KEY1 = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl anna@laptop"
KEY2 = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQC" + "A" * 120 + "== bert"


class Fake:
    def __init__(self, fail=()):
        self.calls, self.fail = [], fail

    def __call__(self, args, **kw):
        self.calls.append(list(args))
        code = 1 if args[0] in self.fail else 0
        if args[0] == "ssh-keygen" and "-l" in args:
            return mock.Mock(returncode=0, stdout="256 SHA256:abcdef host (ED25519)\n")
        if args[0] == "ssh-keygen" and code == 0:
            open(args[args.index("-f") + 1], "w").close()
            open(args[args.index("-f") + 1] + ".pub", "w").close()
        if code and kw.get("check"):
            import subprocess
            raise subprocess.CalledProcessError(code, args)
        return mock.Mock(returncode=code, stdout="")

    def ran(self, name):
        return [c for c in self.calls if c[0] == name]


class KeyTests(unittest.TestCase):
    def test_key_syntax(self):
        self.assertEqual(sftp.clean_key("  " + KEY1)[:11], "ssh-ed25519")
        for bad in ("", "passwort", "ssh-ed25519", "ssh-ed25519 kurz", KEY1 + "\nssh-rsa x", "command=\"x\" " + KEY1,
                    "ssh-dss AAAA" + "A" * 60, KEY1 + "\x00", 5, None):
            with self.assertRaises(Exception, msg=repr(bad)):
                sftp.clean_key(bad)

    def test_sanitize(self):
        data = sftp.sanitize({"aktiv": "ja", "port": 22, "schluessel": {"anna": [KEY1, "muell"], "../x": [KEY1], "bert": "x"}})
        self.assertEqual(data, {"aktiv": False, "port": 2222, "schluessel": {"anna": [KEY1]}})
        self.assertEqual(sftp.sanitize("x")["schluessel"], {})


class ApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_keys_per_user(self):
        self.login()
        self.add_user("anna")
        body = {"schluessel": KEY1, "passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/sftp/schluessel", dict(body, passwort="falsch-falsch"))[0].status, 403)
        self.assertEqual(self.call("POST", "/api/sftp/schluessel", dict(body, schluessel="nix"))[0].status, 400)
        self.assertEqual(self.call("POST", "/api/sftp/schluessel", body)[0].status, 200)
        self.assertEqual(self.call("POST", "/api/sftp/schluessel", body)[0].status, 409)         # doppelt
        mine = self.call("GET", "/api/sftp")[1]
        self.assertEqual(mine["eigene"][0]["kommentar"], "anna@laptop")
        self.cookie = None
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("GET", "/api/sftp")[1]["eigene"], [])                         # fremde Schlüssel unsichtbar
        self.assertNotIn("aktiv", self.call("GET", "/api/sftp")[1])
        self.assertEqual(self.call("POST", "/api/sftp/schluessel", {"schluessel": KEY2, "passwort": "passwort-anna"})[0].status, 200)
        ende = self.call("GET", "/api/sftp")[1]["eigene"][0]["ende"]
        self.assertEqual(self.call("POST", "/api/sftp/schluessel/loeschen", {"ende": "nicht-da", "passwort": "passwort-anna"})[0].status, 404)
        self.assertEqual(self.call("POST", "/api/sftp/schluessel/loeschen", {"ende": ende, "passwort": "passwort-anna"})[0].status, 200)
        stored = json.load(open(os.path.join(self.cfg["state_dir"], "sftp.json")))
        self.assertEqual(stored["schluessel"], {"basalt": [KEY1]})            # Annas einziger Schlüssel ist weg, der des Admins bleibt

    def test_settings_admin_only(self):
        self.login()
        self.add_user("anna")
        body = {"aktiv": True, "port": 2222, "passwort": PASSWORD}
        self.assertEqual(self.call("POST", "/api/sftp/einstellung", dict(body, port=80))[0].status, 400)
        self.assertEqual(self.call("POST", "/api/sftp/einstellung", dict(body, port=8443))[0].status, 400)
        self.assertEqual(self.call("POST", "/api/sftp/einstellung", dict(body, aktiv="ja"))[0].status, 400)
        self.assertEqual(self.call("POST", "/api/sftp/einstellung", dict(body, passwort="falsch-falsch"))[0].status, 403)
        self.assertEqual(self.call("POST", "/api/sftp/einstellung", body)[0].status, 200)
        self.assertTrue(self.call("GET", "/api/sftp")[1]["aktiv"])
        self.cookie = None
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("POST", "/api/sftp/einstellung", dict(body, passwort="passwort-anna"))[0].status, 403)


class RootTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.sshd = self.cfg["sshd"]
        open(self.sshd, "w").close()
        os.chmod(self.sshd, 0o755)
        for name in ("Fotos", "Privat", "Alt"):
            os.makedirs(os.path.join(self.cfg["data_dir"], name))
        self.wishes = {"rev": 1, "freigaben": [
            {"name": "Fotos", "aktiv": True, "nur_lesen": False, "rechte": {"anna": "schreiben", "bert": "lesen"}},
            {"name": "Privat", "aktiv": True, "nur_lesen": False, "rechte": {"anna": "lesen"}},
            {"name": "Alt", "aktiv": False, "nur_lesen": False, "rechte": {"anna": "schreiben"}}]}
        self.accounts = [{"name": n, "rolle": "benutzer", "aktiv": True} for n in ("anna", "bert", "cora")]
        self.mounts = {}
        self.accounts_exist = mock.patch("basalt.sftp._has_account", lambda name: True)
        self.accounts_exist.start()
        self.wish()
        self.addCleanup(self.accounts_exist.stop)
        patch = mock.patch("basalt.sftp.prepare_users", lambda run, names: None)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch("basalt.sftp._mounts", lambda base: dict(self.mounts))
        patch.start()
        self.addCleanup(patch.stop)

    def wish(self, **kw):
        data = {"aktiv": True, "port": 2222, "schluessel": {"anna": [KEY1], "bert": [KEY2]}}
        data.update(kw)
        with open(os.path.join(self.cfg["state_dir"], "sftp.json"), "w") as handle:
            json.dump(data, handle)

    def status(self):
        with open(os.path.join(self.cfg["status_dir"], "sftp.json")) as handle:
            return json.load(handle)

    def go(self, fake=None):
        fake = fake or Fake()

        def command(args, **kw):
            result = fake(args, **kw)
            if args[0] == "mount" and args[1] == "--bind":
                self.mounts[args[3]] = False
            if args[0] == "mount" and args[1] == "-o":
                self.mounts[args[3]] = "ro" in args[2]
            if args[0] == "umount":
                self.mounts.pop(args[-1], None)
            return result
        sftp.sync(self.cfg, command, apply.shares.sanitize(self.wishes), self.accounts)
        return fake

    def test_plan_follows_samba_rules(self):
        plan = sftp.plan(apply.shares.sanitize(self.wishes), self.accounts, self.cfg["data_dir"])
        self.assertEqual(plan["anna"], {"Fotos": False, "Privat": True})
        self.assertEqual(plan["bert"], {"Fotos": True})
        self.assertEqual(plan["basalt"], {"Fotos": False, "Privat": False})
        self.assertNotIn("cora", plan)

    def test_full_setup(self):
        fake = self.go()
        base = self.cfg["sftp_dir"]
        text = open(os.path.join(base, "sshd_config")).read()
        self.assertIn("AllowUsers anna bert\n", text)
        for line in ("PasswordAuthentication no", "AuthenticationMethods publickey", "PermitTTY no", "AllowTcpForwarding no",
                     "ForceCommand internal-sftp -u 007", "Port 2222", "PermitRootLogin no"):
            self.assertIn(line, text)
        self.assertEqual(open(os.path.join(base, "keys", "anna")).read().strip(), KEY1)
        root = os.path.join(base, "root")
        self.assertEqual(self.mounts, {os.path.join(root, "anna", "Fotos"): False, os.path.join(root, "anna", "Privat"): True,
                                       os.path.join(root, "bert", "Fotos"): True})
        self.assertTrue(fake.ran("ssh-keygen") and fake.ran("sshd") == [] and any(c[:2] == ["systemctl", "start"] for c in fake.calls))
        self.assertEqual(self.status()["laeuft"], True)
        self.assertEqual(self.status()["fingerabdruck"], "SHA256:abcdef")
        self.assertEqual(self.status()["benutzer"], ["anna", "bert"])

    def test_cage_dirs_are_root_owned_and_not_writable(self):
        self.go()
        for path in (self.cfg["sftp_dir"], os.path.join(self.cfg["sftp_dir"], "root"), os.path.join(self.cfg["sftp_dir"], "root", "anna")):
            self.assertEqual(os.stat(path).st_mode & 0o022, 0, path)

    def test_rights_change_remounts_and_unmounts(self):
        self.go()
        self.wishes["freigaben"][0]["rechte"]["bert"] = "schreiben"
        self.wishes["freigaben"][1]["rechte"] = {}
        fake = self.go()
        root = os.path.join(self.cfg["sftp_dir"], "root")
        self.assertEqual(self.mounts, {os.path.join(root, "anna", "Fotos"): False, os.path.join(root, "bert", "Fotos"): False})
        self.assertTrue(any(c[0] == "umount" for c in fake.calls))
        self.assertFalse(os.path.exists(os.path.join(root, "anna", "Privat")))

    def test_removed_user_is_cleaned(self):
        self.go()
        self.wish(schluessel={"anna": [KEY1]})
        self.go()
        self.assertFalse(os.path.exists(os.path.join(self.cfg["sftp_dir"], "keys", "bert")))
        self.assertFalse(os.path.exists(os.path.join(self.cfg["sftp_dir"], "root", "bert")))
        self.assertNotIn("bert", open(os.path.join(self.cfg["sftp_dir"], "sshd_config")).read())

    def test_switch_off_tears_down(self):
        self.go()
        self.wish(aktiv=False)
        fake = self.go()
        self.assertEqual(self.mounts, {})
        self.assertTrue(any(c[:3] == ["systemctl", "disable", "--now"] for c in fake.calls))
        self.assertFalse(self.status()["laeuft"])

    def test_no_keys_means_no_service(self):
        self.wish(schluessel={})
        fake = self.go()
        self.assertFalse(self.status()["laeuft"])
        self.assertFalse(fake.ran("ssh-keygen"))

    def test_never_used_creates_nothing(self):
        self.wish(aktiv=False)
        self.go()
        self.assertFalse(os.path.exists(self.cfg["sftp_dir"]))

    def test_missing_sshd_is_reported(self):
        os.unlink(self.sshd)
        self.go()
        status = self.status()
        self.assertFalse(status["laeuft"])
        self.assertIn("openssh-server", status["fehler"])

    def test_failure_reported_not_raised(self):
        self.go(Fake(fail=("mount",)))
        self.assertFalse(self.status()["laeuft"])
        self.assertIn("SFTP", self.status()["fehler"])

    def test_malicious_wish_file_is_ignored(self):
        self.wish(schluessel={"anna": ["command=\"rm -rf /\" " + KEY1, KEY1 + "\nPermitRootLogin yes"], "../../etc": [KEY1], "root; x": [KEY1]})
        self.go()
        self.assertFalse(self.status()["laeuft"])
        self.assertFalse(os.path.exists(os.path.join(self.cfg["sftp_dir"], "sshd_config")))


if __name__ == "__main__":
    unittest.main()
