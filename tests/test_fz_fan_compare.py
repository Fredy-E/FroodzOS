#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the fz-05-load fan comparison mode and its autorun/all plumbing."""
import importlib.machinery
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin"


def load(name, module_name=None):
    loader = importlib.machinery.SourceFileLoader(module_name or name.replace("-", "_"), str(BIN / name))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[loader.name] = module
    loader.exec_module(module)
    return module


LOAD05 = load("fz-05-load", "fz_05_load_fan_compare_test")
AUTO = load("fz-04-autorun", "fz_04_autorun_fan_compare_test")
ALL = load("fz-04-all", "fz_04_all_fan_compare_test")


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.on_sleep = None
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += max(0.0, seconds)
        if self.on_sleep is not None:
            self.on_sleep(self.now)


class FakeProcess:
    def __init__(self, returncode=None, poll_fn=None, ignore_term=False, term_code=0):
        self._returncode = returncode
        self._poll_fn = poll_fn
        self.ignore_term = ignore_term
        self.term_code = term_code
        self.terminated = False
        self.killed = False
        self.wait_calls = []

    @property
    def returncode(self):
        return self._returncode

    def poll(self):
        if self._returncode is None and self._poll_fn is not None:
            rc = self._poll_fn()
            if rc is not None:
                self._returncode = rc
        return self._returncode

    def terminate(self):
        self.terminated = True
        if not self.ignore_term and self._returncode is None:
            self._returncode = self.term_code

    def kill(self):
        self.killed = True
        self._returncode = -9

    def wait(self, timeout=None):
        self.wait_calls.append(timeout)
        if self._returncode is None:
            if timeout is not None:
                raise subprocess.TimeoutExpired("fake-process", timeout)
            raise RuntimeError("would block")
        return self._returncode


class Hardware:
    def __init__(self, base, clock, minutes=2.0, cool_temp=52.0):
        self.clock = clock
        self.minutes = minutes
        self.duration = minutes * 60.0
        self.cool_temp = cool_temp
        self.phase = "firmware"
        self.phase_start = 0.0
        self.thermal = base / "thermal"
        self.cpufreq = base / "cpufreq"
        zone = self.thermal / "thermal_zone0"
        zone.mkdir(parents=True)
        (zone / "type").write_text("cpu0-thermal\n", encoding="utf-8")
        pmic = self.thermal / "thermal_zone1"
        pmic.mkdir(parents=True)
        (pmic / "type").write_text("pmic-thermal\n", encoding="utf-8")
        (pmic / "temp").write_text("99000\n", encoding="utf-8")
        for name, cpuinfo in (("policy0", 2000000), ("policy1", 1000000)):
            directory = self.cpufreq / name
            directory.mkdir(parents=True)
            (directory / "cpuinfo_max_freq").write_text("%d\n" % cpuinfo, encoding="utf-8")
            (directory / "scaling_max_freq").write_text("%d\n" % cpuinfo, encoding="utf-8")
        self.set_temp(25.0)
        self.set_caps(0.5, 0.5)

    def write(self, path, value):
        path.write_text(value + "\n", encoding="utf-8")

    def set_temp(self, temp_c):
        self.write(self.thermal / "thermal_zone0" / "temp", str(int(round(temp_c * 1000))))

    def set_caps(self, ratio0, ratio1):
        self.write(self.cpufreq / "policy0" / "scaling_max_freq", str(int(2000000 * ratio0)))
        self.write(self.cpufreq / "policy1" / "scaling_max_freq", str(int(1000000 * ratio1)))

    def update(self):
        elapsed = max(0.0, self.clock.now - self.phase_start)
        if self.phase == "firmware":
            if self.clock.now > self.phase_start + self.duration + 1e-9:
                self.set_temp(self.cool_temp)
            else:
                self.set_temp(80.0 + elapsed / 10.0)
                self.set_caps(0.5, 0.9)
        else:
            self.set_temp(70.0 + elapsed / 10.0)
            self.set_caps(0.5, 0.8 if elapsed < 60.0 else 0.75)


class FanCompareFixture:
    def __init__(self, mode="normal", minutes=2.0):
        self.mode = mode
        self.minutes = minutes
        self.temp = tempfile.TemporaryDirectory(prefix="fz-fan-compare-")
        self.base = Path(self.temp.name)
        self.clock = FakeClock()
        self.hw = Hardware(self.base, self.clock, minutes=minutes,
                           cool_temp=60.0 if mode == "cooldown_limit" else 52.0)
        self.clock.on_sleep = self.on_sleep
        self.load_launches = []
        self.release_calls = []
        self.service_calls = []
        self.release_rc = 0
        self.release_output = "ok"
        self.helper = None
        self.helper_launches = 0
        self.helper_refuses = False
        self.helper_dies = False
        self.helper_ignores_term = False
        self.helper_term_code = 0
        self.interrupt_at = None
        self.strict_unknown_rpm = True
        self.patchers = [
            mock.patch.dict(os.environ, {"FZ_POWERCHECK_THERMAL": str(self.hw.thermal),
                                         "FZ_POWERCHECK_CPUFREQ": str(self.hw.cpufreq)}),
            mock.patch.object(LOAD05, "monotonic", self.clock.monotonic),
            mock.patch.object(LOAD05, "pause", self.clock.sleep),
            mock.patch.object(LOAD05, "launch_load", self.fake_launch_load),
            mock.patch.object(LOAD05, "launch_helper", self.fake_launch_helper),
            mock.patch.object(LOAD05.fz_diag, "run", self.fake_run),
            mock.patch.object(LOAD05, "fan_tool", lambda: "/fake/fz-fan"),
            mock.patch.object(LOAD05, "fan_helper_tool", lambda: "/fake/fz-fan-helper"),
            mock.patch.object(LOAD05, "HELPER_START_PROBE_S", 0.01),
        ]

    def __enter__(self):
        for patcher in self.patchers:
            patcher.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        for patcher in reversed(self.patchers):
            patcher.stop()
        self.temp.cleanup()
        return False

    def on_sleep(self, _now):
        self.hw.update()
        if self.interrupt_at is not None and self.hw.phase == "helper":
            elapsed = self.clock.now - self.hw.phase_start
            if elapsed >= self.interrupt_at:
                self.interrupt_at = None
                raise LOAD05.fz_diag.Interrupted("signal 15")

    def fake_launch_load(self, minutes, abort_c, report_dir):
        index = len(self.load_launches)
        self.load_launches.append({"minutes": minutes, "abort_c": abort_c, "dir": report_dir})
        self.hw.phase = "firmware" if index == 0 else "helper"
        self.hw.phase_start = self.clock.now
        self.hw.update()
        report = {
            "tool": "fz-powercheck",
            "results": [{"id": "load", "title": "load", "status": "pass", "detail": "fake load"}],
            "load": {"minutes": minutes, "abort_c": abort_c, "max_c": 92.0 if index == 0 else 82.0,
                     "stopped": "completed", "workers": 2, "samples": 1},
        }
        os.makedirs(report_dir, exist_ok=True)
        with open(os.path.join(report_dir, "fz-powercheck-load-%d.json" % (index + 1)), "w",
                  encoding="utf-8") as fh:
            json.dump(report, fh)
        return FakeProcess(returncode=0)

    def fake_launch_helper(self):
        self.helper_launches += 1
        if self.helper_refuses:
            proc = FakeProcess(poll_fn=lambda: 2)
        elif self.helper_dies:
            exit_at = self.clock.now + 20.0

            def poll():
                if self.clock.now >= exit_at:
                    return 1
                return None
            proc = FakeProcess(poll_fn=poll)
        else:
            proc = FakeProcess(ignore_term=self.helper_ignores_term, term_code=self.helper_term_code)
        self.helper = proc
        return proc

    def rpm_now(self):
        if self.hw.phase == "firmware":
            elapsed = self.clock.now - self.hw.phase_start
            if self.strict_unknown_rpm and abs(elapsed - 30.0) < 1e-6:
                return None
            return 1000 + int(round(elapsed))
        elapsed = self.clock.now - self.hw.phase_start
        return 2000 + int(round(elapsed * 10.0))

    service_active = False

    def fake_run(self, argv, timeout=30):
        argv = list(argv)
        if "release" in argv:
            self.release_calls.append(argv)
            return self.release_rc, self.release_output
        if "status" in argv:
            rpm = self.rpm_now()
            if rpm is None:
                return 0, "not json"
            return 0, json.dumps({"ok": True, "rpm": rpm})
        if argv[:1] == ["systemctl"] and argv[2:] == ["fz-fan-helper.service"]:
            self.service_calls.append((argv[1], len(self.release_calls)))
            return (0, "active\n") if self.service_active else (3, "inactive\n")
        raise AssertionError("unexpected command: %r" % (argv,))

    def compare_args(self):
        return Namespace(fan_compare=True, minutes=self.minutes, abort_c=95.0, report_dir="")

    def run_compare(self):
        results = []
        data = {}
        LOAD05.run_fan_compare(self.compare_args(), results, str(self.base / "staging"), data)
        return results, data

    def fan_compare_row(self, results):
        rows = [row for row in results if row.get("id") == "fan-compare"]
        self.assert_rows = rows
        return rows


class Compare(unittest.TestCase):
    def test_both_phases_and_numbers(self):
        with FanCompareFixture() as fx:
            results, data = fx.run_compare()
        self.assertTrue(data["ok"])
        self.assertEqual(data["reason"], "")
        self.assertEqual(len(data["firmware"]["samples"]), 25)
        self.assertEqual(len(data["helper"]["samples"]), 25)
        self.assertEqual(data["firmware"]["samples"][6]["elapsed_s"], 30.0)
        self.assertIsNone(data["firmware"]["samples"][6]["rpm"])
        fw = data["firmware"]["summary"]
        self.assertEqual(fw["max_temp_c"], 92.0)
        self.assertEqual(fw["mean_last60_temp_c"], 89.0)
        self.assertEqual(fw["max_rpm"], 1120)
        self.assertEqual(fw["mean_last60_rpm"], 1090.0)
        self.assertEqual(fw["min_cap_fraction"], 0.9)
        self.assertEqual(fw["mean_cap_fraction"], 0.9)
        helper = data["helper"]["summary"]
        self.assertEqual(helper["max_temp_c"], 82.0)
        self.assertEqual(helper["mean_last60_temp_c"], 79.0)
        self.assertEqual(helper["max_rpm"], 3200)
        self.assertEqual(helper["mean_last60_rpm"], 2900.0)
        self.assertEqual(helper["min_cap_fraction"], 0.75)
        self.assertAlmostEqual(helper["mean_cap_fraction"], 0.774, places=3)
        self.assertEqual(data["cool_down"]["reached"], True)
        self.assertEqual(data["cool_down"]["seconds"], 5.0)
        row = fx.fan_compare_row(results)[0]
        self.assertEqual(row["status"], "pass")
        self.assertIn("firmware", row["detail"])
        self.assertIn("helper", row["detail"])
        self.assertIn("delta", row["detail"])
        self.assertLess(len(row["detail"]), 200)
        self.assertEqual(len(fx.release_calls), 1)
        self.assertTrue(fx.helper.terminated)
        self.assertFalse(fx.helper.killed)

    def test_main_report_carries_fan_compare_data_and_verdict_line(self):
        reports = tempfile.TemporaryDirectory(prefix="fz-fan-compare-report-")
        self.addCleanup(reports.cleanup)

        def fake_precheck(tool, argv, report_dir, timeout, results, child_id, live=False):
            for cid in ("thermal", "ac"):
                results.append({"id": cid, "title": cid, "status": "pass", "detail": "fake",
                                "source": "fz-powercheck"})
            return {"results": []}

        with FanCompareFixture() as fx, \
                mock.patch.object(LOAD05.fz_diag, "run_and_collect", fake_precheck), \
                mock.patch.object(LOAD05.fz_diag, "desktop_thermal_stop_active", lambda: False):
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                rc = LOAD05.main(["--fan-compare", "--minutes", "2", "--report-dir", reports.name])
        self.assertEqual(rc, 0, out.getvalue())
        self.assertIn("B5-load verdict: PASS", out.getvalue())
        self.assertIn("SUMMARY B5-load PASS:", out.getvalue())
        found = sorted(Path(reports.name).glob("fz-05-load-*.json"))
        self.assertEqual(len(found), 1)
        body = json.loads(found[0].read_text(encoding="utf-8"))
        self.assertEqual(body["boot_entry"], "B5-load")
        self.assertEqual(body["verdict"], "PASS")
        row = [item for item in body["results"] if item["id"] == "fan-compare"][0]
        self.assertEqual(row["status"], "pass")
        self.assertLess(len(row["detail"]), 200)
        compare = body["fan_compare"]
        self.assertEqual(compare["firmware"]["summary"]["max_temp_c"], 92.0)
        self.assertEqual(compare["helper"]["summary"]["max_temp_c"], 82.0)
        self.assertEqual(len(compare["firmware"]["samples"]), 25)
        self.assertEqual(len(compare["helper"]["samples"]), 25)

    def test_cool_down_limit_is_six_minutes_and_phase_b_still_runs(self):
        with FanCompareFixture(mode="cooldown_limit") as fx:
            results, data = fx.run_compare()
        self.assertEqual(data["cool_down"]["reached"], False)
        self.assertEqual(data["cool_down"]["seconds"], 360.0)
        self.assertEqual(data["cool_down"]["final_temp_c"], 60.0)
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["firmware"]["samples"]), 25)
        self.assertEqual(len(data["helper"]["samples"]), 25)
        self.assertEqual(fx.fan_compare_row(results)[0]["status"], "pass")

    def test_helper_refuses_phase_b_fails_and_release_runs_once(self):
        with FanCompareFixture() as fx:
            fx.helper_refuses = True
            results, data = fx.run_compare()
        self.assertFalse(data["ok"])
        self.assertEqual(data["reason"], "helper refused (exit 2)")
        self.assertFalse(data["helper"]["ok"])
        self.assertEqual(data["helper"]["reason"], "helper refused (exit 2)")
        self.assertEqual(len(fx.load_launches), 1)
        self.assertEqual(fx.fan_compare_row(results)[0]["status"], "fail")
        self.assertEqual(len(fx.release_calls), 1)

    def test_automatic_control_is_paused_and_started_again_even_after_a_failure(self):
        for dies in (False, True):
            with FanCompareFixture() as fx:
                fx.service_active = True
                fx.helper_dies = dies
                fx.run_compare()
            # started again only after the fan was given back
            self.assertEqual([("is-active", 0), ("stop", 0), ("start", 1)], fx.service_calls)
        with FanCompareFixture() as fx:
            fx.run_compare()
        self.assertEqual([("is-active", 0)], fx.service_calls)

    def test_helper_dies_early_phase_b_stops_fails_and_releases(self):
        with FanCompareFixture() as fx:
            fx.helper_dies = True
            results, data = fx.run_compare()
        self.assertFalse(data["ok"])
        self.assertIn("helper exited early (exit 1)", data["reason"])
        self.assertFalse(data["helper"]["ok"])
        self.assertLess(len(data["helper"]["samples"]), len(data["firmware"]["samples"]))
        self.assertEqual(len(fx.load_launches), 2)
        self.assertEqual(fx.fan_compare_row(results)[0]["status"], "fail")
        self.assertEqual(len(fx.release_calls), 1)

    def test_sigterm_during_phase_b_still_releases(self):
        with FanCompareFixture() as fx:
            fx.interrupt_at = 10.0
            results, data = [], {}
            with self.assertRaises(LOAD05.fz_diag.Interrupted):
                LOAD05.run_fan_compare(fx.compare_args(), results, str(fx.base / "staging"), data)
        self.assertEqual(len(fx.release_calls), 1)
        self.assertTrue(fx.helper.terminated)
        self.assertFalse(fx.helper.killed)
        row = [item for item in results if item["id"] == "fan-compare"][0]
        self.assertEqual(row["status"], "fail")
        self.assertIn("interrupted (signal 15)", data["reason"])
        self.assertLess(len(data["helper"]["samples"]), len(data["firmware"]["samples"]))

    def test_helper_nonzero_exit_on_sigterm_is_fail_with_a_loud_line(self):
        with FanCompareFixture() as fx:
            fx.helper_term_code = 1
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                results, data = fx.run_compare()
        self.assertFalse(data["ok"])
        self.assertIn("give-back failed", data["reason"])
        self.assertIn("!!! FAN COMPARE", err.getvalue())
        self.assertEqual(len(fx.release_calls), 1)
        self.assertEqual(fx.fan_compare_row(results)[0]["status"], "fail")

    def test_release_failure_is_fail_with_a_loud_line(self):
        with FanCompareFixture() as fx:
            fx.release_rc = 1
            fx.release_output = "EC refused"
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                results, data = fx.run_compare()
        self.assertFalse(data["ok"])
        self.assertFalse(data["release"]["ok"])
        self.assertIn("release failed", data["reason"])
        self.assertIn("!!! FAN COMPARE", err.getvalue())
        self.assertIn("FAN CONTROL MAY NOT BE RETURNED", err.getvalue())
        self.assertEqual(fx.fan_compare_row(results)[0]["status"], "fail")
        self.assertEqual(len(fx.release_calls), 1)

    def test_sigkill_only_after_twenty_second_grace_and_release_still_runs(self):
        with FanCompareFixture() as fx:
            fx.helper_ignores_term = True
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                results, data = fx.run_compare()
        self.assertTrue(fx.helper.terminated)
        self.assertTrue(fx.helper.killed)
        self.assertEqual(fx.helper.wait_calls[0], 20.0)
        self.assertEqual(len(fx.release_calls), 1)
        self.assertTrue(data["release"]["killed"])
        self.assertFalse(data["ok"])
        self.assertEqual(fx.fan_compare_row(results)[0]["status"], "fail")


class Plumbing(unittest.TestCase):
    def test_autorun_refuses_bad_fan_compare_combinations_and_defaults_to_six(self):
        def raw(**kw):
            body = {"version": 1, "id": "20261207T100000Z", "created_epoch": int(time.time())}
            body.update(kw)
            return json.dumps(body)

        for bad in (raw(fan_compare=True), raw(fan_compare="yes"), raw(fan_compare=1)):
            got, why = AUTO.validate(bad)
            self.assertIsNone(got)
        got, why = AUTO.validate(raw(fan_compare=True))
        self.assertIn("needs gate05", why)
        got, _ = AUTO.validate(raw(fan_compare=True, gate05=True))
        self.assertEqual((got["fan_compare"], got["minutes"], got["gate05"]), (True, 6.0, True))
        for minutes in (2, 15):
            got, why = AUTO.validate(raw(fan_compare=True, gate05=True, minutes=minutes))
            self.assertEqual((got["minutes"], why), (float(minutes), ""))
        for minutes in (1, 16, 0):
            got, why = AUTO.validate(raw(fan_compare=True, gate05=True, minutes=minutes))
            self.assertIsNone(got)
            self.assertIn("minutes must be", why)

    def test_all_refuses_bad_combinations_and_uses_six_minute_default(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = ALL.main(["--fan-compare"])
        self.assertEqual(rc, 2)
        self.assertIn("needs --gate05", err.getvalue())
        for minutes in ("1", "16", "0"):
            err = io.StringIO()
            with redirect_stderr(err):
                rc = ALL.main(["--gate05", "--fan-compare", "--minutes", minutes])
            self.assertEqual(rc, 2)
            self.assertIn("between 2 and 15", err.getvalue())
        seen = []

        def fake_start(namespace, sleep=None):
            seen.append((namespace.gate05, namespace.fan_compare, namespace.minutes))
            return 0
        with mock.patch.object(ALL, "start", fake_start):
            ALL.main(["--gate05", "--fan-compare"])
            ALL.main(["--gate05"])
            ALL.main([])
        self.assertEqual(seen, [(True, True, 6.0), (True, False, 45.0), (False, False, 10.0)])

    def test_progress_and_time_limit_cover_two_phases_and_cool_down(self):
        normal = dict((row[0], row[2]) for row in ALL.run_steps(load=True, minutes=6))
        compare = dict((row[0], row[2]) for row in ALL.run_steps(load=True, minutes=6, fan_compare=True))
        self.assertEqual(normal["load"], 380.0)
        self.assertGreaterEqual(compare["load"], 2 * 6 * 60 + 360)

    def test_state_saves_fan_compare_and_resume_passes_it_to_fz_05_load(self):
        with tempfile.TemporaryDirectory(prefix="fz-all-fan-state-") as tmp:
            base = Path(tmp)
            persist = base / "persist"
            bootmnt = base / "bootmnt"
            logs = base / "logs"
            for path in (persist / "accept", bootmnt / "boot/grub", logs):
                path.mkdir(parents=True)
            (bootmnt / "boot/grub/grub.cfg").write_text("set timeout=10\n", encoding="utf-8")
            runs = []
            boot_ids = ["boot-one"]

            def fake_run_tool(tool, args, timeout):
                args = list(args)
                name = "load" if "--load-only" in args else ("b2" if "boot2" in str(tool) else "b1")
                if "fz-05-load" in str(tool):
                    name = "gate05"
                runs.append((name, args, timeout))
                if name == "b1":
                    return 0, ("\nB1 verdict: INCOMPLETE (pass 1, fail 0)\n"
                               "Report: /tmp/b1.json\n")
                if name == "b2":
                    return 0, "\nB2 verdict: PASS (pass 1, fail 0)\nReport: /tmp/b2.json\n"
                return 0, ("\nB5-load verdict: PASS (pass 3, fail 0)\nReport: /tmp/b5.json\n"
                           "SUMMARY B5-load PASS: firmware and helper numbers\n")

            def fake_systemctl(*argv):
                return 0, ""

            def fake_ismount(path):
                return str(path) in (str(persist), str(bootmnt))

            patchers = [
                mock.patch.object(ALL, "LOCK_PATH", str(base / "all.lock")),
                mock.patch.object(ALL.fz_diag, "PERSIST", str(persist)),
                mock.patch.object(ALL.fz_diag, "BOOTMNT", str(bootmnt)),
                mock.patch.object(ALL.fz_diag, "EFIVARS", str(base / "efivars")),
                mock.patch.object(ALL.os.path, "ismount", fake_ismount),
                mock.patch.object(ALL, "is_root", lambda: True),
                mock.patch.object(ALL, "open_test_window", lambda: True),
                mock.patch.object(ALL, "close_test_window", lambda: True),
                mock.patch.object(ALL, "make_stick_writable", lambda: True),
                mock.patch.object(ALL, "notify", lambda *a, **k: True),
                mock.patch.object(ALL, "desktop_user_uid", lambda: None),
                mock.patch.object(ALL, "open_progress_window", lambda: False),
                mock.patch.object(ALL, "settle", lambda *a, **k: True),
                mock.patch.object(ALL, "run_tool", fake_run_tool),
                mock.patch.object(ALL, "systemctl", fake_systemctl),
                mock.patch.object(ALL.fz_diag, "boot_id", lambda: boot_ids[-1]),
                mock.patch.object(ALL.fz_diag, "report_dirs", lambda override="", create=False: [str(logs)]),
                mock.patch.object(ALL.fz_diag, "desktop_thermal_stop_active", lambda: False),
                mock.patch.object(ALL.fz_diag, "run", lambda argv, timeout=30: (0, "")),
                mock.patch.dict(os.environ, {"FZ_04_ALL_TTY": str(base / "tty2")}),
            ]
            for patcher in patchers:
                patcher.start()
            try:
                args = Namespace(load=True, minutes=6.0, abort_c=100.0, cold=False, no_reboot=True,
                                 no_poweroff=False, delay=0, status=False, cancel=False, resume=False,
                                 then="poweroff", auto=False, rearm_bootnext=False, recovery=False,
                                 gate05=True, android=False, fan_compare=True,
                                 extra="", request_id="")
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    rc = ALL.start(args, sleep=lambda s: None)
                self.assertEqual(rc, 0)
                state = json.loads((persist / "accept/fz-04-all.json").read_text(encoding="utf-8"))
                self.assertEqual((state["gate05"], state["fan_compare"], state["minutes"]), (True, True, 6.0))
                runs.clear()
                boot_ids.append("boot-two")
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    rc = ALL.resume(args, sleep=lambda s: None)
                self.assertEqual(rc, 0)
            finally:
                for patcher in reversed(patchers):
                    patcher.stop()
            gate_calls = [call for call in runs if call[0] == "gate05"]
            self.assertEqual(len(gate_calls), 1)
            self.assertEqual(gate_calls[0][1], ["--minutes", "6", "--fan-compare"])
            self.assertGreaterEqual(gate_calls[0][2], 2 * 6 * 60 + 360)

    def test_powershell_switch_is_opt_in_and_needs_gate05(self):
        script = (ROOT / "tools/fz-stick-test.ps1").read_text(encoding="utf-8")
        self.assertIn("[switch]$FanCompare", script)
        self.assertIn("if ($FanCompare -and -not $Gate05) { throw", script)
        self.assertIn("if ($FanCompare) { $request['fan_compare'] = $true }", script)
        self.assertIn("if ($FanCompare -and -not $PSBoundParameters.ContainsKey('Minutes')) { $Gate05Minutes = 6 }", script)
        self.assertIn("if ($FanCompare -and ($Gate05Minutes -lt 2 -or $Gate05Minutes -gt 15)) { throw", script)
        self.assertNotIn("fan_compare =", script)

    def test_docs_sections_exist(self):
        fan = (ROOT / "docs/FAN.md").read_text(encoding="utf-8")
        self.assertIn("## Comparison under load", fan)
        self.assertIn("0 RPM all the time", fan)
        diag = (ROOT / "docs/DIAGNOSTICS-0.5.md").read_text(encoding="utf-8")
        self.assertIn("fan-compare", diag)


if __name__ == "__main__":
    unittest.main()
