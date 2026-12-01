"""Gesundheitsring: eine Note von 0 bis 100 für das ganze NAS, mit Begründung.

``bewerten`` bekommt nur einfache Tatsachen (``facts``) und rechnet. Das Sammeln der Tatsachen
steht in ``server.App.health``. Jede Prüfung nennt, was los ist, was zu tun ist und wohin man klickt.
Prüfungen, die auf diesem Gerät nicht möglich sind (zum Beispiel SMART im Container), zählen als
erfüllt und sind als „Hinweis“ gekennzeichnet. So wird niemand für etwas bestraft, das er nicht ändern kann.
"""
import time

LEVELS = ((85, "sehr_gut", "Sehr gut aufgestellt"), (70, "gut", "Gut aufgestellt"),
          (50, "mittel", "Verbesserung möglich"), (0, "schlecht", "Handlungsbedarf"))
AREAS = (("daten", "Daten"), ("zugang", "Zugang"), ("system", "System"), ("warnung", "Frühwarnung"))


def _check(area, ident, level, title, text, points, maximum, target=None):
    return {"bereich": area, "id": ident, "stufe": level, "titel": title, "text": text,
            "punkte": points, "max": maximum, "ziel": target}


def checks(facts, now=None):
    now = now if now is not None else time.time()
    out = []

    # ---- Daten (35) ----
    disks = facts.get("platten") or {}
    if facts.get("container") or not disks.get("vorhanden"):
        out.append(_check("daten", "platten", "info", "Plattenzustand",
                          "Auf diesem Gerät lässt sich der Zustand der Platten nicht prüfen "
                          "(Container oder noch keine Messung).", 12, 12, "speicher"))
    elif not disks.get("smartctl"):
        out.append(_check("daten", "platten", "warn", "Platten werden nicht überwacht",
                          "Das Programm „smartmontools“ fehlt. Installiere es mit: apt install smartmontools.",
                          6, 12, "speicher"))
    elif not disks.get("platten"):
        out.append(_check("daten", "platten", "warn", "Plattenzustand", "Keine Platte gefunden oder noch keine Messung.",
                          6, 12, "speicher"))
    else:
        worst = disks.get("schlechteste")
        if disks.get("veraltet"):
            out.append(_check("daten", "platten", "warn", "Plattenzustand",
                              "Die letzte Messung ist alt. Prüfe, ob der Zeitgeber „basalt-platten“ läuft.", 6, 12, "speicher"))
        elif worst == "kritisch":
            out.append(_check("daten", "platten", "fehler", "Platte in schlechtem Zustand",
                              "Mindestens eine Platte meldet ernste Probleme. Sichere jetzt deine Daten.", 0, 12, "speicher"))
        elif worst == "beobachten":
            out.append(_check("daten", "platten", "warn", "Platte beobachten",
                              "Eine Platte hat Auffälligkeiten. Sieh dir die Hinweise an.", 6, 12, "speicher"))
        else:
            out.append(_check("daten", "platten", "ok", "Platten gesund", "Alle Platten sind unauffällig.", 12, 12, "speicher"))

    if facts.get("pool") in ("eingeschraenkt", "auffaellig"):
        out = [c for c in out if c["id"] != "platten"]
        out.append(_check("daten", "platten", "fehler", "Speicher-Pool eingeschränkt",
                          "Ein Laufwerk fehlt oder der Pool meldet Fehler. Sieh auf der Seite Speicher nach.", 0, 12, "speicher"))

    zeit = facts.get("zeitreise") or {}
    settings = zeit.get("einstellungen") or {}
    if not settings.get("aktiv"):
        out.append(_check("daten", "zeitreise", "warn", "Zeitreise ist aus",
                          "Ohne Schnappschüsse sind gelöschte oder verschlüsselte Dateien nicht zurückholbar.",
                          0, 12, "zeitreise"))
    elif zeit.get("veraltet"):
        out.append(_check("daten", "zeitreise", "warn", "Zeitreise läuft nicht",
                          "Seit Stunden gab es keinen Lauf. Prüfe den Zeitgeber „basalt-zeitreise“.", 4, 12, "zeitreise"))
    elif any(s.get("ergebnis") == "fehler" for s in zeit.get("freigaben", []) if s.get("an")):
        out.append(_check("daten", "zeitreise", "warn", "Zeitreise mit Fehler",
                          "Für eine Freigabe konnte kein Schnappschuss angelegt werden (meist zu wenig Platz).",
                          4, 12, "zeitreise"))
    else:
        out.append(_check("daten", "zeitreise", "ok", "Zeitreise läuft",
                          "Schnappschüsse werden regelmäßig angelegt.", 12, 12, "zeitreise"))

    check = facts.get("pruefung") or {}
    state = check.get("zustand")
    if state == "gebrochen":
        out.append(_check("daten", "pruefung", "fehler", "Dateiprüfung hat Schäden gefunden",
                          "Dateien wurden verändert oder sind nicht lesbar. Sieh dir die Funde an.", 0, 6, "pruefung"))
    elif state == "bewiesen":
        out.append(_check("daten", "pruefung", "ok", "Dateien geprüft", "Die letzte Prüfung fand nichts Auffälliges.", 6, 6, "pruefung"))
    elif state in ("offen", None):
        out.append(_check("daten", "pruefung", "warn", "Dateiprüfung noch nicht gelaufen",
                          "Starte eine Prüfung, damit Schäden an Dateien auffallen.", 3, 6, "pruefung"))
    else:
        out.append(_check("daten", "pruefung", "warn", "Dateiprüfung ist nicht aktuell",
                          "Die Prüfung ist unvollständig oder abgelaufen.", 3, 6, "pruefung"))

    percent = facts.get("belegt_prozent")
    forecast = facts.get("prognose") or {}
    if percent is None:
        out.append(_check("daten", "speicher", "warn", "Speicher unbekannt", "Das Datenlaufwerk ist nicht verfügbar.", 0, 5, "speicher"))
    elif percent >= 95:
        out.append(_check("daten", "speicher", "fehler", "Speicher fast voll", "Nur noch %d %% sind frei." % (100 - percent), 0, 5, "speicher"))
    elif percent >= 85 or (forecast.get("zustand") == "ok" and forecast.get("tage") is not None and forecast["tage"] < 28):
        text = "Der Speicher ist zu %d %% belegt." % percent
        if forecast.get("zustand") == "ok" and forecast.get("tage") is not None and forecast["tage"] < 28:
            text += " Bei diesem Tempo ist er in etwa %d Tagen voll." % forecast["tage"]
        out.append(_check("daten", "speicher", "warn", "Speicher wird knapp", text, 2, 5, "speicher"))
    else:
        out.append(_check("daten", "speicher", "ok", "Genug Speicher", "Noch %d %% frei." % (100 - percent), 5, 5, "speicher"))

    # ---- Zugang (30) ----
    if facts.get("https"):
        out.append(_check("zugang", "https", "ok", "Verschlüsselte Oberfläche", "Die Verbindung ist verschlüsselt (HTTPS).", 18, 18, "einstellungen"))
    else:
        out.append(_check("zugang", "https", "fehler", "Oberfläche unverschlüsselt",
                          "Ohne Zertifikat läuft MastiffOS unverschlüsselt. Passwörter wären mitlesbar.", 0, 18, "einstellungen"))
    expiry = facts.get("zertifikat_ablauf")
    if expiry is None:
        out.append(_check("zugang", "zertifikat", "warn", "Zertifikat unbekannt", "Das Zertifikat konnte nicht gelesen werden.", 3, 6, "einstellungen"))
    elif expiry < now:
        out.append(_check("zugang", "zertifikat", "fehler", "Zertifikat abgelaufen", "Das Zertifikat ist abgelaufen.", 0, 6, "einstellungen"))
    elif expiry - now < 30 * 86400:
        out.append(_check("zugang", "zertifikat", "warn", "Zertifikat läuft bald ab", "Es läuft in weniger als 30 Tagen ab.", 3, 6, "einstellungen"))
    else:
        out.append(_check("zugang", "zertifikat", "ok", "Zertifikat gültig", "Es erneuert sich automatisch.", 6, 6, "einstellungen"))
    unused = facts.get("ungenutzte_geraete", 0)
    if unused:
        out.append(_check("zugang", "geraete", "warn", "Ungenutzte gekoppelte Geräte",
                          "%d gekoppelte%s Gerät%s hat sich seit 90 Tagen nicht gemeldet. Entferne, was du nicht mehr brauchst."
                          % (unused, "s" if unused == 1 else "", "" if unused == 1 else "e"), 3, 6, "einstellungen"))
    else:
        out.append(_check("zugang", "geraete", "ok", "Gekoppelte Geräte in Ordnung", "Keine verwaisten Geräte.", 6, 6, "einstellungen"))

    # ---- System (20) ----
    if facts.get("neue_version"):
        out.append(_check("system", "update", "warn", "Update verfügbar",
                          "Version %s ist da. Installiere sie unter Einstellungen." % facts["neue_version"], 4, 10, "einstellungen"))
    else:
        out.append(_check("system", "update", "ok", "System aktuell", "Es ist keine neuere Version bekannt.", 10, 10, "einstellungen"))
    power, temp = facts.get("strom") or {}, facts.get("temperatur")
    if power.get("unterspannung_jetzt") or power.get("unterspannung_frueher"):
        out.append(_check("system", "hardware", "warn", "Netzteil zu schwach",
                          "Der Raspberry Pi meldet Unterspannung. Nutze ein besseres Netzteil.", 0, 5, None))
    elif isinstance(temp, (int, float)) and temp >= 80:
        out.append(_check("system", "hardware", "warn", "Gerät zu heiß", "Das Gerät ist mit %d °C sehr heiß." % temp, 0, 5, None))
    else:
        out.append(_check("system", "hardware", "ok", "Hardware unauffällig", "Keine Unterspannung, Temperatur in Ordnung.", 5, 5, None))
    if facts.get("auto_suche"):
        out.append(_check("system", "suche", "ok", "Tägliche Update-Suche", "MastiffOS sucht täglich nach neuen Versionen.", 5, 5, "einstellungen"))
    else:
        out.append(_check("system", "suche", "warn", "Update-Suche aus", "Du erfährst nicht automatisch von neuen Versionen.", 2, 5, "einstellungen"))

    # ---- Frühwarnung (15) ----
    if facts.get("mail"):
        out.append(_check("warnung", "mail", "ok", "E-Mail-Meldungen an", "Probleme erreichen dich per E-Mail.", 10, 10, "einstellungen"))
    else:
        out.append(_check("warnung", "mail", "warn", "E-Mail-Meldungen aus",
                          "Du erfährst von Problemen nur, wenn du hinsiehst.", 0, 10, "einstellungen"))
    errors = facts.get("fehler_24h", 0)
    if errors:
        out.append(_check("warnung", "fehler", "warn", "Fehler im Protokoll",
                          "In den letzten 24 Stunden gab es %d Fehlermeldung%s." % (errors, "" if errors == 1 else "en"),
                          0, 5, "protokoll"))
    else:
        out.append(_check("warnung", "fehler", "ok", "Protokoll ruhig", "Keine Fehler in den letzten 24 Stunden.", 5, 5, "protokoll"))
    return out


def bewerten(facts, now=None):
    items = checks(facts, now)
    total = sum(c["punkte"] for c in items)
    maximum = sum(c["max"] for c in items)
    score = round(total * 100 / maximum) if maximum else 0
    key, text = next((k, t) for limit, k, t in LEVELS if score >= limit)
    areas = []
    for ident, name in AREAS:
        mine = [c for c in items if c["bereich"] == ident]
        areas.append({"id": ident, "name": name, "max": sum(c["max"] for c in mine),
                      "erreicht": sum(c["punkte"] for c in mine), "pruefungen": mine})
    order = {"fehler": 0, "warn": 1, "info": 2, "ok": 3}
    open_items = sorted((c for c in items if c["stufe"] in ("fehler", "warn")), key=lambda c: (order[c["stufe"]], -(c["max"] - c["punkte"])))
    return {"punkte": score, "stufe": key, "text": text, "bereiche": areas,
            "offen": [c for c in open_items], "anzahl_offen": len(open_items)}
