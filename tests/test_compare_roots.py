# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for tools/compare-roots.py with small made-up root trees."""
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('compare_roots', ROOT / 'tools' / 'compare-roots.py')
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)
BASE_NS = 1700000000 * 1000000000


def normalize(root):
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(base) / name
            if not path.is_symlink():
                os.utime(path, ns=(BASE_NS, BASE_NS))
    os.utime(root, ns=(BASE_NS, BASE_NS))


def make_tree(root, files=None):
    root.mkdir(parents=True, exist_ok=True)
    for rel, data in (files or {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    normalize(root)


class CompareRootsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.a = self.base / 'a'
        self.b = self.base / 'b'
        self.out = self.base / 'diff.json'

    def run_compare(self, *extra):
        stdout, stderr = io.StringIO(), io.StringIO()
        args = [str(self.a), str(self.b), '--json', str(self.out)] + list(extra)
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = MOD.main(args)
        data = json.loads(self.out.read_text(encoding='utf-8')) if self.out.exists() else None
        return code, stdout.getvalue(), stderr.getvalue(), data

    def test_equal_trees(self):
        files = {'etc/a.conf': b'same\n', 'usr/bin/tool': b'tool\n', 'empty/.keep': b''}
        make_tree(self.a, files)
        make_tree(self.b, files)
        code, stdout, stderr, data = self.run_compare()
        self.assertEqual(code, 0, stderr)
        self.assertTrue(data['equal'])
        for group in MOD.GROUPS:
            self.assertEqual(data['groups'][group], [])
        self.assertIn('EQUAL', stdout)

    def test_only_in_a_and_only_in_b(self):
        make_tree(self.a, {'only-a': b'a', 'same': b's'})
        make_tree(self.b, {'only-b': b'b', 'same': b's'})
        code, stdout, stderr, data = self.run_compare()
        self.assertEqual(code, 1, stderr)
        self.assertEqual(data['only_in_a'], ['only-a'])
        self.assertEqual(data['only_in_b'], ['only-b'])
        self.assertIn('only in A: only-a', stdout)
        self.assertIn('only in B: only-b', stdout)

    def test_content_differs(self):
        make_tree(self.a, {'file': b'one'})
        make_tree(self.b, {'file': b'two'})
        os.utime(self.a / 'file', ns=(BASE_NS, BASE_NS))
        os.utime(self.b / 'file', ns=(BASE_NS, BASE_NS))
        code, stdout, stderr, data = self.run_compare()
        self.assertEqual(code, 1, stderr)
        self.assertEqual(data['content_differs'], ['file'])
        self.assertEqual(data['only_metadata_differs'], [])
        self.assertNotIn('file', data['timestamps_differ'])

    def test_only_metadata_differs_type_and_mode(self):
        make_tree(self.a, {'x': b'data', 'modefile': b'm'})
        make_tree(self.b, {'x': b'data', 'modefile': b'm'})
        (self.a / 'x').write_bytes(b'data')
        (self.b / 'x').unlink()
        (self.b / 'x').mkdir()
        normalize(self.a)
        normalize(self.b)
        if os.name != 'nt':
            os.chmod(self.a / 'modefile', 0o644)
            os.chmod(self.b / 'modefile', 0o600)
        code, stdout, stderr, data = self.run_compare()
        self.assertEqual(code, 1, stderr)
        self.assertIn('x', data['only_metadata_differs'])
        self.assertNotIn('x', data['content_differs'])
        if os.name != 'nt':
            self.assertIn('modefile', data['only_metadata_differs'])

    def test_timestamps_differ(self):
        make_tree(self.a, {'file': b'same'})
        make_tree(self.b, {'file': b'same'})
        newer = (BASE_NS // 1000000000 + 5) * 1000000000
        os.utime(self.b / 'file', ns=(newer, newer))
        code, stdout, stderr, data = self.run_compare()
        self.assertEqual(code, 1, stderr)
        self.assertEqual(data['timestamps_differ'], ['file'])
        self.assertEqual(data['content_differs'], [])
        self.assertEqual(data['only_metadata_differs'], [])

    def test_symlink_pointing_outside_is_not_followed(self):
        outside = self.base / 'outside.txt'
        outside.write_bytes(b'outside data')
        make_tree(self.a, {'plain': b'x'})
        make_tree(self.b, {'plain': b'x'})
        try:
            os.symlink(str(outside), self.a / 'link')
            os.symlink(str(outside), self.b / 'link')
        except (OSError, NotImplementedError):
            self.skipTest('symlinks are not available on this platform')
        normalize(self.a)
        normalize(self.b)
        accept = self.base / 'accept.txt'
        accept.write_text('timestamps link symlink time varies on some systems\n', encoding='utf-8')
        code, stdout, stderr, data = self.run_compare('--accept', str(accept))
        self.assertEqual(code, 0, stderr)
        self.assertTrue(data['equal'])
        outside.write_bytes(b'changed outside data with new size')
        code, stdout, stderr, data = self.run_compare('--accept', str(accept))
        self.assertEqual(code, 0, stderr)
        self.assertTrue(data['equal'])

    def test_accepted_difference_with_reason(self):
        make_tree(self.a, {'file': b'one'})
        make_tree(self.b, {'file': b'two'})
        accept = self.base / 'accept.txt'
        accept.write_text('# comment\ncontent file expected build time change\n', encoding='utf-8')
        code, stdout, stderr, data = self.run_compare('--accept', str(accept))
        self.assertEqual(code, 0, stderr)
        self.assertTrue(data['equal'])
        self.assertEqual(data['content_differs'], [])
        self.assertEqual(len(data['accepted']), 1)
        self.assertEqual(data['accepted'][0]['reason'], 'expected build time change')
        self.assertEqual(data['unused_acceptances'], [])

    def test_unused_accepted_line_is_reported(self):
        make_tree(self.a, {'file': b'same'})
        make_tree(self.b, {'file': b'same'})
        accept = self.base / 'accept.txt'
        accept.write_text('content gone-or-never path no longer used\n', encoding='utf-8')
        code, stdout, stderr, data = self.run_compare('--accept', str(accept))
        self.assertEqual(code, 0, stderr)
        self.assertEqual(len(data['unused_acceptances']), 1)
        self.assertIn('unused accepted line 1', stdout)
        self.assertEqual(data['accepted'], [])

    def test_bad_accepted_line_is_error(self):
        make_tree(self.a, {})
        make_tree(self.b, {})
        accept = self.base / 'accept.txt'
        accept.write_text('content path-without-reason\n', encoding='utf-8')
        code, stdout, stderr, data = self.run_compare('--accept', str(accept))
        self.assertEqual(code, 2)
        self.assertIn('needs GROUP PATH REASON', stderr)

    def test_missing_folder_is_error(self):
        make_tree(self.a, {})
        code, stdout, stderr, data = self.run_compare()
        self.assertEqual(code, 2)
        self.assertIn('not a folder', stderr)


if __name__ == '__main__':
    unittest.main()
