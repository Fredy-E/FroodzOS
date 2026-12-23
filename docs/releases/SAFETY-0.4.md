# FroodzOS 0.4 Viper safety contract — DRAFT

**Draft of 2026-12-04; c1 evidence added 2026-12-10. Not accepted by the owner; no release
exists.** This document proposes the safety commitments for a 0.4 alpha. It is not a test report.
The code named below is in this repository's main branch. Candidate c1 is a 0.4 image on which
parts of it ran; the table marks the c1 evidence where it changes a row. c1 is a candidate only:
no tag and no release exists.

## Scope

0.4 covers **data safety and thermal safety** only. Security hardening is deferred to 0.9-1.0 in
the plan. This contract does not claim that the laptop is safe against a hostile program, a root
user, a firmware fault or a hardware failure.

The safety case rests on five things:

1. a kernel setting for a 10 s thermal emergency-poweroff delay; candidate c1's kernel was built
   with it;
2. a userspace thermal guard that caps CPU frequency and requests a clean poweroff; it ran during
   c1's 10-minute load;
3. a one-command read-only power/thermal/disk check with an opt-in bounded load; it ran on c1;
4. an internal-NVMe read-only guard that runs before udev; c1's boot check found the internal NVMe
   nodes read-only after boot;
5. B1-B3 evidence from the exact candidate, including a clean shutdown and recovery; on c1, B1's automatic
   checks and load and B2 passed; the owner decided on 2026-12-11 to skip B1's human questions for
   0.4 (reversed 2026-12-13: the eight human questions were answered yes on candidate c2), and B3
   passed on candidate c2 on 2026-12-13.

## Current code state

| Item | Code state today | Test state today |
|---|---|---|
| `CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS` | Main sets `10000` in `boards/lenovo-83n3/kernel.config`, which adds a 10 s delay after the orderly request. Candidate c1's kernel was built with it. | Candidate c1's kernel reports a 10000 ms delay and passed the kernel-backstop check on 2026-12-08 (pinned `#4 SMP PREEMPT_DYNAMIC Tue Dec  8 21:26:37 EET 2026`, `uname -v`). A forced power-off was not exercised. |
| `fz-thermal-guard` | Code, config and systemd unit in main (not in a release). Stage 1 starts at 90 C after 2 samples and steps each CPU policy's cap down one frequency level per 2 s poll while a CPU zone stays at or above 90 C, never below `cpuinfo_min_freq`/`scaling_min_freq`; it steps the cap back up one level per 20 s hold after all CPU zones stay below 82 C. Stage 2 requests `systemctl poweroff` at 105 C after 3 samples. It writes only `policy*/scaling_max_freq`; it never writes a thermal zone, cooling device, hwmon, EC, remoteproc or power state. | Unit tests exist, including the 90 C gradual stepping. Ran in QEMU on combined test builds, which are not release candidates. Ran on candidate c1 during the 2026-12-09 10-minute load; the load peaked at 90.7 C and completed. The stick's journal snapshot ends when the load starts, so whether stage 1 engaged is **not recorded**. Stage 2 (105 C power-off) has not been exercised. |
| `fz-powercheck` | Read-only battery, AC, cpufreq, cpuidle, thermal and disk checks in main (not in a release). `--load` is the only heat source. It requires 20 readable CPU/cpuss zones before starting and during the load, samples every zone about once a second, and stops/fails at the abort temperature (default 95 C, clamped to at most 100 C). It never writes a thermal, cooling, hwmon, cpufreq or power-state attribute and never writes the internal disk. | Unit tests exist. Ran in the c1 emulator tests. Ran on candidate c1: run 1 read the power/thermal data; run 2 ran the 10-minute load (8 workers, 599 samples, abort limit 100 C, peak 90.7 C, completed). |
| `fz-04-boot1`, `fz-04-boot2`, `fz-04-recovery` | One-command wrappers in main (not in a release). They merge child reports and write one JSON and one text report per boot, through a temporary file, `fsync` and rename. A skipped required human check makes the verdict INCOMPLETE, never PASS. An interrupted run still writes a report when a report destination exists. | Unit tests exist. `fz-04-recovery` ran once in QEMU on a combined test build, which is not a release candidate: it wrote its report to a `--report-dir`, and its USB write check failed there because that boot mount is read-only. `fz-04-boot1` and `fz-04-boot2` ran on candidate c1 in both laptop runs (boot 1: 52 pass, 0 fail; boot 2: 32 pass, 0 fail). `fz-04-recovery` passed on the laptop on candidates c2 (2026-12-13), c3, c4 (2026-12-14) and c5 (2026-12-18), 4 pass, 0 fail each time. |
| Pre-udev internal-NVMe guard | `fz-internal-disk-ro.service` runs before `systemd-udevd`, loads `nvme`, and sets `nvme*` block nodes read-only. This root service is the working protection. The udev rule inside the initramfs is inert because the public initramfs has no `nvme.ko`; `validate-live-initramfs.py --require-disk-ro` fails closed if the rule or `blockdev` is absent. The older udev rule remains as a later layer. | Unit tests exist. Ran in QEMU on a combined test build with a stand-in NVMe disk; the disk and its partitions were read-only before udev started. That build is not a release candidate. On candidate c1, boot 1 on 2026-12-08 found the internal NVMe nodes read-only after boot; that the flag is set before udev opens them is still shown only in QEMU. The older udev rule has earlier laptop evidence in main. |
| Brightness persistence | `fz-persist` binds `/var/lib/systemd/backlight` from the persistent partition; `fz-backlight-max` applies the saved value and clamps it to at least 10% of the device range. | Code only (in main, unreleased). The backlight service ran in QEMU on combined test builds, which are not release candidates. Not tested on candidate c1. |
| One-Shot BootNext (stick test automation) | `tools/fz-stick-test.ps1` (elevated PowerShell, every change needs `-Yes`) creates at most ONE firmware boot entry for the test stick and arms its one-time start (`bootsequence`); it never changes the firmware boot order, timeout or default, never alters or deletes `{bootmgr}`, and removes only the entry it created. The stick side (`fz-04-autorun`, flag `fz_test_autorun=1`) moves its request aside before starting and refuses stale or malformed requests; the menu's one-shot `next_entry` is cleared on use. The identity gate is label `KESTREL_A64`, `Kingston DataTraveler 3.0`, USB, not dirty. | Unit tests and static safety tests exist. The menu logic ran in the emulator against the stick's real GRUB (six cases). On the laptop (r51 test build, 2026-12-07): the firmware accepted the entry and started the stick once; its boot order stayed `{bootmgr}` only and the one-time start was consumed; the next restart from Linux went to Windows. r52 adds one firmware-variable write from Linux, approved by the owner on 2026-12-08 (option A): only `BootNext`, only when the entry is unique and active, `BootCurrent` shows this boot came from it and no other one-time start is set; it is read back, taken back if it does not match, withdrawn on failure or interrupt, and nothing else in firmware is touched. It ran against a real guest efivarfs in the emulator and then on the laptop (2026-12-08): the firmware accepted the write and the one-time start brought the stick back for the second half. After that run the firmware's own `BootOrder` read `0004 0001`: the firmware added `Boot0001` "EFI USB Device (KingstonDataTraveler 3.0)" at the end (Windows is still first, `BootNext` is gone, our entry `Boot0000` is unchanged); neither our Windows tool nor the Linux side wrote it, so "the boot order is never changed" holds for our code but not for the firmware's own bookkeeping. What a forced power-off during a one-time start does is not tested. This is a firmware-level change, approved by the owner on 2026-12-06 (one entry, one-time start only). |

## Required B1-B3 safety evidence

### B1 — candidate boot from its own release menu

- `sudo fz-04-boot1` runs `fz-accept` stage 1, then
  `fz-powercheck --battery --ac --cpu --thermal --disk --expect-disk`, then the human checks, then
  the load last.
- **B1's human checks: skipped by the owner on 2026-12-11, asked and answered yes on c2 on
  2026-12-13** (`fz-04-boot1-20261213T084313Z`). The c1 verdict stays INCOMPLETE as recorded
  because c1 did not ask them; B1's automatic checks and the load passed on c1.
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
- Evidence: candidate c2, 2026-12-13, run by itself as the third boot of the one-boot test
  (`fz-04-recovery-20261213T082829Z`): 4 pass, 0 fail.

## Thermal limits and backstops

- The userspace guard requests a clean poweroff at 105 C; this is a software action, not a
  hardware cutoff.
- The kernel's 115 C critical trip is the only kernel thermal backstop. Candidate c1's kernel
  carries the 10 s emergency power-off delay (`10000` ms), but a forced power-off was not
  exercised.
- After a stage 2 poweroff request the CPU cap stays. A hold survives a restart of the guard and is
  released only when temperatures are back to normal. Stopping the guard during a hold does not
  restore full speed.
- There is no fan control and no fan tachometer. The firmware fan curve is not replaced. The plan
  does not bind the embedded controller and does not claim a fan device.
- CPU/cpuss thermal zones have only a 115 C critical trip, no passive trip and no cooling map. The
  userspace guard is therefore load-bearing for normal thermal behaviour.
- The c1 10-minute load on 2026-12-09 peaked at 90.7 C at `cpu1-3-btm-thermal`
  (`thermal_zone21`), below the 95 C gate. The run used abort limit 100 C, the tool's maximum; it
  completed (8 workers, 599 samples, 10.00 min). The stick's journal snapshot ends when the load
  starts, so whether the guard's stage-1 cap engaged is **not recorded**.
- The load abort threshold in this contract is 95 C. A load that reaches it is a failed check even
  if the machine survives. The c1 run used the tool's maximum abort of 100 C and stayed below
  95 C, so the gate was not reached.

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
- Raw writes to a removable stick need a volume lock. On 2026-12-08 the first write attempt only
  removed the drive letter (`mountvol /D`) and did not lock the volume; exactly the first 1 MiB
  (the new partition table) was written before Windows refused with "Access denied". The backup
  showed the rest of the disk unchanged. The successful write locked and dismounted the volume
  first (`FSCTL_LOCK_VOLUME` + `FSCTL_DISMOUNT_VOLUME`). `Set-Disk -IsOffline` is not supported for
  removable media. Back up the stick first.

## Failure handling

- If a safety check fails, publish nothing and keep the failed evidence.
- The candidate may ship only as an alpha with a written thermal limitation accepted by the owner,
  and with no GPU work, if the load fails and the owner accepts the limitation.
- If a code fix changes the image, rebuild and re-run all three boots on the new bytes. Do not
  retag and do not reuse a build id.
- A skipped required human check is INCOMPLETE, never PASS.
- Emulator results are never hardware evidence, including for the disk guard.

## Open before the safety contract is closed

1. Done: 0.3 is released (`v0.3.0-alpha.1`, 2026-12-04). It has no separate safety list.
2. Owner acceptance of this safety list and the claim boundary in
   [SUPPORT-MATRIX-0.4.md](SUPPORT-MATRIX-0.4.md).
3. B3 (`fz-04-recovery`) passed on candidate c2 (2026-12-13: text console, USB stick writable,
   internal NVMe read-only, 4 pass, 0 fail). B1's automatic checks, B2 and the 10-minute load have
   passed; B1's human questions were answered yes on c2 (2026-12-13).
4. A forced power-off during a one-time start has not been tested. The 45-minute load passed on c3
   (2026-12-14, maximum 90.0 C) and c5 (2026-12-18, maximum 91.5 C), both with abort at 95 C.
5. The candidate's reports name the board, the evidence class and every check.
6. Rights review, signing, the release checks and the owner's tag authorisation. The alpha tag
   stays blocked on the owner's rights review (Helium trademark/artwork) and signing key.
