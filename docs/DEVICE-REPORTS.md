# Device reports (stage R2)

`fz-device-report` is a read-only report command for owners of other ARM64
computers. It is not started by anything yet. It runs as a normal user and
changes nothing on the computer. It writes only the report file the user names
and never uses administrator rights, radios, sound, module loading or network
tools. The one fixed read-only query it may run is
`systemctl --failed --no-legend --plain` to count failed services.

## Make a report and read it before sharing

Start the test entry, open a text console or terminal, then run:

    fz-device-report --out ~/device-report.txt
    fz-device-report --json --out ~/device-report.json

The report names the build version, says that the device state is `reported`,
and says that the report is not a proof of support. Each check has one result
(`works`, `not found`, `problem` or `not checked`) and one plain sentence.
"Found" only means the device or file was seen. It does not prove the part
works; checks only a person can judge are `not checked`.

Read the file before sharing it. The report is built from an allow-list of
fields: build version, device vendor, product name, board name, SoC name, the
fixed check results and short generated sentences. Log lines and disk contents
are never copied. The command never reads serial numbers, UUIDs, MAC addresses,
network names, user names, host names or disk contents.

Before writing, the finished report is checked again. The check uses the
address and identifier patterns from `tools/fz_redact.py` (MAC, e-mail, serial
forms, IPv4 and IPv6) plus a UUID pattern. They are copied into the command so
the tool works on the stick without the repository, and a test keeps the copies
in step with the repository. If anything looks like an address, a serial or a
UUID, the report is refused and no file is written.

A maintainer can check a report's structure without trusting the file:

    fz-device-report --check ~/device-report.json

The check has a size limit, refuses unknown keys and control characters, and
only parses data without executing anything.

## How a report becomes a device-list line

The public device list has three states:

- `proven`: the full laptop test passed on that model with the exact signed image.
- `reported`: an owner sent a device report from that model; it is not full proof.
- `unknown`: no stored result for that model.

A stored report becomes a `reported` line, not a `proven` line. The maintainer
keeps the exact image build and the report together. A model moves to `proven`
only after the full acceptance test passes on it. A device tree in our kernel
source is a description, not proof that the model works.

## Before the image is offered to other computers

These conditions must hold before an image may be offered to owners of other
computers:

- Heat protection: a temperature sensor and a known limit must be present on
  the device; without them the image does not run load tests or raise speeds.
- Internal disks stay read-only on every device until the installer is
  qualified there; a writable internal disk is a problem, not a warning.
- Device tree choice: the start menu must choose the right device tree for the
  machine, or give an unknown machine a safe plain start. Nothing made for the
  laptop may run on another model.

A report helps decide what to test next. It does not promise support for any
computer, and no computer is supported until its stored result says so.
