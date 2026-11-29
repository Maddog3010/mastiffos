#!/usr/bin/env bash
# MastiffOS @VERSION@ - eine Datei für Proxmox und Raspberry Pi
#   Proxmox-Host:   bash mastiffos-@VERSION@.sh             (legt einen eigenen Container an)
#   Raspberry Pi:   sudo bash mastiffos-@VERSION@.sh
#   Hilfe:          bash mastiffos-@VERSION@.sh --hilfe
#   Update:         Datei in der Weboberfläche unter Einstellungen auswählen
set -euo pipefail
export LC_ALL=C.UTF-8

SELF="$(readlink -f "$0")"
say()  { printf '\n==> %s\n' "$*"; }
die()  { printf '\nABBRUCH: %s\n' "$*" >&2; exit 1; }

help_text() {
  cat <<'HILFE'
Auf dem Proxmox-Host:
  bash <diese Datei> [Optionen]
    --ctid NR            Nummer des neuen Containers (sonst die nächste freie)
    --name NAME          Rechnername (mastiff-nas)
    --daten GB           Größe des Datenlaufwerks (32)
    --speicher NAME      Proxmox-Speicher für die Laufwerke
    --vorlagen NAME      Proxmox-Speicher für die Container-Vorlage
    --bridge NAME        Netzwerkbrücke (vmbr0)
    --ip ADRESSE/MASKE   feste Adresse, z. B. 192.168.1.50/24 (sonst DHCP)
    --gateway ADRESSE    nötig bei fester Adresse
    --ram MB             Arbeitsspeicher (1024)
    --kerne ZAHL         Prozessorkerne (2)
    --update NR          vorhandenen MastiffOS-Container aktualisieren
    --ja                 ohne Rückfragen (Passwort wird trotzdem erfragt)
Auf Raspberry Pi oder Debian:
  sudo bash <diese Datei> [--datenordner PFAD] [--port NR]
HILFE
}

install_here() {
  command -v base64 >/dev/null || die "base64 fehlt."
  WORK="$(mktemp -d)"
  trap 'rm -rf "$WORK"' EXIT
  sed -n '/^__PAKET__$/,/^__SIGNATUR__$/p' "$SELF" | sed '1d;$d' | base64 -d | tar -xz -C "$WORK" ||
    die "Die Datei ist unvollständig. Bitte neu kopieren."
  bash "$WORK/install.sh" "$@"
}

ask_password() {
  local a b
  read -r -s -p "Passwort für MastiffOS (mindestens 8 Zeichen): " a; echo
  [ "${#a}" -ge 8 ] || die "Das Passwort ist zu kurz."
  read -r -s -p "Passwort wiederholen: " b; echo
  [ "$a" = "$b" ] || die "Die Eingaben stimmen nicht überein."
  PW="$a"
}

pick_storage() {   # $1 = Inhaltsart, danach bevorzugte Namen
  local content="$1" list wanted; shift
  list="$(pvesm status -content "$content" | awk 'NR>1 && $3=="active" {print $1}')"
  [ -n "$list" ] || die "Kein aktiver Speicher für '$content' gefunden."
  for wanted in "$@"; do
    if grep -qx "$wanted" <<<"$list"; then echo "$wanted"; return; fi
  done
  head -n1 <<<"$list"
}

run_inside() {     # Datei in den Container legen und dort installieren
  pct push "$CTID" "$SELF" /root/basaltos-install.sh
  if [ -n "$PW" ]; then
    printf '%s\n' "$PW" | pct exec "$CTID" -- bash /root/basaltos-install.sh --direkt --passwort-stdin
  else
    pct exec "$CTID" -- bash /root/basaltos-install.sh --direkt
  fi
}

wait_for_network() {
  say "Auf das Netzwerk im Container warten"
  for _ in $(seq 1 60); do
    if pct exec "$CTID" -- getent hosts deb.debian.org >/dev/null 2>&1; then return; fi
    sleep 2
  done
  die "Der Container erreicht das Internet nicht. Netzwerk (Brücke, IP, Gateway, DNS) prüfen."
}

finish() {
  local ip
  ip="$(pct exec "$CTID" -- hostname -I | awk '{print $1}')"
  say "MastiffOS läuft in Container $CTID"
  echo "Oberfläche:   https://${ip:-<IP des Containers>}:8443   (http://…:8080 leitet dorthin weiter)"
  echo "Der Browser warnt beim ersten Öffnen: Einstellungen → Verschlüsselte Verbindung zeigt, wie du dem Zertifikat vertraust."
  echo "Konsole:      pct enter $CTID"
}

proxmox() {
  local ctid="" name=mastiff-nas data="" storage="" tstore="" bridge=vmbr0 ip=dhcp gw="" ram=1024 cores=2 update="" yes=0 answer template net config list arch release
  while [ $# -gt 0 ]; do
    case "$1" in
      --ctid) ctid="${2:?}"; shift 2 ;;
      --name) name="${2:?}"; shift 2 ;;
      --daten) data="${2:?}"; shift 2 ;;
      --speicher) storage="${2:?}"; shift 2 ;;
      --vorlagen) tstore="${2:?}"; shift 2 ;;
      --bridge) bridge="${2:?}"; shift 2 ;;
      --ip) ip="${2:?}"; shift 2 ;;
      --gateway) gw="${2:?}"; shift 2 ;;
      --ram) ram="${2:?}"; shift 2 ;;
      --kerne) cores="${2:?}"; shift 2 ;;
      --update) update="${2:?}"; shift 2 ;;
      --ja) yes=1; shift ;;
      *) die "Unbekannte Option: $1 (Hilfe: --hilfe)" ;;
    esac
  done
  [ "$(id -u)" -eq 0 ] || die "Bitte als root auf dem Proxmox-Host starten."
  PW=""

  if [ -n "$update" ]; then
    CTID="$update"
    config="$(pct config "$CTID" 2>/dev/null || true)"
    grep -Eq '^tags:.*basaltos' <<<"$config" ||
      die "Container $CTID wurde nicht von diesem Skript angelegt (Tag 'basaltos' fehlt)."
    arch="$(dpkg --print-architecture)"
    if grep -q '^arch:' <<<"$config" && ! grep -qx "arch: $arch" <<<"$config"; then
      die "Container $CTID passt nicht zu diesem Prozessor ($arch) und kann nicht starten.
Er stammt aus einem abgebrochenen Versuch. Entfernen mit: pct destroy $CTID
Danach dieses Skript ohne --update neu starten."
    fi
    [[ "$(pct status "$CTID")" == *running* ]] || pct start "$CTID"
    wait_for_network
    pct exec "$CTID" -- test -f /var/lib/basalt/auth.json || ask_password
    run_inside
    finish
    return
  fi

  CTID="${ctid:-$(pvesh get /cluster/nextid | tr -dc '0-9')}"
  case "$CTID" in ''|*[!0-9]*) die "Ungültige Containernummer." ;; esac
  if pct status "$CTID" >/dev/null 2>&1 || qm status "$CTID" >/dev/null 2>&1; then
    die "Die Nummer $CTID ist schon vergeben."
  fi
  [ -n "$storage" ] || storage="$(pick_storage rootdir local-lvm local-zfs)"
  [ -n "$tstore" ] || tstore="$(pick_storage vztmpl local)"
  [ -e "/sys/class/net/$bridge" ] || die "Netzwerkbrücke $bridge gibt es nicht."
  if [ -z "$data" ]; then
    data=32
    if [ "$yes" -eq 0 ]; then
      read -r -p "Größe des Datenlaufwerks in GB [32]: " answer
      data="${answer:-32}"
    fi
  fi
  case "$data" in ''|*[!0-9]*) die "Bitte die Größe als ganze Zahl angeben." ;; esac
  [ "$data" -ge 1 ] || die "Die Größe muss mindestens 1 GB sein."
  net="name=eth0,bridge=$bridge,ip=$ip"
  if [ "$ip" != dhcp ]; then
    [ -n "$gw" ] || die "Bei fester Adresse bitte auch --gateway angeben."
    net="$net,gw=$gw"
  fi

  cat <<ÜBERSICHT

Neuer Container
  Nummer:            $CTID
  Name:              $name
  Speicher:          $storage  (System 8 GB, Daten $data GB)
  Arbeitsspeicher:   $ram MB, $cores Kerne
  Netzwerk:          $bridge, $ip
Vorhandene Container, virtuelle Maschinen und Laufwerke werden nicht verändert.
ÜBERSICHT
  if [ "$yes" -eq 0 ]; then
    read -r -p "Anlegen? [j/N] " answer
    case "$answer" in j|J|ja|Ja) ;; *) die "Nichts wurde geändert." ;; esac
  fi
  ask_password

  say "Debian-Vorlage bereitstellen"
  pveam update >/dev/null || echo "Hinweis: Vorlagenliste ließ sich nicht aktualisieren."
  # Proxmox listet auch Vorlagen für andere Prozessoren; nur die passende startet.
  arch="$(dpkg --print-architecture)"
  list="$(pveam available --section system | awk '{print $2}')"
  for release in 13 12; do
    template="$(grep "^debian-$release-standard_.*_$arch\\.tar\\." <<<"$list" | sort -V | tail -n1 || true)"
    [ -z "$template" ] || break
  done
  [ -n "$template" ] || die "Keine Debian-Vorlage für $arch gefunden. Internetverbindung des Hosts prüfen."
  list="$(pveam list "$tstore")"
  grep -qF "vztmpl/$template" <<<"$list" || pveam download "$tstore" "$template"

  say "Container $CTID anlegen"
  pct create "$CTID" "$tstore:vztmpl/$template" \
    --hostname "$name" --tags basaltos --unprivileged 1 --features nesting=1 --onboot 1 \
    --cores "$cores" --memory "$ram" --swap 512 --net0 "$net" \
    --rootfs "$storage:8" --mp0 "$storage:$data,mp=/srv/basalt,backup=1"
  trap 'printf "\nDie Installation ist unvollständig. Erneut versuchen:\n  bash %s --update %s\nContainer wieder entfernen:\n  pct stop %s; pct destroy %s\n" "$SELF" "$CTID" "$CTID" "$CTID" >&2' EXIT
  pct start "$CTID"
  wait_for_network
  run_inside
  trap - EXIT
  finish
}

case "${1:-}" in
  --hilfe|--help|-h) help_text ;;
  --direkt) shift; install_here "$@" ;;
  *) if command -v pct >/dev/null && command -v pveam >/dev/null; then proxmox "$@"; else install_here "$@"; fi ;;
esac
exit 0
__PAKET__
