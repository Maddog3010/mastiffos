/* Hinweise (0.40): Aus dem Systemzustand wird eine Liste von Hinweisen. Übersicht und Glocke zeigen dieselbe Liste.
   Jeder Hinweis: id, stufe ("kritisch" braucht sofort Handlung, "wichtig", "hinweis"), titel, warum (Erklärung nach Klick auf „Warum?“),
   aktion { text, href } (führt direkt zur Lösung). Kritische Hinweise lassen sich nicht ausblenden.
   „Erledigt“ und „Später erinnern“ (24 Stunden) werden pro Benutzer im Browser gemerkt. */
(() => {
  "use strict";
  const LATER = 24 * 3600;
  function list(s, now) {
    now = now || Date.now() / 1000;
    const out = [], add = (id, stufe, titel, warum, aktion) => out.push({ id, stufe, titel, warum: warum || "", aktion: aktion || null });
    if (!s) return out;
    if (s.datentraeger_da === false) add("datentraeger", "kritisch", "Datenträger nicht verfügbar", "Der Datenträger mit deinen Dateien ist nicht verfügbar. Bitte Laufwerk und Kabel prüfen.", { text: "Speicher ansehen", href: "#speicher" });
    if (s.strom && s.strom.unterspannung_jetzt) add("unterspannung", "kritisch", "Unterspannung", "Das Netzteil liefert gerade zu wenig Strom. Daten sind gefährdet.", null);
    else if (s.strom && s.strom.unterspannung_frueher) add("unterspannung-frueher", "wichtig", "Unterspannung seit dem letzten Start", "Seit dem letzten Start gab es Unterspannung. Bitte Netzteil prüfen.", null);
    if (s.verschluesselt === false) add("unverschluesselt", "wichtig", "Verbindung nicht verschlüsselt",
      s.https ? "Diese Verbindung ist nicht verschlüsselt. Bitte https://" + (typeof location !== "undefined" ? location.hostname : "") + ":" + s.https_port + " verwenden."
        : "Die Oberfläche läuft ohne Verschlüsselung, Passwörter sind im Heimnetz mitlesbar. Zertifikate fehlen: Unter Einstellungen steht, wie du das behebst.", { text: "Zu den Einstellungen", href: "#einstellungen" });
    if (s.freigaben && s.freigaben.fehler) add("freigaben-fehler", "wichtig", "Freigaben nicht aktiv", s.freigaben.fehler, { text: "Zu den Einstellungen", href: "#einstellungen" });
    if (s.freigaben && s.freigaben.netz_papierkorb === false) add("netz-papierkorb", "hinweis", "Netzwerk-Papierkorb fehlt", "Über das Netzwerk Gelöschtes ist sofort weg: Das Samba-Modul „recycle“ fehlt auf diesem System.", null);
    if (s.pruefung && s.pruefung.funde) add("pruefung", "wichtig", "Dateiprüfung hat Auffälligkeiten", "Die Dateiprüfung hat " + s.pruefung.funde + " Auffälligkeit(en) gefunden. Sieh nach, ob Dateien beschädigt sind.", { text: "Ansehen", href: "#pruefung" });
    if (s.update && s.update.zustand === "fehler" && now - s.update.zeit < 86400) add("update-fehler", "wichtig", "Update fehlgeschlagen", "Update: " + s.update.meldung, { text: "Zu den Einstellungen", href: "#einstellungen" });
    if (s.neue_version) add("neue-version-" + s.neue_version, "hinweis", "MastiffOS " + s.neue_version + " ist verfügbar", "Eine neue Version kann in den Einstellungen installiert werden.", { text: "Aktualisieren", href: "#einstellungen" });
    if (s.datentraeger && s.datentraeger.eigenes === false) add("systemlaufwerk", "hinweis", "Daten liegen auf dem Systemlaufwerk",
      s.geraet && s.geraet.art === "pi" ? "Deine Daten liegen auf der SD-Karte. Für wichtige Dateien bitte ein USB-Laufwerk verwenden." : "Deine Daten liegen auf dem Systemlaufwerk, nicht auf einem eigenen Datenlaufwerk.", { text: "Speicher ansehen", href: "#speicher" });
    return out;
  }
  const key = user => "basalt-hinweise-" + (user || "");
  function state(user) { try { const v = JSON.parse(localStorage.getItem(key(user)) || "{}"); return v && typeof v === "object" ? v : {}; } catch { return {}; } }
  function save(user, v) { try { localStorage.setItem(key(user), JSON.stringify(v)); } catch { /* egal */ } }
  // Kritische Hinweise bleiben immer sichtbar; andere verschwinden nach „Erledigt“ oder bis die Erinnerung fällig ist.
  function open(items, user, now) {
    now = now || Date.now() / 1000; const st = state(user);
    return items.filter(i => i.stufe === "kritisch" || !st[i.id] || (st[i.id] > 0 && st[i.id] <= now));
  }
  function done(id, user) { const st = state(user); st[id] = -1; save(user, st); }
  function later(id, user, now) { const st = state(user); st[id] = (now || Date.now() / 1000) + LATER; save(user, st); }
  function reset(user) { save(user, {}); }
  const api = { list, open, done, later, reset, state };
  if (typeof window !== "undefined") window.Hinweise = api;
  if (typeof module !== "undefined") module.exports = api;
})();
