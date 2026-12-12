#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests of scripts/build_fit3_fw.py that need no stock firmware: Thumb-2 decoding, prologue relocation, trampolines, the reference scan and the plan on a synthetic image,
and the loader build (needs arm-none-eabi-gcc and a fit3-toolkit checkout: $FIT3_TOOLKIT or ~/src/fit3-toolkit).

    python3 -I scripts/test_build_fit3_fw.py -v"""
import os, random, struct, sys, tempfile, types, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_fit3_fw as fw

TK = os.path.expanduser(os.environ.get("FIT3_TOOLKIT") or "~/src/fit3-toolkit")
HAVE_TK = os.path.isfile(os.path.join(TK, "src", "firmware", "build_package.py"))
if HAVE_TK: fw.toolkit(TK)
BASE = 0x2c080000
h16 = lambda *hws: struct.pack("<%dH" % len(hws), *hws)


def exec_branch(img_bytes, at):
    """the target of the 32-bit branch at `at` (relative to the bytes given)"""
    hw1, hw2 = struct.unpack_from("<HH", img_bytes, 0)
    return fw.branch_target(hw1, hw2, at)


class Branches(unittest.TestCase):
    def test_bw_round_trip(self):
        rnd = random.Random(1)
        for _ in range(2000):
            src = 0x2c080000 + 2 * rnd.randrange(0x200000); dst = 0x2c080000 + 2 * rnd.randrange(0x200000)
            self.assertEqual(exec_branch(fw.encode_b(src, dst), src), ("b.w", dst))

    @unittest.skipUnless(HAVE_TK, "fit3-toolkit not found")
    def test_same_encoding_as_toolkit_and_bl(self):
        import build_package as bp
        rnd = random.Random(2)
        for _ in range(500):
            src = 0x2c080000 + 2 * rnd.randrange(0x200000); dst = 0x2c080000 + 2 * rnd.randrange(0x200000)
            self.assertEqual(fw.encode_b(src, dst), bp.encode_b(src, dst))
            self.assertEqual(exec_branch(bp.encode_bl(src, dst), src), ("bl", dst))

    def test_16_bit_branches(self):
        self.assertEqual(fw.branch_target(0xe7fe, None, 0x1000), ("b", 0x1000))            # b .
        self.assertEqual(fw.branch_target(0xd001, None, 0x1000), ("bcond", 0x1006))        # beq +2
        self.assertEqual(fw.branch_target(0xb148, None, 0x2c3a0886), ("cbz", 0x2c3a089c))  # from the loader's disassembly
        self.assertIsNone(fw.branch_target(0xb510, None, 0x1000))                          # push


class Prologues(unittest.TestCase):
    def pro(self, *hws): return b"".join(x[2] for x in fw.prologue(h16(*hws, 0xbf00, 0xbf00), 0x1000, 0x1000))

    def test_moved_call_and_literal(self):
        """the stock watch face post-enter (push; bl) and the app list destroy (push; ldr r4, [pc, #24]) of R390XXU0AZA3, moved to a trampoline and checked"""
        base, entry, tramp = 0x2c1dc000, 0x2c1dc37c, 0x2c3a0e70
        img = bytearray(0x400)
        img[entry - base:entry - base + 6] = h16(0xb508, 0xf0e1, 0xf873)
        pro = fw.prologue(img, base, entry)
        self.assertEqual([k for k, *_ in pro], ["copy", "bl"]); self.assertEqual(pro[1][3], 0x2c2bd468)
        t = fw.assemble(pro, tramp, entry)
        self.assertEqual(t[:2], h16(0xb508))
        self.assertEqual(exec_branch(t[2:6], tramp + 2), ("bl", 0x2c2bd468))
        self.assertEqual(exec_branch(t[6:10], tramp + 6), ("b.w", entry + 6))
        entry = 0x2c1dc0c0; lit = ((entry + 2 + 4) & ~3) + 24
        img[entry - base:entry - base + 4] = h16(0xb510, 0x4c06); struct.pack_into("<I", img, lit - base, 0x20117abc)
        pro = fw.prologue(img, base, entry)
        self.assertEqual(pro[1][0], "ldr"); self.assertEqual(pro[1][3], (4, 0x20117abc))
        t = fw.assemble(pro, tramp, entry)
        hw1, hw2 = struct.unpack_from("<HH", t, 2)
        self.assertEqual((hw1, hw2 >> 12), (0xf8df, 4))                                        # ldr.w r4, [pc, #imm]
        self.assertEqual(struct.unpack_from("<I", t, ((tramp + 2 + 4) & ~3) + (hw2 & 0xfff) - tramp)[0], 0x20117abc)
        self.assertEqual(exec_branch(t[6:10], tramp + 6), ("b.w", entry + 4))
        self.assertLessEqual(len(t), fw.TRAMP_BYTES)

    def test_accepted(self):
        self.assertEqual(self.pro(0xb510, 0x4604), h16(0xb510, 0x4604))                    # push {r4, lr}; mov r4, r0
        self.assertEqual(self.pro(0xb5f0, 0xb085), h16(0xb5f0, 0xb085))                    # push; sub sp, #20
        self.assertEqual(self.pro(0xe92d, 0x41f0), h16(0xe92d, 0x41f0))                    # push.w
        self.assertEqual(self.pro(0xb570, 0xf8d0, 0x4010), h16(0xb570, 0xf8d0, 0x4010))    # push; ldr.w r4, [r0, #16]: 6 bytes
        self.assertEqual(self.pro(0xb500, 0xf2ad, 0x5d04), h16(0xb500, 0xf2ad, 0x5d04))    # push; subw sp, sp, #0x504

    def test_refused(self):
        for hws in ((0xb510, 0xa001),          # adr r0, ...
                    (0xb510, 0xe000),          # b
                    (0xb510, 0xb108),          # cbz
                    (0xb510, 0xbf08),          # it eq
                    (0xb510, 0x4778),          # bx pc
                    (0xb510, 0x46f8),          # mov r8, pc
                    (0xf000, 0xb800),          # b.w
                    (0xb510, 0xf8df, 0x4010),  # ldr.w r4, [pc, #16]
                    (0xb510, 0xf04f, 0x0f00)): # mov.w pc, #0
            with self.assertRaises(fw.Refused, msg=" ".join("%04x" % h for h in hws)): self.pro(*hws)


class Trampolines(unittest.TestCase):
    def test_fill(self):
        loader_addr, tramp = 0x2c3a0524, 0x2c3a0e70
        loader = bytearray(0x1000)
        T = fw.TRAMP_BYTES
        for i in range(10): loader[tramp - loader_addr + T * i:tramp - loader_addr + T * i + 4] = fw.PLACEHOLDER
        img = h16(0xb570, 0xf8d0, 0x4010) + h16(0xe92d, 0x41f0)
        hooks = [dict(entry=0x2c1dc250, prologue=fw.prologue(img, 0x2c1dc250, 0x2c1dc250), tramp=tramp + T),
                 dict(entry=0x2c210898, prologue=fw.prologue(img[6:], 0x2c210898, 0x2c210898), tramp=tramp + 5 * T)]
        out = fw.fill_trampolines(bytes(loader), loader_addr, hooks)
        for h, raw in zip(hooks, (img[:6], img[6:])):
            o = h["tramp"] - loader_addr; n = len(raw)
            self.assertEqual(out[o:o + n], raw)
            self.assertEqual(exec_branch(out[o + n:o + n + 4], h["tramp"] + n), ("b.w", h["entry"] + n))
        self.assertEqual(out[tramp - loader_addr:tramp - loader_addr + 4], fw.PLACEHOLDER)   # untouched slot
        with self.assertRaises(AssertionError): fw.fill_trampolines(out, loader_addr, hooks[:1])   # never twice


def synthetic():
    """a small image with a window table of 166 records, and windows 0x02 and 0x07 with five functions each"""
    table = BASE + 0x1000; size = 0x1000 + 166 * 0x30 + 0x2000
    img = bytearray(size)
    code = BASE + 0x1000 + 166 * 0x30 + 0x100
    funcs = {}
    for w in (0x02, 0x07):
        for k, off in ((0, 0x1c), (1, 0x20), (2, 0x24), (3, 0x28), (4, 0x2c)):
            f = code; code += 0x40
            img[f - BASE:f - BASE + 8] = h16(0xb510, 0x4604, 0xbd10, 0xbf00)                # push {r4, lr}; mov r4, r0; pop {r4, pc}
            struct.pack_into("<I", img, table + w * 0x30 + off - BASE, (f | 1) - 0x20000000)  # the 0x0c.. alias, as the stock table stores it
            funcs[(w, k)] = f
    bp = types.SimpleNamespace(BASE=BASE, at=lambda v: v - BASE, WINDOW_TABLE=table, WINDOW_COUNT=166,
                               WINDOW_FNS=(("create", 0x1c), ("post", 0x20), ("event", 0x24), ("x28", 0x28), ("destroy", 0x2c)),
                               _fn=lambda v: (v & 0x00ffffff) + 0x2c000000 & ~1 if v else 0)
    syms = {"DW_TRAMP": 0x2c3a0e70}
    for p in ("home", "menu"):
        for i, n in enumerate(fw.FNS): syms["%s_%s" % (p, n)] = 0x2c3a0600 + 0x40 * i + (0x200 if p == "menu" else 0)
    return img, bp, syms, funcs, code


class Plan(unittest.TestCase):
    def test_clean_image(self):
        img, bp, syms, funcs, _ = synthetic()
        hooks, notes = fw.plan(bytes(img), bp, syms, {0x02, 0x07}, False)
        self.assertEqual(len(hooks), 10); self.assertEqual(notes, [])
        h = {(x["window"], x["name"]): x for x in hooks}
        self.assertEqual(h[(0x02, "event")]["entry"], funcs[(0x02, 2)])
        self.assertEqual(h[(0x07, "destroy")]["tramp"], 0x2c3a0e70 + 9 * fw.TRAMP_BYTES)
        self.assertEqual(h[(0x02, "create")]["wrapper"], syms["home_create"])

    def test_only_home(self):
        img, bp, syms, _, _ = synthetic()
        hooks, _ = fw.plan(bytes(img), bp, syms, {0x02}, False)
        self.assertEqual({x["window"] for x in hooks}, {0x02})

    def test_external_call_and_pointer(self):
        img, bp, syms, funcs, free = synthetic()
        site = free; img[site - BASE:site - BASE + 4] = fw.encode_b(site, funcs[(0x02, 0)])   # a b.w (as good as a call) to the watch face create
        struct.pack_into("<I", img, free + 8 - BASE, funcs[(0x07, 2)] | 1)                     # a pointer to the app list event
        with self.assertRaises(fw.Refused) as cm: fw.plan(bytes(img), bp, syms, {0x02, 0x07}, False)
        self.assertIn("%#x (b.w)" % site, str(cm.exception)); self.assertIn("%#x (pointer)" % (free + 8), str(cm.exception))
        hooks, notes = fw.plan(bytes(img), bp, syms, {0x02, 0x07}, True)
        self.assertEqual(len(hooks), 10); self.assertEqual(len(notes), 2)

    def test_branch_into_prologue_is_never_accepted(self):
        img, bp, syms, funcs, free = synthetic()
        img[free - BASE:free - BASE + 4] = fw.encode_b(free, funcs[(0x02, 2)] + 2)
        for allow in (False, True):
            with self.assertRaises(fw.Refused): fw.plan(bytes(img), bp, syms, {0x02}, allow)

    def test_second_half_of_a_32_bit_instruction_is_only_noted(self):
        """R390XXU0AZA3 0x2c1dc376: b.w f72c b913 just before the watch face post-enter; its second half reads as a cbz into that function"""
        img, bp, syms, funcs, free = synthetic()
        f = funcs[(0x02, 1)]
        img[f - 4 - BASE:f - BASE] = h16(0xf72c, 0xb100 | (((f + 2) - (f - 2 + 4)) >> 1) << 3)   # cbz r0 to f + 2, preceded by a 32-bit first half
        hooks, notes = fw.plan(bytes(img), bp, syms, {0x02}, False)
        self.assertEqual(len(hooks), 5); self.assertTrue(any("second half" in n for n in notes))

    def test_shared_function(self):
        img, bp, syms, funcs, _ = synthetic()
        struct.pack_into("<I", img, bp.WINDOW_TABLE + 0x30 * 0x50 + 0x2c - BASE, funcs[(0x02, 4)] | 1)   # another window uses the watch face destroy
        hooks, notes = fw.plan(bytes(img), bp, syms, {0x02}, False)
        self.assertNotIn("destroy", {x["name"] for x in hooks}); self.assertTrue(any("shared" in n for n in notes))
        struct.pack_into("<I", img, bp.WINDOW_TABLE + 0x30 * 0x50 + 0x1c - BASE, funcs[(0x02, 0)] | 1)   # ... and its create: refused
        with self.assertRaises(fw.Refused): fw.plan(bytes(img), bp, syms, {0x02}, False)

    def test_bad_prologue(self):
        img, bp, syms, funcs, _ = synthetic()
        img[funcs[(0x07, 0)] - BASE:funcs[(0x07, 0)] - BASE + 4] = h16(0xb510, 0xa001)            # adr
        with self.assertRaises(fw.Refused): fw.plan(bytes(img), bp, syms, {0x02, 0x07}, False)


def fake_package(paths):
    """a fwd.Package with one tiny component per path, saved and loaded again (the real container format)"""
    import fwd, io, zipfile
    p = fwd.Package(); p.head = bytearray(92); struct.pack_into("<I", p.head, 0, 0x7e5a5a60); p.head = bytes(p.head)
    ph = bytearray(80); struct.pack_into("<I", ph, 0, 0x7e5a5a5a); ph[70] = len(paths); p.pkt_head = bytes(ph)
    for i, path in enumerate(paths):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z: z.writestr(path.rsplit("/", 1)[1], path.encode() * 3)
        e = bytearray(128); struct.pack_into("<H", e, 0, 0 if path.endswith(".res") else 1); e[12:12 + len(path)] = path.encode()
        p.entries.append(e); p.zips.append(b.getvalue()); p.crcs.append(fwd.p32(fwd.crc32(path.encode() * 3))); p.index[path] = i
    p.head = bytearray(p.head); struct.pack_into("<I", p.head, 84, 92); p.head = bytes(p.head)
    f = tempfile.NamedTemporaryFile(suffix=".bin", delete=False); f.write(p.to_bytes()); f.close()
    return fwd.Package.load(f.name)


@unittest.skipUnless(HAVE_TK, "fit3-toolkit not found")
class Languages(unittest.TestCase):
    PATHS = ["/user/ota/app/best1502x_b319_user.bin", "/nand/system/font/language_zh_rCN.res", "/nand/system/font/language_en.res",
             "/nand/system/font/language_en_rUS.res", "/nand/system/font/language_ko.res", "/nand/system/font/language_ja.res",
             "/nand/system/font/language_es_rES.res", "/user/ota/tp/tp_firmware_stx.bin", "/nand/system/version/version.ini"]

    def test_keeps_en_and_ko_and_empties_the_rest_first(self):
        import fwd
        p = fake_package(self.PATHS)
        dropped = fw.strip_languages(p, {"en", "ko"})
        self.assertEqual(sorted(d.rsplit("/", 1)[1] for d in dropped), ["language_es_rES.res", "language_ja.res", "language_zh_rCN.res"])
        f = tempfile.NamedTemporaryFile(suffix=".bin", delete=False); f.write(p.to_bytes()); f.close()
        q = fwd.Package.load(f.name)                                              # count, offsets and every CRC agree
        names = [x.rsplit("/", 1)[1] for x in q.paths()]
        self.assertEqual(len(names), len(self.PATHS))                           # nothing leaves the package: an emptied pack frees its room on the watch
        first = min(i for i, x in enumerate(q.paths()) if x.startswith("/nand/system/"))
        self.assertEqual(sorted(names[first:first + 3]), sorted(d.rsplit("/", 1)[1] for d in dropped))   # ahead of every other file in /nand/system
        for path in self.PATHS:
            self.assertEqual(q.raw(path), fw.LANG_PLACEHOLDER if path in dropped else path.encode() * 3)

    def test_en_is_required_and_codes_must_exist(self):
        p = fake_package(self.PATHS)
        with self.assertRaises(fw.Refused): fw.strip_languages(p, {"ko"})
        with self.assertRaises(fw.Refused): fw.strip_languages(p, {"en", "xx"})
        self.assertEqual(len(p.paths()), len(self.PATHS))                       # nothing changed when refused

    def test_parse(self):
        self.assertEqual(fw.parse_languages("en, KO"), {"en", "ko"})
        self.assertIsNone(fw.parse_languages("all"))
        for bad in ("", "en,k0", "english"):
            with self.assertRaises(fw.Refused): fw.parse_languages(bad)


try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


FONTS_OK = HAVE_PIL and all(os.path.isfile(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "fonts", n))
                               for n in ("JetBrainsMono.ttf", "fusion-pixel-12px-monospaced-ko.ttf"))


@unittest.skipUnless(FONTS_OK, "Pillow or the fonts missing (scripts/fetch_fit3_fonts.sh)")
class Fonts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import gen_fit3_hangul as hg, gen_fit3_fonts as gf
        cls.hg, cls.gf = hg, gf; cls.glyphs = hg.render(gf.FUSION); cls.t = hg.build(cls.glyphs)

    def test_every_hangul_glyph_is_exact(self):
        self.assertEqual(len(self.glyphs), 11172 + 51)
        for cp, rows in self.glyphs.items(): self.assertEqual(self.hg.decode(self.t, cp), rows, "U+%04X" % cp)
        self.assertIsNone(self.hg.decode(self.t, 0x41)); self.assertIsNone(self.hg.decode(self.t, 0x3164))
        self.assertLess(self.hg.table_bytes(self.t), 40000); self.assertLessEqual(len(self.t["rows"]), 256)

    def test_latin_fonts_hold_what_face_c_draws(self):
        need = {"PF_CLOCK": "0123456789:% ", "PF_SMALL": "0123456789.: APMJanFebMrApyulgSOctNovDc", "PF_LABEL": "+-:%.[] 0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ",
                "PF_TAB": "VOXCHRNTALY+-1 GOSETP", "PF_LOG": "".join(chr(c) for c in range(0x20, 0x7f))}
        for name, px, w, thr, chars in self.gf.SPECS:
            for ch in need[name]: self.assertIn(ch, chars, "%s lacks %r" % (name, ch))
            cw, h, base, cells = self.gf.build_font(px, w, thr, chars)
            self.assertLessEqual(cw * h * (2 if name in ("PF_CLOCK", "PF_SMALL", "PF_LOG") else 1) ** 2, 96 * 8, name)   # PF_BMP of face.c
        cw = self.gf.build_font(12, 400, 110, "M")[0]
        self.assertEqual(cw * 2, 14)                                              # TX_CW_ASCII of text.h

    def test_header_is_current(self):
        text, _, _, blob = self.gf.generate()
        self.assertEqual(open(self.gf.OUT, encoding="utf-8").read(), text, "run scripts/gen_fit3_fonts.py")
        self.assertEqual(open(self.gf.HG_BLOB, "rb").read(), blob, "run scripts/gen_fit3_fonts.py")


class ImageTheme(unittest.TestCase):
    def test_theme_digit(self):
        self.assertEqual([fw.image_theme(n) for n in ("dw_b000.bin", "dw_n312.bin", "dw_h515.bin", "dw_p200.bin")], [0, 3, 5, 2])


@unittest.skipUnless(HAVE_TK, "fit3-toolkit not found")
class AddFile(unittest.TestCase):
    def test_system_growth_counts_unpacked_bytes_over_stock(self):
        stock = fake_package(Languages.PATHS); p = fake_package(Languages.PATHS)
        self.assertEqual(fw.system_growth(p, stock), 0)
        dropped = fw.strip_languages(p, {"en", "ko"})
        freed = sum(len(d.encode()) * 3 - len(fw.LANG_PLACEHOLDER) for d in dropped)
        self.assertEqual(fw.system_growth(p, stock), -freed)
        fw.add_file(p, "/nand/system/image/dw_x.bin", bytes(65536))
        self.assertLess(len(p.zips[-1]), 1024)
        self.assertEqual(fw.system_growth(p, stock), 65536 - freed)
        with self.assertRaises(fw.Refused): fw.check_system_space(p, stock)   # a full watch (the v0.5.0 leftovers) has no room for 64 KB more
        fw.add_file(p, "/nand/system/image/dw_y.bin", bytes(fw.SYSTEM_GROWTH_MAX))
        with self.assertRaises(fw.Refused): fw.check_system_space(p, stock)

    def test_install_walk_frees_room_before_it_writes(self):
        stock = fake_package(Languages.PATHS); p = fake_package(Languages.PATHS)
        fw.strip_languages(p, {"en", "ko"})                                       # the emptied packs come first: room is freed before anything grows
        fw.add_file(p, "/nand/system/image/dw_x.bin", bytes(100))
        low, at, end = fw.install_walk(p, stock, 0)
        self.assertNotEqual(at, "/nand/system/image/dw_x.bin")                   # the new file fits in the room the packs left
        q = fake_package(Languages.PATHS); fw.add_file(q, "/nand/system/image/dw_x.bin", bytes(100))
        low, at, _ = fw.install_walk(q, stock, 0); self.assertLess(low, -99); self.assertEqual(at, "/nand/system/image/dw_x.bin")   # a full watch cannot take a new file

    def test_added_file_round_trips(self):
        import fwd
        p = fake_package(Languages.PATHS)
        fw.add_file(p, "/nand/system/image/dw_x.bin", b"\x01\x02" * 5000)
        self.assertEqual(p.pkt_head[70], len(Languages.PATHS) + 1)
        f = tempfile.NamedTemporaryFile(suffix=".bin", delete=False); f.write(p.to_bytes()); f.close()
        q = fwd.Package.load(f.name)                                               # count, offsets and every CRC agree
        self.assertEqual(q.raw("/nand/system/image/dw_x.bin"), b"\x01\x02" * 5000)
        self.assertEqual(bytes(q.entries[-1][:4]), bytes(q.entries[q.index["/nand/system/font/language_en.res"]][:4]))   # kind and attribute of a plain file

    def test_refused(self):
        p = fake_package(Languages.PATHS)
        with self.assertRaises(fw.Refused): fw.add_file(p, "/nand/system/font/language_en.res", b"x")
        with self.assertRaises(fw.Refused): fw.add_file(p, "/user/x.bin", b"x")


try:
    import numpy  # noqa: F401
    HAVE_NP = HAVE_PIL
except ImportError:
    HAVE_NP = False


@unittest.skipUnless(HAVE_NP, "numpy or Pillow not installed")
class Fx(unittest.TestCase):
    def test_helmets_rotate_on_a_fixed_axis(self):
        import gen_fit3_helmet as g
        for theme, (_, _, width, height) in enumerate(g.PORTRAITS):
            frames = [g.sprite(theme, i) for i in range(g.FRAMES)]
            self.assertEqual(len({frame.tobytes() for frame in frames}), 16)
            for frame in frames:
                left, top, right, bottom = frame.getchannel("A").getbbox()
                self.assertLessEqual(abs(left + right - width), 2)
                self.assertLessEqual(abs(top + bottom - height), 2)
                self.assertLessEqual(right, width)
                self.assertLessEqual(bottom, height)

    def test_marks_are_fixed_over_all_six_turns(self):
        import gen_fit3_helmet as g
        import numpy as np
        from PIL import Image
        frames = g.generate()
        with Image.open(g.PLATES) as source:
            for theme, (x, y, w, h) in enumerate(g.PORTRAITS):
                self.assertLessEqual(abs(2*x + w - 256), 1)
                self.assertLessEqual(abs(2*y + h - 194), 1)
                plate = source.crop((x, theme*g.PLATE_HEIGHT+y, x+w, theme*g.PLATE_HEIGHT+y+h))
                fixed = np.frombuffer(g.encode(plate), "<u2", offset=4).reshape(h, w)
                for frame in range(16):
                    alpha = np.asarray(g.sprite(theme, frame).getchannel("A"))[:h,:w]
                    actual = np.frombuffer(frames[g.name(theme, frame)], "<u2", offset=4).reshape(h, w)
                    np.testing.assert_array_equal(actual[alpha == 0], fixed[alpha == 0])

    def test_frames(self):
        import gen_fit3_fx as g, zlib
        a = g.generate()
        self.assertEqual(len(a), len(g.THEMES) * (g.FX_BOOT + g.FX_NOTE - 2) + 2)
        for t in range(len(g.THEMES)):
            for i in range(g.FX_BOOT): self.assertIn(g.name("b", t, i), a)
            for i in range(g.FX_NOTE): self.assertIn(g.name("n", t, i), a)
        for n, b in a.items():
            if b[0] == 10:
                self.assertEqual(len(b), 1028 + 256 * 402, n)
                continue
            self.assertEqual(len(b), 4 + 256 * 402 * 2, n)
            self.assertEqual(g.encode(g.decode(b)), b)
        packed = sum(len(zlib.compress(b, 9)) for b in a.values())
        self.assertTrue(6_700_000 < packed < 7_900_000, packed)                     # with the 3.8 MB of the rest (and the helmets): 10 MiB .. 12 MB
        self.assertEqual(g.generate()[g.name("n", 2, 3)], a[g.name("n", 2, 3)])     # deterministic

    def test_face_c_agrees(self):
        import gen_fit3_fx as g, re
        src = open(os.path.join(os.path.dirname(fw.SRC), "face.c"), encoding="utf-8").read()
        self.assertEqual(int(re.search(r"#define FX_BOOT (\d+)", src).group(1)), g.FX_BOOT)
        self.assertEqual(int(re.search(r"#define FX_NOTE (\d+)", src).group(1)), g.FX_NOTE)
        self.assertIn('"P:' + g.DEVICE_DIR + 'dw_"', src)
        h = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "gen_fit3_helmet.py"), encoding="utf-8").read()
        self.assertEqual(int(re.search(r"^FRAMES = (\d+)", h, re.M).group(1)), int(re.search(r"#define SPIN_FRAMES (\d+)", src).group(1)))
        names = re.search(r"HELMETS = \[([^]]*)\]", h).group(1)
        self.assertEqual(re.findall(r'"([A-Z ]+)"', names), re.findall(r'"([A-Z ]+)"', re.search(r"HELMET_NAME\[THEMES\] = \{([^}]*)\}", src).group(1)))


CLANG = next((c for c in ("/usr/bin/clang", "/usr/bin/cc", "/usr/bin/gcc") if os.path.exists(c)), None)


@unittest.skipUnless(HAVE_TK and CLANG, "fit3-toolkit or a C compiler for the PC not found")
class Wrap(unittest.TestCase):
    """fit3/fw/text.h (tx_convert, tx_wrap) compiled for the PC: scripts/test_fit3_wrap.c"""
    @classmethod
    def setUpClass(cls):
        import subprocess
        cls.exe = os.path.join(tempfile.mkdtemp(prefix="dw_wrap_"), "wrap")
        subprocess.run([CLANG, "-w", "-std=gnu11", "-I" + os.path.join(TK, "src", "watch"), "-o", cls.exe, os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_fit3_wrap.c")],
                       check=True, capture_output=True)

    def lines(self, *msgs):
        import subprocess
        out = subprocess.run([self.exe] + list(msgs), check=True, capture_output=True).stdout.decode("utf-8")
        res, cur = [], []
        for ln in out.splitlines():
            if ln == "--": res.append(cur); cur = []
            else: cur.append(ln.split("|", 1)[1])
        return res

    def px(self, t): return sum(24 if 0xac00 <= ord(c) <= 0xd7a3 or 0x3131 <= ord(c) <= 0x3163 else 14 for c in t)

    def test_words_stay_whole(self):
        (a, b, c, d) = self.lines("!엄마\t밥 먹었니? 똠얌꿍 뷁 ㅋㅋ ok", "!Kakao\tHello world this is a long message\nsecond line", ">VOX LINK UP", "!a\nb\t  x  \n\n y")
        self.assertEqual(a, ["엄마: 밥 먹었니?", "똠얌꿍 뷁 ㅋㅋ OK"])
        self.assertEqual(b, ["KAKAO: HELLO", "WORLD THIS IS A", "LONG MESSAGE", "SECOND LINE"])
        self.assertEqual(c, ["> VOX LINK UP"])
        self.assertEqual(d, ["A B: X", "Y"])

    def test_long_words_are_cut_at_the_line_end(self):
        (a, b) = self.lines("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123", "가나다라마바사아자차카타파하")
        self.assertEqual(a, ["ABCDEFGHIJKLMNOP", "QRSTUVWXYZ0123"])
        self.assertEqual(b, ["가나다라마바사아자", "차카타파하"])

    def test_every_line_fits(self):
        import random
        rnd = random.Random(3); words = ["가", "한글", "메시지가", "도착했습니다", "OK", "ㅋㅋㅋ", "A" * 25, "뷁" * 12, "x"]
        for _ in range(40):
            msg = "!" + rnd.choice(words) + "\t" + " ".join(rnd.choice(words) + ("\n" if rnd.random() < 0.1 else "") for _ in range(rnd.randrange(1, 14)))
            for ln in self.lines(msg)[0]: self.assertLessEqual(self.px(ln), 228, ln)


@unittest.skipUnless(HAVE_TK, "fit3-toolkit not found")
class Loader(unittest.TestCase):
    def test_build(self):
        blob, syms = fw.compile_loader(TK, tempfile.mkdtemp(prefix="dw_fw_test_"))
        self.assertLess(len(blob), 0xF3FC)
        self.assertLessEqual(len(blob), fw.LOADER_MAX)                          # its flash is also RAM initial values: within what a watch has installed
        self.assertEqual(syms["home_create"], 0x2c3a0524)                                    # first in the image
        t = syms["DW_TRAMP"] - 0x2c3a0524
        self.assertEqual(t % 4, 0)
        T = fw.TRAMP_BYTES
        for i in range(10):
            self.assertEqual(blob[t + T * i:t + T * i + 4], fw.PLACEHOLDER)
            self.assertFalse(any(blob[t + T * i + 4:t + T * (i + 1)]))


if __name__ == "__main__":
    unittest.main()
