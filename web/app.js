"use strict";
// Alle Inhalte werden als Text eingesetzt, nie als HTML.
const app = document.getElementById("app");
const ICONS = {
  home: "M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10",
  dokumente: "M7 3h7l4 4v14H7zM14 3v5h4M10 13h5M10 17h5",
  folder: "M3 6a2 2 0 0 1 2-2h4l2 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  share: "M18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 22a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM8.6 10.5l6.8-4M8.6 13.5l6.8 4",
  check: "M20 6L9 17l-5-5", alert: "M12 4l9 16H3zM12 10v4M12 17h.01",
  book: "M6 3h8l5 5v13H6zM14 3v5h5M9 13h7M9 17h7", search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  upload: "M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3", download: "M12 4v12M7 11l5 5 5-5M4 20h16",
  image: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15.5 9.5h.01", film: "M4 5h16v14H4zM10 9l5 3-5 3z",
  box: "M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9", plus: "M12 5v14M5 12h14",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14", user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.6-6 8-6s8 2 8 6", out: "M10 4H5v16h5M15 8l4 4-4 4M19 12H9"
};
// Eingebettet: Die Seite läuft als Fenster im Desktop (iframe). Dann gibt es keine eigene Kopfzeile.
const embedded = window.self !== window.top && new URLSearchParams(location.search).get("fenster") === "1";
document.documentElement.classList.toggle("embedded", embedded);
function applyPlain() { let on = false; try { on = localStorage.getItem("basalt-einfach") === "1"; } catch { /* egal */ } document.documentElement.classList.toggle("plain", on); }
applyPlain();
window.addEventListener("storage", applyPlain);
if (embedded) document.addEventListener("keydown", event => {
  if (event.ctrlKey && event.altKey && event.key) { event.preventDefault(); try { parent.postMessage({ basalt: "taste", key: event.key }, location.origin); } catch {} }
});
function notifyParent() { if (embedded) try { parent.postMessage({ basalt: "seite", hash: location.hash }, location.origin); } catch { /* egal */ } }
const PREVIEW = /\.(jpe?g|png|gif|webp)$/i;
let view = 0;          // erhöht sich bei jedem Seitenwechsel
let timer = null;
let hostname = "basalt";
let httpsActive = false;
let me = { name: "", rolle: "benutzer" };    // angemeldetes Konto; die Rechte prüft immer der Server
const isAdmin = () => me.rolle === "admin";
const ROLE = { admin: "Administrator", benutzer: "Benutzer" };
const RIGHT = { "": "kein Zugriff", lesen: "nur lesen", schreiben: "lesen und schreiben" };

function h(tag, props, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "value") node.value = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter(c => c !== null && c !== undefined && c !== false));
  return node;
}
// replaceChildren würde "null" als Text einsetzen, deshalb vorher aussortieren
function show(node, ...children) {
  node.replaceChildren(...children.flat(Infinity).filter(c => c !== null && c !== undefined && c !== false));
}
function icon(name, size = 20) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  for (const [k, v] of Object.entries({ class: "ic", width: size * (window.UI_SCALE || 1), height: size * (window.UI_SCALE || 1), viewBox: "0 0 24 24", "aria-hidden": "true" })) svg.setAttribute(k, v);
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}
ICONS.eye = "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z";
function logo() {
  return h("div", { class: "logo stacked" }, h("img", { src: "/logo.png", width: 176, height: 176, alt: "Logo Maddog3010" }),
    h("div", {}, h("b", {}, "Mastiff", h("span", {}, "OS")), h("small", {}, "NAS-System")));
}
const decimal = new Intl.NumberFormat("de-DE", { maximumFractionDigits: 1 });
function size(bytes) {
  if (bytes === null || bytes === undefined) return "–";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (bytes >= 1000 && i < units.length - 1) { bytes /= 1000; i++; }
  return decimal.format(bytes) + " " + units[i];
}
function when(seconds) {
  const date = new Date(seconds * 1000);
  const time = date.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  return date.toDateString() === new Date().toDateString() ? "heute, " + time : date.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });
}
const join = (...parts) => parts.filter(Boolean).join("/");
const thumbUrl = (path, size) => "/api/vorschau?groesse=" + size + "&pfad=" + encodeURIComponent(path);
// Verkleinertes Bild vom Server; fehlt es (kein Pillow, zu groß), wird kleines Original gezeigt
function thumbImg(path, size, limit, attrs) {
  const img = h("img", Object.assign({ src: thumbUrl(path, size), alt: "", loading: "lazy", draggable: "false" }, attrs || {}));
  img.addEventListener("error", () => { if (!img.dataset.retry && limit) { img.dataset.retry = "1"; img.src = fileUrl(path, true); } else img.remove(); });
  return img;
}
const fileUrl = (path, preview) => "/api/download?pfad=" + encodeURIComponent(path) + (preview ? "&ansicht=1" : "");
const dirLink = path => "#dateien/" + path.split("/").map(encodeURIComponent).join("/");

async function api(path, body) {
  const options = body === undefined ? {} : { method: "POST", headers: { "X-Basalt": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let response;
  try { response = await fetch(path, options); }
  catch { throw new Error("MastiffOS ist nicht erreichbar."); }
  const data = await response.json().catch(() => ({}));
  if (response.status === 401 && path !== "/api/login") { showLogin(); throw new Error("Bitte anmelden."); }
  if (!response.ok) throw new Error(data.fehler || "Fehler " + response.status);
  return data;
}
function toast(message, bad) {
  document.querySelectorAll(".toast").forEach(n => n.remove());
  const node = h("div", { class: "toast" + (bad ? " bad" : ""), role: bad ? "alert" : "status" }, message);
  document.body.append(node);
  setTimeout(() => node.remove(), bad ? 7000 : 3500);
}
const report = error => toast(error.message, true);

// Dialog mit optionalem Eingabefeld
function ask({ title, text, value, type, confirm, danger, action }) {
  const input = value === undefined ? null : h("input", { class: "field", type: type || "text", value, "aria-label": type === "password" ? "Passwort" : title, maxlength: type === "password" ? 1024 : 120, autocomplete: type === "password" ? "current-password" : "off", required: true });
  const message = h("div", { class: "error", role: "alert" });
  const ok = h("button", { class: "btn " + (danger ? "danger" : "primary"), type: "submit" }, confirm);
  const dialog = h("dialog", { "aria-label": title });
  dialog.append(h("form", { onsubmit: async event => {
    event.preventDefault(); ok.disabled = true;
    try { await action(input ? input.value : undefined); dialog.close(); }
    catch (error) { message.textContent = error.message; ok.disabled = false; }
  } }, h("h2", {}, title), text ? h("p", { class: "muted" }, text) : null, input, message,
    h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Abbrechen"), ok)));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  if (input) { input.focus(); const dot = value.lastIndexOf("."); input.setSelectionRange(0, dot > 0 ? dot : value.length); }
}

// Dialog mit mehreren Feldern. fields: [{ key, label, type, options, value, shown(values) }]
function askForm({ title, text, fields, confirm, danger, action }) {
  const message = h("div", { class: "error", role: "alert" });
  const ok = h("button", { class: "btn " + (danger ? "danger" : "primary"), type: "submit" }, confirm);
  const rows = fields.map(f => {
    const input = f.options ? h("select", { class: "field" }, f.options.map(([value, label]) => h("option", { value }, label)))
      : h("input", { class: "field", type: f.type || "text", maxlength: f.max || (f.type === "password" ? 1024 : 31), autocomplete: f.auto || (f.type === "password" ? "new-password" : "off"), autocapitalize: "none", spellcheck: "false" });
    if (f.value !== undefined) input.value = f.value;
    return { field: f, input, row: h("label", { class: "label" }, h("span", {}, f.label), input) };
  });
  const values = () => Object.fromEntries(rows.map(r => [r.field.key, r.input.value]));
  const update = () => rows.forEach(r => {
    const visible = !r.field.shown || r.field.shown(values());
    r.row.hidden = !visible; r.input.disabled = !visible; r.input.required = visible && !r.field.optional;
  });
  const dialog = h("dialog", { "aria-label": title });
  dialog.append(h("form", { onchange: update, onsubmit: async event => {
    event.preventDefault(); message.textContent = "";
    const data = values();
    if ("wieder" in data && data.wieder !== data[fields.find(f => f.key === "wieder").of]) { message.textContent = "Die beiden Passwörter stimmen nicht überein."; return; }
    ok.disabled = true;
    try { await action(data); dialog.close(); }
    catch (error) { message.textContent = error.message; ok.disabled = false; }
  } }, h("h2", {}, title), text ? h("p", { class: "muted" }, text) : null, rows.map(r => r.row), message,
    h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Abbrechen"), ok)));
  update();
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  if (rows[0]) rows[0].input.focus();
}
const toggle = (label, on, action, disabled) => h("button", { class: "switch", role: "switch", "aria-checked": String(on), "aria-label": label, disabled, onclick: action }, h("span", {}));

// Erklärungen öffnen sich auf Wunsch, damit jede Seite auf einen Bildschirm passt
// Dialog mit mehreren Wahlmöglichkeiten; gibt den Wert der gewählten Taste zurück (oder null bei Abbruch)
function choice(title, text, options) {
  return new Promise(resolve => {
    let picked = null;
    const dialog = h("dialog", { "aria-label": title });
    dialog.append(h("div", { class: "form" }, h("h2", {}, title), h("p", { class: "muted" }, text),
      h("div", { class: "choices" }, options.map(([value, label, hint]) => h("button", { class: "btn choice", type: "button", onclick: () => { picked = value; dialog.close(); } }, h("b", {}, label), hint ? h("span", { class: "muted small" }, hint) : null))),
      h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Abbrechen"))));
    dialog.addEventListener("close", () => { dialog.remove(); resolve(picked); });
    document.body.append(dialog);
    dialog.showModal();
  });
}
function info(title, ...body) {
  const dialog = h("dialog", { "aria-label": title });
  dialog.append(h("div", { class: "form" }, h("h2", {}, title), body, h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: () => dialog.close() }, "Schließen"))));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

// ---------- Anmeldung ----------
function showLogin() {
  if (embedded) { try { parent.location.reload(); } catch { /* egal */ } return; }
  view++; clearInterval(timer);
  document.querySelectorAll("dialog, .uploads, .overlay").forEach(n => n.remove());
  const notice = remember("basalt-update");
  const changed = remember("basalt-passwort");
  forget("basalt-passwort");
  const user = h("input", { class: "field", autocomplete: "username", autocapitalize: "none", spellcheck: "false", maxlength: 64, "aria-label": "Benutzername", placeholder: "Benutzername" });
  const password = h("input", { class: "field", type: "password", autocomplete: "current-password", "aria-label": "Passwort", placeholder: "Passwort", required: true });
  const message = h("div", { class: "error", role: "alert" });
  const caps = h("div", { class: "muted small capslock", hidden: true }, "Feststelltaste ist an.");
  password.addEventListener("keydown", e => { caps.hidden = !(e.getModifierState && e.getModifierState("CapsLock")); });
  password.addEventListener("keyup", e => { caps.hidden = !(e.getModifierState && e.getModifierState("CapsLock")); });
  app.replaceChildren(h("div", { class: "login" }, h("form", { class: "card", onsubmit: async event => {
    event.preventDefault(); message.textContent = "";
    try { await api("/api/login", { benutzer: user.value, passwort: password.value }); if (notice) { forget("basalt-update"); location.hash = "einstellungen"; } if (!embedded && window.MastiffIntro && MastiffIntro.erlaubt()) MastiffIntro.start(); start(); }
    catch (error) { message.textContent = error.message; password.select(); }
  } }, logo(), h("div", { class: "muted" }, "Anmeldung an " + hostname),
    notice ? h("div", { class: "banner" }, "MastiffOS wurde neu gestartet. Bitte neu anmelden.") : null,
    changed ? h("div", { class: "banner good" }, "Passwort geändert. Bitte neu anmelden.") : null, user, h("div", { class: "pwrow" }, password, h("button", { class: "btn icon", type: "button", title: "Passwort anzeigen", "aria-label": "Passwort anzeigen", "aria-pressed": "false",
      onclick: event => { const on = password.type === "password"; password.type = on ? "text" : "password"; event.currentTarget.setAttribute("aria-pressed", String(on)); event.currentTarget.classList.toggle("on", on); } }, icon("eye", 18))), caps, message,
    h("button", { class: "btn primary", type: "submit" }, "Anmelden"),
    h("div", { class: "muted small" }, "Benutzername leer lassen für den Hauptadministrator."),
    httpsActive ? h("a", { class: "small", href: "#", onclick: event => { event.preventDefault(); trustHelp(null); } }, "Browser meldet eine Zertifikatswarnung?") : null,
    sponsorLink("Entwicklung unterstützen"))));
  user.focus();
}

const SPONSOR_URL = "https://github.com/sponsors/Maddog3010";
function sponsorLink(text) {
  return h("a", { class: "sponsor", href: SPONSOR_URL, target: "_blank", rel: "noopener noreferrer", title: "MastiffOS auf GitHub unterstützen" }, "♥ " + (text || "MastiffOS unterstützen"));
}

// ---------- Rahmen ----------
// Handy: keine Fenster, sondern eine App-Oberfläche mit Leiste unten. Umschaltbar, die Wahl merkt sich der Browser.
const phone = !embedded && (() => {
  let choice = null; try { choice = localStorage.getItem("basalt-ansicht"); } catch { /* egal */ }
  if (choice === "desktop") return false;
  if (choice === "mobil") return true;
  return Math.min(screen.width, screen.height) < 600 || innerWidth < 600;
})();
let mTitle = null, moreBtn = null;
const PAGE_TITLES = { uebersicht: "Übersicht", dateien: "Dateien", fotos: "Fotos", dokumente: "Dokumente", usb: "USB", zeitreise: "Zeitreise", speicher: "Speicher", benutzer: "Benutzer",
  apps: "Apps", protokoll: "Protokoll", einstellungen: "Einstellungen", papierkorb: "Papierkorb", konto: "Mein Konto", suche: "Suche" };
const setView = value => { try { localStorage.setItem("basalt-ansicht", value); } catch { /* egal */ } location.hash = ""; location.reload(); };
function buildMobile() {
  document.documentElement.classList.add("mobile");
  const D = window.desktopApps;
  const sym = (key, size) => D.sym(key, size);
  deviceInfo = h("small", {}); deviceState = h("div", {});
  searchBox = h("input", { type: "search", placeholder: "In Dateien suchen", "aria-label": "In Dateien suchen", autocomplete: "off" });
  filePicker = h("input", { type: "file", multiple: true, hidden: true, onchange: () => { upload([...filePicker.files], current); filePicker.value = ""; } });
  main = h("main", {});
  mTitle = h("b", { class: "mtitle" }, "MastiffOS");
  const searchForm = h("form", { class: "msearch", role: "search", hidden: true, onsubmit: e => { e.preventDefault(); if (searchBox.value.trim()) { location.hash = "suche/" + encodeURIComponent(searchBox.value.trim()); searchBox.blur(); } } }, icon("search"), searchBox);
  const top = h("header", { class: "mtop" }, h("img", { src: "/icon.png", width: 30, height: 30, alt: "" }), mTitle,
    h("button", { class: "mic", type: "button", "aria-label": "Suchen", onclick: () => { searchForm.hidden = !searchForm.hidden; if (!searchForm.hidden) searchBox.focus(); } }, icon("search")),
    h("a", { class: "mic", href: "#konto", "aria-label": "Mein Konto" }, icon("user")));
  const tabs = isAdmin() ? ["uebersicht", "dateien", "fotos", "speicher"] : ["uebersicht", "dateien", "zeitreise", "konto"];
  moreBtn = h("button", { class: "mtab", type: "button", onclick: moreSheet }, sym("menu", 22), h("span", {}, "Mehr"));
  navLinks = h("nav", { class: "mbar", "aria-label": "Hauptmenü" }, tabs.map(k => h("a", { class: "mtab", href: "#" + k, "data-key": k }, sym(k, 22), h("span", {}, D.label(k)))), moreBtn);
  app.replaceChildren(top, searchForm, subBar, main, navLinks, filePicker);
}
function moreSheet() {
  const D = window.desktopApps;
  const shown = new Set([...navLinks.querySelectorAll("a")].map(a => a.dataset.key));
  const keys = ["zeitreise", "papierkorb", "usb", "apps", "benutzer", "protokoll", "einstellungen", "konto", "fotos", "dokumente", "speicher"].filter(k => D.allowed(k) && !shown.has(k));
  const close = () => sheet.remove();
  const tile = k => { const icon_ = h("span", { class: "mtile" }, D.sym(k, 24)); icon_.style.setProperty("--tile", D.APPS[k].tile);
    return h("a", { class: "mapp", href: "#" + (D.APPS[k].hash || k), onclick: close }, icon_, h("span", {}, D.label(k))); };
  const panel = h("div", { class: "mpanel", role: "dialog", "aria-label": "Weitere Bereiche" }, h("div", { class: "mgrab" }),
    h("div", { class: "mapps" }, keys.map(tile)),
    h("div", { class: "mlist" },
      h("div", { class: "mopt" }, D.optikPanel()),
      h("button", { class: "mrow", onclick: () => setView("desktop") }, D.sym("desktop", 20), "Desktop-Ansicht mit Fenstern"),
      h("button", { class: "mrow", onclick: async () => { close(); await api("/api/logout", {}).catch(() => {}); showLogin(); } }, D.sym("abmelden", 20), "Abmelden")));
  const sheet = h("div", { class: "msheet", onclick: e => { if (e.target === sheet) close(); } }, panel);
  document.body.append(sheet);
}
let main, deviceInfo, deviceState, navLinks, searchBox, filePicker;
let current = "";      // Ordner, in den hochgeladen wird
const TABS = [["uebersicht", "Übersicht"], ["dateien", "Dateien"], ["fotos", "Fotos"], ["usb", "USB"], ["zeitreise", "Zeitreise"], ["speicher", "Speicher"], ["benutzer", "Benutzer"], ["apps", "Apps"], ["protokoll", "Protokoll"], ["einstellungen", "Einstellungen"]];
const USER_TABS = [["uebersicht", "Start"], ["dateien", "Dateien"], ["zeitreise", "Zeitreise"], ["konto", "Mein Konto"]];
function buildEmbedded() {
  deviceInfo = h("small", {}); deviceState = h("div", {}); navLinks = h("nav", {}); searchBox = h("input", { type: "search" });
  filePicker = h("input", { type: "file", multiple: true, hidden: true, onchange: () => { upload([...filePicker.files], current); filePicker.value = ""; } });
  main = h("main", {});
  app.replaceChildren(subBar, main, filePicker);
}
function buildShell() {
  if (embedded) return buildEmbedded();
  if (phone) return buildMobile();
  deviceInfo = h("small", {}, hostname);
  deviceState = h("div", { class: "state" });
  navLinks = h("nav", { "aria-label": "Hauptmenü" }, (isAdmin() ? TABS : USER_TABS).map(([key, label]) => key ? h("a", { href: "#" + key, "data-key": key }, label)
    : h("span", { class: "soon", title: "Kommt in einer späteren Version" }, label, h("em", {}, "bald"))));
  searchBox = h("input", { type: "search", placeholder: "In Dateien suchen", "aria-label": "In Dateien suchen" });
  filePicker = h("input", { type: "file", multiple: true, hidden: true, onchange: () => { upload([...filePicker.files], current); filePicker.value = ""; } });
  main = h("main", {});
  const brand = h("div", { class: "logo" }, h("img", { src: "/icon.png", width: 48, height: 48, alt: "" }),
    h("div", {}, h("b", {}, "Mastiff", h("span", {}, "OS")), deviceInfo));
  app.replaceChildren(h("header", {}, h("div", { class: "top" }, brand, h("div", { class: "tools" }, deviceState,
    h("form", { class: "search", role: "search", onsubmit: e => { e.preventDefault(); if (searchBox.value.trim()) location.hash = "suche/" + encodeURIComponent(searchBox.value.trim()); } }, icon("search"), searchBox),
    h("button", { class: "btn primary", onclick: () => current ? filePicker.click() : needFolder() }, icon("upload"), "Hochladen"),
    h("a", { class: "btn", href: "#konto", title: "Mein Konto" }, icon("user"), me.name),
    h("button", { class: "btn", onclick: async () => { await api("/api/logout", {}).catch(() => {}); showLogin(); } }, icon("out"), "Abmelden"), filePicker)), navLinks), subBar, main);
}
function uptime(seconds) {
  const days = Math.floor((seconds || 0) / 86400), hours = Math.floor((seconds || 0) % 86400 / 3600);
  return days ? days + (days === 1 ? " Tag" : " Tagen") : hours ? hours + " Std." : Math.floor((seconds || 0) / 60) + " Min.";
}
function deviceBox(s) {
  show(deviceInfo, s.hostname + (s.adresse ? " · " + s.adresse : ""));
  show(deviceState, h("span", { class: "dot" + (s.datentraeger_da ? "" : " off") }),
    h("span", {}, s.datentraeger_da ? "Datenlaufwerk bereit" : "Datenlaufwerk fehlt"), s.laufzeit === undefined ? null : h("span", { class: "muted" }, "Läuft seit " + uptime(s.laufzeit)));
}

// ---------- Übersicht ----------
const CATEGORY = { Fotos: "image", Videos: "film", Dokumente: "book", Backups: "box" };
const NO_NET_TRASH = "Über das Netzwerk Gelöschtes ist sofort weg: Das Samba-Modul „recycle“ fehlt auf diesem System.";
// Kleiner Status-Punkt mit Wort (ok = grün, warn = gelb, bad = rot, off = grau)
const statusDot = (kind, text) => h("span", { class: "sdot " + kind }, h("i", { "aria-hidden": "true" }), text);
// Übersicht: nur Kritisches als großer Kasten, der Rest als ein ruhiger Streifen, der sich aufklappen lässt.
function warnings(s) {
  const items = window.Hinweise.open(window.Hinweise.list(s), me.name);
  const critical = items.filter(i => i.stufe === "kritisch"), rest = items.filter(i => i.stufe !== "kritisch");
  const out = critical.map(i => h("div", { class: "banner bad" }, icon("alert"), h("span", {}, h("b", {}, i.titel + ". "), i.warum + " "), i.aktion ? h("a", { href: i.aktion.href }, i.aktion.text) : null));
  if (rest.length) out.push(hintStrip(rest));
  return out;
}
function hintStrip(items) {
  const worst = items.some(i => i.stufe === "wichtig") ? "warn" : "info";
  const row = i => h("li", { class: "hint " + i.stufe },
    h("div", { class: "hintmain" }, h("span", { class: "hinttitle" }, i.titel),
      i.warum ? h("details", { class: "why" }, h("summary", {}, "Warum?"), h("p", { class: "muted small" }, i.warum)) : null),
    h("div", { class: "hintbtn" }, i.aktion ? h("a", { class: "btn s", href: i.aktion.href }, i.aktion.text) : null,
      h("button", { class: "btn s", title: "Erledigt", onclick: () => { window.Hinweise.done(i.id, me.name); route(); } }, "Erledigt"),
      h("button", { class: "btn s", title: "In 24 Stunden erinnern", onclick: () => { window.Hinweise.later(i.id, me.name); route(); } }, "Später")));
  return h("details", { class: "hintbox " + worst }, h("summary", {}, statusDot(worst, items.length === 1 ? "1 Hinweis" : items.length + " Hinweise"),
    h("span", { class: "muted small" }, items.map(i => i.titel).slice(0, 2).join(" · ") + (items.length > 2 ? " …" : ""))), h("ul", { class: "hints" }, items.map(row)));
}
function chart(canvas, history) {
  const w = canvas.width = canvas.clientWidth * devicePixelRatio, ht = canvas.height = Math.max(40, canvas.clientHeight) * devicePixelRatio;
  const c = canvas.getContext("2d");
  const top = Math.max(100000, ...history.flat()) * 1.15;
  c.strokeStyle = themeColor("--line");
  for (const y of [1, ht / 2, ht - 1]) { c.beginPath(); c.moveTo(0, y); c.lineTo(w, y); c.stroke(); }
  [[themeColor("--accent"), 0], [themeColor("--second"), 1]].forEach(([color, index]) => {
    c.beginPath(); c.strokeStyle = color; c.lineWidth = 2 * devicePixelRatio;
    history.forEach((value, i) => {
      const x = w - (history.length - 1 - i) * w / 59, y = ht - 2 - value[index] / top * (ht - 4);
      i ? c.lineTo(x, y) : c.moveTo(x, y);
    });
    c.stroke();
  });
}
const kv = (a, b) => h("div", { class: "kv" }, h("span", {}, a), h("span", {}, b));
const card = (cls, title, right, ...body) => h("section", { class: "card " + cls }, h("div", { class: "cardhead" }, h("h2", {}, title), right), body);
function fill(percent, cls) {
  const inner = h("div", { class: cls || "f0" });
  inner.style.width = Math.max(0, Math.min(100, percent)) + "%";
  return h("div", { class: "gauge" }, inner);
}
const percent = (part, whole) => whole ? Math.round(part / whole * 100) : 0;
let editing = false, lastOverview = null;   // Anpassen-Modus der Übersicht
function renderOverview(s, health) {
  lastOverview = [s, health];
  const link = (href, text) => h("a", { href, class: "small" }, text);

  const ringLink = health ? h("a", { class: "ringlink", href: "#gesundheit", title: "Gesundheit: " + health.text }, ring(health.punkte, health.stufe)) : link("#einstellungen", "Updates");
  const system = card("", "System", ringLink, kv("Modell", s.geraet.name), kv("Rechnername", s.hostname), kv("Läuft seit", uptime(s.laufzeit)),
    kv("MastiffOS", s.version), s.temperatur === null ? null : kv("Temperatur", decimal.format(s.temperatur) + " °C"));
  const shown = s.kerne.slice(0, 8);
  const cores = shown.map((value, i) => h("div", { class: "core" }, h("span", { class: "muted" }, "Kern " + (i + 1)), fill(value), h("span", {}, value + " %")));
  const load = card("load", "Prozessor", h("b", { class: "value" }, s.cpu === null ? "–" : s.cpu + " %"),
    cores.length ? h("div", { class: "cores" + (cores.length > 4 ? " two" : "") }, cores) : h("div", { class: "muted small" }, "Messung läuft …"),
    s.kerne.length > shown.length ? h("div", { class: "muted small" }, "Angezeigt werden " + shown.length + " von " + s.kerne.length + " Kernen.") : null,
    h("div", { class: "cardhead part" }, h("h2", {}, "Arbeitsspeicher"), h("b", { class: "value" }, s.ram ? percent(s.ram.belegt, s.ram.gesamt) + " %" : "–")),
    s.ram ? [fill(percent(s.ram.belegt, s.ram.gesamt), "f1"), h("div", { class: "muted small" }, size(s.ram.belegt) + " belegt von " + size(s.ram.gesamt))] : h("div", { class: "muted small" }, "Keine Messwerte."));

  const d = s.datentraeger;
  let storage;
  if (d) {
    const folders = Object.entries(s.inhalt.ordner).sort((a, b) => b[1] - a[1]).slice(0, 4);
    const bar = h("div", { class: "bar", role: "img", "aria-label": size(d.belegt) + " belegt" });
    let counted = 0;
    folders.forEach(([, bytes], i) => { const part = h("div", { class: "f" + i }); part.style.width = bytes / d.gesamt * 100 + "%"; counted += bytes; bar.append(part); });
    const rest = h("div", {}); rest.style.background = "var(--ck)"; rest.style.width = Math.max(0, d.belegt - counted) / d.gesamt * 100 + "%"; bar.append(rest);
    const tiles = folders.map(([name, bytes], i) => h("a", { class: "tile", href: dirLink(name) }, h("div", { class: "sq c" + i }, icon(CATEGORY[name] || "folder", 18)), h("div", {}, h("span", {}, name), h("b", {}, size(bytes)))));
    storage = card("", "Speicher", h("span", { class: "cardright" }, (() => { const full = d.belegt / d.gesamt * 100; return statusDot(full >= 98 ? "bad" : full >= 90 ? "warn" : "ok", full >= 98 ? "voll" : full >= 90 ? "fast voll" : "in Ordnung"); })(), link("#speicher", "Details")), h("div", { class: "storehead" }, donut(d.belegt / d.gesamt * 100, "dn", "var(--accent)", "var(--fill)"), h("div", {}, h("span", { class: "big" }, size(d.frei)), h("span", { class: "muted" }, "  frei von " + size(d.gesamt)))),
      bar, h("div", { class: "tiles" }, tiles), h("div", { class: "muted small" }, s.inhalt.unvollstaendig ? "Zählung unvollständig." : "Ordnergrößen werden alle paar Minuten gezählt."),
      s.prognose && s.prognose.zustand === "ok" ? h("div", { class: "small" }, "Voraussichtlich voll in " + count(s.prognose.tage, "Tag", "Tagen") + ".") : null);
  } else storage = card("", "Speicher", null, h("div", { class: "empty" }, "Datenlaufwerk nicht verfügbar."));
  const shareRows = s.freigaben.freigaben.map(f => h("div", { class: "kv" }, h("span", {}, f.name), h("span", {}, shareState(f, s.freigaben))));
  const shareCard = card("", "Freigaben", link("#freigaben", "Verwalten"), shareRows.length ? h("div", { class: "rows" }, shareRows) : h("div", { class: "empty" }, "Noch keine Freigabe."));

  const latest = s.netz[s.netz.length - 1] || [0, 0];
  const canvas = h("canvas", { role: "img", "aria-label": "Verlauf der Netzwerkübertragung" });
  const network = card("", "Netzwerk", null, h("div", { class: "plot" }, canvas), kv(h("span", { class: "accent" }, "■ Empfangen"), size(latest[0]) + "/s"), kv(h("span", { class: "second" }, "■ Gesendet"), size(latest[1]) + "/s"));
  const recent = (s.inhalt ? s.inhalt.neu : []).map(f => h("div", { class: "kv" }, h("span", {}, h("a", { href: dirLink(f.pfad.split("/").slice(0, -1).join("/")) }, f.pfad)), h("span", {}, size(f.groesse))));
  const changed = card("", "Zuletzt geändert", null, recent.length ? h("div", { class: "rows" }, recent) : h("div", { class: "empty" }, "Noch keine Dateien."));
  const p = s.pruefung, state = checkState(p);
  const check = card("", "Dateiprüfung", h("span", { class: "cardright" }, statusDot({ good: "ok", warn: "warn", bad: "bad" }[state.cls] || "off", { good: "geprüft", warn: "Achtung", bad: "Fehler" }[state.cls] || "läuft"), link("#pruefung", "Details")), h("div", { class: "verdict " + state.cls }, icon(state.icon, 22), h("b", {}, state.title)),
    h("div", { class: "muted small" }, state.text), p.lauf ? runProgress(p.lauf) : null);
  const quickLinks = [["dateien", "Dateien", "folder"], ["fotos", "Fotos", "image"], ["zeitreise", "Zeitreise", "clock"], ["papierkorb", "Papierkorb", "trash"], ["usb", "USB", "usb"]];
  const free = card("", "Freier Speicher", d ? h("span", { class: "muted small" }, percent(d.belegt, d.gesamt) + " % belegt") : null,
    d ? [h("div", { class: "big" }, size(d.frei)), h("div", { class: "muted small" }, "frei von " + size(d.gesamt))] : h("div", { class: "empty" }, "Datenlaufwerk nicht verfügbar."));
  const quick = card("", "Schnellzugriff", null, h("div", { class: "quicklinks" }, quickLinks.map(([key, text, ic]) => h("a", { class: "btn", href: "#" + key }, icon(ic, 18), text))));
  const nodes = { system, prozessor: load, netzwerk: network, pruefung: check, speicher: storage, freigaben: shareCard, geaendert: changed, freier: free, schnell: quick };
  const W = window.Widgets, layout = W.load(me.name);
  const store = next => { W.save(me.name, next); renderOverview(...lastOverview); };
  const ids = W.visible(layout);
  const cards = ids.map((id, i) => {
    const node = nodes[id]; node.classList.toggle("span2", W.sizeOf(layout, id) === 2);
    if (editing) {
      node.classList.add("editing");
      const b = (text, label, fn, disabled) => h("button", { class: "btn s", title: label, "aria-label": label, disabled, onclick: fn }, text);
      node.prepend(h("div", { class: "wedit" }, h("b", {}, W.NAMES[id]),
        h("span", { class: "wbtns2" }, b("◀", "Nach vorn", () => store(W.move(layout, id, -1)), i === 0), b("▶", "Nach hinten", () => store(W.move(layout, id, 1)), i === ids.length - 1),
          b(W.sizeOf(layout, id) === 2 ? "Schmal" : "Breit", "Breite wechseln", () => store(W.resize(layout, id, W.sizeOf(layout, id) === 2 ? 1 : 2))),
          b("✕", "Entfernen", () => store(W.hide(layout, id))))));
    }
    return node;
  });
  const hidden = layout.hidden;
  const addMenu = e => { const r = e.currentTarget.getBoundingClientRect();
    contextMenu(r.left, r.bottom + 4, hidden.length ? hidden.map(id => ({ label: W.NAMES[id], icon: "plus", action: () => store(W.show(layout, id)) })) : [{ label: "Alle Widgets sind sichtbar", disabled: true, action: () => {} }]); };
  const bar = h("div", { class: "dashbar" }, editing
    ? [h("span", { class: "muted small grow" }, "Verschieben, Breite ändern oder entfernen. Gilt für dein Konto in diesem Browser."),
      h("button", { class: "btn s", onclick: addMenu }, icon("upload", 16), "Widget hinzufügen"),
      h("button", { class: "btn s", onclick: () => { W.reset(me.name); renderOverview(...lastOverview); } }, "Zurücksetzen"),
      h("button", { class: "btn s primary", onclick: () => { editing = false; renderOverview(...lastOverview); } }, "Fertig")]
    : [h("span", { class: "grow" }), h("button", { class: "btn s", onclick: () => { editing = true; renderOverview(...lastOverview); } }, icon("edit", 16), "Anpassen")]);
  const notes = warnings(s);
  show(main, notes.length ? h("div", { class: "notes" }, notes) : null, bar, h("div", { class: "dash" + (editing || !W.isDefault(layout) ? " custom" : "") }, cards.length ? cards : h("div", { class: "empty" }, "Alle Widgets sind ausgeblendet. Mit „Anpassen“ holst du sie zurück.")));
  chart(canvas, s.netz);
}

// ---------- Dateiprüfung ----------
const count = (n, one, many) => n.toLocaleString("de-DE") + " " + (n === 1 ? one : many);
const findings = n => count(n, "Fund", "Funde");
const day = seconds => new Date(seconds * 1000).toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });
// Grün gibt es nur, wenn der Dienst „bewiesen“ meldet.
function checkState(p) {
  const last = p.letzter;
  const compared = last ? last.verglichen.toLocaleString("de-DE") + " von " + count(last.dateien, "Datei", "Dateien") + " verglichen" : "";
  if (p.zustand === "stoerung") return { cls: "warn", icon: "alert", title: "Prüfung gestört", text: "Die gespeicherten Fingerabdrücke sind nicht lesbar. Freien Speicher prüfen und das System neu starten." };
  if (p.zustand === "gebrochen") return { cls: "bad", icon: "alert", title: findings(p.funde), text: "Mindestens eine Datei oder ein Ordner ist beschädigt oder nicht lesbar." };
  if (p.zustand === "bewiesen") return { cls: "good", icon: "check", title: compared + " und unverändert",
    text: "Geprüft am " + day(last.ende) + ", gültig bis " + day(p.gueltig_bis) + "." };
  if (p.zustand === "abgelaufen") return { cls: "warn", icon: "alert", title: "Prüfung veraltet", text: "Die letzte Prüfung war am " + day(last.ende) + ". Bitte neu prüfen." };
  if (p.zustand === "erfasst") return { cls: "warn", icon: "book", title: "Noch nicht bewiesen", text: last.verglichen ? "Die meisten Dateien sind neu oder geändert (" + compared + "). Die nächste Prüfung kann sie vergleichen."
    : "Fingerabdrücke sind gemerkt. Erst die nächste Prüfung kann vergleichen." };
  if (p.lauf && !last) return { cls: "", icon: "search", title: "Erste Prüfung läuft", text: "Fingerabdrücke werden gemerkt." };
  return { cls: "", icon: "search", title: "Noch nicht geprüft", text: last ? "Bei der letzten Prüfung gab es keine Dateien." : "Starte die erste Prüfung, damit Fingerabdrücke gemerkt werden." };
}
function runProgress(run) {
  const known = run.bytes > 0;
  const bar = h("progress", { "aria-label": "Fortschritt der Prüfung", max: known ? run.bytes : null, value: known ? Math.min(run.fertig_bytes, run.bytes) : null });
  return h("div", { class: "run" }, bar, h("div", { class: "muted small" }, run.dateien ? "Prüfung läuft: " + run.fertig_dateien.toLocaleString("de-DE") + " von " + count(run.dateien, "Datei", "Dateien") + ", " + size(run.fertig_bytes) + " von " + size(run.bytes) : "Prüfung läuft: Dateien werden gezählt …"));
}
const PROBLEM = { beschaedigt: ["Beschädigt", "Inhalt verändert, obwohl Größe und Datum gleich waren."], unlesbar: ["Nicht lesbar", "Die Datei ließ sich nicht lesen."], ordner: ["Ordner nicht lesbar", "Dateien darin konnten nicht geprüft werden."] };
async function checkPage(token) {
  let signature = "";
  const load = async () => {
    const [p, status] = await Promise.all([api("/api/check"), api("/api/status")]);
    if (token !== view) return;
    deviceBox(status);
    const next = JSON.stringify(p);
    if (next === signature || document.querySelector("dialog") || document.activeElement?.tagName === "SELECT") return;
    signature = next;
    renderCheck(p, () => { signature = ""; return load().catch(report); });
    clearInterval(timer);
    timer = setInterval(() => { if (!document.hidden) load().catch(report); }, p.lauf ? 1500 : 10000);
  };
  await load();
}
function renderCheck(p, reload) {
  const state = checkState(p);
  const act = async (path, body) => { try { await api(path, body || {}); } catch (error) { report(error); } reload(); };
  const button = p.lauf ? h("button", { class: "btn", onclick: () => act("/api/check/stop") }, "Abbrechen")
    : h("button", { class: "btn primary", onclick: () => act("/api/check/start") }, icon("search"), "Jetzt prüfen");
  const select = h("select", { class: "field", "aria-label": "Automatisch prüfen", onchange: e => { e.target.blur(); act("/api/check/settings", { intervall: Number(e.target.value) }); } },
    [[7, "jede Woche"], [30, "jeden Monat"], [0, "nie, nur von Hand"]].map(([value, label]) => h("option", { value, selected: value === p.intervall }, label)));
  const aborted = p.verlauf.length && p.verlauf[0].zustand === "abgebrochen" && !p.lauf ? h("div", { class: "banner" }, icon("alert"), h("span", {}, "Die letzte Prüfung wurde nicht beendet: " + p.verlauf[0].grund)) : null;
  const last = p.letzter;
  const summary = last ? [kv("Verglichen und unverändert", last.verglichen.toLocaleString("de-DE")), kv("Neu erfasst, noch nicht verglichen", last.neu.toLocaleString("de-DE")),
    kv("Geändert seit der Prüfung davor", last.geaendert.toLocaleString("de-DE")), kv("Nicht mehr vorhanden", last.entfernt.toLocaleString("de-DE")),
    kv("Übersprungen, weil gerade in Benutzung", last.uebersprungen.toLocaleString("de-DE")), kv("Dauer", duration(last.ende - last.beginn))] : h("div", { class: "empty" }, "Noch keine beendete Prüfung.");
  const problems = p.probleme.map(f => {
    const [label, why] = PROBLEM[f.art] || ["Fund", ""];
    const folder = f.art === "ordner" ? f.pfad : f.pfad.split("/").slice(0, -1).join("/");
    return h("tr", {}, h("td", {}, h("div", { class: "name" }, h("a", { href: dirLink(folder) }, f.pfad || "Datenordner"))),
      h("td", {}, h("b", { class: "error" }, label), h("div", { class: "muted small" }, why)),
      h("td", {}, f.geprueft ? day(f.geprueft) : "–"), h("td", {}, day(f.gefunden)),
      h("td", {}, h("button", { class: "btn", onclick: () => ask({ title: "Fund verwerfen?", text: "Nur wenn du sicher bist, dass die Datei so richtig ist. Der alte Fingerabdruck wird gelöscht, ein Schaden wäre dann nicht mehr erkennbar. Besser: die Datei aus einer Kopie zurückholen und neu prüfen.",
        confirm: "Fund verwerfen", danger: true, action: async () => { await api("/api/check/accept", { pfad: f.pfad }); reload(); } }) }, "Verwerfen")));
  });
  const history = p.verlauf.map(r => h("tr", {}, h("td", {}, when(r.beginn)), h("td", {}, r.zustand === "fertig" ? "beendet" : "nicht beendet"),
    h("td", {}, r.funde.toLocaleString("de-DE"))));
  const table = (head, rows) => h("div", { class: "scroll" }, h("table", {}, h("tr", {}, head.map(t => h("th", {}, t))), rows));
  const limits = () => info("Was die Prüfung kann und was nicht", h("ul", { class: "limits muted" },
    h("li", {}, "Sie merkt sich von jeder Datei einen Fingerabdruck und vergleicht ihn beim nächsten Mal."),
    h("li", {}, "Schäden, die vor dem ersten Merken entstanden sind, erkennt sie nicht."),
    h("li", {}, "Änderungen mit neuem Datum gelten als gewollt. Ein Trojaner lässt sich so nicht von dir unterscheiden."),
    h("li", {}, "Sie repariert nichts und ersetzt keine Zweitkopie."),
    h("li", {}, "Versteckte Dateien, Verknüpfungen und der Papierkorb werden nicht geprüft."),
    h("li", {}, "Ein Ergebnis zählt " + p.gueltig_tage + " Tage. Während der Prüfung werden alle Dateien gelesen; das kann bei großen Ordnern Stunden dauern.")));
  show(main, h("div", { class: "cardhead" }, h("h1", {}, "Dateiprüfung"), h("div", { class: "actions" }, h("button", { class: "btn", onclick: limits }, "Was wird geprüft?"), button)), aborted,
    h("section", { class: "card hero " + state.cls }, h("div", { class: "verdict big-verdict " + state.cls }, icon(state.icon, 34), h("b", {}, state.title)),
      h("div", { class: "muted" }, state.text), p.lauf ? runProgress(p.lauf) : null),
    p.funde ? card("pane", findings(p.funde), p.funde > problems.length ? h("span", { class: "muted small" }, "gezeigt: " + problems.length) : null,
      h("div", { class: "muted" }, "So reparierst du: Datei aus deiner Zweitkopie an dieselbe Stelle zurückkopieren und erneut prüfen. MastiffOS selbst ändert deine Dateien nicht."),
      table(["Datei", "Befund", "Zuletzt in Ordnung", "Gefunden", ""], problems)) : null,
    h("div", { class: "trio" + (p.funde ? " low" : "") }, card("pane", "Letzte beendete Prüfung", last ? h("span", { class: "muted small" }, when(last.ende)) : null, h("div", { class: "rows" }, summary)),
      card("pane", "Verlauf", null, history.length ? table(["Beginn", "Ergebnis", "Funde"], history) : h("div", { class: "empty" }, "Noch kein Verlauf.")),
      card("pane", "Zeitplan", null, h("label", { class: "muted small" }, "Automatisch prüfen (Beginn nachts)"), select)));
}
function duration(seconds) {
  if (seconds < 60) return "unter 1 Min.";
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? minutes + " Min." : Math.floor(minutes / 60) + " Std. " + minutes % 60 + " Min.";
}

// ---------- Laufwerke verwalten (formatieren, einbinden, aushängen) ----------
function laufwerkCard(token) {
  const body = h("div", {});
  const state = { wartet: false, zeit: 0 };
  const c = card("lwcard", "Laufwerke verwalten", h("span", { class: "muted small" }, "formatieren und einbinden"), body);
  const nameOf = text => (text || "").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 32);
  const load = async () => {
    if (token !== view) return;
    const d = await api("/api/laufwerke").catch(() => null);
    if (!d || token !== view) return;
    const root = d.root, busy = state.wartet && !(root && root.zustand !== "laeuft" && root.zeit >= state.zeit);
    if (state.wartet && !busy) state.wartet = false;
    body.replaceChildren(...render(d, root, busy));
    if (busy) setTimeout(load, 2000);
  };
  const send = async (url, data, text) => {
    try { await api(url, data); state.wartet = true; state.zeit = Date.now() / 1000 - 5; toast(text); setTimeout(load, 800); } catch (error) { report(error); }
  };
  const mountForm = (part, suggestion) => {
    const name = h("input", { class: "field", type: "text", value: nameOf(suggestion) || "Laufwerk", maxlength: 32, "aria-label": "Name des Ordners" });
    return h("div", { class: "stickform" }, h("div", { class: "muted small" }, "Ordnername unter „Dateien“ → Laufwerke:"), name,
      h("button", { class: "btn primary", onclick: () => send("/api/laufwerke/einbinden", { partition: part.name, name: nameOf(name.value) }, "Wird eingebunden …") }, "Einbinden"));
  };
  const formatDialog = disk => {
    const fs = h("select", { class: "field", "aria-label": "Dateisystem" }, h("option", { value: "ext4" }, "ext4 (empfohlen, robust)"), h("option", { value: "btrfs" }, "btrfs (Schnappschüsse)"));
    const name = h("input", { class: "field", type: "text", value: "Daten", maxlength: 32, "aria-label": "Name" });
    const conf = h("input", { class: "field", type: "text", placeholder: "Kennung eintippen: " + disk.name, autocapitalize: "none", autocomplete: "off", "aria-label": "Kennung zur Bestätigung" });
    const pw = h("input", { class: "field", type: "password", autocomplete: "current-password", placeholder: "Dein Passwort", maxlength: 1024, required: true });
    const message = h("div", { class: "error", role: "alert" });
    const ok = h("button", { class: "btn danger", type: "submit" }, "Löschen und formatieren");
    const dialog = h("dialog", { "aria-label": "Laufwerk formatieren" });
    dialog.append(h("form", { onsubmit: async event => {
      event.preventDefault(); message.textContent = ""; ok.disabled = true;
      try {
        await api("/api/laufwerke/formatieren", { laufwerk: disk.name, format: fs.value, name: nameOf(name.value), bestaetigung: conf.value.trim(), passwort: pw.value });
        dialog.close(); state.wartet = true; state.zeit = Date.now() / 1000 - 5; toast("Laufwerk wird formatiert …"); setTimeout(load, 800);
      } catch (error) { message.textContent = error.message; ok.disabled = false; }
    } }, h("h2", {}, "Laufwerk löschen und formatieren"),
      h("p", { class: "muted" }, "/dev/" + disk.name + " · " + disk.bezeichnung + " · " + size(disk.groesse) + ". Alles auf diesem Laufwerk wird unwiderruflich gelöscht. Danach wird es dauerhaft eingebunden und erscheint unter „Dateien“ im Ordner Laufwerke."),
      h("label", { class: "label" }, h("span", {}, "Dateisystem"), fs), h("label", { class: "label" }, h("span", {}, "Name (Ordner unter Laufwerke)"), name),
      h("label", { class: "label" }, h("span", {}, "Zur Bestätigung die Kennung „" + disk.name + "“ eintippen"), conf),
      h("label", { class: "label" }, h("span", {}, "Dein Passwort"), pw), message,
      h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Abbrechen"), ok)));
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog); dialog.showModal();
  };
  const askPw = (title, text, url, data, toastText) => {
    const pw = h("input", { class: "field", type: "password", autocomplete: "current-password", placeholder: "Dein Passwort", maxlength: 1024, required: true });
    const message = h("div", { class: "error", role: "alert" });
    const ok = h("button", { class: "btn primary", type: "submit" }, "Los");
    const dialog = h("dialog", { "aria-label": title });
    dialog.append(h("form", { onsubmit: async event => {
      event.preventDefault(); message.textContent = ""; ok.disabled = true;
      try { await api(url, Object.assign({ passwort: pw.value }, data)); dialog.close(); state.wartet = true; state.zeit = Date.now() / 1000 - 5; toast(toastText); setTimeout(load, 800); }
      catch (error) { message.textContent = error.message; ok.disabled = false; }
    } }, h("h2", {}, title), h("p", { class: "muted" }, text), h("label", { class: "label" }, h("span", {}, "Zur Bestätigung dein Passwort"), pw), message,
      h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Abbrechen"), ok)));
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog); dialog.showModal();
  };
  const WARN = " Währenddessen bitte nichts in den Ordner schreiben. Die Daten werden kopiert und geprüft, erst dann umgestellt. Bei einem Fehler bleibt alles wie vorher.";
  const ordnerCard = d => {
    const drives = (d.eingebunden || []).filter(e => e.eingebunden);
    if (!d.ordner || !d.ordner.length || (!drives.length && !d.ordner.some(o => o.laufwerk))) return null;
    const rows = d.ordner.map(o => {
      const sel = h("select", { class: "field", "aria-label": "Speicherort für " + o.name }, h("option", { value: "" }, "Hauptlaufwerk"), drives.map(e => h("option", { value: e.name }, "Laufwerk " + e.name + (e.frei != null ? " (" + size(e.frei) + " frei)" : ""))));
      sel.value = o.laufwerk && drives.some(e => e.name === o.laufwerk) ? o.laufwerk : "";
      const where = o.laufwerk ? "Auf Laufwerk „" + o.laufwerk + "“" + (o.eingebunden ? "" : " (nicht erreichbar!)") : "Auf dem Hauptlaufwerk";
      const go = () => {
        if (sel.value === (o.laufwerk || "")) { toast("Der Ordner liegt dort schon."); return; }
        if (!sel.value) askPw("„" + o.name + "“ zurückholen", "Der Ordner wird zurück auf das Hauptlaufwerk kopiert." + WARN, "/api/laufwerke/zurueck", { ordner: o.name }, "Wird zurückgeholt …");
        else if (o.laufwerk) toast("Erst zurück aufs Hauptlaufwerk holen, dann auf ein anderes Laufwerk legen.");
        else askPw("„" + o.name + "“ verlagern", "Der Ordner wird auf das Laufwerk „" + sel.value + "“ kopiert und bleibt wie gewohnt an seinem Platz erreichbar (Freigaben, Dateien)." + WARN, "/api/laufwerke/verlagern", { ordner: o.name, laufwerk: sel.value }, "Wird verlagert …");
      };
      return h("div", { class: "lwpart" }, h("div", {}, h("b", {}, o.name)), h("div", { class: "muted small" }, where), sel, h("div", { class: "actions left" }, h("button", { class: "btn", disabled: !drives.length && !o.laufwerk, onclick: go }, "Übernehmen")));
    });
    const all = drives.length && d.ordner.some(o => !o.laufwerk) ? h("div", { class: "lwpart" }, h("div", {}, h("b", {}, "Alle Ordner auf ein Laufwerk")), (() => {
      const sel = h("select", { class: "field", "aria-label": "Ziel für alle" }, drives.map(e => h("option", { value: e.name }, "Laufwerk " + e.name + (e.frei != null ? " (" + size(e.frei) + " frei)" : ""))));
      return h("div", { class: "stickform" }, sel, h("button", { class: "btn danger", onclick: () => askPw("Alle Ordner verlagern", "Alle Ordner vom Hauptlaufwerk werden auf „" + sel.value + "“ kopiert. Das kann bei vielen Daten lange dauern." + WARN, "/api/laufwerke/alle", { laufwerk: sel.value }, "Wird verlagert …") }, "Alle verlagern …"));
    })()) : null;
    return h("div", { class: "lwdisk" }, h("div", {}, h("b", {}, "Ordner verteilen")), h("div", { class: "muted small" }, "Lege einzelne Ordner (z. B. Freigaben wie Fotos oder Backups) auf ein eingebundenes Laufwerk. Sie bleiben unter demselben Namen erreichbar."), all, rows);
  };
  const render = (d, root, busy) => {
    const out = [h("p", { class: "muted small" }, "Jede Platte außer der Systemplatte und dem MastiffOS-Pool lässt sich hier formatieren oder dauerhaft einbinden. Eingebundene Laufwerke erscheinen als Ordner unter „Dateien“ → Laufwerke und lassen sich wie jeder andere Ordner freigeben.")];
    if (!d.erkennung) out.push(h("div", { class: "banner" }, "Laufwerke lassen sich hier nicht erkennen (lsblk fehlt)."));
    (d.fehlt || []).forEach(t => out.push(h("div", { class: "banner bad" }, icon("alert"), h("span", {}, t))));
    if (busy) out.push(h("div", { class: "banner" }, root && root.text ? root.text : "Wird ausgeführt …"), h("progress", { "aria-label": "Läuft" }));
    else if (root && root.text) out.push(h("div", { class: "banner" + (root.zustand === "fehler" ? " bad" : " good") }, root.text));
    if (d.erkennung && !d.laufwerke.length) out.push(h("div", { class: "muted small" }, "Keine weiteren Laufwerke erkannt. Platte anstecken und die Seite neu laden."));
    d.laufwerke.forEach(disk => {
      const rows = disk.partitionen.map(part => {
        const title = "/dev/" + part.name + " · " + (part.format || "kein Dateisystem") + (part.bezeichnung ? " · " + part.bezeichnung : "") + " · " + size(part.groesse);
        const parts = [h("div", {}, h("code", {}, title))];
        if (part.eingebunden) parts.push(h("div", { class: "small" }, "Eingebunden als Laufwerke/" + part.eingebunden.split("/").pop()),
          h("div", { class: "actions left" }, h("button", { class: "btn", disabled: busy, onclick: () => send("/api/laufwerke/loesen", { name: part.eingebunden.split("/").pop() }, "Wird ausgehängt …") }, "Aushängen")));
        else if (part.fremd) parts.push(h("div", { class: "muted small" }, "Wird vom System benutzt."));
        else if (part.einbindbar && !busy) parts.push(mountForm(part, part.bezeichnung));
        else if (!disk.grund) parts.push(h("div", { class: "muted small" }, "Dieses Dateisystem kann hier nicht eingebunden werden. Du kannst das Laufwerk neu formatieren."));
        return h("div", { class: "lwpart" }, parts);
      });
      out.push(h("div", { class: "lwdisk" }, h("div", {}, h("b", {}, "/dev/" + disk.name), " · " + disk.bezeichnung + " · " + size(disk.groesse) + " · " + disk.art),
        disk.grund ? h("div", { class: "muted small" }, "Geschützt: " + disk.grund) : null, rows.length ? rows : h("div", { class: "muted small" }, "Leer, ohne Partition."),
        disk.formatierbar ? h("div", { class: "actions left" }, h("button", { class: "btn danger", disabled: busy, onclick: () => formatDialog(disk) }, "Löschen und formatieren …")) : null));
    });
    const oc = busy ? null : ordnerCard(d);
    if (oc) out.push(oc);
    return out;
  };
  load();
  return c;
}

// ---------- Speicher ----------
async function storagePage(token) {
  const [data, status] = await Promise.all([api("/api/storage"), api("/api/status")]);
  const reload = () => { if (token === view) route(); };
  if (token !== view) return;
  deviceBox(status);
  const volumes = data.volumes.filter(v => v.gesamt).map(v => h("tr", {}, h("td", {}, h("b", {}, v.zweck)), h("td", {}, h("code", {}, v.geraet || "–")), h("td", {}, v.format || "–"),
    h("td", {}, size(v.gesamt)), h("td", {}, size(v.belegt)), h("td", { class: "usage" }, size(v.frei), fill(percent(v.belegt, v.gesamt)))));
  const table = (head, rows) => h("div", { class: "scroll" }, h("table", {}, h("tr", {}, head.map(t => h("th", {}, t))), rows));
  let disks;
  if (data.container) disks = h("div", { class: "muted" }, "MastiffOS läuft in einem Container. Die echten Festplatten sieht nur der Host (bei Proxmox: Knoten → Disks).");
  else if (!data.laufwerke.length) disks = h("div", { class: "empty" }, "Keine Laufwerke erkannt.");
  else disks = table(["Laufwerk", "Art", "Modell", "Größe"], data.laufwerke.map(l => h("tr", {}, h("td", {}, h("code", {}, "/dev/" + l.name)), h("td", {}, l.art), h("td", {}, l.modell || "–"), h("td", {}, size(l.groesse)))));
  show(main, h("h1", {}, "Speicher"), data.datentraeger_da ? null : h("div", { class: "banner bad" }, "Das Datenlaufwerk ist nicht verfügbar."),
    card("", "Belegung", null, table(["Zweck", "Gerät", "Dateisystem", "Größe", "Belegt", "Frei"], volumes)),
    card("pane", "Laufwerke", h("span", { class: "muted small" }, "nur Anzeige, es wird nichts verändert"), disks),
    forecastCard(data.prognose), data.container ? null : disksCard(data.platten, reload),
    poolCard(data.pool, reload), data.container || !isAdmin() ? null : laufwerkCard(token));
}

// ---------- Speicher-Pool (btrfs) ----------
function poolDialog(p, reload) {
  const free = p.laufwerke.filter(d => d.zustand === "frei");
  const message = h("div", { class: "error", role: "alert" });
  const MIN = { einzeln: 1, spiegel: 2, spiegel3: 3, raid10: 4, raid5: 3, raid6: 4 };
  const modes = [
    ["spiegel", "Spiegel (zwei Platten)", "Fällt eine Platte aus, bleibt alles erhalten. Nutzbar ist die kleinere Platte."],
    ["spiegel3", "Dreifach-Spiegel (drei Platten)", "Alles liegt dreimal vor: Es dürfen zwei Platten ausfallen. Nutzbar ist die kleinste Platte."],
    ["raid10", "RAID 10 (ab vier Platten)", "Schnell und sicher: gespiegelte Paare, die zusammengefasst werden. Fällt aus jedem Paar höchstens eine Platte aus, bleibt alles erhalten. Nutzbar ist die Hälfte."],
    ["raid5", "RAID 5 (ab drei Platten)", "Eine Platte darf ausfallen, nutzbar ist alles außer einer Platte. Bei btrfs gilt RAID 5 als nicht so ausgereift wie ein Spiegel: Bei Stromausfall im Schreibvorgang kann ein Teil der Daten beschädigt werden. Nur mit Sicherung und am besten mit Notstrom (USV)."],
    ["raid6", "RAID 6 (ab vier Platten)", "Zwei Platten dürfen ausfallen, nutzbar ist alles außer zwei Platten. Gleiche Einschränkung wie bei RAID 5. Nur mit Sicherung."],
    ["einzeln", "Einzelne Platte", "Kein Schutz vor Plattenausfall."]];
  let mode = free.length >= 2 ? "spiegel" : "einzeln";
  const boxes = free.map(d => h("input", { type: "checkbox", value: d.name }));
  const radios = modes.map(([value]) => h("input", { type: "radio", name: "modus", value, disabled: free.length < MIN[value], checked: value === mode }));
  const usable = h("div", { class: "muted small" });
  const calc = () => {
    const sizes = free.filter((d, i) => boxes[i].checked).map(d => d.groesse).sort((x, y) => x - y), n = sizes.length;
    const value = !n || n < MIN[mode] ? 0 : { einzeln: sizes[n - 1], spiegel: sizes[0], spiegel3: sizes[0], raid10: Math.floor(n / 2) * sizes[0], raid5: (n - 1) * sizes[0], raid6: (n - 2) * sizes[0] }[mode];
    usable.textContent = value ? "Nutzbar: etwa " + size(value) + " (bei verschieden großen Platten zählt die kleinste)" : "Wähle mindestens " + MIN[mode] + " Laufwerke.";
  };
  const preselect = () => { boxes.forEach((b, i) => { b.checked = i < (mode === "einzeln" || mode === "spiegel" ? MIN[mode] : free.length); }); calc(); };
  radios.forEach(r => r.addEventListener("change", () => { mode = r.value; preselect(); }));
  boxes.forEach(b => b.addEventListener("change", calc));
  preselect();
  const pw = h("input", { class: "field", type: "password", autocomplete: "current-password", maxlength: 1024, required: true });
  const sure = h("input", { type: "checkbox" });
  const move = h("input", { type: "checkbox", checked: true });
  const ok = h("button", { class: "btn danger", type: "submit" }, "Pool einrichten");
  const dialog = h("dialog", { "aria-label": "Pool einrichten" });
  dialog.append(h("form", { onsubmit: async event => {
    event.preventDefault(); message.textContent = ""; ok.disabled = true;
    try {
      await api("/api/pool/einrichten", { modus: mode, laufwerke: boxes.filter(b => b.checked).map(b => b.value), verschieben: !!p.verschieben_moeglich && move.checked, verstanden: sure.checked, passwort: pw.value });
      dialog.close();
      info("Pool wird eingerichtet", h("p", {}, "Die Laufwerke werden formatiert. Das dauert einen Moment, danach startet die Oberfläche kurz neu."));
      setTimeout(reload, 8000); setTimeout(reload, 20000);
    } catch (error) { message.textContent = error.message; ok.disabled = false; }
  } }, h("h2", {}, "Speicher-Pool einrichten"),
    h("p", { class: "muted" }, "Der Pool wird dein Datenlaufwerk. Alle Daten auf den gewählten Laufwerken werden gelöscht."),
    h("div", { class: "choices" }, modes.map(([value, label, hint], i) => h("label", { class: "choice-row" }, radios[i], h("span", {}, h("b", {}, label), h("br"), h("span", { class: "muted small" }, hint))))),
    h("div", { class: "label" }, h("span", {}, "Laufwerke"), usable, free.map((d, i) => h("label", { class: "choice-row" }, boxes[i], h("span", {}, h("b", {}, "/dev/" + d.name), " · " + size(d.groesse) + " · " + (d.modell || d.art))))),
    p.verschieben_moeglich ? h("label", { class: "choice-row" }, move, h("span", {}, h("b", {}, "Vorhandene Dateien auf den Pool kopieren"), h("br"), h("span", { class: "muted small" }, "Freigaben und Anmeldung sind währenddessen kurz nicht erreichbar. Klappt das Kopieren nicht, bleibt alles wie es war."))) : null,
    h("label", { class: "choice-row" }, sure, h("span", {}, "Ich weiß, dass alle Daten auf diesen Laufwerken gelöscht werden.")),
    h("label", { class: "label" }, h("span", {}, "Zur Bestätigung dein Passwort"), pw), message,
    h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Abbrechen"), ok)));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}
function oldCopyDialog(old, reload) {
  const message = h("div", { class: "error", role: "alert" });
  const sure = h("input", { type: "checkbox" });
  const pw = h("input", { class: "field", type: "password", autocomplete: "current-password", maxlength: 1024, required: true });
  const ok = h("button", { class: "btn danger", type: "submit" }, "Alte Kopie löschen");
  const dialog = h("dialog", { "aria-label": "Alte Kopie löschen" });
  dialog.append(h("form", { onsubmit: async event => {
    event.preventDefault(); message.textContent = ""; ok.disabled = true;
    try {
      await api("/api/pool/altkopie-loeschen", { verstanden: sure.checked, passwort: pw.value });
      dialog.close();
      info("Alte Kopie wird gelöscht", h("p", {}, "Das kann bei vielen Daten etwas dauern. Das Ergebnis siehst du hier auf der Karte."));
      setTimeout(reload, 6000); setTimeout(reload, 20000);
    } catch (error) { message.textContent = error.message; ok.disabled = false; }
  } }, h("h2", {}, "Alte Kopie löschen"),
    h("p", { class: "muted" }, "Auf dem Systemlaufwerk liegt noch die alte Kopie deiner Dateien (" + size(old.bytes) + "). Sie wird nur gelöscht, wenn jede ihrer Dateien auch im Pool vorhanden ist. Das Löschen lässt sich nicht rückgängig machen."),
    h("label", { class: "choice-row" }, sure, h("span", {}, "Ich habe geprüft, dass meine Dateien im Pool vollständig sind.")),
    h("label", { class: "label" }, h("span", {}, "Zur Bestätigung dein Passwort"), pw), message,
    h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Abbrechen"), ok)));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}
function poolChangeDialog(p, reload, replace) {
  const free = p.laufwerke.filter(d => d.zustand === "frei");
  const members = (p.pool.geraete || []).filter(g => g.devid != null);
  const message = h("div", { class: "error", role: "alert" });
  const target = h("select", { class: "field" }, free.map(d => h("option", { value: d.name }, "/dev/" + d.name + " · " + size(d.groesse) + " · " + (d.modell || d.art))));
  const old = h("select", { class: "field" }, members.map(g => h("option", { value: g.devid }, g.pfad + " (" + size(g.groesse) + ")" + (g.fehlt ? " – fehlt" : ""))));
  const canMirror = !replace && p.pool.modus === "einzeln";
  const mirror = h("input", { type: "checkbox", checked: canMirror });
  const sure = h("input", { type: "checkbox" });
  const pw = h("input", { class: "field", type: "password", autocomplete: "current-password", maxlength: 1024, required: true });
  const ok = h("button", { class: "btn danger", type: "submit" }, replace ? "Laufwerk ersetzen" : "Laufwerk hinzufügen");
  const dialog = h("dialog", { "aria-label": replace ? "Laufwerk ersetzen" : "Laufwerk hinzufügen" });
  dialog.append(h("form", { onsubmit: async event => {
    event.preventDefault(); message.textContent = ""; ok.disabled = true;
    try {
      if (replace) await api("/api/pool/ersetzen", { devid: Number(old.value), laufwerk: target.value, verstanden: sure.checked, passwort: pw.value });
      else await api("/api/pool/hinzufuegen", { laufwerk: target.value, spiegeln: canMirror && mirror.checked, verstanden: sure.checked, passwort: pw.value });
      dialog.close();
      info(replace ? "Austausch läuft" : "Laufwerk wird hinzugefügt", h("p", {}, "Das kann bei vielen Daten Stunden dauern. Du kannst das NAS währenddessen weiter nutzen. Den Fortschritt siehst du hier auf der Karte."));
      setTimeout(reload, 6000); setTimeout(reload, 20000);
    } catch (error) { message.textContent = error.message; ok.disabled = false; }
  } }, h("h2", {}, replace ? "Laufwerk ersetzen" : "Laufwerk hinzufügen"),
    h("p", { class: "muted" }, replace ? "Das alte Laufwerk wird durch das neue ersetzt, die Daten werden kopiert. Das neue Laufwerk muss mindestens so groß sein." : "Das neue Laufwerk wird dem Pool hinzugefügt. Alle Daten darauf werden gelöscht."),
    replace ? h("label", { class: "label" }, h("span", {}, "Dieses Laufwerk ersetzen"), old) : null,
    h("label", { class: "label" }, h("span", {}, "Neues Laufwerk"), target),
    canMirror ? h("label", { class: "choice-row" }, mirror, h("span", {}, h("b", {}, "Als Spiegel einrichten"), h("br"), h("span", { class: "muted small" }, "Alle Daten werden doppelt gespeichert. Fällt eine Platte aus, bleibt alles erhalten."))) : null,
    h("label", { class: "choice-row" }, sure, h("span", {}, "Ich weiß, dass alle Daten auf dem neuen Laufwerk gelöscht werden.")),
    h("label", { class: "label" }, h("span", {}, "Zur Bestätigung dein Passwort"), pw), message,
    h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => dialog.close() }, "Abbrechen"), ok)));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}
function poolCard(p, reload) {
  if (p.container) return card("", "Speicher-Pool", null, h("div", { class: "muted" }, p.grund));
  const state = { gesund: ["Gesund", "good"], auffaellig: ["Auffällig", "warn"], eingeschraenkt: ["Eingeschränkt", "bad"] };
  const body = [];
  if (p.letzte && Date.now() / 1000 - p.letzte.zeit < 86400) body.push(h("div", { class: "banner" + (p.letzte.ok ? "" : " bad") }, icon("alert"), h("span", {}, p.letzte.meldung)));
  if (p.pool) {
    const pl = p.pool, [text, level] = state[pl.zustand] || ["Unbekannt", ""];
    const scrub = pl.pruefung || {};
    body.push(kv("Zustand", text), kv("Betriebsart", { spiegel: "Spiegel", spiegel3: "Dreifach-Spiegel", raid10: "RAID 10", raid5: "RAID 5", raid6: "RAID 6" }[pl.modus] || "Einzelne Platte"),
      kv("Laufwerke", (pl.geraete || []).map(g => g.pfad + " (" + size(g.groesse) + ")" + (g.fehlt ? " – fehlt" : "")).join(", ") || "–"),
      kv("Letzte Prüfung", scrub.zustand === "laeuft" ? "läuft gerade" : scrub.zustand === "nie" ? "noch nie" : scrub.fehler ? scrub.fehler + " Fehler gefunden" : "ohne Fehler"));
    const bal = pl.ausgleich || {}, rep = pl.austausch || {};
    const stop = (what, title, text) => h("button", { class: "btn", onclick: () => askForm({ title, text, confirm: "Ja, abbrechen", danger: true, fields: [],
      action: async () => { await api("/api/pool/abbrechen", { was: what }); setTimeout(reload, 4000); } }) }, title);
    if (bal.laeuft) body.push(kv("Spiegel wird aufgebaut", bal.text || "läuft"), stop("ausgleich", "Spiegelaufbau abbrechen", "Bereits gespiegelte Daten bleiben. Der Pool bleibt benutzbar, ist aber nicht überall doppelt gesichert."));
    if (rep.zustand === "laeuft") body.push(kv("Austausch", rep.prozent != null ? rep.prozent + " % kopiert" : "läuft"), stop("austausch", "Austausch abbrechen", "Das alte Laufwerk bleibt im Pool, das neue wird nicht benutzt. Du kannst den Austausch später neu starten."));
    if (rep.zustand === "abgebrochen") body.push(kv("Letzter Austausch", "abgebrochen" + (rep.prozent != null ? " bei " + rep.prozent + " %" : "")));
    if (p.altkopie) body.push(kv("Alte Kopie auf dem Systemlaufwerk", size(p.altkopie.bytes)), h("div", { class: "actions left" }, h("button", { class: "btn", disabled: !!(bal.laeuft || rep.zustand === "laeuft"), onclick: () => oldCopyDialog(p.altkopie, reload) }, "Alte Kopie löschen …")));
    if (pl.fehlend) body.push(h("div", { class: "banner bad" }, icon("alert"), h("span", {}, "Ein Laufwerk fehlt. Deine Daten sind noch da, aber nicht mehr voll gesichert. Sichere sie und ersetze das Laufwerk.")));
    else if (pl.zustand === "auffaellig") body.push(h("div", { class: "banner" }, icon("alert"), h("span", {}, "Der Pool meldet Fehler. Starte eine Prüfung und sieh dir die SMART-Werte der Platten an.")));
    body.push(h("div", { class: "actions left" }, h("button", { class: "btn", disabled: scrub.zustand === "laeuft", onclick: async () => { try { await api("/api/pool/pruefen", {}); toast("Prüfung angefordert."); setTimeout(reload, 4000); } catch (error) { report(error); } } }, "Prüfung starten"),
      h("button", { class: "btn", disabled: !p.aendern_moeglich || ["spiegel3", "raid10", "raid5", "raid6"].includes(pl.modus), title: p.aendern_grund || (["spiegel3", "raid10", "raid5", "raid6"].includes(pl.modus) ? "Bei diesem Verbund noch nicht möglich. Ersetzen geht." : ""), onclick: () => poolChangeDialog(p, reload, false) }, "Laufwerk hinzufügen …"),
      h("button", { class: "btn", disabled: !p.aendern_moeglich, title: p.aendern_grund || "", onclick: () => poolChangeDialog(p, reload, true) }, "Laufwerk ersetzen …")),
      p.aendern_grund ? h("p", { class: "muted small" }, p.aendern_grund) : null,
      h("p", { class: "muted small" }, "Speichergrenzen folgen in einer späteren Version."));
    return card("", "Speicher-Pool", h("span", { class: "tag " + level }, text), body);
  }
  const free = p.laufwerke.filter(d => d.zustand === "frei");
  body.push(h("p", { class: "muted" }, free.length ? "Freie, leere Laufwerke: " + free.map(d => "/dev/" + d.name + " (" + size(d.groesse) + ")").join(", ") + "." : "Keine freien Laufwerke gefunden."));
  if (p.grund && !p.verschieben_moeglich) body.push(h("div", { class: "muted small" }, p.grund));
  if (p.verschieben_moeglich) body.push(h("div", { class: "muted small" }, "Im Datenordner liegen schon Dateien. Beim Einrichten können sie auf den Pool kopiert werden."));
  body.push(h("div", { class: "actions left" }, h("button", { class: "btn primary", disabled: !(p.einrichten_moeglich || p.verschieben_moeglich), onclick: () => poolDialog(p, reload) }, "Pool einrichten …")));
  return card("", "Speicher-Pool", h("span", { class: "muted small" }, "noch keiner"), body);
}

// ---------- Einstellungen und Updates ----------
function remember(key) { try { return sessionStorage.getItem(key); } catch { return null; } }
function forget(key) { try { sessionStorage.removeItem(key); } catch { /* egal */ } }
function waitForUpdate(version, previous) {
  clearInterval(timer);
  const text = h("p", { class: "muted" }, "Die Datei wird geprüft und installiert.");
  const overlay = h("div", { class: "overlay", role: "alertdialog", "aria-label": "Update läuft" }, h("div", { class: "card" }, h("h2", {}, "Update auf " + version + " läuft"),
    h("progress", { "aria-label": "Update läuft" }), text, h("p", { class: "muted small" }, "Bitte Gerät nicht ausschalten."),
    h("button", { class: "btn", onclick: () => location.reload() }, "Seite neu laden")));
  document.querySelectorAll(".overlay").forEach(n => n.remove());
  document.body.append(overlay);
  let busy = false, wasDown = false, downSince = 0;
  const started = Date.now();
  const reload = () => {
    try { sessionStorage.setItem("basalt-update", "1"); } catch { /* ohne Hinweis */ }
    clearInterval(poll); location.reload();
  };
  const check = async () => {
    if (!overlay.isConnected) return clearInterval(poll);
    if (busy) return;
    busy = true;
    try {
      const session = await (await fetch("/api/session", { cache: "no-store", signal: AbortSignal.timeout(4000) })).json();
      // Der Dienst war weg und ist wieder da (oder die Sitzung ist weg): neu laden, dann erscheint die Anmeldung
      if (!session.angemeldet || wasDown) return reload();
      const u = await (await fetch("/api/updates", { cache: "no-store", signal: AbortSignal.timeout(4000) })).json();
      if (!u.laeuft) {
        clearInterval(poll); overlay.remove(); route();
        if (!u.stand || u.stand.zeit === previous) toast("Der Update-Dienst hat nicht reagiert.", true);
      }
    } catch {
      if (!wasDown) downSince = Date.now();
      wasDown = true; text.textContent = "MastiffOS startet neu …";
      if (Date.now() - downSince > 45000) return reload();       // Sicherheitsnetz: nach 45 s Ausfall selbst neu laden
      if (Date.now() - started > 240000) text.textContent = "Das dauert länger als üblich. Lade die Seite neu, sobald das Gerät erreichbar ist.";
    }
    finally { busy = false; }
  };
  const poll = setInterval(check, 1500);
}
async function settings(token) {
  const [u, status, sec, mail, netz, ts, wg, pk] = await Promise.all([api("/api/updates"), api("/api/status"), api("/api/security"), api("/api/mail"), api("/api/netz").catch(() => null), api("/api/tailscale").catch(() => null), api("/api/wireguard").catch(() => null), api("/api/paket").catch(() => null)]);
  if (token !== view) return;
  deviceBox(status);
  // kein accept-Filter: auf iPad und iPhone wäre die .sh-Datei sonst ausgegraut; der Server prüft die Signatur
  const picker = h("input", { type: "file", hidden: true });
  const message = h("div", { class: "error", role: "alert" });
  const choose = h("button", { class: "btn" + (u.bereit ? "" : " primary"), onclick: () => picker.click() }, icon("upload"), u.bereit ? "Andere Datei wählen" : "Update-Datei auswählen");
  picker.addEventListener("change", async () => {
    const file = picker.files[0];
    if (!file) return;
    choose.disabled = true; message.className = "muted"; message.textContent = "Datei wird übertragen und geprüft …";
    try {
      const response = await fetch("/api/updates/upload", { method: "POST", headers: { "X-Basalt": "1" }, body: file });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401) return showLogin();
      if (!response.ok) throw new Error(data.fehler || "Fehler " + response.status);
      route();
    } catch (error) { message.className = "error"; message.textContent = error.message || "Übertragung fehlgeschlagen."; choose.disabled = false; picker.value = ""; }
  });
  const last = u.stand && u.stand.zustand !== "laeuft" ? h("div", { class: "banner " + (u.stand.zustand === "fertig" ? "good" : "bad") }, icon(u.stand.zustand === "fertig" ? "check" : "alert"),
    h("span", {}, u.stand.meldung + " (" + when(u.stand.zeit) + ")")) : null;
  const ready = u.bereit ? h("div", { class: "ready" }, h("b", {}, "Version " + u.bereit.version + " ist bereit"), h("div", { class: "muted small" }, "Signatur geprüft. Beim Installieren wird sie noch einmal geprüft."),
    u.bereit.neu.length ? h("ul", {}, u.bereit.neu.map(n => h("li", {}, n))) : null,
    h("div", { class: "actions left" }, h("button", { class: "btn primary", onclick: () => ask({ title: "Version " + u.bereit.version + " installieren?",
      text: "MastiffOS startet kurz neu, danach meldest du dich neu an. Laufende Übertragungen brechen ab. Zur Bestätigung dein Passwort:", value: "", type: "password", confirm: "Jetzt installieren",
      action: async passwort => { await api("/api/updates/install", { passwort }); setTimeout(() => waitForUpdate(u.bereit.version, u.stand ? u.stand.zeit : null), 0); } }) }, "Jetzt installieren"),
      h("button", { class: "btn", onclick: async () => { try { await api("/api/updates/discard", {}); route(); } catch (error) { report(error); } } }, "Verwerfen"))) : null;
  const search = u.suche;
  const searchButton = h("button", { class: "btn", onclick: async () => {
    searchButton.disabled = true; searchButton.textContent = "Suche läuft …";
    try { await api("/api/updates/search", {}); } catch (error) { report(error); }
    if (token === view) route();
  } }, icon("search", 16), "Jetzt suchen");
  const seen = search.erfolg ? "Zuletzt erfolgreich gesucht: " + when(search.erfolg) : "Noch nie erfolgreich gesucht.";
  let found = null;
  if (search.zustand === "neu" && !(u.bereit && u.bereit.version === search.angebot.version)) {
    const load = h("button", { class: "btn primary", onclick: async () => {
      load.disabled = true; load.textContent = "Wird geladen und geprüft …";
      try { await api("/api/updates/download", {}); if (token === view) route(); }
      catch (error) { report(error); load.disabled = false; load.textContent = "Herunterladen"; }
    } }, "Herunterladen");
    found = h("div", { class: "ready" }, h("b", {}, "MastiffOS " + search.angebot.version + " ist verfügbar"),
      h("div", { class: "muted small" }, seen + (search.fehler ? " · Letzter Versuch: " + search.fehler : "")),
      search.angebot.neu.length ? h("ul", {}, search.angebot.neu.map(n => h("li", {}, n))) : null, h("div", { class: "actions left" }, load));
  } else if (search.zustand === "aktuell") {
    found = h("div", { class: "banner good" }, icon("check"), h("span", {}, (search.veroeffentlicht === u.installiert ? u.installiert + " ist die neueste Version. " : "Keine neuere Version veröffentlicht. ") + seen));
  } else if (search.zustand === "unbekannt") {
    found = h("div", { class: "banner" }, icon("alert"), h("span", {}, (search.fehler || "Ob es eine neuere Version gibt, ist nicht bekannt.") + " " + seen));
  }
  const auto = h("div", { class: "autorow" }, toggle("Täglich automatisch suchen", search.auto, async () => { try { await api("/api/updates/auto", { an: !search.auto }); } catch (error) { report(error); } if (token === view) route(); }),
    h("span", {}, "Täglich automatisch suchen"));
  const how = () => info("So funktionieren Updates", h("ul", { class: "limits" },
    h("li", {}, "MastiffOS fragt bei GitHub nach der neuesten Veröffentlichung. GitHub sieht dabei deine Internetadresse; Dateien, Namen oder eine Gerätekennung werden nicht gesendet."),
    h("li", {}, "Angenommen werden nur neuere Versionen mit gültiger Signatur. Installiert wird erst nach deinem Passwort."),
    h("li", {}, "Deine Dateien und Einstellungen bleiben erhalten. Startet die neue Version nicht, wird die alte wiederhergestellt."),
    h("li", {}, "Ohne Internet: Update-Datei auf dieses Gerät laden und unten auswählen.")));
  show(main, h("h1", { class: "fithide" }, "Einstellungen"), h("div", { class: "row" },
    card("w2", "Updates", h("span", { class: "muted small" }, "installiert: MastiffOS " + u.installiert), last, ready, found,
      auto, h("div", { class: "actions left" }, searchButton, choose, picker, h("button", { class: "btn", onclick: how }, "Wie funktioniert das?")), message),
    card("w1", "System", null, kv("Rechnername", status.hostname), kv("Adresse", status.adresse || "–"), kv("Modell", status.geraet.name), kv("Version", status.version),
      netz ? kv("Zeitzone", netz.zeitzone || "–") : null,
      netz ? h("div", { class: "actions left" }, h("button", { class: "btn", onclick: () => netzDialog(netz, () => setTimeout(route, 4000)) }, "Name und Zeit ändern"),
        h("button", { class: "btn", onclick: () => wizard(status) }, "Einrichtungsassistent")) : null,
      h("a", { class: "small", href: "#konto" }, "Eigenes Passwort ändern"),
      h("div", { class: "sponsorrow" }, sponsorLink(), h("span", { class: "muted small" }, "MastiffOS ist ein privates Projekt. Danke!")),
      h("div", { class: "muted small" }, "Passwort des Hauptadministrators vergessen: auf dem Server „basalt-passwort“ ausführen."))),
    h("div", { class: "row quad" }, securityCard(sec), backupCard(), powerCard(status), mailCard(mail)),
    ts || wg ? h("div", { class: "row" }, ts ? tailscaleCard(ts, pk) : null, wg ? wireguardCard(wg, pk) : null) : null);
  if (u.laeuft) waitForUpdate(u.bereit ? u.bereit.version : "neue Version", null);
}

// ---------- Sicherheit, Sicherung, Neustart, E-Mail, Protokoll ----------
const CA_URL = "/mastiffos-zertifikat.crt";
function trustHelp(fingerprint) {
  const step = (title, ...lines) => h("li", {}, h("b", {}, title), h("ul", { class: "limits" }, lines.map(l => h("li", {}, l))));
  info("Dem Zertifikat vertrauen",
    h("p", { class: "muted" }, "MastiffOS verschlüsselt mit einem eigenen Zertifikat. Dein Browser kennt es nicht und warnt deshalb. Wenn du das Zertifikat einmal installierst, verschwindet die Warnung."),
    h("p", {}, h("a", { class: "btn primary", href: CA_URL, download: "mastiffos-zertifikat.crt" }, icon("download", 16), "Zertifikat herunterladen")),
    fingerprint ? h("div", {}, h("div", { class: "muted small" }, "Fingerabdruck (SHA-256). Er muss beim Installieren übereinstimmen:"), h("div", { class: "fp" }, fingerprint)) : null,
    h("ol", { class: "limits" },
      step("Windows", "Datei öffnen → „Zertifikat installieren“ → „Lokaler Computer“ → „Alle Zertifikate in folgendem Speicher speichern“ → „Vertrauenswürdige Stammzertifizierungsstellen“.", "Browser danach neu starten."),
      step("Mac", "Datei doppelklicken → Schlüsselbund „System“ → Zertifikat öffnen → „Vertrauen“ → „Immer vertrauen“."),
      step("iPhone / iPad", "Datei in Safari laden und „Zulassen“ wählen → Einstellungen → „Profil geladen“ → Installieren.", "Danach: Einstellungen → Allgemein → Info → Zertifikatsvertrauenseinstellungen → MastiffOS einschalten."),
      step("Firefox", "Einstellungen → Datenschutz & Sicherheit → Zertifikate anzeigen → Zertifizierungsstellen → Importieren.")),
    h("p", { class: "muted small" }, "Das Zertifikat darf nur für diesen Rechner und private Adressen im Heimnetz unterschreiben. Den geheimen Schlüssel dazu verlässt das Gerät nie."));
}
function installRow(paket, pk, label) {
  const busy = pk && pk.laeuft;
  const mine = pk && pk.paket === paket;
  const start = () => ask({ title: label + " installieren?",
    text: paket === "dokumente-ocr" ? "Das NAS installiert die Pakete „poppler-utils“, „tesseract-ocr“ und „tesseract-ocr-deu“ aus der Paketquelle deines Systems (etwa 100 MB, ein bis zwei Minuten). Danach liest MastiffOS Text aus PDFs und Fotos. Zur Bestätigung dein Passwort:"
      : paket === "tailscale" ? "Das NAS lädt das Installationsskript von tailscale.com, richtet die Paketquelle ein und installiert Tailscale. Das dauert etwa eine Minute. Zur Bestätigung dein Passwort:"
      : "Das NAS installiert das Paket „wireguard-tools“ aus der Paketquelle deines Systems. Das dauert etwa eine Minute. Zur Bestätigung dein Passwort:",
    value: "", type: "password", confirm: "Installieren",
    action: async passwort => { await api("/api/paket", { paket, passwort }); setTimeout(route, 1500); } });
  const progress = busy && mine ? h("div", { class: "run instprog" }, h("div", { class: "jobhead" }, h("span", { class: "inststep" }, pk.schritt || "Wird vorbereitet"), h("b", { class: "instpct" }, pk.prozent + " %")),
    h("progress", { max: 100, value: pk.prozent, "aria-label": "Fortschritt der Installation" }),
    h("div", { class: "muted small" }, "Das Fenster kann offen bleiben, die Installation läuft auf dem NAS weiter.")) : busy ? h("div", { class: "muted small" }, "Es wird gerade ein anderes Paket installiert. Bitte warten.") : null;
  if (busy) watchInstall();
  return [progress,
    !busy && mine && pk.ok === false && pk.meldung ? h("div", { class: "banner bad" }, icon("alert"), h("span", {}, pk.meldung)) : null,
    h("div", { class: "actions left" }, h("button", { class: "btn primary", disabled: !!busy, onclick: start }, busy ? (mine ? "Installiert …" : "Bitte warten …") : "Jetzt installieren"))];
}
let installWatch = null;
function watchInstall() {
  if (installWatch) return;
  let rounds = 0, seen = false;
  installWatch = setInterval(async () => {
    const state = await api("/api/paket").catch(() => null);
    rounds++;
    if (state && state.laeuft && state.link && !document.querySelector(".loginbox")) { route(); return; }
    if (state && state.laeuft) {
      seen = true;
      document.querySelectorAll(".instprog").forEach(box => {
        const bar = box.querySelector("progress[value]"), pct = box.querySelector(".instpct"), step = box.querySelector(".inststep");
        if (bar) bar.value = state.prozent;
        if (pct) pct.textContent = state.prozent + " %";
        if (step) step.textContent = state.schritt || "";
      });
    } else if (state && (seen || rounds > 3) || rounds > 600) {
      clearInterval(installWatch); installWatch = null; route();
    }
  }, 2000);
}
function tunHelp(info) {
  if (info.tun !== false) return null;
  const lxc = info.container === "lxc";
  const commands = "echo \"lxc.cgroup2.devices.allow: c 10:200 rwm\" >> /etc/pve/lxc/ID.conf\necho \"lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file\" >> /etc/pve/lxc/ID.conf\npct reboot ID";
  const box = h("pre", { class: "conf" }, commands);
  const copy = () => navigator.clipboard.writeText(commands).then(() => toast("Befehle kopiert. „ID“ durch die Nummer des Containers ersetzen."), () => toast("Kopieren ging nicht. Bitte markieren und kopieren.", true));
  return h("div", { class: "banner bad tunhelp" }, icon("alert"), h("div", {},
    h("b", {}, "Diesem System fehlt die Netzwerk-Schnittstelle /dev/net/tun."),
    h("p", {}, lxc ? "MastiffOS läuft in einem Container (zum Beispiel LXC unter Proxmox). Die Schnittstelle kann nur der Rechner darüber freigeben, nicht MastiffOS selbst."
      : "Ohne sie startet Tailscale nicht. Läuft MastiffOS in einem Container oder einer virtuellen Maschine, muss der Gastgeber sie freigeben."),
    h("p", {}, "In Proxmox: Container → Ressourcen → Hinzufügen → Device Passthrough → „/dev/net/tun“, dann den Container neu starten. Oder in der Shell des Proxmox-Rechners (nicht im Container), „ID“ durch die Nummer des Containers ersetzen:"),
    box, h("div", { class: "actions left" }, navigator.clipboard ? h("button", { class: "btn", onclick: copy }, icon("copy", 16), "Befehle kopieren") : null)));
}
function loginRow(pk) {
  const busy = pk && pk.laeuft, mine = pk && pk.paket === "tailscale-anmeldung";
  const start = () => ask({ title: "Bei Tailscale anmelden?",
    text: "Das NAS erzeugt einen Anmeldelink. Du öffnest ihn auf irgendeinem Gerät, meldest dich bei Tailscale an und bestätigst das NAS. Zur Bestätigung dein Passwort:",
    value: "", type: "password", confirm: "Anmeldung starten",
    action: async passwort => { await api("/api/paket", { paket: "tailscale-anmeldung", passwort }); setTimeout(route, 1500); } });
  if (busy) watchInstall();
  if (busy && mine) return [h("div", { class: "run instprog" }, h("div", { class: "jobhead" }, h("span", { class: "inststep" }, pk.schritt || "Wird gestartet")),
      pk.link ? h("div", { class: "loginbox" }, h("a", { class: "btn primary", href: pk.link, target: "_blank", rel: "noopener" }, "Anmeldeseite öffnen"),
        pk.qr ? drawQr(pk.qr) : null, h("div", { class: "fp" }, pk.link)) : h("progress", { "aria-label": "Warten" }),
      h("div", { class: "muted small" }, "Nach der Anmeldung bei Tailscale aktualisiert sich diese Karte von selbst (bis zu 10 Minuten Zeit).")),
    h("div", { class: "actions left" }, h("button", { class: "btn primary", disabled: true }, "Anmeldung läuft …"))];
  return [mine && pk.ok === false && pk.meldung ? h("div", { class: "banner bad" }, icon("alert"), h("span", {}, pk.meldung)) : null,
    h("div", { class: "actions left" }, h("button", { class: "btn primary", disabled: !!busy, onclick: start }, "Bei Tailscale anmelden"))];
}
function tailscaleCard(t, pk) {
  const toggle = () => ask({ title: t.aktiv ? "Tailscale-Zugang ausschalten?" : "Tailscale-Zugang einschalten?",
    text: t.aktiv ? "Geräte in deinem Tailnet kommen dann nicht mehr auf die Oberfläche. Zur Bestätigung dein Passwort:"
      : "Alle Geräte in deinem Tailnet können danach die Anmeldeseite erreichen, auch von unterwegs. Prüfe in Tailscale, wer in deinem Tailnet ist. Zur Bestätigung dein Passwort:",
    value: "", type: "password", confirm: t.aktiv ? "Ausschalten" : "Einschalten",
    action: async passwort => { await api("/api/tailscale", { aktiv: !t.aktiv, passwort }); setTimeout(route, 300); } });
  // 0.40: ein Status-Punkt mit Wort statt eines Kastens; die Erklärung steht klein darunter
  const dot = !t.installiert ? statusDot("off", "nicht installiert") : t.tun === false ? statusDot("bad", "nicht verfügbar") : !t.laeuft ? statusDot("warn", "nicht angemeldet") : t.aktiv ? statusDot("ok", "läuft") : statusDot("off", "aus");
  const state = !t.installiert ? h("div", { class: "muted small" }, "Tailscale ist auf diesem NAS nicht installiert. Installiere es mit dem Knopf unten und melde das NAS danach mit dem Knopf „Bei Tailscale anmelden“ an.")
    : !t.laeuft && t.tun === false ? null
    : !t.laeuft ? h("div", { class: "muted small" }, "Tailscale ist installiert, aber noch nicht angemeldet. Melde das NAS mit dem Knopf unten bei deinem Konto an.")
    : null;
  const https = t.https || {};
  const retry = async () => { await api("/api/tailscale/zertifikat", {}); toast("Das NAS fragt Tailscale erneut. Das dauert bis zu einer Minute."); setTimeout(route, 20000); };
  const cert = !(t.aktiv && t.laeuft) ? null
    : https.ok ? h("div", { class: "banner good" }, icon("check"), h("span", {}, "Gültiges Zertifikat von Tailscale (Let's Encrypt)" + (https.ablauf ? ", erneuert sich selbst, aktuell bis " + day(https.ablauf) : "") + ". Unter der Tailscale-Adresse warnt kein Browser."))
    : h("div", { class: "banner" }, icon("alert"), h("div", {},
        h("p", {}, https.meldung || "Für die Tailscale-Adresse holt das NAS ein öffentlich gültiges Zertifikat. Dafür in der Tailscale-Verwaltung unter DNS „MagicDNS“ und „HTTPS Certificates“ einschalten."),
        h("p", { class: "small" }, "Bis dahin warnt der Browser dort einmal; die Verbindung ist durch Tailscale trotzdem verschlüsselt."),
        h("div", { class: "actions left" }, h("a", { class: "btn", href: "https://login.tailscale.com/admin/dns", target: "_blank", rel: "noopener" }, "Tailscale-Verwaltung öffnen"),
          h("button", { class: "btn", onclick: retry }, "Erneut versuchen"))));
  return card("w2", "Zugang über Tailscale", dot, state, kv("Zugang", t.aktiv ? "an" : "aus"),
    t.laeuft && t.name ? kv("Name im Tailnet", t.name) : null,
    t.laeuft && t.adressen.length ? kv("Adressen", t.adressen.join(", ")) : null,
    t.aktiv && t.laeuft && t.name ? h("div", { class: "muted small" }, "Adresse zum Verbinden: https://" + t.name + ":8443") : null,
    cert,
    !t.installiert ? installRow("tailscale", pk, "Tailscale") : null,
    tunHelp(t),
    t.installiert && !t.laeuft && t.tun !== false ? loginRow(pk) : null,
    t.installiert && (t.laeuft || t.aktiv) ? h("div", { class: "actions left" }, h("button", { class: "btn" + (t.aktiv ? "" : " primary"), onclick: toggle }, t.aktiv ? "Ausschalten" : "Einschalten")) : null,
    h("div", { class: "muted small" }, "Standardmäßig aus. Der Zugang gilt nur für Geräte in deinem eigenen Tailnet. Nicht mit „Tailscale Funnel“ ins offene Internet stellen. Auch WebDAV, SFTP, NFS und Samba sind dann über die Tailscale-Adresse erreichbar, soweit ihre Einstellungen es zulassen."));
}
function wireguardCard(w, pk) {
  const pw = { value: "", type: "password" };
  const settings = (aktiv, adresse, port) => async passwort => { await api("/api/wireguard/einstellung", { aktiv, adresse, port, passwort }); setTimeout(route, 300); };
  const enable = () => askForm({ title: "WireGuard einschalten", confirm: "Einschalten",
    text: "Geräte mit WireGuard-Profil erreichen dann dieses NAS von unterwegs, aber nicht dein übriges Heimnetz. Auf dem Router muss der UDP-Port an dieses NAS weitergeleitet werden.",
    fields: [{ key: "adresse", label: "Adresse deines Routers von außen (z. B. DynDNS-Name)", value: w.adresse, max: 120, auto: "off" },
      { key: "port", label: "UDP-Port", value: String(w.port), max: 5 },
      { key: "passwort", label: "Dein Passwort zur Bestätigung", type: "password", auto: "current-password" }],
    action: v => settings(true, v.adresse.trim(), parseInt(v.port, 10) || 0)(v.passwort) });
  const disable = () => ask({ title: "WireGuard ausschalten?", text: "Alle gekoppelten Geräte verlieren den Zugang. Zur Bestätigung dein Passwort:", ...pw, confirm: "Ausschalten", action: settings(false, w.adresse, w.port) });
  const addDevice = () => askForm({ title: "Gerät hinzufügen", confirm: "Profil erstellen",
    text: "Der geheime Schlüssel des Geräts wird nur jetzt angezeigt und nicht auf dem NAS gespeichert.",
    fields: [{ key: "name", label: "Gerätename (z. B. iPhone Anna)", max: 40 }, { key: "passwort", label: "Dein Passwort zur Bestätigung", type: "password", auto: "current-password" }],
    action: async v => { const d = await api("/api/wireguard/geraet", { name: v.name, passwort: v.passwort }); setTimeout(route, 300); deviceDialog(d); } });
  const remove = d => ask({ title: "„" + d.name + "“ entfernen?", text: "Das Gerät verliert sofort den Zugang. Zur Bestätigung dein Passwort:", ...pw, confirm: "Entfernen", danger: true,
    action: async passwort => { await api("/api/wireguard/geraet/loeschen", { id: d.id, passwort }); setTimeout(route, 300); } });
  const dot = !w.installiert ? statusDot("off", "nicht installiert") : w.aktiv && !w.laeuft ? statusDot("warn", "startet …") : w.aktiv ? statusDot("ok", "läuft") : statusDot("off", "aus");
  const state = !w.installiert ? h("div", { class: "muted small" }, "WireGuard ist auf diesem NAS nicht installiert (Paket „wireguard-tools“). " + w.meldung)
    : w.aktiv && !w.laeuft ? h("div", { class: "muted small" }, "WireGuard wird gestartet … " + w.meldung) : null;
  const list = w.geraete.map(d => h("div", { class: "kv" }, h("span", {}, d.name + " (" + d.ip + ")"),
    h("span", { class: "muted small" }, d.handshake ? "zuletzt verbunden: " + when(d.handshake) : "noch nie verbunden"),
    h("button", { class: "btn", onclick: () => remove(d) }, "Entfernen")));
  return card("w2", "Zugang über WireGuard", dot, state, kv("Zugang", w.aktiv ? "an" : "aus"),
    w.aktiv ? kv("Von außen erreichbar unter", w.adresse + ":" + w.port + " (UDP)") : null,
    w.aktiv && w.laeuft ? h("div", { class: "muted small" }, "Im VPN öffnest du: https://" + w.server_adresse + ":8443") : null,
    list,
    !w.installiert ? installRow("wireguard", pk, "WireGuard") : null,
    w.installiert ? h("div", { class: "actions left" }, h("button", { class: "btn" + (w.aktiv ? "" : " primary"), onclick: w.aktiv ? disable : enable }, w.aktiv ? "Ausschalten" : "Einschalten"),
      w.aktiv ? h("button", { class: "btn primary", disabled: !w.bereit, onclick: addDevice }, "Gerät hinzufügen") : null) : null,
    h("div", { class: "muted small" }, "Standardmäßig aus. Die Geräte erreichen nur dieses NAS, kein weiteres Gerät im Heimnetz. Der Zertifikatsname passt zur VPN-Adresse nicht; die Verbindung ist durch WireGuard trotzdem verschlüsselt."));
}
function deviceDialog(d) {
  const dialog = h("dialog", { "aria-label": "WireGuard-Profil" });
  const url = URL.createObjectURL(new Blob([d.konfiguration], { type: "text/plain" }));
  const file = "mastiffos-" + d.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") + ".conf";
  dialog.append(h("h2", {}, "Profil für „" + d.name + "“"),
    h("p", { class: "muted" }, "Scanne den Code in der WireGuard-App (Tunnel hinzufügen → QR-Code) oder lade die Datei. Dieses Profil wird nur jetzt angezeigt."),
    drawQr(d.qr), h("pre", { class: "conf" }, d.konfiguration),
    h("div", { class: "actions" }, h("a", { class: "btn", href: url, download: file }, icon("download", 16), "Datei laden"),
      h("button", { class: "btn primary", onclick: () => dialog.close() }, "Fertig")));
  dialog.addEventListener("close", () => { URL.revokeObjectURL(url); dialog.remove(); });
  document.body.append(dialog); dialog.showModal();
}
function dateOnly(seconds) { return seconds ? day(seconds) : "unbekannt"; }
function securityCard(sec) {
  const z = sec.zertifikat;
  const state = sec.https && sec.verschluesselt ? h("div", { class: "banner good" }, icon("check"), h("span", {}, "Die Verbindung zu dieser Seite ist verschlüsselt."))
    : sec.https ? h("div", { class: "banner" }, icon("alert"), h("span", {}, "Diese Seite ist gerade unverschlüsselt geöffnet. Bitte https:// verwenden."))
    : h("div", { class: "banner bad" }, icon("alert"), h("span", {}, "Keine Verschlüsselung: Es gibt kein gültiges Zertifikat. Auf dem Server prüfen: journalctl -u basalt-zertifikat"));
  return card("w1", "Verschlüsselte Verbindung", null, state,
    z ? [kv("Zertifikat des Servers gültig bis", dateOnly(z.server_ablauf)), kv("Zertifizierungsstelle gültig bis", dateOnly(z.ca_ablauf)),
      h("div", { class: "muted small" }, "Der Fingerabdruck der Zertifizierungsstelle:"), h("div", { class: "fp" }, z.ca_fingerabdruck || "unbekannt")] : null,
    h("div", { class: "actions left" }, h("button", { class: "btn", onclick: () => trustHelp(z && z.ca_fingerabdruck) }, "Zertifikat installieren"),
      sec.https ? h("a", { class: "btn", href: CA_URL, download: "mastiffos-zertifikat.crt" }, icon("download", 16), "Herunterladen") : null),
    h("div", { class: "muted small" }, "Neue Adresse oder neuer Name? Das Zertifikat des Servers wird täglich geprüft und bei Bedarf erneuert, ohne dass du etwas tun musst."));
}

// Sicherung
const bytesToBase64 = bytes => { let text = ""; for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192)); return btoa(text); };
const phraseFields = repeat => [{ key: "phrase", label: "Passphrase (mindestens 10 Zeichen)", type: "password", auto: repeat ? "new-password" : "off" },
  ...(repeat ? [{ key: "wieder", label: "Passphrase wiederholen", type: "password", of: "phrase" }] : [])];
function backupCard() {
  const picker = h("input", { type: "file", hidden: true });
  const create = () => askForm({ title: "Sicherung erstellen", confirm: "Sicherung laden",
    text: "Gesichert werden Benutzer, Rechte, Freigaben und Einstellungen, keine Dateien. Die Sicherung wird mit deiner Passphrase verschlüsselt. Ohne sie lässt sie sich nicht öffnen und ich kann sie nicht wiederherstellen.",
    fields: [...phraseFields(true), { key: "passwort", label: "Dein eigenes Passwort zur Bestätigung", type: "password", auto: "current-password" }],
    action: async v => {
      const response = await fetch("/api/backup/create", { method: "POST", headers: { "X-Basalt": "1", "Content-Type": "application/json" }, body: JSON.stringify({ phrase: v.phrase, passwort: v.passwort }) });
      if (response.status === 401) { showLogin(); throw new Error("Bitte anmelden."); }
      if (!response.ok) throw new Error((await response.json().catch(() => ({}))).fehler || "Fehler " + response.status);
      const url = URL.createObjectURL(await response.blob());
      const link = h("a", { href: url, download: "mastiffos-sicherung-" + new Date().toISOString().slice(0, 10) + ".sicherung" });
      document.body.append(link); link.click(); link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      toast("Sicherung erstellt. Bewahre sie nicht nur auf diesem Gerät auf.");
    } });
  picker.addEventListener("change", () => {
    const file = picker.files[0]; picker.value = "";
    if (!file) return;
    if (file.size > 400000) return toast("Diese Datei ist keine MastiffOS-Sicherung.", true);
    file.arrayBuffer().then(buffer => {
      const datei = bytesToBase64(new Uint8Array(buffer));
      askForm({ title: "Sicherung öffnen", confirm: "Prüfen", text: "Es wird noch nichts verändert. Zuerst siehst du, was darin steht.",
        fields: [...phraseFields(false), { key: "passwort", label: "Dein eigenes Passwort zur Bestätigung", type: "password", auto: "current-password" }],
        action: async v => {
          const found = await api("/api/backup/restore", { datei, phrase: v.phrase, passwort: v.passwort, nur_pruefen: true });
          setTimeout(() => ask({ title: "Sicherung zurückspielen?", danger: true, confirm: "Jetzt zurückspielen",
            text: "Diese Sicherung enthält " + count(found.benutzer, "Benutzer", "Benutzer") + " und " + count(found.freigaben, "Freigabe", "Freigaben")
              + (found.erstellt ? ", erstellt " + day(found.erstellt) : "") + (found.rechnername ? " auf „" + found.rechnername + "“" : "")
              + ". Alle jetzigen Benutzer, Rechte und Freigaben werden dadurch ersetzt. Dein Passwort als Hauptadministrator bleibt unverändert, Netzwerkpasswörter sind nicht in der Sicherung.",
            action: async () => { await api("/api/backup/restore", { datei, phrase: v.phrase, passwort: v.passwort }); toast("Zurückgespielt. Wenn die Benutzerseite „Passwort neu setzen“ zeigt, setze dort das Netzwerkpasswort neu."); route(); } }), 0);
        } });
    }, () => toast("Die Datei ließ sich nicht lesen.", true));
  });
  return card("w1", "Sicherung", null,
    h("div", { class: "muted small" }, "Benutzer, Rechte, Freigaben und Einstellungen in einer verschlüsselten Datei. Deine Dateien sind nicht darin."),
    h("div", { class: "actions left" }, h("button", { class: "btn", onclick: create }, icon("download", 16), "Sicherung erstellen"),
      h("button", { class: "btn", onclick: () => picker.click() }, icon("upload", 16), "Zurückspielen"), picker),
    h("div", { class: "muted small" }, "Nicht enthalten: Netzwerkpasswörter, das Passwort des Hauptadministrators und das E-Mail-Passwort."));
}

// Neustart und Herunterfahren
function waitForPower(action) {
  clearInterval(timer);
  const shutdown = action === "herunterfahren";
  const text = h("p", { class: "muted" }, shutdown ? "MastiffOS fährt herunter. Du kannst diese Seite schließen." : "Das Gerät startet neu. Das dauert etwa eine Minute.");
  document.querySelectorAll(".overlay").forEach(n => n.remove());
  document.body.append(h("div", { class: "overlay", role: "alertdialog", "aria-label": shutdown ? "Herunterfahren" : "Neustart" }, h("div", { class: "card" },
    h("h2", {}, shutdown ? "Wird heruntergefahren" : "Neustart läuft"), shutdown ? null : h("progress", { "aria-label": "Neustart läuft" }), text)));
  if (shutdown) return;
  let down = false, busy = false;
  const started = Date.now();
  const poll = setInterval(async () => {
    if (busy) return;
    busy = true;
    try {
      await fetch("/api/session", { signal: AbortSignal.timeout(3000), cache: "no-store" });
      if (down || Date.now() - started > 60000) { clearInterval(poll); location.reload(); }
    } catch { down = true; text.textContent = "Das Gerät startet neu …"; }
    finally { busy = false; }
  }, 2000);
}
// Neustart/Herunterfahren mit Passwort. Gebraucht von den Einstellungen und vom Startmenü des Desktops.
function powerAction(action, container) {
  const title = action === "neustart" ? "Neu starten" : "Herunterfahren";
  const extra = container ? "MastiffOS läuft in einem Container: Er lässt sich danach nur in Proxmox wieder starten." : "Danach lässt sich das Gerät nur am Netzschalter oder per Stecker wieder starten.";
  ask({ title, danger: true, confirm: title, value: "", type: "password",
    text: "Laufende Übertragungen brechen ab" + (action === "herunterfahren" ? ". " + extra : ", danach meldest du dich neu an. Eine laufende Dateiprüfung wird danach fortgesetzt.") + " Zur Bestätigung dein Passwort:",
    action: async passwort => { await api("/api/power", { aktion: action, passwort }); setTimeout(() => waitForPower(action), 0); } });
}
function powerCard(status) {
  const container = status.geraet && status.geraet.art === "container";
  return card("w1", "Neustart und Herunterfahren", null,
    h("div", { class: "muted small" }, "Startet das ganze Gerät neu oder schaltet es aus. Dafür ist dein Passwort nötig."),
    h("div", { class: "actions left" }, h("button", { class: "btn", onclick: () => powerAction("neustart", container) }, "Neu starten"),
      h("button", { class: "btn danger", onclick: () => powerAction("herunterfahren", container) }, "Herunterfahren")),
    container ? h("div", { class: "muted small" }, "Unter Proxmox startet nur der Container neu, nicht der Host.") : null);
}

// E-Mail
function mailCard(mail) {
  const set = () => askForm({ title: "E-Mail-Meldungen", confirm: "Speichern",
    text: "Gesendet wird nur verschlüsselt. Für Gmail, GMX und andere brauchst du meist ein App-Passwort.",
    fields: [
      { key: "an", label: "Meldungen", options: [["ja", "einschalten"], ["nein", "ausschalten"]], value: mail.an ? "ja" : "nein" },
      { key: "server", label: "Mailserver (z. B. smtp.example.org)", value: mail.server, max: 253, shown: v => v.an === "ja" },
      { key: "port", label: "Port", value: String(mail.port), max: 5, shown: v => v.an === "ja" },
      { key: "sicherung", label: "Verschlüsselung", options: [["ssl", "SSL (Port 465)"], ["starttls", "STARTTLS (Port 587)"]], value: mail.sicherung, shown: v => v.an === "ja" },
      { key: "benutzer", label: "Benutzername beim Mailserver (leer = keiner)", value: mail.benutzer, max: 254, optional: true, shown: v => v.an === "ja" },
      { key: "passwort", label: mail.passwort_gesetzt ? "Passwort (leer lassen = unverändert)" : "Passwort", type: "password", optional: true, shown: v => v.an === "ja" },
      { key: "absender", label: "Absenderadresse", value: mail.absender, max: 254, shown: v => v.an === "ja" },
      { key: "empfaenger", label: "Empfängeradresse", value: mail.empfaenger, max: 254, shown: v => v.an === "ja" },
      { key: "bestaetigung", label: "Dein eigenes Passwort zur Bestätigung", type: "password", auto: "current-password" }],
    action: async v => {
      await api("/api/mail/settings", { an: v.an === "ja", server: v.server || "", port: Number(v.port) || 0, sicherung: v.sicherung, benutzer: v.benutzer || "",
        passwort: v.passwort || "", absender: v.absender || "", empfaenger: v.empfaenger || "", bestaetigung: v.bestaetigung });
      route();
    } });
  const test = h("button", { class: "btn", onclick: async () => {
    test.disabled = true;
    try { await api("/api/mail/test", {}); toast("Test-E-Mail gesendet an " + mail.empfaenger + "."); } catch (error) { report(error); }
    test.disabled = false;
  } }, "Test-E-Mail senden");
  return card("w2", "E-Mail-Meldungen", h("span", { class: "muted small" }, mail.an ? "eingeschaltet" : "aus"),
    mail.an ? [kv("Mailserver", mail.server + ":" + mail.port + (mail.sicherung === "ssl" ? " (SSL)" : " (STARTTLS)")), kv("Empfänger", mail.empfaenger)]
      : h("div", { class: "muted small" }, "Ohne Einrichtung wird nie eine E-Mail gesendet."),
    h("div", { class: "muted small" }, "Gemeldet werden: gesperrte Anmeldungen, Funde der Dateiprüfung, neue Versionen, Ergebnis eines Updates, Neustart und Herunterfahren, zurückgespielte Sicherungen. Höchstens 6 E-Mails pro Stunde. Dateinamen und Passwörter stehen nie darin."),
    h("div", { class: "actions left" }, h("button", { class: "btn" + (mail.an ? "" : " primary"), onclick: set }, mail.an ? "Ändern" : "Einrichten"), mail.an ? test : null));
}

// Protokoll
const LOG_KINDS = [[null, "Alle"], ["anmeldung", "Anmeldungen"], ["aenderung", "Änderungen"], ["system", "System"], ["warnung", "Warnungen"], ["fehler", "Fehler"]];
const LOG_LABEL = { anmeldung: "Anmeldung", aenderung: "Änderung", system: "System", warnung: "Warnung", fehler: "Fehler" };
async function logPage(token, kind = null) {
  const data = await api("/api/events?anzahl=300" + (kind ? "&art=" + kind : ""));
  if (token !== view) return;
  const time = t => new Date(t * 1000).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  const chips = h("div", { class: "chips", role: "group", "aria-label": "Filter" }, LOG_KINDS.map(([key, label]) => h("button", { class: "btn" + (key === kind ? " on" : ""), "aria-pressed": String(key === kind), onclick: () => logPage(token, key).catch(report) }, label)));
  show(main, h("h1", {}, "Protokoll"), h("div", { class: "muted small" }, "Anmeldungen, Änderungen und Fehler. Dateinamen und Passwörter werden nie aufgeschrieben. Älteres wird automatisch gelöscht."), chips,
    data.eintraege.length ? h("div", { class: "scroll" }, h("table", { class: "log" }, h("thead", {}, h("tr", {}, ["Zeit", "Art", "Ereignis", "Von"].map(t => h("th", {}, t)))),
      h("tbody", {}, data.eintraege.map(e => h("tr", {}, h("td", { class: "t" }, time(e.t)), h("td", {}, h("span", { class: "kind " + e.art }, LOG_LABEL[e.art])),
        h("td", {}, e.text), h("td", { class: "muted" }, [e.von, e.ip].filter(Boolean).join(" · ") || "–")))))) : h("div", { class: "muted" }, "Noch keine Einträge."));
  clearInterval(timer);
  timer = setInterval(() => { if (token === view && !document.hidden) logPage(token, kind).catch(() => {}); }, 20000);
}

function shareState(f, all) {
  if (!all.uebernommen) return h("span", { class: "muted" }, "wird übernommen …");
  if (all.fehler) return h("span", { class: "error" }, "Fehler");
  if (!f.aktiv) return h("span", { class: "muted" }, "aus");
  if (f.problem || !f.vorhanden) return h("span", { class: "error" }, f.problem || "Ordner fehlt");
  return h("span", {}, f.nur_lesen ? "aktiv, nur lesen" : "aktiv");
}
async function overview(token) {
  const load = async () => {
    if (document.hidden) return;
    try { const [s, g] = await Promise.all([api("/api/status"), api("/api/gesundheit").catch(() => null)]); if (token === view) { deviceBox(s); renderOverview(s, g); } }
    catch (error) { if (token === view) report(error); }
  };
  await load();
  if (token === view) timer = setInterval(load, 5000);
}

// ---------- Dateien ----------
const TYPES = [["video", /\.(mp4|m4v|mkv|mov|avi|webm|3gp)$/i, "film"], ["bild", /\.(jpe?g|png|gif|webp|heic|heif|tiff?|bmp)$/i, "image"], ["audio", /\.(mp3|m4a|flac|wav|ogg|aac)$/i, "music"],
  ["archiv", /\.(zip|rar|7z|tar|gz|tgz|bz2)$/i, "archive"], ["text", /\.(txt|md|pdf|docx?|xlsx?|pptx?|odt|csv|rtf)$/i, "book"]];
const typeOf = e => e.ordner ? "ordner" : (TYPES.find(t => t[1].test(e.name)) || ["datei", null, "file"])[0];
const NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...kids) { const n = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) { if (typeof v === "string" && v.startsWith("var(")) n.style.setProperty(k, v); else n.setAttribute(k, v); } n.append(...kids.filter(Boolean)); return n; }
// Farbe aus der aktuellen Optik (für Zeichnungen auf <canvas>, die kein CSS kennen)
const themeColor = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888";
const gradient = (id, a, b) => svg("defs", {}, svg("linearGradient", { id, x1: "0", y1: "0", x2: "0", y2: "1" }, svg("stop", { offset: "0", "stop-color": a }), svg("stop", { offset: "1", "stop-color": b })));
const SHEET = { text: "#3f6fc4", archiv: "#c4561f", datei: "#5a5a68", audio: "#c93a79", video: "#6c5ce7", bild: "#1d8a5f" };
function folderArt(w = 30) {
  const o = svg("svg", { width: w, height: Math.round(w * .87), viewBox: "0 0 30 26", "aria-hidden": "true", class: "art" }, gradient("fg", "#ffd57a", "#e0a93b"),
    svg("path", { d: "M1 6a3 3 0 0 1 3-3h7l3 3h12a3 3 0 0 1 3 3v13a3 3 0 0 1-3 3H4a3 3 0 0 1-3-3z", fill: "url(#fg)" }), svg("path", { d: "M1 10h28", stroke: "#ffffff66", "stroke-width": "1" }));
  return o;
}
function sheetArt(label, color) {
  return svg("svg", { width: 26, height: 30, viewBox: "0 0 26 30", "aria-hidden": "true", class: "art" },
    svg("path", { d: "M3 1h13l8 8v18a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V3a2 2 0 0 1 2-2z", fill: "var(--field2)", stroke: "var(--line3)" }), svg("path", { d: "M16 1v8h8", fill: "var(--press)" }),
    svg("rect", { x: 1, y: 17, width: 24, height: 9, rx: 2, fill: color }), (() => { const t = svg("text", { x: 13, y: 24.2, "text-anchor": "middle", fill: "#fff", "font-size": label.length > 3 ? 5.2 : 6.5, "font-weight": 800 }); t.textContent = label; return t; })());
}
function fileIcon(entry, thumb, path) {
  const kind = typeOf(entry);
  if (kind === "ordner") return h("div", { class: "sq fold" }, folderArt());
  if (kind === "bild" && thumb && (entry.groesse || 0) < 80e6 && PREVIEW.test(entry.name)) {
    const ph = icon("image", 16), img = thumbImg(path, "klein", (entry.groesse || 0) < 6e6), box = h("div", { class: "sq thumb" }, ph, img);
    img.addEventListener("load", () => { ph.remove(); img.classList.add("ok"); }); return box;
  }
  if (kind === "video" || kind === "audio") return h("div", { class: "sq t-" + kind }, icon(kind === "video" ? "film" : "music", 17));
  const ext = ((entry.name.match(/\.([^.]+)$/) || [])[1] || "").toUpperCase().slice(0, 4);
  return h("div", { class: "sq sheet" }, sheetArt(ext || "DAT", SHEET[kind] || SHEET.datei));
}
function emptyArt(kind) {
  const base = [svg("ellipse", { cx: 75, cy: 100, rx: 50, ry: 7, fill: "var(--line)" })];
  const shapes = kind === "foto" ? [svg("rect", { x: 30, y: 24, width: 90, height: 60, rx: 10, fill: "var(--field2)", stroke: "var(--line3)", "stroke-width": 2 }), svg("circle", { cx: 55, cy: 46, r: 8, fill: "#ffb04d" }), svg("path", { d: "M34 80l26-24 18 16 14-12 24 20z", fill: "#4fd6a0" })]
    : kind === "usb" ? [svg("rect", { x: 40, y: 30, width: 70, height: 52, rx: 8, fill: "var(--field2)", stroke: "var(--line3)", "stroke-width": 2 }), svg("rect", { x: 50, y: 42, width: 40, height: 6, rx: 3, fill: "var(--line3)" }), svg("circle", { cx: 98, cy: 45, r: 3, fill: "#4fd6a0" }), svg("path", { d: "M62 82v8h26v-8", stroke: "var(--line3)", "stroke-width": 3, fill: "none" })]
    : [gradient("ef", "#ffd57a", "#e0a93b"), svg("path", { d: "M20 28a6 6 0 0 1 6-6h28l8 9h54a6 6 0 0 1 6 6v50a6 6 0 0 1-6 6H26a6 6 0 0 1-6-6z", fill: "url(#ef)" }), svg("path", { d: "M20 44h110", stroke: "#ffffff66" }), svg("circle", { cx: 75, cy: 68, r: 14, fill: "none", stroke: "#0006", "stroke-width": 3, "stroke-dasharray": "5 5" })];
  return svg("svg", { width: 150, height: 110, viewBox: "0 0 150 110", class: "emptyart", "aria-hidden": "true" }, ...base, ...shapes);
}
const emptyBox = (kind, ...text) => h("div", { class: "empty" }, emptyArt(kind), h("div", {}, text));
// Ring mit Farbverlauf (Anteil in Prozent)
function donut(percent, id, a, b) {
  const r = 44, c = 2 * Math.PI * r, d = c * Math.max(0, Math.min(100, percent)) / 100;
  const t = svg("text", { x: 55, y: 61, "text-anchor": "middle", fill: "var(--text)", "font-size": 21, "font-weight": 800 }); t.textContent = Math.round(percent) + " %";
  return svg("svg", { width: 110, height: 110, viewBox: "0 0 110 110", role: "img", "aria-label": Math.round(percent) + " Prozent belegt", class: "donut" }, gradient(id, a, b),
    svg("circle", { cx: 55, cy: 55, r, fill: "none", stroke: "var(--track)", "stroke-width": 12 }),
    svg("circle", { cx: 55, cy: 55, r, fill: "none", stroke: "url(#" + id + ")", "stroke-width": 12, "stroke-linecap": "round", "stroke-dasharray": d.toFixed(1) + " " + c.toFixed(1), transform: "rotate(-90 55 55)" }), t);
}
// ---------- Dateien: Explorer ----------
Object.assign(ICONS, {
  up: "M12 19V5M6 11l6-6 6 6", grid: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z", list: "M4 6h16M4 12h16M4 18h16",
  copy: "M8 8h11v12H8zM5 16V4h11", move: "M4 12h14M13 6l6 6-6 6", edit: "M4 20h4L19 9l-4-4L4 16zM14 6l4 4", clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  music: "M9 18V5l11-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM20 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z", archive: "M4 4h16v4H4zM5 8v12h14V8M10 12h4", file: "M6 3h8l4 4v14H6zM14 3v4h4",
  minus: "M6 12h12", bolt: "M13 2L4 14h7l-1 8 9-12h-7z", spark: "M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z", gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 13a7 7 0 0 0 0-2l2-1.5-2-3.4-2.3.9a7 7 0 0 0-1.7-1L15 3h-4l-.4 2.5a7 7 0 0 0-1.7 1l-2.3-.9-2 3.4 2 1.5a7 7 0 0 0 0 2l-2 1.5 2 3.4 2.3-.9a7 7 0 0 0 1.7 1L11 21h4l.4-2.5a7 7 0 0 0 1.7-1l2.3.9 2-3.4z",
  first: "M6 5v14M18 6l-6 6 6 6", last: "M18 5v14M6 6l6 6-6 6", prev: "M15 6l-6 6 6 6", next: "M9 6l6 6-6 6",
  paste: "M9 4h6v3H9zM7 5H5v16h14V5h-2", chevron: "M9 6l6 6-6 6", more: "M5 12h.01M12 12h.01M19 12h.01", cut: "M6 6a2 2 0 1 0 0 .01M6 18a2 2 0 1 0 0 .01M8 7l12 10M8 17L20 7"
});
const explorer = { clip: null, drag: null, open: new Set(), cache: new Map(), mode: null, sort: { key: "name", dir: 1 }, keys: null, pointer: "mouse", page: 1, pagePath: null, size: 200, density: "normal", cols: { s: true, k: true, d: true } };
document.addEventListener("pointerdown", event => { explorer.pointer = event.pointerType || "mouse"; }, true);
const kindOf = e => e.ordner ? "Ordner" : ((e.name.match(/\.([^.]+)$/) || [])[1] || "Datei").toUpperCase();
const folderTone = p => { let n = 0; for (const c of String(p).split("/")[0]) n = (n * 131 + c.charCodeAt(0)) % 9973; return n % 6; };
const favorites = {
  list() { try { return JSON.parse(localStorage.getItem("basalt-favoriten") || "[]"); } catch { return []; } },
  has(p) { return this.list().includes(p); },
  toggle(p) { const l = this.list(); const i = l.indexOf(p); if (i >= 0) l.splice(i, 1); else l.push(p); try { localStorage.setItem("basalt-favoriten", JSON.stringify(l.slice(-30))); } catch { /* egal */ } }
};
// Zuletzt geöffnete Ordner (Schnellzugriff), pro Browser
const recents = {
  list() { try { const l = JSON.parse(localStorage.getItem("basalt-zuletzt") || "[]"); return Array.isArray(l) ? l.filter(x => typeof x === "string") : []; } catch { return []; } },
  add(p) { if (!p) return; const l = this.list().filter(x => x !== p); l.unshift(p); try { localStorage.setItem("basalt-zuletzt", JSON.stringify(l.slice(0, 6))); } catch { /* egal */ } },
};
const kindLabel = e => e.ordner ? "Ordner" : kindOf(e) + "-Datei";
function undoToast(message, undo) {
  document.querySelectorAll(".toast").forEach(n => n.remove());
  const node = h("div", { class: "toast", role: "status" }, message, " ",
    h("button", { class: "link", onclick: async () => { node.remove(); try { await undo(); } catch (error) { report(error); } } }, "Rückgängig"));
  document.body.append(node);
  setTimeout(() => node.remove(), 9000);
}
async function folders(path) {
  if (!explorer.cache.has(path)) {
    const { eintraege } = await api("/api/files?pfad=" + encodeURIComponent(path));
    explorer.cache.set(path, eintraege.filter(e => e.ordner).map(e => e.name));
  }
  return explorer.cache.get(path);
}
function contextMenu(x, y, items) {
  document.querySelectorAll(".ctx").forEach(n => n.remove());
  const menu = h("div", { class: "ctx", role: "menu" }, items.map(item => item === "-" ? h("hr", {})
    : h("button", { class: "ctxitem" + (item.danger ? " danger" : ""), role: "menuitem", disabled: item.disabled, onclick: () => { menu.remove(); item.action(); } },
      item.icon ? icon(item.icon, 16) : h("span", { class: "ph" }), item.label, item.key ? h("em", {}, item.key) : null)));
  document.body.append(menu);
  const box = menu.getBoundingClientRect();
  menu.style.left = Math.max(8, Math.min(x, innerWidth - box.width - 8)) + "px";
  menu.style.top = Math.max(8, Math.min(y, innerHeight - box.height - 8)) + "px";
  const close = event => { if (!menu.contains(event.target) || event.type === "keydown") { menu.remove(); document.removeEventListener("pointerdown", close, true); document.removeEventListener("keydown", close, true); } };
  setTimeout(() => { document.addEventListener("pointerdown", close, true); document.addEventListener("keydown", close, true); }, 0);
}
// Ordner wählen (Verschieben und Kopieren)
function pickFolder({ title, confirm, start }) {
  return new Promise(resolve => {
    let chosen = start || "";
    const body = h("div", { class: "pick", role: "tree" });
    const ok = h("button", { class: "btn primary", type: "button", disabled: !chosen }, confirm);
    const label = h("div", { class: "muted small" });
    const dialog = h("dialog", { "aria-label": title });
    const select = path => { chosen = path; ok.disabled = !path; label.textContent = path ? "Ziel: " + path : "Wähle einen Ordner."; body.querySelectorAll(".pn.on").forEach(n => n.classList.remove("on")); const n = body.querySelector('[data-p="' + CSS.escape(path) + '"]'); if (n) n.classList.add("on"); };
    const node = async (path, name, depth) => {
      const wrap = h("div", {});
      const kids = h("div", {});
      let opened = false;
      const toggle = async () => { opened = !opened; arrow.classList.toggle("open", opened); if (opened && !kids.childElementCount) for (const child of await folders(path)) kids.append(await node(join(path, child), child, depth + 1)); kids.hidden = !opened; };
      const arrow = h("button", { class: "arrow", type: "button", "aria-label": "Aufklappen", onclick: toggle }, icon("chevron", 14));
      wrap.append(h("div", { class: "pn", "data-p": path, style: null }, arrow, h("button", { class: "pname", type: "button", onclick: () => select(path) }, icon("folder", 16), name)), kids);
      wrap.firstChild.style.paddingLeft = (0.375 + depth * 1.125) + "rem";
      kids.hidden = true;
      if (start && (start === path || start.startsWith(path + "/"))) { await toggle(); }
      return wrap;
    };
    (async () => { for (const top of await folders("")) body.append(await node(top, top, 0)); select(chosen); })().catch(report);
    const finish = value => { dialog.close(); resolve(value); };
    ok.addEventListener("click", () => finish(chosen));
    dialog.append(h("div", { class: "form" }, h("h2", {}, title), body, label, h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => finish(null) }, "Abbrechen"), ok)));
    dialog.addEventListener("close", () => { dialog.remove(); resolve(null); });
    document.body.append(dialog);
    dialog.showModal();
  });
}

async function files(token, path) {
  if (path === "" && isAdmin()) return shareCards(token);
  try { explorer.mode = explorer.mode || localStorage.getItem("basalt-ansicht") || "liste"; } catch { explorer.mode = explorer.mode || "liste"; }
  try {
    explorer.size = Number(localStorage.getItem("basalt-seite")) || explorer.size;
    explorer.density = localStorage.getItem("basalt-dichte") || explorer.density;
    const saved = JSON.parse(localStorage.getItem("basalt-spalten") || "null"); if (saved) explorer.cols = { ...explorer.cols, ...saved };
  } catch { /* egal */ }
  recents.add(path);
  try { explorer.preview = localStorage.getItem("basalt-vorschau") !== "aus"; } catch { explorer.preview = true; }
  const keep = () => { try { localStorage.setItem("basalt-dichte", explorer.density); localStorage.setItem("basalt-spalten", JSON.stringify(explorer.cols)); localStorage.setItem("basalt-seite", String(explorer.size)); } catch { /* egal */ } };
  if (explorer.pagePath !== path) { explorer.page = 1; explorer.pagePath = path; }
  const pageQuery = () => "/api/files?pfad=" + encodeURIComponent(path) + "&groesse=" + explorer.size + "&seite=" + explorer.page + "&sort=" + explorer.sort.key + "&richtung=" + (explorer.sort.dir < 0 ? "ab" : "auf");
  let { eintraege, recht, gesamt, seiten } = await api(pageQuery());
  if (token !== view) return;
  if (explorer.page > seiten) { explorer.page = seiten; ({ eintraege, recht, gesamt, seiten } = await api(pageQuery())); if (token !== view) return; }
  const writable = isAdmin() || (recht === "schreiben" && path !== "");
  current = writable ? path : "";
  const canEdit = writable && path !== "";                  // im obersten Ordner gibt es nur Freigaben
  const parts = path ? path.split("/") : [];
  const shareName = parts[0] || "";
  let selected = new Set(), anchor = null;
  const byName = new Map(eintraege.map(e => [e.name, e])); let allBytes = null;
  const remember = () => { for (const e of eintraege) byName.set(e.name, e); };
  const entryOf = n => byName.get(n) || { name: n, ordner: false, groesse: 0 };
  const refetch = async () => { const t = token; const r = await api(pageQuery()); if (t !== view) return; ({ eintraege, gesamt, seiten } = r); if (explorer.page > seiten) { explorer.page = seiten; return refetch(); } remember(); paint(); };
  const full = name => join(path, name);
  const sorted = () => eintraege;                       // der Server liefert die Seite fertig sortiert
  const reload = () => { explorer.cache.clear(); route(); };
  const names = () => [...selected];
  const selectAll = async () => { const t = token; const r = await api("/api/files?namen=1&pfad=" + encodeURIComponent(path)); if (t !== view) return; selected = new Set(r.namen); allBytes = r.bytes; paint(); };
  const paths = () => names().map(full);

  // ---- Aktionen ----
  const transfer = async (kind, list, target) => {
    try {
      let conflict = "beide";
      if (kind === "copy") {
        const { konflikte } = await api("/api/kopieren/pruefen", { pfade: list, ziel: target });
        if (konflikte.length) {
          conflict = await choice(konflikte.length === 1 ? "„" + konflikte[0] + "“ gibt es dort schon" : konflikte.length + " Namen gibt es dort schon",
            "Wie soll weitergemacht werden?", [["beide", "Beide behalten", "Die Kopie bekommt einen Zusatz im Namen"], ["ueberspringen", "Überspringen", "Vorhandenes bleibt, die Kopie entfällt"], ["ersetzen", "Ersetzen", "Das Vorhandene kommt in den Papierkorb"]]);
          if (!conflict) return;
        }
      }
      const result = await api(kind === "move" ? "/api/move" : "/api/copy", kind === "move" ? { pfade: list, ziel: target } : { pfade: list, ziel: target, hintergrund: true, konflikt: conflict });
      explorer.cache.clear();
      if (kind === "copy") { toast("Kopieren gestartet."); watchJobs(); return; }
      const n = list.length, what = n === 1 ? "1 Element" : n + " Elemente";
      if (kind === "move") {
        const parents = list.map(p => p.split("/").slice(0, -1).join("/"));
        undoToast(what + " nach „" + (target.split("/").pop()) + "“ verschoben.", async () => { for (let i = 0; i < result.neu.length; i++) await api("/api/move", { pfade: [result.neu[i]], ziel: parents[i] }); reload(); });
      } else toast(what + " nach „" + (target.split("/").pop()) + "“ kopiert.");
      route();
    } catch (error) { report(error); }
  };
  const remove = async list => {
    try {
      const { ids } = await api("/api/delete-many", { pfade: list });
      explorer.cache.clear();
      undoToast((list.length === 1 ? "1 Element" : list.length + " Elemente") + " in den Papierkorb gelegt.", async () => { for (const id of ids) await api("/api/trash/restore", { id }); reload(); });
      route();
    } catch (error) { report(error); }
  };
  const choose = async kind => {
    const target = await pickFolder({ title: (kind === "move" ? "Verschieben nach …" : "Kopieren nach …"), confirm: kind === "move" ? "Hierher verschieben" : "Hierher kopieren", start: path });
    if (target) transfer(kind, paths(), target);
  };
  const rename = name => ask({ title: "Umbenennen", value: name, confirm: "Umbenennen", action: async value => { await api("/api/rename", { pfad: full(name), name: value }); explorer.cache.clear(); route(); if (value !== name) undoToast("„" + name + "“ umbenannt in „" + value + "“.", async () => { await api("/api/rename", { pfad: join(path, value), name }); reload(); }); } });
  const copyToClip = mode => { explorer.clip = { mode, paths: paths() }; toast((mode === "cut" ? "Ausgeschnitten: " : "Kopiert: ") + selected.size + (selected.size === 1 ? " Element" : " Elemente")); paint(); };
  const paste = () => {
    if (!explorer.clip || !canEdit) return;
    const { mode, paths: list } = explorer.clip;
    if (mode === "cut") explorer.clip = null;
    transfer(mode === "cut" ? "move" : "copy", list, path);
  };
  const open = entry => { if (entry.ordner) location.hash = dirLink(full(entry.name)); else window.open(fileUrl(full(entry.name), PREVIEW.test(entry.name)), "_blank", "noopener"); };
  const pack = async () => { try { await api("/api/zippen", { pfade: paths(), ziel: path }); toast("Packen gestartet."); watchJobs(); } catch (error) { report(error); } };
  const zipUrl = list => "/api/zip?pfade=" + encodeURIComponent(list.join("|"));
  const newFolder = () => ask({ title: "Neuer Ordner", value: "", confirm: "Anlegen", action: async name => { await api("/api/folder", { pfad: path, name }); reload(); } });

  const menuFor = entry => {
    if (!selected.has(entry.name)) { selected = new Set([entry.name]); anchor = entry.name; paint(); }
    const many = selected.size > 1;
    return [
      !many ? { label: entry.ordner ? "Öffnen" : "Ansehen", icon: "folder", key: "Enter", action: () => open(entry) } : null,
      { label: many || entry.ordner ? "Als ZIP laden" : "Herunterladen", icon: "download", action: () => { const a = h("a", { href: many || entry.ordner ? zipUrl(paths()) : fileUrl(full(entry.name)), download: "" }); document.body.append(a); a.click(); a.remove(); } },
      "-",
      canEdit ? { label: "Als ZIP-Datei packen", icon: "archive", action: pack } : null,
      canEdit && !many ? { label: "Umbenennen", icon: "edit", key: "F2", action: () => rename(entry.name) } : null,
      { label: "Kopieren", icon: "copy", key: "⌘C", action: () => copyToClip("copy") },
      canEdit ? { label: "Ausschneiden", icon: "cut", key: "⌘X", action: () => copyToClip("cut") } : null,
      canEdit && explorer.clip ? { label: "Einfügen", icon: "paste", key: "⌘V", action: paste } : null,
      canEdit ? { label: "Verschieben nach …", icon: "move", action: () => choose("move") } : null,
      canEdit ? { label: "Kopieren nach …", icon: "copy", action: () => choose("copy") } : null,
      shareName ? "-" : null,
      shareName ? { label: "Frühere Versionen (Zeitreise)", icon: "clock", action: () => { location.hash = "zeitreise/" + encodeURIComponent(shareName); } } : null,
      canEdit ? "-" : null,
      canEdit ? { label: "In den Papierkorb", icon: "trash", key: "⌫", danger: true, action: () => remove(paths()) } : null
    ].filter(Boolean);
  };

  // ---- Auswahl ----
  const toggleOne = name => { if (selected.has(name)) selected.delete(name); else selected.add(name); anchor = name; allBytes = null; paint(); };
  const select = (entry, event) => {
    // Mit dem Finger (oder wenn schon etwas gewählt ist und Umschalt/Strg fehlen): Tippen schaltet nur diese Zeile um
    if (explorer.pointer === "touch" && selected.size && !(event && event.shiftKey)) return toggleOne(entry.name);
    const list = sorted().map(e => e.name);
    if (event && event.shiftKey && anchor && list.includes(anchor)) {
      const [a, b] = [list.indexOf(anchor), list.indexOf(entry.name)].sort((x, y) => x - y);
      selected = new Set(list.slice(a, b + 1));
    } else if (event && (event.metaKey || event.ctrlKey || event.target.closest(".ck"))) {
      if (selected.has(entry.name)) selected.delete(entry.name); else selected.add(entry.name);
      anchor = entry.name;
    } else { selected = new Set([entry.name]); anchor = entry.name; }
    paint();
  };

  // ---- Ziehen und Ablegen ----
  const FROM_WINDOW = "application/x-basalt-dateien";
  const acceptsDrop = event => explorer.drag || [...(event.dataTransfer?.types || [])].some(t => t === "Files" || t === FROM_WINDOW);
  const dropTarget = (node, target, writableTarget = canEdit) => {
    node.addEventListener("dragover", event => { if (!writableTarget || !acceptsDrop(event)) return; event.preventDefault(); event.stopPropagation(); node.classList.add("drop");
      const n = explorer.drag ? explorer.drag.length : (event.dataTransfer && event.dataTransfer.items ? event.dataTransfer.items.length : 0);
      if (n) node.dataset.hint = n === 1 ? "1 Datei hier ablegen" : n + " Dateien hier ablegen"; });
    node.addEventListener("dragleave", () => { node.classList.remove("drop"); delete node.dataset.hint; });
    node.addEventListener("drop", event => {
      node.classList.remove("drop"); delete node.dataset.hint;
      if (!writableTarget || !acceptsDrop(event)) return;
      event.preventDefault(); event.stopPropagation();
      if (explorer.drag) { const list = explorer.drag; explorer.drag = null; if (!list.includes(target)) transfer(event.altKey ? "copy" : "move", list, target); }
      else if ([...event.dataTransfer.types].includes(FROM_WINDOW)) {
        let list = [];
        try { list = JSON.parse(event.dataTransfer.getData(FROM_WINDOW)).pfade.filter(p => typeof p === "string"); } catch { /* ungültig */ }
        if (list.length && !list.includes(target)) transfer(event.altKey ? "copy" : "move", list, target);
      } else { if ([...event.dataTransfer.items].some(i => i.webkitGetAsEntry && i.webkitGetAsEntry()?.isDirectory)) return toast("Ordner bitte über die Netzwerkfreigabe kopieren.", true); upload([...event.dataTransfer.files], target); }
    });
  };
  const draggable = (node, entry) => {
    if (!canEdit) return;
    node.draggable = true;
    node.addEventListener("dragstart", event => {
      if (!selected.has(entry.name)) { selected = new Set([entry.name]); anchor = entry.name; paint(); }
      explorer.drag = paths();
      event.dataTransfer.effectAllowed = "copyMove"; event.dataTransfer.setData("text/plain", names().join("\n"));
      try { event.dataTransfer.setData(FROM_WINDOW, JSON.stringify({ pfade: explorer.drag })); } catch { /* egal */ }
    });
    node.addEventListener("dragend", () => { explorer.drag = null; });
  };

  // ---- Darstellung ----
  const rootLink = h("a", { href: "#dateien" }, "Dateien");
  const siblings = async (event, parent) => {
    const r = event.currentTarget.getBoundingClientRect();
    const list = await folders(parent);
    contextMenu(r.left, r.bottom + 4, list.length ? [{ label: "Ordner in „" + (parent.split("/").pop() || "Meine Ordner") + "“", disabled: true, action: () => {} }, ...list.map(name => ({ label: (join(parent, name) === path ? "✓ " : "") + name, icon: "folder", action: () => { location.hash = dirLink(join(parent, name)); } }))] : [{ label: "Keine Unterordner", icon: "folder", disabled: true, action: () => {} }]);
  };
  const sepAt = i => h("button", { class: "sep", "aria-label": "Ordner auf dieser Ebene zeigen", title: "Ordner auf dieser Ebene", onclick: event => siblings(event, parts.slice(0, i).join("/")) }, "›");
  const crumbs = h("div", { class: "crumbs path" }, rootLink, parts.map((p, i) => [sepAt(i), (() => { const a = h("a", { href: dirLink(parts.slice(0, i + 1).join("/")) }, p); dropTarget(a, parts.slice(0, i + 1).join("/"), isAdmin() || recht === "schreiben"); return a; })()]));
  const toolbar = h("div", { class: "xtool" },
    h("a", { class: "btn s icon", href: path ? (parts.length > 1 ? dirLink(parts.slice(0, -1).join("/")) : "#dateien") : "#dateien", "aria-label": "Eine Ebene nach oben", title: "Nach oben" }, icon("up", 18)),
    crumbs,
    path ? h("button", { class: "btn s icon star" + (favorites.has(path) ? " on" : ""), title: "Ordner als Favorit merken", "aria-label": "Favorit", "aria-pressed": String(favorites.has(path)),
      onclick: event => { favorites.toggle(path); event.currentTarget.classList.toggle("on", favorites.has(path)); event.currentTarget.setAttribute("aria-pressed", String(favorites.has(path))); renderFavorites(); } }, "★") : null,
    h("div", { class: "seg", role: "group", "aria-label": "Ansicht" },
      ["liste", "kacheln"].map(mode => h("button", { class: explorer.mode === mode ? "on" : "", "aria-pressed": String(explorer.mode === mode), title: mode === "liste" ? "Liste" : "Kacheln", onclick: () => { explorer.mode = mode; try { localStorage.setItem("basalt-ansicht", mode); } catch { /* egal */ } paint(); } }, icon(mode === "liste" ? "list" : "grid", 16), h("span", { class: "lbl" }, mode === "liste" ? "Liste" : "Kacheln")))),
    canEdit && explorer.clip ? h("button", { class: "btn s", onclick: paste }, icon("paste", 16), "Einfügen (" + explorer.clip.paths.length + ")") : null,
    path && !writable ? h("span", { class: "tag" }, "nur lesen") : null);
  const selbar = h("div", { class: "selbar", hidden: true });
  const selNote = h("div", { class: "selnote", hidden: true });
  const foot = h("div", { class: "xfoot" });
  const menuButton = (label, ico, tone, items) => h("button", { class: "btn s mb mb-" + tone, title: label, "aria-label": label, "aria-haspopup": "menu", onclick: event => { const r = event.currentTarget.getBoundingClientRect(); contextMenu(r.left, r.bottom + 4, items()); } }, icon(ico, 16), h("span", { class: "lbl" }, label), h("span", { class: "caret" }, "▾"));
  const actionItems = () => selected.size ? menuFor(entryOf(names()[0])) : [explorer.clip && canEdit ? { label: "Einfügen", icon: "paste", action: paste } : { label: "Erst Einträge auswählen", icon: "check", disabled: true, action: () => {} }];
  const toolMenus = h("div", { class: "xtool menus" },
    menuButton("Neu", "plus", "green", () => [canEdit ? { label: "Neuer Ordner", icon: "folder", action: newFolder } : { label: "Hier nicht möglich", icon: "folder", disabled: true, action: () => {} }]),
    menuButton("Hinzufügen", "upload", "blue", () => [canEdit ? { label: "Vom Gerät …", icon: "upload", action: () => filePicker.click() } : { label: "Erst einen Ordner öffnen", icon: "upload", disabled: true, action: () => {} },
      isAdmin() ? { label: "Von USB-Stick …", icon: "download", action: () => { location.hash = "usb"; } } : null,
      isAdmin() ? { label: "Aus iCloud …", icon: "download", action: () => { location.hash = "apps"; } } : null].filter(Boolean)),
    menuButton("Auswahl", "check", "amber", actionItems),
    menuButton("Werkzeuge", "spark", "violet", () => [shareName ? { label: "Frühere Versionen (Zeitreise)", icon: "clock", action: () => { location.hash = "zeitreise/" + encodeURIComponent(shareName); } } : null,
      { label: "Papierkorb", icon: "trash", action: () => { location.hash = "papierkorb"; } }, { label: "Neu laden", icon: "up", action: reload }].filter(Boolean)),
    menuButton("Ansicht", "grid", "gray", () => [
      { label: (explorer.mode === "liste" ? "✓ " : "") + "Liste", icon: "list", action: () => { explorer.mode = "liste"; paint(); } },
      { label: (explorer.mode === "kacheln" ? "✓ " : "") + "Kacheln", icon: "grid", action: () => { explorer.mode = "kacheln"; paint(); } }, "-",
      ...[["kompakt", "Kompakt"], ["normal", "Normal"], ["gross", "Groß"]].map(([v, l]) => ({ label: (explorer.density === v ? "✓ " : "") + "Dichte: " + l, icon: "list", action: () => { explorer.density = v; keep(); paint(); } })), "-",
      ...[["s", "Größe"], ["k", "Art"], ["d", "Geändert"]].map(([k, l]) => ({ label: (explorer.cols[k] ? "✓ " : "") + "Spalte „" + l + "“", icon: "file", action: () => { explorer.cols[k] = !explorer.cols[k]; keep(); paint(); } })), "-",
      ...[50, 100, 200, 500].map(n => ({ label: (explorer.size === n ? "✓ " : "") + n + " Einträge pro Seite", icon: "file", action: () => { explorer.size = n; explorer.page = 1; keep(); refetch(); } }))]));
  const body = h("div", { class: "xbody" });
  const previewBtn = h("button", { class: "btn s icon" + (explorer.preview ? " on" : ""), title: "Vorschau-Leiste ein- oder ausblenden", "aria-label": "Vorschau-Leiste", "aria-pressed": String(explorer.preview),
    onclick: () => { explorer.preview = !explorer.preview; try { localStorage.setItem("basalt-vorschau", explorer.preview ? "an" : "aus"); } catch { /* egal */ } previewBtn.classList.toggle("on", explorer.preview); previewBtn.setAttribute("aria-pressed", String(explorer.preview)); paint(); } }, icon("grid", 16));
  toolMenus.append(h("span", { class: "grow" }), previewBtn, toolbar.querySelector(".seg"));
  const downloadSel = () => { const list = paths(), single = list.length === 1 && !entryOf(names()[0]).ordner; const a = h("a", { href: single ? fileUrl(list[0]) : zipUrl(list), download: "" }); document.body.append(a); a.click(); a.remove(); };
  const fab = h("div", { class: "fab", role: "toolbar", "aria-label": "Aktionen für die Auswahl", hidden: true });
  const details = h("aside", { class: "card xdetails", "aria-label": "Details", hidden: true });
  const listBox = h("section", { class: "xlist" }, body);
  dropTarget(listBox, path, canEdit);

  const rowFor = entry => {
    const on = selected.has(entry.name), cut = explorer.clip?.mode === "cut" && explorer.clip.paths.includes(full(entry.name));
    const check = h("span", { class: "ckc", role: "checkbox", "aria-checked": String(on), "aria-label": entry.name + " auswählen", onclick: event => { event.stopPropagation(); toggleOne(entry.name); } },
      h("span", { class: "ck" + (on ? " on" : "") }, on ? icon("check", 14) : null));
    const more = h("button", { class: "more", "aria-label": "Menü für " + entry.name, onclick: event => { event.stopPropagation(); const r = event.currentTarget.getBoundingClientRect(); contextMenu(r.left - 190, r.bottom, menuFor(entry)); } }, icon("more", 18));
    const name = entry.ordner ? h("a", { class: "n", href: dirLink(full(entry.name)), onclick: event => event.stopPropagation() }, entry.name) : h("span", { class: "n" }, entry.name);
    const row = h("div", { class: "xrow" + (on ? " on" : "") + (cut ? " cut" : "") + (entry.ordner ? " isdir" : ""), role: "row", "data-name": entry.name, tabindex: "-1" },
      check, h("span", { class: "f" }, fileIcon(entry, true, full(entry.name)), name), h("span", { class: "s" }, entry.ordner ? "–" : size(entry.groesse)), h("span", { class: "k" }, h("b", { class: "pill t-" + typeOf(entry) }, kindLabel(entry))), h("span", { class: "d" }, when(entry.zeit)), more);
    row.addEventListener("click", event => select(entry, event));
    row.addEventListener("dblclick", () => open(entry));
    row.addEventListener("contextmenu", event => { event.preventDefault(); contextMenu(event.clientX, event.clientY, menuFor(entry)); });
    draggable(row, entry);
    if (entry.ordner) dropTarget(row, full(entry.name));
    return row;
  };
  const tileFor = entry => {
    const on = selected.has(entry.name);
    const thumb = !entry.ordner && PREVIEW.test(entry.name) && entry.groesse < 80e6
      ? thumbImg(full(entry.name), "mittel", entry.groesse < 8e6) : fileIcon(entry);
    const tile = h("div", { class: "tile2" + (on ? " on" : ""), role: "gridcell", "data-name": entry.name, tabindex: "-1" },
      h("div", { class: "th" }, thumb), h("b", {}, entry.name), h("small", {}, entry.ordner ? "Ordner" : size(entry.groesse)),
      h("button", { class: "more", "aria-label": "Menü für " + entry.name, onclick: event => { event.stopPropagation(); const r = event.currentTarget.getBoundingClientRect(); contextMenu(r.left - 190, r.bottom, menuFor(entry)); } }, icon("more", 18)));
    tile.addEventListener("click", event => select(entry, event));
    tile.addEventListener("dblclick", () => open(entry));
    tile.addEventListener("contextmenu", event => { event.preventDefault(); contextMenu(event.clientX, event.clientY, menuFor(entry)); });
    draggable(tile, entry);
    if (entry.ordner) dropTarget(tile, full(entry.name));
    return tile;
  };
  const header = list => {
    const on = list.filter(e => selected.has(e.name)).length, state = !on ? "" : on === list.length ? " on" : " mid";
    const all = h("span", { class: "ckc", role: "checkbox", "aria-checked": on === list.length ? "true" : on ? "mixed" : "false", "aria-label": "Alle auf dieser Seite auswählen", tabindex: "0",
      onclick: () => { if (on === list.length) list.forEach(e => selected.delete(e.name)); else list.forEach(e => selected.add(e.name)); paint(); } },
      h("span", { class: "ck" + state }, on === list.length ? icon("check", 14) : on ? icon("minus", 14) : null));
    return h("div", { class: "xrow head", role: "row" }, all,
      [["name", "Name", "f"], ["groesse", "Größe", "s"], ["art", "Art", "k"], ["zeit", "Geändert", "d"]].map(([key, label, cls]) =>
        h("button", { class: cls, onclick: () => { explorer.sort = { key, dir: explorer.sort.key === key ? -explorer.sort.dir : 1 }; explorer.page = 1; refetch(); } }, label, explorer.sort.key === key ? (explorer.sort.dir > 0 ? " ▴" : " ▾") : "")), h("span", {}));
  };
  const paint = () => {
    const total = gesamt, list = eintraege, everything = { length: total }, pages = seiten;
    show(body, !everything.length ? emptyBox("ordner", !path ? (isAdmin() ? "Noch kein Ordner vorhanden." : "Dir ist noch kein Ordner freigegeben.") : canEdit ? "Dieser Ordner ist leer. Zieh Dateien hierher oder wähle „Dateien hinzufügen“." : "Dieser Ordner ist leer.", path && canEdit ? h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: () => filePicker.click() }, icon("upload", 16), "Dateien hinzufügen")) : null)
      : explorer.mode === "kacheln" ? h("div", { class: "xgrid", role: "grid" }, list.map(tileFor)) : [header(list), list.map(rowFor)]);
    // Hinweis „alle auswählen“ und Fußzeile mit Seiten
    const pageAll = list.length && list.every(e => selected.has(e.name));
    selNote.hidden = !(pageAll && everything.length > list.length) && !(selected.size === everything.length && everything.length > 1 && everything.length > list.length);
    if (!selNote.hidden) show(selNote, selected.size === everything.length ? ["Alle " + everything.length + " Einträge gewählt. ", h("button", { class: "link", onclick: () => { selected = new Set(); paint(); } }, "Auswahl aufheben")]
      : [list.length + " Einträge dieser Seite gewählt. ", h("button", { class: "link", onclick: selectAll }, "Stattdessen alle " + everything.length + " wählen")]);
    const items = names().map(entryOf), bytes = selected.size === gesamt && allBytes !== null ? allBytes : items.reduce((s, e) => s + (e.groesse || 0), 0);
    selbar.hidden = true;
    listBox.className = "xlist dens-" + explorer.density + Object.keys(explorer.cols).filter(k => !explorer.cols[k]).map(k => " no-" + k).join("");
    listBox.style.setProperty("--cols", "2.5rem minmax(0, 1fr)" + (explorer.cols.s ? " 5.625rem" : "") + (explorer.cols.k ? " 8.125rem" : "") + (explorer.cols.d ? " 9.375rem" : "") + " 2rem");
    fab.hidden = !(items.length && explorer.pointer === "touch");
    if (!fab.hidden) show(fab, h("b", {}, items.length + " gewählt"), h("button", { onclick: downloadSel }, icon("download", 16), "Laden"), h("button", { onclick: () => copyToClip("copy") }, icon("copy", 16), "Kopieren"),
      canEdit ? h("button", { onclick: () => choose("move") }, icon("move", 16), "Verschieben") : null, canEdit ? h("button", { class: "red", onclick: () => remove(paths()) }, icon("trash", 16), "Löschen") : null);
    const selLbl = toolMenus.querySelector(".mb-amber .lbl"); if (selLbl) selLbl.textContent = items.length ? "Auswahl · " + items.length : "Auswahl";
    const go = (n, ico, label, off) => h("button", { class: "pg", disabled: off, "aria-label": label, onclick: () => { explorer.page = n; refetch(); } }, icon(ico, 16));
    const numbers = []; for (let n = Math.max(1, explorer.page - 2); n <= Math.min(pages, explorer.page + 2); n++) numbers.push(h("button", { class: "pg" + (n === explorer.page ? " cur" : ""), "aria-current": n === explorer.page ? "page" : null, onclick: () => { explorer.page = n; refetch(); } }, String(n)));
    show(foot, h("div", { class: "pages" }, pages > 1 ? [go(1, "first", "Erste Seite", explorer.page === 1), go(explorer.page - 1, "prev", "Vorherige Seite", explorer.page === 1), numbers, go(explorer.page + 1, "next", "Nächste Seite", explorer.page === pages), go(pages, "last", "Letzte Seite", explorer.page === pages)] : null),
      h("span", { class: "grow" }), items.length ? h("b", {}, items.length + " von " + everything.length + " ausgewählt" + (bytes ? " · " + size(bytes) : "")) : h("span", {}, count(everything.length, "Element", "Elemente")),
      h("button", { class: "pg", "aria-label": "Neu laden", onclick: reload }, icon("up", 16)));
    // Details
    details.hidden = !explorer.preview;
    if (explorer.preview && items.length === 1) {
      const entry = items[0], p = full(entry.name), kv = (a, b) => h("div", { class: "kv" }, h("span", {}, a), h("span", {}, b));
      show(details, !entry.ordner && PREVIEW.test(entry.name) && entry.groesse < 80e6 ? thumbImg(p, "gross", entry.groesse < 25e6, { alt: "Vorschau von " + entry.name, loading: "eager" }) : h("div", { class: "pvicon" }, fileIcon(entry)),
        h("h2", {}, entry.name), kv("Art", kindLabel(entry)), kv("Größe", entry.ordner ? "–" : size(entry.groesse)), kv("Geändert", when(entry.zeit)), kv("Ort", path || "Hauptordner"),
        entry.ordner ? h("a", { class: "btn primary", href: dirLink(p) }, "Öffnen") : h("a", { class: "btn primary", href: fileUrl(p), download: entry.name }, icon("download"), "Herunterladen"),
        canEdit ? h("button", { class: "btn", onclick: () => rename(entry.name) }, icon("edit"), "Umbenennen") : null);
    } else if (explorer.preview && items.length > 1) {
      show(details, h("div", { class: "pvicon" }, emptyArt("ordner")), h("h2", {}, items.length + " Einträge gewählt"), bytes ? h("div", { class: "muted small" }, size(bytes)) : null,
        h("button", { class: "btn primary", onclick: downloadSel }, icon("download"), "Als ZIP laden"));
    } else if (explorer.preview) {
      show(details, h("div", { class: "pvicon" }, emptyArt("ordner")), h("h2", {}, parts.length ? parts[parts.length - 1] : "Dateien"),
        h("div", { class: "muted small" }, count(everything.length, "Element", "Elemente")), h("div", { class: "muted small" }, "Wähle eine Datei, um hier die Vorschau zu sehen."));
    }
    show(toolMenus.querySelector(".seg"), ["liste", "kacheln"].map(mode => h("button", { class: explorer.mode === mode ? "on" : "", "aria-pressed": String(explorer.mode === mode), title: mode === "liste" ? "Liste" : "Kacheln", onclick: () => { explorer.mode = mode; try { localStorage.setItem("basalt-ansicht", mode); } catch { /* egal */ } paint(); } }, icon(mode === "liste" ? "list" : "grid", 16), h("span", { class: "lbl" }, mode === "liste" ? "Liste" : "Kacheln"))));
  };
  // Lasso: mit der Maus auf freier Fläche einen Rahmen aufziehen
  listBox.addEventListener("pointerdown", event => {
    if (event.pointerType !== "mouse" || event.button !== 0 || event.target.closest(".xrow, .tile2, button, a, .ckc")) return;
    const start = { x: event.clientX, y: event.clientY }, base = event.shiftKey || event.ctrlKey || event.metaKey ? new Set(selected) : new Set();
    let band = null;
    const move = e => {
      if (!band && Math.hypot(e.clientX - start.x, e.clientY - start.y) < 6) return;
      if (!band) { band = h("div", { class: "lasso" }); document.body.append(band); }
      const x1 = Math.min(start.x, e.clientX), y1 = Math.min(start.y, e.clientY), x2 = Math.max(start.x, e.clientX), y2 = Math.max(start.y, e.clientY);
      band.style.left = x1 + "px"; band.style.top = y1 + "px"; band.style.width = x2 - x1 + "px"; band.style.height = y2 - y1 + "px";
      selected = new Set(base);
      for (const node of listBox.querySelectorAll(".xrow[data-name], .tile2[data-name]")) { const r = node.getBoundingClientRect(); if (r.right >= x1 && r.left <= x2 && r.bottom >= y1 && r.top <= y2) selected.add(node.dataset.name); }
      paintSelection();
    };
    const up = () => { document.removeEventListener("pointermove", move); document.removeEventListener("pointerup", up); if (band) { band.remove(); lassoDone = true; setTimeout(() => { lassoDone = false; }, 0); paint(); } };
    document.addEventListener("pointermove", move); document.addEventListener("pointerup", up);
  });
  let lassoDone = false;
  const paintSelection = () => { for (const node of listBox.querySelectorAll("[data-name]")) { const on = selected.has(node.dataset.name); node.classList.toggle("on", on); const ck = node.querySelector(".ck"); if (ck) ck.classList.toggle("on", on); } };
  listBox.addEventListener("click", event => { if (!lassoDone && explorer.pointer !== "touch" && (event.target === listBox || event.target === body || event.target.classList.contains("xgrid"))) { selected = new Set(); paint(); } });

  // ---- Ordnerbaum ----
  const tree = h("div", { class: "xtree", role: "navigation", "aria-label": "Ordner" });
  const treeNode = async (nodePath, name, depth) => {
    const wrap = h("div", { role: "treeitem" });
    const here = nodePath === path, inside = path.startsWith(nodePath + "/");
    const kids = h("div", { role: "group" });
    let opened = explorer.open.has(nodePath) || inside || here;
    const load = async () => { if (!kids.childElementCount) for (const child of await folders(nodePath)) kids.append(await treeNode(join(nodePath, child), child, depth + 1)); };
    const arrow = h("button", { class: "arrow" + (opened ? " open" : ""), "aria-label": "Auf- oder zuklappen", onclick: async event => {
      event.preventDefault(); opened = !opened; if (opened) { explorer.open.add(nodePath); await load(); } else explorer.open.delete(nodePath);
      arrow.classList.toggle("open", opened); kids.hidden = !opened; } }, icon("chevron", 14));
    const label = h("a", { class: "tn" + (here ? " on" : ""), href: dirLink(nodePath) }, h("span", { class: "tf fc" + folderTone(nodePath) }, icon("folder", 16)), name);
    const line = h("div", { class: "tline" }, arrow, label);
    line.style.paddingLeft = (0.25 + depth * 1) + "rem";
    dropTarget(line, nodePath, isAdmin() || (nodePath.split("/")[0] && true));
    wrap.append(line, kids);
    if (opened) await load(); else kids.hidden = true;
    return wrap;
  };
  const favBox = h("div", { class: "favs" });
  function renderFavorites() {
    const favs = favorites.list(), recent = recents.list().filter(p => !favs.includes(p)).slice(0, 4);
    const link = (p, ico) => h("a", { class: "tn" + (p === path ? " on" : ""), href: dirLink(p), title: p }, h("span", { class: "tf fc" + folderTone(p) }, icon(ico, 16)), p.split("/").pop());
    show(favBox, h("div", { class: "thead" }, "Schnellzugriff"),
      favs.map(p => link(p, "folder")), recent.map(p => link(p, "folder")),
      favs.length || recent.length ? null : h("div", { class: "muted small qhint" }, "Mit ★ oben heftest du Ordner hier an. Zuletzt geöffnete erscheinen automatisch."));
  }
  renderFavorites();
  (async () => {
    const top = await folders("");
    if (token !== view) return;
    tree.append(favBox, h("div", { class: "thead" }, "Meine Ordner"));
    for (const name of top) tree.append(await treeNode(name, name, 0));
    tree.append(h("div", { class: "thead" }, "Orte"), h("a", { class: "tn", href: "#papierkorb" }, icon("trash", 16), "Papierkorb"), h("a", { class: "tn", href: "#zeitreise" }, icon("clock", 16), "Zeitreise"));
  })().catch(() => {});

  show(main, h("div", { class: "explorer" }, tree, h("div", { class: "xmain" }, toolbar, toolMenus, selNote, h("div", { class: "xwrap" }, listBox, details), foot, fab)));
  paint();

  // ---- Liste aktuell halten: alle paar Sekunden nach Änderungen im Ordner fragen ----
  if (path) {
    let last = null;
    const standUrl = "/api/files?stand=1&pfad=" + encodeURIComponent(path);
    const poll = async () => {
      if (token !== view) return;
      if (!document.hidden && !document.querySelector("dialog[open], .ctx, .lasso") && !explorer.drag) {
        try {
          const { stand } = await api(standUrl);
          if (last !== null && stand !== last) await refetch();
          last = stand;
        } catch { /* nächster Versuch */ }
      }
      setTimeout(poll, 4000);
    };
    poll();
  }

  // ---- Tastatur ----
  if (explorer.keys) document.removeEventListener("keydown", explorer.keys);
  explorer.keys = event => {
    if (token !== view) { document.removeEventListener("keydown", explorer.keys); return; }
    if (document.querySelector("dialog[open], .ctx") || /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName)) return;
    const mod = event.metaKey || event.ctrlKey, key = event.key.toLowerCase();
    if (mod && key === "a") { event.preventDefault(); selectAll(); }
    else if (mod && key === "c" && selected.size) { event.preventDefault(); copyToClip("copy"); }
    else if (mod && key === "x" && selected.size && canEdit) { event.preventDefault(); copyToClip("cut"); }
    else if (mod && key === "v") { event.preventDefault(); paste(); }
    else if (key === "escape") { selected = new Set(); paint(); }
    else if (key === "enter" && selected.size === 1) open(entryOf(names()[0]));
    else if (key === "f2" && selected.size === 1 && canEdit) { event.preventDefault(); rename(names()[0]); }
    else if ((key === "delete" || key === "backspace") && selected.size && canEdit) { event.preventDefault(); remove(paths()); }
  };
  document.addEventListener("keydown", explorer.keys);
}

function needFolder() {
  if (!location.hash.startsWith("#dateien")) location.hash = "dateien";
  toast(isAdmin() ? "Öffne zuerst den Ordner, in den die Dateien sollen." : "Öffne zuerst einen Ordner, in dem du schreiben darfst.");
}

// ---------- Hochladen (nacheinander, damit der Pi nicht überlastet wird) ----------
let queue = Promise.resolve();
const showsFolder = folder => location.hash.replace(/\/$/, "") === dirLink(folder);
function upload(list, folder) {
  if (!list.length) return;
  if (!folder) return needFolder();
  let panel = document.querySelector(".uploads");
  if (!panel) {
    panel = h("div", { class: "card uploads", role: "status" }, h("div", { class: "cardhead" }, h("h2", {}, "Übertragungen"), h("button", { class: "btn", onclick: () => panel.hidden = true }, "Ausblenden")));
    document.body.append(panel);
  }
  panel.hidden = false;
  for (const file of list) {
    const state = h("span", { class: "muted small" }, "wartet");
    const progress = h("progress", { max: 1, value: 0 });
    panel.append(h("div", {}, h("div", { class: "kv" }, h("span", {}, file.name), state), progress));
    queue = queue.then(() => file.size > BIG_FILE ? uploadBig(file, folder, state, progress) : new Promise(done => {
      const request = new XMLHttpRequest();
      request.open("POST", "/api/upload?pfad=" + encodeURIComponent(folder) + "&name=" + encodeURIComponent(file.name));
      request.setRequestHeader("X-Basalt", "1");
      request.upload.onprogress = e => { if (e.lengthComputable) { progress.value = e.loaded / e.total; state.textContent = Math.round(progress.value * 100) + " %"; } };
      request.onloadend = () => {
        let data = {};
        try { data = JSON.parse(request.responseText); } catch { /* keine Antwort */ }
        if (request.status === 200) { progress.value = 1; state.textContent = data.name === file.name ? "fertig" : "gespeichert als " + data.name; if (showsFolder(folder)) route(); }
        else { state.textContent = data.fehler || "Abgebrochen (Speicher voll oder Verbindung weg?)"; state.className = "error"; }
        done();
      };
      request.send(file);
    }));
  }
}
// Große Dateien in Stücken: bricht die Verbindung ab, geht es an der letzten Stelle weiter (auch nach erneutem Auswählen)
const BIG_FILE = 16 * 1024 * 1024, PART = 8 * 1024 * 1024;
const uploadId = (folder, file) => { let a = 0x811c9dc5, b = 0x1b873593; for (const c of folder + "|" + file.name + "|" + file.size + "|" + file.lastModified) { a = Math.imul(a ^ c.charCodeAt(0), 16777619) >>> 0; b = Math.imul(b + c.charCodeAt(0), 2246822519) >>> 0; } return a.toString(16).padStart(8, "0") + b.toString(16).padStart(8, "0"); };
const sendPart = (folder, file, id, offset, blob, onProgress) => new Promise(resolve => {
  const request = new XMLHttpRequest();
  request.open("POST", "/api/upload/teil?pfad=" + encodeURIComponent(folder) + "&name=" + encodeURIComponent(file.name) + "&id=" + id + "&offset=" + offset + "&gesamt=" + file.size);
  request.setRequestHeader("X-Basalt", "1");
  request.upload.onprogress = e => { if (e.lengthComputable) onProgress(e.loaded); };
  request.onloadend = () => { let data = {}; try { data = JSON.parse(request.responseText); } catch { /* keine Antwort */ } resolve({ status: request.status, data }); };
  request.send(blob);
});
async function uploadBig(file, folder, state, progress) {
  const id = uploadId(folder, file);
  const wait = ms => new Promise(r => setTimeout(r, ms));
  let failures = 0;
  const have = async () => { try { return (await api("/api/upload/stand?pfad=" + encodeURIComponent(folder) + "&id=" + id)).groesse; } catch { return null; } };
  let offset = (await have()) || 0;
  if (offset >= file.size) offset = 0;
  if (offset) state.textContent = "setzt bei " + size(offset) + " fort";
  while (offset < file.size) {
    const end = Math.min(file.size, offset + PART), base = offset;
    const result = await sendPart(folder, file, id, base, file.slice(base, end), loaded => { progress.value = (base + loaded) / file.size; state.textContent = Math.round(progress.value * 100) + " %"; });
    if (result.status === 200) {
      failures = 0;
      if (result.data.fertig) { progress.value = 1; state.textContent = result.data.name === file.name ? "fertig" : "gespeichert als " + result.data.name; if (showsFolder(folder)) route(); return; }
      offset = result.data.groesse; continue;
    }
    if (result.status === 409) { const now = await have(); if (now === null) { failures++; } else { offset = now; failures++; } }
    else if (result.status >= 400 && result.status < 500 && result.status !== 0) { state.textContent = result.data.fehler || "Abgebrochen"; state.className = "error"; return; }
    else failures++;
    if (failures > 6) { state.textContent = "Verbindung weg. Die Datei später erneut wählen, dann geht es an dieser Stelle weiter."; state.className = "error"; return; }
    state.textContent = "Verbindung unterbrochen, neuer Versuch …"; await wait(Math.min(10000, 1000 * failures * 2));
    const now = await have(); if (now !== null) offset = now;
  }
}
window.addEventListener("beforeunload", e => {
  if ([...document.querySelectorAll(".uploads progress")].some(p => p.value < 1 && !p.parentElement.querySelector(".error"))) e.preventDefault();
});

// ---------- Aufträge im Hintergrund ----------
const jobs = { timer: null, seen: new Map(), box: null };
function watchJobs() {
  if (jobs.timer) return;
  if (!jobs.box) { jobs.box = h("div", { class: "jobs", role: "status", "aria-live": "polite", hidden: true }); document.body.append(jobs.box); }
  const tick = async () => {
    let list = [];
    try { list = (await api("/api/auftraege")).auftraege; } catch { /* nächster Versuch */ }
    const shown = [];
    for (const job of list) {
      const before = jobs.seen.get(job.id);
      if (job.zustand === "laeuft") { jobs.seen.set(job.id, "laeuft"); shown.push(job); continue; }
      if (before === "laeuft") {
        jobs.seen.set(job.id, job.zustand);
        const packing = job.art === "packen", verb = packing ? "Packen" : "Kopieren";
        if (job.zustand === "fertig") toast(packing ? job.titel + " gepackt: " + job.neu[0].split("/").pop() : job.titel + " nach „" + job.ziel.split("/").pop() + "“ kopiert" + (job.uebersprungen ? ", " + job.uebersprungen + " übersprungen" : "") + (job.ersetzt ? ", " + job.ersetzt + " ersetzt" : "") + ".");
        else toast(job.zustand === "abgebrochen" ? verb + " abgebrochen." : verb + " fehlgeschlagen: " + job.fehler, job.zustand !== "abgebrochen");
        if (location.hash.startsWith("#dateien")) { explorer.cache.clear(); route(); }
      }
    }
    jobs.box.hidden = !shown.length;
    show(jobs.box, shown.map(job => {
      const percent = job.gesamt_bytes ? Math.min(100, job.fertig_bytes / job.gesamt_bytes * 100) : 0;
      const bar = h("progress", { max: "100", value: String(percent), "aria-label": "Fortschritt" });
      return h("div", { class: "job" }, h("div", { class: "jobhead" }, h("b", {}, (job.art === "packen" ? "Packe " : "Kopiere ") + job.titel), h("button", { class: "link", onclick: async () => { try { await api("/api/auftraege/abbrechen", { id: job.id }); } catch (error) { report(error); } } }, "Abbrechen")),
        bar, h("div", { class: "muted small" }, size(job.fertig_bytes) + " von " + size(job.gesamt_bytes) + " · in „" + job.ziel.split("/").pop() + "“"));
    }));
    jobs.timer = shown.length ? setTimeout(() => { jobs.timer = null; tick(); }, 800) : null;
  };
  jobs.timer = setTimeout(() => { jobs.timer = null; tick(); }, 0);
}

// ---------- Suche ----------
const searchState = { art: "", scope: "alle" };
const SEARCH_KINDS = [["", "Alle"], ["bild", "Bilder"], ["video", "Videos"], ["audio", "Musik"], ["text", "Dokumente"], ["archiv", "Archive"], ["ordner", "Ordner"]];
async function search(token, query) {
  show(main, h("div", { class: "muted" }, "Suche läuft …"));
  const scope = searchState.scope === "hier" && explorer.pagePath ? explorer.pagePath : "";
  const { treffer, gekuerzt, index } = await api("/api/search?q=" + encodeURIComponent(query) + "&art=" + searchState.art + (scope ? "&in=" + encodeURIComponent(scope) : ""));
  if (token !== view) return;
  const rows = treffer.map(t => h("div", { class: "item" }, h("a", { class: "open", href: dirLink(t.ordner ? t.pfad : t.pfad.split("/").slice(0, -1).join("/")) },
    fileIcon(t), h("span", { class: "n" }, t.pfad), h("span", { class: "s" }, size(t.groesse)), h("span", { class: "d" }, when(t.zeit)))));
  const chip = (label, on, action) => h("button", { class: "btn s chip" + (on ? " on" : ""), "aria-pressed": String(on), onclick: action }, label);
  const chips = h("div", { class: "chips" }, SEARCH_KINDS.map(([v, l]) => chip(l, searchState.art === v, () => { searchState.art = v; route(); })),
    explorer.pagePath ? [h("span", { class: "grow" }), chip("Überall", searchState.scope !== "hier", () => { searchState.scope = "alle"; route(); }), chip("Nur in „" + explorer.pagePath.split("/").pop() + "“", searchState.scope === "hier", () => { searchState.scope = "hier"; route(); })] : null);
  const note = index && index.bereit ? "Index vom " + when(index.stand) + " mit " + index.anzahl.toLocaleString("de-DE") + " Einträgen. Neue Dateien erscheinen nach dem nächsten Aufbau." : "Der Suchindex wird noch aufgebaut, bis dahin dauert die Suche länger.";
  show(main, h("h1", {}, "Suche: " + query), chips, gekuerzt ? h("div", { class: "banner" }, "Nicht alle Treffer werden angezeigt. Bitte genauer suchen.") : null,
    h("section", { class: "card pane" }, rows.length ? h("div", { class: "list" }, rows) : h("div", { class: "empty" }, "Nichts gefunden.")),
    h("div", { class: "muted small searchnote" }, note, isAdmin() ? h("button", { class: "link", disabled: index && index.laeuft, onclick: async () => { await api("/api/suche/aufbauen", {}); toast("Suchindex wird aufgebaut."); route(); } }, index && index.laeuft ? " Läuft … (" + index.gezaehlt.toLocaleString("de-DE") + ")" : " Jetzt neu aufbauen") : null));
}

// ---------- Freigaben ----------
function davBase(host) { return "https://" + host + (location.port && location.port !== "443" ? ":" + location.port : "") + "/dav/"; }
function connectLines(host, name) {
  return [h("div", { class: "muted" }, "Windows: Adresse in die Adresszeile des Explorers eingeben. Mac: Finder, „Gehe zu“, „Mit Server verbinden“."),
    h("div", { class: "muted" }, name ? "Benutzername: " + name + ". Passwort: dasselbe wie hier." : "Jeder meldet sich mit seinem MastiffOS-Namen und Passwort an. Der Hauptadministrator heißt basalt."),
    h("div", { class: "muted small" }, "Windows merkt sich je Server nur eine Anmeldung. Für einen anderen Benutzer erst abmelden oder die Verbindung trennen."),
    name ? null : h("div", { class: "muted small" }, "Adresse: \\\\" + host + "\\Ordnername oder smb://" + host + "/Ordnername"),
    h("div", { class: "muted small" }, "Alternativ WebDAV: " + davBase(host) + (name ? encodeURIComponent(name) + "/" : "Ordnername/") + " (verschlüsselt). Mac: Finder, „Mit Server verbinden“. Windows: „Netzlaufwerk verbinden“. iPhone: Dateien, „Mit Server verbinden“.")];
}
function rightsText(share, users) {
  const normal = users.filter(u => u.rolle === "benutzer");
  const count = right => normal.filter(u => share.rechte[u.name] === right).length;
  const parts = [];
  if (count("schreiben")) parts.push(count("schreiben") + " schreiben");
  if (count("lesen")) parts.push(count("lesen") + " lesen");
  const grp = Object.keys(share.rechte).filter(k => k.startsWith("@")).length;
  if (grp) parts.push(grp + (grp === 1 ? " Gruppe" : " Gruppen"));
  return parts.length ? "Admins, " + parts.join(", ") : "nur Admins";
}
function rightsDialog(share, users, groups) {
  const normal = users.filter(u => u.rolle === "benutzer");
  const message = h("div", { class: "error", role: "alert" });
  const groupRows = (groups || []).map(g => {
    let saved = share.rechte["@" + g.name] || "";
    const select = h("select", { class: "field", "aria-label": "Recht für Gruppe " + g.name }, Object.entries(RIGHT).map(([value, label]) => h("option", { value }, label)));
    select.value = saved;
    select.addEventListener("change", async () => {
      message.className = "muted small"; message.textContent = "Wird gespeichert …";
      try { await api("/api/gruppen/rechte", { freigabe: share.name, name: g.name, recht: select.value }); saved = select.value; message.textContent = "Gespeichert."; }
      catch (error) { select.value = saved; message.className = "error"; message.textContent = error.message; }
    });
    return h("label", { class: "right" }, h("span", {}, "Gruppe ", h("b", {}, g.name), h("em", {}, " (" + g.mitglieder.length + ")")), select);
  });
  const rows = normal.map(u => {
    let saved = share.rechte[u.name] || "";
    const select = h("select", { class: "field", "aria-label": "Recht für " + u.name }, Object.entries(RIGHT).map(([value, label]) => h("option", { value }, label)));
    select.value = saved;
    select.addEventListener("change", async () => {
      message.className = "muted small"; message.textContent = "Wird gespeichert …";
      try { await api("/api/shares/rights", { freigabe: share.name, benutzer: u.name, recht: select.value }); saved = select.value; message.textContent = "Gespeichert."; }
      catch (error) { select.value = saved; message.className = "error"; message.textContent = error.message; }
    });
    return h("label", { class: "right" }, h("span", {}, u.name, u.aktiv ? null : h("em", {}, " gesperrt")), select);
  });
  const dialog = h("dialog", { "aria-label": "Rechte für " + share.name });
  dialog.append(h("div", { class: "form" }, h("h2", {}, "Wer darf auf „" + share.name + "“?"),
    h("p", { class: "muted small" }, "Administratoren haben immer Zugriff. Änderungen gelten sofort; offene Netzwerkverbindungen zu dieser Freigabe werden dabei getrennt."),
    share.nur_lesen ? h("div", { class: "banner" }, "Die Freigabe steht auf „nur lesen“. Normale Benutzer können deshalb nichts ändern.") : null,
    groupRows, rows.length ? rows : h("div", { class: "muted" }, "Es gibt noch keine normalen Benutzer. Lege sie auf der Seite „Benutzer“ an."),
    message, h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: () => dialog.close() }, "Fertig"))));
  dialog.addEventListener("close", () => { dialog.remove(); route(); });
  document.body.append(dialog);
  dialog.showModal();
}
function reloadUntilApplied(token, data) {
  if (!data.uebernommen) setTimeout(() => { if (token === view && !document.querySelector("dialog")) route(); }, 2000);
}
async function shares(token) {
  const [data, status, accounts] = [await api("/api/shares"), await api("/api/status"), await api("/api/users")];
  if (token !== view) return;
  deviceBox(status);
  const host = status.adresse || status.hostname;
  const change = async body => { try { await api("/api/shares/update", body); route(); } catch (error) { report(error); } };
  const rows = data.freigaben.map(f => h("tr", {}, h("td", {}, h("div", { class: "name" }, h("a", { href: dirLink(f.name) }, f.name))),
    h("td", { class: "optional" }, h("code", {}, "\\\\" + host + "\\" + f.name), h("br"), h("code", {}, "smb://" + host + "/" + encodeURIComponent(f.name))),
    h("td", {}, h("button", { class: "btn", "aria-label": "Rechte für " + f.name, onclick: () => rightsDialog(f, accounts.benutzer, accounts.gruppen) }, icon("user", 16), rightsText(f, accounts.benutzer))),
    h("td", {}, toggle(f.name + " aktiv", f.aktiv, () => change({ name: f.name, aktiv: !f.aktiv }))),
    h("td", {}, toggle(f.name + " nur lesen", f.nur_lesen, () => change({ name: f.name, nur_lesen: !f.nur_lesen }))),
    h("td", {}, shareState(f, data)),
    h("td", {}, h("button", { class: "btn", onclick: () => ask({ title: "Freigabe „" + f.name + "“ entfernen?", text: "Der Ordner und alle Dateien bleiben erhalten. Er ist dann nur nicht mehr im Netzwerk sichtbar, und die Rechte dafür werden vergessen.", confirm: "Entfernen", action: async () => { await api("/api/shares/remove", { name: f.name }); route(); } }) }, "Entfernen"))));
  show(main, h("div", { class: "cardhead" }, h("h1", {}, "Netzwerkfreigaben"),
    h("div", { class: "actions" }, h("button", { class: "btn", onclick: () => info("So verbindest du dich", connectLines(host)) }, "So verbindest du dich"),
      h("button", { class: "btn primary", onclick: () => ask({ title: "Neue Freigabe", text: "Name des Ordners. Ist er schon vorhanden, wird er freigegeben.", value: "", confirm: "Freigeben", action: async name => { await api("/api/shares/add", { name }); route(); } }) }, icon("plus"), "Neue Freigabe"))),
    data.fehler ? h("div", { class: "banner bad" }, data.fehler) : null,
    data.netz_papierkorb === false ? h("div", { class: "banner" }, icon("alert"), h("span", {}, NO_NET_TRASH)) : null,
    h("section", { class: "card pane" }, rows.length ? h("div", { class: "scroll" }, h("table", { class: "nowrap shares" }, h("tr", {}, ["Ordner", "Adresse", "Zugriff", "Aktiv", "Nur lesen", "Status", ""].map(t => h("th", { class: t === "Adresse" ? "optional" : null }, t))), rows)) : h("div", { class: "empty" }, "Noch keine Freigabe.")));
  reloadUntilApplied(token, data);
}

// ---------- Benutzer (nur Administratoren) ----------
const NET = { ok: "bereit", ohne_passwort: "Passwort neu setzen", belegt: "Name vom System belegt", fehler: "Fehler", unbekannt: "nicht prüfbar" };
function netState(user, data) {
  if (!user.haupt && !data.uebernommen) return h("span", { class: "muted" }, "wird eingerichtet …");
  if (!user.aktiv) return h("span", { class: "muted" }, "gesperrt");
  if (user.netz === "ok") return h("span", {}, NET.ok);
  return h("span", { class: "error" }, NET[user.netz] || "nicht eingerichtet");
}
const passwordFields = label => [{ key: "passwort", label: label || "Passwort (mindestens 8 Zeichen)", type: "password" },
  { key: "wieder", of: "passwort", label: "Passwort wiederholen", type: "password" }];
const ownPassword = shown => ({ key: "bestaetigung", label: "Dein eigenes Passwort zur Bestätigung", type: "password", auto: "current-password", shown });
const userState = { q: "", filter: "alle", sel: new Set() };
const RIGHT_LABEL = { "": "Kein Zugriff", lesen: "Nur lesen", schreiben: "Lesen und schreiben" };
async function usersPage(token) {
  const data = await api("/api/users");
  if (token !== view) return;
  const send = async (path, body) => { await api(path, body); route(); };
  const add = () => askForm({ title: "Neuer Benutzer", confirm: "Anlegen", fields: [
    { key: "name", label: "Benutzername (Kleinbuchstaben und Ziffern)" }, ...passwordFields(),
    { key: "rolle", label: "Rolle", options: [["benutzer", "Benutzer – nur freigegebene Ordner"], ["admin", "Administrator – darf alles"]] },
    { key: "aendern", label: "Passwort beim ersten Login ändern", options: [["0", "Nein, das Passwort bleibt"], ["1", "Ja, Benutzer wählt selbst ein neues"]], value: "1" },
    ownPassword(v => v.rolle === "admin")],
    action: v => send("/api/users/add", { name: v.name.trim().toLowerCase(), passwort: v.passwort, rolle: v.rolle, aendern: v.aendern === "1", bestaetigung: v.bestaetigung }) });
  const help = () => info("So funktionieren die Rechte", h("ul", { class: "limits" }, h("li", {}, "Administratoren sehen und ändern alles."),
    h("li", {}, "Benutzer sehen nur Ordner, für die ein Recht vergeben ist: lesen oder schreiben."), h("li", {}, "Neue Benutzer haben zunächst keinen Zugriff."),
    h("li", {}, "Mit einem Ablaufdatum wird ein Konto automatisch gesperrt, zum Beispiel für Gäste.")));
  const state = u => u.abgelaufen ? ["abgelaufen", "bad"] : !u.aktiv ? ["gesperrt", "bad"] : [null, null];
  const matches = u => {
    const f = userState.filter, q = userState.q.trim().toLowerCase();
    if (f === "admin" && u.rolle !== "admin" || f === "benutzer" && u.rolle !== "benutzer" || f === "gesperrt" && u.aktiv && !u.abgelaufen) return false;
    return !q || u.name.includes(q) || (u.anzeige || "").toLowerCase().includes(q) || (u.notiz || "").toLowerCase().includes(q);
  };
  const counts = { alle: data.benutzer.length, admin: data.benutzer.filter(u => u.rolle === "admin").length, benutzer: data.benutzer.filter(u => u.rolle === "benutzer").length,
    gesperrt: data.benutzer.filter(u => !u.aktiv || u.abgelaufen).length };
  const listBox = h("div", { class: "ulist" }), bulk = h("div", { class: "ubulk", hidden: true }), chips = h("div", { class: "chips", role: "group", "aria-label": "Filter" });
  const selectable = u => !u.haupt && u.name !== me.name;
  const bulkRun = async (label, fn, danger) => {
    const names = [...userState.sel];
    ask({ title: label + " (" + names.length + ")?", text: names.join(", "), confirm: label, danger, action: async () => {
      for (const n of names) { try { await fn(n); } catch (error) { report(error); break; } }
      userState.sel = new Set(); route();
    } });
  };
  const paint = () => {
    userState.sel = new Set([...userState.sel].filter(n => data.benutzer.some(u => u.name === n)));
    show(chips, [["alle", "Alle"], ["admin", "Administratoren"], ["benutzer", "Benutzer"], ["gesperrt", "Gesperrt"]].map(([k, l]) =>
      h("button", { class: "btn s chip" + (userState.filter === k ? " on" : ""), "aria-pressed": String(userState.filter === k), onclick: () => { userState.filter = k; paint(); } }, l + " " + counts[k])));
    const rows = data.benutzer.filter(matches);
    show(listBox, rows.length ? rows.map(u => {
      const [txt, cls] = state(u), own = u.name === me.name;
      const box = selectable(u) ? h("input", { type: "checkbox", class: "ucheck", "aria-label": u.name + " auswählen", checked: userState.sel.has(u.name),
        onclick: e => e.stopPropagation(), onchange: e => { e.target.checked ? userState.sel.add(u.name) : userState.sel.delete(u.name); paint(); } }) : h("span", { class: "ucheck" });
      return h("div", { class: "urow" + (u.aktiv && !u.abgelaufen ? "" : " off"), role: "button", tabindex: "0", onclick: () => userDetail(u.name), onkeydown: e => { if (e.key === "Enter") userDetail(u.name); } },
        box, h("div", { class: "uav " + (u.rolle === "admin" ? "adm" : "") }, (u.anzeige || u.name).slice(0, 1).toUpperCase()),
        h("div", { class: "umain" }, h("b", {}, u.anzeige || u.name, own ? h("span", { class: "muted small" }, " (du)") : null),
          h("span", { class: "muted small" }, u.anzeige ? u.name + " · " : "", u.haupt ? "Hauptadministrator" : ROLE[u.rolle], u.gruppen && u.gruppen.length ? " · " + u.gruppen.join(", ") : "")),
        h("div", { class: "ustat muted small" }, txt ? h("span", { class: "pill " + cls }, txt) : null, u.aendern ? h("span", { class: "pill warn" }, "Passwort offen") : null,
          u.ablauf && !u.abgelaufen ? h("span", { class: "pill warn" }, "bis " + new Date(u.ablauf + "T12:00").toLocaleDateString("de-DE")) : null,
          h("span", {}, u.zuletzt ? "zuletzt " + when(u.zuletzt) : "noch nie angemeldet")),
        h("span", { class: "ugo", "aria-hidden": "true" }, "›"));
    }) : h("div", { class: "empty" }, "Keine passenden Benutzer."));
    bulk.hidden = !userState.sel.size;
    show(bulk, h("b", {}, userState.sel.size + " gewählt"), h("span", { class: "grow" }),
      h("button", { class: "btn", onclick: () => bulkRun("Sperren", n => api("/api/users/update", { name: n, aktiv: false })) }, "Sperren"),
      h("button", { class: "btn", onclick: () => bulkRun("Aktivieren", n => api("/api/users/update", { name: n, aktiv: true })) }, "Aktivieren"),
      h("button", { class: "btn", onclick: () => bulkRun("Abmelden", n => api("/api/users/abmelden", { name: n })) }, "Abmelden"),
      h("button", { class: "btn danger", onclick: () => bulkRun("Löschen", n => api("/api/users/remove", { name: n }), true) }, icon("trash", 16), "Löschen"),
      h("button", { class: "btn", onclick: () => { userState.sel = new Set(); paint(); } }, "Abwählen"));
  };
  const search = h("input", { type: "search", class: "field", placeholder: "Benutzer suchen", "aria-label": "Benutzer suchen", value: userState.q });
  search.addEventListener("input", () => { userState.q = search.value; paint(); });
  const userDetail = async name => {
    const dialog = h("dialog", { class: "wide udlg", "aria-label": "Benutzer " + name });
    const box = h("div", { class: "form" }, h("div", { class: "muted" }, "Lädt …"));
    dialog.append(box);
    dialog.addEventListener("close", () => { dialog.remove(); route(); });
    document.body.append(dialog); dialog.showModal();
    const act = async (path, body) => { try { await api(path, body); await render(); } catch (error) { report(error); } };
    const render = async () => {
      let d, all;
      try { [d, all] = await Promise.all([api("/api/users/detail?name=" + encodeURIComponent(name)), api("/api/users")]); } catch (error) { dialog.close(); report(error); return; }
      const own = name === me.name, locked = own || d.haupt, admin = d.rolle === "admin";
      const [txt, cls] = state(d);
      const anzeige = h("input", { class: "field", value: d.anzeige, maxlength: 60, placeholder: d.name, "aria-label": "Anzeigename", disabled: d.haupt });
      const notiz = h("textarea", { class: "field", rows: 2, maxlength: 300, placeholder: "z. B. Familie, Gast, Büro", "aria-label": "Notiz", disabled: d.haupt }, d.notiz);
      const ablauf = h("input", { class: "field", type: "date", value: d.ablauf, "aria-label": "Konto läuft ab am", disabled: d.haupt || admin && false });
      const msg = h("div", { class: "error", role: "alert" });
      const saveProfile = async () => { msg.textContent = ""; try { await api("/api/users/profil", { name, anzeige: anzeige.value, notiz: notiz.value, ablauf: ablauf.value }); toast("Gespeichert."); await render(); } catch (error) { msg.textContent = error.message; } };
      const setPassword = () => askForm({ title: "Neues Passwort für " + name, text: "Gilt für Weboberfläche und Netzwerk. Der Benutzer wird abgemeldet.", confirm: "Speichern",
        fields: [...passwordFields("Neues Passwort"), { key: "aendern", label: "Beim nächsten Login ändern lassen", options: [["1", "Ja, Benutzer wählt selbst ein neues"], ["0", "Nein, das Passwort bleibt"]] }, ...(admin ? [ownPassword()] : [])],
        action: async v => { await api("/api/users/password", { name, passwort: v.passwort, aendern: v.aendern === "1", bestaetigung: v.bestaetigung }); await render(); } });
      const setRole = () => {
        const next = admin ? "benutzer" : "admin";
        if (next === "admin") askForm({ title: name + " zum Administrator machen?", text: "Administratoren sehen alle Dateien und dürfen alles ändern, auch Benutzer und Updates.", confirm: "Zum Administrator machen",
          fields: [ownPassword()], action: async v => { await api("/api/users/update", { name, rolle: next, bestaetigung: v.bestaetigung }); await render(); } });
        else ask({ title: name + " zum normalen Benutzer machen?", text: "Danach sieht " + name + " nur noch die Ordner, für die ein Recht vergeben ist.", confirm: "Ändern", action: async () => { await api("/api/users/update", { name, rolle: next }); await render(); } });
      };
      const remove = () => ask({ title: "Benutzer „" + name + "“ löschen?", text: "Das Konto und seine Rechte werden entfernt. Dateien bleiben erhalten.", confirm: "Konto löschen", danger: true,
        action: async () => { await api("/api/users/remove", { name }); dialog.close(); } });
      const rightsBox = admin ? h("p", { class: "muted small" }, "Administratoren dürfen alle Ordner lesen und ändern.")
        : h("div", { class: "urights" }, d.rechte.length ? d.rechte.map(r => h("label", { class: "urr" }, h("span", {}, r.name, r.aktiv ? null : h("span", { class: "muted small" }, " (aus)")),
          (() => { const sel = h("select", { class: "field", "aria-label": "Recht an " + r.name }, ["", "lesen", "schreiben"].map(v => h("option", { value: v }, RIGHT_LABEL[v]))); sel.value = r.recht;
            sel.addEventListener("change", () => act("/api/shares/rights", { freigabe: r.name, benutzer: name, recht: sel.value })); return h("div", {}, sel, r.gesamt !== r.recht ? h("div", { class: "muted small" }, "Über Gruppe: " + RIGHT_LABEL[r.gesamt]) : null); })())) : h("p", { class: "muted small" }, "Es gibt noch keine Freigaben."));
      const others = all.benutzer.filter(u => u.rolle === "benutzer" && u.name !== name);
      const copy = !admin && others.length ? (() => { const sel = h("select", { class: "field", "aria-label": "Rechte kopieren von" }, h("option", { value: "" }, "Rechte kopieren von …"), others.map(u => h("option", { value: u.name }, u.anzeige || u.name)));
        sel.addEventListener("change", () => { if (sel.value) ask({ title: "Rechte von " + sel.value + " übernehmen?", text: "Die bisherigen Rechte von " + name + " werden ersetzt.", confirm: "Übernehmen", action: async () => { await api("/api/users/rechte-kopieren", { name, von: sel.value }); await render(); } }); sel.value = ""; });
        return sel; })() : null;
      const groupBox = h("div", { class: "ugroups" }, d.alle_gruppen.length ? d.alle_gruppen.map(g => h("label", { class: "check" },
        h("input", { type: "checkbox", checked: d.gruppen.includes(g), onchange: e => act("/api/users/gruppen", { name, gruppen: e.target.checked ? [...d.gruppen, g] : d.gruppen.filter(x => x !== g) }) }), g))
        : h("p", { class: "muted small" }, "Es gibt noch keine Gruppen. Lege sie oben auf der Seite an."));
      const quota = h("input", { class: "field", type: "number", min: "0", max: "1000000", step: "1", value: String(d.kontingent_gb || 0), "aria-label": "Kontingent in GB" });
      const quotaBytes = (d.kontingent_gb || 0) * 1e9, used = d.belegt || 0, pct = quotaBytes ? Math.min(100, Math.round(used * 100 / quotaBytes)) : 0;
      const quotaBox = h("div", { class: "uquota" }, h("div", { class: "muted small" }, "Belegt: " + size(used) + (quotaBytes ? " von " + size(quotaBytes) + " (" + pct + " %)" : " (kein Kontingent)")),
        quotaBytes ? h("div", { class: "bar" + (pct >= 90 ? " bad" : "") }, (() => { const f = h("span", {}); f.style.width = pct + "%"; return f; })()) : null,
        h("div", { class: "actions left" }, h("label", { class: "label" }, h("span", {}, "Kontingent in GB (0 = unbegrenzt)"), quota),
          h("button", { class: "btn", onclick: () => act("/api/users/kontingent", { name, gb: Math.round(Number(quota.value) || 0) }) }, "Kontingent speichern")),
        h("p", { class: "muted small" }, "Gilt für Uploads in der Weboberfläche und per WebDAV. Dateien, die über Windows oder Mac (SMB) angelegt werden, zählen mit, werden dort aber nicht abgewiesen."));
      const events = d.ereignisse.length ? h("div", { class: "uev" }, d.ereignisse.map(e => h("div", {}, h("span", { class: "muted small" }, when(e.t)), " ", e.text))) : h("p", { class: "muted small" }, "Noch keine Einträge.");
      show(box, h("div", { class: "udh" }, h("div", { class: "uav big " + (admin ? "adm" : "") }, (d.anzeige || name).slice(0, 1).toUpperCase()),
          h("div", {}, h("h2", {}, d.anzeige || name), h("div", { class: "muted small" }, d.anzeige ? name + " · " : "", d.haupt ? "Hauptadministrator" : ROLE[d.rolle], d.erstellt ? " · angelegt " + new Date(d.erstellt * 1000).toLocaleDateString("de-DE") : "")),
          h("span", { class: "grow" }), d.aendern ? h("span", { class: "pill warn" }, "Passwort offen") : null, txt ? h("span", { class: "pill " + cls }, txt) : h("span", { class: "pill ok" }, "aktiv")),
        h("div", { class: "muted small" }, d.zuletzt ? "Zuletzt angemeldet: " + when(d.zuletzt) : "Noch nie angemeldet."),
        d.haupt ? h("p", { class: "muted small" }, "Den Hauptadministrator ändert nur er selbst.") : [
          h("h3", {}, "Profil"), h("label", { class: "label" }, h("span", {}, "Anzeigename"), anzeige), h("label", { class: "label" }, h("span", {}, "Notiz"), notiz),
          h("label", { class: "label" }, h("span", {}, "Konto läuft ab am (leer = nie)"), ablauf), msg, h("div", { class: "actions left" }, h("button", { class: "btn primary", onclick: saveProfile }, "Profil speichern")),
          h("h3", {}, "Gruppen"), groupBox,
          h("h3", {}, "Zugriff auf Ordner"), rightsBox, copy,
          h("h3", {}, "Speicher"), quotaBox,
          h("h3", {}, "Konto"), locked ? h("p", { class: "muted small" }, own ? "Dein eigenes Konto änderst du unter „Mein Konto“." : "") : h("div", { class: "actions left uacts" },
            h("button", { class: "btn", onclick: setPassword }, "Passwort setzen"), h("button", { class: "btn", onclick: setRole }, admin ? "Zum Benutzer machen" : "Zum Administrator machen"),
            h("button", { class: "btn", onclick: () => act("/api/users/update", { name, aktiv: !d.aktiv }) }, d.aktiv ? "Sperren" : "Entsperren"),
            h("button", { class: "btn", onclick: () => act("/api/users/aendern", { name, aendern: !d.aendern }) }, d.aendern ? "Passwortwechsel zurücknehmen" : "Passwortwechsel verlangen"),
            h("button", { class: "btn", onclick: () => ask({ title: name + " überall abmelden?", text: "Alle Sitzungen enden. Das Passwort bleibt.", confirm: "Abmelden", action: () => act("/api/users/abmelden", { name }) }) }, "Überall abmelden"),
            h("button", { class: "btn danger", onclick: remove }, icon("trash", 16), "Löschen"))],
        h("h3", {}, "Letzte Aktivität"), events,
        h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: () => dialog.close() }, "Schließen")));
    };
    await render();
  };

  const addGroup = () => askForm({ title: "Neue Gruppe", text: "Mit Gruppen vergibst du Rechte für mehrere Benutzer auf einmal, zum Beispiel „familie“ oder „buero“.", confirm: "Anlegen",
    fields: [{ key: "name", label: "Gruppenname (Kleinbuchstaben und Ziffern)" }, { key: "info", label: "Beschreibung (freiwillig)", max: 120, optional: true }],
    action: v => send("/api/gruppen/add", { name: v.name.trim().toLowerCase(), info: v.info }) });
  const groupDetail = async g => {
    const dialog = h("dialog", { class: "wide udlg", "aria-label": "Gruppe " + g.name });
    const box = h("div", { class: "form" }, h("div", { class: "muted" }, "Lädt …"));
    dialog.append(box); dialog.addEventListener("close", () => { dialog.remove(); route(); });
    document.body.append(dialog); dialog.showModal();
    const render = async () => {
      let a, sh;
      try { [a, sh] = await Promise.all([api("/api/users"), api("/api/shares")]); } catch (error) { dialog.close(); report(error); return; }
      const grp = a.gruppen.find(x => x.name === g.name);
      if (!grp) { dialog.close(); return; }
      const members = a.benutzer.filter(u => u.rolle === "benutzer");
      const memberRows = members.length ? members.map(u => h("label", { class: "check" }, h("input", { type: "checkbox", checked: u.gruppen.includes(g.name), onchange: async e => {
        try { await api("/api/users/gruppen", { name: u.name, gruppen: e.target.checked ? [...u.gruppen, g.name] : u.gruppen.filter(x => x !== g.name) }); await render(); } catch (error) { report(error); render(); } } }), u.anzeige || u.name))
        : h("p", { class: "muted small" }, "Es gibt noch keine normalen Benutzer.");
      const rightRows = sh.freigaben.map(f => { const sel = h("select", { class: "field", "aria-label": "Recht an " + f.name }, ["", "lesen", "schreiben"].map(v => h("option", { value: v }, RIGHT_LABEL[v])));
        sel.value = f.rechte["@" + g.name] || "";
        sel.addEventListener("change", async () => { try { await api("/api/gruppen/rechte", { freigabe: f.name, name: g.name, recht: sel.value }); toast("Gespeichert."); } catch (error) { report(error); render(); } });
        return h("label", { class: "urr" }, h("span", {}, f.name), sel); });
      show(box, h("h2", {}, "Gruppe „" + g.name + "“"), grp.info ? h("p", { class: "muted" }, grp.info) : null,
        h("h3", {}, "Mitglieder"), h("div", { class: "ugroups" }, memberRows),
        h("h3", {}, "Zugriff auf Ordner"), h("div", { class: "urights" }, rightRows.length ? rightRows : h("p", { class: "muted small" }, "Es gibt noch keine Freigaben.")),
        h("p", { class: "muted small" }, "Ein Benutzer bekommt das höchste Recht aus seinem eigenen Eintrag und allen seinen Gruppen."),
        h("div", { class: "actions" }, h("button", { class: "btn danger", onclick: () => ask({ title: "Gruppe „" + g.name + "“ löschen?", text: "Die Mitglieder bleiben, verlieren aber die Rechte dieser Gruppe.", confirm: "Gruppe löschen", danger: true,
          action: async () => { await api("/api/gruppen/remove", { name: g.name }); dialog.close(); } }) }, icon("trash", 16), "Löschen"), h("button", { class: "btn primary", onclick: () => dialog.close() }, "Schließen")));
    };
    await render();
  };
  const groupCard = h("section", { class: "card pane ugrp" }, h("div", { class: "cardhead" }, h("h2", {}, "Gruppen"), h("button", { class: "btn", onclick: addGroup }, icon("upload", 16), "Neue Gruppe")),
    data.gruppen.length ? h("div", { class: "chips" }, data.gruppen.map(g => h("button", { class: "btn s chip", onclick: () => groupDetail(g), title: g.info || "" }, g.name + " · " + g.mitglieder.length)))
      : h("p", { class: "muted small" }, "Noch keine Gruppen. Mit Gruppen vergibst du Rechte für mehrere Benutzer auf einmal."));
  show(main, h("div", { class: "cardhead" }, h("h1", {}, "Benutzer"), h("div", { class: "actions" }, h("button", { class: "btn", onclick: help }, "Rechte erklärt"),
      h("a", { class: "btn", href: "#freigaben" }, "Rechte nach Ordner"), h("button", { class: "btn primary", onclick: add }, icon("plus"), "Neuer Benutzer"))),
    data.fehler ? h("div", { class: "banner bad" }, data.fehler) : null,
    groupCard, h("div", { class: "utools" }, search, chips), bulk, h("section", { class: "card pane" }, listBox));
  paint();
  reloadUntilApplied(token, data);
}

// ---------- Mein Konto ----------
async function sftpCard() {
  let s;
  try { s = await api("/api/sftp"); } catch { return null; }
  const admin = me.rolle === "admin" || me.name === "basalt";
  const reload = () => route();
  const keys = s.eigene.map(k => h("div", { class: "kv" }, h("span", {}, k.art + " … " + k.ende + (k.kommentar ? " (" + k.kommentar + ")" : "")),
    h("button", { class: "btn", onclick: () => askForm({ title: "Schlüssel entfernen", text: "Mit diesem Schlüssel kommt dann niemand mehr per SFTP herein.", confirm: "Entfernen", danger: true,
      fields: [{ key: "passwort", label: "Zur Bestätigung dein Passwort", type: "password", auto: "current-password" }],
      action: async v => { await api("/api/sftp/schluessel/loeschen", { ende: k.ende, passwort: v.passwort }); reload(); } }) }, "Entfernen")));
  const addKey = () => askForm({ title: "SSH-Schlüssel hinzufügen", text: "Füge den öffentlichen Schlüssel ein (Datei id_ed25519.pub). Den privaten Schlüssel gibst du nie weiter.", confirm: "Hinzufügen",
    fields: [{ key: "schluessel", label: "Öffentlicher Schlüssel", max: 5000 }, { key: "passwort", label: "Zur Bestätigung dein Passwort", type: "password", auto: "current-password" }],
    action: async v => { await api("/api/sftp/schluessel", { schluessel: v.schluessel, passwort: v.passwort }); reload(); } });
  const setup = () => askForm({ title: "SFTP einstellen", text: "Zugang nur mit SSH-Schlüssel, nur zu den eigenen Freigaben, ohne Shell. Dein Router sollte den Port nicht ins Internet weiterleiten.", confirm: "Speichern",
    fields: [{ key: "an", label: "SFTP", options: [["1", "Eingeschaltet"], ["0", "Ausgeschaltet"]], value: s.aktiv ? "1" : "0" }, { key: "port", label: "Port (1024 bis 65535)", value: String(s.port || 2222), max: 5 },
      { key: "passwort", label: "Zur Bestätigung dein Passwort", type: "password", auto: "current-password" }],
    action: async v => { await api("/api/sftp/einstellung", { aktiv: v.an === "1", port: Number(v.port), passwort: v.passwort }); setTimeout(reload, 2500); } });
  const rows = [];
  if (admin) {
    rows.push(kv("Zustand", s.laeuft ? "läuft auf Port " + s.port : s.aktiv ? "wird eingerichtet … oder wartet auf einen Schlüssel" : "aus"));
    if (s.fehler) rows.push(h("div", { class: "banner bad" }, s.fehler));
    if (s.laeuft && s.fingerabdruck) rows.push(kv("Fingerabdruck des Servers", s.fingerabdruck));
    if (s.laeuft) rows.push(h("div", { class: "muted small" }, "Verbinden: sftp -P " + s.port + " BENUTZER@" + location.hostname + ". Benutzer mit Schlüssel: " + (s.benutzer || []).join(", ") + "."));
  }
  rows.push(h("div", { class: "muted small" }, keys.length ? "Deine Schlüssel:" : "Du hast noch keinen Schlüssel hinterlegt. Ohne Schlüssel kommst du nicht per SFTP herein."), ...keys);
  rows.push(h("div", { class: "actions left" }, h("button", { class: "btn", onclick: addKey }, "Schlüssel hinzufügen"), admin ? h("button", { class: "btn primary", onclick: setup }, "SFTP einstellen") : null));
  return card("w1", "SFTP", null, ...rows);
}

async function account(token) {
  if (token !== view) return;
  const change = () => askForm({ title: "Eigenes Passwort ändern", text: "Gilt für Weboberfläche und Netzwerk. Danach meldest du dich neu an.", confirm: "Ändern",
    fields: [{ key: "alt", label: "Bisheriges Passwort", type: "password", auto: "current-password" }, ...passwordFields("Neues Passwort (mindestens 8 Zeichen)")],
    action: async v => {
      await api("/api/password", { alt: v.alt, neu: v.passwort });
      try { sessionStorage.setItem("basalt-passwort", "1"); } catch { /* ohne Hinweis */ }
      showLogin();
    } });
  const sftp = await sftpCard();
  if (token !== view) return;
  show(main, h("h1", {}, "Mein Konto"), h("div", { class: "row" }, card("w1", me.name, null, kv("Rolle", me.name === "basalt" ? "Hauptadministrator" : ROLE[me.rolle]),
    h("div", { class: "actions left" }, h("button", { class: "btn primary", onclick: change }, "Passwort ändern"))), sftp));
}

// ---------- Startseite für normale Benutzer ----------
async function home(token) {
  const data = await api("/api/home");
  if (token !== view) return;
  deviceBox(data);
  const host = data.adresse || data.hostname;
  const tiles = data.freigaben.map(f => h("a", { class: "tile", href: dirLink(f.name) }, h("div", { class: "sq c0" }, icon("folder", 18)),
    h("div", {}, h("b", {}, f.name), h("span", {}, RIGHT[f.recht]))));
  show(main, h("h1", {}, "Hallo " + data.benutzer),
    data.datentraeger_da ? null : h("div", { class: "banner bad" }, "Das Datenlaufwerk ist gerade nicht verfügbar. Bitte einem Administrator Bescheid geben."),
    card("pane", "Meine Ordner", null, tiles.length ? h("div", { class: "tiles wide" }, tiles) : h("div", { class: "empty" }, "Dir ist noch kein Ordner freigegeben. Ein Administrator kann das unter „Freigaben“ ändern.")),
    tiles.length ? h("div", { class: "pair" }, card("pane", "So verbindest du dich", null, h("div", { class: "rows" }, connectLines(host, data.benutzer))),
      card("pane", "Netzwerkadressen", null, h("div", { class: "rows" }, data.freigaben.map(f => kv(f.name, h("code", {}, "\\\\" + host + "\\" + f.name)))))) : null);
}

// ---------- Papierkorb ----------
async function trash(token) {
  const data = await api("/api/trash");
  if (token !== view) return;
  const restore = async (path, body) => { try { await api(path, body); toast("Wiederhergestellt."); route(); } catch (error) { report(error); } };
  const button = action => h("button", { class: "btn", onclick: action }, "Wiederherstellen");
  const table = (titles, rows) => rows.length ? h("div", { class: "scroll" }, h("table", {}, h("tr", {}, titles.map(t => h("th", {}, t))), rows)) : h("div", { class: "empty" }, "Nichts vorhanden.");
  const web = data.eintraege.map(e => h("tr", {}, h("td", {}, h("div", { class: "name" }, e.pfad)), h("td", {}, when(e.zeit)),
    h("td", {}, button(() => restore("/api/trash/restore", { id: e.id })))));
  const net = data.netz.map(e => h("tr", {}, h("td", {}, h("div", { class: "name" }, e.freigabe + "/" + e.pfad)), h("td", {}, size(e.groesse)), h("td", {}, when(e.zeit)),
    h("td", {}, button(() => restore("/api/trash/net-restore", { freigabe: e.freigabe, pfad: e.pfad })))));
  show(main, h("div", { class: "cardhead" }, h("h1", {}, "Papierkorb"),
    isAdmin() ? h("button", { class: "btn danger", disabled: !web.length && !net.length, onclick: () => ask({ title: "Beide Papierkörbe endgültig leeren?", text: "Betrifft alle Benutzer und lässt sich nicht rückgängig machen.", confirm: "Endgültig löschen", danger: true, action: async () => { await api("/api/trash/empty", {}); route(); } }) }, "Alles leeren") : null),
    data.netz_aktiv === false ? h("div", { class: "banner" }, icon("alert"), h("span", {}, NO_NET_TRASH)) : null,
    card("pane", "In der Weboberfläche gelöscht", null, table(["Ursprünglicher Ort", "Gelöscht", ""], web)),
    card("pane", "Über das Netzwerk gelöscht", h("span", { class: "muted small" }, data.netz_bytes ? "belegt " + size(data.netz_bytes) : ""),
      data.netz_gekuerzt ? h("div", { class: "muted small" }, "Angezeigt werden nur die neuesten Einträge.") : null, table(["Ursprünglicher Ort", "Größe", "Gelöscht", ""], net)),
    h("div", { class: "muted small" }, "Der Papierkorb leert sich nicht von selbst." + (isAdmin() ? "" : " Leeren kann ihn nur ein Administrator.")));
}

// ---------- Gesundheit, Platten, Zeitreise, Geräte (0.8.0) ----------
const LEVEL_TEXT = { sehr_gut: "Sehr gut", gut: "Gut", mittel: "Mittel", schlecht: "Schlecht" };
function ring(points, level, big) {
  const ns = "http://www.w3.org/2000/svg", radius = 52, length = 2 * Math.PI * radius;
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 120 120"); svg.setAttribute("class", "ring " + level + (big ? " big" : "")); svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Gesundheit " + points + " von 100");
  const circle = cls => { const c = document.createElementNS(ns, "circle"); for (const [k, v] of Object.entries({ cx: 60, cy: 60, r: radius, class: cls })) c.setAttribute(k, v); return c; };
  const arc = circle("arc");
  arc.setAttribute("stroke-dasharray", (length * points / 100).toFixed(1) + " " + length.toFixed(1));
  arc.setAttribute("transform", "rotate(-90 60 60)");
  const text = document.createElementNS(ns, "text");
  for (const [k, v] of Object.entries({ x: 60, y: 68, "text-anchor": "middle", class: "num" })) text.setAttribute(k, v);
  text.textContent = String(points);
  svg.append(circle("track"), arc, text);
  return svg;
}
const TARGET = { speicher: "#speicher", einstellungen: "#einstellungen", benutzer: "#benutzer", freigaben: "#freigaben", pruefung: "#pruefung", zeitreise: "#zeitreise", geraete: "#geraete", protokoll: "#protokoll" };
async function healthPage(token) {
  const data = await api("/api/gesundheit");
  if (token !== view) return;
  const areas = data.bereiche.map(a => h("div", { class: "kv" }, h("span", {}, a.name), h("span", {}, a.erreicht + " / " + a.max)));
  const open = data.offen.map(c => h("div", { class: "todo " + c.stufe }, icon("alert", 18),
    h("div", {}, h("b", {}, c.titel), h("div", { class: "muted small" }, c.text), c.ziel && TARGET[c.ziel] ? h("a", { class: "small", href: TARGET[c.ziel] }, "Jetzt ansehen") : null)));
  const all = data.bereiche.flatMap(a => a.pruefungen).filter(c => c.stufe === "ok" || c.stufe === "info").map(c => h("div", { class: "kv" }, h("span", {}, c.titel), h("span", { class: "muted" }, c.stufe === "info" ? "Hinweis" : "in Ordnung")));
  show(main, h("h1", {}, "Gesundheit"),
    h("div", { class: "dash" }, card("healthcard", LEVEL_TEXT[data.stufe] || "Gesundheit", null, h("div", { class: "ringbox" }, ring(data.punkte, data.stufe, true), h("div", {}, h("b", {}, data.text), h("div", { class: "muted small" }, data.anzahl_offen ? count(data.anzahl_offen, "offener Punkt", "offene Punkte") : "Nichts zu tun")))),
      card("", "Bereiche", null, h("div", { class: "rows" }, areas)),
      card("span2", "Das solltest du tun", null, open.length ? h("div", { class: "todos" }, open) : h("div", { class: "empty" }, "Alles in Ordnung.")),
      all.length ? card("", "In Ordnung", null, h("div", { class: "rows" }, all)) : null));
}

const DISK_STATE = { gesund: ["ok", "Gesund"], beobachten: ["warn", "Beobachten"], kritisch: ["bad", "Kritisch"], unbekannt: ["muted", "Unbekannt"] };
function disksCard(p, reload) {
  const start = async kind => { try { await api("/api/platten/test", { art: kind }); toast("Test angefordert. Das Ergebnis erscheint nach einigen Minuten."); setTimeout(reload, 4000); } catch (error) { report(error); } };
  const body = [];
  if (!p.vorhanden) body.push(h("div", { class: "empty" }, "Noch keine Messung. Sie läuft alle 30 Minuten."));
  else if (!p.smartctl) body.push(h("div", { class: "muted" }, "smartctl ist nicht installiert oder nicht erreichbar. Zum Nachholen auf dem Gerät: sudo apt install smartmontools"));
  else if (!p.platten.length) body.push(h("div", { class: "empty" }, "Keine Platte meldet Werte."));
  for (const d of p.platten) {
    const [cls, label] = DISK_STATE[d.zustand] || DISK_STATE.unbekannt;
    body.push(h("div", { class: "disk" }, h("div", { class: "cardhead" }, h("b", {}, (d.modell || d.geraet) + (d.seriennummer_ende ? " · …" + d.seriennummer_ende : "")), h("span", { class: "pill " + cls }, label)),
      h("div", { class: "muted small" }, [d.art, d.groesse ? size(d.groesse) : null, d.temperatur !== null && d.temperatur !== undefined ? d.temperatur + " °C" : null, d.jahre !== null && d.jahre !== undefined ? decimal.format(d.jahre) + " Jahre in Betrieb" : null].filter(Boolean).join(" · ")),
      (d.hinweise || []).map(n => h("div", { class: "small " + (n.stufe === "gesund" ? "muted" : "") }, n.text)),
      d.schlaeft ? h("div", { class: "muted small" }, "Die Platte schläft, die Werte sind vom letzten Mal.") : null,
      d.test_laeuft ? h("div", { class: "muted small" }, "Ein Selbsttest läuft.") : null));
  }
  const warn = () => askForm({ title: "Warnschwelle Temperatur", text: "Ab dieser Temperatur (in °C) meldet MastiffOS eine zu heiße Platte.", confirm: "Speichern", fields: [{ key: "t", label: "Grad Celsius", value: String(p.einstellungen.warn_temp), max: 3 }],
    action: async v => { await api("/api/platten/einstellungen", { warn_temp: Number(v.t) }); reload(); } });
  const buttons = isAdmin() && p.smartctl ? h("div", { class: "actions" }, h("button", { class: "btn", onclick: warn }, "Warnschwelle"), h("button", { class: "btn", onclick: () => start("kurz") }, "Kurztest starten"), h("button", { class: "btn", onclick: () => start("lang") }, "Langtest starten")) : null;
  return card("pane", "Plattenzustand", p.zeit ? h("span", { class: "muted small" }, "gemessen " + when(p.zeit)) : null, body, buttons);
}
function forecastCard(f) {
  let text;
  if (!f || f.zustand === "zu_wenig_daten" || f.tage === null && f.zustand === "ok") text = "Noch zu wenige Messwerte. Die Prognose erscheint nach einigen Tagen.";
  else if (f.zustand === "voll") text = "Der Speicher ist praktisch voll.";
  else if (f.zustand !== "ok") text = "Der belegte Platz wächst zurzeit nicht oder nur so langsam, dass es keine Rolle spielt.";
  else text = "Bei jetzigem Tempo (" + size(f.pro_tag) + " pro Tag) ist der Speicher in etwa " + count(f.tage, "Tag", "Tagen") + " voll.";
  return card("", "Prognose", null, h("div", {}, text));
}

const STATE_TEXT = { geaendert: "geändert", geloescht: "gelöscht", gleich: "" };
async function timePage(token, rest) {
  const list = (await api("/api/zeitreise/freigaben")).freigaben;
  if (token !== view) return;
  const admin = isAdmin() ? await api("/api/zeitreise") : null;
  if (token !== view) return;
  const [share = "", point = "", ...path] = rest.map(decodeURIComponent);
  const here = path.join("/");
  const settingsCard = admin ? timeSettings(admin) : null;
  const chooser = list.length ? h("div", { class: "rows" }, list.map(f => h("div", { class: "kv" }, h("a", { href: "#zeitreise/" + encodeURIComponent(f.name) }, f.name),
    h("span", { class: "muted" }, count(f.anzahl, "Zeitpunkt", "Zeitpunkte") + (f.letzter ? ", zuletzt " + when(f.letzter) : ""))))) : h("div", { class: "empty" }, "Es gibt noch keine gesicherten Zeitpunkte." + (isAdmin() ? " Schalte unten die Zeitreise ein." : ""));
  if (!share) return show(main, h("h1", {}, "Zeitreise"), card("", "Freigabe wählen", null, chooser), settingsCard);
  const meta = list.find(f => f.name === share);
  if (!meta) return show(main, h("h1", {}, "Zeitreise"), h("div", { class: "banner bad" }, "Diese Freigabe gibt es nicht oder du hast keinen Zugriff."), h("a", { href: "#zeitreise" }, "Zurück"));
  const points = (await api("/api/zeitreise/punkte?freigabe=" + encodeURIComponent(share))).punkte;
  if (token !== view) return;
  const when2 = p => new Date(p.zeit * 1000).toLocaleString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
  const picker = h("div", { class: "points" }, points.map(p => h("a", { class: "point" + (p.id === point ? " on" : ""), href: "#zeitreise/" + encodeURIComponent(share) + "/" + encodeURIComponent(p.id) }, when2(p))));
  const crumbs = [h("a", { href: "#zeitreise" }, "Zeitreise"), " / ", h("a", { href: "#zeitreise/" + encodeURIComponent(share) + (point ? "/" + encodeURIComponent(point) : "") }, share)];
  path.forEach((part, i) => crumbs.push(" / ", h("a", { href: "#zeitreise/" + encodeURIComponent(share) + "/" + encodeURIComponent(point) + "/" + path.slice(0, i + 1).map(encodeURIComponent).join("/") }, part)));
  let listing = h("div", { class: "empty" }, "Wähle oben einen Zeitpunkt.");
  let diff = null;
  if (point) {
    const query = "freigabe=" + encodeURIComponent(share) + "&punkt=" + encodeURIComponent(point);
    const [dir, changes] = await Promise.all([api("/api/zeitreise/ordner?" + query + "&pfad=" + encodeURIComponent(here)), here ? Promise.resolve(null) : api("/api/zeitreise/unterschiede?" + query)]);
    if (token !== view) return;
    const canWrite = meta.recht === "schreiben";
    const restore = async (name, folder) => {
      const target = join(here, name);
      ask({ title: (folder ? "Ordner „" : "Datei „") + name + "“ zurückholen?", text: "Eine bestehende Datei wird nie überschrieben. Die alte Fassung kommt mit einem Zusatz im Namen neben die aktuelle.", confirm: "Zurückholen",
        action: async () => { const r = await api("/api/zeitreise/zurueck", { freigabe: share, punkt: point, pfad: target }); toast(count(r.dateien, "Datei", "Dateien") + " zurückgeholt."); } });
    };
    const rows = dir.eintraege.map(e => h("tr", {}, h("td", {}, e.ordner ? h("a", { href: "#zeitreise/" + encodeURIComponent(share) + "/" + encodeURIComponent(point) + "/" + join(here, e.name).split("/").map(encodeURIComponent).join("/") }, "📁 " + e.name) : h("span", {}, e.name)),
      h("td", { class: "optional" }, e.ordner ? "" : size(e.groesse)), h("td", { class: "muted" }, STATE_TEXT[e.status] || ""),
      h("td", { class: "right" }, e.ordner ? null : h("a", { class: "btn", href: "/api/zeitreise/datei?" + query + "&pfad=" + encodeURIComponent(join(here, e.name)) }, icon("download", 16), "Laden"),
        canWrite ? h("button", { class: "btn", onclick: () => restore(e.name, e.ordner) }, "Zurückholen") : null)));
    listing = dir.eintraege.length ? h("div", { class: "scroll" }, h("table", {}, h("tr", {}, ["Name", "Größe", "Heute", ""].map(t => h("th", { class: t === "Größe" ? "optional" : "" }, t))), rows)) : h("div", { class: "empty" }, "Der Ordner war damals leer.");
    if (changes) diff = h("div", { class: "muted small" }, "Seit diesem Zeitpunkt: " + count(changes.geaendert, "Datei", "Dateien") + " geändert, " + count(changes.geloescht, "Datei", "Dateien") + " gelöscht" + (changes.unvollstaendig ? " (Zählung unvollständig)" : "") + ".");
  }
  show(main, h("h1", {}, "Zeitreise"), card("", "Zeitpunkt", h("span", { class: "muted small" }, count(points.length, "Zeitpunkt", "Zeitpunkte")), picker),
    card("pane", h("span", {}, crumbs), null, diff, listing,
      meta.recht === "schreiben" ? null : h("div", { class: "muted small" }, "Du darfst hier nur ansehen und laden. Zurückholen braucht Schreibrecht.")), settingsCard);
}
function timeSettings(data) {
  const s = data.einstellungen;
  const save = async body => { try { await api("/api/zeitreise/einstellungen", body); route(); } catch (error) { report(error); } };
  const on = new Set(s.freigaben);
  const rows = data.freigaben.map(f => h("div", { class: "kv" }, h("span", {}, f.name, f.ergebnis === "fehler" ? h("span", { class: "pill bad" }, "Fehler") : null),
    toggle("Zeitreise für " + f.name, on.has(f.name), () => { const next = new Set(on); if (on.has(f.name)) next.delete(f.name); else next.add(f.name); save({ aktiv: s.aktiv || next.size > 0, freigaben: [...next] }); }, !s.aktiv && false)));
  return card("", "Zeitreise einrichten", data.lauf ? h("span", { class: "muted small" }, "letzter Lauf " + when(data.lauf)) : null,
    h("div", { class: "autorow" }, toggle("Zeitreise einschalten", s.aktiv, () => save({ aktiv: !s.aktiv, freigaben: s.freigaben.length ? s.freigaben : data.freigaben.map(f => f.name) })), h("span", {}, "Stündlich sichern")),
    data.veraltet ? h("div", { class: "banner" }, icon("alert", 18), "Der letzte Lauf ist schon eine Weile her.") : null,
    h("div", { class: "rows" }, rows),
    h("div", { class: "muted small" }, "Behalten werden 24 Stunden-, 14 Tages- und 8 Wochenstände. Unveränderte Dateien brauchen keinen zusätzlichen Platz. Belegt: " + (data.platz_bytes === null ? "–" : size(data.platz_bytes)) + ". Ein Schnappschuss ersetzt keine Sicherung auf einem zweiten Gerät."),
    h("div", { class: "actions" }, h("button", { class: "btn", disabled: !s.aktiv, onclick: async () => { try { await api("/api/zeitreise/jetzt", {}); toast("Läuft. Der neue Stand erscheint gleich."); } catch (error) { report(error); } } }, "Jetzt sichern")));
}

function drawQr(rows) {
  const canvas = h("canvas", { class: "qr", role: "img", "aria-label": "QR-Code zum Koppeln" });
  const quiet = 4, cell = 6, n = rows.length;
  canvas.width = canvas.height = (n + quiet * 2) * cell;
  const c = canvas.getContext("2d");
  c.fillStyle = "#fff"; c.fillRect(0, 0, canvas.width, canvas.height);
  c.fillStyle = "#000";
  rows.forEach((line, y) => [...line].forEach((bit, x) => { if (bit === "1") c.fillRect((x + quiet) * cell, (y + quiet) * cell, cell, cell); }));
  return canvas;
}
function pairDialog(data) {
  const dialog = h("dialog", { "aria-label": "Neues Gerät koppeln" });
  let poll;
  const close = async () => { clearInterval(poll); await api("/api/geraete/abbrechen", {}).catch(() => {}); dialog.close(); };
  const left = h("b", {});
  const tick = () => { const s = Math.max(0, data.ablauf - Math.floor(Date.now() / 1000)); left.textContent = Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); if (!s) close(); };
  tick(); poll = setInterval(tick, 1000);
  dialog.append(h("div", { class: "pairbox" }, h("h2", {}, "Neues Gerät koppeln"), h("p", { class: "muted" }, "Öffne die MastiffOS-App und scanne den Code. Er gilt 5 Minuten und nur einmal."),
    drawQr(data.qr), h("div", { class: "code" }, data.code), h("p", { class: "muted small" }, "Gültig noch ", left),
    h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: close }, "Fertig"))));
  dialog.addEventListener("close", () => { clearInterval(poll); dialog.remove(); route(); });
  document.body.append(dialog);
  dialog.showModal();
}
async function devicesPage(token) {
  const data = await api("/api/geraete");
  if (token !== view) return;
  const rows = data.geraete.map(g => h("tr", {}, h("td", {}, h("b", {}, g.name)), h("td", { class: "muted" }, "gekoppelt " + dateOnly(g.erstellt)), h("td", { class: "muted optional" }, "zuletzt " + when(g.zuletzt)),
    h("td", { class: "right" }, h("button", { class: "btn danger", onclick: () => ask({ title: "„" + g.name + "“ entfernen?", text: "Das Gerät verliert sofort den Zugriff.", confirm: "Entfernen", danger: true, action: async () => { await api("/api/geraete/entfernen", { id: g.id }); route(); } }) }, "Entfernen"))));
  const pair = () => askForm({ title: "Neues Gerät koppeln", text: "Zur Sicherheit noch einmal dein Passwort.", confirm: "Code erzeugen", fields: [{ key: "passwort", label: "Passwort", type: "password", auto: "current-password" }],
    action: async v => { const r = await api("/api/geraete/koppeln-start", { passwort: v.passwort }); setTimeout(() => pairDialog(r), 50); } });
  show(main, h("h1", {}, "Geräte"), card("", "Gekoppelte Geräte", h("button", { class: "btn primary", onclick: pair }, icon("plus"), "Neues Gerät koppeln"),
    rows.length ? h("div", { class: "scroll" }, h("table", {}, rows)) : h("div", { class: "empty" }, "Noch kein Gerät gekoppelt."),
    h("div", { class: "muted small" }, "Die iOS-App darf nur lesen: Zustand, Speicher und Warnungen, keine Dateinamen. Gekoppelt wird nur über HTTPS.")));
}

// ---------- 0.8.8: Freigaben in Dateien, USB, Fotos, Apps ----------
Object.assign(ICONS, {
  usb: "M12 3v13M9 6l3-3 3 3M12 20a2 2 0 1 0 .01 0M6 11v3a2 2 0 0 0 2 2h4M18 9v4a2 2 0 0 1-2 2h-4",
  cloud: "M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9a4.5 4.5 0 0 1 0 9z", phone: "M8 3h8a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM11 18h2",
  star: "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z", eject: "M5 17h14M12 5l7 9H5z"
});
const subBar = h("div", { class: "subtabs", role: "navigation", "aria-label": "Unterbereich", hidden: true });
const SUBTABS = { speicher: ["speicher", "gesundheit", "pruefung"], gesundheit: ["speicher", "gesundheit", "pruefung"], pruefung: ["speicher", "gesundheit", "pruefung"] };
const SUBNAMES = { speicher: "Belegung", gesundheit: "Gesundheit", pruefung: "Prüfung" };
function paintSubBar(key) {
  const keys = SUBTABS[key];
  subBar.hidden = !keys || !isAdmin();
  show(subBar, keys && keys.map(k => h("a", { href: "#" + k, class: k === key ? "on" : null }, SUBNAMES[k])));
}
const dateOnly2 = seconds => new Date(seconds * 1000).toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });

// ---- Dateien: oberste Ebene = Freigaben ----
async function shareCards(token) {
  const [data, status, accounts, time] = await Promise.all([api("/api/shares"), api("/api/status"), api("/api/users"), api("/api/zeitreise").catch(() => null)]);
  if (token !== view) return;
  deviceBox(status);
  const host = status.adresse || status.hostname;
  const sizes = (status.inhalt && status.inhalt.ordner) || {};
  const timeOn = new Set(time ? time.einstellungen.freigaben : []);
  const pill = (text, cls) => h("span", { class: "pill " + (cls || "") }, text);
  const cards = data.freigaben.map(f => {
    const state = !data.uebernommen ? "wird übernommen …" : !f.aktiv ? "aus" : (f.problem || !f.vorhanden) ? "Problem" : f.nur_lesen ? "Netzwerk · nur lesen" : "Netzwerk an";
    return h("section", { class: "card sharecard" }, h("div", { class: "cardhead" }, h("h2", {}, icon("folder", 18), " ", f.name), h("span", { class: "muted small" }, sizes[f.name] === undefined ? "" : size(sizes[f.name]))),
      h("div", { class: "muted small" }, rightsText(f, accounts.benutzer)),
      h("code", { class: "small" }, "\\\\" + host + "\\" + f.name),
      h("div", { class: "pills" }, pill(state, f.aktiv && f.vorhanden && !f.problem ? "ok" : "warn"), f.zeitmaschine ? pill(f.tm_aktiv ? "Mac-Backup an" : "Mac-Backup wird übernommen …", f.tm_aktiv ? "ok" : "") : null, f.grenze_gb ? pill("Grenze " + f.grenze_gb + " GB", f.belegt >= f.grenze_gb * 1e9 ? "warn" : "ok") : null, pill(time && timeOn.has(f.name) ? "Zeitreise an" : "Zeitreise aus", time && timeOn.has(f.name) ? "ok" : "")),
      h("div", { class: "actions left" }, h("a", { class: "btn primary", href: dirLink(f.name) }, "Öffnen"),
        h("button", { class: "btn", onclick: () => info("So verbindest du dich mit „" + f.name + "“", connectLines(host, null), h("code", {}, "\\\\" + host + "\\" + f.name), h("code", {}, "smb://" + host + "/" + encodeURIComponent(f.name)), h("code", {}, davBase(host) + encodeURIComponent(f.name) + "/")) }, "Verbinden"),
        h("button", { class: "btn", onclick: () => editShare(f, accounts.benutzer, time, data) }, icon("edit", 16), "Bearbeiten")));
  });
  const add = () => ask({ title: "Neue Freigabe", text: "Name des Ordners. Ist er schon vorhanden, wird er freigegeben.", value: "", confirm: "Freigeben", action: async name => { await api("/api/shares/add", { name }); route(); } });
  show(main, h("div", { class: "cardhead" }, h("h1", {}, "Dateien"), h("div", { class: "actions" },
      h("a", { class: "btn", href: "#papierkorb" }, icon("trash", 16), "Papierkorb"), h("button", { class: "btn primary", onclick: add }, icon("plus"), "Neue Freigabe"))),
    data.fehler ? h("div", { class: "banner bad" }, data.fehler) : null,
    data.netz_papierkorb === false ? h("div", { class: "banner" }, icon("alert"), h("span", {}, NO_NET_TRASH)) : null,
    cards.length ? h("div", { class: "sharegrid" }, cards) : h("section", { class: "card" }, h("div", { class: "empty" }, "Noch keine Freigabe. Lege mit „Neue Freigabe“ den ersten Ordner an.")));
  reloadUntilApplied(token, data);
}
function editShare(f, users, time, all) {
  const dialog = h("dialog", { "aria-label": "Freigabe " + f.name });
  const message = h("div", { class: "error", role: "alert" });
  const send = async (path, body) => { try { await api(path, body); message.className = "muted small"; message.textContent = "Gespeichert."; return true; } catch (error) { message.className = "error"; message.textContent = error.message; return false; } };
  const on = new Set(time ? time.einstellungen.freigaben : []);
  // Der Schalter zeigt seinen Zustand nur, wenn man ihn selbst nachführt: erst nach erfolgreichem Speichern umschalten.
  const sw = (label, get, change) => {
    const button = toggle(label, get(), async () => { button.disabled = true; if (await change()) button.setAttribute("aria-checked", String(get())); button.disabled = false; });
    return button;
  };
  const tmBox = h("div", { class: "form" });
  const paintTm = () => tmBox.replaceChildren(...(f.zeitmaschine ? [
    h("div", { class: "kv" }, h("span", {}, "Höchstgröße in GB (0 = unbegrenzt)"),
      h("input", { class: "field", type: "number", min: "0", max: "100000", step: "1", value: String(f.tm_gb || 0), "aria-label": "Höchstgröße der Zeitmaschine in GB",
        onchange: async event => { const gb = Number.parseInt(event.target.value, 10), value = Number.isFinite(gb) ? gb : 0; if (await send("/api/shares/update", { name: f.name, tm_gb: value })) f.tm_gb = value; } })),
    all && all.zeitmaschine_moeglich === false ? h("div", { class: "banner" }, "Dafür fehlt auf dem NAS das Paket samba-vfs-modules. Nachholen: sudo apt install samba-vfs-modules") : null,
    h("div", { class: "muted small" }, "Am Mac: Systemeinstellungen, Allgemein, Time Machine, Backup-Volume hinzufügen. Verbinde dich dazu einmal mit dieser Freigabe und melde dich an. Die Freigabe sollte nur für Backups genutzt werden.")].filter(Boolean) : []));
  paintTm();
  const rows = [
    h("div", { class: "kv" }, h("span", {}, "Im Netzwerk sichtbar"), sw(f.name + " aktiv", () => f.aktiv, async () => { const ok = await send("/api/shares/update", { name: f.name, aktiv: !f.aktiv }); if (ok) f.aktiv = !f.aktiv; return ok; })),
    h("div", { class: "kv" }, h("span", {}, "Nur lesen"), sw(f.name + " nur lesen", () => f.nur_lesen, async () => { const ok = await send("/api/shares/update", { name: f.name, nur_lesen: !f.nur_lesen }); if (ok) f.nur_lesen = !f.nur_lesen; return ok; })),
    h("div", { class: "kv" }, h("span", {}, "Mac-Backup (Zeitmaschine)"), sw(f.name + " Zeitmaschine", () => f.zeitmaschine, async () => { const ok = await send("/api/shares/update", { name: f.name, zeitmaschine: !f.zeitmaschine }); if (ok) { f.zeitmaschine = !f.zeitmaschine; paintTm(); } return ok; })),
    tmBox,
    h("div", { class: "kv" }, h("span", {}, "Speichergrenze in GB (0 = keine) · belegt " + size(f.belegt || 0)),
      h("input", { class: "field", type: "number", min: "0", max: "100000", step: "1", value: String(f.grenze_gb || 0), "aria-label": "Speichergrenze der Freigabe in GB",
        onchange: async event => { const gb = Number.parseInt(event.target.value, 10), value = Number.isFinite(gb) ? gb : 0; if (await send("/api/shares/update", { name: f.name, grenze_gb: value })) f.grenze_gb = value; } })),
    h("div", { class: "kv" }, h("span", {}, "NFS (Linux-Rechner)"), h("span", {}, (f.nfs || []).length ? (f.nfs_schreiben && !f.nur_lesen ? "lesen und schreiben für " : "nur lesen für ") + f.nfs.join(", ") : "aus"),
      h("button", { class: "btn", onclick: () => askForm({ title: "NFS-Zugriff für „" + f.name + "“", confirm: "Speichern", danger: true,
        text: "NFS hat keine Anmeldung: jeder Rechner mit einer hier eingetragenen Adresse kommt herein und arbeitet als Benutzer basalt. Trage nur Rechner in deinem Heimnetz ein, getrennt durch Komma, z. B. 192.168.1.20, 192.168.1.0/24. Leer lassen schaltet NFS aus.",
        fields: [{ key: "clients", label: "Erlaubte Rechner oder Netze", value: (f.nfs || []).join(", "), max: 600, optional: true },
          { key: "modus", label: "Zugriff", options: [["ro", "Nur lesen"], ["rw", "Lesen und schreiben"]], value: f.nfs_schreiben ? "rw" : "ro" },
          { key: "passwort", label: "Zur Bestätigung dein Passwort", type: "password", auto: "current-password" }],
        action: async v => { await api("/api/shares/update", { name: f.name, nfs: v.clients.split(",").map(x => x.trim()).filter(Boolean), nfs_schreiben: v.modus === "rw", passwort: v.passwort }); route(); } }) }, "Ändern")),
    f.grenze_gb ? h("div", { class: "muted small" }, "Die Grenze gilt für Hochladen und Kopieren in der Weboberfläche. Windows und Mac zeigen sie als Größe der Freigabe an, erzwingen sie dort aber nicht.") : null,
    time ? h("div", { class: "kv" }, h("span", {}, "Zeitreise (frühere Versionen)"), sw(f.name + " Zeitreise", () => on.has(f.name), async () => {
      const next = new Set(on); if (next.has(f.name)) next.delete(f.name); else next.add(f.name);
      const ok = await send("/api/zeitreise/einstellungen", { freigaben: [...next], aktiv: next.size > 0 });
      if (ok) { on.clear(); next.forEach(n => on.add(n)); }
      return ok; })) : null,
    h("div", { class: "kv" }, h("span", {}, "Wer darf zugreifen?"), h("button", { class: "btn", onclick: () => { dialog.close(); api("/api/users").then(a => rightsDialog(f, a.benutzer, a.gruppen)).catch(report); } }, rightsText(f, users)))
  ];
  dialog.append(h("div", { class: "form" }, h("h2", {}, "Freigabe „" + f.name + "“"), rows, message,
    h("div", { class: "actions" }, h("button", { class: "btn danger", onclick: () => { dialog.close(); ask({ title: "Freigabe „" + f.name + "“ entfernen?", text: "Der Ordner und alle Dateien bleiben erhalten. Er ist dann nur nicht mehr im Netzwerk sichtbar, und die Rechte dafür werden vergessen.", confirm: "Entfernen", danger: true, action: async () => { await api("/api/shares/remove", { name: f.name }); route(); } }); } }, "Freigabe entfernen"),
      h("button", { class: "btn primary", onclick: () => dialog.close() }, "Fertig"))));
  dialog.addEventListener("close", () => { dialog.remove(); route(); });
  document.body.append(dialog);
  dialog.showModal();
}

// ---- USB ----
let usbPick = { geraet: null, pfad: "", ausgewaehlt: new Set() };
const store = {
  get: (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* ohne Merken */ } }
};
async function usbPage(token) {
  const data = await api("/api/usb");
  if (token !== view) return;
  const job = data.import;
  const act = async (path, device, text) => { try { await api(path, { geraet: device }); toast(text); setTimeout(() => { if (token === view) route(); }, 2500); } catch (error) { report(error); } };
  const cards = data.geraete.map(d => h("section", { class: "card usbdev" }, h("div", { class: "cardhead" }, h("h2", {}, icon("usb", 18), " ", d.bezeichnung), h("span", { class: "muted small" }, size(d.groesse))),
    h("div", { class: "muted small" }, [d.format ? d.format : "Format unbekannt", d.modell].filter(Boolean).join(" · ")),
    h("div", { class: "pills" }, h("span", { class: "pill " + (d.eingebunden ? "ok" : "") }, d.eingebunden ? "eingebunden (nur lesen)" : "nicht eingebunden")),
    h("div", { class: "actions left" }, d.eingebunden ? [h("button", { class: "btn primary", onclick: () => { usbPick = { geraet: d.name, pfad: "", ausgewaehlt: new Set() }; route(); } }, "Durchsuchen"),
        h("button", { class: "btn", disabled: job && job.zustand === "laeuft", onclick: () => act("/api/usb/auswerfen", d.name, "Wird sicher getrennt …") }, icon("eject", 16), "Sicher auswerfen")]
      : h("button", { class: "btn primary", onclick: () => act("/api/usb/einbinden", d.name, "Wird eingebunden …") }, "Einbinden (nur lesen)"))));
  const last = data.letzte_aktion && Date.now() / 1000 - data.letzte_aktion.zeit < 600 ? data.letzte_aktion : null;
  const mounted = data.geraete.find(d => d.name === usbPick.geraet && d.eingebunden);
  show(main, h("div", { class: "cardhead" }, h("h1", {}, "USB-Geräte"), h("button", { class: "btn", onclick: () => route() }, "Neu suchen")),
    !data.erkennung ? h("div", { class: "banner" }, icon("alert"), h("span", {}, "Auf diesem System lassen sich USB-Datenträger nicht erkennen (lsblk fehlt). In einem Proxmox-Container muss der Stick erst an den Container durchgereicht werden.")) : null,
    last ? h("div", { class: "banner" + (last.ok ? "" : " bad") }, last.text) : null,
    h("p", { class: "muted small" }, "Der Stick wird nur lesend eingebunden. Auf dem Stick wird nichts verändert oder gelöscht. Kopiert wird mit Prüfsumme und Gegenprüfung."),
    data.erkennung && !cards.length ? h("section", { class: "card" }, emptyBox("usb", "Kein USB-Gerät gefunden. Stick oder Kamera anstecken und „Neu suchen“ drücken.")) : null,
    h("div", { class: "sharegrid" }, cards), job ? importCard(job, token) : null, mounted ? await usbBrowser(token, mounted) : null,
    isAdmin() ? await stickCard(token) : null);
  if (job && job.zustand === "laeuft") setTimeout(() => { if (token === view) route(); }, 1500);
}
async function stickCard(token) {
  const d = await api("/api/stick").catch(() => null);
  if (!d || token !== view) return null;
  const job = d.auftrag, running = job && job.zustand === "laeuft";
  if (running) setTimeout(() => { if (token === view) route(); }, 2000);
  const usable = d.geraete.filter(g => !g.grund), locked = d.geraete.filter(g => g.grund);
  const label = g => g.name + " · " + g.bezeichnung + " · " + size(g.groesse);
  const pick = h("select", { class: "field", "aria-label": "Stick wählen" }, usable.map(g => h("option", { value: g.name }, label(g))));
  const confirm = h("input", { class: "field", type: "text", placeholder: "Kennung eintippen, z. B. " + (usable[0] ? usable[0].name : "sdb"), autocapitalize: "none", autocomplete: "off", "aria-label": "Kennung zur Bestätigung" });
  const pw = h("input", { class: "field", type: "password", placeholder: "Dein Passwort", autocomplete: "current-password", "aria-label": "Passwort" });
  const go = async () => {
    try { await api("/api/stick/start", { geraet: pick.value, bestaetigung: confirm.value.trim(), passwort: pw.value }); toast("Installer-Stick wird erzeugt …"); route(); } catch (error) { report(error); }
  };
  const again = h("button", { class: "btn", onclick: () => { toast("Suche …"); route(); } }, "Neu suchen");
  return card("stickcard", "Installer-Stick erzeugen", h("span", { class: "muted small" }, "für PC und Mini-PC"),
    h("p", { class: "muted small" }, "Lädt den MastiffOS-Installer von GitHub und schreibt ihn auf einen USB-Stick. Vom Stick startet ein PC und installiert Debian mit MastiffOS; der Installer fragt dort selbst nach dem Laufwerk und verlangt vor dem Löschen eine Bestätigung. Der gewählte Stick wird hier vollständig überschrieben."),
    !d.erkennung ? h("div", { class: "banner" }, "USB-Datenträger lassen sich hier nicht erkennen (lsblk fehlt).") : null,
    job ? h("div", { class: "banner" + (job.zustand === "fehler" ? " bad" : "") }, job.text) : null,
    running ? h("progress", { max: 100, value: job.prozent, "aria-label": "Fortschritt" }) : null,
    !running && usable.length ? h("div", { class: "stickform" }, pick, confirm, pw, h("div", { class: "actions left" }, h("button", { class: "btn danger", onclick: go }, "Stick überschreiben und Installer schreiben"), again)) : null,
    !running && d.erkennung && !usable.length ? h("div", { class: "stickform" }, h("div", { class: "small" }, "Kein USB-Stick erkannt. Stick anstecken und „Neu suchen“ drücken. Läuft MastiffOS in einer virtuellen Maschine oder einem Container, muss der Stick erst durchgereicht werden."), h("div", { class: "actions left" }, again)) : null,
    locked.length ? h("div", { class: "muted small" }, "Nicht wählbar: " + locked.map(g => label(g) + " (" + g.grund + ")").join("; ")) : null);
}
function importCard(job, token) {
  const running = job.zustand === "laeuft";
  const title = running ? "Import läuft" : job.zustand === "fertig" ? "Import fertig" : job.zustand === "abgebrochen" ? "Import abgebrochen" : "Import beendet mit Fehlern";
  return card("importcard", title, h("span", { class: "muted small" }, "nach /" + job.ziel),
    h("progress", { max: Math.max(1, job.gesamt_bytes), value: job.fertig_bytes, "aria-label": "Fortschritt" }),
    h("div", { class: "muted small" }, job.fertig_dateien + " von " + count(job.gesamt_dateien, "Datei", "Dateien") + " (" + size(job.fertig_bytes) + " von " + size(job.gesamt_bytes) + ")" + (job.uebersprungen ? ", " + job.uebersprungen + " schon vorhanden" : "")),
    running ? h("div", { class: "actions left" }, h("button", { class: "btn danger", onclick: async () => { try { await api("/api/usb/abbrechen", {}); toast("Wird abgebrochen …"); } catch (error) { report(error); } } }, "Abbrechen")) : null,
    !running && !job.fehler.length && job.zustand === "fertig" ? h("div", { class: "small" }, "Alle Kopien wurden gegen das Original geprüft. Du kannst den Stick jetzt sicher auswerfen.") : null,
    job.fehler.map(e => h("div", { class: "error small" }, e)));
}
async function usbBrowser(token, device) {
  const target = store.get("basalt-usb-ziel", "");
  const url = "/api/usb/ordner?geraet=" + encodeURIComponent(device.name) + "&pfad=" + encodeURIComponent(usbPick.pfad) + (target ? "&ziel=" + encodeURIComponent(target) : "");
  let listing;
  try { listing = await api(url); } catch (error) { usbPick.pfad = ""; return h("div", { class: "banner bad" }, error.message); }
  const parts = usbPick.pfad ? usbPick.pfad.split("/") : [];
  const go = path => { usbPick.pfad = path; route(); };
  const crumbs = h("div", { class: "crumbs" }, h("button", { class: "link", onclick: () => go("") }, device.bezeichnung),
    parts.map((p, i) => [" / ", h("button", { class: "link", onclick: () => go(parts.slice(0, i + 1).join("/")) }, p)]));
  const sel = usbPick.ausgewaehlt;
  const count2 = h("span", { class: "muted small" });
  const refresh = () => { count2.textContent = sel.size ? count(sel.size, "Eintrag", "Einträge") + " gewählt" : "Nichts gewählt"; };
  const rows = listing.eintraege.map(e => {
    const path = join(usbPick.pfad, e.name);
    const box = h("input", { type: "checkbox", "aria-label": e.name + " wählen", checked: sel.has(path), onchange: () => { if (box.checked) sel.add(path); else sel.delete(path); refresh(); } });
    return h("div", { class: "item usbrow" }, box, e.ordner ? h("button", { class: "link", onclick: () => go(path) }, h("span", { class: "n" }, icon("folder", 16), " ", e.name)) : h("span", { class: "n" }, e.name),
      h("span", { class: "s" }, e.ordner ? "" : size(e.groesse)), h("span", { class: "d" }, e.vorhanden === true ? "schon da" : e.vorhanden === false ? "neu" : ""));
  });
  const newOnes = () => { for (const e of listing.eintraege) if (!e.ordner && e.vorhanden === false) sel.add(join(usbPick.pfad, e.name)); route(); };
  const everything = () => { for (const e of listing.eintraege) sel.add(join(usbPick.pfad, e.name)); route(); };
  const doImport = async () => {
    if (!sel.size) return toast("Bitte erst Dateien oder Ordner wählen.", true);
    const ziel = await pickFolder({ title: "Wohin importieren?", confirm: "Hierher importieren", start: target });
    if (!ziel) return;
    store.set("basalt-usb-ziel", ziel);
    try { await api("/api/usb/import", { geraet: device.name, pfade: [...sel], ziel, nur_neue: true, nur_medien: onlyMedia.checked }); usbPick.ausgewaehlt = new Set(); route(); } catch (error) { report(error); }
  };
  const onlyMedia = h("input", { type: "checkbox", id: "usbmedia" });
  refresh();
  return card("usbbrowse", "Inhalt", h("span", {}, crumbs), h("div", { class: "actions left" }, h("button", { class: "btn", onclick: newOnes }, "Alle neuen wählen"), h("button", { class: "btn", onclick: everything }, "Alles wählen"),
      h("button", { class: "btn", onclick: () => { sel.clear(); route(); } }, "Auswahl leeren"), count2),
    listing.eintraege.length ? h("div", { class: "list scrollbox" }, rows) : h("div", { class: "empty" }, "Dieser Ordner ist leer."),
    listing.gekuerzt ? h("div", { class: "muted small" }, "Angezeigt werden nur die ersten 5000 Einträge.") : null,
    h("div", { class: "actions left" }, h("label", { class: "check" }, onlyMedia, " nur Fotos und Videos"), h("button", { class: "btn primary", onclick: doImport }, icon("download", 16), "Importieren …")),
    h("div", { class: "muted small" }, target ? "Zuletzt gewähltes Ziel: /" + target + ". „schon da“ heißt: gleicher Name und gleiche Größe liegen dort schon." : "Das Ziel wählst du beim Importieren."));
}

// ---- Fotos ----
const photoState = { ansicht: "monat", art: "alle", album: "", q: "" };
const MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"];
function groupTitle(key) {
  const [y, m, d] = key.split("-");
  return d ? Number(d) + ". " + MONTHS[m - 1] + " " + y : m ? MONTHS[m - 1] + " " + y : y;
}
// ---------- Dokumente ----------
const docState = { q: "", art: "", jahr: "", abgelaufen: "" };
const docName = (datum, aussteller, art, ext) => {
  const fix = t => String(t || "").replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/Ä/g, "Ae").replace(/Ö/g, "Oe").replace(/Ü/g, "Ue").replace(/ß/g, "ss").replace(/&/g, "und").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return (datum || new Date().toISOString().slice(0, 10)) + "_" + (fix(aussteller).slice(0, 40).replace(/-+$/, "") || "Unbekannt") + "_" + (fix(art) || "Sonstiges") + ext.toLowerCase();
};
const euro = n => n === null || n === undefined ? "" : n.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
function docUpload(files, done) {
  const list = [...files];
  if (!list.length) return;
  let left = list.length;
  list.forEach(file => {
    const request = new XMLHttpRequest();
    request.open("POST", "/api/dokumente/hochladen?name=" + encodeURIComponent(file.name));
    request.setRequestHeader("X-Basalt", "1");
    request.onloadend = () => {
      let data = {};
      try { data = JSON.parse(request.responseText); } catch { /* keine Antwort */ }
      if (request.status !== 200) toast(file.name + ": " + (data.fehler || "Hochladen fehlgeschlagen."), true);
      if (--left === 0) done();
    };
    request.send(file);
  });
  toast(list.length === 1 ? "Wird hochgeladen …" : list.length + " Dateien werden hochgeladen …");
}
function docFields(e, onChange) {
  const art = h("select", { class: "field", "aria-label": "Art" }, e.arten.map(a => h("option", { value: a }, a)));
  art.value = e.art || "Sonstiges";
  const aussteller = h("input", { class: "field", type: "text", value: e.aussteller || "", maxlength: 40, placeholder: "Aussteller", "aria-label": "Aussteller" });
  const datum = h("input", { class: "field", type: "date", value: e.datum || "", "aria-label": "Datum" });
  const betrag = h("input", { class: "field", type: "text", inputmode: "decimal", value: e.betrag === null || e.betrag === undefined ? "" : e.betrag.toFixed(2).replace(".", ","), placeholder: "Betrag in €", "aria-label": "Betrag" });
  const faellig = h("input", { class: "field", type: "date", value: e.faellig || "", "aria-label": "Fällig am" });
  const gegenstand = h("input", { class: "field", type: "text", value: e.gegenstand || "", maxlength: 60, placeholder: "z. B. Wärmepumpe", "aria-label": "Gegenstand" });
  const garantie = h("input", { class: "field", type: "date", value: e.garantie || "", "aria-label": "Garantie bis" });
  const name = h("div", { class: "docname" });
  const ext = e.datei.includes(".") ? e.datei.slice(e.datei.lastIndexOf(".")) : "";
  const refresh = () => { name.textContent = "Dateiname: " + docName(datum.value, aussteller.value, art.value, ext); if (onChange) onChange(); };
  [art, aussteller, datum, betrag, faellig].forEach(n => n.addEventListener("input", refresh));
  refresh();
  const row = (label, node) => h("label", { class: "label" }, h("span", {}, label), node);
  return { node: h("div", { class: "docform" }, row("Aussteller", aussteller), h("div", { class: "docgrid" }, row("Art", art), row("Datum", datum)), h("div", { class: "docgrid" }, row("Betrag", betrag), row("Fällig am", faellig)), h("div", { class: "docgrid" }, row("Gegenstand", gegenstand), row("Garantie bis", garantie)), name),
    value: () => ({ art: art.value, aussteller: aussteller.value, datum: datum.value, betrag: betrag.value, faellig: faellig.value, gegenstand: gegenstand.value, garantie: garantie.value }) };
}
async function documentsPage(token) {
  const s = docState;
  const data = await api("/api/dokumente?q=" + encodeURIComponent(s.q) + "&art=" + encodeURIComponent(s.art) + "&jahr=" + encodeURIComponent(s.jahr) + (s.abgelaufen ? "&abgelaufen=1" : ""));
  if (token !== view) return;
  const again = () => route();
  const pick = (capture) => { const input = h("input", { type: "file", multiple: !capture, accept: capture ? "image/*" : ".pdf,image/*", capture: capture ? "environment" : null, hidden: true }); input.onchange = () => docUpload(input.files, () => { toast("Wird gelesen …"); again(); }); document.body.append(input); input.click(); setTimeout(() => input.remove(), 60000); };
  const search = h("input", { class: "field", type: "search", value: s.q, placeholder: "Suchen in allen Dokumenten …", "aria-label": "Dokumente durchsuchen", onkeydown: ev => { if (ev.key === "Enter") { s.q = search.value.trim(); again(); } } });
  search.addEventListener("search", () => { s.q = search.value.trim(); again(); });
  const chip = (label, key, value) => { const on = s[key] === value && !(key === "art" && value === "" && s.abgelaufen); return h("button", { class: "chip" + (on ? " on" : ""), "aria-pressed": String(on), onclick: () => { s[key] = value; if (key === "art") s.abgelaufen = ""; again(); } }, label); };
  const jahre = data.jahre.length ? h("select", { class: "field docyear", "aria-label": "Jahr", onchange: ev => { s.jahr = ev.target.value; again(); } }, h("option", { value: "" }, "Alle Jahre"), data.jahre.map(j => h("option", { value: j, selected: s.jahr === j }, j))) : null;
  const waiting = data.eingang.some(e => e.analyse === "offen");
  if (waiting) setTimeout(() => { if (token === view) again(); }, 2500);
  const sel = [];
  const mergeBtn = h("button", { class: "btn", hidden: true, onclick: async () => { try { await api("/api/dokumente/zusammenfuegen", { ids: sel.slice() }); toast("Zu einem Dokument zusammengefügt."); again(); } catch (error) { report(error); } } });
  const mergeSync = () => { mergeBtn.hidden = sel.length < 2; mergeBtn.textContent = sel.length + " Seiten zu einem Dokument zusammenfügen"; };
  const entry = e => {
    e.arten = data.arten;
    let keep = null;
    const f = docFields(e);
    const warn = e.duplikat ? h("div", { class: "banner bad" }, "Gibt es schon im Archiv.", h("label", { class: "check" }, keep = h("input", { type: "checkbox" }), " trotzdem behalten")) : null;
    const preview = e.bild ? h("img", { class: "docthumb", src: "/api/dokumente/datei?id=" + e.id + "&ansicht=1", alt: "" }) : null;
    const state = e.analyse === "offen" ? h("div", { class: "muted small" }, "Wird gelesen …") : e.analyse === "ohne-text" ? h("div", { class: "muted small" }, data.ocr.bilder ? "Kein Text erkannt. Bitte die Felder selbst ausfüllen." : "Keine Texterkennung installiert. Bitte die Felder selbst ausfüllen.") : null;
    const page = h("input", { type: "checkbox", "aria-label": "Als Seite wählen", onchange: ev => { const at = sel.indexOf(e.id); if (ev.target.checked && at < 0) sel.push(e.id); else if (!ev.target.checked && at >= 0) sel.splice(at, 1); mergeSync(); } });
    return h("div", { class: "card docin" }, h("div", { class: "kv" }, h("label", { class: "check" }, page, h("b", {}, e.original)), h("span", { class: "muted small" }, size(e.groesse))), state, warn, preview, f.node,
      h("div", { class: "actions left" }, h("button", { class: "btn primary", onclick: async () => { try { const r = await api("/api/dokumente/ablegen", Object.assign({ id: e.id, trotzdem: !!(keep && keep.checked) }, f.value())); toast("Abgelegt als " + r.name); again(); } catch (error) { report(error); } } }, "Ablegen"),
        h("button", { class: "btn", onclick: () => ask({ title: "Aus dem Eingang entfernen?", text: "Die Datei „" + e.original + "“ wird gelöscht.", confirm: "Entfernen", danger: true, action: async () => { await api("/api/dokumente/loeschen", { id: e.id }); again(); } }) }, "Verwerfen")));
  };
  const detail = async d => {
    const full = await api("/api/dokumente/detail?id=" + d.id);
    full.arten = data.arten;
    const f = docFields(full);
    const paid = h("input", { type: "checkbox", checked: full.bezahlt });
    const dialog = h("dialog", { "aria-label": "Dokument" });
    const message = h("div", { class: "error", role: "alert" });
    dialog.append(h("div", { class: "docdetail" }, h("h2", {}, full.datei), full.bild ? h("img", { class: "docthumb", src: "/api/dokumente/datei?id=" + d.id + "&ansicht=1", alt: "" }) : null, f.node,
      h("label", { class: "check" }, paid, " bezahlt"), full.aufbewahren_bis ? h("div", { class: "muted small" }, "Aufbewahren bis " + full.aufbewahren_bis.split("-").reverse().join(".")) : h("div", { class: "muted small" }, "Unbegrenzt aufbewahren"), message,
      full.text ? h("details", {}, h("summary", { class: "muted small" }, "Erkannter Text"), h("pre", { class: "doctext" }, full.text)) : null,
      h("div", { class: "actions" }, h("button", { class: "btn", onclick: () => dialog.close() }, "Schließen"), h("a", { class: "btn", href: "/api/dokumente/datei?id=" + d.id, download: full.datei }, "Herunterladen"),
        h("button", { class: "btn danger", onclick: () => ask({ title: "Dokument löschen?", text: "„" + full.datei + "“ wird unwiderruflich gelöscht.", confirm: "Löschen", danger: true, action: async () => { await api("/api/dokumente/loeschen", { id: d.id }); dialog.close(); again(); } }) }, "Löschen"),
        h("button", { class: "btn primary", onclick: async () => { try { await api("/api/dokumente/aendern", Object.assign({ id: d.id, bezahlt: paid.checked }, f.value())); dialog.close(); again(); } catch (error) { message.textContent = error.message; } } }, "Speichern"))));
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog); dialog.showModal();
  };
  const item = d => h("button", { class: "card2 docitem", onclick: () => detail(d).catch(report) }, h("div", { class: "docicon" }, icon("dokumente", 22)),
    h("div", { class: "docmeta" }, h("div", { class: "doct" }, d.aussteller || "Unbekannt", " · ", d.art || "Sonstiges"), h("div", { class: "muted small" }, d.datum || "ohne Datum"),
      h("div", {}, d.gegenstand ? h("span", { class: "muted small" }, d.gegenstand + " ") : null, d.faellig && !d.bezahlt ? h("span", { class: "doctag w" }, "fällig " + d.faellig) : null, d.bezahlt ? h("span", { class: "doctag g" }, "bezahlt") : null, d.garantie ? h("span", { class: "doctag" + (d.garantie < new Date().toISOString().slice(0, 10) ? "" : " g") }, "Garantie bis " + d.garantie) : null, d.aufbewahren_bis && d.aufbewahren_bis < new Date().toISOString().slice(0, 10) ? h("span", { class: "doctag w" }, "Aufbewahrung abgelaufen") : null)), h("div", { class: "docamt" }, euro(d.betrag)));
  const rules = data.regeln.length ? h("details", { class: "card" }, h("summary", {}, "Gelernte Aussteller (" + data.regeln.length + ")"), h("p", { class: "muted small" }, "MastiffOS schlägt diese Art automatisch vor, wenn der Name im Dokument vorkommt."),
    data.regeln.map(r => h("div", { class: "kv" }, h("span", {}, r.aussteller + " → " + (r.art || "")), h("button", { class: "btn", onclick: async () => { try { await api("/api/dokumente/regel/loeschen", { schluessel: r.schluessel }); again(); } catch (error) { report(error); } } }, "Vergessen")))) : null;
  const keepBox = h("details", { class: "card" }, h("summary", {}, "Aufbewahrungsfristen"), h("p", { class: "muted small" }, "Vorschlag in Jahren ab Ende des Ausstellungsjahres, keine Rechtsberatung. Leer = unbegrenzt. Abgelaufene Dokumente werden nie automatisch gelöscht."),
    data.arten.map(a => { const inp = h("input", { class: "field", type: "number", min: 1, max: 100, value: data.aufbewahrung[a] == null ? "" : data.aufbewahrung[a], "aria-label": "Jahre für " + a, placeholder: "∞", onchange: async () => { try { await api("/api/dokumente/aufbewahrung", { art: a, jahre: inp.value }); toast("Gespeichert."); again(); } catch (error) { report(error); } } }); return h("div", { class: "kv" }, h("span", {}, a), inp); }));
  const ocrFehlt = !data.ocr.pdf || !data.ocr.bilder || !data.ocr.deutsch;
  const pk = ocrFehlt ? await api("/api/paket").catch(() => null) : null;
  if (token !== view) return;
  const ocr = ocrFehlt ? h("div", { class: "card" }, h("h3", {}, data.ocr.pdf || data.ocr.bilder ? "Texterkennung ergänzen" : "Texterkennung installieren"),
    h("p", { class: "muted small" }, (!data.ocr.pdf && !data.ocr.bilder ? "Ohne Texterkennung musst du Aussteller, Datum und Betrag selbst eintragen." : "Die Texterkennung ist nur teilweise vorhanden" + (data.ocr.pdf ? "" : " (PDF fehlt)") + (data.ocr.bilder ? "" : " (Fotos fehlen)") + (data.ocr.deutsch ? "" : " (Deutsch fehlt)") + ".") + " Mit einem Klick installiert das NAS: poppler-utils (PDF), tesseract-ocr (Fotos und Scans) und tesseract-ocr-deu (Deutsch)."),
    installRow("dokumente-ocr", pk, "Texterkennung")) : null;
  show(main, h("div", { class: "cardhead" }, h("h1", {}, "Dokumente"), h("div", { class: "actions" }, h("button", { class: "btn", onclick: () => pick(true) }, icon("image", 16), "Foto"), h("button", { class: "btn primary", onclick: () => pick(false) }, icon("upload", 16), "Hinzufügen"))),
    data.garantien ? h("div", { class: "doctag w" }, data.garantien + (data.garantien === 1 ? " Garantie endet" : " Garantien enden") + " in den nächsten 30 Tagen") : null,
    data.fristen ? h("div", { class: "doctag w" }, data.fristen + (data.fristen === 1 ? " Frist" : " Fristen") + " offen oder bald fällig") : null,
    ocr, data.eingang.length ? h("div", {}, h("h3", {}, "Eingang (" + data.eingang.length + ")"), h("p", { class: "muted small" }, "Bitte prüfen und ablegen. Mehrseitig? Hake die Seiten in der richtigen Reihenfolge an und füge sie zusammen."), data.eingang.length > 1 ? mergeBtn : null, data.eingang.map(entry)) : null,
    h("div", { class: "docbar" }, search, jahre), h("div", { class: "chips" }, chip("Alle", "art", ""), data.arten.map(a => chip(a, "art", a)), data.abgelaufen || s.abgelaufen ? h("button", { class: "chip" + (s.abgelaufen ? " on" : ""), "aria-pressed": String(!!s.abgelaufen), onclick: () => { s.abgelaufen = s.abgelaufen ? "" : "1"; again(); } }, "Abgelaufen (" + data.abgelaufen + ")") : null),
    data.dokumente.length ? h("div", { class: "actions left" }, h("a", { class: "btn", href: "/api/dokumente/export?jahr=" + encodeURIComponent(s.jahr || "") + "&art=" + encodeURIComponent(s.art || ""), download: "" }, icon("download", 16),
      "Export für den Steuerberater (" + (s.jahr || "alle Jahre") + (s.art ? ", " + s.art : "") + ")")) : null,
    data.dokumente.length ? data.dokumente.map(item) : emptyBox("foto", data.anzahl === 0 && !s.q && !s.art && !s.jahr ? "Noch keine Dokumente. Mit „Hinzufügen“ oder „Foto“ geht es los." : "Dazu gibt es nichts."), keepBox, rules);
}

async function photosPage(token) {
  const s = photoState;
  const data = await api("/api/fotos?ansicht=" + s.ansicht + "&art=" + s.art + "&album=" + encodeURIComponent(s.album) + "&q=" + encodeURIComponent(s.q));
  if (token !== view) return;
  const seg = (key, options) => h("div", { class: "seg", role: "group" }, options.map(([v, label]) => h("button", { class: "btn" + (s[key] === v ? " on" : ""), "aria-pressed": String(s[key] === v), onclick: () => { s[key] = v; if (key === "art") s.album = ""; route(); } }, label)));
  const search = h("input", { type: "search", class: "field", placeholder: "Fotos suchen", "aria-label": "Fotos suchen", value: s.q });
  search.addEventListener("keydown", e => { if (e.key === "Enter") { s.q = search.value.trim(); route(); } });
  const albums = h("select", { class: "field", "aria-label": "Album" }, h("option", { value: "" }, "Alle Fotos"), data.alben.map(a => h("option", { value: a.name }, a.name + " (" + a.anzahl + ")")));
  albums.value = s.album;
  albums.addEventListener("change", () => { s.album = albums.value; route(); });
  const tile = e => {
    const previewable = !e.video && (PREVIEW.test(e.name) || data.pillow);
    const media = previewable ? h("img", { src: "/api/fotos/vorschau?pfad=" + encodeURIComponent(e.pfad) + (data.pillow ? "&klein=1" : ""), alt: "", loading: "lazy", decoding: "async", onerror: ev => ev.target.replaceWith(h("div", { class: "ph-none" }, icon("image", 28), h("span", {}, e.name.split(".").pop().toUpperCase()))) })
      : h("div", { class: "ph-none" }, icon(e.video ? "film" : "image", 28), h("span", {}, e.name.split(".").pop().toUpperCase()));
    return h("button", { class: "ph", title: e.name, onclick: () => photoDetail(e, data) }, media, e.favorit ? h("span", { class: "fav" }, icon("star", 14)) : null);
  };
  const groups = data.gruppen.map(g => h("section", { class: "phgroup" }, h("h3", {}, groupTitle(g.schluessel), h("span", { class: "muted small" }, "  " + g.eintraege.length)), h("div", { class: "phgrid" }, g.eintraege.map(tile))));
  const dups = async () => {
    try {
      const r = await api("/api/fotos/doppelte");
      info("Doppelte Fotos", r.gruppen.length ? [h("p", { class: "muted small" }, "Gleicher Inhalt (Prüfsumme). Bis zu " + size(r.ueberfluessig_bytes) + " sind überflüssig. Es wird nichts automatisch gelöscht."),
        r.gruppen.map(g => h("div", { class: "dupgroup" }, g.pfade.map(p => h("div", {}, h("a", { href: dirLink(p.split("/").slice(0, -1).join("/")) }, p)))))] : h("p", {}, "Keine doppelten Dateien gefunden."));
    } catch (error) { report(error); }
  };
  const folder = () => pickFolder({ title: "Foto-Ordner wählen", confirm: "Diesen Ordner verwenden", start: data.ordner }).then(async p => { if (p) { try { await api("/api/fotos/einstellung", { ordner: p }); route(); } catch (error) { report(error); } } });
  const empty = data.problem ? h("div", { class: "banner bad" }, data.problem) : emptyBox("foto", data.anzahl === 0 && (s.q || s.album || s.art !== "alle") ? "Dazu gibt es nichts." : "Noch keine Fotos in /" + data.ordner + ". Importiere sie über USB oder iCloud (Apps) oder lade sie in den Ordner.");
  show(main, h("div", { class: "cardhead" }, h("h1", {}, "Fotos"), h("div", { class: "actions" }, h("button", { class: "btn", onclick: dups }, "Doppelte suchen"), h("a", { class: "btn", href: "#papierkorb" }, icon("trash", 16), "Papierkorb"),
      h("button", { class: "btn", onclick: async () => { try { await api("/api/fotos/scannen", {}); route(); } catch (error) { report(error); } } }, "Neu einlesen"), h("button", { class: "btn", onclick: folder }, "Ordner: /" + data.ordner))),
    h("div", { class: "phbar" }, seg("ansicht", [["tag", "Tag"], ["monat", "Monat"], ["jahr", "Jahr"]]), seg("art", [["alle", "Alle"], ["fotos", "Fotos"], ["videos", "Videos"], ["favoriten", "Favoriten"]]), albums, search),
    data.pillow ? null : h("div", { class: "muted small" }, "Ohne das Paket python3-pil gibt es keine kleinen Vorschaubilder: Es werden die Originale geladen, HEIC und RAW zeigen nur ein Symbol."),
    data.gruppen.length ? [h("div", { class: "muted small" }, count(data.anzahl, "Datei", "Dateien") + (data.gekuerzt ? ", angezeigt werden die neuesten 5000" : "") + ". Originale bleiben unverändert."), h("div", { class: "phscroll" }, groups)] : empty);
}
function photoDetail(e, list) {
  const dialog = h("dialog", { class: "wide", "aria-label": e.name });
  const body = h("div", { class: "phdetail" }, h("div", { class: "muted" }, "Lädt …"));
  dialog.append(h("div", { class: "form" }, h("h2", {}, e.name), body, h("div", { class: "actions" }, h("button", { class: "btn primary", onclick: () => dialog.close() }, "Schließen"))));
  dialog.addEventListener("close", () => { dialog.remove(); route(); });
  document.body.append(dialog);
  dialog.showModal();
  api("/api/fotos/detail?pfad=" + encodeURIComponent(e.pfad)).then(d => {
    const x = d.exif || {};
    const num = (v, f) => v === undefined || v === null ? null : f(v);
    const rows = [["Aufgenommen", when(d.aufgenommen)], ["Datei", e.pfad], ["Größe", size(d.groesse)], ["Kamera", [x.hersteller, x.modell].filter(Boolean).join(" ") || null],
      ["Objektiv", x.objektiv || null], ["Blende", num(x.blende, v => "f/" + decimal.format(v))], ["Belichtung", num(x.belichtung, v => v >= 1 ? decimal.format(v) + " s" : "1/" + Math.round(1 / v) + " s")],
      ["ISO", x.iso || null], ["Brennweite", num(x.brennweite, v => decimal.format(v) + " mm")], ["Abmessungen", x.breite && x.hoehe ? x.breite + " × " + x.hoehe : null],
      ["Standort", x.standort ? "in der Datei gespeichert (wird hier nicht angezeigt)" : null], ["Alben", d.alben.length ? d.alben.join(", ") : null]].filter(r => r[1]);
    const shown = !d.video && PREVIEW.test(e.name) ? h("img", { class: "big", src: "/api/fotos/vorschau?pfad=" + encodeURIComponent(e.pfad), alt: e.name }) : h("div", { class: "ph-none big" }, icon(d.video ? "film" : "image", 40), h("span", {}, d.video ? "Video: Herunterladen zum Ansehen" : "Keine Vorschau für dieses Format"));
    const fav = h("button", { class: "btn", onclick: async () => { try { await api("/api/fotos/favorit", { pfad: e.pfad, an: !d.favorit }); d.favorit = !d.favorit; fav.replaceChildren(icon("star", 16), d.favorit ? "Favorit" : "Zu Favoriten"); } catch (error) { report(error); } } }, icon("star", 16), d.favorit ? "Favorit" : "Zu Favoriten");
    const album = h("button", { class: "btn", onclick: () => ask({ title: "Zu Album hinzufügen", text: "Name eines neuen oder vorhandenen Albums. Die Datei wird nicht kopiert.", value: list.alben[0] ? list.alben[0].name : "", confirm: "Hinzufügen", action: async name => { await api("/api/fotos/album", { name, pfade: [e.pfad] }); toast("Zu Album „" + name + "“ hinzugefügt."); } }) }, "Zu Album …");
    show(body, shown, h("div", { class: "kvs" }, rows.map(r => kv(r[0], r[1]))), h("div", { class: "actions left" }, fav, album,
      h("a", { class: "btn", href: fileUrl(e.pfad), download: "" }, icon("download", 16), "Herunterladen"), h("a", { class: "btn", href: dirLink(e.pfad.split("/").slice(0, -1).join("/")) }, "Im Ordner zeigen")),
      h("div", { class: "muted small" }, "Das Original bleibt unverändert. Löschen geht über „Im Ordner zeigen“."));
  }).catch(error => show(body, h("div", { class: "error" }, error.message)));
}

// ---- Apps ----
async function appsPage(token) {
  const [cloud, devices] = await Promise.all([api("/api/icloud"), api("/api/geraete")]);
  if (token !== view) return;
  const soon = (title, text, tag) => card("appcard dim", title, h("span", { class: "pill" }, tag), h("div", { class: "muted small" }, text));
  const configured = cloud.konto && cloud.angemeldet;
  const last = cloud.letzte;
  const progress = cloud.laeuft && cloud.fortschritt ? h("div", { class: "run" }, h("progress", {}), h("div", { class: "muted small" }, "Läuft: " + cloud.fortschritt.geladen + " neue Dateien bisher")) : null;
  const icloud = card("appcard", "iCloud-Fotos", h("span", { class: "pill " + (configured ? "ok" : "") }, !cloud.installiert ? "nicht installiert" : configured ? "verbunden" : cloud.konto ? "neu anmelden" : "nicht eingerichtet"),
    h("div", { class: "muted small" }, "Lädt deine Fotos aus iCloud auf das NAS. Nur herunterladen: in iCloud wird nie etwas gelöscht oder verändert."),
    !cloud.installiert ? installBox(cloud.installation) : null,
    configured ? [kv("Konto", cloud.konto), kv("Ziel", "/" + cloud.ziel), kv("Zeitplan", cloud.plan === "nachts" ? "nachts" : "von Hand"),
      kv("Auswahl", [cloud.neueste ? "neueste " + cloud.neueste : "alle", cloud.ab ? "ab " + cloud.ab : null, cloud.album ? "Album " + cloud.album : null, cloud.videos ? null : "ohne Videos", cloud.live ? null : "ohne Live-Fotos"].filter(Boolean).join(", ")),
      last ? kv("Letzter Abruf", dateOnly2(last.zeit) + ": " + last.text) : null] : null, progress,
    h("div", { class: "actions left" }, cloud.installiert ? h("button", { class: "btn primary", onclick: () => icloudWizard(cloud) }, configured ? "Einstellungen" : cloud.konto ? "Neu anmelden" : "Einrichten") : null,
      configured && !cloud.laeuft ? h("button", { class: "btn", onclick: async () => { try { await api("/api/icloud/abrufen", {}); route(); } catch (error) { report(error); } } }, "Jetzt abrufen") : null,
      cloud.laeuft ? h("button", { class: "btn danger", onclick: async () => { try { await api("/api/icloud/stoppen", {}); toast("Wird abgebrochen …"); setTimeout(route, 1500); } catch (error) { report(error); } } }, "Abbrechen") : null,
      cloud.konto ? h("button", { class: "btn danger", onclick: () => ask({ title: "iCloud trennen?", text: "Die gespeicherte Sitzung wird gelöscht. Bereits geladene Fotos bleiben.", confirm: "Trennen", danger: true, action: async () => { await api("/api/icloud/abmelden", {}); route(); } }) }, "Trennen") : null));
  const rows = devices.geraete.map(g => h("div", { class: "kv" }, h("span", {}, h("b", {}, g.name)), h("span", { class: "muted small" }, "zuletzt " + when(g.zuletzt), " ",
    h("button", { class: "link", onclick: () => ask({ title: "„" + g.name + "“ entfernen?", text: "Das Gerät verliert sofort den Zugriff.", confirm: "Entfernen", danger: true, action: async () => { await api("/api/geraete/entfernen", { id: g.id }); route(); } }) }, "Entfernen"))));
  const pair = () => askForm({ title: "Neues Gerät koppeln", text: "Zur Sicherheit noch einmal dein Passwort.", confirm: "Code erzeugen", fields: [{ key: "passwort", label: "Passwort", type: "password", auto: "current-password" }],
    action: async v => { const r = await api("/api/geraete/koppeln-start", { passwort: v.passwort }); setTimeout(() => pairDialog(r), 50); } });
  const phone = card("appcard", "MastiffOS für iPhone", h("span", { class: "pill " + (rows.length ? "ok" : "") }, rows.length ? count(rows.length, "Gerät", "Geräte") : "kein Gerät"),
    h("div", { class: "muted small" }, "Die App zeigt Zustand, Speicher und Warnungen, keine Dateinamen. Gekoppelt wird nur über HTTPS."), rows,
    h("div", { class: "actions left" }, h("button", { class: "btn primary", onclick: pair }, icon("upload", 16), "Neues Gerät koppeln")));
  show(main, h("h1", {}, "Apps"), h("div", { class: "sharegrid" }, icloud, phone, soon("Google Fotos", "Fotos aus Google Fotos sichern.", "später"), soon("OneDrive", "Dateien aus OneDrive sichern.", "später"),
    soon("Docker", "Container verwalten.", "bald"), soon("Virtuelle Maschinen", "VMs starten und überwachen.", "bald")));
  if (cloud.laeuft || (cloud.installation && cloud.installation.zustand === "laeuft")) setTimeout(() => { if (token === view) route(); }, 3000);
}
function installBox(inst) {
  const running = inst && inst.zustand === "laeuft";
  const go = () => ask({ title: "icloudpd installieren?", text: "MastiffOS lädt das Zusatzprogramm icloudpd aus dem Internet (PyPI) und legt es in einem eigenen Ordner unter /opt/basalt-zusatz ab. Das dauert einige Minuten.", confirm: "Installieren",
    action: async () => { await api("/api/icloud/installieren", {}); route(); } });
  return h("div", { class: "banner" + (inst && inst.zustand === "fehler" ? " bad" : "") }, icon("alert"), h("span", {},
    running ? "icloudpd wird installiert … Die Seite aktualisiert sich selbst." : inst && inst.zustand === "fehler" ? inst.text : "Dafür braucht MastiffOS das Zusatzprogramm icloudpd. ",
    running ? null : h("button", { class: "btn primary", onclick: go }, inst && inst.zustand === "fehler" ? "Nochmal versuchen" : "Jetzt installieren")));
}
function icloudWizard(cloud) {
  const dialog = h("dialog", { class: "wide", "aria-label": "iCloud einrichten" });
  const message = h("div", { class: "error", role: "alert" });
  const state = { ziel: cloud.ziel, nur_neue: cloud.nur_neue, videos: cloud.videos, plan: cloud.plan, neueste: cloud.neueste || 0, ab: cloud.ab || "", album: cloud.album || "", live: cloud.live !== false };
  const body = h("div", {});
  const steps = ["Anmelden", "Code", "Was laden", "Zeitplan"];
  const draw = n => show(body, h("ol", { class: "steps" }, steps.map((t, i) => h("li", { class: i === n ? "on" : i < n ? "done" : "" }, t))), message, pages[n]());
  const busy = async (button, work) => { button.disabled = true; message.textContent = ""; try { await work(); } catch (error) { message.textContent = error.message; } button.disabled = false; };
  const pages = [
    () => {
      const id = h("input", { class: "field", type: "email", autocomplete: "username", placeholder: "Apple-ID (E-Mail)", value: cloud.konto || "", "aria-label": "Apple-ID" });
      const pw = h("input", { class: "field", type: "password", autocomplete: "current-password", placeholder: "Apple-ID-Passwort", "aria-label": "Passwort" });
      const go = h("button", { class: "btn primary", onclick: () => busy(go, async () => {
        const r = await api("/api/icloud/anmelden", { apple_id: id.value.trim(), passwort: pw.value }); pw.value = "";
        draw(r.code_noetig ? 1 : 2); }) }, "Weiter");
      return h("div", { class: "form" }, h("p", { class: "muted small" }, "Es gilt das normale Passwort deiner Apple-ID. App-spezifische Passwörter gehen für Fotos nicht. Das Passwort wird nicht gespeichert; MastiffOS merkt sich nur die Sitzung (etwa zwei Monate)."),
        id, pw, h("div", { class: "muted small" }, "Nicht möglich: Konten mit „Erweiterter Datenschutz“ und reine Sicherheitsschlüssel."), h("div", { class: "actions" }, h("button", { class: "btn", onclick: () => dialog.close() }, "Abbrechen"), go));
    },
    () => {
      const code = h("input", { class: "field", inputmode: "numeric", autocomplete: "one-time-code", maxlength: 6, placeholder: "6-stelliger Code", "aria-label": "Code" });
      const go = h("button", { class: "btn primary", onclick: () => busy(go, async () => { await api("/api/icloud/code", { code: code.value }); draw(2); }) }, "Bestätigen");
      return h("div", { class: "form" }, h("p", { class: "muted small" }, "Apple hat einen Code auf deine Geräte geschickt. Gib ihn hier ein (er gilt nur kurz)."), code, h("div", { class: "actions" }, h("button", { class: "btn", onclick: () => dialog.close() }, "Abbrechen"), go));
    },
    () => {
      const only = h("input", { type: "checkbox", checked: state.nur_neue, onchange: () => { state.nur_neue = only.checked; } });
      const vid = h("input", { type: "checkbox", checked: state.videos, onchange: () => { state.videos = vid.checked; } });
      const live = h("input", { type: "checkbox", checked: state.live, onchange: () => { state.live = live.checked; } });
      const ok = cloud.optionen_ok || {};
      const mode = h("select", { class: "field", "aria-label": "Umfang", disabled: !ok.neueste }, h("option", { value: "alle" }, "Alle Fotos"), h("option", { value: "neueste" }, "Nur die neuesten …"));
      mode.value = state.neueste ? "neueste" : "alle";
      const number = h("input", { class: "field", type: "number", min: 1, max: 1000000, value: state.neueste || 100, "aria-label": "Anzahl", oninput: () => { if (mode.value === "neueste") state.neueste = Number(number.value) || 0; } });
      mode.addEventListener("change", () => { state.neueste = mode.value === "neueste" ? Number(number.value) || 100 : 0; number.hidden = mode.value !== "neueste"; });
      number.hidden = mode.value !== "neueste";
      const from = h("input", { class: "field", type: "date", value: state.ab, "aria-label": "Fotos ab Datum", disabled: !ok.ab, onchange: () => { state.ab = from.value; } });
      const album = h("input", { class: "field", type: "text", maxlength: 100, value: state.album, placeholder: "Albumname (leer = alle)", "aria-label": "Album", disabled: !ok.album, oninput: () => { state.album = album.value.trim(); } });
      const target = h("button", { class: "btn", onclick: async () => { const p = await pickFolder({ title: "Zielordner für iCloud-Fotos", confirm: "Diesen Ordner verwenden", start: state.ziel.split("/").slice(0, -1).join("/") }); if (p) { state.ziel = p; target.textContent = "/" + p; } } }, "/" + state.ziel);
      return h("div", { class: "form" }, h("div", { class: "kv" }, h("span", {}, "Zielordner"), target), h("div", { class: "kv" }, h("span", {}, "Welche Fotos"), mode), number,
        h("div", { class: "kv" }, h("span", {}, "Nur ab Datum"), from), h("div", { class: "kv" }, h("span", {}, "Nur aus Album"), album),
        h("label", { class: "check" }, only, " nur neue Fotos (hört nach 20 bekannten auf)"), h("label", { class: "check" }, vid, " Videos mitladen"), h("label", { class: "check" }, live, " Live-Fotos mitladen"),
        Object.values(ok).every(Boolean) ? null : h("div", { class: "muted small" }, "Ausgegraute Auswahl kennt die installierte icloudpd-Version nicht."),
        h("div", { class: "muted small" }, "Der Zielordner wird angelegt, wenn nur er fehlt. Die Freigabe (z. B. „Fotos“) muss es geben."), h("div", { class: "actions" }, h("button", { class: "btn", onclick: () => draw(3) }, "Weiter")));
    },
    () => {
      const plan = h("select", { class: "field", "aria-label": "Zeitplan" }, h("option", { value: "aus" }, "Nur von Hand"), h("option", { value: "nachts" }, "Jede Nacht"));
      plan.value = state.plan;
      const save = async now => { state.plan = plan.value; await api("/api/icloud/einstellung", state); if (now) await api("/api/icloud/abrufen", {}); dialog.close(); };
      const a = h("button", { class: "btn", onclick: () => busy(a, () => save(false)) }, "Speichern");
      const b = h("button", { class: "btn primary", onclick: () => busy(b, () => save(true)) }, "Speichern und jetzt abrufen");
      return h("div", { class: "form" }, plan, h("div", { class: "muted small" }, "Die Sitzung läuft nach etwa zwei Monaten ab; dann steht hier „neu anmelden“. Nachts wird höchstens einmal pro Tag abgerufen."), h("div", { class: "actions" }, a, b));
    }
  ];
  dialog.append(h("div", { class: "form" }, h("h2", {}, "iCloud-Fotos einrichten"), body));
  dialog.addEventListener("close", () => { api("/api/icloud/abbrechen", {}).catch(() => {}); dialog.remove(); route(); });
  document.body.append(dialog);
  draw(cloud.konto && cloud.angemeldet ? 2 : 0);
  dialog.showModal();
}

// ---------- Wegweiser ----------
// ---------- Einrichtungsassistent, Rechnername und Zeitzone ----------
function netzDialog(n, done) {
  const fields = [];
  if (n.name_aenderbar) fields.push({ key: "rechnername", label: "Rechnername", value: n.rechnername, max: 32 });
  fields.push({ key: "zeitzone", label: "Zeitzone", options: n.zonen.map(z => [z, z]), value: n.zeitzone || "Europe/Berlin" });
  fields.push({ key: "passwort", label: "Dein Passwort", type: "password", auto: "current-password" });
  askForm({ title: "Name und Zeitzone ändern",
    text: n.name_aenderbar ? "Ein neuer Rechnername startet die Oberfläche neu und erzeugt ein neues Zertifikat: Geräte müssen ihm danach noch einmal vertrauen." : "Im Container ändert man den Namen in Proxmox (Container → Optionen → Hostname).",
    fields, confirm: "Speichern", action: async v => {
      const r = await api("/api/netz/aendern", { rechnername: v.rechnername, zeitzone: v.zeitzone, passwort: v.passwort });
      if (r.neustart_dienst) info("Name wird geändert", h("p", {}, "MastiffOS startet gleich neu. Öffne danach „" + v.rechnername + ".local“ oder die Adresse " + (n.adresse || "des Geräts") + " und vertraue dem neuen Zertifikat."));
      else toast("Zeitzone wird geändert.");
      if (done) done();
    } });
}
async function wizard(status) {
  let n;
  try { n = await api("/api/netz"); } catch (error) { return; }
  let browserZone = null;
  try { browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone; } catch (error) { /* ältere Browser */ }
  const st = { i: 0, name: n.rechnername, zone: n.zeitzone || (n.zonen.includes(browserZone) ? browserZone : "Europe/Berlin") };
  const STEPS = ["Willkommen", "Name", "Zeit", "Netzwerk", "Speicher", "Fertig"];
  const box = h("div", { class: "card wizard" });
  const overlay = h("div", { class: "overlay", role: "dialog", "aria-label": "Einrichtung" }, box);
  document.body.append(overlay);
  const nav = (back, next, nextText) => h("div", { class: "actions" }, back ? h("button", { class: "btn", onclick: () => { st.i--; render(); } }, "Zurück") : h("span"),
    h("button", { class: "btn primary", onclick: next }, nextText || "Weiter"));
  const go = () => { st.i++; render(); };
  const dots = () => h("div", { class: "wsteps", "aria-hidden": "true" }, STEPS.map((_, k) => h("span", { class: k <= st.i ? "on" : "" })));
  const clock = () => { try { return new Date(n.zeit * 1000).toLocaleString("de-DE", { timeZone: st.zone, dateStyle: "medium", timeStyle: "short" }); } catch (error) { return "–"; } };
  const names = () => st.name || n.rechnername;
  function render() {
    const parts = [dots(), h("div", { class: "kicker" }, "Schritt " + (st.i + 1) + " von " + STEPS.length + " · " + STEPS[st.i])];
    if (st.i === 0) {
      parts.push(h("h2", {}, "Willkommen bei MastiffOS"),
        h("p", { class: "muted" }, "In wenigen Schritten ist dein NAS startklar. Jeden Schritt kannst du überspringen und später in den Einstellungen nachholen."),
        h("div", { class: "actions" }, h("button", { class: "btn", onclick: async () => { try { await api("/api/einrichtung/fertig", {}); } catch (error) { report(error); } overlay.remove(); } }, "Nicht mehr anzeigen"),
          h("button", { class: "btn", onclick: () => overlay.remove() }, "Später"), h("button", { class: "btn primary", onclick: go }, "Los geht’s")));
    } else if (st.i === 1) {
      const input = h("input", { class: "field", maxlength: 32, value: st.name, autocomplete: "off", disabled: !n.name_aenderbar });
      input.addEventListener("input", () => { st.name = input.value.trim().toLowerCase(); });
      parts.push(h("h2", {}, "Wie soll dein NAS heißen?"),
        h("p", { class: "muted" }, n.name_aenderbar ? "Unter diesem Namen findest du es im Netzwerk. Nur Kleinbuchstaben, Ziffern und Bindestriche. Ändern kostet später einen Neustart der Oberfläche und ein neues Zertifikat." : "Dieses NAS läuft als Container. Den Namen ändert man in Proxmox (Container → Optionen → Hostname)."),
        h("label", { class: "label" }, h("span", {}, "Rechnername"), input), message(), nav(true, () => {
          if (n.name_aenderbar && st.name !== n.rechnername && !/^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$/.test(st.name)) { message("Der Name darf nur Kleinbuchstaben, Ziffern und Bindestriche enthalten."); return; }
          go();
        }));
    } else if (st.i === 2) {
      const select = h("select", { class: "field" }, n.zonen.map(z => h("option", { value: z, selected: z === st.zone }, z)));
      const shown = h("div", { class: "muted small" });
      const paint = () => { shown.textContent = "Dann ist es jetzt: " + clock() + (n.uhr_synchron === false ? " (Die Uhr des Geräts ist noch nicht abgeglichen.)" : ""); };
      select.addEventListener("change", () => { st.zone = select.value; paint(); });
      paint();
      parts.push(h("h2", {}, "In welcher Zeitzone steht das NAS?"), h("p", { class: "muted" }, "Sie bestimmt Zeitstempel, Schnappschüsse und Prüfzeiten."),
        h("label", { class: "label" }, h("span", {}, "Zeitzone"), select), shown,
        browserZone && browserZone !== st.zone && n.zonen.includes(browserZone) ? h("button", { class: "btn", onclick: () => { st.zone = browserZone; render(); } }, "Wie dein Browser: " + browserZone) : null,
        nav(true, go));
    } else if (st.i === 3) {
      const base = names() + ".local";
      parts.push(h("h2", {}, "So erreichst du dein NAS"), h("p", { class: "muted" }, "Das sind die Wege von Windows, Mac und Browser."),
        kv("Adresse", n.adresse || "–"), kv("Browser", "https://" + base + ":" + (location.port || "443")), kv("Windows", "\\\\" + names()), kv("Mac", "smb://" + names()),
        kv("DNS", n.dns.length ? n.dns.join(", ") : "–"),
        h("div", { class: "banner" }, icon("alert"), h("span", {}, "Tipp: Reserviere im Router eine feste Adresse für dieses Gerät. Eine feste Adresse stellt MastiffOS später selbst ein.")),
        nav(true, go));
    } else if (st.i === 4) {
      const d = status.datentraeger;
      parts.push(h("h2", {}, "Wo liegen deine Dateien?"));
      if (!status.datentraeger_da || !d) parts.push(h("div", { class: "banner bad" }, icon("alert"), h("span", {}, "Der Datenordner ist nicht erreichbar. Prüfe das Datenlaufwerk.")));
      else {
        parts.push(kv("Frei", size(d.frei) + " von " + size(d.gesamt)), kv("Ort", d.eigenes ? "Eigenes Datenlaufwerk" : "Systemlaufwerk"));
        if (!d.eigenes) parts.push(h("div", { class: "banner" }, icon("alert"), h("span", {}, "Deine Dateien liegen auf dem Systemlaufwerk. Für den Alltag besser: ein eigenes Datenlaufwerk.")));
      }
      parts.push(h("p", { class: "muted small" }, "Eigene Laufwerke und einen Spiegel richtest du auf der Seite Speicher ein."),
        d && d.eigenes ? null : h("a", { class: "btn", href: "#speicher", onclick: () => overlay.remove() }, "Zur Seite Speicher"), nav(true, go));
    } else {
      const changes = [];
      if (n.name_aenderbar && st.name && st.name !== n.rechnername) changes.push("Rechnername: " + st.name);
      if (st.zone && st.zone !== n.zeitzone) changes.push("Zeitzone: " + st.zone);
      const pw = h("input", { class: "field", type: "password", autocomplete: "current-password", maxlength: 1024 });
      const finish = async () => {
        message("");
        try {
          if (changes.length) await api("/api/netz/aendern", { rechnername: n.name_aenderbar && st.name !== n.rechnername ? st.name : undefined, zeitzone: st.zone !== n.zeitzone ? st.zone : undefined, passwort: pw.value });
          await api("/api/einrichtung/fertig", {});
          overlay.remove();
          if (changes.some(c => c.startsWith("Rechnername"))) info("Name wird geändert", h("p", {}, "MastiffOS startet gleich neu. Öffne danach „" + st.name + ".local“ oder " + (n.adresse || "die Adresse des Geräts") + " und vertraue dem neuen Zertifikat."));
          else route();
        } catch (error) { message(error.message); }
      };
      parts.push(h("h2", {}, "Fast geschafft"), changes.length ? h("div", {}, h("p", { class: "muted" }, "Diese Änderungen werden jetzt übernommen:"), h("ul", { class: "limits" }, changes.map(c => h("li", {}, c))),
        h("label", { class: "label" }, h("span", {}, "Zur Bestätigung dein Passwort"), pw)) : h("p", { class: "muted" }, "Es gibt nichts zu ändern."),
        h("p", { class: "muted" }, "Als Nächstes lohnt sich:"), h("ul", { class: "limits" }, h("li", {}, h("a", { href: "#benutzer", onclick: () => overlay.remove() }, "Benutzer anlegen")),
          h("li", {}, h("a", { href: "#dateien", onclick: () => overlay.remove() }, "Dateien hochladen und Freigaben prüfen")),
          h("li", {}, h("a", { href: "#einstellungen", onclick: () => overlay.remove() }, "Sicherung und E-Mail-Meldungen einrichten"))),
        message(), nav(true, finish, "Einrichtung abschließen"));
    }
    box.replaceChildren(...parts.filter(Boolean));
  }
  const errorBox = h("div", { class: "error", role: "alert" });
  function message(text) { if (text === undefined) return errorBox; errorBox.textContent = text; return errorBox; }
  render();
}
// Platzhalter beim Laden (0.43): erscheinen erst nach 150 ms, damit schnelle Seiten nicht flackern
const skeleton = key => {
  const block = cls => h("div", { class: "sk " + (cls || "") });
  if (key === "dateien") return h("div", { class: "skeleton", "aria-hidden": "true" }, h("div", { class: "sk sk-bar" }), Array.from({ length: 8 }, () => h("div", { class: "sk sk-row" })));
  return h("div", { class: "skeleton dash", "aria-hidden": "true" }, Array.from({ length: 6 }, () => h("div", { class: "card" }, block("sk-title"), block(), block("sk-short"), block())));
};
let lastKey = "";
// Handy: am Seitenanfang nach unten ziehen lädt die Seite neu
function pullToRefresh() {
  let startY = 0, pull = 0, active = false, bar = null;
  const clear = () => { if (bar) { bar.remove(); bar = null; } pull = 0; active = false; };
  document.addEventListener("touchstart", e => {
    if (e.touches.length !== 1 || scrollY > 0 || e.target.closest("dialog, .msheet, .overlay, input, textarea, select")) return;
    startY = e.touches[0].clientY; active = true;
  }, { passive: true });
  document.addEventListener("touchmove", e => {
    if (!active) return;
    pull = Math.max(0, e.touches[0].clientY - startY);
    if (scrollY > 0 || pull < 12) return;
    if (!bar) { bar = h("div", { class: "ptr", role: "status" }); document.body.append(bar); }
    bar.style.height = Math.min(pull / 2, 56) + "px";
    bar.textContent = pull > 90 ? "Loslassen zum Aktualisieren" : "Zum Aktualisieren ziehen";
  }, { passive: true });
  document.addEventListener("touchend", () => { const go = active && pull > 90; clear(); if (go) route(); }, { passive: true });
  document.addEventListener("touchcancel", clear, { passive: true });
}
async function route() {
  if (!main || !main.isConnected) return;
  const token = ++view; clearInterval(timer); current = "";
  notifyParent();
  document.querySelectorAll(".overlay").forEach(n => n.remove());
  const [key, ...rest] = (location.hash.slice(1) || "uebersicht").split("/");
  if (key !== "suche") searchBox.value = "";
  const tab = { papierkorb: "dateien", suche: "dateien", freigaben: "dateien", gesundheit: "speicher", pruefung: "speicher", geraete: "apps" }[key] || key;
  paintSubBar(key);
  navLinks.querySelectorAll("a").forEach(a => a.classList.toggle("on", a.dataset.key === tab));
  if (phone && mTitle) {
    mTitle.textContent = PAGE_TITLES[tab] || "MastiffOS";
    if (moreBtn) moreBtn.classList.toggle("on", ![...navLinks.querySelectorAll("a")].some(a => a.dataset.key === tab));
    document.querySelectorAll(".msheet").forEach(n => n.remove());
    scrollTo(0, 0);
  }
  if (key !== lastKey) { lastKey = key; show(main, skeleton(key)); }
  try {
    if (!isAdmin() && !["dateien", "suche", "papierkorb", "konto", "zeitreise"].includes(key)) await home(token);
    else if (key === "dateien") await files(token, rest.filter(Boolean).map(decodeURIComponent).join("/"));
    else if (key === "suche") await search(token, decodeURIComponent(rest.join("/")));
    else if (key === "zeitreise") await timePage(token, rest.filter(Boolean));
    else if (key === "gesundheit") await healthPage(token);
    else if (key === "geraete" || key === "apps") await appsPage(token);
    else if (key === "usb") await usbPage(token);
    else if (key === "fotos") await photosPage(token);
    else if (key === "dokumente") await documentsPage(token);
    else if (key === "freigaben") { location.replace("#dateien"); return; }
    else if (key === "benutzer") await usersPage(token);
    else if (key === "konto") await account(token);
    else if (key === "papierkorb") await trash(token);
    else if (key === "speicher") await storagePage(token);
    else if (key === "pruefung") await checkPage(token);
    else if (key === "protokoll") await logPage(token);
    else if (key === "einstellungen") await settings(token);
    else await overview(token);
  } catch (error) {
    if (token !== view) return;
    show(main, h("div", { class: "banner bad" }, error.message), h("a", { href: "#uebersicht" }, "Zur Übersicht"));
  }
}
function forcePassword() {
  const message = h("div", { class: "error", role: "alert" });
  const old = h("input", { class: "field", type: "password", autocomplete: "current-password", "aria-label": "Bisheriges Passwort", required: true });
  const one = h("input", { class: "field", type: "password", autocomplete: "new-password", "aria-label": "Neues Passwort", required: true });
  const two = h("input", { class: "field", type: "password", autocomplete: "new-password", "aria-label": "Neues Passwort wiederholen", required: true });
  const ok = h("button", { class: "btn primary", type: "submit" }, "Passwort ändern");
  const dialog = h("dialog", { "aria-label": "Neues Passwort wählen" });
  dialog.append(h("form", { onsubmit: async event => {
    event.preventDefault(); message.textContent = "";
    if (one.value !== two.value) { message.textContent = "Die beiden Passwörter stimmen nicht überein."; return; }
    ok.disabled = true;
    try { await api("/api/password", { alt: old.value, neu: one.value }); try { sessionStorage.setItem("basalt-passwort", "1"); } catch { /* ohne Hinweis */ } showLogin(); }
    catch (error) { message.textContent = error.message; ok.disabled = false; }
  } }, h("h2", {}, "Bitte neues Passwort wählen"), h("p", { class: "muted" }, "Ein Administrator hat verlangt, dass du das Passwort jetzt selbst festlegst. Danach meldest du dich neu an."),
    h("label", { class: "label" }, h("span", {}, "Bisheriges Passwort"), old), h("label", { class: "label" }, h("span", {}, "Neues Passwort (mindestens 8 Zeichen)"), one),
    h("label", { class: "label" }, h("span", {}, "Neues Passwort wiederholen"), two), message,
    h("div", { class: "actions" }, h("button", { class: "btn", type: "button", onclick: () => api("/api/logout", {}).catch(() => {}).then(showLogin) }, "Abmelden"), ok)));
  dialog.addEventListener("cancel", e => e.preventDefault());
  document.body.append(dialog); dialog.showModal(); old.focus();
}
async function start() {
  try {
    const session = await api("/api/session");
    hostname = session.hostname;
    httpsActive = session.https === true;
    if (!session.angemeldet) return showLogin();
    if (session.passwort_aendern) { app.textContent = ""; return forcePassword(); }
    me = { name: session.benutzer, rolle: session.rolle };
    if (!embedded && !phone) return desktopStart(session);
    buildShell();
    api(isAdmin() ? "/api/status" : "/api/home").then(deviceBox).catch(() => {});
    route();
  } catch (error) { app.textContent = error.message; }
}
window.addEventListener("hashchange", () => { if (embedded || phone) route(); });
if (phone) pullToRefresh();
start();
