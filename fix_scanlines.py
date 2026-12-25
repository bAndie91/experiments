#!/usr/bin/env python3
"""Repair horizontal and vertical ADF scanner lines in colour scans of text.

A defective line rarely kills all three colour channels, so each damaged row is
rebuilt from its least damaged channel, matched to the brightness of the clean
rows above and below. Columns are handled the same way, on the transposed
image. Everything else stays as it is.

usage: fix_scanlines.py scan.jpg [scan2.jpg ...]   -> scan-fixed.png ...


Alternative
---

magick deadpixel.jpg -channel B -separate +channel \
    \( +clone -morphology Dilate Rectangle:201x1 \) \
    -compose DivideDst -composite -level 10%,88% fixed.png
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import binary_dilation, find_objects, label, median_filter

Image.MAX_IMAGE_PIXELS = None

THRESHOLD = 4    # paper colour cast that marks a row as damaged
PAD = 2          # extra rows around a line, for JPEG bleeding
MAX_WIDTH = 40   # anything thicker is page content, not a sensor line
EDGE = 40        # scanner shadow at the page edges is left alone


def bad_bands(rgb):
    paper = np.percentile(rgb, 80, axis=1)  # per row and channel
    # Sensor lines tint the paper; printed black rules don't, so they are kept.
    cast = np.ptp(paper, axis=1)
    bad = cast - median_filter(cast, size=61) > THRESHOLD
    bad = binary_dilation(bad, iterations=PAD)
    return [(s.start, s.stop) for (s,) in find_objects(label(bad)[0])
            if s.start >= EDGE and s.stop <= len(rgb) - EDGE and s.stop - s.start <= MAX_WIDTH]


def repair(rgb):
    gray = rgb.mean(axis=2)
    fixed = rgb.copy()
    bands = bad_bands(rgb)
    for y0, y1 in bands:
        above, below = gray[y0 - 1], gray[y1]
        stable = np.abs(above - below) < 24  # same content above and below
        for y in range(y0, y1):
            t = (y - y0 + 1) / (y1 - y0 + 1)
            expect = (1 - t) * above + t * below
            v = rgb[y, :, np.argmax(np.percentile(rgb[y], 80, axis=0))].astype(float)
            paper = stable & (expect > 220)
            ink = stable & (expect < 110)
            if paper.sum() < 50:
                continue
            hi, hi_ref = np.median(v[paper]), np.median(expect[paper])
            lo, lo_ref = 0, 0
            if ink.sum() > 50:
                lo, lo_ref = np.median(v[ink]), np.median(expect[ink])
            out = (v - lo) * (hi_ref - lo_ref) / max(hi - lo, 1) + lo_ref
            fixed[y] = np.clip(out, 0, 255)[:, None]
    return fixed, bands


for name in sys.argv[1:]:
    src = Path(name)
    with Image.open(src) as im:
        dpi = im.info.get("dpi")
        fixed, rows = repair(np.asarray(im.convert("RGB")))
    fixed, columns = repair(fixed.transpose(1, 0, 2))
    fixed = fixed.transpose(1, 0, 2)
    dst = src.with_name(src.stem + "-fixed.png")
    Image.fromarray(fixed).save(dst, **({"dpi": dpi} if dpi else {}))
    print(f"{dst}: repaired rows {rows}, columns {columns}")
