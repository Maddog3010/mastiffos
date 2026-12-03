<p align="center">
  <img src="web/logo.png" alt="Logo: Mastiff" width="170">
</p>

<h1 align="center">MastiffOS</h1>

<p align="center">
  <b>Dein NAS im Browser – für Proxmox und Raspberry Pi.</b><br>
  Dateien, Netzwerkfreigaben, Benutzer, Dateiprüfung, verschlüsselte Oberfläche und signierte Updates.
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
  <a href="#-sicherheit-und-betrieb">Sicherheit</a> ·
  <a href="#-anleitungen">Anleitungen</a> ·
  <a href="#-fahrplan">Fahrplan</a>
</p>

> [!WARNING]
> MastiffOS ist eine **frühe Testversion**. Bewahre hier nicht die einzige Kopie wichtiger Dateien auf.
> Es ist **nur für das Heimnetz** gedacht. Die Oberfläche ist verschlüsselt (HTTPS), aber für den Zugriff aus dem Internet
> nicht abgesichert. **Keine Portfreigabe im Router einrichten.**

![Übersicht von MastiffOS](docs/bilder/uebersicht.png)

<p align="center"><sub>Alle Bilder: Testsystem mit Beispieldaten.</sub></p>

## ✨ Das kann es

| Bereich | Was du damit machst |
|---|---|
| 📊 **Übersicht** | Prozessor, Arbeitsspeicher, Netzwerk und Speicher auf einen Blick |
| 📁 **Dateien** | Explorer mit Ordnerbaum, Liste und Kacheln: hochladen, verschieben, kopieren, ziehen, als ZIP laden, Rückgängig |
| 🔗 **Netzwerkfreigaben** | Zugriff von Windows und Mac |
| 👥 **Benutzer und Rechte** | Je Freigabe: kein Zugriff, nur lesen oder lesen und schreiben |
| 🗑️ **Papierkorb** | Auch für Dateien, die über das Netzwerk gelöscht werden¹ |
| 🔍 **Dateiprüfung** | Vergleicht Fingerabdrücke und meldet beschädigte Dateien |
| ⬆️ **Updates** | Tägliche Suche, nur signierte Versionen, Installation erst nach deinem Passwort |
| 🔒 **Verschlüsselung** | Oberfläche per HTTPS mit eigenem Zertifikat, Anmeldepasswörter bleiben im Heimnetz unlesbar |
| 📜 **Protokoll** | Wer hat sich wann angemeldet, was wurde geändert, was ist schiefgegangen |
| 💾 **Sicherung** | Benutzer, Rechte, Freigaben und Einstellungen verschlüsselt sichern und zurückspielen |
| 🔌 **USB** | Stick oder Kamera nur lesend einbinden, durchsuchen, mit Prüfsumme auf das NAS importieren (Admin) |
| 🖼️ **Fotos** | Zeitleiste, Alben, Favoriten, Suche, Doppelte, EXIF; Originale bleiben unverändert (Admin) |
| ☁️ **iCloud** | Fotos aus iCloud herunterladen über das Zusatzprogramm icloudpd (nur Download, Admin) |
| ⏳ **Zeitreise** | Stündliche Schnappschüsse je Freigabe: alte Stände ansehen, laden, zurückholen (überschreibt nie) |
| 🩺 **Gesundheit** | Plattenzustand (SMART) in einfacher Sprache, Prognose „Speicher voll in …“, Ring von 0 bis 100 |
| 📱 **Geräte** | Koppeln per QR-Code, Vorbereitung für die iOS-App (nur lesen) |
| 💽 **Speicher-Pool** | Freie Laufwerke als Einzelplatte, Spiegel, Dreifach-Spiegel, RAID 10, RAID 5 oder RAID 6 (btrfs) einrichten, später Laufwerke hinzufügen oder ersetzen, vorhandene Daten verschieben, Umbau abbrechen, alte Kopie löschen |
| 📏 **Speichergrenzen** | Obergrenze je Freigabe in GB; in der Weboberfläche und per WebDAV durchgesetzt, bei Samba nur angezeigt |
| 🌐 **WebDAV, SFTP, NFS** | Weitere Wege zu den Dateien: WebDAV über HTTPS, SFTP nur mit SSH-Schlüssel und ohne Shell, NFS nur für eingetragene Adressen |
| 🖥️ **Desktop** | Fenster, Startmenü, verschiebbare Symbole; Größe passt sich 4K-Bildschirmen an oder lässt sich im Meldungsfenster wählen |
| 🔐 **WireGuard** | Eigener VPN-Zugang zum NAS (Schalter, Geräteprofile mit QR-Code), die Geräte erreichen nur das NAS |
| 🛰️ **Tailscale** | Zugang aus dem eigenen Tailnet für die Oberfläche (Schalter, standardmäßig aus), ohne Portfreigabe im Router |
| 🔔 **Live-Meldungen** | Neue Ereignisse erscheinen sofort an der Glocke (nur Administratoren) |
| 🧭 **Einrichtung** | Assistent beim ersten Start; Rechnername und Zeitzone später in den Einstellungen ändern |
| ⏻ **Neustart** | Neu starten und Herunterfahren in der Oberfläche, optional Meldungen per E-Mail |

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
| Oberfläche | `https://<IP>:8443` (`http://<IP>:8080` leitet dorthin weiter) |
| Windows | `\\<IP>\Fotos` in die Adresszeile des Explorers |
| Mac | Finder → Gehe zu → Mit Server verbinden → `smb://<IP>/Fotos` |

Benutzername und Passwort sind im Netzwerk dieselben wie in der Oberfläche.

Beim ersten Öffnen warnt der Browser, weil er das eigene Zertifikat nicht kennt. Wie du ihm einmal
vertraust, steht [unten](#-sicherheit-und-betrieb) und unter **Einstellungen → Verschlüsselte Verbindung**.

## 👀 Einblicke

| Dateien | Netzwerkfreigaben |
|---|---|
| ![Dateien im Browser](docs/bilder/dateien.png) | ![Netzwerkfreigaben](docs/bilder/freigaben.png) |
| **Benutzer** | **Dateiprüfung** |
| ![Benutzerverwaltung](docs/bilder/benutzer.png) | ![Dateiprüfung](docs/bilder/pruefung.png) |
| **Protokoll** | |
| ![Ereignisprotokoll](docs/bilder/protokoll.png) | |

## 🔄 Updates

![Einstellungen mit Updates, Verschlüsselung, Sicherung, Neustart und E-Mail](docs/bilder/updates.png)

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

> [!NOTE]
> **Update von 0.6.x auf 0.7.0:** Danach läuft die Oberfläche verschlüsselt. Öffne `https://<IP>:8443`; die alte Adresse
> `http://<IP>:8080` leitet weiter. Der Browser warnt einmal wegen des eigenen Zertifikats (siehe
> [Sicherheit](#-sicherheit-und-betrieb)).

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

## 🔒 Sicherheit und Betrieb

<details>
<summary><b>🔑 Signierschlüssel sichern (für alle, die Updates veröffentlichen)</b></summary>

<br>

- Der Schlüssel entsteht einmal mit `python3 veroeffentlichen.py schluessel` und liegt standardmäßig unter
  `~/mastiffos-schluessel/release.key` auf dem Rechner, auf dem du veröffentlichst. Er wird **nie überschrieben**
  und **nie in den Projektordner oder nach GitHub** gelegt.
- **Mache eine Kopie auf einem USB-Stick** und bewahre ihn getrennt vom Rechner auf. Ohne den Schlüssel kannst du
  keine Updates mehr veröffentlichen, mit ihm kann jeder Updates für dein System erstellen: also nicht in die Cloud,
  nicht in E-Mails.
- Jedes NAS merkt sich beim Installieren den **öffentlichen** Teil (`/etc/basalt/update.pub`) und nimmt nur Updates an,
  die dazu passen.
- **Schlüssel verloren oder gestohlen:** Erzeuge einen neuen und installiere die nächste Version einmal über die
  Konsole (`bash mastiffos.sh --update <Nummer>` oder `sudo bash mastiffos.sh`), damit das NAS den neuen öffentlichen Teil
  bekommt. Danach laufen Updates wieder wie gewohnt. Ein gestohlener alter Schlüssel ist dann wertlos.

</details>

<details>
<summary><b>Verschlüsselte Oberfläche und Zertifikat</b></summary>

<br>

- Die Oberfläche läuft auf **Port 8443 per HTTPS** (mindestens TLS 1.2). Port 8080 nimmt keine Daten mehr an,
  er leitet nur weiter. Das Sitzungs-Cookie bekommt über HTTPS zusätzlich das Merkmal `Secure`.
- Das System legt beim Installieren **eine eigene kleine Zertifizierungsstelle** an (zehn Jahre) und daraus das
  Zertifikat des Servers (gut zwei Jahre). Es wird täglich geprüft und bei neuer Adresse, neuem Namen oder
  kurz vor dem Ablauf selbst erneuert, ohne Neustart.
- Der **geheime Schlüssel der Zertifizierungsstelle** bleibt beim Systemverwalter (root) und verlässt das Gerät nie.
  Die Zertifizierungsstelle darf nur für den Rechnernamen und **private Adressen** (Heimnetz) unterschreiben. Wird sie
  gestohlen, taugt sie nicht, um sich als eine Bank auszugeben.
- Damit die Browserwarnung verschwindet, installierst du **einmal** das Zertifikat der Zertifizierungsstelle
  (`https://<IP>:8443/mastiffos-zertifikat.crt`; Anleitung für Windows, Mac, iPhone und iPad unter
  **Einstellungen → Verschlüsselte Verbindung → Zertifikat installieren**). Vergleiche dabei den Fingerabdruck.
- Ändert sich der **Rechnername**, entsteht eine neue Zertifizierungsstelle, und du installierst sie neu.
- Fehlt das Zertifikat (zum Beispiel weil `openssl` fehlt), startet die Oberfläche **unverschlüsselt** auf Port 8080
  und zeigt dir das deutlich an. Prüfen: `journalctl -u basalt-zertifikat`.
- Ist Port 8443 belegt: in `/etc/basalt/basalt.conf` `"https_port"` ändern und `systemctl restart basalt`.
- Samba (Windows- und Mac-Freigaben) ist davon nicht betroffen und bleibt wie bisher.

</details>

<details>
<summary><b>📜 Ereignisprotokoll</b></summary>

<br>

Unter **Protokoll** (nur für Administratoren) stehen Anmeldungen, falsche Passwörter, gesperrte Anmeldungen,
Änderungen an Benutzern, Rechten, Freigaben und Einstellungen, Updates, Neustarts, Prüfergebnisse und Fehler.

- **Nie** protokolliert werden Passwörter und Dateinamen.
- Mehrere falsche Passwörter von derselben Adresse kurz hintereinander ergeben nur einen Eintrag.
- Die Datei liegt unter `/var/lib/basalt/ereignisse.log` und wächst nicht unbegrenzt (rund 2 MB).
- Das Protokoll ist ein Hinweis, kein Beweis: Wer Administratorrechte hat, kann auf dem Server auch Dateien ändern.

</details>

<details>
<summary><b>💾 Sicherung und Zurückspielen</b></summary>

<br>

**Einstellungen → Sicherung** schreibt Benutzer, Rechte, Freigaben und Einstellungen in **eine Datei**
(`.sicherung`). Deine Dateien sind nicht darin.

- Die Datei ist mit deiner **Passphrase verschlüsselt** (mindestens 10 Zeichen) und gegen Veränderung geschützt.
  Ohne Passphrase lässt sie sich nicht öffnen. Wer sie vergisst, kann nichts wiederherstellen.
- **Nicht enthalten:** das Passwort des Hauptadministrators, die **Netzwerkpasswörter** (sie liegen nur bei Samba) und
  das E-Mail-Passwort.
- Beim **Zurückspielen** siehst du zuerst, was in der Datei steht, und bestätigst dann mit deinem Passwort. Alle
  jetzigen Benutzer, Rechte und Freigaben werden ersetzt. Geht beim Schreiben etwas schief, bleibt der alte Stand.
- Auf einem **neuen System** melden sich die Benutzer sofort mit ihrem alten Passwort in der Oberfläche an. Für den
  Zugriff über das Netzwerk (Windows, Mac) zeigt die Benutzerseite **„Passwort neu setzen“**: Dort einmal ein
  Passwort vergeben.
- Bewahre die Sicherung **nicht nur auf diesem Gerät** auf.

</details>

<details>
<summary><b>⏻ Neustart und Herunterfahren</b></summary>

<br>

Beides verlangt dein Passwort. Ein Neustart ist während eines Updates gesperrt. Laufende Übertragungen brechen ab,
eine laufende Dateiprüfung wird danach fortgesetzt.

- **Raspberry Pi:** Nach dem Herunterfahren hilft nur der Netzschalter bzw. Stecker.
- **Proxmox:** Betroffen ist nur der **Container**, nicht der Host. Nach „Herunterfahren“ startest du ihn in
  Proxmox wieder.

</details>

<details>
<summary><b>✉️ E-Mail-Meldungen (optional)</b></summary>

<br>

Unter **Einstellungen → E-Mail-Meldungen** richtest du einen Mailserver ein (SSL oder STARTTLS, mit Prüfung des
Zertifikats; unverschlüsselt wird nie gesendet). Ohne Einrichtung geht nie etwas hinaus.

- Gemeldet werden: gesperrte Anmeldungen, Funde der Dateiprüfung, neue Versionen, Ergebnis eines Updates,
  Neustart und Herunterfahren, zurückgespielte Sicherungen und fehlende Verschlüsselung.
- Höchstens **6 E-Mails pro Stunde**. Dateinamen und Passwörter stehen nie darin.
- Bei Gmail, GMX, web.de und anderen brauchst du meist ein **App-Passwort**.
- Das Passwort liegt in `/var/lib/basalt/mail.json` (nur für den Dienst lesbar). Wer die Festplatte lesen kann, kann es
  auch lesen: Nimm ein eigenes Konto nur für diesen Zweck.

</details>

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

<details>
<summary><b>🌐 Von Computern und Apps verbinden (WebDAV, SFTP, NFS)</b></summary>

<br>

Alle Wege nutzen dieselben Rechte wie die Weboberfläche. Keiner ist für das Internet gedacht.

- **WebDAV**: Adresse `https://<Name-oder-IP>/dav/<Freigabe>/`, Anmeldung mit MastiffOS-Name und -Passwort.
  Nur über HTTPS (Zertifikat einmal vertrauen). Windows: *Netzlaufwerk verbinden*, Mac: *Mit Server verbinden*.
  Gelöschtes landet im Papierkorb.
- **SFTP**: Unter *Konto* den öffentlichen SSH-Schlüssel eintragen, ein Administrator schaltet SFTP ein.
  Es gibt kein Passwort und keine Shell, nur die eigenen Freigaben mit den eigenen Rechten.
- **NFS**: Je Freigabe unter *Bearbeiten* einschalten und die erlaubten Adressen eintragen (einzelne IP oder
  Netz bis /16). Standardmäßig nur lesend. NFS kennt keine Benutzeranmeldung; wer eine erlaubte Adresse hat, hat Zugriff.
- **Speichergrenze**: Bei Samba wird sie nur angezeigt, dort lässt sich Überschreiten nicht verhindern.

</details>

<details>
<summary><b>🔐 Von unterwegs über WireGuard</b></summary>

1. Auf dem Router einen Namen für deine Heimadresse einrichten (DynDNS) und den **UDP-Port 51820** an das NAS weiterleiten.
2. **Einstellungen → Zugang über WireGuard → Einschalten**, Adresse und Port eintragen (Passwort nötig). Fehlt das Paket `wireguard-tools`, installierst du es mit **Jetzt installieren** auf derselben Karte.
3. **Gerät hinzufügen**: Name eingeben, in der WireGuard-App „Tunnel hinzufügen → QR-Code“ scannen oder die Datei laden.
4. Mit aktivem Tunnel öffnest du `https://10.77.0.1:8443`.

- Der geheime Schlüssel des Geräts wird nur einmal angezeigt und nicht auf dem NAS gespeichert.
- Die Geräte erreichen nur das NAS (10.77.0.1), kein weiteres Gerät im Heimnetz. Das NAS leitet nichts weiter.
- Das Zertifikat trägt die Adresse 10.77.0.1 nicht; der Browser warnt dort ggf. einmal, die Verbindung ist durch WireGuard trotzdem verschlüsselt.
- WebDAV, SFTP, NFS und Samba hören auf allen Adressen und sind im VPN ebenfalls erreichbar.
- Entfernst du ein Gerät, verliert es sofort den Zugang.
</details>

<details>
<summary><b>🛰️ Von unterwegs über Tailscale</b></summary>

<br>

1. Tailscale installieren: **Einstellungen → Zugang über Tailscale → Jetzt installieren** (Passwort nötig; das NAS lädt dazu das Installationsskript von tailscale.com). Danach **Bei Tailscale anmelden** auf derselben Karte: Du bekommst einen Link (und QR-Code), meldest dich bei Tailscale an und bestätigst das NAS. Auf dem Handy oder Laptop dasselbe Konto verwenden.
2. In MastiffOS: **Einstellungen → Zugang über Tailscale → Einschalten** (Passwort nötig). Standardmäßig ist der Zugang aus.
3. Öffnen: `https://<Name>.<Tailnet>.ts.net:8443`, den Namen zeigt die Karte an. Die Tailscale-Adresse `100.x.x.x` geht auch.

- Es braucht **keine Portfreigabe** im Router. Der Verkehr läuft verschlüsselt durch Tailscale.
- Wer in deinem Tailnet ist, erreicht die Anmeldeseite. Prüfe in Tailscale, welche Geräte und Personen dazugehören.
- **Nicht** mit „Tailscale Funnel“ ins offene Internet stellen.
- Läuft MastiffOS als LXC-Container unter Proxmox, muss Proxmox `/dev/net/tun` freigeben (Container → Ressourcen → Hinzufügen → Device Passthrough). Die Karte zeigt die Befehle dafür.
- Ohne Browserwarnung: In der Tailscale-Verwaltung unter **DNS** „MagicDNS“ und „HTTPS Certificates“ einschalten. Dann holt das NAS für die `.ts.net`-Adresse ein öffentlich gültiges Zertifikat (Let's Encrypt) und erneuert es selbst. Hinweis: Der Name des NAS steht dann in den öffentlichen Zertifikatsprotokollen (Certificate Transparency).
- WebDAV, SFTP, NFS und Samba hören auf allen Adressen und sind darüber ebenfalls erreichbar. Bei NFS müssen die Tailscale-Adressen einzeln eingetragen werden.

</details>

<details>
<summary><b>🖥️ Bildschirmgröße (4K)</b></summary>

<br>

Ab etwa 2400 Pixel Breite vergrößert sich die Oberfläche selbst (1,25-fach), ab 3400 Pixeln doppelt.
Wer das Betriebssystem schon skalieren lässt, bekommt keine doppelte Vergrößerung. Manuell: Glocke öffnen,
Kachel **Größe** drücken (Auto, 100, 125, 150, 200 Prozent). Die Wahl gilt je Browser.

</details>

## ⚠️ Grenzen dieser Version

- USB, Fotos und iCloud sind nur für Administratoren. Ein Proxmox-Container sieht USB-Datenträger erst, wenn der Host sie durchreicht. Der Stick wird nur lesend eingebunden; Regeln für automatischen Import gibt es noch nicht.
- iCloud braucht das Zusatzprogramm `icloudpd` (unter Apps per Knopf installierbar, braucht Internet). Es nimmt das normale Apple-ID-Passwort plus Code, keine app-spezifischen Passwörter. Das Passwort wird nicht gespeichert, die Sitzung hält etwa zwei Monate. Konten mit „Erweitertem Datenschutz“ gehen nicht. Der Ablauf ist mit einem Testprogramm geprüft, nicht gegen echtes iCloud.
- Vorschaubilder gibt es nur mit `python3-pil`; ohne das werden Originale geladen, HEIC und RAW zeigen ein Symbol.

- Nur für das Heimnetz. Die Oberfläche ist verschlüsselt, aber nicht für den Zugriff aus dem Internet gedacht.
- Das Zertifikat ist selbst ausgestellt: Ohne einmalige Installation warnt der Browser. Die Netzwerkfreigaben
  (Samba) laufen wie bisher.
- Zugriffe von öffentlichen Adressen werden abgewiesen. Adressen aus dem Tailscale-Netz nur, wenn du den Zugang unter **Einstellungen → Zugang über Tailscale** einschaltest.
- Zeitreise ist ein Schnappschuss auf demselben Laufwerk: Sie schützt vor Löschen und Überschreiben, nicht vor einem Plattendefekt. Noch keine Versprechen je Ordner oder Spiegelung. Dafür sind btrfs
  und eigene Laufwerke nötig (unter Proxmox voraussichtlich eine VM).
- Keine Gruppen, keine Rechte für Unterordner, Speichergrenzen nur je Freigabe (bei Samba nur Anzeige). Der Plattenzustand braucht `smartmontools` und echte Hardware (nicht im Container).
- Netzwerkordner erscheinen nicht von selbst unter „Netzwerk“; Adresse eingeben.
- RAID 5 und 6 gelten bei btrfs als weniger ausgereift (Schreiblücke bei Stromausfall): nur mit Sicherung und am besten mit USV. Bei Dreifach-Spiegel, RAID 10, 5 und 6 lässt sich später noch keine Platte hinzufügen, Ersetzen geht.
- Pool, SFTP, NFS und WebDAV sind bisher nur mit Testprogrammen geprüft, nicht auf echter Hardware. 4K ist nur in Chromium gesehen, nicht in Safari.

## 🧭 Fahrplan

Geplant, noch nicht enthalten – Änderungen sind möglich.

| Version | Inhalt |
|:---:|---|
| **0.29.0** ✅ | Zugang über Tailscale (Schalter, Status, Zertifikat mit Tailscale-Namen bei neuer Zertifizierungsstelle) |
| **0.30.0** ✅ | Eigener VPN-Zugang über WireGuard (Geräteprofile mit QR-Code, nur NAS-Zugriff) |
| **0.31.0** ✅ | WireGuard und Tailscale lassen sich per Knopf in der Oberfläche installieren |
| **0.32.0** ✅ | Fortschrittsbalken mit Prozent bei der Installation (WireGuard genau, Tailscale geschätzt) |
| **0.33.0** ✅ | Tailscale-Anmeldung per Knopf (Anmeldelink mit QR-Code, kein Terminal mehr nötig) |
| **0.33.1** ✅ | Korrektur: Tailscale-Dienst wird vor der Anmeldung gestartet |
| **0.33.2** ✅ | Korrektur: Anmeldung wartet, bis der Tailscale-Dienst bereit ist, mit Wiederholung |
| **0.34.0** ✅ | Tailscale-Karte erkennt fehlendes /dev/net/tun (Proxmox-LXC) und zeigt die Freigabe |
| **0.35.0** ✅ | Eigene Handy-Ansicht ohne Fenster (Leiste unten, „Mehr“-Bereich, umschaltbar) |
| **0.36.0** ✅ | Gültiges Zertifikat von Tailscale (Let's Encrypt) für die .ts.net-Adresse |
| **0.37.0** ✅ | Dateien kompakter (kleinere Zeilen, Knöpfe und Symbole) |
| **0.38.0** ✅ | Design-System: einheitliche Bausteine, Stylesheet neu geordnet, Desktop in gleichen Farbtönen |
| **0.39.0** ✅ | Optik: Hell / Dunkel / wie System, fünf Akzentfarben (Startmenü → Optik, auch in der Handy-Ansicht), Kontrast ≥ 4,5:1, deutlicherer Fokusrahmen, „reduzierte Bewegung“ |
| **0.40.0** ✅ | Ruhigere Meldungen: Status-Punkte mit Wort (Tailscale, WireGuard, Dateiprüfung, Speicher), Hinweis-Streifen in der Übersicht, Meldungs-Center an der Glocke mit „Warum?“, Lösungsknopf, „Erledigt“ und „Später“ |
| **0.41.0** ✅ | Übersicht mit Widgets: „Anpassen“ zum Verschieben, Breite ändern, Entfernen und Hinzufügen; neue Widgets „Freier Speicher“ und „Schnellzugriff“; Layout pro Konto |
| **0.42.0** ✅ | Dateien: Schnellzugriff (Favoriten + zuletzt geöffnet), Werkzeugleiste mit Symbolen bei schmalen Fenstern, ein-/ausblendbare Vorschau-Leiste, leerer Ordner mit Knopf, Ablegen mit Zähler |
| **0.43.0** ✅ | Feinschliff: sanftes Öffnen/Schließen der Fenster, Platzhalter beim Laden, Anmeldeseite (Passwort anzeigen, Feststelltaste), Handy: Ziehen zum Aktualisieren, Home-Bildschirm-App (Manifest, Symbole) |
| **0.43.1** ✅ | Handy: Übersicht mit angepasstem Layout war breiter als der Bildschirm (Leiste unten abgeschnitten) – behoben |
| **0.45.0** ✅ | Optik: Stil „Strom & Wärme“ (Türkis, runde Fenster, Roboto) mit 16 Illustrationen für die Bereiche, wählbar im Optik-Menü |
| **0.45.1** ✅ | Handy: Fotos-Kopfzeile in zwei Spalten, Segmente als ein Element; Auswahlleiste in Dateien über der Tab-Leiste, nichts mehr abgeschnitten. |
| **0.46.0** ✅ | Benutzerverwaltung: Suche, Filter, Mehrfachauswahl, Detailansicht je Benutzer (Profil, Ablaufdatum, Rechte je Ordner, Rechte kopieren, überall abmelden, Aktivität, letzte Anmeldung). iPad: Oberfläche standardmäßig kompakter (87,5 %), „Größe“ im Optik-Menü. |
| **0.47.0** ✅ | Benutzergruppen (Rechte pro Gruppe, höchstes Recht gilt), Speicherkontingent je Benutzer (Web und WebDAV), „Passwort beim nächsten Login ändern“. |
| **0.48.0** ✅ | Installer Stufe 1: Karte für den Raspberry Pi mit Assistent (`image/assistent.html`) und Optionen für WLAN, Name, Zeitzone; lädt immer die neueste signierte Version von GitHub (Karte und Proxmox-VM), Rückfall auf das mitgelieferte Paket. |
| **0.49.0** ✅ | Installer Stufe 2: Flasher-Programm (`flasher/`) für Mac, Windows und Linux – Assistent im Browser wählt ein sicheres wechselbares Medium (mit Kennung-Bestätigung), lädt Raspberry Pi OS, schreibt und prüft es und bereitet die Karte vor (WLAN, Name, neueste Version von GitHub). |
| **0.50.0** ✅ | Installer Stufe 3: x86-Installer-Stick für PC und Mini-PC (`image/stick-bauen.sh`, `stick.py`, `preseed.cfg`) – Debian-Installer mit MastiffOS; Laufwerk und Benutzer fragt der Installer selbst. Der Flasher schreibt die ISO (GitHub-Release oder lokale Datei) auf einen Stick. |
| **0.51.0** ✅ | Installer Stufe 4: Installer-Stick direkt aus dem NAS (USB-Seite → „Installer-Stick erzeugen“, nur Administratoren). Das NAS lädt die Installer-ISO von GitHub (SHA-256 geprüft), ein root-Dienst (`basalt-stick`) schreibt sie auf einen ganzen USB-Stick und liest sie zur Kontrolle zurück. |
| **0.52.0** ✅ | Installer-Stick signiert: `veroeffentlichen.py bauen --installer ORDNER` legt ISO und `installer.json` (+ `.sig`) dem Release bei; die Stick-Funktion im NAS prüft die Unterschrift mit dem Update-Schlüssel vor dem Schreiben. |
| **0.52.1** ✅ | Öffentlicher Update-Schlüssel (`image/update.pub`) eingecheckt: Pi-Karten, Proxmox-VMs und Installer-Stick prüfen jetzt die Signatur von GitHub. |
| **0.52.2** ✅ | Installer-Stick-Karte überarbeitet (Feldformat, nur wählbare Sticks, Hinweis bei fehlendem Stick, „Neu suchen“ meldet sich). |
| **0.53.0** ✅ | Sponsor-Link: „♥ MastiffOS unterstützen“ in den Einstellungen und auf der Anmeldeseite, `.github/FUNDING.yml`, README-Hinweis. |
| **0.44.0** ✅ | Optik: Icon-Stile „Kräftig“ und „Voll, farbig“ (ohne Farbkästchen) im Optik-Menü wählbar |
| **0.43.2** ✅ | iPhone: Eingabefelder mind. 16 px, damit Safari beim Anmelden nicht die ganze Seite vergrößert (rechts abgeschnitten) |
| **0.28.0** ✅ | RAID-Betriebsarten im Pool: Dreifach-Spiegel, RAID 10, RAID 5, RAID 6 |
| **0.27.0** ✅ | Dokumentation: Signierschlüssel sichern und ersetzen |
| **0.26.0** ✅ | Dokumentation: Funktionsliste und Anleitungen für WebDAV, SFTP, NFS und 4K |
| **0.25.0** ✅ | Ereignis-Stream: Meldungen kommen sofort per Server-Sent Events |
| **0.24.0** ✅ | Größe der Oberfläche im Meldungsfenster wählbar (Auto, 100–200 %) |
| **0.23.0** ✅ | 4K-Anpassung: Oberfläche skaliert automatisch (rem-Größen, Faktor 1,25 ab 2400 / 2 ab 3400 Pixel Breite) |
| **0.22.0** ✅ | Pool: alte Kopie nach dem Verschieben löschen (mit Vergleich vorab) |
| **0.21.0** ✅ | Pool: laufenden Austausch / Spiegelaufbau abbrechen |
| **0.20.0** ✅ | NFS-Export je Freigabe (nur eingetragene IPs, standardmäßig lesend) |
| **0.19.0** ✅ | SFTP: eigener abgeschotteter sshd, nur Schlüssel, Käfig pro Benutzer mit eingehängten Freigaben |
| **0.18.0** ✅ | WebDAV (/dav/, HTTPS, Basic-Anmeldung, gleiche Rechte wie die Weboberfläche) |
| **0.17.0** ✅ | Speichergrenze je Freigabe (Weboberfläche erzwingt, Samba zeigt an) |
| **0.16.0** ✅ | Vorhandene Daten beim Einrichten auf den Pool kopieren (rsync, Dienste kurz angehalten) |
| **0.15.0** ✅ | Pool: Laufwerk hinzufügen (auch als Spiegel) und ersetzen |
| **0.14.0** ✅ | Zeitmaschine für den Mac (Samba fruit, Bonjour über avahi) |
| **0.13.1** ✅ | Ziehen von Desktop-Symbolen am Mac (Safari/Chrome) repariert |
| **0.13.0** ✅ | Serverseitige Vorschaubilder für Dateien (Zwischenspeicher, Rechteprüfung) |
| **0.12.3** ✅ | Desktop-Symbole per Rechtsklick oder langem Drücken entfernen |
| **0.12.2** ✅ | Desktop-Symbole verschiebbar, Apps aus dem Startmenü auf den Desktop ziehen |
| **0.12.1** ✅ | Desktop überarbeitet: Leiste oben, neues Startmenü, Übersicht ohne Überlappung |
| **0.12.0** ✅ | Proxmox-VM und Raspberry-Pi-Karte mit einem Skript vorbereiten (Ersteinrichtung beim ersten Start) |
| **0.11.0** ✅ | Desktop-Oberfläche (Windows-10-Stil) mit Fenstern, Taskleiste, Startmenü und Ultra-HD-Optik |
| **0.10.0** ✅ | Speicher-Pool (btrfs, Einzelplatte oder Spiegel) einrichten und prüfen |
| **0.9.0** ✅ | Einrichtungsassistent, Rechnername und Zeitzone (weiter: Image, Speicher-Manager, weitere Dienste) |
| **0.8.8** ✅ | Freigaben in Dateien, USB-Import, Fotos, Apps mit iCloud |
| **0.8** ✅ | Zeitreise, Plattenzustand, Gesundheitsring, Gerätekopplung (Grundlage für die iOS-App) |
| **0.8.x** | Speichergrenzen je Benutzer, btrfs-Spiegel |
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

## ♥ Unterstützen

MastiffOS ist ein privates Projekt. Wenn es dir gefällt: [GitHub Sponsors](https://github.com/sponsors/Maddog3010). Danke!

## Lizenz

Es ist noch keine Lizenz festgelegt.
