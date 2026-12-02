#!/usr/bin/env bash
# Holt die neueste, signierte MastiffOS-Version von GitHub (dieselben drei Dateien wie die Update-Suche der Weboberfläche).
#   bash aktuell.sh ZIELORDNER [--quelle URL] [--schluessel update.pub]
# Legt ZIELORDNER/mastiffos.sh und ZIELORDNER/VERSION an. Bei jedem Fehler bleibt nichts zurück und der Rückgabewert ist ungleich 0.
# Geprüft werden: https-Verbindung, Größe und SHA-256 aus der Beschreibung (neueste.json) und, wenn ein Schlüssel angegeben ist,
# die Signatur der Beschreibung. Ohne Schlüssel wird gewarnt, dann schützt nur die https-Verbindung zu GitHub.
set -euo pipefail
export LC_ALL=C.UTF-8
STANDARD="https://github.com/Maddog3010/mastiffos/releases/latest/download/"
ZIEL="${1:?Zielordner fehlt}"; shift
QUELLE="${MASTIFFOS_QUELLE:-$STANDARD}"; KEY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --quelle) QUELLE="${2:?URL fehlt}"; shift 2 ;;
    --schluessel) KEY="${2:?Datei fehlt}"; shift 2 ;;
    *) echo "Unbekannte Option: $1" >&2; exit 2 ;;
  esac
done
PROTO="=https"; [ "${MASTIFFOS_TEST:-0}" = 1 ] && PROTO="=https,file"      # file:// nur für die Tests
case "$QUELLE" in https://*) ;; file://*) [ "${MASTIFFOS_TEST:-0}" = 1 ] || { echo "Die Quelle muss mit https:// beginnen." >&2; exit 2; } ;; *) echo "Die Quelle muss mit https:// beginnen." >&2; exit 2 ;; esac
QUELLE="${QUELLE%/}/"
command -v curl >/dev/null || { echo "curl fehlt." >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 fehlt." >&2; exit 2; }
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
hole() { curl -fsSL --proto "$PROTO" --proto-redir "$PROTO" --connect-timeout 10 --max-time "${3:-600}" --retry 2 -o "$TMP/$2" "$QUELLE$1" || { echo "Download fehlgeschlagen: $QUELLE$1" >&2; return 1; }; }
hole neueste.json beschreibung.json 60
INFO="$(python3 - "$TMP/beschreibung.json" <<'PY'
import json, re, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    ok = (d["produkt"] == "mastiffos" and d["format"] == 1 and re.fullmatch(r"\d+\.\d+\.\d+", d["version"])
          and type(d["groesse"]) is int and 0 < d["groesse"] <= 200 * 1024 * 1024 and re.fullmatch(r"[0-9a-f]{64}", d["sha256"]))
    if not ok: raise ValueError
    print(d["version"], d["groesse"], d["sha256"])
except Exception:
    sys.exit(1)
PY
)" || { echo "Die Beschreibung auf GitHub ist fehlerhaft." >&2; exit 1; }
read -r VERSION GROESSE SHA <<<"$INFO"
if [ -n "$KEY" ]; then
  command -v openssl >/dev/null || { echo "openssl fehlt." >&2; exit 2; }
  hole neueste.json.sig beschreibung.sig 60
  openssl pkeyutl -verify -pubin -inkey "$KEY" -rawin -in "$TMP/beschreibung.json" -sigfile "$TMP/beschreibung.sig" >/dev/null 2>&1 \
    || { echo "Die Signatur der Beschreibung stimmt nicht. Es wird nichts installiert." >&2; exit 1; }
  echo "Signatur geprüft."
else
  echo "HINWEIS: Kein Schlüssel angegeben, die Signatur wird nicht geprüft (nur die https-Verbindung zu GitHub schützt)." >&2
fi
hole mastiffos.sh paket.sh 900
[ "$(wc -c < "$TMP/paket.sh" | tr -d ' ')" = "$GROESSE" ] || { echo "Die Größe der Datei passt nicht zur Beschreibung." >&2; exit 1; }
if command -v sha256sum >/dev/null; then GOT="$(sha256sum "$TMP/paket.sh" | cut -d' ' -f1)"; else GOT="$(shasum -a 256 "$TMP/paket.sh" | cut -d' ' -f1)"; fi
[ "$GOT" = "$SHA" ] || { echo "Die Prüfsumme der Datei stimmt nicht. Es wird nichts installiert." >&2; exit 1; }
mkdir -p "$ZIEL"
mv "$TMP/paket.sh" "$ZIEL/mastiffos.sh"; printf '%s\n' "$VERSION" > "$ZIEL/VERSION"
echo "Aktuelle Version: $VERSION"
