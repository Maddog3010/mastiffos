"""Pakete für VPN-Zugänge aus der Oberfläche installieren.

Web-Seite: schreibt nur eine Anfrage (nur ein fester Name aus der Liste). Der root-Dienst prüft sie erneut,
installiert und meldet das Ergebnis. Es gibt keine frei wählbaren Paketnamen oder Befehle."""
import json
import os
import re
import secrets
import subprocess
import tempfile
import time

PAKETE = {
    "wireguard": "WireGuard (Paket wireguard-tools)",
    "dokumente-ocr": "Texterkennung für Dokumente (poppler-utils, tesseract-ocr, tesseract-ocr-deu)",
    "tailscale": "Tailscale (Paketquelle von tailscale.com)",
    "tailscale-anmeldung": "Tailscale: dieses NAS im Tailnet anmelden",
}
APT_PAKETE = {"wireguard": ["wireguard-tools"], "dokumente-ocr": ["poppler-utils", "tesseract-ocr", "tesseract-ocr-deu"]}
LOGIN_LINK = re.compile(r"https://login\.tailscale\.com/[A-Za-z0-9/_-]{1,100}")
TAILSCALE_SCRIPT = "https://tailscale.com/install.sh"
PICKUP = 120   # so lange wartet die Oberfläche auf den Start durch den root-Dienst
STALE = 1800   # eine „läuft“-Meldung, die so alt ist, gilt als abgebrochen


class PaketError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _write(path, data):
    tmp = path + ".neu"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def clean_request(data):
    if not isinstance(data, dict) or not isinstance(data.get("paket"), str) or data["paket"] not in PAKETE:
        return None
    ident = data.get("id")
    if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{16}", ident):
        return None
    return {"paket": data["paket"], "id": ident}


class Pakete:
    def __init__(self, cfg):
        self.request_file = os.path.join(cfg["state_dir"], "paket.json")
        self.status_file = os.path.join(cfg["status_dir"], "paket.json")

    def status(self, now=time.time):
        data = _read_json(self.status_file) or {}
        pkg = data["paket"] if isinstance(data.get("paket"), str) and data["paket"] in PAKETE else None
        running = data.get("laeuft") is True and isinstance(data.get("zeit"), int) and now() - data["zeit"] < STALE
        percent = data.get("prozent")
        waiting = clean_request(_read_json(self.request_file))
        if waiting and waiting["id"] != data.get("id"):
            try:
                young = now() - os.stat(self.request_file).st_mtime < PICKUP
            except OSError:
                young = False
            if young:   # angefordert, der root-Dienst hat noch nicht begonnen
                return {"paket": waiting["paket"], "laeuft": True, "ok": None, "meldung": "", "prozent": 0, "schritt": "Wird gestartet", "link": ""}
        return {"paket": pkg, "laeuft": running, "ok": data.get("ok") is True if pkg and not running else None,
                "meldung": data.get("meldung") if isinstance(data.get("meldung"), str) else "",
                "prozent": percent if isinstance(percent, int) and not isinstance(percent, bool) and 0 <= percent <= 100 else 0,
                "schritt": data.get("schritt") if isinstance(data.get("schritt"), str) else "",
                "link": data["link"] if running and isinstance(data.get("link"), str) and LOGIN_LINK.fullmatch(data["link"]) else ""}

    def request(self, paket, now=time.time):
        if not isinstance(paket, str) or paket not in PAKETE:
            raise PaketError("Dieses Paket kann nicht installiert werden.")
        if self.status(now)["laeuft"]:
            raise PaketError("Es läuft schon eine Installation. Bitte warten.", 409)
        _write(self.request_file, {"paket": paket, "id": secrets.token_hex(8)})
        return {"paket": paket}


# --- root-Seite -----------------------------------------------------------------------------------------------
def _run(run, args, timeout, env=None):
    return run(args, capture_output=True, text=True, timeout=timeout, env=env)


def _tail(result):
    text = ((result.stderr or "") + (result.stdout or "")).strip().splitlines()
    return " ".join(text[-3:])[:300]


def _stream(args, env, timeout, on_line):
    """Startet einen Befehl und gibt jede Ausgabezeile an on_line weiter. -> (Rückgabewert, letzte Zeilen)"""
    tail = []
    process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, errors="replace")
    started = time.time()
    try:
        for line in process.stdout:
            line = line.rstrip()
            tail = (tail + [line])[-4:]
            on_line(line)
            if time.time() - started > timeout:
                process.kill()
                tail.append("Zeitüberschreitung")
                break
    finally:
        process.stdout.close()
    return process.wait(), tail


BACKEND_HINT = re.compile(r"no backend|failed to connect to local tailscaled", re.I)


def wait_backend(run, sleep, seconds):
    """Wartet, bis „tailscale status“ den Dienst erreicht (auch „nicht angemeldet“ zählt als erreicht)."""
    for _ in range(seconds):
        result = _run(run, ["tailscale", "status", "--json"], 10)
        if result.returncode == 0 and '"BackendState"' in (result.stdout or ""):
            return True
        sleep(1)
    return False


def apt_percent(line, phase):
    """Zeile der apt-Fortschrittsanzeige (APT::Status-Fd) -> Prozent 0-100 oder None.
    Herunterladen zählt bis 50 %, Einrichten ab 50 %."""
    parts = line.split(":")
    if len(parts) < 3 or parts[0] not in ("dlstatus", "pmstatus"):
        return None
    try:
        value = max(0.0, min(100.0, float(parts[2])))
    except ValueError:
        return None
    return int(value / 2) if parts[0] == "dlstatus" else 50 + int(value / 2)


def install(cfg, run=subprocess.run, now=time.time, fetch=None, stream=_stream, sleep=time.sleep):
    """Läuft als root. fetch(url) -> Skripttext, stream(...) startet lange Befehle (für Tests austauschbar)."""
    request = clean_request(_read_json(os.path.join(cfg["state_dir"], "paket.json")))
    if request is None:
        return
    status_file = os.path.join(cfg["status_dir"], "paket.json")
    done = _read_json(status_file) or {}
    if done.get("id") == request["id"]:
        return   # diese Anfrage wurde schon bearbeitet
    last = {"prozent": -1, "schritt": None}

    def report(prozent, schritt, **values):
        prozent = max(0, min(100, int(prozent)))
        if values or prozent != last["prozent"] or schritt != last["schritt"]:
            last.update(prozent=prozent, schritt=schritt)
            _write(status_file, dict({"laeuft": True, "ok": False, "meldung": ""}, **dict(values, paket=request["paket"], id=request["id"],
                                     zeit=int(now()), prozent=prozent, schritt=schritt)))

    report(0, "Wird vorbereitet")
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive", LC_ALL="C")
    try:
        if request["paket"] in APT_PAKETE:
            report(2, "Paketlisten werden geladen")
            _run(run, ["apt-get", "update"], 300, env)
            report(5, "Paket wird heruntergeladen")

            def on_line(line):
                percent = apt_percent(line, None)
                if percent is not None:
                    report(max(5, percent), "Paket wird heruntergeladen" if line.startswith("dlstatus") else "Paket wird eingerichtet")
            code, tail = stream(["apt-get", "-o", "APT::Status-Fd=1", "install", "-y", "--no-install-recommends"] + APT_PAKETE[request["paket"]], env, 900, on_line)
        elif request["paket"] == "tailscale-anmeldung":
            report(0, "Anmeldung wird vorbereitet")

            def on_line(line):
                found = LOGIN_LINK.search(line)
                if found:
                    report(0, "Warte auf deine Anmeldung im Browser", link=found.group(0))
            if not os.path.exists(cfg.get("tun_path", "/dev/net/tun")):
                raise PaketError("Diesem System fehlt /dev/net/tun. Läuft MastiffOS in einem Proxmox-Container, muss Proxmox es freigeben (Hinweis auf der Karte).")
            # Der Hintergrunddienst muss laufen und sein „Backend“ fertig haben, sonst meldet
            # „tailscale up“: failed to connect / 503 no backend.
            report(0, "Tailscale-Dienst wird gestartet")
            _run(run, ["systemctl", "enable", "--now", "tailscaled"], 60)
            ready = wait_backend(run, sleep, 30)
            if not ready:
                report(0, "Tailscale-Dienst wird neu gestartet")
                _run(run, ["systemctl", "restart", "tailscaled"], 60)
                ready = wait_backend(run, sleep, 30)
            code, tail = 1, []
            for attempt in range(4):
                report(0, "Anmeldung wird vorbereitet")
                code, tail = stream(["tailscale", "up", "--timeout=10m"], env, 660, on_line)
                if code == 0 or not any(BACKEND_HINT.search(line) for line in tail):
                    break
                sleep(5)
                wait_backend(run, sleep, 20)
            if code != 0 and any(BACKEND_HINT.search(line) for line in tail):
                journal = _run(run, ["journalctl", "-u", "tailscaled", "-n", "3", "--no-pager", "-o", "cat"], 20)
                tail = ["Der Tailscale-Dienst wird nicht fertig."] + [l for l in (journal.stdout or "").splitlines() if l.strip()][-2:] \
                    + ["Prüfen: sudo journalctl -u tailscaled"]
        else:
            report(3, "Installationsskript wird geladen")
            script = (fetch or _fetch)(TAILSCALE_SCRIPT)
            if not script.startswith("#!"):
                raise PaketError("Das Installationsskript von tailscale.com ließ sich nicht laden.")
            report(10, "Tailscale wird installiert")
            started = now()

            def on_line(line):
                # das Skript meldet keinen Fortschritt: Schätzung nach Dauer, bis 90 %
                spent = max(0.0, now() - started)
                report(10 + int(80 * spent / (spent + 40)), "Tailscale wird installiert")
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "install.sh")
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(script)
                code, tail = stream(["sh", path], env, 900, on_line)
        ok = code == 0
        what = "Die Anmeldung" if request["paket"] == "tailscale-anmeldung" else "Die Installation"
        message = "" if ok else what + " ist fehlgeschlagen: " + " ".join(tail)[:400]
    except PaketError as error:
        ok, message = False, str(error)
    except (OSError, subprocess.SubprocessError) as error:
        ok, message = False, "Die Installation ist fehlgeschlagen: %s" % str(error)[:200]
    report(100 if ok else last["prozent"], "Fertig" if ok else "Fehlgeschlagen", laeuft=False, ok=ok, meldung=message)
    if ok and request["paket"] == "wireguard":
        _run(run, ["systemctl", "start", "--no-block", "basalt-wireguard.service"], 30)


def _fetch(url):
    import urllib.request
    with urllib.request.urlopen(url, timeout=60) as response:   # nur die feste Adresse oben
        return response.read(500000).decode("utf-8", "replace")
