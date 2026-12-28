# Fan tool (`fz-fan`)

`fz-fan` is a standard-library Python tool for exactly one laptop: the Lenovo
IdeaPad Slim 3 15Q8X10 (model 83N3, EC firmware 1.24.0). It is tested only
against a simulated controller so far. **Not yet run on the laptop.**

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

## How to stop

Press Ctrl-C (SIGINT), or send SIGTERM or SIGHUP. The test catches any of
these, stops sampling and sends the give-back command before exiting. Wait for
`returned fan control to firmware`. If the loud `ALARM` says control was not
returned, run `sudo fz-fan release` and check that the fan returns to normal;
if it still fails, power the laptop off and on. The same holds if the program is
killed with SIGKILL: nothing can run after that, so the fan keeps the test speed
until `fz-fan release` or a power cycle.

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
