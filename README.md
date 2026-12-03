<p align="center">
  <img src="web/logo.png" alt="Logo: Mastiff" width="170">
</p>

<h1 align="center">MastiffOS</h1>

<p align="center">
  <b>Dein NAS im Browser – für Raspberry Pi, Proxmox und PC.</b><br>
  Dateien, Netzwerkfreigaben, Benutzer, Dateiprüfung, verschlüsselte Oberfläche und signierte Updates.
</p>

<p align="center">
  <a href="https://github.com/Maddog3010/mastiffos/releases/latest"><img alt="Neueste Version" src="https://img.shields.io/github/v/release/Maddog3010/mastiffos?label=Version&color=c8141d"></a>
  <img alt="Läuft auf Debian 12 und 13" src="https://img.shields.io/badge/Debian-12%20%7C%2013-555">
  <img alt="Proxmox-Container" src="https://img.shields.io/badge/Proxmox-Container-555">
  <img alt="Oberfläche auf Deutsch" src="https://img.shields.io/badge/Sprache-Deutsch-555">
  <a href="https://github.com/sponsors/Maddog3010"><img alt="Unterstützen" src="https://img.shields.io/badge/%E2%99%A5-Unterst%C3%BCtzen-c8141d"></a>
</p>

<p align="center">
  <a href="#-installation">Installation</a> ·
  <a href="#-das-kann-es">Funktionen</a> ·
  <a href="#-updates">Updates</a> ·
  <a href="#-sicherheit">Sicherheit</a> ·
  <a href="docs/handbuch.md">Handbuch</a> ·
  <a href="docs/fahrplan.md">Fahrplan</a>
</p>

> [!WARNING]
> MastiffOS ist eine **frühe Testversion**. Bewahre hier nicht die einzige Kopie wichtiger Dateien auf.
> Es ist **nur für das Heimnetz** gedacht. Die Oberfläche ist verschlüsselt (HTTPS), aber nicht für den Zugriff aus dem Internet
> abgesichert. **Keine Portfreigabe im Router einrichten.**

![Übersicht von MastiffOS](docs/bilder/uebersicht.png)

<p align="center"><sub>Alle Bilder: Testsystem mit Beispieldaten.</sub></p>

## 🚀 Installation

Such dir den Weg, der zu deinem Gerät passt.

| Ich habe … | Weg |
|---|---|
| **Proxmox** | [Ein Befehl auf dem Host](#proxmox) |
| **Raspberry Pi** (SD-Karte oder USB-Stick) | [Flasher für Mac, Windows und Linux](#raspberry-pi-mit-dem-flasher) oder [Befehl auf dem laufenden Pi](#raspberry-pi-oder-debian-rechner-von-hand) |
| **PC oder Mini-PC** | [Installer-Stick](#pc-oder-mini-pc-installer-stick) |
| **Schon ein Debian** | [Befehl auf dem Rechner](#raspberry-pi-oder-debian-rechner-von-hand) |

Alle Wege holen **immer die neueste signierte Version von GitHub**. Ohne Internet gibt es einen Rückfall auf das mitgelieferte Paket.

### Proxmox

In der Weboberfläche den **Knoten** wählen, **Shell** öffnen (also auf dem Host) und ausführen:

```bash
wget -O mastiffos.sh https://github.com/Maddog3010/mastiffos/releases/latest/download/mastiffos.sh
bash mastiffos.sh
```

Das Skript fragt nach der Größe des Datenlaufwerks, zeigt eine Übersicht und fragt vor dem Anlegen nach.
Es erstellt einen **neuen**, nicht privilegierten Debian-Container. Vorhandene Container, VMs und Laufwerke bleiben unberührt.

> [!CAUTION]
> Wer den Container löscht, löscht auch das Datenvolume **mit allen Dateien**. Das Volume ist für Proxmox-Backups
> vorgemerkt (`backup=1`); ein Backup-Auftrag muss trotzdem eingerichtet werden.

<details>
<summary><b>Optionen</b></summary>

<br>

Container mit „nesting“, Autostart, 1 GB RAM, 2 Kernen, 8 GB System und Datenvolume unter `/srv/basalt`.
Alle Optionen: `bash mastiffos.sh --hilfe`

```text
--daten 200                                  200 GB Datenvolume
--ip 192.168.1.50/24 --gateway 192.168.1.1   feste Adresse statt DHCP
--speicher local-zfs                         anderer Speicher
--ctid 120                                   bestimmte Nummer
```

</details>

### Raspberry Pi mit dem Flasher

Der Flasher schreibt Raspberry Pi OS auf eine SD-Karte oder einen USB-Stick und bereitet sie für MastiffOS vor
(Name, WLAN, Zeitzone). Nur Python 3 nötig.

1. Den Ordner `flasher/` aus dem [Quellcode](https://github.com/Maddog3010/mastiffos) laden.
2. **Mac:** `starten.command` doppelklicken. **Windows:** `starten.bat` per Rechtsklick *Als Administrator ausführen*.
   **Linux:** `sudo python3 flasher/mastiffos_flasher.py`.
3. Im Browser: Gerät → Einstellungen → Medium wählen → Kennung eintippen → Schreiben.
4. Karte in den Pi stecken. Nach einigen Minuten: `http://<Name>.local:8080`.

Es werden nur wechselbare Medien angeboten, nie die Systemplatte. Die Kennung (z. B. `disk4`, `sdb`) muss getippt werden.
Details und Grenzen: [docs/image.md](docs/image.md).

### PC oder Mini-PC: Installer-Stick

Ein Debian-Installer mit MastiffOS auf einem USB-Stick. Das Laufwerk und den Benutzer fragt der Installer selbst und
löscht erst nach deiner Bestätigung.

- **Stick mit dem Flasher schreiben:** „PC / Mini-PC (x86)“ wählen.
- **Stick aus einem laufenden MastiffOS:** USB-Seite → *Installer-Stick erzeugen* (nur Administratoren).

Die ISO baut `image/stick-bauen.sh` (Linux) und wird mit dem Release veröffentlicht, siehe [docs/image.md](docs/image.md).

### Raspberry Pi oder Debian-Rechner von Hand

Voraussetzung: Raspberry Pi OS bzw. Debian 12 oder 13.

```bash
wget -O mastiffos.sh https://github.com/Maddog3010/mastiffos/releases/latest/download/mastiffos.sh
sudo bash mastiffos.sh
```

Ohne Internet auf dem Pi die Datei selbst kopieren (`scp mastiffos.sh <benutzer>@<IP-des-Pi>:`) und dort ausführen.
Ohne weitere Angabe liegen die Dateien unter `/srv/basalt/daten`, also auf der SD-Karte.

<details>
<summary><b>USB-Laufwerk als Datenspeicher</b></summary>

<br>

Das Skript formatiert und bindet nichts ein. Das Laufwerk muss vorher fest eingebunden sein.

1. `lsblk -f` zeigt Dateisystem und UUID.
2. `sudo mkdir -p /mnt/usb`
3. In `/etc/fstab` ergänzen, bei ext4: `UUID=<deine-uuid> /mnt/usb ext4 defaults,nofail 0 2`
4. `sudo systemctl daemon-reload && sudo mount /mnt/usb`
5. `sudo bash mastiffos.sh --datenordner /mnt/usb/basalt`

Bei exFAT oder NTFS gibt es keine Linux-Rechte: MastiffOS zuerst normal installieren, dann mit den Optionen
`nofail,uid=<id -u basalt>,gid=<id -g basalt>,umask=0007` einbinden und das Skript erneut mit `--datenordner` starten.
Beim Wechsel des Datenordners werden vorhandene Dateien nicht mitgenommen.

</details>

### Danach

| Zugang | Adresse |
|---|---|
| Oberfläche | `https://<IP>:8443` (`http://<IP>:8080` leitet dorthin weiter) |
| Windows | `\\<IP>\Fotos` in die Adresszeile des Explorers |
| Mac | Finder → Gehe zu → Mit Server verbinden → `smb://<IP>/Fotos` |

Benutzername und Passwort sind im Netzwerk dieselben wie in der Oberfläche. Beim ersten Öffnen warnt der Browser, weil er das
eigene Zertifikat nicht kennt; die Anleitung steht unter **Einstellungen → Verschlüsselte Verbindung**.

## ✨ Das kann es

| Bereich | Was du damit machst |
|---|---|
| 📊 **Übersicht** | Prozessor, Arbeitsspeicher, Netzwerk und Speicher auf einen Blick, Widgets anpassbar |
| 📁 **Dateien** | Explorer mit Ordnerbaum, Liste und Kacheln: hochladen, verschieben, kopieren, als ZIP laden, Rückgängig, Papierkorb |
| 🔗 **Netzwerkfreigaben** | Zugriff von Windows und Mac (Samba), Zeitmaschine für den Mac |
| 👥 **Benutzer und Gruppen** | Rechte je Freigabe (kein Zugriff, lesen, lesen und schreiben), Gruppen, Speicherkontingent, Ablaufdatum, „Passwort beim nächsten Login ändern“ |
| 🔍 **Dateiprüfung** | Vergleicht Fingerabdrücke und meldet beschädigte Dateien |
| ⏳ **Zeitreise** | Stündliche Schnappschüsse je Freigabe: alte Stände ansehen, laden, zurückholen |
| 🩺 **Gesundheit** | Plattenzustand (SMART) in einfacher Sprache, Prognose „Speicher voll in …“ |
| 💽 **Speicher-Pool** | Einzelplatte, Spiegel, RAID 10, 5 oder 6 (btrfs), Laufwerke hinzufügen oder ersetzen |
| 🔌 **USB, Fotos, iCloud** | Stick nur lesend einbinden und importieren, Fotozeitleiste mit Alben, iCloud-Download (Admin) |
| 🌐 **WebDAV, SFTP, NFS** | Weitere Wege zu den Dateien, mit denselben Rechten |
| 🔐 **WireGuard, Tailscale** | Zugang von unterwegs ohne Portfreigabe im Router |
| 🔒 **Verschlüsselung** | Oberfläche per HTTPS mit eigener Zertifizierungsstelle |
| 💾 **Sicherung** | Benutzer, Rechte und Einstellungen verschlüsselt sichern und zurückspielen |
| 📜 **Protokoll, Meldungen** | Wer hat was geändert, Live-Meldungen, optional E-Mail |
| ⬆️ **Updates** | Tägliche Suche, nur signierte Versionen, Installation erst nach deinem Passwort |
| 🛠️ **Installer** | Flasher für Raspberry Pi, Installer-Stick für PC, Stick direkt aus dem NAS |
| 🖥️ **Oberfläche** | Desktop mit Fenstern oder eigene Handy-Ansicht, Hell/Dunkel, Akzentfarben, 4K, iPad-Größe wählbar |

## 👀 Einblicke

| Dateien | Netzwerkfreigaben |
|---|---|
| ![Dateien im Browser](docs/bilder/dateien.png) | ![Netzwerkfreigaben](docs/bilder/freigaben.png) |
| **Benutzer** | **Dateiprüfung** |
| ![Benutzerverwaltung](docs/bilder/benutzer.png) | ![Dateiprüfung](docs/bilder/pruefung.png) |

## 🔄 Updates

![Einstellungen mit Updates, Verschlüsselung, Sicherung, Neustart und E-Mail](docs/bilder/updates.png)

MastiffOS fragt einmal täglich bei GitHub nach der neuesten Veröffentlichung (abschaltbar unter **Einstellungen → Updates**).
Gesendet werden keine Dateien, Namen oder Gerätekennungen; GitHub sieht deine Internetadresse.

**Neue Version da?** → **Herunterladen** → **Jetzt installieren**. Ohne Internet: **Update-Datei auswählen**.

- Von selbst wird nie etwas installiert.
- Angenommen werden nur Dateien mit gültiger Signatur und höherer Versionsnummer.
- Installiert wird erst nach erneuter Eingabe des Passworts, durch einen eigenen root-Dienst, der die Signatur noch einmal prüft.
- Startet die neue Version nicht, wird die vorherige wiederhergestellt. Deine Dateien bleiben unberührt.

Update über die Konsole (z. B. nach einem Schlüsselwechsel): Proxmox `bash mastiffos.sh --update <Nummer>`, sonst `sudo bash mastiffos.sh`.
Dabei wird keine Signatur geprüft: Wer eine Datei per Konsole ausführt, vertraut ihr vollständig.

> [!IMPORTANT]
> Wer den privaten Signaturschlüssel besitzt, kann Updates für dein System erstellen.

## 🔒 Sicherheit

- **Nur Heimnetz.** Zugriffe von öffentlichen Adressen werden abgewiesen (Tailscale-Adressen nur, wenn du den Zugang einschaltest).
- **HTTPS** auf Port 8443 mit eigener kleiner Zertifizierungsstelle (nur für Rechnername und private Adressen). Einmal installieren,
  dann verschwindet die Browserwarnung.
- **Signierte Updates und Installer.** Der Schlüssel liegt beim Veröffentlichenden, nie auf GitHub.
- **Passwörter** werden nie protokolliert, ebenso keine Dateinamen.
- **Sicherungen** sind mit deiner Passphrase verschlüsselt.

Mehr dazu, auch Signierschlüssel sichern, Protokoll, Sicherung und E-Mail: [Handbuch](docs/handbuch.md#sicherheit-und-betrieb).

## 📖 Mehr

- [Handbuch](docs/handbuch.md): Benutzer und Rechte, Papierkorb, Dateiprüfung, WebDAV/SFTP/NFS, WireGuard, Tailscale, 4K, Fehlersuche, Grenzen
- [Installer und Images](docs/image.md): Raspberry-Pi-Karte, Flasher, Installer-Stick, Stick aus dem NAS
- [Versionsverlauf und Fahrplan](docs/fahrplan.md)

## 🧑‍💻 Für Entwickler

<details>
<summary><b>Testen und veröffentlichen</b></summary>

<br>

Tests (Python 3.11 oder neuer, openssl):

```bash
python3 -m unittest discover -s tests -t .
```

Unterschrieben wird beim Besitzer, nicht auf GitHub. Im Ordner mit dem Quellcode:

```bash
python3 veroeffentlichen.py schluessel    # einmalig
python3 veroeffentlichen.py pubkey        # öffentlichen Teil nach image/update.pub schreiben, einchecken
python3 veroeffentlichen.py alles         # bauen, unterschreiben, hochladen
python3 veroeffentlichen.py alles --installer stick   # zusätzlich Installer-ISO beilegen
```

Vor jeder Veröffentlichung braucht es eine höhere Nummer (`basalt/config.py`) und passende Notizen (`NOTES` in `build.py`).
Für das Hochladen wird ein GitHub-Token abgefragt (fine-grained, nur dieses Repository, *Contents: Read and write*); er wird nicht
gespeichert. Der private Schlüssel liegt unter `~/mastiffos-schluessel/release.key`: sichern, nie hochladen, nie weitergeben.

Interne Namen (`basalt`, `/opt/basaltos`) stammen aus der Entwicklungszeit und bleiben, damit Updates vorhandene Installationen
weiterführen.

</details>

## ♥ Unterstützen

MastiffOS ist ein privates Projekt. Wenn es dir gefällt: [GitHub Sponsors](https://github.com/sponsors/Maddog3010). Danke!

## Lizenz

Es ist noch keine Lizenz festgelegt.
