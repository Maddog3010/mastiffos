"""NFS-Freigaben (für Linux-Rechner im Heimnetz). Läuft als root, Teil der Übernahme der Freigaben.

NFS kennt hier keine Anmeldung: wer die erlaubte Adresse hat, kommt herein. Darum gibt es nur ausdrücklich
eingetragene IP-Adressen oder Netze (keine Namen, keine Platzhalter), standardmäßig nur lesend. Alle Zugriffe
arbeiten als Benutzer „basalt“ (all_squash), genau wie bei Samba.
"""
import os
import pwd
import subprocess

from .files import MARKER
from .shares import clean_clients, valid_name
from .files import FileError

HEADER = "# Von MastiffOS erzeugt. Änderungen hier werden überschrieben.\n"
OPTIONS = "%s,sync,no_subtree_check,all_squash,anonuid=%d,anongid=%d,secure"


def render(data_dir, wishes, uid, gid):
    """(Text, Liste der exportierten Freigaben). Nichts wird exportiert, was nicht eindeutig sicher ist."""
    lines, names = [], []
    if not os.path.isfile(os.path.join(data_dir, MARKER)):
        return "", names
    for share in wishes["freigaben"]:
        path = os.path.join(data_dir, share["name"])
        if not share["aktiv"] or not share.get("nfs") or not valid_name(share["name"]) or " " in path or "\\" in path:
            continue
        if os.path.islink(path) or not os.path.isdir(path):
            continue
        try:
            clients = clean_clients(share["nfs"])
        except FileError:
            continue
        mode = "rw" if share.get("nfs_schreiben") and not share["nur_lesen"] else "ro"
        options = OPTIONS % (mode, uid, gid)
        lines.append("%s %s" % (path, " ".join("%s(%s)" % (c, options) for c in clients)))
        names.append(share["name"])
    return (HEADER + "\n".join(lines) + "\n") if lines else "", names


def sync(cfg, run, wishes, ids=None):
    """Schreibt die Exportliste und lädt sie. Fehler stören die Samba-Übernahme nie."""
    possible = os.access(cfg["exportfs"], os.X_OK)
    result = {"moeglich": possible, "freigaben": [], "fehler": None}
    path = cfg["nfs_datei"]
    try:
        entry = ids or pwd.getpwnam("basalt")
        text, names = render(cfg["data_dir"], wishes, entry.pw_uid, entry.pw_gid)
        if not possible:
            if text:
                result["fehler"] = "Es fehlt das Paket nfs-kernel-server. Nachholen: sudo apt install nfs-kernel-server"
            return result
        if text:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + ".neu"
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
            run(["systemctl", "enable", "--now", "nfs-server.service"], check=False, capture_output=True, timeout=60)
        elif os.path.exists(path):
            os.unlink(path)
        else:
            return result
        run([cfg["exportfs"], "-ra"], check=True, capture_output=True, timeout=60)
        result["freigaben"] = names
    except (OSError, KeyError, subprocess.SubprocessError) as error:
        result["fehler"] = "NFS ließ sich nicht übernehmen (%s)." % type(error).__name__
    return result
