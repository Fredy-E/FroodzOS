#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The optional FZ_EPOCH repeatable-build switch, without running a real build."""
import importlib.machinery
import importlib.util
import lzma
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "builder" / "public-image"
CANDIDATE = PUBLIC / "build-candidate.sh"
BUILD_ROOT = PUBLIC / "build-root.sh"
MAKE_USB = PUBLIC / "make-usb-image.sh"
UKI_PY = PUBLIC / "build-gfx-variant-uki.py"
SWAP_PY = PUBLIC / "swap-initrd-modules.py"
DOC = ROOT / "docs" / "releases" / "CONTENTS-AND-REBUILD.md"
BASH = shutil.which("bash")
POSIX_BASH = sys.platform != "win32" and BASH is not None
PROTECTION = (
    "usr/local/sbin/fz-internal-disk-ro",
    "etc/systemd/system/fz-internal-disk-ro.service",
    "etc/systemd/system/sysinit.target.wants/fz-internal-disk-ro.service",
)
GUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def load_swap():
    loader = importlib.machinery.SourceFileLoader("fz_swap_repeatable", str(SWAP_PY))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("fz_swap_repeatable", loader))
    loader.exec_module(module)
    return module


SWAP = load_swap()


class StaticContract(unittest.TestCase):
    def test_candidate_reads_exports_and_records_epoch(self):
        text = CANDIDATE.read_text(encoding="utf-8")
        self.assertIn('case "${FZ_EPOCH:-}" in', text)
        self.assertIn("*[!0-9]*)", text)
        self.assertIn("FZ_EPOCH must be digits only", text)
        self.assertIn('export FZ_EPOCH SOURCE_DATE_EPOCH="$FZ_EPOCH" FZ_BUILD_ID="$CAND_BUILD_ID"', text)
        self.assertIn('rec "epoch $FZ_EPOCH"', text)
        self.assertIn("FZ_EXPECT_PACKAGES", text)
        self.assertIn("installed package list differs from FZ_EXPECT_PACKAGES", text)

    def test_unset_commands_are_unchanged(self):
        candidate = CANDIDATE.read_text(encoding="utf-8")
        self.assertIn('env LOWERSFS="$LOWER_SFS" PINSHA="$LOWER_SHA" FZ_ADD_ONLY=1 OUTNAME="$NAME" VER_ID="$VER" BUILD_ID="$CAND_BUILD_ID" \\', candidate)
        self.assertIn('env FZ_SLOT_B_MIB=0 bash "$PI/make-usb-image.sh" "$IMG" "$SFS" froodzos "$CFG" "$UKI1" "$UKI2" "$UKI3"', candidate)
        root = BUILD_ROOT.read_text(encoding="utf-8")
        self.assertIn('PAC="sudo pacman --config $BASE/pacman.conf --root $BASE/merged --dbpath $BASE/merged/var/lib/pacman --gpgdir $BASE/merged/etc/pacman.d/gnupg --cachedir $OUTDIR/pkgcache"', root)
        self.assertIn('sudo mksquashfs "$BASE/merged" "$OUTDIR/airootfs-${OUTNAME:-r4}.sfs" -comp xz -b ${SQ_BLOCK:-524288} -Xdict-size 100% -noappend -no-progress -processors 4 -mkfs-time 1794400000 > /dev/null', root)
        usb = MAKE_USB.read_text(encoding="utf-8")
        self.assertIn('printf \'label: gpt\\nstart=2048, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="KESTREL_A64"\\n\' | sfdisk --quiet "$OUT"', usb)
        self.assertIn('mkfs.vfat -F 32 -n KESTREL_A64 --offset 2048 "$OUT" $(( PART_SECT / 2 )) >/dev/null', usb)
        self.assertIn('sudo mount -t vfat -o loop,offset=1048576,uid="$(id -u)",gid="$(id -g)",umask=022 "$OUT" "$MNT"', usb)
        self.assertIn('for u in "$@"; do cp "$u" "$MNT/EFI/Linux/$(basename "$u")"; done', usb)

    def test_root_controls_for_epoch(self):
        text = BUILD_ROOT.read_text(encoding="utf-8")
        for part in (
            "FZ_EPOCH must be digits only",
            "mksquashfs -help-all",
            '-newermt "@$FZ_EPOCH"',
            '-mkfs-time "$FZ_EPOCH" > /dev/null',
            "--gpgdir $BASE/gnupg",
            'sudo cp -a "$BASE/merged/etc/pacman.d/gnupg/." "$BASE/gnupg/"',
            "--logfile /dev/null",
            "%INSTALLDATE%",
            "etc/machine-id",
            "var/lib/systemd/random-seed",
            "SigLevel    = Required DatabaseOptional",
            "LocalFileSigLevel = Required",
        ):
            self.assertIn(part, text)
        self.assertNotIn("TrustAll", text)
        self.assertNotIn("-all-time", text)      # one date for every file would make Python's and the font caches look outdated

    def test_boot_image_controls(self):
        candidate = CANDIDATE.read_text(encoding="utf-8")
        self.assertIn('SOURCE_DATE_EPOCH="$FZ_EPOCH"', candidate)
        uki = UKI_PY.read_text(encoding="utf-8")
        for part in ("fixed_epoch", "set_entry_mtime", "sorted(repl", "env['SOURCE_DATE_EPOCH'] = str(epoch)", "os.utime(p, (epoch, epoch))"):
            self.assertIn(part, uki)
        swap = SWAP_PY.read_text(encoding="utf-8")
        for part in ("fixed_epoch", "with_mtime", "sorted(dirs)", "sorted(files, key=lambda item: item[0])", "archive(without_modules(head)", "epoch)"):
            self.assertIn(part, swap)

    def test_usb_image_controls(self):
        text = MAKE_USB.read_text(encoding="utf-8")
        for part in (
            "FZ_EPOCH must be digits only",
            "FZ_BUILD_ID must be set when FZ_EPOCH is set",
            "epoch_guid", "epoch_serial", "label-id: %s", "uuid=%s",
            '-i "$FAT_A_SERIAL"', '-i "$FAT_B_SERIAL"',
            'touch -d "@$FZ_EPOCH" "$W/embedded.cfg"',
            'SOURCE_DATE_EPOCH="$FZ_EPOCH" grub-mkstandalone',
            'export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH="$FZ_EPOCH"', 'mmd -i "$A"', 'mcopy -i "$A" "$SFS"',
            'name="KESTREL_A64"', 'name="FROODZ_B"',
        ):
            self.assertIn(part, text)

    def test_document_states_boundaries(self):
        text = DOC.read_text(encoding="utf-8")
        for part in ("FZ_EPOCH", "FZ_EXPECT_PACKAGES", "mirror", "No two-build comparison has been made yet", "Tool versions"):
            self.assertIn(part, text)


class WineRegistry(unittest.TestCase):
    TOOL = PUBLIC / "fix-wine-registry.py"
    TEXT = ('WINE REGISTRY Version 2\n;; All keys relative to REGISTRY\\\\Machine\n\n#arch=win64\n\n'
            '[Software\\\\A [x] 7] %d\n#time=1dd989a1cda7ebe\n"MachineGuid"="%s"\n"VideoID"="{%s}"\n'
            '"Other"="1f2c51d2-a356-431c-a22e-be0145d6dbf7"\n"Text"="[a] 12"\n')

    def run_tool(self, folder, number, guid, seed="build-a"):
        path = Path(folder) / "system.reg"
        path.write_bytes((self.TEXT % (number, guid, guid)).encode())
        subprocess.run([sys.executable, "-B", str(self.TOOL), "1798650000", seed, str(path)], check=True)
        return path.read_bytes().decode()

    def test_two_set_ups_become_the_same_and_nothing_else_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            one = self.run_tool(tmp, 1798661556, "1f2c51d2-a356-431c-a22e-be0145d6dbf7")
            two = self.run_tool(tmp, 1798661912, "46a29576-61f0-4a66-8b0d-f26bfa072a29")
            other = self.run_tool(tmp, 1798661912, "46a29576-61f0-4a66-8b0d-f26bfa072a29", "build-b")
        self.assertEqual(one, two)
        self.assertNotEqual(one, other)
        lines = one.splitlines()
        self.assertEqual("[Software\\\\A [x] 7] 1798650000", lines[5])
        self.assertEqual((1798650000 + 11644473600) * 10 ** 7, int(lines[6][6:], 16))
        self.assertRegex(lines[7], r'^"MachineGuid"="[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-8[0-9a-f]{3}-[0-9a-f]{12}"$')
        self.assertRegex(lines[8], r'^"VideoID"="\{[0-9a-f-]{36}\}"$')
        self.assertEqual(['"Other"="1f2c51d2-a356-431c-a22e-be0145d6dbf7"', '"Text"="[a] 12"'], lines[9:])

    def test_only_a_repeatable_build_calls_it(self):
        text = (PUBLIC / "make-wine-base.sh").read_text(encoding="utf-8")
        self.assertIn('if [ -n "${FZ_EPOCH:-}" ]; then', text)
        self.assertIn('"$HERE/fix-wine-registry.py" "$FZ_EPOCH"', text)
        self.assertIn("var/cache/ldconfig/aux-cache", BUILD_ROOT.read_text(encoding="utf-8"))


class SwapArchives(unittest.TestCase):
    def test_fixed_epoch_environment(self):
        with mock.patch.dict(os.environ, {"FZ_EPOCH": "1794400000"}, clear=True):
            self.assertEqual(SWAP.fixed_epoch(), 1794400000)
        with mock.patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "1234"}, clear=True):
            self.assertEqual(SWAP.fixed_epoch(), 1234)
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(SWAP.fixed_epoch())
        with mock.patch.dict(os.environ, {"FZ_EPOCH": "12x"}, clear=True):
            with self.assertRaises(ValueError):
                SWAP.fixed_epoch()

    def test_archive_uses_fixed_time_and_sorted_names(self):
        cpio = SWAP.cpio
        trailer = cpio._entry(cpio.TRAILER, mode=0)
        blob = cpio._entry("b.txt", b"b") + cpio._entry("a.txt", b"a") + trailer
        kept, _ = cpio.entries(blob)
        epoch = 1794400000
        out = SWAP.archive(kept, [("file/z", b"z"), ("file/a", b"a")], ["dir2", "dir1"], epoch)
        entries, _ = cpio.entries(out)
        self.assertEqual(["b.txt", "a.txt", "dir1/", "dir2/", "file/a", "file/z", "TRAILER!!!"],
                         [e.name for e in entries])
        self.assertEqual({e.fields[5] for e in entries}, {epoch})
        plain, _ = cpio.entries(SWAP.archive(kept, [("file/z", b"z")], [], None))
        self.assertEqual({e.fields[5] for e in plain}, {0})
        self.assertFalse([e.name for e in plain if e.name.startswith("file/") and e.name != "file/z"])

    @unittest.skipUnless(POSIX_BASH, "needs POSIX links and a stub depmod")
    def test_whole_swap_uses_fixed_time(self):
        cpio = SWAP.cpio
        with tempfile.TemporaryDirectory() as tmp:
            trailer = cpio._entry(cpio.TRAILER, mode=0)
            early = cpio.add_or_replace(trailer, "usr/lib/modules/1.0-old/kernel/a/loop.ko.zst", b"OLD")
            main = cpio.add_or_replace(trailer, "hooks/kestrel_disk_ro", b"guard", mode=0o100755)
            tree = Path(tmp) / "usr/lib/modules/2.0-new"
            (tree / "kernel/a").mkdir(parents=True)
            (tree / "kernel/a/loop.ko.zst").write_bytes(b"NEW")
            (tree / "modules.dep").write_text("kernel/a/loop.ko.zst:\n", encoding="utf-8")
            (tree / "modules.builtin").write_text("".join("kernel/x/%s.ko\n" % n for n in SWAP.MUST if n != "loop"), encoding="utf-8")
            blob = early + b"\0" * 64 + lzma.compress(main, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC32)

            def depmod(cmd, check):
                Path(cmd[2], "lib/modules", cmd[3], "modules.dep.bin").write_bytes(b"NEWINDEX")
                return subprocess.CompletedProcess(cmd, 0)

            with mock.patch.dict(os.environ, {"FZ_EPOCH": "1794400000"}, clear=True):
                with mock.patch.object(SWAP.subprocess, "run", side_effect=depmod):
                    new, _chosen, _missing = SWAP.swap(blob, tmp, "2.0-new")
            head, main = SWAP.split_initrd(new)
            parsed = SWAP.cpio.entries(head)[0] + SWAP.cpio.entries(main)[0]
            self.assertEqual({e.fields[5] for e in parsed}, {1794400000})


@unittest.skipUnless(POSIX_BASH, "needs POSIX bash and coreutils")
class CandidateBehaviour(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="fz-repeat-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.bin = self.tmp / "bin"
        self.capture = self.tmp / "capture"
        self.build = self.tmp / "build"
        self.bin.mkdir()
        self.capture.mkdir()
        self.build.mkdir()
        self.write_stub("python3", 'printf "%s\\n" "raptor"\n')

    def write_stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body, encoding="ascii", newline="\n")
        path.chmod(0o755)

    def base_env(self, **extra):
        env = dict(os.environ)
        for key in ("FZ_EPOCH", "FZ_BUILD_ID", "SOURCE_DATE_EPOCH", "FZ_EXPECT_PACKAGES"):
            env.pop(key, None)
        env.update(CAND_COMMIT="0" * 40, CAND_NAME="t", CAND_BUILD_ID="build-a",
                   FZ_BUILD_DIR=str(self.build), FZ_CANDIDATE_DIR=str(self.tmp / "out"),
                   FAKE_CAPTURE=str(self.capture), PYTHONDONTWRITEBYTECODE="1")
        env["PATH"] = self.bin.as_posix() + os.pathsep + os.environ.get("PATH", "")
        env.update(extra)
        return env

    def test_epoch_is_passed_and_unset_commands_stay_the_same(self):
        self.write_stub("bash",
                        'printf "%s\\n" "$*" > "$FAKE_CAPTURE/bash.args"\n'
                        'env | sort > "$FAKE_CAPTURE/bash.env"\n'
                        'out=$2; : > "$out"; printf "fake\\n" > "$out.sha256"\n')
        work = self.build / "v04" / "cand-t"
        work.mkdir(parents=True)
        (work / "record.txt").write_text("candidate t version 0.5.0-dev.1 build build-a\n", encoding="ascii")

        def run(**extra):
            img = self.build / "FroodzOS-0.5.0-dev.1-raptor-t.img"
            img.unlink(missing_ok=True)
            Path(str(img) + ".sha256").unlink(missing_ok=True)
            result = subprocess.run([BASH, str(CANDIDATE), "image"], env=self.base_env(**extra),
                                    capture_output=True, text=True, timeout=60)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            args = (self.capture / "bash.args").read_text(encoding="ascii")
            env = dict(line.split("=", 1) for line in (self.capture / "bash.env").read_text(encoding="utf-8").splitlines() if "=" in line)
            return args, env

        unset_args, unset_env = run()
        self.assertNotIn("FZ_EPOCH", unset_env)
        self.assertNotIn("SOURCE_DATE_EPOCH", unset_env)
        self.assertNotIn("FZ_BUILD_ID", unset_env)
        self.assertNotIn("epoch ", (work / "record.txt").read_text(encoding="utf-8"))
        epoch_args, epoch_env = run(FZ_EPOCH="1794400000")
        self.assertEqual(unset_args, epoch_args)
        self.assertEqual(epoch_env.get("FZ_EPOCH"), "1794400000")
        self.assertEqual(epoch_env.get("SOURCE_DATE_EPOCH"), "1794400000")
        self.assertEqual(epoch_env.get("FZ_BUILD_ID"), "build-a")
        self.assertIn("epoch 1794400000", (work / "record.txt").read_text(encoding="utf-8"))

    def test_non_digit_epoch_is_refused(self):
        for value in ("12x", "abc", "-1", "1 2", "1.5", "0x10"):
            with self.subTest(value=value):
                result = subprocess.run([BASH, str(CANDIDATE)], env=self.base_env(FZ_EPOCH=value),
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn("FZ_EPOCH must be digits only", result.stderr)

    def test_expected_packages_match_and_mismatch(self):
        self.write_stub("bash",
                        'out="$FZ_BUILD_DIR/airootfs-$OUTNAME.sfs"; : > "$out"\n'
                        'cp "$FAKE_INSTALLED" "$FZ_BUILD_DIR/$OUTNAME-installed.txt"\n'
                        'printf "%s\\n" "kernel backstop pin installed" "newer kernel 9.9-test installed" "bluetooth.service enabled"\n')
        work = self.build / "v04" / "cand-t"
        nextdir = self.build / "v04" / "kernel-next"
        work.mkdir(parents=True)
        nextdir.mkdir(parents=True)
        (nextdir / "next.env").write_text(
            "release=9.9-test\nuname_version=#1 test\nImage-next=aaaa\nslim3-next.dtb=bbbb\nmodules-next.tar=cccc\nkernel-next.config=dddd\n",
            encoding="ascii")
        installed = self.tmp / "installed.txt"
        installed.write_text("pkg-a 1.0-1\npkg-b 2.0-1\n", encoding="ascii")
        expected = self.tmp / "expected.txt"
        expected.write_text("pkg-a 1.0-1\npkg-b 2.0-1\n", encoding="ascii")
        env = self.base_env(FZ_EXPECT_PACKAGES=str(expected), FAKE_INSTALLED=str(installed))
        result = subprocess.run([BASH, str(CANDIDATE), "root"], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertIn("installed package list matches FZ_EXPECT_PACKAGES", result.stdout)

        (work / "record.txt").write_text("candidate t version 0.5.0-dev.1 build build-a\n", encoding="ascii")
        (self.build / "airootfs-t.sfs").unlink()
        expected.write_text("pkg-a 1.0-1\npkg-b 9.9-1\n", encoding="ascii")
        result = subprocess.run([BASH, str(CANDIDATE), "root"], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("differs from FZ_EXPECT_PACKAGES", result.stderr)
        self.assertNotIn("ROOT_OK", result.stdout)

        result = subprocess.run([BASH, str(CANDIDATE), "root"],
                                env=self.base_env(FZ_EXPECT_PACKAGES=str(self.tmp / "missing.txt")),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("FZ_EXPECT_PACKAGES file not found", result.stderr)

    def test_root_mksquashfs_help_is_checked(self):
        self.write_stub("mksquashfs",
                        'printf "%s\\n" "Usage: mksquashfs" "-all-time <time>" >&2\nexit 1\n')
        env = dict(os.environ, FZ_EPOCH="1794400000")
        env["PATH"] = self.bin.as_posix() + os.pathsep + os.environ.get("PATH", "")
        result = subprocess.run([BASH, str(BUILD_ROOT)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("lacks -mkfs-time", result.stdout + result.stderr)
        self.assertIn("mksquashfs -help-all", result.stdout + result.stderr)
        # squashfs-tools 4.7 lists the option only in -help-all; the next step then stops for another reason (no input root here)
        self.write_stub("mksquashfs", 'case "$1" in -help-all) echo "-mkfs-time <time>";; *) echo "Run -help-all";; esac\n')
        self.write_stub("sudo", "exit 9\n")
        self.write_stub("sha256sum", "exit 9\n")
        result = subprocess.run([BASH, str(BUILD_ROOT)], env=dict(env, LOWERSFS=str(self.tmp / "none"), HOME=str(self.tmp)),
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(0, result.returncode)
        self.assertNotIn("lacks -mkfs-time", result.stdout + result.stderr)
        result = subprocess.run([BASH, str(BUILD_ROOT)], env=dict(env, FZ_EPOCH="bad"),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("FZ_EPOCH must be digits only", result.stdout + result.stderr)


@unittest.skipUnless(POSIX_BASH, "needs POSIX bash and coreutils")
class UsbImageBehaviour(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="fz-repeat-usb-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.bin = self.tmp / "bin"
        self.capture = self.tmp / "capture"
        self.bin.mkdir()
        self.capture.mkdir()
        self.sfs = self.tmp / "root.sfs"
        self.sfs.write_bytes(b"S" * 120000)
        self.cfg = self.tmp / "grub.cfg"
        self.cfg.write_bytes(b"C" * 500)
        self.uki_z = self.tmp / "z.efi"
        self.uki_z.write_bytes(b"Z" * 200000)
        self.uki_a = self.tmp / "a.efi"
        self.uki_a.write_bytes(b"A" * 100000)
        self.grubdir = self.tmp / "grub"
        self.grubdir.mkdir()
        (self.grubdir / "b.mod").write_bytes(b"B" * 4096)
        (self.grubdir / "a.mod").write_bytes(b"A" * 4096)
        (self.grubdir / "a.lst").write_bytes(b"L" * 100)
        self.out = self.tmp / "out.img"
        self.listing = self.tmp / "listing"
        self.listing.write_text("".join("squashfs-root/%s\n" % e for e in PROTECTION), encoding="ascii")
        self.real_cp = shutil.which("cp") or "/bin/cp"
        self.write_stub("unsquashfs", 'cat "$FAKE_SFS_LIST"\n')
        self.write_stub("grub-mkstandalone",
                        'out=\nwhile [ $# -gt 0 ]; do case "$1" in -o) shift; out=$1;; esac; shift; done\n'
                        'printf boot > "$out"\n')
        self.write_stub("sfdisk",
                        'printf "%s\\n" "$*" > "$FAKE_CAPTURE/sfdisk.args"\n'
                        'cat > "$FAKE_CAPTURE/sfdisk.in"\n')
        self.write_stub("mkfs.vfat", 'printf "%s\\n" "$*" >> "$FAKE_CAPTURE/mkfs.args"\n')
        self.write_stub("truncate",
                        '[ "$1" = -s ] || exit 1\nprintf "%s\\n" "$2" > "$FAKE_CAPTURE/truncate.size"\n: > "$3"\n')
        self.write_stub("sudo", 'printf "%s\\n" "$*" >> "$FAKE_CAPTURE/sudo.args"\n')
        for tool in ("mmd", "mcopy"):
            self.write_stub(tool, 'printf "%s\\n" "$SOURCE_DATE_EPOCH $TZ $*" >> "$FAKE_CAPTURE/' + tool + '.args"\n')
        self.write_stub("cp", 'printf "%s\\n" "$*" >> "$FAKE_CAPTURE/cp.args"\nexec "$FAKE_CP_REAL" "$@"\n')

    def write_stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body, encoding="ascii", newline="\n")
        path.chmod(0o755)

    def run_make(self, extra=None, slot_b=None):
        for name in ("sfdisk.args", "sfdisk.in", "mkfs.args", "truncate.size", "sudo.args", "cp.args", "mmd.args", "mcopy.args"):
            (self.capture / name).unlink(missing_ok=True)
        env = dict(os.environ, PATH=self.bin.as_posix() + os.pathsep + os.environ.get("PATH", ""),
                   FZ_GRUBDIR=str(self.grubdir), FAKE_CAPTURE=str(self.capture),
                   FAKE_SFS_LIST=str(self.listing), FAKE_CP_REAL=self.real_cp)
        for key in ("FZ_EPOCH", "FZ_BUILD_ID", "CAND_BUILD_ID", "FZ_IMG_SLACK_MB", "FZ_FONT_DIR"):
            env.pop(key, None)
        if slot_b is None:
            env.pop("FZ_SLOT_B_MIB", None)
        else:
            env["FZ_SLOT_B_MIB"] = str(slot_b)
        if extra:
            env.update(extra)
        return subprocess.run([BASH, str(MAKE_USB), str(self.out), str(self.sfs), "froodzos",
                               str(self.cfg), str(self.uki_z), str(self.uki_a)],
                              env=env, capture_output=True, text=True, timeout=120)

    def read_capture(self, name):
        path = self.capture / name
        return path.read_text(encoding="ascii") if path.exists() else ""

    def test_epoch_derives_guids_serials_and_fixed_order(self):
        first = self.run_make({"FZ_EPOCH": "1794400000", "FZ_BUILD_ID": "build-one"})
        self.assertEqual(0, first.returncode, first.stdout + first.stderr)
        sfdisk = self.read_capture("sfdisk.in")
        lines = sfdisk.splitlines()
        self.assertEqual("label: gpt", lines[0])
        self.assertTrue(lines[1].startswith("label-id: "))
        disk_guid = lines[1].split(": ", 1)[1]
        self.assertRegex(disk_guid, GUID_RE)
        part = lines[2]
        found = re.search(r"uuid=([0-9a-f-]+)", part)
        self.assertIsNotNone(found)
        self.assertRegex(found.group(1), GUID_RE)
        self.assertIn('name="KESTREL_A64"', part)
        self.assertNotIn("FROODZ_B", sfdisk)
        mkfs = self.read_capture("mkfs.args")
        serial = re.search(r"-i ([0-9A-F]{8})", mkfs)
        self.assertIsNotNone(serial)
        self.assertIn("-F 32 -n KESTREL_A64 --offset 2048", mkfs)
        self.assertRegex(self.read_capture("truncate.size"), r"^\d+M\n$")
        self.assertEqual("", self.read_capture("sudo.args"))      # nothing is mounted
        copies = self.read_capture("mcopy.args").splitlines()
        self.assertTrue(copies and all(line.startswith("1794400000 UTC -i ") for line in copies))
        self.assertEqual(["BOOTAA64.EFI", "z.efi", "a.efi", "grub.cfg", "a.mod", "b.mod", "a.lst", "root.sfs"],
                         [Path(line.split()[4]).name for line in copies])

        second = self.run_make({"FZ_EPOCH": "1794400000", "FZ_BUILD_ID": "build-one"})
        self.assertEqual(0, second.returncode, second.stdout + second.stderr)
        self.assertEqual(sfdisk, self.read_capture("sfdisk.in"))
        self.assertEqual(mkfs, self.read_capture("mkfs.args"))
        self.assertEqual(serial.group(1), re.search(r"-i ([0-9A-F]{8})", self.read_capture("mkfs.args")).group(1))

        other = self.run_make({"FZ_EPOCH": "1794400000", "FZ_BUILD_ID": "build-two"})
        self.assertEqual(0, other.returncode, other.stdout + other.stderr)
        other_lines = self.read_capture("sfdisk.in").splitlines()
        self.assertNotEqual(disk_guid, other_lines[1].split(": ", 1)[1])
        other_serial = re.search(r"-i ([0-9A-F]{8})", self.read_capture("mkfs.args")).group(1)
        self.assertNotEqual(serial.group(1), other_serial)

    def test_epoch_slot_variant_uses_both_guids_and_serials(self):
        result = self.run_make({"FZ_EPOCH": "1794400000", "FZ_BUILD_ID": "build-slot"}, slot_b=1024)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        lines = self.read_capture("sfdisk.in").splitlines()
        self.assertEqual(4, len(lines))
        self.assertEqual("label: gpt", lines[0])
        self.assertRegex(lines[1].split(": ", 1)[1], GUID_RE)
        self.assertEqual(2, sum("uuid=" in line for line in lines[1:]))
        self.assertIn('name="KESTREL_A64"', lines[2])
        self.assertIn('name="FROODZ_B"', lines[3])
        mkfs = self.read_capture("mkfs.args").splitlines()
        self.assertEqual(2, len(mkfs))
        serials = [re.search(r"-i ([0-9A-F]{8})", line).group(1) for line in mkfs]
        self.assertEqual(2, len(set(serials)))
        self.assertIn("-n KESTREL_A64 --offset 2048", mkfs[0])
        self.assertIn("-n FROODZ_B --offset", mkfs[1])

    def test_epoch_refuses_bad_value_and_missing_build_id(self):
        self.out.write_bytes(b"untouched")
        bad = self.run_make({"FZ_EPOCH": "12x", "FZ_BUILD_ID": "build-one"})
        self.assertEqual(2, bad.returncode, bad.stdout + bad.stderr)
        self.assertIn("FZ_EPOCH must be digits only", bad.stdout + bad.stderr)
        self.assertEqual(b"untouched", self.out.read_bytes())
        missing = self.run_make({"FZ_EPOCH": "1794400000"})
        self.assertEqual(2, missing.returncode, missing.stdout + missing.stderr)
        self.assertIn("FZ_BUILD_ID must be set", missing.stdout + missing.stderr)
        self.assertEqual(b"untouched", self.out.read_bytes())

    def test_without_epoch_the_old_commands_are_used(self):
        result = self.run_make({"FZ_BUILD_ID": "build-one"})
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        sfdisk = self.read_capture("sfdisk.in")
        self.assertNotIn("label-id:", sfdisk)
        self.assertNotIn("uuid=", sfdisk)
        self.assertNotIn("-i ", self.read_capture("mkfs.args"))


if __name__ == "__main__":
    unittest.main()
