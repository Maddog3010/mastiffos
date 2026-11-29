"""Sicherung, Neustart, E-Mail und das Zusammenspiel mit dem Webdienst."""
import base64
import http.client
import json
import os
import smtplib
import threading
import time
import unittest

from .helpers import PASSWORD, sandbox
from basalt import auth, backup, mail, power, server
from basalt.files import FileError

PHRASE = "eine lange passphrase"


class Sim:
    """Ersetzt die Anmeldung beim Mailserver und merkt sich, was gesendet würde."""

    def __init__(self):
        self.sent, self.error = [], None

    def __call__(self, cfg, message):
        if self.error:
            raise self.error
        self.sent.append((cfg, message))


class AdminTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        auth.set_password(os.path.join(self.cfg["state_dir"], "auth.json"), PASSWORD)
        self.app = server.App(self.cfg)
        self.smtp = Sim()
        self.app.mailer._send = self.smtp
        self.srv = server.Server(("127.0.0.1", 0), self.app)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.cookie = None

    def call(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=15)
        head = {"X-Basalt": "1"} if method == "POST" else {}
        if self.cookie:
            head["Cookie"] = self.cookie
        head.update(headers or {})
        connection.request(method, path, None if body is None else json.dumps(body).encode(), head)
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        if response.headers.get_content_type() == "application/json":
            payload = json.loads(payload)
        return response, payload

    def login(self, name=None, password=PASSWORD):
        body = {"passwort": password}
        if name:
            body["benutzer"] = name
        response, _ = self.call("POST", "/api/login", body)
        self.assertEqual(response.status, 200)
        self.cookie = response.headers["Set-Cookie"].split(";")[0]

    def add_user(self, name, role="benutzer"):
        body = {"name": name, "passwort": "passwort-" + name, "rolle": role, "bestaetigung": PASSWORD}
        self.assertEqual(self.call("POST", "/api/users/add", body)[0].status, 200)

    # ---------------------------------------------------------------- Protokoll
    def test_log_records_logins_and_changes_but_no_secrets_or_file_names(self):
        self.call("POST", "/api/login", {"passwort": "falsch-falsch"})
        self.login()
        self.add_user("anna")
        self.call("POST", "/api/shares/add", {"name": "Fotos"})
        self.call("POST", "/api/shares/rights", {"freigabe": "Fotos", "benutzer": "anna", "recht": "lesen"})
        self.call("POST", "/api/upload?pfad=Fotos&name=geheim-urlaub.jpg", None)
        self.call("POST", "/api/users/password", {"name": "anna", "passwort": "ganz-neues-passwort"})
        text = " | ".join(e["text"] for e in self.call("GET", "/api/events")[1]["eintraege"])
        for expected in ("Falsches Passwort", "basalt hat sich angemeldet", "Benutzer „anna“ angelegt",
                         "Freigabe „Fotos“ angelegt", "Recht für anna an „Fotos“: nur lesen",
                         "Passwort von „anna“ neu gesetzt"):
            self.assertIn(expected, text)
        for secret in (PASSWORD, "passwort-anna", "ganz-neues-passwort", "geheim-urlaub", "falsch-falsch"):
            self.assertNotIn(secret, text)

    def test_log_is_for_administrators_only(self):
        self.assertEqual(self.call("GET", "/api/events")[0].status, 401)
        self.login()
        self.add_user("anna")
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("GET", "/api/events")[0].status, 403)
        for path in ("/api/mail", "/api/security"):
            self.assertEqual(self.call("GET", path)[0].status, 403, path)

    def test_lockout_is_logged_once_and_mailed(self):
        self.app.mailer.save({"an": True, "server": "mail.example.org", "port": 465, "sicherung": "ssl",
                              "benutzer": "", "absender": "nas@example.org", "empfaenger": "ich@example.org"})
        for _ in range(8):
            self.call("POST", "/api/login", {"passwort": "falsch-falsch"})
        texts = [e["text"] for e in self.app.events.recent()]
        self.assertEqual(sum("gesperrt" in t for t in texts), 1)
        time.sleep(0.5)
        self.assertEqual(len(self.smtp.sent), 1)

    def test_unknown_event_kind_in_query_is_rejected(self):
        self.login()
        self.assertEqual(self.call("GET", "/api/events?art=boese")[0].status, 400)
        self.assertEqual(self.call("GET", "/api/events?art=anmeldung&anzahl=1")[0].status, 200)

    # ---------------------------------------------------------------- Sicherung
    def backup(self, phrase=PHRASE):
        response, blob = self.call("POST", "/api/backup/create", {"phrase": phrase, "passwort": PASSWORD})
        self.assertEqual(response.status, 200, blob)
        self.assertIn("attachment", response.headers["Content-Disposition"])
        return blob

    def restore(self, blob, phrase=PHRASE, check=False, password=PASSWORD):
        body = {"datei": base64.b64encode(blob).decode(), "phrase": phrase, "passwort": password}
        if check:
            body["nur_pruefen"] = True
        return self.call("POST", "/api/backup/restore", body)

    def state(self):
        users = {e["name"]: (e["rolle"], e["aktiv"]) for e in self.app.users.listing()}
        shares = {s["name"]: (s["aktiv"], s["nur_lesen"], dict(s["rechte"])) for s in self.app.shares.load()["freigaben"]}
        return users, shares

    def build_world(self):
        self.login()
        self.add_user("anna")
        self.add_user("ben")
        self.add_user("chef", "admin")
        for name in ("Fotos", "Dokumente"):
            self.call("POST", "/api/shares/add", {"name": name})
        self.call("POST", "/api/shares/rights", {"freigabe": "Fotos", "benutzer": "anna", "recht": "schreiben"})
        self.call("POST", "/api/shares/rights", {"freigabe": "Fotos", "benutzer": "ben", "recht": "lesen"})
        self.call("POST", "/api/shares/update", {"name": "Dokumente", "nur_lesen": True})
        self.call("POST", "/api/users/update", {"name": "ben", "aktiv": False})
        self.call("POST", "/api/check/settings", {"intervall": 30})
        self.call("POST", "/api/updates/auto", {"an": False})

    def test_restore_brings_back_all_users_rights_and_settings(self):
        self.build_world()
        before = self.state()
        blob = self.backup()
        self.assertNotIn(b"anna", blob)                       # verschlüsselt
        # alles kaputtmachen
        self.call("POST", "/api/users/remove", {"name": "anna"})
        self.call("POST", "/api/users/remove", {"name": "ben"})
        self.call("POST", "/api/shares/remove", {"name": "Fotos"})
        self.call("POST", "/api/shares/update", {"name": "Dokumente", "nur_lesen": False})
        self.call("POST", "/api/check/settings", {"intervall": 7})
        self.call("POST", "/api/updates/auto", {"an": True})
        self.assertNotEqual(self.state(), before)
        response, data = self.restore(blob)
        self.assertEqual((response.status, data["benutzer"], data["freigaben"]), (200, 3, 2))
        self.assertEqual(self.state(), before)
        self.assertEqual(self.app.checks.interval(), 30)
        self.assertFalse(self.app.online.overview()["auto"])
        # wiederhergestellte Benutzer können sich mit ihrem Passwort anmelden
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("GET", "/api/home")[1]["freigaben"][0]["name"], "Fotos")

    def test_restore_on_a_fresh_system_with_other_main_password(self):
        self.build_world()
        blob = self.backup()
        before = self.state()
        other_base, other_cfg = sandbox(self)
        auth.set_password(os.path.join(other_cfg["state_dir"], "auth.json"), "ganz-anderes-passwort")
        other = server.App(other_cfg)
        content = backup.decode(base64.b64encode(blob).decode(), PHRASE)
        backup.restore(other, content)
        self.assertEqual(({e["name"]: (e["rolle"], e["aktiv"]) for e in other.users.listing()}, 
                          {s["name"]: (s["aktiv"], s["nur_lesen"], dict(s["rechte"])) for s in other.shares.load()["freigaben"]}),
                         before)
        # der Hauptadministrator behält sein eigenes Passwort dort
        self.assertTrue(other.auth.login("127.0.0.1", "ganz-anderes-passwort"))
        self.assertIsNone(other.auth.login("127.0.0.1", PASSWORD))

    def test_restore_makes_root_service_notice_the_change(self):
        self.build_world()
        blob = self.backup()
        users_rev, shares_rev = self.app.users.rev(), self.app.shares.load()["rev"]
        self.assertEqual(self.restore(blob)[0].status, 200)
        self.assertGreater(self.app.users.rev(), users_rev)
        self.assertGreater(self.app.shares.load()["rev"], shares_rev)
        self.assertTrue(os.path.exists(self.app.shares.trigger))

    def test_wrong_passphrase_damaged_or_foreign_files_change_nothing(self):
        self.build_world()
        blob = self.backup()
        before = self.state()
        self.call("POST", "/api/users/remove", {"name": "anna"})
        broken = self.state()
        flipped = bytearray(blob)
        flipped[len(blob) // 2] ^= 1
        for attempt in (self.restore(blob, "falsche passphrase!"), self.restore(bytes(flipped)),
                        self.restore(blob[:-5]), self.restore(b"hallo"), self.restore(b"")):
            self.assertEqual(attempt[0].status, 400, attempt[1])
            self.assertEqual(self.state(), broken)
        self.assertNotEqual(before, broken)

    def test_restore_needs_current_password_and_short_phrase_is_refused(self):
        self.build_world()
        blob = self.backup()
        self.assertEqual(self.restore(blob, password="nicht-das-passwort")[0].status, 403)
        self.assertEqual(self.call("POST", "/api/backup/create", {"phrase": "kurz", "passwort": PASSWORD})[0].status, 400)
        self.assertEqual(self.call("POST", "/api/backup/create", {"phrase": PHRASE, "passwort": "falsch!!!"})[0].status, 403)

    def test_check_only_changes_nothing_and_reports_content(self):
        self.build_world()
        blob = self.backup()
        self.call("POST", "/api/users/remove", {"name": "anna"})
        broken = self.state()
        response, data = self.restore(blob, check=True)
        self.assertEqual((response.status, data["benutzer"], data["freigaben"]), (200, 3, 2))
        self.assertEqual(self.state(), broken)

    def test_backup_is_for_administrators_only(self):
        self.login()
        self.add_user("anna")
        self.login("anna", "passwort-anna")
        for path in ("/api/backup/create", "/api/backup/restore", "/api/mail/settings", "/api/mail/test", "/api/power"):
            self.assertEqual(self.call("POST", path, {})[0].status, 403, path)

    def test_backup_never_contains_main_password_or_mail_password(self):
        self.login()
        self.app.mailer.save({"an": True, "server": "mail.example.org", "port": 465, "sicherung": "ssl",
                              "benutzer": "nas", "passwort": "mail-geheimnis", "absender": "a@example.org",
                              "empfaenger": "b@example.org"})
        plain = json.dumps(backup.collect(self.app))
        for secret in ("mail-geheimnis", "salt", "ganz-geheim"):
            self.assertNotIn(secret, plain)
        with open(os.path.join(self.cfg["state_dir"], "auth.json"), encoding="utf-8") as handle:
            main = json.load(handle)
        self.assertNotIn(main["hash"], plain)

    def test_sealed_data_is_authenticated_and_unique(self):
        first, second = backup.seal(b"abc" * 50, PHRASE), backup.seal(b"abc" * 50, PHRASE)
        self.assertNotEqual(first, second)
        self.assertEqual(backup.unseal(first, PHRASE), b"abc" * 50)
        for index in (0, 25, 40, 80, len(first) - 1):
            damaged = bytearray(first)
            damaged[index] ^= 0x80
            with self.assertRaises(FileError):
                backup.unseal(bytes(damaged), PHRASE)
        self.assertEqual(backup.unseal(backup.seal(b"", PHRASE), PHRASE), b"")

    def test_newer_format_and_invalid_content_are_refused(self):
        newer = backup.seal(json.dumps({"produkt": "mastiffos", "format": 99}).encode(), PHRASE)
        with self.assertRaises(FileError):
            backup.decode(base64.b64encode(newer).decode(), PHRASE)
        evil = backup.seal(json.dumps({"produkt": "mastiffos", "format": 1, "benutzer": {"../x": {"rolle": "admin"}},
                                       "freigaben": []}).encode(), PHRASE)
        with self.assertRaises(FileError):
            backup.decode(base64.b64encode(evil).decode(), PHRASE)

    def test_restore_failure_rolls_back(self):
        self.build_world()
        blob = self.backup()
        before = self.state()
        content = backup.decode(base64.b64encode(blob).decode(), PHRASE)
        original = self.app.shares._save

        def broken(data):
            raise OSError("Platte voll")
        self.app.shares._save = broken
        with self.assertRaises(OSError):
            backup.restore(self.app, dict(content, benutzer={}))
        self.app.shares._save = original
        self.assertEqual(self.state(), before)

    # ---------------------------------------------------------------- Neustart
    def test_power_request_needs_password_and_admin(self):
        self.login()
        self.assertEqual(self.call("POST", "/api/power", {"aktion": "neustart", "passwort": "falsch!!!"})[0].status, 403)
        self.assertEqual(self.call("POST", "/api/power", {"aktion": "kaputtmachen", "passwort": PASSWORD})[0].status, 400)
        self.assertFalse(os.path.exists(self.app.power.file))
        self.assertEqual(self.call("POST", "/api/power", {"aktion": "neustart", "passwort": PASSWORD})[0].status, 200)
        with open(self.app.power.file, encoding="ascii") as handle:
            self.assertEqual(handle.read(), "neustart\n")
        self.assertIn("Neustart wurde angefordert", self.app.events.recent()[0]["text"])

    def test_power_request_refused_during_update(self):
        self.login()
        self.app.updates.running = lambda: True
        self.assertEqual(self.call("POST", "/api/power", {"aktion": "neustart", "passwort": PASSWORD})[0].status, 409)

    # ---------------------------------------------------------------- E-Mail
    def mail_settings(self, **change):
        values = {"an": True, "server": "mail.example.org", "port": 587, "sicherung": "starttls", "benutzer": "nas",
                  "passwort": "geheim-mail", "absender": "nas@example.org", "empfaenger": "ich@example.org",
                  "bestaetigung": PASSWORD}
        values.update(change)
        return self.call("POST", "/api/mail/settings", values)

    def test_mail_setup_hides_password_and_keeps_it_when_left_empty(self):
        self.login()
        self.assertEqual(self.mail_settings()[0].status, 200)
        shown = self.call("GET", "/api/mail")[1]
        self.assertTrue(shown["passwort_gesetzt"])
        self.assertNotIn("geheim-mail", json.dumps(shown))
        self.assertEqual(self.mail_settings(passwort="", server="mail2.example.org")[0].status, 200)
        self.assertEqual(self.app.mailer.settings()["passwort"], "geheim-mail")
        mode = os.stat(self.app.mailer.path).st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_mail_setup_is_strict(self):
        self.login()
        for change in ({"sicherung": "klartext"}, {"port": 0}, {"port": "25"}, {"server": "a b"},
                       {"server": "x\r\nBcc: boese@example.org"}, {"absender": "nas@example.org\nBcc: x@y.zz"},
                       {"empfaenger": "kein-at-zeichen"}, {"empfaenger": "a@b.cc, d@e.ff"}):
            self.assertEqual(self.mail_settings(**change)[0].status, 400, change)
        self.assertEqual(self.mail_settings(bestaetigung="falsch!!!")[0].status, 403)
        self.assertFalse(self.app.mailer.configured())

    def test_test_mail_reports_readable_reasons(self):
        self.login()
        self.assertEqual(self.call("POST", "/api/mail/test", {})[0].status, 409)       # nicht eingerichtet
        self.mail_settings()
        self.assertEqual(self.call("POST", "/api/mail/test", {})[0].status, 200)
        self.assertEqual(len(self.smtp.sent), 1)
        self.smtp.error = smtplib.SMTPAuthenticationError(535, b"nein")
        response, data = self.call("POST", "/api/mail/test", {})
        self.assertEqual(response.status, 502)
        self.assertIn("Benutzername oder Passwort", data["fehler"])
        self.smtp.error = OSError("Netz weg mit geheim-mail im Text")
        response, data = self.call("POST", "/api/mail/test", {})
        self.assertNotIn("geheim-mail", data["fehler"])

    def test_mail_message_is_well_formed_and_cannot_be_injected(self):
        self.login()
        self.mail_settings()
        self.app.mailer.deliver("Betreff\r\nBcc: boese@example.org", "Text")
        message = self.smtp.sent[0][1]
        self.assertEqual(message["Bcc"], None)
        self.assertEqual(message["To"], "ich@example.org")
        self.assertNotIn("\n", message["Subject"])

    def test_mail_is_limited_per_hour(self):
        self.login()
        self.mail_settings()
        clock = [1000.0]
        self.app.mailer.clock = lambda: clock[0]
        for number in range(20):
            self.app.mailer.notify("Meldung %d" % number)
        deadline = time.time() + 3
        while len(self.smtp.sent) < mail.LIMIT_PER_HOUR and time.time() < deadline:
            time.sleep(0.05)
        time.sleep(0.2)
        self.assertEqual(len(self.smtp.sent), mail.LIMIT_PER_HOUR)
        clock[0] += 3601
        self.app.mailer.notify("später")
        time.sleep(0.5)
        self.assertEqual(len(self.smtp.sent), mail.LIMIT_PER_HOUR + 1)

    def test_nothing_is_sent_when_switched_off_or_unconfigured(self):
        self.app.mailer.notify("a")
        self.login()
        self.mail_settings(an=False)
        self.app.mailer.notify("b")
        time.sleep(0.3)
        self.assertEqual(self.smtp.sent, [])

    def test_mail_failure_is_logged_but_never_mailed_again(self):
        self.login()
        self.mail_settings()
        self.smtp.error = OSError("weg")
        self.app.mailer.notify("x")
        deadline = time.time() + 3
        while time.time() < deadline and not any("nicht gesendet" in e["text"] for e in self.app.events.recent()):
            time.sleep(0.05)
        self.assertTrue(any("nicht gesendet" in e["text"] for e in self.app.events.recent()))
        self.assertEqual(self.smtp.sent, [])

    def test_mail_settings_are_part_of_backup_but_without_password(self):
        self.login()
        self.mail_settings()
        blob = self.backup()
        self.app.mailer.save({"an": False, "server": "", "port": 465, "sicherung": "ssl", "benutzer": "",
                              "absender": "", "empfaenger": ""})
        self.assertEqual(self.restore(blob)[0].status, 200)
        restored = self.app.mailer.settings()
        self.assertEqual((restored["server"], restored["empfaenger"], restored["an"]),
                         ("mail.example.org", "ich@example.org", True))
        self.assertEqual(restored["passwort"], "")


class PowerServiceTests(unittest.TestCase):
    """Der root-Dienst nimmt nur zwei feste Wörter an, und nur frisch."""

    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.folder = os.path.join(self.cfg["state_dir"], "strom-auftrag")
        os.makedirs(self.folder)
        self.calls = []

    def run_(self, *args, **kw):
        self.calls.append(args[0])

    def write(self, text, age=0, name="aktion"):
        path = os.path.join(self.folder, name)
        with open(path, "w") as handle:
            handle.write(text)
        old = time.time() - age
        os.utime(path, (old, old))

    def apply(self):
        return power.apply(self.cfg, run=self.run_)

    def test_known_words_run_fixed_commands(self):
        for word, command in (("neustart", ["systemctl", "reboot"]), ("herunterfahren", ["systemctl", "poweroff"])):
            self.write(word + "\n")
            self.assertEqual(self.apply()[0], word)
            self.assertEqual(self.calls[-1], command)
            self.assertFalse(os.path.exists(os.path.join(self.folder, "aktion")))       # verbraucht

    def test_anything_else_is_discarded(self):
        for text in ("reboot\n", "neustart; rm -rf /\n", "NEUSTART", "", "x" * 5000, "neustart\nherunterfahren\n"):
            self.write(text)
            self.assertIsNone(self.apply()[0], text[:20])
        self.assertEqual(self.calls, [])

    def test_old_request_is_discarded_and_not_run_after_boot(self):
        self.write("neustart\n", age=3600)
        self.assertIsNone(self.apply()[0])
        self.assertEqual(self.calls, [])
        self.assertIsNone(self.apply()[0])

    def test_symlinks_are_not_followed(self):
        target = os.path.join(self.base, "ziel")
        with open(target, "w") as handle:
            handle.write("neustart\n")
        os.symlink(target, os.path.join(self.folder, "aktion"))
        self.assertIsNone(self.apply()[0])
        os.unlink(os.path.join(self.folder, "aktion"))
        os.rmdir(self.folder)
        os.symlink(self.base, self.folder)
        self.assertIsNone(self.apply()[0])
        self.assertEqual(self.calls, [])

    def test_no_request_is_not_an_error(self):
        self.assertEqual(self.apply(), (None, "Kein Auftrag."))


if __name__ == "__main__":
    unittest.main()
