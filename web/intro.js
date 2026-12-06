"use strict";
// Start-Animation nach der Anmeldung: Das Maul des Mastiffs öffnet sich, die Kamera fährt in den Rachen, das Dashboard blendet langsam auf.
// Das Logo ist eine Vektorgrafik (/intro/logo.svg) mit eigenen Gruppen für Kiefer, Kopf und Rachen, also bleibt es beim Zoom gestochen scharf.
// Kein Inline-Stil im Markup: nur el.style.x und Web Animations (CSP).
(function () {
  const DAUER = 4800;
  const MUND = [512, 468];
  const SVGNS = "http://www.w3.org/2000/svg";
  let quelle = null;
  const laden = () => quelle || (quelle = fetch("/intro/logo.svg").then(r => { if (!r.ok) throw new Error("logo"); return r.text(); }));
  const el = (tag, parent) => { const n = document.createElement(tag); if (parent) parent.appendChild(n); return n; };
  const kurve = (...p) => "cubic-bezier(" + p.join(",") + ")";

  // opts.pausiert: nur für Vorschau (seek). Liefert { fertig, dauer, seek(ms), abbrechen() }.
  async function startIntro(opts) {
    opts = opts || {};
    const text = await laden();
    const svg = document.importNode(new DOMParser().parseFromString(text, "image/svg+xml").documentElement, true);
    const host = opts.host || document.body;
    const layer = el("div", host);
    layer.className = "introdeck"; layer.setAttribute("role", "presentation"); layer.setAttribute("aria-hidden", "true");
    const S = Math.min(innerWidth * 0.86, innerHeight * 0.86, 760);
    const stage = el("div", layer); stage.className = "introstage";
    stage.style.width = S + "px"; stage.style.height = S + "px";
    svg.setAttribute("width", "100%"); svg.setAttribute("height", "100%");
    svg.style.overflow = "visible"; svg.style.display = "block";
    stage.appendChild(svg);
    const glow = el("div", layer); glow.className = "introglow";
    const dark = el("div", layer); dark.className = "introdark";
    const grp = id => { const n = svg.querySelector("#" + id); n.style.transformBox = "view-box"; return n; };
    const kamera = grp("kamera"), kiefer = grp("kiefer"), kopf = grp("kopf");
    kamera.style.transformOrigin = MUND[0] + "px " + MUND[1] + "px";
    kiefer.style.transformOrigin = "512px 420px";
    kopf.style.transformOrigin = "512px 420px";
    const anims = [];
    const an = (n, frames, timing) => { const a = n.animate(frames, Object.assign({ fill: "both" }, timing)); anims.push(a); return a; };

    an(layer, [{ opacity: 0 }, { opacity: 1, offset: 0.025 }, { opacity: 1, offset: 0.7 }, { opacity: 0 }], { duration: DAUER, easing: "linear" });
    an(stage, [{ transform: "scale(0.93)" }, { transform: "scale(1)" }], { duration: 1000, easing: kurve(0.2, 0.7, 0.2, 1) });
    // Maul auf (0,5 bis 1,5 s): Kiefer fällt, federt kurz nach, Kopf hebt sich leicht
    an(kiefer, [
      { transform: "translateY(0px) scaleY(1)", easing: kurve(0.3, 0, 0.25, 1) },
      { transform: "translateY(112px) scaleY(1.05)", offset: 0.55, easing: kurve(0.4, 0, 0.3, 1) },
      { transform: "translateY(98px) scaleY(1.02)", offset: 0.8, easing: kurve(0.4, 0, 0.3, 1) },
      { transform: "translateY(104px) scaleY(1.03)" }], { duration: 1000, delay: 500 });
    an(kopf, [
      { transform: "translateY(0px) rotate(0deg)" },
      { transform: "translateY(-14px) rotate(-1.6deg)", offset: 0.6 },
      { transform: "translateY(-10px) rotate(-1deg)" }], { duration: 1000, delay: 500, easing: kurve(0.3, 0, 0.25, 1) });
    // Knurren: der ganze Kopf zittert (0,7 bis 1,9 s), klingt ab
    const sh = (S / 1024) * 2.6, fr = [];
    for (let i = 0; i < 28; i++) { const d = 1 - i / 30, k = Math.sin(i * 2.3) * d; fr.push({ transform: "translate(" + (k * sh).toFixed(2) + "px," + (Math.cos(i * 3.1) * sh * 0.7 * d).toFixed(2) + "px) rotate(" + (k * 0.45).toFixed(2) + "deg)" }); }
    fr.push({ transform: "translate(0,0) rotate(0deg)" });
    an(svg, fr, { duration: 1200, delay: 700, easing: "linear" });
    an(glow, [{ opacity: 0 }, { opacity: 1 }], { duration: 900, delay: 700, easing: "ease-out" });
    // Kamerafahrt (1,6 bis 3,6 s) in den Rachen
    an(kamera, [{ transform: "scale(1)" }, { transform: "scale(42)" }], { duration: 2000, delay: 1600, easing: kurve(0.6, 0, 0.85, 0.45) });
    an(dark, [{ opacity: 0 }, { opacity: 1 }], { duration: 900, delay: 2800, easing: "ease-in" });

    const fertig = new Promise(resolve => {
      const end = () => { layer.remove(); resolve(); };
      anims[0].onfinish = end;
      layer.addEventListener("introstop", end);
    });
    const ctl = { fertig, dauer: DAUER, layer,
      seek(ms) { anims.forEach(a => { a.pause(); a.currentTime = ms; }); },
      abbrechen() { anims.forEach(a => a.cancel()); layer.remove(); } };
    if (opts.pausiert) anims.forEach(a => a.pause());
    else {
      const skip = () => { removeEventListener("keydown", skip); layer.dispatchEvent(new Event("introstop")); anims.forEach(a => a.cancel()); };
      layer.addEventListener("pointerdown", skip); addEventListener("keydown", skip);
      fertig.then(() => removeEventListener("keydown", skip));
    }
    return ctl;
  }

  function erlaubt() {
    try { if (localStorage.getItem("basalt-intro") === "aus") return false; } catch { /* egal */ }
    return !(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  }
  laden().catch(() => { quelle = null; });
  window.MastiffIntro = { start: (o) => startIntro(o).catch(() => null), erlaubt, DAUER };
})();
