#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""gen_fit3_hangul.py: the Hangul bitmap font of the Fit3 firmware mode (fit3/fw/hangul_font.h), made from Galmuri Mono 11 (SIL OFL 1.1, third_party/Galmuri-OFL.txt).

    python3 -I scripts/gen_fit3_hangul.py            # writes fit3/fw/hangul_font.h (needs Pillow)
    python3 -I scripts/gen_fit3_hangul.py --check    # exit 1 when the committed header is not what this script makes

Every one of the 11,172 Hangul syllables (U+AC00..U+D7A3) and the 51 compatibility jamo (U+3131..U+3163) is kept exactly, pixel for pixel, as Galmuri draws it at its native 12 px:
11 rows of 12 dots. The table is small enough for the free flash (about 30 KB instead of 120 KB for plain glyphs) because a syllable is stored as two halves:
  - rows 1..6, the top: one of the few tops (at most 8) that its initial and vowel (L, V) take, chosen by 3 bits of HG_SYL
  - rows 7..11, the bottom: one of the few bottoms (at most 16) that its vowel and final (V, T) take, chosen by 4 bits of HG_SYL
and each row of a half is an index into HG_ROWS (all the distinct 12-dot rows). fit3/vox.c (hg_rows) reads it back; decode() below is the same algorithm."""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TTF = os.path.join(ROOT, "app", "src", "main", "res", "font", "galmuri_mono11.ttf")
OUT = os.path.join(ROOT, "fit3", "fw", "hangul_font.h")
SIZE, W, TOP, ROWS = 12, 12, 6, 11                        # px size, dots per row, rows in the top half, rows kept (1..11 of the 12 px em; row 0 is always empty)
S0, NS, NL, NV, NT = 0xAC00, 11172, 19, 21, 28
J0, NJ = 0x3131, 51


def render(ttf=TTF):
    """{code point: 11 rows}, row bit 11 = the leftmost dot"""
    from PIL import ImageFont
    f = ImageFont.truetype(ttf, SIZE); out = {}
    for cp in list(range(S0, S0 + NS)) + list(range(J0, J0 + NJ)):
        ch = chr(cp); m = f.getmask(ch, mode="1"); w, h = m.size; x0, y0 = f.getbbox(ch)[:2]
        em = [0] * SIZE
        for y in range(h):
            for x in range(w):
                if m.getpixel((x, y)):
                    X, Y = x0 + x, y0 + y
                    if not (0 <= X < W and 0 <= Y < SIZE): raise SystemExit("U+%04X: a dot at (%d, %d) is outside the 12 x 12 em" % (cp, X, Y))
                    em[Y] |= 1 << (W - 1 - X)
        if em[0]: raise SystemExit("U+%04X uses row 0" % cp)
        out[cp] = tuple(em[1:])
    return out


def build(glyphs):
    rows, tops, bots = {}, {}, {}
    rid = lambda r: rows.setdefault(r, len(rows))
    for cp in sorted(glyphs):
        for r in glyphs[cp]: rid(r)
    if len(rows) > 256: raise SystemExit("%d distinct rows: more than a byte can index" % len(rows))
    lv_tops = [[] for _ in range(NL * NV)]; vt_bots = [[] for _ in range(NV * NT)]; syl = []
    for s in range(NS):
        g = glyphs[S0 + s]; lv, v, t = s // NT, s // NT % NV, s % NT
        top = tops.setdefault(tuple(rows[r] for r in g[:TOP]), len(tops))
        bot = bots.setdefault(tuple(rows[r] for r in g[TOP:]), len(bots))
        a, b = lv_tops[lv], vt_bots[v * NT + t]
        if top not in a: a.append(top)
        if bot not in b: b.append(bot)
        ta, tb = a.index(top), b.index(bot)
        if ta > 7 or tb > 15: raise SystemExit("U+%04X: top %d / bottom %d do not fit 3 + 4 bits" % (S0 + s, ta, tb))
        syl.append(ta | tb << 3)
    jamo = [tuple(rows[r] for r in glyphs[J0 + j]) for j in range(NJ)]
    starts = lambda lists: [sum(len(x) for x in lists[:i]) for i in range(len(lists) + 1)]
    return dict(rows=sorted(rows, key=rows.get), tops=sorted(tops, key=tops.get), bots=sorted(bots, key=bots.get),
                lv_start=starts(lv_tops), lv_top=[x for a in lv_tops for x in a], vt_start=starts(vt_bots), vt_bot=[x for b in vt_bots for x in b], syl=syl, jamo=jamo)


def decode(t, cp):
    """the 11 rows of a code point from the tables, as fit3/vox.c hg_rows does it; None when the font has no glyph"""
    if S0 <= cp < S0 + NS:
        s = cp - S0; b = t["syl"][s]; lv, v, tt = s // NT, s // NT % NV, s % NT
        top = t["tops"][t["lv_top"][t["lv_start"][lv] + (b & 7)]]; bot = t["bots"][t["vt_bot"][t["vt_start"][v * NT + tt] + (b >> 3)]]
        return tuple(t["rows"][i] for i in top + bot)
    if J0 <= cp < J0 + NJ: return tuple(t["rows"][i] for i in t["jamo"][cp - J0])
    return None


def table_bytes(t):
    return (2 * len(t["rows"]) + TOP * len(t["tops"]) + (ROWS - TOP) * len(t["bots"]) + 2 * (len(t["lv_start"]) + len(t["lv_top"]) + len(t["vt_start"]) + len(t["vt_bot"]))
            + len(t["syl"]) + ROWS * len(t["jamo"]))


def emit(t):
    def arr(ctype, name, vals, per=24, fmt="%d"):
        s = ["static const %s %s[%d] = {" % (ctype, name, len(vals))]
        for i in range(0, len(vals), per): s.append("    " + ", ".join(fmt % v for v in vals[i:i + per]) + ",")
        return s + ["};"]
    def arr2(ctype, name, rows, n):
        s = ["static const %s %s[%d][%d] = {" % (ctype, name, len(rows), n)]
        for i in range(0, len(rows), 8): s.append("    " + " ".join("{%s}," % ",".join(str(x) for x in r) for r in rows[i:i + 8]))
        return s + ["};"]
    L = ["/* generated by scripts/gen_fit3_hangul.py from Galmuri Mono 11: do not edit. %d bytes of tables." % table_bytes(t),
         " * Glyphs: Galmuri, Copyright (c) 2019-2025 Lee Minseo (quiple@quiple.dev), SIL Open Font License 1.1 (third_party/Galmuri-OFL.txt).",
         " * 11,172 Hangul syllables U+AC00..U+D7A3 and 51 compatibility jamo U+3131..U+3163, 11 rows of 12 dots each (bit 11 = left), exactly as Galmuri draws them at 12 px. */",
         "#define HG_TOP_ROWS %d" % TOP, "#define HG_GLYPH_ROWS %d" % ROWS, "#define HG_DOTS %d" % W]
    L += arr("u16", "HG_ROWS", t["rows"], 16, "0x%03x")
    L += arr2("u8", "HG_TOP", t["tops"], TOP)
    L += arr2("u8", "HG_BOT", t["bots"], ROWS - TOP)
    L += arr("u16", "HG_LV_START", t["lv_start"]); L += arr("u16", "HG_LV_TOP", t["lv_top"])
    L += arr("u16", "HG_VT_START", t["vt_start"]); L += arr("u16", "HG_VT_BOT", t["vt_bot"])
    L += arr("u8", "HG_SYL", t["syl"], 32)
    L += arr2("u8", "HG_JAMO", t["jamo"], ROWS)
    return "\n".join(L) + "\n"


def main(argv):
    glyphs = render(); t = build(glyphs)
    bad = [cp for cp in glyphs if decode(t, cp) != glyphs[cp]]
    if bad: raise SystemExit("not lossless: %d glyphs differ, first U+%04X" % (len(bad), bad[0]))
    text = emit(t)
    if "--check" in argv:
        same = os.path.isfile(OUT) and open(OUT, encoding="utf-8").read() == text
        print("%s: %s" % (os.path.relpath(OUT, ROOT), "up to date" if same else "OUT OF DATE (run scripts/gen_fit3_hangul.py)")); return 0 if same else 1
    with open(OUT, "w", encoding="utf-8") as fh: fh.write(text)
    print("wrote %s: %d glyphs, %d rows, %d tops, %d bottoms, %d bytes of tables" % (os.path.relpath(OUT, ROOT), len(glyphs), len(t["rows"]), len(t["tops"]), len(t["bots"]), table_bytes(t)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
