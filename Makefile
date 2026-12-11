# 자주 쓰는 명령 모음. 실제 동작은 scripts/ 에 있다.
# 워치가 여러 대 연결돼 있으면 ANDROID_SERIAL=<시리얼> 을 앞에 붙인다.
SDK ?= $(HOME)/Library/Android/sdk
AVD ?= cogitator-wear
FIT3_TOOLKIT ?= $(HOME)/src/fit3-toolkit

.PHONY: build deploy kiosk restore watchface emulator fit3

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
