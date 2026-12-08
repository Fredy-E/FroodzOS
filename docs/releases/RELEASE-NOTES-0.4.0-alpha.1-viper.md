# FroodzOS 0.4 Viper — ARM64 Alpha (`0.4.0-alpha.1`, Lenovo 83N3 only) — DRAFT

> **Draft of 2026-12-04. Nothing is released.** Items marked *TO FILL* have no value yet. Do not
> publish this file as release notes before the owner has authorised the release (`POLICY.md`,
> gate 6).

**An alpha for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100).
It will not boot on other machines. It is a live system that runs from a USB stick. The internal
disk is intended to be visible but read-only; the pre-udev guard is not yet in any 0.4 image or
candidate.
Build id: *TO FILL*.

> **Security warning: "keep files" trusts any drive labelled `FROODZ_PERSIST`.** The "keep files"
> boot entry (and the option `fz_persist=1`) takes a partition with that label from **any attached
> drive** and trusts what is on it. Before starting that entry, unplug every drive you did not
> prepare yourself, and do not boot a FroodzOS stick that has been in someone else's hands. A fix
> is planned with the basic security work for 0.9 to 1.0.

## What 0.4 proposes to change since 0.3

Everything below is a proposal. None of it has been established on a 0.4 candidate.

- **Safety:** a proposed kernel setting for a 10 s thermal emergency-poweroff delay (it needs a
  rebuild and has not been built), a userspace thermal guard, a pre-udev internal-NVMe read-only
  guard, and one-command B1-B3 diagnostics that write one JSON and one text report per boot.
- **Input and panel:** tap-to-click and natural scrolling defaults, brightness persistence, and
  volume/mute key checks. Touchpad gestures remain unproven until B1.
- **Audio:** two microphone routes in the device tree and a jack check without a listening test.
  The microphone remains unproven until B1.
- **Devices:** Bluetooth pairing, one camera frame and software video playback are proposed as
  B1 checks. The required Bluetooth packages are not in the build files today.
- **Graphics:** GPU acceleration is **not shipped and not claimed**. External displays stay out.

## What exists today

| Item | State |
|---|---|
| 0.4 build recipe, image, manifest, checksums, signature, tag | Does not exist. |
| `fz-powercheck` | Code only, merged into main but in no release; unit tests exist; ran in QEMU on combined test builds, which are not release candidates; ran on the laptop in the r48 and r50 test builds (the load stopped at 95 C on r48 and ran the full 10 minutes on r50); not built into a 0.4 image. |
| `fz-04-boot1`, `fz-04-boot2`, `fz-04-recovery`, shared report helper | Code only, merged into main but in no release; unit tests exist; ran on the laptop in the r48 and r49 test builds (not release candidates): r49 boot 1 passed 47 checks with 0 failures, boot 2 passed 32 with 0 failures, with the human questions skipped; the all-core load was run on the text console in r48 (it reached 95.1 C after 120 s and stopped as designed) and ran to completion in r50 (10 minutes, guard cap active, peak 95.5 C); `fz-04-recovery` ran once in QEMU; not built into a 0.4 image. |
| `fz-04-all` (the whole test in one command: checks, automatic restart, checks, optional load) | Code only, merged into main but in no release; unit tests exist; ran once on the laptop in the r50 test build (not a release candidate), hands-off in about 16 minutes: boot 1 passed 47 checks, the laptop restarted by itself, boot 2 passed 32, the 10-minute load on the text screen passed 7, and the laptop powered itself off; no check failed. The recovery path for a restart that hangs has not been exercised. |
| One-Shot BootNext (`fz-04-autorun`, menu entry `Windows (internal disk)`, one-shot `next_entry` in `grubenv`, `tools/fz-stick-test.ps1`, `tools/one-shot-bootnext.cmd`) | Code only, merged into main but in no release; unit tests exist. The menu logic ran in the emulator against the stick's real GRUB (six cases: one-shot to the Windows entry, empty, missing and damaged `grubenv`, other variables kept, unknown id; the Windows entry chain-loaded a second GRUB). The r51 test build passed the emulator main and two-boot tests with the new service installed. First laptop run (r51, 2026-12-07): the firmware accepted the created entry and the one-time start, the request ran by itself and the first half of the test ran (43 pass, 3 fail: a DNS check and a 7-Zip install in an overlapping hand-started run). The restart between the halves went to Windows, so the second half and the return through the stick's menu have **not** run on the laptop. The r52 test build (`0.4.0-dev.5`, on the stick; owner chose option A on 2026-12-08) sets the firmware's one-time start once more from Linux before that restart; the emulator main and install/restore cycle passed on the real image and the firmware-variable code ran against a real guest efivarfs (entry created, `BootNext` written, refusal on a wrong boot, withdrawn, removed, nothing left behind). **Laptop run of r52 (2026-12-08): the whole round trip worked.** Windows armed the stick once; boot 1 ran (46 pass, 0 fail), the stick set the one-time start again and the restart landed back on the stick; boot 2 ran (31 pass, 0 fail, the downloads, `fz-app` restore, AppImage and both 7-Zip installs survived the restart); the summary verdict is PASS; the firmware then started Windows by itself. About 13 minutes from the request to Windows. The load was not requested, and the charger was not connected during the test. The firmware itself added one entry, `Boot0001` "EFI USB Device (KingstonDataTraveler 3.0)", at the END of `BootOrder` (now `0004 0001`; Windows stays first); our tools wrote neither. The Windows tool creates one firmware entry only when run with `-Yes` and never changes the boot order. |
| `fz-thermal-guard` | Code only, merged into main but in no release; unit tests exist, including the 90 C gradual stage 1 (one frequency level down per 2 s poll, one level up per 20 s hold below 82 C); ran in QEMU on combined test builds, which are not release candidates; ran on the laptop in the r50 test build, but with the old one-step cap: under the 10-minute all-core load it capped both processor groups from 2957 to 710 MHz at 95.1 C and the temperature held at 85 to 86 C (peak 95.5 C). The new gradual behaviour is unit-tested only; no laptop load has run with it. The 105 C power-off stage has not been exercised; not built into a 0.4 image. |
| Pre-udev internal-NVMe guard | Code only, merged into main but in no release; unit tests exist; ran in QEMU on a combined test build with a stand-in NVMe disk, read-only before udev; that build is not a release candidate; on the laptop (r50 test build, not a candidate) `fz-04-boot1` found all five internal NVMe nodes read-only after boot, while that the flag is set before udev opens them is shown only in QEMU; not built into a 0.4 image. |
| Kernel `CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS` | Kernels built so far use `0`, so there is no forced power-off fallback. Main sets `10000`, which adds a 10 s delay after the orderly request only once a kernel is rebuilt; no such 0.4 build exists. |
| Brightness persistence and touchpad defaults | Code only, merged into main but in no release; the backlight service and touchpad default file ran in QEMU on combined test builds, which are not release candidates; no 0.4 image. |
| Microphone device-tree routes | Change only in main, no device tree rebuilt from it; UCM files unchanged; never run on a 0.4 candidate. |
| Bluetooth packages, camera work, video work, volume-key work | Planned; no 0.4 code. |
| GPU test A | Optional private side track in the combined tree; not staged, not booted, not release evidence. |
| 0.3 release | Not released. The Windows 7-Zip carry is therefore not available to 0.4. |

The r43/r44 **test images** documented in [SUPPORT-MATRIX-0.3.md](SUPPORT-MATRIX-0.3.md) passed
two `fz-accept` stages on the laptop, including the pinned 7-Zip pair. Those are 0.3 test images,
not a released 0.3 and not a 0.4 candidate.

## Test results

*TO FILL* after the exact candidate has been tested. The release record must separate:

- laptop results from B1-B3 on the candidate's own menu;
- emulator results, which are never hardware evidence;
- builder results;
- unit-test results.

No 0.4 candidate laptop result, candidate emulator result or build record exists today. The
combined test builds that ran in QEMU are not candidates.

## Supported, not supported, experimental

Proposed scope: [SUPPORT-MATRIX-0.4.md](SUPPORT-MATRIX-0.4.md) (not accepted). Proposed safety
contract: [SAFETY-0.4.md](SAFETY-0.4.md) (not accepted).

The supported claim is limited to rows that pass on the exact candidate. GPU acceleration and
external displays are not shipped. Suspend, in-place update, an installer, another board and
security hardening are out.

## Known problems to carry until they are fixed or accepted

- **The desktop user can become root without a password.** Run only software you trust.
- **The sandbox around Windows programs is containment, not a guarantee.** The network is open by
  default (`fz-wine-run --no-network` turns it off), and the display and sound servers are shared
  with the program. Software kept outside the home folder remains visible to it, read-only.
- **The internal-disk guard is data safety, not a security boundary.** It is intended to close the
  pre-udev write window, but a root program can clear the flag.
- No fan control and no tachometer. The 115 C critical trip and the userspace guard are the
  thermal backstops; the running kernel has no forced power-off fallback.
- No suspend; Wi-Fi after resume is not supported.
- No in-place update; re-imaging erases `FROODZ_PERSIST`.
- The left and right speakers are reversed on some boots; `fz-swap-lr` swaps them. Sound output is
  not re-tested.
- The persistent partition is unencrypted; KDE Wallet is off.
- Secure Boot must be off.
- Gestures, microphone, jack, Bluetooth, camera and video are not claims unless B1/B2 passes.

The remaining sections (get it, keeping files, sound, firmware, legal, use at your own risk)
follow the [0.3 alpha skeleton](RELEASE-NOTES-0.3.0-alpha.1-hellcat.md) and are completed at
release.
