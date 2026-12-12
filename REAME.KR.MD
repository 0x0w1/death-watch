# Warhammer 40K: Vox Relay

[English](README.md)

갤럭시 워치(Wear OS 4+, One UI Watch)의 기본 홈을 워해머 40K **아뎁투스 아스타르테스** 스타일의 복스 통신기와 코지테이터 터미널로 바꾸는 개인 팬 프로젝트입니다.
AMOLED 검정 화면에 고대비 픽셀 폰트가 타자기처럼 한 글자씩 찍히고, 글자마다 8비트 비프음과 15ms 진동이 '삐비비빅' 하고 함께 울립니다.

> 워해머 40,000은 Games Workshop의 상표 및 지식재산입니다. 이 저장소는 비공식 팬 프로젝트이고 개인 기기에 사이드로딩하는 용도입니다. 스토어 배포용이 아닙니다.

## 갤럭시 핏3 시계 화면

**v0.14.2**은 갤럭시 핏3 `SM-R390`의 순정 펌웨어 `R390XXU0AZA3`용입니다. [펌웨어 다운로드 및 릴리즈 노트](https://github.com/0x0w1/warhammer-40k-vox-relay/releases/tag/v0.14.2) / [설치 가이드](fit3/fw/README.md#빌드와-설치)

여섯 테마 모두 헬멧이 화면 중앙에서 16프레임으로 2초에 한 바퀴 돕니다. 뒤쪽 아웃라인과 좌우 눈금은 고정됩니다. 아래는 에뮬레이터 미리보기입니다.

![어썰트, 뱅가드, 헤비, 그레이 나이트, 스틸 카오스, 해골 시계 화면](fit3/fw/media/watch-faces.gif)

- **상단 표시줄**은 왼쪽부터 현재 심박수, 오늘 걸음 수, 마지막 스트레스 측정값, 배터리 잔량입니다. 화면이 켜져 있는 동안 1초마다 갱신하며, 실시간 심박이 없으면 마지막 측정값을 `~76`처럼 표시합니다. 읽을 수 없는 측정값은 `--`로 표시합니다.
- **헬멧을 5초간 누르면** 다음 테마로 바뀝니다. 시각을 짧게 누르면 12시간과 24시간 표기가 전환됩니다.
- **VOX 터미널**은 하단에 6줄을 표시합니다. 위아래로 밀어 로그를 읽고, 제목을 눌러 VOX, CHRONO, TALLY 순서로 전환합니다.

v0.14.2은 단위 테스트 33개와 에뮬레이터 검사 94개를 통과했습니다. 이번 버전의 실기기 설치와 센서값 대조는 아직 확인 전입니다.

## 지원 기기

| 기기 | 방식 | 범위 |
| --- | --- | --- |
| 갤럭시 워치4 이후, Wear OS 4 이상 (API 33+) | `app/`: ADB로 기본 홈 런처를 교체 | 홈 화면 전체, 비프음과 15ms 진동, 심박, 알림 |
| 갤럭시 핏3 (SM-R390, 펌웨어 R390XXU0AZA3) | `fit3/`: 비공식 [fit3-toolkit](https://github.com/yksen/fit3-toolkit) Hub에서 도는 `.f3x` 네이티브 앱 | Hub에서 연 동안 전체 화면, 진동(80ms 패턴), 알림, 걸음 수와 심박 표시. 순정 홈은 그대로이며 소리는 지원하지 않습니다. 자세한 내용은 [fit3/README.md](fit3/README.md) |
| 갤럭시 핏3 펌웨어 모드 (실험, v0.8.3 실기기 설치 확인) | `fit3/fw/`: 순정 펌웨어를 패치해 시계 화면과 앱 목록을 교체 | 부팅 첫 화면이 여섯 가지 헬멧을 선택하는 시계 화면(날짜, 12시간 또는 24시간 시각, 현재 심박수, 오늘 걸음 수, 마지막 스트레스 측정값, 배터리, 2초마다 한 바퀴 회전하는 도트 헬멧, 한글 알림 로그, CHRONO와 TALLY), 앱 목록은 RITES 메뉴(헬멧, 시계, 화면 설정). 영어, 한국어 언어 파일만 넣고 패키지 약 11.2 MB(쓰지 않는 언어 파일은 시계에서도 비움). 배포 패키지는 Google Drive에만 올림. 자세한 내용은 [fit3/fw/README.md](fit3/fw/README.md) |

## 구조

```
warhammer-40k-vox-relay/
  app/                                   홈 런처 (com.astartes.voxterminal)
    src/main/java/com/astartes/voxterminal/
      MainActivity.kt                  HOME 엔트리, 몰입형 전체 화면, LockTask, 회전 베젤(onGenericMotionEvent)
      VoxApplication.kt                프로세스당 피드백 엔진 1개
      data/VoxMessageBus.kt            FIFO 메시지 큐 (알림, Data Layer, 데모, UI가 공유, 최대 48줄)
      data/DemoScript.kt               부팅 시퀀스(NOOSPHERE LINK ESTABLISHED)와 데모 수신 문구
      feedback/VoxFeedbackEngine.kt    AudioTrack 사각파, 사인파 합성 + VibrationEffect 15ms 동기화
      service/VoxNotificationService.kt  받은 알림을 큐에 추가 (카카오톡, 문자, 기타)
      service/VoxDataLayerService.kt   폰에서 온 메시지(/vox/message, /vox/alert)를 큐에 추가
      system/Monitors.kt               배터리, 심박, 폰 링크 Flow, 앱 목록, DeviceAdminReceiver
      ui/
        theme/VoxTheme.kt             진영 프리셋, 픽셀 폰트 타이포그래피
        components/TypewriterText.kt  한 글자씩 출력 + 글자마다 콜백(onChar)
        components/CrtOverlay.kt      주사선, 모서리 브래킷, 글리치 노이즈
        components/VoxStatusBar.kt    PWR / HR / LNK 상태바
        screen/                       TerminalScreen(+ViewModel), RitesScreen(앱 목록)
  fit3/                                  갤럭시 핏3용 .f3x 앱 (vox.c, icon.png, README)
    fw/                                 펌웨어 모드: 시계 화면, 앱 목록 교체 (home.c, face.c, text.h, fonts.h, home.ld, README)
  watchface/                             (선택) 같은 스타일의 Watch Face Format 워치페이스
  scripts/deploy_launcher.sh             빌드, 설치, 기본 홈 지정, 권한 부여
  scripts/restore_stock.sh               순정 홈으로 즉시 복구
  scripts/build_fit3.sh                  핏3 앱을 .f3x로 빌드 (FIT3_TOOLKIT 필요)
  scripts/build_fit3_fw.py               핏3 순정 펌웨어 패키지를 패치 (make fit3-fw, 테스트: make fit3-fw-test)
  scripts/gen_fit3_fonts.py              펌웨어 모드 픽셀 글꼴 표 생성 (make fit3-fonts, 글꼴은 fetch_fit3_fonts.sh)
  scripts/gen_fit3_fx.py                 펌웨어 모드 CRT 애니메이션 그림 생성 (빌드할 때 자동)
  scripts/gen_fit3_helmet.py             펌웨어 모드 헬멧 회전 그림 생성 (빌드할 때 자동, 캐시)
  scripts/test_fit3_wrap.c               펌웨어 모드 줄바꿈(text.h)을 PC에서 시험 (make fit3-fw-test)
  scripts/emu_fit3_face.py               toolkit 에뮬레이터에서 시계 화면 확인 (make fit3-fw-emu)
  scripts/release_fit3_fw.sh             태그된 펌웨어 패키지를 빌드해 Google Drive에 업로드 (make fit3-fw-release)
  third_party/Galmuri-OFL.txt            폰트 라이선스
```

### Wear OS 화면

- **터미널**: 상단 상태바(배터리 `PWR`, 심박 `HR`, 폰 연결 `LNK`), 진영 이름, 메시지 로그, 하단 소프트 키.
  - 큐에서 아직 안 찍은 줄을 순서대로 하나씩 찍습니다. 시스템 줄은 기본색이고, 외부 수신(알림, 폰)은 경보음 뒤에 강조색으로 찍힙니다.
  - `[LOG]`: 지난 로그 전체(ARCHIVE)와 최근 4줄(LIVE)을 오갑니다. LIVE에서 베젤을 돌려도 ARCHIVE가 열립니다.
  - `[SCAN]`: 심박을 한 번 잽니다(최대 20초). 처음 누르면 권한을 묻습니다.
  - `[THEME]`: 진영 프리셋을 바꾸고 저장합니다.
  - 로그를 **길게 누르면** 앱 목록(RITES)이 열립니다. 홈을 바꾸면 순정 앱 서랍에 갈 수 없으니 여기서 앱을 엽니다.
- **진영 프리셋**: Adeptus Mechanicus `#00FF41`, Imperial Guard `#FFB000`, Inquisition `#FF2A2A`

## 워치 연결 (Wi-Fi ADB)

1. 워치 **설정 > 워치 정보 > 소프트웨어 정보 > 소프트웨어 버전**을 7번 눌러 개발자 옵션을 켭니다.
2. **설정 > 개발자 옵션**에서 `ADB 디버깅`과 `무선 디버깅`을 켭니다. 워치와 Mac은 같은 Wi-Fi에 있어야 합니다.
3. 무선 디버깅의 **새 기기 페어링**에 나온 IP:포트와 코드로 페어링합니다.
   ```sh
   adb pair 192.168.0.10:37123        # 페어링 코드 입력
   ```
4. 무선 디버깅 화면 맨 위의 IP:포트(페어링 포트와 다릅니다)로 배포합니다.

## 런처 교체와 복구

```sh
scripts/deploy_launcher.sh 192.168.0.10:41234   # 또는 make deploy WATCH=192.168.0.10:41234
scripts/restore_stock.sh   192.168.0.10:41234   # 또는 make restore WATCH=...
```

`deploy_launcher.sh`가 하는 일:
1. `:app:assembleDebug` 빌드 후 설치 (`adb install -r -t`)
2. `cmd package set-home-activity com.astartes.voxterminal/.MainActivity`로 홈을 지정한 뒤 실행
3. `cmd notification allow_listener`, 심박 권한(`health.READ_HEART_RATE` 또는 `BODY_SENSORS`) 부여
4. `--kiosk`를 붙이면 `dpm set-device-owner`로 기기 소유자를 지정하고 LockTask 키오스크 실행

`restore_stock.sh`는 기기 소유자를 해제하고(`dpm remove-active-admin`), 앱을 멈추고, 순정 홈(삼성 것이 있으면 그것)을 다시 기본 홈으로 지정합니다. 에뮬레이터에서 0.8초 걸렸습니다. 앱까지 지우려면 `--uninstall`을 붙입니다.

### 알아 둘 것

- **홈을 바꾸면 순정 홈에 붙어 있던 것들(워치페이스, 타일, 위아래 스와이프로 여는 빠른 설정과 알림)이 열리지 않습니다.** 설정은 RITES의 Settings로 들어갑니다.
- **홈을 처음 바꿀 때 시스템 UI가 `Starting...` 화면에 멈출 수 있습니다.** 홈을 바꾸면 시스템이 순정 홈의 권한을 회수하며 시스템 UI를 재시작하는데, Wear OS 6 에뮬레이터에서 이때 오버레이가 남는 경우가 있었습니다(시스템 UI를 다시 시작해도 안 풀리고, 재부팅하면 풀립니다). `deploy_launcher.sh`는 배포 뒤 맨 앞 화면을 확인해서 이 앱이 아니면 워치를 재부팅합니다.
- **재부팅하면 순정 시스템 UI 화면이 먼저 뜹니다.** 홈 버튼을 한 번 누르면 터미널이 나옵니다. 부팅 때 자동으로 띄우는 방법(BOOT_COMPLETED)은 Android의 백그라운드 실행 제한에 막혀서 쓰지 않습니다.
- **LockTask 키오스크**는 기기 소유자일 때만 걸립니다. 기기 소유자는 워치에 계정(구글 또는 삼성)이 하나도 없어야 지정됩니다. 키오스크 중에는 RITES에서 다른 앱을 열 수 없습니다. debug 빌드는 `testOnly`라서 `restore_stock.sh`로 해제할 수 있습니다.
- 알림 리스너는 워치에 뜬 알림을 받습니다. 폰 알림은 워치로 넘어온 것만 보입니다. 카카오톡(`com.kakao.talk`)과 문자 앱은 `KAKAO`/`SMS` 채널로 표시됩니다.

## 픽셀 폰트 바꾸기

기본 폰트는 [Galmuri](https://github.com/quiple/galmuri)(SIL OFL 1.1)입니다. 한글이 들어 있습니다.

1. `.ttf`를 `app/src/main/res/font/`에 소문자, 밑줄 이름으로 넣습니다. 예: `my_pixel.ttf`
2. `app/src/main/java/com/astartes/voxterminal/ui/theme/VoxTheme.kt`의 `PixelMono`/`PixelBold`를 `R.font.my_pixel`로 바꿉니다.
3. 라이선스 파일을 `third_party/`에 함께 둡니다.

## 개발

- JDK 17, Android SDK Platform 37.2, Gradle 9.9.4(wrapper), AGP 9.5.3, Kotlin 2.5, Compose for Wear OS 1.7
- `make build` / `make deploy` / `make restore` / `make emulator`(AVD `cogitator-wear`, Wear OS 6 큰 원형)
- 에뮬레이터에는 진동 모터가 없고 심박 센서도 값을 주지 않습니다. 진동, 소리, 심박은 실기기에서 확인해야 합니다.
- 폰에서 테스트 메시지 보내기(컴패니언 앱은 아직 없음): Data Layer `MessageClient.sendMessage(nodeId, "/vox/message", "TEXT".toByteArray())`

## 라이선스

[GNU GPL v3.0](LICENSE) (`GPL-3.0-or-later`). 누구나 쓰고 고치고 배포할 수 있습니다. 대신 고친 것을 배포할 때는 소스 코드를 같은 GPL 조건으로 공개해야 합니다.

- 글꼴 Galmuri, JetBrains Mono, Fusion Pixel은 SIL OFL 1.1을 따릅니다 (`third_party/`).
- 핏3 앱이 빌드할 때 쓰는 [fit3-toolkit](https://github.com/yksen/fit3-toolkit)은 Apache-2.0입니다. 이 저장소에 포함돼 있지 않고, Apache-2.0은 GPLv3과 함께 쓸 수 있습니다.
- 워해머 40,000과 그 명칭은 Games Workshop의 상표 및 지식재산이고, 이 라이선스가 다루지 않습니다.

핏3 펌웨어 v0.14.2 배포본은 순정 블루투스 설정을 사용합니다. 설치 후 PC에서 다시 플래싱하려면 워치 초기화가 필요할 수 있습니다.
