"""Eigener WireGuard-Zugang von außen (VPN), ganz ohne Zusatzdienst.

Die Weboberfläche verwaltet nur eine Liste (Datei ``wireguard.json``: an/aus, Adresse, Port, Geräte mit *öffentlichem*
Schlüssel). Der root-Dienst (``sync``) prüft sie streng neu, legt den Schlüssel des Servers an, schreibt die
Einstellungen für ``wg-quick`` und meldet den Zustand zurück. Der geheime Schlüssel eines Geräts entsteht in der
Weboberfläche, wird einmal als QR-Code und Datei gezeigt und nirgends gespeichert.

Geräte bekommen nur Zugang zum NAS selbst (10.77.0.1), nicht zum restlichen Heimnetz.
"""
import base64
import binascii
import ipaddress
import json
import os
import re
import secrets
import subprocess
import time

INTERFACE = "basalt-wg0"
SERVER_IP = "10.77.0.1"
NETWORK = ipaddress.ip_network("10.77.0.0/24")
DEFAULT_PORT = 51820
MAX_DEVICES = 50
HOST = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,250}[A-Za-z0-9])?$")
P = 2 ** 255 - 19


class WgError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# --- Curve25519 (RFC 7748), damit weder wg noch Fremdpakete zum Schlüsselerzeugen nötig sind ---
def _x25519(scalar, point):
    k = bytearray(scalar)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    k = int.from_bytes(k, "little")
    x1 = int.from_bytes(point, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in reversed(range(255)):
        bit = (k >> t) & 1
        swap ^= bit
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b = (x2 + z2) % P, (x2 - z2) % P
        aa, bb = a * a % P, b * b % P
        e = (aa - bb) % P
        c, d = (x3 + z3) % P, (x3 - z3) % P
        da, cb = d * a % P, c * b % P
        x3, z3 = (da + cb) ** 2 % P, x1 * (da - cb) ** 2 % P
        x2, z2 = aa * bb % P, e * (aa + 121665 * e) % P
    if swap:
        x2, z2 = x3, z3
    return (x2 * pow(z2, P - 2, P) % P).to_bytes(32, "little")


def public_of(private_b64):
    return base64.b64encode(_x25519(base64.b64decode(private_b64), b"\x09" + b"\x00" * 31)).decode()


def genkey():
    """(geheimer, öffentlicher Schlüssel) im Format von WireGuard."""
    private = bytearray(secrets.token_bytes(32))
    private[0] &= 248
    private[31] = (private[31] & 127) | 64
    private = base64.b64encode(bytes(private)).decode()
    return private, public_of(private)


def valid_key(text):
    if not isinstance(text, str) or len(text) != 44 or not text.endswith("="):
        return False
    try:
        return len(base64.b64decode(text, validate=True)) == 32
    except (binascii.Error, ValueError):
        return False


def valid_host(text):
    if not isinstance(text, str) or not text or len(text) > 253:
        return False
    try:
        ipaddress.ip_address(text.strip("[]"))
        return True
    except ValueError:
        return bool(HOST.match(text)) and not text.isdigit()


def clean_name(text):
    text = " ".join(str(text or "").split())
    if not 1 <= len(text) <= 40 or any(ord(c) < 32 or c in '"\\#=' for c in text):
        raise WgError("Der Gerätename braucht 1 bis 40 Zeichen, ohne Anführungszeichen, #, = und \\.")
    return text


def clean_state(data):
    """Streng geprüfter Zustand oder None. Auch der root-Dienst nimmt nur das, was hier durchkommt."""
    if not isinstance(data, dict):
        return None
    port = data.get("port", DEFAULT_PORT)
    if not isinstance(port, int) or isinstance(port, bool) or not 1024 <= port <= 65535:
        return None
    address = data.get("adresse", "")
    if address != "" and not valid_host(address):
        return None
    devices, used_ips, used_keys = [], set(), set()
    for item in data.get("geraete", []) if isinstance(data.get("geraete", []), list) else []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not re.fullmatch(r"[0-9a-f]{8}", item["id"]):
            return None
        try:
            ip = ipaddress.ip_address(item.get("ip"))
            name = clean_name(item.get("name"))
        except (ValueError, WgError):
            return None
        if ip not in NETWORK or str(ip) in (SERVER_IP, "10.77.0.0", "10.77.0.255") or str(ip) in used_ips \
                or not valid_key(item.get("public")) or item["public"] in used_keys or len(devices) >= MAX_DEVICES:
            return None
        used_ips.add(str(ip))
        used_keys.add(item["public"])
        devices.append({"id": item["id"], "name": name, "public": item["public"], "ip": str(ip),
                        "erstellt": item.get("erstellt") if isinstance(item.get("erstellt"), int) else 0})
    return {"aktiv": data.get("aktiv") is True, "adresse": address, "port": port, "geraete": devices}


def render_server(private_key, state):
    lines = ["# Von MastiffOS erzeugt. Änderungen werden überschrieben.", "[Interface]",
             "Address = %s/24" % SERVER_IP, "ListenPort = %d" % state["port"], "PrivateKey = " + private_key]
    for device in state["geraete"]:
        lines += ["", "[Peer]", "# " + device["name"], "PublicKey = " + device["public"], "AllowedIPs = %s/32" % device["ip"]]
    return "\n".join(lines) + "\n"


def render_client(private_key, ip, server_public, endpoint, port):
    host = endpoint if ":" not in endpoint or endpoint.startswith("[") else "[%s]" % endpoint
    return ("[Interface]\nPrivateKey = %s\nAddress = %s/32\n\n[Peer]\nPublicKey = %s\nEndpoint = %s:%d\n"
            "AllowedIPs = %s/32\nPersistentKeepalive = 25\n") % (private_key, ip, server_public, host, port, SERVER_IP)


def _write(path, text, mode, group=None):
    tmp = path + ".neu"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


class WireGuard:
    """Web-Seite: Liste verwalten. Läuft ohne Rechte."""

    def __init__(self, cfg):
        self.file = os.path.join(cfg["state_dir"], "wireguard.json")
        self.status_file = os.path.join(cfg["status_dir"], "wireguard.json")

    def _state(self):
        return clean_state(_read_json(self.file)) or {"aktiv": False, "adresse": "", "port": DEFAULT_PORT, "geraete": []}

    def _save(self, state):
        _write(self.file, json.dumps(state), 0o644)

    def _status(self):
        data = _read_json(self.status_file)
        return data if isinstance(data, dict) else {}

    def overview(self):
        state, status = self._state(), self._status()
        seen = status.get("geraete") if isinstance(status.get("geraete"), dict) else {}
        devices = []
        for device in state["geraete"]:
            info = seen.get(device["public"]) if isinstance(seen.get(device["public"]), dict) else {}
            devices.append({"id": device["id"], "name": device["name"], "ip": device["ip"], "erstellt": device["erstellt"],
                            "handshake": info.get("handshake") if isinstance(info.get("handshake"), int) else 0})
        return {"aktiv": state["aktiv"], "adresse": state["adresse"], "port": state["port"], "geraete": devices,
                "laeuft": status.get("laeuft") is True, "server_adresse": SERVER_IP,
                "bereit": valid_key(status.get("server_public")), "meldung": status.get("meldung") or "",
                "installiert": status.get("installiert") is not False}

    def configure(self, active, address, port):
        if not isinstance(active, bool):
            raise WgError("Bitte „an“ oder „aus“ angeben.")
        address = (address or "").strip() if isinstance(address, str) else ""
        if active and not address:
            raise WgError("Trage zuerst die Adresse ein, unter der dein Router von außen erreichbar ist (zum Beispiel einen DynDNS-Namen).")
        if address and not valid_host(address):
            raise WgError("Die Adresse ist ungültig. Erlaubt sind ein Name wie mein-nas.example.org oder eine IP-Adresse.")
        if not isinstance(port, int) or isinstance(port, bool) or not 1024 <= port <= 65535:
            raise WgError("Der Port muss zwischen 1024 und 65535 liegen.")
        state = self._state()
        state.update(aktiv=active, adresse=address, port=port)
        self._save(state)

    def add_device(self, name):
        state, status = self._state(), self._status()
        name = clean_name(name)
        if not state["aktiv"] or not state["adresse"]:
            raise WgError("Schalte den Zugang zuerst ein.", 409)
        server_public = status.get("server_public")
        if not valid_key(server_public):
            raise WgError("Der Zugang wird gerade eingerichtet. Versuche es in einigen Sekunden noch einmal.", 409)
        if len(state["geraete"]) >= MAX_DEVICES:
            raise WgError("Es sind höchstens %d Geräte möglich." % MAX_DEVICES, 409)
        if any(d["name"].lower() == name.lower() for d in state["geraete"]):
            raise WgError("Dieser Gerätename ist schon vergeben.", 409)
        taken = {d["ip"] for d in state["geraete"]}
        ip = next((str(h) for h in NETWORK.hosts() if str(h) != SERVER_IP and str(h) not in taken), None)
        if ip is None:
            raise WgError("Keine Adresse mehr frei.", 409)
        private, public = genkey()
        ident = secrets.token_hex(4)
        state["geraete"].append({"id": ident, "name": name, "public": public, "ip": ip, "erstellt": int(time.time())})
        self._save(state)
        return {"id": ident, "name": name, "ip": ip,
                "konfiguration": render_client(private, ip, server_public, state["adresse"], state["port"])}

    def remove_device(self, ident):
        state = self._state()
        kept = [d for d in state["geraete"] if d["id"] != ident]
        if len(kept) == len(state["geraete"]):
            raise WgError("Dieses Gerät gibt es nicht.", 404)
        removed = next(d for d in state["geraete"] if d["id"] == ident)
        state["geraete"] = kept
        self._save(state)
        return removed["name"]


# --- root-Seite -----------------------------------------------------------------------------------------------
def parse_dump(text):
    """``wg show <if> dump`` -> {öffentlicher Schlüssel: {handshake, rx, tx}}"""
    seen = {}
    for line in (text or "").splitlines()[1:]:
        parts = line.split("\t")
        if len(parts) >= 7 and valid_key(parts[0]):
            try:
                seen[parts[0]] = {"handshake": int(parts[4]), "rx": int(parts[5]), "tx": int(parts[6])}
            except ValueError:
                continue
    return seen


def sync(cfg, run=subprocess.run, now=time.time):
    """Läuft als root: Zustand prüfen, Einstellungen schreiben, Dienst starten oder stoppen, Zustand melden."""
    wg_dir = cfg["wg_dir"]
    status_file = os.path.join(cfg["status_dir"], "wireguard.json")
    unit = "wg-quick@" + INTERFACE
    state = clean_state(_read_json(os.path.join(cfg["state_dir"], "wireguard.json"))) or \
        {"aktiv": False, "adresse": "", "port": DEFAULT_PORT, "geraete": []}

    def report(**values):
        _write(status_file, json.dumps(dict(values, zeit=int(now()))), 0o644)

    def has(program):
        return run(["sh", "-c", "command -v " + program], capture_output=True, text=True, timeout=10).returncode == 0

    if not state["aktiv"]:
        run(["systemctl", "disable", "--now", unit], capture_output=True, text=True, timeout=60)
        report(aktiv=False, laeuft=False, installiert=has("wg"), meldung="")
        return
    if not has("wg-quick"):
        report(aktiv=True, laeuft=False, installiert=False,
               meldung="WireGuard ist nicht installiert. Auf dem NAS: sudo apt install wireguard-tools")
        return
    os.makedirs(wg_dir, mode=0o700, exist_ok=True)
    os.chmod(wg_dir, 0o700)
    key_file = os.path.join(wg_dir, INTERFACE + ".key")
    private = None
    try:
        with open(key_file, encoding="utf-8") as handle:
            private = handle.read().strip()
    except OSError:
        pass
    if not valid_key(private):
        private, _ = genkey()
        _write(key_file, private + "\n", 0o600)
    conf_file = os.path.join(wg_dir, INTERFACE + ".conf")
    text = render_server(private, state)
    try:
        with open(conf_file, encoding="utf-8") as handle:
            changed = handle.read() != text
    except OSError:
        changed = True
    if changed:
        _write(conf_file, text, 0o600)
    active = run(["systemctl", "is-active", unit], capture_output=True, text=True, timeout=30).stdout.strip() == "active"
    if changed or not active:
        run(["systemctl", "enable", unit], capture_output=True, text=True, timeout=60)
        started = run(["systemctl", "restart" if active else "start", unit], capture_output=True, text=True, timeout=60)
        if started.returncode != 0:
            report(aktiv=True, laeuft=False, installiert=True, server_public=public_of(private),
                   meldung="WireGuard ließ sich nicht starten. Prüfen: journalctl -u " + unit)
            return
        active = True
    dump = run(["wg", "show", INTERFACE, "dump"], capture_output=True, text=True, timeout=30)
    report(aktiv=True, laeuft=active, installiert=True, server_public=public_of(private), meldung="",
           geraete=parse_dump(dump.stdout) if dump.returncode == 0 else {})
