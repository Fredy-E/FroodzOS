#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""make-menu-release.py: the downloadable image's GRUB menu (titles, order, UKIs and kernel options)."""
import os
import re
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
    'module_blacklist=dispcc_x1e80100 kestrel_textboot=1 kestrel_console=tty1 kestrel_graphics=1 '
    'systemd.unit=multi-user.target systemd.show_status=1 kestrel_efilog=0 '
    'kestrel_graphics_unbounded=1 sysctl.kernel.apparmor_restrict_unprivileged_userns=0 fz_touchpad=1'
)
RECOVERY = DESKTOP.replace('kestrel_graphics=1', 'kestrel_graphics=0').replace(
    ' kestrel_graphics_unbounded=1', '')
TITLES = [
    'FroodzOS %s Maverick' % VERSION,
    'FroodzOS - with sound setup',
    'FroodzOS - keep files, with sound (needs FROODZ_PERSIST)',
    'FroodzOS - fallback touchpad driver',
    'recovery - text console, nothing saved',
    'Firmware boot menu',
]


def run_script(*args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    return subprocess.run([sys.executable, '-B', str(SCRIPT), *args],
                          capture_output=True, text=True, timeout=60, env=env)


def parse_entries(text):
    entries = []
    lines = text.split('\n')
    i = 0
    while i < len(lines):
        match = re.fullmatch(r"menuentry '([^']*)' \{", lines[i])
        if not match:
            i += 1
            continue
        body = []
        i += 1
        while i < len(lines) and lines[i] != '}':
            body.append(lines[i])
            i += 1
        entries.append((match.group(1), body))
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
        self.assertEqual(TITLES, [title for title, _ in self.entries])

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
        expected = [MAIN_UKI, MAIN_UKI, MAIN_UKI, FALLBACK_UKI, MAIN_UKI, None]
        for (title, body), uki in zip(self.entries, expected):
            with self.subTest(title=title):
                if uki is None:
                    self.assertEqual(['    exit'], body)
                else:
                    fields = self.linux_line(body).split()
                    self.assertEqual('/EFI/Linux/' + uki, fields[1])

    def test_desktop_entries_use_the_exact_command_line(self):
        self.assertEqual('    linux /EFI/Linux/%s %s' % (MAIN_UKI, DESKTOP), self.linux_line(self.entries[0][1]))
        self.assertEqual('    linux /EFI/Linux/%s %s' % (FALLBACK_UKI, DESKTOP), self.linux_line(self.entries[3][1]))

    def test_sound_and_persist_options(self):
        self.assertTrue(self.linux_line(self.entries[1][1]).endswith(' ' + DESKTOP + ' fz_sound=1'))
        self.assertTrue(self.linux_line(self.entries[2][1]).endswith(' ' + DESKTOP + ' fz_sound=1 fz_persist=1'))
        for title, body in self.entries:
            with self.subTest(title=title):
                line = self.linux_line(body) if title != TITLES[-1] else ''
                if title == TITLES[1]:
                    self.assertIn('fz_sound=1', line)
                    self.assertNotIn('fz_persist', line)
                elif title == TITLES[2]:
                    self.assertIn('fz_sound=1', line)
                    self.assertIn('fz_persist=1', line)
                else:
                    self.assertNotIn('fz_sound', line)
                    self.assertNotIn('fz_persist', line)

    def test_recovery_entry_is_text_console_without_unbounded_graphics(self):
        line = self.linux_line(self.entries[4][1])
        self.assertEqual('    linux /EFI/Linux/%s %s' % (MAIN_UKI, RECOVERY), line)
        self.assertIn('kestrel_graphics=0', line)
        self.assertNotIn('kestrel_graphics=1', line)
        self.assertNotIn('kestrel_graphics_unbounded=1', line)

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

    def test_rejects_quotes_spaces_and_empty_versions(self):
        for bad in ("0.1.0-alpha.2'", '0.1.0-alpha.2"', '0.1.0 alpha.2', ''):
            with self.subTest(version=bad):
                out = Path(self.tmp.name) / 'rejected.cfg'
                result = run_script('--version', bad, '--out', str(out))
                self.assertNotEqual(0, result.returncode)
                self.assertIn('version', result.stderr)
                self.assertFalse(out.exists())


if __name__ == '__main__':
    unittest.main()
