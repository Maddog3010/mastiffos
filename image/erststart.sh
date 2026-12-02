#!/usr/bin/env bash
# Läuft einmal beim ersten Start einer MastiffOS-VM oder eines Raspberry Pi:
# entpackt das mitgelieferte Paket, installiert MastiffOS mit einem Zufallspasswort und zeigt die Zugangsdaten an.
set -euo pipefail
export LC_ALL=C.UTF-8

START="${MASTIFFOS_START:-/opt/mastiffos-start}"
MARKER="${MASTIFFOS_MARKER:-/var/lib/mastiffos-erststart.fertig}"
LOG="${MASTIFFOS_LOG:-/var/log/mastiffos-erststart.log}"
ISSUE="${MASTIFFOS_ISSUE:-/etc/issue.d/50-mastiffos.issue}"
ZUGANG="${MASTIFFOS_ZUGANG:-/root/mastiffos-zugang.txt}"
BOOT="${MASTIFFOS_BOOT:-/boot/firmware}"
WARTEN="${MASTIFFOS_WARTEN:-180}"
INSTALLER="${MASTIFFOS_INSTALLER:-install.sh}"

[ -e "$MARKER" ] && exit 0
mkdir -p "$(dirname "$LOG")"
exec > >(tee -a "$LOG") 2>&1
echo "==> MastiffOS-Ersteinrichtung $(date -Is)"

# Auf eine Netzwerkverbindung warten (Standardroute).
for _ in $(seq 1 $((WARTEN / 3))); do
  ip route 2>/dev/null | grep -q '^default' && break
  sleep 3
done
ip route 2>/dev/null | grep -q '^default' || { echo "Kein Netzwerk gefunden."; exit 1; }

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
QUELLE_URL="${MASTIFFOS_QUELLE:-}"; [ -z "$QUELLE_URL" ] && [ -f "$START/quelle" ] && QUELLE_URL="$(head -n1 "$START/quelle")"
SCHLUESSEL=""; [ -f "$START/update.pub" ] && SCHLUESSEL="$START/update.pub"

# 1. Neueste signierte Version von GitHub (außer die Karte wurde mit --offline vorbereitet).
# 2. Sonst die schon auf der Karte abgelegte Version, 3. sonst das mitgelieferte Quellpaket.
PROGRAMM=""
if [ "$(head -n1 "$START/aktuell" 2>/dev/null || echo 1)" != 0 ] && [ -f "$START/aktuell.sh" ]; then
  if bash "$START/aktuell.sh" "$WORK/neu" ${QUELLE_URL:+--quelle "$QUELLE_URL"} ${SCHLUESSEL:+--schluessel "$SCHLUESSEL"}; then
    PROGRAMM="$WORK/neu/mastiffos.sh"; echo "==> Neueste Version von GitHub: $(cat "$WORK/neu/VERSION")"
  else
    echo "==> GitHub nicht erreichbar oder Prüfung fehlgeschlagen, nehme die Version von der Karte."
  fi
fi
[ -z "$PROGRAMM" ] && [ -f "$START/mastiffos.sh" ] && PROGRAMM="$START/mastiffos.sh"
PAKET="$(ls "$START"/mastiffos*.tar.gz 2>/dev/null | head -n1 || true)"
[ -n "$PROGRAMM" ] || [ -n "$PAKET" ] || { echo "Kein Paket in $START."; exit 1; }
if [ -z "$PROGRAMM" ]; then
  tar -xzf "$PAKET" -C "$WORK"
  cd "$WORK/mastiffos"
  [ -f "$START/update.pub" ] && [ ! -f update.pub ] && cp "$START/update.pub" update.pub
fi

# Lesbares Zufallspasswort ohne verwechselbare Zeichen.
PW="$(LC_ALL=C tr -dc 'abcdefghjkmnpqrstuvwxyzACDEFGHJKLMNPQRTUVWXY346789' </dev/urandom | head -c 12 || true)"
[ "${#PW}" -eq 12 ] || { echo "Passwort konnte nicht erzeugt werden."; exit 1; }

if [ -n "$PROGRAMM" ]; then printf '%s\n' "$PW" | bash "$PROGRAMM" --direkt --passwort-stdin; else printf '%s\n' "$PW" | bash "$INSTALLER" --passwort-stdin; fi

ADRESSE="$(hostname -I 2>/dev/null | awk '{print $1}')"
NAME="$(hostname)"
TEXT="MastiffOS ist bereit.
Adresse:  http://${ADRESSE:-$NAME}:8080  (oder http://${NAME}.local:8080)
Passwort: ${PW}
Das Passwort ist nur für die erste Anmeldung gedacht. Bitte nach dem Einrichtungsassistenten ändern."
mkdir -p "$(dirname "$ISSUE")" "$(dirname "$ZUGANG")"
printf '%s\n\n' "$TEXT" > "$ISSUE"
umask 077
printf '%s\n' "$TEXT" > "$ZUGANG"
[ -d "$BOOT" ] && printf '%s\n' "$TEXT" > "$BOOT/MastiffOS-Zugang.txt" || true

mkdir -p "$(dirname "$MARKER")"
date -Is > "$MARKER"
rm -rf "$START"
echo "==> Fertig."
