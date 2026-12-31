# Fan tool (`fz-fan`) and helper (`fz-fan-helper`)

`fz-fan` is a standard-library Python tool for exactly one laptop: the Lenovo
IdeaPad Slim 3 15Q8X10 (model 83N3, EC firmware 1.24.0). Fan reading has worked
on the laptop (1,758 RPM at 35 C), and so has one bounded test that sets it.
The helper controls it all the time and is **on by default** on this laptop: with the firmware in charge the fan stayed at 0 RPM through a whole load (below).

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
- `fz-fan supported` exits 0 on this laptop and 1 on any other computer.
- `sudo fz-fan release` is the recovery command. Root only and identity
  checked, it sends only the 0x30 give-back command.

## Automatic control (`fz-fan-helper`)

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
no change is made more often than every 5 s. PWM never goes below 100 or above 160 while the helper has control. It starts at 100 because the firmware already ran 1,758 RPM at 35 C, faster than PWM 75 (about 1,500 RPM). The battery/CPU thermal guard stays in
charge: the helper never replaces or weakens `fz-thermal-guard`.

It fails safe and gives control back to the firmware on stop, on any
exception, on SIGTERM, SIGINT or SIGHUP, when temperature or RPM cannot be
read three times in a row, and when RPM stays 0 for 10 s while it has control.
The systemd unit has `Type=notify`, a watchdog (`WatchdogSec=15`),
`ExecStopPost=/usr/local/sbin/fz-fan release`, a new start 30 s after a failure (at most 5 in 10 min), and `After` and
`Requires` on `fz-thermal-guard`. A hung helper is killed by the watchdog and
released by `ExecStopPost`.

The unit starts with the system. `ExecCondition=fz-fan supported` skips it on every other computer, and `fz_fan=0` on the kernel command
line turns it off. `fz-fan test` and `fz-05-load --fan-compare` pause it and start it again afterwards; `fz-fan release` stops it until the
next start. The queue item `fantest` is `fz-fan test --yes --pwm 128 --seconds 20`, limit 40 s, then release.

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

`sudo fz-05-load --fan-compare --minutes 6` (each phase 2 to 15 minutes, stop at 95 C) runs the same
all-core load twice: first with the firmware's fan control, then, after cooling down to 55 C or 6 minutes, with `fz-fan-helper` as a child.
Every 5 s it records the hottest CPU zone, the fan RPM and the CPU speed cap. The check `fan-compare` is PASS when both phases ran in full
and the firmware has control again; it does not say which side was cooler, the numbers beside it do. The helper always ends with SIGTERM and
20 s of grace, and `fz-fan release` follows in every case. From Windows: One-Shot switches `-Gate05 -FanCompare`.

Result on the laptop, 2026-12-31, 6 minutes each, processor limit then at 90 C:

| Control | Fan | Highest | Last minute | Processor speed (mean / lowest) |
|---|---|---|---|---|
| firmware | 0 RPM all the time | 90.7 C | 87.2 C, rising | 74 % / 65 % |
| helper | about 3,150 RPM | 89.6 C | 84.2 C | 95 % / 88 % |

Why the firmware does not start the fan is not known; it may wait for temperature reports that this tool does not send on purpose.
## Not yet proven on the laptop

The watchdog and the fail-safes of the helper. Proven on 2026-12-31 (image d10): the service from the start of the system, fan on at 59 C,
and full load at 83.2 C at most in 10 minutes and 83.6 C at most in 45 minutes.
