#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Add or replace one file in a newc cpio archive (an initramfs), without touching other entries.

Only the plain newc format used by mkinitcpio is handled. Existing entries are
copied byte for byte; the new entry is rebuilt with deterministic metadata
(uid/gid 0, mtime 0, a fresh inode number), so two runs over the same input
produce the same archive. Parent directories are added only when they are not
already present.
"""
import struct
from dataclasses import dataclass

MAGIC = b'070701'
HEADER_LEN = 110
TRAILER = 'TRAILER!!!'
DIR_MODE = 0o040755
FILE_MODE = 0o100644
FIELDS = 13


@dataclass(frozen=True)
class Entry:
    name: str
    start: int
    end: int
    fields: tuple
    raw: bytes


def _align(n):
    return (n + 3) & ~3


def entries(blob):
    """Parse one newc archive; return (entries, offset just past the trailer)."""
    pos = 0
    result = []
    while blob[pos:pos + 6] == MAGIC:
        if pos + HEADER_LEN > len(blob):
            raise ValueError('cut-off newc header at %d' % pos)
        try:
            fields = tuple(int(blob[pos + 6 + 8 * k:pos + 14 + 8 * k], 16) for k in range(FIELDS))
        except ValueError as exc:
            raise ValueError('bad newc field at %d' % pos) from exc
        filesize, namesize = fields[6], fields[11]
        name_start = pos + HEADER_LEN
        name_end = name_start + namesize - 1
        if namesize < 1 or name_end > len(blob):
            raise ValueError('bad newc name at %d' % pos)
        name = blob[name_start:name_end].decode('utf-8', 'replace')
        data_start = _align(name_start + namesize)
        end = _align(data_start + filesize)
        if end > len(blob):
            raise ValueError('cut-off newc data for %s' % name)
        result.append(Entry(name, pos, end, fields, blob[pos:end]))
        pos = end
        if name == TRAILER:
            return result, pos
    raise ValueError('not a newc cpio archive (magic %r)' % blob[:6])


def _entry(name, data=b'', mode=FILE_MODE, ino=0, nlink=1):
    name_bytes = name.encode('utf-8') + b'\0'
    fields = (ino, mode, 0, 0, nlink, 0, len(data), 0, 0, 0, 0, len(name_bytes), 0)
    header = MAGIC + b''.join(('%08X' % value).encode('ascii') for value in fields)
    body = header + name_bytes
    body += b'\0' * (_align(len(body)) - len(body))
    body += data
    body += b'\0' * (_align(len(body)) - len(body))
    return body


def _next_ino(parsed):
    used = [entry.fields[0] for entry in parsed if entry.name != TRAILER]
    return max(used, default=0) + 1


def add_or_replace(blob, name, data, mode=FILE_MODE):
    """Return a new archive with `name` set to `data`.

    The entry is replaced in place when it already exists; otherwise the
    missing parent directories and the entry are inserted before the trailer.
    """
    parsed, trailer_end = entries(blob)
    if not parsed or parsed[-1].name != TRAILER:
        raise ValueError('archive has no trailer')
    target = [entry for entry in parsed if entry.name.rstrip('/') == name.rstrip('/')]
    if len(target) > 1:
        raise ValueError('duplicate entry ' + name)

    if target:
        old = target[0]
        ino = old.fields[0]
        nlink = old.fields[4] or 1
        if nlink > 1:
            raise ValueError('refusing to replace hard-linked entry %s (nlink=%d)' % (name, nlink))
        replacement = _entry(name, data, mode=mode, ino=ino, nlink=nlink)
        return b''.join(
            replacement if entry.name == old.name else entry.raw
            for entry in parsed
        ) + blob[trailer_end:]

    ino = _next_ino(parsed)
    parts = name.strip('/').split('/')
    parent_paths = ['/'.join(parts[:i]) for i in range(1, len(parts))]
    present = {entry.name.rstrip('/') for entry in parsed}
    added = []
    for parent in parent_paths:
        if parent in present:
            continue
        added.append(_entry(parent + '/', mode=DIR_MODE, ino=ino, nlink=2))
        present.add(parent)
        ino += 1
    added.append(_entry(name, data, mode=mode, ino=ino, nlink=1))

    before = b''.join(entry.raw for entry in parsed[:-1])
    trailer = parsed[-1].raw
    return before + b''.join(added) + trailer + blob[trailer_end:]


def read_file(blob, name):
    """Return the data of one entry, or raise KeyError."""
    parsed, _ = entries(blob)
    for entry in parsed:
        if entry.name.rstrip('/') == name.rstrip('/') and entry.name != TRAILER:
            fields = entry.fields
            name_start = entry.start + HEADER_LEN
            data_start = _align(name_start + fields[11])
            return blob[data_start:data_start + fields[6]]
    raise KeyError(name)
