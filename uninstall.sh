#!/usr/bin/env bash
# Entfernt das Programm. Deine Dateien und Einstellungen bleiben erhalten.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Bitte mit sudo bzw. als root starten."; exit 1; }
systemctl disable --now basalt.service basalt-freigaben.path basalt-update.path basalt-power.path basalt-netz.path basalt-pool.path basalt-pool.timer basalt-usb.path basalt-stick.path basalt-laufwerk.path basalt-zusatz.path \
  basalt-zertifikat.timer basalt-tailscale.path basalt-wireguard.path basalt-wireguard.timer basalt-paket.path basalt-platten.path basalt-platten.timer basalt-zeitreise.path basalt-zeitreise.timer 2>/dev/null || true
rm -f /etc/systemd/system/basalt.service /etc/systemd/system/basalt-freigaben.service \
      /etc/systemd/system/basalt-freigaben.path /etc/systemd/system/basalt-update.service \
      /etc/systemd/system/basalt-update.path /etc/systemd/system/basalt-power.path \
      /etc/systemd/system/basalt-power.service /etc/systemd/system/basalt-netz.* /etc/systemd/system/basalt-pool.* /etc/systemd/system/basalt-zertifikat.service \
      /etc/systemd/system/basalt-zertifikat.timer /etc/systemd/system/basalt-tailscale.path /etc/systemd/system/basalt-wireguard.* /etc/systemd/system/basalt-paket.* /usr/local/sbin/basalt-passwort \
      /etc/systemd/system/basalt-usb.* /etc/systemd/system/basalt-stick.* /etc/systemd/system/basalt-laufwerk.* /etc/systemd/system/basalt-zusatz.* /etc/systemd/system/basalt-platten.* /etc/systemd/system/basalt-zeitreise.*
systemctl disable --now basalt-sftp.service 'wg-quick@basalt-wg0.service' 2>/dev/null || true
rm -f /etc/wireguard/basalt-wg0.conf
rm -f /etc/systemd/system/basalt-sftp.service
# eingehängte Freigaben im SFTP-Käfig zuerst lösen: sonst würde das Aufräumen Dateien in den Freigaben treffen
for point in $(awk '$5 ~ "^/var/lib/mastiffos-sftp/root/" {print $5}' /proc/self/mountinfo | sort -r); do umount -l "$point" 2>/dev/null || true; done
rm -rf --one-file-system /var/lib/mastiffos-sftp
systemctl daemon-reload
if [ -f /etc/samba/smb.conf ]; then
  sed -i '/^# BasaltOS$/d; /^# MastiffOS$/d; \|^include = /etc/basalt/smb-shares.conf$|d' /etc/samba/smb.conf
  smbcontrol all reload-config 2>/dev/null || true
fi
smbpasswd -x basalt >/dev/null 2>&1 || true
# nur die von MastiffOS angelegten Netzwerkkonten
for user in $(getent group mastiff-netz | cut -d: -f4 | tr , ' '); do
  if [ "$(getent passwd "$user" | cut -d: -f5)" = "MastiffOS-Benutzer" ]; then
    smbpasswd -x "$user" >/dev/null 2>&1 || true
    userdel "$user" || true
  fi
done
rm -rf /opt/basaltos /opt/basaltos.alt
echo "MastiffOS wurde entfernt."
echo "Erhalten bleiben: deine Dateien, /etc/basalt, /var/lib/basalt und die installierten Pakete."
