#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-gpu-dtb: gem is one status change, gpu is the reviewed five-node change, and nothing else moves."""
import copy
import importlib.util
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('fzgpu', ROOT / 'builder/public-image/fz-gpu-dtb.py')
gpu = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gpu)

GPUSS = '\n'.join("""
    gpuss-%d-thermal {
      trips {
        trip-point0 {
          temperature = <0x17318>;
          hysteresis = <0x3e8>;
          type = "passive";
          phandle = <0x%x>;
        };
      };
    };""" % (index, 0x1a7 + index) for index in range(4))

DTS = """/dts-v1/;
/ {
  __symbols__ {
    apps_bcm_voter = "/soc@0/rsc@17500000/bcm-voter";
  };
  soc@0 {
    rsc@17500000 {
      bcm-voter {
        compatible = "qcom,bcm-voter";
        phandle = <0x1b>;
      };
    };
    interconnect@26400000 {
      compatible = "qcom,x1e80100-gem-noc";
      qcom,bcm-voters = <0x1b>;
      #interconnect-cells = <0x02>;
      status = "disabled";
      phandle = <0x34>;
    };
    gpu@3d00000 {
      compatible = "qcom,adreno";
      status = "disabled";
      interconnects = <0x34 0x04 0x00 0x37 0x01 0x00>;
      interconnect-names = "gfx-mem";
      operating-points-v2 = <0xbe>;
      qcom,gmu = <0xbf>;
      phandle = <0x1a8>;
      opp-table {
        opp-1250000000 {
          opp-hz = <0x00 0x4a817c80>;
          opp-level = <0x1c0>;
          opp-peak-kBps = <0xfbc520>;
        };
      };
    };
    gmu@3d6a000 {
      status = "disabled";
      phandle = <0xbf>;
      opp-table { opp-550000000 { opp-hz = <0x00 0x20c85580>; opp-level = <0x80>; }; };
    };
    thermal-sensor@c273000 {
      status = "disabled";
      phandle = <0x1a6>;
    };
    display-subsystem@ae00000 {
      status = "disabled";
      phandle = <0xfb>;
    };
  };
  thermal-zones {
    @@GPUSS@@
  };
};
""".replace('@@GPUSS@@', GPUSS)


def apply_plan(nodes, edits):
    result = {path: dict(props) for path, props in nodes.items()}
    for edit in edits:
        result[edit.path][edit.prop] = edit.dts_value()
    return result


def fake_pe(sections):
    optional = 0xf0
    count = len(sections)
    pe = 0x40
    table = pe + 24 + optional
    data = table + 40 * count
    raw = bytearray(data + sum(len(value) for value in sections.values()))
    raw[0:2] = b'MZ'
    struct.pack_into('<I', raw, 0x3c, pe)
    raw[pe:pe + 4] = b'PE\0\0'
    struct.pack_into('<HH', raw, pe + 4, 0xaa64, count)
    struct.pack_into('<H', raw, pe + 20, optional)
    struct.pack_into('<H', raw, pe + 24, 0x20b)
    struct.pack_into('<I', raw, pe + 24 + 16, 0x1234)
    struct.pack_into('<Q', raw, pe + 24 + 24, 0x400000)
    struct.pack_into('<H', raw, pe + 24 + 68, 0xa)
    offset = data
    for index, (name, value) in enumerate(sections.items()):
        entry = table + 40 * index
        raw[entry:entry + 8] = name.encode().ljust(8, b'\0')
        struct.pack_into('<I', raw, entry + 8, len(value))
        struct.pack_into('<II', raw, entry + 16, len(value), offset)
        struct.pack_into('<I', raw, entry + 36, 0x40000040)
        raw[offset:offset + len(value)] = value
        offset += len(value)
    return bytes(raw)


class DtbPlan(unittest.TestCase):
    def setUp(self):
        self.nodes = gpu.parse(DTS)

    def test_gem_changes_only_gem_noc(self):
        edits = gpu.plan_variant(self.nodes, 'gem')
        self.assertEqual([(edit.path, edit.prop, edit.value) for edit in edits],
                         [(gpu.GEM_NOC, 'status', 'okay')])
        after = apply_plan(self.nodes, edits)
        rows = gpu.verify_variant(self.nodes, after, edits)
        self.assertEqual([row['path'] for row in rows], [gpu.GEM_NOC])

    def test_gpu_changes_four_statuses_and_four_trips(self):
        edits = gpu.plan_variant(self.nodes, 'gpu')
        self.assertEqual(len(edits), 8)
        self.assertEqual({edit.path for edit in edits},
                         {gpu.GEM_NOC, gpu.GPU, gpu.GMU, gpu.TSENS2, *gpu.GPUSS_TRIPS})
        after = apply_plan(self.nodes, edits)
        rows = gpu.verify_variant(self.nodes, after, edits)
        self.assertEqual(len({row['path'] for row in rows}), 8)
        self.assertEqual(after[gpu.MDSS]['status'], '"disabled"')
        self.assertEqual(after[gpu.GPU]['interconnects'], self.nodes[gpu.GPU]['interconnects'])
        self.assertEqual(after[gpu.GPU + '/opp-table/opp-1250000000'],
                         self.nodes[gpu.GPU + '/opp-table/opp-1250000000'])

    def test_verify_rejects_an_extra_property_change(self):
        edits = gpu.plan_variant(self.nodes, 'gem')
        after = apply_plan(self.nodes, edits)
        after[gpu.GPU]['status'] = '"okay"'
        with self.assertRaises(gpu.DtbError):
            gpu.verify_variant(self.nodes, after, edits)

    def test_verify_rejects_a_missing_edit(self):
        edits = gpu.plan_variant(self.nodes, 'gpu')
        after = apply_plan(self.nodes, edits)
        after[gpu.GPUSS_TRIPS[0]]['temperature'] = '<0x17318>'
        with self.assertRaises(gpu.DtbError):
            gpu.verify_variant(self.nodes, after, edits)

    def test_verify_rejects_mdss_enabled(self):
        edits = gpu.plan_variant(self.nodes, 'gem')
        after = apply_plan(self.nodes, edits)
        after[gpu.MDSS]['status'] = '"okay"'
        with self.assertRaises(gpu.DtbError):
            gpu.verify_variant(self.nodes, after, edits)

    def test_source_refuses_enabled_mdss(self):
        nodes = copy.deepcopy(self.nodes)
        nodes[gpu.MDSS]['status'] = '"okay"'
        with self.assertRaises(gpu.DtbError):
            gpu.plan_variant(nodes, 'gem')

    def test_source_refuses_a_wrong_voter(self):
        nodes = copy.deepcopy(self.nodes)
        nodes[gpu.GEM_NOC]['qcom,bcm-voters'] = '<0x99>'
        with self.assertRaises(gpu.DtbError):
            gpu.plan_variant(nodes, 'gem')

    def test_source_refuses_a_gem_test_when_gpu_is_already_enabled(self):
        nodes = copy.deepcopy(self.nodes)
        nodes[gpu.GPU]['status'] = '"okay"'
        with self.assertRaises(gpu.DtbError):
            gpu.plan_variant(nodes, 'gem')

    def test_node_diff_is_node_level(self):
        edits = gpu.plan_variant(self.nodes, 'gem')
        after = apply_plan(self.nodes, edits)
        rows = gpu.node_diff(self.nodes, after)
        self.assertEqual(rows, [{'path': gpu.GEM_NOC, 'change': 'property', 'property': 'status',
                                 'old': '"disabled"', 'new': '"okay"'}])


class FailedVerification(unittest.TestCase):
    def test_a_variant_that_fails_verification_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            outdir = Path(directory)
            (outdir / 'source.dtb').write_bytes(b'tree')
            with mock.patch.object(gpu, 'plan_variant', lambda nodes, variant: []), \
                    mock.patch.object(gpu, 'apply_edits', lambda target, plan: None), \
                    mock.patch.object(gpu, 'decompile', lambda path: ''), \
                    mock.patch.object(gpu, 'parse', lambda text: {}), \
                    mock.patch.object(gpu, 'verify_variant', side_effect=gpu.DtbError('no')):
                with self.assertRaises(gpu.DtbError):
                    gpu.build_variant({}, 'gem', outdir)
            self.assertFalse((outdir / 'gem.dtb').exists())


class UkiSections(unittest.TestCase):
    def test_extracts_dtbauto_and_keeps_other_sections(self):
        raw = fake_pe({'.text': b'code', '.dtbauto': b'dtb-bytes', '.cmdline': b'x y\n'})
        sections, metadata, header = gpu.uki_sections(raw)
        self.assertEqual(sections['.dtbauto'], b'dtb-bytes')
        self.assertEqual(sections['.cmdline'], b'x y\n')
        self.assertEqual(metadata['.dtbauto']['bytes'], 9)
        self.assertEqual(header['subsystem'], 0xa)
        self.assertEqual(gpu.extract_dtb(raw), b'dtb-bytes')

    def test_rejects_a_file_without_a_pe_signature(self):
        with self.assertRaises(gpu.DtbError):
            gpu.uki_sections(b'not a uki')


if __name__ == '__main__':
    unittest.main()
