"""Konfiguration. Die Datei gehört root; der Dienst darf sie nur lesen."""
import json
import os

VERSION = "0.47.0"
DEFAULT_PATH = "/etc/basalt/basalt.conf"
DEFAULTS = {
    "data_dir": "/srv/basalt/daten",
    "state_dir": "/var/lib/basalt",
    "status_dir": "/var/lib/basalt-status",
    "smb_conf": "/etc/basalt/smb-shares.conf",
    "bind": "0.0.0.0",
    "port": 8080,                     # ohne Verschlüsselung nur noch Weiterleitung
    "https_port": 8443,               # die eigentliche Oberfläche
    "tls_dir": "/etc/basalt/tls",
    "key_file": "/etc/basalt/update.pub",
    "app_dir": "/opt/basaltos",
    "run_dir": "/run/basalt-auftrag",
    "usb_dir": "/run/basalt-usb",       # hier bindet der root-Dienst USB-Datenträger nur lesend ein
    "dienst_benutzer": "basalt",
    "fruit_modules": ["/usr/lib/*/samba/vfs/fruit.so", "/usr/lib/samba/vfs/fruit.so"],
    "tun_path": "/dev/net/tun",              # fehlt im Container (Proxmox LXC), dann startet Tailscale nicht
    "container_file": "/run/systemd/container",
    "wg_dir": "/etc/wireguard",              # root-eigen: Schlüssel und Einstellungen des WireGuard-Zugangs
    "sftp_dir": "/var/lib/mastiffos-sftp",   # root-eigen: Schlüssel, Hostschlüssel und die Käfige der SFTP-Benutzer
    "nfs_datei": "/etc/exports.d/mastiffos.exports",
    "exportfs": "/usr/sbin/exportfs",
    "sshd": "/usr/sbin/sshd",
    "avahi_datei": "/etc/avahi/services/mastiffos-zeitmaschine.service",
    "recycle_modules": ["/usr/lib/*/samba/vfs/recycle.so", "/usr/lib/samba/vfs/recycle.so"],
    # hier liegen die signierten Veröffentlichungen
    "update_url": "https://github.com/Maddog3010/mastiffos/releases/latest/download/",
}


def load(path=None):
    path = path or os.environ.get("BASALT_CONF", DEFAULT_PATH)
    cfg = dict(DEFAULTS)
    with open(path, encoding="utf-8") as handle:
        cfg.update(json.load(handle))
    return cfg
