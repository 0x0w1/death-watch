#!/usr/bin/env bash
# 갤럭시 핏3 앱(fit3/vox.c)을 .f3x로 빌드한다. 워치에는 아무것도 보내지 않는다.
#
#   FIT3_TOOLKIT=~/src/fit3-toolkit scripts/build_fit3.sh            # → build/fit3/deathwatch.f3x
#   FIT3_TOOLKIT=... scripts/build_fit3.sh --install                  # + f3x_install.py install (F3_ADDR 필요, Linux/Windows만 확인됨)
#
# 필요: yksen/fit3-toolkit 체크아웃(코드를 읽어 본 것), arm-none-eabi-gcc/binutils, Python 3 + numpy + Pillow
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TK="${FIT3_TOOLKIT:-}"
if [[ -z "$TK" || ! -f "$TK/src/f3x/build_f3x.py" ]]; then
  echo "FIT3_TOOLKIT 에 yksen/fit3-toolkit 체크아웃 경로를 지정하세요." >&2
  echo "  git clone https://github.com/yksen/fit3-toolkit ~/src/fit3-toolkit" >&2
  exit 1
fi
command -v arm-none-eabi-gcc >/dev/null || { echo "arm-none-eabi-gcc 가 없습니다: brew install arm-none-eabi-gcc arm-none-eabi-binutils" >&2; exit 1; }

OUT="$ROOT/build/fit3/deathwatch.f3x"
mkdir -p "$(dirname "$OUT")"
python3 -I "$TK/src/f3x/build_f3x.py" "$ROOT/fit3/vox.c" "$OUT" --name "Death Watch" --icon "$ROOT/fit3/icon.png"
python3 -I "$TK/src/f3x/build_f3x.py" --check "$OUT"

if [[ "${1:-}" == "--install" ]]; then
  : "${F3_ADDR:?F3_ADDR=AA:BB:CC:DD:EE:FF 로 핏3의 블루투스 주소를 지정하세요}"
  python3 -I "$TK/src/device/f3x_install.py" install "$OUT"
fi
