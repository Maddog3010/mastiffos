#!/usr/bin/env bash
# Bereitet eine mit dem Raspberry Pi Imager beschriebene SD-Karte (Raspberry Pi OS Lite, 64 Bit) für MastiffOS vor.
# Aufruf mit dem eingehängten Boot-Laufwerk der Karte:  bash image/pi-vorbereiten.sh /Volumes/bootfs [Optionen]
# Optionen: --konfig datei.json   --name NAME   --wlan NAME --wlan-passwort PW --land DE   --zeitzone Europe/Berlin
#           --quelle https://…/   --offline (nicht von GitHub laden, nur das mitgelieferte Paket verwenden)
# Standard: Die neueste signierte Version wird von GitHub auf die Karte geladen und beim ersten Start noch einmal auf Aktualität geprüft.
set -euo pipefail
HIER="$(cd "$(dirname "$0")" && pwd)"
BOOT="${1:?Pfad der Boot-Partition fehlt (z. B. /Volumes/bootfs oder /media/\$USER/bootfs)}"; shift
OFFLINE=0; QUELLE=""; EXTRA=()
while [ $# -gt 0 ]; do
  case "$1" in
    --offline) OFFLINE=1; EXTRA+=("$1"); shift ;;
    --quelle) QUELLE="${2:?URL fehlt}"; EXTRA+=("$1" "$2"); shift 2 ;;
    --konfig|--name|--wlan|--wlan-passwort|--land|--zeitzone) EXTRA+=("$1" "${2:?Wert fehlt}"); shift 2 ;;
    *) printf 'ABBRUCH: Unbekannte Option: %s\n' "$1" >&2; exit 1 ;;
  esac
done
die() { printf 'ABBRUCH: %s\n' "$*" >&2; exit 1; }
[ -f "$BOOT/cmdline.txt" ] || die "$BOOT ist keine Boot-Partition (cmdline.txt fehlt)."
[ -f "$BOOT/config.txt" ] || die "$BOOT ist keine Boot-Partition (config.txt fehlt)."
D="$BOOT/mastiffos"
mkdir -p "$D"
python3 "$HIER/karte.py" "$D" ${EXTRA[@]+"${EXTRA[@]}"} || exit 1
cp "$HIER/erststart.sh" "$HIER/mastiffos-erststart.service" "$HIER/aktuell.sh" "$D/"
[ -f "$HIER/update.pub" ] && cp "$HIER/update.pub" "$D/update.pub"
GEHOLT=0
if [ "$OFFLINE" -eq 0 ]; then
  echo "Hole die neueste Version von GitHub …"
  if bash "$HIER/aktuell.sh" "$D/neu" ${QUELLE:+--quelle "$QUELLE"} $([ -f "$D/update.pub" ] && echo "--schluessel $D/update.pub"); then
    mv "$D/neu/mastiffos.sh" "$D/mastiffos.sh"; rm -rf "$D/neu"; GEHOLT=1
  else
    rm -rf "$D/neu"; echo "HINWEIS: GitHub war nicht erreichbar. Die Karte bekommt das mitgelieferte Paket und holt die neueste Version beim ersten Start, sobald das Netz da ist."
  fi
fi
[ "$GEHOLT" -eq 1 ] || bash "$HIER/paket.sh" "$D/mastiffos.tar.gz" >/dev/null

# haken.sh läuft beim ersten Start auf dem Pi und richtet die Ersteinrichtung ein.
cp "$HIER/haken.sh" "$D/haken.sh"

if [ -f "$BOOT/firstrun.sh" ]; then
  # Der Imager hat schon ein Ersteinrichtungsskript angelegt: unseren Haken direkt nach der ersten Zeile einfügen.
  grep -q 'mastiffos/haken.sh' "$BOOT/firstrun.sh" || sed -i '1a bash /boot/firmware/mastiffos/haken.sh || true' "$BOOT/firstrun.sh"
else
  cat > "$BOOT/firstrun.sh" <<'FIRST'
#!/bin/bash
bash /boot/firmware/mastiffos/haken.sh || true
rm -f /boot/firstrun.sh /boot/firmware/firstrun.sh
sed -i 's| systemd.run.*||g' /boot/firmware/cmdline.txt /boot/cmdline.txt 2>/dev/null
exit 0
FIRST
  chmod +x "$BOOT/firstrun.sh"
fi
if ! grep -q 'systemd.run=' "$BOOT/cmdline.txt"; then
  sed -i '1s|$| systemd.run=/boot/firmware/firstrun.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target|' "$BOOT/cmdline.txt"
fi
cat <<TXT
Fertig. Karte sicher auswerfen, in den Raspberry Pi stecken, Netzwerkkabel anschließen und einschalten.
Der Pi startet zweimal neu und richtet MastiffOS selbst ein (ca. 10 Minuten, Internet nötig).
Adresse und Passwort stehen danach auf dem Bildschirm und in der Datei MastiffOS-Zugang.txt auf der Karte.
TXT
