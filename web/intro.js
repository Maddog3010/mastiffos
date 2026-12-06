"use strict";
// Start-Animation nach der Anmeldung: Das Maul des Mastiffs öffnet sich, die Kamera fährt ins Dunkle, das Dashboard blendet auf.
// Ebenen aus tools/intro_ebenen.py (Koordinaten im 1024er Logo). Kein Inline-Stil: nur el.style.x und Web Animations (CSP).
(function () {
  const E = {"kiefer": [445, 370, 129, 98], "innen": [421, 380, 177, 178], "mund": [509.5, 468.0], "tief": 72};
  const DAUER = 4400;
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
    const inner = el("img", cam, { src: "/intro/innen.png", alt: "" }); pos(inner, E.innen);
    const head = el("img", cam, { src: "/intro/kopf.png", alt: "" }); head.className = "introfull";
    const jawBox = el("div", cam); pos(jawBox, E.kiefer); jawBox.style.transformOrigin = "50% 0%";
    const jaw = el("img", jawBox, { src: "/intro/kiefer.png", alt: "" }); jaw.style.width = "100%"; jaw.style.height = "100%"; jaw.style.display = "block";
    const glow = el("div", layer); glow.className = "introglow";
    const dark = el("div", layer); dark.className = "introdark";
    const anims = [];
    const an = (n, frames, timing) => { const a = n.animate(frames, Object.assign({ fill: "both" }, timing)); anims.push(a); return a; };
    const drop = E.tief;

    an(layer, [{ opacity: 0 }, { opacity: 1, offset: 0.06 }, { opacity: 1, offset: 0.78 }, { opacity: 0 }], { duration: DAUER, easing: "linear" });
    an(stage, [{ transform: "scale(0.94)" }, { transform: "scale(1)" }], { duration: 900, easing: kurve(0.2, 0.7, 0.2, 1) });
    an(head, [{ transform: "scale(1)" }, { transform: "scale(1.02)", offset: 0.4 }, { transform: "scale(1)" }], { duration: 1400, delay: 500, easing: "ease-in-out" });
    // Maul auf (0,6 bis 1,5 s): Kiefer klappt nach unten, kurzes Nachfedern
    const jawPx = (drop / 1024) * S;
    an(jawBox, [{ transform: "translateY(0px) rotate(0deg)", offset: 0 }, { transform: "translateY(" + (jawPx * 1.12) + "px) rotate(4deg)", offset: 0.7 }, { transform: "translateY(" + jawPx + "px) rotate(0deg)", offset: 1 }],
       { duration: 900, delay: 600, easing: kurve(0.3, 0.0, 0.2, 1) });
    // Knurren: der ganze Kopf zittert, während das Maul aufgeht (0,7 bis 1,9 s)
    const sh = (S / 1024) * 2.4, fr = [];
    for (let i = 0; i < 24; i++) { const k = Math.sin(i * 2.3) * (1 - i / 26); fr.push({ transform: "translate(" + (k * sh).toFixed(2) + "px," + (Math.cos(i * 3.1) * sh * 0.7 * (1 - i / 26)).toFixed(2) + "px) rotate(" + (k * 0.5).toFixed(2) + "deg)" }); }
    fr.push({ transform: "translate(0,0) rotate(0deg)" });
    an(shake, fr, { duration: 1300, delay: 650, easing: "linear" });
    an(glow, [{ opacity: 0 }, { opacity: 1 }], { duration: 900, delay: 700, easing: "ease-out" });
    // Kamerafahrt (1,5 bis 3,3 s): in den Rachen, Ebenen blenden aus, Rest wird dunkel
    an(cam, [{ transform: "scale(1)" }, { transform: "scale(34)" }], { duration: 1800, delay: 1500, easing: kurve(0.65, 0, 0.9, 0.5) });
    an(head, [{ opacity: 1 }, { opacity: 0 }], { duration: 700, delay: 2200, easing: "ease-in" });
    an(jawBox, [{ opacity: 1 }, { opacity: 0 }], { duration: 600, delay: 2200, easing: "ease-in" });
    an(inner, [{ opacity: 1 }, { opacity: 1, offset: 0.5 }, { opacity: 0 }], { duration: 1400, delay: 2500, easing: "ease-in" });
    an(dark, [{ opacity: 0 }, { opacity: 1 }], { duration: 900, delay: 2300, easing: "ease-in" });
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
