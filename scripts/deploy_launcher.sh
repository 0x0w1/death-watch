#!/usr/bin/env bash
# Vox Terminal 런처를 빌드해 워치에 설치하고 기본 홈으로 바꾼다.
#
#   scripts/deploy_launcher.sh                    # 이미 adb 연결된 워치 1대
#   scripts/deploy_launcher.sh 192.168.0.10:41234 # Wi-Fi ADB로 연결 후 배포
#   scripts/deploy_launcher.sh --kiosk            # + 기기 소유자 지정(LockTask 키오스크)
#
# 되돌리기: scripts/restore_stock.sh
set -euo pipefail

PKG="com.astartes.voxterminal"
ACTIVITY="$PKG/.MainActivity"
LISTENER="$PKG/$PKG.service.VoxNotificationService"
ADMIN="$PKG/.system.VoxDeviceAdminReceiver"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
ADB="${ADB:-$SDK/platform-tools/adb}"

KIOSK=0
TARGET=""
for arg in "$@"; do
  case "$arg" in
    --kiosk) KIOSK=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) TARGET="$arg" ;;
  esac
done

say() { printf '\033[32m>>> %s\033[0m\n' "$*"; }

if [[ -n "$TARGET" ]]; then
  say "VOX LINK: adb connect $TARGET"
  "$ADB" connect "$TARGET"
  export ANDROID_SERIAL="$TARGET"
fi
"$ADB" wait-for-device

say "BUILD: :app:assembleDebug"
(cd "$ROOT" && ./gradlew -q :app:assembleDebug)

say "INSTALL"
"$ADB" install -r -t "$ROOT/app/build/outputs/apk/debug/app-debug.apk"

# 순서가 중요하다(에뮬레이터에서 확인): 홈을 바꾸면 시스템이 순정 홈(sysui)의 권한을 회수하며
# sysui를 재시작한다. 홈 지정 → 곧바로 이 앱 실행 → 몇 초 뒤 권한 부여 순서가 아니면
# sysui가 "Starting..." 오버레이(TrayInitializationOverlay)를 띄운 채 멈출 수 있다.
say "HOME >> $ACTIVITY"
"$ADB" shell cmd package set-home-activity "$ACTIVITY"
"$ADB" shell input keyevent KEYCODE_WAKEUP
"$ADB" shell am start -n "$ACTIVITY" >/dev/null
sleep 3

say "GRANT: notification listener"
"$ADB" shell cmd notification allow_listener "$LISTENER" || echo "  (실패: 워치 설정 > 알림 접근에서 직접 켜 주세요)"

SDK_INT="$("$ADB" shell getprop ro.build.version.sdk | tr -d '\r')"
if [[ "$SDK_INT" -ge 36 ]]; then HR_PERM="android.permission.health.READ_HEART_RATE"; else HR_PERM="android.permission.BODY_SENSORS"; fi
say "GRANT: $HR_PERM"
"$ADB" shell pm grant "$PKG" "$HR_PERM" || echo "  (실패: [SCAN]을 처음 누를 때 권한 창에서 허용하세요)"
"$ADB" shell pm grant "$PKG" android.permission.BLUETOOTH_CONNECT 2>/dev/null || true

if [[ "$KIOSK" == 1 ]]; then
  say "KIOSK: dpm set-device-owner $ADMIN"
  echo "  워치에 계정(구글·삼성)이 있으면 실패한다. 풀 때는 restore_stock.sh 가 기기 소유자를 해제한다."
  "$ADB" shell dpm set-device-owner "$ADMIN" || echo "  (기기 소유자 지정 실패: 일반 홈 런처로만 동작)"
fi

# 홈을 바꾼 직후 순정 시스템 UI가 "Starting..." 오버레이에 멈추는 경우가 있다(Wear OS 6 에뮬레이터에서 확인).
# 시스템 UI를 재시작해도 안 풀리고 재부팅해야 풀려서, 이 앱이 맨 앞에 없으면 재부팅한다.
sleep 2
FOCUS="$("$ADB" shell dumpsys window | grep mCurrentFocus | tr -d '\r')"
if [[ "$FOCUS" != *"$PKG"* ]]; then
  say "SYSTEM UI STALLED (${FOCUS##*u0 }) → REBOOT"
  "$ADB" reboot
  if [[ -n "$TARGET" ]]; then
    echo "  Wi-Fi ADB는 재부팅하면 끊긴다. 부팅이 끝나고 워치에 터미널이 뜨는지 확인하면 된다."
  else
    "$ADB" wait-for-device
    until [[ "$("$ADB" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" == "1" ]]; do sleep 2; done
    sleep 10
    "$ADB" shell dumpsys window | grep -q "mCurrentFocus.*$PKG" || "$ADB" shell input keyevent KEYCODE_HOME
  fi
fi

say "NOOSPHERE LINK ESTABLISHED. 되돌리기: scripts/restore_stock.sh"
