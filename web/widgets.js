/* Widgets der Übersicht (0.41): welche Karten es gibt, in welcher Reihenfolge, wie breit, und welche ausgeblendet sind.
   Das Layout gehört dem Benutzer und wird pro Konto im Browser gemerkt ("basalt-widgets-<Name>").
   Unbekannte oder kaputte Einträge werden ignoriert, neue Widgets tauchen automatisch (ausgeblendet) auf. */
(() => {
  "use strict";
  const IDS = ["system", "prozessor", "netzwerk", "pruefung", "speicher", "freigaben", "geaendert", "freier", "schnell"];
  const NAMES = { system: "System", prozessor: "Prozessor und Arbeitsspeicher", netzwerk: "Netzwerk", pruefung: "Dateiprüfung", speicher: "Speicher",
    freigaben: "Freigaben", geaendert: "Zuletzt geändert", freier: "Freier Speicher", schnell: "Schnellzugriff" };
  const DEFAULT_HIDDEN = ["freier", "schnell"];
  const DEFAULT_SIZE = { speicher: 2 };
  const fresh = () => ({ order: IDS.slice(), hidden: DEFAULT_HIDDEN.slice(), size: Object.assign({}, DEFAULT_SIZE) });
  function normalize(raw) {
    const out = fresh();
    if (!raw || typeof raw !== "object") return out;
    if (Array.isArray(raw.order)) {
      const seen = [];
      for (const id of raw.order) if (IDS.includes(id) && !seen.includes(id)) seen.push(id);
      for (const id of IDS) if (!seen.includes(id)) seen.push(id);
      out.order = seen;
    }
    if (Array.isArray(raw.hidden)) {
      out.hidden = raw.hidden.filter((id, i, a) => IDS.includes(id) && a.indexOf(id) === i);
      // Widgets, die das Layout noch nicht kannte, bleiben nach den Standardregeln ausgeblendet
      if (Array.isArray(raw.order)) for (const id of DEFAULT_HIDDEN) if (!raw.order.includes(id) && !out.hidden.includes(id)) out.hidden.push(id);
    }
    if (raw.size && typeof raw.size === "object") {
      out.size = {};
      for (const id of IDS) if (raw.size[id] === 1 || raw.size[id] === 2) out.size[id] = raw.size[id];
    }
    return out;
  }
  const key = user => "basalt-widgets-" + (user || "");
  function load(user) { try { return normalize(JSON.parse(localStorage.getItem(key(user)) || "null")); } catch { return fresh(); } }
  function save(user, layout) { try { localStorage.setItem(key(user), JSON.stringify(layout)); } catch { /* egal */ } }
  function reset(user) { try { localStorage.removeItem(key(user)); } catch { /* egal */ } }
  const visible = layout => layout.order.filter(id => !layout.hidden.includes(id));
  const sizeOf = (layout, id) => layout.size[id] || 1;
  // Verschiebt ein sichtbares Widget um eine Stelle unter den sichtbaren (delta -1 oder +1)
  function move(layout, id, delta) {
    const vis = visible(layout), at = vis.indexOf(id), to = at + delta;
    if (at < 0 || to < 0 || to >= vis.length) return layout;
    const other = vis[to], order = layout.order.slice();
    order.splice(order.indexOf(id), 1); order.splice(order.indexOf(other) + (delta > 0 ? 1 : 0), 0, id);
    return Object.assign({}, layout, { order });
  }
  function resize(layout, id, n) { return Object.assign({}, layout, { size: Object.assign({}, layout.size, { [id]: n === 2 ? 2 : 1 }) }); }
  function hide(layout, id) { return layout.hidden.includes(id) ? layout : Object.assign({}, layout, { hidden: layout.hidden.concat(id) }); }
  // Neu hinzugefügte Widgets landen am Ende
  function show(layout, id) {
    const order = layout.order.filter(x => x !== id).concat(id);
    return Object.assign({}, layout, { order, hidden: layout.hidden.filter(x => x !== id) });
  }
  const canon = l => JSON.stringify({ o: l.order, h: l.hidden.slice().sort(), s: IDS.map(id => l.size[id] || 1) });
  const isDefault = layout => canon(normalize(layout)) === canon(fresh());
  const api = { IDS, NAMES, load, save, reset, normalize, visible, sizeOf, move, resize, hide, show, isDefault };
  if (typeof window !== "undefined") window.Widgets = api;
  if (typeof module !== "undefined") module.exports = api;
})();
