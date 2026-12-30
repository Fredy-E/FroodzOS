# Default kernel and fallback entries

Kernel 7.3.10 passed the H1 laptop starts and is now the default in the boot menu.
The previous kernel 7.3.0-rc3 stays as two entries before Windows: a normal start
and its self-test (id `fz_selftest_prev`). Windows and firmware settings keep their
menu positions (indices 8 and 9).

## Boot images and device trees

| UKI in /EFI/Linux/ | kernel | device tree (.dtbauto) |
|---|---|---|
| `froodzos-next.efi` | 7.3.10-fz1 | `slim3-next.dtb` of 7.3.10 with `fz-dtb-fixup.py --sound-nodp`; initramfs modules exchanged to 7.3.10, disk guard and hooks kept |
| `froodzos-maverick-dspN2.efi` | 7.3.0-rc3 | shipped main tree with `fz-dtb-fixup.py --mic-vdd-micb` |
| `froodzos-maverick-tp.efi` | 7.3.0-rc3 | shipped fallback-touchpad tree with `fz-dtb-fixup.py --mic-vdd-micb` |

## Command lines

`D` is the desktop line:
`kestrel_log=1 rd.log=console rd.log=file archisobasedir=froodzos archisolabel=KESTREL_A64 copytoram=n cow_spacesize=2G $platform_cmdline console=tty1 loglevel=4 panic=0 module_blacklist=dispcc_x1e80100 kestrel_textboot=1 kestrel_console=tty1 kestrel_graphics=1 systemd.unit=multi-user.target systemd.show_status=1 kestrel_efilog=0 kestrel_graphics_unbounded=1 sysctl.kernel.apparmor_restrict_unprivileged_userns=0 fz_touchpad=1`

`N(x)` is `x` with `module_blacklist=dispcc_x1e80100` changed to
`module_blacklist=dispcc_x1e80100,msm` and ` regulator_ignore_unused` appended.
`S` is `D` with `cow_spacesize=3G` and ` fz_sound=1 fz_persist=1 fz_test_autorun=1`.
`R` is `D` with `kestrel_graphics=0`, without ` kestrel_graphics_unbounded=1`, plus ` fz_recovery_autorun=1`.
`Sprev` is `S` plus ` fz_entry=fz_selftest_prev`.

## Menu entries before and after

| # | now | now UKI / tree / cmdline | after UKI / tree / cmdline |
|---|---|---|---|
| 0 | FroodzOS <ver> <codename> | dspN2 / main tree / D | next / slim3-next tree / N(D) |
| 1 | FroodzOS - with sound setup | dspN2 / main tree / D + fz_sound=1 | next / slim3-next tree / N(D + fz_sound=1) |
| 2 | FroodzOS - keep files, with sound | dspN2 / main tree / D + sound,persist | next / slim3-next tree / N(D + sound,persist) |
| 3 | FroodzOS - fallback touchpad driver | tp / touchpad tree / D | tp / touchpad tree / D (title says previous kernel 7.3-rc3) |
| 4 | recovery - text console, nothing saved | dspN2 / main tree / R | next / slim3-next tree / N(R) |
| 5 | FroodzOS - 0.4 self-test (id `fz_selftest`) | dspN2 / main tree / S | next / slim3-next tree / N(S) |
| 6 | now newer kernel 7.3.10 test, sound | next / slim3-next tree / N(D + sound) | previous kernel 7.3-rc3 normal start: dspN2 / main tree / D |
| 7 | now newer kernel 7.3.10 self-test (`fz_selftest_next`) | next / slim3-next tree / N(S + fz_entry) | previous kernel 7.3-rc3 self-test (`fz_selftest_prev`): dspN2 / main tree / Sprev |
| 8 | Windows (internal disk) (`fz_windows`) | chainload only | unchanged |
| 9 | Firmware boot menu | exit only | unchanged |

In the table, dspN2 is `froodzos-maverick-dspN2.efi`, next is `froodzos-next.efi`,
tp is `froodzos-maverick-tp.efi`; main tree and touchpad tree are the two shipped
7.3-rc3 device trees named in the table above.

The fallback-touchpad entry stays on 7.3-rc3 because its special touchpad tree is
only shipped for that kernel; the build tools do not produce that tree for 7.3.10.
Its title says so, and its command line is unchanged.

## No command-line setting is lost (per entry)

- Entries 0, 1, 2, 4, 5: every token of the old line is kept; `N()` only adds
  `msm` to the existing `dispcc_x1e80100` blacklist and appends `regulator_ignore_unused`.
- Entry 3: identical old line (`D`) and old UKI.
- New entries 6 and 7: old kernel keeps its old line (`D` / `S`); entry 7 only adds
  `fz_entry=fz_selftest_prev` so the second self-test half selects the same kernel.
- Kept on all Linux entries: logging (`kestrel_log=1`, `rd.log=*`, `loglevel=4`),
  blacklists (`dispcc_x1e80100`, plus `msm` on 7.3.10), `panic=0`, `$platform_cmdline`
  (including `efi-pstore.pstore_disable=1`), graphics/text/touchpad flags, and the
  persistence (`fz_persist=1`), sound (`fz_sound=1`), test (`fz_test_autorun=1`)
  and recovery (`fz_recovery_autorun=1`) flags on their entries.
- Internal-disk read-only is not a GRUB token: it stays in every UKI's initramfs
  `kestrel_disk_ro` hook/disk guard and in the root `fz-internal-disk-ro` service.
  `froodzos-next.efi` keeps the main UKI's initramfs hooks and disk guard byte for
  byte; only modules are exchanged. Windows/firmware entries have no Linux line.
