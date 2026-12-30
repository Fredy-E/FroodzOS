#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exchange the kernel modules inside a boot image's initramfs for those of another kernel release.

    swap-initrd-modules.py <old initrd> <modules root> <new release> <new initrd>

<modules root> holds usr/lib/modules/<new release> of the new kernel (modules_install output, .ko.zst). The new initramfs gets the same
modules by path, plus everything they depend on in the new kernel. Every other entry (hooks, disk guard, tools) is copied byte for byte.
A module the new kernel does not have is reported; the MUST list stops the build, because the stick could not start without it.
"""
import lzma
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import initramfs_edit as cpio  # noqa: E402

MODULES = 'usr/lib/modules/'
# start from the stick, show the disk to the guard, unpack the system, keyboard; a name built into the kernel also counts
MUST = ('squashfs', 'overlay', 'loop', 'nvme', 'nvme-core', 'usb-storage', 'uas', 'i2c-hid-of')


def norm(name):
    return re.sub(r'\.ko(\.\w+)?$', '', name.rsplit('/', 1)[-1]).replace('_', '-')


def split_initrd(blob):
    """(early archive with its padding, unpacked main archive) of a mkinitcpio image: plain cpio, then xz."""
    _, end = cpio.entries(blob)
    while blob[end:end + 1] == b'\0':
        end += 1
    if blob[end:end + 6] != b'\xfd7zXZ\x00':
        raise ValueError('the main archive is not xz compressed')
    return blob[:end], lzma.decompress(blob[end:])


def without_modules(blob):
    parsed, _ = cpio.entries(blob)
    keep = [e for e in parsed if not (e.name.startswith(MODULES) and e.name.rstrip('/') != MODULES.rstrip('/'))]
    return keep


def old_modules(blob):
    """Module paths below usr/lib/modules/<release>/ in one archive."""
    parsed, _ = cpio.entries(blob)
    return [e.name.split('/', 4)[4] for e in parsed if e.name.startswith(MODULES) and '.ko' in e.name]


def parse_dep(text):
    deps = {}
    for line in text.splitlines():
        name, sep, rest = line.partition(':')
        if sep:
            deps[name] = rest.split()
    return deps


def choose(wanted, deps, builtin):
    """(sorted module paths for the new kernel, names it does not have). Follows moved files by module name."""
    by_name = {norm(p): p for p in deps}
    have, missing, todo = set(), [], []
    for path in wanted:
        hit = path if path in deps else by_name.get(norm(path))
        if hit:
            todo.append(hit)
        elif norm(path) not in builtin:
            missing.append(norm(path))
    while todo:
        path = todo.pop()
        if path not in have:
            have.add(path)
            todo.extend(deps.get(path, ()))
    return sorted(have), sorted(missing)


MTIME_OFFSET = 6 + 8 * 5


def fixed_epoch():
    value = os.environ.get('FZ_EPOCH')
    if not value:
        value = os.environ.get('SOURCE_DATE_EPOCH', '')
    if value == '':
        return None
    if not value.isdigit():
        raise ValueError('FZ_EPOCH/SOURCE_DATE_EPOCH must be digits only')
    return int(value)


def with_mtime(raw, epoch):
    if epoch is None:
        return raw
    stamp = ('%08X' % (epoch & 0xFFFFFFFF)).encode('ascii')
    return raw[:MTIME_OFFSET] + stamp + raw[MTIME_OFFSET + 8:]


def archive(kept, files, dirs, epoch=None):
    """A newc archive: the kept entries, then sorted directories and files, then the trailer."""
    trailer = kept[-1]
    assert trailer.name == cpio.TRAILER
    ino = cpio._next_ino(kept)
    present = {e.name.rstrip('/') for e in kept}
    out = [with_mtime(e.raw, epoch) for e in kept[:-1]]
    for name in sorted(dirs):
        if name not in present:
            out.append(with_mtime(cpio._entry(name + '/', mode=cpio.DIR_MODE, ino=ino, nlink=2), epoch))
            ino += 1
    for name, data in sorted(files, key=lambda item: item[0]):
        out.append(with_mtime(cpio._entry(name, data, ino=ino), epoch))
        ino += 1
    return b''.join(out) + with_mtime(trailer.raw, epoch)


def parents(names):
    found = set()
    for name in names:
        parts = name.split('/')
        found.update('/'.join(parts[:i]) for i in range(1, len(parts)))
    return sorted(found)


def swap(blob, root, release):
    epoch = fixed_epoch()
    root = Path(root)
    tree = root / MODULES / release
    deps = parse_dep((tree / 'modules.dep').read_text(encoding='utf-8'))
    builtin = {norm(line) for line in (tree / 'modules.builtin').read_text(encoding='utf-8').split()}
    head, main = split_initrd(blob)
    wanted = old_modules(head) + old_modules(main)
    if not wanted:
        raise ValueError('the old initramfs holds no modules')
    chosen, missing = choose(wanted, deps, builtin)
    names = {norm(p) for p in chosen} | builtin
    lost = [m for m in MUST if m not in names]
    if lost:
        raise ValueError('the new kernel lacks modules needed to start: ' + ', '.join(lost))
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / MODULES / release
        for rel in chosen:
            (stage / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(tree / rel, stage / rel)
        for index in ('modules.order', 'modules.builtin', 'modules.builtin.modinfo'):
            if (tree / index).is_file():
                shutil.copyfile(tree / index, stage / index)
        # depmod looks below <base>/lib/modules
        (Path(tmp) / 'lib').symlink_to('usr/lib')
        subprocess.run(['depmod', '-b', tmp, release], check=True)
        prefix = MODULES + release + '/'
        early = [(prefix + rel, (stage / rel).read_bytes()) for rel in chosen]
        index = [(prefix + p.name, p.read_bytes()) for p in sorted(stage.glob('modules.*'))
                 if p.name.endswith('.bin') or p.name in ('modules.devname', 'modules.softdep')]
    new_head = archive(without_modules(head), early, parents([n for n, _ in early]), epoch)
    new_main = archive(without_modules(main), index, parents([n for n, _ in index]), epoch)
    packed = lzma.compress(new_main, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32, preset=6)
    pad = b'\0' * (-len(new_head) % 512)
    return new_head + pad + packed, chosen, missing


def main(argv):
    if len(argv) != 5:
        print(__doc__)
        return 2
    new, chosen, missing = swap(Path(argv[1]).read_bytes(), argv[2], argv[3])
    Path(argv[4]).write_bytes(new)
    print('modules in the new initramfs: %d (%d bytes in all)' % (len(chosen), len(new)))
    print('not in the new kernel: %s' % (', '.join(missing) or 'none'))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
