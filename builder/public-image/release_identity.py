#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Resolve a FroodzOS product version's codename and rewrite os-release identity.

The codename follows the product version through release/codenames.json.  A
version whose major.minor series is not in the catalog is an error; no name is
invented and no hard-coded fallback is used.
"""
import argparse
import json
import os
import re
from pathlib import Path

VERSION = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)'
                     r'(?:-(?:dev|alpha|beta|rc)(?:\.[1-9][0-9]*)?)?')
DEFAULT_CATALOG = Path(__file__).resolve().parents[2] / 'release' / 'codenames.json'
IDENTITY_KEYS = ('PRETTY_NAME', 'VERSION', 'VERSION_ID', 'VERSION_CODENAME', 'BUILD_ID')


class CodenameError(ValueError):
    pass


def load_catalog(path=None):
    path = Path(path) if path is not None else DEFAULT_CATALOG
    try:
        catalog = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, UnicodeError, ValueError) as exc:
        raise CodenameError('codenames catalog unavailable: %s' % path) from exc
    if not isinstance(catalog, dict) or not isinstance(catalog.get('entries'), list):
        raise CodenameError('codenames catalog is malformed: %s' % path)
    return catalog


def entry_for(version, catalog=None):
    """Return the catalog row for a product version; reject unknown series."""
    if not isinstance(version, str):
        raise CodenameError('product version must be literal text')
    match = VERSION.fullmatch(version)
    if match is None:
        raise CodenameError('malformed product version: %s' % version)
    series = match.group(1) + '.' + match.group(2)
    if catalog is None:
        catalog = load_catalog()
    rows = [row for row in catalog.get('entries', [])
            if isinstance(row, dict) and row.get('series') == series]
    if len(rows) != 1:
        raise CodenameError('product series %s is unassigned or duplicated' % series)
    row = rows[0]
    if not isinstance(row.get('codename'), str) or not row['codename']:
        raise CodenameError('product series %s has no codename' % series)
    if not isinstance(row.get('slug'), str) or not row['slug']:
        raise CodenameError('product series %s has no codename slug' % series)
    return row


def codename_for(version, catalog=None):
    return entry_for(version, catalog)['codename']


def slug_for(version, catalog=None):
    return entry_for(version, catalog)['slug']


def identity_values(version, build_id, catalog=None):
    row = entry_for(version, catalog)
    if not isinstance(build_id, str) or '\n' in build_id or '\r' in build_id:
        raise CodenameError('build id must be single-line text')
    codename = row['codename']
    return {
        'PRETTY_NAME': '"FroodzOS %s %s (ARM64, firmware-free public build)"'
                       % (version, codename),
        'VERSION': '"%s (%s)"' % (version, codename),
        'VERSION_ID': '"%s"' % version,
        'VERSION_CODENAME': row['slug'],
        'BUILD_ID': build_id,
    }


def rewrite_text(text, version, build_id, catalog=None):
    """Rewrite identity fields in os-release text, preserving unrelated lines."""
    values = identity_values(version, build_id, catalog)
    seen = set()
    lines = []
    for line in text.splitlines():
        key = line.split('=', 1)[0] if '=' in line else None
        if key in values:
            if key not in seen:
                lines.append('%s=%s' % (key, values[key]))
                seen.add(key)
        else:
            lines.append(line)
    for key in IDENTITY_KEYS:
        if key not in seen:
            lines.append('%s=%s' % (key, values[key]))
    return '\n'.join(lines) + '\n'


def rewrite_file(path, version, build_id, catalog=None):
    """Rewrite an os-release file, following a symlink without replacing it."""
    path = Path(path)
    if path.is_symlink():
        # The builder runs this as root on a mounted root file system: an absolute link would reach the host's own file.
        if os.path.isabs(os.readlink(path)):
            raise CodenameError('os-release symlink is absolute: %s' % path)
        try:
            target = path.resolve(strict=True)
        except OSError as exc:
            raise CodenameError('os-release symlink is broken: %s' % path) from exc
    else:
        if not path.is_file():
            raise CodenameError('os-release file not found: %s' % path)
        target = path
    text = target.read_text(encoding='utf-8')
    target.write_bytes(rewrite_text(text, version, build_id, catalog).encode('utf-8'))
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True, help='product version, e.g. 0.2.0-alpha.1')
    parser.add_argument('--build-id', required=True)
    parser.add_argument('--catalog', default=None, help='release/codenames.json path')
    parser.add_argument('files', nargs='+', help='os-release files to rewrite (symlinks are kept)')
    args = parser.parse_args(argv)
    try:
        catalog = load_catalog(args.catalog)
        identity_values(args.version, args.build_id, catalog)
        for name in args.files:
            rewrite_file(name, args.version, args.build_id, catalog)
    except CodenameError as exc:
        parser.exit(2, 'release_identity: %s\n' % exc)
    for name in args.files:
        print('rewrote', name)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
