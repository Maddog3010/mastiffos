# MastiffOS Handbuch

Ausführliche Anleitungen. Die Kurzfassung steht in der [README](../README.md); Installer und Images in [image.md](image.md).

## Anleitungen

<details>
<summary><b>👥 Benutzer, Rechte und Passwörter</b></summary>

<br>

- **Hauptadministrator** `basalt`: Er lässt sich nicht löschen oder sperren; sein
  Passwort ändert nur er selbst (oder `basalt-passwort`).
- **Administratoren** sehen und ändern alles.
- **Gruppen** (Benutzer → Gruppen) bekommen Rechte je Freigabe; für jeden Benutzer gilt das höchste Recht aus eigenem Recht und Gruppen.
- **Speicherkontingent** je Benutzer in GB (Weboberfläche und WebDAV), **„Passwort beim nächsten Login ändern“** und Ablaufdatum je Konto.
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


## Sicherheit und Betrieb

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


## Grenzen dieser Version

- USB, Fotos und iCloud sind nur für Administratoren. Ein Proxmox-Container sieht USB-Datenträger erst, wenn der Host sie durchreicht. Der Stick wird nur lesend eingebunden; Regeln für automatischen Import gibt es noch nicht.
- iCloud braucht das Zusatzprogramm `icloudpd` (unter Apps per Knopf installierbar, braucht Internet). Es nimmt das normale Apple-ID-Passwort plus Code, keine app-spezifischen Passwörter. Das Passwort wird nicht gespeichert, die Sitzung hält etwa zwei Monate. Konten mit „Erweitertem Datenschutz“ gehen nicht. Der Ablauf ist mit einem Testprogramm geprüft, nicht gegen echtes iCloud.
- Vorschaubilder gibt es nur mit `python3-pil`; ohne das werden Originale geladen, HEIC und RAW zeigen ein Symbol.

- Nur für das Heimnetz. Die Oberfläche ist verschlüsselt, aber nicht für den Zugriff aus dem Internet gedacht.
- Das Zertifikat ist selbst ausgestellt: Ohne einmalige Installation warnt der Browser. Die Netzwerkfreigaben
  (Samba) laufen wie bisher.
- Zugriffe von öffentlichen Adressen werden abgewiesen. Adressen aus dem Tailscale-Netz nur, wenn du den Zugang unter **Einstellungen → Zugang über Tailscale** einschaltest.
- Zeitreise ist ein Schnappschuss auf demselben Laufwerk: Sie schützt vor Löschen und Überschreiben, nicht vor einem Plattendefekt. Noch keine Versprechen je Ordner oder Spiegelung. Dafür sind btrfs
  und eigene Laufwerke nötig (unter Proxmox voraussichtlich eine VM).
- Keine Rechte für Unterordner. Gruppen und Speicherkontingente je Benutzer gibt es (Kontingent nur in Weboberfläche und WebDAV, bei Samba nicht durchgesetzt); Speichergrenzen je Freigabe wie bisher (bei Samba nur Anzeige). Der Plattenzustand braucht `smartmontools` und echte Hardware (nicht im Container).
- Netzwerkordner erscheinen nicht von selbst unter „Netzwerk“; Adresse eingeben.
- RAID 5 und 6 gelten bei btrfs als weniger ausgereift (Schreiblücke bei Stromausfall): nur mit Sicherung und am besten mit USV. Bei Dreifach-Spiegel, RAID 10, 5 und 6 lässt sich später noch keine Platte hinzufügen, Ersetzen geht.
- Pool, SFTP, NFS und WebDAV sind bisher nur mit Testprogrammen geprüft, nicht auf echter Hardware. 4K ist nur in Chromium gesehen, nicht in Safari.

