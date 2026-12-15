/* MastiffOS Desktop: Fenster, Taskleiste, Startmenü, Aktionscenter (Windows-10-Stil).
   Jedes Fenster zeigt eine MastiffOS-Seite in einem eigenen Rahmen (iframe, gleiche Adresse). So laufen mehrere
   Dateifenster unabhängig voneinander. Rechte prüft weiterhin nur der Server. Alles in einem Block, damit nichts
   mit den globalen Namen aus app.js kollidiert. */
(() => {
"use strict";
const NS = "http://www.w3.org/2000/svg";
const GEAR = "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z";
// Symbole im 24er-Raster, nur Linien: bleiben bei jeder Größe und auf 4K-Schirmen scharf.
const SHAPES = {
  uebersicht: "M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z",
  dateien: "M3 6a2 2 0 0 1 2-2h4l2 3h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  fotos: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M15.5 9.5h.01",
  dokumente: "M7 3h7l4 4v14H7zM14 3v5h4M10 13h5M10 17h5",
  usb: "M8 3h8v6H8zM10 9v4M14 9v4M12 13v8",
  zeitreise: "M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2",
  speicher: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6",
  benutzer: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2 20c0-3.5 3-5.5 7-5.5s7 2 7 5.5M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14.8c2.2.6 4 2.2 4 5.2",
  apps: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
  protokoll: "M6 3h12v18H6zM9 8h6M9 12h6M9 16h4",
  einstellungen: GEAR,
  papierkorb: "M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6",
  konto: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.6-6 8-6s8 2 8 6",
  suche: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  glocke: "M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10 21a2 2 0 0 0 4 0",
  netz: "M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M12 19.5h.01",
  strom: "M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0",
  vollbild: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  optik: "M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  min: "M5 12h14", max: "M5 5h14v14H5z", restore: "M8 8V5h11v11h-3M5 8h11v11H5z", close: "M6 6l12 12M18 6L6 18",
  menu: "M4 7h16M4 12h16M4 17h16", abmelden: "M9 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h4M16 8l4 4-4 4M20 12H9",
  neu: "M20 12a8 8 0 1 1-2.5-5.8M20 4v5h-5", desktop: "M3 5h18v11H3zM8 20h8M12 16v4",
};
function sym(name, size = 20, cls = "ic") {
  const svg = document.createElementNS(NS, "svg");
  for (const [k, v] of Object.entries({ class: cls, width: size * S, height: size * S, viewBox: "0 0 24 24", "aria-hidden": "true", "data-sym": name })) svg.setAttribute(k, v);
  const path = document.createElementNS(NS, "path");
  path.setAttribute("d", SHAPES[name] || SHAPES.apps);
  svg.append(path);
  return svg;
}
// admin: nur für Administratoren. multi: mehrere Fenster derselben App erlaubt.
const APPS = {
  uebersicht: { t: "Übersicht", user: "Start", size: [940, 620], tile: "#d0161e" },
  dateien: { t: "Dateien", size: [1000, 640], multi: true, tile: "#d98200" },
  fotos: { t: "Fotos", admin: true, size: [980, 640], multi: true, tile: "#1f8f6a" },
  dokumente: { t: "Dokumente", admin: true, size: [980, 680], tile: "#b8541f" },
  usb: { t: "USB", admin: true, size: [820, 560], tile: "#3b6fd4" },
  zeitreise: { t: "Zeitreise", size: [900, 600], tile: "#8a4fd0" },
  speicher: { t: "Speicher", admin: true, size: [960, 660], tile: "#2f7d9e" },
  benutzer: { t: "Benutzer", admin: true, size: [900, 600], tile: "#c2417a" },
  apps: { t: "Apps", admin: true, size: [900, 600], tile: "#5b6bd6" },
  protokoll: { t: "Protokoll", admin: true, size: [900, 600], tile: "#667085" },
  einstellungen: { t: "Einstellungen", admin: true, size: [960, 660], tile: "#4b5563" },
  papierkorb: { t: "Papierkorb", size: [860, 560], tile: "#667085", hash: "papierkorb" },
  konto: { t: "Mein Konto", size: [720, 520], tile: "#3b6fd4" },
};
const ALIAS = { suche: "dateien", freigaben: "dateien", gesundheit: "speicher", pruefung: "speicher", geraete: "apps" };
const S = window.UI_SCALE || 1;
const MIN_W = 360 * S, MIN_H = 240 * S, BAR = 40 * S;
const D = { wins: [], z: 10, active: null, seq: 0, root: null, work: null, menu: null, panel: null, status: null, events: [], timers: [], narrow: false };
const mine = () => me.name || "x";
const allowed = key => APPS[key] && (!APPS[key].admin || isAdmin());
const label = key => (!isAdmin() && APPS[key].user) || APPS[key].t;
const appKey = hash => {
  const key = (hash || "").replace(/^#/, "").split("/")[0] || "uebersicht";
  return ALIAS[key] || key;
};
const alive = () => D.root && D.root.isConnected;
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* egal */ } },
};
const save = (() => {
  let wait = null;
  return () => {
    clearTimeout(wait);
    wait = setTimeout(() => store.set("basalt-fenster-" + mine(), JSON.stringify(D.wins.map(w => ({ app: w.app, hash: w.hash, x: w.x, y: w.y, w: w.w, h: w.h, state: w.state, prev: w.prev, min: w.min })))), 300);
  };
})();
const space = () => ({ w: D.work.clientWidth, h: D.work.clientHeight });

// ---------------------------------------------------------------- Fenster
function titleFor(win) {
  const parts = (win.hash || "").replace(/^#/, "").split("/").filter(Boolean).map(p => { try { return decodeURIComponent(p); } catch { return p; } });
  const base = label(win.app);
  if (parts[0] === "suche" && parts[1]) return base + " – Suche: " + parts[1];
  if (win.app === "dateien" && parts[0] === "dateien" && parts.length > 1) return base + " – " + parts[parts.length - 1];
  return base;
}
function layout(win) {
  const { w, h: ht } = space(), s = win.el.style;
  let g = { x: win.x, y: win.y, w: win.w, h: win.h };
  if (win.state === "max") g = { x: 0, y: 0, w, h: ht };
  else if (win.state === "left") g = { x: 0, y: 0, w: Math.floor(w / 2), h: ht };
  else if (win.state === "right") g = { x: Math.floor(w / 2), y: 0, w: w - Math.floor(w / 2), h: ht };
  s.left = g.x + "px"; s.top = g.y + "px"; s.width = g.w + "px"; s.height = g.h + "px";
  win.el.classList.toggle("max", win.state === "max");
  win.maxBtn.replaceChildren(sym(win.state === "max" ? "restore" : "max", 14));
  win.maxBtn.title = win.state === "max" ? "Verkleinern" : "Maximieren";
  win.maxBtn.setAttribute("aria-label", win.maxBtn.title);
}
function retitle(win) {
  const t = titleFor(win);
  win.titleEl.textContent = t; win.el.setAttribute("aria-label", t); win.frame.title = t;
  win.task.querySelector(".tl").textContent = t; win.task.title = t;
}
function snap(win, zone) {
  if (win.state === "normal") win.prev = { x: win.x, y: win.y, w: win.w, h: win.h };
  win.state = zone; layout(win); save();
}
function unsnap(win) {
  if (win.state === "normal") return;
  const p = win.prev || { x: 60 * S, y: 40 * S, w: 860 * S, h: 560 * S };
  Object.assign(win, p, { state: "normal" }); layout(win);
}
function focus(win) {
  if (!win) return;
  if (win.min) { win.min = false; win.el.classList.remove("min"); }
  win.el.style.zIndex = ++D.z;
  D.active = win;
  for (const w of D.wins) { w.el.classList.toggle("active", w === win); w.task.classList.toggle("on", w === win); w.task.classList.toggle("open", true); w.task.classList.toggle("mini", w.min); }
  try { win.frame.contentWindow.focus(); } catch { /* noch nicht geladen */ }
  save();
}
function topWindow() { return D.wins.filter(w => !w.min).sort((a, b) => b.el.style.zIndex - a.el.style.zIndex)[0]; }
function minimize(win) {
  win.min = true; win.el.classList.add("min"); win.task.classList.remove("on"); win.task.classList.add("mini");
  if (D.active === win) { D.active = null; const next = topWindow(); if (next) focus(next); else for (const w of D.wins) w.el.classList.remove("active"); }
  save();
}
// Sanftes Öffnen und Schließen (150 ms); aus bei „Einfache Optik“ und bei „reduzierte Bewegung“
const animated = () => !document.documentElement.classList.contains("plain") && !matchMedia("(prefers-reduced-motion: reduce)").matches;
function closeWin(win) {
  if (animated()) { win.el.classList.add("closing"); win.el.style.pointerEvents = "none"; const el = win.el; setTimeout(() => el.remove(), 160); } else win.el.remove();
  win.task.remove();
  D.wins = D.wins.filter(w => w !== win);
  if (D.active === win) { D.active = null; const next = topWindow(); if (next) focus(next); }
  save();
}
function pointerDrag(handle, ev, onMove, onEnd) {
  if (ev.button !== 0) return;
  ev.preventDefault();
  handle.setPointerCapture(ev.pointerId);
  D.root.classList.add("dragging");
  const move = e => onMove(e);
  const end = e => {
    handle.removeEventListener("pointermove", move); handle.removeEventListener("pointerup", end); handle.removeEventListener("pointercancel", end);
    try { handle.releasePointerCapture(e.pointerId); } catch { /* egal */ }
    D.root.classList.remove("dragging"); onEnd(e);
  };
  handle.addEventListener("pointermove", move); handle.addEventListener("pointerup", end); handle.addEventListener("pointercancel", end);
}
function startMove(win, ev) {
  if (ev.target.closest("button") || D.narrow) return;
  focus(win);
  const wr = D.work.getBoundingClientRect();
  let base = { px: ev.clientX, py: ev.clientY, x: win.x, y: win.y }, moved = false, zone = null;
  const preview = D.root.querySelector(".snapprev");
  pointerDrag(ev.currentTarget, ev, e => {
    if (!moved && Math.hypot(e.clientX - base.px, e.clientY - base.py) < 4) return;
    if (!moved) {
      moved = true;
      if (win.state !== "normal") {
        const r = win.el.getBoundingClientRect(), ratio = r.width ? (base.px - r.left) / r.width : .5;
        unsnap(win);
        base = { px: e.clientX, py: e.clientY, x: Math.round(base.px - wr.left - ratio * win.w), y: Math.max(0, Math.round(base.py - wr.top - 16)) };
        win.x = base.x; win.y = base.y; layout(win);
      }
    }
    const { w, h: ht } = space();
    win.x = Math.max(-win.w + 120, Math.min(w - 120, base.x + e.clientX - base.px));
    win.y = Math.max(0, Math.min(ht - 32, base.y + e.clientY - base.py));
    layout(win);
    const px = e.clientX - wr.left, py = e.clientY - wr.top;
    zone = py <= 4 ? "max" : px <= 4 ? "left" : px >= w - 5 ? "right" : null;
    preview.classList.toggle("on", !!zone);
    if (zone) {
      const half = Math.floor(w / 2), g = zone === "max" ? [0, 0, w, ht] : zone === "left" ? [0, 0, half, ht] : [half, 0, w - half, ht];
      Object.assign(preview.style, { left: g[0] + "px", top: g[1] + "px", width: g[2] + "px", height: g[3] + "px" });
    }
  }, () => { preview.classList.remove("on"); if (zone) snap(win, zone); else save(); });
}
function startResize(win, dir, ev) {
  if (D.narrow) return;
  focus(win);
  if (win.state !== "normal") { const r = win.el.getBoundingClientRect(), wr = D.work.getBoundingClientRect(); Object.assign(win, { x: r.left - wr.left, y: r.top - wr.top, w: r.width, h: r.height, state: "normal" }); layout(win); }
  const base = { px: ev.clientX, py: ev.clientY, x: win.x, y: win.y, w: win.w, h: win.h };
  pointerDrag(ev.currentTarget, ev, e => {
    const dx = e.clientX - base.px, dy = e.clientY - base.py;
    let { x, y, w, h: ht } = base;
    if (dir.includes("e")) w = Math.max(MIN_W, base.w + dx);
    if (dir.includes("s")) ht = Math.max(MIN_H, base.h + dy);
    if (dir.includes("w")) { w = Math.max(MIN_W, base.w - dx); x = base.x + base.w - w; }
    if (dir.includes("n")) { ht = Math.max(MIN_H, base.h - dy); y = Math.max(0, base.y + base.h - ht); ht = base.y + base.h - y; }
    Object.assign(win, { x, y, w, h: ht }); layout(win);
  }, () => save());
}
function make(key, hash, geometry) {
  const app = APPS[key], { w: sw, h: sh } = space();
  const cascade = (D.seq++ % 8) * 28 * S;
  const g = Object.assign({ w: Math.min(app.size[0] * S, sw - 40 * S), h: Math.min(app.size[1] * S, sh - 30 * S), state: "normal", min: false }, geometry || {});
  g.x = geometry && geometry.x !== undefined ? geometry.x : Math.max(0, Math.min(sw - g.w, 70 * S + cascade));
  g.y = geometry && geometry.y !== undefined ? geometry.y : Math.max(0, Math.min(sh - g.h, 24 * S + cascade));
  const win = Object.assign({ id: ++D.seq, app: key, hash: hash || "#" + (app.hash || key), prev: null }, g);
  win.frame = h("iframe", { class: "wframe", src: "/?fenster=1" + win.hash, title: label(key) });
  win.titleEl = h("span", { class: "wtitle" }, label(key));
  const btn = (name, title, fn, cls) => h("button", { class: "wbtn" + (cls ? " " + cls : ""), title, "aria-label": title, onclick: e => { e.stopPropagation(); fn(); } }, sym(name, 14));
  win.maxBtn = btn("max", "Maximieren", () => { if (win.state === "max") { unsnap(win); save(); } else snap(win, "max"); focus(win); });
  const bar = h("div", { class: "wbar", ondblclick: e => { if (!e.target.closest("button")) win.maxBtn.click(); } },
    h("span", { class: "wico", style: null }, sym(key, 16)), win.titleEl, h("div", { class: "wbtns" }, btn("min", "Minimieren", () => minimize(win)), win.maxBtn, btn("close", "Schließen", () => closeWin(win), "x")));
  bar.addEventListener("pointerdown", e => startMove(win, e));
  const handles = ["n", "s", "e", "w", "ne", "nw", "se", "sw"].map(d => { const n = h("div", { class: "rz rz-" + d }); n.addEventListener("pointerdown", e => startResize(win, d, e)); return n; });
  const cover = h("div", { class: "wcover", onpointerdown: () => focus(win) });
  win.el = h("div", { class: "win" + (animated() ? " opening" : ""), role: "dialog", "aria-label": label(key) }, bar, win.frame, cover, handles);
  win.el.addEventListener("keydown", e => { if (e.key === "Escape" && e.target === win.el) closeWin(win); });
  win.task = h("button", { class: "tbtn", onclick: () => { if (win.min) focus(win); else if (D.active === win) minimize(win); else focus(win); }, onauxclick: e => { if (e.button === 1) closeWin(win); } },
    sym(key, 18), h("span", { class: "tl" }, label(key)));
  win.task.style.setProperty("--tile", app.tile);
  D.wins.push(win);
  D.work.append(win.el); D.tasks.append(win.task);
  layout(win);
  if (win.min) { win.el.classList.add("min"); win.task.classList.add("mini"); }
  retitle(win);
  return win;
}
function open(key, hash, opts = {}) {
  if (!allowed(key)) key = "dateien";
  const app = APPS[key];
  closeMenus();
  const same = D.wins.filter(w => w.app === key);
  if (same.length && (!app.multi || opts.reuse)) {
    const win = same[same.length - 1];
    if (hash && hash !== win.hash) { win.hash = hash; win.frame.src = "/?fenster=1" + hash; }
    focus(win); retitle(win);
    return win;
  }
  const win = make(key, hash);
  focus(win); save();
  return win;
}
function openHash(hash) {
  const key = appKey(hash);
  if (!allowed(key)) return open("dateien", "#dateien");
  const full = hash && hash !== "#" ? hash : "#" + (APPS[key].hash || key);
  return open(key, full.startsWith("#") ? full : "#" + full, { reuse: key !== "dateien" || /^#(suche|papierkorb)/.test(full) });
}
function arrange(zone) {
  const win = D.active; if (!win) return;
  if (zone === "restore") { if (win.state !== "normal") { unsnap(win); save(); } else minimize(win); return; }
  snap(win, zone);
}

// ---------------------------------------------------------------- Menüs
function closeMenus() {
  if (!D.root) return;
  for (const n of D.root.querySelectorAll(".start, .actionc, .shield, .dctx")) n.remove();
  D.menu = null;
  D.searchBox.value = "";
  D.startBtn.classList.remove("on"); D.bell.classList.remove("on");
}
function shield() {
  const n = h("div", { class: "shield", onpointerdown: closeMenus });
  D.root.append(n);
}
function tile(key, wide, extra) {
  const a = APPS[key];
  const node = h("button", { class: "stile" + (wide ? " wide" : ""), onclick: () => openHash("#" + (a.hash || key)), title: label(key) },
    h("span", { class: "sico" }, sym(key, wide ? 30 : 34, "ic big")), h("span", { class: "sname" }, label(key)), extra || null);
  node.style.setProperty("--tile", a.tile);
  return node;
}
function liveText(key) {
  const s = D.status;
  if (!s) return null;
  if (key === "speicher" && s.datentraeger) return h("span", { class: "slive" }, Math.round(s.datentraeger.belegt / s.datentraeger.gesamt * 100) + " % belegt · " + size(s.datentraeger.gesamt - s.datentraeger.belegt) + " frei");
  return null;
}
const logout = async () => { await api("/api/logout", {}).catch(() => {}); stop(); showLogin(); };
function openStart(query) {
  closeMenus(); shield();
  D.startBtn.classList.add("on");
  const container = !!(D.status && D.status.geraet && D.status.geraet.art === "container");
  const row = (name, text, fn, cls) => { const b = h("button", { class: "srow " + (cls || ""), onclick: fn }, h("span", { class: "sico sm" }, sym(name, 18)), text); if (APPS[name]) b.firstChild.style.setProperty("--tile", APPS[name].tile); else b.firstChild.classList.add("plain"); return b; };
  const apps = ["uebersicht", "dateien", "fotos", "dokumente", "zeitreise", "papierkorb", "speicher", "usb", "apps", "benutzer", "protokoll", "einstellungen", "konto"].filter(allowed);
  const list = h("div", { class: "slist" }, apps.map(k => { const r = row(k, label(k), () => openHash("#" + (APPS[k].hash || k))); r.classList.add("drag"); dragFromMenu(r, k); return r; }));
  const logout2 = () => { closeMenus(); logout(); };
  const phoneView = () => { closeMenus(); try { localStorage.setItem("basalt-ansicht", "mobil"); } catch { /* egal */ } location.reload(); };
  const foot = h("div", { class: "slist foot" }, row("optik", "Optik", openOptik), D.narrow || matchMedia("(pointer: coarse)").matches ? row("menu", "Handy-Ansicht", phoneView) : null, row("abmelden", "Abmelden", logout2),
    isAdmin() ? [row("neu", "Neu starten", () => { closeMenus(); powerAction("neustart", container); }), row("strom", "Herunterfahren", () => { closeMenus(); powerAction("herunterfahren", container); })] : null);
  const results = h("div", { class: "sresults" });
  const menu = h("div", { class: "start", role: "dialog", "aria-label": "Startmenü" }, list, results, foot);
  D.menu = menu; D.root.append(menu);
  paintResults(query || "");
}
function paintResults(q) {
  const menu = D.menu; if (!menu) return;
  const box = menu.querySelector(".sresults"), on = q.trim().length > 0;
  menu.classList.toggle("searching", on);
  if (!on) { box.replaceChildren(); return; }
  const low = q.trim().toLowerCase();
  const hits = Object.keys(APPS).filter(allowed).filter(k => label(k).toLowerCase().includes(low) || APPS[k].t.toLowerCase().includes(low));
  box.replaceChildren(h("div", { class: "sgt" }, "Apps"), hits.length ? hits.map(k => { const b = h("button", { class: "srow", "data-go": "#" + (APPS[k].hash || k), onclick: () => openHash("#" + (APPS[k].hash || k)) }, h("span", { class: "sico sm" }, sym(k, 18)), label(k)); b.firstChild.style.setProperty("--tile", APPS[k].tile); return b; }) : h("div", { class: "muted small pad" }, "Keine App gefunden."),
    h("div", { class: "sgt" }, "Dateien"), h("button", { class: "srow", "data-go": "#suche/" + encodeURIComponent(q.trim()), onclick: () => openHash("#suche/" + encodeURIComponent(q.trim())) }, h("span", { class: "sico sm plain" }, sym("suche", 18)), "In Dateien suchen: „" + q.trim() + "“"));
}
// Optik: Design (Hell / Dunkel / wie System) und Akzentfarbe. Wirkt sofort, auch in offenen Fenstern.
function optikPanel() {
  const O = window.Optik, box = h("div", { class: "optikbox" });
  const build = () => {
    const now = O.state();
    box.replaceChildren(
      h("div", { class: "sgt" }, "Design"),
      h("div", { class: "seg3", role: "radiogroup", "aria-label": "Design" }, O.THEMEN.map(([key, text]) =>
        h("button", { class: "seg3b" + (now.thema === key ? " on" : ""), role: "radio", "aria-checked": String(now.thema === key), onclick: () => { O.set(key); build(); } }, text))),
      h("div", { class: "sgt" }, "Akzentfarbe"),
      h("div", { class: "swatches", role: "radiogroup", "aria-label": "Akzentfarbe" }, O.AKZENTE.map(([key, text, color]) => {
        const b = h("button", { class: "sw" + (now.akzent === key ? " on" : ""), role: "radio", "aria-checked": String(now.akzent === key), title: text, "aria-label": text, onclick: () => { O.set(null, key); build(); } });
        b.style.setProperty("--sw", color); return b; })),
      h("div", { class: "sgt" }, "Stil"),
      h("div", { class: "seg3", role: "radiogroup", "aria-label": "Stil" }, O.STILE.map(([key, text]) =>
        h("button", { class: "seg3b" + (now.stil === key ? " on" : ""), role: "radio", "aria-checked": String(now.stil === key), onclick: () => { O.set(null, null, null, key); build(); } }, text))),
      h("div", { class: "sgt" }, "Icons"),
      h("div", { class: "seg3 seg4", role: "radiogroup", "aria-label": "Icon-Stil" }, O.ICONS.map(([key, text]) =>
        h("button", { class: "seg3b" + (now.icons === key ? " on" : ""), role: "radio", "aria-checked": String(now.icons === key), onclick: () => { O.set(null, null, key); build(); } }, text))),
      h("div", { class: "sgt" }, "Größe"),
      h("div", { class: "seg3 seg4", role: "radiogroup", "aria-label": "Größe der Oberfläche" }, [["", "Auto"], ["80", "Klein"], ["100", "Normal"], ["120", "Groß"]].map(([key, text]) => {
        let cur = ""; try { cur = localStorage.getItem("basalt-skala") || ""; } catch { /* egal */ }
        return h("button", { class: "seg3b" + (cur === key ? " on" : ""), role: "radio", "aria-checked": String(cur === key), onclick: () => {
          try { key ? localStorage.setItem("basalt-skala", key) : localStorage.removeItem("basalt-skala"); } catch { /* egal */ }
          location.reload(); } }, text); })),
      h("div", { class: "muted small optikhint" }, "Die Statusfarben (OK, Achtung, Fehler) ändern sich nie."));
  };
  build(); return box;
}
function openOptik() {
  closeMenus(); shield();
  D.startBtn.classList.add("on");
  const menu = h("div", { class: "start optikp", role: "dialog", "aria-label": "Optik" }, h("div", { class: "pad" }, h("b", {}, "Optik")), h("div", { class: "pad" }, optikPanel()));
  D.menu = menu; D.root.append(menu);
}
const SCALES = ["", "100", "125", "150", "200"];
function nextScale() {
  const now = store.get("basalt-skala", ""), next = SCALES[(SCALES.indexOf(now) + 1) % SCALES.length];
  try { if (next) localStorage.setItem("basalt-skala", next); else localStorage.removeItem("basalt-skala"); } catch { /* egal */ }
  location.reload();
}
// Hinweise (0.40): dieselbe Liste wie in der Übersicht, mit Lösungsknopf, „Erledigt“ und „Später erinnern“
const hintsOpen = () => window.Hinweise ? window.Hinweise.open(window.Hinweise.list(D.status), mine()) : [];
function hintRows() {
  const items = hintsOpen(); if (!items.length) return null;
  const again = () => { openActions(); openActions(); paintBell(true); };
  const row = i => h("div", { class: "hn " + i.stufe },
    h("div", { class: "hnt" }, h("b", {}, i.titel), i.warum ? h("details", { class: "why" }, h("summary", {}, "Warum?"), h("p", { class: "muted small" }, i.warum)) : null),
    h("div", { class: "hnb" }, i.aktion ? h("button", { class: "btn s primary", onclick: () => { closeMenus(); openHash(i.aktion.href); } }, i.aktion.text) : null,
      i.stufe === "kritisch" ? null : [h("button", { class: "btn s", onclick: () => { window.Hinweise.done(i.id, mine()); again(); } }, "Erledigt"),
        h("button", { class: "btn s", title: "In 24 Stunden erinnern", onclick: () => { window.Hinweise.later(i.id, mine()); again(); } }, "Später")]));
  const group = (title, list) => list.length ? [h("div", { class: "sgt" }, title), list.map(row)] : null;
  return [group("Wichtig", items.filter(i => i.stufe !== "hinweis")), group("Hinweise", items.filter(i => i.stufe === "hinweis"))];
}
function openActions() {
  const wasOpen = !!D.root.querySelector(".actionc");
  closeMenus();
  if (wasOpen) return;
  shield(); D.bell.classList.add("on");
  const seen = Number(store.get("basalt-meldungen-" + mine(), 0)), now = Math.floor(Date.now() / 1000);
  const rows = D.events.filter(e => e.t > Number(store.get("basalt-meldungen-geloescht-" + mine(), 0))).slice(0, 20).map(e =>
    h("div", { class: "note " + e.art + (e.t > seen ? " new" : "") }, h("span", { class: "nd" }), h("span", { class: "nt" }, e.text, h("span", { class: "muted small" }, new Date(e.t * 1000).toLocaleString("de-DE", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })))));
  const quick = (name, text, on, fn) => h("button", { class: "qa" + (on ? " on" : ""), "aria-pressed": String(!!on), onclick: () => { fn(); openActions(); openActions(); } }, sym(name, 20), text);
  const plain = document.documentElement.classList.contains("plain");
  const panel = h("div", { class: "actionc", role: "dialog", "aria-label": "Meldungen" },
    h("div", { class: "ach" }, h("b", {}, "Meldungen"), isAdmin() && rows.length ? h("button", { class: "link", onclick: () => { store.set("basalt-meldungen-geloescht-" + mine(), now); store.set("basalt-meldungen-" + mine(), now); D.events = []; paintBell(); openActions(); openActions(); } }, "Alle löschen") : null),
    h("div", { class: "acl" }, hintRows(), !isAdmin() ? (hintsOpen().length ? null : h("div", { class: "muted pad" }, "Keine Hinweise.")) : rows.length ? [h("div", { class: "sgt" }, "Protokoll"), rows] : (hintsOpen().length ? null : h("div", { class: "muted pad" }, "Keine neuen Meldungen."))),
    h("div", { class: "acq" }, quick("optik", "Einfache Optik", plain, () => { store.set("basalt-einfach", plain ? "0" : "1"); applyPlain(); }),
      quick("vollbild", "Vollbild", !!document.fullscreenElement, () => { if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen().catch(() => {}); }),
      quick("desktop", "Desktop zeigen", false, () => { closeMenus(); D.wins.forEach(w => { if (!w.min) minimize(w); }); }),
      quick("vollbild", "Größe: " + (store.get("basalt-skala", "") ? store.get("basalt-skala") + " %" : "Auto"), false, nextScale),
      quick("abmelden", "Abmelden", false, logout)));
  D.root.append(panel);
  store.set("basalt-meldungen-" + mine(), now); paintBell(true);
}

// ---------------------------------------------------------------- Aufbau
function paintBell(read) {
  const seen = Number(store.get("basalt-meldungen-" + mine(), 0)), cleared = Number(store.get("basalt-meldungen-geloescht-" + mine(), 0));
  const urgent = hintsOpen().filter(i => i.stufe !== "hinweis").length;
  const unread = (read ? 0 : D.events.filter(e => e.t > seen && e.t > cleared && ["warnung", "fehler"].includes(e.art)).length) + urgent;
  D.badge.textContent = unread ? String(Math.min(unread, 9)) : "";
  D.badge.hidden = !unread;
  D.bell.title = unread ? unread + " neue Meldungen" : "Meldungen";
}
function paintClock() {
  const now = new Date();
  D.clockT.textContent = now.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  D.clockD.textContent = now.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "numeric" });
}
async function refresh() {
  if (!alive()) return;
  try {
    if (isAdmin()) {
      const [s, hl, ev] = await Promise.all([api("/api/status"), api("/api/gesundheit").catch(() => null), api("/api/events?anzahl=30").catch(() => ({ eintraege: [] }))]);
      D.status = s; D.health = hl; D.events = ev.eintraege || [];
      if (s.einrichtung_offen && !D.wizardShown) { D.wizardShown = true; wizard(s); }
    } else D.status = await api("/api/home");
  } catch { return; }
  const s = D.status;
  D.net.title = (s.hostname || "") + (s.adresse ? " · " + s.adresse : "");
  const d = s.datentraeger;
  D.disk.textContent = d ? Math.round(d.belegt / d.gesamt * 100) + " %" : "";
  D.disk.parentElement.title = d ? "Speicher: " + size(d.belegt) + " von " + size(d.gesamt) + " belegt" : "Speicher";
  D.disk.parentElement.classList.toggle("bad", s.datentraeger_da === false);
  paintBell();
}
// Desktop-Symbole: frei verschiebbar (rastet in ein Raster), pro Benutzer gemerkt. Zum Entfernen in die Leiste oben ziehen.
const CELL = { w: 96 * S, h: 108 * S, pad: 8 * S };
const iconKey = () => "basalt-symbole-" + mine();
function iconBounds() {
  const box = D.iconBox, w = box.clientWidth || innerWidth, ht = box.clientHeight || innerHeight - BAR;
  return { cols: Math.max(1, Math.floor((w - CELL.pad) / CELL.w)), rows: Math.max(1, Math.floor((ht - CELL.pad) / CELL.h)) };
}
function cellPos(c, r) { return { x: CELL.pad + c * CELL.w, y: CELL.pad + r * CELL.h }; }
function defaultIcons() {
  const keys = isAdmin() ? ["dateien", "fotos", "speicher", "einstellungen", "papierkorb"] : ["dateien", "zeitreise", "papierkorb", "konto"];
  const { rows } = iconBounds();
  return keys.map((app, i) => Object.assign({ app }, cellPos(Math.floor(i / rows), i % rows)));
}
function loadIcons() {
  try {
    const list = JSON.parse(store.get(iconKey(), "null"));
    if (Array.isArray(list)) {
      const seen = new Set();
      return list.filter(i => i && allowed(i.app) && !seen.has(i.app) && seen.add(i.app) && Number.isFinite(i.x) && Number.isFinite(i.y)).slice(0, 40);
    }
  } catch { /* neu */ }
  return defaultIcons();
}
const saveIcons = () => store.set(iconKey(), JSON.stringify(D.icons.map(i => ({ app: i.app, x: i.x, y: i.y }))));
// nächstes freies Rasterfeld zur gewünschten Stelle
function freeSpot(x, y, ignore) {
  const { cols, rows } = iconBounds();
  const taken = new Set(D.icons.filter(i => i.app !== ignore).map(i => Math.round((i.x - CELL.pad) / CELL.w) + "," + Math.round((i.y - CELL.pad) / CELL.h)));
  const tc = Math.round((x - CELL.pad) / CELL.w), tr = Math.round((y - CELL.pad) / CELL.h);
  let best = null;
  for (let c = 0; c < cols; c++) for (let r = 0; r < rows; r++) {
    if (taken.has(c + "," + r)) continue;
    const d = Math.hypot(c - tc, r - tr);
    if (!best || d < best.d) best = { d, c, r };
  }
  return best ? cellPos(best.c, best.r) : cellPos(Math.max(0, Math.min(cols - 1, tc)), Math.max(0, Math.min(rows - 1, tr)));
}
function placeIcon(app, x, y) {
  const spot = freeSpot(x, y, app);
  const have = D.icons.find(i => i.app === app);
  if (have) Object.assign(have, spot); else D.icons.push(Object.assign({ app }, spot));
  saveIcons(); renderIcons();
}
function iconMenu(k, x, y) {
  closeMenus(); shield();
  const item = (name, text, fn) => h("button", { class: "pitem", onclick: () => { closeMenus(); fn(); } }, sym(name, 18), text);
  const menu = h("div", { class: "dctx", role: "menu" }, item("dateien", "Öffnen", () => openHash("#" + (APPS[k].hash || k))),
    item("close", "Vom Desktop entfernen", () => { D.icons = D.icons.filter(i => i.app !== k); saveIcons(); renderIcons(); }));
  D.root.append(menu);
  const r = D.root.getBoundingClientRect();
  menu.style.left = Math.max(4, Math.min(x - r.left, r.width - menu.offsetWidth - 4)) + "px";
  menu.style.top = Math.max(BAR + 4, Math.min(y - r.top, r.height - menu.offsetHeight - 4)) + "px";
}
function makeIcon(icon) {
  const k = icon.app, coarse = matchMedia("(pointer: coarse)").matches;
  const wrap = h("div", { class: "dwrap" });
  const n = h("button", { class: "dicon", "aria-label": label(k) + " öffnen", onclick: e => { D.root.querySelectorAll(".dicon.sel").forEach(x => x.classList.remove("sel")); n.classList.add("sel"); if (coarse || e.detail === 0) openHash("#" + (APPS[k].hash || k)); },
    ondblclick: () => openHash("#" + (APPS[k].hash || k)) }, h("span", { class: "sico big", "aria-hidden": "true" }, sym(k, 30)), h("span", { class: "dn" }, label(k)));
  n.firstChild.style.setProperty("--tile", APPS[k].tile);
  wrap.append(n);
  wrap.addEventListener("contextmenu", e => { e.preventDefault(); iconMenu(k, e.clientX, e.clientY); });
  wrap.style.left = Math.min(icon.x, Math.max(0, (D.iconBox.clientWidth || 9999) - CELL.w)) + "px";
  wrap.style.top = Math.min(icon.y, Math.max(0, (D.iconBox.clientHeight || 9999) - CELL.h)) + "px";
  let suppress = false;
  n.addEventListener("click", e => { if (suppress) { e.preventDefault(); e.stopImmediatePropagation(); suppress = false; } }, true);
  n.addEventListener("pointerdown", ev => {
    if (ev.button !== 0) return;
    const sx = ev.clientX, sy = ev.clientY, ox = parseFloat(wrap.style.left), oy = parseFloat(wrap.style.top), box = D.iconBox.getBoundingClientRect();
    let moved = false, away = false, long = false;
    const press = ev.pointerType === "mouse" ? 0 : setTimeout(() => { long = true; iconMenu(k, sx, sy); }, 500);   // Maus: Rechtsklick
    try { n.setPointerCapture(ev.pointerId); } catch { /* geht auch ohne */ }
    const move = e => {
      if (!moved && Math.hypot(e.clientX - sx, e.clientY - sy) < 6) return;
      clearTimeout(press);
      if (long) return;
      if (!moved) { moved = true; wrap.classList.add("drag"); D.root.classList.add("dragging"); }
      wrap.style.left = ox + e.clientX - sx + "px"; wrap.style.top = oy + e.clientY - sy + "px";
      away = e.clientY < box.top;
      wrap.classList.toggle("removing", away); D.root.querySelector(".taskbar").classList.toggle("drop", away);
    };
    const end = e => {
      document.removeEventListener("pointermove", move); document.removeEventListener("pointerup", end); document.removeEventListener("pointercancel", end);
      try { n.releasePointerCapture(ev.pointerId); } catch { /* egal */ }
      clearTimeout(press);
      D.root.classList.remove("dragging"); D.root.querySelector(".taskbar").classList.remove("drop");
      if (long) { suppress = true; setTimeout(() => { suppress = false; }, 0); return; }
      if (!moved) return;
      suppress = true; setTimeout(() => { suppress = false; }, 0);
      if (away && e.type === "pointerup") { D.icons = D.icons.filter(i => i.app !== k); saveIcons(); renderIcons(); }
      else placeIcon(k, parseFloat(wrap.style.left), parseFloat(wrap.style.top));
    };
    document.addEventListener("pointermove", move); document.addEventListener("pointerup", end); document.addEventListener("pointercancel", end);
  });
  n.addEventListener("mousedown", e => e.preventDefault());       // verhindert Textauswahl und Ziehen des Browsers (Safari)
  return wrap;
}
function renderIcons() { D.iconBox.replaceChildren(...D.icons.map(makeIcon)); }
// Aus dem Startmenü auf den Desktop ziehen legt ein Symbol an
function dragFromMenu(btn, key) {
  let suppress = false;
  btn.addEventListener("click", e => { if (suppress) { e.preventDefault(); e.stopImmediatePropagation(); suppress = false; } }, true);
  btn.addEventListener("pointerdown", ev => {
    if (ev.button !== 0) return;
    const sx = ev.clientX, sy = ev.clientY;
    let ghost = null;
    try { btn.setPointerCapture(ev.pointerId); } catch { /* geht auch ohne */ }
    const move = e => {
      if (!ghost && Math.hypot(e.clientX - sx, e.clientY - sy) < 6) return;
      if (!ghost) { ghost = h("div", { class: "dghost" }, h("span", { class: "sico big" }, sym(key, 30))); ghost.firstChild.style.setProperty("--tile", APPS[key].tile); D.root.append(ghost); D.menu.classList.add("dragging"); }
      ghost.style.left = e.clientX + "px"; ghost.style.top = e.clientY + "px";
    };
    const end = e => {
      document.removeEventListener("pointermove", move); document.removeEventListener("pointerup", end); document.removeEventListener("pointercancel", end);
      try { btn.releasePointerCapture(ev.pointerId); } catch { /* egal */ }
      if (!ghost) return;
      ghost.remove(); suppress = true; setTimeout(() => { suppress = false; }, 0);
      const menu = D.menu, r = menu.getBoundingClientRect();
      const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
      if (e.type === "pointerup" && !inside && e.clientY > BAR) { const b = D.iconBox.getBoundingClientRect(), x = e.clientX - b.left - CELL.w / 2, y = e.clientY - b.top - 30; closeMenus(); placeIcon(key, x, y); }
      else menu.classList.remove("dragging");
    };
    document.addEventListener("pointermove", move); document.addEventListener("pointerup", end); document.addEventListener("pointercancel", end);
  });
  btn.addEventListener("mousedown", e => e.preventDefault());
}
function narrowCheck() {
  const narrow = innerWidth < 760;
  if (narrow !== D.narrow) { D.narrow = narrow; D.root.classList.toggle("narrow", narrow); }
  D.wins.forEach(layout);
  if (D.icons && D.iconBox) renderIcons();
}
function keys(e) {
  if (!alive()) return;
  if (e.key === "Escape" && D.root.querySelector(".start, .actionc")) { closeMenus(); return; }
  if (e.ctrlKey && e.altKey) {
    const map = { ArrowLeft: "left", ArrowRight: "right", ArrowUp: "max", ArrowDown: "restore" };
    if (map[e.key]) { e.preventDefault(); arrange(map[e.key]); }
    else if (e.key.toLowerCase() === "w" && D.active) { e.preventDefault(); closeWin(D.active); }
    else if (e.key.toLowerCase() === "s") { e.preventDefault(); D.root.querySelector(".tsearch input").focus(); }
  }
}
function stop() { D.timers.forEach(clearInterval); D.timers = []; if (D.stream) { D.stream.close(); D.stream = null; } D.root = null; window.removeEventListener("resize", narrowCheck); document.removeEventListener("keydown", keys); window.removeEventListener("message", onMessage); window.removeEventListener("hashchange", onHash); }
function onMessage(e) {
  if (e.origin !== location.origin || !D.root || !e.data) return;
  const win = D.wins.find(w => w.frame.contentWindow === e.source);
  if (e.data.basalt === "seite" && win && typeof e.data.hash === "string" && e.data.hash.length < 600) { win.hash = e.data.hash.startsWith("#") ? e.data.hash : "#" + e.data.hash; retitle(win); save(); }
  else if (e.data.basalt === "taste" && typeof e.data.key === "string") keys({ ctrlKey: true, altKey: true, key: e.data.key, preventDefault() {} });
}
function onHash() { if (!alive()) return; const hash = location.hash; if (hash && hash !== "#") { history.replaceState(null, "", location.pathname + location.search); openHash(hash); } }

function desktopStart(session) {
  Object.assign(D, { wins: [], z: 10, active: null, seq: 0, menu: null, status: null, health: null, events: [], timers: [], wizardShown: false });
  D.startBtn = h("button", { class: "startbtn", title: "Start", "aria-label": "Startmenü", "aria-haspopup": "dialog", onclick: () => { if (D.menu) closeMenus(); else openStart(); } }, h("img", { src: "/icon.png", width: 28, height: 28, alt: "" }), h("span", { class: "sbname" }, "MastiffOS"));
  D.searchBox = h("input", { type: "search", placeholder: "Suchen", "aria-label": "Suchen", autocomplete: "off", spellcheck: "false",
    oninput: () => { if (!D.menu) openStart(D.searchBox.value); else paintResults(D.searchBox.value); },
    onfocus: () => { if (!D.menu) openStart(D.searchBox.value); },
    onkeydown: e => { if (e.key === "Enter") { const go = D.menu && D.menu.querySelector("[data-go]"); if (go) go.click(); } else if (e.key === "Escape") closeMenus(); } });
  D.tasks = h("div", { class: "tasks", role: "toolbar", "aria-label": "Offene Fenster" });
  D.badge = h("span", { class: "badge", hidden: true });
  D.bell = h("button", { class: "tray", title: "Meldungen", "aria-label": "Meldungen", onclick: openActions }, sym("glocke", 18), D.badge);
  D.net = h("span", { class: "tray static" }, sym("netz", 18));
  D.disk = h("span", { class: "tpct" });
  const diskBtn = h("button", { class: "tray", title: "Speicher", "aria-label": "Speicher öffnen", onclick: () => openHash(isAdmin() ? "#speicher" : "#dateien") }, sym("speicher", 18), D.disk);
  D.clockT = h("span", {}); D.clockD = h("span", { class: "cd" });
  const clock = h("button", { class: "clock", title: "Meldungen", onclick: openActions }, D.clockT, D.clockD);
  const taskbar = h("div", { class: "taskbar", role: "banner" }, D.startBtn, D.tasks, h("label", { class: "tsearch" }, sym("suche", 16), D.searchBox),
    h("div", { class: "trays" }, D.net, diskBtn, D.bell, clock, h("button", { class: "tray", title: "Desktop anzeigen", "aria-label": "Desktop anzeigen", onclick: () => { D.wins.forEach(w => { if (!w.min) minimize(w); }); } }, sym("desktop", 18))));
  D.iconBox = h("div", { class: "dicons" });
  D.work = h("div", { class: "work" }, h("div", { class: "snapprev" }));
  const wall = h("div", { class: "wall", "aria-hidden": "true" }, h("div", { class: "ring r1" }), h("div", { class: "ring r2" }), h("div", { class: "ring r3" }), h("img", { class: "wlogo", src: "/logo.png", alt: "", draggable: "false" }));
  D.root = h("div", { class: "desktop" }, wall, D.iconBox, D.work, taskbar);
  app.replaceChildren(D.root);
  D.icons = loadIcons(); renderIcons();
  narrowCheck();
  window.addEventListener("resize", narrowCheck); document.addEventListener("keydown", keys); window.addEventListener("message", onMessage); window.addEventListener("hashchange", onHash);
  D.root.addEventListener("dragstart", e => e.preventDefault());
  D.root.addEventListener("selectstart", e => e.preventDefault());
  D.root.addEventListener("pointerdown", e => { if (!e.target.closest(".dicon")) D.root.querySelectorAll(".dicon.sel").forEach(x => x.classList.remove("sel")); });
  paintClock(); D.timers.push(setInterval(paintClock, 15000));
  refresh(); D.timers.push(setInterval(refresh, 60000));
  if (isAdmin() && window.EventSource) {
    // neue Meldungen sofort anzeigen; das Abfragen jede Minute bleibt als Rückfall bestehen
    D.stream = new EventSource("/api/strom");
    D.stream.onmessage = ev => {
      try {
        const e = JSON.parse(ev.data);
        if (!e || typeof e.t !== "number" || typeof e.text !== "string") return;
        D.events = [e, ...D.events].slice(0, 20);
        paintBell();
        if (D.root && D.root.querySelector(".actionc")) { openActions(); openActions(); }
      } catch { /* ignorieren */ }
    };
  }
  // gespeicherte Fenster wiederherstellen, sonst ein Startfenster
  let saved = [];
  try { saved = JSON.parse(store.get("basalt-fenster-" + mine(), "[]")); } catch { /* neu */ }
  saved = (Array.isArray(saved) ? saved : []).filter(s => s && allowed(s.app) && typeof s.hash === "string" && s.hash.length < 600).slice(0, 8);
  for (const s of saved) { const win = make(s.app, s.hash, { x: s.x, y: s.y, w: s.w, h: s.h, state: ["max", "left", "right"].includes(s.state) ? s.state : "normal", prev: s.prev, min: !!s.min }); if (!win.min) focus(win); }
  if (!D.wins.length) open(isAdmin() ? "uebersicht" : "dateien");
  const top = topWindow(); if (top) focus(top);
  if (location.hash && location.hash !== "#") onHash();
}
window.desktopStart = desktopStart;
window.desktopApps = { APPS, sym, allowed, label, optikPanel };
window.desktopTest = { D, open, openHash, snap, closeWin, appKey, titleFor };
})();
