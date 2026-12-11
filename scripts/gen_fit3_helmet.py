#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Render the six approved helmet portraits into rotating RGB565 watch sprites (the v0.7.0 design: every colour of the atlas kept).

Usage: python3 -I scripts/gen_fit3_helmet.py <output-directory>
"""
import hashlib
import os
import struct
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

W_, H_ = 64, 74
FRAMES = 16
HELMETS = ["ASSAULT", "VANGUARD", "HEAVY", "GREY KNIGHT", "STEEL CHAOS", "SKULL"]
DEVICE_DIR = "/nand/system/image/"


def name(theme, i): return "dw_h%d%02d.bin" % (theme, i)


def encode(img):
    """an RGBA sprite -> an LVGL image file on black (cf 4, RGB565 little endian). An 8-bit palette (v0.8.0) lost colours of the portraits."""
    a = np.asarray(img.convert("RGBA"), np.float32); rgb = a[..., :3] * (a[..., 3:4] / 255.0)
    px = (rgb[..., 0].astype(np.uint16) >> 3) << 11 | (rgb[..., 1].astype(np.uint16) >> 2) << 5 | (rgb[..., 2].astype(np.uint16) >> 3)
    return struct.pack("<I", 4 | img.width << 10 | img.height << 21) + px.astype("<u2").tobytes()



def indexed(img):
    """the header plates in LVGL's 8-bit indexed format (cf 10, BGRA palette): at most 7 levels off RGB565, half the size"""
    q = img.convert("RGB").quantize(colors=256, dither=Image.Dither.NONE)
    pal = bytes(q.getpalette()).ljust(768, b"\0")
    bgra = b"".join(bytes((b, g, r, 255)) for r, g, b in zip(pal[::3], pal[1::3], pal[2::3]))
    return struct.pack("<I", 10 | img.width << 10 | img.height << 21) + bgra + q.tobytes()


ATLAS = Path(__file__).resolve().parents[1] / "fit3/concepts/helmet-spin-atlas.png"


@lru_cache(maxsize=1)
def artwork():
    with Image.open(ATLAS) as image:
        expected = (W_ * FRAMES, H_ * len(HELMETS))
        if image.size != expected:
            raise ValueError(f"Helmet atlas size {image.size}, expected {expected}")
        return image.convert("RGB")


def sprite(theme, i):
    x, y = i * W_, theme * H_
    return artwork().crop((x, y, x + W_, y + H_))


PLATES = ATLAS.parent / "watchfaces/header-plates.png"
# x, y, bounding width/height and the resting view from the approved layouts.
PORTRAITS = ((49,54,159,126,1), (90,57,150,133,2), (52,142,152,126,0),
             (69,56,118,120,1), (62,147,130,125,2), (58,54,140,135,0))


def generate(cache=None):
    """Build the six static headers and their animated, background-matched portraits."""
    digest = hashlib.sha256(Path(__file__).read_bytes())
    digest.update(ATLAS.read_bytes())
    digest.update(PLATES.read_bytes())
    directory = Path(cache) / ("helmet-"+digest.hexdigest()[:16]) if cache else None
    if directory:
        directory.mkdir(parents=True, exist_ok=True)
    frames = {}
    with Image.open(PLATES) as image:
        plates = image.convert("RGB")
    for theme, (x, y, w, h, rest) in enumerate(PORTRAITS):
        header = plates.crop((0, theme*283, 256, (theme+1)*283))
        frames[f"dw_p{theme}00.bin"] = indexed(header)
        rest_box = sprite(theme, rest).convert("L").point(lambda v: 255 if v > 9 else 0).getbbox()
        scale = min(w/(rest_box[2]-rest_box[0]), h/(rest_box[3]-rest_box[1]))
        # Keep the pivot and scale fixed through all 16 angles.
        size = (round(W_*scale), round(H_*scale))
        pos = (round((w-(rest_box[0]+rest_box[2])*scale)/2),
               round((h-(rest_box[1]+rest_box[3])*scale)/2))
        for i in range(FRAMES):
            filename = name(theme, i)
            path = directory / filename if directory else None
            if path and path.exists() and path.stat().st_size == 4+2*w*h:
                frames[filename] = path.read_bytes()
            else:
                portrait = sprite(theme, (i+rest) % FRAMES).resize(size, Image.Resampling.NEAREST)
                panel = header.crop((x, y, x+w, y+h))
                panel.paste(portrait, pos, portrait.convert("L").point(lambda v: 255 if v > 9 else 0))
                data = encode(panel)
                frames[filename] = data
                if path:
                    temp = path.with_suffix(".%d.tmp" % os.getpid())
                    temp.write_bytes(data)
                    temp.replace(path)
    return frames


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    output = Path(sys.argv[1])
    output.mkdir(parents=True, exist_ok=True)
    for filename, data in generate().items():
        (output / filename).write_bytes(data)
