# FroodzOS 0.4 Viper — ARM64 Alpha (`0.4.0-alpha.1`, Lenovo 83N3 only) — DRAFT

> **Draft of 2026-12-04; c1 evidence added 2026-12-10. Nothing is released.** Do not publish this
> file as release notes before the owner has authorised the release (`POLICY.md`, gate 6).

> **B1's human questions (updated 2026-12-13).** On 2026-12-11 the owner skipped them for 0.4; on
> 2026-12-13 the owner reversed that and answered all eight on candidate c2 (yes to each; see
> "Laptop run 4" under Test results). The c1 B1 verdict stays INCOMPLETE as recorded, because c1
> did not ask them. B1's automatic checks and the 10-minute load passed on c1 and again on c2, and
> B3 (`fz-04-recovery`) passed on c2 on 2026-12-13.

**An alpha for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100).
It will not boot on other machines. It is a live system that runs from a USB stick. The internal
disk is intended to be visible but read-only; candidate c1's boot checks found the internal NVMe
nodes read-only, while whether the flag is set before udev opens them is not part of the c1
evidence.
Build id: `viper-public-alpha-20261208.1` (candidate c1).

> **Security warning: "keep files" trusts any drive labelled `FROODZ_PERSIST`.** The "keep files"
> boot entry (and the option `fz_persist=1`) takes a partition with that label from **any attached
> drive** and trusts what is on it. Before starting that entry, unplug every drive you did not
> prepare yourself, and do not boot a FroodzOS stick that has been in someone else's hands. A fix
> is planned with the basic security work for 0.9 to 1.0.

## What 0.4 proposes to change since 0.3

These were proposals for 0.4. Candidate c1 now carries most of them, and the c1 section under
"Test results" records what passed. Items not settled there stay proposals.

- **Safety:** the c1 kernel carries the 10 s thermal emergency-poweroff delay (`10000` ms); the
  userspace thermal guard ran during c1's 10-minute load; the internal-NVMe read-only check passed
  after boot; and the boot 1 and boot 2 diagnostics ran on c1. The recovery entry first ran on the
  laptop on candidate c2 (2026-12-13) and passed.
- **Input and panel:** on c2 the owner answered yes to the touchpad (tap, two-finger scroll,
  natural scrolling, gestures), brightness-key and volume/mute-key questions; three-finger
  gestures are not implemented, so only tap, two-finger scroll and natural scrolling are claimed.
  Brightness persistence across a restart was not separately confirmed.
- **Audio:** two microphone routes in the device tree and a jack check without a listening test.
  On c2 the owner answered yes to the microphone level question and to the headphone jack
  question; these are human answers without a measurement.
- **Devices:** the Bluetooth adapter and service, one camera frame and software video playback
  passed on c1, and on c2 the owner answered yes to pairing one Bluetooth device, to seeing the
  camera frame and to seeing the video picture.
- **Graphics:** GPU acceleration is **not shipped and not claimed**. External displays stay out.

## What exists today

| Item | State |
|---|---|
| 0.4 build recipe, image, manifest, checksums, signature, tag | Candidate c1 exists: build `viper-public-alpha-20261208.1`, source commit and image hashes below. No tag and no release: the alpha tag stays blocked on the owner's rights review (Helium trademark/artwork) and signing key. |
| `fz-powercheck` | Built into candidate c1. Unit tests exist. Ran in the c1 emulator tests and on the laptop: run 1 read the power/thermal data; run 2 ran the 10-minute load (8 workers, 599 samples, abort limit 100 C, peak 90.7 C, completed). |
| `fz-04-boot1`, `fz-04-boot2`, `fz-04-recovery`, shared report helper | Built into candidate c1. Unit tests exist. `fz-04-boot1` and `fz-04-boot2` ran on c1 in both laptop runs (boot 1: 52 pass, 0 fail; boot 2: 32 pass, 0 fail). `fz-04-recovery` first ran on the laptop on candidate c2 (2026-12-13, 4 pass, 0 fail); it did not run on c1. |
| `fz-04-all` (the whole test in one command: checks, automatic restart, checks, optional load) | Built into candidate c1. Ran twice on the laptop from c1's own menu: run 1 (2026-12-08, no load) and run 2 (2026-12-09, 10-minute load); both verdicts PASS. The recovery path for a restart that hangs has not been exercised. |
| One-Shot BootNext (`fz-04-autorun`, menu entry `Windows (internal disk)`, one-shot `next_entry` in `grubenv`, `tools/fz-stick-test.ps1`, `tools/one-shot-bootnext.cmd`) | Built into candidate c1 and used for both c1 laptop runs. Windows armed the stick once; boot 1 ran; the stick set the one-time start again before the middle restart; boot 2 ran and the stick returned to Windows by itself. Run 1 (2026-12-08, request `20261208T210905Z`, no load) and run 2 (2026-12-09, request `20261209T064005Z`, 10-minute load), both PASS. Our tools did not change the firmware boot order. Two tool fixes made after the runs are listed under "Test results". |
| `fz-thermal-guard` | Built into candidate c1. Unit tests exist, including the 90 C gradual stage 1. Ran during the c1 10-minute load on 2026-12-09; the stick's journal snapshot ended when the load started, so whether stage 1 engaged is **not recorded**. The load peaked at 90.7 C and completed below the 95 C gate. The 105 C power-off stage has not been exercised. |
| Pre-udev internal-NVMe guard | Candidate c1's `fz-04-boot1` found the internal NVMe nodes read-only after boot on 2026-12-08. That the flag is set before udev opens them is still shown only in QEMU. |
| Kernel `CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS` | Candidate c1's kernel is built with `10000` ms. `fz-04-boot1` passed the kernel-backstop check with the pinned `#4 SMP PREEMPT_DYNAMIC Tue Dec  8 21:26:37 EET 2026` kernel on 2026-12-08. This records the setting; a forced power-off was not exercised. |
| Brightness persistence and touchpad defaults | Code only, merged into main but in no release; the backlight service and touchpad default file ran in QEMU on combined test builds, which are not release candidates. Not tested on candidate c1. |
| Microphone device-tree routes | Change only in main, no device tree rebuilt from it; UCM files unchanged. Candidate c1 did not test the microphone: only the human question exists, the owner skipped it for 0.4 on 2026-12-11, and the microphone stays unproven. |
| Bluetooth packages, camera work, video work, volume-key work | In candidate c1 and covered by the c1 boot 1 checks: Bluetooth adapter and service PASS (scan found 0 devices), camera PASS, software video PASS, keys PASS. Bluetooth pairing was not tested. |
| GPU test A | Optional private side track in the combined tree; not staged, not booted, not release evidence. |
| 0.3 release | Released as `v0.3.0-alpha.1` on 2026-12-04 (root r46, the base of every 0.4 candidate). The pinned 7-Zip pair also passed install, start and restart on 0.4 candidate c5 itself (2026-12-18). |

The r43/r44 **test images** documented in [SUPPORT-MATRIX-0.3.md](SUPPORT-MATRIX-0.3.md) passed
two `fz-accept` stages on the laptop, including the pinned 7-Zip pair. Those are 0.3 test images,
not the released 0.3 image and not a 0.4 candidate.

## Test results

### Candidate c1

| Item | Value |
|---|---|
| Build id | `viper-public-alpha-20261208.1` |
| Source commit | `7bffb886a445bd47d3371017e88807339f40770f` |
| Image | `FroodzOS-0.4.0-alpha.1-viper-c1.img`, 1660944384 bytes, sha256 `dbc1b536a2cbf003643f20d0eba0f69a7a5eaba365db7f66ea41b6dfbecfc1c4` (GPT; partition 1 = EFI system partition FAT32 label `KESTREL_A64`) |
| Root filesystem | `airootfs-c1.sfs`, sha256 `2087b4ee6db2a1a1c580c16b9d235a5f68674b7bd8bd457a119b0b82779dcebd` |
| Kernel | 7.3.0-rc3, `Image-r53`, sha256 `efceebe3c0e1f2216617970b21f5191126cf25e87eed2168ba81dd9ed2bd3808`, `uname -v` `#4 SMP PREEMPT_DYNAMIC Tue Dec  8 21:26:37 EET 2026`, thermal emergency power-off delay 10000 ms |

### Emulator (not hardware evidence)

QEMU main test exit 0, no failed units; the two-boot install/restore cycle exit 0. The rootfs
compare against r46 and r52 showed only expected differences (bluez/bluetooth, usbutils,
`/etc/froodzos/kernel-backstop`, thermal-guard.conf, overlay services, os-release). These emulator
results are never hardware evidence.

### Laptop run 1 (2026-12-08, no load)

Request `20261208T210905Z`, from c1's own menu through One-Shot BootNext.

- `fz-04-boot1`: 52 pass, 0 fail, 14 skip, 6 info, 9 incomplete (human questions not asked).
  Kernel backstop PASS (pinned #4 kernel running). Bluetooth adapter and service PASS (scan found
  0 devices; pairing not tested). Keys PASS, camera PASS, video PASS, persistence PASS, Wi-Fi PASS,
  internal NVMe read-only PASS, 20/20 CPU thermal zones readable, idle maximum about 38.5 C.
- `fz-04-boot2`: 32 pass, 0 fail, 2 skip.
- `fz-04-all` verdict PASS (load skipped: not requested). The laptop returned to Windows by itself.
- Known INFO: the wsa884x speaker amplifiers report UNATTACHED/parity errors; the owner closed the
  sound investigation. Microphone: the human question was not asked, so the microphone is **not
  proven**.

### Laptop run 2 (2026-12-09, 10-minute load, charger connected, owner present)

Request `20261209T064005Z` (load true, 10 minutes, then Windows, rearm true), archived by the stick
with outcome "started". Armed at 08:40 local; Windows was back at 09:02.

- `fz-04-boot1` (`boot-c0ea54f0...`): 52 pass, 0 fail, 14 skip, 6 info, 9 incomplete.
- `fz-04-boot2` (`boot-4b2e1167...`): 32 pass, 0 fail, 2 skip, 3 info, 1 incomplete; Internet
  download 4.4 MB/s; the home marker, htop, AppImage, 7-Zip arm64 and x64 survived the restart.
- Load (`fz-04-boot1 --load-only`, entry B1-load): external power online (USB=1); 8 workers,
  599 samples in 10.00 min; abort limit 100 C; maximum 90.7 C at cpu1-3-btm-thermal
  (thermal_zone21); stopped: completed. PASS.
- `fz-04-all-20261209T070124Z` verdict PASS.
- Thermal guard v2 was running (stage 1 at 90 C after 2 samples, one cap level per 2 s poll,
  release below 82 C for 20 s; stage 2 clean power-off at 105 C after 3 samples). The stick's
  journal snapshot ends when the load starts, so whether stage 1 engaged is **not recorded**; the
  90.7 C peak is the load evidence.

### Stick write (2026-12-08)

A Kingston DataTraveler 3.0 (USB, 57.7 GB) was backed up first (1028 files, 5081 MB, raw first
4 MiB and last 1 MiB). The image was written with the persistent ext4 partition kept unchanged
(P2, 32 GiB at offset 17180917760; its first 64 MiB hash identical before and after). Head and tail
read-back hashes matched.

Incident: the first write attempt only removed the drive letter (`mountvol /D`) and did not lock the
volume. Exactly the first 1 MiB (the new partition table) was written before Windows refused with
"Access denied"; byte comparison with the backup showed the rest of the disk unchanged. The final
write locked and dismounted the volume first (`FSCTL_LOCK_VOLUME` + `FSCTL_DISMOUNT_VOLUME`) and
succeeded. Lesson: raw writes to a removable stick need the volume lock; `Set-Disk -IsOffline` is
not supported for removable media. Test files were restored to the stick afterwards and verified by
hash.

### Candidate c2 (2026-12-13)

c2 is c1 plus everything merged since (pull requests #67 to #77: load/app/help/Android items, the
Android start gate, and the opt-in hands-off recovery leg). Same pinned r46 root base, same
kernel and boot-image pins.

| Item | Value |
|---|---|
| Build id | `viper-public-alpha-20261211.1` |
| Source commit | `7e2e21b9aea489e9bccc7026a8324a7b1333eac6` |
| Image | `FroodzOS-0.4.0-alpha.1-viper-c2.img`, 1660944384 bytes, sha256 `ea679ac84e11068c140bf326866dcd2858907b363bbf513563ff5be7fc03be63` |
| Root filesystem | `airootfs-c2.sfs`, sha256 `c9a176adb3bda6faf3d6cce9e2176b86b31534388a3a0c411c88a219275a17d4` |
| Kernel | unchanged from c1 (`Image-r53`, sha256 `efceebe3...bd3808`) |

Emulator (not hardware evidence): QEMU main test exit 0, no failed units; the cycle test exit 0
with the same two emulator-only failures as c1 (battery and temperature). The root differs from c1
only by the merged features and build metadata.

Laptop run 3 (2026-12-13, one command from Windows; request `20261213T081414Z`, started with
`fz-stick-test.ps1 OneShot -Yes -Then windows -Restart -Load -Recovery`, about 20 minutes from the
restart to the return to Windows, no typing on the stick):

- `fz-04-boot1`: 52 pass, 0 fail, 14 skip, 9 incomplete (human questions not asked, owner decision
  2026-12-11); Wi-Fi stayed connected with 0 disconnect events.
- `fz-04-boot2` after the restart: 32 pass, 0 fail, 2 skip; the home marker, htop, the test
  AppImage and the pinned 7-Zip arm64 and x64 builds survived, and a download ran at 2.4 MB/s.
- 10-minute load (8 workers, 598 samples, abort limit 100 C): PASS, peak 90.7 C at
  `cpu1-3-btm-thermal`; the CPU was capped in 543 of 598 samples (lowest cap reached 1670400 kHz).
- **B3** `fz-04-recovery`, third boot on the text-console recovery entry, run by itself: 4 pass,
  0 fail (text console, USB stick writable, internal NVMe disk and 4 partitions read-only,
  `fz-powercheck` exit 0). It is the first B3 run on the laptop.
- The laptop returned to Windows by itself; the stick's firmware entry was removed afterwards.
- Not covered in run 3: the human questions (asked in run 4), the optional fourth app (installer
  not on the stick), the Flatpak survives-reboot check (none installed in boot 1), a 30-60 minute
  load and a forced power-off.

Laptop run 4 (2026-12-13, B1's eight human questions on c2; `fz-04-boot1 --no-load` typed by the
owner at the desktop, entry "keep files, with sound"; report `fz-04-boot1-20261213T084313Z`):

- Verdict INCOMPLETE, 59 pass, 0 fail, 6 skip, 1 incomplete. The one incomplete item is the load,
  skipped on purpose (`--no-load`) because the same candidate's 10-minute load passed in run 3.
- The owner answered **yes** to all eight questions: touchpad gestures, brightness keys, volume and
  mute keys, microphone level, headphone jack, Bluetooth pairing of one device, one camera frame
  showing a picture, and a video playing with a moving picture. Each answer is one human yes/no
  recorded by the tool; no measurement backs the microphone level, the jack switching or the
  pairing beyond that answer. The touchpad question bundles tap, two-finger scroll, natural
  scrolling and three-finger gestures in one answer; the image has no three-finger implementation,
  so the matrix claims only the first three.
- The wrapper does not ask `fz-accept`'s own prompts (desktop usable, pointer/left/right click,
  brightness slider), so they stay skipped; the desktop was used to run the command and the
  clicks and brightness keys are covered by the answers above.
- The charger was not connected during this run (no load was run in it).

### Candidate c3 (2026-12-14)

c3 is c2 plus pull requests #80 and #81: `fz-accept` records the Wi-Fi band in use, and the hands-off
test can run the 0.5 load gate `fz-05-load` (opt-in `-Gate05`). Same root base, kernel and
boot-image pins as c1 and c2. It is still a 0.4.0-alpha.1 build; no 0.5 candidate exists.

| Item | Value |
|---|---|
| Build id | `viper-public-alpha-20261213.1` |
| Source commit | `bfd91a26c6b1f8d6178b5415cad582475ce3edbf` |
| Image | `FroodzOS-0.4.0-alpha.1-viper-c3.img`, 1660944384 bytes, sha256 `50b5879ff193ac17cd7659547889da1df8eb89c198e96dbc6002b63c7acee518` |
| Root filesystem | `airootfs-c3.sfs`, sha256 `207f85869ce08a994129e18fab50b42393bea5646c8e4cdcf683725ad2a73458` |
| Kernel | unchanged (`Image-r53`, sha256 `efceebe3...bd3808`) |

Emulator (not hardware evidence): QEMU main test exit 0, no failed units; the cycle test exit 0
with the same two emulator-only failures as c1 and c2 (battery and temperature). The root differs
from c2 only in `fz-04-all`, `fz-04-autorun`, `fz-accept` and build metadata.

Laptop run 5 (2026-12-14, one command from Windows; request `20261214T171519Z`, started with
`fz-stick-test.ps1 OneShot -Yes -Then windows -Restart -Load -Gate05 -Recovery`, charger connected,
under an hour from the restart to the return to Windows, nothing typed on the stick):

- `fz-04-boot1`: 52 pass, 0 fail, 14 skip, 9 incomplete (human questions not asked, as in run 3).
- `fz-04-boot2` after the restart: 32 pass, 0 fail, 2 skip, 1 incomplete (the load, which runs
  afterwards on the text console).
- **Wi-Fi band (first run of the new INFO items):** both boots were connected on **5 GHz**: 5240 MHz,
  channel 48, signal -57 and -56 dBm, 351 MBit/s, 0 disconnect events; downloads of 6.3 MB ran at
  0.5 MB/s (boot 1) and 2.7 MB/s (boot 2). The per-band access point scan answered
  "scan not available: not permitted" on both boots, so there is no 2.4 GHz or 6 GHz count. No
  earlier run recorded the band, so 2.4 GHz is still not shown by a band record.
- **45-minute load gate `fz-05-load`, first run ever: PASS.** Charger online, 8 workers, 2689
  samples in 45.00 min, maximum **90.0 C** at `cpu1-1-btm-thermal` (`thermal_zone17`), below the 95 C
  abort limit, stopped: completed, `fz-powercheck` exit 0. 20 of 20 CPU/cpuss zones read, 25 active
  zones of 32 expected. The thermal guard capped the CPU in 2527 of 2689 samples (94 %) on both
  CPU policies (lowest cap reached 2380800 of 2956800 kHz), so the load did not run at full speed;
  the heat stayed below 95 C with that cap, not because the machine had spare cooling. The forced
  power-off fallback was not exercised.
- **B3** `fz-04-recovery` on the text-console recovery entry, run by itself: 4 pass, 0 fail.
- The laptop returned to Windows by itself; the stick's firmware entry was removed afterwards.
- Owner observation, not a measurement: at the laptop the owner said the run "seems fine" and that
  the **fan is quieter than in Windows**. There is no fan tachometer, so this is recorded only as a
  remark. It fits the capped CPU above (lower clocks, less heat), and it also means the load
  result does not show full-speed performance.
- Not covered: 2.4 GHz by band, forced power-off, Android lifecycle (no image or APK on the stick),
  the optional fourth app, B1's human questions on c3 (they were answered on c2 in run 4).

### Candidate c4 (2026-12-14)

c4 is c3 plus pull request #83: the per-band access point count reads cached scan results
(`iw dev <if> scan dump`, then `nmcli --rescan no`) and never starts a scan. The root differs
from c3 only in `fz-accept` and build metadata. Still a 0.4.0-alpha.1 build; no 0.5 candidate exists.

| Item | Value |
|---|---|
| Build id | `viper-public-alpha-20261214.1` |
| Source commit | `f3dfb76721647317120897cecae1fe5fdc3ec1c1` |
| Image | `FroodzOS-0.4.0-alpha.1-viper-c4.img`, 1660944384 bytes, sha256 `c48e3d6e2be15d86443869a4dde234e67b7579703fcfc83dbe8a8fdd07e50148` |

Emulator (not hardware evidence): QEMU main test exit 0, no failed units; the cycle test exit 0.

Laptop run 6 (2026-12-14, request `20261214T200145Z`, `OneShot -Yes -Then windows -Restart -Recovery`,
no 45-minute load, charger connected, on the 5 GHz network the laptop picked by itself, about
20 minutes, nothing typed on the stick):

- `fz-04-boot1`: 52 pass, 0 fail, 14 skip, 9 incomplete; `fz-04-boot2`: 32 pass, 0 fail, 2 skip,
  1 incomplete (the load, not requested here); recovery check B3: 4 pass, 0 fail.
- Wi-Fi: 5240 MHz, 5 GHz, channel 48, -55 and -57 dBm, 0 disconnect events, downloads 0.6 and
  0.8 MB/s over 6.3 MB.
- **The cached count works but shows only the connected access point:** "0 on 2.4 GHz, 1 on
  5 GHz, 0 on 6 GHz (cached scan results from iw scan dump, no new scan started)" on both boots.
  The kernel's cache held no neighbouring networks, so this does not show whether a 2.4 GHz
  network is reachable. 2.4 GHz therefore stays unproven by a band record; it needs a run with
  the laptop joined to a 2.4 GHz network.

Laptop run 7 (2026-12-18, one-time start into "keep files, with sound", charger connected, the
owner at the keyboard): 2.4 GHz by band record.

- A first try on 2026-12-15 failed to reach 2.4 GHz: the stick reconnected to its own saved 5 GHz
  network (the saved profile is on the stick and does not follow the network Windows uses; that
  run was PASS on 5240 MHz, channel 48). On 2026-12-18 the owner limited the stick's saved Wi-Fi
  profile to 2.4 GHz with one `nmcli` line for this test, ran `fz-04-boot1`, and the same line
  put the profile back to automatic.
- Wi-Fi: **2457 MHz, 2.4 GHz, channel 10**, -69 and -63 dBm, 104.0 MBit/s, 0 disconnect events,
  downloads 1.9 and 2.4 MB/s over 6.3 MB. Cached count: 7 on 2.4 GHz, 0 on 5 GHz, 0 on 6 GHz,
  and 6 on 2.4 GHz, 2 on 5 GHz, 0 on 6 GHz on the second run. 2.4 GHz is now proven by a band
  record on this laptop.
- Verdict FAIL (50 pass, 2 fail) on both runs, one cause: the check "No kernel oops, BUG, panic
  or lockup in dmesg" matched the Android container's own line `init: Command 'write
  /proc/sys/kernel/panic_on_oops 1' ... Read-only file system` (the Waydroid container starts at
  boot; kernel taint 0). "Run fz-accept" failed with it. This is a false positive in the test
  tool, fixed in pull request #85; the image c4 still has the old check.
- A saved profile the owner created on the stick during the session stays on its persistent
  partition.

### Candidate c5 (2026-12-18)

c5 is c4 plus the fix for the false oops result (pull request #85). The root differs from c4 only
in `fz-accept` and build noise (version strings, the source commit in the kernel backstop file,
registry timestamps, pacman database files).

| Item | Value |
|---|---|
| Build id | `viper-public-alpha-20261218.1` |
| Source commit | `54fceae19592a775655fec4491214894fe65afc0` |
| Image | `FroodzOS-0.4.0-alpha.1-viper-c5.img`, 1660944384 bytes, sha256 `81dd9142bcf66ed87a1744397f8c567b9785ad36c6743e99475843ccadbf4dd4` |

Emulator (not hardware evidence): QEMU main test exit 0, no failed units; the cycle test exit 0.

Laptop run 8 (2026-12-18, request `20261218T183310Z`, `OneShot -Yes -Then windows -Restart -Load
-Gate05 -Recovery`, charger connected, about one hour, nothing typed on the stick): **verdict
PASS**.

- `fz-04-boot1`: 52 pass, 0 fail, 14 skip, 9 incomplete; `fz-04-boot2`: 32 pass, 0 fail, 2 skip,
  1 incomplete (the load, run next); recovery check B3: 4 pass, 0 fail.
- 45-minute `fz-05-load`: PASS, 8 workers, 2682 samples, maximum **91.5 C** at
  `cpu1-3-btm-thermal`, below the 95 C abort limit, stopped: completed. The guard capped the CPU
  in 2637 of 2682 samples (98 %), lowest cap reached 1440000 of 2956800 kHz, on both policies:
  hotter and capped harder than on c3 (90.0 C, lowest cap 2380800).
- Wi-Fi: 2457 MHz, 2.4 GHz, channel 10, -67 and -69 dBm, 0 disconnect events, downloads 3.0 and
  0.5 MB/s over 6.3 MB. The stick picked this network by itself from its saved profiles.
- The oops check read "taint=0 clean". The Android system was not started in this run, so the
  Android line that c4 tripped on did not appear: **the fix is covered by a unit test, not yet by
  a laptop run with Android up.**
- The laptop returned to Windows by itself; the stick's firmware entry was removed afterwards.
- Later the same evening, a manual c5 start had the Android container started (Android itself stopped
  within seconds, see candidate c6 below) and its kernel log held the
  `panic_on_oops` init line; the machine was shut down before the checks ran, so there is no
  `fz-accept` report. Run over that saved log on the Windows side, the old check flags 1 line and
  the c5 check flags 0. The owner accepted this as proof of the fix; an on-device report with
  Android up is still to come with a later run.

Laptop run 9 (2026-12-23, request `20261223T104244Z`, the same plus `-Android` and the SumatraPDF
installer on the stick, just under one hour, nothing typed): **verdict FAIL**, through two checks that belong to
the 0.5 rows.

- `fz-04-boot1`: 52 pass, 2 fail (SumatraPDF start, and the `fz-accept` line that sums it up);
  `fz-04-boot2`: 32 pass, 0 fail. 7-Zip ARM64 and x64 installed, started and survived the restart.
- SumatraPDF ARM64 installed, but ended with exit status 2: the check started a viewer without a display.
- `fz-waydroid lifecycle`: the Android session did not start, so nothing was installed.
- 45-minute `fz-05-load`: PASS, maximum **90.7 C**, capped in 2591 of 2689 samples (96 %), lowest
  cap 2188800 kHz. Recovery check: 4 pass, 0 fail. The laptop returned to Windows by itself.
- Both failures were traced to the checks, not to the system, and reproduced on the build computer with
  the c5 files. The fixes change the image, so they need a new candidate and a new run.

### Candidate c6 (2026-12-26)

c6 is c5 plus the corrected SumatraPDF and Android checks (pull request #91 and what was merged with it). The boot
images and the pinned base are the same.

| Item | Value |
|---|---|
| Build id | `viper-public-alpha-20261226.1` |
| Source commit | `96cdfb9b9cb4d10e0995af6eb35246b135611ba5` |
| Image | `FroodzOS-0.4.0-alpha.1-viper-c6.img`, 1660944384 bytes, sha256 `8cc0cd04c281622ea5ef3dd799aa2d16a352676df76af7e67b65821cfd36a771` |

A first start on 2026-12-26 reached the desktop and ran no test: the stick had been written without its logger
marker file and test files, so it stayed read-only. The Windows tool now checks for them before it restarts the
laptop (pull request #92).

Laptop run 10 (2026-12-26, request `20261226T135222Z`, the 45-minute load, the 0.5 checks, Android and
recovery, charger connected, one hour, nothing typed): **verdict FAIL**, through the Android row only.

- `fz-04-boot1`: 54 pass, 0 fail; `fz-04-boot2`: 33 pass, 0 fail; recovery check: 4 pass, 0 fail.
- 7-Zip ARM64, 7-Zip x64 and **SumatraPDF ARM64 installed, started and still started after the restart**; for
  SumatraPDF this is the first pass on the laptop.
- 45-minute `fz-05-load`: PASS, 2688 samples, maximum **90.7 C** at `cpu1-3-btm-thermal`, capped in 2593
  samples (96 %), lowest cap 2188800 of 2956800 kHz.
- Wi-Fi: 2422 MHz, 2.4 GHz, channel 3, -57 dBm, downloads 1.2 and 1.7 MB/s over 6.3 MB.
- Android: the session started on the right display, then Android stopped within a second because its binder
  devices were missing. Cause and fix: [ANDROID-0.5.md](../ANDROID-0.5.md). It needs a new image.
- The laptop returned to Windows by itself.

### Candidate c7 (2026-12-27)

c7 is c6 plus the Android start fix (pull request #93) and the more reliable automatic start (pull request #92). The
boot images, the menu and the pinned base are the same.

| Item | Value |
|---|---|
| Build id | `viper-public-alpha-20261227.1` |
| Source commit | `66445a3fcc5a6f4a70c5030583066303ccd935e8` |
| Image | `FroodzOS-0.4.0-alpha.1-viper-c7.img`, 1660944384 bytes, sha256 `fa1b2309a72f05d64d0040ce6ecd12682c8c55d4051eb490005e69e7c3f924c3` |

Laptop run 11 (2026-12-27, request `20261227T072535Z`, the same legs as run 10): **verdict FAIL, and incomplete.**

- `fz-04-boot1`: 54 pass, 0 fail; `fz-04-boot2`: 33 pass, 0 fail. The 7-Zip pair and SumatraPDF passed again.
- Android started in both boots, with working DNS and HTTPS. The check could not open the two apps, through a fault in
  the check itself: [ANDROID-0.5.md](../ANDROID-0.5.md).
- The 45-minute load ended after about 21 minutes because the owner pressed the power button: the screen had shown
  nothing new and looked frozen. It was not a fault. The load and the recovery check have **no result on c7**.
- Two faults seen on the way are fixed after c7: the load printed nothing for 45 minutes and so looked like a hang (it
  now shows a line every minute), and a second stop signal cut off the load's own report with its temperatures.
- Wi-Fi: 2422 MHz, 2.4 GHz, channel 3, -54 dBm. No 5 GHz access point was seen.

### Candidate c8 (2026-12-27)

c8 is c7 plus the fixes from run 11 (pull request #94). The boot images, the menu and the pinned base are the same.

| Item | Value |
|---|---|
| Build id | `viper-public-alpha-20261227.2` |
| Source commit | `bd5317179c56623a735e2fcefb48bed25eee68fd` |
| Image | `FroodzOS-0.4.0-alpha.1-viper-c8.img`, 1660944384 bytes, sha256 `6992ea76a17765ba7c11aae21b01a1e91c7e8e8acf9f027ba3e1629387fdd20d` |

Laptop run 12 (2026-12-27, request `20261227T091003Z`, the same legs as runs 10 and 11, hands-off): **every leg ran and no check failed; `fz-04-all` verdict PASS.**

- `fz-04-boot1`: 54 pass, 0 fail; `fz-04-boot2`: 33 pass, 0 fail. Both are INCOMPLETE as reports because the questions
  for a person were not asked in this hands-off run. The 7-Zip pair and SumatraPDF passed, also after the restart.
- Android: first PASS. Both apps opened, and opened again with their data after the restart:
  [ANDROID-0.5.md](../ANDROID-0.5.md).
- 45-minute `fz-05-load`: PASS, 2688 samples, maximum **90.7 C** at `cpu1-3-btm-thermal`, capped in 2616 samples
  (97 %), lowest cap 2188800 of 2956800 kHz.
- `fz-04-recovery`: PASS. The laptop returned to Windows by itself.
- Wi-Fi: 2422 MHz, 2.4 GHz, channel 3, -53 and -54 dBm, downloads 1.8 MB/s over 6.3 MB. No 5 GHz access point was seen.
- `fz-beta-gate.py`, used as a rehearsal: rows 1, 2, 4, 5 and 6 PASS; row 3 MISSING, because 5 GHz was not reached.

### Tool fixes after the runs

Both were merged on 2026-12-10 (pull request #66). They change only the Windows tool, not the
image.

1. GPT stick: Windows gives the EFI system partition no drive letter. `fz-stick-test.ps1` now
   assigns one after checking that the disk is the USB Kingston stick.
2. Setup read only the first line of the multi-line firmware `displayorder` and left its new entry
   in the normal boot order; the entry was removed by hand. Setup now reads the whole list and rolls
   back if the entry is still there.

### Not proven on hardware

- Microphone (needs a person).
- Bluetooth pairing with a device.
- Forced power-off during a one-time start.
- GPU test A (optional, parked).
- B1's human questions on c1: both c1 runs were hands-off, so they were not asked and the c1
  verdict stays INCOMPLETE as recorded. They were asked and answered yes on c2 (run 4 above).
- `fz-accept`'s own prompts (desktop usable, pointer/click, brightness slider) are not asked by
  `fz-04-boot1` and stay skipped.
- B3: `fz-04-recovery` (text console) did not run on c1; it ran and passed on c2 (below).
- `fz-04-all` runs the load with an abort limit of 100 C on purpose, so that the thermal guard (from
  90 C), not the load tool, limits the heat. The peak of 90.7 C stayed below the 95 C gate, but the
  log does not show whether the guard or the cooling held it there.

### Release status

No tag and no release. The newest candidate, c8, passed every leg on 2026-12-27. The 45-minute load gate first passed on candidate c3 on 2026-12-14. B1's eight human questions were answered yes on candidate c2 on
2026-12-13 (the c1 B1 verdict stays INCOMPLETE as recorded). B1's automatic checks and the
10-minute load passed, and B3 (`fz-04-recovery`) passed on c2. `v0.4.0-alpha.1` stays blocked on
the owner's rights review (Helium trademark/artwork) and the signing key.

## Supported, not supported, experimental

Proposed scope: [SUPPORT-MATRIX-0.4.md](SUPPORT-MATRIX-0.4.md) (not accepted). Proposed safety
contract: [SAFETY-0.4.md](SAFETY-0.4.md) (not accepted). The c1 rows cited there are candidate
evidence, not an accepted scope.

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
  thermal backstops; the c1 kernel has a 10 s emergency power-off delay, but a forced power-off was
  not exercised.
- No suspend; Wi-Fi after resume is not supported.
- No in-place update; re-imaging erases `FROODZ_PERSIST`.
- The left and right speakers are reversed on some boots; `fz-swap-lr` swaps them. Sound output is
  not re-tested.
- The persistent partition is unencrypted; KDE Wallet is off.
- Secure Boot must be off.
- Gestures, microphone, jack and Bluetooth pairing are not claims. c1 passed the camera, software
  video, Wi-Fi and Bluetooth adapter/service checks; pairing was not tested.

The remaining sections (get it, keeping files, sound, firmware, legal, use at your own risk)
follow the [0.3 alpha skeleton](RELEASE-NOTES-0.3.0-alpha.1-hellcat.md) and are completed at
release.
