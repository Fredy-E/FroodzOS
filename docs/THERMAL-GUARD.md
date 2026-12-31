# Thermal guard

FroodzOS runs a small userspace guard, `fz-thermal-guard`, because the 83N3
device tree gives Linux no usable thermal policy: the 20 CPU/cpuss zones have
only a 115 C critical trip, no passive trip and no cooling map, the GPU zones
are off, and the fan has no driver.  Nothing throttles the CPU before the
kernel's emergency shutdown.

## What it does

It reads every `/sys/class/thermal/thermal_zone*/type` and `temp` every 2 s
(configurable), ignoring unreadable zones and values at or below -40 C or at or
above 150 C.  If no zone is readable it logs that once and keeps trying.

* **Stage 1** (default 83 C, 2 consecutive samples, CPU/cpuss/gpuss zones
  only): steps each `policy*/scaling_max_freq` down one frequency level per
  poll while any CPU zone is still at or above the trigger.  When the hottest
  CPU zone is at or above 88 C (configurable), each poll moves down four
  levels (`fast_step_levels`) instead of one, which gives an all-core load a
  faster brake; below 88 C it moves one level.  The next level is the next
  lower entry in `scaling_available_frequencies`; when that list is unreadable
  each level is 12 percent of the policy's original maximum.  The cap never
  goes below `cpuinfo_min_freq` (or `scaling_min_freq` when that is higher), or
  the lowest listed frequency when no minimum is readable, and a fast step
  stops at that floor too.  It never raises a policy that is already lower.
  If there is no cpufreq it logs that and keeps running.  The cap is stepped
  back up one level at a time after every CPU zone has stayed below 76 C for
  20 s (hysteresis, one level per hold), and the exact previous values are
  restored on SIGTERM and by the service's `ExecStopPost` after a crash.  A
  small state file under `/run/froodzos` makes the crash restore possible.
  Restoring is suppressed only while a stage-2 hold is recorded.  A capped
  policy that something else raises again is stepped down again while the CPU
  is hot.  Every cap log line carries the real number of levels moved, the new
  level in kHz and `fast` when the fast step applied.  On the laptop (2026-12-30, still with
  90 C) it held an all-core load at 90.7 C or less in every run.
* **Stage 2** (default 105 C, 3 consecutive samples, any readable zone):
  writes a clear line to the journal and `/dev/kmsg`, then runs
  `systemctl poweroff`.  Before the poweroff it caps every cpufreq policy, even
  if stage 1 never fired (for example when only a PMIC zone is hot), without
  replacing values already saved by stage 1.  It records a persistent hold in
  the state file before calling `systemctl poweroff`, so neither the guard's
  shutdown path nor `ExecStopPost`/`--restore` returns the CPU to full speed
  while the laptop is still overheating.  The request is
  `systemctl --no-block poweroff`.  After an accepted request the cap stays
  until the power is off.  If it is refused, the hold is cleared and stage 2
  retries in 60 s; if it gives no answer within 30 s, the hold and the cap are
  kept and it asks again in 60 s while still hot.  A hold is released by
  temperature only: every CPU zone below 76 C for 20 s and no zone at the
  stage 2 temperature.  This also applies to a guard that starts again in the
  same boot with a hold recorded; stopping it does not restore the cap.  A status line with the hottest zone is logged
  once a minute, so a test boot records how hot the laptop became.

Only `scaling_max_freq` is ever written.  The guard never writes a thermal-zone
attribute, a cooling device, an hwmon or embedded-controller register,
remoteproc state or a power state, and it does not try to drive the fan.

## PMIC temp-alarm zones

The seven PMIC `temp-alarm` zones (for example `pm8550-thermal`) measure the
PMIC die with a coarse stage ADC: their reported value can jump a whole stage,
so it is not a continuous CPU temperature.  The guard therefore never uses
them for stage 1 (CPU throttling), only for stage 2.  A PMIC reading at or
above the stage-2 threshold is a real PMIC stage alarm; the normal 3-sample
confirmation still applies, and the journal line marks the reading as
`PMIC temp-alarm, coarse stage value`.

## Service

The unit keeps a normal CPU and I/O priority: a safety daemon must not be
starved when the machine is loaded.  It runs with `OOMScoreAdjust=-900` so the
kernel prefers to kill other work first.  It deliberately omits
`ProtectClock=yes`: systemd would then add a `DeviceAllow=` rule, which closes
the automatic device policy and prevents opening `/dev/kmsg`.

## Configuration

Values live in `/etc/froodzos/thermal-guard.conf`.  An invalid file is not
fatal: the service logs the error to the journal and `/dev/kmsg` and runs with
the built-in defaults, so a typo does not leave the laptop unprotected.
`--status` prints the error, then the status with defaults, and exits 2.
Bounds: stage 1 50 C to below 95 C (it must also stay below stage 2), the fast
step must be above stage 1, below stage 2 and below 98 C, stage 2 80-110 C,
release 30-104 C and below stage 1; fast step 1-12 levels, sample counts 1-30,
release 1-3600 s, poll 1-15 s, summary 10-3600 s.  An invalid stage 1 trigger
above 95 C is refused so the guard always slows the CPU before the 95 C abort.
**Stage 2 cannot be raised above 110 C.**

## Limits and the laptop check

The guard does not drive the fan; on the 83N3 `fz-fan-helper` does (`docs/FAN.md`).  It also
cannot prevent a sensor failure, and its stage-2 action is a clean software
poweroff, not a hardware cutoff.
The limit was 90 C until 2026-12-31. 83 C is chosen so that a full load stays
below 85 C with the fan running; on 2026-12-31 45 minutes of full load reached 83.6 C.  `CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS`
is set to 10000 in `boards/lenovo-83n3/kernel.config`, but that only takes
effect with the next kernel build.  The shipped value 0 means the kernel has no
forced fallback at all: at the 115 C critical trip it asks for an orderly
shutdown and nothing else happens if that hangs.  With 10000 the kernel forces
the power off 10 s after asking.

On the laptop, the one check to run later is:

```
fz-thermal-guard --status
```

It prints the configured thresholds, every readable zone with its type and
temperature, the hottest zone, the cpufreq maximum/minimum and any recorded
cap.  To see the guard's own log lines use `journalctl -u fz-thermal-guard`.
