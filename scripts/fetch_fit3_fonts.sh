#!/usr/bin/env bash
# Downloads the two fonts the Fit3 firmware-mode font tables are made from (scripts/gen_fit3_fonts.py) into build/fonts/, pinned by URL and SHA-256.
# Both are SIL OFL 1.1 (third_party/JetBrainsMono-OFL.txt, third_party/FusionPixel-OFL.txt). Only the generated tables (fit3/fw/fonts.h) are committed.
#   scripts/fetch_fit3_fonts.sh          # make fit3-fonts runs it
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd); out="$here/../build/fonts"; mkdir -p "$out"
fetch() {   # url sha256 file
  if [[ -f "$out/$3" ]] && [[ "$(shasum -a 256 "$out/$3" | cut -d' ' -f1)" == "$2" ]]; then return; fi
  curl -fsSL -o "$out/$3.part" "$1"
  [[ "$(shasum -a 256 "$out/$3.part" | cut -d' ' -f1)" == "$2" ]] || { rm -f "$out/$3.part"; echo "fetch_fit3_fonts: $3 does not match its SHA-256" >&2; exit 1; }
  mv "$out/$3.part" "$out/$3"
}
fetch "https://raw.githubusercontent.com/google/fonts/2e05c1cf00a6e4f40a4b931600a90881c26e15cd/ofl/jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf" \
  48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda JetBrainsMono.ttf
fetch "https://github.com/TakWolf/fusion-pixel-font/releases/download/2026.11.10/fusion-pixel-font-12px-monospaced-ttf-v2026.11.10.zip" \
  2d13900c20b57a01c00eea13b1f050a96a3392d1db7fbf2b1b6b8aee59ca7859 fusion-pixel-12px-monospaced.zip
if [[ ! -f "$out/fusion-pixel-12px-monospaced-ko.ttf" ]]; then
  (cd "$out" && unzip -q -o fusion-pixel-12px-monospaced.zip fusion-pixel-12px-monospaced-ko.ttf)
fi
[[ "$(shasum -a 256 "$out/fusion-pixel-12px-monospaced-ko.ttf" | cut -d' ' -f1)" == d547e4caaff19088455c84c935842b355914bbd8fd46d848479b525f6d065042 ]] \
  || { echo "fetch_fit3_fonts: fusion-pixel-12px-monospaced-ko.ttf does not match its SHA-256" >&2; exit 1; }
echo "fonts in $out"
