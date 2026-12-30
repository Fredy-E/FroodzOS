#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Device-aware GRUB menu: VM recognition removes only the laptop options, all other cases keep today's text."""
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "builder/public-image/make-menu-release.py"
VERSION = "0.5.0-alpha.1"
MAIN_UKI = "froodzos-maverick-dspN2.efi"
FALLBACK_UKI = "froodzos-maverick-tp.efi"
NEXT_UKI = "froodzos-next.efi"
PLATFORM = "clk_ignore_unused pd_ignore_unused efi-pstore.pstore_disable=1"
TODAY_DESKTOP = (
    "kestrel_log=1 rd.log=console rd.log=file archisobasedir=froodzos archisolabel=KESTREL_A64 "
    "copytoram=n cow_spacesize=2G %s console=tty1 loglevel=4 panic=0 "
    "module_blacklist=dispcc_x1e80100 kestrel_textboot=1 kestrel_console=tty1 kestrel_graphics=1 "
    "systemd.unit=multi-user.target systemd.show_status=1 kestrel_efilog=0 "
    "kestrel_graphics_unbounded=1 sysctl.kernel.apparmor_restrict_unprivileged_userns=0 fz_touchpad=1"
)
TODAY_SELFTEST = TODAY_DESKTOP.replace("cow_spacesize=2G", "cow_spacesize=3G") + (
    " fz_sound=1 fz_persist=1 fz_test_autorun=1")
TODAY_RECOVERY = TODAY_DESKTOP.replace("kestrel_graphics=1", "kestrel_graphics=0").replace(
    " kestrel_graphics_unbounded=1", "") + " fz_recovery_autorun=1"
VM_FORBIDDEN = ("dispcc_x1e80100", "clk_ignore_unused", "pd_ignore_unused", "fz_touchpad=1")


def run_script(*args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-B", str(SCRIPT), *args],
                          capture_output=True, text=True, timeout=60, env=env)


def expand_vars(text, values):
    def repl(match):
        return values.get(match.group(1) or match.group(2), "")
    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)", repl, text)


def arg_value(token, values):
    token = token.strip()
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "'\"":
        token = token[1:-1]
    return expand_vars(token, values)


def condition_true(cond, values, smbios):
    if cond.startswith("[") and cond.endswith("]"):
        tokens = [arg_value(item, values) for item in shlex.split(cond)[1:-1]]
        if len(tokens) == 2 and tokens[0] == "-z":
            return tokens[1] == ""
        if len(tokens) == 2 and tokens[0] == "-n":
            return tokens[1] != ""
        if len(tokens) == 3 and tokens[1] == "=":
            return tokens[0] == tokens[2]
        if len(tokens) == 3 and tokens[1] == "!=":
            return tokens[0] != tokens[2]
        return False
    if cond.startswith("regexp "):
        parts = shlex.split(cond)
        if len(parts) >= 3:
            return re.search(parts[1], arg_value(parts[2], values)) is not None
    return False


def run_lines(lines, values, smbios, funcs):
    stack = []
    active = True
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        index += 1
        if not line or line.startswith("#"):
            continue
        if line.startswith("function "):
            name = line.split()[1]
            body = []
            while index < len(lines) and lines[index].strip() != "}":
                body.append(lines[index])
                index += 1
            index += 1
            funcs[name] = body
            continue
        if line.startswith("if ") and line.endswith("then"):
            match = re.match(r"^if\s+(.*?);\s*then$", line)
            result = active and condition_true(match.group(1) if match else "", values, smbios)
            stack.append((active, result))
            active = result
            continue
        if line == "else":
            if stack:
                parent, result = stack[-1]
                active = parent and not result
            continue
        if line == "fi":
            if stack:
                active = stack.pop()[0]
            continue
        if not active:
            continue
        match = re.match(r"^set\s+([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if match:
            name, raw = match.group(1), match.group(2)
            if len(raw) >= 2 and raw[0] == raw[-1] == "'":
                values[name] = raw[1:-1]
            elif len(raw) >= 2 and raw[0] == raw[-1] == '"':
                values[name] = expand_vars(raw[1:-1], values)
            else:
                values[name] = expand_vars(raw, values)
            continue
        match = re.match(r"^smbios\s+--type\s+(\d+)\s+--get-string\s+(\d+)\s+--set\s+([A-Za-z_][A-Za-z0-9_]*)$", line)
        if match:
            value = smbios.get((int(match.group(1)), int(match.group(2))))
            if value is not None:
                values[match.group(3)] = value
            continue
        if line in funcs:
            run_lines(funcs[line], values, smbios, funcs)


def parse_menu(text):
    lines = text.split("\n")
    header = []
    entries = []
    index = 0
    while index < len(lines) and not lines[index].startswith("menuentry "):
        header.append(lines[index])
        index += 1
    while index < len(lines):
        match = re.fullmatch(r"menuentry '([^']*)'(?: --id ([A-Za-z0-9_]+))? \{", lines[index])
        if not match:
            index += 1
            continue
        body = []
        index += 1
        while index < len(lines) and lines[index] != "}":
            body.append(lines[index])
            index += 1
        entries.append((match.group(1), match.group(2), body))
        index += 1
    return header, entries


def simulate(text, smbios):
    header, entries = parse_menu(text)
    values = {}
    funcs = {}
    run_lines(header, values, smbios, funcs)
    result = []
    for title, ident, body in entries:
        local = dict(values)
        run_lines(body, local, smbios, funcs)
        linux = [line for line in body if line.strip().startswith("linux ")]
        if not linux:
            continue
        words = expand_vars(linux[0].strip(), local).split()
        result.append((title, ident, words[1], " ".join(words[2:])))
    return result


def smbios(vendor=None, product=None, proc=None):
    return {(1, 4): vendor, (1, 5): product, (4, 5): proc}


def today_options(platform):
    desktop = TODAY_DESKTOP % platform
    selftest = TODAY_SELFTEST % platform
    recovery = TODAY_RECOVERY % platform
    return [desktop, desktop + " fz_sound=1", desktop + " fz_sound=1 fz_persist=1",
            desktop, recovery, selftest]


class DeviceMenu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="device-menu-")
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.texts = {}
        for name, extra in (("default", ()), ("slots", ("--slots",)), ("next", ("--next-kernel", "7.3.10"))):
            out = Path(cls.tmp.name) / ("%s.cfg" % name)
            result = run_script("--version", VERSION, *extra, "--out", str(out))
            assert result.returncode == 0, result.stderr
            cls.texts[name] = out.read_text("ascii")

    def test_laptop_option_text_is_identical_to_today_in_default_and_slots_menus(self):
        expected_uki = [MAIN_UKI, MAIN_UKI, MAIN_UKI, FALLBACK_UKI, MAIN_UKI, MAIN_UKI]
        for name in ("default", "slots"):
            for proc in (None, "Snapdragon X1E"):
                with self.subTest(menu=name, proc=proc):
                    platform = PLATFORM + (" arm64.nopauth" if proc else "")
                    got = simulate(self.texts[name], smbios("LENOVO", "83N3", proc))
                    self.assertEqual([item[2] for item in got], ["/EFI/Linux/" + uki for uki in expected_uki])
                    self.assertEqual([item[3] for item in got], today_options(platform))

    def test_laptop_next_kernel_option_text_is_identical_to_today(self):
        got = simulate(self.texts["next"], smbios("LENOVO", "83N3", None))
        desktop, sound, keep, fallback, recovery, selftest = today_options(PLATFORM)
        def next_line(line):
            return line.replace("module_blacklist=dispcc_x1e80100",
                                "module_blacklist=dispcc_x1e80100,msm") + " regulator_ignore_unused"
        expected = [next_line(desktop), next_line(sound), next_line(keep), fallback,
                    next_line(recovery), next_line(selftest), desktop,
                    selftest + " fz_entry=fz_selftest_prev"]
        self.assertEqual([item[2] for item in got],
                         ["/EFI/Linux/" + uki for uki in
                          [NEXT_UKI, NEXT_UKI, NEXT_UKI, FALLBACK_UKI, NEXT_UKI, NEXT_UKI, MAIN_UKI, MAIN_UKI]])
        self.assertEqual([item[3] for item in got], expected)

    def test_positive_vm_smbios_removes_only_the_laptop_options(self):
        for name, text in self.texts.items():
            for vendor, product in (("QEMU", "Virtual Machine"), ("ACME", "Virtual Machine"),
                                    ("KVM", None), ("QEMU", None), (None, "QEMU Virtual Machine")):
                with self.subTest(menu=name, vendor=vendor, product=product):
                    got = simulate(text, smbios(vendor, product, None))
                    self.assertTrue(got)
                    for title, ident, path, options in got:
                        tokens = options.split()
                        for forbidden in VM_FORBIDDEN:
                            self.assertNotIn(forbidden, options, title)
                        self.assertNotIn("module_blacklist=dispcc_x1e80100,msm", tokens, title)
                        self.assertIn("efi-pstore.pstore_disable=1", tokens, title)
                        self.assertNotIn("fz_device=", options, title)

    def test_unknown_empty_or_missing_smbios_keeps_today_text(self):
        cases = [
            smbios(),
            smbios("", ""),
            smbios("LENOVO", "83N3"),
            smbios("ACME", "Board 1"),
            smbios("LENOVO", None),
            smbios(None, "83N3"),
        ]
        for name in ("default", "slots"):
            for case in cases:
                with self.subTest(menu=name, case=case):
                    got = simulate(self.texts[name], case)
                    self.assertEqual([item[3] for item in got], today_options(PLATFORM))

    def test_menu_reads_smbios_type1_and_never_passes_fz_device(self):
        for name, text in self.texts.items():
            with self.subTest(menu=name):
                self.assertNotIn("fz_device=", text)
                self.assertIn("smbios --type 1 --get-string 4 --set fz_smbios_vendor\n", text)
                self.assertIn("smbios --type 1 --get-string 5 --set fz_smbios_product\n", text)
                for line in text.splitlines():
                    if line.strip().startswith("linux "):
                        self.assertNotIn("module_blacklist=dispcc_x1e80100", line)
                        self.assertNotIn("fz_touchpad=1", line)


class OverlayDecisions(unittest.TestCase):
    OVL = ROOT / "builder/public-image/rootfs-overlay"

    def test_dsp_mapper_and_bluetooth_stay_unconditional_for_laptop_safety(self):
        for rel, needles in (
            ("etc/modules-load.d/90-froodzos-dsp.conf", ["qcom_pd_mapper"]),
            ("etc/modprobe.d/90-froodzos-bluetooth.conf", ["softdep pwrseq_pcie_m2 pre: qcom_geni_serial"]),
        ):
            text = (self.OVL / rel).read_text(encoding="utf-8")
            code = [line for line in text.splitlines() if line and not line.startswith("#")]
            self.assertEqual(code, needles, rel)
            self.assertNotIn("fz-device", text, rel)
        doc = (ROOT / "docs/DEVICES-0.6.md").read_text(encoding="utf-8")
        self.assertIn("damaged device file", doc)
        self.assertIn("battery reading", doc)
        self.assertIn("Bluetooth", doc)

    def test_suspend_powerdevil_and_environment_do_not_depend_on_the_device(self):
        sleep = (self.OVL / "etc/systemd/sleep.conf.d/90-froodzos-nosuspend.conf").read_text(encoding="utf-8")
        logind = (self.OVL / "etc/systemd/logind.conf.d/90-froodzos-nosuspend.conf").read_text(encoding="utf-8")
        env = (self.OVL / "etc/environment.d/90-froodzos.conf").read_text(encoding="utf-8")
        power = (self.OVL / "etc/xdg/powerdevilrc").read_text(encoding="utf-8")
        for text in (sleep, logind, env, power):
            self.assertNotIn("fz-device", text)
        for key in ("AllowSuspend=no", "AllowHibernation=no", "AllowHybridSleep=no"):
            self.assertIn(key, sleep)
        self.assertIn("HandleLidSwitch=ignore", logind)
        self.assertIn("IdleAction=ignore", logind)
        self.assertIn("POWERDEVIL_NO_DDCUTIL=1", env)
        self.assertIn("AutoSuspendWhenIdle=false", power)


if __name__ == "__main__":
    unittest.main()
