#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-fan-helper: simulated-controller tests, no hardware and no real EC access."""
import ast
import contextlib
import io
import json
import os
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"
HELPER = OVERLAY / "usr/local/sbin/fz-fan-helper"
UNIT = OVERLAY / "etc/systemd/system/fz-fan-helper.service"
BUILD = ROOT / "builder/public-image/build-root.sh"
DOC = ROOT / "docs/FAN.md"

import importlib.machinery
import importlib.util

_loader = importlib.machinery.SourceFileLoader("fz_fan_helper", str(HELPER))
_spec = importlib.util.spec_from_loader("fz_fan_helper", _loader)
MOD = importlib.util.module_from_spec(_spec)
sys.modules["fz_fan_helper"] = MOD
_loader.exec_module(MOD)


class StepClock:
    def __init__(self, step=2.0):
        self.now = 0.0
        self.step = step

    def __call__(self):
        value = self.now
        self.now += self.step
        return value


class SimEC:
    def __init__(self, rpm=1800, rpm_values=None, fail_set=0,
                 fail_giveback=0):
        self.rpm = rpm
        self.rpm_values = None if rpm_values is None else list(rpm_values)
        self.fail_set = fail_set
        self.fail_giveback = fail_giveback
        self.reads = 0
        self.set_calls = []
        self.give_backs = 0
        self.events = []
        self.on_read = None

    def read_rpm(self):
        self.reads += 1
        if self.on_read is not None:
            callback = self.on_read
            self.on_read = None
            callback()
        if self.rpm_values is not None:
            value = self.rpm_values.pop(0) if self.rpm_values else self.rpm
            if isinstance(value, BaseException):
                raise value
            return value
        return self.rpm

    def set_pwm(self, pwm):
        if self.fail_set > 0:
            self.fail_set -= 1
            raise OSError("simulated set failure")
        self.set_calls.append(pwm)
        self.events.append(("set", pwm))

    def give_back(self):
        self.give_backs += 1
        if self.fail_giveback > 0:
            self.fail_giveback -= 1
            raise OSError("simulated give-back failure")
        self.events.append(("give_back", None))


class SimBus:
    def __init__(self, rpm=2400):
        self.rpm = rpm
        self.transfers = []

    def transfer(self, payload, read_length=0):
        data = bytes(payload)
        self.transfers.append((data, read_length))
        if data == MOD.fz.RPM_REQUEST and read_length == 3:
            return bytes([2, self.rpm & 0xFF, (self.rpm >> 8) & 0xFF])
        if data == MOD.fz.GIVE_BACK:
            return b""
        if (len(data) == 7 and data[:6] == b"\x30\x01\x04\x07\x00\x00"):
            return b""
        raise AssertionError("unexpected EC transfer %r" % data)


class CurveTests(unittest.TestCase):
    def test_curve_values_and_limits(self):
        self.assertEqual(MOD.CONTROL_ON_C - MOD.CONTROL_OFF_C, 4.0)
        self.assertGreaterEqual(MOD.HYSTERESIS_C, 4.0)
        expected = ((54, 100), (58, 100), (62.9, 100), (63, 115),
                    (67.9, 115), (68, 130), (72.9, 130), (73, 145),
                    (77.9, 145), (78, 160), (95, 160))
        for temp, pwm in expected:
            with self.subTest(temp=temp):
                self.assertEqual(MOD.FanCurve.target_pwm(temp), pwm)
        values = [MOD.FanCurve.target_pwm(t / 2.0) for t in range(80, 190)]
        self.assertGreaterEqual(min(values), 100)
        self.assertLessEqual(max(values), 160)

    def test_enters_at_58_and_releases_at_54_with_hysteresis(self):
        curve = MOD.FanCurve()
        self.assertIsNone(curve.observe(57.9, 0.0))
        self.assertFalse(curve.in_control)
        self.assertEqual(curve.observe(58.0, 1.0), ("set", 100))
        self.assertTrue(curve.in_control)
        self.assertIsNone(curve.observe(56.0, 10.0))
        self.assertTrue(curve.in_control)
        self.assertEqual(curve.pwm, 100)
        self.assertEqual(curve.observe(54.0, 15.0), ("release", None))
        self.assertFalse(curve.in_control)
        self.assertIsNone(curve.pwm)
        self.assertIsNone(curve.observe(57.9, 25.0))
        self.assertEqual(curve.observe(58.0, 30.0), ("set", 100))

    def test_step_down_waits_for_four_degrees_hysteresis(self):
        curve = MOD.FanCurve()
        self.assertEqual(curve.observe(58.0, 0.0), ("set", 100))
        self.assertEqual(curve.observe(63.0, 5.0), ("set", 115))
        self.assertIsNone(curve.observe(60.0, 10.0))
        self.assertEqual(curve.pwm, 115)
        self.assertIsNone(curve.observe(59.1, 15.0))
        self.assertEqual(curve.pwm, 115)
        self.assertEqual(curve.observe(59.0, 20.0), ("set", 100))
        self.assertEqual(curve.observe(78.0, 25.0), ("set", 160))
        self.assertIsNone(curve.observe(74.1, 30.0))
        self.assertEqual(curve.pwm, 160)
        self.assertEqual(curve.observe(74.0, 35.0), ("set", 145))

    def test_no_change_more_often_than_every_five_seconds(self):
        curve = MOD.FanCurve()
        self.assertEqual(curve.observe(60.0, 10.0), ("set", 100))
        self.assertIsNone(curve.observe(70.0, 12.0))
        self.assertIsNone(curve.observe(70.0, 14.9))
        self.assertEqual(curve.pwm, 100)
        self.assertEqual(curve.observe(70.0, 15.0), ("set", 130))
        self.assertIsNone(curve.observe(54.0, 19.9))
        self.assertEqual(curve.observe(54.0, 20.0), ("release", None))


class HelperRuntime(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="fz-fan-helper-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.state = self.root / "fz-fan-helper.state"
        self.out = io.StringIO()
        self.err = io.StringIO()
        self.temp_values = []
        self.temp_default = 35.0

        def fake_hottest(_sys_root):
            value = (self.temp_values.pop(0) if self.temp_values
                     else self.temp_default)
            if isinstance(value, BaseException):
                raise value
            return MOD.fz.TempZone("thermal_zone0", "cpu0-0-top-thermal",
                                   int(round(float(value) * 1000)))

        for patcher in (
            mock.patch.object(MOD.fz, "identity_check",
                              lambda s, d: (None, None)),
            mock.patch.object(MOD.fz, "find_ec_bus",
                              lambda s: (5, "/dev/i2c-5")),
            mock.patch.object(MOD.fz, "hottest_zone", fake_hottest),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.clock = StepClock(2.0)
        self.ec = SimEC()

    def helper(self, **overrides):
        options = dict(
            fz_module=MOD.fz, sys_root=str(self.root / "sys"),
            dt_root=str(self.root / "dt"), dev_dir=str(self.root / "dev"),
            ec=self.ec, dry_run=False, state_path=str(self.state),
            clock=self.clock, sleep=lambda seconds: None, out=self.out,
            err=self.err, euid=lambda: 0,
            guard_checker=lambda: (True, "active"), interval=0.0)
        options.update(overrides)
        return MOD.FanHelper(**options)

    def state_data(self):
        return json.loads(self.state.read_text(encoding="utf-8"))

    def test_stop_returns_control_and_writes_state(self):
        self.temp_default = 60.0
        helper = self.helper()
        self.assertEqual(helper.run(max_ticks=1), 0, self.err.getvalue())
        self.assertEqual(self.ec.set_calls, [100])
        self.assertEqual(self.ec.give_backs, 1)
        self.assertEqual(self.ec.events, [("set", 100), ("give_back", None)])
        data = self.state_data()
        self.assertFalse(data["running"])
        self.assertEqual(data["control"], "firmware")
        self.assertEqual(data["rpm"], 1800)
        self.assertIsNone(data["pwm"])
        self.assertEqual(data["temp_c"], 60.0)

    def test_exception_in_set_pwm_still_gives_control_back(self):
        self.temp_default = 60.0
        self.ec = SimEC(fail_set=1)
        helper = self.helper()
        self.assertEqual(helper.run(max_ticks=1), 1)
        self.assertEqual(self.ec.set_calls, [])
        self.assertEqual(self.ec.give_backs, 1)
        self.assertIn("fail-safe", self.err.getvalue())
        data = self.state_data()
        self.assertFalse(data["running"])
        self.assertEqual(data["control"], "firmware")

    def test_signals_stop_the_helper_and_give_control_back(self):
        for name in ("SIGTERM", "SIGINT", "SIGHUP"):
            signum = getattr(signal, name, None)
            if signum is None:
                continue
            with self.subTest(signal=name):
                self.ec = SimEC()
                self.temp_default = 60.0
                helper = self.helper()
                self.ec.on_read = lambda: helper._on_signal(signum, None)
                self.assertEqual(helper.run(max_ticks=5), 0,
                                 self.err.getvalue())
                self.assertEqual(self.ec.set_calls, [100])
                self.assertEqual(self.ec.give_backs, 1)
                data = self.state_data()
                self.assertEqual(data["control"], "firmware")
                self.assertIn(name, data["reason"])

    def test_temperature_unreadable_three_times_gives_control_back(self):
        self.temp_values = [60.0]
        self.temp_default = RuntimeError("simulated temperature failure")
        helper = self.helper()
        self.assertEqual(helper.run(max_ticks=4), 1)
        self.assertEqual(self.ec.set_calls, [100])
        self.assertEqual(self.ec.give_backs, 1)
        self.assertIn("temperature could not be read 3 times",
                      self.err.getvalue())
        self.assertEqual(self.state_data()["control"], "firmware")

    def test_rpm_unreadable_three_times_gives_control_back(self):
        self.temp_default = 60.0
        failure = OSError("simulated RPM failure")
        self.ec = SimEC(rpm_values=[1800, failure, failure, failure])
        helper = self.helper()
        self.assertEqual(helper.run(max_ticks=4), 1)
        self.assertEqual(self.ec.set_calls, [100])
        self.assertEqual(self.ec.give_backs, 1)
        self.assertIn("fan RPM could not be read 3 times",
                      self.err.getvalue())
        self.assertEqual(self.state_data()["control"], "firmware")

    def test_zero_rpm_for_ten_seconds_while_in_control_gives_back(self):
        self.temp_default = 60.0
        self.ec = SimEC(rpm_values=[1800, 0, 0, 0, 0, 0, 0])
        helper = self.helper()
        self.assertEqual(helper.run(max_ticks=7), 1)
        self.assertEqual(self.ec.set_calls, [100])
        self.assertEqual(self.ec.give_backs, 1)
        self.assertIn("0 RPM for 10 s", self.err.getvalue())
        self.assertEqual(self.state_data()["control"], "firmware")

    def test_give_back_is_retried_three_times_and_alarms(self):
        self.temp_default = 60.0
        self.ec = SimEC(fail_giveback=99)
        helper = self.helper()
        self.assertEqual(helper.run(max_ticks=1), 1)
        self.assertEqual(self.ec.set_calls, [100])
        self.assertEqual(self.ec.give_backs, 3)
        self.assertIn("ALARM", self.err.getvalue())
        self.assertIn("FAN CONTROL NOT RETURNED TO FIRMWARE",
                      self.err.getvalue())
        self.assertEqual(self.state_data()["control"], "unknown")

    def test_dry_run_shows_decisions_and_writes_nothing(self):
        self.temp_default = 60.0
        helper = self.helper(dry_run=True)
        self.assertEqual(helper.run(max_ticks=2), 0, self.err.getvalue())
        self.assertEqual(self.ec.reads, 0)
        self.assertEqual(self.ec.set_calls, [])
        self.assertEqual(self.ec.give_backs, 0)
        self.assertFalse(self.state.exists())
        text = self.out.getvalue()
        self.assertIn("dry run", text)
        self.assertIn("would set PWM 100", text)

    def test_only_allow_listed_bytes_reach_the_bus(self):
        self.temp_default = 60.0
        self.temp_values = [60.0, 80.0, 80.0]
        bus = SimBus(rpm=2400)
        self.clock = StepClock(3.0)
        helper = self.helper(ec=MOD.fz.EC(bus))
        self.assertEqual(helper.run(max_ticks=3), 0, self.err.getvalue())
        payloads = [payload for payload, _ in bus.transfers]
        self.assertTrue(payloads)
        for payload in payloads:
            self.assertEqual(MOD.fz.checked_write(payload), payload)
        self.assertEqual(payloads[0], MOD.fz.RPM_REQUEST)
        self.assertEqual(payloads[-1], MOD.fz.GIVE_BACK)
        pwm_values = [payload[6] for payload in payloads
                      if payload.startswith(MOD.fz.pwm_command(75)[:6])]
        self.assertEqual(pwm_values, [100, 160])
        for bad in (b"\x20\x01", b"\x23\x01", b"\x28\x01", b"\x82\x01"):
            self.assertNotIn(bad, payloads)

    def test_unexpected_exception_gives_control_back(self):
        self.temp_default = 60.0
        helper = self.helper()
        helper.control_owned = True
        helper.curve.in_control = True
        helper.curve.pwm = 75
        helper.step = mock.Mock(side_effect=RuntimeError("simulated bug"))
        self.assertEqual(helper.run(max_ticks=1), 1)
        self.assertEqual(self.ec.give_backs, 1)
        self.assertIn("unexpected error", self.err.getvalue())
        self.assertEqual(self.state_data()["control"], "firmware")

    def test_refuses_when_thermal_guard_is_not_active(self):
        self.temp_default = 60.0
        helper = self.helper(guard_checker=lambda: (False, "inactive"))
        self.assertEqual(helper.run(max_ticks=1), 2)
        self.assertEqual(self.ec.reads, 0)
        self.assertEqual(self.ec.set_calls, [])
        self.assertEqual(self.ec.give_backs, 0)
        self.assertIn("refused", self.err.getvalue())

    def test_status_prints_state_file_fields(self):
        self.state.write_text(json.dumps({
            "version": 1, "running": True, "control": "helper",
            "rpm": 1758, "pwm": 75, "temp_c": 35.0,
            "zone": "thermal_zone0", "pid": os.getpid(),
            "reason": "running"}), encoding="utf-8")
        out = io.StringIO()
        self.assertEqual(MOD.status(str(self.state), out=out), 0)
        text = out.getvalue()
        for needle in ("running", "control: helper", "1758 RPM",
                       "PWM: 75", "35.0 C"):
            self.assertIn(needle, text)

    def test_status_not_running_and_cli(self):
        out = io.StringIO()
        self.assertEqual(MOD.status(str(self.root / "missing"), out=out), 0)
        self.assertIn("not running", out.getvalue())
        self.state.write_text(json.dumps({
            "version": 1, "running": False, "control": "firmware",
            "rpm": 1758, "pwm": None, "temp_c": 35.0, "reason": "stopped"}),
            encoding="utf-8")
        out = io.StringIO()
        with mock.patch.dict(os.environ,
                             {"FZ_FAN_HELPER_STATE": str(self.state)}):
            with contextlib.redirect_stdout(out):
                self.assertEqual(MOD.main(["--status"]), 0)
        text = out.getvalue()
        self.assertIn("not running", text)
        self.assertIn("PWM: none", text)


class Wiring(unittest.TestCase):
    def test_unit_file_has_notify_watchdog_release_and_guard_dependency(self):
        text = UNIT.read_text(encoding="utf-8")
        self.assertNotIn("\r", text)
        for line in (
                "ConditionKernelCommandLine=!fz_fan=0",
                "ExecCondition=/usr/local/sbin/fz-fan supported",
                "After=fz-thermal-guard.service",
                "Requires=fz-thermal-guard.service",
                "Type=notify",
                "WatchdogSec=15",
                "ExecStart=/usr/local/sbin/fz-fan-helper",
                "ExecStopPost=/usr/local/sbin/fz-fan release",
                "Restart=on-failure",
                "StartLimitBurst=5",
                "RuntimeDirectory=froodzos"):
            self.assertIn(line, text)
        self.assertNotIn("ExecStopPost=/usr/local/sbin/fz-thermal-guard", text)

    def test_helper_reuses_fz_fan_and_has_no_copied_ec_bytes(self):
        raw = HELPER.read_bytes()
        self.assertTrue(raw.startswith(
            b"#!/usr/bin/env python3\n"
            b"# SPDX-License-Identifier: GPL-2.0-or-later\n"))
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8")
        for name in ("identity_check", "find_ec_bus", "self.fz.EC",
                     "set_pwm", "give_back"):
            self.assertIn(name, text)
        for byte_sequence in ("\\x22", "\\x30", "\\x20", "\\x23",
                              "\\x28", "\\x82"):
            self.assertNotIn(byte_sequence, text)
        tree = ast.parse(text)
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0]
                               for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module.split(".")[0])
        self.assertLessEqual(
            modules,
            {"__future__", "argparse", "importlib", "json", "os", "signal",
             "socket", "sys", "threading", "time"})

    def test_build_installs_helper_and_unit_and_enables_it(self):
        build = BUILD.read_text(encoding="utf-8")
        install = next(line for line in build.splitlines()
                       if line.startswith("for f in "))
        modes = next(line for line in build.splitlines()
                     if line.lstrip().startswith("mode=644; case"))
        self.assertIn(" usr/local/sbin/fz-fan-helper ", install)
        self.assertIn(" etc/systemd/system/fz-fan-helper.service ", install)
        self.assertIn("usr/local/sbin/fz-fan-helper|", modes)
        self.assertIn("multi-user.target.wants/fz-fan-helper.service", "".join(
            line for line in build.splitlines()
            if "ln -sf" in line and "fz-fan-helper.service" in line))

    def test_docs_describe_curve_helper_and_honest_laptop_status(self):
        text = DOC.read_text(encoding="utf-8")
        for needle in ("fz-fan-helper", "fz_fan=0", "WatchdogSec",
                       "ExecStopPost", "--status", "--dry-run", "54",
                       "Not yet proven on the laptop", "0 RPM all the time"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
