# MastiffOS als VM oder auf dem Raspberry Pi

Beide Wege brauchen Internet beim ersten Start. Danach erscheinen Adresse und Passwort auf dem Bildschirm.

## Proxmox-VM
Auf dem Proxmox-Host als root, im entpackten MastiffOS-Ordner:

    bash image/proxmox-vm.sh --daten 500

Das Skript lädt das Debian-Cloud-Image (Prüfsumme wird kontrolliert), legt die VM an und startet sie.
`--daten 500` hängt eine zweite Platte mit 500 GB an, die du danach unter Speicher als Pool einrichtest.
Weitere Optionen: `--vmid --name --speicher --snippets --bruecke --kerne --ram --system --ssh-schluessel`.
Der Speicher für `--snippets` muss den Inhaltstyp „Snippets“ haben.

## Raspberry Pi (4 oder 5, 64 Bit)
1. Mit dem Raspberry Pi Imager „Raspberry Pi OS Lite (64-bit)“ auf die Karte schreiben (Netzwerk und Benutzer dort einstellen ist möglich).
2. Karte im Rechner lassen und das Boot-Laufwerk (`bootfs`) suchen.
3. Einstellungen festlegen: Seite `image/assistent.html` im Browser öffnen (Rechnername, WLAN, Zeitzone), die Datei `mastiffos-karte.json` speichern.
4. `bash image/pi-vorbereiten.sh /Volumes/bootfs --konfig ~/Downloads/mastiffos-karte.json` (unter Linux z. B. `/media/$USER/bootfs`).
   Ohne Assistent geht es auch mit Optionen: `--name`, `--wlan`, `--wlan-passwort`, `--land`, `--zeitzone`.
5. Karte auswerfen, in den Pi stecken, einschalten. Der Pi startet zweimal neu.

### Immer die neueste Version
Standard ist die **neueste Version von GitHub**: `pi-vorbereiten.sh` lädt sie auf die Karte (`image/aktuell.sh`), und der Pi fragt beim ersten Start noch einmal nach.
Geprüft werden https, Größe und SHA-256 aus `neueste.json` und die Signatur von `neueste.json`.
Die Signatur wird nur geprüft, wenn `image/update.pub` im Ordner liegt. Einmalig auf dem Rechner mit dem Schlüssel:
`python3 veroeffentlichen.py pubkey`, die Datei einchecken. Ohne sie gibt es eine Warnung.
Ist GitHub nicht erreichbar, nimmt die Karte das mitgelieferte Paket (beim Vorbereiten) bzw. die auf der Karte gespeicherte Version (beim ersten Start).
`--offline` schaltet GitHub ganz ab, `--quelle https://…/` nimmt einen anderen Ort. Die Proxmox-VM holt die neueste Version ebenso beim ersten Start.

Einschränkungen: WLAN-Name und -Passwort dürfen kein `\` enthalten, der Name auch kein `;`. Das WLAN-Passwort liegt bis zum ersten Start im Klartext auf der Karte.

Das Zufallspasswort steht auf dem Bildschirm, in `/root/mastiffos-zugang.txt` und auf der Karte in `MastiffOS-Zugang.txt`.
Ändere es im Einrichtungsassistenten und lösche die Datei auf der Karte danach.

## Was noch fehlt
Der Flasher für Mac und Windows und der Installer-Stick für Mini-PCs (siehe Idee „Installer“). Ein fertiges Image zum Herunterladen. Dafür braucht es einen Build-Rechner mit Internet; die Skripte hier ersetzen das.
Nicht auf echter Hardware getestet: Ablauf und Dateien sind per Test geprüft, der Start auf Proxmox und Pi steht noch aus.
