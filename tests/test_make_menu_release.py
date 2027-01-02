#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""make-menu-release.py: the downloadable image's GRUB menu (titles, order, ids, UKIs and kernel options)."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'builder/public-image/make-menu-release.py'
VERSION = '0.1.0-alpha.2'
MAIN_UKI = 'froodzos-maverick-dspN2.efi'
FALLBACK_UKI = 'froodzos-maverick-tp.efi'
DESKTOP = (
    'kestrel_log=1 rd.log=console rd.log=file archisobasedir=froodzos archisolabel=KESTREL_A64 '
    'copytoram=n cow_spacesize=2G $platform_cmdline console=tty1 loglevel=4 panic=0 '
    '$fz_dispcc kestrel_textboot=1 kestrel_console=tty1 kestrel_graphics=1 '
    'systemd.unit=multi-user.target systemd.show_status=1 kestrel_efilog=0 '
    'kestrel_graphics_unbounded=1 sysctl.kernel.apparmor_restrict_unprivileged_userns=0 $fz_touchpad_opt $fz_return_opt'
)
SELFTEST = DESKTOP.replace('cow_spacesize=2G', 'cow_spacesize=3G') + (
    ' fz_sound=1 fz_persist=1 fz_test_autorun=1')
RECOVERY = DESKTOP.replace('kestrel_graphics=1', 'kestrel_graphics=0').replace(
    ' kestrel_graphics_unbounded=1', '') + ' fz_recovery_autorun=1'
TITLES = [
    'FroodzOS %s Maverick' % VERSION,
    'FroodzOS - with sound setup',
    'FroodzOS - keep files, with sound (needs FROODZ_PERSIST)',
    'FroodzOS - fallback touchpad driver',
    'recovery - text console, nothing saved',
    'FroodzOS - 0.4 self-test (restarts once)',
    'Windows (internal disk)',
    'Firmware boot menu',
]
SELFTEST_INDEX = 5
WINDOWS_INDEX = 6
WINDOWS_BLOCK = """\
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
NEXT_ENTRY_BLOCK = """\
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
"""


def run_script(*args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    return subprocess.run([sys.executable, '-B', str(SCRIPT), *args],
                          capture_output=True, text=True, timeout=60, env=env)


def parse_entries(text):
    entries = []
    lines = text.split('\n')
    i = 0
    while i < len(lines):
        match = re.fullmatch(r"menuentry '([^']*)'(?: --id ([A-Za-z0-9_]+))? \{", lines[i])
        if not match:
            i += 1
            continue
        body = []
        i += 1
        while i < len(lines) and lines[i] != '}':
            body.append(lines[i])
            i += 1
        entries.append((match.group(1), match.group(2), body))
        i += 1
    return entries


class MenuRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='menu-release-')
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.out = Path(cls.tmp.name) / 'grub.cfg'
        result = run_script('--version', VERSION, '--out', str(cls.out))
        assert result.returncode == 0, result.stderr
        cls.raw = cls.out.read_bytes()
        cls.text = cls.raw.decode('ascii')
        cls.entries = parse_entries(cls.text)

    def linux_line(self, body):
        linux = [line for line in body if line.startswith('    linux ')]
        self.assertEqual(1, len(linux), body)
        return linux[0]

    def test_titles_and_order(self):
        self.assertEqual(TITLES, [title for title, _, _ in self.entries])

    def test_entry_zero_is_still_the_desktop_and_the_only_ids_are_the_new_ones(self):
        self.assertEqual(('FroodzOS %s Maverick' % VERSION, None), self.entries[0][:2])
        self.assertEqual([None, None, None, None, 'fz_recovery', 'fz_selftest', 'fz_windows', None],
                         [ident for _, ident, _ in self.entries])
        self.assertEqual(1, self.text.count('--id fz_recovery'))
        self.assertEqual(1, self.text.count('--id fz_selftest'))
        self.assertEqual(1, self.text.count('--id fz_windows'))

    def test_titles_use_the_codename_of_the_requested_version(self):
        for version, codename in (('0.1.0-alpha.2', 'Maverick'), ('0.2.0-alpha.1', 'Chaffee')):
            with self.subTest(version=version):
                out = Path(self.tmp.name) / ('menu-%s.cfg' % version)
                result = run_script('--version', version, '--out', str(out))
                self.assertEqual(0, result.returncode, result.stderr)
                text = out.read_text('ascii')
                self.assertIn("menuentry 'FroodzOS %s %s' {" % (version, codename), text)
                self.assertTrue(text.startswith('# FroodzOS %s menu: %s desktop;' % (version, codename)))

    def test_unknown_series_is_refused(self):
        for version in ('4.1.0', '9.9.9-alpha.1'):
            with self.subTest(version=version):
                out = Path(self.tmp.name) / 'unknown.cfg'
                result = run_script('--version', version, '--out', str(out))
                self.assertNotEqual(0, result.returncode)
                self.assertIn('series', result.stderr)
                self.assertFalse(out.exists())

    def test_uki_per_entry(self):
        expected = [MAIN_UKI, MAIN_UKI, MAIN_UKI, FALLBACK_UKI, MAIN_UKI, MAIN_UKI, None, None]
        for (title, _, body), uki in zip(self.entries, expected):
            with self.subTest(title=title):
                if uki is None:
                    self.assertFalse([line for line in body if line.startswith('    linux ')])
                else:
                    fields = self.linux_line(body).split()
                    self.assertEqual('/EFI/Linux/' + uki, fields[1])

    def test_desktop_entries_use_the_exact_command_line(self):
        self.assertEqual('    linux /EFI/Linux/%s %s' % (MAIN_UKI, DESKTOP), self.linux_line(self.entries[0][2]))
        self.assertEqual('    linux /EFI/Linux/%s %s' % (FALLBACK_UKI, DESKTOP), self.linux_line(self.entries[3][2]))

    def test_sound_and_persist_options(self):
        self.assertEqual('    linux /EFI/Linux/%s %s fz_sound=1' % (MAIN_UKI, DESKTOP),
                         self.linux_line(self.entries[1][2]))
        self.assertEqual('    linux /EFI/Linux/%s %s fz_sound=1 fz_persist=1' % (MAIN_UKI, DESKTOP),
                         self.linux_line(self.entries[2][2]))
        for title, _, body in self.entries:
            if not [line for line in body if line.startswith('    linux ')]:
                continue
            if title in (TITLES[1], TITLES[2], TITLES[SELFTEST_INDEX]):
                continue
            with self.subTest(title=title):
                line = self.linux_line(body)
                self.assertNotIn('fz_sound', line)
                self.assertNotIn('fz_persist', line)

    def test_selftest_entry_is_one_text_console_boot_with_3g_and_the_three_flags(self):
        title, ident, body = self.entries[SELFTEST_INDEX]
        self.assertEqual('FroodzOS - 0.4 self-test (restarts once)', title)
        self.assertEqual('fz_selftest', ident)
        self.assertEqual(['    terminal_output console', '    set gfxpayload=keep',
                          '    linux /EFI/Linux/%s %s' % (MAIN_UKI, SELFTEST), '    boot'], body)
        line = self.linux_line(body)
        self.assertIn('cow_spacesize=3G', line)
        self.assertNotIn('cow_spacesize=2G', line)
        self.assertTrue(line.endswith(' fz_sound=1 fz_persist=1 fz_test_autorun=1'))

    def test_fz_test_autorun_is_only_on_the_selftest_entry(self):
        self.assertEqual(1, self.text.count('fz_test_autorun=1'))
        self.assertEqual(1, self.linux_line(self.entries[SELFTEST_INDEX][2]).count('fz_test_autorun=1'))
        self.assertEqual(0, self.linux_line(self.entries[4][2]).count('fz_test_autorun=1'))

    def test_fz_recovery_autorun_is_only_on_the_recovery_entry_and_saves_nothing(self):
        line = self.linux_line(self.entries[4][2])
        self.assertTrue(line.endswith(' fz_recovery_autorun=1'))
        self.assertNotIn('fz_persist', line)
        self.assertEqual(1, self.text.count('fz_recovery_autorun=1'))
        self.assertEqual(0, self.linux_line(self.entries[SELFTEST_INDEX][2]).count('fz_recovery_autorun=1'))

    def test_windows_entry_is_the_stick_menu_entry_verbatim(self):
        title, ident, body = self.entries[WINDOWS_INDEX]
        self.assertEqual(('Windows (internal disk)', 'fz_windows'), (title, ident))
        self.assertEqual(WINDOWS_BLOCK, '\n'.join(["menuentry '%s' --id %s {" % (title, ident)] + body + ['}']))
        self.assertEqual(1, self.text.count(WINDOWS_BLOCK))

    def test_recovery_entry_is_text_console_without_unbounded_graphics(self):
        line = self.linux_line(self.entries[4][2])
        self.assertEqual('    linux /EFI/Linux/%s %s' % (MAIN_UKI, RECOVERY), line)
        self.assertIn('kestrel_graphics=0', line)
        self.assertNotIn('kestrel_graphics=1', line)
        self.assertNotIn('kestrel_graphics_unbounded=1', line)

    def test_next_entry_block_sits_between_fz_chosen_and_video_setup(self):
        chosen = self.text.index('if [ -n "$fz_chosen" ]; then')
        block = self.text.index(NEXT_ENTRY_BLOCK)
        video = self.text.index('insmod all_video')
        self.assertLess(chosen, block)
        self.assertLess(block, video)
        self.assertEqual(1, self.text.count(NEXT_ENTRY_BLOCK))

    def test_header_is_present_and_has_no_stale_comment(self):
        for line in ('set timeout=10', 'set default=0', 'insmod all_video',
                     'if loadfont /boot/grub/fonts/ascii.pf2; then',
                     "set platform_cmdline='clk_ignore_unused pd_ignore_unused efi-pstore.pstore_disable=1'"):
            self.assertIn(line + '\n', self.text)
        self.assertTrue(self.text.startswith('# FroodzOS %s menu:' % VERSION))
        self.assertNotIn('Menu display mode', self.text)
        self.assertNotIn('private stick', self.text)

    def test_output_is_ascii_lf_only_and_deterministic(self):
        self.assertNotIn(b'\r', self.raw)
        second = Path(self.tmp.name) / 'second.cfg'
        result = run_script('--version', VERSION, '--out', str(second))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(self.raw, second.read_bytes())

    def test_grub_script_check_accepts_the_menu(self):
        checker = shutil.which('grub-script-check')
        if not checker:
            self.skipTest('grub-script-check is not on PATH')
        result = subprocess.run([checker, str(self.out)], capture_output=True, text=True, timeout=60)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)

    def test_rejects_quotes_spaces_and_empty_versions(self):
        for bad in ("0.1.0-alpha.2'", '0.1.0-alpha.2"', '0.1.0 alpha.2', ''):
            with self.subTest(version=bad):
                out = Path(self.tmp.name) / 'rejected.cfg'
                result = run_script('--version', bad, '--out', str(out))
                self.assertNotEqual(0, result.returncode)
                self.assertIn('version', result.stderr)
                self.assertFalse(out.exists())


class MenuReleaseSlots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix='menu-slots-')
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.out = Path(cls.tmp.name) / 'grub-slots.cfg'
        result = run_script('--version', VERSION, '--slots', '--out', str(cls.out))
        assert result.returncode == 0, result.stderr
        cls.raw = cls.out.read_bytes()
        cls.text = cls.raw.decode('ascii')
        cls.entries = parse_entries(cls.text)

    def test_slots_menu_loads_clears_and_saves_try_before_any_entry(self):
        for needle in ('load_env fz_slot fz_try', 'if [ -n "$fz_try" ]; then',
                       'set fz_try=', 'if save_env fz_try; then',
                       'if search --no-floppy --label FROODZ_B --set=fz_b_root; then',
                       'set fz_uki_root="($fz_b_root)"', 'set fz_archisolabel=FROODZ_B',
                       'set fz_uki_root=', 'set fz_archisolabel=KESTREL_A64'):
            self.assertIn(needle + '\n', self.text)
        first_entry = self.text.index('menuentry ')
        self.assertLess(self.text.index('if [ -n "$fz_try" ]; then'), first_entry)
        self.assertLess(self.text.index('save_env fz_try'), first_entry)
        self.assertLess(self.text.index('search --no-floppy --label FROODZ_B'), first_entry)

    def test_every_normal_entry_uses_the_selected_slot_and_label(self):
        linux_entries = [item for item in self.entries if any(line.startswith('    linux ') for line in item[2])]
        self.assertEqual(6, len(linux_entries))
        for title, _, body in linux_entries:
            with self.subTest(title=title):
                lines = [line for line in body if line.startswith('    linux ')]
                self.assertEqual(1, len(lines))
                self.assertEqual(body.index('    fz_pick_slot') + 1, body.index(lines[0]))
                self.assertTrue(lines[0].startswith('    linux $fz_uki_root/EFI/Linux/'), lines[0])
                self.assertIn('archisolabel=$fz_archisolabel', lines[0])
                self.assertNotIn('archisolabel=KESTREL_A64', lines[0])
        self.assertEqual(1 + 6, self.text.count('fz_pick_slot'))      # Windows and the firmware menu keep the trial
        self.assertEqual(WINDOWS_BLOCK, '\n'.join(
            ["menuentry 'Windows (internal disk)' --id fz_windows {"] + self.entries[-2][2] + ['}']))

    def test_slots_work_with_next_kernel_entries_too(self):
        out = Path(self.tmp.name) / 'grub-slots-next.cfg'
        result = run_script('--version', VERSION, '--next-kernel', '7.3.10', '--slots', '--out', str(out))
        self.assertEqual(0, result.returncode, result.stderr)
        text = out.read_text('ascii')
        entries = parse_entries(text)
        linux_entries = [item for item in entries if any(line.startswith('    linux ') for line in item[2])]
        self.assertEqual(8, len(linux_entries))
        for title, _, body in linux_entries:
            with self.subTest(title=title):
                line = [line for line in body if line.startswith('    linux ')][0]
                self.assertIn('    linux $fz_uki_root/EFI/Linux/', line)
                self.assertIn('archisolabel=$fz_archisolabel', line)
        self.assertIn('--id fz_selftest_prev {', text)

    def test_without_slots_the_output_is_still_the_old_menu(self):
        out = Path(self.tmp.name) / 'grub-default.cfg'
        result = run_script('--version', VERSION, '--out', str(out))
        self.assertEqual(0, result.returncode, result.stderr)
        text = out.read_text('ascii')
        for needle in ('fz_slot', 'fz_try', 'fz_uki_root', 'fz_archisolabel', 'FROODZ_B'):
            self.assertNotIn(needle, text)
        self.assertIn('    linux /EFI/Linux/%s %s' % (MAIN_UKI, DESKTOP), text)
        self.assertEqual(6, text.count('    linux '))

    def test_grub_script_check_accepts_the_slots_menu(self):
        checker = shutil.which('grub-script-check')
        if not checker:
            self.skipTest('grub-script-check is not on PATH')
        result = subprocess.run([checker, str(self.out)], capture_output=True, text=True, timeout=60)
        self.assertEqual(0, result.returncode, result.stderr + result.stdout)

    def test_slots_menu_is_ascii_lf_only_and_deterministic(self):
        self.assertNotIn(b'\r', self.raw)
        second = Path(self.tmp.name) / 'second-slots.cfg'
        result = run_script('--version', VERSION, '--slots', '--out', str(second))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual(self.raw, second.read_bytes())


if __name__ == '__main__':
    unittest.main()
