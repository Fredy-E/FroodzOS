# FroodzOS 0.4 Viper safety contract — DRAFT

**Draft of 2026-12-04. Not accepted by the owner; no 0.4 image or release exists.** This document
proposes the safety commitments for a 0.4 alpha. It is not a test report. The code named below is
in this repository's main branch but in no released image, except where a row says
otherwise (the kernel and device-tree changes are in main, but no kernel or device tree has been rebuilt from them).

## Scope

0.4 covers **data safety and thermal safety** only. Security hardening is deferred to 0.9-1.0 in
the plan. This contract does not claim that the laptop is safe against a hostile program, a root
user, a firmware fault or a hardware failure.

The safety case rests on five things:

1. a kernel setting for a 10 s thermal emergency-poweroff delay, which needs a rebuild and has not been built;
2. a userspace thermal guard that caps CPU frequency and requests a clean poweroff;
3. a one-command read-only power/thermal/disk check with an opt-in bounded load;
4. an internal-NVMe read-only guard that runs before udev;
5. B1-B3 evidence from the exact candidate, including a clean shutdown and recovery.

## Current code state

| Item | Code state today | Test state today |
|---|---|---|
| `CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS` | Kernels built so far use `0`, so there is no forced power-off fallback. Main sets `10000` in `boards/lenovo-83n3/kernel.config`, which would add a 10 s delay after the orderly request only after a kernel rebuild; that rebuild has not happened. | No 0.4 kernel has been built with `10000`. The built config and `/proc/config.gz`, if present, are not verified. |
| `fz-thermal-guard` | Code, config and systemd unit in main (not in a release). Stage 1 starts at 90 C after 2 samples and steps each CPU policy's cap down one frequency level per 2 s poll while a CPU zone stays at or above 90 C, never below `cpuinfo_min_freq`/`scaling_min_freq`; it steps the cap back up one level per 20 s hold after all CPU zones stay below 82 C. Stage 2 requests `systemctl poweroff` at 105 C after 3 samples. It writes only `policy*/scaling_max_freq`; it never writes a thermal zone, cooling device, hwmon, EC, remoteproc or power state. | Unit tests exist, including the 90 C gradual stepping. Ran in QEMU on combined test builds, which are not release candidates. Ran on the laptop in the r50 test build (not a release candidate), but with the old one-step cap: it dropped both CPU groups from 2957 to 710 MHz at 95.1 C and the temperature held at 85 to 86 C (peak 95.5 C). The new gradual behaviour is unit-tested only; no laptop load has run with it. Stage 2 (105 C power-off) has not been exercised. Not built into a 0.4 image. |
| `fz-powercheck` | Read-only battery, AC, cpufreq, cpuidle, thermal and disk checks in main (not in a release). `--load` is the only heat source. It requires 20 readable CPU/cpuss zones before starting and during the load, samples every zone about once a second, and stops/fails at the abort temperature (default 95 C, clamped to at most 100 C). It never writes a thermal, cooling, hwmon, cpufreq or power-state attribute and never writes the internal disk. | Unit tests exist. Ran in QEMU on combined test builds, which are not release candidates; there `--load` refused to start without external power. Ran on the laptop in the r48 and r50 test builds: the load stopped at 95 C on r48 and ran the full 10 minutes on r50 (peak 95.5 C, guard cap active). Not built into a 0.4 image. |
| `fz-04-boot1`, `fz-04-boot2`, `fz-04-recovery` | One-command wrappers in main (not in a release). They merge child reports and write one JSON and one text report per boot, through a temporary file, `fsync` and rename. A skipped required human check makes the verdict INCOMPLETE, never PASS. An interrupted run still writes a report when a report destination exists. | Unit tests exist. `fz-04-recovery` ran once in QEMU on a combined test build, which is not a release candidate: it wrote its report to a `--report-dir`, and its USB write check failed there because that boot mount is read-only. `fz-04-boot1` and `fz-04-boot2` have not run in QEMU; they ran on the laptop in the r48 to r50 test builds (r50: 47 and 32 checks passed, none failed, human questions skipped). Not built into a 0.4 image. |
| Pre-udev internal-NVMe guard | `fz-internal-disk-ro.service` runs before `systemd-udevd`, loads `nvme`, and sets `nvme*` block nodes read-only. This root service is the working protection. The udev rule inside the initramfs is inert because the public initramfs has no `nvme.ko`; `validate-live-initramfs.py --require-disk-ro` fails closed if the rule or `blockdev` is absent. The older udev rule remains as a later layer. | Unit tests exist. Ran in QEMU on a combined test build with a stand-in NVMe disk; the disk and its partitions were read-only before udev started. That build is not a release candidate. On the laptop (r50 test build, not a candidate) `fz-04-boot1` found all five internal NVMe nodes read-only after boot; that the flag is set before udev opens them is shown only in QEMU. Not built into a 0.4 image. The older udev rule has earlier laptop evidence in main. |
| Brightness persistence | `fz-persist` binds `/var/lib/systemd/backlight` from the persistent partition; `fz-backlight-max` applies the saved value and clamps it to at least 10% of the device range. | Code only (in main, unreleased). The backlight service ran in QEMU on combined test builds, which are not release candidates. No persistence test on a 0.4 candidate or the laptop. |
| One-Shot BootNext (stick test automation) | `tools/fz-stick-test.ps1` (elevated PowerShell, every change needs `-Yes`) creates at most ONE firmware boot entry for the test stick and arms its one-time start (`bootsequence`); it never changes the firmware boot order, timeout or default, never alters or deletes `{bootmgr}`, and removes only the entry it created. The stick side (`fz-04-autorun`, flag `fz_test_autorun=1`) moves its request aside before starting and refuses stale or malformed requests; the menu's one-shot `next_entry` is cleared on use. The identity gate is label `KESTREL_A64`, `Kingston DataTraveler 3.0`, USB, not dirty. | Unit tests and static safety tests exist. The menu logic ran in the emulator against the stick's real GRUB (six cases). On the laptop (r51 test build, 2026-12-07): the firmware accepted the entry and started the stick once; its boot order stayed `{bootmgr}` only and the one-time start was consumed; the next restart from Linux went to Windows. r52 adds one firmware-variable write from Linux, approved by the owner on 2026-12-08 (option A): only `BootNext`, only when the entry is unique and active, `BootCurrent` shows this boot came from it and no other one-time start is set; it is read back, taken back if it does not match, withdrawn on failure or interrupt, and nothing else in firmware is touched. It ran against a real guest efivarfs in the emulator and then on the laptop (2026-12-08): the firmware accepted the write and the one-time start brought the stick back for the second half. After that run the firmware's own `BootOrder` read `0004 0001`: the firmware added `Boot0001` "EFI USB Device (KingstonDataTraveler 3.0)" at the end (Windows is still first, `BootNext` is gone, our entry `Boot0000` is unchanged); neither our Windows tool nor the Linux side wrote it, so "the boot order is never changed" holds for our code but not for the firmware's own bookkeeping. What a forced power-off during a one-time start does is not tested. This is a firmware-level change, approved by the owner on 2026-12-06 (one entry, one-time start only). |

## Required B1-B3 safety evidence

### B1 — candidate boot from its own release menu

- `sudo fz-04-boot1` runs `fz-accept` stage 1, then
  `fz-powercheck --battery --ac --cpu --thermal --disk --expect-disk`, then the human checks, then
  the load last.
- The load is `fz-powercheck --load --minutes 10 --abort-c 95`. It starts only on external power
  and with readable CPU temperatures. A `--no-load` run or a load shorter than 10 minutes ends
  INCOMPLETE, not PASS.
- At or above 95 C the load stops and fails. This is a **fail**, not a warning.
- The owner is present, the charger is connected, the lid is open and the laptop is on a hard
  surface. If the machine shuts down, record the maximum and stop.
- A normal poweroff ends the boot.

### B2 — same entry after a normal shutdown

- `sudo fz-04-boot2` runs `fz-accept` stage 2, the same read-only power/thermal/disk checks, and
  asks whether brightness was restored.
- AC is informational here; B2 has no charger requirement.

### B3 — recovery text entry

- `sudo fz-04-recovery` checks that the session is a text console, that the USB stick accepts a
  write, and that the internal NVMe nodes are read-only. It fails when nothing is mounted at the
  boot mount. It leaves the normal poweroff to the owner.
- The next boot's shutdown record confirms the poweroff.

## Thermal limits and backstops

- The userspace guard requests a clean poweroff at 105 C; this is a software action, not a
  hardware cutoff.
- The kernel's 115 C critical trip is the only kernel thermal backstop. The running kernel has no
  forced power-off fallback: it was built with `0`. Main's `10000` would add a 10 s
  delay after the orderly request only after a kernel rebuild, which has not happened.
- After a stage 2 poweroff request the CPU cap stays. A hold survives a restart of the guard and is
  released only when temperatures are back to normal. Stopping the guard during a hold does not
  restore full speed.
- There is no fan control and no fan tachometer. The firmware fan curve is not replaced. The plan
  does not bind the embedded controller and does not claim a fan device.
- CPU/cpuss thermal zones have only a 115 C critical trip, no passive trip and no cooling map. The
  userspace guard is therefore load-bearing for normal thermal behaviour.
- The load abort threshold is 95 C. A load that reaches it is a failed check even if the machine
  survives.

## Data-safety limits

- The internal-NVMe guard is **data safety, not a security boundary**. A root program can clear the
  read-only flag. Security hardening remains deferred.
- The guard covers only `nvme*` devices: the internal disk and a Thunderbolt/PCIe NVMe disk. An
  NVMe disk in a USB enclosure appears as `sd*` and is not covered. The USB boot stick and its
  persistent partition stay writable.
- The persistent partition is unencrypted. The "keep files" entry trusts any drive labelled
  `FROODZ_PERSIST`; unplug drives that were not prepared for this boot.
- Re-imaging erases `FROODZ_PERSIST`. A backup and a restore check are required before the
  candidate is written.
- The USB stick's dirty flag must not be cleared silently.

## Failure handling

- If a safety check fails, publish nothing and keep the failed evidence.
- The candidate may ship only as an alpha with a written thermal limitation accepted by the owner,
  and with no GPU work, if the load fails and the owner accepts the limitation.
- If a code fix changes the image, rebuild and re-run all three boots on the new bytes. Do not
  retag and do not reuse a build id.
- A skipped required human check is INCOMPLETE, never PASS.
- Emulator results are never hardware evidence, including for the disk guard.

## Open before the safety contract is closed

1. 0.3 released and its safety list closed; otherwise 0.4 is re-scoped.
2. Owner acceptance of this safety list and the claim boundary in
   [SUPPORT-MATRIX-0.4.md](SUPPORT-MATRIX-0.4.md).
3. The safety code, now merged into main, built into the exact candidate from committed sources.
4. The built kernel's emergency-poweroff setting verified: kernels built so far (`0`) give no forced
   fallback; the 10 s delay needs a rebuild with `10000`.
5. B1-B3 pass on the exact candidate, including the 10-minute load and a clean recovery poweroff.
6. The candidate's reports name the board, the evidence class and every check.
