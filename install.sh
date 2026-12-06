#!/usr/bin/env bash
# Installiert oder aktualisiert MastiffOS auf Debian bzw. Raspberry Pi OS.
# Es wird nie ein Laufwerk formatiert, eingebunden oder gelöscht.
set -euo pipefail
export LC_ALL=C.UTF-8      # Passwortlänge in Zeichen zählen, nicht in Bytes

SRC="$(cd "$(dirname "$0")" && pwd)"
CONF=/etc/basalt/basalt.conf
APP=/opt/basaltos
STATE=/var/lib/basalt
DATA=""
PORT=""
PW_STDIN=0
UPDATE=0          # Aufruf durch den Update-Dienst: ohne Rückfragen
PW=""

say()  { printf '\n==> %s\n' "$*"; }
warn() { printf 'HINWEIS: %s\n' "$*" >&2; }
die()  { printf '\nABBRUCH: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --datenordner) DATA="${2:?Pfad fehlt}"; shift 2 ;;
    --port) PORT="${2:?Port fehlt}"; shift 2 ;;
    --passwort-stdin) PW_STDIN=1; shift ;;
    --aktualisieren) UPDATE=1; shift ;;
    *) die "Unbekannte Option: $1" ;;
  esac
done

[ "$(id -u)" -eq 0 ] || die "Bitte mit sudo bzw. als root starten."
command -v apt-get >/dev/null || die "Unterstützt werden Debian und Raspberry Pi OS."
[ -d /run/systemd/system ] || die "systemd läuft nicht."
command -v pveversion >/dev/null && die "Nicht direkt auf dem Proxmox-Host installieren."

conf_value() { sed -n "s/.*\"$1\": *\"\{0,1\}\([^\",}]*\).*/\1/p" "$CONF" | head -n1; }
OLD_DATA=""
HTTPS_PORT=""
if [ -f "$CONF" ]; then
  OLD_DATA="$(conf_value data_dir)"
  [ -n "$PORT" ] || PORT="$(conf_value port)"
  HTTPS_PORT="$(conf_value https_port)"
fi
[ -n "$PORT" ] || PORT=8080
[ -n "$HTTPS_PORT" ] || HTTPS_PORT=8443
case "$PORT$HTTPS_PORT" in *[!0-9]*) die "Die Ports müssen Zahlen sein." ;; esac
{ [ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ]; } || die "Bitte einen Port von 1024 bis 65535 wählen."
{ [ "$HTTPS_PORT" -ge 1024 ] && [ "$HTTPS_PORT" -le 65535 ] && [ "$HTTPS_PORT" -ne "$PORT" ]; } ||
  die "Der HTTPS-Port muss zwischen 1024 und 65535 liegen und sich vom Port $PORT unterscheiden."

REQUESTED="$DATA"
[ -n "$DATA" ] || DATA="${OLD_DATA:-/srv/basalt/daten}"
DATA="$(realpath -m -- "$DATA")"
case "$DATA" in
  *[%\"\'\\,}]*|*$'\n'*) die "Der Datenordner enthält unerlaubte Zeichen." ;;
  /srv/?*|/mnt/?*|/media/?*) ;;
  *) die "Der Datenordner muss unter /srv, /mnt oder /media liegen." ;;
esac
if [ "$UPDATE" -eq 0 ] && [ -z "$REQUESTED" ] && [ -n "$OLD_DATA" ] && [ ! -f "$DATA/.basalt-daten" ]; then
  die "$DATA ist nicht verfügbar. Ist das Laufwerk eingebunden?"
fi

if [ "$UPDATE" -eq 1 ] && { [ ! -f "$CONF" ] || [ ! -f "$STATE/auth.json" ]; }; then
  die "Eine Aktualisierung setzt eine vorhandene Installation voraus."
fi

if [ ! -f "$STATE/auth.json" ]; then
  if [ "$PW_STDIN" -eq 1 ]; then
    IFS= read -r PW || die "Kein Passwort empfangen."
  else
    read -r -s -p "Passwort für MastiffOS (mindestens 8 Zeichen): " PW; echo
    read -r -s -p "Passwort wiederholen: " PW2; echo
    [ "$PW" = "$PW2" ] || die "Die Eingaben stimmen nicht überein."
  fi
  [ "${#PW}" -ge 8 ] || die "Das Passwort ist zu kurz."
fi

if id basalt >/dev/null 2>&1 && [ "$(id -u basalt)" -ge 1000 ]; then
  die "Es gibt schon einen normalen Benutzer namens basalt. Er wird nicht verändert."
fi

PACKAGES="python3 samba openssl"
missing=""
for package in $PACKAGES; do
  dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -q "ok installed" || missing="$missing $package"
done
# Ein Update ohne fehlende Pakete kommt ohne Internet aus.
if [ "$UPDATE" -eq 0 ] || [ -n "$missing" ]; then
  say "Pakete installieren (Python, Samba, OpenSSL)"
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $PACKAGES
fi

# Plattenzustand (SMART): nur bei der Erstinstallation, nie bei einem Update (apt kann dort minutenlang warten).
# Optional: ohne smartmontools läuft alles andere.
if [ "$UPDATE" -eq 0 ] && ! command -v smartctl >/dev/null; then
  timeout 120 env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends smartmontools >/dev/null 2>&1 ||
    warn "smartmontools fehlt. Der Plattenzustand bleibt leer. Nachholen: sudo apt install smartmontools"
fi

# Bonjour für die Zeitmaschine des Mac: nur bei der Erstinstallation, optional.
if [ "$UPDATE" -eq 0 ] && ! command -v avahi-daemon >/dev/null; then
  timeout 120 env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends avahi-daemon >/dev/null 2>&1 ||
    warn "avahi-daemon fehlt. Der Mac findet Zeitmaschine-Freigaben dann nicht von selbst. Nachholen: sudo apt install avahi-daemon"
fi

# Speicher-Pool (btrfs): nur bei der Erstinstallation. Ohne die Werkzeuge bleibt der Pool-Assistent gesperrt.
if [ "$UPDATE" -eq 0 ] && ! command -v mkfs.btrfs >/dev/null; then
  timeout 120 env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends btrfs-progs >/dev/null 2>&1 ||
    warn "btrfs-progs fehlt. Der Pool-Assistent geht erst damit. Nachholen: sudo apt install btrfs-progs"
fi
if [ "$UPDATE" -eq 0 ] && ! command -v wg-quick >/dev/null; then
  timeout 120 env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wireguard-tools >/dev/null 2>&1 ||
    warn "wireguard-tools fehlt. Der WireGuard-Zugang geht erst damit. Nachholen: sudo apt install wireguard-tools"
fi
if ! command -v rsync >/dev/null; then
  timeout 120 env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends rsync >/dev/null 2>&1 ||
    warn "rsync fehlt. Ohne geht das Verschieben vorhandener Daten auf den Pool nicht. Nachholen: sudo apt install rsync"
fi

# Für die Update-Suche (HTTPS). Fehlt das Netz, läuft alles andere trotzdem.
if [ ! -s /etc/ssl/certs/ca-certificates.crt ]; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ca-certificates >/dev/null 2>&1 ||
    warn "Zertifikate fehlen (ca-certificates). Die Update-Suche funktioniert erst damit."
fi

if [ ! -f "$CONF" ] && command -v ss >/dev/null; then
  ss -ltn | awk '{print $4}' | grep -Eq "[:.]${PORT}\$" && die "Port $PORT ist belegt. Anderen Port wählen: --port 8090"
  ss -ltn | awk '{print $4}' | grep -Eq "[:.]${HTTPS_PORT}\$" &&
    die "Port $HTTPS_PORT (verschlüsselte Oberfläche) ist belegt. In /etc/basalt/basalt.conf \"https_port\" setzen und erneut starten."
fi

say "Benutzer und Programm einrichten"
id basalt >/dev/null 2>&1 || useradd --system --user-group --no-create-home \
  --home-dir /nonexistent --shell /usr/sbin/nologin basalt
if getent group video >/dev/null; then usermod -aG video basalt; fi

rm -rf "$APP.neu"
install -d -m 755 "$APP.neu"
cp -r "$SRC/basalt" "$SRC/web" "$SRC/bin" "$SRC/systemd" "$SRC/install.sh" "$SRC/uninstall.sh" \
      "$SRC/README.md" "$SRC/update.pub" "$APP.neu/"
find "$APP.neu" -name __pycache__ -prune -exec rm -rf {} +
chown -R root:root "$APP.neu"
chmod -R u=rwX,go=rX "$APP.neu"
rm -rf "$APP"
mv "$APP.neu" "$APP"
ln -sfn "$APP/bin/basalt-passwort" /usr/local/sbin/basalt-passwort

install -d -m 755 /etc/basalt /var/lib/basalt-status
if [ "$UPDATE" -eq 0 ]; then      # eigene zusätzliche Einträge bleiben erhalten
  python3 -I - "$CONF" "$DATA" "$PORT" <<'PY'
import json, os, sys
path, data, port = sys.argv[1], sys.argv[2], int(sys.argv[3])
cfg = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
cfg.update(data_dir=data, port=port)
with open(path, "w", encoding="utf-8") as handle:
    json.dump(cfg, handle, indent=2, ensure_ascii=False)
    handle.write("\n")
PY
fi
chmod 644 "$CONF"
install -d -o basalt -g basalt -m 700 "$STATE"
install -m 644 -o root -g root "$SRC/update.pub" /etc/basalt/update.pub
[ -d "$STATE/update" ] || runuser -u basalt -- mkdir -m 700 "$STATE/update"
[ -d "$STATE/strom-auftrag" ] || runuser -u basalt -- mkdir -m 700 "$STATE/strom-auftrag"
[ -d "$STATE/zusatz-auftrag" ] || runuser -u basalt -- mkdir -m 700 "$STATE/zusatz-auftrag"
[ -d "$STATE/pool-auftrag" ] || runuser -u basalt -- mkdir -m 700 "$STATE/pool-auftrag"
[ -d "$STATE/netz-auftrag" ] || runuser -u basalt -- mkdir -m 700 "$STATE/netz-auftrag"
[ -d "$STATE/usb-auftrag" ] || runuser -u basalt -- mkdir -m 700 "$STATE/usb-auftrag"
[ -d "$STATE/stick-auftrag" ] || runuser -u basalt -- mkdir -m 700 "$STATE/stick-auftrag"
[ -d "$STATE/laufwerk-auftrag" ] || runuser -u basalt -- mkdir -m 700 "$STATE/laufwerk-auftrag"

# Ein Update fasst deine Dateien nicht an, auch nicht bei fehlendem Datenlaufwerk.
prepare_data() {
  say "Datenordner vorbereiten: $DATA"
  mkdir -p -- "$DATA"
  # Nur der Ordner selbst wird angepasst, vorhandene Inhalte bleiben unberührt.
  chown basalt:basalt "$DATA" 2>/dev/null || warn "Besitzer von $DATA ließ sich nicht ändern."
  chmod 770 "$DATA" 2>/dev/null || true
  as_basalt test -w "$DATA" && as_basalt test -x "$DATA" ||
    die "Der Benutzer basalt darf in $DATA nicht schreiben (siehe README, Abschnitt USB-Laufwerk)."
  as_basalt touch "$DATA/.basalt-daten"

  if [ ! -f "$STATE/freigaben.json" ]; then
    list=""
    for name in Fotos Videos Dokumente Backups; do
      [ -e "$DATA/$name" ] || as_basalt mkdir -m 770 "$DATA/$name"
      if [ -d "$DATA/$name" ] && as_basalt test -w "$DATA/$name"; then
        list="$list${list:+,}{\"name\":\"$name\",\"aktiv\":true,\"nur_lesen\":false}"
      else
        warn "$name ist für basalt nicht beschreibbar und wird nicht freigegeben."
      fi
    done
  printf '{"rev":1,"freigaben":[%s]}\n' "$list" | as_basalt tee "$STATE/freigaben.json" >/dev/null
  fi
}
as_basalt() { runuser -u basalt -- "$@"; }
if [ "$UPDATE" -eq 0 ]; then prepare_data; fi
# Nur frische Installationen zeigen den Einrichtungsassistenten von selbst.
if [ "$UPDATE" -eq 0 ] && [ ! -e "$STATE/einrichtung.json" ]; then
  echo '{"offen": true}' | as_basalt tee "$STATE/einrichtung.json" >/dev/null
fi

if [ -n "$PW" ]; then
  say "Passwort setzen"
  printf '%s\n' "$PW" | as_basalt python3 -I -X utf8 "$APP/bin/basalt-passwort" --web
  if ! printf '%s\n%s\n' "$PW" "$PW" | smbpasswd -s -a basalt >/dev/null; then
    rm -f "$STATE/auth.json"      # sonst würde ein neuer Versuch nicht mehr fragen
    die "Das Passwort für die Netzwerkfreigaben ließ sich nicht setzen."
  fi
fi

# Papierkorb für Netzwerk-Löschungen: bei Debian 12 steckt er in einem Zusatzpaket.
if ! compgen -G '/usr/lib/*/samba/vfs/recycle.so' >/dev/null && [ ! -e /usr/lib/samba/vfs/recycle.so ]; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends samba-vfs-modules >/dev/null 2>&1 ||
    warn "Samba-Modul „recycle“ fehlt. Über das Netzwerk Gelöschtes ist sofort weg."
fi
groupadd --system -f mastiff-netz
install -d -o basalt -g basalt -m 700 /run/basalt-auftrag

say "Samba anbinden"
touch /etc/basalt/smb-shares.conf
chmod 644 /etc/basalt/smb-shares.conf
[ -f /etc/samba/smb.conf ] || die "/etc/samba/smb.conf fehlt."
if ! grep -qF "include = /etc/basalt/smb-shares.conf" /etc/samba/smb.conf; then
  [ -e /etc/samba/smb.conf.vor-basalt ] || cp /etc/samba/smb.conf /etc/samba/smb.conf.vor-basalt
  printf '\n# MastiffOS\ninclude = /etc/basalt/smb-shares.conf\n' >> /etc/samba/smb.conf
fi

say "Zertifikate für die verschlüsselte Oberfläche"
python3 -I -X utf8 "$APP/bin/basalt-zertifikat" ||
  warn "Zertifikate fehlen. Die Oberfläche läuft dann unverschlüsselt auf Port $PORT. Prüfen: journalctl -u basalt-zertifikat"

say "Dienste starten"
# Optional (nur Erstinstallation): Vorschaubilder und HEIC. Ohne Pillow zeigt die Fotoverwaltung die Originale.
if [ "$UPDATE" -eq 0 ] && ! python3 -c "import PIL" 2>/dev/null; then
  timeout 120 env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-pil >/dev/null 2>&1 ||
    warn "python3-pil fehlt. Die Fotoverwaltung zeigt dann Originale statt kleiner Vorschaubilder."
fi

install -m 644 "$SRC"/systemd/basalt* /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now smbd
systemctl enable --now basalt-freigaben.path
systemctl enable --now basalt-update.path
systemctl enable --now basalt-power.path
systemctl enable --now basalt-netz.path
systemctl enable --now basalt-pool.path basalt-pool.timer
systemctl enable --now basalt-usb.path
systemctl enable --now basalt-stick.path
systemctl enable --now basalt-laufwerk.path
systemctl enable --now basalt-zusatz.path
systemctl enable --now basalt-platten.path basalt-platten.timer
systemctl enable --now basalt-zeitreise.path basalt-zeitreise.timer
systemctl enable --now basalt-zertifikat.timer basalt-tailscale.path basalt-wireguard.path basalt-wireguard.timer basalt-paket.path
systemctl enable basalt.service
systemctl reset-failed basalt.service 2>/dev/null || true   # sonst kann ein Rücksetzen blockiert sein
systemctl restart basalt.service
systemctl start basalt-freigaben.service ||
  warn "Freigaben noch nicht aktiv: journalctl -u basalt-freigaben"

alive() {      # verschlüsselt (Zertifikat des eigenen Geräts, daher ungeprüft) oder, ohne Zertifikat, unverschlüsselt
  python3 -I -c "
import ssl, sys, urllib.request as u
for url, ctx in (('https://127.0.0.1:$HTTPS_PORT/api/session', ssl._create_unverified_context()),
                 ('http://127.0.0.1:$PORT/api/session', None)):
    try:
        u.urlopen(url, timeout=2, context=ctx)
        sys.exit(0)
    except Exception:
        pass
sys.exit(1)" 2>/dev/null
}
ok=0
for _ in $(seq 1 30); do
  if alive; then ok=1; break; fi
  sleep 1
done
[ "$ok" -eq 1 ] || die "Die Oberfläche antwortet nicht. Protokoll: journalctl -u basalt -n 50"

IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
say "Fertig"
if [ -s /etc/basalt/tls/server.crt ]; then
  echo "Oberfläche:      https://${IP:-$(hostname)}:$HTTPS_PORT   (http://…:$PORT leitet dorthin weiter)"
  echo "Der Browser warnt beim ersten Öffnen, weil er das eigene Zertifikat nicht kennt."
  echo "Einstellungen → Verschlüsselte Verbindung zeigt, wie du ihm einmal vertraust."
else
  echo "Oberfläche:      http://${IP:-$(hostname)}:$PORT   (OHNE Verschlüsselung, Zertifikate fehlen)"
fi
echo "Netzwerkordner:  \\\\${IP:-$(hostname)}\\Fotos   (Benutzer: basalt)"
echo "Anmeldung als „basalt“; weitere Konten in der Oberfläche unter „Benutzer“."
echo "Passwort für basalt vergessen: sudo basalt-passwort"
