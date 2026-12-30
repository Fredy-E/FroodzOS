# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for tools/make-build-record.py with made-up candidate records."""
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('build_record', ROOT / 'tools' / 'make-build-record.py')
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)

COMMIT = '0123456789abcdef0123456789abcdef01234567'
root_sha = '1' * 64
main_sha = '2' * 64
tp_sha = '3' * 64
kernel_sha = '4' * 64
next_sha = '5' * 64
sfs_sha = '6' * 64
menu_sha = '7' * 64
image_sha = '8' * 64


def record_text(include_kernel=True):
    pins = 'r46 root %s; main UKI %s; tp UKI %s; ' % (root_sha, main_sha, tp_sha)
    if include_kernel:
        pins += 'kernel Image %s; ' % kernel_sha
    pins += "uname -v '#4 test'"
    lines = [
        'candidate t version 0.5.0-dev.1 build test-build-1',
        'source commit %s (tree verified against SHA256SUMS)' % COMMIT,
        'pins: ' + pins,
        "default newer kernel 7.3.10: next.env %s; uname -v 'test'" % next_sha,
        'builder: test machine; 2026-01-02T03:04:05Z',
        'root /tmp/cand/airootfs-t.sfs sha256 %s size 100' % sfs_sha,
        'extra packages: bluez',
        'boot image main froodzos-main.efi sha256 %s size 200 (from %s)' % ('a' * 64, main_sha),
        'boot image tp froodzos-tp.efi sha256 %s size 201 (from %s)' % ('b' * 64, tp_sha),
        'boot image next froodzos-next.efi sha256 %s size 202 (kernel 7.3.10)' % ('c' * 64),
        'menu /tmp/cand/grub.cfg.t sha256 %s' % menu_sha,
        'image /tmp/cand/test.img sha256 %s size 300' % image_sha,
    ]
    return '\n'.join(lines) + '\n'


class BuildRecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.record = self.base / 'record.txt'
        self.record.write_text(record_text(), encoding='utf-8')
        self.pkgs = self.base / 'pkgs.txt'
        self.pkgs.write_bytes(b'bluez\n')
        self.out = self.base / 'record.json'

    def run_record(self, *extra):
        return MOD.main(['--record', str(self.record), '--package-file', str(self.pkgs),
                         '--out', str(self.out)] + list(extra))

    def test_normal_statement(self):
        self.assertEqual(self.run_record(), 0)
        text = self.out.read_text(encoding='utf-8')
        doc = json.loads(text)
        self.assertEqual(doc['_type'], 'https://in-toto.io/Statement/v1')
        self.assertEqual(doc['predicateType'], 'https://slsa.dev/provenance/v1')
        self.assertIn('No SLSA level is claimed', text)
        self.assertIn('unsigned', text.lower())
        self.assertNotIn('signatures', doc)
        subjects = {s['name']: s['digest']['sha256'] for s in doc['subject']}
        self.assertEqual(subjects['root-sfs'], sfs_sha)
        self.assertEqual(subjects['image'], image_sha)
        self.assertEqual(subjects['menu'], menu_sha)
        self.assertEqual(subjects['boot-image-next'], 'c' * 64)
        pred = doc['predicate']
        self.assertEqual(pred['buildDefinition']['externalParameters']['source_commit'], COMMIT)
        self.assertEqual(pred['buildDefinition']['externalParameters']['build_id'], 'test-build-1')
        deps = {d['name']: d for d in pred['buildDefinition']['resolvedDependencies']}
        self.assertEqual(deps['pinned-root']['digest']['sha256'], root_sha)
        self.assertEqual(deps['kernel-image']['digest']['sha256'], kernel_sha)
        self.assertEqual(deps['package-files']['digest']['sha256'],
                         hashlib.sha256(b'bluez\n').hexdigest())
        self.assertIn('source-commit', deps)
        self.assertNotIn('/tmp/cand', text)

    def test_arguments_only_and_deterministic(self):
        args = [
            '--source-commit', COMMIT, '--build-id', 'arg-build',
            '--input', 'pinned-root=' + root_sha,
            '--input', 'package-files=' + ('9' * 64),
            '--input', 'kernel-image=' + kernel_sha,
            '--output', 'image=' + image_sha,
            '--out', str(self.out),
        ]
        self.assertEqual(MOD.main(args), 0)
        first = self.out.read_bytes()
        self.assertEqual(MOD.main(args), 0)
        self.assertEqual(first, self.out.read_bytes())
        doc = json.loads(first)
        self.assertEqual(doc['subject'][0]['name'], 'image')
        self.assertEqual(doc['predicate']['buildDefinition']['externalParameters']['build_id'], 'arg-build')

    def test_missing_package_input_is_error(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = MOD.main(['--record', str(self.record), '--out', str(self.out)])
        self.assertEqual(code, 2)
        self.assertIn('package files', err.getvalue())

    def test_missing_kernel_input_is_error(self):
        self.record.write_text(record_text(include_kernel=False), encoding='utf-8')
        err = io.StringIO()
        with redirect_stderr(err):
            code = self.run_record()
        self.assertEqual(code, 2)
        self.assertIn('kernel', err.getvalue())

    def test_missing_record_is_error(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = MOD.main(['--record', str(self.base / 'absent.txt'),
                             '--package-file', str(self.pkgs), '--out', str(self.out)])
        self.assertEqual(code, 2)
        self.assertIn('cannot read record', err.getvalue())

    def test_input_and_output_files_hashed(self):
        artifact = self.base / 'artifact.bin'
        artifact.write_bytes(b'payload')
        code = MOD.main(['--source-commit', COMMIT, '--build-id', 'b',
                         '--input-file', 'pinned-root=' + str(artifact),
                         '--input-file', 'package-files=' + str(self.pkgs),
                         '--input-file', 'kernel-image=' + str(artifact),
                         '--output-file', 'image=' + str(artifact),
                         '--out', str(self.out)])
        self.assertEqual(code, 0)
        doc = json.loads(self.out.read_text(encoding='utf-8'))
        digest = hashlib.sha256(b'payload').hexdigest()
        self.assertEqual(doc['subject'][0]['digest']['sha256'], digest)
        deps = {d['name']: d for d in doc['predicate']['buildDefinition']['resolvedDependencies']}
        self.assertEqual(deps['kernel-image']['digest']['sha256'], digest)


if __name__ == '__main__':
    unittest.main()
