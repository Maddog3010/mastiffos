#!/bin/bash
# Wird vom ersten Start aufgerufen (nur einmal).
QUELLE="${MASTIFFOS_QUELLE_DIR:-/boot/firmware/mastiffos}"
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
