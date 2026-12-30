#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare two unpacked root folders without following symlinks.

Compares the file list, type, mode, owner numbers, link target, content hash
and modification time separately.  Exit 0 when equal, 1 when different, 2 on
error.  An accepted-differences file has lines: GROUP PATH REASON.
"""
import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path

ALIASES = {
    'only-in-a': 'only_in_a', 'only_in_a': 'only_in_a',
    'only-in-b': 'only_in_b', 'only_in_b': 'only_in_b',
    'content': 'content_differs', 'content-differs': 'content_differs',
    'content_differs': 'content_differs',
    'metadata': 'only_metadata_differs',
    'only-metadata-differs': 'only_metadata_differs',
    'only_metadata_differs': 'only_metadata_differs',
    'timestamps': 'timestamps_differ', 'timestamp': 'timestamps_differ',
    'timestamps-differ': 'timestamps_differ',
    'timestamps_differ': 'timestamps_differ',
}
GROUPS = ['only_in_a', 'only_in_b', 'content_differs',
          'only_metadata_differs', 'timestamps_differ']
LABELS = {
    'only_in_a': 'only in A',
    'only_in_b': 'only in B',
    'content_differs': 'content differs',
    'only_metadata_differs': 'only metadata differs',
    'timestamps_differ': 'timestamps differ',
}


class CompareError(ValueError):
    pass


def hash_file(path, rel):
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise CompareError('unreadable file %s: %s' % (rel, exc.strerror)) from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise CompareError('not a regular file: ' + rel)
        digest = hashlib.sha256()
        while True:
            block = os.read(fd, 1 << 20)
            if not block:
                break
            digest.update(block)
        return digest.hexdigest()
    except OSError as exc:
        raise CompareError('unreadable file %s: %s' % (rel, exc.strerror)) from None
    finally:
        os.close(fd)


def scan(root):
    root = Path(root)
    if not root.is_dir():
        raise CompareError('not a folder: ' + str(root))
    entries = {}

    def visit(directory, prefix):
        try:
            with os.scandir(directory) as iterator:
                items = sorted(iterator, key=lambda item: item.name)
        except OSError as exc:
            raise CompareError('unreadable folder %s: %s'
                               % (prefix.rstrip('/') or '.', exc.strerror)) from None
        for item in items:
            rel = prefix + item.name
            try:
                info = item.stat(follow_symlinks=False)
            except OSError as exc:
                raise CompareError('cannot stat %s: %s' % (rel, exc.strerror)) from None
            mode = info.st_mode
            kind = ('file' if stat.S_ISREG(mode) else 'dir' if stat.S_ISDIR(mode)
                    else 'symlink' if stat.S_ISLNK(mode) else 'other')
            entry = {
                'type': kind, 'mode': stat.S_IMODE(mode),
                'uid': info.st_uid, 'gid': info.st_gid,
                'mtime_ns': info.st_mtime_ns, 'link': None, 'sha256': None,
            }
            if kind == 'symlink':
                try:
                    entry['link'] = os.readlink(item.path)
                except OSError as exc:
                    raise CompareError('cannot read link %s: %s'
                                       % (rel, exc.strerror)) from None
            elif kind == 'file':
                entry['sha256'] = hash_file(item.path, rel)
            entries[rel] = entry
            if kind == 'dir':
                visit(item.path, rel + '/')

    visit(root, '')
    return entries


def compare(a_entries, b_entries):
    groups = {name: [] for name in GROUPS}
    details = {}
    only_a = sorted(set(a_entries) - set(b_entries))
    only_b = sorted(set(b_entries) - set(a_entries))
    groups['only_in_a'] = only_a
    groups['only_in_b'] = only_b
    for path in sorted(set(a_entries) & set(b_entries)):
        left, right = a_entries[path], b_entries[path]
        meta = {}
        for key in ('type', 'mode', 'uid', 'gid', 'link'):
            if left[key] != right[key]:
                meta[key] = {'a': left[key], 'b': right[key]}
        content = (left['type'] == 'file' and right['type'] == 'file'
                   and left['sha256'] != right['sha256'])
        times = left['mtime_ns'] != right['mtime_ns']
        if content:
            groups['content_differs'].append(path)
            detail = {'content': {'a': left['sha256'], 'b': right['sha256']}}
            if meta:
                detail['metadata'] = meta
            if times:
                detail['mtime_ns'] = {'a': left['mtime_ns'], 'b': right['mtime_ns']}
            details[path] = detail
        elif meta:
            groups['only_metadata_differs'].append(path)
            detail = {'metadata': meta}
            if times:
                detail['mtime_ns'] = {'a': left['mtime_ns'], 'b': right['mtime_ns']}
            details[path] = detail
        elif times:
            groups['timestamps_differ'].append(path)
            details[path] = {'mtime_ns': {'a': left['mtime_ns'], 'b': right['mtime_ns']}}
    return groups, details


def load_accepted(path):
    try:
        text = Path(path).read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        raise CompareError('cannot read accepted file: %s' % exc) from None
    accepted = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        parts = line.split(None, 2)
        if len(parts) < 3 or not parts[2].strip():
            raise CompareError('accepted line %d needs GROUP PATH REASON' % number)
        group = ALIASES.get(parts[0].lower())
        if group is None:
            raise CompareError('accepted line %d has unknown group: %s' % (number, parts[0]))
        rel = parts[1]
        if rel.startswith('./'):
            rel = rel[2:]
        accepted.append({'line': number, 'group': group, 'path': rel,
                         'reason': parts[2].strip(), 'used': False,
                         'text': line})
    return accepted


def apply_accepted(groups, accepted):
    matched = []
    for item in accepted:
        paths = groups[item['group']]
        if item['path'] in paths:
            paths.remove(item['path'])
            item['used'] = True
            matched.append(item)
    unused = [item for item in accepted if not item['used']]
    used = [item for item in accepted if item['used']]
    return used, unused


def result_dict(groups, details, used, unused):
    equal = not any(groups[name] for name in GROUPS)
    return {
        'equal': equal,
        'groups': groups,
        'only_in_a': groups['only_in_a'],
        'only_in_b': groups['only_in_b'],
        'content_differs': groups['content_differs'],
        'only_metadata_differs': groups['only_metadata_differs'],
        'timestamps_differ': groups['timestamps_differ'],
        'details': details,
        'accepted': [{'group': x['group'], 'path': x['path'], 'reason': x['reason']}
                     for x in used],
        'unused_acceptances': [{'line': x['line'], 'text': x['text']} for x in unused],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('a', help='first unpacked root folder')
    parser.add_argument('b', help='second unpacked root folder')
    parser.add_argument('--json', '--out', dest='json_out', help='write JSON result here')
    parser.add_argument('--accept', '--accepted', dest='accept', help='accepted differences file')
    args = parser.parse_args(argv)
    try:
        accepted = load_accepted(args.accept) if args.accept else []
        a_entries = scan(args.a)
        b_entries = scan(args.b)
        groups, details = compare(a_entries, b_entries)
        used, unused = apply_accepted(groups, accepted)
        result = result_dict(groups, details, used, unused)
        for name in GROUPS:
            for path in groups[name]:
                print('%s: %s' % (LABELS[name], path))
        for item in unused:
            print('unused accepted line %d: %s' % (item['line'], item['text']))
        print('EQUAL' if result['equal'] else 'DIFFERENT')
        if args.json_out:
            text = json.dumps(result, indent=2, sort_keys=True, ensure_ascii=True) + '\n'
            Path(args.json_out).write_bytes(text.encode('utf-8'))
    except (CompareError, OSError, UnicodeError) as exc:
        print('compare-roots: ' + str(exc), file=sys.stderr)
        return 2
    return 0 if result['equal'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
