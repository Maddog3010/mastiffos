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

## Flasher (Stufe 2, ab 0.49.0)

Ordner `flasher/`. Nur Python 3 nötig.

- **Mac:** `starten.command` doppelklicken (fragt nach dem Passwort) oder `sudo python3 flasher/mastiffos_flasher.py`.
- **Windows:** `starten.bat` per Rechtsklick „Als Administrator ausführen“.
- **Linux:** `sudo python3 flasher/mastiffos_flasher.py`.

Der Assistent öffnet sich im Browser auf 127.0.0.1 (Token, nur lokal): Gerät → Einstellungen → Medium → Schreiben → Fertig.
Angeboten werden nur wechselbare Medien, nie die Systemplatte. Vor dem Schreiben muss die Kennung (disk4, sdb, 3) getippt werden und wird unmittelbar vor dem Schreiben erneut geprüft.
Das Image kommt aus der Raspberry-Pi-Liste (SHA-256 des entpackten Images wird beim Schreiben und beim Zurücklesen geprüft).
MastiffOS selbst wird von GitHub geholt (Größe und SHA-256 aus `neueste.json`); die Signatur prüft der Pi beim ersten Start. Ohne Netz dient das mitgelieferte Paket.

`python3 mastiffos_flasher.py --liste` zeigt nur die Medien. `--vorbereiten PFAD` bereitet eine schon beschriebene Boot-Partition vor.

**Nicht an echter Hardware getestet:** Mac, Windows, echte SD-Karten, Pi-Start mit Debian Trixie (firstrun-Verfahren). Getestet sind Parser, Schreiben/Prüfen gegen Dateien, Vorbereitung und die Web-Schnittstelle.

## Installer-Stick für PC / Mini-PC (Stufe 3, ab 0.50.0)

1. **ISO bauen** (Linux mit `xorriso curl python3`): `bash image/stick-bauen.sh --ziel stick`. Lädt das aktuelle Debian-netinst (SHA-256 geprüft), baut ein Preseed in den initrd ein (reines Python, `image/stick.py`) und legt MastiffOS unter `/mastiffos` auf das Image. Ergebnis: `mastiffos-installer.iso` und `installer.json`.
2. **Veröffentlichen:** beide Dateien als Assets an das GitHub-Release hängen. Der Flasher lädt sie unter „PC / Mini-PC (x86)“ (Größe und SHA-256 aus `installer.json`). Alternativ `--iso`-Datei lokal (API: `iso`).
3. **Stick** mit dem Flasher oder `dd` beschreiben, am PC vom Stick starten.

Sicherheit: Das Preseed beantwortet nur Sprache, Tastatur, Zeitzone, Rechnername und Paketauswahl. **Laufwerk, Partitionierung, Benutzer und Passwort sind nie vorbelegt**; der Installer fragt und verlangt vor dem Löschen eine Bestätigung (per Test abgesichert). Nach der Installation holt der erste Start die neueste signierte Version von GitHub (Rückfall: mitgelieferte Version auf dem Stick).

**Nicht getestet:** das Bauen der ISO (xorriso fehlt in meiner Umgebung), Start per BIOS und UEFI, die Debian-Installation selbst, `late_command` auf echter Hardware. Das Preseed-Verfahren (Datei im initrd, `-boot_image any replay`) ist das dokumentierte Standardverfahren, aber hier nicht ausgeführt. Der md5sum-Eintrag im Image ist nach dem Umbau veraltet.

## Installer-Stick aus dem NAS (Stufe 4, ab 0.51.0)

Weboberfläche → **USB** → Karte „Installer-Stick erzeugen“ (nur Administratoren). Stick anstecken, „Neu suchen“, Stick wählen, Kennung (z. B. `sdb`) eintippen, Passwort eingeben.
Der Webdienst lädt `installer.json` und `mastiffos-installer.iso` aus dem Update-Release (`update_url`), prüft Größe und SHA-256 und legt die Datei ab. Der root-Dienst `basalt-stick` (systemd-Pfad wie bei `basalt-usb`) rechnet die Prüfsumme selbst nach, schreibt den **ganzen** Stick und liest ihn zurück.
Gesperrt sind: Datenträger ohne USB, Datenträger mit Einhängepunkt außerhalb von `usb_dir` (Systemplatte, Datenlaufwerk), über 2 TB. Die ISO muss vorher mit `image/stick-bauen.sh` gebaut und ans Release gehängt sein (Stufe 3).
Grenze: ein kompromittierter Webdienst könnte einen angesteckten, ungenutzten USB-Stick überschreiben (nicht die Systemplatte). Im Proxmox-Container muss der Stick erst durchgereicht werden.

**Nicht an echter Hardware getestet:** Schreiben auf einen echten Stick, der systemd-Pfad, die Oberfläche im Browser (nur Syntaxprüfung).

## Installer-Stick signieren und veröffentlichen (ab 0.52.0)

Auf dem Rechner mit dem Release-Schlüssel (Mac): ISO mit `image/stick-bauen.sh --ziel stick` bauen (Linux), den Ordner `stick` dorthin kopieren und dann
`python3 veroeffentlichen.py alles --installer stick` ausführen. `installer.json` wird mit dem Release-Schlüssel unterschrieben (`installer.json.sig`), ISO, Beschreibung und Unterschrift gehen mit ins Release.
Das NAS (Karte „Installer-Stick erzeugen“) verlangt die Unterschrift und lehnt den Stick sonst ab. Die Version in `installer.json` muss zur Programmversion passen, sonst bricht das Skript ab.
Der Flasher prüft nur Größe und SHA-256 aus `installer.json` (keine Signatur, da openssl auf Mac/Windows unzuverlässig ist).
