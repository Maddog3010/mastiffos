/* Oberflächengröße: Auf sehr großen Bildschirmen (4K ohne Windows-/macOS-Skalierung) wird alles vergrößert.
   Das CSS rechnet in rem, hier wird nur die Basisschriftgröße gesetzt. Eingebettete Fenster übernehmen den Wert
   vom Desktop. Eigener Wert: localStorage "basalt-skala" = 70 bis 300 (Prozent), im Optik-Menü unter „Größe“. Auf dem iPad (Touch, 700 bis 1500 px) gilt ohne eigenen Wert 87,5 %. */
(() => {
  "use strict";
  const root = document.documentElement;
  let scale = 1;
  try {
    const embedded = window.self !== window.top && new URLSearchParams(location.search).get("fenster") === "1";
    if (embedded) scale = Number(parent.UI_SCALE) || 1;
    else {
      const own = Number(localStorage.getItem("basalt-skala"));
      if (own >= 70 && own <= 300) scale = own / 100;
      else if (innerWidth >= 3400) scale = 2;
      else if (innerWidth >= 2400) scale = 1.25;
      else if (matchMedia("(pointer: coarse)").matches && innerWidth >= 700 && innerWidth <= 1500) scale = 0.875;   // iPad: kompakter
    }
  } catch { /* egal */ }
  window.UI_SCALE = scale;
  if (scale !== 1) root.style.fontSize = 16 * scale + "px";
})();
