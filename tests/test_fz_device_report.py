#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-device-report: checks, privacy, structure and read-only source guards."""
import ast
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "builder/public-image/rootfs-overlay/usr/local/bin/fz-device-report"
DOC = ROOT / "docs/DEVICE-REPORTS.md"
REDACT = ROOT / "tools/fz_redact.py"
LOADER = importlib.machinery.SourceFileLoader("fz_device_report", str(TOOL))
SPEC = importlib.util.spec_from_loader("fz_device_report", LOADER)
MOD = importlib.util.module_from_spec(SPEC)
sys.modules["fz_device_report"] = MOD
LOADER.exec_module(MOD)

PRESENT_RESULTS = {"not checked"}
EXPECTED_IDS = [
    "processor", "memory", "start_kind", "storage", "internal_disks", "screen",
    "input", "wireless", "sound", "battery", "thermal", "usb", "camera",
    "failed_services", "kernel_faults",
]


class Workspace:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fz-report-")
        self.root = Path(self.tmp.name)
        self.proc = self.root / "proc"
        self.sys = self.root / "sys"
        self.etc = self.root / "etc"
        self.dmi = self.root / "dmi"
        self.dt = self.root / "dt"
        self.failed = self.root / "failed-units"
        self.out = self.root / "out"
        for path in (self.proc, self.sys, self.etc, self.dmi, self.dt, self.out):
            path.mkdir(parents=True, exist_ok=True)

    def close(self):
        self.tmp.cleanup()

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="ascii", newline="\n")

    def mkdir(self, path):
        path.mkdir(parents=True, exist_ok=True)

    def env(self):
        env = dict(os.environ)
        env.update({
            "PYTHONDONTWRITEBYTECODE": "1",
            "FZ_REPORT_PROC": str(self.proc),
            "FZ_REPORT_SYS": str(self.sys),
            "FZ_REPORT_ETC": str(self.etc),
            "FZ_REPORT_DMI": str(self.dmi),
            "FZ_REPORT_DT": str(self.dt),
            "FZ_REPORT_OS_RELEASE": str(self.etc / "os-release"),
            "FZ_REPORT_FAILED_UNITS": str(self.failed),
        })
        return env

    def run(self, *args):
        return subprocess.run([sys.executable, "-B", str(TOOL), *args],
                              capture_output=True, text=True, timeout=60, env=self.env())

    def laptop(self):
        self.write(self.proc / "cpuinfo", "processor\t: 0\n" * 8)
        self.write(self.proc / "meminfo", "MemTotal:       16777216 kB\n")
        self.write(self.proc / "sys/kernel/tainted", "0\n")
        self.write(self.dt / "compatible",
                   "examplevendor,example-board\0examplequalcomm,example-soc\0")
        self.write(self.dmi / "sys_vendor", "ExampleVendor\n")
        self.write(self.dmi / "product_name", "Example Laptop 1\n")
        self.write(self.dmi / "board_name", "Example Board\n")
        self.write(self.etc / "os-release",
                   'VERSION_ID="0.6.0-test"\nBUILD_ID="test-build-1"\n')
        self.write(self.sys / "bus/pci/devices/0000.00.01.0/class", "0x010802\n")
        self.write(self.sys / "block/nvme0n1/removable", "0\n")
        self.write(self.sys / "block/nvme0n1/ro", "1\n")
        self.write(self.sys / "block/loop0/removable", "0\n")
        self.write(self.sys / "class/drm/card0/device/uevent", "DRIVER=example_display\n")
        self.write(self.sys / "class/input/event0/device/capabilities/ev", "b\n")
        self.write(self.sys / "class/input/event0/device/capabilities/key", "40000000\n")
        self.write(self.sys / "class/input/event0/device/capabilities/abs", "0\n")
        self.write(self.sys / "class/input/event0/device/properties", "0\n")
        self.write(self.sys / "class/input/event1/device/capabilities/ev", "b\n")
        self.write(self.sys / "class/input/event1/device/capabilities/key", "0\n")
        self.write(self.sys / "class/input/event1/device/capabilities/abs", "3\n")
        self.write(self.sys / "class/input/event1/device/properties", "1\n")
        for rel in ("class/ieee80211/phy0", "class/bluetooth/hci0", "class/sound/card0",
                    "class/thermal/thermal_zone0", "bus/usb/devices/usb1",
                    "class/video4linux/video0"):
            self.mkdir(self.sys / rel)
        self.write(self.sys / "class/power_supply/BAT0/type", "Battery\n")
        self.write(self.sys / "class/thermal/thermal_zone0/trip_point_0_temp", "85000\n")
        self.write(self.failed, "")

    def vm(self):
        self.write(self.dt / "compatible", "linux,dummy-virt\0")
        self.write(self.proc / "cpuinfo", "processor\t: 0\nprocessor\t: 1\n")
        self.write(self.proc / "meminfo", "MemTotal:        2097152 kB\n")
        self.write(self.proc / "sys/kernel/tainted", "0\n")
        self.write(self.etc / "os-release", 'VERSION_ID="0.6.0-test"\nBUILD_ID="vm"\n')
        self.write(self.sys / "block/vda/removable", "0\n")
        self.write(self.sys / "block/vda/ro", "1\n")
        for rel in ("class/drm", "class/input", "class/ieee80211", "class/bluetooth",
                    "class/sound", "class/power_supply", "class/thermal", "class/hwmon",
                    "bus/usb/devices", "class/video4linux"):
            self.mkdir(self.sys / rel)
        self.write(self.failed, "")


class Checks(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.close)

    def report(self):
        r = self.ws.run("--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["device_state"], "reported")
        self.assertEqual(data["support_note"], "This report is not a proof of support.")
        self.assertTrue(data["build_version"])
        self.assertEqual([c["id"] for c in data["checks"]], EXPECTED_IDS)
        for check in data["checks"]:
            self.assertIn(check["result"], ("works", "not found", "problem", "not checked"))
            self.assertTrue(check["sentence"].endswith("."))
            self.assertNotIn("\n", check["sentence"])
        return data

    def by_id(self, data):
        return {c["id"]: c for c in data["checks"]}

    def test_laptop_like_report(self):
        self.ws.laptop()
        data = self.report()
        self.assertIn("test-build-1", data["build_version"])
        checks = self.by_id(data)
        self.assertEqual(checks["start_kind"]["result"], "works")
        self.assertEqual(checks["internal_disks"]["result"], "works")
        self.assertEqual(checks["failed_services"]["result"], "works")
        self.assertEqual(checks["kernel_faults"]["result"], "works")
        for ident in ("processor", "memory", "storage", "screen", "input", "wireless",
                      "sound", "battery", "thermal", "usb", "camera"):
            self.assertEqual(checks[ident]["result"], "not checked", ident)
            self.assertNotIn(" works", checks[ident]["sentence"].lower(), ident)
        self.assertIn("keyboard and touchpad", checks["input"]["sentence"].lower())
        self.assertIn("limit is known", checks["thermal"]["sentence"])
        self.assertIn("example_display", checks["screen"]["sentence"])

    def test_vm_like_report_and_acpi_start(self):
        self.ws.vm()
        checks = self.by_id(self.report())
        self.assertEqual(checks["start_kind"]["result"], "works")
        self.assertIn("device tree", checks["start_kind"]["sentence"])
        self.assertEqual(checks["internal_disks"]["result"], "works")
        self.assertEqual(checks["wireless"]["result"], "not found")
        self.assertEqual(checks["battery"]["result"], "not found")
        self.assertEqual(checks["camera"]["result"], "not found")
        self.assertEqual(checks["thermal"]["result"], "not found")
        self.ws.mkdir(self.ws.sys / "firmware/acpi")
        (self.ws.dt / "compatible").unlink()
        checks = self.by_id(self.report())
        self.assertEqual(checks["start_kind"]["result"], "works")
        self.assertIn("ACPI", checks["start_kind"]["sentence"])

    def test_empty_inputs_are_not_checked_and_never_crash(self):
        checks = self.by_id(self.report())
        for ident, check in checks.items():
            self.assertEqual(check["result"], "not checked", ident)

    def test_writable_internal_disk_is_a_problem(self):
        self.ws.laptop()
        self.ws.write(self.ws.sys / "block/nvme0n1/ro", "0\n")
        checks = self.by_id(self.report())
        self.assertEqual(checks["internal_disks"]["result"], "problem")

    def test_no_temperature_limit_is_a_problem(self):
        self.ws.laptop()
        (self.ws.sys / "class/thermal/thermal_zone0/trip_point_0_temp").unlink()
        checks = self.by_id(self.report())
        self.assertEqual(checks["thermal"]["result"], "problem")

    def test_text_output_is_plain_and_has_all_results(self):
        self.ws.laptop()
        r = self.ws.run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("FroodzOS device report", r.stdout)
        self.assertIn("device state: reported", r.stdout)
        self.assertIn("not a proof of support", r.stdout)
        self.assertIn("[works] Internal disks read-only:", r.stdout)
        self.assertIn("[not checked] Processor and core count:", r.stdout)
        r.stdout.encode("ascii")

    def test_report_out_writes_only_named_file(self):
        self.ws.laptop()
        before = sorted(str(p) for p in self.ws.root.rglob("*"))
        target = self.ws.out / "report.txt"
        r = self.ws.run("--out", str(target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(target.is_file())
        after = sorted(str(p) for p in self.ws.root.rglob("*"))
        new = [p for p in after if p not in before]
        self.assertEqual(new, [str(target)])
        self.assertEqual(self.ws.run("--check", str(target)).returncode, 0)


def source_violations(text):
    tree = ast.parse(text)
    problems = []
    allowed_imports = {"json", "os", "platform", "re", "subprocess", "sys"}
    forbidden_attrs = {
        "system", "popen", "Popen", "call", "check_call", "check_output", "spawn",
        "spawnl", "spawnv", "execv", "execve", "execl", "fork", "kill", "killpg",
        "remove", "unlink", "rename", "mkdir", "makedirs", "rmdir",
        "chmod", "chown", "link", "symlink", "truncate", "open", "write_text",
        "write_bytes", "touch", "socket", "connect", "bind", "listen", "send",
        "sendto", "urlopen", "putenv", "utime", "chflags",
    }
    forbidden_builtins = {"eval", "exec", "compile", "__import__"}
    allowed_os_calls = {"os.listdir", "os.readlink", "os.environ.get"}

    def dotted(node):
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = dotted(node.value)
            return base + "." + node.attr if base else node.attr
        return ""

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in allowed_imports:
                    problems.append("forbidden import: " + alias.name)
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in allowed_imports:
                problems.append("forbidden import from: " + (node.module or ""))
        elif isinstance(node, ast.Call):
            func = node.func
            name = dotted(func)
            attr = func.attr if isinstance(func, ast.Attribute) else (
                func.id if isinstance(func, ast.Name) else "")
            if name == "open":
                mode = "r"
                if len(node.args) > 1:
                    mode = node.args[1].value if isinstance(node.args[1], ast.Constant) else None
                for kw in node.keywords:
                    if kw.arg == "mode":
                        mode = kw.value.value if isinstance(kw.value, ast.Constant) else None
                if not isinstance(mode, str):
                    problems.append("open with a non-constant mode")
                elif any(ch in mode for ch in "wax+"):
                    if not (isinstance(node.args[0], ast.Name) and node.args[0].id == "path"
                            and mode == "x"):
                        problems.append("write open outside write_report")
            elif name == "subprocess.run":
                args = node.args[0] if node.args else None
                if not (isinstance(args, ast.List) and all(
                        isinstance(item, ast.Constant) for item in args.elts)
                        and [item.value for item in args.elts] ==
                        ["systemctl", "--failed", "--no-legend", "--plain"]):
                    problems.append("subprocess.run with another program or arguments")
                for kw in node.keywords:
                    if kw.arg not in ("stdout", "stderr", "timeout", "check"):
                        problems.append("subprocess.run with extra option: " + str(kw.arg))
            elif name.startswith("os."):
                if name not in allowed_os_calls and not name.startswith("os.path."):
                    problems.append("forbidden os call: " + name)
            elif isinstance(func, ast.Name) and name in forbidden_builtins:
                problems.append("forbidden builtin: " + name)
            elif attr in forbidden_attrs:
                problems.append("forbidden call: " + name)
    return problems


class ReadOnlySource(unittest.TestCase):
    def test_real_source_has_no_system_changing_call(self):
        self.assertEqual(source_violations(TOOL.read_text(encoding="ascii")), [])

    def test_scanner_rejects_dangerous_programs_and_calls(self):
        bad = [
            "import subprocess\nsubprocess.run(['reboot'])\n",
            "import os\nos.system('modprobe x')\n",
            "import os\nos.remove('/tmp/x')\n",
            "open('/sys/class/backlight/x/brightness', 'w').write('1')\n",
            "import socket\nsocket.socket()\n",
            "eval('1+1')\n",
            "import subprocess\nsubprocess.run(['systemctl', 'restart', 'x'])\n",
        ]
        for text in bad:
            self.assertNotEqual(source_violations(text), [], text)

    def test_source_does_not_read_private_identifiers(self):
        text = TOOL.read_text(encoding="ascii")
        for token in ("product_serial", "product_uuid", "board_serial", "/sys/class/net",
                      "/etc/passwd", "hostname", "/dev/"):
            self.assertNotIn(token, text)
        for word in ("sudo", "modprobe", "rmmod", "insmod", "rfkill", "aplay", "nmcli",
                     "wpa_cli", "iwconfig", "reboot", "poweroff", "shutdown"):
            self.assertNotRegex(text, r"(?i)\b" + word + r"\b")


def load_redact():
    spec = importlib.util.spec_from_file_location("fz_redact_for_report_test", REDACT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PrivacyAndStructure(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.close)

    def test_embedded_patterns_match_the_repository_redactor(self):
        redact = load_redact()
        for name in ("RE_MAC", "RE_EMAIL", "RE_SERIAL", "RE_SERIAL_USB", "RE_IPV4", "RE_IPV6"):
            self.assertEqual(getattr(MOD, name).pattern, getattr(redact, name).pattern, name)
        self.assertTrue(MOD.RE_UUID.search("-".join(
            ["12345678", "1234", "1234", "1234", "123456789abc"])))

    def test_report_has_only_allow_listed_fields(self):
        self.ws.laptop()
        self.ws.write(self.ws.dmi / "product_serial", "SECRET-DMI-1\n")
        self.ws.write(self.ws.dmi / "product_uuid", "SECRET-DMI-2\n")
        self.ws.write(self.ws.dmi / "board_serial", "SECRET-DMI-3\n")
        data = json.loads(self.ws.run("--json").stdout)
        self.assertEqual(set(data), {"schema_version", "build_version", "device_state",
                                     "support_note", "device", "checks"})
        self.assertEqual(set(data["device"]), {"vendor", "product", "board", "soc"})
        for check in data["checks"]:
            self.assertEqual(set(check), {"id", "title", "result", "sentence"})
        text = json.dumps(data)
        for secret in ("SECRET-DMI-1", "SECRET-DMI-2", "SECRET-DMI-3"):
            self.assertNotIn(secret, text)

    def test_control_characters_and_long_names_are_cleaned(self):
        self.ws.laptop()
        self.ws.write(self.ws.dmi / "product_name", "Bad" + chr(1) + "Name\nNext\tX\n")
        self.ws.write(self.ws.dmi / "board_name", "B" * 5000 + "\n")
        data = json.loads(self.ws.run("--json").stdout)
        self.assertEqual(data["device"]["product"], "BadName Next X")
        self.assertLessEqual(len(data["device"]["board"]), 80)
        r = self.ws.run()
        self.assertEqual(r.returncode, 0, r.stderr)
        for ch in r.stdout:
            self.assertTrue(ch == "\n" or 32 <= ord(ch) <= 126)

    def test_address_serial_and_uuid_in_names_are_refused(self):
        samples = [
            ".".join(["198", "51", "100", "7"]),
            ":".join(["02"] * 5 + ["99"]),
            "-".join(["12345678", "1234", "1234", "1234", "123456789abc"]),
            "serial" + "=" + "ABC123",
        ]
        for sample in samples:
            self.ws.laptop()
            self.ws.write(self.ws.dmi / "product_name", "Laptop " + sample + "\n")
            target = self.ws.out / "private.txt"
            r = self.ws.run("--out", str(target))
            self.assertEqual(r.returncode, 1, sample)
            self.assertFalse(target.exists(), sample)
            self.assertNotIn(sample, r.stderr)

    def test_generated_json_and_text_pass_check(self):
        self.ws.laptop()
        jpath = self.ws.out / "report.json"
        tpath = self.ws.out / "report.txt"
        self.assertEqual(self.ws.run("--json", "--out", str(jpath)).returncode, 0)
        self.assertEqual(self.ws.run("--out", str(tpath)).returncode, 0)
        self.assertEqual(self.ws.run("--check", str(jpath)).returncode, 0)
        self.assertEqual(self.ws.run("--check", str(tpath)).returncode, 0)


class CheckRefusals(unittest.TestCase):
    def setUp(self):
        self.ws = Workspace()
        self.addCleanup(self.ws.close)
        self.ws.laptop()
        self.valid = json.loads(self.ws.run("--json").stdout)

    def check_text(self, text):
        path = self.ws.out / "candidate.json"
        self.ws.write(path, text)
        return self.ws.run("--check", str(path))

    def test_valid_report_is_accepted(self):
        self.assertEqual(self.check_text(json.dumps(self.valid)).returncode, 0)
        text_path = self.ws.out / "candidate.txt"
        self.assertEqual(self.ws.run("--out", str(text_path)).returncode, 0)
        self.assertEqual(self.ws.run("--check", str(text_path)).returncode, 0)

    def test_unknown_keys_are_refused_at_every_level(self):
        top = dict(self.valid)
        top["extra"] = "x"
        self.assertEqual(self.check_text(json.dumps(top)).returncode, 1)
        device = dict(self.valid)
        device["device"] = dict(self.valid["device"], extra="x")
        self.assertEqual(self.check_text(json.dumps(device)).returncode, 1)
        checks = dict(self.valid)
        checks["checks"] = [dict(self.valid["checks"][0], extra="x")] + self.valid["checks"][1:]
        self.assertEqual(self.check_text(json.dumps(checks)).returncode, 1)

    def test_control_characters_size_and_bad_json_are_refused(self):
        raw_control = self.ws.out / "control.json"
        raw_control.write_bytes(json.dumps(self.valid).encode("ascii") + bytes([1]))
        self.assertEqual(self.ws.run("--check", str(raw_control)).returncode, 1)
        big = self.ws.out / "big.json"
        big.write_bytes(b"{" + b" " * MOD.MAX_REPORT_BYTES)
        self.assertEqual(self.ws.run("--check", str(big)).returncode, 1)
        non_ascii = self.ws.out / "nonascii.json"
        non_ascii.write_bytes(json.dumps(self.valid).encode("ascii") + bytes([200]))
        self.assertEqual(self.ws.run("--check", str(non_ascii)).returncode, 1)
        bad_json = self.ws.out / "bad.json"
        self.ws.write(bad_json, "{not json")
        self.assertEqual(self.ws.run("--check", str(bad_json)).returncode, 1)
        self.assertEqual(self.check_text('{"schema_version": 1, "schema_version": 1}').returncode, 1)
        escaped = json.loads(json.dumps(self.valid))
        escaped["checks"][0]["sentence"] = "Bad" + chr(1) + "."
        self.assertEqual(self.check_text(json.dumps(escaped)).returncode, 1)

    def test_wrong_values_are_refused(self):
        cases = []
        for key, value in (("schema_version", 2), ("device_state", "proven"),
                           ("support_note", "Supported")):
            item = json.loads(json.dumps(self.valid))
            item[key] = value
            cases.append(item)
        item = json.loads(json.dumps(self.valid))
        item["checks"][0]["result"] = "ok"
        cases.append(item)
        item = json.loads(json.dumps(self.valid))
        item["checks"] = item["checks"][1:]
        cases.append(item)
        item = json.loads(json.dumps(self.valid))
        item["checks"][0]["title"] = "Other"
        cases.append(item)
        for item in cases:
            self.assertEqual(self.check_text(json.dumps(item)).returncode, 1)

    def test_text_report_refusals_and_missing_file(self):
        text_path = self.ws.out / "candidate.txt"
        self.assertEqual(self.ws.run("--out", str(text_path)).returncode, 0)
        original = text_path.read_text(encoding="ascii")
        self.assertEqual(self.check_text(original + "unknown line\n").returncode, 1)
        self.assertEqual(self.check_text(original.replace("[works]", "[bad]", 1)).returncode, 1)
        self.assertEqual(self.ws.run("--check", str(self.ws.out / "missing.txt")).returncode, 1)


class Documentation(unittest.TestCase):
    def test_document_is_short_ascii_and_lf(self):
        raw = DOC.read_bytes()
        self.assertNotIn(b"\r", raw)
        text = raw.decode("ascii")
        self.assertLessEqual(len(text.splitlines()), 100)
        for word in ("proven", "reported", "unknown", "temperature", "read-only",
                     "device tree", "not a proof of support"):
            self.assertIn(word, text)


class RealWorldForms(unittest.TestCase):
    """Forms the made-up machine above does not have."""

    @classmethod
    def setUpClass(cls):
        from importlib.machinery import SourceFileLoader
        from importlib.util import module_from_spec, spec_from_loader
        loader = SourceFileLoader("fz_device_report_forms", str(TOOL))
        cls.mod = module_from_spec(spec_from_loader("fz_device_report_forms", loader))
        loader.exec_module(cls.mod)

    def test_bit_masks_have_words_without_leading_zeros(self):
        self.assertTrue(self.mod.bit_set("3 0", 64))
        self.assertFalse(self.mod.bit_set("3 0", 4))
        self.assertTrue(self.mod.bit_set("1 40000000", 30))
        self.assertFalse(self.mod.bit_set("1", 70))

    def test_an_existing_file_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.txt"
            path.write_text("mine")
            self.assertFalse(self.mod.write_report(str(path), "new"))
            self.assertEqual("mine", path.read_text())

    @unittest.skipUnless(os.name == "posix", "needs symbolic links as in sysfs")
    def test_an_external_usb_disk_is_not_an_internal_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            real = Path(tmp) / "devices/pci0/usb2/2-1/block/sda"
            real.mkdir(parents=True)
            (real / "removable").write_text("0\n")
            (real / "ro").write_text("0\n")
            (Path(tmp) / "block").mkdir()
            (Path(tmp) / "block/sda").symlink_to(real)
            paths = self.mod.Paths()
            paths.sys = tmp
            self.assertEqual("not found", self.mod.check_internal_disks(paths)[0])


if __name__ == "__main__":
    unittest.main()
