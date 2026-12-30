#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The newer test kernel: its menu entries, its self-test, its pin and the module exchange in the initramfs."""
import importlib.machinery
import importlib.util
import lzma
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "builder/public-image"
LOCAL = PUBLIC / "rootfs-overlay/usr/local"


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, loader))
    sys.modules[name] = module
    loader.exec_module(module)
    return module


MENU = load("fz_menu_next", PUBLIC / "make-menu-release.py")
SWAP = load("fz_swap_initrd", PUBLIC / "swap-initrd-modules.py")
POWER = load("fz_powercheck_next", LOCAL / "bin/fz-powercheck")
DIAG = POWER.fz_diag


def lines(text):
    return [line.strip() for line in text.split("\n") if line.strip().startswith("linux ")]


def entries(text):
    found = []
    for block in text.split("\n\n"):
        head = block.split("\n", 1)[0]
        if head.startswith("menuentry "):
            title = head.split("'", 2)[1]
            ident = head.split("--id ", 1)[1].split()[0] if " --id " in head else None
            found.append((title, ident, block))
    return found


def linux_line(block):
    found = [x.strip() for x in block.split("\n") if x.strip().startswith("linux ")]
    return found[0] if found else ''


def settings(line):
    """The command-line settings as a set, with blacklist entries split so a larger blacklist is a superset."""
    words = line.split()[2:]
    out = set()
    for word in words:
        if word.startswith("module_blacklist="):
            out.update("blacklist:" + item for item in word.split("=", 1)[1].split(","))
        else:
            out.add(word)
    return out


class Menu(unittest.TestCase):
    def test_without_the_option_nothing_changes(self):
        self.assertEqual(MENU.menu("0.5.0-alpha.1"), MENU.menu("0.5.0-alpha.1", None))
        self.assertNotIn("froodzos-next.efi", MENU.menu("0.5.0-alpha.1"))

    def test_new_menu_order_ids_and_one_default(self):
        text = MENU.menu("0.5.0-alpha.1", "7.3.10")
        self.assertEqual([
            "FroodzOS 0.5.0-alpha.1 Raptor",
            "FroodzOS - with sound setup",
            "FroodzOS - keep files, with sound (needs FROODZ_PERSIST)",
            "FroodzOS - fallback touchpad driver (previous kernel 7.3-rc3)",
            "recovery - text console, nothing saved",
            "FroodzOS - 0.4 self-test (restarts once)",
            "FroodzOS - previous kernel 7.3-rc3 (use if the normal start fails)",
            "FroodzOS - previous kernel 7.3-rc3 self-test (restarts once)",
            "Windows (internal disk)",
            "Firmware boot menu",
        ], [title for title, _, _ in entries(text)])
        self.assertEqual([None, None, None, None, "fz_recovery", "fz_selftest", None, "fz_selftest_prev", "fz_windows", None],
                         [ident for _, ident, _ in entries(text)])
        self.assertEqual(text.count("set default=0"), 1)
        self.assertEqual(text.count("--id fz_selftest_prev {"), 1)
        self.assertEqual(text.count("--id fz_selftest_next"), 0)
        self.assertEqual(text.count("fz_test_autorun=1"), 2)

    def test_kernel_per_entry_and_fallback_title(self):
        shown = entries(MENU.menu("0.5.0-alpha.1", "7.3.10"))
        uki = [linux_line(block).split()[1] for _, _, block in shown if linux_line(block)]
        self.assertEqual(["/EFI/Linux/froodzos-next.efi"] * 3 + ["/EFI/Linux/froodzos-maverick-tp.efi"]
                         + ["/EFI/Linux/froodzos-next.efi"] * 2 + ["/EFI/Linux/froodzos-maverick-dspN2.efi"] * 2, uki)
        self.assertIn("previous kernel 7.3-rc3", shown[3][0])
        self.assertIn("previous kernel", shown[6][0])
        self.assertIn("normal start fails", shown[6][0])

    def test_default_entries_keep_the_firmware_screen_and_all_old_settings(self):
        old = entries(MENU.menu("0.5.0-alpha.1"))
        new = entries(MENU.menu("0.5.0-alpha.1", "7.3.10"))
        for index in (0, 1, 2, 4, 5):
            old_line, new_line = linux_line(old[index][2]), linux_line(new[index][2])
            with self.subTest(index=index):
                self.assertIn(" module_blacklist=dispcc_x1e80100,msm ", new_line)
                self.assertIn(" regulator_ignore_unused", new_line)
                self.assertLessEqual(settings(old_line), settings(new_line))
                self.assertEqual(settings(new_line) - settings(old_line), {"blacklist:msm", "regulator_ignore_unused"})
        # fallback touchpad keeps its old kernel line and image
        self.assertEqual(settings(linux_line(old[3][2])), settings(linux_line(new[3][2])))
        # previous kernel normal start keeps the old desktop line; self-test adds only fz_entry
        self.assertEqual(settings(linux_line(old[0][2])), settings(linux_line(new[6][2])))
        self.assertEqual(settings(linux_line(old[5][2])) | {"fz_entry=fz_selftest_prev"},
                         settings(linux_line(new[7][2])))

    def test_self_test_names_its_own_entry(self):
        text = MENU.menu("0.5.0-alpha.1", "7.3.10")
        prev = [x for x in lines(text) if "fz_entry=" in x]
        self.assertEqual(len(prev), 1)
        self.assertIn("fz_entry=fz_selftest_prev", prev[0])
        self.assertEqual(DIAG.selftest_entry_id(prev[0]), "fz_selftest_prev")
        default = [x for x in lines(text) if "fz_test_autorun=1" in x and "fz_entry=" not in x][0]
        self.assertEqual(DIAG.selftest_entry_id(default), "fz_selftest")
        self.assertIn("/froodzos-next.efi ", default)
        self.assertEqual(text.count("--id fz_selftest {"), 1)
        self.assertEqual(text.count("--id fz_selftest_prev {"), 1)


class Config(unittest.TestCase):
    def test_the_wifi_card_slot_has_its_driver(self):
        # the device tree describes the Wi-Fi/Bluetooth card as an M.2 slot: without this driver neither appears (laptop, 2026-12-28)
        config = (ROOT / "boards/lenovo-83n3/kernel-7.3.10.config").read_text(encoding="utf-8").split("\n")
        recipe = (ROOT / "builder/build-kernel-next.sh").read_text(encoding="utf-8")
        for line in ("CONFIG_POWER_SEQUENCING_PCIE_M2=m", "CONFIG_POWER_SEQUENCING_QCOM_WCN=m", "# CONFIG_EC_QCOM_HAMOA is not set"):
            self.assertIn(line, config)
        self.assertIn("-m POWER_SEQUENCING_PCIE_M2", recipe)

    def test_the_serial_port_is_ready_before_the_card_slot(self):
        # both starts of 2026-12-30: the card came 0.04 and 0.4 s before the port and Bluetooth was skipped for good
        name = "etc/modprobe.d/90-froodzos-bluetooth.conf"
        rules = [x for x in (PUBLIC / "rootfs-overlay" / name).read_text(encoding="utf-8").split("\n") if x and not x.startswith("#")]
        self.assertEqual(rules, ["softdep pwrseq_pcie_m2 pre: qcom_geni_serial"])
        self.assertIn(" %s " % name, (PUBLIC / "build-root.sh").read_text(encoding="utf-8"))
        config = (ROOT / "boards/lenovo-83n3/kernel-7.3.10.config").read_text(encoding="utf-8").split("\n")
        for line in ("CONFIG_SERIAL_QCOM_GENI=m", "CONFIG_BT_HCIUART_QCA=y", "CONFIG_SERIAL_DEV_BUS=y"):
            self.assertIn(line, config)


class SecondHalf(unittest.TestCase):
    def test_default_and_foreign_values(self):
        for text in ("", "quiet", "fz_entry=other", "xfz_entry=fz_selftest_prev"):
            self.assertEqual(DIAG.selftest_entry_id(text), "fz_selftest")
        self.assertEqual(DIAG.selftest_entry_id("quiet fz_entry=fz_selftest_prev"), "fz_selftest_prev")
        self.assertEqual(DIAG.selftest_entry_id("fz_entry=fz_selftest_next"), "fz_selftest_next")

    def test_the_ids_are_not_mixed_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            grub = Path(tmp) / "boot/grub"
            grub.mkdir(parents=True)
            (grub / "grub.cfg").write_text("menuentry 'x' --id fz_selftest_prev {\n}\n", encoding="utf-8")
            with mock.patch.object(DIAG, "BOOTMNT", tmp):
                with mock.patch.object(DIAG, "selftest_entry_id", return_value="fz_selftest"):
                    self.assertFalse(DIAG.selftest_entry_available())
                with mock.patch.object(DIAG, "selftest_entry_id", return_value="fz_selftest_prev"):
                    self.assertTrue(DIAG.selftest_entry_available())


class Pin(unittest.TestCase):
    def test_each_kernel_has_its_own_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "kernel-backstop")
            Path(base).write_text("uname_version=old\n", encoding="utf-8")
            Path(base + "-7.3.10-fz1").write_text("uname_version=new\n", encoding="utf-8")
            with mock.patch.object(POWER, "KERNEL_BACKSTOP_FILE", base):
                self.assertEqual(POWER.backstop_file("7.3.10-fz1"), base + "-7.3.10-fz1")
                self.assertEqual(POWER.backstop_file("7.3.0-rc3"), base)


class Swap(unittest.TestCase):
    DEP = "kernel/a/loop.ko.zst:\nkernel/b/uas.ko.zst: kernel/b/usb-storage.ko.zst\nkernel/b/usb-storage.ko.zst:\nkernel/new/moved_one.ko.zst:\n"

    def test_choice_follows_dependencies_moves_and_built_in(self):
        deps = SWAP.parse_dep(self.DEP)
        have, missing = SWAP.choose(["kernel/b/uas.ko.zst", "kernel/old/moved-one.ko.zst", "kernel/x/now_built_in.ko.zst", "kernel/x/gone.ko.zst"],
                                    deps, {"now-built-in"})
        self.assertEqual(have, ["kernel/b/uas.ko.zst", "kernel/b/usb-storage.ko.zst", "kernel/new/moved_one.ko.zst"])
        self.assertEqual(missing, ["gone"])

    def make(self, tmp, dep=None):
        cpio = SWAP.cpio
        trailer = cpio._entry(cpio.TRAILER, mode=0)
        early = trailer
        for name in ("loop", "gone"):
            early = cpio.add_or_replace(early, "usr/lib/modules/1.0-old/kernel/a/%s.ko.zst" % name, b"OLD" + name.encode())
        main = cpio.add_or_replace(trailer, "usr/lib/modules/1.0-old/modules.dep.bin", b"OLDINDEX")
        main = cpio.add_or_replace(main, "hooks/kestrel_disk_ro", b"guard text", mode=0o100755)
        tree = Path(tmp) / "usr/lib/modules/2.0-new"
        for name in ("kernel/a/loop.ko.zst",):
            (tree / name).parent.mkdir(parents=True, exist_ok=True)
            (tree / name).write_bytes(b"NEWloop")
        (tree / "modules.dep").write_text(dep or "kernel/a/loop.ko.zst:\n", encoding="utf-8")
        (tree / "modules.builtin").write_text("".join("kernel/x/%s.ko\n" % n for n in SWAP.MUST if n != "loop"), encoding="utf-8")
        return early + b"\0" * 64 + lzma.compress(main, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32)

    @unittest.skipIf(sys.platform == "win32" or not shutil.which("sh"), "needs POSIX links and a stub depmod")
    def test_whole_exchange_leaves_the_rest_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            blob = self.make(tmp)

            def depmod(cmd, check):
                self.assertEqual(cmd[0], "depmod")
                Path(cmd[2], "lib/modules", cmd[3], "modules.dep.bin").write_bytes(b"NEWINDEX")
                return subprocess.CompletedProcess(cmd, 0)

            with mock.patch.object(SWAP.subprocess, "run", side_effect=depmod):
                new, chosen, missing = SWAP.swap(blob, tmp, "2.0-new")
        head, main = SWAP.split_initrd(new)
        names = [e.name for e in SWAP.cpio.entries(head)[0]] + [e.name for e in SWAP.cpio.entries(main)[0]]
        self.assertFalse([n for n in names if "1.0-old" in n])
        self.assertEqual(SWAP.cpio.read_file(head, "usr/lib/modules/2.0-new/kernel/a/loop.ko.zst"), b"NEWloop")
        self.assertEqual(SWAP.cpio.read_file(main, "usr/lib/modules/2.0-new/modules.dep.bin"), b"NEWINDEX")
        self.assertEqual(SWAP.cpio.read_file(main, "hooks/kestrel_disk_ro"), b"guard text")
        self.assertEqual((chosen, missing), (["kernel/a/loop.ko.zst"], ["gone"]))

    def test_a_kernel_that_could_not_start_the_stick_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            blob = self.make(tmp)
            (Path(tmp) / "usr/lib/modules/2.0-new/modules.builtin").write_text("kernel/x/loop.ko\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "needed to start: squashfs"):
                SWAP.swap(blob, tmp, "2.0-new")


class Recipes(unittest.TestCase):
    def test_kernel_recipe_is_pinned_and_keeps_the_safety_settings(self):
        text = (ROOT / "builder/build-kernel-next.sh").read_text(encoding="utf-8")
        for part in ("SRC_SHA=", "TAR_SHA=", "sha256sum -c -", "THERMAL_EMERGENCY_POWEROFF_DELAY_MS 10000", "-d EC_QCOM_HAMOA"):
            self.assertIn(part, text)

    def test_candidate_recipe_checks_both_kernels_without_relaxing(self):
        text = (PUBLIC / "build-candidate.sh").read_text(encoding="utf-8")
        for part in ("NEXT_ENV_SHA=", 'next_value "$f"', 'next_value Image-next', 'next_value uname_version',
                     "check-linux-next.bin", "kernel-backstop-next", "thermal_emergency_poweroff_delay_ms=10000",
                     "--mic-vdd-micb", "--sound-nodp", "modules-next.tar", 'newer kernel $(next_value release) installed'):
            self.assertIn(part, text)
        self.assertGreaterEqual(text.count("thermal_emergency_poweroff_delay_ms=10000"), 2)
        self.assertIn('for f in Image-next slim3-next.dtb modules-next.tar kernel-next.config', text)

    def test_root_recipe_never_replaces_the_proven_modules(self):
        text = (PUBLIC / "build-root.sh").read_text(encoding="utf-8")
        self.assertIn("are already in the root", text)
        self.assertIn('etc/froodzos/kernel-backstop-$rel"', text)

    @unittest.skipIf(shutil.which("bash") is None or sys.platform == "win32", "bash is not available")
    def test_syntax(self):
        for path in ("builder/build-kernel-next.sh", "builder/public-image/build-root.sh"):
            self.assertEqual(subprocess.run(["bash", "-n", str(ROOT / path)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
