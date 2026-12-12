# Warhammer 40K: Vox Relay

[한국어](REAME.KR.MD)

Vox Relay turns a Galaxy Watch home screen into a Warhammer 40,000 vox terminal. On Wear OS, messages appear one character at a time on a black AMOLED screen, with a short beep and a 15 ms vibration for each character. The Galaxy Fit3 version has its own firmware, animated helmet faces and a notification log.

This is an unofficial fan project for personal sideloading. Warhammer 40,000 and its associated names belong to Games Workshop.

## Galaxy Fit3 watch faces

Firmware v0.14.2 targets the Galaxy Fit3 `SM-R390` running Samsung firmware `R390XXU0AZA3`. [Firmware download and release notes](https://github.com/0x0w1/warhammer-40k-vox-relay/releases/tag/v0.14.2) / [Installation guide in Korean](fit3/fw/README.md#빌드와-설치)

Each helmet turns once every two seconds in 16 frames. The outline and side marks stay still. The preview below uses emulator captures.

![Assault, Vanguard, Heavy, Grey Knight, Steel Chaos and Skull watch faces](fit3/fw/media/watch-faces.gif)

- The top row shows current heart rate, steps taken today, the last recorded stress score and battery percentage, in that order. Readings refresh once a second while the screen is on. When live heart rate is unavailable, a reading such as `~76` shows the last recorded bpm. A missing measurement appears as `--`.
- Hold the helmet for five seconds to switch to the next one. Tap the time to switch between 12-hour and 24-hour display.
- The VOX terminal shows six lines. Swipe vertically to scroll. Tap its title to cycle through VOX, CHRONO and TALLY.

Version 0.14.2 passed 33 unit tests and 94 emulator checks. Installation and comparison with sensor readings on a physical Fit3 are still unverified for this version.

## Supported devices

| Target | Installation | Features |
| --- | --- | --- |
| Galaxy Watch4 or later, Wear OS 4+ (API 33+) | Install the `app/` launcher over ADB | Home screen, audio and haptic feedback, heart rate and notifications |
| Galaxy Fit3 app, SM-R390 on R390XXU0AZA3 | Open the `.f3x` app in the unofficial [fit3-toolkit](https://github.com/yksen/fit3-toolkit) Hub | Full-screen terminal while open, 80 ms vibration pattern, notifications, steps and heart rate. The stock home stays in place. [Fit3 app guide](fit3/README.md) |
| Galaxy Fit3 firmware, same model and base version | Install the firmware package from Google Drive | Boots into the helmet watch face. RITES replaces the app list and provides helmet, clock and screen settings. The package is about 11.2 MB and keeps English and Korean language resources. Version 0.8.3 was installed successfully on hardware. [Firmware guide](fit3/fw/README.md) |

The v0.14.2 distribution uses Samsung's stock Bluetooth settings. Flashing it again from a PC may require a watch reset.

## Repository layout

The Wear OS launcher lives in `app/src/main/java/com/astartes/voxterminal/`.

| Component | Purpose |
| --- | --- |
| `MainActivity.kt`, `VoxApplication.kt` | Home activity, immersive display, LockTask, rotating bezel input and a process-wide feedback engine |
| `data/VoxMessageBus.kt`, `data/DemoScript.kt` | Shared 48-line FIFO for notifications, phone messages and UI events, plus the boot sequence and demo messages |
| `feedback/VoxFeedbackEngine.kt` | Synthesized square and sine waves through AudioTrack, synchronized with vibration |
| `service/VoxNotificationService.kt`, `service/VoxDataLayerService.kt` | Watch notifications and phone messages on `/vox/message` and `/vox/alert` |
| `system/Monitors.kt` | Battery, heart rate, phone link, app list and device administration |
| `ui/theme/`, `ui/components/`, `ui/screen/` | Faction palettes, pixel fonts, typewriter text, CRT overlay, status bar, terminal and RITES screens |

| Path | Purpose |
| --- | --- |
| `fit3/`, `fit3/fw/` | Fit3 Hub app and firmware home screen |
| `watchface/` | Optional Wear OS face in Watch Face Format |
| `scripts/deploy_launcher.sh`, `scripts/restore_stock.sh` | Install the Wear OS launcher or restore the stock home |
| `scripts/build_fit3.sh`, `scripts/build_fit3_fw.py` | Build the Fit3 app or firmware package |
| `scripts/gen_fit3_fonts.py`, `scripts/gen_fit3_fx.py`, `scripts/gen_fit3_helmet.py` | Generate font tables, CRT animations and helmet frames |
| `scripts/test_fit3_wrap.c`, `scripts/emu_fit3_face.py` | Test line wrapping and render the firmware UI in the toolkit emulator |
| `scripts/release_fit3_fw.sh` | Build a tagged firmware package and upload it to Google Drive |
| `third_party/` | Font licenses |

## Wear OS terminal

The status bar shows battery (`PWR`), heart rate (`HR`) and phone connection (`LNK`). The terminal prints queued messages in order. Incoming notifications and phone messages trigger an alert tone and appear in the faction's accent color.

- `[LOG]` switches between the four-line live view and the archive. Turning the bezel in live view also opens the archive.
- `[SCAN]` takes a heart rate reading for up to 20 seconds. The first scan asks for permission.
- `[THEME]` saves the selected faction palette. Choose Adeptus Mechanicus (`#00FF41`), Imperial Guard (`#FFB000`) or Inquisition (`#FF2A2A`).
- Hold the log to open the RITES app list.

## Connect a Wear OS watch over Wi-Fi

1. Open **Settings > About watch > Software information**. Tap **Software version** seven times to enable developer options.
2. In **Developer options**, enable **ADB debugging** and **Wireless debugging**. Connect the watch and the Mac to the same Wi-Fi network.
3. Select **Pair new device**. Use the address and port shown there, then enter the pairing code when prompted.

   ```sh
   adb pair 192.168.0.10:37123
   ```

4. For deployment, use the address and port at the top of the Wireless debugging screen. The pairing port is only for step 3.

## Install or restore the Wear OS launcher

```sh
scripts/deploy_launcher.sh 192.168.0.10:41234
scripts/restore_stock.sh 192.168.0.10:41234
```

Deployment builds `:app:assembleDebug`, installs with `adb install -r -t`, sets `com.astartes.voxterminal/.MainActivity` as home and starts it. The script grants notification listener access and the heart rate permission for the installed Android version. Pass `--kiosk` to set the app as device owner and use LockTask.

The restore script removes the device owner, stops the app and selects the stock home, preferring Samsung's launcher when available. Pass `--uninstall` to remove the app too.

- Replacing the home screen removes access to the stock watch face, tiles and swipe panels. Open Settings from RITES.
- On the Wear OS 6 emulator, System UI sometimes stayed on `Starting...` after the first home change. The deploy script checks the foreground activity and reboots if the launcher did not appear. After a reboot, press Home to open the terminal.
- Device owner setup requires a watch without Google or Samsung accounts. LockTask prevents opening other apps from RITES. The debug build is marked `testOnly`, so the restore script can remove device ownership.
- The listener receives notifications delivered to the watch. KakaoTalk and text messages appear on the `KAKAO` and `SMS` channels.

## Change the Wear OS pixel font

The default is [Galmuri](https://github.com/quiple/galmuri), which includes Hangul.

1. Put a `.ttf` file in `app/src/main/res/font/` with a lowercase resource name such as `my_pixel.ttf`.
2. In `ui/theme/VoxTheme.kt`, point `PixelMono` and `PixelBold` at the new resource.
3. Add the font license to `third_party/`.

## Development

The Android build uses JDK 17, Android SDK Platform 37.2, Gradle 9.9.4, AGP 9.5.3, Kotlin 2.5 and Compose for Wear OS 1.7.

- Use `make build`, `make deploy WATCH=IP:PORT` and `make restore WATCH=IP:PORT` for the launcher. `make emulator` starts the large round Wear OS 6 AVD named `cogitator-wear`.
- Check haptics, audio and heart rate on hardware. The emulator does not provide a physical vibration motor or heart rate readings.
- A phone app can send a test message with `MessageClient.sendMessage(nodeId, "/vox/message", "TEXT".toByteArray())`. This project does not ship a phone companion.
- For Fit3, `make fit3` builds the Hub app with `FIT3_TOOLKIT`. The firmware targets include `make fit3-fw-test`, `make fit3-fw STOCK=...` and `make fit3-fw-emu STOCK=...`. [Fit3 firmware build instructions](fit3/fw/README.md#빌드와-설치)

## License

The project uses [GPL-3.0-or-later](LICENSE). If you distribute a modified build, you must also make its corresponding source available under the GPL.

Galmuri, JetBrains Mono and Fusion Pixel use the SIL Open Font License 1.1. The separately installed [fit3-toolkit](https://github.com/yksen/fit3-toolkit) uses Apache-2.0. Games Workshop retains its trademarks and other rights in Warhammer 40,000.
