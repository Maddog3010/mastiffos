import io
import json
import os
import subprocess
import tarfile
import unittest

from .helpers import PASSWORD, sandbox
from . import test_api as api
import build
from basalt import config, update
from basalt.files import FileError

NEXT = "%d.%d.%d" % tuple(n + (i == 2) for i, n in enumerate(update.version_tuple(config.VERSION)))


def keypair(base, name="release"):
    key = os.path.join(base, name + ".key")
    subprocess.run(["openssl", "genpkey", "-algorithm", "ed25519", "-out", key], check=True, capture_output=True)
    return key


def package(base, cfg, version=NEXT, key=None):
    """Baut eine echte Update-Datei und hinterlegt beim ersten Mal den öffentlichen Schlüssel."""
    own = os.path.join(base, "release.key")
    if not os.path.exists(own):
        keypair(base)
        with open(cfg["key_file"], "wb") as handle:
            handle.write(subprocess.run(["openssl", "pkey", "-in", own, "-pubout"], check=True,
                                        capture_output=True).stdout)
    target = build.build(key or own, version, ["Test"], os.path.join(base, "paket-%s.sh" % version))
    with open(target, "rb") as handle:
        return handle.read()


class UpdateTests(unittest.TestCase):
    def setUp(self):
        self.base, self.cfg = sandbox(self)
        os.makedirs(os.path.join(self.cfg["app_dir"]))
        with open(os.path.join(self.cfg["app_dir"], "alt.txt"), "w") as handle:
            handle.write("alt")
        self.web = update.Updates(self.cfg, __import__("threading").Lock())
        self.data = package(self.base, self.cfg)
        self.ran = []

    def put(self, data):
        return self.web.save(io.BytesIO(data), len(data))

    def installer(self, results):
        codes = iter(results)

        def run(args, **kwargs):
            if args[0] == "openssl":
                return subprocess.run(args, **kwargs)
            with open(os.path.join(os.path.dirname(args[1]), "basalt", "config.py") if os.path.exists(
                    os.path.join(os.path.dirname(args[1]), "basalt")) else os.devnull) as handle:
                self.ran.append((os.path.dirname(args[1]), handle.read()))
            return subprocess.CompletedProcess(args, next(codes))
        return run

    def test_accepts_signed_newer_file(self):
        self.assertEqual(self.put(self.data), {"version": NEXT, "neu": ["Test"]})
        self.assertEqual(self.web.overview()["bereit"]["version"], NEXT)
        _, info = update.inspect(self.data, self.cfg["key_file"])
        self.assertEqual(info["version"], NEXT)

    def test_rejects_changed_foreign_and_old_files(self):
        payload, signature = update.split(self.data)
        marker = self.data.index(b"__PAKET__\n") + 10 + 400
        changed = self.data[:marker] + (b"A" if self.data[marker:marker + 1] != b"A" else b"B") + self.data[marker + 1:]
        foreign = package(self.base, self.cfg, key=keypair(self.base, "fremd"))
        old, same = package(self.base, self.cfg, "0.0.9"), package(self.base, self.cfg, config.VERSION)
        for bad in (changed, foreign, old, same, b"#!/bin/sh\nrm -rf /\n", self.data[:-200], b""):
            with self.assertRaises(FileError):
                self.put(bad)
            self.assertIsNone(self.web.overview()["bereit"])
        with self.assertRaises(FileError):
            self.web.request_install()

    def test_only_signed_part_matters(self):
        outer = self.data.replace(b"set -euo pipefail", b"touch /tmp/fremd", 1)
        _, info = update.inspect(outer, self.cfg["key_file"])
        self.assertEqual(info["version"], NEXT)

    def test_install(self):
        self.put(self.data)
        self.web.request_install()
        self.assertTrue(self.web.running())
        state, _ = update.apply(self.cfg, run=self.installer([0]))
        self.assertEqual(state, "fertig")
        self.assertIn('VERSION = "%s"' % NEXT, self.ran[0][1])
        self.assertFalse(self.web.running())
        self.assertFalse(os.path.exists(self.web.file))

    def test_rollback(self):
        self.put(self.data)
        state, message = update.apply(self.cfg, run=self.installer([1, 0]))
        self.assertEqual(state, "fehler")
        self.assertIn("wiederhergestellt", message)
        self.assertEqual(self.ran[1][0], self.cfg["app_dir"] + ".alt")
        self.assertTrue(os.path.isfile(os.path.join(self.ran[1][0], "alt.txt")))

    def test_rollback_fails_too(self):
        self.put(self.data)
        self.assertIn("fehlgeschlagen", update.apply(self.cfg, run=self.installer([1, 1]))[1])

    def test_root_checks_again(self):
        self.put(self.data)
        with open(self.web.file, "wb") as handle:         # Webdienst übernommen: Datei getauscht
            handle.write(package(self.base, self.cfg, key=keypair(self.base, "fremd")))
        state, message = update.apply(self.cfg, run=self.installer([]))
        self.assertEqual((state, self.ran), ("fehler", []))
        self.assertIn("Signatur", message)
        os.symlink("/etc/shadow", self.web.file)
        self.assertEqual(update.apply(self.cfg, run=self.installer([]))[0], "fehler")
        self.assertTrue(os.path.exists("/etc/shadow"))

    def test_root_without_file_keeps_last_result(self):
        self.put(self.data)
        update.apply(self.cfg, run=self.installer([0]))
        before = self.web.status()
        self.assertEqual(update.apply(self.cfg, run=self.installer([]))[0], "fehler")
        self.assertEqual(self.web.status(), before)

    def test_root_ignores_linked_folder(self):
        other = os.path.join(self.base, "fremder-ordner")
        os.makedirs(other)
        with open(os.path.join(other, "datei"), "w") as handle:
            handle.write("wichtig")
        os.makedirs(self.cfg["state_dir"], exist_ok=True)
        os.symlink(other, self.web.dir)
        self.assertEqual(update.apply(self.cfg, run=self.installer([]))[0], "fehler")
        self.assertTrue(os.path.exists(os.path.join(other, "datei")))

    def test_root_refuses_downgrade(self):
        os.makedirs(self.web.dir)
        with open(self.web.file, "wb") as handle:
            handle.write(package(self.base, self.cfg, "0.0.9"))
        self.assertEqual(update.apply(self.cfg, run=self.installer([]))[0], "fehler")
        self.assertEqual(self.ran, [])

    def test_no_dangerous_entries(self):
        for name, kind in (("../x", tarfile.REGTYPE), ("/x", tarfile.REGTYPE), ("l", tarfile.SYMTYPE)):
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
                info = tarfile.TarInfo(name)
                info.type, info.linkname = kind, "/etc"
                archive.addfile(info, io.BytesIO())
            with self.assertRaises(update.UpdateError, msg=name):
                update.extract(buffer.getvalue(), self.base)


class UpdateApiTests(api.ApiTests):
    def test_update_endpoints(self):
        data = package(self.base, self.cfg)
        self.assertEqual(self.call("GET", "/api/updates")[0].status, 401)
        self.assertEqual(self.call("POST", "/api/updates/upload", raw=data)[0].status, 401)
        self.assertEqual(self.call("POST", "/api/updates/install", {"passwort": PASSWORD})[0].status, 401)
        self.login()
        response, info = self.call("POST", "/api/updates/upload", raw=data)
        self.assertEqual((response.status, info["version"]), (200, NEXT))
        self.assertEqual(self.call("POST", "/api/updates/install", {"passwort": "falsch"})[0].status, 403)
        self.assertFalse(os.path.exists(os.path.join(self.cfg["state_dir"], "update", "installieren")))
        self.assertEqual(self.call("POST", "/api/updates/install", {"passwort": PASSWORD})[0].status, 200)
        self.assertTrue(self.call("GET", "/api/updates")[1]["laeuft"])
        self.assertEqual(self.call("POST", "/api/updates/upload", raw=data)[0].status, 409)
        self.assertEqual(self.call("POST", "/api/updates/discard", {})[0].status, 409)
        self.assertEqual(self.call("GET", "/api/status")[0].status, 200)

    def test_storage(self):
        self.login()
        data = self.call("GET", "/api/storage")[1]
        self.assertTrue(data["volumes"])
        self.assertIn("kerne", self.call("GET", "/api/status")[1])


for _name in [n for n in dir(api.ApiTests) if n.startswith("test_")]:
    setattr(UpdateApiTests, _name, None)      # die laufen schon in test_api.py
