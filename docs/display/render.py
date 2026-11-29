#!/usr/bin/env python3
"""Turn the display frames dumped by mujina's dump_frames test into PNGs.

  MINI3_DISPLAY_DUMP=/tmp/frames cargo test dump_frames -- --ignored
  python3 docs/display/render.py /tmp/frames docs/display
"""
import pathlib
import sys

from PIL import Image, ImageDraw

P = 16  # pixels per LED


def render(ppm, png):
    t = ppm.read_text().split()
    assert t[0] == "P3"
    w, h = int(t[1]), int(t[2])
    v = list(map(int, t[4:]))
    img = Image.new("RGB", (w * P + P, h * P + P), (14, 14, 16))
    d = ImageDraw.Draw(img)
    for y in range(h):
        for x in range(w):
            r, g, b = v[(y * w + x) * 3:(y * w + x) * 3 + 3]
            # unlit LEDs stay faintly visible, lit ones are brightened for the screen
            c = (34, 34, 38) if (r, g, b) == (0, 0, 0) else tuple(min(255, int(k * 1.15) + 20) for k in (r, g, b))
            x0, y0 = P // 2 + x * P + 2, P // 2 + y * P + 2
            d.ellipse([x0, y0, x0 + P - 4, y0 + P - 4], fill=c)
    img.save(png)


src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
for f in sorted(src.glob("*.ppm")):
    render(f, out / (f.stem + ".png"))
    print(out / (f.stem + ".png"))
