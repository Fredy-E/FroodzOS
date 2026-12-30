#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-fan: simulated-controller tests, no hardware and no real EC access."""
import contextlib
import ctypes
import errno
import importlib.machinery
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVL = ROOT / "builder/public-image/rootfs-overlay"
SCRIPT = OVL / "usr/local/sbin/fz-fan"
DOC = ROOT / "docs/FAN.md"

_loader = importlib.machinery.SourceFileLoader("fz_fan", str(SCRIPT))
_spec = importlib.util.spec_from_loader("fz_fan", _loader)
fz = importlib.util.module_from_spec(_spec)
sys.modules["fz_fan"] = fz
_loader.exec_module(fz)


class FakeBus:
    def __init__(self, rpm=2400, fail_giveback=0, fail_set=0,
                 bad_response=None, rpm_at=None):
        self.transfers = []
        self.rpm = rpm
        self.fail_giveback = fail_giveback
        self.fail_set = fail_set
        self.bad_response = bad_response
        self.rpm_at = rpm_at
        self.rpm_reads = 0

    def transfer(self, payload, read_length=0):
        data = bytes(payload)
        self.transfers.append((data, read_length))
        if data == fz.RPM_REQUEST and read_length == 3:
            self.rpm_reads += 1
            if self.bad_response is not None:
                return self.bad_response
            if self.rpm_at is not None:
                value = self.rpm_at.get(self.rpm_reads, self.rpm)
            else:
                value = self.rpm
            return bytes([2, value & 0xFF, (value >> 8) & 0xFF])
        if data == fz.GIVE_BACK:
            if self.fail_giveback > 0:
                self.fail_giveback -= 1
                raise OSError(errno.EIO, "simulated give-back failure")
            return b""
        if data.startswith(b"\x30\x01\x04\x07"):
            if self.fail_set > 0:
                self.fail_set -= 1
                raise OSError(errno.EIO, "simulated set failure")
            return b""
        raise AssertionError("unexpected EC transfer %r" % (data,))


class Harness:
    def __init__(self, root, *, dt_model=fz.DT_MODEL,
                 dmi_product=fz.DMI_PRODUCT, dmi_vendor="LENOVO",
                 bus_number=5, of_suffix=fz.EC_OF_PATH, driver_bound=False,
                 rpm=2400, guard_active=True, euid=0):
        self.root = Path(root)
        self.sys = self.root / "sys"
        self.dt = self.root / "dt"
        self.sys.mkdir(parents=True)
        self.dt.mkdir(parents=True)
        if dt_model is not None:
            (self.dt / "model").write_bytes(dt_model.encode() + b"\0")
        dmi = self.sys / "class/dmi/id"
        dmi.mkdir(parents=True)
        if dmi_product is not None:
            (dmi / "product_name").write_text(dmi_product + "\n",
                                              encoding="utf-8")
        if dmi_vendor is not None:
            (dmi / "sys_vendor").write_text(dmi_vendor + "\n",
                                            encoding="utf-8")
        self.devices = self.sys / "bus/i2c/devices"
        self.devices.mkdir(parents=True)
        self.controller = self.root / ("soc" + of_suffix)
        self.controller.mkdir(parents=True, exist_ok=True)
        if bus_number is not None:
            bus_dir = self.devices / ("i2c-%d" % bus_number)
            bus_dir.mkdir()
            os.symlink(self.controller, bus_dir / "of_node")
            if driver_bound:
                bound = self.devices / ("%d-0076" % bus_number)
                bound.mkdir()
                (bound / "driver").mkdir()
        self.thermal = self.sys / "class/thermal"
        self.thermal.mkdir(parents=True)
        self.zone(0, "cpu0-0-top-thermal", 52.0)
        self.zone(1, "cpuss0-btm-thermal", 45.0)
        self.bus = FakeBus(rpm=rpm)
        self.clock_now = 100.0
        self.sleep_calls = []
        self.sleep_actions = []
        self.result = self.root / "result.json"
        self.out = io.StringIO()
        self.err = io.StringIO()
        self.guard_active = guard_active
        self.euid = euid
        self.tool_override = {}

    def add_bus(self, number, controller=None):
        bus_dir = self.devices / ("i2c-%d" % number)
        bus_dir.mkdir()
        os.symlink(controller or self.controller, bus_dir / "of_node")

    def zone(self, index, zone_type, temp_c):
        directory = self.thermal / ("thermal_zone%d" % index)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "type").write_text(zone_type + "\n", encoding="utf-8")
        (directory / "temp").write_text(str(int(round(temp_c * 1000))) + "\n",
                                        encoding="utf-8")
        return directory

    def set_temp(self, index, temp_c):
        (self.thermal / ("thermal_zone%d/temp" % index)).write_text(
            str(int(round(temp_c * 1000))) + "\n", encoding="utf-8")

    def fake_sleep(self, seconds):
        self.sleep_calls.append(seconds)
        self.clock_now += seconds
        if self.sleep_actions:
            action = self.sleep_actions.pop(0)
            if callable(action):
                action()

    def tool(self, bus=None, **overrides):
        bus = self.bus if bus is None else bus
        options = dict(
            sys_root=str(self.sys),
            dt_root=str(self.dt),
            dev_dir=str(self.root / "dev"),
            ec=fz.EC(bus),
            guard_checker=lambda: (
                self.guard_active,
                "active" if self.guard_active
                else "fz-thermal-guard is not active (state 'inactive')"),
            euid=lambda: self.euid,
            clock=lambda: self.clock_now,
            sleep=self.fake_sleep,
            result_path=str(self.result),
            out=self.out,
            err=self.err,
        )
        options.update(overrides)
        options.update(self.tool_override)
        return fz.FanTool(**options)

    @property
    def writes(self):
        return [payload for payload, _ in self.bus.transfers]

    @property
    def last_write(self):
        return self.writes[-1] if self.bus.transfers else None


class FanAllowList(unittest.TestCase):
    def test_all_exact_commands_are_allowed(self):
        self.assertEqual(fz.checked_write(fz.RPM_REQUEST), b"\x22\x01")
        self.assertEqual(fz.checked_write(fz.GIVE_BACK),
                         b"\x30\x01\x04\x00\x00\x00\x00")
        for pwm in (75, 100, 160):
            expected = bytes([0x30, 0x01, 0x04, 0x07, 0x00, 0x00, pwm])
            self.assertEqual(fz.checked_write(expected), expected)
            self.assertEqual(fz.pwm_command(pwm), expected)

    def test_forbidden_commands_raise_in_the_allow_list(self):
        for bad in (
            b"\x20\x01\x02\x32\x00",
            b"\x20\x01",
            b"\x23\x01",
            b"\x23",
            b"\x28\x01\x00\x00",
            b"\x82\x01",
            b"\x82\x01\x11",
            b"\x0e",
            b"\x42\x01",
            b"\x30\x01\x04\x00\x00\x00\x00\x00",
            b"\x30\x01\x04\x00\x00\x00\x0a",
            b"\x30\x01\x04\x07\x00\x01\x64",
            b"\x30\x01\x04\x07\x00\x00\x4a",
            b"\x30\x01\x04\x07\x00\x00\xa1",
            b"\x30\x01\x04\x08\x00\x00\x64",
            b"",
        ):
            with self.subTest(payload=bad):
                with self.assertRaises(ValueError):
                    fz.checked_write(bad)

    def test_out_of_range_pwm_raises_before_the_bus_sees_it(self):
        bus = FakeBus()
        ec = fz.EC(bus)
        for pwm in (-1, 0, 74, 161, 255, 256, 100.0, True, None):
            with self.subTest(pwm=pwm):
                with self.assertRaises(ValueError):
                    ec.set_pwm(pwm)
                with self.assertRaises(ValueError):
                    fz.pwm_command(pwm)
        self.assertEqual(bus.transfers, [])

    def test_raw_forbidden_sequence_never_reaches_the_bus(self):
        bus = FakeBus()
        ec = fz.EC(bus)
        for bad in (b"\x20\x01\x02\x32\x00", b"\x23\x01", b"\x28\x01",
                    b"\x82\x01\x11"):
            with self.assertRaises(ValueError):
                ec._transfer(bad, 0)
        self.assertEqual(bus.transfers, [])

    @unittest.skipUnless(hasattr(os, "O_CLOEXEC"), "opens a Linux device node")
    def test_i2c_bus_rejects_forbidden_bytes_before_ioctl(self):
        calls = []
        bus = fz.I2CBus(
            "/dev/i2c-5",
            open_fn=lambda path, flags: 42,
            ioctl_fn=lambda fd, request, pointer: calls.append(
                (fd, request)) or 1,
            close_fn=lambda fd: None)
        for bad in (b"\x20\x01\x02\x32\x00", b"\x23\x01", b"\x28\x01",
                    b"\x82\x01\x11",
                    b"\x30\x01\x04\x07\x00\x00\x4a"):
            with self.subTest(payload=bad):
                with self.assertRaises(ValueError):
                    bus.transfer(bad, 0)
        self.assertEqual(calls, [])


@unittest.skipUnless(hasattr(os, "O_CLOEXEC"), "opens a Linux device node")
class FanI2CBus(unittest.TestCase):
    def test_rpm_read_uses_one_rdwr_ioctl_with_write_then_read(self):
        calls = []

        def fake_ioctl(fd, request, pointer):
            request_struct = ctypes.cast(
                pointer, ctypes.POINTER(fz._I2CRdwr)).contents
            messages = []
            for index in range(request_struct.count):
                message = request_struct.msgs[index]
                data = ctypes.string_at(message.buf, message.length)
                messages.append((message.addr, message.flags,
                                 message.length, data))
                if message.flags & fz.I2C_M_RD:
                    ctypes.memmove(message.buf, b"\x02\x60\x09", 3)
            calls.append((fd, request, request_struct.count, messages))
            return request_struct.count

        bus = fz.I2CBus(
            "/dev/i2c-5",
            open_fn=lambda path, flags: 42,
            ioctl_fn=fake_ioctl,
            close_fn=lambda fd: None)
        self.assertEqual(fz.EC(bus).read_rpm(), 2400)
        self.assertEqual(len(calls), 1)
        fd, request, count, messages = calls[0]
        self.assertEqual(fd, 42)
        self.assertEqual(request, 0x0707)
        self.assertEqual(count, 2)
        self.assertEqual(messages[0], (0x76, 0, 2, b"\x22\x01"))
        self.assertEqual(messages[1][:3], (0x76, fz.I2C_M_RD, 3))

    def test_pwm_and_give_back_are_single_write_messages(self):
        calls = []

        def fake_ioctl(fd, request, pointer):
            request_struct = ctypes.cast(
                pointer, ctypes.POINTER(fz._I2CRdwr)).contents
            message = request_struct.msgs[0]
            calls.append((fd, request, request_struct.count, message.addr,
                          message.flags, ctypes.string_at(message.buf,
                                                         message.length)))
            return request_struct.count

        bus = fz.I2CBus(
            "/dev/i2c-5",
            open_fn=lambda path, flags: 7,
            ioctl_fn=fake_ioctl,
            close_fn=lambda fd: None)
        ec = fz.EC(bus)
        ec.set_pwm(75)
        ec.give_back()
        self.assertEqual(calls[0], (7, 0x0707, 1, 0x76, 0,
                                    bytes([0x30, 1, 4, 7, 0, 0, 75])))
        self.assertEqual(calls[1], (7, 0x0707, 1, 0x76, 0,
                                    bytes([0x30, 1, 4, 0, 0, 0, 0])))

    def test_status_opens_dev_bus_and_writes_only_the_rpm_request(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory)
            opened = []
            write_bytes = []

            def fake_ioctl(fd, request, pointer):
                request_struct = ctypes.cast(
                    pointer, ctypes.POINTER(fz._I2CRdwr)).contents
                first = request_struct.msgs[0]
                write_bytes.append(ctypes.string_at(first.buf, first.length))
                second = request_struct.msgs[1]
                ctypes.memmove(second.buf, b"\x02\x60\x09", 3)
                return request_struct.count

            tool = fz.FanTool(
                sys_root=str(h.sys), dt_root=str(h.dt),
                dev_dir=str(h.root / "dev"),
                open_fn=lambda path, flags: opened.append(path) or 9,
                ioctl_fn=fake_ioctl,
                close_fn=lambda fd: None,
                guard_checker=lambda: (True, "active"),
                euid=lambda: 0, clock=lambda: h.clock_now,
                sleep=h.fake_sleep, result_path=str(h.result),
                out=h.out, err=h.err)
            self.assertEqual(tool.status(as_json=True), 0)
            self.assertEqual(opened, [str(h.root / "dev/i2c-5")])
            self.assertEqual(write_bytes, [b"\x22\x01"])
            data = json.loads(h.out.getvalue())
            self.assertTrue(data["ok"])
            self.assertEqual(data["rpm"], 2400)
            self.assertEqual(data["temp_c"], 52.0)
            self.assertEqual(data["bus"], 5)
            self.assertFalse(data["kernel_driver_bound"])


@unittest.skipIf(sys.platform == "win32", "fake sysfs tests need a POSIX host")
class FanStatus(unittest.TestCase):
    def test_only_the_0x22_read_is_sent_in_status(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory)
            tool = h.tool()
            self.assertEqual(tool.status(), 0)
            self.assertEqual(h.bus.transfers, [(b"\x22\x01", 3)])
            self.assertEqual(b"".join(h.writes), b"\x22\x01")
            self.assertEqual(h.last_write, b"\x22\x01")
            self.assertIn("Fan 1: 2400 RPM", h.out.getvalue())
            self.assertIn("Hottest: cpu0-0-top-thermal", h.out.getvalue())
            self.assertIn("52.0 C", h.out.getvalue())

    def test_status_json_reports_identity_fan_and_hottest_zone(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory)
            h.set_temp(0, 50.0)
            h.set_temp(1, 61.5)
            tool = h.tool()
            self.assertEqual(tool.status(as_json=True), 0)
            data = json.loads(h.out.getvalue())
            self.assertEqual(data["model"], fz.DT_MODEL)
            self.assertEqual(data["product"], "83N3")
            self.assertEqual(data["rpm"], 2400)
            self.assertEqual(data["temp_c"], 61.5)
            self.assertEqual(data["zone"], "thermal_zone1")
            self.assertEqual(data["zone_type"], "cpuss0-btm-thermal")
            self.assertTrue(data["ok"])
            self.assertEqual(h.bus.transfers, [(b"\x22\x01", 3)])

    def test_status_refuses_unconfirmed_or_wrong_identity(self):
        cases = [
            dict(dt_model="Some Other Laptop"),
            dict(dmi_product="83N2"),
            dict(dmi_vendor="ACME"),
            dict(dt_model=None, dmi_product=None),
        ]
        for kwargs in cases:
            with self.subTest(**kwargs):
                with tempfile.TemporaryDirectory(prefix="fz-fan-id-") as d:
                    h = Harness(d, **kwargs)
                    tool = h.tool()
                    self.assertEqual(tool.status(as_json=True), 2)
                    self.assertEqual(h.bus.transfers, [])
                    self.assertIn("refused", h.err.getvalue())
                    self.assertFalse(json.loads(h.out.getvalue())["ok"])

    def test_status_refuses_unknown_multiple_bus_or_bound_driver(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-bus-") as directory:
            h = Harness(directory, of_suffix="/other/controller")
            h.tool().status()
            self.assertEqual(h.bus.transfers, [])
            self.assertIn("no I2C bus has the EC controller path",
                          h.err.getvalue())
        for label, extra in (("multiple", True), ("driver", False)):
            with self.subTest(label=label):
                with tempfile.TemporaryDirectory(prefix="fz-fan-bus-") as d:
                    if label == "driver":
                        h = Harness(d, driver_bound=True)
                    else:
                        h = Harness(d)
                        h.add_bus(7)
                    self.assertEqual(h.tool().status(), 2)
                    self.assertEqual(h.bus.transfers, [])
                    self.assertIn("refused", h.err.getvalue())

    def test_status_refuses_uncertain_rpm_reply(self):
        for response in (b"\x03\x00\x00", b"\x02\x00", b"\x02\xe0\x4e"):
            with self.subTest(response=response):
                with tempfile.TemporaryDirectory(prefix="fz-fan-rpm-") as d:
                    h = Harness(d)
                    h.bus.bad_response = response
                    self.assertEqual(h.tool().status(), 2)
                    self.assertEqual(h.bus.transfers, [(b"\x22\x01", 3)])
                    self.assertIn("refused", h.err.getvalue())

    def test_status_refuses_when_no_temperature_zone_is_readable(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-temp-") as directory:
            h = Harness(directory)
            for directory_path in h.thermal.iterdir():
                for child in directory_path.iterdir():
                    child.unlink()
                directory_path.rmdir()
            self.assertEqual(h.tool().status(), 2)
            self.assertEqual(h.bus.transfers, [(b"\x22\x01", 3)])
            self.assertIn("no readable thermal zone", h.err.getvalue())


@unittest.skipIf(sys.platform == "win32", "fake sysfs tests need a POSIX host")
class FanTestRefusals(unittest.TestCase):
    def test_test_requires_root(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory, euid=1000)
            self.assertEqual(h.tool().test(100, 10), 2)
            self.assertEqual(h.bus.transfers, [])
            self.assertIn("test requires root", h.err.getvalue())
            result = json.loads(h.result.read_text(encoding="utf-8"))
            self.assertTrue(result["refused"])
            self.assertFalse(result["pass"])

    def test_out_of_range_pwm_or_seconds_is_refused_before_any_io(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory)
            tool = h.tool()
            for pwm, seconds in ((74, 10), (161, 10), (0, 10),
                                 (100, 9), (100, 121), (100.5, 10),
                                 (100, 10.0), (True, 10)):
                with self.subTest(pwm=pwm, seconds=seconds):
                    self.assertEqual(tool.test(pwm, seconds), 2)
                    self.assertEqual(h.bus.transfers, [])
                    result = json.loads(
                        h.result.read_text(encoding="utf-8"))
                    self.assertTrue(result["refused"])

    def test_identity_bus_and_driver_are_checked_before_any_ec_transfer(self):
        cases = [
            ("identity", dict(dt_model="Other Laptop")),
            ("bus", dict(of_suffix="/other/controller")),
            ("driver", dict(driver_bound=True)),
        ]
        for label, kwargs in cases:
            with self.subTest(label=label):
                with tempfile.TemporaryDirectory(prefix="fz-fan-") as d:
                    h = Harness(d, **kwargs)
                    self.assertEqual(h.tool().test(100, 10), 2)
                    self.assertEqual(h.bus.transfers, [])
                    self.assertIn("refused", h.err.getvalue())

    def test_refuses_when_thermal_guard_is_not_active(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory, guard_active=False)
            self.assertEqual(h.tool().test(100, 10), 2)
            self.assertEqual(h.bus.transfers, [])
            self.assertIn("not active", h.err.getvalue())
            result = json.loads(h.result.read_text(encoding="utf-8"))
            self.assertTrue(result["refused"])

    def test_guard_checker_queries_systemctl_is_active(self):
        class Completed:
            def __init__(self, code, stdout):
                self.returncode = code
                self.stdout = stdout

        seen = []

        def runner(command, **kwargs):
            seen.append(command)
            return Completed(0, "active\n")

        self.assertEqual(
            fz.check_thermal_guard("/bin/systemctl", runner=runner),
            (True, "active"))
        self.assertEqual(seen, [["/bin/systemctl", "is-active",
                                 "fz-thermal-guard"]])
        self.assertFalse(fz.check_thermal_guard(
            "/bin/systemctl", runner=lambda *a, **k: Completed(3,
                                                              "inactive\n"))[0])
        self.assertFalse(fz.check_thermal_guard(
            "/bin/systemctl", runner=lambda *a, **k: Completed(0, ""))[0])

        def broken(command, **kwargs):
            raise OSError("no systemctl")

        self.assertFalse(fz.check_thermal_guard("/bin/systemctl",
                                                runner=broken)[0])

    def test_refuses_uncertain_first_rpm_read(self):
        for response in (b"\x03\x00\x00", b"\x02", b"\x02\xe0\x4e"):
            with self.subTest(response=response):
                with tempfile.TemporaryDirectory(prefix="fz-fan-") as d:
                    h = Harness(d)
                    h.bus = FakeBus(bad_response=response)
                    self.assertEqual(h.tool().test(100, 10), 2)
                    self.assertEqual(h.bus.transfers, [(b"\x22\x01", 3)])
                    self.assertIn("first fan RPM read is not certain",
                                  h.err.getvalue())
                    self.assertTrue(json.loads(
                        h.result.read_text(encoding="utf-8"))["refused"])

    def test_refuses_at_or_above_70_c_without_writing_0x30(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory)
            h.set_temp(0, 70.0)
            self.assertEqual(h.tool().test(100, 10), 2)
            self.assertEqual(h.bus.transfers, [(b"\x22\x01", 3)])
            self.assertEqual(h.last_write, b"\x22\x01")
            self.assertIn("at or above 70 C", h.err.getvalue())
            self.assertTrue(json.loads(
                h.result.read_text(encoding="utf-8"))["refused"])

    def test_refuses_when_temperature_is_unreadable(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory)
            for zone in h.thermal.iterdir():
                for child in zone.iterdir():
                    child.unlink()
                zone.rmdir()
            self.assertEqual(h.tool().test(100, 10), 2)
            self.assertEqual(h.bus.transfers, [(b"\x22\x01", 3)])
            self.assertIn("not readable", h.err.getvalue())


class FanCli(unittest.TestCase):
    def test_test_without_yes_is_refused_before_any_tool(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(fz.main(["test"]), 2)
        self.assertIn("--yes", stderr.getvalue())

    def test_parser_defaults_and_options(self):
        args = fz.build_parser().parse_args(["test", "--yes"])
        self.assertEqual(args.pwm, 128)
        self.assertEqual(args.seconds, 60)
        self.assertEqual(args.result, fz.DEFAULT_RESULT)
        args = fz.build_parser().parse_args(
            ["test", "--yes", "--pwm", "75", "--seconds", "10",
             "--result", "/tmp/x.json"])
        self.assertEqual((args.pwm, args.seconds, args.result),
                         (75, 10, "/tmp/x.json"))
        args = fz.build_parser().parse_args(["status", "--json"])
        self.assertTrue(args.json)
        self.assertEqual(fz.build_parser().parse_args(["release"]).command,
                         "release")


@unittest.skipIf(sys.platform == "win32", "fake sysfs tests need a POSIX host")
class FanTestPaths(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="fz-fan-")
        self.addCleanup(self._tmp.cleanup)
        self.h = Harness(self._tmp.name)

    def result(self):
        return json.loads(self.h.result.read_text(encoding="utf-8"))

    def test_normal_end_sets_pwm_samples_and_returns_control(self):
        h = self.h
        self.assertEqual(h.tool().test(100, 10), 0, h.err.getvalue())
        self.assertTrue(h.out.getvalue().startswith("PASS:"))
        self.assertIn("completed 10 s at PWM 100", h.out.getvalue())
        self.assertIn("fan control returned to firmware", h.out.getvalue())
        self.assertEqual(h.bus.transfers[0], (b"\x22\x01", 3))
        self.assertEqual(h.bus.transfers[1],
                         (bytes([0x30, 1, 4, 7, 0, 0, 100]), 0))
        self.assertEqual(h.last_write, b"\x30\x01\x04\x00\x00\x00\x00")
        result = self.result()
        self.assertTrue(result["pass"])
        self.assertFalse(result["refused"])
        self.assertEqual(result["stop_reason"], "completed")
        self.assertEqual(result["pwm"], 100)
        self.assertEqual(result["seconds_requested"], 10)
        self.assertEqual(len(result["samples"]), 11)
        self.assertEqual(result["samples"][0]["second"], 0)
        self.assertEqual(result["samples"][-1]["second"], 10)
        self.assertTrue(all(sample["rpm"] == 2400
                            for sample in result["samples"]))
        self.assertEqual(result["initial_rpm"], 2400)
        self.assertTrue(result["give_back_ok"])
        self.assertEqual(result["give_back_attempts"], 1)

    def test_stops_at_78_c_and_returns_control(self):
        h = self.h
        h.sleep_actions = [None, lambda: h.set_temp(0, 78.0)]
        self.assertEqual(h.tool().test(100, 60), 1, h.err.getvalue())
        self.assertIn("FAIL:", h.out.getvalue())
        self.assertIn("78.0 C", h.out.getvalue())
        self.assertEqual(h.last_write, fz.GIVE_BACK)
        result = self.result()
        self.assertFalse(result["pass"])
        self.assertIn("limit 78 C", result["stop_reason"])
        self.assertLess(result["seconds_run"], 60)
        self.assertEqual(result["samples"][-1]["temp_c"], 78.0)

    def test_stops_when_rpm_is_zero_for_10s_and_returns_control(self):
        h = self.h
        h.bus = FakeBus(rpm=0)
        self.assertEqual(h.tool().test(100, 60), 1, h.err.getvalue())
        self.assertIn("FAIL:", h.out.getvalue())
        self.assertIn("0 RPM for 10 s", h.out.getvalue())
        self.assertEqual(h.last_write, fz.GIVE_BACK)
        result = self.result()
        self.assertFalse(result["pass"])
        self.assertEqual(result["stop_reason"], "fan reported 0 RPM for 10 s")
        self.assertEqual(result["samples"][-1]["second"], 10)

    def test_zero_rpm_counter_resets_when_fan_spins(self):
        h = self.h
        h.bus = FakeBus(rpm=2400, rpm_at={1: 0, 2: 0, 3: 0, 4: 0, 5: 0,
                                          6: 0})
        self.assertEqual(h.tool().test(100, 12), 0, h.err.getvalue())
        self.assertEqual(h.last_write, fz.GIVE_BACK)
        result = self.result()
        self.assertTrue(result["pass"])
        self.assertEqual(result["stop_reason"], "completed")

    def test_set_pwm_error_still_gives_back(self):
        h = self.h
        h.bus = FakeBus(fail_set=1)
        self.assertEqual(h.tool().test(100, 10), 1, h.err.getvalue())
        self.assertIn("FAIL:", h.out.getvalue())
        self.assertEqual(h.last_write, fz.GIVE_BACK)
        self.assertEqual(h.writes.count(fz.GIVE_BACK), 1)
        result = self.result()
        self.assertFalse(result["pass"])
        self.assertIn("simulated set failure", result["error"])

    def test_rpm_read_error_mid_test_gives_back(self):
        h = self.h
        h.sleep_actions = [
            lambda: setattr(h.bus, "bad_response", b"\x03\x00\x00")]
        self.assertEqual(h.tool().test(100, 10), 1, h.err.getvalue())
        self.assertIn("FAIL:", h.out.getvalue())
        self.assertEqual(h.last_write, fz.GIVE_BACK)
        result = self.result()
        self.assertFalse(result["pass"])
        self.assertIn("fan RPM read failed", result["stop_reason"])
        self.assertEqual(len(result["samples"]), 1)

    def test_give_back_is_retried_after_failure(self):
        h = self.h
        h.bus = FakeBus(fail_giveback=1)
        self.assertEqual(h.tool().test(100, 10), 0, h.err.getvalue())
        self.assertIn("ALARM", h.err.getvalue())
        self.assertIn("attempt 1/3", h.err.getvalue())
        self.assertEqual(h.last_write, fz.GIVE_BACK)
        self.assertEqual(h.writes.count(fz.GIVE_BACK), 2)
        result = self.result()
        self.assertTrue(result["pass"])
        self.assertTrue(result["give_back_ok"])
        self.assertEqual(result["give_back_attempts"], 2)

    def test_give_back_failure_retries_loudly_and_fails(self):
        h = self.h
        h.bus = FakeBus(fail_giveback=99)
        self.assertEqual(h.tool().test(100, 10), 1, h.err.getvalue())
        self.assertIn("FAIL:", h.out.getvalue())
        self.assertIn("give-back to firmware failed", h.out.getvalue())
        self.assertIn("FAN CONTROL NOT RETURNED TO FIRMWARE",
                      h.err.getvalue())
        self.assertEqual(h.last_write, fz.GIVE_BACK)
        self.assertEqual(h.writes.count(fz.GIVE_BACK), 3)
        result = self.result()
        self.assertFalse(result["pass"])
        self.assertFalse(result["give_back_ok"])
        self.assertEqual(result["give_back_attempts"], 3)

    def test_ctrl_c_sigterm_sighup_all_give_back(self):
        for name in ("SIGINT", "SIGTERM", "SIGHUP"):
            signum = getattr(signal, name)
            with self.subTest(signal=name):
                with tempfile.TemporaryDirectory(prefix="fz-fan-sig-") as d:
                    h = Harness(d)

                    def send(sig=signum):
                        os.kill(os.getpid(), sig)
                        time.sleep(0.02)

                    h.sleep_actions = [send]
                    previous = signal.getsignal(signum)
                    self.assertEqual(h.tool().test(100, 60), 1,
                                     h.err.getvalue())
                    self.assertIn("FAIL:", h.out.getvalue())
                    self.assertIn("interrupted by " + name, h.out.getvalue())
                    self.assertEqual(h.last_write, fz.GIVE_BACK)
                    result = json.loads(
                        h.result.read_text(encoding="utf-8"))
                    self.assertFalse(result["pass"])
                    self.assertEqual(result["interrupted_by"], name)
                    self.assertTrue(result["give_back_ok"])
                    self.assertEqual(signal.getsignal(signum), previous)


@unittest.skipIf(sys.platform == "win32", "fake sysfs tests need a POSIX host")
class FanRelease(unittest.TestCase):
    def test_release_sends_only_the_give_back_command(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory)
            self.assertEqual(h.tool().release(), 0)
            self.assertEqual(h.bus.transfers, [(fz.GIVE_BACK, 0)])
            self.assertEqual(h.last_write, fz.GIVE_BACK)
            self.assertIn("returned fan control to firmware",
                          h.out.getvalue())

    def test_release_requires_root_and_checked_identity(self):
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory, euid=1000)
            self.assertEqual(h.tool().release(), 2)
            self.assertEqual(h.bus.transfers, [])
            self.assertIn("requires root", h.err.getvalue())
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory, dt_model="Other Laptop")
            self.assertEqual(h.tool().release(), 2)
            self.assertEqual(h.bus.transfers, [])
            self.assertIn("refused", h.err.getvalue())
        with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
            h = Harness(directory, driver_bound=True)
            self.assertEqual(h.tool().release(), 2)
            self.assertEqual(h.bus.transfers, [])
            self.assertIn("refused", h.err.getvalue())


class FakeSystemctl:
    def __init__(self, active, start_code=0):
        self.active, self.start_code, self.calls = active, start_code, []

    def __call__(self, argv, **_):
        self.calls.append(argv[1:])
        code = {"is-active": 0 if self.active else 3, "start": self.start_code}.get(argv[1], 0)
        return subprocess.CompletedProcess(argv, code, "active\n" if self.active else "inactive\n", "")


class FanHelperPause(unittest.TestCase):
    UNIT = "fz-fan-helper.service"

    def run_pause(self, runner, **options):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            with fz.HelperPause(systemctl="systemctl", runner=runner, **options):
                runner.calls.append("work")
        return errors.getvalue()

    def test_stops_a_running_service_and_starts_it_again(self):
        runner = FakeSystemctl(True)
        self.run_pause(runner)
        self.assertEqual([["is-active", self.UNIT], ["stop", self.UNIT], "work", ["start", self.UNIT]], runner.calls)

    def test_leaves_a_stopped_service_alone(self):
        runner = FakeSystemctl(False)
        self.run_pause(runner)
        self.assertEqual([["is-active", self.UNIT], "work"], runner.calls)

    def test_release_keeps_it_stopped_and_a_failed_start_is_loud(self):
        runner = FakeSystemctl(True)
        self.run_pause(runner, restart=False)
        self.assertNotIn(["start", self.UNIT], runner.calls)
        self.assertIn("ALARM", self.run_pause(FakeSystemctl(True, start_code=1)))

    def test_no_systemctl_is_no_error(self):
        def missing(*_, **__):
            raise FileNotFoundError("systemctl")
        with contextlib.redirect_stderr(io.StringIO()), fz.HelperPause(systemctl="x", runner=missing) as pause:
            self.assertFalse(pause.paused)


@unittest.skipIf(sys.platform == "win32", "fake sysfs tests need a POSIX host")
class FanSupported(unittest.TestCase):
    def test_only_this_laptop_and_no_word_to_the_controller(self):
        for model, code in ((None, 0), ("Lenovo ThinkPad T14s Gen 6", 1)):
            with tempfile.TemporaryDirectory(prefix="fz-fan-") as directory:
                h = Harness(directory) if model is None else Harness(directory, dt_model=model)
                self.assertEqual(code, h.tool().supported())
                self.assertEqual([], h.bus.transfers)


class FanWiring(unittest.TestCase):
    def test_script_is_stdlib_only_spdx_lf_and_uses_direct_i2c_rdwr(self):
        data = SCRIPT.read_bytes()
        self.assertTrue(data.startswith(
            b"#!/usr/bin/env python3\n"
            b"# SPDX-License-Identifier: GPL-2.0-or-later\n"))
        self.assertNotIn(b"\r", data)
        text = data.decode("utf-8")
        self.assertIn("I2C_RDWR", text)
        self.assertIn("0x0707", text)
        self.assertNotIn("i2ctransfer", text)
        self.assertNotIn("i2c-tools", text)
        import ast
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
            {"__future__", "argparse", "ctypes", "errno", "json", "os",
             "shutil", "signal", "subprocess", "sys", "time", "dataclasses"})

    def test_docs_have_the_required_facts_and_at_most_140_lines(self):
        self.assertTrue(DOC.exists())
        text = DOC.read_text(encoding="utf-8")
        self.assertNotIn("\r", text)
        self.assertLessEqual(len(text.splitlines()), 140)
        self.assertIn("not yet proven on the laptop", text.lower())
        for needle in (
                "0x22", "0x30", "0x20", "0x23", "0x28", "0x82", "0x76",
                "I2C_RDWR", "/sys/bus/i2c/devices",
                "/geniqup@bc0000/i2c@b94000", "fz-thermal-guard",
                "release", "Ctrl-C", "SIGTERM", "SIGHUP", "78", "70",
                "75", "160", "fz-fan-helper", "fz_fan=0", "54", "--dry-run",
                "--status", "WatchdogSec", "ExecStopPost",
                "https://gitlab.com/openresearchtools/omarchy-slim3x/-/raw/"
                "main/packages/fan/fan-daemon.py",
                "https://gitlab.com/openresearchtools/omarchy-slim3x/-/raw/"
                "main/packages/fan/README.md"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
