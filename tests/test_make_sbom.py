# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for tools/make-sbom.py with small made-up root trees."""
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('make_sbom', ROOT / 'tools' / 'make-sbom.py')
MOD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MOD)


def write_pkg(root, entry, name, version, arch, licences, url, files):
    folder = root / 'var' / 'lib' / 'pacman' / 'local' / entry
    folder.mkdir(parents=True, exist_ok=True)
    desc = ['%NAME%', name, '%VERSION%', version, '%ARCH%', arch,
            '%URL%', url, '%PACKAGER%', 'Fictional Packager']
    if licences:
        desc += ['%LICENSE%'] + list(licences)
    (folder / 'desc').write_text('\n'.join(desc) + '\n', encoding='utf-8')
    content = ['%FILES%'] + list(files)
    (folder / 'files').write_text('\n'.join(content) + '\n', encoding='utf-8')


class MakeSbomTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / 'root'
        self.overlay = self.base / 'overlay'
        local = self.root / 'var' / 'lib' / 'pacman' / 'local'
        local.mkdir(parents=True)
        (local / 'ALPM_DB_VERSION').write_text('9\n', encoding='utf-8')
        write_pkg(self.root, 'zlib-1.3-1', 'zlib', '1.3-1', 'aarch64', ['Zlib'],
                  'https://example.test/zlib', ['usr/lib/libz.so', 'usr/share/zlib/'])
        write_pkg(self.root, 'odd-1-1', 'odd', '1-1', 'any',
                  ['custom:Some odd licence', 'GPL-2.0-or-later'],
                  'https://example.test/odd', ['usr/share/odd/'])
        (self.overlay / 'etc').mkdir(parents=True)
        (self.overlay / 'etc' / 'ours.conf').write_bytes(b'ours=1\n')
        (self.overlay / 'usr' / 'lib').mkdir(parents=True)
        (self.overlay / 'usr' / 'lib' / 'libz.so').write_bytes(b'owned\n')
        (self.overlay / 'usr' / 'share' / 'odd').mkdir(parents=True)
        (self.overlay / 'usr' / 'share' / 'odd' / 'extra').write_bytes(b'odd\n')
        self.boot = self.base / 'boot.efi'
        self.boot.write_bytes(b'fictional boot image')
        self.out = self.base / 'sbom.json'

    def run_sbom(self, *extra):
        args = [str(self.root), '--overlay', str(self.overlay),
                '--created', '2026-01-02T03:04:05Z', '--out', str(self.out)] + list(extra)
        return MOD.main(args)

    def test_normal_document_fields(self):
        self.assertEqual(self.run_sbom('--file', 'main=' + str(self.boot)), 0)
        text = self.out.read_text(encoding='utf-8')
        doc = json.loads(text)
        self.assertEqual(doc['spdxVersion'], 'SPDX-2.3')
        self.assertEqual(doc['dataLicense'], 'CC0-1.0')
        self.assertEqual(doc['creationInfo']['created'], '2026-01-02T03:04:05Z')
        names = [p['name'] for p in doc['packages']]
        self.assertEqual(names, ['odd', 'zlib'])
        zlib = [p for p in doc['packages'] if p['name'] == 'zlib'][0]
        self.assertEqual(zlib['versionInfo'], '1.3-1')
        self.assertEqual(zlib['homepage'], 'https://example.test/zlib')
        self.assertEqual(zlib['licenseDeclared'], 'Zlib')
        self.assertIn('aarch64', zlib['comment'])
        self.assertNotIn('Fictional Packager', text)
        file_names = [f['fileName'] for f in doc['files']]
        self.assertEqual(file_names, ['./boot.efi', './etc/ours.conf', './usr/share/odd/extra'])
        digest = hashlib.sha256(b'ours=1\n').hexdigest()
        ours = [f for f in doc['files'] if f['fileName'] == './etc/ours.conf'][0]
        self.assertEqual(ours['checksums'][0]['checksumValue'], digest)
        self.assertEqual(len(doc['relationships']), len(doc['packages']) + len(doc['files']))
        self.assertNotIn(str(self.base), text)
        self.assertNotIn(str(ROOT), text)

    def test_strange_licence_kept_original_text(self):
        self.assertEqual(self.run_sbom(), 0)
        doc = json.loads(self.out.read_text(encoding='utf-8'))
        odd = [p for p in doc['packages'] if p['name'] == 'odd'][0]
        self.assertEqual(odd['licenseDeclared'], 'NOASSERTION')
        self.assertIn('custom:Some odd licence', odd['licenseComments'])

    def test_unowned_overlay_file_and_boot_image(self):
        self.assertEqual(self.run_sbom('--file', str(self.boot)), 0)
        doc = json.loads(self.out.read_text(encoding='utf-8'))
        names = [f['fileName'] for f in doc['files']]
        self.assertIn('./etc/ours.conf', names)
        self.assertIn('./boot.efi', names)
        self.assertNotIn('./usr/lib/libz.so', names)
        self.assertIn('./usr/share/odd/extra', names)
        boot = [f for f in doc['files'] if f['fileName'] == './boot.efi'][0]
        self.assertEqual(boot['checksums'][0]['checksumValue'],
                         hashlib.sha256(b'fictional boot image').hexdigest())

    def test_deterministic_with_same_created(self):
        self.assertEqual(self.run_sbom('--file', 'main=' + str(self.boot)), 0)
        first = self.out.read_bytes()
        self.assertEqual(self.run_sbom('--file', 'main=' + str(self.boot)), 0)
        self.assertEqual(first, self.out.read_bytes())
        self.assertEqual(self.run_sbom('--file', 'main=' + str(self.boot)), 0)
        other = self.base / 'other.json'
        MOD.main([str(self.root), '--overlay', str(self.overlay),
                  '--created', '2027-01-01T00:00:00Z', '--out', str(other)])
        self.assertNotEqual(first, other.read_bytes())

    def test_damaged_package_entry_is_error(self):
        damaged = self.root / 'var' / 'lib' / 'pacman' / 'local' / 'broken-1-1'
        damaged.mkdir()
        (damaged / 'desc').write_text('%NAME%\nbroken\n', encoding='utf-8')
        (damaged / 'files').write_text('%FILES%\n', encoding='utf-8')
        err = io.StringIO()
        with redirect_stderr(err):
            code = self.run_sbom()
        self.assertEqual(code, 2)
        self.assertIn('broken', err.getvalue())

    def test_missing_desc_is_error(self):
        damaged = self.root / 'var' / 'lib' / 'pacman' / 'local' / 'empty-1-1'
        damaged.mkdir()
        err = io.StringIO()
        with redirect_stderr(err):
            code = self.run_sbom()
        self.assertEqual(code, 2)
        self.assertIn('unreadable package entry', err.getvalue())


if __name__ == '__main__':
    unittest.main()
