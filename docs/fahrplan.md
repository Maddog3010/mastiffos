# Versionsverlauf und Fahrplan

## Veröffentlicht

| Version | Inhalt |
|:---:|---|
| **0.61.0** | Dokumente: Texterkennung per Klick installieren. Auf der Dokumente-Seite installiert das NAS poppler-utils, tesseract-ocr und tesseract-ocr-deu (mit Passwortbestätigung und Fortschrittsanzeige, über den bestehenden Paket-Installer). |
| **0.60.0** | Dokumente: Gegenstand und Garantie. Zu jedem Dokument ein Gegenstand (z. B. Wärmepumpe) und „Garantie bis“, aus dem Text erkannt („3 Jahre Garantie“, „Garantie bis …“); Suche über den Gegenstand; Erinnerung 30 Tage vor Garantieende. |
| **0.59.0** | Dokumente: Aufbewahrungsfristen. Vorschlag je Art in Jahren (änderbar, leer = unbegrenzt), „Aufbewahren bis“ im Dokument, Filter „Abgelaufen“. Nichts wird automatisch gelöscht. |
| **0.58.0** | Dokumente: Export für den Steuerberater. ZIP mit allen Dokumenten (nach Art sortiert) und Übersicht.csv (Datum, Aussteller, Art, Betrag, Frist, bezahlt, Summe), wahlweise nach Jahr und Art gefiltert; öffnet sich direkt in Excel. |
| **0.57.0** | Dokumente: mehrseitige Dokumente. Seiten im Eingang in der gewünschten Reihenfolge anhaken und zu einer PDF zusammenfügen (Bilder und PDFs gemischt; braucht Pillow und poppler-utils/pdfunite). |
| **0.56.0** | Dokumente: Fristen-Erinnerung. Unbezahlte Dokumente mit Frist (3 Tage vorher, heute, überfällig) lösen eine Meldung aus (mit Mail, höchstens alle 12–24 Stunden), „bezahlt“ beendet sie; Hinweis auf der Dokumente-Seite. |
| **0.55.0** | Dokumente: digitale Ablage für Rechnungen, Verträge, Garantien u. a. Eingang (Upload, Foto, Scanner-Ordner), Texterkennung (optional: poppler-utils, tesseract-ocr, tesseract-ocr-deu), Erkennung von Aussteller/Art/Datum/Betrag/Frist, Dateiname JJJJ-MM-TT_Aussteller_Art, Dubletten-Warnung, lernende Aussteller, Suche und Filter. |
| **0.54.0** | Start-Animation nach der Anmeldung; Laufwerke verwalten: jede Platte außer Systemplatte und Pool formatieren (ext4/btrfs), dauerhaft einbinden (Ordner unter Dateien → Laufwerke) und aushängen. |
| **0.53.1** ✅ | README neu gefasst, Handbuch und Versionsverlauf in `docs/`. |
| **0.53.0** ✅ | Sponsor-Link: „♥ MastiffOS unterstützen“ in den Einstellungen und auf der Anmeldeseite, `.github/FUNDING.yml`, README-Hinweis. |
| **0.52.2** ✅ | Installer-Stick-Karte überarbeitet (Feldformat, nur wählbare Sticks, Hinweis bei fehlendem Stick, „Neu suchen“ meldet sich). |
| **0.52.1** ✅ | Öffentlicher Update-Schlüssel (`image/update.pub`) eingecheckt: Pi-Karten, Proxmox-VMs und Installer-Stick prüfen jetzt die Signatur von GitHub. |
| **0.52.0** ✅ | Installer-Stick signiert: `veroeffentlichen.py bauen --installer ORDNER` legt ISO und `installer.json` (+ `.sig`) dem Release bei; die Stick-Funktion im NAS prüft die Unterschrift mit dem Update-Schlüssel vor dem Schreiben. |
| **0.51.0** ✅ | Installer Stufe 4: Installer-Stick direkt aus dem NAS (USB-Seite → „Installer-Stick erzeugen“, nur Administratoren). Das NAS lädt die Installer-ISO von GitHub (SHA-256 geprüft), ein root-Dienst (`basalt-stick`) schreibt sie auf einen ganzen USB-Stick und liest sie zur Kontrolle zurück. |
| **0.50.0** ✅ | Installer Stufe 3: x86-Installer-Stick für PC und Mini-PC (`image/stick-bauen.sh`, `stick.py`, `preseed.cfg`) – Debian-Installer mit MastiffOS; Laufwerk und Benutzer fragt der Installer selbst. Der Flasher schreibt die ISO (GitHub-Release oder lokale Datei) auf einen Stick. |
| **0.49.0** ✅ | Installer Stufe 2: Flasher-Programm (`flasher/`) für Mac, Windows und Linux – Assistent im Browser wählt ein sicheres wechselbares Medium (mit Kennung-Bestätigung), lädt Raspberry Pi OS, schreibt und prüft es und bereitet die Karte vor (WLAN, Name, neueste Version von GitHub). |
| **0.48.0** ✅ | Installer Stufe 1: Karte für den Raspberry Pi mit Assistent (`image/assistent.html`) und Optionen für WLAN, Name, Zeitzone; lädt immer die neueste signierte Version von GitHub (Karte und Proxmox-VM), Rückfall auf das mitgelieferte Paket. |
| **0.47.0** ✅ | Benutzergruppen (Rechte pro Gruppe, höchstes Recht gilt), Speicherkontingent je Benutzer (Web und WebDAV), „Passwort beim nächsten Login ändern“. |
| **0.46.0** ✅ | Benutzerverwaltung: Suche, Filter, Mehrfachauswahl, Detailansicht je Benutzer (Profil, Ablaufdatum, Rechte je Ordner, Rechte kopieren, überall abmelden, Aktivität, letzte Anmeldung). iPad: Oberfläche standardmäßig kompakter (87,5 %), „Größe“ im Optik-Menü. |
| **0.45.1** ✅ | Handy: Fotos-Kopfzeile in zwei Spalten, Segmente als ein Element; Auswahlleiste in Dateien über der Tab-Leiste, nichts mehr abgeschnitten. |
| **0.45.0** ✅ | Optik: Stil „Strom & Wärme“ (Türkis, runde Fenster, Roboto) mit 16 Illustrationen für die Bereiche, wählbar im Optik-Menü |
| **0.44.0** ✅ | Optik: Icon-Stile „Kräftig“ und „Voll, farbig“ (ohne Farbkästchen) im Optik-Menü wählbar |
| **0.43.2** ✅ | iPhone: Eingabefelder mind. 16 px, damit Safari beim Anmelden nicht die ganze Seite vergrößert (rechts abgeschnitten) |
| **0.43.1** ✅ | Handy: Übersicht mit angepasstem Layout war breiter als der Bildschirm (Leiste unten abgeschnitten) – behoben |
| **0.43.0** ✅ | Feinschliff: sanftes Öffnen/Schließen der Fenster, Platzhalter beim Laden, Anmeldeseite (Passwort anzeigen, Feststelltaste), Handy: Ziehen zum Aktualisieren, Home-Bildschirm-App (Manifest, Symbole) |
| **0.42.0** ✅ | Dateien: Schnellzugriff (Favoriten + zuletzt geöffnet), Werkzeugleiste mit Symbolen bei schmalen Fenstern, ein-/ausblendbare Vorschau-Leiste, leerer Ordner mit Knopf, Ablegen mit Zähler |
| **0.41.0** ✅ | Übersicht mit Widgets: „Anpassen“ zum Verschieben, Breite ändern, Entfernen und Hinzufügen; neue Widgets „Freier Speicher“ und „Schnellzugriff“; Layout pro Konto |
| **0.40.0** ✅ | Ruhigere Meldungen: Status-Punkte mit Wort (Tailscale, WireGuard, Dateiprüfung, Speicher), Hinweis-Streifen in der Übersicht, Meldungs-Center an der Glocke mit „Warum?“, Lösungsknopf, „Erledigt“ und „Später“ |
| **0.39.0** ✅ | Optik: Hell / Dunkel / wie System, fünf Akzentfarben (Startmenü → Optik, auch in der Handy-Ansicht), Kontrast ≥ 4,5:1, deutlicherer Fokusrahmen, „reduzierte Bewegung“ |
| **0.38.0** ✅ | Design-System: einheitliche Bausteine, Stylesheet neu geordnet, Desktop in gleichen Farbtönen |
| **0.37.0** ✅ | Dateien kompakter (kleinere Zeilen, Knöpfe und Symbole) |
| **0.36.0** ✅ | Gültiges Zertifikat von Tailscale (Let's Encrypt) für die .ts.net-Adresse |
| **0.35.0** ✅ | Eigene Handy-Ansicht ohne Fenster (Leiste unten, „Mehr“-Bereich, umschaltbar) |
| **0.34.0** ✅ | Tailscale-Karte erkennt fehlendes /dev/net/tun (Proxmox-LXC) und zeigt die Freigabe |
| **0.33.2** ✅ | Korrektur: Anmeldung wartet, bis der Tailscale-Dienst bereit ist, mit Wiederholung |
| **0.33.1** ✅ | Korrektur: Tailscale-Dienst wird vor der Anmeldung gestartet |
| **0.33.0** ✅ | Tailscale-Anmeldung per Knopf (Anmeldelink mit QR-Code, kein Terminal mehr nötig) |
| **0.32.0** ✅ | Fortschrittsbalken mit Prozent bei der Installation (WireGuard genau, Tailscale geschätzt) |
| **0.31.0** ✅ | WireGuard und Tailscale lassen sich per Knopf in der Oberfläche installieren |
| **0.30.0** ✅ | Eigener VPN-Zugang über WireGuard (Geräteprofile mit QR-Code, nur NAS-Zugriff) |
| **0.29.0** ✅ | Zugang über Tailscale (Schalter, Status, Zertifikat mit Tailscale-Namen bei neuer Zertifizierungsstelle) |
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

## Geplant

Noch nicht enthalten, Änderungen sind möglich.

| Version | Inhalt |
|:---:|---|
| **0.8.x** | Speichergrenzen je Benutzer, btrfs-Spiegel |
| **0.9** | Versprechen je Ordner, mit Nachweisen, die ablaufen |
| **0.10** | Rettungslaufwerk, Rettungskarte, Schutz vor Erpressungstrojanern |
| **0.11** | Simulator, Rettung üben, Nachweisprotokoll |
| **1.0** | Einrichtungsassistent, Dokumentation, Abnahme auf echter Hardware |
