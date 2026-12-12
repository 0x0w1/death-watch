#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""build_fit3_fw.py: builds a Galaxy Fit3 firmware package whose watch face and app list are Death Watch (fit3/fw/home.c), from *your own* stock package R390XXU0AZA3.

    FIT3_TOOLKIT=~/src/fit3-toolkit scripts/build_fit3_fw.py --loader-only                     # compile the loader only (no stock package needed)
    FIT3_TOOLKIT=... scripts/build_fit3_fw.py stock-aza3.bin --analyze                          # what would be patched, and every check, without writing anything
    FIT3_TOOLKIT=... scripts/build_fit3_fw.py stock-aza3.bin build/fit3/deathwatch-fw.bin       # the package (then flash it with the toolkit's f3_flash.py)

Options: --no-fx (leave out the image files of scripts/gen_fit3_fx.py and scripts/gen_fit3_helmet.py, about 7.3 MB of the package), --no-menu (keep the stock app list), --languages en,ko (the default: keep only these language packs, about 14 MB of the 18 MB package are the other 64; `all` keeps
every pack; a missing pack makes the watch fall back to English), --no-bluetooth-patches (the final package: nobody in range can connect, and you cannot flash again from a PC without a reset),
--allow-external-refs (hook a function that other code also calls; refused by default).

What it changes in the main image (every old byte is checked first; nothing is written when something is not as expected):
  1. the loader (fit3/fw/home.c, linked at 0x2c3a0524) in the free flash, with the trampolines filled in
  2. for window 0x02 (watch face) and 0x07 (app list): a b.w at the entry of each of its record functions (create, post-enter, event, +0x28, destroy) to the matching wrapper of
     the loader. The stock prologue those 4 bytes overwrote is moved to the wrapper's trampoline (a bl is encoded again for its new address, an ldr from the literal pool keeps
     its constant in the trampoline) followed by a b.w back, so the stock function still runs when the wrapper calls it
     (FACE: STOCK, MENU: STOCK, safe mode). A prologue that is not position independent, a branch into the overwritten bytes, a function shared with another window, or another
     reference to a hooked function stops the build.
  3. the language packs not chosen with --languages are left out of the package, and the CRT animations (scripts/gen_fit3_fx.py) are added as files in /nand/system/image;
     the package must stay in the 10..40 MiB that fit3-toolkit f3_flash.py accepts
  4. the toolkit's two Bluetooth patches (unless --no-bluetooth-patches), the image CRC and every checksum of the package (fit3-toolkit fwd.py); the result is run through validate_fwd.py.
The toolkit (https://github.com/yksen/fit3-toolkit) is used as a library: fwd.py, build_package.py (addresses, Bluetooth patches, b.w encoding) and ui.h. Addresses: R390XXU0AZA3 only."""
import argparse, os, re, struct, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "fit3", "fw", "home.c")
LDS = os.path.join(ROOT, "fit3", "fw", "home.ld")
WINDOWS = ((0x02, "home", "watch face"), (0x07, "menu", "app list"))         # (window id, wrapper prefix, what it is); index = trampoline group
FNS = ("create", "post", "event", "x28", "destroy")                         # order of the record functions (fit3-toolkit build_package.WINDOW_FNS) = trampoline order
MUST_HOOK = ("create", "event")
TRAMP_BYTES = 24                                                            # = TR_WORDS * 2 in fit3/fw/home.c
PLACEHOLDER = struct.pack("<HH", 0x2000, 0x4770)                            # movs r0, #0; bx lr
BX_LR = bytes.fromhex("7047")


def toolkit(path):
    path = os.path.expanduser(path or os.environ.get("FIT3_TOOLKIT") or "~/src/fit3-toolkit")
    if not os.path.isfile(os.path.join(path, "src", "firmware", "build_package.py")):
        sys.exit("FIT3_TOOLKIT: no yksen/fit3-toolkit checkout at %s (git clone https://github.com/yksen/fit3-toolkit ~/src/fit3-toolkit)" % path)
    for d in ("firmware", "assets"): sys.path.insert(0, os.path.join(path, "src", d))
    return path


# ---------------- Thumb-2: lengths, what can be relocated, branches ----------------
u16 = lambda b, o: struct.unpack_from("<H", b, o)[0]
u32 = lambda b, o: struct.unpack_from("<I", b, o)[0]


def insn_len(hw): return 4 if (hw >> 11) in (0x1d, 0x1e, 0x1f) else 2


def ok16(hw):
    """a 16-bit instruction that does the same thing at another address (no PC-relative operand, no branch, no IT)"""
    if 0x4800 <= hw < 0x5000: return False                    # ldr rt, [pc, #imm]
    if 0x4700 <= hw < 0x4800: return False                    # bx / blx
    if 0x4400 <= hw < 0x4700:                                  # add / cmp / mov with high registers: not with pc
        rm, rdn = (hw >> 3) & 0xf, (hw & 7) | ((hw >> 4) & 8)
        return rm != 15 and rdn != 15
    if hw < 0x4400: return True                                # shifts, add/sub, mov/cmp/add/sub immediate, data processing
    if 0x5000 <= hw < 0xa000: return True                      # loads/stores (register, immediate, sp-relative)
    if 0xa800 <= hw < 0xb000: return True                      # add rd, sp, #imm (0xa000.. is adr: pc-relative)
    if 0xb000 <= hw < 0xb100: return True                      # add/sub sp, #imm
    if 0xb200 <= hw < 0xb300: return True                      # sxth, sxtb, uxth, uxtb
    if 0xb400 <= hw < 0xb600: return True                      # push
    return hw == 0xbf00                                        # nop


def ok32(hw1, hw2):
    rd = (hw2 >> 8) & 0xf
    if hw1 == 0xe92d: return True                              # push.w / stmdb sp!
    if hw1 == 0xed2d: return True                              # vpush
    if (hw1 & 0xfbff) in (0xf1ad, 0xf2ad, 0xf10d, 0xf20d): return rd == 13   # sub/add(w) sp, sp, #imm
    if (hw1 & 0xfff0) in (0xf8d0, 0xf8c0): return hw1 & 0xf != 15           # ldr.w / str.w rt, [rn, #imm12], rn != pc
    if (hw1 & 0xfbef) == 0xf04f: return rd not in (13, 15)                    # mov.w rd, #imm
    if (hw1 & 0xfbf0) in (0xf240, 0xf2c0): return rd not in (13, 15)          # movw / movt
    return False


class Refused(Exception): pass


def prologue(img, base, entry):
    """the whole instructions at `entry` that cover the 4 bytes a b.w overwrites (4 or 6 bytes), as a list of (kind, address, raw bytes, operand):
    "copy" (position independent: copied as is), "bl" (a call: encoded again at its new address, same target), "ldr" (ldr rt, [pc, #imm]: the constant it loads is
    read now and kept in the trampoline). Refused if an instruction depends on its address in any other way."""
    off, n, out = entry - base, 0, []
    while n < 4:
        at = entry + n; hw = u16(img, off + n)
        if insn_len(hw) == 2:
            if ok16(hw): out.append(("copy", at, h16(hw), None))
            elif 0x4800 <= hw < 0x5000:
                lit = ((at + 4) & ~3) + (hw & 0xff) * 4
                if not (base <= lit and lit + 4 <= base + len(img)): raise Refused("%#x: literal %#x outside the image" % (at, lit))
                out.append(("ldr", at, h16(hw), ((hw >> 8) & 7, u32(img, lit - base))))
            else: raise Refused("%#x: %04x cannot be moved (PC-relative, a branch or unknown)" % (at, hw))
            n += 2
        else:
            hw2 = u16(img, off + n + 2)
            bt = branch_target(hw, hw2, at)
            if ok32(hw, hw2): out.append(("copy", at, h16(hw, hw2), None))
            elif bt and bt[0] == "bl": out.append(("bl", at, h16(hw, hw2), bt[1]))
            else: raise Refused("%#x: %04x %04x cannot be moved (PC-relative, a branch or unknown)" % (at, hw, hw2))
            n += 4
    return out


def covered(pro): return sum(len(x[2]) for x in pro)


def assemble(pro, tramp, entry):
    """the trampoline at `tramp`: the prologue (moved), a b.w back to the rest of the stock function, then the constants of the moved literal loads (4-aligned)"""
    code, lits = bytearray(), []
    n = covered(pro)
    size = sum(4 if k in ("bl", "ldr") else len(r) for k, _, r, _ in pro) + 4                  # code incl. the b.w back
    lit_base = tramp + ((size + 3) & ~3)
    for kind, _, raw, arg in pro:
        at = tramp + len(code)
        if kind == "copy": code += raw
        elif kind == "bl": code += encode_bl(at, arg)
        else:
            rt, value = arg; lit = lit_base + 4 * len(lits); lits.append(value)
            imm = lit - ((at + 4) & ~3); assert 0 <= imm < 4096
            code += h16(0xf8df, rt << 12 | imm)                                                   # ldr.w rt, [pc, #imm]
    code += encode_b(tramp + len(code), entry + n)
    assert len(code) == size
    code += bytes(lit_base - tramp - len(code))
    for v in lits: code += struct.pack("<I", v)
    return bytes(code)


def h16(*hws): return struct.pack("<%dH" % len(hws), *hws)


def encode_b(src, dst):
    """Thumb-2 B.W (T4) from src to dst"""
    off = dst - (src + 4); assert off % 2 == 0 and -(1 << 24) <= off < (1 << 24), "b.w out of range"
    s = 1 if off < 0 else 0; off &= 0x1FFFFFF; i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = ~(i1 ^ s) & 1, ~(i2 ^ s) & 1
    return struct.pack("<HH", 0xF000 | (s << 10) | ((off >> 12) & 0x3FF), 0x9000 | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF))


def encode_bl(src, dst):
    """Thumb-2 BL (T1): like B.W but sets lr"""
    w = bytearray(encode_b(src, dst)); w[3] |= 0x40
    return bytes(w)


def sx(v, bits): return v - (1 << bits) if v & (1 << (bits - 1)) else v


def branch_target(hw1, hw2, at):
    """(kind, target) of the branch at `at` (hw2 None for a 16-bit one), or None. Kinds: b, bcond, cbz, b.w, bl, bcond.w"""
    if hw2 is None or insn_len(hw1) == 2:
        if 0xe000 <= hw1 < 0xe800: return "b", at + 4 + sx(hw1 & 0x7ff, 11) * 2
        if 0xd000 <= hw1 < 0xde00: return "bcond", at + 4 + sx(hw1 & 0xff, 8) * 2
        if hw1 & 0xf500 == 0xb100: return "cbz", at + 4 + (((hw1 >> 9) & 1) << 6 | ((hw1 >> 3) & 0x1f) << 1)
        return None
    if hw1 & 0xf800 != 0xf000: return None
    s = (hw1 >> 10) & 1; j1, j2 = (hw2 >> 13) & 1, (hw2 >> 11) & 1
    if hw2 & 0xd000 in (0x9000, 0xd000):                       # B.W T4, BL T1
        i1, i2 = ~(j1 ^ s) & 1, ~(j2 ^ s) & 1
        off = sx(s << 24 | i1 << 23 | i2 << 22 | (hw1 & 0x3ff) << 12 | (hw2 & 0x7ff) << 1, 25)
        return ("bl" if hw2 & 0x4000 else "b.w"), at + 4 + off
    if hw2 & 0xd000 == 0x8000 and (hw1 >> 6) & 0xf < 14:      # B<cond>.W T3
        off = sx(s << 20 | j2 << 19 | j1 << 18 | ((hw1 & 0x3f) << 12) | (hw2 & 0x7ff) << 1, 21)
        return "bcond.w", at + 4 + off
    return None


def scan(img, base, funcs, skip=()):
    """one pass over the image: for each function in `funcs` ({entry: bytes the hook overwrites}), the branches that land on it (calls from elsewhere) or inside its
    overwritten bytes (would break), and the words that hold its address (function pointers), except in the `skip` ranges (the window table). Instructions and data are
    not told apart, so a hit can be data that looks like a branch: each hit is printed, to be read with objdump before --allow-external-refs."""
    calls = {f: [] for f in funcs}; inside = {f: [] for f in funcs}; ptrs = {f: [] for f in funcs}
    lo = min(funcs); hi = max(f + n for f, n in funcs.items())
    want = {}
    for f in funcs:
        for v in (f | 1, (f | 1) - 0x20000000, f): want[v] = f
    for off in range(0, len(img) - 3, 2):
        at = base + off; hw1 = u16(img, off)
        bt = branch_target(hw1, u16(img, off + 2) if insn_len(hw1) == 4 else None, at)
        if bt and lo <= bt[1] < hi:
            for f, n in funcs.items():
                if bt[1] == f and not (f <= at < f + n): calls[f].append((at, bt[0]))
                elif f < bt[1] < f + n and not (f <= at < f + n):
                    tail = off >= 2 and insn_len(u16(img, off - 2)) == 4                     # could be the second half of a 32-bit instruction: not a branch then
                    inside[f].append((at, bt[0] + (" ?" if tail else "")))
        if off % 4 == 0:
            w = u32(img, off)
            if w in want and not any(a <= at < b for a, b in skip): ptrs[want[w]].append(at)
    return calls, inside, ptrs


# ---------------- the loader ----------------
def run(*a):
    r = subprocess.run(a, capture_output=True, text=True)
    if r.returncode: sys.exit("FAILED: %s\n%s%s" % (" ".join(a[:3]), r.stdout, r.stderr))
    return r.stdout


def compile_loader(tk, work):
    """fit3/fw/home.c -> (flat binary linked at the free flash, symbols)"""
    o, elf, out = (os.path.join(work, n) for n in ("home.o", "home.elf", "home.bin"))
    run("arm-none-eabi-gcc", "-mcpu=cortex-m4", "-mthumb", "-mfloat-abi=soft", "-Os", "-Wall", "-Werror", "-ffreestanding", "-fno-builtin", "-fno-pic", "-fno-stack-protector",
        "-fno-exceptions", "-fno-tree-loop-distribute-patterns", "-ffunction-sections", "-fdata-sections", "-I" + os.path.join(tk, "src", "watch"), "-c", SRC, "-o", o)
    run("arm-none-eabi-ld", "--gc-sections", "-T", LDS, "-o", elf, o)
    und = run("arm-none-eabi-nm", "-u", elf).strip()
    if und: sys.exit("undefined symbols (libc/libgcc are not available): " + und.replace("\n", " "))
    for ln in run("arm-none-eabi-size", "-A", elf).splitlines():
        p = ln.split()
        if len(p) >= 2 and p[0].startswith((".data", ".bss", ".noinit")) and int(p[1]): sys.exit("the loader must not have %s (%s bytes): keep state in the heap" % (p[0], p[1]))
    run("arm-none-eabi-objcopy", "-O", "binary", elf, out)
    syms = {l.split()[2]: int(l.split()[0], 16) & ~1 for l in run("arm-none-eabi-nm", elf).splitlines() if len(l.split()) == 3}
    with open(out, "rb") as fh: blob = fh.read()
    need = ["DW_TRAMP"] + ["%s_%s" % (p, f) for _, p, _ in WINDOWS for f in FNS]
    miss = [n for n in need if n not in syms]
    if miss: sys.exit("the loader lacks " + ", ".join(miss))
    return blob, syms


# ---------------- the package ----------------
def plan(raw, bp, syms, windows, allow_ext):
    """what to hook: [(window, fn name, entry, prologue bytes, wrapper, trampoline address)] and the notes to print. Raises Refused."""
    base = bp.BASE
    refs = {}
    for w in range(bp.WINDOW_COUNT):
        for _, off in bp.WINDOW_FNS:
            f = bp._fn(u32(raw, bp.at(bp.WINDOW_TABLE + w * 0x30 + off))); refs[f] = refs.get(f, 0) + 1
    hooks, notes = [], []
    for gi, (win, prefix, what) in enumerate(WINDOWS):
        if win not in windows: continue
        rec = bp.WINDOW_TABLE + win * 0x30
        for fi, (name, off) in enumerate(bp.WINDOW_FNS):
            assert name == FNS[fi], "fit3-toolkit WINDOW_FNS changed order: %r" % (bp.WINDOW_FNS,)
            f = bp._fn(u32(raw, bp.at(rec + off)))
            label = "window %#04x (%s) %s" % (win, what, name)
            if not f:
                if name in MUST_HOOK: raise Refused("%s: no function in the record" % label)
                notes.append("%s: none" % label); continue
            if bytes(raw[bp.at(f):bp.at(f) + 2]) == BX_LR and name not in MUST_HOOK:
                notes.append("%s %#x: already bx lr, left as is" % (label, f)); continue
            if refs[f] > 1:
                if name in MUST_HOOK: raise Refused("%s %#x is shared by %d window records" % (label, f, refs[f]))
                notes.append("%s %#x: shared by %d windows, left stock (runs on our screen too: check it)" % (label, f, refs[f])); continue
            pro = prologue(raw, base, f)
            hooks.append(dict(window=win, name=name, label=label, entry=f, prologue=pro, wrapper=syms["%s_%s" % (prefix, name)],
                              tramp=syms["DW_TRAMP"] + (gi * len(FNS) + fi) * TRAMP_BYTES))
    if not hooks: raise Refused("nothing to hook")
    calls, inside, ptrs = scan(raw, base, {h["entry"]: covered(h["prologue"]) for h in hooks}, skip=((bp.WINDOW_TABLE, bp.WINDOW_TABLE + bp.WINDOW_COUNT * 0x30),))
    bad = []
    for h in hooks:
        f = h["entry"]
        sure = [x for x in inside[f] if not x[1].endswith("?")]; maybe = [x for x in inside[f] if x[1].endswith("?")]
        if sure: bad.append("%s %#x: branches into its first bytes from %s" % (h["label"], f, ", ".join("%#x (%s)" % x for x in sure)))
        if maybe: notes.append("%s %#x: ignored, each is the second half of a 32-bit instruction there (check with objdump): %s" % (h["label"], f, ", ".join("%#x (%s)" % x for x in maybe)))
        ext = ["%#x (%s)" % x for x in calls[f]] + ["%#x (pointer)" % a for a in ptrs[f]]
        if ext:
            (notes if allow_ext else bad).append("%s %#x: also referenced from %s" % (h["label"], f, ", ".join(ext)))
    if bad:
        hint = "(read them with objdump; --allow-external-refs accepts the references, never a branch into the first bytes)"
        raise Refused("\n  ".join(["stopped:"] + bad + [hint]))
    return hooks, notes


def fill_trampolines(loader, loader_addr, hooks):
    loader = bytearray(loader)
    for h in hooks:
        o = h["tramp"] - loader_addr
        assert bytes(loader[o:o + 4]) == PLACEHOLDER and not any(loader[o + 4:o + TRAMP_BYTES]), "trampoline %#x is not the placeholder" % h["tramp"]
        code = assemble(h["prologue"], h["tramp"], h["entry"])
        assert len(code) <= TRAMP_BYTES, "trampoline of %#x too long (%d bytes)" % (h["entry"], len(code))
        loader[o:o + len(code)] = code
    return bytes(loader)


LANG_RE = re.compile(r"^/nand/system/font/language_([a-z]{2,3})(?:_r[A-Z]{2})?\.res$")
DEFAULT_LANGUAGES = "en,ko"


LANG_PLACEHOLDER = b"\0\0\0\0"    # what a dropped pack becomes on the watch (see strip_languages)


def strip_languages(p, keep):
    """empty the language packs (/nand/system/font/language_*.res) whose language code is not in `keep` (a set such as {"en", "ko"}; every regional variant of a
    code is kept, language_en_rUS with en). Returns the emptied paths.
    The updater installs only what a package carries and leaves every other file in /nand/system as it was, so leaving a pack out of the package does not free
    its room on the watch: v0.5.0 .. v0.8.2 left the 13 MB of packs there, ran out of space while writing the image files and failed (the watch's update log
    /user/log/ota/ota0N.log: 'remain_space' down to 73 KB, then 'open ... error(-28)' on every later update). The updater deletes the file at an entry's path
    before it saves the entry ('file delete X', 'file save X'), so each dropped pack stays in the package as a 4-byte file, which frees its room. The entries
    move to just after the firmware components, ahead of version.ini and every other file, so the room is free before anything else is written, even on a
    watch whose partition is full. A 4-byte pack fails the firmware's header read (0x2c2132c8: 24 bytes wanted, 'read file failed') and the firmware falls back
    to language_en.res (0x2c211c3c: 'set language %d failed, use default!'), so en must stay."""
    import fwd
    if "en" not in keep: raise Refused("--languages must keep en: the firmware falls back to language_en.res when a pack cannot be read")
    drop = [path for path in p.paths() if LANG_RE.match(path) and LANG_RE.match(path).group(1) not in keep]
    have = {LANG_RE.match(path).group(1) for path in p.paths() if LANG_RE.match(path)}
    if keep - have: raise Refused("no language pack for: %s" % ", ".join(sorted(keep - have)))
    if not drop: return []
    for path in drop: p.set_raw(path, LANG_PLACEHOLDER)
    first = min(i for path, i in p.index.items() if path.startswith("/nand/system/"))
    moved = [p.index[path] for path in drop]
    order = list(range(first)) + moved + [i for i in range(first, len(p.entries)) if i not in set(moved)]
    p.entries, p.zips, p.crcs = [p.entries[i] for i in order], [p.zips[i] for i in order], [p.crcs[i] for i in order]
    p.index = {bytes(e[12:128]).split(b"\0")[0].decode(): i for i, e in enumerate(p.entries)}
    return drop


def parse_languages(spec):
    """'en,ko' -> {'en', 'ko'}; 'all' -> None (keep every pack)"""
    if spec.strip().lower() == "all": return None
    codes = {c.strip().lower() for c in spec.split(",") if c.strip()}
    bad = [c for c in codes if not re.fullmatch(r"[a-z]{2,3}", c)]
    if bad or not codes: raise Refused("--languages: comma-separated language codes such as en,ko, or all (bad: %s)" % ", ".join(bad or [spec]))
    return codes


# The "free" flash 0x2c3a0524.. is the middle of the stock firmware's .data initialisers: the boot copies 0x2c3a03a4..0x2c3b6ff8 into RAM 0x200e7688..
# (image header +0x5c..+0x64), so the loader's bytes also become initial values of RAM variables. That was once blamed for the failed installs; the watch's
# update log showed the real cause (a full /nand/system, see strip_languages). The limit stays as a guard: no loader larger than this has been tested.
LOADER_MAX = 38996
HG_BLOB = os.path.join(ROOT, "fit3", "fw", "dw_hg.bin")                   # the Hangul tables of fit3/fw/face.c (scripts/gen_fit3_fonts.py)
FLASH_MIN, FLASH_MAX = 10 << 20, 40 << 20                              # what fit3-toolkit f3_flash.py accepts as a package ("a package is about 18 MB")
FX_TEMPLATE = "/nand/system/font/language_en.res"                         # the entry whose kind and attribute an added file takes (a plain file under /nand/system)


def add_file(p, path, raw, template=FX_TEMPLATE):
    """append a component: `raw` written to `path` on the watch, as a one-file deflate ZIP without a data descriptor (what the stock components are and fwd.py reads).
    The firmware's updater saves every component of the package at the path of its entry (strings of the stock updater: 'body type:%d ... buf[%s]', 'file save %s')."""
    import fwd, io, zipfile
    if path in p.index: raise Refused("%s is already in the package" % path)
    if len(path) > 115 or not path.startswith("/nand/system/"): raise Refused("bad path %s" % path)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        zi = zipfile.ZipInfo(path.rsplit("/", 1)[1], date_time=(2026, 1, 1, 0, 0, 0)); zi.compress_type = zipfile.ZIP_DEFLATED; zi.create_system = 0
        z.writestr(zi, raw, compresslevel=9)
    zb = b.getvalue(); assert u16(zb, 6) & 8 == 0, "data descriptor"
    e = bytearray(p.entries[p.index[template]]); e[12:128] = path.encode().ljust(116, b"\0")
    p.entries.append(e); p.zips.append(zb); p.crcs.append(fwd.p32(fwd.crc32(raw))); p.index[path] = len(p.entries) - 1
    head = bytearray(p.pkt_head); head[70] = len(p.entries); p.pkt_head = bytes(head)


CACHE = os.path.join(ROOT, "build", "fit3", "cache")                      # rendered helmets, reused while scripts/gen_fit3_helmet.py is unchanged


def image_theme(name):
    """the theme digit of an image file name: dw_<kind><theme><nn>.bin"""
    return int(name[4])


def add_fx(p, themes=None):
    """the image files of fit3/fw/face.c in /nand/system/image/: the CRT animations (scripts/gen_fit3_fx.py) and the turning helmets
    (scripts/gen_fit3_helmet.py); returns (count, bytes on the watch)"""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import gen_fit3_fx, gen_fit3_helmet
    frames = dict(gen_fit3_fx.generate()); frames.update(gen_fit3_helmet.generate(CACHE))
    if themes is not None: frames = {n: b for n, b in frames.items() if image_theme(n) in themes}   # a test package: only these themes
    for n, raw in sorted(frames.items()): add_file(p, gen_fit3_fx.DEVICE_DIR + n, raw)
    return len(frames), sum(len(b) for b in frames.values())


# Room in /nand/system: installing the stock files left about 10 MB free (the update log of v0.5.0: 'remain_space:10076688' while it replaced the stock
# language packs). A package may grow the partition by at most this much over the stock layout, which leaves 2 MB for the updater's own work.
SYSTEM_GROWTH_MAX = 8 << 20


def system_growth(package, stock):
    """bytes the package adds to /nand/system over the stock layout: every resource file at its unpacked size, less what the stock file at the same path held
    (a file the package does not carry keeps its stock size on the watch, so it counts zero)"""
    import fwd
    old = {path: fwd.zip_usize(stock.zips[i]) for path, i in stock.index.items() if fwd.u16(stock.entries[i], 0) == 0}
    return sum(fwd.zip_usize(package.zips[i]) - old.get(path, 0) for path, i in package.index.items() if fwd.u16(package.entries[i], 0) == 0)


SYSTEM_FREE = 10076688           # free bytes in /nand/system with the stock files installed (the update log: 'remain_space:10076688')
SYSTEM_RESERVE = 2 << 20         # left free at every step of an install on a watch in the stock state
# what the failed v0.5.0 install left in /nand/system/image (its update log): a watch in this state had 0 bytes free
V050_LEFTOVER = {"/nand/system/image/" + n: 205828 for n in ["dw_b%d%02d.bin" % (t, i) for t in range(3) for i in range(14)] + ["dw_n%03d.bin" % i for i in range(6)]}


def install_walk(package, stock, free, extra=None):
    """replays the updater over /nand/system in package order ('file delete X', 'file save X' compressed, then unpacked in place) from `free` bytes free, with
    the stock files and `extra` {path: size} on the watch; -> (lowest free bytes at any step, the path where it happened, free bytes at the end)"""
    import fwd
    files = {path: fwd.zip_usize(stock.zips[i]) for path, i in stock.index.items() if fwd.u16(stock.entries[i], 0) == 0}
    files.update(extra or {}); low, at = free, None
    for path, i in package.index.items():
        if fwd.u16(package.entries[i], 0): continue
        free += files.get(path, 0); size = fwd.zip_usize(package.zips[i])
        if free - max(size, len(package.zips[i])) < low: low, at = free - max(size, len(package.zips[i])), path
        free -= size; files[path] = size
    return low, at, free


def check_system_space(package, stock):
    """the mandatory space check of every package (AGENTS.md): growth over stock, and the install replayed on a stock-state watch and on a full one"""
    growth = system_growth(package, stock)
    if growth > SYSTEM_GROWTH_MAX:
        raise Refused("the watch's /nand/system would grow by %d bytes over the stock layout (at most %d: about 10 MB is free there)" % (growth, SYSTEM_GROWTH_MAX))
    low, at, end = install_walk(package, stock, SYSTEM_FREE)
    if low < SYSTEM_RESERVE:
        raise Refused("on a stock-state watch /nand/system would fall to %d bytes free at %s (keep %d): put the entries that free room first" % (low, at, SYSTEM_RESERVE))
    full_low, full_at, full_end = install_walk(package, stock, 0, V050_LEFTOVER)
    if full_low < 0:
        raise Refused("on a full watch (the v0.5.0 leftovers) the install would need %d more bytes at %s" % (-full_low, full_at))
    return growth, low, end, full_end


def build(stock, out, tk, windows, bluetooth_patches, allow_ext, analyze, languages=None, fx=True, fx_themes=None):
    import fwd, build_package as bp
    work = tempfile.mkdtemp(prefix="dw_fw_")
    loader, syms = compile_loader(tk, work)
    p = fwd.Package.load(stock); raw = bytearray(bp.check_stock(p)); orig = bytes(raw)
    try:
        hooks, notes = plan(orig, bp, syms, windows, allow_ext)
    except Refused as e:
        sys.exit("refused: %s" % e)
    # R390XXU0AZA3 phone-message presentation on LCD wake and live delivery.
    # Only replace the GUI request. Stock storage, wake policy and other alerts stay in place.
    if 0x02 in windows:
        for site in (0x2c14bd00, 0x2c21f13c):
            offset = bp.at(site)
            if orig[offset:offset + 4] != encode_bl(site, 0x2c225198):
                sys.exit("unexpected stock popup request at %#x" % site)
            raw[offset:offset + 4] = encode_bl(site, syms["message_popup"])
    lend = bp.FREE_START + len(loader)
    if lend > bp.FREE_END: sys.exit("the loader (%d bytes) does not fit the free flash (%d bytes)" % (len(loader), bp.FREE_END - bp.FREE_START))
    if len(loader) > LOADER_MAX:
        sys.exit("refused: the loader is %d bytes, more than the %d a watch has installed (its flash is also RAM initial values: see LOADER_MAX)" % (len(loader), LOADER_MAX))
    if any(orig[bp.at(bp.FREE_START):bp.at(lend)]): sys.exit("the free flash %#x..%#x is not empty: not a stock image?" % (bp.FREE_START, lend))
    print("loader: %d bytes at %#x..%#x (%d of %d bytes of free flash)" % (len(loader), bp.FREE_START, lend, len(loader), bp.FREE_END - bp.FREE_START))
    for h in hooks:
        print("  %-42s %#x -> b.w %#x; prologue %s -> trampoline %#x" % (h["label"], h["entry"], h["wrapper"], " ".join("%s:%s" % (k, r.hex()) for k, _, r, _ in h["prologue"]), h["tramp"]))
    for n in notes: print("  note: " + n)
    stock_pkg = fwd.Package.load(stock)
    before = sum(len(z) for z in p.zips)
    try:
        dropped = strip_languages(p, languages) if languages is not None else []
    except Refused as e:
        sys.exit("refused: %s" % e)
    kept = sorted(path.rsplit("/", 1)[1] for path in p.paths() if LANG_RE.match(path))
    print("language packs: %d kept (%s), %d emptied to free their room on the watch, %d -> %d bytes of components" % (len(kept) - len(dropped), ", ".join(k for k in kept if "/nand/system/font/" + k not in dropped), len(dropped), before, sum(len(z) for z in p.zips)))
    add_file(p, "/nand/system/image/dw_hg.bin", open(HG_BLOB, "rb").read())   # always: the log shows Hangul with it
    if fx:
        n, raw_bytes = add_fx(p, fx_themes)
        print("image files (CRT animations, helmets): %d in /nand/system/image (%d bytes on the watch), %d bytes of components now" % (n, raw_bytes, sum(len(z) for z in p.zips)))
    try:
        growth, low, end, full_end = check_system_space(p, stock_pkg)
    except Refused as e:
        sys.exit("refused: %s" % e)
    print("/nand/system on the watch: %+d bytes over the stock layout (at most %d); install replayed from %d free: lowest %d, end %d; from a full watch: end %d"
          % (growth, SYSTEM_GROWTH_MAX, SYSTEM_FREE, low, end, full_end))
    if analyze: print("analysis only: nothing written"); return
    loader = fill_trampolines(loader, bp.FREE_START, hooks)
    raw[bp.at(bp.FREE_START):bp.at(lend)] = loader
    for h in hooks: raw[bp.at(h["entry"]):bp.at(h["entry"]) + 4] = encode_b(h["entry"], h["wrapper"])
    for vma, old, new in bp.SPP_PATCHES:
        if orig[bp.at(vma):bp.at(vma) + len(old)] != old: sys.exit("Bluetooth patch site %#x does not hold %s: already patched?" % (vma, old.hex()))
        if bluetooth_patches: raw[bp.at(vma):bp.at(vma) + len(new)] = new
    p.set_raw(fwd.MAIN, fwd.fix_main_crc(bytes(raw)))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    data = p.to_bytes()
    if not FLASH_MIN <= len(data) <= FLASH_MAX:
        sys.exit("the package would be %d bytes: fit3-toolkit f3_flash.py takes %d to %d bytes only (add the animations, keep more languages, or --languages all)" % (len(data), FLASH_MIN, FLASH_MAX))
    p.save(out)
    print("Bluetooth patches: %s" % ("applied (anyone in range can connect: rebuild with --no-bluetooth-patches when you are done)" if bluetooth_patches else "none"))
    r = subprocess.run([sys.executable, "-I", os.path.join(tk, "src", "firmware", "validate_fwd.py"), out], capture_output=True, text=True)
    print(r.stdout.rstrip())
    if r.returncode: sys.exit("validate_fwd.py FAILED:\n" + r.stdout + r.stderr)
    print("wrote", out, os.path.getsize(out), "bytes")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("stock", nargs="?", help="your stock package R390XXU0AZA3 (stock-aza3.bin)")
    ap.add_argument("out", nargs="?", help="the package to write")
    ap.add_argument("--toolkit", help="fit3-toolkit checkout (default $FIT3_TOOLKIT or ~/src/fit3-toolkit)")
    ap.add_argument("--loader-only", action="store_true", help="compile the loader and print its symbols; no stock package needed")
    ap.add_argument("--analyze", action="store_true", help="run every check and print the plan; write nothing")
    ap.add_argument("--no-menu", action="store_true", help="keep the stock app list (only the watch face is replaced)")
    ap.add_argument("--no-bluetooth-patches", action="store_true", help="leave the stock Bluetooth behaviour (the final package)")
    ap.add_argument("--languages", default=DEFAULT_LANGUAGES, help="language packs to keep, comma-separated codes with all their regional variants (default %(default)s; en is required), or all")
    ap.add_argument("--no-fx", action="store_true", help="leave out the CRT animation files (the package may then be too small for f3_flash.py)")
    ap.add_argument("--fx-themes", help="only the image files of these themes, comma-separated digits (a test package: few new files on the watch)")
    ap.add_argument("--allow-external-refs", action="store_true", help="hook functions that other code also references (read them first)")
    a = ap.parse_args()
    tk = toolkit(a.toolkit)
    if a.loader_only:
        blob, syms = compile_loader(tk, tempfile.mkdtemp(prefix="dw_fw_"))
        print("loader: %d bytes" % len(blob))
        for n in ["DW_TRAMP"] + ["%s_%s" % (p, f) for _, p, _ in WINDOWS for f in FNS]: print("  %-14s %#x" % (n, syms[n]))
        return
    if not a.stock or not (a.out or a.analyze): ap.error("stock and out are required (or --analyze, or --loader-only)")
    try:
        languages = parse_languages(a.languages)
    except Refused as e:
        ap.error(str(e))
    fx_themes = None
    if a.fx_themes:
        try: fx_themes = {int(x) for x in a.fx_themes.split(",") if x.strip()}
        except ValueError: ap.error("--fx-themes: comma-separated theme digits such as 0 or 0,1")
    build(a.stock, a.out, tk, {0x02} | (set() if a.no_menu else {0x07}), not a.no_bluetooth_patches, a.allow_external_refs, a.analyze, languages, not a.no_fx, fx_themes)


if __name__ == "__main__":
    main()
