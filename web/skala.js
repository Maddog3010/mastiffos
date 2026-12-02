/* Oberflächengröße: Auf sehr großen Bildschirmen (4K ohne Windows-/macOS-Skalierung) wird alles vergrößert.
   Das CSS rechnet in rem, hier wird nur die Basisschriftgröße gesetzt. Eingebettete Fenster übernehmen den Wert
   vom Desktop. Eigener Wert: localStorage "basalt-skala" = 100, 125, 150, 175 oder 200 (Prozent). */
(() => {
  "use strict";
  const root = document.documentElement;
  let scale = 1;
  try {
    const embedded = window.self !== window.top && new URLSearchParams(location.search).get("fenster") === "1";
    if (embedded) scale = Number(parent.UI_SCALE) || 1;
    else {
      const own = Number(localStorage.getItem("basalt-skala"));
      if (own >= 100 && own <= 300) scale = own / 100;
      else scale = innerWidth >= 3400 ? 2 : innerWidth >= 2400 ? 1.25 : 1;
    }
  } catch { /* egal */ }
  window.UI_SCALE = scale;
  if (scale !== 1) root.style.fontSize = 16 * scale + "px";
})();
