"use strict";
// Start-Animation nach der Anmeldung: Das Maul des Mastiffs öffnet sich, die Kamera fährt ins Dunkle, das Dashboard blendet auf.
// Ebenen aus tools/intro_ebenen.py (Koordinaten im 1024er Logo). Kein Inline-Stil: nur el.style.x und Web Animations (CSP).
(function () {
  const E = {"kiefer": [445, 370, 129, 98], "innen": [421, 380, 177, 178], "mund": [509.5, 468.0], "tief": 72};
  const DAUER = 4800;
  const el = (tag, parent, props) => { const n = document.createElement(tag); Object.assign(n, props || {}); if (parent) parent.appendChild(n); return n; };
  const pos = (n, [x, y, w, h]) => { n.style.position = "absolute"; n.style.left = (x / 10.24) + "%"; n.style.top = (y / 10.24) + "%"; n.style.width = (w / 10.24) + "%"; n.style.height = (h / 10.24) + "%"; };
  const kurve = (...p) => "cubic-bezier(" + p.join(",") + ")";

  // paused: nur für Vorschau (seek). Gibt { fertig: Promise, seek(ms), abbrechen(), dauer } zurück.
  function startIntro(opts) {
    opts = opts || {};
    const host = opts.host || document.body;
    const layer = el("div", host);
    layer.className = "introdeck"; layer.setAttribute("role", "presentation"); layer.setAttribute("aria-hidden", "true");
    const S = Math.min(innerWidth * 0.8, innerHeight * 0.8, 720);
    const stage = el("div", layer); stage.className = "introstage";
    stage.style.width = S + "px"; stage.style.height = S + "px";
    const shake = el("div", stage); shake.className = "introcam";
    const cam = el("div", shake); cam.className = "introcam";
    const origin = (E.mund[0] / 10.24) + "% " + (E.mund[1] / 10.24) + "%";
    cam.style.transformOrigin = origin;
    // Rachen als Verlauf (bleibt beim Zoom weich, keine Pixel), davor das Innenleben als Bild
    const rachen = el("div", cam); rachen.className = "introrachen"; pos(rachen, [E.mund[0] - 150, E.mund[1] - 150, 300, 300]);
    const inner = el("img", cam, { src: "/intro/innen.png", alt: "" }); pos(inner, E.innen);
    const head = el("img", cam, { src: "/intro/kopf.png", alt: "" }); head.className = "introfull";
    const jawBox = el("div", cam); pos(jawBox, E.kiefer); jawBox.style.transformOrigin = "50% 0%";
    const jaw = el("img", jawBox, { src: "/intro/kiefer.png", alt: "" }); jaw.style.width = "100%"; jaw.style.height = "100%"; jaw.style.display = "block";
    const glow = el("div", layer); glow.className = "introglow";
    const dark = el("div", layer); dark.className = "introdark";
    const anims = [];
    const an = (n, frames, timing) => { const a = n.animate(frames, Object.assign({ fill: "both" }, timing)); anims.push(a); return a; };
    const drop = E.tief;

    an(layer, [{ opacity: 0 }, { opacity: 1, offset: 0.06 }, { opacity: 1, offset: 0.7 }, { opacity: 0 }], { duration: DAUER, easing: "linear" });
    an(stage, [{ transform: "scale(0.94)" }, { transform: "scale(1)" }], { duration: 900, easing: kurve(0.2, 0.7, 0.2, 1) });
    // Maul auf (0,5 bis 1,7 s): Kiefer klappt weich nach unten (Drehung um das Gelenk plus Absenken), sanftes Nachschwingen ohne Ruck
    const jawPx = (drop / 1024) * S;
    jawBox.style.transformOrigin = "50% 10%";
    an(jawBox, [{ transform: "translateY(0px) rotate(0deg)" }, { transform: "translateY(" + jawPx + "px) rotate(0deg)" }], { duration: 1200, delay: 500, easing: kurve(0.35, 0, 0.2, 1.12) });
    an(head, [{ transform: "translateY(0px) rotate(0deg)" }, { transform: "translateY(" + (-S * 0.008) + "px) rotate(-0.8deg)" }], { duration: 1200, delay: 500, easing: kurve(0.35, 0, 0.2, 1.05) });
    // Knurren: der ganze Kopf zittert, während das Maul aufgeht (0,7 bis 1,9 s)
    const sh = (S / 1024) * 2.4, fr = [];
    for (let i = 0; i < 24; i++) { const k = Math.sin(i * 2.3) * (1 - i / 26); fr.push({ transform: "translate(" + (k * sh).toFixed(2) + "px," + (Math.cos(i * 3.1) * sh * 0.7 * (1 - i / 26)).toFixed(2) + "px) rotate(" + (k * 0.5).toFixed(2) + "deg)" }); }
    fr.push({ transform: "translate(0,0) rotate(0deg)" });
    an(shake, fr, { duration: 1300, delay: 650, easing: "linear" });
    an(glow, [{ opacity: 0 }, { opacity: 1 }], { duration: 900, delay: 700, easing: "ease-out" });
    // Kamerafahrt (1,6 bis 3,6 s) in den Rachen; Bildebenen blenden früh aus, der Verlauf übernimmt
    an(cam, [{ transform: "scale(1)" }, { transform: "scale(40)" }], { duration: 2000, delay: 1600, easing: kurve(0.55, 0, 0.8, 0.5) });
    an(head, [{ opacity: 1 }, { opacity: 0 }], { duration: 500, delay: 2300, easing: "ease-in" });
    an(jawBox, [{ opacity: 1 }, { opacity: 0 }], { duration: 400, delay: 2300, easing: "ease-in" });
    an(inner, [{ opacity: 1 }, { opacity: 0 }], { duration: 500, delay: 2450, easing: "ease-in" });
    an(dark, [{ opacity: 0 }, { opacity: 1 }], { duration: 900, delay: 2900, easing: "ease-in" });
    const fertig = new Promise(resolve => {
      const last = anims[0];
      const end = () => { layer.remove(); resolve(); };
      last.onfinish = end;
      layer.addEventListener("introstop", end);
    });
    const ctl = { fertig, dauer: DAUER, layer,
      seek(ms) { anims.forEach(a => { a.pause(); a.currentTime = ms; }); },
      abbrechen() { anims.forEach(a => a.cancel()); layer.remove(); } };
    if (opts.pausiert) anims.forEach(a => a.pause());
    else {
      const skip = () => { removeEventListener("keydown", skip); layer.removeEventListener("pointerdown", skip); layer.dispatchEvent(new Event("introstop")); anims.forEach(a => a.cancel()); };
      layer.addEventListener("pointerdown", skip); addEventListener("keydown", skip);
      fertig.then(() => removeEventListener("keydown", skip));
    }
    return ctl;
  }

  function erlaubt() {
    try { if (localStorage.getItem("basalt-intro") === "aus") return false; } catch { /* egal */ }
    return !(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  }
  window.MastiffIntro = { start: startIntro, erlaubt, DAUER };
})();
