"""SFTP: Dateizugriff per SSH, nur mit Schlüssel, nur in den eigenen Freigaben.

Ein eigener, abgeschotteter sshd (nicht der Anmelde-sshd des Rechners) läuft auf einem eigenen Port.
Jeder Benutzer landet in einem Käfig (chroot), in den nur seine erlaubten Freigaben eingehängt sind;
„nur lesen“ wird schreibgeschützt eingehängt. Es gibt keine Passwörter, keine Shell, kein Weiterleiten.

Teil 1 (Webdienst): Einstellungen und Schlüssel verwalten, Stand anzeigen.
Teil 2 (root, ``sync``): wird bei jeder Übernahme der Freigaben mit aufgerufen und prüft alles neu.
"""
import json
import os
import pwd
import re
import stat
import subprocess

from . import users
from .files import FileError
from .shares import valid_name as valid_share

LIMIT = 262144
MAX_KEYS = 10
KEY = re.compile(r"^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)|sk-ssh-ed25519@openssh\.com) "
                 r"([A-Za-z0-9+/]{40,4096}={0,2})(?: ([^\x00-\x1f\x7f]{0,100}))?$")
PORT_RANGE = (1024, 65535)
GROUP = users.MAIN                      # gemeinsame Gruppe der Dateien (wie bei Samba: force group)

CONFIG = """# Von MastiffOS erzeugt. Änderungen hier werden überschrieben.
Port {port}
HostKey {base}/host_ed25519
PidFile /run/basalt-sftp.pid
AllowUsers {users}
AuthenticationMethods publickey
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitEmptyPasswords no
PermitRootLogin no
UsePAM yes
AuthorizedKeysFile {base}/keys/%u
StrictModes yes
MaxAuthTries 3
LoginGraceTime 30
MaxStartups 10:30:30
AllowTcpForwarding no
AllowAgentForwarding no
AllowStreamLocalForwarding no
GatewayPorts no
X11Forwarding no
PermitTunnel no
PermitTTY no
PermitUserEnvironment no
PrintMotd no
Subsystem sftp internal-sftp -u 007
ChrootDirectory {base}/root/%u
ForceCommand internal-sftp -u 007
"""


def clean_key(line):
    """Eine gültige öffentliche Schlüsselzeile oder FileError."""
    if not isinstance(line, str) or len(line) > 5000:
        raise FileError("Das ist kein öffentlicher SSH-Schlüssel.")
    line = " ".join(line.strip().split(" "))
    if not KEY.match(line):
        raise FileError("Das ist kein öffentlicher SSH-Schlüssel. Er beginnt mit „ssh-ed25519“ oder „ssh-rsa“ und steht in einer Datei, die auf „.pub“ endet.")
    return line


def valid_port(port):
    return isinstance(port, int) and not isinstance(port, bool) and PORT_RANGE[0] <= port <= PORT_RANGE[1]


def _read_json(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("keine normale Datei")
        raw = handle.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("Datei zu groß")
    return json.loads(raw.decode("utf-8"))


def sanitize(data):
    """Wunschdatei des Webdienstes -> sichere Form. Alles Unbrauchbare fällt weg."""
    data = data if isinstance(data, dict) else {}
    keys = {}
    raw = data.get("schluessel") if isinstance(data.get("schluessel"), dict) else {}
    for name, lines in raw.items():
        if not (name == users.MAIN or users.valid_name(name)) or not isinstance(lines, list):
            continue
        good = []
        for line in lines[:MAX_KEYS]:
            try:
                good.append(clean_key(line))
            except FileError:
                continue
        if good:
            keys[name] = good
    port = data.get("port") if valid_port(data.get("port")) else 2222
    return {"aktiv": data.get("aktiv") is True, "port": port, "schluessel": keys}


# ---------------------------------------------------------------- Webdienst
class Sftp:
    def __init__(self, cfg, shares):
        self.file = os.path.join(cfg["state_dir"], "sftp.json")
        self.status_file = os.path.join(cfg["status_dir"], "sftp.json")
        self.shares = shares

    def load(self):
        try:
            return sanitize(_read_json(self.file))
        except (OSError, ValueError):
            return sanitize({})

    def _save(self, data):
        tmp = self.file + ".neu"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o640)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        os.replace(tmp, self.file)
        self.shares.request_apply()

    def status(self):
        try:
            data = _read_json(self.status_file)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def overview(self, name, admin):
        data = self.load()
        state = self.status()
        out = {"eigene": [self._describe(k) for k in data["schluessel"].get(name, [])],
               "moeglich": state.get("moeglich") is True}
        if admin:
            out.update({"aktiv": data["aktiv"], "port": data["port"], "laeuft": state.get("laeuft") is True,
                        "fingerabdruck": state.get("fingerabdruck"), "fehler": state.get("fehler"),
                        "benutzer": state.get("benutzer", [])})
        return out

    @staticmethod
    def _describe(line):
        match = KEY.match(line)
        return {"art": match.group(1), "kommentar": match.group(3) or "", "ende": match.group(2)[-12:]}

    def configure(self, active, port):
        if not isinstance(active, bool):
            raise FileError("Ungültige Angabe.")
        if not valid_port(port):
            raise FileError("Der Port muss zwischen %d und %d liegen." % PORT_RANGE)
        data = self.load()
        data["aktiv"], data["port"] = active, port
        self._save(data)

    def add_key(self, name, line):
        line = clean_key(line)
        data = self.load()
        mine = data["schluessel"].setdefault(name, [])
        if line.split(" ")[1] in [k.split(" ")[1] for k in mine]:
            raise FileError("Dieser Schlüssel ist schon hinterlegt.", 409)
        if len(mine) >= MAX_KEYS:
            raise FileError("Mehr als %d Schlüssel pro Benutzer gehen nicht." % MAX_KEYS, 409)
        mine.append(line)
        self._save(data)

    def remove_key(self, name, ende):
        data = self.load()
        mine = data["schluessel"].get(name, [])
        left = [k for k in mine if k.split(" ")[1][-12:] != ende]
        if len(left) == len(mine):
            raise FileError("Diesen Schlüssel gibt es nicht.", 404)
        if left:
            data["schluessel"][name] = left
        else:
            data["schluessel"].pop(name, None)
        self._save(data)


# ---------------------------------------------------------------- root
def _mounts(base):
    """Bestehende Einhängepunkte unter base/root -> {Pfad: schreibgeschützt?}"""
    found = {}
    prefix = os.path.join(base, "root") + "/"
    try:
        with open("/proc/self/mountinfo", encoding="utf-8") as handle:
            for line in handle:
                parts = line.split()
                if len(parts) > 5:
                    point = parts[4].replace("\\040", " ")
                    if point.startswith(prefix):
                        found[point] = "ro" in parts[5].split(",")
    except OSError:
        pass
    return found


def plan(wishes, accounts, data_dir, exists=os.path.isdir):
    """{Benutzer: {Freigabe: schreibgeschützt?}} nach denselben Regeln wie bei Samba."""
    from .apply import access_lists
    result = {}
    for share in wishes["freigaben"]:
        path = os.path.join(data_dir, share["name"])
        if not share["aktiv"] or not valid_share(share["name"]) or os.path.islink(path) or not exists(path):
            continue
        valid, writers = access_lists(share, accounts)
        for name in valid:
            result.setdefault(name, {})[share["name"]] = share["nur_lesen"] or name not in writers
    return result


def _write(path, text, mode=0o644):
    tmp = path + ".neu"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _state(cfg, **values):
    os.makedirs(cfg["status_dir"], mode=0o755, exist_ok=True)
    _write(os.path.join(cfg["status_dir"], "sftp.json"), json.dumps(values, ensure_ascii=False))


def teardown(cfg, run, base):
    run(["systemctl", "disable", "--now", "basalt-sftp.service"], check=False)
    for point in sorted(_mounts(base), reverse=True):
        run(["umount", "-l", point], check=False)
    root = os.path.join(base, "root")
    for user in _listdir(root):
        folder = os.path.join(root, user)
        for share in _listdir(folder):
            _rmdir(os.path.join(folder, share))
        _rmdir(folder)


def _listdir(path):
    try:
        return os.listdir(path)
    except OSError:
        return []


def _rmdir(path):
    try:
        os.rmdir(path)               # nur leere Ordner: ein eingehängter Ordner lässt sich nie so löschen
    except OSError:
        pass


def sync(cfg, run, wishes, accounts, now=None):
    """Gleicht den SFTP-Dienst mit den Wünschen ab. Fehler hier dürfen die Samba-Übernahme nie stören."""
    base, sshd = cfg["sftp_dir"], cfg["sshd"]
    possible = os.access(sshd, os.X_OK)
    try:
        wish = sanitize(_read_json(os.path.join(cfg["state_dir"], "sftp.json")))
    except (OSError, ValueError):
        wish = sanitize({})
    if not wish["aktiv"] and not os.path.isdir(base):          # nie benutzt: nichts anlegen
        _state(cfg, moeglich=possible, laeuft=False, benutzer=[], fehler=None)
        return
    try:
        os.makedirs(os.path.join(base, "keys"), mode=0o755, exist_ok=True)
        os.makedirs(os.path.join(base, "root"), mode=0o755, exist_ok=True)
        for path in (base, os.path.join(base, "keys"), os.path.join(base, "root")):
            os.chmod(path, 0o755)
        wanted = plan(wishes, accounts, cfg["data_dir"])
        allowed = sorted(name for name in wanted if name in wish["schluessel"] and _has_account(name))
        if not wish["aktiv"] or not possible or not allowed:
            teardown(cfg, run, base)
            _state(cfg, moeglich=possible, laeuft=False, benutzer=[],
                   fehler=None if possible or not wish["aktiv"] else "Es fehlt das Paket openssh-server. Nachholen: sudo apt install openssh-server")
            return
        if not os.path.exists(os.path.join(base, "host_ed25519")):
            run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "mastiffos-sftp", "-f", os.path.join(base, "host_ed25519")],
                check=True, capture_output=True, timeout=60)
        prepare_users(run, allowed)
        _write_keys(base, wish["schluessel"], allowed)
        _mount_all(base, wanted, allowed, cfg["data_dir"], run)
        text = CONFIG.format(port=wish["port"], base=base, users=" ".join(allowed))
        candidate = os.path.join(base, "sshd_config.pruefen")
        _write(candidate, text)
        try:
            run([sshd, "-t", "-f", candidate], check=True, capture_output=True, timeout=30)
        finally:
            os.unlink(candidate)
        config_file = os.path.join(base, "sshd_config")
        try:
            with open(config_file, encoding="utf-8") as handle:
                before = handle.read()
        except OSError:
            before = None
        _write(config_file, text)
        run(["systemctl", "enable", "basalt-sftp.service"], check=False, capture_output=True)
        run(["systemctl", "restart" if before is not None and before != text else "start", "basalt-sftp.service"],
            check=True, capture_output=True, timeout=60)
        if before == text:
            run(["systemctl", "reload", "basalt-sftp.service"], check=False, capture_output=True)    # neue Schlüssel/Rechte
        finger = run(["ssh-keygen", "-l", "-E", "sha256", "-f", os.path.join(base, "host_ed25519.pub")],
                     check=False, capture_output=True, text=True, timeout=30)
        _state(cfg, moeglich=True, laeuft=True, port=wish["port"], benutzer=allowed,
               fingerabdruck=(getattr(finger, "stdout", "") or "").split(" ")[1] if " " in (getattr(finger, "stdout", "") or "") else None,
               fehler=None)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        _state(cfg, moeglich=possible, laeuft=False, benutzer=[], fehler="SFTP ließ sich nicht einrichten (%s)." % type(error).__name__)


def _has_account(name):
    try:
        pwd.getpwnam(name)
    except KeyError:
        return False
    return True


def prepare_users(run, names):
    """Die Benutzer arbeiten mit der Gruppe der Dateien, damit alle Seiten (Samba, Web, SFTP) dieselben Dateien lesen."""
    import grp
    try:
        gid = grp.getgrnam(GROUP).gr_gid
    except KeyError:
        return
    for name in names:
        if name != users.MAIN and pwd.getpwnam(name).pw_gid != gid:
            run(["usermod", "-g", GROUP, name], check=False, capture_output=True, timeout=30)


def _write_keys(base, keys, allowed):
    folder = os.path.join(base, "keys")
    for old in _listdir(folder):
        if old not in allowed:
            try:
                os.unlink(os.path.join(folder, old))
            except OSError:
                pass
    for name in allowed:
        _write(os.path.join(folder, name), "\n".join(keys[name]) + "\n", 0o644)


def _mount_all(base, wanted, allowed, data_dir, run):
    root = os.path.join(base, "root")
    desired = {}
    for name in allowed:
        for share, readonly in wanted[name].items():
            desired[os.path.join(root, name, share)] = (os.path.join(data_dir, share), readonly)
    current = _mounts(base)
    for point in sorted(set(current) - set(desired), reverse=True):
        run(["umount", "-l", point], check=False, capture_output=True, timeout=60)
    for name in _listdir(root):
        folder = os.path.join(root, name)
        if name not in allowed:
            for share in _listdir(folder):
                _rmdir(os.path.join(folder, share))
            _rmdir(folder)
    for point, (source, readonly) in sorted(desired.items()):
        folder = os.path.dirname(point)
        os.makedirs(folder, mode=0o755, exist_ok=True)
        os.chmod(folder, 0o755)
        os.makedirs(point, mode=0o755, exist_ok=True)
        if point not in current:
            run(["mount", "--bind", source, point], check=True, capture_output=True, timeout=60)
            current[point] = False
        if current[point] != readonly:
            run(["mount", "-o", "remount,bind," + ("ro" if readonly else "rw"), point], check=True, capture_output=True, timeout=60)
    for name in allowed:
        for share in _listdir(os.path.join(root, name)):
            if os.path.join(root, name, share) not in desired:
                _rmdir(os.path.join(root, name, share))
