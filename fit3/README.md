# 갤럭시 핏3 — Death Watch VOX 터미널

갤럭시 핏3(SM-R390)용 터미널 앱입니다. 비공식 도구 [yksen/fit3-toolkit](https://github.com/yksen/fit3-toolkit)의 Application Hub 위에서 `.f3x` 네이티브 앱으로 돕니다.

> **실험 단계입니다.** 펌웨어를 플래싱하면 워치가 못 쓰게 될 수 있습니다. 시작하기 전에 toolkit의 `README.md`와 `docs/legal.md`를 읽고, 순정 펌웨어를 따로 보관해 두세요.

## 동작

- Hub에서 열면 256×402 전체 화면 터미널이 뜹니다. 상단 텔레메트리 바(`VOX-07  <가동시간>  RX:<수신수>`), 진영 헤더, 인광 구분선·모서리 브래킷, 9행 로그 뷰포트, 하단 직각 인광 테두리 소프트 키로 구성됩니다.
- 부팅 시퀀스(`NOOSPHERE LINK ESTABLISHED...`)가 한 글자씩 찍히고, 글자를 찍는 동안 진동이 짧게 반복됩니다.
- 워치에 쌓인 알림을 5초마다 읽어서, 새 알림을 `[APP] TITLE: TEXT` 줄로 찍습니다. 알림이 들어오면 먼저 진동 세 번이 울리고 `RX:` 카운트가 올라갑니다.
- `[LOG]` / `[LIVE]`: 지난 로그(최대 48줄)를 한 페이지씩 거슬러 올라가고, 끝에 닿으면 실시간 화면으로 돌아옵니다. 아카이브 모드에서는 `[LIVE]` 키 테두리가 강조색으로 바뀌며, `[LIVE]`를 길게 누르거나 로그 영역을 탭하거나 뒤로 가기 제스처로 즉시 실시간 화면에 복귀합니다. 실시간 화면에서 로그 영역을 탭하면 아카이브를 열고, 길게 누르면 회선 상태(`VOX CARRIER NOMINAL`)를 찍습니다.
- `[SCAN]`: 심박 함수는 아직 매핑되지 않아 `AUSPEX: HR UNMAPPED`를 솔직하게 표시하고(가짜 값은 보여주지 않음), 현재 세션 가동 시간·수신 알림 수·히스토리 줄 수·활성 진영 팔레트를 함께 출력합니다.
- `[THEME]`: Mechanicus(녹색), Guard(호박색), Inquisition(적색)을 돌아가며 바꾸고(키 배경·테두리·브래킷·구분선·글리치 모두 반영) `/user/deathwatch.sav`에 저장합니다.
- 화면 효과: CRT 주사선, 로그 영역 모서리 브래킷과 상·하단 구분선, 몇 초에 한 번 지나가는 글리치 띠, 키 터치 시 테두리 점등 피드백.

## 워치 앱(Wear OS)과 다른 점

toolkit 문서와 코드로 확인한 제약입니다.

| 항목 | 핏3에서 |
| --- | --- |
| UI 전체 교체 | 안 됩니다. Hub에서 연 동안만 전체 화면이고, 측면 키를 누르면 순정 워치페이스로 갑니다. 부팅 때 실행되는 코드도 없습니다. 앱을 닫으면 Hub가 앱 코드를 메모리에서 지우기 때문에, `lv_layer_top()`에 화면을 남겨 두는 방식은 쓰면 안 됩니다 |
| 진동 | 펌웨어에 있는 80가지 진동 패턴 중 하나를 고르는 `motor_once(id)`만 씁니다. 15ms짜리 진동은 없고, 1번이 80ms입니다. 그래서 글자마다가 아니라 최소 150ms 간격으로 울립니다. 사용자의 진동 설정을 따릅니다 |
| 소리 | 핏3에는 스피커가 없어서 비프음이 없습니다 |
| 글꼴 | 펌웨어에 든 Roboto(ASCII 전용)만 씁니다. 픽셀 폰트는 넣지 않았고, toolkit 문서도 직접 불러오지 말라고 합니다. 한글 알림은 글자마다 `?`로 표시됩니다(없는 글자를 그리면 워치가 멈출 수 있어 거릅니다) |
| 심박·배터리·시계 | 읽는 함수를 아직 모릅니다(toolkit `docs/details.md` 9절) |
| 펌웨어 | **R390XXU0AZA3 한 버전만** 됩니다. 함수 주소가 이 빌드에 고정돼 있습니다 |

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

- ARM 툴체인(`arm-none-eabi-gcc`)과 toolkit의 `build_f3x.py`로 빌드했고, `--check` 검사를 통과했습니다(7,357바이트, 이미지 5,108바이트, 재배치 70개). `make fit3`로도 동일하게 빌드할 수 있습니다.
- **에뮬레이터와 실기기에서는 아직 실행하지 않았습니다.** toolkit 에뮬레이터(`src/emu/screenshot.py`)를 돌리려면 삼성 순정 펌웨어 이미지(`stock-aza3.bin`)와 워치에서 추출한 폰트 파일이 필요합니다. 화면 배치(행 간격, 19자 줄바꿈, 키 크기)와 진동 간격은 실기기에서 맞춰야 합니다.
- 알림 레코드의 오프셋(+0x124 seq, +0x1b8 제목, +0x25a 본문, +0x47c 앱 이름)은 toolkit 문서에 실기기에서 덤프했다고 적힌 값입니다.
