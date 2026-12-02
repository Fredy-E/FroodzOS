#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Release codenames follow the product version, including the os-release rewrite."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / 'builder/public-image/release_identity.py'
SPEC = importlib.util.spec_from_file_location('release_identity_checked', HELPER)
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)
CATALOG = json.loads((ROOT / 'release/codenames.json').read_text(encoding='utf-8'))
SAMPLE = """\
NAME="FroodzOS"
PRETTY_NAME="FroodzOS 0.1.0-dev Maverick (ARM64, firmware-free public build)"
VERSION="0.1.0-dev (Maverick)"
VERSION_ID="0.1.0-dev"
VERSION_CODENAME=maverick
BUILD_ID=old-build
ID=froodzos
LOGO=archlinux-logo
"""


def run_helper(*args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    return subprocess.run([sys.executable, '-B', str(HELPER), *args],
                          capture_output=True, text=True, timeout=60, env=env)


def assert_chaffee_identity(test, text):
    test.assertIn('PRETTY_NAME="FroodzOS 0.2.0-alpha.1 Chaffee '
                  '(ARM64, firmware-free public build)"\n', text)
    test.assertIn('VERSION="0.2.0-alpha.1 (Chaffee)"\n', text)
    test.assertIn('VERSION_ID="0.2.0-alpha.1"\n', text)
    test.assertIn('VERSION_CODENAME=chaffee\n', text)
    test.assertIn('BUILD_ID=chaffee-public-alpha-20261202.1\n', text)
    test.assertIn('ID=froodzos\n', text)
    test.assertNotIn('Maverick', text)
    test.assertNotIn('\r', text)
    test.assertTrue(text.endswith('\n'))


class CodenameMapping(unittest.TestCase):
    def test_series_follows_the_product_version(self):
        for version, name, slug in (
                ('0.1.0-alpha.1', 'Maverick', 'maverick'),
                ('0.1.0-dev.16', 'Maverick', 'maverick'),
                ('0.2.0-alpha.1', 'Chaffee', 'chaffee'),
                ('0.2.9', 'Chaffee', 'chaffee'),
                ('1.5.1', 'Super Sherman', 'super-sherman')):
            with self.subTest(version=version):
                self.assertEqual(name, MOD.codename_for(version, CATALOG))
                self.assertEqual(slug, MOD.slug_for(version, CATALOG))

    def test_unknown_or_malformed_series_is_an_error(self):
        for version in ('4.1.0', '9.9.9-alpha.1', '0.2', 'v0.2.0'):
            with self.subTest(version=version):
                with self.assertRaises(MOD.CodenameError):
                    MOD.codename_for(version, CATALOG)

    def test_rewrite_text_uses_the_version_codename(self):
        text = MOD.rewrite_text(SAMPLE, '0.2.0-alpha.1',
                                'chaffee-public-alpha-20261202.1', CATALOG)
        assert_chaffee_identity(self, text)

    def test_unknown_series_does_not_rewrite_a_file(self):
        with tempfile.TemporaryDirectory(prefix='release-identity-') as tmp:
            path = Path(tmp) / 'os-release'
            path.write_bytes(SAMPLE.encode('utf-8'))
            with self.assertRaises(MOD.CodenameError):
                MOD.rewrite_file(path, '4.1.0', 'unknown-build', CATALOG)
            self.assertEqual(SAMPLE, path.read_text(encoding='utf-8'))


class OsReleaseCli(unittest.TestCase):
    def test_cli_rewrites_a_sample_file(self):
        with tempfile.TemporaryDirectory(prefix='release-identity-') as tmp:
            path = Path(tmp) / 'os-release'
            path.write_bytes(SAMPLE.encode('utf-8'))
            result = run_helper('--version', '0.2.0-alpha.1',
                                '--build-id', 'chaffee-public-alpha-20261202.1', str(path))
            self.assertEqual(0, result.returncode, result.stderr)
            assert_chaffee_identity(self, path.read_text(encoding='utf-8'))

    def test_cli_keeps_etc_os_release_symlink(self):
        with tempfile.TemporaryDirectory(prefix='release-identity-') as tmp:
            root = Path(tmp)
            lib = root / 'usr/lib'
            etc = root / 'etc'
            lib.mkdir(parents=True)
            etc.mkdir()
            target = lib / 'os-release'
            target.write_bytes(SAMPLE.encode('utf-8'))
            link = etc / 'os-release'
            try:
                link.symlink_to(Path('../usr/lib/os-release'))
            except (OSError, NotImplementedError) as exc:
                self.skipTest('symlinks unavailable: %s' % exc)
            result = run_helper('--version', '0.2.0-alpha.1',
                                '--build-id', 'chaffee-public-alpha-20261202.1',
                                str(link), str(target))
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertTrue(link.is_symlink())
            self.assertEqual(target.resolve(), link.resolve())
            assert_chaffee_identity(self, link.read_text(encoding='utf-8'))
            assert_chaffee_identity(self, target.read_text(encoding='utf-8'))


class BuildManifestCodename(unittest.TestCase):
    def run_manifest(self, tmp, version):
        root = Path(tmp)
        facts = root / 'facts.json'
        facts.write_text(json.dumps({
            'source': {}, 'inputs': {}, 'toolchain': {}, 'board_profile': {},
            'test_receipts': [], 'limitations': [],
        }), encoding='utf-8')
        artifact = root / 'artifact.txt'
        artifact.write_bytes(b'artifact\n')
        out = root / 'manifest.json'
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run(
            [sys.executable, '-B', str(ROOT / 'builder/public-image/make-build-manifest.py'),
             '--id', 'test-build', '--facts', str(facts),
             '--artifact', 'artifact=' + str(artifact), '--out', str(out),
             '--version', version],
            capture_output=True, text=True, timeout=60, env=env)
        return result, out

    def test_product_codename_follows_the_version(self):
        for version, name in (('0.1.0-alpha.2', 'Maverick'), ('0.2.0-alpha.1', 'Chaffee')):
            with self.subTest(version=version):
                with tempfile.TemporaryDirectory(prefix='build-manifest-') as tmp:
                    result, out = self.run_manifest(tmp, version)
                    self.assertEqual(0, result.returncode, result.stderr)
                    product = json.loads(out.read_text(encoding='utf-8'))['product']
                    self.assertEqual({'version': version, 'codename': name}, product)

    def test_unknown_series_is_refused(self):
        with tempfile.TemporaryDirectory(prefix='build-manifest-') as tmp:
            result, out = self.run_manifest(tmp, '4.1.0')
            self.assertNotEqual(0, result.returncode)
            self.assertIn('series', result.stderr)
            self.assertFalse(out.exists())


class BuilderWiring(unittest.TestCase):
    def test_build_roots_rewrite_through_the_version_helper(self):
        for name in ('build-root.sh', 'build-phase1-root.sh'):
            with self.subTest(script=name):
                text = (ROOT / 'builder/public-image' / name).read_text(encoding='utf-8')
                self.assertIn('release_identity.py', text)
                self.assertIn('--version "$VER_ID" --build-id "$BUILD_ID"', text)
                self.assertNotIn('$VER_ID (Maverick)', text)


class AbsoluteSymlink(unittest.TestCase):
    def test_an_absolute_link_is_refused_and_its_target_left_alone(self):
        with tempfile.TemporaryDirectory(prefix='release-identity-') as tmp:
            outside = Path(tmp) / 'host-os-release'
            outside.write_bytes(SAMPLE.encode('utf-8'))
            link = Path(tmp) / 'os-release'
            try:
                link.symlink_to(outside.resolve())
            except (OSError, NotImplementedError) as exc:
                self.skipTest('symlinks unavailable: %s' % exc)
            with self.assertRaises(MOD.CodenameError):
                MOD.rewrite_file(link, '0.2.0-alpha.1', 'chaffee-public-alpha-20261202.1', CATALOG)
            self.assertEqual(SAMPLE, outside.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
