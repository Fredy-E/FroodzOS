#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-device: device matching, safety gates and the laptop-only table guard."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVL = ROOT / "builder/public-image/rootfs-overlay"
TOOL = OVL / "usr/local/sbin/fz-device"
DEVICES = OVL / "usr/local/share/froodzos/devices"
UNITS = OVL / "etc/systemd/system"
DOC = ROOT / "docs/DEVICES-0.6.md"
LAPTOP = ["fan", "backlight", "dsp-sound", "touchpad-setup"]

# A unit is a hardware writer when its file or a script it starts contains one
# of these explicit hardware write/control markers. Every such unit must be
# named in docs/DEVICES-0.6.md, except the generic all-device units below.
HW_WRITE_RE = re.compile(
    r"(/sys/class/(?:backlight|thermal|remoteproc)|/sys/bus/i2c|"
    r"/sys/devices/system/cpu[^\n]*scaling_|/dev/i2c|"
    r"set_pwm|echo[^\n]*>\s*[^\n]*brightness|blockdev\s+--setro|"
    r"echo\s+(?:stop|start)\s*>\s*\"?\$\{?r)",
    re.I)
GENERIC_OK = {
    "fz-internal-disk-ro.service": "internal disks stay read-only on every device (ROADMAP rule)",
}


class Workspace:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fz-device-")
        self.root = Path(self.tmp.name)
        self.dmi = self.root / "sys/class/dmi/id"
        self.dt = self.root / "dt"
        self.cmdline = self.root / "cmdline"
        self.dmi.mkdir(parents=True)
        self.dt.mkdir(parents=True)
        self.cmdline.write_text("", encoding="ascii")
        self.devices = DEVICES

    def close(self):
        self.tmp.cleanup()

    def dmi_files(self, files):
        shutil.rmtree(self.dmi)
        self.dmi.mkdir(parents=True)
        for name, value in files.items():
            (self.dmi / name).write_text(value + "\n", encoding="utf-8")

    def dt_compatible(self, values):
        shutil.rmtree(self.dt, ignore_errors=True)
        self.dt.mkdir(parents=True)
        if values is not None:
            raw = b"".join(value.encode() + b"\0" for value in values)
            (self.dt / "compatible").write_bytes(raw)

    def run(self, *args, devices=None):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                   FZ_DEVICE_DMI_DIR=str(self.dmi), FZ_DEVICE_DT_DIR=str(self.dt),
                   FZ_DEVICE_CMDLINE=str(self.cmdline),
                   FZ_DEVICE_DIR=str(devices or self.devices))
        return subprocess.run([sys.executable, "-B", str(TOOL), *args],
                              capture_output=True, text=True, timeout=60, env=env)

    def laptop(self, private=False):
        files = {"sys_vendor": "LENOVO", "product_name": "83N3",
                 "product_version": "IdeaPad Slim 3 15Q8X10"}
        if private:
            files.update({"product_serial": "SERIAL-SECRET-123",
                          "product_uuid": "uuid-secret-456",
                          "board_serial": "BOARD-SECRET-789"})
        self.dmi_files(files)
        self.dt_compatible(["lenovo,ideapad-slim3", "qcom,x1p42100"])

    def vm_dt(self):
        self.dmi_files({})
        self.dt_compatible(["linux,dummy-virt"])

    def vm_dmi(self):
        self.dmi_files({"sys_vendor": "QEMU", "product_name": "Virtual Machine",
                        "product_version": "virt"})
        self.dt_compatible(None)


class DeviceMatching(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.close)

    def test_laptop_matches_and_allows_its_features(self):
        self.ws.laptop()
        r = self.ws.run("id")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "lenovo-83n3")
        shown = json.loads(self.ws.run("show", "--json").stdout)
        self.assertEqual(shown["id"], "lenovo-83n3")
        self.assertEqual(shown["features"], LAPTOP)
        self.assertTrue(shown["matched"])
        self.assertEqual(shown["rule"], 1)
        for feature in LAPTOP:
            self.assertEqual(self.ws.run("has", feature).returncode, 0, feature)
        self.assertEqual(self.ws.run("has", "not-a-feature").returncode, 1)

    def test_laptop_matches_by_dmi_and_never_by_the_device_tree_of_our_own_image(self):
        self.ws.laptop()
        self.ws.dt_compatible(None)
        self.assertEqual(self.ws.run("id").stdout.strip(), "lenovo-83n3")
        self.ws.dmi_files({})
        self.ws.dt_compatible(["lenovo,ideapad-slim3"])
        shown = json.loads(self.ws.run("show", "--json").stdout)
        self.assertEqual(shown["id"], "unknown")
        self.assertEqual(shown["features"], [])

    def test_qemu_virt_with_dt_and_without_dmi(self):
        self.ws.vm_dt()
        shown = json.loads(self.ws.run("show", "--json").stdout)
        self.assertEqual(shown["id"], "virt")
        self.assertTrue(shown["matched"])
        self.assertEqual(shown["features"], [])
        self.assertEqual(self.ws.run("has", "fan").returncode, 1)
        self.assertEqual(self.ws.run("has", "backlight").returncode, 1)

    def test_qemu_virt_with_dmi_and_no_dt(self):
        self.ws.vm_dmi()
        self.assertEqual(self.ws.run("id").stdout.strip(), "virt")
        self.assertEqual(self.ws.run("has", "fan").returncode, 1)

    def test_unknown_machine_has_no_features(self):
        self.ws.dmi_files({"sys_vendor": "ACME", "product_name": "Board 1"})
        self.ws.dt_compatible(["acme,board-1"])
        r = self.ws.run("id")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout.strip(), "unknown")
        shown = json.loads(self.ws.run("show", "--json").stdout)
        self.assertFalse(shown["matched"])
        self.assertEqual(shown["features"], [])
        self.assertIn("no device rule matched", shown["reason"])
        for feature in LAPTOP:
            self.assertEqual(self.ws.run("has", feature).returncode, 1)

    def test_similar_lenovo_other_machine_type_is_unknown(self):
        self.ws.dmi_files({"sys_vendor": "LENOVO", "product_name": "83HL",
                           "product_version": "IdeaPad Slim 5x"})
        self.ws.dt_compatible(["qcom,x1p42100"])
        self.assertEqual(self.ws.run("id").stdout.strip(), "unknown")

    def test_missing_dmi_and_dt_or_devices_folder(self):
        self.ws.dmi_files({})
        self.ws.dt_compatible(None)
        shown = json.loads(self.ws.run("show", "--json").stdout)
        self.assertEqual(shown["id"], "unknown")
        self.assertIn("no device rule matched", shown["reason"])
        missing = self.ws.root / "no-devices"
        r = self.ws.run("show", "--json", devices=missing)
        self.assertEqual(json.loads(r.stdout)["id"], "unknown")
        self.assertIn("devices folder missing", json.loads(r.stdout)["reason"])

    def test_two_matching_devices_are_unknown(self):
        self.ws.laptop()
        temp = self.ws.root / "devices"
        shutil.copytree(DEVICES, temp)
        extra = temp / "lenovo-copy"
        extra.mkdir()
        (extra / "device.json").write_text(json.dumps({
            "id": "lenovo-copy", "name": "Copy", "match": [{"dmi_vendor": "LENOVO", "dmi_product": "83N3"}],
            "features": ["backlight"]}) + "\n", encoding="ascii")
        shown = json.loads(self.ws.run("show", "--json", devices=temp).stdout)
        self.assertEqual(shown["id"], "unknown")
        self.assertIn("more than one device matched", shown["reason"])
        self.assertIn("lenovo-83n3", shown["reason"])
        self.assertIn("lenovo-copy", shown["reason"])

    def test_damaged_file_is_unknown_and_check_fails(self):
        self.ws.laptop()
        temp = self.ws.root / "devices"
        shutil.copytree(DEVICES, temp)
        (temp / "virt/device.json").write_text("{not json", encoding="ascii")
        shown = json.loads(self.ws.run("show", "--json", devices=temp).stdout)
        self.assertEqual(shown["id"], "unknown")
        self.assertIn("damaged", shown["reason"])
        self.assertIn("virt", shown["reason"])
        check = self.ws.run("check", devices=temp)
        self.assertNotEqual(check.returncode, 0)
        self.assertIn("virt/device.json", check.stderr)
        self.assertEqual(self.ws.run("check").returncode, 0)

    def test_damaged_laptop_file_drops_every_feature_so_battery_and_bluetooth_are_not_gated(self):
        self.ws.laptop()
        temp = self.ws.root / "devices"
        shutil.copytree(DEVICES, temp)
        (temp / "lenovo-83n3/device.json").write_text("{not json", encoding="ascii")
        shown = json.loads(self.ws.run("show", "--json", devices=temp).stdout)
        self.assertEqual(shown["id"], "unknown")
        self.assertIn("damaged", shown["reason"])
        for feature in LAPTOP:
            self.assertEqual(self.ws.run("has", feature, devices=temp).returncode, 1)

    def test_override_rules(self):
        self.ws.laptop()
        self.ws.cmdline.write_text("quiet fz_device=virt\n", encoding="ascii")
        shown = json.loads(self.ws.run("show", "--json").stdout)
        self.assertEqual(shown["id"], "virt")
        self.assertEqual(shown["features"], [])
        self.assertEqual(shown["override"], "virt")
        self.assertEqual(self.ws.run("has", "backlight").returncode, 1)
        self.ws.cmdline.write_text("fz_device=unknown\n", encoding="ascii")
        self.assertEqual(self.ws.run("id").stdout.strip(), "unknown")
        self.ws.cmdline.write_text("fz_device=lenovo-83n3\n", encoding="ascii")
        shown = json.loads(self.ws.run("show", "--json").stdout)
        self.assertEqual(shown["id"], "unknown")
        self.assertIn("refused", shown["reason"])
        self.ws.cmdline.write_text("fz_device=bogus\n", encoding="ascii")
        self.assertEqual(self.ws.run("id").stdout.strip(), "unknown")

    def test_no_private_data_in_output(self):
        self.ws.laptop(private=True)
        for args in (("id",), ("show",), ("show", "--json"), ("check",)):
            r = self.ws.run(*args)
            self.assertEqual(r.returncode, 0, r.stderr)
            text = r.stdout + r.stderr
            for secret in ("SERIAL-SECRET-123", "uuid-secret-456", "BOARD-SECRET-789"):
                self.assertNotIn(secret, text)


def unit_owner(path):
    name = path.name
    if path.parent.name.endswith(".service.d"):
        return path.parent.name[:-2]
    return name


def hardware_writer_units(overlay):
    found = {}
    units = overlay / "etc/systemd/system"
    for path in sorted(units.rglob("*")):
        if not path.is_file() or not (path.name.endswith(".service") or path.parent.name.endswith(".service.d")):
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        haystack = path.name + "\n" + text
        for target in re.findall(r"/(?:usr/local|usr/lib)/[A-Za-z0-9_./-]+", text):
            script = overlay / target.lstrip("/")
            if script.is_file():
                haystack += "\n" + script.read_text(encoding="utf-8", errors="replace")
        if HW_WRITE_RE.search(haystack):
            found.setdefault(unit_owner(path), path)
    return found


def undocumented_writers(overlay, doc_text):
    missing = []
    for unit in hardware_writer_units(overlay):
        if unit in GENERIC_OK:
            continue
        if unit not in doc_text:
            missing.append(unit)
    return sorted(missing)


class GatesAndTable(unittest.TestCase):
    def test_every_exec_condition_names_a_feature_the_laptop_has(self):
        laptop = json.loads((DEVICES / "lenovo-83n3/device.json").read_text(encoding="utf-8"))
        seen = set()
        for path in sorted(UNITS.rglob("*")):
            if not path.is_file():
                continue
            for match in re.finditer(r"^ExecCondition=/usr/local/sbin/fz-device has ([a-z0-9-]+)\s*$",
                                     path.read_text(encoding="utf-8"), re.M):
                feature = match.group(1)
                seen.add(feature)
                self.assertIn(feature, laptop["features"], "%s names an unknown feature %s" % (path, feature))
        self.assertEqual(seen, {"backlight", "touchpad-setup"})

    def test_laptop_hardware_services_are_gated(self):
        for rel, feature in (("fz-backlight-max.service", "backlight"),
                             ("fz-touchpad.service.d/10-native-driver.conf", "touchpad-setup")):
            text = (UNITS / rel).read_text(encoding="utf-8")
            self.assertIn("ExecCondition=/usr/local/sbin/fz-device has " + feature, text)

    def test_heat_protection_never_depends_on_recognising_the_machine(self):
        self.assertNotIn("fz-device", (UNITS / "fz-thermal-guard.service").read_text(encoding="utf-8"))

    def test_new_hardware_writer_without_a_table_row_fails(self):
        doc_text = DOC.read_text(encoding="utf-8")
        self.assertEqual(undocumented_writers(OVL, doc_text), [])
        with tempfile.TemporaryDirectory(prefix="fz-device-guard-") as tmp:
            root = Path(tmp)
            unit = root / "etc/systemd/system/fz-new-blink.service"
            unit.parent.mkdir(parents=True)
            unit.write_text("[Service]\nExecStart=/usr/local/sbin/fz-new-blink\n", encoding="ascii")
            script = root / "usr/local/sbin/fz-new-blink"
            script.parent.mkdir(parents=True)
            script.write_text("#!/bin/sh\necho 1 > /sys/class/backlight/panel/brightness\n", encoding="ascii")
            self.assertEqual(undocumented_writers(root, doc_text), ["fz-new-blink.service"])
            self.assertEqual(undocumented_writers(root, doc_text + "\nfz-new-blink.service\n"), [])

    def test_document_is_short_ascii_and_lf(self):
        raw = DOC.read_bytes()
        self.assertNotIn(b"\r", raw)
        raw.decode("ascii")
        self.assertLessEqual(len(raw.decode("ascii").splitlines()), 170)


if __name__ == "__main__":
    unittest.main()
