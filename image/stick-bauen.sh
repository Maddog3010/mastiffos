#!/usr/bin/env bash
# Baut aus dem offiziellen Debian-netinst-Image einen MastiffOS-Installer-Stick (x86, BIOS und UEFI).
# Linux mit:  xorriso curl python3   (Debian/Ubuntu: sudo apt install xorriso curl)
#   bash image/stick-bauen.sh [--ziel ORDNER] [--name N] [--zeitzone Z] [--debian-iso DATEI] [--offline]
# Ergebnis: ORDNER/mastiffos-installer.iso und installer.json (Größe, SHA-256). Die ISO mit dem Flasher oder dd auf einen Stick schreiben.
set -euo pipefail
HIER="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$HIER")"
ZIEL="$PWD/stick"; NAME=mastiffos; ZONE=Europe/Berlin; ISO=""; OFFLINE=0
BASIS="${DEBIAN_BASIS:-https://cdimage.debian.org/debian-cd/current/amd64/iso-cd}"
die() { printf 'ABBRUCH: %s\n' "$*" >&2; exit 1; }
while [ $# -gt 0 ]; do case "$1" in
  --ziel) ZIEL="${2:?}"; shift 2 ;; --name) NAME="${2:?}"; shift 2 ;; --zeitzone) ZONE="${2:?}"; shift 2 ;;
  --debian-iso) ISO="${2:?}"; shift 2 ;; --offline) OFFLINE=1; shift ;; -h|--help) sed -n 2,6p "$0"; exit 0 ;; *) die "Unbekannte Option: $1" ;; esac; done
for b in xorriso curl python3; do command -v "$b" >/dev/null || die "$b fehlt."; done
mkdir -p "$ZIEL"; W="$(mktemp -d)"; trap 'rm -rf "$W"' EXIT
if [ -z "$ISO" ]; then
  curl -fsSL "$BASIS/SHA256SUMS" -o "$W/sums" || die "Prüfsummen von Debian nicht erreichbar."
  DATEI="$(awk '$2 ~ /^debian-[0-9.]+-amd64-netinst\.iso$/ {print $2; exit}' "$W/sums")"; [ -n "$DATEI" ] || die "Kein netinst-Image gefunden."
  echo "==> Lade $DATEI"; curl -fL --retry 3 -o "$W/debian.iso" "$BASIS/$DATEI"
  [ "$(sha256sum "$W/debian.iso" | awk '{print $1}')" = "$(awk -v f="$DATEI" '$2==f{print $1}' "$W/sums")" ] || die "Prüfsumme des Debian-Images stimmt nicht."
  ISO="$W/debian.iso"
fi
python3 "$HIER/stick.py" preseed "$W/preseed.cfg" --name "$NAME" --zeitzone "$ZONE"
xorriso -osirrox on -indev "$ISO" -extract /install.amd/initrd.gz "$W/initrd.gz" >/dev/null 2>&1 || die "initrd.gz nicht im Image."
python3 "$HIER/stick.py" initrd "$W/initrd.gz" "$W/initrd.neu" --datei "/preseed.cfg=$W/preseed.cfg"
mkdir -p "$W/m"; cp "$HIER/erststart.sh" "$HIER/mastiffos-erststart.service" "$HIER/aktuell.sh" "$HIER/haken.sh" "$W/m/"
[ -f "$HIER/update.pub" ] && cp "$HIER/update.pub" "$W/m/"
if [ "$OFFLINE" = 1 ]; then echo 0 > "$W/m/aktuell"; else echo 1 > "$W/m/aktuell"; fi
bash "$HIER/paket.sh" "$W/m/mastiffos.tar.gz" >/dev/null
OUT="$ZIEL/mastiffos-installer.iso"; rm -f "$OUT"
xorriso -indev "$ISO" -outdev "$OUT" -boot_image any replay -map "$W/initrd.neu" /install.amd/initrd.gz -map "$W/m" /mastiffos -commit >/dev/null 2>&1 || die "ISO konnte nicht gebaut werden."
VER="$(python3 -c "import sys;sys.path.insert(0,'$ROOT');from basalt.config import VERSION;print(VERSION)")"
python3 - "$OUT" "$VER" > "$ZIEL/installer.json" <<'PY'
import hashlib, json, os, sys
p, v = sys.argv[1:]
print(json.dumps({"produkt": "mastiffos-installer", "format": 1, "version": v, "groesse": os.path.getsize(p),
                  "sha256": hashlib.sha256(open(p, "rb").read()).hexdigest()}, indent=1))
PY
echo "==> Fertig: $OUT"; cat "$ZIEL/installer.json"
echo "Hinweis: Der md5sum.txt-Eintrag im Image ist veraltet (nur für die Medienprüfung relevant)."
