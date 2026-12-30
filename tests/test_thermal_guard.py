#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-thermal-guard: fake-sysfs unit tests, no hardware and no real poweroff.

The runtime tests only run on POSIX: they need fork/exec for the CLI checks and
they are meaningless on Windows.  The wiring checks are portable.
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
OVL = ROOT / "builder/public-image/rootfs-overlay"
LIB = OVL / "usr/local/lib/fz-thermal-guard"
SCRIPT = OVL / "usr/local/sbin/fz-thermal-guard"
UNIT = OVL / "etc/systemd/system/fz-thermal-guard.service"
CONF = OVL / "etc/froodzos/thermal-guard.conf"
BUILD = ROOT / "builder/public-image/build-root.sh"
KERNEL = ROOT / "boards/lenovo-83n3/kernel.config"
DOC = ROOT / "docs/THERMAL-GUARD.md"

sys.path.insert(0, str(LIB))
import fz_thermal_guard as tg  # noqa: E402


class Harness:
    def __init__(self, root, dry_run=False, config=None):
        self.root = Path(root)
        self.sys = self.root / "sys"
        (self.sys / "class/thermal").mkdir(parents=True)
        self.state = self.root / "run/thermal-guard.state"
        self.kmsg = self.root / "kmsg"
        self.now = 0.0
        self.lines = []
        self.poweroffs = []
        self.dry_run = dry_run
        # the behaviour tests use fixed limits, whatever the shipped ones are
        self.config = config or tg.Config(stage1_temp_c=90.0, release_temp_c=82.0, fast_step_temp_c=93.0)
        self.guard = self.make_guard()

    def make_guard(self, **overrides):
        options = dict(
            config=self.config,
            root=str(self.sys),
            state_path=str(self.state),
            kmsg_path=str(self.kmsg),
            systemctl="/bin/false",
            dry_run=self.dry_run,
            clock=lambda: self.now,
            sleep=lambda seconds: None,
            log=self.lines.append,
            poweroff=self.fake_poweroff,
        )
        options.update(overrides)
        return tg.ThermalGuard(**options)

    def reset(self, **overrides):
        self.guard = self.make_guard(**overrides)
        return self.guard

    @property
    def cap_active(self):
        return self.guard.cap_active

    @property
    def last_zones(self):
        return self.guard.last_zones

    @property
    def last_stats(self):
        return self.guard.last_stats

    def fake_poweroff(self):
        self.poweroffs.append(self.now)
        return True

    def zone(self, index, zone_type, temp_c=None, raw=None, make_type=True,
             make_temp=True):
        directory = self.sys / ("class/thermal/thermal_zone%d" % index)
        directory.mkdir(parents=True, exist_ok=True)
        if make_type:
            (directory / "type").write_text(zone_type + "\n", encoding="utf-8")
        if make_temp:
            value = raw if raw is not None else str(int(round(temp_c * 1000)))
            (directory / "temp").write_text(str(value) + "\n", encoding="utf-8")
        return directory

    def set_temp(self, index, temp_c):
        (self.sys / ("class/thermal/thermal_zone%d/temp" % index)).write_text(
            str(int(round(temp_c * 1000))) + "\n", encoding="utf-8")

    def policy(self, index, maximum, minimum, scaling_min=None,
               frequencies=None):
        directory = self.sys / ("devices/system/cpu/cpufreq/policy%d" % index)
        directory.mkdir(parents=True)
        (directory / "scaling_max_freq").write_text(str(maximum) + "\n",
                                                    encoding="utf-8")
        (directory / "cpuinfo_min_freq").write_text(str(minimum) + "\n",
                                                    encoding="utf-8")
        if scaling_min is not None:
            (directory / "scaling_min_freq").write_text(str(scaling_min) + "\n",
                                                        encoding="utf-8")
        if frequencies is not None:
            (directory / "scaling_available_frequencies").write_text(
                " ".join(str(value) for value in frequencies) + "\n",
                encoding="utf-8")
        return directory

    def max_freq(self, index=0):
        path = (self.sys / ("devices/system/cpu/cpufreq/policy%d/scaling_max_freq"
                            % index))
        return int(path.read_text(encoding="utf-8").strip())

    def tick(self, advance=0.0):
        self.now += advance
        return self.guard.tick(self.now)

    def snapshot(self):
        return {str(path.relative_to(self.sys)): path.read_bytes()
                for path in self.sys.rglob("*") if path.is_file()}


@unittest.skipIf(sys.platform == "win32", "fake sysfs runtime tests need a POSIX host")
class ThermalGuardRuntime(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fz-thermal-guard-")
        self.addCleanup(self.tmp.cleanup)
        self.h = Harness(self.tmp.name)

    def test_stage1_needs_two_samples_then_steps_down_one_level(self):
        self.h.zone(0, "cpu0-0-top-thermal", 90.0)
        self.h.policy(0, 2800000, 400000,
                      frequencies=[2800000, 2600000, 2400000, 400000])
        self.h.tick()
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.state.exists())
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2600000)
        self.assertTrue(self.h.state.exists())
        saved = json.loads(self.h.state.read_text(encoding="utf-8"))
        self.assertEqual(saved["policies"][
            str(self.h.sys / "devices/system/cpu/cpufreq/policy0/scaling_max_freq")
        ]["max_freq"], "2800000")
        self.assertTrue(any("stage 1 active" in line for line in self.h.lines))
        self.assertTrue(any("(step 1, level 2600000 kHz)" in line
                            for line in self.h.lines))

    def test_stage1_steps_down_one_level_per_poll_while_hot(self):
        self.h.zone(0, "cpuss0-btm-thermal", 92.0)
        self.h.policy(0, 2800000, 400000,
                      frequencies=[2800000, 2600000, 2400000, 2200000, 400000])
        self.h.tick()
        self.h.tick(2)  # trigger, step 1
        self.assertEqual(self.h.max_freq(), 2600000)
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2400000)
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2200000)
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 400000)  # the floor, then stop
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 400000)

    def test_fast_step_moves_four_levels_at_93_c(self):
        self.h.zone(0, "cpu0-0-top-thermal", 93.0)
        self.h.policy(0, 2800000, 400000,
                      frequencies=[2800000, 2600000, 2400000, 2200000,
                                   2000000, 1800000, 400000])
        self.h.tick()
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2000000)
        self.assertTrue(any("(step 4, level 2000000 kHz, fast)" in line
                            for line in self.h.lines))

    def test_below_fast_step_moves_one_level(self):
        self.h.zone(0, "cpu0-0-top-thermal", 91.0)
        self.h.policy(0, 2800000, 400000,
                      frequencies=[2800000, 2600000, 2400000, 2200000,
                                   2000000, 1800000, 400000])
        self.h.tick()
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2600000)
        self.assertFalse(any("fast" in line for line in self.h.lines))

    def test_fast_step_respects_the_floor(self):
        self.h.zone(0, "cpu0-0-top-thermal", 93.0)
        self.h.policy(0, 2800000, 400000,
                      frequencies=[2800000, 2600000, 2400000, 400000])
        self.h.tick()
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 400000)
        self.assertTrue(any("(step 3, level 400000 kHz, fast)" in line
                            for line in self.h.lines))

    def test_fast_step_fallback_without_a_list(self):
        self.h.zone(0, "cpu0-0-top-thermal", 93.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 1456000)
        self.assertTrue(any("(step 4, level 1456000 kHz, fast)" in line
                            for line in self.h.lines))

    def test_stage1_waits_for_the_configured_sample_count(self):
        self.h.config = tg.Config(stage1_samples=4, stage1_temp_c=90.0, release_temp_c=82.0, fast_step_temp_c=93.0)
        self.h.reset()
        self.h.zone(0, "cpuss0-btm-thermal", 92.0)
        self.h.policy(0, 2600000, 300000,
                      frequencies=[2600000, 2300000, 300000])
        for _ in range(3):
            self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2600000)
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2300000)

    def test_a_capped_policy_that_goes_back_up_is_capped_again(self):
        self.h.zone(0, "cpu0-0-top-thermal", 92.0)
        directory = self.h.policy(0, 2800000, 400000,
                                  frequencies=[2800000, 2600000, 2400000,
                                               400000])
        self.h.tick()
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2600000)
        (directory / "scaling_max_freq").write_text("2800000\n", encoding="utf-8")
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2600000)
        self.h.guard.release_cap("test")
        self.assertEqual(self.h.max_freq(), 2800000)

    def test_a_poweroff_without_an_answer_keeps_the_hold_and_asks_again(self):
        attempts = []
        self.h.guard = self.h.make_guard(
            poweroff=lambda: attempts.append(self.h.now))
        self.h.zone(0, "pm8550-thermal", 106.0)
        self.h.policy(0, 2800000, 400000)
        for advance in (0, 5, 5):
            self.h.tick(advance)
        self.assertEqual(len(attempts), 1)
        self.assertTrue(json.loads(self.h.state.read_text(encoding="utf-8"))["hold"])
        self.h.guard.release_cap("guard stopping")
        self.assertEqual(self.h.max_freq(), 400000)
        self.h.tick(61)
        self.assertEqual(len(attempts), 2)

    def test_a_hold_without_an_answer_is_released_once_everything_cooled(self):
        attempts = []
        self.h.guard = self.h.make_guard(
            poweroff=lambda: attempts.append(self.h.now))
        self.h.zone(0, "pm8550-thermal", 106.0)
        self.h.zone(1, "cpu0-0-top-thermal", 40.0)
        self.h.policy(0, 2800000, 400000)
        for advance in (0, 5, 5):
            self.h.tick(advance)
        self.assertEqual(self.h.max_freq(), 400000)
        self.h.tick(5)
        self.h.tick(40)
        self.assertEqual(self.h.max_freq(), 400000)  # the PMIC zone is still at stage 2
        self.h.set_temp(0, 60.0)
        self.h.tick(5)
        self.h.tick(31)
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.state.exists())
        # hot again: the whole three-sample confirmation starts over
        self.h.set_temp(0, 106.0)
        self.h.tick(61)
        self.h.tick(5)
        self.assertEqual(len(attempts), 1)
        self.h.tick(5)
        self.assertEqual(len(attempts), 2)

    def test_one_cool_sample_during_the_retry_wait_restarts_the_count(self):
        attempts = []
        self.h.guard = self.h.make_guard(
            poweroff=lambda: attempts.append(self.h.now))
        self.h.zone(0, "pm8550-thermal", 106.0)
        self.h.policy(0, 2800000, 400000)
        for advance in (0, 5, 5):
            self.h.tick(advance)
        self.h.set_temp(0, 60.0)
        self.h.tick(5)
        self.h.set_temp(0, 106.0)
        self.h.tick(61)
        self.assertEqual(len(attempts), 1)

    def test_an_accepted_poweroff_keeps_the_cap_even_when_cool(self):
        self.h.zone(0, "pm8550-thermal", 106.0)
        self.h.zone(1, "cpu0-0-top-thermal", 40.0)
        self.h.policy(0, 2800000, 400000)
        for advance in (0, 5, 5):
            self.h.tick(advance)
        self.assertEqual(len(self.h.poweroffs), 1)
        self.h.set_temp(0, 40.0)
        for _ in range(4):
            self.h.tick(31)
        self.assertEqual(self.h.max_freq(), 400000)

    def test_a_missing_cpu_zone_is_logged_once(self):
        self.h.zone(0, "pm8550-thermal", 50.0)
        for _ in range(5):
            self.h.tick(5)
        self.assertEqual(sum("no CPU zone" in line for line in self.h.lines), 1)

    def test_below_stage1_never_caps(self):
        self.h.zone(0, "cpu1-0-top-thermal", 89.9)
        self.h.policy(0, 2600000, 300000)
        for _ in range(20):
            self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2600000)
        self.assertFalse(self.h.cap_active)

    def test_hysteresis_steps_up_one_level_per_hold(self):
        self.h.zone(0, "cpu0-0-top-thermal", 92.0)
        self.h.policy(0, 3000000, 400000,
                      frequencies=[3000000, 2700000, 2400000, 2100000, 400000])
        self.h.tick()
        self.h.tick(2)  # trigger, step 1
        self.h.tick(2)  # step 2
        self.assertEqual(self.h.max_freq(), 2400000)
        self.h.set_temp(0, 81.0)
        self.h.tick(2)
        self.h.tick(19)  # 19 s below 82 C
        self.assertEqual(self.h.max_freq(), 2400000)
        self.h.tick(1)  # 20 s: one level up
        self.assertEqual(self.h.max_freq(), 2700000)
        self.h.tick(20)  # another hold: back to the original and released
        self.assertEqual(self.h.max_freq(), 3000000)
        self.assertFalse(self.h.cap_active)
        self.assertFalse(self.h.state.exists())
        self.assertTrue(any("raised" in line and "(step 0, level 3000000 kHz)"
                            in line for line in self.h.lines))

    def test_one_cool_sample_does_not_step_up(self):
        self.h.zone(0, "cpu0-0-top-thermal", 92.0)
        self.h.policy(0, 3000000, 400000,
                      frequencies=[3000000, 2700000, 2400000, 2100000, 400000])
        self.h.tick()
        self.h.tick(2)  # trigger, step 1
        self.h.tick(2)  # step 2
        self.assertEqual(self.h.max_freq(), 2400000)
        self.h.set_temp(0, 81.0)
        self.h.tick(19)  # one cool sample, still inside the hold
        self.h.set_temp(0, 92.0)
        self.h.tick(2)  # hot again: step down, no step up
        self.assertEqual(self.h.max_freq(), 2100000)

    def test_release_restores_the_exact_previous_value(self):
        self.h.zone(0, "cpu0-1-btm-thermal", 92.0)
        self.h.policy(0, 2833000, 400000,
                      frequencies=[2833000, 2500000, 400000])
        self.h.tick()
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2500000)
        self.h.guard.release_cap("test")
        self.assertEqual(self.h.max_freq(), 2833000)
        self.assertFalse(self.h.state.exists())

    def test_missing_frequency_list_uses_percentage_steps(self):
        self.h.zone(0, "cpu0-0-top-thermal", 92.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2464000)  # 12 percent of the maximum
        self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 2128000)

    def test_step_down_never_goes_below_the_floor(self):
        self.h.zone(0, "cpu0-0-top-thermal", 92.0)
        self.h.policy(0, 2800000, 400000, scaling_min=800000,
                      frequencies=[2800000, 2000000, 1600000, 1200000,
                                   800000, 400000])
        self.h.tick()
        for _ in range(10):
            self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 800000)
        self.h.guard.release_cap("test")
        self.assertEqual(self.h.max_freq(), 2800000)

    def test_stop_after_sigterm_releases_the_cap(self):
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()  # first sample, not capped yet
        self.h.guard.sleep = lambda seconds: self.h.guard.request_stop()
        self.assertEqual(self.h.guard.run(), 0)
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.state.exists())

    def test_leftover_state_is_restored_before_a_restart(self):
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()
        self.h.tick(2)
        self.assertLess(self.h.max_freq(), 2800000)
        self.h.reset()  # new process after a crash: same sysfs and state file
        self.h.guard.restore_leftover_cap()
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.state.exists())

    def test_cli_restore_is_the_execstoppost_path(self):
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()
        self.h.tick(2)
        environment = dict(os.environ, FZ_THERMAL_SYSFS=str(self.h.sys),
                           FZ_THERMAL_STATE=str(self.h.state),
                           PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--restore"],
                                capture_output=True, text=True, env=environment)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.state.exists())

    def test_no_cpufreq_logs_once_and_keeps_running(self):
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.tick()
        self.h.tick(5)
        self.h.tick(10)
        self.assertEqual(sum("no cpufreq" in line for line in self.h.lines), 1)
        self.assertFalse(self.h.state.exists())

    def test_no_cpufreq_still_allows_stage2(self):
        self.h.zone(0, "cpu0-0-top-thermal", 106.0)
        self.h.tick()
        self.h.tick(5)
        self.h.tick(10)
        self.assertEqual(len(self.h.poweroffs), 1)

    def test_cpuinfo_min_above_current_maximum_is_never_raised(self):
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.policy(0, 300000, 400000)
        self.h.tick()
        self.h.tick(5)
        self.assertEqual(self.h.max_freq(), 300000)
        self.assertFalse(self.h.cap_active)
        self.assertTrue(any("not raising it" in line for line in self.h.lines))

    def test_cap_never_goes_below_either_minimum_without_a_list(self):
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.policy(0, 2800000, 400000, scaling_min=800000)
        self.h.tick()
        for _ in range(15):
            self.h.tick(2)
        self.assertEqual(self.h.max_freq(), 800000)
        self.h.guard.release_cap("test")
        self.assertEqual(self.h.max_freq(), 2800000)

    def test_bad_and_unreadable_zone_values_are_ignored(self):
        self.h.zone(0, "cpu0-0-top-thermal", raw="-40000")
        self.h.zone(1, "cpu0-1-top-thermal", raw="150000")
        self.h.zone(2, "cpu0-2-top-thermal", raw="garbage")
        self.h.zone(3, "cpu0-3-top-thermal", make_temp=False)
        self.h.zone(4, "cpuss0-top-thermal", 40.0)
        self.h.tick()
        self.assertEqual(len(self.h.last_zones), 1)
        self.assertEqual(self.h.last_stats["nonsense"], 2)
        self.assertEqual(self.h.last_stats["unreadable"], 2)

    def test_no_readable_zone_logs_once_then_recovers(self):
        self.h.zone(0, "cpu0-0-top-thermal", raw="150000")
        self.h.tick()
        self.h.tick(5)
        self.assertEqual(sum("no readable thermal zones" in line
                             for line in self.h.lines), 1)
        self.h.set_temp(0, 40.0)
        self.h.tick(10)
        self.assertTrue(any("readable again" in line for line in self.h.lines))

    def test_stage2_needs_three_samples_and_powers_off(self):
        self.h.zone(0, "cpuss1-top-thermal", 104.9)
        self.h.tick()
        self.h.tick(5)
        self.assertEqual(len(self.h.poweroffs), 0)
        self.h.set_temp(0, 105.0)
        self.h.tick(10)
        self.h.tick(15)
        self.assertEqual(len(self.h.poweroffs), 0)
        self.h.tick(20)
        self.assertEqual(len(self.h.poweroffs), 1)
        self.assertTrue(any("EMERGENCY stage 2" in line for line in self.h.lines))
        self.assertIn("EMERGENCY stage 2",
                      self.h.kmsg.read_text(encoding="utf-8"))

    def test_stage2_counter_resets_when_the_zone_cools(self):
        self.h.zone(0, "cpuss1-top-thermal", 105.0)
        self.h.tick()
        self.h.tick(5)
        self.h.set_temp(0, 90.0)
        self.h.tick(10)
        self.h.set_temp(0, 105.0)
        self.h.tick(15)
        self.h.tick(20)
        self.assertEqual(len(self.h.poweroffs), 0)

    def test_stage2_caps_without_stage1_and_holds_before_poweroff(self):
        self.h.zone(0, "pm8550-thermal", 106.0)
        self.h.policy(0, 2800000, 400000)
        holds_seen = []

        def record_poweroff():
            state = json.loads(self.h.state.read_text(encoding="utf-8"))
            holds_seen.append(state["hold"])
            self.h.poweroffs.append(self.h.now)
            return True

        self.h.guard = self.h.make_guard(poweroff=record_poweroff)
        self.h.tick()
        self.h.tick(5)
        self.h.tick(10)
        self.assertEqual(len(self.h.poweroffs), 1)
        self.assertEqual(holds_seen, [True])
        self.assertEqual(self.h.max_freq(), 400000)
        state = json.loads(self.h.state.read_text(encoding="utf-8"))
        self.assertTrue(state["hold"])
        saved_path = str(self.h.sys / "devices/system/cpu/cpufreq/policy0/"
                        "scaling_max_freq")
        self.assertEqual(state["policies"][saved_path]["max_freq"], "2800000")

        self.h.guard.release_cap("guard stopping")
        self.assertEqual(self.h.max_freq(), 400000)
        environment = dict(os.environ, FZ_THERMAL_SYSFS=str(self.h.sys),
                           FZ_THERMAL_STATE=str(self.h.state),
                           PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--restore"],
                                capture_output=True, text=True, env=environment)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.h.max_freq(), 400000)
        self.assertTrue(self.h.state.exists())

        # a new guard in the same boot (the poweroff did not finish) keeps the cap
        # and releases it only after the CPU zones have been cool long enough
        self.h.reset()
        self.h.guard.restore_leftover_cap()
        self.assertEqual(self.h.max_freq(), 400000)
        self.assertTrue(json.loads(self.h.state.read_text(encoding="utf-8"))["hold"])
        # stopping (or crashing) before it cooled must not restore full speed
        self.h.guard.release_cap("guard stopping")
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--restore"],
                                capture_output=True, text=True, env=environment)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.h.max_freq(), 400000)
        self.h.set_temp(0, 40.0)
        self.h.zone(1, "cpu0-0-top-thermal", 40.0)
        self.h.tick(5)
        self.assertEqual(self.h.max_freq(), 400000)
        self.h.tick(30)
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.state.exists())

    def test_stage2_keeps_values_saved_by_stage1(self):
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()
        self.h.tick(5)
        self.assertLess(self.h.max_freq(), 2800000)
        self.h.zone(1, "pm8550-thermal", 106.0)
        self.h.tick(10)
        self.h.tick(15)
        self.h.tick(20)
        self.assertEqual(len(self.h.poweroffs), 1)
        state = json.loads(self.h.state.read_text(encoding="utf-8"))
        self.assertTrue(state["hold"])
        saved_path = str(self.h.sys / "devices/system/cpu/cpufreq/policy0/"
                        "scaling_max_freq")
        self.assertEqual(state["policies"][saved_path]["max_freq"], "2800000")

    def test_stage2_poweroff_failure_clears_the_hold(self):
        attempts = []

        def failing_poweroff():
            attempts.append(self.h.now)
            return False

        self.h.guard = self.h.make_guard(poweroff=failing_poweroff)
        self.h.zone(0, "pm8550-thermal", 106.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()
        self.h.tick(5)
        self.h.tick(10)
        self.assertEqual(len(attempts), 1)
        self.assertEqual(self.h.max_freq(), 400000)
        state = json.loads(self.h.state.read_text(encoding="utf-8"))
        self.assertFalse(state["hold"])
        self.h.guard.release_cap("guard stopping")
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.state.exists())

    def test_invalid_config_runs_with_defaults_and_logs_journal_and_kmsg(self):
        bad = Path(self.h.root) / "bad.conf"
        bad.write_text("poll_seconds = 60\n", encoding="utf-8")
        environment = mock.patch.dict(os.environ, {
            "FZ_THERMAL_SYSFS": str(self.h.sys),
            "FZ_THERMAL_STATE": str(self.h.state),
            "FZ_THERMAL_KMSG": str(self.h.kmsg),
        })
        with environment, mock.patch.object(tg.ThermalGuard, "run",
                                            return_value=0) as run:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                code = tg.main(["--config", str(bad)])
        self.assertEqual(code, 0)
        run.assert_called_once()
        self.assertIn("outside the safe range", output.getvalue())
        self.assertIn("using built-in defaults", output.getvalue())
        self.assertIn("outside the safe range",
                      self.h.kmsg.read_text(encoding="utf-8"))
        self.assertIn("using built-in defaults",
                      self.h.kmsg.read_text(encoding="utf-8"))

    def test_status_with_invalid_config_prints_error_then_defaults(self):
        bad = Path(self.h.root) / "bad.conf"
        bad.write_text("poll_seconds = 60\n", encoding="utf-8")
        environment = dict(os.environ, FZ_THERMAL_SYSFS=str(self.h.sys),
                           FZ_THERMAL_CONFIG=str(bad),
                           FZ_THERMAL_STATE=str(self.h.state),
                           PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--status"],
                                capture_output=True, text=True, env=environment)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("outside the safe range", result.stdout)
        self.assertIn("using built-in defaults", result.stdout)
        self.assertIn("stage 1 83 C", result.stdout)

    def test_pmic_zone_never_throttles_but_counts_for_stage2(self):
        self.h.zone(0, "pm8550-thermal", 96.0)
        self.h.policy(0, 2800000, 400000)
        for now in (0, 5, 10):
            self.h.now = now
            self.h.tick()
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.cap_active)
        self.h.zone(1, "cpu0-0-top-thermal", 40.0)
        self.h.set_temp(0, 125.0)  # a coarse PMIC stage jump is possible
        for advance in (5, 5, 5):
            self.h.tick(advance)
        self.assertEqual(len(self.h.poweroffs), 1)
        self.assertTrue(any("PMIC temp-alarm" in line for line in self.h.lines))

    def test_dry_run_writes_nothing(self):
        self.h.dry_run = True
        self.h.guard = self.h.make_guard()
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()
        self.h.tick(5)
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertFalse(self.h.state.exists())
        self.assertTrue(any("dry run: would cap" in line for line in self.h.lines))

    def test_dry_run_stage2_does_not_power_off_or_write_kmsg(self):
        self.h.dry_run = True
        self.h.guard = self.h.make_guard()
        self.h.zone(0, "pm8550-thermal", 106.0)
        self.h.policy(0, 2800000, 400000)
        self.h.tick()
        self.h.tick(5)
        self.h.tick(10)
        self.assertEqual(len(self.h.poweroffs), 0)
        self.assertFalse(self.h.kmsg.exists())
        self.assertFalse(self.h.state.exists())
        self.assertEqual(self.h.max_freq(), 2800000)
        self.assertTrue(any("dry run: would also write" in line
                            for line in self.h.lines))

    def test_nothing_outside_scaling_max_freq_is_written(self):
        self.h.zone(0, "cpu0-0-top-thermal", 96.0)
        self.h.zone(1, "cpuss1-btm-thermal", 50.0)
        self.h.policy(0, 2800000, 400000)
        self.h.policy(1, 2600000, 300000)
        before = self.h.snapshot()
        self.h.tick()
        self.h.tick(5)
        after = self.h.snapshot()
        changed = {name for name in before
                   if before[name] != after.get(name)}
        self.assertEqual(changed, {
            "devices/system/cpu/cpufreq/policy0/scaling_max_freq",
            "devices/system/cpu/cpufreq/policy1/scaling_max_freq",
        })
        self.assertEqual(set(after), set(before))

    def test_summary_is_one_line_per_minute(self):
        self.h.zone(0, "cpu0-0-top-thermal", 41.2)
        for now in (0, 5, 55):
            self.h.now = now
            self.h.tick()
        self.assertEqual(sum("summary:" in line for line in self.h.lines), 0)
        self.h.now = 60
        self.h.tick()
        summaries = [line for line in self.h.lines if "summary:" in line]
        self.assertEqual(len(summaries), 1)
        self.assertIn("41.2 C", summaries[0])
        self.assertIn("cpu0-0-top-thermal", summaries[0])

    def test_status_prints_zone_and_maximum(self):
        self.h.zone(0, "cpu0-0-top-thermal", 41.2)
        self.h.policy(0, 2800000, 400000)
        environment = dict(os.environ, FZ_THERMAL_SYSFS=str(self.h.sys),
                           FZ_THERMAL_CONFIG=str(CONF),
                           FZ_THERMAL_STATE=str(self.h.state),
                           PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "--status"],
                                capture_output=True, text=True, env=environment)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("cpu0-0-top-thermal", result.stdout)
        self.assertIn("max: 41.2 C", result.stdout)
        self.assertIn("scaling_max_freq=2800000", result.stdout)


class ThermalGuardConfig(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory(prefix="fz-thermal-config-") as directory:
            path = Path(directory) / "thermal-guard.conf"
            path.write_text(text, encoding="utf-8")
            return tg.Config.load(str(path))

    def test_shipped_config_holds_the_documented_defaults(self):
        config = tg.Config.load(str(CONF))
        self.assertEqual(config, tg.Config())

    def test_missing_file_uses_defaults(self):
        self.assertEqual(tg.Config.load("/nonexistent/thermal-guard.conf"),
                         tg.Config())

    def test_stage2_cannot_be_raised_above_110(self):
        with self.assertRaises(tg.ConfigError):
            self.load("stage2_temp_c = 111\n")
        with self.assertRaises(tg.ConfigError):
            self.load("stage2_temp_c = 120\n")
        self.assertEqual(self.load("stage2_temp_c = 110\n").stage2_temp_c, 110.0)

    def test_thresholds_must_be_ordered(self):
        with self.assertRaises(tg.ConfigError):
            self.load("stage1_temp_c = 94\nstage2_temp_c = 93\n")
        with self.assertRaises(tg.ConfigError):
            self.load("release_temp_c = 92\nstage1_temp_c = 91\n")

    def test_stage1_trigger_must_stay_below_95(self):
        for text in ("stage1_temp_c = 95\n", "stage1_temp_c = 96\n"):
            with self.assertRaises(tg.ConfigError):
                self.load(text)
        self.assertEqual(self.load("stage1_temp_c = 94\n"
                                   "fast_step_temp_c = 94.5\n").stage1_temp_c,
                         94.0)

    def test_new_defaults_are_gradual(self):
        config = tg.Config()
        self.assertEqual(config.stage1_temp_c, 83.0)
        self.assertEqual(config.stage1_samples, 2)
        self.assertEqual(config.release_temp_c, 76.0)
        self.assertEqual(config.release_seconds, 20)
        self.assertEqual(config.fast_step_temp_c, 88.0)
        self.assertEqual(config.fast_step_levels, 4)
        self.assertEqual(config.poll_seconds, 2)
        self.assertEqual(config.stage2_temp_c, 105.0)
        self.assertEqual(config.stage2_samples, 3)

    def test_fast_step_settings_are_validated(self):
        for text in ("fast_step_temp_c = 83\n", "fast_step_temp_c = 82\n"):
            with self.assertRaises(tg.ConfigError):
                self.load(text)
        for text in ("fast_step_temp_c = 98\n", "fast_step_temp_c = 99\n"):
            with self.assertRaises(tg.ConfigError):
                self.load(text)
        with self.assertRaises(tg.ConfigError):
            self.load("stage2_temp_c = 96\nfast_step_temp_c = 96\n")
        self.assertEqual(self.load("fast_step_temp_c = 94\n").fast_step_temp_c,
                         94.0)
        for text in ("fast_step_levels = 0\n", "fast_step_levels = 13\n",
                     "fast_step_levels = 2.5\n"):
            with self.assertRaises(tg.ConfigError):
                self.load(text)
        self.assertEqual(self.load("fast_step_levels = 1\n").fast_step_levels,
                         1)
        self.assertEqual(self.load("fast_step_levels = 12\n").fast_step_levels,
                         12)

    def test_sample_and_time_bounds_are_enforced(self):
        for text in ("stage1_samples = 0\n", "stage2_samples = 31\n",
                     "release_seconds = 0\n", "poll_seconds = 16\n",
                     "poll_seconds = 60\n", "summary_seconds = 5\n",
                     "stage1_samples = 2.5\n"):
            with self.assertRaises(tg.ConfigError):
                self.load(text)
        self.assertEqual(self.load("poll_seconds = 15\n").poll_seconds, 15)

    def test_a_binary_file_or_an_absurd_number_is_a_config_error(self):
        with tempfile.TemporaryDirectory(prefix="fz-thermal-config-") as directory:
            path = Path(directory) / "thermal-guard.conf"
            path.write_bytes(b"\xff\xfe\x00garbage\n")
            with self.assertRaises(tg.ConfigError):
                tg.Config.load(str(path))
        for text in ("poll_seconds = " + "9" * 400 + "\n",
                     "stage1_samples = " + "9" * 5000 + "\n"):
            with self.assertRaises(tg.ConfigError):
                self.load(text)

    def test_malformed_and_unknown_settings_are_refused(self):
        for text in ("stage1_temp_c 95\n", "stage1_temp_c = hot\n",
                     "unknown_setting = 1\n", "poll_seconds = 5\n"
                     "poll_seconds = 5\n"):
            with self.assertRaises(tg.ConfigError):
                self.load(text)


class ThermalGuardWiring(unittest.TestCase):
    def test_service_restarts_restores_and_is_hardened_without_breaking_sysfs(self):
        text = UNIT.read_text(encoding="utf-8")
        self.assertIn("ExecStart=/usr/local/sbin/fz-thermal-guard", text)
        self.assertIn("ExecStopPost=/usr/local/sbin/fz-thermal-guard --restore", text)
        self.assertIn("Restart=on-failure", text)
        self.assertIn("OOMScoreAdjust=-900", text)
        self.assertIn("PrivateNetwork=yes", text)
        self.assertIn("NoNewPrivileges=yes", text)
        self.assertIn("RuntimeDirectory=froodzos", text)
        directives = "\n".join(line for line in text.splitlines()
                               if not line.lstrip().startswith("#"))
        self.assertNotIn("ProtectKernelTunables=yes", directives)
        self.assertNotIn("ProtectKernelLogs=yes", directives)
        self.assertNotIn("PrivateDevices=yes", directives)
        self.assertNotIn("ProtectClock=yes", directives)
        self.assertNotIn("Nice=19", directives)
        self.assertNotIn("IOSchedulingClass=idle", directives)
        self.assertNotIn("DeviceAllow=", directives)
        self.assertIn("WantedBy=multi-user.target", text)

    def test_build_installs_config_library_script_and_enables_the_unit(self):
        build = BUILD.read_text(encoding="utf-8")
        for name in ("usr/local/sbin/fz-thermal-guard",
                     "usr/local/lib/fz-thermal-guard/fz_thermal_guard.py",
                     "etc/froodzos/thermal-guard.conf",
                     "etc/systemd/system/fz-thermal-guard.service"):
            self.assertIn(name, build)
        self.assertIn("usr/local/sbin/fz-thermal-guard|", build)
        self.assertIn("multi-user.target.wants/fz-thermal-guard.service", build)

    def test_kernel_emergency_delay_is_ten_seconds(self):
        lines = KERNEL.read_text(encoding="utf-8").splitlines()
        self.assertIn("CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS=10000", lines)
        self.assertNotIn("CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS=0", lines)

    def test_guard_source_never_touches_cooling_ec_hwmon_or_remoteproc(self):
        source = (LIB / "fz_thermal_guard.py").read_text(encoding="utf-8")
        for forbidden in ("cooling_device", "/sys/class/hwmon", "ec_sys",
                          "/dev/ec", "/sys/class/remoteproc", "remoteproc/state",
                          "power/control"):
            self.assertNotIn(forbidden, source)
        self.assertIn("scaling_max_freq", source)

    def test_docs_tell_the_fan_limit_and_the_one_laptop_command(self):
        text = DOC.read_text(encoding="utf-8")
        self.assertIn("fan", text.lower())
        self.assertIn("fz-thermal-guard --status", text)
        self.assertIn("10000", text)
        self.assertIn("PMIC", text)

    def test_script_and_library_have_lf_and_a_shebang(self):
        for path in (SCRIPT, LIB / "fz_thermal_guard.py"):
            data = path.read_bytes()
            self.assertNotIn(b"\r", data)
            self.assertTrue(data.startswith(b"#!/usr/bin/env python3"))


if __name__ == "__main__":
    unittest.main()
