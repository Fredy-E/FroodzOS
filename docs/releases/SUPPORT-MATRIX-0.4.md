# Support scope of the 0.4 Viper alpha (Lenovo 83N3 only)

**Accepted by the owner on 2026-12-27 and released the same day as `v0.4.0-alpha.1` (candidate c8, build
`viper-public-alpha-20261227.2`).** `POLICY.md` asks every release to name its declared scope and to qualify
only that scope. The table was written while the candidates were tested; "main (unreleased)" and "proposed"
mean the state before this release. What each candidate showed is in [CANDIDATES-0.4.md](CANDIDATES-0.4.md).

**On the released image itself (c8, laptop, 2026-12-27):** 54 checks passed before and 33 after the restart, none
failed; the 45-minute load peaked at 90.7 C; the recovery console passed; Wi-Fi ran on 2.4 GHz. Rows that rest on a
person's answer (touchpad, brightness, volume keys, microphone, jack, Bluetooth pairing, camera and video picture)
were answered on c2 on 2026-12-13 and not asked again. Brightness coming back after a restart, three-finger
gestures and a forced power-off are **not claimed**.

## Status key

The labels below describe what exists today, not what 0.4 would claim.

| Label | Meaning |
|---|---|
| **carried (main)** | Laptop evidence exists in this repository's current docs from an earlier image. It was not repeated on a 0.4 candidate and is not a 0.4 result. |
| **code only (in main, unreleased)** | The code is merged into this repository's main branch but is in no released image. Unit tests may exist; a candidate may carry it, but no row result exists. |
| **emulator only** | A result from QEMU. It is never hardware evidence. |
| **laptop (0.4)** | A result from the exact 0.4 candidate on the Lenovo 83N3. Candidate c1 is the first such candidate; the c1 rows cite the run. |
| **planned** | No 0.4 code or test exists; the row is a proposal only. |
| **unproven** | The mechanism itself is not established, even if related code exists. |

Before candidate c1, no 0.4 candidate had run in the emulator or on the laptop. Candidate c1
(build `viper-public-alpha-20261208.1`, source commit `7bffb886a445bd47d3371017e88807339f40770f`)
ran in the emulator and twice on the laptop, on 2026-12-08 and 2026-12-09. Emulator results are
never hardware evidence. The emulator and builder results recorded for the 0.3 release candidate
are 0.3 evidence, not 0.4 evidence. 0.3 laptop evidence comes from
the r43/r44 test images and from the 0.3 release candidate (r46), see
[SUPPORT-MATRIX-0.3.md](SUPPORT-MATRIX-0.3.md) and [CURRENT.md](CURRENT.md).

## B1 human questions (skipped 2026-12-11, asked and answered 2026-12-13)

The owner skipped B1's human questions on 2026-12-11 and reversed that on 2026-12-13: all eight
were asked on candidate c2 and answered yes (report `fz-04-boot1-20261213T084313Z`): touchpad
gestures, brightness keys, volume/mute keys, microphone level, headphone jack, Bluetooth pairing,
the camera picture and the software video picture. A human yes is recorded as a human answer; no
measurement backs the microphone, jack or pairing answers. The c1 report verdict stays as recorded
(B1 INCOMPLETE, the questions were not asked on c1). B1's automatic checks and the 10-minute load
passed on c1. B3
(`fz-04-recovery`) passed on candidate c2 on 2026-12-13, as the third leg of the automatic
one-boot test.

## Precondition

The plan builds 0.4 on the released 0.3 root, kernel and Wine layer. **This precondition is met:**
`v0.3.0-alpha.1` was released on 2026-12-04 (root r46), and every 0.4 candidate is built on that
r46 root with the rebuilt 0.4 kernel. Earlier versions of this page said 0.3 was not released; that
was out of date. 0.3 was released by owner decision without `POLICY.md` gate 1 and with two Helium
rights points open; no separate 0.3 safety list exists. The 0.4 safety list is
[SAFETY-0.4.md](SAFETY-0.4.md).

## Proposed scope after B1-B3

A row becomes a claim only when a report from candidate c1 or a later 0.4 candidate says so. c1's
reports are `fz-04-boot1`, `fz-04-boot2` and `fz-04-all-20261209T070124Z` from 2026-12-08 and
2026-12-09. A failed row moves to "out" with the observed reason; it is not silently dropped.

| Area | Proposed claim after B1-B3 | Status today | Evidence / planned check |
|---|---|---|---|
| Desktop | Plasma 6.8 on the firmware framebuffer, software rendering | carried (main); c1 booted to the desktop on 2026-12-08 and 2026-12-09, but rendering was not re-asked | Earlier laptop boots documented in [CURRENT.md](CURRENT.md) and [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md); c1 booted from its own menu |
| Wi-Fi | Connects and a download works | **laptop (0.4)**: c1 boot 1 passed the Wi-Fi check on 2026-12-08; run 2 boot 2 downloaded at 4.4 MB/s on 2026-12-09 | `fz-04-boot1`, `fz-04-boot2`; c1 reports |
| Keyboard, pointer, touchpad clicks | Work as carried | carried (main); c1 did not re-ask | Earlier owner-confirmed input; the 0.4 wrappers do not repeat the human question |
| Touchpad tap, two-finger scroll, natural scrolling, three-finger gestures | Work on the kernel touchpad binding | **laptop (0.4)** for tap, two-finger scroll and natural scrolling: the owner answered yes on c2 (2026-12-13) in one answer that also covers three-finger gestures, which are not implemented, so they are not claimed. Earlier only pointer/clicks were owner-tested. Main (unreleased) adds Plasma defaults for tap-to-click and natural scrolling; there is no three-finger implementation or automated gesture test | `fz-04-boot1` human check (c2 run 4, report `fz-04-boot1-20261213T084313Z`); `fz-accept` checks the shipped defaults and, when KWin is reachable, the live tap/natural-scroll state |
| Brightness keys | Keys change the panel | carried (main); c1 did not re-ask | Earlier owner-confirmed brightness keys; not re-tested |
| Brightness persistence | The last level returns after a reboot | code only (in main, unreleased): `fz-persist` binds the systemd backlight store and `fz-backlight-max` applies the saved value, clamped to at least 10% of the range | `fz-04-boot2` human check after a reboot; skipped for 0.4 (owner decision 2026-12-11) |
| Persistence (home and test files) | The home marker, added apps and the pinned 7-Zip builds survive a normal restart | **laptop (0.4)**: c1 boot 1 persistence PASS on 2026-12-08; run 2 boot 2 found the home marker, htop, AppImage, 7-Zip arm64 and x64 after the restart on 2026-12-09 | `fz-04-boot1`, `fz-04-boot2`; c1 reports |
| Volume and mute keys | The keys exist and the desktop acts on them | **laptop (0.4)** for the key check: c1's `fz-04-boot1` passed `fz-powercheck --keys` on 2026-12-08; the owner answered yes on c2 (2026-12-13) that the volume and mute keys change the level and mute; a human answer | `fz-04-boot1`; c1 reports 2026-12-08/09 |
| Battery, AC, USB-C power data | Percentage, status and power-supply data readable; AC/USB transitions recorded | **laptop (0.4)** for AC data: c1's load run read external power online (USB=1) on 2026-12-09. Battery percentage/status and USB-C power data are not separately confirmed | `fz-powercheck --battery --ac`; c1 run 2 |
| Thermal safety | All present zones recorded (20 CPU/cpuss required, 32 expected); a 10-minute load stays below 95 C or the limitation is written and accepted. A forced power-off fallback has not been exercised | **laptop (0.4)**: c1 run 2 on 2026-12-09 (`fz-04-all-20261209T070124Z`) ran the 10-minute load with the charger connected: 8 workers, 599 samples in 10.00 min, maximum 90.7 C at `cpu1-3-btm-thermal` (`thermal_zone21`), abort limit 100 C, completed; below the 95 C gate. Run 1 read 20/20 CPU thermal zones. The guard's stage-1 cap engagement was not recorded (the stick's journal snapshot ends at load start); stage 2 (105 C) was not exercised. **c3, 2026-12-14**: the 45-minute `fz-05-load` passed (2689 samples, maximum 90.0 C at `cpu1-1-btm-thermal`, charger online, abort 95 C), with the CPU capped in 94 % of the samples; **c5, 2026-12-18**: passed again (2682 samples, maximum 91.5 C at `cpu1-3-btm-thermal`, capped in 98 % of the samples, lowest cap 1440000 kHz); the owner remarked the fan was quieter than in Windows (no tachometer) | Built config and `/proc/config.gz` if present; `fz-powercheck --thermal --load --minutes 10 --abort-c 95`; c1 reports; `fz-05-load` reports of c3 and c5 |
| Kernel emergency power-off backstop | The running kernel is the pinned rebuilt kernel whose emergency power-off delay is 10000 ms (this is not proof that a forced power-off was exercised) | **laptop (0.4)**: c1 boot 1 on 2026-12-08 passed the kernel-backstop check with the pinned `#4 SMP PREEMPT_DYNAMIC Tue Dec  8 21:26:37 EET 2026` kernel and a 10000 ms delay. A forced power-off was not exercised | `fz-04-boot1`; c1 report |
| Internal disk | Pre-udev read-only guard on `nvme*` disks and partitions; USB stick writable | **laptop (0.4)** for read-only after boot: c1 boot 1 on 2026-12-08 found the internal NVMe nodes read-only. That the flag is set before udev opens them is still shown only in QEMU. The older udev rule has earlier laptop evidence in main | `fz-internal-disk-ro.service`, `fz-internal-disk-ro`, initramfs `kestrel_disk_ro` and `--require-disk-ro`; `lsblk`, `blockdev --getro`; c1 boot 1; QEMU `FZ_NVME=1` for the before-udev timing |
| Safe shutdown and recovery | Normal poweroff is clean; recovery gives a text console and checks NVMe read-only and USB writable | clean shutdown is carried (main, earlier boots); `fz-04-recovery` is code only (in main, unreleased); it ran once in the emulator on a combined test build, where its USB write check failed because the boot mount is read-only. c1's two runs ended with a restart to Windows, not the B3 recovery poweroff; `fz-04-recovery` did not run on c1. **laptop (0.4)** on c2: 2026-12-13 the recovery entry ran by itself on the text console and passed 4/0 (USB stick writable, internal NVMe nodes read-only). The normal poweroff after recovery and a forced power-off are not tested | B3 `fz-04-recovery`; c2 report `fz-04-recovery-20261213T082829Z`; previous-shutdown record |
| Bluetooth data | The controller powers on and pairs one device | **laptop (0.4)** for adapter/service: c1 boot 1 on 2026-12-08 passed the adapter/rfkill/bluez-service check; the bounded scan found 0 devices. On c2 the owner answered yes (2026-12-13) that one Bluetooth device paired; a human answer, no recorded scan result | `fz-04-boot1`; c1 report |
| Camera | The UVC camera enumerates and one frame is captured | **laptop (0.4)**: c1 boot 1 on 2026-12-08 passed the camera check (node and bounded one-frame attempt). On c2 the owner answered yes (2026-12-13) that the frame shows a picture | `fz-04-boot1`; c1 report |
| Software video playback | A sample plays with CPU decode; picture and CPU only, no audio judgement | **laptop (0.4)**: c1 boot 1 on 2026-12-08 passed the software video check (generated 3 s test pattern decoded to a null sink within 45 s). On c2 the owner answered yes (2026-12-13) that the video shows a moving picture | `fz-04-boot1`; c1 report |
| Microphone | The internal DMIC records a non-silent level | **laptop (0.4)** by one human answer only (c2, 2026-12-13); the device tree in main adds only two `vdd-micb` routes, the UCM files are unchanged, and the plan says a newer kernel may be required. c1 did not ask the human question; on c2 the owner answered yes that a level meter moves while speaking, with no recorded measurement | UCM `Mic` device, `arecord`, level measurement; not asked on c1; human answer on c2 (yes, 2026-12-13) |
| Headphone jack | Jack detected and output switches; no listening test | **laptop (0.4)**: c2 run 4 passed the mixer-control check and the owner answered yes (2026-12-13) that the jack is detected and output switches; sink selection itself is not automated | Mixer control; plug/unplug human answer on c2 (yes, 2026-12-13) |
| Windows programs | Only the pinned 7-Zip ARM64/x64 pair installs, runs and survives a restart | **laptop (0.4)** for survival: c1 run 2 boot 2 on 2026-12-09 found both pinned 7-Zip builds still there after the restart. On c5 (2026-12-18) both builds installed and started on boot 1 and still started after the restart (`windows-install-*`, `windows-run-*`, `windows-survived-*`, all pass), and again on c6 (2026-12-26) | `fz-04-boot1`, `fz-04-boot2`; c1 report `fz-04-all-20261209T070124Z`; c5 reports `fz-04-boot1-20261218T183850Z`, `fz-04-boot2-20261218T184405Z` |
| Diagnostics | One command per boot writes JSON and text to the stick | **laptop (0.4)**: c1's `fz-04-boot1` (52 pass) and `fz-04-boot2` (32 pass) wrote reports in both runs on 2026-12-08 and 2026-12-09; `fz-04-all-20261209T070124Z` is the run-2 summary. `fz-04-recovery` still has only the emulator run | B1/B2 reports in the boot `Logs` folder; c1 reports |
| Start the stick from Windows and return (One-Shot BootNext) | One command from Windows restarts into the stick once, runs the whole test and returns to Windows; our tools do not change the firmware boot order | **laptop (0.4)**: c1 ran the whole round trip twice from its own menu, with the load in run 2. Run 1 (2026-12-08, request `20261208T210905Z`, no load) and run 2 (2026-12-09, request `20261209T064005Z`, 10-minute load); both PASS. Two tool fixes made after the runs are in the release notes | `tools/fz-stick-test.ps1 Status`, then `OneShot -Yes -Then windows -Restart`; see [ONE-SHOT-BOOTNEXT.md](../ONE-SHOT-BOOTNEXT.md); c1 reports |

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
  trip and the userspace guard. The c1 kernel has a 10 s emergency power-off delay, but a forced
  power-off was not exercised. CPU/cpuss zones have no Linux passive trip.
- The c1 10-minute load peaked at 90.7 C, below the 95 C gate, with the charger connected on
  2026-12-09. The guard's stage-1 cap engagement was not recorded. The 45-minute load passed once
  on c3 (2026-12-14, maximum 90.0 C, CPU capped in 94 % of the samples) and again on c5 (2026-12-18, maximum 91.5 C)
  and c6 (2026-12-26, maximum 90.7 C).
- The internal-disk guard closes the accidental-write window before udev but is not a security
  boundary; a root program can clear the read-only flag. Only `nvme*` devices are covered; an NVMe
  disk in a USB enclosure appears as `sd*` and is not.
- No suspend, no in-place update and no installer; re-imaging erases `FROODZ_PERSIST`.
- Three-finger gestures are not implemented and not claimed. Microphone level, jack, Bluetooth
  pairing, camera picture and video picture rest on human yes answers on c2 (2026-12-13) without
  a measurement. Camera capture and software video playback also passed automatically on c1;
  other claims hold only if the reports say so.
- GPU acceleration and external displays are out; no private GPU test changes the public matrix.
- Waydroid is slow and software-rendered; no Google Play; ARM64 Android apps only (0.5 work).
- The persistent partition is unencrypted; saved browser passwords are not protected by KDE Wallet.
- The left/right speaker swap remains on some boots; `fz-swap-lr` swaps it back. Sound output is
  not re-tested.

## Decided at release (2026-12-27)

1. The owner accepted this scope, the [safety list](SAFETY-0.4.md) and the claim boundary.
2. A forced power-off stays untested and is published as a known limit.
3. The two Helium rights points stay open ([RIGHTS-REVIEW.md](RIGHTS-REVIEW.md), section 24).
