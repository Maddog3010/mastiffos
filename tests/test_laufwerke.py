import json
import os
import subprocess
import time
import unittest

from basalt import platten, prognose
from basalt.files import FileError
from .helpers import sandbox

DAY = 86400


def ata(**kw):
    """Beispielausgabe von `smartctl -j -a` für eine Festplatte."""
    attrs = {5: 0, 187: 0, 197: 0, 198: 0, 199: 0}
    attrs.update(kw.pop("attrs", {}))
    data = {"device": {"name": "/dev/sda", "protocol": "ATA"}, "model_name": "Testplatte 4TB", "serial_number": "WX12AB34CD",
            "user_capacity": {"bytes": 4_000_787_030_016}, "rotation_rate": 5400, "smart_status": {"passed": True},
            "temperature": {"current": 38}, "power_on_time": {"hours": 17_520},
            "ata_smart_attributes": {"table": [{"id": i, "name": "x", "raw": {"value": v}} for i, v in attrs.items()]},
            "ata_smart_self_test_log": {"standard": {"table": [
                {"type": {"string": "Short offline"}, "status": {"passed": True}, "lifetime_hours": 17_500},
                {"type": {"string": "Extended offline"}, "status": {"passed": True}, "lifetime_hours": 17_000}]}}}
    data.update(kw)
    return data


def nvme(**kw):
    log = {"critical_warning": 0, "temperature": 40, "available_spare": 100, "percentage_used": 3,
           "power_on_hours": 1000, "media_errors": 0}
    log.update(kw)
    return {"device": {"protocol": "NVMe"}, "model_name": "Testriegel", "serial_number": "NV1234", "temperature": {"current": 40},
            "smart_status": {"passed": True}, "nvme_smart_health_information_log": log,
            "user_capacity": {"bytes": 500_107_862_016}}


class RatingTests(unittest.TestCase):
    def test_healthy_disk(self):
        r = platten.bewerten(ata())
        self.assertEqual(r["zustand"], "gesund")
        self.assertEqual(r["art"], "Festplatte")
        self.assertEqual(r["temperatur"], 38)
        self.assertEqual(r["jahre"], 2.0)
        self.assertEqual(r["tests"]["kurz"], {"ok": True, "vor_stunden": 20})
        self.assertEqual(r["seriennummer_ende"], "34CD")      # nur ein kurzer Rest der Nummer
        self.assertNotIn("WX12AB34CD", json.dumps(r))

    def test_pending_sectors_in_plain_words(self):
        r = platten.bewerten(ata(attrs={197: 8}))
        self.assertEqual(r["zustand"], "beobachten")
        self.assertIn("8 Stellen", r["hinweise"][0]["text"])
        self.assertIn("Sichere", r["hinweise"][0]["text"])

    def test_many_bad_sectors_is_critical(self):
        self.assertEqual(platten.bewerten(ata(attrs={197: 10}))["zustand"], "kritisch")
        self.assertEqual(platten.bewerten(ata(attrs={5: 50}))["zustand"], "kritisch")
        self.assertEqual(platten.bewerten(ata(attrs={5: 3}))["zustand"], "beobachten")

    def test_failed_self_assessment_and_test(self):
        self.assertEqual(platten.bewerten(ata(smart_status={"passed": False}))["zustand"], "kritisch")
        bad = ata()
        bad["ata_smart_self_test_log"]["standard"]["table"][0]["status"]["passed"] = False
        r = platten.bewerten(bad)
        self.assertEqual(r["zustand"], "kritisch")
        self.assertIn("Kurztest", r["hinweise"][0]["text"])

    def test_temperature_limits_follow_setting(self):
        self.assertEqual(platten.bewerten(ata(temperature={"current": 47}))["zustand"], "gesund")
        self.assertEqual(platten.bewerten(ata(temperature={"current": 47}), warn_temp=45)["zustand"], "beobachten")
        self.assertEqual(platten.bewerten(ata(temperature={"current": 52}))["zustand"], "beobachten")
        self.assertEqual(platten.bewerten(ata(temperature={"current": 61}))["zustand"], "kritisch")

    def test_age_warning_from_five_years(self):
        r = platten.bewerten(ata(power_on_time={"hours": 5 * 24 * 365}))
        self.assertEqual(r["zustand"], "beobachten")
        self.assertIn("5 Jahren", r["hinweise"][0]["text"])
        self.assertEqual(platten.bewerten(ata(power_on_time={"hours": 4 * 24 * 365}))["zustand"], "gesund")

    def test_cable_errors(self):
        r = platten.bewerten(ata(attrs={199: 4}))
        self.assertEqual(r["zustand"], "beobachten")
        self.assertIn("Kabel", r["hinweise"][0]["text"])

    def test_nvme(self):
        self.assertEqual(platten.bewerten(nvme())["zustand"], "gesund")
        self.assertEqual(platten.bewerten(nvme())["art"], "NVMe")
        self.assertEqual(platten.bewerten(nvme(percentage_used=85))["zustand"], "beobachten")
        self.assertEqual(platten.bewerten(nvme(percentage_used=95))["zustand"], "kritisch")
        self.assertEqual(platten.bewerten(nvme(critical_warning=4))["zustand"], "kritisch")
        self.assertEqual(platten.bewerten(nvme(media_errors=2))["zustand"], "beobachten")

    def test_ssd_and_garbage(self):
        self.assertEqual(platten.bewerten(ata(rotation_rate=0))["art"], "SSD")
        self.assertIsNone(platten.bewerten("kaputt"))
        r = platten.bewerten({})
        self.assertEqual(r["zustand"], "gesund")
        weird = ata(power_on_time={"hours": "viel"}, temperature={"current": "heiß"})
        self.assertEqual(platten.bewerten(weird)["zustand"], "gesund")

    def test_worst_state_wins(self):
        r = platten.bewerten(ata(attrs={197: 8, 5: 60}))
        self.assertEqual(r["zustand"], "kritisch")
        self.assertEqual(len(r["hinweise"]), 2)


class FakeSmartctl:
    def __init__(self, devices, data, standby=()):
        self.devices, self.data, self.standby = devices, data, set(standby)
        self.calls = []

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        assert cmd[0] == "smartctl" and cmd[1] == "-j"
        if "--scan" in cmd:
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"devices": [{"name": d, "type": "sat"} for d in self.devices]}), "")
        device = cmd[-1]
        if "-t" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "{}", "")
        if device in self.standby:
            out = {"smartctl": {"messages": [{"string": "Device is in STANDBY mode, exit(2)"}]}}
            return subprocess.CompletedProcess(cmd, 2, json.dumps(out), "")
        return subprocess.CompletedProcess(cmd, 0, json.dumps(self.data[device]), "")


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)

    def status(self):
        with open(os.path.join(self.cfg["status_dir"], "platten.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def test_writes_status_and_starts_due_tests(self):
        fake = FakeSmartctl(["/dev/sda"], {"/dev/sda": ata()})
        message = platten.sammeln(self.cfg, run=fake, now=lambda: 10 ** 9, hour=lambda: 12)
        self.assertIn("1 Platte", message)
        self.assertEqual(self.status()["platten"][0]["geraet"], "/dev/sda")
        started = [c for c in fake.calls if "-t" in c]
        self.assertEqual(len(started), 1)
        self.assertEqual(started[0][started[0].index("-t") + 1], "short")        # lang nur nachts
        fake2 = FakeSmartctl(["/dev/sda"], {"/dev/sda": ata()})
        platten.sammeln(self.cfg, run=fake2, now=lambda: 10 ** 9 + 3600, hour=lambda: 12)
        self.assertEqual([c for c in fake2.calls if "-t" in c], [])             # gerade erst gestartet

    def test_long_test_starts_at_night_after_short_was_done(self):
        fake = FakeSmartctl(["/dev/sda"], {"/dev/sda": ata()})
        platten.sammeln(self.cfg, run=fake, now=lambda: 10 ** 9, hour=lambda: 3)
        platten.sammeln(self.cfg, run=fake, now=lambda: 10 ** 9 + 8 * DAY, hour=lambda: 3)
        kinds = [c[c.index("-t") + 1] for c in fake.calls if "-t" in c]
        self.assertEqual(kinds, ["short", "short"])        # je Lauf nur ein Test
        platten.sammeln(self.cfg, run=fake, now=lambda: 10 ** 9 + 30 * DAY, hour=lambda: 3)
        self.assertEqual([c[c.index("-t") + 1] for c in fake.calls if "-t" in c][-1], "short")

    def test_running_test_is_not_started_again(self):
        busy = ata()
        busy["ata_smart_data"] = {"self_test": {"status": {"value": 249}}}
        fake = FakeSmartctl(["/dev/sda"], {"/dev/sda": busy})
        platten.sammeln(self.cfg, run=fake, now=lambda: 10 ** 9, hour=lambda: 12)
        self.assertEqual([c for c in fake.calls if "-t" in c], [])
        self.assertTrue(self.status()["platten"][0]["test_laeuft"])

    def test_sleeping_disk_keeps_last_values_and_is_not_woken(self):
        platten.sammeln(self.cfg, run=FakeSmartctl(["/dev/sda"], {"/dev/sda": ata()}), now=lambda: 10 ** 9, hour=lambda: 12)
        fake = FakeSmartctl(["/dev/sda"], {}, standby=["/dev/sda"])
        platten.sammeln(self.cfg, run=fake, now=lambda: 10 ** 9 + 4000, hour=lambda: 12)
        disk = self.status()["platten"][0]
        self.assertTrue(disk["schlaeft"])
        self.assertEqual(disk["temperatur"], 38)
        self.assertTrue(all("standby" in c for c in fake.calls if "-a" in c))

    def test_missing_smartctl(self):
        def broken(cmd, **kw):
            raise FileNotFoundError("smartctl")
        message = platten.sammeln(self.cfg, run=broken, now=lambda: 10 ** 9)
        self.assertIn("smartctl", message)
        self.assertFalse(self.status()["smartctl"])

    def test_weird_device_names_are_skipped(self):
        fake = FakeSmartctl(["/dev/sda", "../../etc/passwd", "/dev/sd a; rm -rf /", "-t"], {"/dev/sda": ata()})
        platten.sammeln(self.cfg, run=fake, now=lambda: 10 ** 9, hour=lambda: 12)
        self.assertEqual([p["geraet"] for p in self.status()["platten"]], ["/dev/sda"])

    def test_manual_request_runs_long_test_in_daytime(self):
        service = platten.Platten(self.cfg)
        service.request_test("lang")
        fake = FakeSmartctl(["/dev/sda"], {"/dev/sda": ata()})
        platten.sammeln(self.cfg, run=fake, now=lambda: time.time(), hour=lambda: 12)
        # kurz ist beim ersten Lauf ohnehin fällig und kommt zuerst; der Wunsch ist verbraucht
        self.assertFalse(os.path.exists(os.path.join(service.folder, "aktion")))

    def test_request_must_be_fresh_and_a_known_word(self):
        service = platten.Platten(self.cfg)
        service.request_test("kurz")
        old = time.time() - 600
        os.utime(os.path.join(service.folder, "aktion"), (old, old))
        self.assertIsNone(platten.take_request(self.cfg))
        with open(os.path.join(service.folder, "aktion"), "w") as handle:
            handle.write("rm -rf /\n")
        self.assertIsNone(platten.take_request(self.cfg))
        with self.assertRaises(FileError):
            service.request_test("alles")


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.service = platten.Platten(self.cfg)

    def test_overview_before_first_run(self):
        data = self.service.overview()
        self.assertFalse(data["vorhanden"])
        self.assertEqual(data["schlechteste"], "unbekannt")

    def test_overview_after_run_and_stale(self):
        fake = FakeSmartctl(["/dev/sda", "/dev/sdb"], {"/dev/sda": ata(), "/dev/sdb": ata(attrs={197: 3})})
        platten.sammeln(self.cfg, run=fake, now=lambda: 1000, hour=lambda: 12)
        data = self.service.overview(now=lambda: 1100)
        self.assertEqual(data["schlechteste"], "beobachten")
        self.assertFalse(data["veraltet"])
        self.assertTrue(self.service.overview(now=lambda: 1000 + 5 * 3600)["veraltet"])

    def test_settings_validated(self):
        self.assertEqual(self.service.settings(), platten.DEFAULTS)
        self.service.save_settings({"warn_temp": 45})
        self.assertEqual(self.service.settings()["warn_temp"], 45)
        for bad in ({"warn_temp": 5}, {"warn_temp": "heiß"}, {"kurztest_tage": 0}, {"langtest_tage": True}):
            with self.assertRaises(FileError):
                self.service.save_settings(bad)
        with open(os.path.join(self.cfg["state_dir"], "platten-einstellungen.json"), "w") as handle:
            json.dump({"warn_temp": 9999, "kurztest_tage": -3}, handle)
        self.assertEqual(self.service.settings(), platten.DEFAULTS)       # kaputte Datei: Standardwerte


class ForecastTests(unittest.TestCase):
    NOW = 1_700_000_000

    def line(self, days, per_day, start=1000, total=10_000):
        return [(self.NOW - (days - i) * DAY, start + per_day * i) for i in range(days + 1)]

    def test_linear_growth(self):
        points = self.line(20, 100)
        result = prognose.forecast(points, 10_000, self.NOW)
        self.assertEqual(result["zustand"], "ok")
        self.assertEqual(result["pro_tag"], 100)
        self.assertEqual(result["tage"], 70)             # (10000-3000)/100

    def test_not_enough_data(self):
        self.assertEqual(prognose.forecast([], 100, self.NOW)["zustand"], "zu_wenig_daten")
        self.assertEqual(prognose.forecast(self.line(3, 10), 10 ** 6, self.NOW)["zustand"], "zu_wenig_daten")
        self.assertEqual(prognose.forecast([(self.NOW, 5)] * 10, 100, self.NOW)["zustand"], "zu_wenig_daten")

    def test_shrinking_or_flat(self):
        self.assertEqual(prognose.forecast(self.line(20, -50, start=5000), 10_000, self.NOW)["zustand"], "waechst_nicht")
        self.assertEqual(prognose.forecast(self.line(20, 0), 10_000, self.NOW)["zustand"], "waechst_nicht")

    def test_very_slow_growth_is_not_a_forecast(self):
        self.assertEqual(prognose.forecast(self.line(20, 1), 10 ** 12, self.NOW)["zustand"], "waechst_nicht")

    def test_full(self):
        self.assertEqual(prognose.forecast(self.line(20, 100, start=9000), 10_500, self.NOW)["zustand"], "voll")

    def test_only_recent_values_count(self):
        old = [(self.NOW - 300 * DAY + i * DAY, 10 * i) for i in range(30)]
        recent = self.line(20, 100, start=5000)
        self.assertEqual(prognose.forecast(old + recent, 100_000, self.NOW)["pro_tag"], 100)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        self.history = prognose.Verlauf(os.path.join(self.cfg["state_dir"], "verlauf.json"))

    def test_one_point_per_day(self):
        self.assertTrue(self.history.add(100, now=1000))
        self.assertFalse(self.history.add(200, now=1000 + 3600))
        self.assertTrue(self.history.add(300, now=1000 + 21 * 3600))
        self.assertEqual(self.history.points(), [(1000, 100), (1000 + 21 * 3600, 300)])

    def test_limit_and_survives_garbage(self):
        for i in range(450):
            self.history.add(i, now=1000 + i * DAY)
        self.assertEqual(len(self.history.points()), prognose.MAX_POINTS)
        with open(self.history.path, "w") as handle:
            handle.write("{kaputt")
        self.assertEqual(self.history.points(), [])
        self.assertTrue(self.history.add(5, now=5))


if __name__ == "__main__":
    unittest.main()
