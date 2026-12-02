"""Läuft als root: gleicht Linux- und Samba-Konten mit der Benutzerliste ab.

Dem Webdienst wird nicht vertraut. Angefasst werden ausschließlich Konten, die
MastiffOS selbst angelegt hat (Gruppe und Kennzeichen), dazu das Samba-Passwort
von „basalt“. Ist die Benutzerliste unlesbar, wird nichts gelöscht.
"""
import grp
import json
import os
import pwd
import stat
import subprocess

from . import users

LIMIT = 262144


class System:
    """Abfrage der vorhandenen Linux-Konten (im Test ersetzbar)."""

    @staticmethod
    def exists(name):
        try:
            pwd.getpwnam(name)
        except KeyError:
            return False
        return True

    @staticmethod
    def managed():
        try:
            members = grp.getgrnam(users.GROUP).gr_mem
        except KeyError:
            return set()
        result = set()
        for name in members:
            try:
                entry = pwd.getpwnam(name)
            except KeyError:
                continue
            if entry.pw_gecos.split(",")[0] == users.GECOS and entry.pw_uid != 0 and users.valid_name(name):
                result.add(name)
        return result - {users.MAIN}


def _read(name, limit, dir_fd=None):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("keine normale Datei")
        raw = handle.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Datei zu groß")
    return json.loads(raw.decode("utf-8"))


def read_users(state_dir):
    """(Daten, Fehlertext). Daten sind None, wenn nichts verändert werden darf."""
    try:
        return users.sanitize(_read(os.path.join(state_dir, "benutzer.json"), LIMIT)), None
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError, RecursionError):
        return None, "Die Benutzerliste ist unlesbar."


def pending(run_dir):
    try:
        return any(n.startswith("auftrag-") for n in os.listdir(run_dir))
    except OSError:
        return False


def take_requests(run_dir):
    """Liest und löscht alle Passwort-Aufträge, ältester zuerst."""
    try:
        folder = os.open(run_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return []
    result = []
    try:
        for name in sorted(n for n in os.listdir(folder) if n.startswith("auftrag-"))[:200]:
            try:
                data = _read(name, 8192, dir_fd=folder)
            except (OSError, ValueError, RecursionError):
                data = None
            try:
                os.unlink(name, dir_fd=folder)
            except OSError:
                continue                       # was sich nicht löschen lässt, wird nicht benutzt
            if (isinstance(data, dict) and users.valid_name(data.get("name"))
                    and users.usable_password(data.get("passwort"))):
                result.append((data["name"], data["passwort"]))
    finally:
        os.close(folder)
    return result


def sync(cfg, command=subprocess.run, system=System):
    """Gibt zurück: Benutzer für die Freigaben, Stand je Konto, Revision und Fehler."""
    requests = take_requests(cfg["run_dir"])
    data, error = read_users(cfg["state_dir"])
    result = {"benutzer": [], "konten": {}, "rev": data["rev"] if data else 0, "fehler": error}

    def run(args, **options):
        options.setdefault("check", True)
        if "input" not in options:
            options["stdin"] = subprocess.DEVNULL      # nie auf Eingaben warten
        return command(args, capture_output=True, text=True, encoding="utf-8", timeout=60, **options)

    wanted = data["benutzer"] if data else {}
    managed = set()
    try:
        if wanted:
            run(["groupadd", "--system", "-f", users.GROUP])
        managed = system.managed()
        for name in sorted(wanted):
            if name not in managed and not system.exists(name):
                run(["useradd", "--system", "--user-group", "--no-create-home", "--home-dir", "/nonexistent",
                     "--shell", "/usr/sbin/nologin", "--comment", users.GECOS, "--groups", users.GROUP, name],
                    check=False)
        managed = system.managed()
        if data is not None:                   # nur mit gültiger Liste löschen
            for name in sorted(managed - set(wanted)):
                run(["smbpasswd", "-x", name], check=False)
                run(["userdel", name], check=False)
            managed &= set(wanted)
    except (OSError, subprocess.SubprocessError) as problem:
        result["fehler"] = "Konten konnten nicht abgeglichen werden (%s)." % type(problem).__name__

    for name, password in requests:
        if name != users.MAIN and not (name in wanted and name in managed):
            continue
        try:
            run(["smbpasswd", "-s", "-a", name], input=password + "\n" + password + "\n")
        except (OSError, subprocess.SubprocessError):
            result["fehler"] = "Ein Netzwerkpasswort ließ sich nicht setzen."

    try:
        listed = run(["pdbedit", "-L"]).stdout
        samba = {line.split(":", 1)[0] for line in (listed or "").splitlines()}
    except (OSError, subprocess.SubprocessError):
        samba = None
    for name, item in sorted(wanted.items()):
        if name not in managed:
            result["konten"][name] = "belegt" if system.exists(name) else "fehler"
            continue
        if samba is None:
            result["konten"][name] = "unbekannt"
        elif name not in samba:
            result["konten"][name] = "ohne_passwort"
        else:
            try:
                run(["smbpasswd", "-e" if item["aktiv"] else "-d", name])
                result["konten"][name] = "ok"
            except (OSError, subprocess.SubprocessError):
                result["konten"][name] = "fehler"
        result["benutzer"].append({"name": name, "rolle": item["rolle"], "aktiv": item["aktiv"], "gruppen": item.get("gruppen", [])})
    return result
