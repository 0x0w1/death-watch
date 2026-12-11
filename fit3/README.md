# 갤럭시 핏3 — Death Watch VOX 터미널

갤럭시 핏3(SM-R390)용 터미널 앱입니다. 비공식 도구 [yksen/fit3-toolkit](https://github.com/yksen/fit3-toolkit)의 Application Hub 위에서 `.f3x` 네이티브 앱으로 돕니다.

> **실험 단계입니다.** 펌웨어를 플래싱하면 워치가 못 쓰게 될 수 있습니다. 시작하기 전에 toolkit의 `README.md`와 `docs/legal.md`를 읽고, 순정 펌웨어를 따로 보관해 두세요.

> 시계 화면과 앱 목록 자체를 바꾸려면 펌웨어 모드를 보세요: [fw/README.md](fw/README.md) (실험 단계).

## 동작

- Hub에서 열면 256×402 전체 화면 코지테이터·복스 터미널이 뜹니다. **기본값으로 화면 항상 켜짐(`ON`)**이 활성화되어(`wm_set_screen_off_disabled(1)` + `wm_touch_keepalive()`) 실행 중 화면이 꺼지지 않으며, 앱을 나가면 원래 화면 꺼짐 정책으로 자동 복구됩니다.
- **상단 상태바**: `PWR<N>% STP<걸음> HR<심박>` — 배터리(`0x2c0eacd8`), 오늘 걸음 수(`0x2c0c8d78`), 마지막으로 잰 심박(`0x2c0cf3d0`)을 표시합니다. 아직 잰 심박이 없으면 `HR--`입니다.
- **3개 모드** (좌상단 키로 순환):
  - **VOX (기본 워치페이스 + 터미널)**: 대형 `HH:MM:SS` 실시간 시계(`rtc_get_time`), 진영 이름, 4행 실시간 VOX 터미널(5초마다 알림 수신 + 3연속 진동), `PING`(워해머 40K 데모 수신), `CLR`(로그 비우기).
  - **CHRONO (스톱워치 & 카운트다운)**: 대형 `MM:SS` 표시, `GO`/`STOP` 시작·정지, `SET`으로 스톱워치 / 1·3·5·10·25분(뽀모도로) 프리셋 순환(길게 누르면 리셋). 카운트다운 종료 시 강한 3연속 진동과 `[CHRONO] TIME UP!` 출력.
  - **TALLY (전술 카운터)**: 대형 4자리 카운터, `+1`/`-1`(길게 누르면 0으로 리셋), `/user/deathwatch.sav` 영구 저장.
- **하단 공용 키 (모든 모드)**:
  - `THEME`: Mechanicus(녹색) · Imperial Guard(호박색) · Inquisition(적색) 전환 및 저장. 원색 대신 채도를 낮춘 색입니다. 펌웨어 모드는 챕터 테마를 씁니다([fw/README.md](fw/README.md#챕터-테마)).
  - `VIB`: 핏3 내장 진동 패턴 `#1..#12` 순환 테스트.
  - `ON` / `AUTO`: 화면 항상 켜짐 토글 및 저장.

## 워치 앱(Wear OS)과 다른 점

toolkit 문서와 코드로 확인한 제약입니다.

| 항목 | 핏3에서 |
| --- | --- |
| UI 전체 교체 | 안 됩니다. Hub에서 연 동안만 전체 화면이고, 측면 키를 누르면 순정 워치페이스로 갑니다. 부팅 때 실행되는 코드도 없습니다. 앱을 닫으면 Hub가 앱 코드를 메모리에서 지우기 때문에, `lv_layer_top()`에 화면을 남겨 두는 방식은 쓰면 안 됩니다 |
| 진동 | 펌웨어에 있는 80가지 진동 패턴 중 하나를 고르는 `motor_once(id)`만 씁니다. 15ms짜리 진동은 없고, 1번이 80ms입니다. 그래서 글자마다가 아니라 최소 150ms 간격으로 울립니다. 사용자의 진동 설정을 따릅니다 |
| 소리 | 핏3에는 스피커가 없어서 비프음이 없습니다 |
| 글꼴 | 펌웨어에 든 Roboto(ASCII 전용)만 씁니다. 픽셀 폰트는 넣지 않았고, toolkit 문서도 직접 불러오지 말라고 합니다. Hub 앱에서는 한글 알림이 글자마다 `?`로 표시됩니다(없는 글자를 그리면 워치가 멈출 수 있어 거르고, 한글 글꼴은 4 KB에 들어가지 않습니다). **펌웨어 모드에서는 한글이 그대로 나옵니다**: [fw/README.md](fw/README.md#글꼴) |
| 심박·걸음수 | 순정 이미지를 분석해 찾은 함수로 읽습니다(아래 [걸음 수와 심박](#걸음-수와-심박)). 심박은 측정이 끝난 뒤의 마지막 값이라 측정 중에는 바로 바뀌지 않습니다. 현재 시각(`0x2c0cb8f4`)과 배터리(`0x2c0eacd8`)도 연동합니다 |
| 펌웨어 | **R390XXU0AZA3 한 버전만** 됩니다. 함수 주소가 이 빌드에 고정돼 있습니다 |

## 걸음 수와 심박

toolkit 문서에는 아직 없는 함수라, R390XXU0AZA3 순정 이미지를 디스어셈블해서 찾았습니다(2026-12-11). 실기기에서 값을 확인하기 전까지는 가정입니다.

| 값 | 함수 | 근거 |
| --- | --- | --- |
| 마지막 심박 | `0x2c0cf3d0(buf)`: 12바이트를 채우고 `+6` 바이트가 심박 | 이 값을 저장하는 함수가 `srv gui last hr:%d` 로그를 남기고, 순정 건강 화면 코드(`0x2c1df5b8`, `0x2c1df60c`)가 이 함수로 심박을 읽습니다 |
| 오늘 걸음 수 | `0x2c0c8d78()`: 동기화된 하루 기준값(`0x20107df8`, `[dailyAct]total step` 로그)에 만보기의 현재 값(뮤텍스 안에서 읽음)을 더한 값 | 하루 활동 요약 계산이 오늘 몫으로 이 함수를 부릅니다. 자정에 0으로 돌아가는지는 실기기에서 확인해야 합니다 |

측정 중인 심박(`0x2c0cf38c`)도 찾았지만, `.f3x`를 4 KB 아래로 유지하려고 쓰지 않습니다.

## 빌드

```sh
git clone https://github.com/yksen/fit3-toolkit ~/src/fit3-toolkit     # 코드를 먼저 읽어 보세요
brew install arm-none-eabi-gcc arm-none-eabi-binutils
FIT3_TOOLKIT=~/src/fit3-toolkit scripts/build_fit3.sh                 # → build/fit3/deathwatch.f3x
```

## 워치에 올리기

toolkit의 절차를 그대로 따릅니다. 아래는 순서만 적은 것이고, 자세한 내용은 toolkit의 `docs/howto.md`에 있습니다.

1. 워치 펌웨어가 정확히 **R390XXU0AZA3**인지 확인합니다(밴드 설정 → 밴드 정보 → 소프트웨어 정보).
2. toolkit Android 앱(또는 `build_firmware.py` + `f3_flash.py`)으로 Hub가 들어간 펌웨어를 만들어 플래싱합니다. **처음 플래싱할 때는 워치를 초기화해야 합니다.**
3. Hub를 한 번 엽니다. 그래야 `/user/hub` 폴더가 생깁니다.
4. `build/fit3/deathwatch.f3x`를 toolkit Android 앱의 Apps 탭에서 설치하거나, PC에서 `F3_ADDR=<주소> FIT3_TOOLKIT=... scripts/build_fit3.sh --install`로 설치합니다. PC 설치는 toolkit에서 Linux와 Windows로만 확인됐습니다.

> **보안 주의:** toolkit의 기본 펌웨어에는 블루투스 패치 두 개가 들어갑니다. 이 패치가 있으면 **범위 안의 누구나 페어링 없이 워치에 연결할 수 있습니다.** 앱을 다 설치한 뒤 `--no-bluetooth-patches`로 다시 빌드하면 막을 수 있습니다. 대신 그 뒤로는 초기화하기 전까지 앱을 더 설치할 수 없습니다.

## 검증 상태

- ARM 툴체인(`arm-none-eabi-gcc`)과 toolkit의 `build_f3x.py`로 빌드했고, `--check` 검사를 통과했습니다(6,194바이트, 이미지 3,956바이트, 재배치 60개). `make fit3`로도 동일하게 빌드할 수 있습니다.
- 실기기(SM-R390, `R390XXU0AZA3`)에서 `image + reloc`이 4 KB를 넘으면 `app_malloc` 거부로 `Cannot open this app`이 뜨는 것을 확인하여 4 KB 미만으로 유지합니다.
- 알림 레코드의 오프셋(+0x124 seq, +0x1b8 제목, +0x25a 본문, +0x47c 앱 이름)은 toolkit 문서에 실기기에서 덤프했다고 적힌 값입니다.
