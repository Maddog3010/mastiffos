"""Messwerte aus /proc und /sys. Fehlt ein Wert, wird None gemeldet, nie geschätzt."""
import collections
import os
import re
import socket
import subprocess
import threading
import time


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def _times(line):
    fields = line.split()[1:9]
    if len(fields) < 5:
        return None
    values = [int(v) for v in fields]
    return sum(values), values[3] + values[4]


def cpu_times():
    return _times(_read("/proc/stat").split("\n", 1)[0])


def core_times():
    return [_times(line) for line in _read("/proc/stat").splitlines()
            if line.startswith("cpu") and line[3:4].isdigit()]


def load_percent(new, old):
    if not new or not old or new[0] <= old[0]:
        return None
    busy = 1 - (new[1] - old[1]) / (new[0] - old[0])
    return round(min(max(busy, 0), 1) * 100)


def block_devices(root="/sys/block"):
    """Eingebaute und angesteckte Laufwerke. Nur lesend, es wird nichts angefasst."""
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    result = []
    for name in names:
        if name.startswith(("loop", "ram", "zram", "dm-", "md", "sr", "nbd", "fd", "rbd", "zd")):
            continue
        base = os.path.join(root, name)
        try:
            size = int(_read(os.path.join(base, "size"))) * 512
        except ValueError:
            continue
        if size <= 0 or re.search(r"(boot\d|rpmb)$", name):
            continue
        link = os.path.realpath(base)
        if "/usb" in link:
            kind = "USB"
        elif name.startswith("mmcblk"):
            kind = "SD-Karte / eMMC"
        elif name.startswith("nvme"):
            kind = "NVMe"
        elif name.startswith("vd"):
            kind = "Virtuelle Platte"
        else:
            rotating = _read(os.path.join(base, "queue/rotational")).strip()
            kind = {"1": "Festplatte", "0": "SSD"}.get(rotating, "Laufwerk")
        model = (_read(os.path.join(base, "device/model")) or _read(os.path.join(base, "device/name"))).strip()
        result.append({"name": name, "groesse": size, "art": kind, "modell": model or None})
    return result


def net_bytes():
    received = sent = 0
    for line in _read("/proc/net/dev").splitlines()[2:]:
        name, _, rest = line.partition(":")
        name = name.strip()
        if name == "lo" or name.startswith(("veth", "docker", "br-", "tun", "wg")):
            continue
        values = rest.split()
        if len(values) >= 9:
            received += int(values[0])
            sent += int(values[8])
    return received, sent


def memory():
    values = {}
    for line in _read("/proc/meminfo").splitlines():
        key, _, rest = line.partition(":")
        values[key] = int(rest.split()[0]) * 1024 if rest.split() else 0
    if "MemTotal" not in values or "MemAvailable" not in values:
        return None
    return {"gesamt": values["MemTotal"], "belegt": values["MemTotal"] - values["MemAvailable"]}


def temperature():
    try:
        return round(int(_read("/sys/class/thermal/thermal_zone0/temp")) / 1000, 1)
    except ValueError:
        return None


def machine():
    container = _read("/run/systemd/container").strip()
    if container:
        return {"art": "container", "name": "Container (%s)" % container.upper()}
    model = _read("/proc/device-tree/model").strip("\0\n ")
    if model:
        return {"art": "pi" if "Raspberry" in model else "geraet", "name": model}
    return {"art": "rechner", "name": "Linux-Rechner"}


def uptime():
    try:
        return int(float(_read("/proc/uptime").split()[0]))
    except (ValueError, IndexError):
        return None


def address():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))     # sendet nichts, wählt nur die Schnittstelle
        return probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()


def mount_of(path):
    best = ("", None, None)
    for line in _read("/proc/self/mountinfo").splitlines():
        left, _, right = line.partition(" - ")
        left, right = left.split(), right.split()
        if len(left) < 5 or len(right) < 2:
            continue
        point = left[4].replace("\\040", " ")
        if (path == point or path.startswith(point.rstrip("/") + "/")) and len(point) >= len(best[0]):
            best = (point, right[0], right[1])
    return {"punkt": best[0], "format": best[1], "geraet": best[2]}


def disk(path):
    try:
        info = os.statvfs(path)
        own = os.stat(path).st_dev != os.stat("/").st_dev
    except OSError:
        return None
    result = mount_of(os.path.abspath(path))
    result.update(gesamt=info.f_blocks * info.f_frsize, frei=info.f_bavail * info.f_frsize,
                  belegt=(info.f_blocks - info.f_bfree) * info.f_frsize, eigenes=own)
    return result


def power_flags(text):
    """Wertet 'throttled=0x50000' von vcgencmd aus."""
    try:
        bits = int(text.strip().split("=")[1], 16)
    except (IndexError, ValueError):
        return None
    return {"unterspannung_jetzt": bool(bits & 0x1), "unterspannung_frueher": bool(bits & 0x10000),
            "gedrosselt_jetzt": bool(bits & 0x4)}


class Monitor(threading.Thread):
    INTERVAL = 3

    def __init__(self):
        super().__init__(daemon=True)
        self.cpu = None
        self.cores = []
        self._cores = core_times()
        self.history = collections.deque(maxlen=60)
        self.power = None
        self._last = (cpu_times(), net_bytes(), time.monotonic())
        self._power_at = 0

    def sample(self):
        cpu, net, now = cpu_times(), net_bytes(), time.monotonic()
        old_cpu, old_net, then = self._last
        seconds = max(now - then, 0.001)
        value = load_percent(cpu, old_cpu)
        if value is not None:
            self.cpu = value
        cores = core_times()
        if len(cores) == len(self._cores):
            self.cores = [load_percent(a, b) or 0 for a, b in zip(cores, self._cores)]
        self._cores = cores
        self.history.append((max(0, int((net[0] - old_net[0]) / seconds)),
                             max(0, int((net[1] - old_net[1]) / seconds))))
        self._last = (cpu, net, now)
        if now - self._power_at > 30:
            self._power_at = now
            try:
                output = subprocess.run(["vcgencmd", "get_throttled"], capture_output=True,
                                        text=True, timeout=5, check=True).stdout
                self.power = power_flags(output)
            except (OSError, subprocess.SubprocessError):
                self.power = None

    def run(self):
        while True:
            time.sleep(self.INTERVAL)
            try:
                self.sample()
            except Exception as error:      # Messung darf den Dienst nie beenden
                print("Messfehler:", error)
