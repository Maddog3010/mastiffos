/* Illustrationen (0.45): farbige Symbole für die Bereiche (Startmenü, Desktop, Mehr-Menü).
   Eigene Zeichnung auf dem 48er-Raster, reine SVG-Formen. Wirkt nur bei Optik > Icons > Illustr.;
   sonst bleiben die Linien-Symbole. Ersetzt die Symbole in .sico und .mtile (Elemente mit data-sym). */
(() => {
  "use strict";
  const ART = {
  uebersicht: "<rect x=\"5\" y=\"5\" width=\"17\" height=\"17\" rx=\"4\" fill=\"#2dd4bf\"/><rect x=\"26\" y=\"5\" width=\"17\" height=\"11\" rx=\"4\" fill=\"#60a5fa\"/><rect x=\"26\" y=\"20\" width=\"17\" height=\"23\" rx=\"4\" fill=\"#a78bfa\"/><rect x=\"5\" y=\"26\" width=\"17\" height=\"17\" rx=\"4\" fill=\"#f59e0b\"/><path d=\"M5 9 a4 4 0 0 1 4-4 h9 l-13 13z\" fill=\"#fff\" fill-opacity=\".2\"/>",
  dateien: "<path d=\"M4 13 a3 3 0 0 1 3-3 h10 l4 5 h20 a3 3 0 0 1 3 3 V37 a3 3 0 0 1-3 3 H7 a3 3 0 0 1-3-3z\" fill=\"#d97706\"/><rect x=\"4\" y=\"19\" width=\"40\" height=\"21\" rx=\"3\" fill=\"#fbbf24\"/><rect x=\"4\" y=\"19\" width=\"40\" height=\"5\" rx=\"2\" fill=\"#fff\" fill-opacity=\".2\"/>",
  fotos: "<rect x=\"5\" y=\"8\" width=\"38\" height=\"32\" rx=\"4\" fill=\"#1e3a5f\"/><rect x=\"8\" y=\"11\" width=\"32\" height=\"26\" rx=\"2\" fill=\"#7dd3fc\"/><circle cx=\"32\" cy=\"18\" r=\"3.5\" fill=\"#fde047\"/><path d=\"M8 37 L19 22 L27 31 L32 26 L40 37z\" fill=\"#22c55e\"/><path d=\"M8 37 L19 22 L22 26 L14 37z\" fill=\"#16a34a\"/>",
  speicher: "<rect x=\"6\" y=\"8\" width=\"36\" height=\"14\" rx=\"4\" fill=\"#475569\"/><rect x=\"6\" y=\"25\" width=\"36\" height=\"14\" rx=\"4\" fill=\"#64748b\"/><circle cx=\"35\" cy=\"15\" r=\"2\" fill=\"#34d399\"/><circle cx=\"35\" cy=\"32\" r=\"2\" fill=\"#2dd4bf\"/><rect x=\"11\" y=\"13.5\" width=\"14\" height=\"3\" rx=\"1.5\" fill=\"#94a3b8\"/><rect x=\"11\" y=\"30.5\" width=\"14\" height=\"3\" rx=\"1.5\" fill=\"#cbd5e1\"/>",
  usb: "<rect x=\"15\" y=\"19\" width=\"18\" height=\"23\" rx=\"4\" fill=\"#475569\"/><rect x=\"19\" y=\"6\" width=\"10\" height=\"15\" rx=\"1.5\" fill=\"#cbd5e1\"/><rect x=\"21.5\" y=\"9\" width=\"2\" height=\"4\" rx=\"0\" fill=\"#475569\"/><rect x=\"25.5\" y=\"9\" width=\"2\" height=\"4\" rx=\"0\" fill=\"#475569\"/><circle cx=\"24\" cy=\"33\" r=\"2.6\" fill=\"#2dd4bf\"/>",
  zeitreise: "<circle cx=\"24\" cy=\"24\" r=\"18\" fill=\"#7c3aed\"/><circle cx=\"24\" cy=\"24\" r=\"14.5\" fill=\"#ede9fe\"/><path d=\"M24 15 V24 L30 28\" fill=\"none\" stroke=\"#7c3aed\" stroke-width=\"2.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><path d=\"M4 22 L9 29 L15 22z\" fill=\"#f59e0b\"/>",
  papierkorb: "<rect x=\"8\" y=\"9\" width=\"32\" height=\"4\" rx=\"2\" fill=\"#94a3b8\"/><rect x=\"19\" y=\"5\" width=\"10\" height=\"5\" rx=\"2\" fill=\"#94a3b8\"/><path d=\"M10 15 H38 L36 42 H12z\" fill=\"#64748b\"/><path d=\"M18 20 V37 M24 20 V37 M30 20 V37\" fill=\"none\" stroke=\"#cbd5e1\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/>",
  apps: "<rect x=\"6\" y=\"6\" width=\"16\" height=\"16\" rx=\"4\" fill=\"#2dd4bf\"/><rect x=\"26\" y=\"6\" width=\"16\" height=\"16\" rx=\"4\" fill=\"#f472b6\"/><rect x=\"6\" y=\"26\" width=\"16\" height=\"16\" rx=\"4\" fill=\"#60a5fa\"/><circle cx=\"34\" cy=\"34\" r=\"8\" fill=\"#fbbf24\"/>",
  benutzer: "<circle cx=\"24\" cy=\"15\" r=\"8\" fill=\"#fcd9b6\"/><path d=\"M8 42 C8 31 16 26 24 26 C32 26 40 31 40 42z\" fill=\"#3b82f6\"/><path d=\"M8 42 C8 33 11 29 14 27 L18 42z\" fill=\"#fff\" fill-opacity=\".2\"/>",
  protokoll: "<rect x=\"10\" y=\"5\" width=\"28\" height=\"38\" rx=\"4\" fill=\"#f8fafc\" stroke=\"#94a3b8\" stroke-width=\"1.5\"/><rect x=\"15\" y=\"12\" width=\"18\" height=\"2.6\" rx=\"1.3\" fill=\"#2dd4bf\"/><rect x=\"15\" y=\"19\" width=\"18\" height=\"2.6\" rx=\"1.3\" fill=\"#94a3b8\"/><rect x=\"15\" y=\"26\" width=\"18\" height=\"2.6\" rx=\"1.3\" fill=\"#94a3b8\"/><rect x=\"15\" y=\"33\" width=\"11\" height=\"2.6\" rx=\"1.3\" fill=\"#94a3b8\"/>",
  einstellungen: "<circle cx=\"24\" cy=\"24\" r=\"17.5\" fill=\"none\" stroke=\"#94a3b8\" stroke-width=\"7\" stroke-dasharray=\"5.6 5.5\"/><circle cx=\"24\" cy=\"24\" r=\"13\" fill=\"#64748b\"/><circle cx=\"24\" cy=\"24\" r=\"5.5\" fill=\"#e2e8f0\"/>",
  konto: "<circle cx=\"24\" cy=\"24\" r=\"19\" fill=\"#2dd4bf\"/><circle cx=\"24\" cy=\"19\" r=\"6\" fill=\"#ecfeff\"/><path d=\"M12 38 C13 31 18 28 24 28 C30 28 35 31 36 38 C32 42 16 42 12 38z\" fill=\"#ecfeff\"/>",
  optik: "<path d=\"M24 5 C13 5 5 13 5 24 C5 35 13 43 24 43 C27 43 28 41 28 39 C28 36 26 35 26 33 C26 31 28 30 30 30 H35 C40 30 43 27 43 23 C43 13 35 5 24 5z\" fill=\"#cbd5e1\"/><circle cx=\"15\" cy=\"22\" r=\"3\" fill=\"#f87171\"/><circle cx=\"21\" cy=\"13\" r=\"3\" fill=\"#fbbf24\"/><circle cx=\"31\" cy=\"13\" r=\"3\" fill=\"#34d399\"/><circle cx=\"37\" cy=\"21\" r=\"3\" fill=\"#60a5fa\"/>",
  glocke: "<path d=\"M24 6 C15 6 12 13 12 21 V28 L8 34 H40 L36 28 V21 C36 13 33 6 24 6z\" fill=\"#f59e0b\"/><path d=\"M24 6 C15 6 12 13 12 21 V28 L8 34 H20z\" fill=\"#fff\" fill-opacity=\".2\"/><circle cx=\"24\" cy=\"39\" r=\"4\" fill=\"#b45309\"/>",
  netz: "<path d=\"M24 14 V24 M24 24 L11 32 M24 24 L37 32\" fill=\"none\" stroke=\"#94a3b8\" stroke-width=\"2.6\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><circle cx=\"24\" cy=\"10\" r=\"5.5\" fill=\"#2dd4bf\"/><circle cx=\"10\" cy=\"36\" r=\"5.5\" fill=\"#60a5fa\"/><circle cx=\"38\" cy=\"36\" r=\"5.5\" fill=\"#a78bfa\"/><circle cx=\"24\" cy=\"24\" r=\"4\" fill=\"#f8fafc\"/>",
  dokumente: "<path d=\"M11 5 H29 L39 15 V41 a3 3 0 0 1-3 3 H11 a3 3 0 0 1-3-3 V8 a3 3 0 0 1 3-3z\" fill=\"#f8fafc\"/><path d=\"M29 5 L39 15 H32 a3 3 0 0 1-3-3z\" fill=\"#fdba74\"/><rect x=\"14\" y=\"22\" width=\"20\" height=\"2.6\" rx=\"1.3\" fill=\"#b8541f\"/><rect x=\"14\" y=\"29\" width=\"20\" height=\"2.6\" rx=\"1.3\" fill=\"#94a3b8\"/><rect x=\"14\" y=\"36\" width=\"12\" height=\"2.6\" rx=\"1.3\" fill=\"#94a3b8\"/>",
  strom: "<path d=\"M27 4 L10 27 H22 L19 44 L38 20 H26z\" fill=\"#fbbf24\"/><path d=\"M27 4 L10 27 H18z\" fill=\"#fff\" fill-opacity=\".2\"/>"
  };
  const root = document.documentElement, orig = new WeakMap();
  const NS = "http://www.w3.org/2000/svg";
  const make = (key, size) => {
    const svg = document.createElementNS(NS, "svg");
    for (const [k, v] of Object.entries({ viewBox: "0 0 48 48", width: size, height: size, class: "ill", "aria-hidden": "true", "data-sym": key })) svg.setAttribute(k, v);
    svg.innerHTML = ART[key];
    return svg;
  };
  let queued = false;
  function refresh() {
    queued = false;
    if (root.dataset.icons === "illu") {
      document.querySelectorAll(".sico:not(.plain) > svg[data-sym]:not(.ill), .mtile > svg[data-sym]:not(.ill)").forEach(old => {
        const key = old.getAttribute("data-sym");
        if (!ART[key]) return;
        const next = make(key, Math.round((parseFloat(old.getAttribute("width")) || 24) * 1.22));
        orig.set(next, old); old.replaceWith(next);
      });
    } else {
      document.querySelectorAll("svg.ill").forEach(now => { const back = orig.get(now); if (back) now.replaceWith(back); });
    }
  }
  const later = () => { if (!queued) { queued = true; requestAnimationFrame(refresh); } };
  window.Illu = { ART, refresh, has: key => !!ART[key] };
  addEventListener("optik", later);
  new MutationObserver(later).observe(root, { childList: true, subtree: true });
  if (document.readyState === "loading") addEventListener("DOMContentLoaded", later); else later();
})();
