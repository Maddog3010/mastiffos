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
3. `bash image/pi-vorbereiten.sh /Volumes/bootfs` (unter Linux z. B. `/media/$USER/bootfs`).
4. Karte auswerfen, in den Pi stecken, einschalten. Der Pi startet zweimal neu.

Das Zufallspasswort steht auf dem Bildschirm, in `/root/mastiffos-zugang.txt` und auf der Karte in `MastiffOS-Zugang.txt`.
Ändere es im Einrichtungsassistenten und lösche die Datei auf der Karte danach.

## Was noch fehlt
Ein fertiges Image zum Herunterladen. Dafür braucht es einen Build-Rechner mit Internet; die Skripte hier ersetzen das.
Nicht auf echter Hardware getestet: Ablauf und Dateien sind per Test geprüft, der Start auf Proxmox und Pi steht noch aus.
