#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The GPU-test UKI builder's pure command-line and section-comparison logic."""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('buildgpu', ROOT / 'builder/public-image/build-gpu-test-uki.py')
buildgpu = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(buildgpu)


class CommandLine(unittest.TestCase):
    def test_appends_before_the_trailing_newline(self):
        self.assertEqual(buildgpu.append_cmdline(b'a b\n', 'x y'), b'a b x y\n')

    def test_keeps_a_line_without_a_newline(self):
        self.assertEqual(buildgpu.append_cmdline(b'a b', 'x y'), b'a b x y')

    def test_empty_extra_keeps_the_original(self):
        self.assertEqual(buildgpu.append_cmdline(b'a b\n', ''), b'a b\n')

    def test_refuses_a_duplicate(self):
        with self.assertRaises(ValueError):
            buildgpu.append_cmdline(b'a x y b\n', 'x y')


class Headers(unittest.TestCase):
    @staticmethod
    def image(init_size=100, timestamp=7, image_size=50):
        pe, optional = 0x40, 0xf0
        raw = bytearray(pe + 24 + optional + 16)
        raw[0:2] = b'MZ'
        raw[0x3c] = pe
        raw[pe + 8] = timestamp
        raw[pe + 20] = optional
        raw[pe + 24 + 8] = init_size
        raw[pe + 24 + 56] = image_size
        return bytes(raw)

    def test_only_the_section_size_fields_may_differ(self):
        self.assertEqual(buildgpu.header_bytes(self.image()), buildgpu.header_bytes(self.image(init_size=101)))
        self.assertEqual(buildgpu.header_bytes(self.image()), buildgpu.header_bytes(self.image(image_size=51)))
        self.assertNotEqual(buildgpu.header_bytes(self.image()), buildgpu.header_bytes(self.image(timestamp=8)))


class FailedBuild(unittest.TestCase):
    def test_an_output_that_fails_is_deleted(self):
        names = ('.linux', '.initrd', '.osrel', '.cmdline', '.hwids', '.sbat', '.uname', '.dtbauto')
        sections = {name: b'line\n' for name in names}
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / 'source.efi').write_bytes(b'src')
            (tmp / 'variant.dtb').write_bytes(b'dtb')
            out = tmp / 'out.efi'

            def stubblify(command, **kwargs):
                out.write_bytes(b'half written')
                return subprocess.CompletedProcess(command, 1, '', 'boom')

            with mock.patch.object(buildgpu.fzgpu, 'uki_sections', lambda raw: (sections, {}, {})), \
                    mock.patch.object(buildgpu.subprocess, 'run', stubblify):
                with self.assertRaises(SystemExit):
                    buildgpu.build(tmp / 'source.efi', tmp / 'variant.dtb', out, '', tmp / 'work')
            self.assertFalse(out.exists())
            self.assertEqual((tmp / 'source.efi').read_bytes(), b'src')


class Sections(unittest.TestCase):
    def test_marks_only_the_expected_section_as_equal_or_changed(self):
        before = {'.text': b'code', '.dtbauto': b'old', '.cmdline': b'line\n'}
        before_meta = {name: {'bytes': len(value), 'flags': 4} for name, value in before.items()}
        after = {'.text': b'code', '.dtbauto': b'new', '.cmdline': b'line extra\n'}
        after_meta = {name: {'bytes': len(value), 'flags': 4} for name, value in after.items()}
        rows = buildgpu.section_rows(before, before_meta, after, after_meta, {'.dtbauto', '.cmdline'})
        self.assertEqual({row['section']: row['equal'] for row in rows},
                         {'.text': True, '.dtbauto': False, '.cmdline': False})
        self.assertEqual({row['section']: row['expected_change'] for row in rows},
                         {'.text': False, '.dtbauto': True, '.cmdline': True})


if __name__ == '__main__':
    unittest.main()
