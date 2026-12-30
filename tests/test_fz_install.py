#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-install: fake lsblk and sysfs data only, no real disks."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "builder/public-image/rootfs-overlay/usr/local/sbin/fz-install"
DOC = ROOT / "docs/INSTALLER-0.7.md"
GIB = 1024 * 1024 * 1024
SERIAL_SDB = "TEST-SERIAL-ALPHA-1"
SERIAL_SDC = "TEST-SERIAL-BETA-2"
SERIAL_NVME = "TEST-SERIAL-INTERNAL-3"


def load_tool():
    loader = importlib.machinery.SourceFileLoader("fz_install_tool", str(SCRIPT))
    spec = importlib.util.spec_from_loader("fz_install_tool", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def lsblk_line(name, pkname="", kind="disk", tran="", size="", model="",
               serial="", ro="0", mountpoint="", fstype="", label="", uuid=""):
    fields = (("NAME", name), ("PKNAME", pkname), ("TYPE", kind), ("TRAN", tran),
              ("SIZE", size), ("MODEL", model), ("SERIAL", serial), ("RO", ro),
              ("MOUNTPOINT", mountpoint), ("FSTYPE", fstype), ("LABEL", label),
              ("UUID", uuid))
    return " ".join('%s="%s"' % pair for pair in fields)


class InstallFixture:
    def __init__(self, root):
        self.root = Path(root)
        self.bootmnt = self.root / "bootmnt"
        self.sysfs = self.root / "sysfs"
        self.workdir = self.root / "work"
        self.workdir.mkdir(parents=True)
        self.write_boot_files()
        self.env = {
            "FZ_INSTALL_BOOTMNT": str(self.bootmnt),
            "FZ_INSTALL_SYSFS": str(self.sysfs),
            "FZ_INSTALL_WORKDIR": str(self.workdir),
            "FZ_INSTALL_BOOT_DEV": "/dev/sdc1",
            "FZ_INSTALL_MOUNTS": str(self.root / "no-mounts"),
            "FZ_INSTALL_SWAPS": str(self.root / "no-swaps"),
            "FZ_INSTALL_LSBLK_OUTPUT": "",
        }
        self.rows = []
        self.build_default()

    def write(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, str):
            data = data.encode("ascii")
        path.write_bytes(data)

    def write_boot_files(self):
        files = {
            "EFI/Linux/froodzos-next.efi": b"test-uki-data",
            "froodzos/aarch64/airootfs.sfs": b"test-root-data",
            "boot/grub/grub.cfg": b"# menu with fz_pick_slot\n",
            "boot/grub/arm64-efi/part_gpt.mod": b"test-module",
            "boot/grub/fonts/ascii.pf2": b"test-font",
            "boot/grub/grubenv": b"old-live-state",
            "EFI/BOOT/BOOTAA64.EFI": b"test-loader-binary",
        }
        for rel, data in files.items():
            self.write(self.bootmnt / Path(*rel.split("/")), data)

    def add_sysfs(self, name, devpath, ro="0", holders=()):
        base = self.sysfs / "class" / "block" / name
        base.mkdir(parents=True, exist_ok=True)
        if devpath is not None:
            self.write(base / "devpath", devpath + "\n")
        if ro is not None:
            self.write(base / "ro", ro + "\n")
        if holders:
            hdir = base / "holders"
            hdir.mkdir(exist_ok=True)
            for holder in holders:
                self.write(hdir / holder, "")

    def disk(self, name, tran="usb", path=None, size=16 * GIB,
             model="Test SSD", serial="TEST-SERIAL", ro="0"):
        if path is None:
            path = ("/sys/devices/platform/usb1/1-1/block/" + name
                    if tran == "usb" else
                    "/sys/devices/pci0000:00/ata1/block/" + name)
        self.add_sysfs(name, path, ro=ro)
        self.rows.append(lsblk_line("/dev/" + name, kind="disk", tran=tran,
                                    size=str(size), model=model, serial=serial,
                                    ro=ro))

    def part(self, name, parent, kind="part", fstype="vfat", label="",
             mountpoint="", ro="0", tran="", holders=()):
        self.add_sysfs(name, "/sys/devices/platform/usb1/block/" + name,
                       ro=ro, holders=holders)
        self.rows.append(lsblk_line("/dev/" + name, pkname="/dev/" + parent,
                                    kind=kind, fstype=fstype, label=label,
                                    mountpoint=mountpoint, ro=ro, tran=tran))

    def build_default(self):
        self.disk("nvme0n1", tran="nvme", size=512 * GIB, model="Internal NVMe",
                  serial=SERIAL_NVME, ro="1",
                  path="/sys/devices/pci0000:00/nvme/nvme0/block/nvme0n1")
        self.add_sysfs("nvme0n1p1", "/sys/devices/pci0000:00/nvme/nvme0/block/nvme0n1p1", ro="1")
        self.rows.append(lsblk_line("/dev/nvme0n1p1", pkname="/dev/nvme0n1",
                                    kind="part", fstype="ntfs", ro="1"))
        self.disk("sdb", size=16 * GIB, model="Test SSD", serial=SERIAL_SDB)
        self.disk("sdc", size=16 * GIB, model="Test Stick", serial=SERIAL_SDC)
        self.part("sdc1", "sdc", label="KESTREL_A64")
        self.same_serial = SERIAL_SDB

    def set_rows(self):
        self.env["FZ_INSTALL_LSBLK_OUTPUT"] = ("\n".join(self.rows) + "\n")

    def env_ctx(self):
        return EnvPatch(self.env)

    def run_main(self, tool, argv):
        out = io.StringIO()
        err = io.StringIO()
        with self.env_ctx(), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            try:
                code = tool.main(argv)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()


class EnvPatch:
    def __init__(self, values):
        self.values = values
        self.old = {}

    def __enter__(self):
        for key, value in self.values.items():
            self.old[key] = os.environ.get(key)
            os.environ[key] = value
        return self

    def __exit__(self, *exc):
        for key, value in self.old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class BaseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fz-install-test-")
        self.addCleanup(self.tmp.cleanup)
        self.fx = InstallFixture(self.tmp.name)
        self.tool = load_tool()

    def run_list(self):
        self.fx.set_rows()
        return self.fx.run_main(self.tool, ["list"])


class DocTests(unittest.TestCase):
    def test_doc_is_short_ascii_lf_and_covers_the_design(self):
        raw = DOC.read_bytes()
        self.assertNotIn(b"\r", raw)
        text = raw.decode("ascii")
        self.assertLessEqual(len(text.splitlines()), 150)
        for needle in ("KESTREL_A64", "FROODZ_B", "FROODZ_PERSIST", "GPT",
                       "machine-id", "GUID", "SHA-256", "BOOTAA64.EFI",
                       "same identity", "power", "not proven on real hardware"):
            self.assertIn(needle.lower(), text.lower())


class ListAndRefusals(BaseTest):
    def test_allowed_and_refused_disks_with_reasons(self):
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("ALLOWED /dev/sdb Test SSD", out)
        self.assertIn("REFUSED /dev/nvme0n1: internal disk", out)
        self.assertIn("REFUSED /dev/sdc: disk the system runs from", out)
        self.assertNotIn(SERIAL_SDB, out + err)
        self.assertNotIn(SERIAL_SDC, out + err)
        self.assertNotIn(SERIAL_NVME, out + err)

    def test_refuses_to_run_unless_internal_disk_is_read_only(self):
        self.fx.rows = [row for row in self.fx.rows if "nvme" not in row]
        self.fx.disk("nvme0n1", tran="nvme", size=512 * GIB,
                     model="Internal NVMe", serial=SERIAL_NVME, ro="0",
                     path="/sys/devices/pci0000:00/nvme/nvme0/block/nvme0n1")
        code, out, _err = self.run_list()
        self.assertEqual(code, 0)
        self.assertIn("NO INSTALL POSSIBLE: internal disk not read-only", out)
        code, out, err = self.fx.run_main(self.tool, ["plan", "/dev/sdb"])
        self.assertEqual(code, 1)
        self.assertIn("internal disk not read-only", err)
        self.assertEqual(out, "")

    def test_a_writable_disk_that_is_not_usb_blocks_the_install(self):
        self.fx.disk("sdd", tran="sata", size=16 * GIB, model="SATA Disk",
                     serial="TEST-SERIAL-SATA-4", path="/sys/devices/pci0000:00/ata2/block/sdd")
        self.fx.set_rows()
        code, _out, err = self.fx.run_main(self.tool, ["plan", "/dev/sdb"])
        self.assertEqual(code, 1)
        self.assertIn("internal disk not read-only", err)

    def test_missing_sysfs_readonly_state_for_internal_disk_refused(self):
        path = self.fx.sysfs / "class" / "block" / "nvme0n1p1" / "ro"
        path.unlink()
        self.fx.set_rows()
        code, _out, err = self.fx.run_main(self.tool, ["plan", "/dev/sdb"])
        self.assertEqual(code, 1)
        self.assertIn("internal disk not read-only", err)

    def test_not_usb_transport_is_refused(self):
        self.fx.disk("sdd", tran="sata", size=16 * GIB, model="SATA Disk",
                     serial="TEST-SERIAL-SATA-4", path="/sys/devices/pci0000:00/ata2/block/sdd")
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdd: not USB", out)

    def test_missing_lsblk_transport_is_refused(self):
        self.fx.rows = [row.replace('TRAN="usb"', 'TRAN=""')
                        for row in self.fx.rows if 'NAME="/dev/sdb"' in row]
        self.fx.rows.append(lsblk_line("/dev/sdc", kind="disk", tran="usb",
                                       size=str(16 * GIB), model="Test Stick",
                                       serial=SERIAL_SDC, ro="0"))
        self.fx.rows.append(lsblk_line("/dev/sdc1", pkname="/dev/sdc", kind="part",
                                       label="KESTREL_A64"))
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdb: USB data missing", out)

    def test_missing_sysfs_path_is_refused(self):
        shutil.rmtree(self.fx.sysfs / "class" / "block" / "sdb")
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdb: USB data missing (sysfs path not found)", out)

    def test_contradictory_usb_data_is_refused(self):
        for tran, devpath in (("sata", "/sys/bus/usb1/block/sdb"),
                              ("usb", "/sys/devices/pci0000:00/ata1/block/sdb")):
            with self.subTest(tran=tran):
                tmp = tempfile.TemporaryDirectory(prefix="fz-install-contra-")
                self.addCleanup(tmp.cleanup)
                fx = InstallFixture(tmp.name)
                fx.rows = [row for row in fx.rows if 'NAME="/dev/sdb"' not in row]
                fx.disk("sdb", tran=tran, size=16 * GIB, model="Test SSD",
                        serial=SERIAL_SDB, path=devpath)
                fx.set_rows()
                code, out, err = fx.run_main(load_tool(), ["list"])
                self.assertEqual(code, 0, err)
                self.assertIn("REFUSED /dev/sdb: contradictory USB data", out)

    def test_read_only_disk_is_refused(self):
        self.fx.rows = [row.replace('RO="0"', 'RO="1"')
                        if 'NAME="/dev/sdb"' in row else row for row in self.fx.rows]
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdb: read-only", out)

    def test_mounted_partition_is_refused(self):
        self.fx.part("sdb1", "sdb", mountpoint="/media/test")
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdb: mounted at /media/test", out)

    def test_swap_lvm_and_crypt_children_are_refused(self):
        cases = (
            ("swap", dict(kind="part", fstype="swap")),
            ("lvm", dict(kind="part", fstype="LVM2_member")),
            ("crypt", dict(kind="crypt", fstype="crypto_LUKS")),
        )
        for name, extra in cases:
            with self.subTest(kind=name):
                tmp = tempfile.TemporaryDirectory(prefix="fz-install-inuse-")
                self.addCleanup(tmp.cleanup)
                fx = InstallFixture(tmp.name)
                fx.part("sdb1", "sdb", **extra)
                fx.set_rows()
                code, out, err = fx.run_main(load_tool(), ["list"])
                self.assertEqual(code, 0, err)
                self.assertIn("REFUSED /dev/sdb:", out)
                self.assertNotIn("ALLOWED /dev/sdb", out)

    def test_block_holder_and_swap_file_are_refused(self):
        self.fx.part("sdb1", "sdb", holders=("dm-0",))
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdb: block holders in use", out)
        fx = InstallFixture(tempfile.mkdtemp(prefix="fz-install-swap-"))
        self.addCleanup(shutil.rmtree, str(fx.root), True)
        fx.part("sdb2", "sdb")
        swapfile = fx.root / "swaps"
        swapfile.write_text("Filename Type Size Used Priority\n/dev/sdb2 partition 1 0 -2\n", encoding="ascii")
        fx.env["FZ_INSTALL_SWAPS"] = str(swapfile)
        fx.set_rows()
        code, out, err = fx.run_main(load_tool(), ["list"])
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdb: swap in use", out)

    def test_too_small_disk_is_refused(self):
        self.fx.rows = [row.replace('SIZE="%d"' % (16 * GIB), 'SIZE="%d"' % (3 * GIB))
                        if 'NAME="/dev/sdb"' in row else row for row in self.fx.rows]
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdb: too small", out)

    def test_duplicate_identity_refuses_both_disks(self):
        self.fx.disk("sde", size=16 * GIB, model="Test SSD", serial=SERIAL_SDB)
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertNotIn("ALLOWED /dev/sdb", out)
        self.assertNotIn("ALLOWED /dev/sde", out)
        self.assertIn("REFUSED /dev/sdb: more than one disk with the same identity", out)
        self.assertIn("REFUSED /dev/sde: more than one disk with the same identity", out)

    def test_missing_boot_disk_stops_any_usb_candidate(self):
        self.fx.rows = [row for row in self.fx.rows if 'NAME="/dev/sdc"' not in row
                        and 'NAME="/dev/sdc1"' not in row]
        self.fx.env["FZ_INSTALL_BOOT_DEV"] = "/dev/sdz1"
        code, out, err = self.run_list()
        self.assertEqual(code, 0, err)
        self.assertIn("REFUSED /dev/sdb: cannot determine the disk the system runs from", out)


class SimpleResult:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def snapshot(root):
    result = {}
    for path in sorted(Path(root).rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_dir():
            result[rel] = "dir"
        elif path.is_file():
            result[rel] = path.read_bytes()
    return result


class PlanTests(BaseTest):
    def test_plan_human_lists_layout_steps_sizes_and_writes_nothing(self):
        self.fx.set_rows()
        before = snapshot(self.fx.root)
        code, out, err = self.fx.run_main(self.tool, ["plan", "/dev/sdb"])
        self.assertEqual(code, 0, err)
        self.assertIn("confirm: Test SSD %d" % (16 * GIB), out)
        for needle in ("KESTREL_A64", "FROODZ_B", "FROODZ_PERSIST", "vfat",
                       "ext4", "wipe-signatures", "partition", "format",
                       "copy-system-a", "verify-system-a", "copy-system-b",
                       "verify-system-b", "menu", "loader", "unmount",
                       "bytes"):
            self.assertIn(needle, out)
        for serial in (SERIAL_SDB, SERIAL_SDC, SERIAL_NVME):
            self.assertNotIn(serial, out + err)
        self.assertEqual(before, snapshot(self.fx.root))

    def test_plan_json_has_complete_steps_and_no_serial(self):
        self.fx.set_rows()
        code, out, err = self.fx.run_main(self.tool, ["plan", "/dev/sdb", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["disk"], "/dev/sdb")
        self.assertEqual(data["confirm"], "Test SSD %d" % (16 * GIB))
        parts = data["layout"]
        self.assertEqual([p["label"] for p in parts],
                         ["KESTREL_A64", "FROODZ_B", "FROODZ_PERSIST"])
        actions = [step["action"] for step in data["steps"]]
        self.assertEqual(actions[0], "wipe-signatures")
        self.assertEqual(actions[1], "partition")
        self.assertLess(actions.index("verify-system-a"), actions.index("menu"))
        self.assertLess(actions.index("menu"), actions.index("loader"))
        self.assertEqual(actions[-1], "unmount")
        for step in data["steps"]:
            self.assertIsInstance(step["size"], int)
            self.assertGreaterEqual(step["size"], 0)
        total = sum(part["size_bytes"] for part in parts)
        self.assertLess(total, 16 * GIB)
        self.assertGreater(parts[2]["size_bytes"], 4 * GIB)
        for serial in (SERIAL_SDB, SERIAL_SDC, SERIAL_NVME):
            self.assertNotIn(serial, out + err)
        self.assertNotIn('"serial"', out)

    def test_plan_refuses_disallowed_or_unknown_disk(self):
        self.fx.set_rows()
        for disk, needle in (("/dev/nvme0n1", "internal disk"),
                             ("/dev/sdc", "disk the system runs from"),
                             ("/dev/sdz", "not found")):
            with self.subTest(disk=disk):
                code, out, err = self.fx.run_main(self.tool, ["plan", disk])
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn(needle, err)

    def test_plan_only_reads_lsblk_through_the_runner(self):
        self.fx.set_rows()
        lsblk_text = self.fx.env.pop("FZ_INSTALL_LSBLK_OUTPUT")
        calls = []

        def fake_runner(argv, input_data=None, timeout=600):
            calls.append(list(argv))
            if argv and argv[0] == "lsblk":
                return SimpleResult(0, lsblk_text, "")
            return SimpleResult(1, "", "unexpected program")

        self.tool.run_command = fake_runner
        before = snapshot(self.fx.root)
        code, out, err = self.fx.run_main(self.tool, ["plan", "/dev/sdb"])
        self.assertEqual(code, 0, err)
        self.assertTrue(calls)
        self.assertTrue(all(call[0] == "lsblk" for call in calls))
        self.assertEqual(before, snapshot(self.fx.root))


class FakeRunner:
    def __init__(self, fail_index=None, on_call=None, lsblk_outputs=None):
        self.calls = []
        self.fail_index = fail_index
        self.on_call = on_call
        self.lsblk_outputs = list(lsblk_outputs or [])

    def __call__(self, argv, input_data=None, timeout=600):
        self.calls.append((list(argv), input_data))
        index = len(self.calls)
        if argv and argv[0] == "lsblk":
            if self.lsblk_outputs:
                return SimpleResult(0, self.lsblk_outputs.pop(0), "")
            return SimpleResult(1, "", "unexpected lsblk call")
        if self.on_call:
            self.on_call(argv, index, input_data)
        if self.fail_index is not None and index == self.fail_index:
            return SimpleResult(1, "", "simulated failure")
        return SimpleResult(0, "", "")


def find_file(root, rel):
    return Path(root) / Path(*rel.split("/"))


class InstallTests(BaseTest):
    def setUp(self):
        super().setUp()
        self.fx.set_rows()

    def confirm(self):
        code, out, err = self.fx.run_main(self.tool, ["plan", "/dev/sdb", "--json"])
        self.assertEqual(code, 0, err)
        return json.loads(out)["confirm"]

    def run_install(self, runner, confirm=None, disk="/dev/sdb"):
        confirm = self.confirm() if confirm is None else confirm
        self.tool.run_command = runner
        return self.fx.run_main(
            self.tool, ["install", disk, "--confirm", confirm])

    def test_install_copies_both_slots_menu_and_loader_last(self):
        runner = FakeRunner()
        code, out, err = self.run_install(runner)
        self.assertEqual(code, 0, err)
        self.assertIn("installed FroodzOS on /dev/sdb", out)
        self.assertIn("warning: unplug the live stick", out)
        self.assertNotIn(SERIAL_SDB, out + err)
        mnt_a = self.fx.workdir / "mnt-a"
        mnt_b = self.fx.workdir / "mnt-b"
        for rel in ("EFI/Linux/froodzos-next.efi",
                    "froodzos/aarch64/airootfs.sfs"):
            src = find_file(self.fx.bootmnt, rel)
            self.assertEqual(find_file(mnt_a, rel).read_bytes(), src.read_bytes())
            self.assertEqual(find_file(mnt_b, rel).read_bytes(), src.read_bytes())
        for rel in ("boot/grub/grub.cfg", "boot/grub/arm64-efi/part_gpt.mod",
                    "boot/grub/fonts/ascii.pf2", "EFI/BOOT/BOOTAA64.EFI"):
            src = find_file(self.fx.bootmnt, rel)
            self.assertEqual(find_file(mnt_a, rel).read_bytes(), src.read_bytes())
        self.assertFalse(find_file(mnt_a, "boot/grub/grubenv").exists())
        self.assertFalse(find_file(mnt_b, "EFI/BOOT/BOOTAA64.EFI").exists())
        self.assertFalse(find_file(mnt_b, "boot/grub/grub.cfg").exists())
        commands = [call[0] for call in runner.calls]
        self.assertEqual(commands[0][0], "wipefs")
        self.assertEqual(commands[1][0], "sfdisk")
        self.assertEqual(commands[2], ["udevadm", "settle"])
        self.assertEqual([c[0] for c in commands[3:6]],
                         ["mkfs.vfat", "mkfs.vfat", "mkfs.ext4"])
        self.assertEqual(commands[6][0], "mount")
        self.assertEqual(commands[7][0], "mount")
        self.assertEqual(commands[8][0], "umount")
        self.assertEqual(commands[9][0], "umount")
        for argv, _data in runner.calls:
            joined = " ".join(argv)
            for forbidden in ("efibootmgr", "--force"):
                self.assertNotIn(forbidden, joined)
            self.assertNotEqual(argv[0], "dd")
            self.assertNotIn("efibootmgr", joined)
        sfdisk_input = runner.calls[1][1]
        self.assertIn("label: gpt", sfdisk_input)
        self.assertIn("label-id: ", sfdisk_input)
        self.assertEqual(sfdisk_input.count("uuid="), 3)
        self.assertIn('name="KESTREL_A64"', sfdisk_input)
        self.assertIn('name="FROODZ_B"', sfdisk_input)
        self.assertIn('name="FROODZ_PERSIST"', sfdisk_input)
        self.assertRegex(commands[3][6], r"^[0-9a-f]{8}$")
        self.assertRegex(commands[4][6], r"^[0-9a-f]{8}$")
        self.assertNotEqual(commands[3][6], commands[4][6])
        self.assertRegex(commands[5][5], r"^[0-9a-f-]{36}$")
        self.assertIn("-L", commands[5])
        self.assertIn("FROODZ_PERSIST", commands[5])

    def test_wrong_confirmation_text_writes_nothing(self):
        runner = FakeRunner()
        code, out, err = self.run_install(runner, confirm="Wrong Disk 1")
        self.assertEqual(code, 1)
        self.assertIn("confirmation text does not match", err)
        self.assertEqual(runner.calls, [])
        self.assertFalse(list(self.fx.workdir.rglob("BOOTAA64.EFI")))
        self.assertIn(self.confirm(), err)

    def test_disk_swapped_between_plan_and_install_stops(self):
        plan_confirm = self.confirm()
        self.fx.rows = [row.replace('SERIAL="%s"' % SERIAL_SDB,
                                    'SERIAL="TEST-SERIAL-OTHER-9"')
                        for row in self.fx.rows]
        self.fx.rows = [row.replace('SIZE="%d"' % (16 * GIB),
                                    'SIZE="%d"' % (32 * GIB))
                        if 'NAME="/dev/sdb"' in row else row
                        for row in self.fx.rows]
        self.fx.set_rows()
        runner = FakeRunner()
        self.tool.run_command = runner
        code, out, err = self.fx.run_main(
            self.tool, ["install", "/dev/sdb", "--confirm", plan_confirm])
        self.assertEqual(code, 1)
        self.assertIn("confirmation text does not match", err)
        self.assertEqual(runner.calls, [])

    def test_serial_change_between_check_and_write_stops_in_memory(self):
        confirm = self.confirm()
        original = self.fx.env.pop("FZ_INSTALL_LSBLK_OUTPUT")
        swapped = ("\n".join(
            [row.replace('SERIAL="%s"' % SERIAL_SDB,
                         'SERIAL="TEST-SERIAL-OTHER-9"')
             for row in self.fx.rows]) + "\n")
        runner = FakeRunner(lsblk_outputs=[original, swapped])
        self.tool.run_command = runner
        code, out, err = self.fx.run_main(
            self.tool, ["install", "/dev/sdb", "--confirm", confirm])
        self.assertEqual(code, 1)
        self.assertIn("disk identity changed before writing; stopped", err)
        self.assertNotIn(SERIAL_SDB, out + err)
        self.assertNotIn("TEST-SERIAL-OTHER-9", out + err)
        self.assertTrue(all(call[0][0] == "lsblk" for call in runner.calls))

    def test_every_external_step_failure_leaves_no_loader(self):
        probe = FakeRunner()
        code, _out, err = self.run_install(probe)
        self.assertEqual(code, 0, err)
        total = len(probe.calls)
        self.assertEqual(total, 10)
        for fail_index in range(1, total + 1):
            with self.subTest(fail_index=fail_index):
                shutil.rmtree(self.fx.workdir)
                self.fx.workdir.mkdir(parents=True)
                self.fx.set_rows()
                runner = FakeRunner(fail_index=fail_index)
                code, out, err = self.run_install(runner)
                self.assertNotEqual(code, 0, out)
                loader = list(self.fx.workdir.rglob("BOOTAA64.EFI"))
                self.assertEqual(loader, [])

    def test_loader_copy_failure_leaves_no_loader(self):
        loader_src = find_file(self.fx.bootmnt, "EFI/BOOT/BOOTAA64.EFI")

        def on_call(argv, index, _data):
            if argv[0] == "umount" and loader_src.exists():
                loader_src.unlink()

        runner = FakeRunner(on_call=on_call)
        code, out, err = self.run_install(runner)
        self.assertEqual(code, 1)
        self.assertFalse(list(self.fx.workdir.rglob("BOOTAA64.EFI")))
        self.assertNotIn("BOOTAA64", out)

    def test_menu_copy_failure_leaves_no_loader(self):
        cfg = find_file(self.fx.bootmnt, "boot/grub/grub.cfg")

        def on_call(argv, index, _data):
            if argv[0] == "umount" and cfg.exists():
                cfg.unlink()

        runner = FakeRunner(on_call=on_call)
        code, _out, _err = self.run_install(runner)
        self.assertEqual(code, 1)
        self.assertFalse(list(self.fx.workdir.rglob("BOOTAA64.EFI")))

    def test_no_internal_write_gate_blocks_plan_and_install(self):
        self.fx.rows = [row.replace('RO="1"', 'RO="0"')
                        if 'NAME="/dev/nvme0n1"' in row else row
                        for row in self.fx.rows]
        self.fx.set_rows()
        self.fx.add_sysfs("nvme0n1", "/sys/devices/pci0000:00/nvme/nvme0/block/nvme0n1", ro="0")
        runner = FakeRunner()
        self.tool.run_command = runner
        for argv in (["plan", "/dev/sdb"],
                     ["install", "/dev/sdb", "--confirm", "Test SSD %d" % (16 * GIB)]):
            with self.subTest(argv=argv):
                code, out, err = self.fx.run_main(self.tool, argv)
                self.assertEqual(code, 1)
                self.assertIn("internal disk not read-only", err)
        self.assertEqual(runner.calls, [])

    def test_install_requires_confirm_and_rejects_unknown_options(self):
        for args in (["install", "/dev/sdb"],
                     ["install", "/dev/sdb", "--force", "x"],
                     ["install", "--confirm", "x"]):
            with self.subTest(args=args):
                code, out, err = self.fx.run_main(self.tool, args)
                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertTrue(err)
        runner = FakeRunner()
        code, out, err = self.run_install(runner, confirm="Test SSD %d" % (42 * GIB))
        self.assertEqual(code, 1)
        self.assertEqual(runner.calls, [])

    def test_no_forbidden_program_and_no_autostart_files(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("efibootmgr", source)
        self.assertNotIn("--force", source)
        self.assertIsNone(re.search(r"(?<![A-Za-z0-9_])dd(?![A-Za-z0-9_])", source))
        overlay = ROOT / "builder/public-image/rootfs-overlay"
        starters = []
        for pattern in ("usr/share/applications/*", "etc/systemd/system/*"):
            for path in overlay.glob(pattern):
                if path.is_file() and "fz-install" in path.read_text(encoding="utf-8", errors="replace"):
                    starters.append(str(path))
        self.assertEqual(starters, [])


if __name__ == "__main__":
    unittest.main()
