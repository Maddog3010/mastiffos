"""Laufwerke verwalten: jede Platte außer der Systemplatte formatieren, dauerhaft einbinden und wieder aushängen.

Der Webdienst bittet nur darum (Datei "aktion"). Der root-Dienst (bin/basalt-laufwerk) nimmt feste Wörter an und prüft
alles selbst gegen lsblk:
    formatieren sdX ext4|btrfs NAME     Platte löschen, eine Partition anlegen, formatieren, einbinden
    einbinden sdX1 NAME                 vorhandenes Dateisystem dauerhaft einbinden
    loesen NAME                         aushängen und aus der Einbindungsliste nehmen
Eingebunden wird unter <Datenordner>/Laufwerke/NAME, das Laufwerk erscheint also als Ordner in "Dateien".
Nie angefasst werden Datenträger, von denen das System läuft, der MastiffOS-Pool und alles, was fremd eingebunden ist.
"""
import json
import os
import re
import shutil
import stat
import subprocess
import threading
import time

from . import pool
from .files import FileError
from .apply import MARKER

DISK = re.compile(r"^(sd[a-z]{1,2}|nvme[0-9]{1,2}n[0-9]{1,2})$")
PART = re.compile(r"^(sd[a-z]{1,2}[0-9]{1,2}|nvme[0-9]{1,2}n[0-9]{1,2}p[0-9]{1,2})$")
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
FORMATE = ("ext4", "btrfs")
EINBINDBAR = ("ext4", "btrfs", "xfs", "exfat", "vfat")
MARKE = "# basalt-laufwerk"
MARKE_ORDNER = "# basalt-ordner"
HEX = re.compile(r"^[0-9a-f]{2,160}$")
FRESH_SECONDS = 300


def _lsblk(run=subprocess.run):
    try:
        out = run(["lsblk", "-J", "-b", "-o", "NAME,SIZE,FSTYPE,LABEL,UUID,MODEL,TRAN,RM,TYPE,MOUNTPOINT"], capture_output=True, text=True, timeout=15)
        data = json.loads(out.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return data.get("blockdevices") if isinstance(data.get("blockdevices"), list) else None


def _flat(node):
    yield node
    for child in node.get("children") or []:
        yield from _flat(child)


def basis(cfg):
    return os.path.join(cfg["data_dir"], "Laufwerke")


def _unser(cfg, mount):
    return bool(mount) and os.path.dirname(str(mount).rstrip("/")) == basis(cfg)


def _flag(value):
    return value in (True, 1, "1")


def laufwerke(cfg, run=subprocess.run):
    """Alle ganzen Datenträger mit Partitionen und der Auskunft, was erlaubt ist. None, wenn lsblk fehlt."""
    nodes = _lsblk(run)
    if nodes is None:
        return None
    result = []
    for disk in nodes:
        name = disk.get("name")
        if disk.get("type") != "disk" or not isinstance(name, str) or not DISK.match(name):
            continue
        members = list(_flat(disk))
        mounts = [(n.get("mountpoint"), n) for n in members if n.get("mountpoint")]
        fremd = [m for m, _ in mounts if not _unser(cfg, m)]
        grund = None
        if any(n.get("label") == pool.LABEL and n.get("fstype") == "btrfs" for n in members):
            grund = "gehört zum MastiffOS-Pool"
        elif fremd:
            grund = "wird vom System benutzt (%s)" % fremd[0]
        try:
            size = int(disk.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        parts = []
        for node in disk.get("children") or []:
            pname = node.get("name")
            if not isinstance(pname, str) or not PART.match(pname):
                continue
            mount = node.get("mountpoint")
            fs = node.get("fstype") or None
            try:
                psize = int(node.get("size") or 0)
            except (TypeError, ValueError):
                psize = 0
            parts.append({"name": pname, "groesse": psize, "format": fs, "bezeichnung": node.get("label") or None, "uuid": node.get("uuid") or None,
                          "eingebunden": mount if _unser(cfg, mount) else None, "fremd": bool(mount) and not _unser(cfg, mount),
                          "einbindbar": not grund and not mount and fs in EINBINDBAR and bool(node.get("uuid"))})
        if not parts and disk.get("fstype") and not grund:   # Datenträger ohne Partitionstabelle
            parts.append({"name": name, "groesse": size, "format": disk.get("fstype"), "bezeichnung": disk.get("label") or None, "uuid": disk.get("uuid") or None,
                          "eingebunden": disk.get("mountpoint") if _unser(cfg, disk.get("mountpoint")) else None, "fremd": False,
                          "einbindbar": not disk.get("mountpoint") and disk.get("fstype") in EINBINDBAR and bool(disk.get("uuid"))})
        art = "USB" if (disk.get("tran") == "usb" or _flag(disk.get("rm"))) else "NVMe" if name.startswith("nvme") else "Festplatte/SSD"
        result.append({"name": name, "bezeichnung": str(disk.get("model") or "").strip() or name, "groesse": size, "art": art, "partitionen": parts,
                       "grund": grund, "formatierbar": not grund and size > 0})
    return result


def _write_json(path, data):
    tmp = path + ".neu"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(tmp, path)


# ------------------------------------------------------------------ root-Dienst
def _fstab_lines(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().splitlines()
    except OSError:
        return []


def _fstab_write(path, lines):
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        mode = 0o644
    tmp = path + ".basalt"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(tmp, path)


def _eintraege(fstab):
    """{name: zeile} der eigenen Einträge; name ist der letzte Teil des Einhängeordners."""
    result = {}
    for line in _fstab_lines(fstab):
        if line.rstrip().endswith(MARKE):
            parts = line.split()
            if len(parts) >= 2:
                result[os.path.basename(parts[1])] = line
    return result


def _optionen(fs, uid, gid):
    base = "defaults,nofail,x-systemd.device-timeout=10"
    if fs in ("exfat", "vfat"):
        base += ",uid=%d,gid=%d,umask=007" % (uid, gid)
    return base


def _einbinden(cfg, run, partition, name, fs, uuid):
    """Trägt das Dateisystem in die Einbindungsliste ein und bindet es ein. Gibt einen Fehlertext oder None zurück."""
    folder = os.path.join(basis(cfg), name)
    fstab = cfg.get("fstab", "/etc/fstab")
    info = os.stat(cfg["data_dir"])
    uid, gid = info.st_uid, info.st_gid
    if name in _eintraege(fstab) or os.path.ismount(folder):
        return "Der Name „%s“ ist schon vergeben." % name
    try:
        os.makedirs(basis(cfg), exist_ok=True)
        os.chown(basis(cfg), uid, gid)
        os.makedirs(folder, exist_ok=True)
        if os.listdir(folder):
            return "Der Ordner „%s“ ist nicht leer." % name
        os.chown(folder, uid, gid)
    except OSError as error:
        return "Ordner ließ sich nicht anlegen: %s" % error.strerror
    line = "UUID=%s %s %s %s 0 0 %s" % (uuid, folder, fs, _optionen(fs, uid, gid), MARKE)
    lines = _fstab_lines(fstab)
    _fstab_write(fstab, lines + [line])
    run(["systemctl", "daemon-reload"], capture_output=True, timeout=60)
    done = run(["mount", folder], capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        _fstab_write(fstab, lines)
        run(["systemctl", "daemon-reload"], capture_output=True, timeout=60)
        try:
            os.rmdir(folder)
        except OSError:
            pass
        return "Einbinden ging nicht: %s" % ((done.stderr or "").strip()[:200] or "unbekannter Fehler")
    if fs not in ("exfat", "vfat"):
        try:
            os.chown(folder, uid, gid)
        except OSError:
            pass
    return None


def _aushaengen(cfg, run, name):
    folder = os.path.join(basis(cfg), name)
    fstab = cfg.get("fstab", "/etc/fstab")
    belegt = sorted(k for k, v in ordner_eintraege(cfg).items() if v["laufwerk"] == name)
    if belegt:
        return "Auf diesem Laufwerk liegen verlagerte Ordner (%s). Erst zurück aufs Hauptlaufwerk holen." % ", ".join(belegt)
    if os.path.ismount(folder):
        done = run(["umount", folder], capture_output=True, text=True, timeout=120)
        if done.returncode != 0:
            return "Aushängen ging nicht (wird das Laufwerk gerade benutzt?)."
    _fstab_write(fstab, [l for l in _fstab_lines(fstab) if not (l.rstrip().endswith(MARKE) and os.path.basename(l.split()[1] if len(l.split()) > 1 else "") == name)])
    run(["systemctl", "daemon-reload"], capture_output=True, timeout=60)
    try:
        os.rmdir(folder)
    except OSError:
        pass
    return None


def _gueltig(parts):
    word = parts[0] if parts else ""
    if word == "formatieren":
        return len(parts) == 4 and bool(DISK.match(parts[1])) and parts[2] in FORMATE and bool(NAME.match(parts[3]))
    if word == "einbinden":
        return len(parts) == 3 and bool(PART.match(parts[1]) or DISK.match(parts[1])) and bool(NAME.match(parts[2]))
    if word == "loesen":
        return len(parts) == 2 and bool(NAME.match(parts[1]))
    if word == "verlagern":
        return len(parts) == 3 and bool(HEX.match(parts[1])) and bool(NAME.match(parts[2]))
    if word == "zurueck":
        return len(parts) == 2 and bool(HEX.match(parts[1]))
    if word == "alle":
        return len(parts) == 2 and bool(NAME.match(parts[1]))
    return False


def _esc(path):
    return path.replace("\\", "\\134").replace(" ", "\\040")


def _unesc(text):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), text)


def ordner_eintraege(cfg):
    """{ordner: laufwerk} der verlagerten Ordner (Bindungen aus der Einbindungsliste), plus ob sie gerade eingebunden sind."""
    result = {}
    base = basis(cfg)
    for line in _fstab_lines(cfg.get("fstab", "/etc/fstab")):
        if not line.rstrip().endswith(MARKE_ORDNER):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        source, target = _unesc(parts[0]), _unesc(parts[1])
        rel = os.path.relpath(source, base)
        drive = rel.split(os.sep)[0] if not rel.startswith("..") else None
        result[os.path.basename(target)] = {"laufwerk": drive, "quelle": source, "ziel": target, "eingebunden": os.path.ismount(target)}
    return result


def _ordnername(text):
    try:
        name = bytes.fromhex(text).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    if not name or len(name) > 60 or name in (".", "..", "Laufwerke", MARKER) or name.startswith(".") or "/" in name \
            or any(ord(c) < 32 or ord(c) == 127 for c in name) or name != name.strip():
        return None
    return name


def kandidaten(cfg):
    """Ordner im Datenordner, die sich auf ein Laufwerk verlagern lassen oder schon verlagert sind."""
    moved = ordner_eintraege(cfg)
    result = []
    try:
        names = sorted(os.listdir(cfg["data_dir"]), key=str.lower)
    except OSError:
        return []
    for name in names:
        path = os.path.join(cfg["data_dir"], name)
        if _ordnername(name.encode("utf-8", "surrogateescape").hex()) is None:
            continue
        if name in moved:
            result.append({"name": name, "laufwerk": moved[name]["laufwerk"], "eingebunden": moved[name]["eingebunden"]})
        elif os.path.isdir(path) and not os.path.islink(path) and not os.path.ismount(path):
            result.append({"name": name, "laufwerk": None, "eingebunden": True})
    return result


def fehlende(cfg):
    """[(schluessel, text)] für Laufwerke und Ordner, die laut Einbindungsliste da sein müssten, aber nicht eingebunden sind."""
    out = []
    for line in _fstab_lines(cfg.get("fstab", "/etc/fstab")):
        if line.rstrip().endswith(MARKE):
            parts = line.split()
            if len(parts) >= 2 and not os.path.ismount(_unesc(parts[1])):
                name = os.path.basename(_unesc(parts[1]))
                out.append(("laufwerk:" + name, "Das Laufwerk „%s“ ist nicht eingebunden (abgezogen, ausgeschaltet oder defekt). Seine Dateien sind nicht erreichbar." % name))
    for name, e in ordner_eintraege(cfg).items():
        if not e["eingebunden"]:
            out.append(("ordner:" + name, "Der Ordner „%s“ liegt auf dem Laufwerk „%s“, das nicht erreichbar ist. Der Ordner erscheint leer, bitte nichts hineinschreiben." % (name, e["laufwerk"] or "?")))
    return out


def _baum(path):
    count = size = 0
    for base, dirs, files in os.walk(path):
        for name in dirs + files:
            try:
                info = os.lstat(os.path.join(base, name))
            except OSError:
                continue
            count += 1
            size += 0 if stat.S_ISDIR(info.st_mode) else info.st_size
    return count, size


def _chattr(run, path, flag):
    try:
        run(["chattr", flag, path], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def _verlagern(cfg, run, ordner, laufwerk, melden):
    """Kopiert den Ordner aufs Laufwerk, prüft ihn und legt ihn per Bindung an seinen alten Platz. Fehlertext oder None."""
    fstab = cfg.get("fstab", "/etc/fstab")
    src = os.path.join(cfg["data_dir"], ordner)
    root = os.path.join(basis(cfg), laufwerk)
    dst = os.path.join(root, ordner)
    if laufwerk not in _eintraege(fstab) or not os.path.ismount(root):
        return "Das Laufwerk „%s“ ist nicht eingebunden." % laufwerk
    if ordner in ordner_eintraege(cfg):
        return "„%s“ liegt schon auf einem Laufwerk." % ordner
    if not os.path.isdir(src) or os.path.islink(src) or os.path.ismount(src):
        return "Der Ordner „%s“ lässt sich nicht verlagern." % ordner
    if os.path.lexists(dst):
        return "Auf dem Laufwerk gibt es schon „%s“." % ordner
    count, size = _baum(src)
    try:
        st = os.statvfs(root)
        if st.f_bavail * st.f_frsize < size * 1.02 + 64 * 2 ** 20:
            return "Auf dem Laufwerk ist nicht genug Platz für „%s“." % ordner
    except OSError:
        return "Der freie Platz auf dem Laufwerk ließ sich nicht prüfen."
    info = os.stat(src)
    melden(zustand="laeuft", text="„%s“ wird kopiert … (nicht gleichzeitig Dateien hineinschreiben)" % ordner)
    try:
        os.makedirs(dst)
        os.chown(dst, info.st_uid, info.st_gid)
        os.chmod(dst, stat.S_IMODE(info.st_mode))
    except OSError as error:
        return "Zielordner ließ sich nicht anlegen: %s" % error.strerror
    done = run(["cp", "-a", "--", src + "/.", dst + "/"], capture_output=True, text=True, timeout=86400)
    if done.returncode != 0 or _baum(dst) != _baum(src):
        shutil.rmtree(dst, ignore_errors=True)
        return "Beim Kopieren von „%s“ stimmt etwas nicht (wurde währenddessen geschrieben?). Es wurde nichts verändert." % ordner
    alt = src + ".vor-verlagerung"
    if os.path.lexists(alt):
        shutil.rmtree(dst, ignore_errors=True)
        return "Es liegt noch ein alter Rest „%s“ im Datenordner." % os.path.basename(alt)
    melden(zustand="laeuft", text="„%s“ wird umgestellt …" % ordner)
    lines = _fstab_lines(fstab)
    try:
        os.rename(src, alt)
        os.mkdir(src)
        os.chown(src, info.st_uid, info.st_gid)
        os.chmod(src, stat.S_IMODE(info.st_mode))
    except OSError as error:
        if os.path.isdir(alt) and not os.path.exists(src):
            os.rename(alt, src)
        shutil.rmtree(dst, ignore_errors=True)
        return "Umstellen ging nicht: %s" % error.strerror
    _chattr(run, src, "+i")
    _fstab_write(fstab, lines + ["%s %s none bind,nofail,x-systemd.requires-mounts-for=%s 0 0 %s" % (_esc(dst), _esc(src), _esc(root), MARKE_ORDNER)])
    run(["systemctl", "daemon-reload"], capture_output=True, timeout=60)
    mounted = run(["mount", src], capture_output=True, text=True, timeout=120)
    if mounted.returncode != 0 or _baum(src) != _baum(alt):
        if mounted.returncode == 0:
            run(["umount", src], capture_output=True, timeout=120)
        _fstab_write(fstab, lines)
        run(["systemctl", "daemon-reload"], capture_output=True, timeout=60)
        try:
            _chattr(run, src, "-i")
            os.rmdir(src)
            os.rename(alt, src)
        except OSError:
            pass
        shutil.rmtree(dst, ignore_errors=True)
        return "Das Einbinden von „%s“ ging nicht. Alles ist wie vorher." % ordner
    shutil.rmtree(alt, ignore_errors=True)
    return None


def _zurueck(cfg, run, ordner, melden):
    fstab = cfg.get("fstab", "/etc/fstab")
    e = ordner_eintraege(cfg).get(ordner)
    if not e:
        return "„%s“ ist nicht auf einem Laufwerk." % ordner
    src, dst = e["ziel"], e["quelle"]
    if not e["eingebunden"] or not os.path.isdir(dst):
        return "Das Laufwerk ist gerade nicht erreichbar. Erst anstecken, dann zurückholen."
    count, size = _baum(dst)
    try:
        st = os.statvfs(cfg["data_dir"])
        if st.f_bavail * st.f_frsize < size * 1.02 + 64 * 2 ** 20:
            return "Auf dem Hauptlaufwerk ist nicht genug Platz für „%s“." % ordner
    except OSError:
        return "Der freie Platz ließ sich nicht prüfen."
    info = os.stat(dst)
    tmp = src + ".rueckholen"
    if os.path.lexists(tmp):
        return "Es liegt noch ein Rest „%s“ im Datenordner." % os.path.basename(tmp)
    melden(zustand="laeuft", text="„%s“ wird zurückkopiert …" % ordner)
    os.makedirs(tmp)
    os.chown(tmp, info.st_uid, info.st_gid)
    os.chmod(tmp, stat.S_IMODE(info.st_mode))
    done = run(["cp", "-a", "--", dst + "/.", tmp + "/"], capture_output=True, text=True, timeout=86400)
    if done.returncode != 0 or _baum(tmp) != _baum(dst):
        shutil.rmtree(tmp, ignore_errors=True)
        return "Beim Zurückkopieren stimmt etwas nicht. Es wurde nichts verändert."
    um = run(["umount", src], capture_output=True, text=True, timeout=120)
    if um.returncode != 0:
        shutil.rmtree(tmp, ignore_errors=True)
        return "Aushängen ging nicht (wird der Ordner gerade benutzt?). Es wurde nichts verändert."
    lines = [l for l in _fstab_lines(fstab) if not (l.rstrip().endswith(MARKE_ORDNER) and _unesc(l.split()[1] if len(l.split()) > 1 else "") == src)]
    _fstab_write(fstab, lines)
    run(["systemctl", "daemon-reload"], capture_output=True, timeout=60)
    try:
        _chattr(run, src, "-i")
        os.rmdir(src)
        os.rename(tmp, src)
    except OSError as error:
        return "Umstellen ging nicht: %s (Die Daten liegen in „%s“)." % (error.strerror, os.path.basename(tmp))
    shutil.rmtree(dst, ignore_errors=True)
    return None


def apply(cfg, run=subprocess.run, now=time.time):
    folder = os.path.join(cfg["state_dir"], "laufwerk-auftrag")
    status = os.path.join(cfg["status_dir"], "laufwerk.json")

    def melden(**werte):
        _write_json(status, dict(werte, zeit=now()))

    try:
        fd = os.open(os.path.join(folder, "aktion"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return "Kein Auftrag."
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        raw = handle.read(256) if stat.S_ISREG(info.st_mode) else b""
    try:
        os.unlink(os.path.join(folder, "aktion"))
    except OSError:
        pass
    parts = raw.decode("ascii", "replace").split()
    word = parts[0] if parts else ""
    ok = now() - info.st_mtime <= FRESH_SECONDS and _gueltig(parts)
    if not ok:
        melden(zustand="fehler", text="Ungültiger Auftrag.")
        return "Ungültiger Auftrag."
    melden(zustand="laeuft", text="Wird ausgeführt …")
    if word in ("verlagern", "zurueck", "alle"):
        if word == "alle":
            namen = [k["name"] for k in kandidaten(cfg) if not k["laufwerk"]]
            fehler = None if namen else "Es gibt keine Ordner zum Verlagern."
            for n in namen:
                fehler = fehler or _verlagern(cfg, run, n, parts[1], melden)
        else:
            n = _ordnername(parts[1])
            fehler = "Ungültiger Ordner." if n is None else _verlagern(cfg, run, n, parts[2], melden) if word == "verlagern" else _zurueck(cfg, run, n, melden)
        melden(zustand="fehler" if fehler else "fertig", text=fehler or "Fertig. Die Ordner liegen jetzt dort, sind aber wie gewohnt erreichbar." if word != "zurueck" else fehler or "Fertig. Der Ordner liegt wieder auf dem Hauptlaufwerk.")
        return fehler or "Fertig."
    found = laufwerke(cfg, run) or []
    if word == "loesen":
        fehler = None if parts[1] in _eintraege(cfg.get("fstab", "/etc/fstab")) else "Dieses Laufwerk wurde nicht von MastiffOS eingebunden."
        fehler = fehler or _aushaengen(cfg, run, parts[1])
        melden(zustand="fehler" if fehler else "fertig", text=fehler or "Das Laufwerk ist ausgehängt. Es kann jetzt abgezogen werden.")
        return fehler or "Fertig."
    if word == "einbinden":
        target = None
        for d in found:
            for p in d["partitionen"]:
                if p["name"] == parts[1]:
                    target = p
        if not target or not target["einbindbar"]:
            melden(zustand="fehler", text="Diese Partition darf nicht eingebunden werden.")
            return "Abgelehnt."
        fehler = _einbinden(cfg, run, parts[1], parts[2], target["format"], target["uuid"])
        melden(zustand="fehler" if fehler else "fertig", text=fehler or "Eingebunden. Das Laufwerk erscheint unter „Dateien“ im Ordner Laufwerke/%s." % parts[2])
        return fehler or "Fertig."
    # formatieren
    disk, fs, name = parts[1], parts[2], parts[3]
    entry = next((d for d in found if d["name"] == disk), None)
    if not entry or not entry["formatierbar"]:
        text = "Dieser Datenträger darf nicht gelöscht werden: %s." % (entry["grund"] if entry and entry["grund"] else "nicht gefunden")
        melden(zustand="fehler", text=text)
        return text
    if name in _eintraege(cfg.get("fstab", "/etc/fstab")) and not any(p["eingebunden"] and os.path.basename(p["eingebunden"]) == name for p in entry["partitionen"]):
        melden(zustand="fehler", text="Der Name „%s“ ist schon vergeben." % name)
        return "Name vergeben."
    for p in entry["partitionen"]:
        if p["eingebunden"]:
            fehler = _aushaengen(cfg, run, os.path.basename(p["eingebunden"]))
            if fehler:
                melden(zustand="fehler", text=fehler)
                return fehler
    device = "/dev/" + disk
    melden(zustand="laeuft", text="Platte wird gelöscht und aufgeteilt …")
    steps = [(["wipefs", "-a", device], None),
             (["sfdisk", "--wipe", "always", "--wipe-partitions", "always", device], "label: gpt\n,,L\n"),
             (["partprobe", device], None), (["udevadm", "settle", "--timeout=30"], None)]
    for args, text in steps:
        done = run(args, input=text, capture_output=True, text=True, timeout=300)
        if done.returncode != 0 and args[0] in ("wipefs", "sfdisk"):
            melden(zustand="fehler", text="Aufteilen ging nicht: %s" % ((done.stderr or "").strip()[:200] or args[0]))
            return "Fehler."
    part = disk + ("p1" if disk.startswith("nvme") else "1")
    melden(zustand="laeuft", text="Formatiere mit %s …" % fs)
    mk = ["mkfs.ext4", "-F", "-L", name, "/dev/" + part] if fs == "ext4" else ["mkfs.btrfs", "-f", "-L", name, "/dev/" + part]
    done = run(mk, capture_output=True, text=True, timeout=3600)
    if done.returncode != 0:
        melden(zustand="fehler", text="Formatieren ging nicht: %s" % ((done.stderr or "").strip()[:200] or mk[0]))
        return "Fehler."
    run(["udevadm", "settle", "--timeout=30"], capture_output=True, timeout=60)
    uuid = None
    for d in laufwerke(cfg, run) or []:
        for p in d["partitionen"]:
            if p["name"] == part:
                uuid = p["uuid"]
    if not uuid:
        melden(zustand="fehler", text="Formatiert, aber die Kennung ließ sich nicht lesen. Bitte das Laufwerk unter „Einbinden“ erneut versuchen.")
        return "Fehler."
    fehler = _einbinden(cfg, run, part, name, fs, uuid)
    melden(zustand="fehler" if fehler else "fertig", text=fehler or "Fertig. Das Laufwerk erscheint unter „Dateien“ im Ordner Laufwerke/%s." % name)
    return fehler or "Fertig."


# ------------------------------------------------------------------ Webdienst
class Laufwerke:
    def __init__(self, cfg, run=subprocess.run):
        self.cfg, self.run = cfg, run
        self.folder = os.path.join(cfg["state_dir"], "laufwerk-auftrag")
        self.status_file = os.path.join(cfg["status_dir"], "laufwerk.json")
        self._lock = threading.Lock()

    def overview(self):
        found = laufwerke(self.cfg, self.run)
        last = None
        try:
            with open(self.status_file, encoding="utf-8") as handle:
                last = json.load(handle)
        except (OSError, ValueError):
            pass
        if last and time.time() - last.get("zeit", 0) > 3600:
            last = None
        drives = []
        for name in sorted(_eintraege(self.cfg.get("fstab", "/etc/fstab"))):
            point = os.path.join(basis(self.cfg), name)
            entry = {"name": name, "eingebunden": os.path.ismount(point), "frei": None, "gesamt": None}
            if entry["eingebunden"]:
                try:
                    st = os.statvfs(point)
                    entry["frei"], entry["gesamt"] = st.f_bavail * st.f_frsize, st.f_blocks * st.f_frsize
                except OSError:
                    pass
            drives.append(entry)
        return {"erkennung": found is not None, "laufwerke": found or [], "root": last, "eingebunden": drives, "ordner": kandidaten(self.cfg),
                "fehlt": [t for _, t in fehlende(self.cfg)]}

    def _auftrag(self, text):
        with self._lock:
            try:
                os.unlink(self.status_file)
            except OSError:
                pass
            os.makedirs(self.folder, mode=0o700, exist_ok=True)
            fd = os.open(os.path.join(self.folder, "aktion"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="ascii") as handle:
                handle.write(text + "\n")

    def _name(self, name):
        if not isinstance(name, str) or not NAME.match(name):
            raise FileError("Der Name darf nur Buchstaben, Ziffern, - und _ enthalten (höchstens 32 Zeichen).")
        if name.lower() in ("lost+found",):
            raise FileError("Dieser Name ist nicht erlaubt.")
        return name

    def formatieren(self, disk, fs, name, bestaetigung):
        if not isinstance(disk, str) or not DISK.match(disk) or fs not in FORMATE:
            raise FileError("Ungültige Angabe.")
        name = self._name(name)
        if bestaetigung != disk:
            raise FileError("Die Bestätigung stimmt nicht. Bitte die Kennung genau eintippen.")
        entry = next((d for d in (laufwerke(self.cfg, self.run) or []) if d["name"] == disk), None)
        if not entry or not entry["formatierbar"]:
            raise FileError("Dieser Datenträger darf nicht gelöscht werden." + (" (%s)" % entry["grund"] if entry and entry["grund"] else ""), 409)
        self._auftrag("formatieren %s %s %s" % (disk, fs, name))

    def einbinden(self, partition, name):
        if not isinstance(partition, str) or not (PART.match(partition) or DISK.match(partition)):
            raise FileError("Ungültige Angabe.")
        name = self._name(name)
        ok = any(p["name"] == partition and p["einbindbar"] for d in (laufwerke(self.cfg, self.run) or []) for p in d["partitionen"])
        if not ok:
            raise FileError("Diese Partition lässt sich nicht einbinden.", 409)
        self._auftrag("einbinden %s %s" % (partition, name))

    def _ordner(self, name, soll_verlagert):
        if not isinstance(name, str):
            raise FileError("Ungültige Angabe.")
        k = next((x for x in kandidaten(self.cfg) if x["name"] == name), None)
        if not k or (k["laufwerk"] is not None) != soll_verlagert:
            raise FileError("Dieser Ordner lässt sich nicht verlagern." if not soll_verlagert else "Dieser Ordner liegt nicht auf einem Laufwerk.", 409)
        return name.encode("utf-8").hex()

    def verlagern(self, ordner, laufwerk):
        hexed = self._ordner(ordner, False)
        laufwerk = self._name(laufwerk)
        if laufwerk not in _eintraege(self.cfg.get("fstab", "/etc/fstab")) or not os.path.ismount(os.path.join(basis(self.cfg), laufwerk)):
            raise FileError("Dieses Laufwerk ist nicht eingebunden.", 409)
        self._auftrag("verlagern %s %s" % (hexed, laufwerk))

    def alle_verlagern(self, laufwerk):
        laufwerk = self._name(laufwerk)
        if laufwerk not in _eintraege(self.cfg.get("fstab", "/etc/fstab")) or not os.path.ismount(os.path.join(basis(self.cfg), laufwerk)):
            raise FileError("Dieses Laufwerk ist nicht eingebunden.", 409)
        self._auftrag("alle %s" % laufwerk)

    def zurueck(self, ordner):
        self._auftrag("zurueck %s" % self._ordner(ordner, True))

    def loesen(self, name):
        name = self._name(name)
        self._auftrag("loesen %s" % name)
