"""Zertifikate für die verschlüsselte Oberfläche. Läuft als root (Dienst basalt-zertifikat).

Es gibt zwei Stufen: Eine eigene kleine Zertifizierungsstelle (zehn Jahre), der du
auf PC und iPad einmal vertraust, und daraus das Zertifikat des Servers (gut zwei Jahre,
unter Apples Grenze von 825 Tagen). Der geheime Schlüssel der Zertifizierungsstelle bleibt
root; nur der Schlüssel des Servers ist für den Webdienst lesbar. Die Zertifizierungsstelle
darf nur für private Adressen und den Rechnernamen unterschreiben.
"""
import datetime
import hashlib
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import tempfile
import time

CA_DAYS = 3650
SERVER_DAYS = 800
RENEW_BEFORE = 60 * 86400
NAME = re.compile(r"[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
PRIVATE_NETS = ("10.0.0.0/255.0.0.0", "172.16.0.0/255.240.0.0", "192.168.0.0/255.255.0.0",
                "127.0.0.0/255.0.0.0", "169.254.0.0/255.255.0.0")
PRIVATE_NETS6 = ("fc00::/fe00::", "fe80::/ffc0::", "::1/ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff")
TAILSCALE_NETS = ("100.64.0.0/255.192.0.0", "fd7a:115c:a1e0::/ffff:ffff:ffff::")      # nur für neue Zertifizierungsstellen
TAILSCALE_DNS = "ts.net"
FILES = ("ca.key", "ca.crt", "server.key", "server.crt")
LOCAL_SUFFIXES = ("local", "lan", "home", "fritz.box", "home.arpa", "speedport.ip", "internal")   # wie in server.py
ALLOWED = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8",
                                              "169.254.0.0/16", "fc00::/7", "fe80::/10", "::1/128")]   # = PRIVATE_NETS*


class CertError(Exception):
    pass


def openssl(args, run=subprocess.run, **kw):
    try:
        return run(["openssl", *args], check=True, capture_output=True, timeout=120, **kw).stdout
    except (OSError, subprocess.SubprocessError) as error:
        raise CertError("openssl: %s" % type(error).__name__) from None


def addresses(run=subprocess.run):
    """Eigene Adressen. Nur Zahlen, nie ein Name aus fremder Hand."""
    try:
        out = run(["hostname", "-I"], capture_output=True, text=True, timeout=10).stdout.split()
    except (OSError, subprocess.SubprocessError):
        out = []
    found = []
    for item in out:
        try:
            ip = ipaddress.ip_address(item.split("%")[0])
        except ValueError:
            continue
        if ip.is_loopback or ip.is_multicast or ip.is_unspecified or not permitted(ip):
            continue                    # eine öffentliche Adresse darf die Zertifizierungsstelle nicht unterschreiben
        if str(ip) not in found:
            found.append(str(ip))
    return found[:16]


def permitted(ip):
    return any(ip.version == net.version and ip in net for net in ALLOWED)


def short_name(hostname):
    short = hostname.lower().split(".")[0]
    return short if NAME.fullmatch(short) else "mastiff-nas"


def host_names(hostname):
    short = short_name(hostname)
    return [short] + [short + "." + suffix for suffix in LOCAL_SUFFIXES] + ["localhost"]


def wanted_names(hostname, ips, extra=None):
    """extra: (Tailscale-Adressen, Tailnet-Name); nur wenn die Zertifizierungsstelle sie unterschreiben darf."""
    keep = []
    for item in ips:
        try:
            if permitted(ipaddress.ip_address(item)) and item not in keep:
                keep.append(item)
        except ValueError:
            continue
    names, addrs = host_names(hostname), ["127.0.0.1", *[i for i in keep if i != "127.0.0.1"]]
    if extra:
        from .tailscale import NAME as TS_NAME, is_tailscale
        addrs += [i for i in extra[0] if is_tailscale(i) and i not in addrs]
        if extra[1] and TS_NAME.match(extra[1]) and extra[1] not in names:
            names.append(extra[1])
    return names, addrs


def _read_san(cert, run=subprocess.run):
    try:
        text = openssl(["x509", "-in", cert, "-noout", "-ext", "subjectAltName"], run).decode("utf-8", "replace")
    except CertError:
        return None
    dns = sorted(re.findall(r"DNS:([^,\s]+)", text))
    ips = sorted(re.findall(r"IP Address:([^,\s]+)", text))
    return dns, ips


def _expires_soon(cert, seconds, run=subprocess.run):
    try:
        run(["openssl", "x509", "-in", cert, "-noout", "-checkend", str(int(seconds))],
            check=True, capture_output=True, timeout=30)
        return False
    except subprocess.CalledProcessError:
        return True
    except (OSError, subprocess.SubprocessError):
        return True


def _end_date(cert, run=subprocess.run):
    try:
        text = openssl(["x509", "-in", cert, "-noout", "-enddate"], run).decode().strip()
        return int(datetime.datetime.strptime(text.split("=", 1)[1], "%b %d %H:%M:%S %Y %Z")
                   .replace(tzinfo=datetime.timezone.utc).timestamp())
    except (CertError, ValueError, IndexError):
        return None


def _ca_matches(cert, hostname, run=subprocess.run):
    """Die Zertifizierungsstelle darf nur für diesen Rechnernamen unterschreiben."""
    short = short_name(hostname)
    try:
        return ("(%s)" % short) in openssl(["x509", "-in", cert, "-noout", "-subject"], run).decode("utf-8", "replace")
    except CertError:
        return False


def _fingerprint(cert):
    try:
        with open(cert, encoding="ascii") as handle:
            der = ssl.PEM_cert_to_DER_cert(handle.read())
    except (OSError, ValueError):
        return None
    digest = hashlib.sha256(der).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def _write_private(path, data):
    old = os.umask(0o077)
    try:
        with open(path, "wb") as handle:
            handle.write(data)
    finally:
        os.umask(old)


def _make_ca(folder, hostname, run):
    key, cert = os.path.join(folder, "ca.key"), os.path.join(folder, "ca.crt")
    _write_private(key, openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"], run))
    short = short_name(hostname)
    limits = ",".join(["permitted;DNS:" + n for n in host_names(hostname)]
                      + ["permitted;DNS:" + TAILSCALE_DNS]
                      + ["permitted;IP:" + n for n in PRIVATE_NETS + PRIVATE_NETS6 + TAILSCALE_NETS])
    out = openssl(["req", "-x509", "-new", "-key", key, "-sha256", "-days", str(CA_DAYS),
                   "-subj", "/CN=MastiffOS Zertifizierungsstelle (%s)" % short,
                   "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
                   "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                   "-addext", "subjectKeyIdentifier=hash",
                   "-addext", "nameConstraints=" + limits], run)
    with open(cert, "wb") as handle:
        handle.write(out)
    os.chmod(cert, 0o644)


def ca_allows_tailscale(cert, run=subprocess.run):
    """Hat diese Zertifizierungsstelle die Tailscale-Adressen in ihren Grenzen? Ältere haben sie nicht."""
    try:
        return "100.64.0.0" in openssl(["x509", "-in", cert, "-noout", "-ext", "nameConstraints"], run).decode("utf-8", "replace")
    except CertError:
        return False


def _make_server(folder, hostname, ips, run, group=None, extra=None):
    dns, ip_list = wanted_names(hostname, ips, extra)
    short = dns[0]
    key, cert = os.path.join(folder, "server.key"), os.path.join(folder, "server.crt")
    san = ",".join(["DNS:" + n for n in dns] + ["IP:" + n for n in ip_list])
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        new_key, request, serial = (os.path.join(tmp, n) for n in ("key", "csr", "serial"))
        _write_private(new_key, openssl(["genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"], run))
        _write_private(request, openssl(["req", "-new", "-key", new_key, "-subj", "/CN=" + short], run))
        extension = os.path.join(tmp, "ext")
        with open(extension, "w", encoding="ascii") as handle:
            handle.write("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                         "extendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\n"
                         "authorityKeyIdentifier=keyid\nsubjectAltName=%s\n" % san)
        out = openssl(["x509", "-req", "-in", request, "-CA", os.path.join(folder, "ca.crt"),
                       "-CAkey", os.path.join(folder, "ca.key"), "-set_serial",
                       "0x" + os.urandom(12).hex(), "-days", str(SERVER_DAYS), "-sha256",
                       "-extfile", extension], run)
        # Reihenfolge: erst Zertifikat prüfen, dann austauschen
        candidate = os.path.join(tmp, "crt")
        with open(candidate, "wb") as handle:
            handle.write(out)
        openssl(["verify", "-CAfile", os.path.join(folder, "ca.crt"), candidate], run)
        os.replace(new_key, key)
        os.replace(candidate, cert)
    os.chmod(key, 0o640)
    os.chmod(cert, 0o644)
    if group is not None:
        try:
            os.chown(key, 0, group)
        except OSError:
            pass


def ensure(folder, hostname=None, ips=None, group=None, run=subprocess.run, now=time.time, tailscale=None):
    """Legt fehlende Zertifikate an und erneuert das des Servers bei Bedarf.
    Gibt zurück, ob sich etwas geändert hat."""
    hostname = hostname or socket.gethostname()
    ips = addresses(run) if ips is None else ips
    os.makedirs(folder, mode=0o755, exist_ok=True)
    os.chmod(folder, 0o755)
    changed = False
    ca, ca_key, crt = (os.path.join(folder, n) for n in ("ca.crt", "ca.key", "server.crt"))
    if (not (os.path.isfile(ca) and os.path.isfile(ca_key)) or _expires_soon(ca, 90 * 86400, run)
            or not _ca_matches(ca, hostname, run)):
        _make_ca(folder, hostname, run)
        changed = True
    extra = tailscale if tailscale and ca_allows_tailscale(ca, run) else None
    dns, ip_list = wanted_names(hostname, ips, extra)
    current = _read_san(crt, run) if os.path.isfile(crt) else None
    stale = (current is None or current != (sorted(dns), sorted(ip_list))
             or _expires_soon(crt, RENEW_BEFORE, run) or changed)
    if not stale:
        # ein Zertifikat, das nicht zur Zertifizierungsstelle passt, taugt nicht
        try:
            openssl(["verify", "-CAfile", ca, crt], run)
        except CertError:
            stale = True
    if stale:
        _make_server(folder, hostname, ips, run, group, extra)
        changed = True
    return changed


TS_RENEW = 30 * 86400
TS_FILES = ("tailscale.crt", "tailscale.key", "tailscale.name")
TS_HOST = re.compile(r"[a-z0-9-]{1,63}\.[a-z0-9-]{1,63}\.ts\.net")


def _ts_hint(text):
    low = text.lower()
    if "https" in low and ("not enabled" in low or "disabled" in low or "enable" in low):
        return ("In deinem Tailnet sind HTTPS-Zertifikate noch aus. In der Tailscale-Verwaltung unter DNS "
                "„MagicDNS“ und „HTTPS Certificates“ einschalten, dann hier erneut versuchen.")
    if "magicdns" in low:
        return "In der Tailscale-Verwaltung unter DNS zuerst „MagicDNS“ einschalten, dann hier erneut versuchen."
    return "Tailscale konnte kein Zertifikat holen: " + " ".join(text.split())[:240]


def remove_tailscale(folder):
    for name in TS_FILES:
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass


def ensure_tailscale(folder, name, group=None, run=subprocess.run):
    """Holt über Tailscale ein öffentlich gültiges Zertifikat (Let's Encrypt) für den .ts.net-Namen.
    -> (geändert, Fehlermeldung oder "")"""
    if not name or not TS_HOST.fullmatch(name):
        remove_tailscale(folder)
        return False, ""
    crt, key, label = (os.path.join(folder, n) for n in TS_FILES)
    current = _read_san(crt, run) if os.path.isfile(crt) and os.path.isfile(key) else None
    try:
        with open(label, encoding="utf-8") as handle:
            same = handle.read().strip() == name
    except OSError:
        same = False
    if current and same and name in current[0] and not _expires_soon(crt, TS_RENEW, run):
        return False, ""
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        new_crt, new_key = os.path.join(tmp, "crt"), os.path.join(tmp, "key")
        try:
            result = run(["tailscale", "cert", "--cert-file", new_crt, "--key-file", new_key, name],
                         capture_output=True, text=True, timeout=180)
        except (OSError, subprocess.SubprocessError) as error:
            return False, _ts_hint(str(error))
        if result.returncode != 0 or not os.path.isfile(new_crt) or not os.path.isfile(new_key):
            return False, _ts_hint((result.stderr or "") + (result.stdout or ""))
        san = _read_san(new_crt, run)
        if not san or name not in san[0]:
            return False, "Das Zertifikat von Tailscale passt nicht zum Namen " + name + "."
        os.chmod(new_key, 0o640)
        if group is not None:
            try:
                os.chown(new_key, 0, group)
            except OSError:
                pass
        os.chmod(new_crt, 0o644)
        os.replace(new_key, key)
        os.replace(new_crt, crt)
    with open(label + ".neu", "w", encoding="utf-8") as handle:
        handle.write(name + "\n")
    os.chmod(label + ".neu", 0o644)
    os.replace(label + ".neu", label)
    return True, ""


def write_status(folder, status_dir, ts_message=None):
    """Angaben für die Oberfläche (kein Geheimnis)."""
    ca, crt = os.path.join(folder, "ca.crt"), os.path.join(folder, "server.crt")
    san = _read_san(crt) if os.path.isfile(crt) else None
    info = {"zeit": int(time.time()), "ca_fingerabdruck": _fingerprint(ca), "ca_ablauf": _end_date(ca),
            "server_ablauf": _end_date(crt),
            "namen": (san[0] + san[1]) if san else [], "tailscale_zertifikat": ca_allows_tailscale(ca)}
    ts_crt = os.path.join(folder, "tailscale.crt")
    try:
        with open(os.path.join(folder, "tailscale.name"), encoding="utf-8") as handle:
            ts_name = handle.read().strip()
    except OSError:
        ts_name = ""
    info["tailscale_https"] = {"name": ts_name if os.path.isfile(ts_crt) and TS_HOST.fullmatch(ts_name) else "",
                               "ablauf": _end_date(ts_crt) if os.path.isfile(ts_crt) else None, "meldung": ts_message or ""}
    os.makedirs(status_dir, mode=0o755, exist_ok=True)
    path = os.path.join(status_dir, "zertifikat.json")
    with open(path + ".neu", "w", encoding="utf-8") as handle:
        json.dump(info, handle)
    os.chmod(path + ".neu", 0o644)
    os.replace(path + ".neu", path)
    return info
