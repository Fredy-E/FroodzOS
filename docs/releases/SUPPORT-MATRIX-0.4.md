# Support scope of the 0.4 Viper alpha (Lenovo 83N3 only) — DRAFT

**Draft of 2026-12-04. Not accepted by the owner; no 0.4 image or release exists.** `POLICY.md` asks
every release to name its declared scope and to qualify only that scope. This document proposes a
contract; it is not evidence that any row has passed.

## Status key

The labels below describe what exists today, not what 0.4 would claim.

| Label | Meaning |
|---|---|
| **carried (main)** | Laptop evidence exists in this repository's current docs from an earlier image. It was not repeated on a 0.4 candidate and is not a 0.4 result. |
| **code only (in main, unreleased)** | The code is merged into this repository's main branch but is in no released image. Unit tests may exist; no 0.4 image contains it. |
| **emulator only** | A result from QEMU. It is never hardware evidence. |
| **laptop (0.4)** | A result from the exact 0.4 candidate on the Lenovo 83N3. None exists. |
| **planned** | No 0.4 code or test exists; the row is a proposal only. |
| **unproven** | The mechanism itself is not established, even if related code exists. |

No 0.4 build record, recipe, manifest or image is present in the source material. No 0.4 candidate
has run in the emulator or on the laptop. Combined test builds ran the thermal guard, power
checker, internal-disk service, backlight service, touchpad default, Android preflight and, once, the
recovery wrapper in QEMU;
those builds are not 0.4 candidates. The emulator and builder results recorded for the 0.3 release
candidate are 0.3 evidence, not 0.4 evidence. The only 0.3 laptop
evidence in this repository is from the r43/r44 test images documented in
[SUPPORT-MATRIX-0.3.md](SUPPORT-MATRIX-0.3.md); those images are not a released 0.3.

## Precondition

The plan builds 0.4 on the released 0.3 root, kernel and Wine layer. **0.3 is not released** in
this repository, so this draft cannot inherit a released 0.3 scope. The Windows 7-Zip claim in
particular is carried only if 0.3 is released; it is not available to 0.4 today. If 0.3 is
skipped, 0.4 must be re-scoped on an unreleased base.

## Proposed scope after B1-B3

A row becomes a claim only when the 0.4 candidate's B1, B2 or B3 report says so. A failed row moves
to "out" with the observed reason; it is not silently dropped.

| Area | Proposed claim after B1-B3 | Status today | Evidence / planned check |
|---|---|---|---|
| Desktop | Plasma 6.8 on the firmware framebuffer, software rendering | carried (main); no 0.4 image | Earlier laptop boots documented in [CURRENT.md](CURRENT.md) and [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md); not re-asked |
| Keyboard, pointer, touchpad clicks | Work as carried | carried (main); no re-ask | Earlier owner-confirmed input; the 0.4 wrappers do not repeat the human question |
| Touchpad tap, two-finger scroll, natural scrolling, three-finger gestures | Work on the kernel touchpad binding | **unproven**; only pointer/clicks were owner-tested. Main (unreleased) adds Plasma defaults for tap-to-click and natural scrolling; there is no three-finger implementation or automated gesture test | `fz-04-boot1` human check; `fz-accept` checks the shipped defaults and, when KWin is reachable, the live tap/natural-scroll state |
| Brightness keys | Keys change the panel | carried (main); no re-ask | Earlier owner-confirmed brightness keys; not re-tested |
| Brightness persistence | The last level returns after a reboot | code only (in main, unreleased): `fz-persist` binds the systemd backlight store and `fz-backlight-max` applies the saved value, clamped to at least 10% of the range | `fz-04-boot2` human check after a reboot; no 0.4 image |
| Volume and mute keys | The keys exist and the desktop acts on them | code only (in main, unreleased): `fz-powercheck --keys` proves `KEY_MUTE`, `KEY_VOLUMEDOWN` and `KEY_VOLUMEUP` in one input key bitmap; whether the desktop acts on them stays a human check | `fz-04-boot1` runs `fz-powercheck --keys` and asks the volume/mute question; no 0.4 image |
| Battery, AC, USB-C power data | Percentage, status and power-supply data readable; AC/USB transitions recorded | battery readable is carried (main); AC and USB-C data are not part of the accepted 0.2 claim and are not separately confirmed in main. Read-only collection is code only (in main, unreleased) in `fz-powercheck` | `fz-powercheck --battery --ac`; no 0.4 image |
| Thermal safety | All present zones recorded (20 CPU/cpuss required, 32 expected); a 10-minute load stays below 95 C or the limitation is written and accepted. No forced power-off fallback exists today; a 10 s delay needs `10000` and a rebuild | planned; code only and emulator-only: `fz-thermal-guard`, `fz-powercheck` and the report tooling are in main but unreleased; the guard and power checker ran in QEMU on combined test builds, which are not candidates. The guard now steps the CPU cap down gradually from 90 C (release at 82 C for 20 s, 2 s poll); that change is unit-tested only and no laptop load has run with it (the r50 laptop run used the old one-step 95 C cap). No kernel has been built with `10000` (main sets it); kernels built so far use `0` | Built config and `/proc/config.gz` if present; `fz-powercheck --thermal --load --minutes 10 --abort-c 95`; never run on a 0.4 candidate |
| Kernel emergency power-off backstop | The running kernel is the pinned rebuilt kernel whose emergency power-off delay is 10000 ms (this is not proof that a forced power-off was exercised) | code only (in main, unreleased): the image build is to write `/etc/froodzos/kernel-backstop` with the rebuilt kernel's `uname -v` and `thermal_emergency_poweroff_delay_ms=10000`; `fz-powercheck --expect-kernel-backstop` PASSes only when that file exists and matches the running `uname -v`, and FAILs on a missing file, a different kernel or another delay; no 0.4 image exists | `fz-04-boot1` runs it and records both values in the B1 report; no 0.4 candidate has been built |
| Internal disk | Pre-udev read-only guard on `nvme*` disks and partitions; USB stick writable | old udev read-only rule is carried (main, earlier laptop evidence); the pre-udev service, initramfs hook and fail-closed gate are code only (in main, unreleased). A combined test build ran the service in QEMU with a stand-in NVMe disk; the disk and its partitions were read-only before udev started. That build is not a 0.4 candidate. On the laptop (r50 test build, not a candidate) `fz-04-boot1` found all five internal NVMe nodes read-only after boot; that the flag is set before udev opens them is shown only in QEMU. The initramfs udev rule is inert without `nvme.ko`; the root service is the protection | `fz-internal-disk-ro.service`, `fz-internal-disk-ro`, initramfs `kestrel_disk_ro` and `--require-disk-ro`; `lsblk`, `blockdev --getro`; the QEMU `FZ_NVME=1` test ran on the combined build, not on a 0.4 candidate |
| Safe shutdown and recovery | Normal poweroff is clean; recovery gives a text console and checks NVMe read-only and USB writable | clean shutdown is carried (main, earlier boots); `fz-04-recovery` is code only (in main, unreleased); it ran once in the emulator on a combined test build, where its USB write check failed because the boot mount is read-only; never run on a candidate or the laptop | B3 `fz-04-recovery`; previous-shutdown record |
| Bluetooth data | The controller powers on and pairs one device | planned for pairing; the controller itself initialised on the laptop on three test-image boots (2026-12-03), loading `qca/hmtbtfw20.tlv` and `qca/hmtnv20.b10f`, both already in the image, and appearing as `hci0` (boot logs of test images, not a 0.4 result). 0.4 adds an automated adapter/rfkill/bluez-service check with a bounded scan count as INFO, and `builder/public-image/pkgs-0.4-extra.txt` lists `bluez`, `bluez-utils` and `usbutils` for the build (`PKGS` with `FZ_ADD_ONLY=1`); pairing is still untested | `fz-04-boot1` runs `fz-powercheck --bluetooth`; `bluetoothctl show`, `dmesg`; one pair in B1 |
| Camera | The UVC camera enumerates and one frame is captured | planned; no camera code change in the 0.4 work; the existing mapping is kept unchanged. 0.4 adds an automated check for a `video4linux` node plus `/dev/video*` and a bounded one-frame attempt with `v4l2-ctl` or `ffmpeg`; capture is still unproven | `fz-04-boot1` runs `fz-powercheck --camera`; `lsusb`, `v4l2-ctl --list-devices`; one visible frame in B1 |
| Software video playback | A sample plays with CPU decode; picture and CPU only, no audio judgement | code only (in main, unreleased): `fz-powercheck --video` decodes a generated 3 s test pattern to a null sink with ffmpeg or gst-launch-1.0 within 45 s; a visible moving picture stays a human check | `fz-04-boot1` runs `fz-powercheck --video` and asks the playback question; no 0.4 image |
| Microphone | The internal DMIC records a non-silent level | **unproven**; the device tree in main adds only two `vdd-micb` routes, the UCM files are unchanged, and the plan says a newer kernel may be required | UCM `Mic` device, `arecord`, level measurement in B1; no listening test |
| Headphone jack | Jack detected and output switches; no listening test | planned; `fz-accept` can check that the mixer control exists (code only, in main and unreleased); sink selection itself is not automated | Mixer control plus B1 plug/unplug answer |
| Windows programs | Only the pinned 7-Zip ARM64/x64 pair installs, runs and survives a restart | carried only if 0.3 is released, and 0.3 is not released. The r43/r44 **test images** passed with the pair on the laptop; those are not a released 0.3 and not a 0.4 result | Windows lines in `fz-accept`; no 0.4 image |
| Diagnostics | One command per boot writes JSON and text to the stick | code only (in main, unreleased): `fz-04-boot1`, `fz-04-boot2`, `fz-04-recovery` and the shared report helper exist; unit tests exist; only `fz-04-recovery` has run, once, in the emulator; no 0.4 image | B1/B2/B3 reports in the boot `Logs` folder |
| Start the stick from Windows and return (One-Shot BootNext) | One command from Windows restarts into the stick once, runs the whole test and returns to Windows; the firmware boot order is unchanged | **code only (in main, unreleased)**; **emulator only** for the stick's menu logic; on the laptop (r51, 2026-12-07) the firmware entry, the one-time start and the automatic request worked, but the restart between the two halves returned to Windows, so the whole round trip was unproven; r52 (2026-12-08) sets the one-time start again from Linux before that restart and the **whole round trip worked on the laptop** (Windows to stick, boot 1, restart back to the stick, boot 2, automatic return to Windows; summary PASS); not yet run with the CPU load | `tools/fz-stick-test.ps1 Status`, then `OneShot -Yes -Then windows -Restart`; see [ONE-SHOT-BOOTNEXT.md](../ONE-SHOT-BOOTNEXT.md) |

## Experimental (shipped only if an image is built, no claim of working)

- **GPU acceleration is not shipped and not claimed in 0.4.** The corrected GPU test A is an
  optional private side track only. Its code exists in main, but it is not staged, not
  booted and is not release evidence. The public image contains no GPU entry.
- **External display (HDMI/eDP) is not attempted in 0.4** and stays unsupported.
- Waydroid/Android, the Microsoft 365 web apps and the Nix/Debian/COSMIC add-ons are carried as
  experimental.
- Any Windows program other than the pinned 7-Zip pair.

## Not supported

- Suspend, hibernation and Wi-Fi after resume (suspend stays disabled); USB-C DisplayPort,
  external displays and GPU acceleration.
- Fan control and fan tachometer; Linux CPU/cpuss passive throttling (not present on this board).
- Fingerprint reader, sensors, Bluetooth audio and the camera privacy switch.
- Installing to the internal disk; in-place update; any other board or laptop.
- Windows VM, DirectX 3D, Vulkan, DXVK/VKD3D, anti-cheat, DRM, MSIX/Store apps and 32-bit-only
  programs.
- Security hardening: passwordless root, unencrypted persistence, trusted `FROODZ_PERSIST` and no
  firewall. The internal-disk guard is data safety, not a security boundary.

## Known limits to publish with 0.4

- No fan control or tachometer; the machine relies on its firmware fan curve, the 115 C critical
  trip and the userspace guard. The running kernel has no forced power-off fallback. CPU/cpuss
  zones have no Linux passive trip.
- The internal-disk guard closes the accidental-write window before udev but is not a security
  boundary; a root program can clear the read-only flag. Only `nvme*` devices are covered; an NVMe
  disk in a USB enclosure appears as `sd*` and is not.
- No suspend, no in-place update and no installer; re-imaging erases `FROODZ_PERSIST`.
- Gestures, microphone, jack, Bluetooth pairing, camera capture and video playback are claims only
  if B1/B2 pass; otherwise they are listed as out with the observed reason.
- GPU acceleration and external displays are out; no private GPU test changes the public matrix.
- Waydroid is slow and software-rendered; no Google Play; ARM64 Android apps only (0.5 work).
- The persistent partition is unencrypted; saved browser passwords are not protected by KDE Wallet.
- The left/right speaker swap remains on some boots; `fz-swap-lr` swaps it back. Sound output is
  not re-tested.

## Still open before a 0.4 alpha

1. 0.3 is released and its safety list is closed; otherwise 0.4 is re-scoped.
2. The owner accepts this scope, the safety list and the claim boundary.
3. B1-B3 pass on the exact candidate from its own menu; the load either stays below 95 C or its
   limitation is written and accepted.
4. Rights review, source offer, signing, the release checks and the owner's tag authorisation.
