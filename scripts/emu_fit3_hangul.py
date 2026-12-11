#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""emu_fit3_hangul.py: runs the firmware-mode watch face of a package built from your stock R390XXU0AZA3 in the fit3-toolkit emulator (the firmware's own LVGL) and checks
  - the boot animation: its frames are read from /nand/system/image in order, the screen shows a frame pixel for pixel, and the animation ends
  - a Hangul notification: the incoming-transmission animation plays, the log rows hold the UTF-8 text wrapped between words, and each Hangul character of the first
    notification line is found on screen pixel for pixel (the Galmuri glyph of fit3/fw/hangul_font.h at twice its size)
Writes pictures of the screen (boot, transmission, the log).

    FIT3_TOOLKIT=~/src/fit3-toolkit ~/src/fit3-toolkit/local/venv/bin/python -I scripts/emu_fit3_hangul.py stock-aza3.bin [outdir]     # make fit3-fw-emu STOCK=...

Needs the toolkit's emulator venv (unicorn, Pillow: see its src/emu/README.md), arm-none-eabi-gcc and Arial (any TTF in $DW_EMU_TTF). The watch's own Roboto files are not
needed: the Roboto slots get a font made from that TTF, so the Latin letters look different from the watch; the Hangul glyphs are ours either way.
Not modelled: the real display, touch, timing and the window manager (the watch face window is created and shown directly)."""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TK = os.path.expanduser(os.environ.get("FIT3_TOOLKIT") or "~/src/fit3-toolkit")
for d in ("src/emu", "src/assets", "src/firmware"): sys.path.insert(0, os.path.join(TK, d))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
TTF = os.environ.get("DW_EMU_TTF") or "/System/Library/Fonts/Supplemental/Arial.ttf"
BASE = 0x20300000                                                  # the stand-in Roboto font, linked into emulator RAM
WF_CREATE = 0x2c1dc250                                             # window 0x02 create (patched: b.w to home_create)
TIMER_HANDLER, INVALIDATE = 0x2c28a46c, 0x2c2782a8
ACC0 = 0xf945                                                      # THEME_ACC[0]: the colour of a notification line
TITLE, TEXT = "엄마", "밥 먹었니? 똠얌꿍 뷁 ㅋㅋ ok"                   # 똠 and 뷁 are not in KS X 1001: only a font with all 11,172 syllables has them
FIRST_LINE = "엄마: 밥 먹었니?"                                       # what fit3/vox.c puts on the first line (19 columns, Hangul 2; 똠얌꿍 goes whole to the next)


def sh(*a): return subprocess.run(a, check=True, capture_output=True, text=True).stdout


def stand_in_font(work):
    import mkfont
    f = mkfont.build(TTF, 20, polish=False)
    open(os.path.join(work, "f20.h"), "w").write(mkfont.emit(f, "F20"))
    open(os.path.join(work, "f.c"), "w").write('#include "ui.h"\n#include "f20.h"\n__attribute__((section(".text.entry"), used)) const void *const KEEP_FONT = &FONT_F20;\n')
    open(os.path.join(work, "f.ld"), "w").write("MEMORY { R (rwx) : ORIGIN = 0x%x, LENGTH = 0x40000 }\nSECTIONS { .text : { KEEP(*(.text.entry)) *(.text .text.*) *(.rodata .rodata.*) . = ALIGN(4); } > R "
                                                "/DISCARD/ : { *(.ARM.exidx*) *(.comment) *(.ARM.attributes) } }\n" % BASE)
    o, elf, bin_ = (os.path.join(work, n) for n in ("f.o", "f.elf", "f.bin"))
    sh("arm-none-eabi-gcc", "-mcpu=cortex-m4", "-mthumb", "-mfloat-abi=soft", "-Os", "-ffreestanding", "-fno-builtin", "-fno-pic", "-fdata-sections", "-ffunction-sections",
       "-I" + os.path.join(TK, "src/watch"), "-I" + work, "-c", os.path.join(work, "f.c"), "-o", o)
    sh("arm-none-eabi-ld", "--gc-sections", "-T", os.path.join(work, "f.ld"), "-o", elf, o); sh("arm-none-eabi-objcopy", "-O", "binary", elf, bin_)
    nm = {l.split()[2]: int(l.split()[0], 16) for l in sh("arm-none-eabi-nm", elf).splitlines() if len(l.split()) == 3}
    return open(bin_, "rb").read(), [v for k, v in nm.items() if k.endswith("FONT_F20")][0]


def glyph_mask(cp):
    """the 24 x 22 dots fit3/vox.c draws for a Hangul code point"""
    import gen_fit3_hangul as g
    rows = g.decode(TABLES, cp)
    return [[(rows[y // 2] >> (11 - x // 2)) & 1 for x in range(24)] for y in range(22)]


def find(fb, mask, W=256, y0=120, y1=270):
    """(x, y) where the screen shows exactly `mask` in the notification colour (and nothing of that colour around it in the box), or None"""
    px = lambda x, y: fb[(y * W + x) * 2] | fb[(y * W + x) * 2 + 1] << 8
    on = [(x, y) for y in range(22) for x in range(24) if mask[y][x]]
    x0, y0_ = on[0]
    for y in range(y0, y1 - 22):
        for x in range(0, W - 24):
            if px(x + x0, y + y0_) != ACC0: continue
            if all((px(x + i, y + j) == ACC0) == bool(mask[j][i]) for j in range(22) for i in range(24)): return x, y
    return None


def main(argv):
    global TABLES
    if not argv: print(__doc__); return 2
    stock, out = argv[0], argv[1] if len(argv) > 1 else os.path.join(ROOT, "build", "fit3", "emu")
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print("SKIP: run with the toolkit's emulator venv (%s/local/venv/bin/python): unicorn is missing" % TK); return 0
    import fwd, gen_fit3_hangul
    from screenshot import Screen
    TABLES = gen_fit3_hangul.build(gen_fit3_hangul.render())
    work = tempfile.mkdtemp(prefix="dw_emu_"); os.makedirs(out, exist_ok=True)
    pkg = os.path.join(work, "fw.bin")
    sh("python3", "-I", os.path.join(ROOT, "scripts", "build_fit3_fw.py"), stock, pkg)          # the system python3: the build needs numpy and Pillow
    P = fwd.Package.load(pkg); img = os.path.join(work, "main.bin"); open(img, "wb").write(P.raw(fwd.MAIN))
    files = os.path.join(work, "nand"); os.makedirs(files)                       # the image files of the package, served to lv_fs by name
    for path in P.paths():
        if path.startswith("/nand/system/image/dw_") and not os.environ.get("DW_EMU_NO_FX"):         # DW_EMU_NO_FX=1: the files are missing (the screen must still work)
            open(os.path.join(files, path.rsplit("/", 1)[1]), "wb").write(P.raw(path))
    blob, font = stand_in_font(work)

    s = Screen(img, files); e = s.e; s.seed_txt()
    opened = []; fs_open = s._fs_open
    def log_open(em): opened.append(e.cstr(em.arg(1)).rsplit("/", 1)[-1]); return fs_open(em)
    e.hook(0x2c28c544, log_open)
    e.write_code(BASE, blob)
    for i in range(11): e.w32(0x2010b0e0 + 4 * i, font)                       # every Roboto Medium slot
    for i in range(13): e.w32(0x2010b130 + 4 * i, font)                       # every Roboto slot
    state = {"notice": False}
    def fetch_notice(em):                                                       # (buf, 1, group, index, &count): one notice in group 0 once it is "received"
        buf, group, cnt = em.arg(0), em.arg(2), em.arg(4)
        n = 1 if state["notice"] and group == 0 else 0
        if cnt: e.write(cnt, bytes([n]))
        if n:
            rec = bytearray(0x600); rec[0x124:0x128] = (777).to_bytes(4, "little")
            t = TITLE.encode(); rec[0x1b8:0x1b8 + len(t)] = t; x = TEXT.encode(); rec[0x25a:0x25a + len(x)] = x
            e.write(buf, rec)
        return 0
    e.hook(0x2c0ed1f8, fetch_notice)
    e.hook(0x2c0eacd8, lambda em: 87)                                           # battery %
    e.hook(0x2c0c8d78, lambda em: 4321)                                         # steps today
    def hr(em): e.write(em.arg(0), bytes([0] * 6 + [72] + [0] * 5)); return 1
    e.hook(0x2c0cf3d0, hr)
    def rtc(em): e.write(em.arg(0), b"".join(v.to_bytes(4, "little") for v in (0, 30, 15, 9, 11, 12, 2026, 0, 0, 0, 0, 0))); return 0
    e.hook(0x2c0cb8f4, rtc)
    for a in (0x2c224d60, 0x2c224f2c): e.hook(a, lambda em: 0)                  # screen-off policy, keep-alive

    import gen_fit3_fx
    res = []
    def frame_check(prefix, label):                                             # a full redraw: the screen must be the frame last opened, pixel for pixel
        e.call(INVALIDATE, scr); s.tick += 30; e.call(TIMER_HANDLER, max_insns=4_000_000_000)   # the refresh timer runs only when time passes
        last = [n for n in opened if n.startswith(prefix)]
        ok = bool(last) and os.path.isfile(os.path.join(files, last[-1])) and bytes(s.fb) == open(os.path.join(files, last[-1]), "rb").read()[4:]
        res.append(ok); print("PASS" if ok else "FAIL", "%s: the screen is %s pixel for pixel" % (label, last[-1] if last else "no frame"))
        if not ok and os.environ.get("DW_EMU_DEBUG"):
            fb = bytes(s.fb); cands = {n: open(os.path.join(files, n), "rb").read()[4:] for n in sorted(os.listdir(files))}
            for y in range(0, 402, 25):
                row = fb[y * 512:(y + 1) * 512]; print("   row", y, [n for n, b in cands.items() if b[y * 512:(y + 1) * 512] == row][:3])
            print("   opened tail:", opened[-12:])
        s.png(os.path.join(out, label + ".png"), 2)
    scr = e.call(WF_CREATE, 0, 0, 0, 0, max_insns=400_000_000)
    s.show(scr)
    for _ in range(10): s.tick += 60; e.call(TIMER_HANDLER, max_insns=4_000_000_000)
    frame_check("dw_b0", "boot")
    for _ in range(30): s.tick += 60; e.call(TIMER_HANDLER, max_insns=4_000_000_000)
    seq = [n for n in opened if n.startswith("dw_b0")]; uniq = list(dict.fromkeys(seq))
    ok = uniq == [gen_fit3_fx.name("b", 0, i) for i in range(gen_fit3_fx.FX_BOOT)]; res.append(ok)
    print("PASS" if ok else "FAIL", "boot animation: %d frames read in order, theme 0 (%s .. %s)" % (len(uniq), uniq[0] if uniq else "-", uniq[-1] if uniq else "-"))
    state["notice"] = True; n0 = len(opened)
    for _ in range(85):                                                         # past the 5 s scan
        s.tick += 60; e.call(TIMER_HANDLER, max_insns=4_000_000_000)
        if any(n.startswith("dw_n0") for n in opened[n0:]): break
    for _ in range(3): s.tick += 60; e.call(TIMER_HANDLER, max_insns=4_000_000_000)
    frame_check("dw_n0", "transmission")
    for _ in range(140):                                                        # the animation ends, then one character per 50 ms tick
        s.tick += 60; e.call(TIMER_HANDLER, max_insns=4_000_000_000)
    seq = list(dict.fromkeys(n for n in opened[n0:] if n.startswith("dw_n0")))
    ok = seq == [gen_fit3_fx.name("n", 0, i) for i in range(gen_fit3_fx.FX_NOTE)]; res.append(ok)
    print("PASS" if ok else "FAIL", "transmission animation: %d frames in order" % len(seq))
    e.call(INVALIDATE, scr); s.tick += 30; e.call(TIMER_HANDLER, max_insns=4_000_000_000)
    png = os.path.join(out, "hangul-notification.png"); s.png(png, 2); print("wrote", png)

    from screenshot import children
    from probe_lvgl import A
    texts = [e.cstr(e.call(A["label_get_text"], o), 128).encode("latin1").decode("utf-8", "replace") for o in children(e, scr) if e.u32(o) == A["label_class"]]
    rows = [t for t in texts if "엄마" in t or "뷁" in t or "ㅋㅋ" in t]
    ok = FIRST_LINE in texts; res.append(ok)
    print("PASS" if ok else "FAIL", "a log row holds %r (rows: %r)" % (FIRST_LINE, rows))
    ok = "똠얌꿍 뷁 ㅋㅋ OK" in texts; res.append(ok)
    print("PASS" if ok else "FAIL", "the second line starts with the whole word 똠얌꿍, keeps the jamo ㅋㅋ and upper-cases ASCII")
    for ch in "엄마밥먹었니똠뷁":
        at = find(s.fb, glyph_mask(ord(ch))); res.append(at is not None)
        print("PASS" if at else "FAIL", "%s (U+%04X) drawn pixel for pixel%s" % (ch, ord(ch), " at %d,%d" % at if at else ""))
    print("%d of %d checks passed" % (sum(res), len(res)))
    return 0 if all(res) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
