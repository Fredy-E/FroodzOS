#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-powercheck: fake sysfs, stubbed commands and the opt-in load cleanup."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import multiprocessing
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin/fz-powercheck"
LOADER = importlib.machinery.SourceFileLoader("fz_powercheck", str(TOOL))
SPEC = importlib.util.spec_from_loader("fz_powercheck", LOADER)
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["fz_powercheck"] = MOD
LOADER.exec_module(MOD)

CPU_TYPES = (
    "cpu0-0-btm-thermal", "cpu0-0-top-thermal", "cpu0-1-btm-thermal", "cpu0-1-top-thermal",
    "cpu0-2-btm-thermal", "cpu0-2-top-thermal", "cpu0-3-btm-thermal", "cpu0-3-top-thermal",
    "cpu1-0-btm-thermal", "cpu1-0-top-thermal", "cpu1-1-btm-thermal", "cpu1-1-top-thermal",
    "cpu1-2-btm-thermal", "cpu1-2-top-thermal", "cpu1-3-btm-thermal", "cpu1-3-top-thermal",
    "cpuss0-btm-thermal", "cpuss0-top-thermal", "cpuss1-btm-thermal", "cpuss1-top-thermal",
)
OTHER_TYPES = ("aoss0-thermal", "aoss1-thermal", "mem-thermal", "video-thermal",
               "pm8550-thermal", "pm8550ve-2-thermal", "pmc8380-3-thermal", "pmc8380-4-thermal",
               "pmc8380-5-thermal", "pm8550ve-8-thermal", "pm8550ve-9-thermal", "pm8010-thermal")


@unittest.skipIf(sys.platform == "win32", "fake sysfs and process-group cleanup need Linux")
class PowerCheck(unittest.TestCase):
    def setUp(self):
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        self.temp = tempfile.TemporaryDirectory(prefix="fz-powercheck-test-")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.base = base
        self.thermal = base / "thermal"
        self.power = base / "power_supply"
        self.cpu = base / "cpu"
        self.block = base / "block"
        self.dev = base / "dev"
        for path in (self.thermal, self.power, self.cpu, self.block, self.dev):
            path.mkdir()
        self.patches = [
            mock.patch.object(MOD, "THERMAL_ROOT", str(self.thermal)),
            mock.patch.object(MOD, "POWER_SUPPLY_ROOT", str(self.power)),
            mock.patch.object(MOD, "CPU_ROOT", str(self.cpu)),
            mock.patch.object(MOD, "CPFREQ_ROOT", str(self.cpu / "cpufreq")),
            mock.patch.object(MOD, "BLOCK_ROOT", str(self.block)),
            mock.patch.object(MOD, "DEV_ROOT", str(self.dev)),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.make_power()
        self.make_cpu()
        self.make_disk()
        self.make_thermal()

    def make_power(self):
        battery = self.power / "BAT0"
        battery.mkdir()
        (battery / "type").write_text("Battery\n")
        (battery / "capacity").write_text("80\n")
        (battery / "status").write_text("Discharging\n")
        ac = self.power / "AC"
        ac.mkdir()
        (ac / "type").write_text("Mains\n")
        (ac / "online").write_text("1\n")

    def make_cpu(self):
        policy = self.cpu / "cpufreq" / "policy0"
        policy.mkdir(parents=True)
        (policy / "scaling_driver").write_text("cpufreq-dt\n")
        (policy / "scaling_governor").write_text("schedutil\n")
        (policy / "scaling_cur_freq").write_text("1800000\n")
        idle = self.cpu / "cpuidle"
        idle.mkdir()
        (idle / "current_driver").write_text("psci_idle\n")
        state = idle / "state0"
        state.mkdir()
        (state / "name").write_text("WFI\n")

    def make_policy(self, name="policy0", cpuinfo_max="2956800", scaling_max="2956800",
                    scaling_cur="1800000"):
        policy = self.cpu / "cpufreq" / name
        policy.mkdir(parents=True, exist_ok=True)
        for filename, value in (("cpuinfo_max_freq", cpuinfo_max),
                                ("scaling_max_freq", scaling_max),
                                ("scaling_cur_freq", scaling_cur)):
            if value is not None:
                (policy / filename).write_text(value + "\n")
        return policy

    def make_disk(self):
        disk = self.block / "nvme0n1"
        disk.mkdir()
        (disk / "ro").write_text("1\n")
        part = self.block / "nvme0n1p1"
        part.mkdir()
        (part / "ro").write_text("1\n")

    def make_thermal(self, types=CPU_TYPES + OTHER_TYPES, temp="45000", cpu_types=None):
        cpu_types = set(cpu_types) if cpu_types is not None else set(CPU_TYPES)
        for old in self.thermal.glob("thermal_zone*"):
            shutil.rmtree(old)
        for index, zone_type in enumerate(types):
            zone = self.thermal / ("thermal_zone%d" % index)
            zone.mkdir()
            (zone / "type").write_text(zone_type + "\n")
            (zone / "temp").write_text((temp if zone_type in cpu_types else "40000") + "\n")
            (zone / "trip_point_0_temp").write_text("115000\n")

    def make_cooling(self, count=2):
        for index in range(count):
            device = self.thermal / ("cooling_device%d" % index)
            device.mkdir()
            (device / "type").write_text("cpufreq\n")
            (device / "cur_state").write_text("0\n")
            (device / "max_state").write_text("8\n")

    def add_binding(self, zone_index, device_index):
        os.symlink("../cooling_device%d" % device_index,
                   self.thermal / ("thermal_zone%d" % zone_index) / ("cdev%d" % device_index))

    def status(self, cid):
        return [r for r in MOD.RESULTS if r["id"] == cid][-1]["status"]

    def test_battery_and_ac_are_read_from_fake_sysfs(self):
        MOD.check_battery()
        MOD.check_ac()
        self.assertEqual(self.status("battery"), "pass")
        self.assertIn("80%", MOD.RESULTS[-2]["detail"])
        self.assertEqual(self.status("ac"), "pass")

    def test_missing_battery_or_offline_ac_is_recorded(self):
        (self.power / "BAT0" / "capacity").write_text("not a number\n")
        (self.power / "AC" / "online").write_text("0\n")
        MOD.check_battery()
        MOD.check_ac()
        self.assertEqual(self.status("battery"), "fail")
        self.assertEqual(self.status("ac"), "info")

    def test_zero_capacity_is_not_readable(self):
        (self.power / "BAT0" / "capacity").write_text("0\n")
        MOD.check_battery()
        self.assertEqual(self.status("battery"), "fail")
        self.assertIn("no readable charge value", MOD.RESULTS[-1]["detail"])

    def test_energy_and_charge_counters_need_a_sane_full_value(self):
        battery = self.power / "BAT0"
        (battery / "capacity").write_text("bogus\n")
        (battery / "energy_now").write_text("5000000\n")
        (battery / "energy_full").write_text("0\n")
        MOD.check_battery()
        self.assertEqual(self.status("battery"), "fail")
        (battery / "energy_full").write_text("10000000\n")
        MOD.RESULTS.clear()
        MOD.check_battery()
        self.assertEqual(self.status("battery"), "pass")
        self.assertIn("50%", MOD.RESULTS[-1]["detail"])

    def test_cpufreq_and_cpuidle_read_the_driver(self):
        MOD.check_cpufreq()
        MOD.check_cpuidle()
        self.assertEqual(self.status("cpufreq"), "pass")
        self.assertEqual(self.status("cpuidle"), "pass")

    def test_no_cpuidle_driver_fails(self):
        (self.cpu / "cpuidle" / "current_driver").write_text("none\n")
        MOD.check_cpuidle()
        self.assertEqual(self.status("cpuidle"), "fail")

    def test_thirty_two_zones_are_all_recorded(self):
        MOD.check_thermal()
        self.assertEqual(self.status("thermal"), "pass")
        detail = MOD.RESULTS[-1]["detail"]
        self.assertIn("32 active zones", detail)
        self.assertIn("20 CPU/cpuss", detail)
        self.assertIn("PMIC 8", detail)
        zones = [r for r in MOD.RESULTS if r["id"] == "thermal-zones"][0]
        self.assertIn("pm8550-thermal", zones["detail"])
        self.assertIn("pmc8380-3-thermal", zones["detail"])

    def test_pmic_zone_names_are_the_real_regulator_names(self):
        self.assertTrue(MOD.is_pmic_zone("pm8550-thermal"))
        self.assertTrue(MOD.is_pmic_zone("pmc8380-5-thermal"))
        self.assertTrue(MOD.is_pmic_zone("pm8010-thermal"))
        self.assertFalse(MOD.is_pmic_zone("pmic0-thermal"))

    def test_nineteen_cpu_zones_fail_the_required_twenty(self):
        self.make_thermal(types=CPU_TYPES[:-1] + OTHER_TYPES)
        MOD.check_thermal()
        self.assertEqual(self.status("thermal"), "fail")
        self.assertIn("19 of 20", MOD.RESULTS[-1]["detail"])

    def test_cooling_devices_and_zone_bindings_are_listed(self):
        self.make_cooling()
        self.add_binding(0, 1)
        MOD.check_cooling()
        self.assertEqual(self.status("cooling"), "pass")
        detail = MOD.RESULTS[-1]["detail"]
        self.assertIn("cooling_device0 type=cpufreq cur=0 max=8", detail)
        self.assertIn("cooling_device1 type=cpufreq cur=0 max=8", detail)
        self.assertIn("thermal_zone0=cdev1->cooling_device1", detail)

    def test_thermal_run_includes_the_cooling_inventory(self):
        self.make_cooling()
        MOD.main(["--thermal", "--no-report"])
        self.assertEqual(self.status("cooling"), "pass")

    def test_unreadable_cooling_values_are_named_not_zero(self):
        self.make_cooling(count=1)
        (self.thermal / "cooling_device0" / "cur_state").unlink()
        (self.thermal / "cooling_device0" / "max_state").unlink()
        MOD.check_cooling()
        detail = MOD.RESULTS[-1]["detail"]
        self.assertIn("cooling_device0 type=cpufreq cur=unreadable max=unreadable", detail)
        self.assertNotIn("cur=0", detail)
        self.assertNotEqual(self.status("cooling"), "fail")

    def test_no_cooling_devices_is_info_and_never_fails(self):
        MOD.check_cooling()
        self.assertEqual(self.status("cooling"), "info")
        self.assertIn("no cooling_device", MOD.RESULTS[-1]["detail"])
        self.assertEqual(MOD.fz_diag.verdict(MOD.RESULTS)[0], "PASS")

    def test_many_identical_cooling_devices_are_summarised(self):
        self.make_cooling(count=12)
        MOD.check_cooling()
        detail = MOD.RESULTS[-1]["detail"]
        self.assertIn("12 x type=cpufreq cur=0 max=8", detail)
        self.assertEqual(detail.count("type=cpufreq"), 1)
        self.assertLess(len(detail), 300)

    def test_disk_requires_every_nvme_node_read_only(self):
        MOD.check_disk()
        self.assertEqual(self.status("disk"), "pass")
        (self.block / "nvme0n1p1" / "ro").write_text("0\n")
        MOD.RESULTS.clear()
        MOD.check_disk()
        self.assertEqual(self.status("disk"), "fail")
        self.assertIn("nvme0n1p1=rw", MOD.RESULTS[-1]["detail"])

    def test_disk_skips_without_nvme_when_it_is_not_required(self):
        for path in (self.block / "nvme0n1", self.block / "nvme0n1p1"):
            (path / "ro").unlink()
            path.rmdir()
        MOD.check_disk()
        self.assertEqual(self.status("disk"), "skip")

    def test_disk_fails_without_nvme_when_required(self):
        for path in (self.block / "nvme0n1", self.block / "nvme0n1p1"):
            (path / "ro").unlink()
            path.rmdir()
        MOD.check_disk(required=True)
        self.assertEqual(self.status("disk"), "fail")
        self.assertIn("no NVMe block device", MOD.RESULTS[-1]["detail"])

    def test_missing_nvme_fails_on_the_83n3_or_with_expect_disk(self):
        for path in (self.block / "nvme0n1", self.block / "nvme0n1p1"):
            (path / "ro").unlink()
            path.rmdir()
        with mock.patch.object(MOD.fz_diag, "board_name", return_value="83N3"):
            MOD.main(["--disk", "--no-report"])
        self.assertEqual(self.status("disk"), "fail")
        MOD.RESULTS.clear()
        MOD.main(["--disk", "--expect-disk", "--no-report"])
        self.assertEqual(self.status("disk"), "fail")

    def test_disk_falls_back_to_blockdev_only_when_sysfs_flag_is_missing(self):
        (self.block / "nvme0n1p1" / "ro").unlink()
        calls = []

        def fake_run(argv, timeout=30):
            calls.append(argv)
            return 0, "1"

        with mock.patch.object(MOD.fz_diag, "run", fake_run):
            MOD.check_disk()
        self.assertEqual(self.status("disk"), "pass")
        self.assertEqual(calls, [["blockdev", "--getro", os.path.join(str(self.dev), "nvme0n1p1")]])

    def test_dev_fallback_ignores_nvme_nodes_that_are_not_block_devices(self):
        for path in (self.block / "nvme0n1", self.block / "nvme0n1p1"):
            (path / "ro").unlink()
            path.rmdir()
        for name in ("nvme0", "nvme-fabrics"):
            (self.dev / name).write_text("")
        MOD.check_disk()
        self.assertEqual(self.status("disk"), "skip")
        MOD.RESULTS.clear()
        MOD.check_disk(required=True)
        self.assertEqual(self.status("disk"), "fail")
        self.assertIn("no NVMe block device", MOD.RESULTS[-1]["detail"])

    def test_dev_fallback_finds_nvme_block_device_names(self):
        for path in (self.block / "nvme0n1", self.block / "nvme0n1p1"):
            (path / "ro").unlink()
            path.rmdir()
        for name in ("nvme0", "nvme0n1", "nvme0n1p2"):
            (self.dev / name).write_text("")
        with mock.patch.object(MOD.fz_diag, "run", lambda argv, timeout=30: (0, "1")):
            MOD.check_disk()
        self.assertEqual(self.status("disk"), "pass")
        self.assertEqual(MOD.RESULTS[-1]["detail"], "nvme0n1=ro, nvme0n1p2=ro")

    def assert_no_load_children(self):
        names = [child.name for child in multiprocessing.active_children()]
        self.assertFalse([name for name in names if str(name).startswith("fz-powercheck-load")], names)

    def test_a_short_load_passes_and_leaves_no_workers(self):
        info = MOD.run_load(minutes=0.003, abort_c=95, workers=1, interval=0.01)
        self.assertIn("completed", info["stopped"])
        self.assertGreaterEqual(info["samples"], 1)
        self.assertEqual(self.status("load"), "pass")
        self.assert_no_load_children()

    def test_load_aborts_at_or_above_the_limit_and_stops_workers(self):
        for zone in self.thermal.iterdir():
            (zone / "temp").write_text("96000\n")
        info = MOD.run_load(minutes=1, abort_c=95, workers=2, interval=0.01)
        self.assertIn("abort", info["stopped"])
        self.assertGreaterEqual(info["max_c"], 95)
        self.assertEqual(self.status("load"), "fail")
        self.assert_no_load_children()

    def test_load_does_not_start_without_a_readable_zone(self):
        for zone in self.thermal.iterdir():
            (zone / "temp").write_text("bogus\n")
        info = MOD.run_load(minutes=0.01, abort_c=95, workers=1)
        self.assertEqual(info["workers"], 0)
        self.assertEqual(self.status("load"), "fail")
        self.assert_no_load_children()

    def test_load_does_not_start_with_nineteen_cpu_zones(self):
        self.make_thermal(types=CPU_TYPES[:-1] + OTHER_TYPES)
        info = MOD.run_load(minutes=0.01, abort_c=95, workers=1)
        self.assertEqual(info["workers"], 0)
        self.assertIn("not started", info["stopped"])
        self.assertEqual(self.status("load"), "fail")
        self.assert_no_load_children()

    def test_a_cpu_zone_dropping_mid_run_fails_the_load(self):
        real_sleep = time.sleep
        calls = []

        def sleep_and_drop(seconds):
            if not calls:
                (self.thermal / "thermal_zone0" / "temp").unlink()
            calls.append(seconds)
            real_sleep(0.001)

        with mock.patch.object(MOD.time, "sleep", sleep_and_drop):
            info = MOD.run_load(minutes=1, abort_c=95, workers=1, interval=0.01)
        self.assertIn("required CPU/cpuss zones readable during load", info["stopped"])
        self.assertEqual(self.status("load"), "fail")
        self.assert_no_load_children()

    def test_load_records_no_guard_cap_when_scaling_max_is_the_hardware_max(self):
        self.make_policy()
        info = MOD.run_load(minutes=0.003, abort_c=95, workers=1, interval=0.01)
        cap = info["cpufreq_cap"][0]
        self.assertEqual(cap["policy"], "policy0")
        self.assertEqual(cap["cpuinfo_max_khz"], 2956800)
        self.assertEqual(cap["min_scaling_max_khz"], 2956800)
        self.assertEqual(cap["last_scaling_max_khz"], 2956800)
        self.assertEqual(cap["capped_samples"], 0)
        self.assertIsNone(cap["first_capped_s"])
        self.assertIn("no cap seen", MOD.RESULTS[-1]["detail"])
        self.assertEqual(self.status("load"), "pass")
        self.assert_no_load_children()

    def test_load_records_when_the_guard_caps_a_policy(self):
        capped = self.make_policy()
        self.make_policy("policy4")
        real_sleep = time.sleep
        calls = []

        def sleep_and_cap(seconds):
            calls.append(seconds)
            if len(calls) == 1:
                (capped / "scaling_max_freq").write_text("710400\n")
            elif len(calls) == 2:
                for zone in self.thermal.iterdir():
                    (zone / "temp").write_text("96000\n")
            real_sleep(0.02)

        with mock.patch.object(MOD.time, "sleep", sleep_and_cap):
            info = MOD.run_load(minutes=1, abort_c=95, workers=1, interval=0.01)
        rows = {row["policy"]: row for row in info["cpufreq_cap"]}
        self.assertEqual(rows["policy0"]["samples"], 3)
        self.assertEqual(rows["policy0"]["capped_samples"], 2)
        self.assertEqual(rows["policy0"]["min_scaling_max_khz"], 710400)
        self.assertEqual(rows["policy0"]["last_scaling_max_khz"], 710400)
        self.assertIsNotNone(rows["policy0"]["first_capped_s"])
        self.assertEqual(rows["policy4"]["capped_samples"], 0)
        detail = MOD.RESULTS[-1]["detail"]
        self.assertIn("policy0 min 710400/2956800 kHz in 2 of 3 samples", detail)
        self.assertIn("policy4 not capped", detail)
        self.assertEqual(self.status("load"), "fail")
        self.assert_no_load_children()

    def test_load_records_unreadable_cpufreq_files_as_null_and_still_passes(self):
        info = MOD.run_load(minutes=0.003, abort_c=95, workers=1, interval=0.01)
        cap = info["cpufreq_cap"][0]
        self.assertIsNone(cap["cpuinfo_max_khz"])
        self.assertIsNone(cap["min_scaling_max_khz"])
        self.assertIsNone(cap["last_scaling_max_khz"])
        self.assertIsNone(cap["first_capped_s"])
        self.assertEqual(cap["samples"], 0)
        self.assertGreaterEqual(cap["unreadable_samples"], 1)
        self.assertIn("policy0 unreadable", MOD.RESULTS[-1]["detail"])
        self.assertEqual(self.status("load"), "pass")
        self.assert_no_load_children()

    def test_load_compares_with_the_start_value_when_cpuinfo_max_is_missing(self):
        self.make_policy(cpuinfo_max=None)
        info = MOD.run_load(minutes=0.003, abort_c=95, workers=1, interval=0.01)
        cap = info["cpufreq_cap"][0]
        self.assertIsNone(cap["cpuinfo_max_khz"])
        self.assertEqual(cap["start_scaling_max_khz"], 2956800)
        self.assertEqual(cap["min_scaling_max_khz"], 2956800)
        self.assertEqual(cap["capped_samples"], 0)
        self.assertIn("no cap seen", MOD.RESULTS[-1]["detail"])
        self.assertEqual(self.status("load"), "pass")
        self.assert_no_load_children()

    def test_a_normal_limit_below_the_boost_maximum_is_not_a_cap(self):
        # boost-capable CPUs can run with scaling_max_freq below cpuinfo_max_freq before the guard acts
        self.make_policy(cpuinfo_max="3417600", scaling_max="2956800")
        info = MOD.run_load(minutes=0.003, abort_c=95, workers=1, interval=0.01)
        cap = info["cpufreq_cap"][0]
        self.assertEqual(cap["start_scaling_max_khz"], 2956800)
        self.assertEqual(cap["capped_samples"], 0)
        self.assertIn("no cap seen", MOD.RESULTS[-1]["detail"])
        self.assert_no_load_children()

    def test_load_is_refused_inside_the_desktop_because_its_80_c_stop_would_end_the_session(self):
        with mock.patch.object(MOD.fz_diag, "desktop_thermal_stop_active", return_value=True), \
                mock.patch.object(MOD, "run_load") as run_load:
            MOD.main(["--load", "--no-report"])
        run_load.assert_not_called()
        self.assertEqual(self.status("load"), "fail")
        detail = [r for r in MOD.RESULTS if r["id"] == "load"][0]["detail"]
        self.assertIn("not started", detail)
        self.assertIn("80 C", detail)
        self.assertIn("text-console", detail)

    def test_allow_desktop_stop_lets_the_load_start_inside_the_desktop(self):
        with mock.patch.object(MOD.fz_diag, "desktop_thermal_stop_active", return_value=True), \
                mock.patch.object(MOD, "run_load", return_value={"stopped": "completed"}) as run_load:
            MOD.main(["--load", "--allow-desktop-stop", "--no-report"])
        run_load.assert_called_once()

    def test_load_starts_normally_when_the_desktop_stop_is_not_active(self):
        with mock.patch.object(MOD.fz_diag, "desktop_thermal_stop_active", return_value=False), \
                mock.patch.object(MOD, "run_load", return_value={"stopped": "completed"}) as run_load:
            MOD.main(["--load", "--no-report"])
        run_load.assert_called_once()

    def test_the_read_only_checks_never_look_at_the_desktop_stop(self):
        with mock.patch.object(MOD.fz_diag, "desktop_thermal_stop_active") as probe:
            MOD.main(["--ac", "--no-report"])
        probe.assert_not_called()

    def test_abort_temperature_is_clamped_to_100_c(self):
        info = MOD.run_load(minutes=0.003, abort_c=250, workers=1, interval=0.01)
        self.assertEqual(info["abort_c"], 100.0)
        self.assertIn("abort 100.0 C", MOD.RESULTS[-1]["detail"])
        self.assertEqual(self.status("load"), "pass")

    def test_worker_exits_when_the_parent_pid_does_not_match(self):
        if "fork" not in multiprocessing.get_all_start_methods():
            self.skipTest("fork start method is required")
        context = multiprocessing.get_context("fork")
        proc = context.Process(target=MOD.busy_worker, args=(context.Event(), 999999999), daemon=True)
        proc.start()
        proc.join(5)
        self.assertFalse(proc.is_alive())
        self.assertEqual(proc.exitcode, 0)

    def test_ctrl_c_stops_workers_and_records_a_failure(self):
        with mock.patch.object(MOD.time, "sleep", side_effect=KeyboardInterrupt):
            info = MOD.run_load(minutes=1, abort_c=95, workers=2, interval=0.01)
        self.assertIn("Ctrl-C", info["stopped"])
        self.assertEqual(self.status("load"), "fail")
        self.assert_no_load_children()

    def test_a_long_load_shows_its_progress_on_stderr(self):
        err = io.StringIO()
        with mock.patch.object(MOD, "PROGRESS_SECONDS", 0.0), contextlib.redirect_stderr(err):
            MOD.run_load(minutes=0.003, abort_c=95, workers=1, interval=0.01)
        self.assertIn("Load test running: 0 of 0.003 min, now ", err.getvalue())
        self.assertIn("power button would end the test", err.getvalue())

    def test_an_interrupted_load_records_how_long_it_ran(self):
        with mock.patch.object(MOD.time, "sleep", side_effect=MOD.LoadStop("signal 15")):
            info = MOD.run_load(minutes=1, abort_c=95, workers=1, interval=0.01)
        self.assertRegex(info["stopped"], r"^interrupted \(signal 15\) after \d+\.\d min$")
        self.assertIsNotNone(info["max_c"])

    def test_only_the_first_stop_signal_interrupts(self):
        with mock.patch.object(MOD, "_STOP_SEEN", []):
            with self.assertRaises(MOD.LoadStop):
                MOD._raise_load_stop(15, None)
            MOD._raise_load_stop(15, None)

    def test_ctrl_c_report_honours_the_report_directory(self):
        with tempfile.TemporaryDirectory(prefix="fz-powercheck-interrupt-") as out, \
                mock.patch.object(MOD, "main", side_effect=KeyboardInterrupt):
            rc = MOD.run(["--report-dir", out])
            reports = list(Path(out).glob("fz-powercheck-*.json"))
            self.assertEqual(len(reports), 1)
            body = json.loads(reports[0].read_text(encoding="utf-8"))
        self.assertEqual(rc, 130)
        self.assertEqual([r for r in body["results"] if r["id"] == "interrupt"][0]["status"], "fail")

    def test_sigterm_stop_report_honours_the_report_directory(self):
        with tempfile.TemporaryDirectory(prefix="fz-powercheck-sigterm-") as out, \
                mock.patch.object(MOD, "main", side_effect=MOD.LoadStop("signal 15")):
            rc = MOD.run(["--report-dir", out])
            reports = list(Path(out).glob("fz-powercheck-*.json"))
            self.assertEqual(len(reports), 1)
            body = json.loads(reports[0].read_text(encoding="utf-8"))
        self.assertEqual(rc, 130)
        interrupt = [r for r in body["results"] if r["id"] == "interrupt"][0]
        self.assertEqual(interrupt["status"], "fail")
        self.assertIn("signal 15", interrupt["detail"])

    def test_crash_report_honours_the_report_directory(self):
        with tempfile.TemporaryDirectory(prefix="fz-powercheck-crash-") as out, \
                mock.patch.object(MOD, "main", side_effect=RuntimeError("boom")):
            rc = MOD.run(["--report-dir", out])
            reports = list(Path(out).glob("fz-powercheck-*.json"))
            self.assertEqual(len(reports), 1)
            body = json.loads(reports[0].read_text(encoding="utf-8"))
        self.assertEqual(rc, 1)
        self.assertEqual([r for r in body["results"] if r["id"] == "crash"][0]["status"], "fail")

    def test_report_names_cover_every_result(self):
        MOD.check_battery()
        MOD.check_ac()
        MOD.check_cpufreq()
        MOD.check_cpuidle()
        MOD.check_thermal()
        MOD.check_disk()
        with tempfile.TemporaryDirectory(prefix="fz-powercheck-report-") as out:
            written = MOD.fz_diag.write_reports("fz-powercheck", MOD.RESULTS, [out], time.time())
            self.assertEqual(written, [out])
            reports = sorted(Path(out).glob("fz-powercheck-*.json"))
            self.assertEqual(len(reports), 1)
            body = json.loads(reports[0].read_text(encoding="utf-8"))
            ids = {item["id"] for item in body["results"]}
            for want in ("battery", "ac", "cpufreq", "cpuidle", "thermal", "thermal-zones", "disk"):
                self.assertIn(want, ids)
            self.assertTrue(Path(out).glob("fz-powercheck-*.txt"))
            self.assertEqual(list(Path(out).glob(".*.tmp-*")), [])

    def test_reports_call_fsync(self):
        with tempfile.TemporaryDirectory(prefix="fz-powercheck-fsync-") as out, \
                mock.patch.object(MOD.fz_diag.os, "fsync") as fsync:
            MOD.fz_diag.write_reports("fz-powercheck", [{"id": "x", "title": "X", "status": "pass", "detail": ""}],
                                      [out], time.time())
        self.assertGreaterEqual(fsync.call_count, 2)

    def test_command_line_writes_a_json_and_text_report(self):
        with tempfile.TemporaryDirectory(prefix="fz-powercheck-cli-") as out:
            env = dict(os.environ, FZ_POWERCHECK_THERMAL=str(self.thermal),
                       FZ_POWERCHECK_POWER_SUPPLY=str(self.power), FZ_POWERCHECK_CPU=str(self.cpu),
                       FZ_POWERCHECK_BLOCK=str(self.block))
            proc = subprocess.run([sys.executable, str(TOOL), "--battery", "--ac", "--cpu", "--thermal",
                                   "--disk", "--report-dir", out], capture_output=True, text=True,
                                  env=env, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(len(list(Path(out).glob("fz-powercheck-*.json"))), 1)
            self.assertEqual(len(list(Path(out).glob("fz-powercheck-*.txt"))), 1)


class DeviceChecks(unittest.TestCase):
    """Fake sysfs trees for the 0.4 device checks: kernel backstop, Bluetooth, keys, camera, video."""

    def setUp(self):
        MOD.RESULTS.clear()
        self.addCleanup(MOD.RESULTS.clear)
        self.temp = tempfile.TemporaryDirectory(prefix="fz-powercheck-device-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.bluetooth = self.base / "bluetooth"
        self.rfkill = self.base / "rfkill"
        self.input = self.base / "input"
        self.video = self.base / "video4linux"
        self.dev = self.base / "dev"
        self.bin = self.base / "bin"
        self.pin = self.base / "kernel-backstop"
        for path in (self.bluetooth, self.rfkill, self.input, self.video, self.dev, self.bin):
            path.mkdir()
        self.patches = [
            mock.patch.object(MOD, "BLUETOOTH_ROOT", str(self.bluetooth)),
            mock.patch.object(MOD, "RFKILL_ROOT", str(self.rfkill)),
            mock.patch.object(MOD, "INPUT_ROOT", str(self.input)),
            mock.patch.object(MOD, "VIDEO_ROOT", str(self.video)),
            mock.patch.object(MOD, "DEV_ROOT", str(self.dev)),
            mock.patch.object(MOD, "KERNEL_BACKSTOP_FILE", str(self.pin)),
            mock.patch.object(MOD, "running_uname_version", return_value="test-kernel-v1"),
            mock.patch.object(MOD, "BLUEZ_UNIT", str(self.base / "bluetooth.service")),
            mock.patch.object(MOD, "which", return_value=None),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)

    def status(self, cid):
        return [r for r in MOD.RESULTS if r["id"] == cid][-1]["status"]

    def detail(self, cid):
        return [r for r in MOD.RESULTS if r["id"] == cid][-1]["detail"]

    def write_pin(self, version="test-kernel-v1", delay="10000", path=None):
        path = path or self.pin
        path.write_text("uname_version=%s\nthermal_emergency_poweroff_delay_ms=%s\n" % (version, delay))
        return path

    def make_adapter(self, name="hci0"):
        (self.bluetooth / name).mkdir()

    def make_rfkill(self, soft="0", hard="0", name="rfkill0", kind="bluetooth"):
        path = self.rfkill / name
        path.mkdir()
        (path / "type").write_text(kind + "\n")
        if soft is not None:
            (path / "soft").write_text(soft + "\n")
        if hard is not None:
            (path / "hard").write_text(hard + "\n")

    def make_keymap(self, device, codes, name=None):
        words = [0] * (max(codes) // 64 + 1)
        for code in codes:
            words[code // 64] |= 1 << (code % 64)
        path = self.input / device / "capabilities"
        path.mkdir(parents=True)
        (self.input / device / "name").write_text((name or device) + "\n")
        (path / "key").write_text(" ".join("%x" % word for word in reversed(words)) + "\n")

    def make_video(self, node="video0", name="Integrated Camera", dev=True):
        path = self.video / node
        path.mkdir()
        (path / "name").write_text(name + "\n")
        if dev:
            (self.dev / node).write_text("")

    # -- pinned rebuilt-kernel backstop -----------------------------------------------------------

    def test_backstop_without_a_pin_is_info_and_shows_the_running_kernel(self):
        MOD.check_kernel_backstop()
        self.assertEqual(self.status("kernel-backstop"), "info")
        self.assertIn("no pinned file", self.detail("kernel-backstop"))
        self.assertIn("test-kernel-v1", self.detail("kernel-backstop"))
        self.write_pin()
        MOD.RESULTS.clear()
        MOD.check_kernel_backstop()
        self.assertEqual(self.status("kernel-backstop"), "info")
        self.assertIn("10000", self.detail("kernel-backstop"))
        self.assertIn("test-kernel-v1", self.detail("kernel-backstop"))

    def test_backstop_passes_only_when_pin_and_running_kernel_match(self):
        self.write_pin()
        MOD.check_kernel_backstop(expect=True)
        self.assertEqual(self.status("kernel-backstop"), "pass")
        self.assertIn("the pinned rebuilt kernel is running", self.detail("kernel-backstop"))
        self.assertIn("no forced power-off was exercised", self.detail("kernel-backstop"))

    def test_backstop_missing_pin_fails_when_expected(self):
        MOD.check_kernel_backstop(expect=True)
        self.assertEqual(self.status("kernel-backstop"), "fail")
        self.assertIn("this image has no pinned backstop kernel", self.detail("kernel-backstop"))

    def test_backstop_mismatched_running_kernel_fails(self):
        self.write_pin(version="some-other-kernel-v2")
        MOD.check_kernel_backstop(expect=True)
        self.assertEqual(self.status("kernel-backstop"), "fail")
        self.assertIn("the running kernel is not the pinned one", self.detail("kernel-backstop"))

    def test_backstop_pin_with_another_delay_fails(self):
        self.write_pin(delay="0")
        MOD.check_kernel_backstop(expect=True)
        self.assertEqual(self.status("kernel-backstop"), "fail")
        self.assertIn("thermal_emergency_poweroff_delay_ms=10000", self.detail("kernel-backstop"))
        MOD.RESULTS.clear()
        self.write_pin(delay="5000")
        MOD.check_kernel_backstop(expect=True)
        self.assertEqual(self.status("kernel-backstop"), "fail")

    def test_backstop_unreadable_or_malformed_pin_fails_when_expected(self):
        self.pin.write_text("malformed pin line\n")
        MOD.check_kernel_backstop(expect=True)
        self.assertEqual(self.status("kernel-backstop"), "fail")
        self.assertIn("this image has no pinned backstop kernel", self.detail("kernel-backstop"))
        MOD.RESULTS.clear()
        self.write_pin(version="")
        MOD.check_kernel_backstop(expect=True)
        self.assertEqual(self.status("kernel-backstop"), "fail")
        self.assertIn("the running kernel is not the pinned one", self.detail("kernel-backstop"))

    def test_backstop_file_and_running_version_overrides(self):
        override = self.base / "other-kernel-backstop"
        self.write_pin(path=override)
        with mock.patch.object(MOD, "KERNEL_BACKSTOP_FILE", str(override)), \
                mock.patch.object(MOD, "running_uname_version", return_value="test-kernel-v1"):
            MOD.check_kernel_backstop(expect=True)
        self.assertEqual(self.status("kernel-backstop"), "pass")
        self.assertIn(str(override), self.detail("kernel-backstop"))

    # -- Bluetooth --------------------------------------------------------------------------------

    def fake_bluetooth_run(self, service="active", scan_output="", scan_rc=0):
        calls = []

        def run(argv, timeout=30):
            calls.append(argv)
            if argv[0] == "systemctl":
                return 0, service
            return scan_rc, scan_output

        return calls, run

    def test_bluetooth_without_adapter_is_skip_not_pass(self):
        MOD.check_bluetooth()
        self.assertEqual(self.status("bluetooth"), "skip")
        self.assertIn("no Bluetooth adapter", self.detail("bluetooth"))

    def test_bluetooth_without_bluez_is_skip_with_the_reason(self):
        self.make_adapter()
        with mock.patch.object(MOD, "bluez_installed", return_value=False):
            MOD.check_bluetooth()
        self.assertEqual(self.status("bluetooth"), "skip")
        self.assertIn("bluez", self.detail("bluetooth"))

    def test_bluetooth_adapter_rfkill_and_service_pass_and_scan_is_info(self):
        self.make_adapter()
        self.make_rfkill()
        device = ":".join(["0A"] * 6)  # built here so no MAC-shaped literal sits in the source
        calls, run = self.fake_bluetooth_run(scan_output="[\x1b[0;92mNEW\x1b[0m] Device %s Camera\n" % device)
        with mock.patch.object(MOD, "bluez_installed", return_value=True), \
                mock.patch.object(MOD, "which", return_value="/usr/bin/bluetoothctl"), \
                mock.patch.object(MOD.fz_diag, "run", side_effect=run):
            MOD.check_bluetooth()
        self.assertEqual(self.status("bluetooth"), "pass")
        self.assertIn("bluetooth service active", self.detail("bluetooth"))
        self.assertEqual(self.status("bluetooth-scan"), "info")
        self.assertIn("1 device(s)", self.detail("bluetooth-scan"))
        self.assertEqual(calls[0], ["systemctl", "is-active", "bluetooth"])
        self.assertEqual(calls[1][0], "timeout")

    def test_bluetooth_blocked_by_soft_or_hard_rfkill_fails(self):
        self.make_adapter()
        self.make_rfkill(soft="1")
        with mock.patch.object(MOD, "bluez_installed", return_value=True):
            MOD.check_bluetooth()
        self.assertEqual(self.status("bluetooth"), "fail")
        self.assertIn("blocked rfkill", self.detail("bluetooth"))
        MOD.RESULTS.clear()
        self.make_rfkill(soft="0", hard="1", name="rfkill1")
        with mock.patch.object(MOD, "bluez_installed", return_value=True):
            MOD.check_bluetooth()
        self.assertEqual(self.status("bluetooth"), "fail")

    def test_bluetooth_unreadable_rfkill_is_a_fail(self):
        self.make_adapter()
        self.make_rfkill(soft=None, hard=None)
        with mock.patch.object(MOD, "bluez_installed", return_value=True):
            MOD.check_bluetooth()
        self.assertEqual(self.status("bluetooth"), "fail")
        self.assertIn("rfkill state unreadable", self.detail("bluetooth"))

    def test_bluetooth_inactive_service_is_a_fail(self):
        self.make_adapter()
        self.make_rfkill()
        calls, run = self.fake_bluetooth_run(service="inactive")
        with mock.patch.object(MOD, "bluez_installed", return_value=True), \
                mock.patch.object(MOD.fz_diag, "run", side_effect=run):
            MOD.check_bluetooth()
        self.assertEqual(self.status("bluetooth"), "fail")
        self.assertIn("bluetooth service is inactive", self.detail("bluetooth"))

    # -- volume and mute keys ---------------------------------------------------------------------

    def test_volume_keys_pass_when_one_device_has_all_three(self):
        self.make_keymap("input0", (113, 114, 115), name="AT Translated Set 2 keyboard")
        MOD.check_volume_keys()
        self.assertEqual(self.status("volume-keys"), "pass")
        self.assertIn("AT Translated Set 2 keyboard", self.detail("volume-keys"))

    def test_volume_keys_fail_when_a_key_is_missing(self):
        self.make_keymap("input0", (113, 114))
        MOD.check_volume_keys()
        self.assertEqual(self.status("volume-keys"), "fail")
        found = self.detail("volume-keys").split("found: ")[-1]
        self.assertIn("KEY_MUTE", found)
        self.assertNotIn("KEY_VOLUMEUP", found)

    def test_volume_keys_skip_without_a_readable_bitmap(self):
        MOD.check_volume_keys()
        self.assertEqual(self.status("volume-keys"), "skip")
        self.make_keymap("input0", (113,))
        (self.input / "input0" / "capabilities" / "key").write_text("not a bitmap\n")
        MOD.RESULTS.clear()
        MOD.check_volume_keys()
        self.assertEqual(self.status("volume-keys"), "skip")

    def test_volume_keys_use_the_word_order_of_sysfs(self):
        # sysfs prints the most significant word first; the volume bits live in the second word
        self.make_keymap("input0", (113, 114, 115))
        self.assertEqual((self.input / "input0" / "capabilities" / "key").read_text(encoding="utf-8").strip(),
                         "e000000000000 0")
        self.assertTrue(MOD.has_key(MOD.key_bitmap(self.input / "input0" / "capabilities" / "key"), 113))
        self.assertTrue(MOD.has_key(MOD.key_bitmap(self.input / "input0" / "capabilities" / "key"), 115))
        self.assertFalse(MOD.has_key(MOD.key_bitmap(self.input / "input0" / "capabilities" / "key"), 116))

    # -- camera -----------------------------------------------------------------------------------

    def test_camera_without_a_node_is_skip(self):
        MOD.check_camera()
        self.assertEqual(self.status("camera"), "skip")
        self.assertIn("no video4linux node", self.detail("camera"))

    def test_camera_node_without_dev_node_is_skip(self):
        self.make_video(dev=False)
        MOD.check_camera()
        self.assertEqual(self.status("camera"), "skip")
        self.assertIn("no matching /dev/video", self.detail("camera"))

    def test_camera_node_without_a_capture_tool_is_info(self):
        self.make_video()
        MOD.check_camera()
        self.assertEqual(self.status("camera"), "info")
        self.assertIn("no frame was captured", self.detail("camera"))

    def test_camera_captures_one_frame_with_v4l2_ctl(self):
        self.make_video()
        calls = []

        def run(argv, timeout=30):
            calls.append(argv)
            return 0, ""

        with mock.patch.object(MOD, "which", side_effect=lambda name: "/usr/bin/v4l2-ctl"
                               if name == "v4l2-ctl" else None), \
                mock.patch.object(MOD.fz_diag, "run", side_effect=run):
            MOD.check_camera()
        self.assertEqual(self.status("camera"), "pass")
        self.assertEqual(calls[0][0], "v4l2-ctl")
        self.assertIn("--stream-count=1", calls[0])

    def test_camera_fails_when_the_frame_cannot_be_captured(self):
        self.make_video()
        with mock.patch.object(MOD, "which", side_effect=lambda name: "/usr/bin/ffmpeg"
                               if name == "ffmpeg" else None), \
                mock.patch.object(MOD.fz_diag, "run", return_value=(1, "device busy")):
            MOD.check_camera()
        self.assertEqual(self.status("camera"), "fail")
        self.assertIn("no frame could be captured", self.detail("camera"))

    def test_camera_tries_the_next_node_after_a_failure(self):
        self.make_video("video0", name="metadata", dev=True)
        self.make_video("video1", name="Integrated Camera", dev=True)
        answers = [(1, "metadata"), (0, "")]

        with mock.patch.object(MOD, "which", side_effect=lambda name: "/usr/bin/ffmpeg"
                               if name == "ffmpeg" else None), \
                mock.patch.object(MOD.fz_diag, "run", side_effect=lambda argv, timeout=30: answers.pop(0)):
            MOD.check_camera()
        self.assertEqual(self.status("camera"), "pass")
        self.assertIn("video1", self.detail("camera"))

    # -- software video decode --------------------------------------------------------------------

    def test_video_decode_without_a_decoder_is_skip(self):
        MOD.check_video_decode()
        self.assertEqual(self.status("video-decode"), "skip")
        self.assertIn("no decoder installed", self.detail("video-decode"))

    def test_video_decode_passes_on_exit_zero_and_uses_no_network(self):
        calls = []

        def run(argv, timeout=30):
            calls.append(argv)
            return 0, ""

        with mock.patch.object(MOD, "which", side_effect=lambda name: "/usr/bin/ffmpeg"
                               if name == "ffmpeg" else None), \
                mock.patch.object(MOD.fz_diag, "run", side_effect=run):
            MOD.check_video_decode()
        self.assertEqual(self.status("video-decode"), "pass")
        self.assertIn("testsrc=size=320x240:rate=15", calls[0])
        self.assertNotIn("http", " ".join(calls[0]).lower())

    def test_video_decode_fails_on_error_and_on_timeout(self):
        with mock.patch.object(MOD, "which", side_effect=lambda name: "/usr/bin/ffmpeg"
                               if name == "ffmpeg" else None), \
                mock.patch.object(MOD.fz_diag, "run", return_value=(1, "decode error")):
            MOD.check_video_decode()
        self.assertEqual(self.status("video-decode"), "fail")
        self.assertIn("decode error", self.detail("video-decode"))
        MOD.RESULTS.clear()
        with mock.patch.object(MOD, "which", side_effect=lambda name: "/usr/bin/ffmpeg"
                               if name == "ffmpeg" else None), \
                mock.patch.object(MOD.fz_diag, "run", return_value=(124, "timed out after 45 s")):
            MOD.check_video_decode()
        self.assertEqual(self.status("video-decode"), "fail")
        self.assertIn("did not finish within 45 s", self.detail("video-decode"))

    def test_video_decode_falls_back_to_gstreamer(self):
        with mock.patch.object(MOD, "which", side_effect=lambda name: "/usr/bin/gst-launch-1.0"
                               if name == "gst-launch-1.0" else None), \
                mock.patch.object(MOD.fz_diag, "run", return_value=(0, "")):
            MOD.check_video_decode()
        self.assertEqual(self.status("video-decode"), "pass")
        self.assertIn("gst-launch-1.0", self.detail("video-decode"))

    # -- environment overrides through the real command line -------------------------------------

    def test_command_line_env_overrides_reach_every_new_check(self):
        self.write_pin()
        self.make_keymap("input0", (113, 114, 115), name="AT keyboard")
        self.make_video()
        with tempfile.TemporaryDirectory(prefix="fz-powercheck-device-cli-") as out:
            env = dict(os.environ,
                       FZ_POWERCHECK_KERNEL_BACKSTOP=str(self.pin),
                       FZ_POWERCHECK_UNAME_VERSION="test-kernel-v1",
                       FZ_POWERCHECK_BLUETOOTH=str(self.bluetooth),
                       FZ_POWERCHECK_RFKILL=str(self.rfkill),
                       FZ_POWERCHECK_INPUT=str(self.input),
                       FZ_POWERCHECK_VIDEO=str(self.video),
                       FZ_POWERCHECK_DEV=str(self.dev),
                       FZ_POWERCHECK_BLUEZ_UNIT=str(self.base / "bluetooth.service"),
                       PATH=str(self.bin))
            proc = subprocess.run([sys.executable, str(TOOL), "--bluetooth", "--keys", "--camera", "--video",
                                   "--kernel-backstop", "--report-dir", out],
                                  capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            reports = sorted(Path(out).glob("fz-powercheck-*.json"))
            self.assertEqual(len(reports), 1)
            body = json.loads(reports[0].read_text(encoding="utf-8"))
        rows = {item["id"]: item["status"] for item in body["results"]}
        self.assertEqual(rows["kernel-backstop"], "info")
        self.assertEqual(rows["bluetooth"], "skip")
        self.assertEqual(rows["volume-keys"], "pass")
        self.assertEqual(rows["camera"], "info")
        self.assertEqual(rows["video-decode"], "skip")

    def test_expect_kernel_backstop_flag_runs_only_that_check(self):
        self.write_pin()
        with tempfile.TemporaryDirectory(prefix="fz-powercheck-backstop-cli-") as out:
            env = dict(os.environ, FZ_POWERCHECK_KERNEL_BACKSTOP=str(self.pin),
                       FZ_POWERCHECK_UNAME_VERSION="test-kernel-v1", PATH=str(self.bin))
            proc = subprocess.run([sys.executable, str(TOOL), "--expect-kernel-backstop", "--report-dir", out],
                                  capture_output=True, text=True, env=env, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            reports = sorted(Path(out).glob("fz-powercheck-*.json"))
            body = json.loads(reports[0].read_text(encoding="utf-8"))
        self.assertEqual([item["id"] for item in body["results"]], ["kernel-backstop"])
        self.assertEqual(body["results"][0]["status"], "pass")


if __name__ == "__main__":
    unittest.main()
