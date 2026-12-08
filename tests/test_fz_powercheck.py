#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-powercheck: fake sysfs, stubbed commands and the opt-in load cleanup."""
import importlib.machinery
import importlib.util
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


if __name__ == "__main__":
    unittest.main()
