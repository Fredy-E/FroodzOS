#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Rebuild a UKI with a different /etc/kestrel-graphics-env in its initramfs (run in the CachyOSBuilder distro, no media writes).

    build-gfx-variant-uki.py <source.efi> <env-file | -> <out.efi> [<cpio-entry>=<file> | @dtb=<file> | @linux=<file> | @initrd=<file> | @uname=<text> ...]

`-` keeps the environment file unchanged (and prints it). Only the .initrd section changes; everything else is copied as is.
`@dtb=<file>` replaces the .dtbauto section; `@linux=<file>` replaces the .linux section (the raw arm64 Image) and nothing else,
so the .uname release string stays as it is (a rebuilt kernel with the same release string, e.g. a changed config constant).
`@initrd=<file>` replaces the whole .initrd section (made by swap-initrd-modules.py) and `@uname=<text>` the .uname text: both belong to a
boot image with another kernel release.
The cpio entry is rebuilt (header size field, padding) so no other entry moves.
"""
import importlib.util, fcntl, lzma, os, subprocess, sys
from pathlib import Path

D = Path('/mnt/d/FroodzOS-ARM64')
spec = importlib.util.spec_from_file_location('dt27uki', D / 'development/dt27-wifi/testing/boot-failure/build-dt27-wifi-uki.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
src, envfile, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
STUB, LOCK = m.STUB, m.LOCK
NAME = 'etc/kestrel-graphics-env'
MTIME_OFFSET = 6 + 8 * 5


def fixed_epoch():
    value = os.environ.get('FZ_EPOCH')
    if not value:
        value = os.environ.get('SOURCE_DATE_EPOCH', '')
    if value == '':
        return None
    if not value.isdigit():
        raise SystemExit('FZ_EPOCH/SOURCE_DATE_EPOCH must be digits only')
    return int(value)


def set_entry_mtime(blob, epoch):
    out = bytearray(blob)
    pos = 0
    while bytes(out[pos:pos + 6]) == b'070701':
        fields = [int(bytes(out[pos + 6 + 8 * k:pos + 14 + 8 * k]), 16) for k in range(13)]
        filesize, namesize = fields[6], fields[11]
        name = bytes(out[pos + 110:pos + 110 + namesize - 1]).decode('utf-8', 'replace')
        out[pos + MTIME_OFFSET:pos + MTIME_OFFSET + 8] = ('%08X' % (epoch & 0xFFFFFFFF)).encode('ascii')
        data0 = (pos + 110 + namesize + 3) & ~3
        pos = (data0 + filesize + 3) & ~3
        if name == 'TRAILER!!!':
            break
    return bytes(out)


epoch = fixed_epoch()


def entries(blob):
    pos, res = 0, []
    while blob[pos:pos + 6] == b'070701':
        f = [int(blob[pos + 6 + 8 * k:pos + 14 + 8 * k], 16) for k in range(13)]
        fs, ns = f[6], f[11]
        name = blob[pos + 110:pos + 110 + ns - 1].decode('utf-8', 'replace').rstrip('/')
        data0 = (pos + 110 + ns + 3) & ~3
        end = (data0 + fs + 3) & ~3
        res.append((name, pos, data0, fs, end, f))
        pos = end
        if name == 'TRAILER!!!':
            break
    return res, pos


def rebuild(blob, ent, newdata):
    name, pos, data0, fs, end, f = ent
    f = list(f); f[6] = len(newdata); f[12] = 0
    nb = (name + '\0').encode()
    f[11] = len(nb)
    hdr = b'070701' + b''.join(('%08X' % v).encode() for v in f)
    body = hdr + nb
    body += b'\0' * ((4 - len(body) % 4) % 4)
    body += newdata
    body += b'\0' * ((4 - len(body) % 4) % 4)
    return blob[:pos] + body + blob[end:]


secs, meta, hdr = m.sections(src.read_bytes())
blob = secs['.initrd']
ents, first_end = entries(blob)
pad = first_end
while blob[pad:pad + 1] == b'\0':
    pad += 1
head, main_xz = blob[:pad], blob[pad:]
assert main_xz[:6] == b'\xfd7zXZ\x00'
main = lzma.decompress(main_xz)
ents, _ = entries(main)
hit = [e for e in ents if e[0] == NAME]
assert len(hit) == 1, 'env entry not found'
old = main[hit[0][2]:hit[0][2] + hit[0][3]]
print('--- current %s (%d bytes):\n%s' % (NAME, len(old), old.decode('utf-8', 'replace')))
import hashlib
repl = [] if envfile == '-' else [(NAME, Path(envfile))]
DTB_OVERRIDE = None
LINUX_OVERRIDE = None
INITRD_OVERRIDE = None
UNAME = secs['.uname'].rstrip(b'\0\n').decode('ascii')
for extra in sys.argv[4:]:        # optional <cpio-entry>=<file>, any entry of the initramfs (e.g. etc/kestrel-graphics-supervisor); '@dtb=<file>' replaces the .dtbauto section
    en, _, fn = extra.partition('=')
    if en == '@dtb':
        DTB_OVERRIDE = Path(fn)
        continue
    if en == '@initrd':
        INITRD_OVERRIDE = Path(fn)
        continue
    if en == '@uname':
        UNAME = fn
        continue
    if en == '@linux':
        LINUX_OVERRIDE = Path(fn)
        continue
    repl.append((en, Path(fn)))
for en, fp in sorted(repl, key=lambda item: item[0]):
    cur, _ = entries(main)
    h = [e for e in cur if e[0] == en]
    assert len(h) == 1, 'entry not found: ' + en
    old_e = main[h[0][2]:h[0][2] + h[0][3]]
    new = fp.read_bytes()
    main = rebuild(main, h[0], new)
    ents2, _ = entries(main)
    chk = [e for e in ents2 if e[0] == en][0]
    assert main[chk[2]:chk[2] + chk[3]] == new and len(ents2) == len(cur)
    print('--- %s: sha256 %s (%d B) -> %s (%d B)' % (en, hashlib.sha256(old_e).hexdigest()[:16], len(old_e), hashlib.sha256(new).hexdigest()[:16], len(new)))
assert not (repl and INITRD_OVERRIDE), '@initrd replaces everything: give no single entries with it'
if epoch is not None:
    main = set_entry_mtime(main, epoch)
    head = set_entry_mtime(head, epoch)
new_xz = b'' if INITRD_OVERRIDE else lzma.compress(main, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32, preset=9 | lzma.PRESET_EXTREME)
work = Path('/mnt/d/FroodzOS-build/uki-gfx-work'); work.mkdir(parents=True, exist_ok=True)
(work / 'initrd.new').write_bytes(INITRD_OVERRIDE.read_bytes() if INITRD_OVERRIDE else head + new_xz)
for name in ('.linux', '.osrel', '.cmdline', '.hwids', '.sbat'):
    (work / (name[1:] + '.input')).write_bytes(secs[name])
if LINUX_OVERRIDE is not None:
    (work / 'linux.input').write_bytes(LINUX_OVERRIDE.read_bytes())
(work / 'tp.dtb').write_bytes(DTB_OVERRIDE.read_bytes() if DTB_OVERRIDE else secs['.dtbauto'])
(work / 'build.conf').write_bytes(b'[UKI]\n')
if epoch is not None:
    for p in work.iterdir():
        os.utime(p, (epoch, epoch))
LOCK.parent.mkdir(parents=True, exist_ok=True); LOCK.touch(exist_ok=True)
with LOCK.open('rb') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    cmd = ['python3', str(STUB / 'stubblify'), 'build', '--config=' + str(work / 'build.conf'), '--efi-arch=aa64',
           '--stub=' + str(STUB / 'stubble.efi'), '--linux=' + str(work / 'linux.input'), '--initrd=' + str(work / 'initrd.new'),
           '--devicetree-auto=' + str(work / 'tp.dtb'), '--os-release=@' + str(work / 'osrel.input'), '--cmdline=@' + str(work / 'cmdline.input'),
           '--hwids=', '--section=.hwids:@' + str(work / 'hwids.input'),
           '--uname=' + UNAME, '--no-sign-kernel', '--no-measure', '--no-policy-digest', '--output=' + str(out)]
    env = {'PATH': '/usr/bin:/bin', 'HOME': '/home/builder', 'LC_ALL': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1', 'TMPDIR': str(work)}
    if epoch is not None:
        env['SOURCE_DATE_EPOCH'] = str(epoch)
        env['FZ_EPOCH'] = str(epoch)
    r = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, 'stubblify failed: ' + r.stderr[-300:]
ns, nm, nh = m.sections(out.read_bytes())
assert all(ns[k] == secs[k] for k in secs if k not in ('.initrd', '.dtbauto', '.linux', '.uname')), 'an unexpected section changed'
assert ns['.uname'].rstrip(b'\0\n').decode('ascii') == UNAME, 'the release text is not the wanted one'
assert INITRD_OVERRIDE is None or ns['.initrd'].rstrip(b'\0') == INITRD_OVERRIDE.read_bytes().rstrip(b'\0'), 'initramfs section is not the supplied one'
assert LINUX_OVERRIDE is not None or ns['.linux'] == secs['.linux'], 'the kernel changed without @linux'
assert LINUX_OVERRIDE is None or ns['.linux'].rstrip(b'\0') == LINUX_OVERRIDE.read_bytes().rstrip(b'\0'), 'kernel section is not the supplied one'
assert DTB_OVERRIDE is not None or ns['.dtbauto'] == secs['.dtbauto'], 'the device tree changed without @dtb'
assert DTB_OVERRIDE is None or ns['.dtbauto'].rstrip(b'\0') == DTB_OVERRIDE.read_bytes().rstrip(b'\0'), 'device tree section is not the supplied one'
print('built', out, out.stat().st_size, 'bytes; only .initrd' + (' and .dtbauto' if DTB_OVERRIDE else '') + (' and .linux' if LINUX_OVERRIDE else '') + ' differ')
