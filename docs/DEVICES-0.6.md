# FroodzOS 0.6 device reach (stage R1)

One image for the Lenovo IdeaPad Slim 3 15Q8X10 (83N3) and ARM64 virtual
machines. This document lists every laptop-only item in the overlay, build
script and command lines, then describes the device folder and `fz-device`.

## Laptop-only inventory

Columns: item with file:line evidence; what it does; how it is limited today
(DMI, device node, command line, or not at all); what happens in QEMU virt.

| Item and evidence | What it does | Limited today | In QEMU virt |
|---|---|---|---|
| `usr/local/sbin/fz-sound-setup` (`:16`, `:38-39`, `:105-106`), `fz-sound-setup.service:3`, `fz-sound-setup.timer:3` | Stages the laptop's own Windows audio firmware in RAM and restarts ADSP | DMI product 83N3 in script (`:39`) and command line `fz_sound=1` | Refuses with "not an 83N3"; fine (qemu-public expects it) |
| `usr/local/sbin/fz-fan` (`:22-24`, `:163-189`, `:300`), `fz-fan-helper:194`, `fz-fan-helper.service:8` | Reads EC fan, bounded `fz-fan test`, optional fan helper | DMI vendor/product or device-tree model in `fz-fan`; command line `fz_fan=1` | Refuses identity check; fine, off by default |
| `fz-thermal-guard.service:10`, `usr/local/lib/fz-thermal-guard/fz_thermal_guard.py:11`, `:595-596` | Caps CPU frequency and powers off at heat limit | On purpose not limited: a protection must not depend on recognising the machine, a damaged device file would switch it off | Runs and finds no sensors |
| `fz-backlight-max.service:7-8`, `usr/local/sbin/fz-backlight-max:66` | Restores saved panel brightness or sets maximum | Now `ExecCondition ... has backlight`; was not limited | Unit skipped; no backlight node anyway |
| `fz-touchpad.service.d/10-native-driver.conf:4-5`, `boards/lenovo-83n3/touchpad/fz-touchpad.service:5`, `:16`, `fz-touchpad.py:47-48`, `:141`, `:144` | Polls I2C touchpad 0x38 and creates uinput pointer | Command line `fz_touchpad=1`, device node 88c000.i2c/0-0038, now `ExecCondition ... has touchpad-setup` | Unit skipped; script would also exit without the bus |
| `etc/udev/rules.d/90-froodzos-speaker-bus.rules:6` | Keeps the speaker amplifiers' SoundWire bus awake | DMI product 83N3 and the bus address | No such bus |
| `usr/share/alsa/ucm2/Qualcomm/x1e80100/LENOVO-Ideapad-3.conf:3`, `Ideapad-3-HiFi.conf:1`; `build-root.sh:108-114` | ALSA UCM profile and Romulus topology link for the card | ALSA card name X1E80100-LENOVO-Ideapad-3 / LENOVO-83N3... | Unused, no matching card |
| `etc/modules-load.d/90-froodzos-dsp.conf:3` | Loads `qcom_pd_mapper` for ADSP services (battery/audio) | Not limited | Module loads, probes no laptop device; open point |
| `etc/modprobe.d/90-froodzos-bluetooth.conf:3` | Orders `qcom_geni_serial` before the M.2 Wi-Fi slot driver | Not limited | No matching slot; harmless; open point |
| `etc/environment.d/90-froodzos.conf:3` | Sets `POWERDEVIL_NO_DDCUTIL=1` for the laptop panel | Not limited | Desktop env only; harmless; open point |
| `etc/systemd/sleep.conf.d/90-froodzos-nosuspend.conf:2-9`, `logind.conf.d/90-froodzos-nosuspend.conf:2-9` | Disables suspend/hibernate/lid idle after laptop Wi-Fi resume fault | Not limited | Suspend stayed disabled too; harmless; open point |
| `etc/xdg/powerdevilrc:1-20` | Keeps panel bright when laptop battery reads 0% | Not limited | Desktop profile only; harmless; open point |
| `builder/public-image/make-menu-release.py:22`, `:37` | `module_blacklist=dispcc_x1e80100` (plus `msm` and `regulator_ignore_unused` in default entry) | Not limited; all entries | Absent module ignored; open point (file not owned here) |
| `builder/public-image/make-menu-release.py:24` | `fz_touchpad=1` in every desktop command line | Not limited; every entry | Touchpad unit now skipped by feature; token remains; open point |
| `builder/public-image/make-menu-release.py:27`, `:121`, `:123`, `:139`, `:141` | `fz_sound=1` on sound set-up entries | Command line option; script DMI check | Refuses as 83N3 only; fine |
| `builder/public-image/make-menu-release.py:89-97` | Snapdragon platform block: `cutmem`, `arm64.nopauth` | SMBIOS processor string check `Snapdragon.*` | Not applied; fine |
| `builder/public-image/make-menu-release.py:90` | Always adds `clk_ignore_unused pd_ignore_unused efi-pstore.pstore_disable=1` | Not limited | Applied in VM; harmless; open point |
| `usr/local/bin/fz-swap-lr:3-17`, `usr/local/sbin/fz-debug:37-47`, `usr/local/sbin/fz-kexec-uki:4-6` | Speaker swap, Qualcomm debug profiles, known-bad kexec helper | Not limited; manual commands only | No effect unless run; open point |
| `usr/local/lib/fz-smartlog/fz_smartlog/snapshot.py:432-436`, `:541-580` | Records DMI fields, qcom drivers, ADSP and 83N3 firmware path | Read-only diagnostic; not limited | Records empty/present values; open point |
| `usr/local/bin/fz-accept:503-505`, `fz-powercheck:353-354`; `fz-04-boot1:29-39`, `fz-04-boot2:47-49`, `fz-05-load:40`, `fz-test-queue:9-13` | Laptop evidence/test expectations and fan test queue | DMI label in `fz-accept`; rest manual test tools | Report says not laptop evidence; no hardware write by service |
| `builder/public-image/build-root.sh:263` | PRUNE check keeps `x1e80100` firmware | Build-time only | N/A |

Kept generic, not laptop-only: internal-disk read-only `etc/udev/rules.d/90-froodzos-internal-ro.rules:6`,
`fz-internal-disk-ro.service:10-11` and `usr/local/sbin/fz-internal-disk-ro:1-8`
apply to every device by the roadmap rule.

## Device folders and `fz-device`

Folders: `usr/local/share/froodzos/devices/<id>/device.json`. Fields: `id`,
`name`, `match` (list of rules; a device matches when any one rule matches all
its keys), `features`. Match keys: `dmi_vendor` reads `sys_vendor`,
`dmi_product` reads `product_name` (the Lenovo machine type 83N3),
`dmi_machine_type` reads `product_version`, and `dt_compatible` reads
`compatible` tokens (text or list of acceptable tokens).
`lenovo-83n3` matches only LENOVO + 83N3 in DMI.  Its device-tree name is no proof:
that tree comes from our own image and would also be there on another laptop;
`virt` matches compatible `linux,dummy-virt`/`qemu,virt` or DMI vendor `QEMU`;
`unknown` has no match rules and no features. Features: laptop `fan`,
`backlight`, `dsp-sound`, `touchpad-setup`; virt and unknown
have none.

`usr/local/sbin/fz-device` (Python stdlib only) commands: `id`, `show [--json]`,
`has FEATURE`, `check`. It reads only safe DMI fields, device-tree compatible,
`/proc/cmdline` for `fz_device=<id>`, and its device folders; serial numbers,
UUIDs and MAC addresses are never read or printed. Two matching devices, any
damaged or missing device file, or no match select `unknown` with a clear
reason. `fz_device=` overrides only to `virt` or `unknown`; any other value is
refused as `unknown`. Tests can point it at temporary folders with
`FZ_DEVICE_DMI_DIR`, `FZ_DEVICE_DT_DIR`, `FZ_DEVICE_DIR` and
`FZ_DEVICE_CMDLINE`.

Gates added: `fz-backlight-max.service:7`,
`fz-touchpad.service.d/10-native-driver.conf:4`, all
`ExecCondition=/usr/local/sbin/fz-device has FEATURE`. Sound and fan keep
their own DMI checks and are listed as fine above. `docs/DEVICES-0.6.md` names
every unit in the hardware-writer table guard in `tests/test_fz_device.py`.

## Remaining, in order

1. Make the GRUB menu device-aware (not edited here): remove global
   `module_blacklist=dispcc_x1e80100`, baseline `clk/pd_ignore_unused` and
   `fz_touchpad=1` from non-laptop entries, and pass the device command line.
2. Gate `qcom_pd_mapper` and the Bluetooth softdep at runtime instead of
   unconditional modules-load/modprobe files.
3. Make suspend/powerdevil/environment defaults device-conditional.
4. Replace the own DMI checks in `fz-sound-setup`, `fz-fan` and
   `fz-fan-helper` with `fz-device` once their owners agree.
5. Guard manual helpers (`fz-swap-lr`, `fz-debug`, `fz-kexec-uki`) or document
   them explicitly as laptop-only.
6. Decide whether smartlog's qcom snapshot fields should be device-gated.
7. Add VM and laptop boot proof for the same image file on real QEMU and the
   laptop; fixtures and source checks here do not replace that run.
8. Audit kernel/UKI board files outside the overlay (`boards/lenovo-83n3`,
   `build-candidate.sh`, `qemu-public.py`) for the next reach step.
