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

# Dieser Teil läuft beim ersten Start auf dem Pi und richtet die Ersteinrichtung ein.
cat > "$D/haken.sh" <<'HAKEN'
#!/bin/bash
# Wird vom ersten Start aufgerufen (nur einmal).
QUELLE=/boot/firmware/mastiffos
mkdir -p /opt/mastiffos-start
for f in mastiffos.tar.gz mastiffos.sh aktuell.sh aktuell quelle update.pub; do [ -f "$QUELLE/$f" ] && cp "$QUELLE/$f" /opt/mastiffos-start/; done
if [ -f "$QUELLE/name" ]; then
  N="$(head -n1 "$QUELLE/name")"
  printf '%s\n' "$N" > /etc/hostname
  sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$N/" /etc/hosts 2>/dev/null || true
  hostname "$N" 2>/dev/null || true
fi
if [ -f "$QUELLE/zeitzone" ]; then
  Z="$(head -n1 "$QUELLE/zeitzone")"
  if [ -f "/usr/share/zoneinfo/$Z" ]; then ln -sf "/usr/share/zoneinfo/$Z" /etc/localtime; printf '%s\n' "$Z" > /etc/timezone; fi
fi
if [ -f "$QUELLE/wlan.nmconnection" ]; then
  mkdir -p /etc/NetworkManager/system-connections
  install -m 0600 -o root -g root "$QUELLE/wlan.nmconnection" /etc/NetworkManager/system-connections/mastiffos-wlan.nmconnection
  rfkill unblock wifi 2>/dev/null || true
  [ -f "$QUELLE/land" ] && { raspi-config nonint do_wifi_country "$(head -n1 "$QUELLE/land")" 2>/dev/null || true; }
fi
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
