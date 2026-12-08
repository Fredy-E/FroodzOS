#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""0.4 W3/W4 source checks: audio routes, Plasma touchpad defaults, brightness restore."""
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DTS = ROOT / "boards/lenovo-83n3/x126100-lenovo-ideapad-slim3.dts"
OVL = ROOT / "builder/public-image/rootfs-overlay"
PUBLIC = ROOT / "builder/public-image"
KCMINPUT = OVL / "etc/xdg/kcminputrc"
BACKLIGHT = OVL / "usr/local/sbin/fz-backlight-max"
BACKLIGHT_UNIT = OVL / "etc/systemd/system/fz-backlight-max.service"
UCM = OVL / "usr/share/alsa/ucm2/Qualcomm/x1e80100/Ideapad-3-HiFi.conf"


class BoardTree(unittest.TestCase):
    def test_audio_routing_keeps_every_existing_pair_and_adds_only_the_two_vdd_micb_routes(self):
        text = DTS.read_text(encoding="utf-8")
        match = re.search(r"audio-routing = (.*?);", text, re.S)
        self.assertIsNotNone(match)
        routes = match.group(1)
        expected = [
            '"SpkrLeft IN", "WSA WSA_SPK1 OUT"',
            '"SpkrRight IN", "WSA WSA_SPK2 OUT"',
            '"IN1_HPHL", "HPHL_OUT"',
            '"IN2_HPHR", "HPHR_OUT"',
            '"AMIC2", "MIC BIAS2"',
            '"VA DMIC0", "MIC BIAS3"',
            '"VA DMIC1", "MIC BIAS3"',
            '"VA DMIC0", "VA MIC BIAS1"',
            '"VA DMIC1", "VA MIC BIAS1"',
            '"VA DMIC0", "vdd-micb"',
            '"VA DMIC1", "vdd-micb"',
            '"TX SWR_INPUT1", "ADC2_OUTPUT"',
        ]
        for pair in expected:
            self.assertIn(pair, routes)
        self.assertEqual(text.count('"VA DMIC0", "vdd-micb"'), 1)
        self.assertEqual(text.count('"VA DMIC1", "vdd-micb"'), 1)

    def test_card_name_and_vdd_micb_supply_stay_as_shipped(self):
        text = DTS.read_text(encoding="utf-8")
        self.assertIn('model = "X1E80100-LENOVO-Ideapad-3";', text)
        self.assertNotIn("Thinkpad-T14s", text)
        self.assertIn("vdd-micb-supply = <&vreg_l1b_1p8>;", text)

    def test_touchpad_node_was_not_changed(self):
        text = DTS.read_text(encoding="utf-8")
        node = re.search(r"\n\ttouchpad@5d \{(.*?)\n\t\};", text, re.S)
        self.assertIsNotNone(node)
        self.assertIn('compatible = "hid-over-i2c";', node.group(1))
        self.assertIn("reg = <0x5d>;", node.group(1))


class PlasmaDefaults(unittest.TestCase):
    def test_kcminputrc_uses_kwins_default_touchpad_group_and_keys(self):
        text = KCMINPUT.read_text(encoding="utf-8")
        self.assertNotIn("\r", text)
        match = re.search(r"(?ms)^\[Libinput\]\[Defaults\]\[Touchpad\]\n(.*?)(?=^\[|\Z)", text)
        self.assertIsNotNone(match)
        self.assertRegex(match.group(1), r"(?m)^TapToClick=true$")
        self.assertRegex(match.group(1), r"(?m)^NaturalScroll=true$")

    def test_build_root_copies_the_plasma_default_file(self):
        script = (PUBLIC / "build-root.sh").read_text(encoding="utf-8")
        listed = [line[len("for f in "):].split("; do")[0].split()
                  for line in script.splitlines() if line.startswith("for f in etc/")]
        self.assertTrue(listed)
        self.assertIn("etc/xdg/kcminputrc", listed[0])


class AudioUcm(unittest.TestCase):
    def test_mic_device_and_headphone_jack_control_are_declared(self):
        text = UCM.read_text(encoding="utf-8")
        self.assertIn('SectionDevice."Mic"', text)
        self.assertIn('CapturePCM "hw:${CardId},3"', text)
        self.assertIn('JackControl "Headphone Jack"', text)


@unittest.skipIf(sys.platform == "win32", "needs a POSIX shell")
class BacklightRestore(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fz-backlight-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.sys = self.tmp / "sys" / "backlight" / "pwm-backlight"
        self.sys.mkdir(parents=True)
        self.state = self.tmp / "state"
        self.state.mkdir()

    def run_script(self, brightness=2048, maximum=4095, saved=None, state_name="backlight:pwm-backlight"):
        (self.sys / "max_brightness").write_text("%d\n" % maximum, encoding="ascii")
        (self.sys / "brightness").write_text("%d\n" % brightness, encoding="ascii")
        if saved is not None:
            (self.state / state_name).write_text("%s\n" % saved, encoding="ascii")
        env = dict(os.environ, FZ_BACKLIGHT_SYS=str(self.sys.parent), FZ_BACKLIGHT_STATE=str(self.state),
                   FZ_BACKLIGHT_DELAYS="0")
        r = subprocess.run(["sh", str(BACKLIGHT)], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return int((self.sys / "brightness").read_text(encoding="ascii"))

    def run_two_passes_with(self, next_brightness, brightness=2048, maximum=4095, saved=None):
        """Let the first pass apply, then an outside writer sets next_brightness before the second pass."""
        fakebin = self.tmp / "bin"
        fakebin.mkdir()
        real_sleep = shutil.which("sleep")
        self.assertIsNotNone(real_sleep)
        count = self.tmp / "sleep-count"
        fake = fakebin / "sleep"
        fake.write_text(
            "#!/bin/sh\n"
            "n=$(cat %s 2>/dev/null || echo 0)\n"
            "n=$((n + 1))\n"
            "printf '%%s\\n' \"$n\" > %s\n"
            "if [ \"$n\" -eq 2 ]; then printf '%%s\\n' %d > %s; fi\n"
            "exec %s \"$@\"\n"
            % (shlex.quote(str(count)), shlex.quote(str(count)), next_brightness,
               shlex.quote(str(self.sys / "brightness")), shlex.quote(real_sleep)),
            encoding="ascii")
        fake.chmod(0o755)
        (self.sys / "max_brightness").write_text("%d\n" % maximum, encoding="ascii")
        (self.sys / "brightness").write_text("%d\n" % brightness, encoding="ascii")
        if saved is not None:
            (self.state / "backlight:pwm-backlight").write_text("%s\n" % saved, encoding="ascii")
        env = dict(os.environ, FZ_BACKLIGHT_SYS=str(self.sys.parent), FZ_BACKLIGHT_STATE=str(self.state),
                   FZ_BACKLIGHT_DELAYS="0 0", PATH=str(fakebin) + os.pathsep + os.environ.get("PATH", ""))
        r = subprocess.run(["sh", str(BACKLIGHT)], capture_output=True, text=True, env=env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return int((self.sys / "brightness").read_text(encoding="ascii"))

    def test_without_saved_state_the_maximum_is_used(self):
        self.assertEqual(self.run_script(), 4095)

    def test_saved_value_is_restored(self):
        self.assertEqual(self.run_script(saved=1000), 1000)

    def test_saved_value_is_clamped_to_a_visible_value(self):
        self.assertEqual(self.run_script(saved=0), 409)

    def test_saved_value_is_clamped_to_the_maximum(self):
        self.assertEqual(self.run_script(saved=9999), 4095)

    def test_invalid_saved_value_falls_back_to_the_maximum(self):
        self.assertEqual(self.run_script(saved="not-a-number"), 4095)

    def test_an_oversized_saved_value_cannot_skip_the_clamps(self):
        # "[ -gt ]" fails on a number beyond the shell's range, which used to leave a dark panel dark
        self.assertEqual(self.run_script(brightness=0, saved="9" * 40), 4095)

    def test_state_file_with_a_path_id_prefix_is_found(self):
        self.assertEqual(self.run_script(saved=2048, state_name="platform-pwm-backlight:backlight:pwm-backlight"), 2048)

    def test_a_user_change_between_passes_is_left_alone(self):
        # 2048 was the value before the first write; 1500 is neither that nor the 1000 this script wrote.
        self.assertEqual(self.run_two_passes_with(1500, saved=1000), 1500)

    def test_a_desktop_reset_to_the_boot_value_is_reapplied(self):
        # The desktop putting the pre-existing 2048 back is the case the 25 s and 45 s passes exist for.
        self.assertEqual(self.run_two_passes_with(2048, saved=1000), 1000)

    def test_a_desktop_reset_to_the_boot_value_is_reapplied_without_saved_state(self):
        self.assertEqual(self.run_two_passes_with(2048), 4095)

    def test_unit_runs_after_the_persistent_store_is_mounted(self):
        self.assertIn("After=", BACKLIGHT_UNIT.read_text(encoding="utf-8"))
        self.assertIn("fz-persist.service", BACKLIGHT_UNIT.read_text(encoding="utf-8"))

    def test_the_power_profile_leaves_the_brightness_to_the_backlight_service(self):
        text = (OVL / "etc/xdg/powerdevilrc").read_text(encoding="utf-8")
        code = [line for line in text.splitlines() if line and not line.startswith("#")]
        self.assertEqual([line for line in code if "Brightness" in line], [])
        self.assertEqual(code.count("DimDisplayWhenIdle=false"), 3)


if __name__ == "__main__":
    unittest.main()
