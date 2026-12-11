#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""gen_fit3_fx.py: the full-screen CRT animations of the Fit3 firmware mode, as LVGL 8 image files for /nand/system/image/ (scripts/build_fit3_fw.py puts them in the package).

    python3 -I scripts/gen_fit3_fx.py <outdir>          # writes the frames and prints their sizes (needs Pillow and numpy)

Two animations, each in the colour of the six helmet styles of fit3/fw/face.c (Assault, Vanguard, Heavy, Grey Knight, Steel Chaos, Skull):
  dw_b<theme><nn>.bin  boot (FX_BOOT frames): the tube warms up (a dot, a line), static fills the screen, a cog emblem and DEATH WATCH come through, the picture settles
  dw_n<theme><nn>.bin  incoming transmission (FX_NOTE frames): a burst of static with tearing and ++ VOX INCOMING ++, played when a notification arrives
Frames use a 256 x 402 LVGL header and RGB565 or an 8-bit indexed palette: the firmware's LVGL draws such a file pixel for pixel
(checked in the fit3-toolkit emulator, scripts/emu_fit3_face.py). Everything is drawn here from geometry, noise and the Galmuri font (SIL OFL 1.1): no outside artwork.
The output is deterministic (fixed seeds), so a package can be rebuilt byte for byte."""
import os, struct, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TTF = os.path.join(ROOT, "app", "src", "main", "res", "font", "galmuri11_bold.ttf")
W, H = 256, 402
FX_BOOT, FX_NOTE = 8, 4                                        # frames per helmet; fit3/fw/face.c plays them at FX_BOOT_MS / FX_NOTE_MS
THEMES = ((0x82, 0xAE, 0xF4), (0xF2, 0x80, 0x74), (0x88, 0xC8, 0x7A), (0xF2, 0xD2, 0x5C), (0xE4, 0xDC, 0xC8), (0xC4, 0xC8, 0xD0))   # helmet FG of fit3/fw/face.c
GAIN = 0.82                                                    # the whole picture a step below full white: bright, not glaring
DEVICE_DIR = "/nand/system/image/"


def name(kind, theme, i):
    if kind == "b" and i < 2:
        theme = 0  # The white dot and horizontal line are identical for all helmets.
    return "dw_%s%d%02d.bin" % (kind, theme, i)


def encode(rgb):
    """an H x W x 3 uint8 array -> an LVGL image file (cf 4, RGB565 little endian)"""
    import numpy as np
    a = rgb.astype(np.uint16)
    px = (a[..., 0] >> 3) << 11 | (a[..., 1] >> 2) << 5 | (a[..., 2] >> 3)
    return struct.pack("<I", 4 | W << 10 | H << 21) + px.astype("<u2").tobytes()


def decode(blob):
    """an image file -> H x W x 3 uint8 (what the screen shows, for the tests)"""
    import numpy as np
    hdr = struct.unpack_from("<I", blob)[0]; assert hdr & 31 == 4 and (hdr >> 10) & 2047 == W and (hdr >> 21) & 2047 == H
    px = np.frombuffer(blob, "<u2", offset=4).reshape(H, W).astype(np.uint16)
    return np.stack([(px >> 11) << 3, ((px >> 5) & 63) << 2, (px & 31) << 3], -1).astype(np.uint8)


def emblem(color, scale=1.0):
    """the cog emblem and the title on black (an H x W x 3 float array 0..1, and its mask)"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    import math
    im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im); cx, cy = W // 2, 150
    r_out, r_in, teeth = 62 * scale, 50 * scale, 12
    pts = []
    for k in range(teeth * 2):
        a0 = math.pi * 2 * k / (teeth * 2); r = r_out if k % 2 == 0 else r_in
        for da in (-0.11, 0.11):
            pts.append((cx + r * math.cos(a0 + da), cy + r * math.sin(a0 + da)))
    d.polygon(pts, fill=255)
    d.ellipse((cx - 38 * scale, cy - 38 * scale, cx + 38 * scale, cy + 38 * scale), fill=0)
    d.ellipse((cx - 30 * scale, cy - 30 * scale, cx + 30 * scale, cy + 30 * scale), fill=255)
    d.ellipse((cx - 22 * scale, cy - 22 * scale, cx + 22 * scale, cy + 22 * scale), fill=0)
    # an hourglass in the middle: the watch
    d.polygon([(cx - 13, cy - 16), (cx + 13, cy - 16), (cx, cy), (cx + 13, cy + 16), (cx - 13, cy + 16), (cx, cy)], fill=255)
    f = ImageFont.truetype(TTF, 24)
    for text, y in (("DEATH WATCH", 236), ("VOX TERMINAL", 272)):
        w = d.textlength(text, font=f); d.text(((W - w) / 2, y), text, font=f, fill=255)
    small = ImageFont.truetype(TTF, 12)
    w = d.textlength("++ COGITATOR R390 ++", font=small); d.text(((W - w) / 2, 318), "++ COGITATOR R390 ++", font=small, fill=160)
    m = np.asarray(im, np.float32)[..., None] / 255.0
    return m * np.array(color, np.float32)[None, None, :] / 255.0, m


def scanlines(img, depth=0.45):
    import numpy as np
    k = np.ones((H, 1, 1), np.float32); k[1::2] = 1 - depth
    return img * k


def static(rng, color, density):
    """CRT static tinted by the faction colour: each channel noisy on its own, so it does not compress away"""
    import numpy as np
    base = rng.random((H, W, 1), dtype=np.float32) ** 1.6
    chan = rng.random((H, W, 3), dtype=np.float32)
    tint = 0.35 + 0.65 * np.array(color, np.float32) / 255.0
    return np.clip((0.7 * base + 0.3 * chan) * tint[None, None, :] * density, 0, 1)


def tear(img, rng, bands):
    """shift a few horizontal bands sideways, as a losing sync does"""
    import numpy as np
    out = img.copy()
    for _ in range(bands):
        y = int(rng.integers(0, H - 8)); h = int(rng.integers(3, 18)); dx = int(rng.integers(-40, 40))
        out[y:y + h] = np.roll(img[y:y + h], dx, axis=1)
    return out


def boot(theme):
    import numpy as np
    rng = np.random.default_rng(1000 + theme); color = THEMES[theme]
    emb, mask = emblem(color); frames = []
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); cx, cy = W / 2, H / 2
    for i in range(FX_BOOT):
        if i == 0:                                              # warm-up: a dot
            g = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / 30.0)[..., None]; img = g * np.array([1, 1, 1], np.float32)
        elif i in (1, 2):                                       # a line, then a band of static
            hh = 1.5 if i == 1 else 26.0
            g = np.exp(-((yy - cy) ** 2) / (2 * hh * hh))[..., None]
            img = g * (0.6 + 0.4 * static(rng, color, 1.0)) if i == 2 else g * np.array([1, 1, 1], np.float32)
        else:
            t = (i - 3) / (FX_BOOT - 4)                         # 0 .. 1
            density = 1.0 if t < 0.55 else max(0.0, 1.0 - (t - 0.55) / 0.45) * 1.0
            noise = static(rng, color, density)
            band = np.exp(-((yy - (H * ((i * 0.37) % 1.0))) ** 2) / 900.0)[..., None] * 0.5 * density
            show = 0.0 if t < 0.3 else min(1.0, (t - 0.3) / 0.4)
            img = noise + band + emb * show * (1.0 - 0.5 * density)
            img = tear(img, rng, int(6 * density))
            if i == FX_BOOT - 1: img = emb * 0.55             # the last frame: the emblem dims before the terminal
        frames.append(encode(np.clip(scanlines(img) * GAIN * 255, 0, 255).astype(np.uint8)))
    return frames


def notice(theme):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    rng = np.random.default_rng(2000 + theme); color = THEMES[theme]
    im = Image.new("L", (W, H), 0); d = ImageDraw.Draw(im); f = ImageFont.truetype(TTF, 24)
    for text, y in (("++ VOX ++", 168), ("INCOMING", 204)):
        w = d.textlength(text, font=f); d.text(((W - w) / 2, y), text, font=f, fill=255)
    d.rectangle((24, 156, W - 25, 240), outline=255, width=2)
    label = np.asarray(im, np.float32)[..., None] / 255.0 * np.array(color, np.float32) / 255.0
    frames = []
    for i in range(FX_NOTE):
        t = i / (FX_NOTE - 1)
        density = 1.0 - 0.75 * t
        img = static(rng, color, density) * 0.85
        box = (slice(150, 248), slice(18, W - 18)); img[box] *= 0.25
        img = img + label * (0.4 + 0.6 * min(1.0, t * 2))
        img = tear(img, rng, int(10 * density))
        frames.append(encode(np.clip(scanlines(img) * GAIN * 255, 0, 255).astype(np.uint8)))
    return frames


def indexed_image(img):
    """the frames with few colours (the dot, the line, the dimmed emblem) in LVGL's 8-bit indexed format (cf 10, BGRA palette): the same picture, a quarter of the size"""
    from PIL import Image
    indexed = img.convert("RGB").quantize(colors=256, dither=Image.Dither.NONE)
    palette = bytes(indexed.getpalette()).ljust(768, b"\0")
    bgra = b"".join(bytes((b, g, r, 255)) for r, g, b in zip(palette[::3], palette[1::3], palette[2::3]))
    return struct.pack("<I", 10 | img.width << 10 | img.height << 21) + bgra + indexed.tobytes()


FULL = {("b", 3), ("b", 4), ("b", 5), ("b", 6), ("n", 0), ("n", 1)}   # the static-noise frames: a palette would band them


def generate():
    """{file name: bytes} of every frame. The noisy frames (FULL) stay RGB565, the rest go 8-bit indexed:
    with the RGB565 helmets of v0.7.0 that keeps the resources under stock and the package over f3_flash's 10 MiB."""
    from PIL import Image
    out = {}
    for theme in range(len(THEMES)):
        for kind, frames in (("b", boot(theme)), ("n", notice(theme))):
            for i, b in enumerate(frames):
                out[name(kind, theme, i)] = b if (kind, i) in FULL else indexed_image(Image.fromarray(decode(b)))
    return out


def main(argv):
    if not argv: print(__doc__); return 2
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import zlib
    os.makedirs(argv[0], exist_ok=True); total = packed = 0
    for n, b in sorted(generate().items()):
        open(os.path.join(argv[0], n), "wb").write(b); total += len(b); packed += len(zlib.compress(b, 9))
    print("%d frames, %d bytes on the watch, about %d bytes compressed in a package" % (3 * (FX_BOOT + FX_NOTE), total, packed))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
