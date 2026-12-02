#!/usr/bin/env bash
# Legt auf einem Proxmox-Host eine fertige MastiffOS-VM an (Debian-Cloud-Image + automatische Einrichtung).
# Aufruf auf dem Proxmox-Host als root:  bash image/proxmox-vm.sh [Optionen]
set -euo pipefail
HIER="$(cd "$(dirname "$0")" && pwd)"
VMID=""; NAME=mastiffos; SPEICHER=local-lvm; SNIPPETS=local; BRUECKE=vmbr0
KERNE=2; RAM=2048; SYSTEM=16; DATEN=0; SCHLUESSEL=""
DEBIAN_URL="${DEBIAN_URL:-https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2}"
die() { printf 'ABBRUCH: %s\n' "$*" >&2; exit 1; }
hilfe() { cat <<TXT
Optionen: --vmid N  --name NAME  --speicher STORAGE (Standard local-lvm)  --snippets STORAGE (Standard local)
          --bruecke vmbr0  --kerne 2  --ram MB (2048)  --system GB (16)  --daten GB (zweite Platte, 0 = keine)
          --ssh-schluessel DATEI (öffentlicher Schlüssel für den Benutzer "debian")
TXT
}
while [ $# -gt 0 ]; do
  case "$1" in
    --vmid) VMID="${2:?}"; shift 2 ;; --name) NAME="${2:?}"; shift 2 ;; --speicher) SPEICHER="${2:?}"; shift 2 ;;
    --snippets) SNIPPETS="${2:?}"; shift 2 ;; --bruecke) BRUECKE="${2:?}"; shift 2 ;; --kerne) KERNE="${2:?}"; shift 2 ;;
    --ram) RAM="${2:?}"; shift 2 ;; --system) SYSTEM="${2:?}"; shift 2 ;; --daten) DATEN="${2:?}"; shift 2 ;;
    --ssh-schluessel) SCHLUESSEL="${2:?}"; shift 2 ;; -h|--help) hilfe; exit 0 ;; *) hilfe; die "Unbekannte Option: $1" ;;
  esac
done
[ "$(id -u)" -eq 0 ] || die "Bitte als root auf dem Proxmox-Host starten."
command -v qm >/dev/null || die "Dieses Skript gehört auf einen Proxmox-Host (qm nicht gefunden)."
for zahl in "$KERNE" "$RAM" "$SYSTEM" "$DATEN"; do case "$zahl" in ''|*[!0-9]*) die "Zahlen erwartet: $zahl" ;; esac; done
case "$NAME" in *[!a-z0-9-]*|'') die "Der Name darf nur a-z, 0-9 und - enthalten." ;; esac
[ -n "$VMID" ] || VMID="$(pvesh get /cluster/nextid)"
qm status "$VMID" >/dev/null 2>&1 && die "VM $VMID gibt es schon."
[ "$SYSTEM" -ge 8 ] || die "Die Systemplatte braucht mindestens 8 GB."

TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
IMG="/var/lib/vz/template/iso/$(basename "$DEBIAN_URL")"
if [ ! -f "$IMG" ]; then
  echo "==> Lade $(basename "$DEBIAN_URL")"
  curl -fL --retry 3 -o "$TMP/img" "$DEBIAN_URL"
  BASIS="$(dirname "$DEBIAN_URL")"
  curl -fsSL "$BASIS/SHA512SUMS" -o "$TMP/sums" || die "Prüfsummen nicht erreichbar."
  SOLL="$(awk -v f="$(basename "$DEBIAN_URL")" '$2==f{print $1}' "$TMP/sums")"
  [ -n "$SOLL" ] && [ "$(sha512sum "$TMP/img" | awk '{print $1}')" = "$SOLL" ] || die "Prüfsumme des Debian-Images stimmt nicht."
  mkdir -p "$(dirname "$IMG")"; mv "$TMP/img" "$IMG"
fi

echo "==> Packe MastiffOS"
bash "$HIER/paket.sh" "$TMP/mastiffos.tar.gz" >/dev/null
SNIPDIR="$(pvesm path "$SNIPPETS:snippets/x.yaml" 2>/dev/null | xargs -r dirname)" || true
[ -n "$SNIPDIR" ] || die "Speicher '$SNIPPETS' kennt keine Snippets. In Proxmox unter Datacenter > Storage den Inhaltstyp 'Snippets' aktivieren oder --snippets ändern."
mkdir -p "$SNIPDIR"
python3 - "$TMP/mastiffos.tar.gz" "$HIER" "$SNIPDIR/mastiffos-$VMID.yaml" "$NAME" "$SCHLUESSEL" <<'PY'
import base64, sys
paket, hier, ziel, name, schluessel = sys.argv[1:6]
def b64(pfad): return base64.b64encode(open(pfad, "rb").read()).decode()
datei = lambda pfad, modus, inhalt: "  - path: %s\n    permissions: '%s'\n    encoding: b64\n    content: %s\n" % (pfad, modus, inhalt)
text = "#cloud-config\nhostname: %s\nmanage_etc_hosts: true\n" % name
if schluessel:
    text += "users:\n  - name: debian\n    sudo: ALL=(ALL) NOPASSWD:ALL\n    shell: /bin/bash\n    ssh_authorized_keys:\n      - %s\n" % open(schluessel).read().strip()
text += "write_files:\n"
text += datei("/opt/mastiffos-start/mastiffos.tar.gz", "0600", b64(paket))
text += datei("/opt/mastiffos-start/aktuell.sh", "0755", b64(hier + "/aktuell.sh"))
import os
if os.path.isfile(hier + "/update.pub"): text += datei("/opt/mastiffos-start/update.pub", "0644", b64(hier + "/update.pub"))
text += datei("/usr/local/sbin/mastiffos-erststart", "0755", b64(hier + "/erststart.sh"))
text += datei("/etc/systemd/system/mastiffos-erststart.service", "0644", b64(hier + "/mastiffos-erststart.service"))
text += "runcmd:\n  - [systemctl, daemon-reload]\n  - [systemctl, enable, --now, --no-block, mastiffos-erststart.service]\n"
open(ziel, "w").write(text)
PY

echo "==> Lege VM $VMID an"
qm create "$VMID" --name "$NAME" --memory "$RAM" --cores "$KERNE" --cpu host --ostype l26 --agent 1 \
  --net0 "virtio,bridge=$BRUECKE" --scsihw virtio-scsi-single --serial0 socket
qm importdisk "$VMID" "$IMG" "$SPEICHER" >/dev/null
qm set "$VMID" --scsi0 "$SPEICHER:vm-$VMID-disk-0,discard=on,iothread=1" --boot order=scsi0 --ide2 "$SPEICHER:cloudinit" \
  --cicustom "user=$SNIPPETS:snippets/mastiffos-$VMID.yaml" --ipconfig0 ip=dhcp >/dev/null
qm resize "$VMID" scsi0 "${SYSTEM}G" >/dev/null
[ "$DATEN" -eq 0 ] || qm set "$VMID" --scsi1 "$SPEICHER:$DATEN,discard=on,iothread=1" >/dev/null
qm start "$VMID"
cat <<TXT

Fertig. Die VM $VMID startet und richtet MastiffOS selbst ein (ca. 5 bis 10 Minuten, Internet nötig).
Adresse und Passwort erscheinen danach auf der VM-Konsole (Proxmox > $VMID > Konsole).
$( [ "$DATEN" -eq 0 ] || echo "Die zweite Platte ($DATEN GB) richtest du danach in MastiffOS unter Speicher als Pool ein." )
TXT
