#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Review a built package at native resolution: package.bin emulator-screenshot-dir output-dir."""
import argparse
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_fit3_helmet import DEVICE_DIR, FRAMES, HELMETS, PORTRAITS, name

sys.path.insert(0, str(Path(os.environ.get("FIT3_TOOLKIT", "~/src/fit3-toolkit")).expanduser() / "src/firmware"))
import fwd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("package", "screens", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    package = fwd.Package.load(args.package)
    args.output.mkdir(parents=True, exist_ok=True)
    grids = [Image.new("RGB", (768, 804)) for _ in range(FRAMES)]
    seam = (14, 15, 0, 1, 2)
    sheet = Image.new("RGB", (126 * len(seam), 121 * len(HELMETS)), (9, 12, 16))
    labels = ImageDraw.Draw(sheet)
    for t, (x, y, w, h) in enumerate(PORTRAITS):
        with Image.open(args.screens / f"layout-{t}.png") as screen:
            background = screen.convert("RGB")
        if background.size != (256, 402):
            raise ValueError("Expected native 256 x 402 emulator capture")
        frames = []
        for i in range(FRAMES):
            raw = package.raw(DEVICE_DIR + name(t, i))
            if int.from_bytes(raw[:4], "little") != (4 | w << 10 | h << 21):
                raise ValueError(f"Unexpected frame header for {name(t, i)}")
            px = np.frombuffer(raw, "<u2", offset=4).reshape(h, w)
            rgb = np.stack(((px >> 11) * 255 // 31, ((px >> 5) & 63) * 255 // 63,
                            (px & 31) * 255 // 31), axis=-1).astype("uint8")
            frames.append(rgb)
            panel = Image.fromarray(rgb)
            bg = background.copy()
            bg.paste(panel, (x, y))
            grids[i].paste(bg, ((t % 3) * 256, (t // 3) * 402))
            if i in seam:
                column = seam.index(i) * 126
                sheet.paste(panel, (column + (126 - w) // 2, t * 121 + 14))
                labels.text((column + 4, t * 121), f"{HELMETS[t]} {i:02}", fill="white")
        if len({frame.tobytes() for frame in frames}) != FRAMES:
            raise ValueError(f"Repeated frame in {HELMETS[t]}")
        changes = [np.abs(frame.astype(int) - frames[i - 1]).mean() for i, frame in enumerate(frames)]
        print(f"{HELMETS[t]}: mean RGB change at loop {changes[0]:.2f}, max elsewhere {max(changes[1:]):.2f}")
    sheet.save(args.output / "helmet-loop-review.png")
    # GIF durations are centiseconds. Alternate 12 and 13 to keep the full 2 s period.
    grids[0].save(args.output / "helmet-stable-six.gif", save_all=True, append_images=grids[1:],
                  duration=[120, 130] * 8, loop=0, disposal=1)


if __name__ == "__main__":
    main()
