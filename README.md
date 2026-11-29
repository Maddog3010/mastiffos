# MastiffOS 0.6.0

Übersicht, Speicher, Dateien, Netzwerkfreigaben, Benutzer mit Rechten,
Dateiprüfung und Updates im Browser.
Eine frühe Testversion: **Bewahre hier nicht die einzige Kopie wichtiger Dateien auf.**

## Installation von GitHub

**Proxmox** (Weboberfläche → Knoten → Shell, also auf dem Host):

    wget -O mastiffos.sh https://github.com/Maddog3010/mastiffos/releases/latest/download/mastiffos.sh
    bash mastiffos.sh

**Raspberry Pi 3** oder anderer Rechner mit Raspberry Pi OS / Debian 12 oder 13:

    wget -O mastiffos.sh https://github.com/Maddog3010/mastiffos/releases/latest/download/mastiffos.sh
    sudo bash mastiffos.sh

Vorhandenen Container aktualisieren (Nummern zeigt `pct list`):

    bash mastiffos.sh --update <Nummer>

## Proxmox

Das Skript fragt nach der Größe des Datenlaufwerks, zeigt eine Übersicht und fragt
vor dem Anlegen nach. Es erstellt einen **neuen**, nicht privilegierten
Debian-Container (Funktion „nesting“, Autostart, 1 GB RAM, 2 Kerne, 8 GB System,
eigenes Datenvolume unter `/srv/basalt`). Vorhandene Container, VMs und
Laufwerke werden nicht verändert.

Nützliche Optionen (`bash mastiffos.sh --hilfe`):

    --daten 200                                  200 GB Datenvolume
    --ip 192.168.1.50/24 --gateway 192.168.1.1   feste Adresse statt DHCP
    --speicher local-zfs                         anderer Speicher
    --ctid 120                                   bestimmte Nummer

**Achtung:** Wer den Container löscht, löscht auch das Datenvolume mit allen Dateien.
Das Datenvolume ist für Proxmox-Backups vorgemerkt (`backup=1`); ein Backup-Auftrag
muss trotzdem eingerichtet werden.

## Raspberry Pi 3 (oder anderer Debian-Rechner)

Voraussetzung: Raspberry Pi OS bzw. Debian, Version 12 oder 13. Ohne Internet auf
dem Pi die Datei selbst kopieren:

    scp mastiffos.sh <benutzer>@<IP-des-Pi>:
    sudo bash mastiffos.sh

Ohne weitere Angabe liegen die Dateien unter `/srv/basalt/daten`, also auf der SD-Karte.

### USB-Laufwerk verwenden

Das Skript formatiert und bindet nichts ein. Das Laufwerk muss vorher fest
eingebunden sein.

1. `lsblk -f` zeigt Dateisystem und UUID.
2. `sudo mkdir -p /mnt/usb`
3. In `/etc/fstab` eine Zeile ergänzen, bei ext4:
   `UUID=<deine-uuid> /mnt/usb ext4 defaults,nofail 0 2`
4. `sudo systemctl daemon-reload && sudo mount /mnt/usb`
5. `sudo bash mastiffos.sh --datenordner /mnt/usb/basalt`

Bei exFAT oder NTFS gibt es keine Linux-Rechte: MastiffOS zuerst normal
installieren, dann mit den Optionen `nofail,uid=<id -u basalt>,gid=<id -g basalt>,umask=0007`
einbinden und das Skript erneut mit `--datenordner` starten.

Wird der Datenordner später gewechselt, werden vorhandene Dateien nicht
mitgenommen. Die Ordner vorher selbst dorthin kopieren.

## Updates

MastiffOS fragt einmal täglich bei GitHub nach der neuesten Veröffentlichung
(abschaltbar unter **Einstellungen → Updates**, dort auch **Jetzt suchen**).
Gesendet werden keine Dateien, Namen oder Gerätekennungen; GitHub sieht deine
Internetadresse. Gibt es eine neuere Version: **Herunterladen → Jetzt installieren**.
Von selbst wird nie etwas installiert. „Neueste Version“ steht dort nur nach einer
gelungenen Suche der letzten 48 Stunden.

Ohne Internet: **Update-Datei auswählen → Jetzt installieren.**

- Angenommen werden nur Dateien mit gültiger Signatur und höherer Versionsnummer.
- Installiert wird erst nach erneuter Eingabe des Passworts, durch einen eigenen
  root-Dienst, der die Signatur selbst noch einmal prüft.
- Startet die neue Version nicht, wird die vorherige wiederhergestellt.
- Deine Dateien werden dabei nicht angefasst. Ohne fehlende Pakete geht das ohne Internet.
- Protokoll: `/var/lib/basalt-status/update.log`

Wenn der Signaturschlüssel gewechselt hat (so beim Umstieg auf Veröffentlichungen
mit eigenem Schlüssel): Die neue Datei
einmal per Konsole ausführen (Proxmox: `bash <Datei> --update <Nummer>`,
sonst `sudo bash <Datei>`). Wer eine Datei per Konsole ausführt, vertraut ihr
vollständig; dort wird keine Signatur geprüft.

Wer den privaten Signaturschlüssel besitzt, kann Updates für dein System erstellen.

## Benutzen

- Oberfläche: `http://<IP>:8080`
- Netzwerkordner unter Windows: `\\<IP>\Fotos` in die Adresszeile des Explorers
- Mac: Finder → Gehe zu → Mit Server verbinden → `smb://<IP>/Fotos`
- Benutzername und Passwort sind im Netzwerk dieselben wie in der Oberfläche
- Eigenes Passwort ändern: oben auf den eigenen Namen klicken
- Passwort des Hauptadministrators vergessen: `sudo basalt-passwort`
  (im Container: `basalt-passwort`)

## Benutzer und Rechte

- **Hauptadministrator** `basalt`: der bisherige Zugang. Er lässt sich nicht löschen
  oder sperren; sein Passwort ändert nur er selbst (oder `basalt-passwort`).
- **Administratoren** sehen und ändern alles.
- **Benutzer** sehen nur Ordner, für die sie unter **Freigaben → Zugriff** ein Recht
  haben: *nur lesen* oder *lesen und schreiben*. Neue Benutzer haben keinen Zugriff.
- „Nur lesen“ an einer Freigabe gilt für alle im Netzwerk. Eine ausgeschaltete
  Freigabe ist für normale Benutzer auch in der Oberfläche unsichtbar.
- Die Rechte gelten je Freigabe, nicht für einzelne Unterordner.
- Zu jedem Benutzer legt MastiffOS ein Linux-Konto ohne Anmeldemöglichkeit am
  System an (Gruppe `mastiff-netz`). Namen, die das System schon benutzt, werden
  abgelehnt.
- Zeigt die Benutzerseite „Passwort neu setzen“, fehlt das Netzwerkpasswort. Einfach
  neu setzen.
- Windows merkt sich je Server nur eine Anmeldung.

## Papierkorb

- Löschen in der Oberfläche: landet im Papierkorb.
- Löschen über das Netzwerk: landet im Ordner `.papierkorb-netz` der Freigabe und
  erscheint ebenfalls unter **Dateien → Papierkorb**. Dafür muss das Samba-Modul
  `recycle` vorhanden sein; fehlt es, sagt die Oberfläche das.
- Nicht erfasst: Überschreiben einer Datei und `*.tmp`- bzw. Office-Sperrdateien.
- Wer Schreibrecht hat, sieht und holt zurück. Leeren kann nur ein Administrator.
  Der Papierkorb leert sich nicht von selbst und belegt solange Platz.
- Ein Papierkorb ersetzt keine Datensicherung.

## Dateiprüfung

Unter **Prüfung** merkt sich MastiffOS von jeder Datei einen Fingerabdruck (SHA-256)
und vergleicht ihn bei der nächsten Prüfung mit dem, was dann gelesen wird.

- Der erste Durchgang beweist noch nichts. Grün gibt es erst nach einem Vergleich,
  und nur wenn die verglichenen Dateien mindestens so viele sind wie die neuen
  und geänderten. Es zählt 35 Tage.
- **Beschädigt** heißt: anderer Inhalt bei gleicher Größe und gleichem Änderungsdatum.
  **Nicht lesbar**: Datei oder Ordner ließ sich nicht lesen.
- Änderungen mit neuem Datum gelten als gewollt, auch die eines Trojaners.
- Reparieren: Datei aus der Zweitkopie an dieselbe Stelle zurückkopieren und erneut
  prüfen. Ein Schadensfund bleibt auch nach Löschen oder Verschieben stehen, bis du
  ihn verwirfst.
- Automatisch jede Woche (oder jeden Monat, oder nie), Beginn zwischen 2 und 6 Uhr
  nach der Uhrzeit des Servers bzw. Containers. Ein Neustart setzt die Prüfung fort.
- Es wird nur gelesen. Die Fingerabdrücke liegen in `/var/lib/basalt/pruefung.db`.
- Versteckte Dateien, Verknüpfungen und der Papierkorb werden nicht geprüft.

## Grenzen dieser Version

- Nur für das Heimnetz. Die Oberfläche läuft ohne Verschlüsselung (HTTP).
  **Keine Portfreigabe im Router einrichten.** Zugriffe von öffentlichen
  Adressen und über Tailscale-Adressen werden abgewiesen.
- Passwörter gehen unverschlüsselt durchs Heimnetz (HTTP).
- Noch keine Versprechen je Ordner, Schnappschüsse oder Spiegelung. Dafür sind
  btrfs und eigene Laufwerke nötig (unter Proxmox voraussichtlich eine VM).
- Keine Gruppen, keine Rechte für Unterordner, keine Speichergrenzen je Benutzer.
- Netzwerkordner erscheinen nicht von selbst unter „Netzwerk“; Adresse eingeben.

## Wenn etwas nicht läuft

    systemctl status basalt smbd basalt-freigaben.path
    journalctl -u basalt -u basalt-freigaben -n 50

Entfernen (Dateien bleiben): `sudo bash /opt/basaltos/uninstall.sh`
Im Proxmox-Fall genügt es, den Container zu löschen – **samt Daten**.

## Veröffentlichen

Unterschrieben wird bei dir, nicht auf GitHub. Auf dem Proxmox-Host oder PC (Python 3
und openssl), im Ordner mit dem Quellcode:

    python3 veroeffentlichen.py schluessel    # einmalig
    python3 veroeffentlichen.py alles         # bauen, unterschreiben, hochladen

Vor jeder neuen Veröffentlichung braucht es eine höhere Nummer (`basalt/config.py`)
und passende Notizen (`NOTES` in `build.py`). Zum Hochladen wird ein GitHub-Token
abgefragt (fine-grained, nur dieses Repository, *Contents: Read and write*); er wird
nicht gespeichert. Der private Schlüssel liegt unter
`~/mastiffos-schluessel/release.key`: sichern, nie hochladen, nie weitergeben.

## Entwickeln

    python3 -m unittest discover -s tests -t .
