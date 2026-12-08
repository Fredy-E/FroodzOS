#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Rebuild a FroodzOS UKI with one variant .dtbauto and an optional appended command line.

    build-gpu-test-uki.py <source.efi> <variant.dtb> <out.efi> [--append-cmdline TEXT]
                          [--source-sha256 HEX] [--workroot DIR]

Only `.dtbauto` and, when asked, `.cmdline` are allowed to differ. Every other PE section and
the section order must stay byte-identical, and so must the DOS stub and the PE headers apart
from the two size fields that follow the section sizes. An output that fails the comparison is
deleted. The source UKI is never modified.

Run in the CachyOSBuilder distro (stubblify and its stubble.efi are fixed paths).
"""
import argparse
import hashlib
import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

STUB = Path('/home/builder/src/stubble-9f11278e080a5c4a77db6acf4c8f75c14412087a')
SPEC = importlib.util.spec_from_file_location('fzgpu', Path(__file__).with_name('fz-gpu-dtb.py'))
fzgpu = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fzgpu)


def append_cmdline(old, extra):
    text = old.decode('utf-8')
    if not extra:
        return old
    base = text.rstrip('\n')
    trail = text[len(base):]
    if (' ' + extra.strip() + ' ') in (' ' + base + ' '):
        raise ValueError('command line already contains %r' % extra.strip())
    return (base + ' ' + extra.strip() + trail).encode('utf-8')


def header_bytes(raw):
    """DOS stub, COFF and optional headers, with SizeOfInitializedData and SizeOfImage blanked."""
    pe = struct.unpack_from('<I', raw, 0x3c)[0]
    optional = struct.unpack_from('<H', raw, pe + 20)[0]
    data = bytearray(raw[:pe + 24 + optional])
    for offset in (8, 56):
        data[pe + 24 + offset:pe + 24 + offset + 4] = bytes(4)
    return bytes(data)


def section_rows(before, before_meta, after, after_meta, changed):
    rows = []
    for name in before:
        same_bytes = before[name] == after.get(name)
        same_meta = before_meta[name] == after_meta.get(name)
        rows.append({'section': name, 'source_bytes': len(before[name]), 'new_bytes': len(after.get(name, b'')),
                     'source_sha256': hashlib.sha256(before[name]).hexdigest(),
                     'new_sha256': hashlib.sha256(after.get(name, b'')).hexdigest(),
                     'equal': same_bytes and same_meta,
                     'expected_change': name in changed})
    return rows


def show(rows):
    print('%-12s %-16s %-16s %-6s %s' % ('section', 'source_sha256', 'new_sha256', 'same', 'expected'))
    for row in rows:
        print('%-12s %-16s %-16s %-6s %s' % (row['section'], row['source_sha256'][:16],
                                              row['new_sha256'][:16], 'yes' if row['equal'] else 'no',
                                              'change' if row['expected_change'] else 'no'))


def build(source, dtb, out, append, workroot):
    raw = source.read_bytes()
    sections, metadata, header = fzgpu.uki_sections(raw)
    for name in ('.linux', '.initrd', '.osrel', '.cmdline', '.hwids', '.sbat', '.uname', '.dtbauto'):
        if name not in sections:
            raise SystemExit('source UKI lacks %s' % name)
    new_cmdline = append_cmdline(sections['.cmdline'], append)
    dtb_bytes = dtb.read_bytes()
    workroot.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='build-', dir=str(workroot)))
    try:
        for name, data in (('linux.input', sections['.linux']), ('initrd.input', sections['.initrd']),
                           ('osrel.input', sections['.osrel']), ('cmdline.input', new_cmdline),
                           ('hwids.input', sections['.hwids']),
                           ('variant.dtb', dtb_bytes), ('build.conf', b'[UKI]\n')):
            (work / name).write_bytes(data)
        command = ['python3', str(STUB / 'stubblify'), 'build',
                   '--config=' + str(work / 'build.conf'), '--efi-arch=aa64',
                   '--stub=' + str(STUB / 'stubble.efi'),
                   '--linux=' + str(work / 'linux.input'), '--initrd=' + str(work / 'initrd.input'),
                   '--devicetree-auto=' + str(work / 'variant.dtb'),
                   '--os-release=@' + str(work / 'osrel.input'),
                   '--cmdline=@' + str(work / 'cmdline.input'),
                   '--hwids=', '--section=.hwids:@' + str(work / 'hwids.input'),
                   '--uname=' + sections['.uname'].rstrip(b'\0\n').decode('ascii'),
                   '--no-sign-kernel', '--no-measure', '--no-policy-digest',
                   '--output=' + str(out)]
        env = {'PATH': '/usr/bin:/bin', 'HOME': '/home/builder', 'LC_ALL': 'C.UTF-8',
               'PYTHONDONTWRITEBYTECODE': '1', 'TMPDIR': str(work)}
        try:
            result = subprocess.run(command, cwd=str(work), env=env, capture_output=True, text=True, timeout=900)
            log = (result.stdout or '') + (result.stderr or '')
            if result.returncode:
                (out.parent / (out.stem + '.build.log')).write_text(log, encoding='utf-8')
                raise SystemExit('stubblify failed (code %d); log: %s' % (result.returncode,
                                                                         out.parent / (out.stem + '.build.log')))
            out_raw = out.read_bytes()
            new_sections, new_metadata, new_header = fzgpu.uki_sections(out_raw)
            if list(new_sections) != list(sections):
                raise SystemExit('the section order or set changed')
            changed = {'.dtbauto'} | ({'.cmdline'} if append else set())
            for name in changed:
                if new_metadata[name]['flags'] != metadata[name]['flags']:
                    raise SystemExit('%s flags changed' % name)
            rows = section_rows(sections, metadata, new_sections, new_metadata, changed)
            for row in rows:
                if row['section'] in changed:
                    if row['equal']:
                        raise SystemExit('%s did not change' % row['section'])
                elif not row['equal']:
                    raise SystemExit('%s changed unexpectedly' % row['section'])
            if new_sections['.dtbauto'].rstrip(b'\0') != dtb_bytes.rstrip(b'\0'):
                raise SystemExit('.dtbauto is not the supplied device tree')
            if new_sections['.cmdline'].rstrip(b'\0') != new_cmdline.rstrip(b'\0'):
                raise SystemExit('.cmdline is not the expected command line')
            if new_header != header or header_bytes(out_raw) != header_bytes(raw):
                raise SystemExit('the PE headers changed')
            report = {'source': str(source), 'source_sha256': fzgpu.sha256(raw),
                      'source_bytes': len(raw), 'dtb': str(dtb), 'dtb_sha256': fzgpu.sha256(dtb_bytes),
                      'dtb_bytes': len(dtb_bytes), 'out': str(out), 'out_sha256': fzgpu.sha256(out.read_bytes()),
                      'out_bytes': out.stat().st_size, 'cmdline_source': sections['.cmdline'].decode('utf-8', 'replace'),
                      'cmdline_new': new_cmdline.decode('utf-8', 'replace'), 'sections': rows,
                      'header_retained': new_header == header, 'command': command}
            (out.parent / (out.stem + '.json')).write_text(json.dumps(report, indent=2) + '\n',
                                                           encoding='utf-8', newline='\n')
            show(rows)
            print('built %s (%d bytes, sha256 %s)' % (out, report['out_bytes'], report['out_sha256']))
            return report
        except BaseException:
            out.unlink(missing_ok=True)  # never leave an image that did not pass
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build one GPU-test UKI from a source UKI and a variant DTB.')
    parser.add_argument('source', type=Path)
    parser.add_argument('dtb', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--append-cmdline', default='')
    parser.add_argument('--source-sha256')
    parser.add_argument('--workroot', type=Path)
    args = parser.parse_args(argv)
    if not args.source.is_file():
        parser.error('%s is not a file' % args.source)
    if not args.dtb.is_file():
        parser.error('%s is not a file' % args.dtb)
    if args.source.resolve() == args.out.resolve():
        parser.error('refusing to overwrite the source UKI')
    if args.out.exists():
        parser.error('%s exists' % args.out)
    if args.source_sha256:
        actual = fzgpu.sha256(args.source.read_bytes())
        if actual != args.source_sha256.lower():
            parser.error('source sha256 is %s, expected %s' % (actual, args.source_sha256.lower()))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    workroot = args.workroot or (args.out.parent / 'work')
    lock = args.out.parent / 'build-gpu-test-uki.lock'
    lock.parent.mkdir(parents=True, exist_ok=True)
    import fcntl  # Linux only; imported here so the pure logic above can be unit-tested on Windows
    with lock.open('ab') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = build(args.source, args.dtb, args.out, args.append_cmdline, workroot)
    print(json.dumps({'out': report['out'], 'out_sha256': report['out_sha256'],
                      'out_bytes': report['out_bytes']}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
