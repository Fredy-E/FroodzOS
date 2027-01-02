#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Generate the downloadable FroodzOS image's GRUB menu.

Deterministic: the same --version always produces the same bytes (LF-only, ASCII).
"""
import argparse
import pathlib
import sys

try:
    from release_identity import CodenameError, codename_for
except ImportError:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from release_identity import CodenameError, codename_for

MAIN_UKI = 'froodzos-maverick-dspN2.efi'
FALLBACK_UKI = 'froodzos-maverick-tp.efi'
DESKTOP_CMDLINE = (
    'kestrel_log=1 rd.log=console rd.log=file archisobasedir=froodzos archisolabel=KESTREL_A64 '
    'copytoram=n cow_spacesize=2G $platform_cmdline console=tty1 loglevel=4 panic=0 '
    'module_blacklist=dispcc_x1e80100 kestrel_textboot=1 kestrel_console=tty1 kestrel_graphics=1 '
    'systemd.unit=multi-user.target systemd.show_status=1 kestrel_efilog=0 '
    'kestrel_graphics_unbounded=1 sysctl.kernel.apparmor_restrict_unprivileged_userns=0 fz_touchpad=1 $fz_return_opt'
)
SELFTEST_CMDLINE = DESKTOP_CMDLINE.replace('cow_spacesize=2G', 'cow_spacesize=3G') + (
    ' fz_sound=1 fz_persist=1 fz_test_autorun=1')
DEVICE_DESKTOP_CMDLINE = DESKTOP_CMDLINE.replace(
    'module_blacklist=dispcc_x1e80100', '$fz_dispcc').replace(
    'fz_touchpad=1', '$fz_touchpad_opt')
DEVICE_SELFTEST_CMDLINE = DEVICE_DESKTOP_CMDLINE.replace('cow_spacesize=2G', 'cow_spacesize=3G') + (
    ' fz_sound=1 fz_persist=1 fz_test_autorun=1')
# Default kernel 7.3.10 (roadmap step H1). Its device tree switches the display and graphics nodes on, but the desktop still
# draws on the firmware's framebuffer: msm and the display clocks stay out, so those nodes keep waiting and the kernel keeps the firmware's
# bandwidth and power settings; regulator_ignore_unused keeps the panel's supply on.
NEXT_UKI = 'froodzos-next.efi'
PREV_KERNEL = '7.3-rc3'
PREV_SELFTEST_ID = 'fz_selftest_prev'


SLOTS_HEADER = """\
# Two system copies (0.6): fz_slot is the known-good copy, fz_try is tried once. Only a FroodzOS entry uses the try up;
# Windows and the firmware menu leave it. It is cleared and saved BEFORE the start; when that cannot be saved the
# known-good copy starts, so a broken copy is never tried twice. Without the values or without FROODZ_B: copy A.
function fz_pick_slot {
    set fz_boot_slot=a
    set fz_uki_root=
    set fz_archisolabel=KESTREL_A64
    load_env fz_slot fz_try
    if [ "$fz_slot" = b ]; then
        set fz_boot_slot=b
    fi
    if [ -n "$fz_try" ]; then
        set fz_trial="$fz_try"
        set fz_try=
        if save_env fz_try; then
            set fz_boot_slot="$fz_trial"
        fi
    fi
    if [ "$fz_boot_slot" = b ]; then
        if search --no-floppy --label FROODZ_B --set=fz_b_root; then
            set fz_uki_root="($fz_b_root)"
            set fz_archisolabel=FROODZ_B
        fi
    fi
}
"""


def slot_cmdline(cmdline):
    return cmdline.replace('archisolabel=KESTREL_A64', 'archisolabel=$fz_archisolabel')


def next_cmdline(cmdline):
    return cmdline.replace('module_blacklist=dispcc_x1e80100', 'module_blacklist=dispcc_x1e80100,msm') + ' regulator_ignore_unused'


def next_device_cmdline(cmdline):
    return cmdline.replace('$fz_dispcc', '$fz_dispcc_msm') + ' regulator_ignore_unused'


RECOVERY_CMDLINE = DESKTOP_CMDLINE.replace('kestrel_graphics=1', 'kestrel_graphics=0').replace(
    ' kestrel_graphics_unbounded=1', '') + ' fz_recovery_autorun=1'
DEVICE_RECOVERY_CMDLINE = DEVICE_DESKTOP_CMDLINE.replace('kestrel_graphics=1', 'kestrel_graphics=0').replace(
    ' kestrel_graphics_unbounded=1', '') + ' fz_recovery_autorun=1'
WINDOWS_ENTRY = """\
menuentry 'Windows (internal disk)' --id fz_windows {
    terminal_output console
    insmod part_gpt
    insmod fat
    insmod search_fs_file
    insmod chain
    search --no-floppy --file --set=root /EFI/Microsoft/Boot/bootmgfw.efi
    chainloader /EFI/Microsoft/Boot/bootmgfw.efi
    boot
}"""
HEADER = """\
set timeout=10
set default=0
if [ -n "$fz_chosen" ]; then
    set timeout=-1
fi
# One-shot next entry: fz-04-all (restart into Windows) and the Windows test tool leave next_entry=<menu id>
# in boot/grub/grubenv. It is used once and cleared here; without the file or the value nothing changes.
# fz_return=1 next to it marks an unattended start, which must always end up back in Windows: restart after a crash,
# arm the hardware watchdog, and let fz-return check that a test is really running.
set fz_return_opt=
insmod loadenv
load_env next_entry fz_return
if [ -n "$next_entry" ]; then
    set default="$next_entry"
    set timeout=3
    if [ "$fz_return" = 1 ]; then
        set fz_return_opt='fz_return=1 panic=10 softlockup_panic=1 watchdog_thresh=30 systemd.watchdog_sec=60'
    fi
    set next_entry=
    set fz_return=
    save_env next_entry fz_return
fi
insmod all_video
insmod gfxterm
insmod font
if [ -z "$fz_mode" ]; then
    set fz_mode='1024x768,800x600,auto'
fi
if loadfont /boot/grub/fonts/ascii.pf2; then
    set gfxterm_font='Unifont Regular 16'
else
    loadfont /boot/grub/fonts/unicode.pf2
fi
set gfxmode=$fz_mode
set gfxpayload=keep
if terminal_output gfxterm; then
    set menu_color_normal=white/black
    set menu_color_highlight=black/light-gray
else
    terminal_output console
fi

if [ -z "$fz_platform_done" ]; then
    set platform_cmdline='clk_ignore_unused pd_ignore_unused efi-pstore.pstore_disable=1'
    smbios --type 4 --get-string 5 --set proc_version
    if regexp 'Snapdragon.*' "$proc_version"; then
        if [ "$lockdown" != 'y' ]; then
            cutmem 0x8800000000 0x8fffffffff
        fi
        set platform_cmdline="$platform_cmdline arm64.nopauth"
    fi
    set fz_platform_done=1
fi"""
DEVICE_PLATFORM = """\
if [ -z "$fz_platform_done" ]; then
    set platform_cmdline='clk_ignore_unused pd_ignore_unused efi-pstore.pstore_disable=1'
    set fz_dispcc='module_blacklist=dispcc_x1e80100'
    set fz_dispcc_msm='module_blacklist=dispcc_x1e80100,msm'
    set fz_touchpad_opt='fz_touchpad=1'
    set fz_vm=0
    set fz_smbios_vendor=
    set fz_smbios_product=
    smbios --type 1 --get-string 4 --set fz_smbios_vendor
    smbios --type 1 --get-string 5 --set fz_smbios_product
    set fz_smbios_text="$fz_smbios_vendor $fz_smbios_product"
    if regexp 'QEMU' "$fz_smbios_text"; then
        set fz_vm=1
    fi
    if regexp 'KVM' "$fz_smbios_text"; then
        set fz_vm=1
    fi
    if regexp 'Bochs' "$fz_smbios_text"; then
        set fz_vm=1
    fi
    if regexp 'VirtualBox' "$fz_smbios_text"; then
        set fz_vm=1
    fi
    if regexp 'VMware' "$fz_smbios_text"; then
        set fz_vm=1
    fi
    if regexp 'Virtual Machine' "$fz_smbios_text"; then
        set fz_vm=1
    fi
    if [ "$fz_vm" = 1 ]; then
        set platform_cmdline='efi-pstore.pstore_disable=1'
        set fz_dispcc=
        set fz_dispcc_msm=
        set fz_touchpad_opt=
    fi
    smbios --type 4 --get-string 5 --set proc_version
    if regexp 'Snapdragon.*' "$proc_version"; then
        if [ "$lockdown" != 'y' ]; then
            cutmem 0x8800000000 0x8fffffffff
        fi
        set platform_cmdline="$platform_cmdline arm64.nopauth"
    fi
    set fz_platform_done=1
fi"""
DEVICE_HEADER = HEADER.replace(HEADER[HEADER.index('if [ -z "$fz_platform_done" ]; then'):], DEVICE_PLATFORM)


def entry(title, uki, cmdline, ident=None, slots=False):
    cmdline = slot_cmdline(cmdline) if slots else cmdline
    uki_path = '$fz_uki_root/EFI/Linux/%s' % uki if slots else '/EFI/Linux/%s' % uki
    return '\n'.join([
        "menuentry '%s'%s {" % (title, ' --id %s' % ident if ident else ''),
        '    terminal_output console',
        '    set gfxpayload=keep',
    ] + (['    fz_pick_slot'] if slots else []) + [
        '    linux %s %s' % (uki_path, cmdline),
        '    boot',
        '}',
    ])


def menu(version, next_kernel=None, slots=False, device_aware=False):
    codename = codename_for(version)
    if device_aware:
        desktop, selftest, recovery = DEVICE_DESKTOP_CMDLINE, DEVICE_SELFTEST_CMDLINE, DEVICE_RECOVERY_CMDLINE
        header, next_line = DEVICE_HEADER, next_device_cmdline
    else:
        desktop, selftest, recovery = DESKTOP_CMDLINE, SELFTEST_CMDLINE, RECOVERY_CMDLINE
        header, next_line = HEADER, next_cmdline
    if slots:
        header = header.replace('insmod all_video\n', SLOTS_HEADER + 'insmod all_video\n', 1)
    if next_kernel:
        comment = ('# FroodzOS %s menu: %s desktop on kernel %s; sound setup; keep files + sound; fallback touchpad; '
                   'recovery text console; 0.4 self-test; previous kernel %s; Windows (internal disk); firmware menu.'
                   % (version, codename, next_kernel, PREV_KERNEL))
        entries = [
            entry('FroodzOS %s %s' % (version, codename), NEXT_UKI, next_line(desktop), slots=slots),
            entry('FroodzOS - with sound setup', NEXT_UKI, next_line(desktop + ' fz_sound=1'), slots=slots),
            entry('FroodzOS - keep files, with sound (needs FROODZ_PERSIST)', NEXT_UKI,
                  next_line(desktop + ' fz_sound=1 fz_persist=1'), slots=slots),
            entry('FroodzOS - fallback touchpad driver (previous kernel %s)' % PREV_KERNEL, FALLBACK_UKI, desktop, slots=slots),
            entry('recovery - text console, nothing saved', NEXT_UKI, next_line(recovery), 'fz_recovery', slots=slots),
            entry('FroodzOS - 0.4 self-test (restarts once)', NEXT_UKI, next_line(selftest), 'fz_selftest', slots=slots),
            entry('FroodzOS - previous kernel %s (use if the normal start fails)' % PREV_KERNEL, MAIN_UKI, desktop, slots=slots),
            entry('FroodzOS - previous kernel %s self-test (restarts once)' % PREV_KERNEL, MAIN_UKI,
                  selftest + ' fz_entry=' + PREV_SELFTEST_ID, PREV_SELFTEST_ID, slots=slots),
            WINDOWS_ENTRY,
            "menuentry 'Firmware boot menu' {\n    exit\n}",
        ]
        return '\n'.join([comment, header, ''] + ['%s\n' % e for e in entries])
    comment = ('# FroodzOS %s menu: %s desktop; sound setup; keep files + sound; fallback touchpad; '
               'recovery text console; 0.4 self-test; Windows (internal disk); firmware menu.'
               % (version, codename))
    entries = [
        entry('FroodzOS %s %s' % (version, codename), MAIN_UKI, desktop, slots=slots),
        entry('FroodzOS - with sound setup', MAIN_UKI, desktop + ' fz_sound=1', slots=slots),
        entry('FroodzOS - keep files, with sound (needs FROODZ_PERSIST)', MAIN_UKI,
              desktop + ' fz_sound=1 fz_persist=1', slots=slots),
        entry('FroodzOS - fallback touchpad driver', FALLBACK_UKI, desktop, slots=slots),
        entry('recovery - text console, nothing saved', MAIN_UKI, recovery, 'fz_recovery', slots=slots),
        entry('FroodzOS - 0.4 self-test (restarts once)', MAIN_UKI, selftest, 'fz_selftest', slots=slots),
        WINDOWS_ENTRY,
        "menuentry 'Firmware boot menu' {\n    exit\n}",
    ]
    return '\n'.join([comment, header, ''] + ['%s\n' % e for e in entries])


def check_version(value):
    if not value:
        return 'version must not be empty'
    if any(ch in value for ch in "'\"") or any(ch.isspace() for ch in value):
        return 'version must not contain quotes or spaces'
    if not value.isascii() or any(ord(ch) < 0x21 or ord(ch) > 0x7e for ch in value):
        return 'version must be printable ASCII without quotes or spaces'
    return None


def main():
    parser = argparse.ArgumentParser(description='Generate the FroodzOS downloadable-image GRUB menu.')
    parser.add_argument('--version', required=True, help='release version, e.g. 0.1.0-alpha.2')
    parser.add_argument('--out', required=True, help='output grub.cfg path')
    parser.add_argument('--next-kernel', help='release of the default newer kernel, e.g. 7.3.10: makes it the default and adds the previous-kernel entries')
    parser.add_argument('--slots', action='store_true', help='add the 0.6 two-slot update logic (fz_slot/fz_try) to every normal entry')
    args = parser.parse_args()
    problem = check_version(args.version) or (args.next_kernel is not None and check_version(args.next_kernel))
    if problem:
        parser.error(problem)
    try:
        text = menu(args.version, args.next_kernel, slots=args.slots, device_aware=True)
    except CodenameError as exc:
        parser.error(str(exc))
    out = pathlib.Path(args.out)
    out.write_bytes(text.encode('ascii'))
    print('wrote', out)


if __name__ == '__main__':
    main()
