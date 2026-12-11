# Mobile App Version Policy

> Basis: SemVer mobile app (catalog `mobile-app`), adopted 2026-12-11

This repository ships sideloaded wearable apps for Galaxy Watch (Wear OS 4+ home launcher and watch face APKs) and Galaxy Fit3 (`.f3x` native app).

## Public Interface

- The main launcher, watch face, and Fit3 terminal flows and their default behavior
- Wear OS HOME intent, LockTask, notification listener, and Data Layer message handling
- Supported Wear OS API level (`minSdk`/`targetSdk`) and Galaxy Fit3 firmware compatibility
- Sideload deployment and stock-launcher restore scripts (`Makefile`, `scripts/`)

The internal UI implementation and build internals are implementation details unless they change the contract above.

## Decision Order

1. Did it fix app defects while keeping existing flows, data, and integrations? → `patch`
2. Did it only add optional features, screens, or platform support while existing installs and usage held? → `minor`
3. Must existing users change data, settings, OS, integrations, or the way they use the app? → `major`

## Grade Definitions

| bump | definition | examples |
|---|---|---|
| `patch` | A fix that keeps the existing app contract | crash fixed, battery or haptic timing fixed, rendering bug fixed |
| `minor` | Features that coexist with existing usage | new terminal rite, optional screen, new watch face or device support |
| `major` | A change incompatible with existing installs, data, or integrations | minimum Wear OS API or Fit3 firmware raised so existing devices drop out, incompatible Data Layer or restore contract |

## Hard Rules

> When minimum OS or firmware requirements rise so previously supported devices stop working, or when an existing sideloaded install cannot upgrade cleanly without manual recovery, grade as `major`.

## Interface Paths

| path glob | interface | floor |
|---|---|---|
| `**/AndroidManifest.xml` | app/watchface permissions, HOME intent, and OS requirements | `minor` |
| `**/build.gradle.kts` | `applicationId`, `minSdk`/`targetSdk`, and module packaging | `minor` |
| `app/src/main/java/com/astartes/voxterminal/service/**` | notification listener and Wear Data Layer contracts | `minor` |
| `watchface/**` | watch face package contract | `minor` |
| `fit3/**` | Galaxy Fit3 `.f3x` native app and firmware compatibility | `minor` |
| `scripts/**`, `Makefile` | sideload build, deploy, and stock restore contracts | `minor` |
| `app/**` | application internals | `patch` |
| `README.md`, `fit3/README.md` | documentation | `patch` |

## Pre-Release Checks

- Verify Wear OS `:app` and `:watchface` builds and sideload upgrade/restore scripts.
- Verify Fit3 `.f3x` build when `fit3/` changes.
- Verify notification, haptic/audio feedback, and restore flow on a target device or emulator.

## Version Format

- Keep the user-facing SemVer separate from the Android `versionCode`. Rebuilding the same functionality does not raise the SemVer grade.
- A `major` grade in `0.x` is expressed as `v0.Y.Z` → `v0.(Y+1).0`, while the grade is still recorded as `major`.
