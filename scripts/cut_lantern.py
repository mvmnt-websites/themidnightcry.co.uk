#!/usr/bin/env python3
"""Cut the lantern out of art/lantern-source.jpg, whose 'transparent' checkerboard is baked into the picture.

Needs Pillow, numpy and scipy. Run once; the build only uses the images this writes into static/.
"""
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
rgb = np.asarray(Image.open(ROOT / "art" / "lantern-source.jpg").convert("RGB")).astype(int)
high, low = rgb.max(axis=2), rgb.min(axis=2)

# The checkerboard is pale and nearly colourless; the lantern is dark metal or strongly orange.
pale = (low > 120) & (high > 165)
labels, count = ndimage.label(pale)
index = np.arange(1, count + 1)
tint = ndimage.mean(high - low, labels, index)
glare = ndimage.mean(low, labels, index)
size = ndimage.sum(pale, labels, index)
edge = np.zeros(count + 1, bool)
for strip in (labels[0], labels[-1], labels[:, 0], labels[:, -1]):
    edge[np.unique(strip)] = True
# Background = pale areas that reach the picture's edge, plus the enclosed gaps in the frame. Those gaps are
# either plain grey or checkerboard dimmed by the glow; the flame is pale too, but far brighter, so it stays.
is_bg = np.zeros(count + 1, bool)
is_bg[1:] = edge[1:] | ((size > 400) & ((tint < 10) | (glare < 195)))
background = is_bg[labels]

solid = ~background
solid = ndimage.binary_opening(solid, iterations=2)
blobs, n = ndimage.label(solid)
solid = blobs == (1 + np.argmax(ndimage.sum(solid, blobs, np.arange(1, n + 1))))  # keep only the lantern
solid = ndimage.binary_erosion(solid, iterations=2)  # trim the pale fringe
alpha = ndimage.gaussian_filter(solid.astype(float), 1.4)

rows, cols = np.where(solid)
box = (cols.min() - 8, rows.min() - 8, cols.max() + 8, rows.max() + 8)
cut = Image.fromarray(np.dstack([rgb, alpha * 255]).astype(np.uint8), "RGBA").crop(box)
for name, height in (("lantern.webp", 900), ("lantern-small.webp", 112)):
    out = cut.resize((round(cut.width * height / cut.height), height), Image.LANCZOS)
    out.save(ROOT / "static" / name, quality=88, method=6)
    print(name, out.size, (ROOT / "static" / name).stat().st_size // 1024, "KB")
