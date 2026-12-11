#!/usr/bin/env python3
"""build_fit3_cleanup.py: a recovery package for a watch whose system partition is full.

    python3 -I scripts/build_fit3_cleanup.py <stock-aza3.bin> <out.bin> [--no-bluetooth-patches]

Why: the watch's own update log (/user/log/ota/ota0N.log) showed that the v0.5.0 install ran out of room in
/nand/system while it wrote its image files ("remain_space" fell from about 10 MB to 73 KB, then "crc check error"
on dw_n005.bin). The updater rolled the firmware back but left those 48 files (about 9.9 MB) in place, so every later
update, the stock one included, failed on its first resource file: "open /nand/system/version/version.ini error(-28)"
(no space left), shown on the watch as a failure at 25 %.

How: the updater deletes the file at each entry's path before it saves the entry ("file delete X", "file save X").
This package is the stock package plus one 4-byte entry for each of those 48 paths, placed before version.ini, so the
updater first replaces each large file with a tiny one and then installs the stock files with the room back. The main
image gets only the toolkit's two Bluetooth patches (no loader), so the watch can be flashed again from a phone or PC."""
import os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build_fit3_fw as B

# the files the failed v0.5.0 install left in /nand/system/image (its update log, in order)
LEFTOVER = (["dw_b%d%02d.bin" % (t, i) for t in range(3) for i in range(14)] + ["dw_n%03d.bin" % i for i in range(6)])
PLACEHOLDER = b"\0\0\0\0"


def build(stock, out, tk, bluetooth_patches=True):
    sys.path.insert(0, os.path.join(tk, "src", "firmware"))
    import fwd, build_package as bp
    p = fwd.Package.load(stock); raw = bytearray(p.raw(fwd.MAIN)); orig = bytes(raw)
    for vma, old, new in bp.SPP_PATCHES:
        if orig[bp.at(vma):bp.at(vma) + len(old)] != old: sys.exit("Bluetooth patch site %#x does not hold %s: not the stock package?" % (vma, old.hex()))
        if bluetooth_patches: raw[bp.at(vma):bp.at(vma) + len(new)] = new
    p.set_raw(fwd.MAIN, fwd.fix_main_crc(bytes(raw)))
    first_resource = min(i for path, i in p.index.items() if path.startswith("/nand/system/"))
    for name in LEFTOVER: B.add_file(p, "/nand/system/image/" + name, PLACEHOLDER)
    n = len(LEFTOVER); order = list(range(first_resource)) + list(range(len(p.entries) - n, len(p.entries))) + list(range(first_resource, len(p.entries) - n))
    p.entries = [p.entries[i] for i in order]; p.zips = [p.zips[i] for i in order]; p.crcs = [p.crcs[i] for i in order]
    p.index = {bytes(e[12:128]).split(b"\0")[0].decode(): i for i, e in enumerate(p.entries)}
    p.save(out)
    r = subprocess.run([sys.executable, "-I", os.path.join(tk, "src", "firmware", "validate_fwd.py"), out], capture_output=True, text=True)
    print(r.stdout.rstrip())
    if r.returncode: sys.exit("validate_fwd.py FAILED:\n" + r.stdout + r.stderr)
    print("order:", ", ".join(path.rsplit("/", 1)[1] for path in list(p.index)[:first_resource + n + 2]), "...")
    print("wrote %s %d bytes: stock + %d placeholders, Bluetooth patches %s" % (out, os.path.getsize(out), n, "applied" if bluetooth_patches else "none"))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2: sys.exit(__doc__)
    build(args[0], args[1], B.toolkit(None), "--no-bluetooth-patches" not in sys.argv)
