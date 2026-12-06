#!/usr/bin/env python3
"""Zerlegt web/logo.png für die Start-Animation in Ebenen: Kopf (ohne Kinn), Kiefer (Kinn) und Mundinneres.
Aufruf: python3 tools/intro_ebenen.py   (braucht Pillow, numpy, scipy). Koordinaten gelten im 1024er Logo."""
import json, os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage as ndi

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "intro")
DROP = 72            # so weit klappt der Kiefer nach unten (Logo-Pixel)
im = Image.open(os.path.join(ROOT, "web", "logo.png")).convert("RGBA")
a = np.array(im).astype(float)
lum = 0.3 * a[..., 0] + 0.59 * a[..., 1] + 0.11 * a[..., 2]
red = a[..., 0] - a[..., 1] > 40

# 1. Kinn = zusammenhängende helle graue Fläche unter der Schnauze
box = np.zeros(lum.shape, bool); box[392:470, 440:590] = True
lab, _ = ndi.label((lum > 38) & box & ~red)
chin = ndi.binary_fill_holes(lab == lab[430, 513])
ys, xs = np.where(chin); x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()

# 2. Loch im Kopf: Kinn und der Weg, den es nach unten nimmt; helle Wangen und rote Teile bleiben stehen
sweep = np.zeros_like(chin)
for dy in range(0, DROP + 1, 4):
    sweep |= np.roll(chin, dy, axis=0)
hole = ndi.binary_dilation(sweep, iterations=10)
hole &= ~((lum > 70) & ~chin)           # Wangen schützen
hole &= ~red                            # rote Kragenkante schützen
hole = ndi.binary_opening(hole, iterations=1)
soft = np.array(Image.fromarray((hole * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(2.5))).astype(float) / 255

head = a.copy(); head[..., 3] = head[..., 3] * (1 - soft)
Image.fromarray(head.astype("uint8")).save(os.path.join(OUT, "kopf.png"), optimize=True)

# 3. Kiefer: das Kinn mit weichem Rand, zugeschnitten
pad = 6
jaw = a.copy(); jaw_alpha = np.array(Image.fromarray((ndi.binary_dilation(chin, iterations=2) * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.2))).astype(float) / 255
jaw[..., 3] = jaw_alpha * 255
jx, jy = int(x0 - pad), int(y0 - pad - 26)
jw, jh = int(x1 - x0 + 2 * pad), int(y1 - y0 + 2 * pad + 26)
jimg = Image.fromarray(jaw.astype("uint8")).crop((jx, jy, jx + jw, jy + jh))
# untere Zähne wachsen aus dem Kinn nach oben
d = ImageDraw.Draw(jimg)
cx = (x0 + x1) / 2 - jx
for dx, h in ((-38, 27), (38, 27), (-16, 12), (16, 12)):
    bx = cx + dx; by = (y0 - jy) + 6
    d.polygon([(bx - 6, by), (bx + 6, by), (bx, by - h)], fill=(236, 236, 232, 255))
jimg.save(os.path.join(OUT, "kiefer.png"), optimize=True)

# 4. Mundinneres hinter dem Kopf: tiefes Dunkelrot, Zunge, obere Zähne
ix0, iy0, ix1, iy1 = x0 - 30, y0 - 22, x1 + 30, y1 + DROP + 24
iw, ih = ix1 - ix0, iy1 - iy0
yy, xx = np.mgrid[0:ih, 0:iw]
cxr, cyr = iw / 2, ih * 0.52
r = np.sqrt(((xx - cxr) / (iw * 0.5)) ** 2 + ((yy - cyr) / (ih * 0.55)) ** 2)
glow = np.clip(1 - r, 0, 1) ** 1.4
inner = np.zeros((ih, iw, 4), float)
inner[..., 0] = 14 + 120 * glow; inner[..., 1] = 2 + 6 * glow; inner[..., 2] = 4 + 10 * glow; inner[..., 3] = 255
iim = Image.fromarray(inner.astype("uint8"))
d = ImageDraw.Draw(iim)
d.ellipse((cxr - 52, ih * 0.58, cxr + 52, ih * 1.05), fill=(150, 20, 34, 255))                    # Zunge
d.line((cxr, ih * 0.66, cxr, ih * 0.95), fill=(96, 8, 20, 255), width=3)
for dx, h in ((-40, 38), (40, 38), (-22, 18), (22, 18), (0, 14)):                                           # obere Zähne
    bx = cxr + dx; by = 24
    d.polygon([(bx - 7, by), (bx + 7, by), (bx, by + h)], fill=(240, 240, 236, 255))
iim.save(os.path.join(OUT, "innen.png"), optimize=True)

json.dump({"kiefer": [jx, jy, jw, jh], "innen": [int(ix0), int(iy0), int(iw), int(ih)], "mund": [float((x0 + x1) / 2), float((y0 + y1) / 2 + DROP / 2)], "tief": DROP},
          open(os.path.join(OUT, "ebenen.json"), "w"))
print("fertig", {k: v for k, v in json.load(open(os.path.join(OUT, "ebenen.json"))).items()})
