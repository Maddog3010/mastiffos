"""Läuft als root. Liest die Wunschliste und schreibt daraus die Samba-Konfiguration.

Der Datei des Webdienstes wird nicht vertraut: Pfade entstehen nur aus dem
root-eigenen Datenordner und streng geprüften Namen.
"""
import glob
import json
import os
import stat
import subprocess

from . import accounts, shares
from .files import MARKER, NET_TRASH

TEMPLATE = """[{name}]
   path = {path}
   browseable = yes
   guest ok = no
   valid users = {valid}
   read only = yes
{writers}   force user = basalt
   force group = basalt
   create mask = 0660
   directory mask = 0770
   follow symlinks = no
   wide links = no
{recycle}
"""

# Gelöschtes wandert in einen Ordner der Freigabe, statt sofort zu verschwinden.
RECYCLE = """   vfs objects = recycle
   recycle:repository = %s
   recycle:keeptree = yes
   recycle:versions = yes
   recycle:touch = yes
   recycle:directory_mode = 0770
   recycle:exclude = ~$* *.tmp .~lock.*
""" % NET_TRASH


def access_lists(share, users):
    """(darf verbinden, darf schreiben). Administratoren immer beides."""
    admins = ["basalt"] + [u["name"] for u in users if u["aktiv"] and u["rolle"] == "admin"]
    rights = {u["name"]: share["rechte"].get(u["name"]) for u in users if u["aktiv"] and u["rolle"] != "admin"}
    writers = admins + [n for n, r in rights.items() if r == "schreiben"]
    return writers + [n for n, r in rights.items() if r == "lesen"], writers


def read_wishes(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("keine normale Datei")
        raw = handle.read(262145)
    if len(raw) > 262144:
        raise ValueError("Datei zu groß")
    return shares.sanitize(json.loads(raw.decode("utf-8")))


def render(data_dir, wishes, users=(), recycle=False):
    # Ein Passwortwechsel über das Netzwerk darf nie ein Linux-Passwort setzen.
    text = ("# Von MastiffOS erzeugt. Änderungen hier werden überschrieben.\n\n"
            "[global]\n   unix password sync = no\n\n")
    problems = {}
    mounted = os.path.isfile(os.path.join(data_dir, MARKER))
    for share in wishes["freigaben"]:
        if not share["aktiv"]:
            continue
        path = os.path.join(data_dir, share["name"])
        if not mounted:
            problems[share["name"]] = "Datenträger nicht verfügbar"
        elif os.path.islink(path) or not os.path.isdir(path):
            problems[share["name"]] = "Ordner fehlt"
        else:
            valid, writers = access_lists(share, users)
            text += TEMPLATE.format(
                name=share["name"], path=path, valid=" ".join(valid),
                writers="" if share["nur_lesen"] else "   write list = %s\n" % " ".join(writers),
                recycle=RECYCLE if recycle else "")
    return text, problems


def _sections(path):
    """Freigabe -> Inhalt in der bisher gültigen Datei."""
    result, current = {}, None
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle.read().splitlines():
                if line.startswith("[") and line.endswith("]"):
                    current = line[1:-1] if shares.valid_name(line[1:-1]) else None
                    if current:
                        result[current] = ""
                elif current and line.strip():
                    result[current] += line.strip() + "\n"
    except (OSError, ValueError):
        return {}
    return result


def _write(path, text):
    tmp = path + ".neu"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def run(cfg, command=subprocess.run, rounds=5, system=accounts.System):
    """Wiederholt, falls sich die Wünsche während der Übernahme geändert haben."""
    for _ in range(rounds):
        status = _run_once(cfg, command, system)
        try:
            latest = read_wishes(os.path.join(cfg["state_dir"], "freigaben.json"))["rev"]
        except (OSError, ValueError):
            latest = status["rev"]
        users, _error = accounts.read_users(cfg["state_dir"])
        if (latest == status["rev"] and (users["rev"] if users else 0) == status["benutzer_rev"]
                and not accounts.pending(cfg["run_dir"])):
            break
    return status


def _run_once(cfg, command, system):
    recycle = any(glob.glob(pattern) for pattern in cfg["recycle_modules"])
    synced = accounts.sync(cfg, command, system)
    status = {"rev": None, "fehler": None, "probleme": {}, "benutzer_rev": synced["rev"],
              "konten": synced["konten"], "netz_papierkorb": recycle}
    try:
        wishes = read_wishes(os.path.join(cfg["state_dir"], "freigaben.json"))
        status["rev"] = wishes["rev"]
        text, status["probleme"] = render(cfg["data_dir"], wishes, synced["benutzer"], recycle)
        candidate = cfg["smb_conf"] + ".pruefen"
        with open(candidate, "w", encoding="utf-8") as handle:
            handle.write("[global]\n\n" + text)
        try:
            command(["testparm", "-s", candidate], check=True, capture_output=True, timeout=30)
        finally:
            os.unlink(candidate)
        before = _sections(cfg["smb_conf"])
        _write(cfg["smb_conf"], text)
        command(["smbcontrol", "all", "reload-config"], check=True, capture_output=True, timeout=30)
        # beendet Verbindungen zu geänderten und entfernten Freigaben, damit neue Rechte sofort gelten
        after = _sections(cfg["smb_conf"])
        closed = {n for n in before if before[n] != after.get(n)}
        closed |= {s["name"] for s in wishes["freigaben"] if not s["aktiv"]}
        for name in sorted(closed):
            command(["smbcontrol", "smbd", "close-share", name], check=False, capture_output=True, timeout=30)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        status["fehler"] = "Freigaben konnten nicht übernommen werden (%s)." % type(error).__name__
    status["fehler"] = status["fehler"] or synced["fehler"]
    os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
    _write(os.path.join(cfg["status_dir"], "freigaben.json"), json.dumps(status, ensure_ascii=False))
    return status
