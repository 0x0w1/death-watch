#!/usr/bin/env bash
# 순정 One UI Watch 홈으로 즉시 되돌린다. 앱은 지우지 않는다(지우려면 --uninstall).
#
#   scripts/restore_stock.sh
#   scripts/restore_stock.sh 192.168.0.10:41234
#   scripts/restore_stock.sh --uninstall
set -uo pipefail

PKG="com.astartes.voxterminal"
ADMIN="$PKG/.system.VoxDeviceAdminReceiver"
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
ADB="${ADB:-$SDK/platform-tools/adb}"

UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --uninstall) UNINSTALL=1 ;;
    -h|--help) sed -n '2,6p' "$0"; exit 0 ;;
    *) "$ADB" connect "$arg" >/dev/null; export ANDROID_SERIAL="$arg" ;;
  esac
done

# 1) 키오스크(기기 소유자·LockTask)였다면 해제하고 앱을 멈춘다
"$ADB" shell dpm remove-active-admin "$ADMIN" >/dev/null 2>&1 || true
"$ADB" shell am force-stop "$PKG"

# 2) 우리 앱이 아닌 홈 후보 중 삼성 것을 우선, 없으면 첫 번째
CANDIDATES="$("$ADB" shell cmd package query-activities --brief -a android.intent.action.MAIN -c android.intent.category.HOME \
  | tr -d ' \r' | grep '/' | grep -v "^$PKG/")"
STOCK="$(echo "$CANDIDATES" | grep -i samsung | head -1)"
[[ -z "$STOCK" ]] && STOCK="$(echo "$CANDIDATES" | head -1)"
if [[ -z "$STOCK" ]]; then
  echo "순정 홈을 찾지 못했다. 후보:"; echo "$CANDIDATES"; exit 1
fi

"$ADB" shell cmd package set-home-activity "$STOCK"
"$ADB" shell input keyevent KEYCODE_HOME
echo "STOCK HOME RESTORED -> $STOCK"

if [[ "$UNINSTALL" == 1 ]]; then
  "$ADB" uninstall "$PKG"
fi
