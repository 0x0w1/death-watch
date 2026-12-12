#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""emu_fit3_face.py: runs the firmware-mode watch face (fit3/fw/face.c) of a package built from your stock R390XXU0AZA3 in the fit3-toolkit emulator (the firmware's
own LVGL) and checks what it draws:
  - the boot animation: its frames are read from /nand/system/image in order and the screen shows one pixel for pixel
  - the helmet keeps turning (16 frames per 2 seconds) and daily steps and battery update
  - the dossier: helmet title, the date in the Korean form (system language 28), the time, the battery
  - a Hangul notification: the incoming-transmission animation, the log rows wrapped between words, every Hangul character of both lines found on screen pixel for
    pixel (Fusion Pixel 12px Monospaced KR at native size, fit3/fw/fonts.h) in the colour of its line
  - a tap on the time switches to 12 h (AM/PM); another language gives "Dec. 10. 2026"; the CHRONO and TALLY modes
Writes pictures of the screen into outdir.

    FIT3_TOOLKIT=~/src/fit3-toolkit ~/src/fit3-toolkit/local/venv/bin/python -I scripts/emu_fit3_face.py stock-aza3.bin [outdir [built-package.bin]]     # make fit3-fw-emu STOCK=...

Needs the toolkit's emulator venv (unicorn, Pillow; its src/emu/README.md), arm-none-eabi-gcc, the fonts of scripts/fetch_fit3_fonts.sh, and the system python3
with numpy and Pillow for the build. Not modelled: the real display, touch, timing and the window manager (the window is created and shown directly)."""
import os, struct, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TK = os.path.expanduser(os.environ.get("FIT3_TOOLKIT") or "~/src/fit3-toolkit")
for d in ("src/emu", "src/assets", "src/firmware"): sys.path.insert(0, os.path.join(TK, d))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
WF_CREATE = 0x2c1dc250                                             # window 0x02 create (patched: b.w to home_create)
TIMER_HANDLER, INVALIDATE = 0x2c28a46c, 0x2c2782a8
SYS_LANG = 0x200fafe0
ACC0, FG0 = 0xf77c, 0x9cf4                                         # newest and older notification ink
TITLE, TEXT = "엄마", "밥 먹었니? 똠얌꿍 뷁 ㅋㅋ ok"                   # 똠 and 뷁 are not in KS X 1001: only a font with all 11,172 syllables has them
LINES = ["엄마: 밥 먹었니?", "똠얌꿍 뷁 ㅋㅋ OK"]                       # fit3/fw/text.h: 228 px a row, Latin 14 px, Hangul 24 px; 똠얌꿍 goes whole to the next row


def sh(*a): return subprocess.run(a, check=True, capture_output=True, text=True).stdout


def find(fb, mask, color, W=256, y0=268, y1=386):
    """(x, y) where the screen shows exactly `mask` in `color` (and nothing of that colour around it in the box), or None"""
    px = lambda x, y: fb[(y * W + x) * 2] | fb[(y * W + x) * 2 + 1] << 8
    h, w = len(mask), len(mask[0]); on = [(x, y) for y in range(h) for x in range(w) if mask[y][x]]; x0, yy0 = on[0]
    for y in range(y0, y1 - h):
        for x in range(0, W - w):
            if px(x + x0, y + yy0) != color: continue
            if all((px(x + i, y + j) == color) == bool(mask[j][i]) for j in range(h) for i in range(w)): return x, y
    return None


def rgb565(frame):
    if frame[0] == 4:
        return frame[4:]
    assert frame[0] == 10
    colors = []
    for i in range(4, 1028, 4):
        b, g, r, _ = frame[i:i+4]
        colors.append(((r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)).to_bytes(2, "little"))
    return b"".join(colors[i] for i in frame[1028:])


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
        return [[(rows[y] >> (11 - x)) & 1 for x in range(12)] for y in range(11)]
    work = tempfile.mkdtemp(prefix="dw_emu_"); os.makedirs(out, exist_ok=True)
    pkg = argv[2] if len(argv) > 2 else os.path.join(work, "fw.bin")
    if len(argv) < 3:
        sh("python3", "-I", os.path.join(ROOT, "scripts", "build_fit3_fw.py"), stock, pkg)              # the system python3: the build needs numpy and Pillow
    P = fwd.Package.load(pkg); img = os.path.join(work, "main.bin"); open(img, "wb").write(P.raw(fwd.MAIN))
    files = os.path.join(work, "nand"); os.makedirs(files)                       # the image files of the package, served to lv_fs by name
    for path in P.paths():
        if path.startswith("/nand/system/image/dw_") and not os.environ.get("DW_EMU_NO_FX"):         # DW_EMU_NO_FX=1: the files are missing (the face must still work)
            open(os.path.join(files, path.rsplit("/", 1)[1]), "wb").write(P.raw(path))

    s = Screen(img, files); e = s.e; s.seed_txt()
    # memset of the firmware is a veneer into the chip's ROM (0x2c2bd8f8 -> 0x002c2b6d), which the emulator does not have (it returns at once and leaves the memory
    # as it was): LVGL's label drawing then reads garbage. On the watch the ROM is there.
    # Screen supplies artwork via LVGL. Reuse the emulator rig's file stubs
    # for the separate settings store used by the face and RITES menu.
    from rig import Rig
    from types import SimpleNamespace
    from functools import partial
    saves = SimpleNamespace(e=e, files={}, writes=[])
    for address, handler in ((0x2c0c575c,Rig._fopen), (0x2c142dcc,Rig._fread),
                             (0x2c142ee0,Rig._fwrite), (0x2c142c24,Rig._fclose)):
        e.hook(address, partial(handler, saves))
    def memset(em):
        if em.arg(2): e.write(em.arg(0), bytes([em.arg(1) & 0xff]) * em.arg(2))
        return em.arg(0)
    e.hook(0x2c2bd8f8, memset)
    opened = []; fs_open = s._fs_open
    def log_open(em): opened.append(e.cstr(em.arg(1)).rsplit("/", 1)[-1]); return fs_open(em)
    e.hook(0x2c28c544, log_open)
    pulses = []
    def motor(em):
        pulses.append((em.arg(0), em.arg(1)))
        return 1
    e.hook(0x2c1423f8, motor)
    state = {"notice": False, "steps": 4321, "battery": 86.6}
    # Run both stock getters. Stub only the RTOS lock and seed daily activity RAM.
    daily_steps_addr = 0x3ce65fd0 + 0x274
    e.hook(0x2c0c9904, lambda em: 0)
    e.hook(0x2c0c9920, lambda em: 0)
    e.uc.mem_map(daily_steps_addr & ~0xfff, 0x1000)
    e.w32(daily_steps_addr, state["steps"])
    e.w32(0x20107df8, 50000)
    def health(bpm, timestamp, score):
        e.write(0x20108364, bytes([bpm]))  # RAM sampled by the stock current-HR getter
        rec = e.alloc(16)
        e.write(rec, struct.pack("<IhB9x", timestamp, 540, score))
        e.call(0x2c0df4fc, rec)  # stock stress DB updates the in-memory last record
    health(74, 1000, 38)
    group_id = 0x1037
    inbox = {group_id: [(776, "APP", "READY")]}
    def notice_group(em):
        buf, slot, count = em.arg(0), em.arg(1), em.arg(2)
        e.write(count, bytes([len(inbox)]))
        if slot >= len(inbox): return 0
        e.w32(buf + 0x118, list(inbox)[slot])
        return 1
    e.hook(0x2c0eb6f4, notice_group)
    def fetch_notice(em):
        buf, group, index, count = em.arg(0), em.arg(2), em.arg(3), em.arg(4)
        records = inbox.get(group, [])
        e.write(count, bytes([len(records)]))
        if index >= len(records): return 0
        seq, title, body = records[index]
        rec = bytearray(0x568)
        struct.pack_into("<I", rec, 0x118, group)
        struct.pack_into("<I", rec, 0x124, seq)
        for offset, value in ((0x1b8, title), (0x25a, body)):
            data = value.encode()
            rec[offset:offset + len(data)] = data
        e.write(buf, rec)
        return 1
    e.hook(0x2c0ed1f8, fetch_notice)
    def battery_record(em):                                                     # store_read(0x30, buf, 36): +0x14 is the percent as a float
        state["bat_reads"] = state.get("bat_reads", 0) + 1
        assert em.arg(0) == 0x30 and em.arg(2) == 36, "battery record read as key %#x, %d bytes" % (em.arg(0), em.arg(2))
        rec = bytearray(36); rec[0x14:0x18] = struct.pack("<f", state["battery"]); e.write(em.arg(1), bytes(rec)); return 0
    e.hook(0x2c0eaeec, battery_record)
    state["hour"] = 21
    def rtc(em): e.write(em.arg(0), b"".join(v.to_bytes(4, "little") for v in (0, 30, 15, state["hour"], 10, 12, 2026, 4, 0, 0, 0, 0))); return 0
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
        check(bool(last) and os.path.isfile(f) and bytes(s.fb) == rgb565(open(f, "rb").read()), "%s: the screen is %s pixel for pixel" % (label, last[-1] if last else "no frame"))
        s.png(os.path.join(out, label + ".png"), 2)

    scr = e.call(WF_CREATE, 0, 0, 0, 0, max_insns=400_000_000)
    e.w32(0x200fb4e4 + 2*0x30 + 0x10, scr)
    s.show(scr)                                                                  # (runs 12 timer rounds)
    run(2); frame_check("dw_b0", "boot")
    run(30)
    seq = list(dict.fromkeys(n for n in opened if n.startswith("dw_b0")))
    check(seq == [gen_fit3_fx.name("b", 0, i) for i in range(gen_fit3_fx.FX_BOOT)], "boot animation: %d frames read in order (%s .. %s)" % (len(seq), seq[0] if seq else "-", seq[-1] if seq else "-"))
    # Advance two full turns at exactly the firmware's nominal frame interval.
    angles = []
    for _ in range(33):
        s.tick += 125
        e.call(TIMER_HANDLER, max_insns=4_000_000_000)
        angles.append(int(next(n for n in reversed(opened) if n.startswith("dw_h0"))[5:7]))
    check(angles == [(angles[0]+i) % HELM_FRAMES for i in range(33)],
          "two continuous 16-frame turns in 4000 ms")
    L = set(labels().values())
    for t in ("74", "38", "2026. 12. 10", "21:15:30", "87%", "4,321", "APP: READY"): check(t in L, "label %r" % t)
    redraw(); s.png(os.path.join(out, "face.png"), 2)

    e.w32(daily_steps_addr, 9090); run(18)
    check(e.call(0x2c0c8d78) == 59090 and by_text("9,090"), "synced history is excluded from daily steps")
    state.update(battery=100, steps=0); e.w32(daily_steps_addr, 0); run(18)
    check(by_text("100%") and by_text("0"), "battery update and daily step reset")
    state.update(battery=36, steps=12345); e.w32(daily_steps_addr, 12345); run(18)
    check(by_text("36%") and by_text("12,345"), "live step and battery updates")

    state["battery"] = float("nan"); health(0, 0, 0); run(18)
    check(list(labels().values()).count("--") == 3, "missing HR, stress and battery stay unavailable")
    # The stock last-HR getter reads this 12-byte health-service record.
    def last_heart(timestamp, bpm):
        e.write(0x20108348, struct.pack("<I2xB5x", timestamp, bpm))
    last_heart(1234, 76); run(18)
    check(by_text("~76"), "stored HR remains visible between live readings")
    health(255, 0, 0); run(18)
    check(by_text("~76"), "invalid live HR uses the last measurement")
    last_heart(0, 76); run(18)
    check(not by_text("~76") and list(labels().values()).count("--") == 3, "undated HR record is unavailable")
    last_heart(1234, 255); run(18)
    check(list(labels().values()).count("--") == 3, "invalid stored HR is unavailable")
    last_heart(1234, 76)
    state["battery"] = 36
    health(83, 1001, 0); e.w32(daily_steps_addr, 99999); run(18)
    check(by_text("83") and by_text("0") and by_text("99,999"), "live HR, valid zero stress and five-digit daily steps")
    health(72, 1002, 38); run(18)
    check(not pulses, "startup text and existing inbox are silent")
    inbox[group_id].append((777, TITLE, TEXT)); n0 = len(opened)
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
    check("21:15" in L, "the log header has the time of the notification")
    for line, color in ((LINES[0], FG0), (LINES[1], ACC0)):                       # the first line is now the older one (FG), the second the newest (ACC)
        for ch in line:
            if not gen_fit3_hangul.S0 <= ord(ch) < gen_fit3_hangul.S0 + 11172: continue
            at = find(s.fb, mask(ord(ch)), color)
            check(at, "%s (U+%04X) drawn pixel for pixel in %#06x%s" % (ch, ord(ch), color, " at %d,%d" % at if at else ""))

    check(not pulses, "multi-line Korean notification adds no motor pulses while typing")
    click(by_text("21:15:30")); run(2)
    check(pulses == [(1, 1)], "clock tap retains one haptic pulse respecting user settings")
    L = set(labels().values())
    check("PM" in L and "09:15:30" in L, "clock tap changes 21:15:30 to 09:15:30 PM")
    e.write(SYS_LANG, bytes([7])); run(2)                                       # language_en_rUS
    check("Dec. 10. 2026" in set(labels().values()), "another system language: Dec. 10. 2026")
    redraw(); s.png(os.path.join(out, "face-en-12h.png"), 2)
    mode_title = by_text("VOX")
    click(mode_title); run(2)
    check(by_text("CHRONO") and by_text("STOPWATCH") and by_text("GO"), "VOX title opens CHRONO")
    redraw(); s.png(os.path.join(out, "chrono.png"), 2)
    click(mode_title); run(2)
    check(by_text("TALLY") and by_text("0000") and by_text("+1"), "CHRONO title opens TALLY")
    for hour, period in ((0, "AM"), (12, "PM")):
        state["hour"] = hour; run(2)
        check(by_text("12:15:30") and by_text(period), "midnight/noon: 12:15:30 " + period)
    state["hour"] = 21
    # Click the actual RITES controls and deliver the home window's entered event.
    # Keep the watch face active on our emulated display for framebuffer checks.
    click(mode_title)
    def helmet_is(index):
        return any(e.u32(o) == A["img_class"] and "/dw_h%d" % index in e.cstr(e.call(0x2c29109c, o))
                   for o in walk(scr))
    menu = e.call(0x2c210898, 0, 0, 0, 0, max_insns=400_000_000)
    def menu_key(text):
        label = next(o for o in walk(menu) if e.u32(o)==A["label_class"]
                     and e.cstr(e.call(A["label_get_text"],o))==text)
        return next(o for o in walk(menu) if label in children(e,o))
    helmets = ("ASSAULT", "VANGUARD", "HEAVY", "GREY KNIGHT", "STEEL CHAOS", "SKULL")
    for index in range(6):
        if index:
            click(menu_key("HELMET: " + helmets[index-1]))
        s.show(menu)
        def pixel(x, y): return struct.unpack_from("<H", s.fb, 2 * (y * 256 + x))[0]
        ink = (0x74ff, 0xfbae, 0xedea, 0x6ed9, 0xd5b0, 0xc5f5)[index]
        panel = (0x08e9, 0x38c4, 0x31a2, 0x0966, 0x2964, 0x2948)[index]
        check(pixel(100, 38) == ink and pixel(210, 65) == panel, "live menu palette: " + helmets[index])
        s.png(os.path.join(out, "menu-%d.png" % index), 1)
        s.show(scr)
        e.call(0x2c1dc4b4, 0, 0, 0, 0, max_insns=400_000_000)
        run(34); redraw()
        check(helmet_is(index) and by_text("09:15:30") and by_text("PM") and
              by_text("Dec. 10. 2026"), "return from RITES: " + helmets[index])
        frame = open(os.path.join(files, next(n for n in reversed(opened) if n.startswith("dw_h%d" % index))), "rb").read()
        header, = struct.unpack_from("<I", frame)
        width, height = (header >> 10) & 2047, header >> 21
        x, y = (256-width)//2, 97-height//2
        region = b"".join(s.fb[2*((y+j)*256+x):2*((y+j)*256+x+width)] for j in range(height))
        check(region == rgb565(frame), "rotating helmet at design coordinates: " + helmets[index])
        s.png(os.path.join(out, "layout-%d.png" % index), 1)
    click(menu_key("CLOCK: 12H"))
    e.call(0x2c1dc4b4, 0, 0, 0, 0, max_insns=400_000_000); run(2)
    check(by_text("21:15:30") and not by_text("PM") and helmet_is(5), "RITES clock toggle retains helmet")
    check("dw_hg.bin" in opened, "the Hangul tables were read from /nand/system/image/dw_hg.bin")
    def lcd(kind):
        e.call(0x2c1dc4b4, 0, kind, 0, 0, max_insns=400_000_000)
    lcd(2)
    inbox[group_id].extend([(777, "A", "ONE"), (777, "A", "TWO")])
    inbox[0x2011] = [(777, "B", "THREE")]
    before = len(opened)
    lcd(3); run(40)
    check(all(by_text(t) for t in ("A: ONE", "A: TWO", "B: THREE")),
          "wake drains grouped messages with shared sequence IDs from two real group IDs")
    check(any(n.startswith("dw_n") for n in opened[before:]), "wake announces pending notifications")
    before = len(opened)
    lcd(3); run(22)
    check(not any(n.startswith("dw_n") for n in opened[before:]), "unchanged inbox is not replayed on wake")
    # Run the real live-message dispatcher with the VOX home as current window.
    # Capture stock navigation so both forwarding and suppression are observable.
    requests = []
    def request(em):
        requests.append(tuple(em.arg(i) for i in range(7)))
        return 0
    e.hook(0x2c225198, request)
    e.hook(0x2c224d90, lambda em: 2)
    event = e.alloc(8)
    e.write(event, struct.pack("<II", 0x23, 123))
    click(mode_title); click(mode_title)
    prior_pulses = len(pulses)
    inbox[group_id].append((778, "민지", "도착했어"))
    e.call(0x2c21f0dc, event, max_insns=400_000_000)
    run(20)
    check(not requests and by_text("민지: 도착했어"), "live message opens VOX from TALLY without stock navigation")
    redraw(); s.png(os.path.join(out, "direct-vox.png"), 2)

    # Replay the exact call encoded in the LCD wake handler. This site is also
    # used by other alert types, including calls with a different window ID.
    from build_fit3_fw import branch_target
    wake_site = 0x2c14bd00
    insn = e.u32(wake_site)
    kind, target = branch_target(insn & 0xffff, insn >> 16, wake_site)
    assert kind == "bl"
    popup = (5, 0x19, 0x20116154, 0, 16, 16, 1)
    lcd(2)
    inbox[group_id].append((779, "가족", "잘 자"))
    e.call(target, *popup, max_insns=400_000_000)
    lcd(3); run(20)
    check(not requests and by_text("가족: 잘 자"), "wake message appears in VOX without opening the icon popup")
    check(len(pulses) == prior_pulses, "live and wake delivery do not repeat the system haptic")
    for args in ((5, 0x91, 123, 0, 16, 16, 1), (5, 0x19, 456, 0, 16, 16, 1)):
        e.call(target, *args)
        check(requests[-1:] == [args], "other alert is forwarded with all seven arguments")
    helmet = next(o for o in walk(scr) if e.u32(o) == A["img_class"]
                  and "/dw_h" in e.cstr(e.call(0x2c29109c, o)))
    def touch(code): e.call(A["event_send"], helmet, code, 0)
    def advance(ms):
        s.tick += ms
        e.call(TIMER_HANDLER, max_insns=4_000_000_000)
    check(e.u32(helmet + 0x24) & 2, "rotating helmet accepts touch")
    touch(1); advance(4999)
    check(helmet_is(5), "helmet stays at 4999 ms")
    touch(8); advance(100)
    check(helmet_is(5), "early release cancels hold")
    touch(1); advance(2000); touch(3); advance(3200)
    check(helmet_is(5), "sliding off cancels hold")
    touch(1); advance(3000); lcd(2); advance(3000); lcd(3); advance(60)
    check(helmet_is(5), "screen off cancels hold")
    touch(1); advance(5000)
    check(helmet_is(0), "five-second hold wraps SKULL to ASSAULT before release")
    advance(6000); touch(8)
    check(helmet_is(0), "continuous hold advances only once")
    touch(1); advance(5000); touch(8); lcd(3)
    check(helmet_is(1), "new press advances again and selection survives settings reload")
    new_menu = e.call(0x2c210898, 0, 0, 0, 0, max_insns=400_000_000)
    check(any(e.u32(o) == A["label_class"] and e.cstr(e.call(A["label_get_text"], o)) == "HELMET: VANGUARD"
              for o in walk(new_menu)), "RITES loads the helmet chosen by touch")
    navigation = []
    e.hook(0x2c225ddc, lambda em: navigation.append((em.arg(1), em.arg(2))) or 0)
    e.hook(0x2c224f04, lambda em: 0)
    e.hook(0x2c279336, lambda em: state["direction"])
    def swipe(direction):
        state["direction"] = direction
        e.call(A["event_send"], scr, 12, 0)
    def tap_helmet():
        touch(1); advance(60); touch(8)
    inbox[group_id].extend((800 + i, "L", str(i)) for i in range(6))
    lcd(3); run(70)
    check(by_text("L: 5") and not by_text("L: 0"), "live view follows the newest output")
    swipe(8)
    check(by_text("L: 0") and not by_text("L: 5"), "swipe down shows earlier output")
    inbox[group_id].append((806, "L", "6")); lcd(3); run(20)
    check(by_text("L: 0"), "new output preserves the reading position")
    swipe(4); swipe(4)
    check(by_text("L: 6") and not navigation, "swipe up returns to live output without navigation")
    tap_helmet(); tap_helmet()
    check(by_text("L: 6"), "two quick helmet taps preserve the log")
    tap_helmet()
    check(by_text("L: 6") and helmet_is(1), "three quick helmet taps preserve the log and helmet")
    inbox[group_id].append((807, "L", "NEW")); lcd(3); run(25)
    check(by_text("L: NEW"), "new messages still arrive after helmet taps")
    def key_policy(): return e.call(0x2c1dc4b4, 0, 8, 0, 0)
    lcd(2)
    e.call(0x2c1dc4b4, 1, 6, 0, 0)
    check(key_policy() == 0x2c4 and by_text("L: NEW"), "sleeping home keeps stock key policy and log")
    lcd(3)
    check(key_policy() == (0x2c4 & ~0x40), "active home intercepts only the short press")
    # Exercise the stock side-key dispatcher with its current-window record.
    home_record = 0x200fb4e4 + 2 * 0x30
    e.w32(0x200fd404 + 12, home_record)
    e.w32(home_record + 36, 0x2c1dc4b5)
    e.hook(0x2c26a35c, lambda em: 0)  # no active workout timer
    key_message = e.alloc(8)
    e.write(key_message, struct.pack("<HHI", 0x406, 0, 0))
    click(mode_title); click(mode_title)
    before_reset = len(opened)
    e.call(0x2c225f2c, key_message, max_insns=400_000_000)
    run(30)
    reset_frames = list(dict.fromkeys(n for n in opened[before_reset:] if n.startswith("dw_b")))
    expected = [gen_fit3_fx.name("b", 0 if i < 2 else 1, i) for i in range(gen_fit3_fx.FX_BOOT)]
    check(reset_frames == expected and by_text("--:--") and not by_text("L: NEW") and helmet_is(1),
          "physical short press clears VOX and plays all eight reset frames for the selected helmet")
    inbox[group_id].append((808, "L", "AFTER")); lcd(3); run(25)
    check(by_text("L: AFTER"), "VOX displays new messages after side-key reset")
    swipe(1); lcd(0); swipe(2)
    check(navigation == [(7, 0), (0x48, 0)], "left opens the configured menu and right opens the quick panel")
    lcd(0)
    e.call(A["event_send"], mode_title, 5, 0)
    check(navigation[-1:] == [(7, 0x4457)], "holding the VOX tab still reaches RITES with a stock menu")
    boot_word = 0x200fb4e4 + 0x10 * 0x30 + 0x14
    e.w32(boot_word, 0xd3a70001)
    e.call(target, *popup)
    check(requests[-1:] == [popup], "stock face retains the stock phone popup")
    print("%d of %d checks passed" % (sum(res), len(res)))
    return 0 if all(res) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
