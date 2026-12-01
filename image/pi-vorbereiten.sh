#!/usr/bin/env bash
# Bereitet eine mit dem Raspberry Pi Imager beschriebene SD-Karte (Raspberry Pi OS Lite, 64 Bit) für MastiffOS vor.
# Aufruf mit dem eingehängten Boot-Laufwerk der Karte:  bash image/pi-vorbereiten.sh /Volumes/bootfs
set -euo pipefail
HIER="$(cd "$(dirname "$0")" && pwd)"
BOOT="${1:?Pfad der Boot-Partition fehlt (z. B. /Volumes/bootfs oder /media/\$USER/bootfs)}"
die() { printf 'ABBRUCH: %s\n' "$*" >&2; exit 1; }
[ -f "$BOOT/cmdline.txt" ] || die "$BOOT ist keine Boot-Partition (cmdline.txt fehlt)."
[ -f "$BOOT/config.txt" ] || die "$BOOT ist keine Boot-Partition (config.txt fehlt)."
D="$BOOT/mastiffos"
mkdir -p "$D"
bash "$HIER/paket.sh" "$D/mastiffos.tar.gz" >/dev/null
cp "$HIER/erststart.sh" "$HIER/mastiffos-erststart.service" "$D/"

# Dieser Teil läuft beim ersten Start auf dem Pi und richtet die Ersteinrichtung ein.
cat > "$D/haken.sh" <<'HAKEN'
#!/bin/bash
# Wird vom ersten Start aufgerufen (nur einmal).
QUELLE=/boot/firmware/mastiffos
mkdir -p /opt/mastiffos-start
cp "$QUELLE/mastiffos.tar.gz" /opt/mastiffos-start/
install -m 0755 "$QUELLE/erststart.sh" /usr/local/sbin/mastiffos-erststart
install -m 0644 "$QUELLE/mastiffos-erststart.service" /etc/systemd/system/
systemctl enable mastiffos-erststart.service
rm -rf "$QUELLE"
HAKEN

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
