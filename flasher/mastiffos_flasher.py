#!/usr/bin/env python3
"""MastiffOS Flasher: schreibt Raspberry Pi OS auf eine SD-Karte oder einen USB-Stick und bereitet sie für MastiffOS vor.

    sudo python3 mastiffos_flasher.py            Mac/Linux:  Assistent im Browser (Schreiben braucht Administratorrechte)
    python3 mastiffos_flasher.py                 Windows:    in einer Eingabeaufforderung "als Administrator"
    python3 mastiffos_flasher.py --liste         zeigt nur die gefundenen Medien
    python3 mastiffos_flasher.py --vorbereiten PFAD [Optionen]   nur eine schon beschriebene Boot-Partition vorbereiten

Nur Python 3 wird gebraucht. Der Assistent läuft auf diesem Rechner (127.0.0.1) und sendet nichts ins Internet,
außer dass Raspberry Pi OS und die neueste MastiffOS-Version heruntergeladen werden.
Sicherheit: Es werden nur wechselbare Medien angeboten, nie die Systemplatte. Vor dem Schreiben muss die Kennung des Mediums
(z. B. disk4, sdb, 3) eingetippt werden, und der Rechner prüft sie unmittelbar vor dem Schreiben noch einmal.
"""
import argparse
import hashlib
import http.server
import json
import lzma
import os
import platform
import plistlib
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser

HIER = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HIER)
IMAGE = os.path.join(ROOT, "image")
sys.path.insert(0, IMAGE)
import karte  # noqa: E402

OS_LISTE = "https://downloads.raspberrypi.com/os_list_imagingutility_v4.json"
OS_NAME = "Raspberry Pi OS Lite (64-bit)"
MASTIFF = "https://github.com/Maddog3010/mastiffos/releases/latest/download/"
CACHE = os.path.join(os.path.expanduser("~"), ".mastiffos-flasher")
BLOCK = 4 * 1024 * 1024
MIN_RESERVE = 512 * 1024 * 1024        # Platz über die Größe des Images hinaus
MAX_MEDIUM = 2 * 1024 ** 4
SHA = re.compile(r"[0-9a-f]{64}")


class Fehler(Exception):
    pass


class Abbruch(Exception):
    pass


# ------------------------------------------------------------------ Medien erkennen
def medium(kennung, pfad, name, groesse, bus="", entfernbar=False, system=False, eingehaengt=(), intern=False):
    return {"id": kennung, "pfad": pfad, "name": name or "Unbekannt", "groesse": int(groesse or 0), "bus": bus or "",
            "entfernbar": bool(entfernbar), "system": bool(system), "intern": bool(intern), "eingehaengt": list(eingehaengt)}


def aus_diskutil(liste, infos, system_disk):
    """liste: plist von `diskutil list -plist external physical`, infos: {disk: plist von `diskutil info -plist disk`}."""
    result = []
    for disk in liste.get("WholeDisks", []):
        info = infos.get(disk) or {}
        removable = bool(info.get("Removable") or info.get("RemovableMedia") or info.get("Ejectable")) or info.get("BusProtocol") in ("USB", "Secure Digital")
        result.append(medium(disk, "/dev/r" + disk, info.get("MediaName") or info.get("IORegistryEntryName"), info.get("TotalSize") or info.get("Size"),
                             info.get("BusProtocol"), removable, disk == system_disk, [], info.get("Internal") is True and info.get("BusProtocol") not in ("USB", "Secure Digital")))
    return result


def aus_lsblk(text):
    data = json.loads(text)
    result = []

    def punkte(node):
        found = [m for m in (node.get("mountpoints") or [node.get("mountpoint")]) if m]
        for child in node.get("children") or []:
            found += punkte(child)
        return found

    for node in data.get("blockdevices", []):
        if node.get("type") != "disk":
            continue
        mounts = punkte(node)
        name = node.get("name", "")
        bus = node.get("tran") or ("mmc" if name.startswith("mmcblk") else "")
        removable = bool(node.get("rm") in (True, 1, "1")) or bool(node.get("hotplug") in (True, 1, "1")) or bus in ("usb", "mmc")
        system = any(m == "/" or m.startswith("/boot") or m in ("/usr", "/var", "/home") for m in mounts)
        result.append(medium(name, node.get("path") or "/dev/" + name, " ".join(x for x in (node.get("vendor"), node.get("model")) if x).strip(),
                             node.get("size"), bus, removable, system, mounts, intern=not removable))
    return result


def aus_windows(text):
    data = json.loads(text) if text.strip() else []
    if isinstance(data, dict):
        data = [data]
    result = []
    for d in data:
        bus = str(d.get("BusType") or "")
        removable = bus in ("USB", "SD", "MMC", "7", "12", "13")      # 7 = USB, 12 = SD, 13 = MMC
        result.append(medium(str(d.get("Number")), r"\\.\PhysicalDrive%s" % d.get("Number"), d.get("FriendlyName"), d.get("Size"), bus, removable,
                             bool(d.get("IsSystem") or d.get("IsBoot")), [], intern=not removable))
    return result


def ungeeignet(m, benoetigt):
    """Grund, warum ein Medium nicht beschrieben werden darf, sonst None."""
    if m["system"]:
        return "Systemplatte dieses Rechners"
    if not m["entfernbar"] or m["intern"]:
        return "kein wechselbares Medium"
    if m["groesse"] < benoetigt:
        return "zu klein (mindestens %d GB nötig)" % -(-benoetigt // 10 ** 9)
    if m["groesse"] > MAX_MEDIUM:
        return "größer als 2 TB, wahrscheinlich keine SD-Karte"
    return None


def laufe(args, **opt):
    try:
        return subprocess.run(args, capture_output=True, check=True, **opt).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise Fehler("Befehl fehlgeschlagen: %s (%s)" % (" ".join(args[:3]), getattr(error, "stderr", b"")[-200:].decode("utf-8", "replace") if hasattr(error, "stderr") else error)) from None


def medien():
    system = platform.system()
    if system == "Darwin":
        liste = plistlib.loads(laufe(["diskutil", "list", "-plist", "external", "physical"]))
        infos = {d: plistlib.loads(laufe(["diskutil", "info", "-plist", d])) for d in liste.get("WholeDisks", [])}
        root = plistlib.loads(laufe(["diskutil", "info", "-plist", "/"])).get("ParentWholeDisk", "")
        return aus_diskutil(liste, infos, root)
    if system == "Linux":
        return aus_lsblk(laufe(["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,VENDOR,MODEL,RM,HOTPLUG,TRAN,TYPE,MOUNTPOINTS"]).decode())
    if system == "Windows":
        cmd = "Get-Disk | Select-Object Number,FriendlyName,Size,BusType,IsSystem,IsBoot | ConvertTo-Json"
        return aus_windows(laufe(["powershell", "-NoProfile", "-Command", cmd]).decode("utf-8", "replace"))
    raise Fehler("Dieses Betriebssystem wird nicht unterstützt.")


def ist_admin():
    try:
        if platform.system() == "Windows":
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except Exception:
        return False


# ------------------------------------------------------------------ Image finden und laden
def finde_image(daten, name=OS_NAME):
    """Sucht im Raspberry-Pi-Imager-Verzeichnis (Repository JSON V4) den Eintrag mit diesem Namen."""
    def suche(items):
        for item in items or []:
            if isinstance(item, dict):
                if item.get("name") == name and item.get("url"):
                    return item
                found = suche(item.get("subitems"))
                if found:
                    return found
        return None
    item = suche(daten.get("os_list") if isinstance(daten, dict) else None)
    if not item:
        raise Fehler("„%s“ steht nicht in der Liste von Raspberry Pi." % name)
    try:
        info = {"name": item["name"], "url": item["url"], "extract_size": int(item["extract_size"]), "extract_sha256": item["extract_sha256"],
                "download_size": int(item.get("image_download_size") or 0), "datum": str(item.get("release_date") or "")}
    except (KeyError, ValueError, TypeError):
        raise Fehler("Die Angaben zum Image sind unvollständig.") from None
    if not info["url"].startswith("https://") or not SHA.fullmatch(info["extract_sha256"]) or info["extract_size"] <= 0:
        raise Fehler("Die Angaben zum Image sind ungültig.")
    return info


def finde_installer(quelle):
    """x86-Installer-Stick: installer.json und mastiffos-installer.iso aus dem GitHub-Release."""
    quelle = quelle.rstrip("/") + "/"
    try:
        info = json.loads(hole(quelle + "installer.json", 65536).decode("utf-8"))
        if info["produkt"] != "mastiffos-installer" or info["format"] != 1 or not SHA.fullmatch(info["sha256"]):
            raise ValueError
        size = int(info["groesse"])
        if not 0 < size <= 4 * 1024 ** 3:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise Fehler("Die Installer-Beschreibung auf GitHub fehlt oder ist fehlerhaft.") from None
    return {"url": quelle + "mastiffos-installer.iso", "extract_size": size, "extract_sha256": info["sha256"], "download_size": size,
            "version": info.get("version", ""), "name": "MastiffOS-Installer"}


def datei_info(pfad):
    summe, groesse = hashlib.sha256(), 0
    with open(pfad, "rb") as handle:
        for block in iter(lambda: handle.read(BLOCK), b""):
            summe.update(block)
            groesse += len(block)
    return {"url": None, "extract_size": groesse, "extract_sha256": summe.hexdigest(), "download_size": groesse, "name": os.path.basename(pfad)}


def hole(url, limit=64 * 1024 * 1024, seconds=60):
    if not url.startswith("https://"):
        raise Fehler("Nur https-Adressen sind erlaubt.")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MastiffOS-Flasher"}), timeout=seconds) as response:
            data = response.read(limit + 1)
    except (OSError, urllib.error.URLError) as error:
        raise Fehler("Nicht erreichbar: %s" % url.split("/")[2]) from error
    if len(data) > limit:
        raise Fehler("Die Antwort ist zu groß.")
    return data


def lade_datei(url, ziel, groesse, fortschritt, abbruch):
    """Lädt url nach ziel (https). Eine schon vollständige Datei wird wiederverwendet."""
    if not url.startswith("https://"):
        raise Fehler("Nur https-Adressen sind erlaubt.")
    if groesse and os.path.isfile(ziel) and os.path.getsize(ziel) == groesse:
        fortschritt(groesse, groesse)
        return ziel
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    teil = ziel + ".teil"
    done = 0
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MastiffOS-Flasher"}), timeout=60) as response, open(teil, "wb") as out:
            total = int(response.headers.get("Content-Length") or groesse or 0)
            while True:
                if abbruch():
                    raise Abbruch()
                block = response.read(1024 * 1024)
                if not block:
                    break
                out.write(block)
                done += len(block)
                fortschritt(done, total)
    except (OSError, urllib.error.URLError) as error:
        raise Fehler("Download fehlgeschlagen: %s" % error) from error
    if groesse and done != groesse:
        os.unlink(teil)
        raise Fehler("Der Download ist unvollständig (%d von %d Bytes)." % (done, groesse))
    os.replace(teil, ziel)
    return ziel


def hole_mastiffos(quelle, ziel):
    """Lädt mastiffos.sh von GitHub und prüft Größe und SHA-256 aus neueste.json. Gibt die Versionsnummer zurück.
    Die Signatur prüft der Raspberry Pi beim ersten Start (aktuell.sh mit update.pub), nicht dieser Rechner."""
    quelle = quelle.rstrip("/") + "/"
    try:
        info = json.loads(hole(quelle + "neueste.json", 65536).decode("utf-8"))
        if info["produkt"] != "mastiffos" or info["format"] != 1 or not re.fullmatch(r"\d+\.\d+\.\d+", info["version"]) or not SHA.fullmatch(info["sha256"]):
            raise ValueError
        size = int(info["groesse"])
        if not 0 < size <= 200 * 1024 * 1024:
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise Fehler("Die Beschreibung auf GitHub ist fehlerhaft.") from None
    data = hole(quelle + "mastiffos.sh", size + 1, 600)
    if len(data) != size or hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise Fehler("Die Prüfsumme von mastiffos.sh stimmt nicht.")
    with open(ziel, "wb") as handle:
        handle.write(data)
    return info["version"]


# ------------------------------------------------------------------ Schreiben und Prüfen
def schreibe_image(xz, gerät, erwartet_sha, groesse, fortschritt, abbruch):
    """Entpackt xz Stück für Stück direkt auf das Gerät. Der SHA-256 der entpackten Daten muss erwartet_sha sein."""
    decoder, summe, puffer, geschrieben = lzma.LZMADecompressor(), hashlib.sha256(), bytearray(), 0
    mode = "r+b" if os.path.exists(gerät) else "wb"
    try:
        with open(xz, "rb") as quelle, open(gerät, mode, buffering=0) as ziel:
            def raus(daten):
                nonlocal geschrieben
                summe.update(daten)
                ziel.write(daten)
                geschrieben += len(daten)
                fortschritt(geschrieben, groesse)
            while not decoder.eof:
                if abbruch():
                    raise Abbruch()
                block = quelle.read(1024 * 1024)
                if not block:
                    raise Fehler("Die Imagedatei ist unvollständig.")
                puffer += decoder.decompress(block)
                while len(puffer) >= BLOCK:
                    raus(bytes(puffer[:BLOCK]))
                    del puffer[:BLOCK]
            if puffer:
                raus(bytes(puffer))
            try:
                ziel.flush()
                os.fsync(ziel.fileno())
            except OSError:
                pass
    except lzma.LZMAError:
        raise Fehler("Die Imagedatei ist beschädigt.") from None
    except PermissionError:
        raise Fehler("Keine Berechtigung für das Medium. Den Flasher mit Administratorrechten starten.") from None
    if geschrieben != groesse:
        raise Fehler("Die Größe des Images passt nicht (%d statt %d Bytes)." % (geschrieben, groesse))
    if summe.hexdigest() != erwartet_sha:
        raise Fehler("Die Prüfsumme des entpackten Images stimmt nicht. Die Datei ist beschädigt, bitte neu laden.")
    return summe.hexdigest()


def schreibe_roh(datei, gerät, erwartet_sha, groesse, fortschritt, abbruch):
    """Kopiert eine ISO-Datei unverändert auf das Gerät. Der SHA-256 der gelesenen Datei muss erwartet_sha sein."""
    summe, geschrieben = hashlib.sha256(), 0
    try:
        with open(datei, "rb") as quelle, open(gerät, "r+b" if os.path.exists(gerät) else "wb", buffering=0) as ziel:
            while True:
                if abbruch():
                    raise Abbruch()
                block = quelle.read(BLOCK)
                if not block:
                    break
                summe.update(block)
                ziel.write(block)
                geschrieben += len(block)
                fortschritt(geschrieben, groesse)
            try:
                os.fsync(ziel.fileno())
            except OSError:
                pass
    except PermissionError:
        raise Fehler("Keine Berechtigung für das Medium. Den Flasher mit Administratorrechten starten.") from None
    if geschrieben != groesse or summe.hexdigest() != erwartet_sha:
        raise Fehler("Die Installer-Datei ist beschädigt oder unvollständig. Bitte neu laden.")


def pruefe_medium(gerät, groesse, erwartet_sha, fortschritt, abbruch):
    """Liest das Geschriebene zurück und vergleicht den SHA-256."""
    summe, gelesen = hashlib.sha256(), 0
    with open(gerät, "rb", buffering=0) as handle:
        while gelesen < groesse:
            if abbruch():
                raise Abbruch()
            block = handle.read(min(BLOCK, groesse - gelesen))
            if not block:
                break
            summe.update(block)
            gelesen += len(block)
            fortschritt(gelesen, groesse)
    if gelesen != groesse or summe.hexdigest() != erwartet_sha:
        raise Fehler("Beim Zurücklesen stimmt etwas nicht. Das Medium ist wahrscheinlich defekt, bitte ein anderes versuchen.")


# ------------------------------------------------------------------ Boot-Partition vorbereiten (wie image/pi-vorbereiten.sh)
FIRSTRUN = """#!/bin/bash
bash /boot/firmware/mastiffos/haken.sh || true
rm -f /boot/firstrun.sh /boot/firmware/firstrun.sh
sed -i 's| systemd.run.*||g' /boot/firmware/cmdline.txt /boot/cmdline.txt 2>/dev/null
exit 0
"""
CMD_ZUSATZ = " systemd.run=/boot/firmware/firstrun.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target"


def quellpaket(ziel):
    """Wie image/paket.sh: Quellcode als tar.gz mit Ordner mastiffos/."""
    def filtern(info):
        teile = info.name.split("/")
        if "__pycache__" in teile or ".git" in teile or "tests" in teile[:2] or "docs" in teile[:2] or "dist" in teile[:2]:
            return None
        return info
    with tarfile.open(ziel, "w:gz") as tar:
        for name in sorted(os.listdir(ROOT)):
            if name in (".git", "dist", "tests", "docs", "__pycache__") or name.endswith(".zip"):
                continue
            tar.add(os.path.join(ROOT, name), arcname="mastiffos/" + name, filter=filtern)


def bereite_boot_vor(boot, einstellungen, mastiffos_sh=None, schluessel=None, aktuell_url=None):
    """Legt alles auf die Boot-Partition. einstellungen: Ergebnis von karte.pruefen. mastiffos_sh: Pfad der schon geholten Version."""
    if not (os.path.isfile(os.path.join(boot, "cmdline.txt")) and os.path.isfile(os.path.join(boot, "config.txt"))):
        raise Fehler("%s ist keine Boot-Partition einer Raspberry-Pi-Karte." % boot)
    ordner = os.path.join(boot, "mastiffos")
    os.makedirs(ordner, exist_ok=True)
    karte.schreiben(ordner, einstellungen)
    if "wlan" in einstellungen:
        karte.regdomain(boot, einstellungen["wlan"]["land"])
    for name in ("erststart.sh", "mastiffos-erststart.service", "aktuell.sh", "haken.sh"):
        shutil.copyfile(os.path.join(IMAGE, name), os.path.join(ordner, name))
    pub = schluessel or os.path.join(IMAGE, "update.pub")
    if os.path.isfile(pub):
        shutil.copyfile(pub, os.path.join(ordner, "update.pub"))
    for alt in ("mastiffos.sh", "mastiffos.tar.gz"):
        try:
            os.unlink(os.path.join(ordner, alt))
        except FileNotFoundError:
            pass
    if mastiffos_sh:
        shutil.copyfile(mastiffos_sh, os.path.join(ordner, "mastiffos.sh"))
    else:
        quellpaket(os.path.join(ordner, "mastiffos.tar.gz"))
    first = os.path.join(boot, "firstrun.sh")
    if os.path.isfile(first):
        with open(first, encoding="utf-8", newline="") as handle:
            zeilen = handle.read().split("\n")
        if not any("mastiffos/haken.sh" in z for z in zeilen):
            zeilen.insert(1, "bash /boot/firmware/mastiffos/haken.sh || true")
        with open(first, "w", encoding="utf-8", newline="") as handle:
            handle.write("\n".join(zeilen))
    else:
        with open(first, "w", encoding="utf-8", newline="") as handle:
            handle.write(FIRSTRUN)
    with open(os.path.join(boot, "cmdline.txt"), encoding="utf-8") as handle:
        zeile = handle.read().strip()
    if "systemd.run=" not in zeile:
        with open(os.path.join(boot, "cmdline.txt"), "w", encoding="utf-8", newline="") as handle:
            handle.write(zeile + CMD_ZUSATZ + "\n")


# ------------------------------------------------------------------ Betriebssystem-Teile (nur mit echter Hardware prüfbar)
class Plattform:
    def __init__(self, run=laufe):
        self.run = run
        self.system = platform.system()

    def freigeben(self, m):
        """Medium aushängen, damit roh geschrieben werden darf."""
        if self.system == "Darwin":
            self.run(["diskutil", "unmountDisk", "/dev/" + m["id"]])
        elif self.system == "Linux":
            for punkt in sorted(m["eingehaengt"], reverse=True):
                self.run(["umount", punkt])
        elif self.system == "Windows":
            skript = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
            skript.write("select disk %s\nclean\nexit\n" % int(m["id"]))
            skript.close()
            try:
                self.run(["diskpart", "/s", skript.name])
            finally:
                os.unlink(skript.name)

    def auswerfen(self, m):
        if self.system == "Darwin":
            self.run(["diskutil", "eject", "/dev/" + m["id"]])
        elif self.system == "Linux":
            self.run(["sync"])

    def boot_finden(self, m, sekunden=40):
        """Hängt die Boot-Partition ein und gibt (Ordner, Aufräumfunktion) zurück."""
        ende = time.time() + sekunden
        while time.time() < ende:
            try:
                ort = self._versuche(m)
            except Fehler:
                ort = None
            if ort:
                return ort
            time.sleep(2)
        raise Fehler("Die Boot-Partition der Karte wurde nicht gefunden. Karte kurz abziehen und wieder einstecken, dann "
                     "„python3 mastiffos_flasher.py --vorbereiten <Laufwerk>“ ausführen.")

    def _versuche(self, m):
        if self.system == "Darwin":
            self.run(["diskutil", "mountDisk", "/dev/" + m["id"]])
            info = plistlib.loads(self.run(["diskutil", "list", "-plist", "/dev/" + m["id"]]))
            for disk in info.get("AllDisksAndPartitions", []):
                for teil in disk.get("Partitions", []):
                    punkt = teil.get("MountPoint")
                    if punkt and os.path.isfile(os.path.join(punkt, "cmdline.txt")):
                        return punkt, lambda: self.run(["diskutil", "eject", "/dev/" + m["id"]])
        elif self.system == "Linux":
            self.run(["partprobe", m["pfad"]]) if shutil.which("partprobe") else None
            text = self.run(["lsblk", "-J", "-o", "PATH,TYPE", m["pfad"]]).decode()
            for kind in json.loads(text).get("blockdevices", [{}])[0].get("children", []):
                tmp = tempfile.mkdtemp(prefix="mastiff-boot-")
                try:
                    self.run(["mount", "-t", "vfat", kind["path"], tmp])
                except Fehler:
                    os.rmdir(tmp)
                    continue
                if os.path.isfile(os.path.join(tmp, "cmdline.txt")):
                    def weg(tmp=tmp):
                        self.run(["sync"])
                        self.run(["umount", tmp])
                        os.rmdir(tmp)
                    return tmp, weg
                self.run(["umount", tmp])
                os.rmdir(tmp)
        elif self.system == "Windows":
            cmd = ("Update-Disk -Number %d; Get-Partition -DiskNumber %d | Where-Object {$_.Type -ne 'Reserved'} | "
                   "ForEach-Object { if (-not $_.DriveLetter) { Add-PartitionAccessPath -DiskNumber %d -PartitionNumber $_.PartitionNumber -AssignDriveLetter } }; "
                   "Get-Partition -DiskNumber %d | Select-Object DriveLetter | ConvertTo-Json") % ((int(m["id"]),) * 4)
            data = json.loads(self.run(["powershell", "-NoProfile", "-Command", cmd]).decode() or "[]")
            for teil in data if isinstance(data, list) else [data]:
                buchstabe = (teil or {}).get("DriveLetter")
                if buchstabe:
                    wurzel = "%s:\\" % chr(buchstabe) if isinstance(buchstabe, int) else "%s:\\" % buchstabe
                    if os.path.isfile(os.path.join(wurzel, "cmdline.txt")):
                        return wurzel, lambda: None
        return None


# ------------------------------------------------------------------ Auftrag
class Auftrag:
    def __init__(self, plattform=None, cache=CACHE, os_liste=OS_LISTE, quelle=MASTIFF, geraete=medien, admin=ist_admin):
        self.plattform, self.cache, self.os_liste, self.quelle = plattform or Plattform(), cache, os_liste, quelle
        self.geraete, self.admin = geraete, admin
        self.zustand = {"phase": "bereit", "text": "", "prozent": 0, "fehler": None, "fertig": False, "laeuft": False}
        self._abbruch = threading.Event()
        self._lock = threading.Lock()
        self.thread = None

    def status(self):
        with self._lock:
            return dict(self.zustand)

    def _set(self, **werte):
        with self._lock:
            self.zustand.update(werte)

    def abbrechen(self):
        self._abbruch.set()

    def starten(self, ziel_id, bestaetigung, einstellungen, offline=False, synchron=False, typ="pi", iso=None):
        if not self.admin():
            raise Fehler("Zum Schreiben braucht der Flasher Administratorrechte (Mac/Linux: mit sudo starten, Windows: als Administrator).")
        if self.zustand["laeuft"]:
            raise Fehler("Es läuft schon ein Vorgang.")
        if bestaetigung.strip() != ziel_id:
            raise Fehler("Die Bestätigung stimmt nicht. Bitte die Kennung des Mediums genau eintippen.")
        if typ not in ("pi", "x86"):
            raise Fehler("Unbekannter Gerätetyp.")
        if iso and (typ != "x86" or not os.path.isfile(iso)):
            raise Fehler("Die ISO-Datei wurde nicht gefunden.")
        cfg = karte.pruefen(dict(einstellungen, offline=bool(offline)))       # wirft karte.Fehler
        cfg["typ"], cfg["iso"] = typ, iso
        self._abbruch.clear()
        self._set(x86=(typ == "x86"), phase="start", text="Start …", prozent=0, fehler=None, fertig=False, laeuft=True)
        if synchron:
            self._lauf(ziel_id, cfg)
        else:
            self.thread = threading.Thread(target=self._lauf, args=(ziel_id, cfg), daemon=True)
            self.thread.start()

    def _lauf(self, ziel_id, cfg):
        try:
            self._arbeit(ziel_id, cfg)
            self._set(phase="fertig", prozent=100, fertig=True, text="Fertig. Medium auswerfen und in den Rechner stecken." if self.zustand.get("x86") else "Fertig. Karte auswerfen und in den Raspberry Pi stecken.")
        except Abbruch:
            self._set(fehler="Abgebrochen. Das Medium ist jetzt unbrauchbar und muss neu beschrieben werden.", phase="abgebrochen")
        except (Fehler, karte.Fehler) as fehler:
            self._set(fehler=str(fehler), phase="fehler")
        except Exception as fehler:       # unerwartet: nie still scheitern
            self._set(fehler="Unerwarteter Fehler: %s" % fehler, phase="fehler")
        finally:
            self._set(laeuft=False)

    def _fortschritt(self, phase, text, von, bis):
        def melden(done, total):
            self._set(phase=phase, text=text, prozent=int(von + (bis - von) * (done / total if total else 0)))
        return melden

    def _arbeit(self, ziel_id, cfg):
        abbruch = self._abbruch.is_set
        x86 = cfg.get("typ") == "x86"
        if x86 and cfg.get("iso"):
            self._set(phase="liste", text="Installer-Datei prüfen …")
            image = datei_info(cfg["iso"])
        elif x86:
            self._set(phase="liste", text="Installer-Beschreibung von GitHub laden …")
            image = finde_installer(cfg.get("quelle") or self.quelle)
        else:
            self._set(phase="liste", text="Imageliste von Raspberry Pi laden …")
            image = finde_image(json.loads(hole(self.os_liste, 16 * 1024 * 1024).decode("utf-8")))
        benoetigt = image["extract_size"] + (MIN_RESERVE if not x86 else 0)
        m = next((x for x in self.geraete() if x["id"] == ziel_id), None)
        if not m:
            raise Fehler("Das Medium wurde nicht mehr gefunden. Bitte neu auswählen.")
        grund = ungeeignet(m, benoetigt)
        if grund:
            raise Fehler("Dieses Medium darf nicht beschrieben werden: %s." % grund)
        if image["url"]:
            xz = os.path.join(self.cache, os.path.basename(image["url"].split("?")[0]))
            lade_datei(image["url"], xz, image["download_size"], self._fortschritt("download", "Image laden", 0, 30), abbruch)
        else:
            xz = cfg["iso"]
        sh = None
        if not cfg["offline"] and not x86:
            self._set(phase="mastiffos", text="Neueste MastiffOS-Version von GitHub holen …", prozent=30)
            tmp = os.path.join(self.cache, "mastiffos.sh")
            try:
                version = hole_mastiffos(cfg.get("quelle") or self.quelle, tmp)
                sh = tmp
                self._set(text="MastiffOS %s geholt" % version)
            except Fehler:
                sh = None            # Rückfall: Quellpaket aus diesem Ordner
        # Letzte Prüfung unmittelbar vor dem Schreiben
        m = next((x for x in self.geraete() if x["id"] == ziel_id), None)
        if not m or ungeeignet(m, benoetigt):
            raise Fehler("Das Medium hat sich verändert. Es wird nichts geschrieben.")
        self._set(phase="formatieren", text="Medium freigeben …", prozent=32)
        self.plattform.freigeben(m)
        if x86:
            schreibe_roh(xz, m["pfad"], image["extract_sha256"], image["extract_size"], self._fortschritt("schreiben", "Installer schreiben", 33, 70), abbruch)
        else:
            schreibe_image(xz, m["pfad"], image["extract_sha256"], image["extract_size"], self._fortschritt("schreiben", "Image schreiben", 33, 70), abbruch)
        pruefe_medium(m["pfad"], image["extract_size"], image["extract_sha256"], self._fortschritt("pruefen", "Geschriebenes prüfen", 70, 100 if x86 else 90), abbruch)
        if x86:
            try:
                self.plattform.auswerfen(m)
            except (Fehler, AttributeError):
                pass
            return
        self._set(phase="vorbereiten", text="Einstellungen auf die Karte legen …", prozent=91)
        boot, aufraeumen = self.plattform.boot_finden(m)
        try:
            bereite_boot_vor(boot, cfg, sh)
        finally:
            self._set(text="Karte sicher auswerfen …", prozent=97)
            try:
                aufraeumen()
            except Fehler:
                pass


# ------------------------------------------------------------------ Weboberfläche auf diesem Rechner
class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "MastiffFlasher"

    def log_message(self, *args):
        pass

    def _ok(self):
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("127.0.0.1", "localhost")

    def _senden(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(data)

    def _pruefen(self):
        if not self._ok():
            self._senden(403, {"fehler": "Nur über 127.0.0.1."})
            return False
        if self.path.split("?")[0] != "/" and self.headers.get("X-Token") != self.server.token:
            self._senden(403, {"fehler": "Ungültiges Token."})
            return False
        return True

    def do_GET(self):
        if not self._pruefen():
            return
        pfad = self.path.split("?")[0]
        if pfad == "/":
            html = open(os.path.join(HIER, "flasher.html"), encoding="utf-8").read().replace("@TOKEN@", self.server.token)
            self._senden(200, html.encode("utf-8"), "text/html")
        elif pfad == "/api/info":
            self._senden(200, {"admin": self.server.auftrag.admin(), "system": platform.system(), "os_name": OS_NAME})
        elif pfad == "/api/medien":
            try:
                alle = self.server.auftrag.geraete()
                mindest = 3300000000 + MIN_RESERVE
                self._senden(200, {"medien": [dict(m, grund=ungeeignet(m, mindest)) for m in alle]})
            except Fehler as fehler:
                self._senden(500, {"fehler": str(fehler)})
        elif pfad == "/api/status":
            self._senden(200, self.server.auftrag.status())
        else:
            self._senden(404, {"fehler": "Nicht gefunden."})

    def do_POST(self):
        if not self._pruefen():
            return
        try:
            laenge = int(self.headers.get("Content-Length") or 0)
            if not 0 <= laenge <= 65536:
                raise ValueError
            daten = json.loads(self.rfile.read(laenge).decode("utf-8") or "{}")
            if not isinstance(daten, dict):
                raise ValueError
        except (ValueError, UnicodeError):
            self._senden(400, {"fehler": "Ungültige Anfrage."})
            return
        pfad = self.path.split("?")[0]
        try:
            if pfad == "/api/pruefen":
                karte.pruefen(daten.get("einstellungen") or {})
                self._senden(200, {"ok": True})
            elif pfad == "/api/start":
                self.server.auftrag.starten(str(daten.get("ziel", "")), str(daten.get("bestaetigung", "")), daten.get("einstellungen") or {}, daten.get("offline") is True,
                                          typ=str(daten.get("typ", "pi")), iso=(str(daten["iso"]) if daten.get("iso") else None))
                self._senden(200, {"ok": True})
            elif pfad == "/api/abbruch":
                self.server.auftrag.abbrechen()
                self._senden(200, {"ok": True})
            else:
                self._senden(404, {"fehler": "Nicht gefunden."})
        except (Fehler, karte.Fehler) as fehler:
            self._senden(400, {"fehler": str(fehler)})


def server(auftrag=None, port=0):
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.token = secrets.token_urlsafe(24)
    httpd.auftrag = auftrag or Auftrag()
    return httpd


def main(argv=None):
    p = argparse.ArgumentParser(description="MastiffOS Flasher")
    p.add_argument("--liste", action="store_true", help="gefundene Medien anzeigen")
    p.add_argument("--vorbereiten", metavar="PFAD", help="nur diese Boot-Partition vorbereiten")
    p.add_argument("--konfig")
    for key in ("name", "wlan", "wlan-passwort", "land", "zeitzone", "quelle"):
        p.add_argument("--" + key)
    p.add_argument("--offline", action="store_true")
    p.add_argument("--kein-browser", action="store_true")
    a = p.parse_args(argv)
    if a.liste:
        for m in medien():
            grund = ungeeignet(m, 3300000000 + MIN_RESERVE)
            print("%-8s %6.1f GB  %-28s %s" % (m["id"], m["groesse"] / 1e9, m["name"][:28], "gesperrt: " + grund if grund else "ok"))
        return 0
    if a.vorbereiten:
        opt = {}
        if a.konfig:
            try:
                opt = json.load(open(a.konfig, encoding="utf-8"))
            except (OSError, ValueError):
                print("ABBRUCH: Konfigurationsdatei nicht lesbar.", file=sys.stderr)
                return 1
        for key in ("name", "wlan", "wlan_passwort", "land", "zeitzone", "quelle"):
            if getattr(a, key, None):
                opt[key] = getattr(a, key)
        opt["offline"] = a.offline or opt.get("offline") is True
        try:
            cfg = karte.pruefen(opt)
            sh = None
            if not cfg["offline"]:
                try:
                    sh = os.path.join(tempfile.mkdtemp(), "mastiffos.sh")
                    print("Hole die neueste MastiffOS-Version … " + hole_mastiffos(cfg.get("quelle") or MASTIFF, sh))
                except Fehler as fehler:
                    print("HINWEIS: %s Es wird das mitgelieferte Paket benutzt." % fehler)
                    sh = None
            bereite_boot_vor(a.vorbereiten, cfg, sh)
        except (Fehler, karte.Fehler) as fehler:
            print("ABBRUCH: %s" % fehler, file=sys.stderr)
            return 1
        print("Fertig. Karte auswerfen und in den Raspberry Pi stecken.")
        return 0
    httpd = server()
    url = "http://127.0.0.1:%d/" % httpd.server_port
    print("MastiffOS Flasher läuft auf %s  (Beenden mit Strg+C)" % url)
    if not ist_admin():
        print("HINWEIS: Ohne Administratorrechte kann der Assistent nichts schreiben (Mac/Linux: sudo, Windows: als Administrator starten).")
    if not a.kein_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
