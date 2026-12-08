#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-dtb-fixup: drops the interconnect votes of an ADSP whose NoC provider is disabled, and leaves a healthy one alone."""
import contextlib, importlib.util, io, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('fzfix', ROOT / 'builder/public-image/fz-dtb-fixup.py')
fz = importlib.util.module_from_spec(spec); spec.loader.exec_module(fz)

PORT = 'pcie@0 { device_type = "pci"; wake-gpios = <0x40 0 1>; perst-gpios = <0x40 1 1>; };'
ROUTES = 'audio-routing = "SpkrLeft IN", "WSA WSA_SPK1 OUT", "VA DMIC0", "VA MIC BIAS1", "VA DMIC1", "VA MIC BIAS1";'

DTS = """/dts-v1/;
/ { #address-cells = <2>; #size-cells = <2>;
  soc@0 { #address-cells = <2>; #size-cells = <2>;
    noc_bad: interconnect@1 { #interconnect-cells = <2>; status = "disabled"; phandle = <0x10>; };
    noc_ok: interconnect@2 { #interconnect-cells = <2>; phandle = <0x11>; };
    remoteproc@10 { compatible = "qcom,x1e80100-adsp-pas"; interconnects = <0x10 0 7 0x37 1 7>; interconnect-names = "x"; };
    remoteproc@20 { compatible = "qcom,x1e80100-cdsp-pas"; interconnects = <0x11 0 7 0x37 1 7>; };
    phy_hs: phy@40 { #phy-cells = <0>; phandle = <0x20>; };
    phy_ss: phy@50 { #phy-cells = <1>; status = "disabled"; phandle = <0x21>; };
    usb@60 { compatible = "qcom,x1e80100-dwc3", "qcom,snps-dwc3"; phys = <0x20 0x21 0>; phy-names = "usb2-phy", "usb3-phy"; status = "okay"; };
    i2c@30 { compatible = "qcom,geni-i2c"; interconnects = <0x11 0 7 0x10 1 7>; interconnect-names = "qup-core", "qup-config"; status = "okay"; };
    spi@30 { compatible = "qcom,geni-spi"; interconnects = <0x10 1 7>; status = "disabled"; };
    pcie@1bf8000 { compatible = "qcom,pcie-x1e80100"; status = "disabled"; interconnects = <0x10 3 7 0x11 1 7>; interconnect-names = "pcie-mem", "cpu-pcie";
      wake-gpios = <0x40 0 1>; perst-gpios = <0x40 1 1>;
      @PORT@
    };
    phy@1bfc000 { compatible = "qcom,x1p42100-qmp-gen4x4-pcie-phy"; status = "disabled"; };
    dp0: displayport-controller@70 { compatible = "qcom,x1e80100-dp"; phandle = <0x30>; };
    wcd: codec@80 { compatible = "qcom,wcd9385-codec"; phandle = <0x31>; };
    soundwire@90 { #address-cells = <2>; #size-cells = <0>;
      speaker@0,0 { compatible = "sdw20217020400"; reg = <0 0>; reset-gpios = <0x41 12 1>; };
      speaker@0,1 { compatible = "sdw20217020400"; reg = <0 1>; reset-gpios = <0x41 12 1>; };
    };
  };
  sound {
    compatible = "qcom,x1e80100-sndcard";
    @ROUTES@
    displayport-0-dai-link { link-name = "DisplayPort0 Playback"; cpu { sound-dai = <0x32 0>; }; codec { sound-dai = <0x30 0>; }; };
    wcd-playback-dai-link { link-name = "WCD Playback"; cpu { sound-dai = <0x32 1>; }; codec { sound-dai = <0x31 0>; }; };
  };
};
""".replace('@PORT@', PORT).replace('@ROUTES@', ROUTES)


@unittest.skipUnless(shutil.which('dtc') and shutil.which('fdtput'), 'dtc/fdtput not installed')
class Fixup(unittest.TestCase):
    def build(self, dts=DTS):
        d = Path(tempfile.mkdtemp()); (d / 'a.dts').write_text(dts)
        subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', str(d / 'a.dtb'), str(d / 'a.dts')], check=True, capture_output=True)
        return d

    def run_fix(self, *extra, dts=DTS):
        d = self.build(dts)
        self.assertEqual(fz.main([str(d / 'a.dtb'), str(d / 'b.dtb'), *extra]), 0)
        return subprocess.run(['dtc', '-I', 'dtb', '-O', 'dts', str(d / 'b.dtb')], capture_output=True, text=True).stdout

    def test_adsp_with_disabled_provider_loses_the_vote(self):
        out = self.run_fix()
        self.assertNotIn('interconnect-names = "x"', out)        # the adsp's names are gone (the disabled pcie node keeps its own)
        self.assertEqual(out.count('interconnects ='), 3)       # the cdsp (healthy provider), the disabled spi and the disabled pcie keep theirs
        self.assertNotIn('qup-config', out)                      # the i2c engine routed through the disabled provider lost its votes

    def test_usb_controller_with_disabled_ss_phy_becomes_usb2(self):
        out = self.run_fix()
        self.assertIn('maximum-speed = "high-speed"', out)
        self.assertIn('phy-names = "usb2-phy";', out)
        self.assertNotIn('usb3-phy', out)

    def test_sound_nodp_is_opt_in_and_removes_only_the_displayport_link(self):
        self.assertIn('displayport-0-dai-link', self.run_fix())
        out = self.run_fix('--sound-nodp')
        self.assertNotIn('displayport-0-dai-link', out)
        self.assertIn('wcd-playback-dai-link', out)

    def test_wsa_right_gpio13_is_opt_in_and_moves_only_the_right_amp(self):
        self.assertEqual(self.run_fix().count('reset-gpios = <0x41 0x0c 0x01>'), 2)
        out = self.run_fix('--wsa-right-gpio13')
        self.assertEqual(out.count('reset-gpios = <0x41 0x0c 0x01>'), 1)     # the left amp stays on gpio12
        self.assertEqual(out.count('reset-gpios = <0x41 0x0d 0x01>'), 1)     # the right amp (speaker@0,1) moved to gpio13

    MIC_BASE = ['SpkrLeft IN', 'WSA WSA_SPK1 OUT', 'VA DMIC0', 'VA MIC BIAS1', 'VA DMIC1', 'VA MIC BIAS1']

    def test_mic_vdd_micb_is_opt_in_and_appends_the_two_routes_in_order(self):
        self.assertEqual(fz.strings(fz.parse(self.run_fix())['/sound']['audio-routing']), self.MIC_BASE)
        out = fz.parse(self.run_fix('--mic-vdd-micb'))
        self.assertEqual(fz.strings(out['/sound']['audio-routing']),
                         self.MIC_BASE + ['VA DMIC0', 'vdd-micb', 'VA DMIC1', 'vdd-micb'])

    def test_mic_vdd_micb_is_idempotent(self):
        d = self.build()
        self.assertEqual(fz.main([str(d / 'a.dtb'), str(d / 'b.dtb'), '--mic-vdd-micb']), 0)
        self.assertEqual(fz.main([str(d / 'b.dtb'), str(d / 'c.dtb'), '--mic-vdd-micb']), 0)
        self.assertEqual((d / 'b.dtb').read_bytes(), (d / 'c.dtb').read_bytes())

    def test_mic_vdd_micb_dry_run_prints_the_line_and_changes_nothing(self):
        d = self.build()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(fz.main([str(d / 'a.dtb'), str(d / 'b.dtb'), '--mic-vdd-micb', '--dry-run']), 0)
        self.assertIn('fz-dtb-fixup: would add "VA DMIC0", "vdd-micb" and "VA DMIC1", "vdd-micb" to the audio routing of /sound', buf.getvalue())
        self.assertFalse((d / 'b.dtb').exists())

    def test_mic_vdd_micb_refuses_when_no_sound_node_carries_the_va_routes(self):
        d = self.build(DTS.replace(ROUTES, ''))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(fz.main([str(d / 'a.dtb'), str(d / 'b.dtb'), '--mic-vdd-micb']), 1)
        self.assertIn('fz-dtb-fixup: refused: no sound node with an audio-routing list that carries the VA DMIC routes', buf.getvalue())
        self.assertFalse((d / 'b.dtb').exists())

    def test_mic_vdd_micb_refuses_a_conflicting_vdd_micb_route(self):
        d = self.build(DTS.replace('"VA DMIC0", "VA MIC BIAS1"', '"VA DMIC0", "vdd-micb"'))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(fz.main([str(d / 'a.dtb'), str(d / 'b.dtb'), '--mic-vdd-micb']), 1)
        self.assertIn('fz-dtb-fixup: refused: the audio-routing list of /sound already routes another source to vdd-micb: VA DMIC0 -> vdd-micb', buf.getvalue())
        self.assertFalse((d / 'b.dtb').exists())

    def test_enable_nvme_is_opt_in_and_drops_the_orphaned_pcie_votes(self):
        base = self.run_fix()
        self.assertEqual(base.count('status = "disabled"'), 5)     # noc_bad, spi, phy_ss, pcie and its phy
        out = self.run_fix('--enable-nvme')
        self.assertEqual(out.count('status = "disabled"'), 3)      # the controller and its phy are now enabled
        self.assertIn('pcie-phy', out)
        self.assertEqual(out.count('interconnects ='), 2)          # the pcie controller lost its votes (provider is disabled); cdsp and spi keep theirs
        self.assertNotIn('pcie-mem', out)

    def test_nvme_gpio_dedupe_deletes_only_the_duplicated_controller_gpios(self):
        out = fz.parse(self.run_fix('--enable-nvme'))
        ctl, port = '/soc@0/pcie@1bf8000', '/soc@0/pcie@1bf8000/pcie@0'
        self.assertNotIn('wake-gpios', out[ctl])
        self.assertNotIn('perst-gpios', out[ctl])
        self.assertIn('wake-gpios', out[port])
        self.assertIn('perst-gpios', out[port])

    def test_nvme_gpio_dedupe_keeps_a_gpio_the_child_does_not_have(self):
        dts = DTS.replace(PORT, 'pcie@0 { device_type = "pci"; };')
        ctl = fz.parse(self.run_fix('--enable-nvme', dts=dts))['/soc@0/pcie@1bf8000']
        self.assertIn('wake-gpios', ctl)
        self.assertIn('perst-gpios', ctl)

    def test_nvme_gpio_dedupe_is_opt_in(self):
        ctl = fz.parse(self.run_fix())['/soc@0/pcie@1bf8000']
        self.assertIn('wake-gpios', ctl)
        self.assertIn('perst-gpios', ctl)

    def test_plan_nvme_gpio_dedupe_lists_only_properties_repeated_on_a_pcie_child(self):
        nodes = fz.parse(fz.decompile(self.build() / 'a.dtb'))
        self.assertEqual(fz.plan_nvme_gpio_dedupe(nodes), [('/soc@0/pcie@1bf8000', ['perst-gpios', 'wake-gpios'])])
        only = fz.parse(fz.decompile(self.build(DTS.replace(PORT, 'pcie@0 { device_type = "pci"; };')) / 'a.dtb'))
        self.assertEqual(fz.plan_nvme_gpio_dedupe(only), [])

    def test_nvme_gpio_dedupe_dry_run_prints_the_lines_and_changes_nothing(self):
        d = self.build()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(fz.main([str(d / 'a.dtb'), str(d / 'b.dtb'), '--enable-nvme', '--dry-run']), 0)
        out = buf.getvalue()
        self.assertIn('fz-dtb-fixup: would delete wake-gpios of /soc@0/pcie@1bf8000 (duplicated on its root port child)', out)
        self.assertIn('fz-dtb-fixup: would delete perst-gpios of /soc@0/pcie@1bf8000 (duplicated on its root port child)', out)
        self.assertFalse((d / 'b.dtb').exists())

    REAL_PORT = 'pcie@0 { device_type = "pci"; reset-gpios = <0x40 1 1>; wake-gpios = <0x40 0 1>; };'     # the shipped shape: perst-gpios on the controller, reset-gpios on the port

    def test_default_dedupe_leaves_perst_when_the_port_names_it_reset(self):
        dts = DTS.replace(PORT, self.REAL_PORT)
        ctl = fz.parse(self.run_fix('--enable-nvme', dts=dts))['/soc@0/pcie@1bf8000']
        self.assertNotIn('wake-gpios', ctl)
        self.assertIn('perst-gpios', ctl)

    def test_dedupe_pins_also_removes_the_perst_that_the_port_calls_reset(self):
        dts = DTS.replace(PORT, self.REAL_PORT)
        out = fz.parse(self.run_fix('--enable-nvme', '--nvme-dedupe-pins', dts=dts))
        self.assertNotIn('wake-gpios', out['/soc@0/pcie@1bf8000'])
        self.assertNotIn('perst-gpios', out['/soc@0/pcie@1bf8000'])
        self.assertIn('reset-gpios', out['/soc@0/pcie@1bf8000/pcie@0'])
        self.assertIn('wake-gpios', out['/soc@0/pcie@1bf8000/pcie@0'])

    def test_dedupe_pins_keeps_a_controller_gpio_with_a_different_pin(self):
        dts = DTS.replace(PORT, 'pcie@0 { device_type = "pci"; reset-gpios = <0x40 9 1>; };')
        ctl = fz.parse(self.run_fix('--enable-nvme', '--nvme-dedupe-pins', dts=dts))['/soc@0/pcie@1bf8000']
        self.assertIn('perst-gpios', ctl)
        self.assertIn('wake-gpios', ctl)

    def test_dedupe_pins_needs_enable_nvme(self):
        dts = DTS.replace(PORT, self.REAL_PORT)
        ctl = fz.parse(self.run_fix('--nvme-dedupe-pins', dts=dts))['/soc@0/pcie@1bf8000']
        self.assertIn('perst-gpios', ctl)
        self.assertIn('wake-gpios', ctl)

    def test_dry_run_changes_nothing(self):
        d = Path(tempfile.mkdtemp()); (d / 'a.dts').write_text(DTS)
        subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb', '-o', str(d / 'a.dtb'), str(d / 'a.dts')], check=True, capture_output=True)
        self.assertEqual(fz.main([str(d / 'a.dtb'), str(d / 'b.dtb'), '--dry-run']), 0)
        self.assertFalse((d / 'b.dtb').exists())

    def test_plan_ignores_healthy_provider(self):
        nodes = fz.parse(DTS.replace('0x10 0 7', '0x11 0 7'))
        self.assertEqual(fz.plan(nodes), [])


if __name__ == '__main__':
    unittest.main()
