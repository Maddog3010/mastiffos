import http.client
import json
import os
import unittest

from .helpers import sandbox
from basalt import events
from . import test_admin


class EventTests(unittest.TestCase):
    def setUp(self):
        self.base, _ = sandbox(self)
        self.now = 1_000
        self.sent = []
        self.log = events.Events(os.path.join(self.base, "e.log"), notify=self.sent.append, clock=lambda: self.now)

    def test_newest_first_and_filter(self):
        for number in range(3):
            self.now += 1
            self.log.add("anmeldung", "a%d" % number, user="anna", address="192.168.1.2")
        self.log.add("fehler", "kaputt")
        self.assertEqual([e["text"] for e in self.log.recent()], ["kaputt", "a2", "a1", "a0"])
        self.assertEqual([e["text"] for e in self.log.recent("anmeldung", 2)], ["a2", "a1"])
        self.assertEqual(self.log.recent()[1]["von"], "anna")

    def test_foreign_text_is_one_clean_line(self):
        self.log.add("anmeldung", "Falsches Passwort für „x\ny\x1b[31m“\r\n" + "z" * 1000, user="a\nb")
        entry = self.log.recent()[0]
        self.assertNotRegex(entry["text"] + entry["von"], r"[\x00-\x1f\x7f]")
        self.assertLessEqual(len(entry["text"]), events.MAX_TEXT)
        with open(self.log.path, encoding="utf-8") as handle:
            self.assertEqual(len(handle.read().splitlines()), 1)

    def test_same_message_not_more_often_than_asked(self):
        self.assertTrue(self.log.add("anmeldung", "falsch", once=("a", 10)))
        self.now += 5
        self.assertFalse(self.log.add("anmeldung", "falsch", once=("a", 10)))
        self.assertTrue(self.log.add("anmeldung", "falsch", once=("b", 10)))
        self.now += 6
        self.assertTrue(self.log.add("anmeldung", "falsch", once=("a", 10)))
        self.assertEqual(len(self.log.recent()), 3)

    def test_only_important_events_notify(self):
        self.log.add("system", "ruhig")
        self.log.add("warnung", "wichtig", mail=True)
        self.assertEqual(self.sent, ["wichtig"])

    def test_notify_failure_never_blocks_logging(self):
        def broken(text):
            raise RuntimeError("Mailserver weg")
        self.log.notify = broken
        self.assertTrue(self.log.add("warnung", "wichtig", mail=True))
        self.assertEqual(len(self.log.recent()), 1)

    def test_file_stays_small(self):
        self.log.add("system", "x")
        with open(self.log.path, "a", encoding="utf-8") as handle:
            handle.write("x" * events.ROTATE_BYTES)
        for number in range(events.KEEP + 3):
            self.log.add("system", "neu%d" % number)
            with open(self.log.path, "a", encoding="utf-8") as handle:
                handle.write("y" * events.ROTATE_BYTES)
        names = sorted(n for n in os.listdir(self.base) if n.startswith("e.log"))
        self.assertEqual(names, ["e.log", "e.log.1", "e.log.2", "e.log.3"])

    def test_damaged_lines_are_skipped(self):
        self.log.add("system", "gut")
        with open(self.log.path, "a", encoding="utf-8") as handle:
            handle.write('{"t": 5, "art": "syst\n[1,2]\n{"t":"x","art":"system","text":"a"}\n')
        self.assertEqual([e["text"] for e in self.log.recent()], ["gut"])

    def test_unreadable_location_does_not_raise(self):
        broken = events.Events(os.path.join(self.base, "gibtsnicht", "e.log"))
        self.assertFalse(broken.add("system", "x"))
        self.assertEqual(broken.recent(), [])

    def test_unknown_kind_is_a_system_event(self):
        self.log.add("boese", "x")
        self.assertEqual(self.log.recent()[0]["art"], "system")


if __name__ == "__main__":
    unittest.main()


class StreamTests(unittest.TestCase):
    def setUp(self):
        self.base, _ = sandbox(self)
        self.log = events.Events(os.path.join(self.base, "e.log"))

    def test_listeners_get_new_events_and_are_limited(self):
        first = self.log.subscribe(limit=2)
        second = self.log.subscribe(limit=2)
        self.assertIsNone(self.log.subscribe(limit=2))
        self.log.add("warnung", "neu")
        self.assertEqual(first.get_nowait()["text"], "neu")
        self.assertEqual(second.get_nowait()["art"], "warnung")
        self.log.unsubscribe(second)
        self.assertIsNotNone(self.log.subscribe(limit=2))

    def test_slow_listener_never_blocks(self):
        channel = self.log.subscribe()
        for number in range(80):
            self.assertTrue(self.log.add("system", "e%d" % number))
        self.assertEqual(channel.qsize(), 50)


class StreamApiTests(unittest.TestCase):
    setUp = test_admin.AdminTests.setUp
    call = test_admin.AdminTests.call
    login = test_admin.AdminTests.login
    add_user = test_admin.AdminTests.add_user

    def test_stream_delivers_events_and_is_admin_only(self):
        self.assertEqual(self.call("GET", "/api/strom")[0].status, 401)
        self.login()
        self.add_user("anna")
        admin_cookie = self.cookie
        self.cookie = None
        self.login("anna", "passwort-anna")
        self.assertEqual(self.call("GET", "/api/strom")[0].status, 403)
        self.cookie = admin_cookie
        connection = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=10)
        connection.request("GET", "/api/strom", headers={"Cookie": self.cookie})
        response = connection.getresponse()
        self.assertEqual(response.status, 200)
        self.assertEqual(response.headers.get_content_type(), "text/event-stream")
        self.assertEqual(response.fp.readline(), b"retry: 5000\n")
        response.fp.readline()
        self.app.events.add("fehler", "Platte meldet Fehler")
        line = response.fp.readline().decode("utf-8")
        self.assertTrue(line.startswith("data: "))
        self.assertEqual(json.loads(line[6:])["text"], "Platte meldet Fehler")
        connection.close()
