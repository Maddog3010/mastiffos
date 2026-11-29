<p align="center">
  <img src="web/logo.png" alt="Logo: Mastiff" width="170">
</p>

<h1 align="center">MastiffOS</h1>

<p align="center">
  <b>Dein NAS im Browser – für Proxmox und Raspberry Pi.</b><br>
  Dateien, Netzwerkfreigaben, Benutzer, Dateiprüfung und signierte Updates.
</p>

<p align="center">
  <a href="https://github.com/Maddog3010/mastiffos/releases/latest"><img alt="Neueste Version" src="https://img.shields.io/github/v/release/Maddog3010/mastiffos?label=Version&color=c8141d"></a>
  <img alt="Läuft auf Debian 12 und 13" src="https://img.shields.io/badge/Debian-12%20%7C%2013-555">
  <img alt="Proxmox-Container" src="https://img.shields.io/badge/Proxmox-Container-555">
  <img alt="Oberfläche auf Deutsch" src="https://img.shields.io/badge/Sprache-Deutsch-555">
</p>

<p align="center">
  <a href="#-installation">Installation</a> ·
  <a href="#-einblicke">Einblicke</a> ·
  <a href="#-updates">Updates</a> ·
  <a href="#-anleitungen">Anleitungen</a> ·
  <a href="#-fahrplan">Fahrplan</a>
</p>

> [!WARNING]
> MastiffOS ist eine **frühe Testversion**. Bewahre hier nicht die einzige Kopie wichtiger Dateien auf.
> Es ist **nur für das Heimnetz** gedacht (HTTP ohne Verschlüsselung). **Keine Portfreigabe im Router einrichten.**

![Übersicht von MastiffOS](docs/bilder/uebersicht.png)

<p align="center"><sub>Alle Bilder: Testsystem mit Beispieldaten.</sub></p>

## ✨ Das kann es

| Bereich | Was du damit machst |
|---|---|
| 📊 **Übersicht** | Prozessor, Arbeitsspeicher, Netzwerk und Speicher auf einen Blick |
| 📁 **Dateien** | Hochladen, herunterladen, suchen, Ordner anlegen – direkt im Browser |
| 🔗 **Netzwerkfreigaben** | Zugriff von Windows und Mac |
| 👥 **Benutzer und Rechte** | Je Freigabe: kein Zugriff, nur lesen oder lesen und schreiben |
| 🗑️ **Papierkorb** | Auch für Dateien, die über das Netzwerk gelöscht werden¹ |
| 🔍 **Dateiprüfung** | Vergleicht Fingerabdrücke und meldet beschädigte Dateien |
| ⬆️ **Updates** | Tägliche Suche, nur signierte Versionen, Installation erst nach deinem Passwort |

<sub>¹ Dafür muss das Samba-Modul <code>recycle</code> vorhanden sein.</sub>

## 🚀 Installation

### Proxmox

In der Weboberfläche den **Knoten** wählen, **Shell** öffnen (also auf dem Host) und ausführen:

```bash
wget -O mastiffos.sh https://github.com/Maddog3010/mastiffos/releases/latest/download/mastiffos.sh
bash mastiffos.sh
```

Das Skript fragt nach der Größe des Datenlaufwerks, zeigt eine Übersicht und fragt vor
dem Anlegen nach. Es erstellt einen **neuen**, nicht privilegierten Debian-Container.
Vorhandene Container, VMs und Laufwerke werden nicht verändert.

> [!CAUTION]
> Wer den Container löscht, löscht auch das Datenvolume **mit allen Dateien**.
> Das Datenvolume ist für Proxmox-Backups vorgemerkt (`backup=1`); ein Backup-Auftrag
> muss trotzdem eingerichtet werden.

<details>
<summary><b>Was wird angelegt, und welche Optionen gibt es?</b></summary>

<br>

Container mit Funktion „nesting“, Autostart, 1 GB RAM, 2 Kernen, 8 GB System und
eigenem Datenvolume unter `/srv/basalt`.

Alle Optionen: `bash mastiffos.sh --hilfe`

```text
--daten 200                                  200 GB Datenvolume
--ip 192.168.1.50/24 --gateway 192.168.1.1   feste Adresse statt DHCP
--speicher local-zfs                         anderer Speicher
--ctid 120                                   bestimmte Nummer
```

</details>

### Raspberry Pi oder Debian-Rechner

Voraussetzung: Raspberry Pi OS bzw. Debian, Version 12 oder 13. Gedacht auch für den
Raspberry Pi 3; auf echter Pi-Hardware ist MastiffOS noch nicht bestätigt.

```bash
wget -O mastiffos.sh https://github.com/Maddog3010/mastiffos/releases/latest/download/mastiffos.sh
sudo bash mastiffos.sh
```

Ohne Internet auf dem Pi die Datei selbst kopieren
(`scp mastiffos.sh <benutzer>@<IP-des-Pi>:`) und dort `sudo bash mastiffos.sh` ausführen.
Fehlende Pakete lassen sich nur mit Internet installieren.

Ohne weitere Angabe liegen die Dateien unter `/srv/basalt/daten`, also auf der SD-Karte.

<details>
<summary><b>USB-Laufwerk verwenden</b></summary>

<br>

Das Skript formatiert und bindet nichts ein. Das Laufwerk muss vorher fest eingebunden sein.

1. `lsblk -f` zeigt Dateisystem und UUID.
2. `sudo mkdir -p /mnt/usb`
3. In `/etc/fstab` eine Zeile ergänzen, bei ext4:
   `UUID=<deine-uuid> /mnt/usb ext4 defaults,nofail 0 2`
4. `sudo systemctl daemon-reload && sudo mount /mnt/usb`
5. `sudo bash mastiffos.sh --datenordner /mnt/usb/basalt`

Bei exFAT oder NTFS gibt es keine Linux-Rechte: MastiffOS zuerst normal installieren,
dann mit den Optionen `nofail,uid=<id -u basalt>,gid=<id -g basalt>,umask=0007`
einbinden und das Skript erneut mit `--datenordner` starten.

Wird der Datenordner später gewechselt, werden vorhandene Dateien nicht mitgenommen.
Die Ordner vorher selbst dorthin kopieren.

</details>

### Danach

| Zugang | Adresse |
|---|---|
| Oberfläche | `http://<IP>:8080` |
| Windows | `\\<IP>\Fotos` in die Adresszeile des Explorers |
| Mac | Finder → Gehe zu → Mit Server verbinden → `smb://<IP>/Fotos` |

Benutzername und Passwort sind im Netzwerk dieselben wie in der Oberfläche.

## 👀 Einblicke

| Dateien | Netzwerkfreigaben |
|---|---|
| ![Dateien im Browser](docs/bilder/dateien.png) | ![Netzwerkfreigaben](docs/bilder/freigaben.png) |
| **Benutzer** | **Dateiprüfung** |
| ![Benutzerverwaltung](docs/bilder/benutzer.png) | ![Dateiprüfung](docs/bilder/pruefung.png) |

## 🔄 Updates

![Updates in den Einstellungen](docs/bilder/updates.png)

MastiffOS fragt einmal täglich bei GitHub nach der neuesten Veröffentlichung
(abschaltbar unter **Einstellungen → Updates**, dort auch **Jetzt suchen**).
Gesendet werden keine Dateien, Namen oder Gerätekennungen; GitHub sieht deine
Internetadresse.

**Neue Version da?** → **Herunterladen** → **Jetzt installieren**.
Ohne Internet: **Update-Datei auswählen** → **Jetzt installieren**.

- Von selbst wird nie etwas installiert.
- Angenommen werden nur Dateien mit gültiger Signatur und höherer Versionsnummer.
- Installiert wird erst nach erneuter Eingabe des Passworts, durch einen eigenen
  root-Dienst, der die Signatur selbst noch einmal prüft.
- Startet die neue Version nicht, wird die vorherige wiederhergestellt.
- Deine Dateien werden dabei nicht angefasst.
- „Neueste Version“ steht dort nur nach einer gelungenen Suche der letzten 48 Stunden.
- Protokoll: `/var/lib/basalt-status/update.log`

<details>
<summary><b>Update über die Konsole (zum Beispiel nach einem Schlüsselwechsel)</b></summary>

<br>

- Proxmox (Nummern zeigt `pct list`): `bash mastiffos.sh --update <Nummer>`
- Sonst: `sudo bash mastiffos.sh`

Wer eine Datei per Konsole ausführt, vertraut ihr vollständig; dort wird keine
Signatur geprüft.

</details>

> [!IMPORTANT]
> Wer den privaten Signaturschlüssel besitzt, kann Updates für dein System erstellen.

## 📖 Anleitungen

<details>
<summary><b>👥 Benutzer, Rechte und Passwörter</b></summary>

<br>

- **Hauptadministrator** `basalt`: Er lässt sich nicht löschen oder sperren; sein
  Passwort ändert nur er selbst (oder `basalt-passwort`).
- **Administratoren** sehen und ändern alles.
- **Benutzer** sehen nur Ordner, für die sie unter **Freigaben → Zugriff** ein Recht
  haben: *nur lesen* oder *lesen und schreiben*. Neue Benutzer haben keinen Zugriff.
- „Nur lesen“ an einer Freigabe gilt für alle im Netzwerk. Eine ausgeschaltete
  Freigabe ist für normale Benutzer auch in der Oberfläche unsichtbar.
- Die Rechte gelten je Freigabe, nicht für einzelne Unterordner.
- Zu jedem Benutzer legt MastiffOS ein Linux-Konto ohne Anmeldemöglichkeit am
  System an (Gruppe `mastiff-netz`). Namen, die das System schon benutzt, werden
  abgelehnt.
- Zeigt die Benutzerseite „Passwort neu setzen“, fehlt das Netzwerkpasswort.
  Einfach neu setzen.
- Eigenes Passwort ändern: oben auf den eigenen Namen klicken.
- Passwort des Hauptadministrators vergessen: `sudo basalt-passwort`
  (im Container: `basalt-passwort`).
- Windows merkt sich je Server nur eine Anmeldung.

</details>

<details>
<summary><b>🗑️ Papierkorb</b></summary>

<br>

- Löschen in der Oberfläche: landet im Papierkorb.
- Löschen über das Netzwerk: landet im Ordner `.papierkorb-netz` der Freigabe und
  erscheint ebenfalls unter **Dateien → Papierkorb**. Dafür muss das Samba-Modul
  `recycle` vorhanden sein; fehlt es, sagt die Oberfläche das.
- Nicht erfasst: Überschreiben einer Datei und `*.tmp`- bzw. Office-Sperrdateien.
- Wer Schreibrecht hat, sieht und holt zurück. Leeren kann nur ein Administrator.
  Der Papierkorb leert sich nicht von selbst und belegt solange Platz.
- Ein Papierkorb ersetzt keine Datensicherung.

</details>

<details>
<summary><b>🔍 Dateiprüfung</b></summary>

<br>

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

</details>

<details>
<summary><b>🛠️ Wenn etwas nicht läuft</b></summary>

<br>

```bash
systemctl status basalt smbd basalt-freigaben.path
journalctl -u basalt -u basalt-freigaben -n 50
```

Entfernen (Dateien bleiben): `sudo bash /opt/basaltos/uninstall.sh`

Im Proxmox-Fall genügt es, den Container zu löschen – **samt Daten**.

</details>

## ⚠️ Grenzen dieser Version

- Nur für das Heimnetz. Die Oberfläche läuft ohne Verschlüsselung (HTTP), Passwörter
  gehen also unverschlüsselt durchs Heimnetz.
- Zugriffe von öffentlichen Adressen und über Tailscale-Adressen werden abgewiesen.
- Noch keine Versprechen je Ordner, Schnappschüsse oder Spiegelung. Dafür sind btrfs
  und eigene Laufwerke nötig (unter Proxmox voraussichtlich eine VM).
- Keine Gruppen, keine Rechte für Unterordner, keine Speichergrenzen je Benutzer.
- Netzwerkordner erscheinen nicht von selbst unter „Netzwerk“; Adresse eingeben.

## 🧭 Fahrplan

Geplant, noch nicht enthalten – Änderungen sind möglich.

| Version | Inhalt |
|:---:|---|
| **0.7** | HTTPS, Ereignisprotokoll, Sicherung der Einstellungen, Neustart und Herunterfahren, E-Mail (optional) |
| **0.8** | Laufwerke, btrfs-Spiegel, Schnappschüsse |
| **0.9** | Versprechen je Ordner, mit Nachweisen, die ablaufen |
| **0.10** | Rettungslaufwerk, Rettungskarte, Schutz vor Erpressungstrojanern |
| **0.11** | Simulator, Rettung üben, Nachweisprotokoll |
| **1.0** | Einrichtungsassistent, Dokumentation, Abnahme auf echter Hardware |

## 🧑‍💻 Für Entwickler

<details>
<summary><b>Testen und veröffentlichen</b></summary>

<br>

Tests (Python 3.11 oder neuer, openssl):

```bash
python3 -m unittest discover -s tests -t .
```

Unterschrieben wird beim Besitzer, nicht auf GitHub. Auf dem Proxmox-Host oder PC,
im Ordner mit dem Quellcode:

```bash
python3 veroeffentlichen.py schluessel    # einmalig
python3 veroeffentlichen.py alles         # bauen, unterschreiben, hochladen
```

Vor jeder neuen Veröffentlichung braucht es eine höhere Nummer (`basalt/config.py`)
und passende Notizen (`NOTES` in `build.py`). Zum Hochladen wird ein GitHub-Token
abgefragt (fine-grained, nur dieses Repository, *Contents: Read and write*); er wird
nicht gespeichert. Der private Schlüssel liegt unter
`~/mastiffos-schluessel/release.key`: sichern, nie hochladen, nie weitergeben.

Interne Namen (`basalt`, `/opt/basaltos`) stammen aus der Entwicklungszeit und
bleiben, damit Updates vorhandene Installationen weiterführen.

</details>

## Lizenz

Es ist noch keine Lizenz festgelegt.
