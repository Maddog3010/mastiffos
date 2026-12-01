#!/usr/bin/env bash
# Packt den MastiffOS-Quellcode als tar.gz (Ordner "mastiffos/") für die Image-Skripte.
set -euo pipefail
QUELLE="$(cd "$(dirname "$0")/.." && pwd)"
ZIEL="${1:?Zieldatei fehlt (z. B. mastiffos.tar.gz)}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir "$TMP/mastiffos"
tar -C "$QUELLE" --exclude=__pycache__ --exclude=.git --exclude=tests --exclude=docs -cf - . | tar -C "$TMP/mastiffos" -xf -
tar -C "$TMP" -czf "$ZIEL" mastiffos
echo "Paket: $ZIEL"
