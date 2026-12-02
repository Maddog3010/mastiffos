"""Zugang über Tailscale (WireGuard-Netz). Standardmäßig aus.

Tailscale selbst installierst und meldest du am NAS an (``tailscale up``); MastiffOS ändert daran nichts. Hier
geht es nur darum, ob die Weboberfläche Anfragen aus dem Tailnet (100.64.0.0/10) annehmen darf und unter welchem
Namen sie dort erreichbar ist. Der Schalter liegt in einer kleinen Datei, die auch der Zertifikatsdienst (root) liest.
"""
import ipaddress
import json
import os
import re
import subprocess
import time

NETS = (ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48"))
NAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?)*\.ts\.net$")
CACHE_SECONDS = 30


def is_tailscale(host):
    try:
        ip = ipaddress.ip_address(str(host).split("%")[0])
    except ValueError:
        return False
    return any(ip.version == net.version and ip in net for net in NETS)


def parse_status(text):
    """Ausgabe von ``tailscale status --json`` -> {"laeuft", "name", "adressen"}. Fremde Werte werden streng geprüft."""
    result = {"laeuft": False, "name": None, "adressen": []}
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return result
    if not isinstance(data, dict):
        return result
    result["laeuft"] = data.get("BackendState") == "Running"
    me = data.get("Self") if isinstance(data.get("Self"), dict) else {}
    name = me.get("DNSName")
    if isinstance(name, str):
        name = name.rstrip(".").lower()
        result["name"] = name if NAME.match(name) else None
    ips = me.get("TailscaleIPs")
    if isinstance(ips, list):
        result["adressen"] = [ip for ip in ips if isinstance(ip, str) and is_tailscale(ip)][:4]
    return result


def read_status(run=subprocess.run):
    """Fragt tailscale ab. (installiert, Angaben)"""
    try:
        done = run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=10)
    except FileNotFoundError:
        return False, parse_status("")
    except (OSError, subprocess.SubprocessError):
        return True, parse_status("")
    return True, parse_status(getattr(done, "stdout", "") or "")


class Tailscale:
    def __init__(self, cfg, run=subprocess.run):
        self.file = os.path.join(cfg["state_dir"], "tailscale.json")
        self._run = run
        self._flag = (0, False)
        self._status = (0, None)

    def enabled(self):
        now = time.monotonic()
        if now - self._flag[0] > 5:
            try:
                with open(self.file, encoding="utf-8") as handle:
                    value = json.load(handle).get("aktiv") is True
            except (OSError, ValueError, AttributeError):
                value = False
            self._flag = (now, value)
        return self._flag[1]

    def set_enabled(self, value, retry=False):
        """Schreibt den Schalter. retry: Datei trotzdem ändern, damit der root-Dienst erneut läuft."""
        tmp = self.file + ".neu"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(dict({"aktiv": bool(value)}, **({"versuch": int(time.time())} if retry else {})), handle)
        os.chmod(tmp, 0o644)
        os.replace(tmp, self.file)
        self._flag = (time.monotonic(), bool(value))

    def status(self):
        now = time.monotonic()
        if self._status[1] is None or now - self._status[0] > CACHE_SECONDS:
            self._status = (now, read_status(self._run))
        return self._status[1]

    def host_name(self):
        """Der Tailnet-Name dieses Geräts, wenn der Zugang an ist und Tailscale läuft."""
        if not self.enabled():
            return None
        installed, info = self.status()
        return info["name"] if installed and info["laeuft"] else None

    def overview(self, tls_ok=None):
        installed, info = self.status()
        return {"aktiv": self.enabled(), "installiert": installed, "laeuft": info["laeuft"], "name": info["name"],
                "adressen": info["adressen"], "zertifikat_ok": tls_ok}
