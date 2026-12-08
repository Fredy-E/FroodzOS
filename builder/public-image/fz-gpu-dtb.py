#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Make the first safe GPU bring-up device trees from a FroodzOS UKI.

    fz-gpu-dtb.py <source.efi> <outdir> [--variants gem,gpu]

The source UKI is never modified. `.dtbauto` is extracted to <outdir>/source.dtb and two
variants are written:

  gem  only /soc@0/interconnect@26400000 (gem_noc) changes status disabled -> okay.
  gpu  gem_noc, gpu, gmu and tsens2 become okay; the four gpuss passive trips go from
       95000 to 85000; mdss stays disabled and no OPP, regulator or interconnect value
       is changed or removed.

Every value is written with fdtput, the result is decompiled again with dtc, and a
node-level diff against the original is printed and saved next to the variant. The tool
refuses to write a variant when the source is not the expected disabled shape or when
qcom,bcm-voters does not resolve to apps_bcm_voter.

CPU passive trips are deliberately not added: the tree has no cooling maps on the CPU
zones and the top/btm sensor pairs are not mapped to individual CPUs. fz-gpu-test stops
at 80000 mC instead.

Needs dtc and fdtput (package dtc).
"""
import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

GEM_NOC = '/soc@0/interconnect@26400000'
GPU = '/soc@0/gpu@3d00000'
GMU = '/soc@0/gmu@3d6a000'
TSENS2 = '/soc@0/thermal-sensor@c273000'
MDSS = '/soc@0/display-subsystem@ae00000'
GPUSS_TRIPS = tuple('/thermal-zones/gpuss-%d-thermal/trips/trip-point0' % index for index in range(4))
GPU_TRIP = 85000
GPU_TRIP_OLD = 95000
VARIANTS = ('gem', 'gpu')
GPU_UNTOUCHED_PROPS = ('interconnects', 'interconnect-names', 'operating-points-v2', 'qcom,gmu',
                       'nvmem-cells', 'nvmem-cell-names', 'reg', 'reg-names', 'iommus', '#cooling-cells')


class DtbError(Exception):
    pass


class Edit:
    def __init__(self, path, prop, kind, value):
        self.path = path
        self.prop = prop
        self.kind = kind
        self.value = value

    def dts_value(self):
        if self.kind == 'string':
            return '"%s"' % self.value
        if self.kind == 'u32':
            return '<0x%x>' % self.value
        raise DtbError('unsupported edit kind %r' % self.kind)

    def as_dict(self):
        return {'path': self.path, 'property': self.prop, 'kind': self.kind, 'value': self.value}


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def uki_sections(raw):
    if len(raw) < 64 or raw[:2] != b'MZ':
        raise DtbError('bad DOS/PE header')
    pe = struct.unpack_from('<I', raw, 0x3c)[0]
    if pe + 24 > len(raw) or raw[pe:pe + 4] != b'PE\0\0':
        raise DtbError('bad PE signature/bounds')
    machine, count = struct.unpack_from('<HH', raw, pe + 4)
    optional = struct.unpack_from('<H', raw, pe + 20)[0]
    if machine != 0xaa64 or not 1 <= count <= 64 or optional < 112 or pe + 24 + optional + 40 * count > len(raw):
        raise DtbError('bad AA64 PE section table')
    if struct.unpack_from('<H', raw, pe + 24)[0] != 0x20b:
        raise DtbError('not PE32+')
    result, metadata = {}, {}
    for index in range(count):
        off = pe + 24 + optional + 40 * index
        name = raw[off:off + 8].rstrip(b'\0').decode('ascii')
        size = struct.unpack_from('<I', raw, off + 8)[0]
        raw_size, pointer = struct.unpack_from('<II', raw, off + 16)
        flags = struct.unpack_from('<I', raw, off + 36)[0]
        if name in result or pointer + raw_size > len(raw) or (raw_size and size > raw_size):
            raise DtbError('duplicate/out-of-bounds PE section')
        result[name] = raw[pointer:pointer + size] if raw_size else b''
        metadata[name] = {'bytes': size, 'flags': flags}
    header = {'entrypoint': struct.unpack_from('<I', raw, pe + 24 + 16)[0],
              'image_base': struct.unpack_from('<Q', raw, pe + 24 + 24)[0],
              'subsystem': struct.unpack_from('<H', raw, pe + 24 + 68)[0]}
    return result, metadata, header


def extract_dtb(uki):
    sections, _, _ = uki_sections(uki)
    if '.dtbauto' not in sections:
        raise DtbError('the UKI has no .dtbauto section')
    return sections['.dtbauto']


def decompile(dtb):
    result = subprocess.run(['dtc', '-q', '-I', 'dtb', '-O', 'dts', str(dtb)],
                            capture_output=True, text=True)
    if result.returncode:
        raise DtbError('dtc failed: ' + result.stderr.strip()[-400:])
    return result.stdout


def parse(dts):
    nodes, stack, pending = {}, [], ''
    for raw in dts.splitlines():
        line = (pending + ' ' + raw.strip()).strip()
        pending = ''
        if '=' in line and not line.endswith(';') and not line.endswith('{'):
            pending = line
            continue
        match = re.match(r'^(?:[A-Za-z_][\w]*:\s*)*([\w,.+@/-]+)\s*\{$', line)
        if match:
            name = match.group(1)
            path = '/' if not stack else (('' if stack[-1] == '/' else stack[-1]) + '/' + name)
            stack.append(path)
            nodes.setdefault(path, {})
            continue
        if line == '};':
            if stack:
                stack.pop()
            continue
        if stack and line.endswith(';') and not line.startswith('/'):
            key, _, value = line[:-1].partition('=')
            nodes[stack[-1]][key.strip()] = value.strip()
    return nodes


def cells(value):
    return [int(item, 0) for item in re.findall(r'0x[0-9a-fA-F]+|\b\d+\b', value or '')]


def strings(value):
    return re.findall(r'"([^"]*)"', value or '')


def status(nodes, path):
    values = strings(nodes.get(path, {}).get('status', ''))
    return values[0] if values else None


def apps_voter_path(nodes):
    symbols = nodes.get('/__symbols__', {})
    path = strings(symbols.get('apps_bcm_voter', ''))
    if path:
        return path[0]
    hits = [node for node, props in nodes.items() if 'qcom,bcm-voter' in props.get('compatible', '')]
    if len(hits) == 1:
        return hits[0]
    raise DtbError('cannot identify apps_bcm_voter')


def validate_source(nodes, variant):
    if variant not in VARIANTS:
        raise DtbError('unknown variant %r' % variant)
    required = [GEM_NOC, GPU, GMU, TSENS2, MDSS]
    missing = [path for path in required if path not in nodes]
    if missing:
        raise DtbError('source DTB lacks: ' + ', '.join(missing))
    if status(nodes, GEM_NOC) != 'disabled':
        raise DtbError('gem_noc is not disabled in the source DTB')
    if status(nodes, MDSS) != 'disabled':
        raise DtbError('mdss is not disabled in the source DTB; refusing a display-takeover test')
    voter = apps_voter_path(nodes)
    voter_cells = cells(nodes[GEM_NOC].get('qcom,bcm-voters', ''))
    voter_phandle = cells(nodes.get(voter, {}).get('phandle', ''))
    if not voter_cells or voter_cells != voter_phandle:
        raise DtbError('gem_noc qcom,bcm-voters %r does not resolve to apps_bcm_voter %s' %
                       (voter_cells, voter))
    if variant == 'gem':
        for path in (GPU, GMU, TSENS2):
            if status(nodes, path) != 'disabled':
                raise DtbError('%s is not disabled; the gem test would not be gem-only' % path)
        return
    for path in (GPU, GMU, TSENS2):
        if status(nodes, path) != 'disabled':
            raise DtbError('%s is not disabled in the source DTB' % path)
    for trip in GPUSS_TRIPS:
        if trip not in nodes:
            raise DtbError('source DTB lacks %s' % trip)
        if cells(nodes[trip].get('temperature', '')) != [GPU_TRIP_OLD]:
            raise DtbError('%s is not at %d mC' % (trip, GPU_TRIP_OLD))
        if strings(nodes[trip].get('type', '')) != ['passive']:
            raise DtbError('%s is not a passive trip' % trip)


def plan_variant(nodes, variant):
    validate_source(nodes, variant)
    edits = [Edit(GEM_NOC, 'status', 'string', 'okay')]
    if variant == 'gpu':
        for path in (GPU, GMU, TSENS2):
            edits.append(Edit(path, 'status', 'string', 'okay'))
        for trip in GPUSS_TRIPS:
            edits.append(Edit(trip, 'temperature', 'u32', GPU_TRIP))
    return edits


def apply_edits(dtb, edits):
    for edit in edits:
        if edit.kind == 'string':
            command = ['fdtput', '-t', 's', str(dtb), edit.path, edit.prop, str(edit.value)]
        elif edit.kind == 'u32':
            command = ['fdtput', '-t', 'x', str(dtb), edit.path, edit.prop, '0x%x' % edit.value]
        else:
            raise DtbError('unsupported edit kind %r' % edit.kind)
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise DtbError('fdtput failed for %s %s: %s' % (edit.path, edit.prop, result.stderr.strip()))


def node_diff(before, after):
    rows = []
    for path in sorted(set(before) | set(after)):
        if path not in before:
            rows.append({'path': path, 'change': 'node-added'})
            continue
        if path not in after:
            rows.append({'path': path, 'change': 'node-removed'})
            continue
        old, new = before[path], after[path]
        for prop in sorted(set(old) | set(new)):
            if old.get(prop) != new.get(prop):
                rows.append({'path': path, 'change': 'property', 'property': prop,
                             'old': old.get(prop), 'new': new.get(prop)})
    return rows


def verify_variant(before, after, edits):
    expected = {}
    for edit in edits:
        expected.setdefault(edit.path, {})[edit.prop] = edit.dts_value()
    rows = node_diff(before, after)
    changed = {}
    for row in rows:
        if row['change'] != 'property':
            raise DtbError('verification found an added or removed node: %s' % row['path'])
        changed.setdefault(row['path'], set()).add(row['property'])
    if set(changed) != set(expected):
        raise DtbError('verification changed nodes %s, expected %s' % (sorted(changed), sorted(expected)))
    for path, props in expected.items():
        if changed[path] != set(props):
            raise DtbError('verification changed %s on %s, expected %s' % (sorted(changed[path]), path, sorted(props)))
        for prop, value in props.items():
            if after[path].get(prop) != value:
                raise DtbError('verification sees %s = %r on %s, expected %r' %
                               (prop, after[path].get(prop), path, value))
    if before.get(MDSS) != after.get(MDSS):
        raise DtbError('mdss changed')
    if status(after, MDSS) != 'disabled':
        raise DtbError('mdss is not disabled after the edit')
    if before.get(GPU) != after.get(GPU) and not all(
            before[GPU].get(prop) == after[GPU].get(prop) for prop in GPU_UNTOUCHED_PROPS):
        raise DtbError('a GPU transfer property changed')
    for path, props in before.items():
        if path.startswith(GPU + '/opp-table/') or path.startswith(GMU + '/opp-table/'):
            if after.get(path) != props:
                raise DtbError('an OPP value changed at %s' % path)
    if any(prop in after.get(GPU, {}) and after[GPU].get(prop) != value
           for prop, value in before.get(GPU, {}).items() if prop not in ('status',)):
        raise DtbError('a GPU property other than status changed')
    return rows


def diff_text(rows):
    lines = []
    for row in rows:
        if row['change'] == 'node-added':
            lines.append('node added: ' + row['path'])
        elif row['change'] == 'node-removed':
            lines.append('node removed: ' + row['path'])
        else:
            lines.append('%s' % row['path'])
            lines.append('  %s: %s -> %s' % (row['property'], row['old'], row['new']))
    nodes = len({row['path'] for row in rows})
    added = sum(1 for row in rows if row['change'] == 'node-added')
    removed = sum(1 for row in rows if row['change'] == 'node-removed')
    props = sum(1 for row in rows if row['change'] == 'property')
    lines.append('summary: %d changed node(s), %d added, %d removed, %d property change(s)' %
                 (nodes - added - removed, added, removed, props))
    return '\n'.join(lines)


def build_variant(source_nodes, variant, outdir):
    plan = plan_variant(source_nodes, variant)
    target = outdir / (variant + '.dtb')
    try:
        shutil.copyfile(outdir / 'source.dtb', target)
        apply_edits(target, plan)
        after = parse(decompile(target))
        rows = verify_variant(source_nodes, after, plan)
    except BaseException:
        target.unlink(missing_ok=True)  # never leave a device tree that did not pass
        raise
    text = 'node diff (source -> %s):\n%s\n' % (variant, diff_text(rows))
    (outdir / (variant + '.diff.txt')).write_text(text, encoding='utf-8', newline='\n')
    data = target.read_bytes()
    report = {'variant': variant, 'path': str(target), 'bytes': len(data), 'sha256': sha256(data),
              'edits': [edit.as_dict() for edit in plan],
              'changed_nodes': sorted({row['path'] for row in rows}),
              'diff': rows}
    (outdir / (variant + '.json')).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8', newline='\n')
    print(text, end='')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build gem/gpu device-tree variants from a FroodzOS UKI.')
    parser.add_argument('uki', type=Path)
    parser.add_argument('outdir', type=Path)
    parser.add_argument('--variants', default='gem,gpu')
    args = parser.parse_args(argv)
    variants = [item.strip() for item in args.variants.split(',') if item.strip()]
    for variant in variants:
        if variant not in VARIANTS:
            parser.error('unknown variant %r' % variant)
    if not args.uki.is_file():
        parser.error('%s is not a file' % args.uki)
    if shutil.which('dtc') is None or shutil.which('fdtput') is None:
        parser.error('dtc and fdtput are required')
    try:
        return write_variants(args, variants)
    except DtbError as error:
        print('fz-gpu-dtb: %s' % error, file=sys.stderr)
        return 1


def write_variants(args, variants):
    args.outdir.mkdir(parents=True, exist_ok=True)
    raw = args.uki.read_bytes()
    dtb = extract_dtb(raw)
    (args.outdir / 'source.dtb').write_bytes(dtb)
    (args.outdir / 'source.dts').write_text(decompile(args.outdir / 'source.dtb'), encoding='utf-8', newline='\n')
    source_nodes = parse((args.outdir / 'source.dts').read_text(encoding='utf-8'))
    print('source UKI %s sha256 %s' % (args.uki, sha256(raw)[:16]))
    print('source .dtbauto %d bytes sha256 %s' % (len(dtb), sha256(dtb)[:16]))
    reports = [build_variant(source_nodes, variant, args.outdir) for variant in variants]
    print(json.dumps([{'variant': item['variant'], 'sha256': item['sha256'], 'bytes': item['bytes']}
                      for item in reports], indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
