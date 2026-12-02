#!/bin/bash
# Doppelklick auf dem Mac. Fragt einmal nach dem Passwort, weil das Beschreiben einer Karte Administratorrechte braucht.
cd "$(dirname "$0")" || exit 1
sudo python3 mastiffos_flasher.py
