# 자주 쓰는 명령 모음. 실제 동작은 scripts/ 에 있다.
# 워치가 여러 대 연결돼 있으면 ANDROID_SERIAL=<시리얼> 을 앞에 붙인다.
SDK ?= $(HOME)/Library/Android/sdk
AVD ?= cogitator-wear
FIT3_TOOLKIT ?= $(HOME)/src/fit3-toolkit

.PHONY: build deploy kiosk restore watchface emulator fit3 fit3-fw fit3-fw-test fit3-fw-emu fit3-fw-release fit3-fonts

build:      ## APK 빌드 (런처 + 앰비언트 워치페이스)
	./gradlew assembleDebug

deploy:     ## 빌드 → 설치 → 기본 홈 지정 → 권한 부여. Wi-Fi: make deploy WATCH=IP:PORT
	scripts/deploy_launcher.sh $(WATCH)

kiosk:      ## deploy + 기기 소유자(LockTask 키오스크)
	scripts/deploy_launcher.sh --kiosk $(WATCH)

restore:    ## 순정 One UI Watch 홈으로 복구
	scripts/restore_stock.sh $(WATCH)

watchface:  ## (선택) 앰비언트용 워치페이스 설치
	./gradlew -q :watchface:assembleDebug
	$(SDK)/platform-tools/adb install -r watchface/build/outputs/apk/debug/watchface-debug.apk

emulator:   ## Wear OS 6 큰 원형 에뮬레이터
	$(SDK)/emulator/emulator -avd $(AVD) -no-snapshot-save -no-audio &

fit3:       ## 갤럭시 핏3 .f3x 앱 빌드 (FIT3_TOOLKIT 경로 필요)
	FIT3_TOOLKIT=$(FIT3_TOOLKIT) scripts/build_fit3.sh

fit3-fw-test: ## 핏3 펌웨어 로더 컴파일 + 패처 테스트 (순정 패키지 없이)
	FIT3_TOOLKIT=$(FIT3_TOOLKIT) python3 -I scripts/test_build_fit3_fw.py

fit3-fw:    ## 핏3 펌웨어 패키지: 시계 화면·앱 목록을 Death Watch로 교체. make fit3-fw STOCK=stock-aza3.bin [FW_ARGS="--analyze --languages all"] (기본: 영어·한국어 언어 파일만)
	@test -n "$(STOCK)" || { echo "STOCK=<순정 R390XXU0AZA3 패키지> 를 지정하세요"; exit 1; }
	FIT3_TOOLKIT=$(FIT3_TOOLKIT) python3 -I scripts/build_fit3_fw.py $(STOCK) build/fit3/deathwatch-fw.bin $(FW_ARGS)

fit3-fw-emu: ## 핏3 펌웨어 모드 시계 화면(헬멧·애니메이션·한글 알림)을 toolkit 에뮬레이터에서 그려 확인. make fit3-fw-emu STOCK=stock-aza3.bin
	@test -n "$(STOCK)" || { echo "STOCK=<순정 R390XXU0AZA3 패키지> 를 지정하세요"; exit 1; }
	FIT3_TOOLKIT=$(FIT3_TOOLKIT) $(FIT3_TOOLKIT)/local/venv/bin/python -I scripts/emu_fit3_face.py $(STOCK) $(EMU_ARGS)

fit3-fw-release: ## 태그된 커밋의 핏3 펌웨어 패키지를 만들어 Google Drive(DeathWatch/<태그>)에 올림. make fit3-fw-release STOCK=stock-aza3.bin [REL_ARGS=--build-only 또는 "--variant test1"]
	@test -n "$(STOCK)" || { echo "STOCK=<순정 R390XXU0AZA3 패키지> 를 지정하세요"; exit 1; }
	FIT3_TOOLKIT=$(FIT3_TOOLKIT) scripts/release_fit3_fw.sh $(STOCK) $(REL_ARGS)

fit3-fonts: ## 픽셀 글꼴 표(fit3/fw/fonts.h)를 JetBrains Mono·Fusion Pixel에서 다시 만듦 (글꼴은 고정된 주소·해시로 내려받음)
	scripts/fetch_fit3_fonts.sh
	python3 -I scripts/gen_fit3_fonts.py
