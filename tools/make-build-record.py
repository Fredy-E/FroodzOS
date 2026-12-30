#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Write an unsigned in-toto statement with a SLSA provenance v1 style predicate.

Values come from --record (the record.txt written by build-candidate.sh) or
from command line arguments.  A missing required input is an error.  No SLSA
level is claimed and the record is unsigned; signing is a later owner choice.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HEX64 = re.compile(r'[0-9a-f]{64}')
COMMIT = re.compile(r'[0-9a-f]{40}')
NOTE = 'No SLSA level is claimed. This record is unsigned; signing is a later owner decision.'


class RecordError(ValueError):
    pass


def sha256_file(path):
    digest = hashlib.sha256()
    try:
        with open(path, 'rb') as stream:
            for block in iter(lambda: stream.read(1 << 20), b''):
                digest.update(block)
    except OSError as exc:
        raise RecordError('cannot read %s: %s' % (path, exc.strerror)) from None
    return digest.hexdigest()


def check_hex(value, pattern, what):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise RecordError('bad %s digest: %r' % (what, value))
    return value


def parse_record(path):
    try:
        text = Path(path).read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        raise RecordError('cannot read record: %s' % exc) from None
    data = {'source_commit': None, 'build_id': None, 'inputs': {}, 'outputs': {}}

    def put(target, label, digest, origin):
        label = label.strip()
        if not label:
            raise RecordError('empty label in record (%s)' % origin)
        check_hex(digest, HEX64, label)
        target[label] = digest

    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        match = re.match(r'^source commit ([0-9a-f]{40})(?:\s|$)', line)
        if match:
            data['source_commit'] = match.group(1)
            continue
        match = re.match(r'^candidate \S+ version \S+ build (\S+)', line)
        if match:
            data['build_id'] = match.group(1)
            continue
        match = re.match(r'^pins:\s*(.*)$', line)
        if match:
            for part in re.split(r';\s*', match.group(1)):
                found = re.match(r'^(.*?)\s+([0-9a-f]{64})(?:\s|$)', part.strip())
                if not found:
                    continue
                words = found.group(1).lower()
                if 'root' in words:
                    label = 'pinned-root'
                elif 'uki' in words:
                    label = 'boot-image-main' if 'main' in words else 'boot-image-tp' if 'tp' in words else 'boot-image'
                elif 'kernel' in words:
                    label = 'kernel-image'
                else:
                    label = re.sub(r'[^a-z0-9._-]+', '-', words).strip('-') or 'pin'
                put(data['inputs'], label, found.group(2), 'pins line %d' % number)
            continue
        match = re.match(r'^default newer kernel .*?next\.env ([0-9a-f]{64})', line)
        if match:
            put(data['inputs'], 'next-env', match.group(1), 'line %d' % number)
            continue
        match = re.match(r'^root \S+ sha256 ([0-9a-f]{64})(?:\s|$)', line)
        if match:
            put(data['outputs'], 'root-sfs', match.group(1), 'line %d' % number)
            continue
        match = re.match(r'^boot image (\S+) \S+ sha256 ([0-9a-f]{64})(?:\s|$)', line)
        if match:
            put(data['outputs'], 'boot-image-' + match.group(1), match.group(2), 'line %d' % number)
            continue
        match = re.match(r'^menu \S+ sha256 ([0-9a-f]{64})(?:\s|$)', line)
        if match:
            put(data['outputs'], 'menu', match.group(1), 'line %d' % number)
            continue
        match = re.match(r'^image \S+ sha256 ([0-9a-f]{64})(?:\s|$)', line)
        if match:
            put(data['outputs'], 'image', match.group(1), 'line %d' % number)
            continue
        match = re.match(r'^(input|output) (\S+) sha256 ([0-9a-f]{64})(?:\s|$)', line)
        if match:
            target = data['inputs'] if match.group(1) == 'input' else data['outputs']
            put(target, match.group(2), match.group(3), 'line %d' % number)
    return data


def parse_pair(spec, what):
    if '=' not in spec:
        raise RecordError('%s must be LABEL=VALUE: %s' % (what, spec))
    label, value = spec.split('=', 1)
    if not label:
        raise RecordError('empty label in %s' % what)
    return label, value


def resolve(record_path, args):
    if record_path:
        data = parse_record(record_path)
    else:
        data = {'source_commit': None, 'build_id': None, 'inputs': {}, 'outputs': {}}
    if args.source_commit:
        data['source_commit'] = args.source_commit
    if args.build_id:
        data['build_id'] = args.build_id
    if data['source_commit'] is None:
        raise RecordError('missing source commit')
    check_hex(data['source_commit'], COMMIT, 'source commit')
    if not data['build_id'] or '\n' in data['build_id'] or '\r' in data['build_id']:
        raise RecordError('missing or invalid build ID')
    for spec in args.input:
        label, digest = parse_pair(spec, '--input')
        data['inputs'][label] = check_hex(digest, HEX64, label)
    for spec in args.input_file:
        label, path = parse_pair(spec, '--input-file')
        data['inputs'][label] = sha256_file(path)
    if args.package_file:
        data['inputs']['package-files'] = sha256_file(args.package_file)
    if args.package_sha256:
        data['inputs']['package-files'] = check_hex(args.package_sha256, HEX64, 'package-files')
    for spec in args.output:
        label, digest = parse_pair(spec, '--output')
        data['outputs'][label] = check_hex(digest, HEX64, label)
    for spec in args.output_file:
        label, path = parse_pair(spec, '--output-file')
        data['outputs'][label] = sha256_file(path)

    def has(kind, word):
        return any(word in label.lower() for label in data[kind])

    if not has('inputs', 'root'):
        raise RecordError('missing input: pinned root')
    if not has('inputs', 'package'):
        raise RecordError('missing input: package files')
    if not has('inputs', 'kernel'):
        raise RecordError('missing input: kernel')
    if not data['outputs']:
        raise RecordError('missing output: at least one output hash is required')
    return data


def build_statement(data):
    inputs = [{
        'uri': 'froodzos-input:' + label,
        'name': label,
        'digest': {'sha256': digest},
    } for label, digest in sorted(data['inputs'].items())]
    inputs.append({
        'uri': 'git+commit:' + data['source_commit'],
        'name': 'source-commit',
        'annotations': {'gitCommit': data['source_commit']},
    })
    subjects = [{'name': label, 'digest': {'sha256': digest}}
                for label, digest in sorted(data['outputs'].items())]
    return {
        '_type': 'https://in-toto.io/Statement/v1',
        'subject': subjects,
        'predicateType': 'https://slsa.dev/provenance/v1',
        'predicate': {
            'buildDefinition': {
                'buildType': 'https://froodzos.invalid/build-types/candidate/v1',
                'externalParameters': {
                    'source_commit': data['source_commit'],
                    'build_id': data['build_id'],
                },
                'internalParameters': {'note': NOTE},
                'resolvedDependencies': inputs,
            },
            'runDetails': {
                'builder': {'id': 'https://froodzos.invalid/builder/candidate'},
                'metadata': {'build_id': data['build_id'], 'note': NOTE},
            },
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--record', help='candidate record.txt from build-candidate.sh')
    parser.add_argument('--source-commit', '--commit', dest='source_commit')
    parser.add_argument('--build-id')
    parser.add_argument('--input', action='append', default=[], metavar='LABEL=SHA256')
    parser.add_argument('--input-file', action='append', default=[], metavar='LABEL=PATH')
    parser.add_argument('--output', action='append', default=[], metavar='LABEL=SHA256')
    parser.add_argument('--output-file', action='append', default=[], metavar='LABEL=PATH')
    parser.add_argument('--package-file', help='package list file to hash as input package-files')
    parser.add_argument('--package-sha256', help='SHA-256 of the package files input')
    parser.add_argument('--out', help='output JSON file (default stdout)')
    args = parser.parse_args(argv)
    try:
        data = resolve(args.record, args)
        statement = build_statement(data)
        text = json.dumps(statement, indent=2, sort_keys=True, ensure_ascii=True) + '\n'
        if args.out:
            Path(args.out).write_bytes(text.encode('utf-8'))
        else:
            sys.stdout.write(text)
    except (RecordError, OSError, UnicodeError) as exc:
        print('make-build-record: ' + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
