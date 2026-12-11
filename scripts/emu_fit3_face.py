#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""emu_fit3_face.py: runs the firmware-mode watch face (fit3/fw/face.c) of a package built from your stock R390XXU0AZA3 in the fit3-toolkit emulator (the firmware's
own LVGL) and checks what it draws:
  - the boot animation: its frames are read from /nand/system/image in order and the screen shows one pixel for pixel
  - the chapter helmet turns once (16 frames in order, back to the front)
  - the dossier: chapter title, the date in the Korean form (system language 28), the time, the battery
  - a Hangul notification: the incoming-transmission animation, the log rows wrapped between words, every Hangul character of both lines found on screen pixel for
    pixel (Fusion Pixel 12px Monospaced KR at twice its size, fit3/fw/fonts.h) in the colour of its line
  - a tap on the time switches to 12 h (AM/PM, CHRONO-RITE 12H); another language gives "Dec. 11. 2026"; the CHRONO and TALLY tabs
Writes pictures of the screen into outdir.

    FIT3_TOOLKIT=~/src/fit3-toolkit ~/src/fit3-toolkit/local/venv/bin/python -I scripts/emu_fit3_face.py stock-aza3.bin [outdir]     # make fit3-fw-emu STOCK=...

Needs the toolkit's emulator venv (unicorn, Pillow; its src/emu/README.md), arm-none-eabi-gcc, the fonts of scripts/fetch_fit3_fonts.sh, and the system python3
with numpy and Pillow for the build. Not modelled: the real display, touch, timing and the window manager (the window is created and shown directly)."""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TK = os.path.expanduser(os.environ.get("FIT3_TOOLKIT") or "~/src/fit3-toolkit")
for d in ("src/emu", "src/assets", "src/firmware"): sys.path.insert(0, os.path.join(TK, d))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
WF_CREATE = 0x2c1dc250                                             # window 0x02 create (patched: b.w to home_create)
TIMER_HANDLER, INVALIDATE = 0x2c28a46c, 0x2c2782a8
SYS_LANG = 0x200fafe0
ACC0, FG0 = 0xd73f, 0x857e                                         # Ultramarines: C_ACC (the newest notification line), C_FG (an older one)
TITLE, TEXT = "엄마", "밥 먹었니? 똠얌꿍 뷁 ㅋㅋ ok"                   # 똠 and 뷁 are not in KS X 1001: only a font with all 11,172 syllables has them
LINES = ["엄마: 밥 먹었니?", "똠얌꿍 뷁 ㅋㅋ OK"]                       # fit3/fw/text.h: 228 px a row, Latin 14 px, Hangul 24 px; 똠얌꿍 goes whole to the next row


def sh(*a): return subprocess.run(a, check=True, capture_output=True, text=True).stdout


def find(fb, mask, color, W=256, y0=150, y1=350):
    """(x, y) where the screen shows exactly `mask` in `color` (and nothing of that colour around it in the box), or None"""
    px = lambda x, y: fb[(y * W + x) * 2] | fb[(y * W + x) * 2 + 1] << 8
    h, w = len(mask), len(mask[0]); on = [(x, y) for y in range(h) for x in range(w) if mask[y][x]]; x0, yy0 = on[0]
    for y in range(y0, y1 - h):
        for x in range(0, W - w):
            if px(x + x0, y + yy0) != color: continue
            if all((px(x + i, y + j) == color) == bool(mask[j][i]) for j in range(h) for i in range(w)): return x, y
    return None


def main(argv):
    if not argv: print(__doc__); return 2
    stock, out = argv[0], argv[1] if len(argv) > 1 else os.path.join(ROOT, "build", "fit3", "emu")
    try:
        import unicorn  # noqa: F401
    except ImportError:
        print("SKIP: run with the toolkit's emulator venv (%s/local/venv/bin/python): unicorn is missing" % TK); return 0
    import fwd, re, gen_fit3_hangul, gen_fit3_fonts, gen_fit3_fx
    HELM_FRAMES = int(re.search(r'^FRAMES = (\d+)', open(os.path.join(ROOT, 'scripts', 'gen_fit3_helmet.py')).read(), re.M).group(1))   # (gen_fit3_helmet needs numpy)
    hname = lambda t, i: 'dw_h%d%02d.bin' % (t, i)
    from screenshot import Screen, children
    from probe_lvgl import A
    HG = gen_fit3_hangul.build(gen_fit3_hangul.render(gen_fit3_fonts.FUSION))
    def mask(cp):
        rows = gen_fit3_hangul.decode(HG, cp)
        return [[(rows[y // 2] >> (11 - x // 2)) & 1 for x in range(24)] for y in range(22)]
    work = tempfile.mkdtemp(prefix="dw_emu_"); os.makedirs(out, exist_ok=True)
    pkg = os.path.join(work, "fw.bin")
    sh("python3", "-I", os.path.join(ROOT, "scripts", "build_fit3_fw.py"), stock, pkg)              # the system python3: the build needs numpy and Pillow
    P = fwd.Package.load(pkg); img = os.path.join(work, "main.bin"); open(img, "wb").write(P.raw(fwd.MAIN))
    files = os.path.join(work, "nand"); os.makedirs(files)                       # the image files of the package, served to lv_fs by name
    for path in P.paths():
        if path.startswith("/nand/system/image/dw_") and not os.environ.get("DW_EMU_NO_FX"):         # DW_EMU_NO_FX=1: the files are missing (the face must still work)
            open(os.path.join(files, path.rsplit("/", 1)[1]), "wb").write(P.raw(path))

    s = Screen(img, files); e = s.e; s.seed_txt()
    # memset of the firmware is a veneer into the chip's ROM (0x2c2bd8f8 -> 0x002c2b6d), which the emulator does not have (it returns at once and leaves the memory
    # as it was): LVGL's label drawing then reads garbage. On the watch the ROM is there.
    def memset(em):
        if em.arg(2): e.write(em.arg(0), bytes([em.arg(1) & 0xff]) * em.arg(2))
        return em.arg(0)
    e.hook(0x2c2bd8f8, memset)
    opened = []; fs_open = s._fs_open
    def log_open(em): opened.append(e.cstr(em.arg(1)).rsplit("/", 1)[-1]); return fs_open(em)
    e.hook(0x2c28c544, log_open)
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
    def rtc(em): e.write(em.arg(0), b"".join(v.to_bytes(4, "little") for v in (0, 30, 15, 9, 11, 12, 2026, 4, 0, 0, 0, 0))); return 0
    e.hook(0x2c0cb8f4, rtc)                                                     # 2026-12-11 09:15:30
    for a in (0x2c224d60, 0x2c224f2c): e.hook(a, lambda em: 0)                  # screen-off policy, keep-alive
    e.write(SYS_LANG, bytes([28]))                                              # Korean

    run = lambda n=1: [(setattr(s, "tick", s.tick + 60), e.call(TIMER_HANDLER, max_insns=4_000_000_000)) for _ in range(n)]
    def redraw(): e.call(INVALIDATE, scr); s.tick += 30; e.call(TIMER_HANDLER, max_insns=4_000_000_000)   # the refresh timer runs only when time passes
    def walk(o):
        for c in children(e, o): yield c; yield from walk(c)
    def labels(): return {o: e.cstr(e.call(A["label_get_text"], o), 128).encode("latin1").decode("utf-8", "replace") for o in walk(scr) if e.u32(o) == A["label_class"]}
    def by_text(t): return next((o for o, x in labels().items() if x == t), None)
    click = lambda o: e.call(A["event_send"], o, 7, 0, max_insns=400_000_000)
    res = []
    def check(ok, what): res.append(bool(ok)); print("PASS" if ok else "FAIL", what)
    def frame_check(prefix, label):
        redraw(); last = [n for n in opened if n.startswith(prefix)]
        f = os.path.join(files, last[-1]) if last else ""
        check(bool(last) and os.path.isfile(f) and bytes(s.fb) == open(f, "rb").read()[4:], "%s: the screen is %s pixel for pixel" % (label, last[-1] if last else "no frame"))
        s.png(os.path.join(out, label + ".png"), 2)

    scr = e.call(WF_CREATE, 0, 0, 0, 0, max_insns=400_000_000)
    s.show(scr)                                                                  # (runs 12 timer rounds)
    run(2); frame_check("dw_b0", "boot")
    run(30)
    seq = list(dict.fromkeys(n for n in opened if n.startswith("dw_b0")))
    check(seq == [gen_fit3_fx.name("b", 0, i) for i in range(gen_fit3_fx.FX_BOOT)], "boot animation: %d frames read in order (%s .. %s)" % (len(seq), seq[0] if seq else "-", seq[-1] if seq else "-"))
    hs = [n for n in opened if n.startswith("dw_h0")]; hu = list(dict.fromkeys(hs))
    check(hu == [hname(0, i) for i in range(HELM_FRAMES)] and hs[-1] == hname(0, 0), "helmet: %d frames, one turn back to the front (last %s)" % (len(hu), hs[-1] if hs else "-"))
    L = set(labels().values())
    for t in ("+++ ULTRAMARINES +++", "2026. 12. 11", "09:15", ":30", "CHRONO-RITE 24H", "87%", "+++ VOX-CAST --:-- +++"): check(t in L, "label %r" % t)
    redraw(); s.png(os.path.join(out, "face.png"), 2)

    state["notice"] = True; n0 = len(opened)
    for _ in range(90):                                                          # past the 5 s scan
        run()
        if any(n.startswith("dw_n0") for n in opened[n0:]): break
    run(1); frame_check("dw_n0", "transmission")
    run(140)
    seq = list(dict.fromkeys(n for n in opened[n0:] if n.startswith("dw_n0")))
    check(seq == [gen_fit3_fx.name("n", 0, i) for i in range(gen_fit3_fx.FX_NOTE)], "transmission animation: %d frames in order" % len(seq))
    redraw(); s.png(os.path.join(out, "notification.png"), 2)
    L = set(labels().values())
    for t in LINES: check(t in L, "log row %r (rows: %r)" % (t, [x for x in L if "엄마" in x or "뷁" in x]))
    check("+++ VOX-CAST 09:15 +++" in L, "the log header has the time of the notification")
    for line, color in ((LINES[0], FG0), (LINES[1], ACC0)):                       # the first line is now the older one (FG), the second the newest (ACC)
        for ch in line:
            if not gen_fit3_hangul.S0 <= ord(ch) < gen_fit3_hangul.S0 + 11172: continue
            at = find(s.fb, mask(ord(ch)), color)
            check(at, "%s (U+%04X) drawn pixel for pixel in %#06x%s" % (ch, ord(ch), color, " at %d,%d" % at if at else ""))

    click(by_text("09:15")); run(2)
    L = set(labels().values())
    check("AM" in L and "CHRONO-RITE 12H" in L, "a tap on the time: 12 h (AM, CHRONO-RITE 12H)")
    e.write(SYS_LANG, bytes([7])); run(2)                                       # language_en_rUS
    check("Dec. 11. 2026" in set(labels().values()), "another system language: Dec. 11. 2026")
    redraw(); s.png(os.path.join(out, "face-en-12h.png"), 2)
    tab = lambda t: next(o for o, x in labels().items() if x == t)
    click(e.u32(tab("CHRONO") + 4) if False else [o for o in walk(scr) if tab("CHRONO") in children(e, o)][0]); run(2)
    L = set(labels().values()); check("00:00" in L and "STOPWATCH" in L and "GO" in L, "CHRONO tab: 00:00, STOPWATCH, GO")
    redraw(); s.png(os.path.join(out, "chrono.png"), 2)
    click([o for o in walk(scr) if tab("TALLY") in children(e, o)][0]); run(2)
    L = set(labels().values()); check("0000" in L and "+1" in L, "TALLY tab: 0000, +1")
    print("%d of %d checks passed" % (sum(res), len(res)))
    return 0 if all(res) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
