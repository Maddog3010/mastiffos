/* Optik: Hell / Dunkel / wie System und fünf Akzentfarben. Wird im <head> geladen, damit nichts aufblitzt.
   Gespeichert in localStorage: "basalt-thema" (system, hell, dunkel) und "basalt-akzent" (rot, blau, gruen, violett, orange)
   und "basalt-icons" (standard, kraeftig, voll).
   Eingebettete Fenster lesen denselben Speicher und folgen über das "storage"-Ereignis sofort.
   Statusfarben (OK, Achtung, Fehler) bleiben in jeder Optik gleich zugeordnet. */
(() => {
  "use strict";
  const THEMEN = [["system", "Wie System"], ["hell", "Hell"], ["dunkel", "Dunkel"]];
  const AKZENTE = [["rot", "Mastiff-Rot", "#d0161e"], ["blau", "Blau", "#3b6fd4"], ["gruen", "Grün", "#1f8f6a"], ["violett", "Violett", "#8a4fd0"], ["orange", "Orange", "#d98200"]];
  const ICONS = [["standard", "Standard"], ["kraeftig", "Kräftig"], ["voll", "Voll, farbig"]];
  const root = document.documentElement;
  const read = (key, fallback) => { try { return localStorage.getItem(key) || fallback; } catch { return fallback; } };
  const hell = matchMedia("(prefers-color-scheme: light)");
  const state = () => {
    let thema = read("basalt-thema", "system"), akzent = read("basalt-akzent", "rot");
    if (!THEMEN.some(t => t[0] === thema)) thema = "system";
    if (!AKZENTE.some(a => a[0] === akzent)) akzent = "rot";
    let icons = read("basalt-icons", "standard");
    if (!ICONS.some(i => i[0] === icons)) icons = "standard";
    return { thema, akzent, icons, wirksam: thema === "system" ? (hell.matches ? "hell" : "dunkel") : thema };
  };
  function apply() {
    const s = state();
    root.dataset.thema = s.wirksam; root.dataset.akzent = s.akzent; root.dataset.icons = s.icons;
    root.style.colorScheme = s.wirksam === "hell" ? "light" : "dark";
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = s.wirksam === "hell" ? "#f3f4f7" : "#0a0a0c";
    window.dispatchEvent(new Event("optik"));
  }
  function set(thema, akzent, icons) {
    try {
      if (thema) localStorage.setItem("basalt-thema", thema);
      if (akzent) localStorage.setItem("basalt-akzent", akzent);
      if (icons) localStorage.setItem("basalt-icons", icons);
    } catch { /* egal */ }
    apply();
  }
  window.Optik = { THEMEN, AKZENTE, ICONS, state, set, apply };
  apply();
  hell.addEventListener("change", apply);
  addEventListener("storage", e => { if (!e.key || e.key === "basalt-thema" || e.key === "basalt-akzent" || e.key === "basalt-icons") apply(); });
})();
