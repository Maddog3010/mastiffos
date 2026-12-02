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
    "tailscale": "Tailscale (Paketquelle von tailscale.com)",
}
TAILSCALE_SCRIPT = "https://tailscale.com/install.sh"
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
        return {"paket": pkg, "laeuft": running, "ok": data.get("ok") is True if pkg and not running else None,
                "meldung": data.get("meldung") if isinstance(data.get("meldung"), str) else ""}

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


def install(cfg, run=subprocess.run, now=time.time, fetch=None):
    """Läuft als root. fetch(url) -> Skripttext (für Tests austauschbar)."""
    request = clean_request(_read_json(os.path.join(cfg["state_dir"], "paket.json")))
    if request is None:
        return
    status_file = os.path.join(cfg["status_dir"], "paket.json")
    done = _read_json(status_file) or {}
    if done.get("id") == request["id"]:
        return   # diese Anfrage wurde schon bearbeitet

    def report(**values):
        _write(status_file, dict(values, paket=request["paket"], id=request["id"], zeit=int(now())))

    report(laeuft=True, ok=False, meldung="")
    env = dict(os.environ, DEBIAN_FRONTEND="noninteractive", LC_ALL="C")
    try:
        if request["paket"] == "wireguard":
            _run(run, ["apt-get", "update"], 300, env)
            result = _run(run, ["apt-get", "install", "-y", "--no-install-recommends", "wireguard-tools"], 900, env)
            ok = result.returncode == 0
            message = "" if ok else "Die Installation ist fehlgeschlagen: " + _tail(result)
        else:
            script = (fetch or _fetch)(TAILSCALE_SCRIPT)
            if not script.startswith("#!"):
                raise PaketError("Das Installationsskript von tailscale.com ließ sich nicht laden.")
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "install.sh")
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(script)
                result = _run(run, ["sh", path], 900, env)
            ok = result.returncode == 0
            message = "" if ok else "Die Installation ist fehlgeschlagen: " + _tail(result)
    except PaketError as error:
        ok, message = False, str(error)
    except (OSError, subprocess.SubprocessError) as error:
        ok, message = False, "Die Installation ist fehlgeschlagen: %s" % str(error)[:200]
    report(laeuft=False, ok=ok, meldung=message)
    if ok and request["paket"] == "wireguard":
        _run(run, ["systemctl", "start", "--no-block", "basalt-wireguard.service"], 30)


def _fetch(url):
    import urllib.request
    with urllib.request.urlopen(url, timeout=60) as response:   # nur die feste Adresse oben
        return response.read(500000).decode("utf-8", "replace")
