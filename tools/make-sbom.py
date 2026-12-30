#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write a deterministic SPDX 2.3 JSON contents list (SBOM) from an unpacked root.

Reads var/lib/pacman/local/*/desc and files, adds every file of the given
overlay folder that no package owns, and adds every boot image given with
--file.  No build path, user name or computer name goes into the document.
"""
import argparse
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_OVERLAY = REPO / 'builder' / 'public-image' / 'rootfs-overlay'
DEFAULT_CREATED = '1970-01-01T00:00:00Z'

# Conservative set of SPDX licence identifiers common in Arch packages.
SPDX_IDS = {
    '0BSD', 'AFL-2.1', 'AGPL-3.0-only', 'AGPL-3.0-or-later', 'Apache-1.1',
    'Apache-2.0', 'Artistic-1.0', 'Artistic-2.0', 'BSD-2-Clause',
    'BSD-2-Clause-Patent', 'BSD-3-Clause', 'BSD-3-Clause-Clear', 'BSD-4-Clause',
    'BSL-1.0', 'bzip2-1.0.6', 'CC0-1.0', 'CC-BY-3.0', 'CC-BY-4.0',
    'CC-BY-SA-3.0', 'CC-BY-SA-4.0', 'CDDL-1.0', 'CDDL-1.1', 'CPL-1.0',
    'curl', 'EPL-2.0', 'EUPL-1.2', 'FSFAP', 'GFDL-1.2-only',
    'GFDL-1.2-or-later', 'GFDL-1.3-only', 'GFDL-1.3-or-later', 'GPL-1.0-only',
    'GPL-1.0-or-later', 'GPL-2.0-only', 'GPL-2.0-or-later', 'GPL-3.0-only',
    'GPL-3.0-or-later', 'HPND', 'ICU', 'IJG', 'ISC', 'JSON', 'LGPL-2.0-only',
    'LGPL-2.0-or-later', 'LGPL-2.1-only', 'LGPL-2.1-or-later',
    'LGPL-3.0-only', 'LGPL-3.0-or-later', 'Libpng', 'libpng-2.0', 'libtiff',
    'MIT', 'MIT-0', 'MPL-1.1', 'MPL-2.0', 'NCSA', 'OFL-1.1', 'OpenSSL',
    'PostgreSQL', 'PSF-2.0', 'Python-2.0', 'Ruby', 'SGI-B-2.0', 'Sleepycat',
    'SSLeay', 'Unicode-3.0', 'Unicode-DFS-2016', 'Unlicense', 'Vim', 'WTFPL',
    'X11', 'Zlib', 'ZPL-2.1',
    'Beerware', 'BSD-2-Clause-Darwin', 'BSD-3-Clause-Attribution',
    'BSD-3-Clause-Modification', 'BSD-4-Clause-UC', 'FSFULLR', 'FTL',
    'HPND-sell-variant', 'MIT-open-group', 'NAIST-2003', 'NTP',
    'OFL-1.1-no-RFN', 'OLDAP-2.8', 'SISSL', 'SMLNJ', 'Unicode-TOU',
    'X11-distribute-modifications-variant',
}
EXCEPTIONS = {
    'Autoconf-exception-2.0', 'Bison-exception-2.2', 'Classpath-exception-2.0',
    'Font-exception-2.0', 'GCC-exception-3.1', 'Linux-syscall-note',
    'Libtool-exception', 'LLVM-exception',
}


class SbomError(ValueError):
    pass


def parse_sections(text):
    data = {}
    key = None
    for line in text.splitlines():
        match = re.fullmatch(r'%([A-Z0-9]+)%', line)
        if match:
            key = match.group(1)
            data[key] = []
        elif line == '':
            continue
        elif key is None:
            raise SbomError('text before the first section')
        else:
            data[key].append(line)
    return data


def _license_expr(expr):
    tokens = re.findall(r'\(|\)|[^\s()]+', expr)
    if not tokens:
        return None
    pos = 0

    def ident(text):
        if text.startswith('LicenseRef-') and re.fullmatch(r'LicenseRef-[A-Za-z0-9.-]+', text):
            return True
        return text in SPDX_IDS

    def term():
        nonlocal pos
        if pos >= len(tokens):
            return False
        if tokens[pos] == '(':
            pos += 1
            if not expression():
                return False
            if pos >= len(tokens) or tokens[pos] != ')':
                return False
            pos += 1
            return True
        if tokens[pos] in ('AND', 'OR', 'WITH', ')'):
            return False
        if not ident(tokens[pos]):
            return False
        pos += 1
        if pos < len(tokens) and tokens[pos] == 'WITH':
            pos += 1
            if pos >= len(tokens) or tokens[pos] not in EXCEPTIONS:
                return False
            pos += 1
        return True

    def expression():
        nonlocal pos
        if not term():
            return False
        while pos < len(tokens) and tokens[pos] in ('AND', 'OR'):
            pos += 1
            if not term():
                return False
        return True

    return expr if expression() and pos == len(tokens) else None


def declared_license(lines):
    raw = ' | '.join(lines)
    if not lines:
        return 'NOASSERTION', 'No licence text in the pacman database.'
    parts = []
    for line in lines:
        found = _license_expr(line)
        if found is None:
            return 'NOASSERTION', 'Declared licence text: ' + raw
        parts.append('(' + found + ')' if len(lines) > 1 else found)
    return ' AND '.join(parts), 'Declared licence text: ' + raw


def sha256_file(path):
    digest = hashlib.sha256()
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode):
            raise SbomError('not a regular file: ' + os.path.basename(str(path)))
        with open(path, 'rb') as stream:
            for block in iter(lambda: stream.read(1 << 20), b''):
                digest.update(block)
    except OSError as exc:
        raise SbomError('cannot read input file: ' + exc.strerror) from None
    return digest.hexdigest()


def sanitize(text):
    return re.sub(r'[^A-Za-z0-9.-]', '-', text) or 'x'


def read_packages(root):
    local = Path(root) / 'var' / 'lib' / 'pacman' / 'local'
    if not local.is_dir():
        raise SbomError('pacman local database folder is missing')
    packages, owned = [], set()
    entries = sorted(os.scandir(local), key=lambda item: item.name)
    for entry in entries:
        if not entry.is_dir(follow_symlinks=False):
            continue
        desc_path = Path(entry.path) / 'desc'
        files_path = Path(entry.path) / 'files'
        try:
            desc = parse_sections(desc_path.read_text(encoding='utf-8'))
            files = parse_sections(files_path.read_text(encoding='utf-8'))
        except (OSError, UnicodeError, SbomError) as exc:
            raise SbomError('unreadable package entry %s: %s' % (entry.name, exc)) from None
        name = (desc.get('NAME') or [''])[0]
        version = (desc.get('VERSION') or [''])[0]
        arch = (desc.get('ARCH') or [''])[0]
        url = (desc.get('URL') or [''])[0]
        if not name or not version or not arch:
            raise SbomError('package entry %s lacks NAME, VERSION or ARCH' % entry.name)
        lic, comment = declared_license(desc.get('LICENSE') or [])
        packages.append({
            'name': name, 'version': version, 'arch': arch, 'url': url,
            'license': lic, 'comment': comment,
        })
        for path in files.get('FILES') or []:
            owned.add(path.lstrip('/').rstrip('/'))
    packages.sort(key=lambda item: (item['name'], item['version'], item['arch']))
    return packages, owned


def add_files(args, packages, owned):
    files = []
    used = set()
    overlay = Path(args.overlay)
    if not overlay.is_dir():
        raise SbomError('overlay folder is missing')
    for base, dirs, names in os.walk(overlay, followlinks=False):
        dirs.sort()
        for name in sorted(names):
            path = Path(base) / name
            rel = path.relative_to(overlay).as_posix()
            if rel in owned:
                continue
            files.append({
                'name': './' + rel,
                'digest': sha256_file(path),
                'comment': 'FroodzOS rootfs-overlay file not owned by any package',
            })
            used.add(rel)
    for spec in args.file:
        if '=' in spec:
            label, raw = spec.split('=', 1)
        else:
            raw = spec
            label = ''
        name = os.path.basename(raw)
        if not name or name in used:
            raise SbomError('duplicate or empty --file name: ' + name)
        used.add(name)
        comment = 'Boot image given to make-sbom.py'
        if label:
            comment += ' (label %s)' % label
        files.append({
            'name': './' + name,
            'digest': sha256_file(raw),
            'comment': comment,
        })
    files.sort(key=lambda item: item['name'])
    return files


def build_document(packages, files, created):
    pkg_entries, file_entries, relationships = [], [], []
    pkg_ids, file_ids = set(), set()
    for index, pkg in enumerate(packages, 1):
        base = 'SPDXRef-Package-%s' % sanitize(pkg['name'])
        spdx_id = base
        suffix = 2
        while spdx_id in pkg_ids:
            spdx_id = '%s-%d' % (base, suffix)
            suffix += 1
        pkg_ids.add(spdx_id)
        pkg_entries.append({
            'SPDXID': spdx_id,
            'name': pkg['name'],
            'versionInfo': pkg['version'],
            'downloadLocation': 'NOASSERTION',
            'filesAnalyzed': False,
            'homepage': pkg['url'] or 'NOASSERTION',
            'supplier': 'NOASSERTION',
            'licenseConcluded': 'NOASSERTION',
            'licenseDeclared': pkg['license'],
            'licenseComments': pkg['comment'],
            'copyrightText': 'NOASSERTION',
            'comment': 'Package architecture: ' + pkg['arch'],
        })
        relationships.append({
            'spdxElementId': 'SPDXRef-DOCUMENT',
            'relationshipType': 'DESCRIBES',
            'relatedSpdxElement': spdx_id,
        })
    for index, item in enumerate(files, 1):
        spdx_id = 'SPDXRef-File-%d' % index
        while spdx_id in file_ids:
            index += 1
            spdx_id = 'SPDXRef-File-%d' % index
        file_ids.add(spdx_id)
        file_entries.append({
            'SPDXID': spdx_id,
            'fileName': item['name'],
            'checksums': [{'algorithm': 'SHA256', 'checksumValue': item['digest']}],
            'licenseConcluded': 'NOASSERTION',
            'copyrightText': 'NOASSERTION',
            'comment': item['comment'],
        })
        relationships.append({
            'spdxElementId': 'SPDXRef-DOCUMENT',
            'relationshipType': 'DESCRIBES',
            'relatedSpdxElement': spdx_id,
        })
    core = {'packages': pkg_entries, 'files': file_entries}
    digest = hashlib.sha256(json.dumps(core, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    refs = sorted({ref for pkg in packages for ref in re.findall(r'LicenseRef-[A-Za-z0-9.-]+', pkg['license'])})
    return {
        'hasExtractedLicensingInfos': [
            {'licenseId': ref, 'extractedText': 'Name used by the package; its text is in usr/share/licenses of the image.'}
            for ref in refs],
        'spdxVersion': 'SPDX-2.3',
        'dataLicense': 'CC0-1.0',
        'SPDXID': 'SPDXRef-DOCUMENT',
        'name': 'FroodzOS system root contents',
        'documentNamespace': 'https://froodzos.invalid/spdx/' + digest,
        'creationInfo': {'created': created, 'creators': ['Tool: froodzos-make-sbom']},
        'packages': pkg_entries,
        'files': file_entries,
        'relationships': relationships,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root_path', nargs='?', help='unpacked root folder')
    parser.add_argument('--root', dest='root_opt', help='unpacked root folder')
    parser.add_argument('--overlay', default=str(DEFAULT_OVERLAY), help='folder of files of ours')
    parser.add_argument('--file', action='append', default=[], metavar='[LABEL=]PATH',
                        help='boot image to record (repeatable)')
    parser.add_argument('--created', default=DEFAULT_CREATED, help='SPDX creation time')
    parser.add_argument('--out', help='output JSON file (default stdout)')
    args = parser.parse_args(argv)
    root = args.root_opt or args.root_path
    if not root:
        parser.error('an unpacked root folder is required')
    args.root = root
    try:
        packages, owned = read_packages(root)
        files = add_files(args, packages, owned)
        document = build_document(packages, files, args.created)
        text = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=True) + '\n'
        if args.out:
            Path(args.out).write_bytes(text.encode('utf-8'))
        else:
            sys.stdout.write(text)
    except (SbomError, OSError, UnicodeError) as exc:
        print('make-sbom: ' + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
