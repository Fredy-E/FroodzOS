# Fan tool (`fz-fan`) and helper (`fz-fan-helper`)

`fz-fan` is a standard-library Python tool for exactly one laptop: the Lenovo
IdeaPad Slim 3 15Q8X10 (model 83N3, EC firmware 1.24.0). Fan reading has worked
on the laptop (1,758 RPM at 35 C); setting it has only been tested against a
simulated controller. **Not yet run on the laptop** for control.

## Commands

- `sudo fz-fan status [--json]` reads without changing anything: laptop
  identity, that no kernel driver owns address 0x76, fan-1 RPM and the hottest
  thermal zone. It sends exactly one EC transaction, the 0x22 read.
- `sudo fz-fan test --yes [--pwm 75..160] [--seconds 10..120]` runs one
  bounded test (defaults PWM 128, 60 s). It is root only. It refuses unless
  identity and bus are certain, the first fan RPM read is valid, the hottest
  zone is below 70 C, and `fz-thermal-guard` is active
  (`systemctl is-active fz-thermal-guard`). It reads RPM, sets PWM through
  0x30, samples RPM and temperature every second, stops early at 78 C or when
  RPM is 0 for 10 s after start, and always returns control to the firmware
  (normal end, error, Ctrl-C, SIGTERM or SIGHUP). The give-back is retried
  three times; if it still fails it prints a loud `ALARM` and the result is
  FAIL. It writes `/run/froodzos/fz-fan-test.json` (or `--result PATH`) and
  prints `PASS` or `FAIL` with reasons.
- `sudo fz-fan release` is the recovery command. Root only and identity
  checked, it sends only the 0x30 give-back command.

## Experimental helper (`fz-fan-helper`)

`fz-fan-helper` is one standard-library Python file. It reuses `fz-fan`'s own
identity check, bus search and write allow-list (not copied byte sequences).
It polls the hottest zone and RPM every 2 s.

| Hottest zone | PWM |
|---|---|
| below 55 C | firmware control (released at 54 C or below) |
| 58 to below 63 C | 100 |
| 63 to below 68 C | 115 |
| 68 to below 73 C | 130 |
| 73 to below 78 C | 145 |
| 78 C and above | 160 |

Control starts at 58 C and returns to firmware at 54 C or below: 4 C
hysteresis. Each curve step also has 4 C hysteresis before it steps down, and
no change is made more often than every 5 s. PWM never goes below 100 or above
160 while the helper has control. It starts at 100 because
the firmware already ran 1,758 RPM at 35 C, faster than PWM 75 (about 1,500 RPM). The battery/CPU thermal guard stays in
charge: the helper never replaces or weakens `fz-thermal-guard`.

It fails safe and gives control back to the firmware on stop, on any
exception, on SIGTERM, SIGINT or SIGHUP, when temperature or RPM cannot be
read three times in a row, and when RPM stays 0 for 10 s while it has control.
The systemd unit has `Type=notify`, a watchdog (`WatchdogSec=15`),
`ExecStopPost=/usr/local/sbin/fz-fan release`, `Restart=no`, and `After` and
`Requires` on `fz-thermal-guard`. A hung helper is killed by the watchdog and
released by `ExecStopPost`.

The unit is **off by default**: it is not enabled in the image and has
`ConditionKernelCommandLine=fz_fan=1`; a normal boot never starts it. Start it
by hand with `sudo /usr/local/sbin/fz-fan-helper` (or enable the unit and boot
with `fz_fan=1`). No menu entry changed. The 20 s queue item is `fantest`
(`fz-fan test --yes --pwm 128 --seconds 20`), not the helper; its queue limit
is 40 s and on timeout the queue sends SIGTERM, waits for the three give-back
retries, then runs `fz-fan release` once and says so.

- `sudo fz-fan-helper --status` prints whether it runs, who has control, RPM,
  PWM and temperature from `/run/froodzos/fz-fan-helper.state`.
- `sudo fz-fan-helper --dry-run` shows decisions and writes nothing to the
  controller.

## How to stop

For the test, press Ctrl-C (SIGINT), or send SIGTERM or SIGHUP. The test
catches any of these, stops sampling and sends the give-back command before
exiting. Wait for `returned fan control to firmware`. For the helper, stop it
with Ctrl-C, SIGTERM/SIGHUP or `systemctl stop fz-fan-helper`; it also returns
control itself and the unit runs `fz-fan release` afterwards. If the loud
`ALARM` says control was not returned, run `sudo fz-fan release` and check
that the fan returns to normal; if it still fails, power the laptop off and
on. The same holds if a program is killed with SIGKILL: nothing can run after
that, so the fan keeps the set speed until `fz-fan release` or a power cycle.

## Identity, bus and driver

Identity must match the device-tree model `Lenovo IdeaPad Slim 3 15Q8X10`
and/or DMI product `83N3` (vendor `LENOVO`); any contradicting source or no
source refuses the command. The EC is at I2C address 0x76. Its bus is not
assumed to be 5: the tool scans `/sys/bus/i2c/devices/i2c-*`, resolves each
`of_node` symlink, and requires exactly one to end in
`/geniqup@bc0000/i2c@b94000`. It refuses if zero or several buses match or if
`/sys/bus/i2c/devices/<bus>-0076/driver` exists (a kernel driver such as
`qcom-hamoa-ec` owns the EC). It talks to `/dev/i2c-N` directly with the
`I2C_RDWR` ioctl (`0x0707`), with no `i2c-tools` dependency. Bus discovery is
from the controller path in the omarchy-slim3x helper source:
https://gitlab.com/openresearchtools/omarchy-slim3x/-/raw/main/packages/fan/fan-daemon.py

## Exact EC bytes

The write allow-list is one function; any other byte sequence raises before
reaching the bus.

- **Fan-1 RPM read (0x22):** write `22 01`, then read 3 bytes. Reply byte 0
  must be `02`; bytes 1-2 are RPM, little-endian. Source:
  https://gitlab.com/openresearchtools/omarchy-slim3x/-/raw/main/packages/fan/fan-daemon.py
- **Set PWM through 0x30:** write 7 bytes `30 01 04 07 00 00 <PWM>`, with PWM
  from 75 (`0x4B`) to 160 (`0xA0`). Source: same `fan-daemon.py` URL above.
- **Give control back to firmware:** write 7 bytes
  `30 01 04 00 00 00 00` (flags `0x00`). Source: same `fan-daemon.py` URL.

## What it never sends

It never sends command `0x20` (temperature report: invented values made the
CPU run at a quarter of its speed until reboot), `0x23`, `0x28`, `0x82`
(performance mode), `0x0E` or any other command. It never unbinds
`qcom-hamoa-ec`. Sources: EC firmware 1.24.0 and model facts in the README
https://gitlab.com/openresearchtools/omarchy-slim3x/-/raw/main/packages/fan/README.md
and Pop!_OS testing
https://raw.githubusercontent.com/piannelli/popos-ideapad-slim-3x/main/docs/NOTES.md
and DebianOnDragon
https://raw.githubusercontent.com/SatoruGoj0/DebianOnDragon/main/dts/x1p42100-lenovo-ideapad-slim3-15q8x10.dtsi

Reported by those projects: PWM 75 was about 1,500 RPM and PWM 128 about
2,400-2,800 RPM. The tool defaults to 128, the lowest value omarchy-slim3x
verified on real hardware, and never goes above 160.

## Comparison under load

**Not yet run on the laptop.** `sudo fz-05-load --fan-compare` measures whether the
helper keeps the CPU cooler than the firmware's own fan control under the same
all-core load. It keeps the usual charger, thermal and desktop checks. Phase A runs
the existing `fz-powercheck --load` load with the firmware in control. A cool-down
without load then waits until the hottest CPU zone is at or below 55 C, for at most
6 minutes. Phase B runs the same load for the same time while `fz-fan-helper` runs
as a child. `--minutes` is the time of each phase (2 to 15, default 6) and the abort
temperature stays 95 C.

Every 5 s a sampler records the hottest CPU zone temperature, fan RPM read-only
through `fz-fan status --json` (unknown RPM is recorded as null and never stops the
test), and the highest current `scaling_max_freq` as a fraction of
`cpuinfo_max_freq`. Each phase reports the highest temperature, the mean of the
last 60 s, the highest RPM, the mean RPM of the last 60 s, and the lowest and mean
cap fraction. The result check is `fan-compare`: PASS only means both phases ran
the full time below the abort temperature and fan control was returned; it does not
say which side was cooler. The detail line gives both sides' numbers and the
difference, and the report's `extra.fan_compare` holds both summaries and every
sample.

The helper is started only by running `sbin/fz-fan-helper` unchanged. It is always
ended with SIGTERM and up to 20 s of grace, and `fz-fan release` is run once
whenever it was started: after a normal end, an error, an abort, a SIGTERM/SIGINT
to `fz-05-load`, or an early helper death. A helper that refuses or dies early
stops phase B and makes the result FAIL; a failed release prints a loud alarm and
is FAIL. The helper is never killed with SIGKILL before the 20 s grace is over, and
a SIGKILL is always followed by the release. `fz-04-all --gate05 --fan-compare` and
the One-Shot switch `-FanCompare` (which needs `-Gate05`) request the same mode.

## Not yet proven on the laptop

The helper, its curve, watchdog and fail-safes are unit-tested only against a
simulated controller. Real control may differ: the EC may ignore some PWM
values, spin up slowly, report RPM late, or react badly to a quick give-back.
The first laptop check should be `fz-fan status`, then `fz-fan test --yes`
with supervision while watching temperature and RPM.
