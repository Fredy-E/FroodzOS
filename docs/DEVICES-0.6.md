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
| `etc/modules-load.d/90-froodzos-dsp.conf:3` | Loads `qcom_pd_mapper` for ADSP services (battery/audio) | Kept unconditional on purpose (R2): a feature gate would lose battery reading and audio on a damaged device file | Module loads, probes no laptop device; harmless |
| `etc/modprobe.d/90-froodzos-bluetooth.conf:3` | Orders `qcom_geni_serial` before the M.2 Wi-Fi slot driver | Kept unconditional on purpose (R2): a feature gate would lose Bluetooth on a damaged device file | No matching slot; harmless |
| `etc/environment.d/90-froodzos.conf:3` | Sets `POWERDEVIL_NO_DDCUTIL=1` for the laptop panel | Kept unconditional (R3): only stops DDC/CI probing, no VM benefit to remove | Desktop env only; harmless |
| `etc/systemd/sleep.conf.d/90-froodzos-nosuspend.conf:2-9`, `logind.conf.d/90-froodzos-nosuspend.conf:2-9` | Disables suspend/hibernate/lid idle after laptop Wi-Fi resume fault | Kept unconditional (R3): sleep stays disabled for unknown and unrecognised machines too; no VM benefit | Suspend stayed disabled too; harmless |
| `etc/xdg/powerdevilrc:1-20` | Keeps panel bright when laptop battery reads 0% | Kept unconditional (R3): static KDE profile, no laptop panel or 0% battery in a VM | Desktop profile only; harmless |
| `builder/public-image/make-menu-release.py:28-30`, `:144-176`, `:193-260` | Laptop-only command line tokens: `module_blacklist=dispcc_x1e80100` (plus `msm` on the next kernel), `fz_touchpad=1`, `clk_ignore_unused`, `pd_ignore_unused` | GRUB SMBIOS type 1 vendor/product check; removed only on a positive VM match; unknown, empty or missing smbios keeps today's text | Laptop options absent; `efi-pstore.pstore_disable=1` and all other options stay |
| `builder/public-image/make-menu-release.py:28-30`, `:144-176` | `fz_touchpad=1` on desktop entries | GRUB variable `$fz_touchpad_opt`, empty only on a positive VM match | Token absent; touchpad unit is also skipped by feature |
| `builder/public-image/make-menu-release.py:209-211`, `:227-229` | `fz_sound=1` on sound set-up entries | Command line option; script DMI check | Refuses as 83N3 only; fine |
| `builder/public-image/make-menu-release.py:135-141`, `:167-173` | Snapdragon platform block: `cutmem`, `arm64.nopauth` | SMBIOS processor string check `Snapdragon.*` | Not applied; fine |
| `builder/public-image/make-menu-release.py:146`, `:153-166` | Baseline `clk_ignore_unused pd_ignore_unused efi-pstore.pstore_disable=1` | Split by GRUB variable: VM keeps only `efi-pstore.pstore_disable=1`; unknown/missing smbios keeps all three | Clocks and regulators options absent; harmless |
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
The GRUB menu gate is separate: it runs before Linux, reads SMBIOS type 1
vendor and product strings through the `smbios` command, and never passes
`fz_device=`. A positive VM match only omits the four laptop tokens; a missing
command, empty answer or unknown answer leaves the laptop command lines
exactly as before. `menu()` keeps its old default for older importers; the
release script calls it with `device_aware=True`.

## Remaining, in order

Items 1 to 3 of the earlier list are done or decided in this stage:

1. GRUB menu device-aware: done in `make-menu-release.py` and covered by
   `tests/test_device_menu.py` (laptop text expanded and compared in default
   and `--slots` menus; VM, unknown, empty and missing smbios cases).
2. `qcom_pd_mapper` and the Bluetooth softdep: decided not to gate. `fz-device`
   returns `unknown` on any damaged device file, so gating `qcom_pd_mapper`
   would remove battery reading and audio from the laptop, and gating the
   Bluetooth softdep would remove Bluetooth from the laptop. Both files are
   harmless in a VM, so they stay unconditional.
3. Suspend, powerdevil and environment defaults: decided to keep all three
   independent of the device. Sleep must stay disabled for unknown and
   unrecognised machines; enabling it in QEMU virt brings no real benefit and
   risks resume failures. `POWERDEVIL_NO_DDCUTIL=1` only suppresses DDC/CI
   probing and has no VM cost. `powerdevilrc` is a static KDE profile; a VM has
   no laptop panel or 0% battery, so changing it would add a service for no
   real gain.

Still open, in order:

4. Replace the own DMI checks in `fz-sound-setup`, `fz-fan` and
   `fz-fan-helper` with `fz-device` once their owners agree.
5. Guard manual helpers (`fz-swap-lr`, `fz-debug`, `fz-kexec-uki`) or document
   them explicitly as laptop-only.
6. Decide whether smartlog's qcom snapshot fields should be device-gated.
7. Add VM and laptop boot proof for the same image file on real QEMU and the
   laptop; fixtures and source checks here do not replace that run.
8. Audit kernel/UKI board files outside the overlay (`boards/lenovo-83n3`,
   `build-candidate.sh`, `qemu-public.py`) for the next reach step.

## Proof still needed

Real laptop (83N3): boot with SMBIOS vendor LENOVO and product 83N3; confirm
GRUB expands the kernel command lines to exactly today's options (including
`module_blacklist=dispcc_x1e80100`, `clk_ignore_unused`, `pd_ignore_unused`
and `fz_touchpad=1`) in default, slots and next-kernel entries; confirm battery
reading, audio and Bluetooth still work with the unconditional mapper and
softdep; confirm sleep stays disabled and the desktop defaults are unchanged.

QEMU virt: confirm GRUB sees SMBIOS vendor QEMU or product Virtual Machine and
boots with none of those four tokens and no `fz_device=`; confirm the desktop,
sound, recovery and self-test entries still boot; confirm a VM without usable
SMBIOS strings falls back to the full laptop command line. Run
`grub-script-check` on both generated menus on a Linux host (skipped on
Windows).
