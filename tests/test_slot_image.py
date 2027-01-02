#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional FROODZ_B slot in the image build, the switch wiring and resume refusal."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "builder" / "public-image"
MAKE_USB = PUBLIC / "make-usb-image.sh"
CANDIDATE = PUBLIC / "build-candidate.sh"
BUILD_ROOT = PUBLIC / "build-root.sh"
BASH = shutil.which("bash")
PROTECTION = (
    "usr/local/sbin/fz-internal-disk-ro",
    "etc/systemd/system/fz-internal-disk-ro.service",
    "etc/systemd/system/sysinit.target.wants/fz-internal-disk-ro.service",
)


class BuildWiring(unittest.TestCase):
    def test_make_usb_image_has_the_optional_second_partition(self):
        data = MAKE_USB.read_bytes()
        self.assertNotIn(b"\r", data)
        self.assertTrue(data.startswith(b"#!/bin/bash\n"))
        text = data.decode("ascii")
        self.assertIn("FZ_SLOT_B_MIB", text)
        self.assertIn('name="FROODZ_B"', text)
        self.assertIn("mkfs.vfat -F 32 -n FROODZ_B", text)
        self.assertIn("whole number", text)
        self.assertIn("too small", text)
        self.assertIn("64", text)
        self.assertIn('printf \'label: gpt\\nstart=2048, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="KESTREL_A64"\\n\' | sfdisk --quiet "$OUT"', text)

    def test_candidate_passes_the_switch_to_root_menu_and_image(self):
        text = CANDIDATE.read_text(encoding="utf-8")
        self.assertIn("FZ_SLOTS", text)
        self.assertIn("--slots", text)
        self.assertIn("FZ_SLOT_B_MIB", text)
        self.assertIn("check_slots_match", text)
        self.assertIn("root was built with FZ_SLOTS", text)
        self.assertIn("FZ_SLOTS=\"$SLOTS\"", text)
        self.assertIn("rec \"slots 1\"", text)
        self.assertIn('python3 -B "$PI/make-menu-release.py" --version "$VER" --next-kernel "$(next_value release | cut -d- -f1)" --out "$CFG"', text)

    def test_root_enables_mark_good_only_under_the_same_switch(self):
        text = BUILD_ROOT.read_text(encoding="utf-8")
        self.assertIn('if [ "${FZ_SLOTS:-0}" = 1 ]; then', text)
        self.assertIn("fz-update-mark-good", text)
        self.assertIn("update slots: fz-update-mark-good.service enabled", text)
        self.assertNotIn("multi-user.target.wants/fz-update-mark-good.service", text)


@unittest.skipIf(sys.platform == "win32", "needs POSIX bash and coreutils")
@unittest.skipUnless(BASH, "bash not installed")
class MakeUsbImageBehaviour(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="fz-slot-image-")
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
        self.uki = self.tmp / "froodzos-next.efi"
        self.uki.write_bytes(b"U" * 200000)
        self.grubdir = self.tmp / "grub"
        self.grubdir.mkdir()
        (self.grubdir / "mods").write_bytes(b"M" * 4096)
        self.out = self.tmp / "out.img"
        self.listing = self.tmp / "listing"
        self.listing.write_text("".join("squashfs-root/%s\n" % e for e in PROTECTION), encoding="ascii")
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

    def write_stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body, encoding="ascii", newline="\n")
        path.chmod(0o755)

    def run_make(self, slot_b=None):
        for name in ("sfdisk.args", "sfdisk.in", "mkfs.args", "truncate.size", "sudo.args"):
            (self.capture / name).unlink(missing_ok=True)
        env = dict(os.environ, PATH=self.bin.as_posix() + os.pathsep + os.environ.get("PATH", ""),
                   FZ_GRUBDIR=str(self.grubdir), FAKE_CAPTURE=str(self.capture),
                   FAKE_SFS_LIST=str(self.listing))
        env.pop("FZ_IMG_SLACK_MB", None)
        if slot_b is None:
            env.pop("FZ_SLOT_B_MIB", None)
        else:
            env["FZ_SLOT_B_MIB"] = str(slot_b)
        return subprocess.run([BASH, str(MAKE_USB), str(self.out), str(self.sfs), "froodzos",
                               str(self.cfg), str(self.uki)], env=env, capture_output=True,
                              text=True, timeout=120)

    def expected_base(self):
        boot_size = 4
        payload = self.sfs.stat().st_size + self.cfg.stat().st_size + self.uki.stat().st_size + boot_size
        mod_bytes = int(subprocess.check_output(["du", "-sb", str(self.grubdir)], text=True).split()[0])
        total = (payload + mod_bytes) * 105 // 100 + 64 * 1024 * 1024
        mib = (total + 1048575) // 1048576 + 2
        system_bytes = self.sfs.stat().st_size + self.uki.stat().st_size
        minimum = (system_bytes + 64 * 1024 * 1024 + 1048575) // 1048576
        return mib, minimum

    def read_capture(self, name):
        path = self.capture / name
        return path.read_text(encoding="ascii") if path.exists() else ""

    def test_default_and_zero_are_identical_and_use_the_old_layout(self):
        mib, _minimum = self.expected_base()
        captures = []
        for value in (None, "0"):
            result = self.run_make(value)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            captures.append((self.read_capture("sfdisk.in"), self.read_capture("mkfs.args"),
                             self.read_capture("truncate.size"),
                             re.sub(r"mkimg-mnt\.\w+", "mkimg-mnt.X", self.read_capture("sudo.args"))))
        self.assertEqual(captures[0], captures[1])
        sfdisk, mkfs, truncate, sudo = captures[0]
        self.assertEqual('label: gpt\nstart=2048, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="KESTREL_A64"\n', sfdisk)
        self.assertIn("-F 32 -n KESTREL_A64 --offset 2048", mkfs)
        self.assertTrue(mkfs.strip().endswith(" %d" % ((mib - 2) * 1024)))
        self.assertNotIn("FROODZ_B", sfdisk + mkfs)
        self.assertEqual("%dM\n" % mib, truncate)
        self.assertEqual(1, sudo.count("mount -t vfat"))
        self.assertIn("offset=1048576", sudo)

    def test_second_partition_is_aligned_empty_and_keeps_gpt_backup_free(self):
        base_mib, _minimum = self.expected_base()
        b_mib = 1024
        result = self.run_make(str(b_mib))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        sfdisk = self.read_capture("sfdisk.in").splitlines()
        self.assertEqual(3, len(sfdisk))
        a_sect = (base_mib - 2) * 2048
        b_start = 2048 + a_sect
        b_sect = b_mib * 2048
        self.assertEqual("start=2048, size=%d, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name=\"KESTREL_A64\"" % a_sect, sfdisk[1])
        self.assertEqual("start=%d, size=%d, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name=\"FROODZ_B\"" % (b_start, b_sect), sfdisk[2])
        total_sectors = (base_mib + b_mib) * 2048
        self.assertEqual(0, b_start % 2048)
        self.assertEqual(2048, total_sectors - (b_start + b_sect))
        self.assertEqual("%dM\n" % (base_mib + b_mib), self.read_capture("truncate.size"))
        mkfs = self.read_capture("mkfs.args").splitlines()
        self.assertEqual(2, len(mkfs))
        self.assertIn("-n KESTREL_A64 --offset 2048", mkfs[0])
        self.assertIn("-n FROODZ_B --offset %d" % b_start, mkfs[1])
        self.assertTrue(mkfs[1].endswith(" %d" % (b_sect // 2)))
        self.assertEqual(1, self.read_capture("sudo.args").count("mount -t vfat"))

    def test_refuses_bad_and_too_small_sizes_before_touching_the_output(self):
        _base_mib, minimum = self.expected_base()
        for value in ("12.5", "abc", "-5", "1 0", "0x10", " "):
            with self.subTest(value=value):
                self.out.write_bytes(b"untouched")
                result = self.run_make(value)
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn("whole number", result.stdout + result.stderr)
                self.assertEqual(b"untouched", self.out.read_bytes())
        self.out.write_bytes(b"untouched")
        result = self.run_make(str(minimum - 1))
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("too small", result.stdout + result.stderr)
        self.assertIn("64", result.stdout + result.stderr)
        self.assertEqual(b"untouched", self.out.read_bytes())
        result = self.run_make(str(minimum))
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    def test_resume_refuses_mixing_a_root_built_without_slots_and_a_slots_menu(self):
        build = self.tmp / "build"
        work = build / "v04" / "cand-t"
        work.mkdir(parents=True)
        (work / "record.txt").write_text("candidate t version 0.5.0-dev.1 build x\nroot root.sfs\n", encoding="ascii")
        env = dict(os.environ, CAND_COMMIT="0" * 40, CAND_NAME="t", CAND_BUILD_ID="x",
                   FZ_BUILD_DIR=str(build), FZ_CANDIDATE_DIR=str(self.tmp / "out"), CAND_RESUME="1",
                   FZ_SLOTS="1", PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([BASH, str(CANDIDATE), "menu"], env=env, capture_output=True,
                                text=True, timeout=60)
        self.assertEqual(2, result.returncode, result.stdout + result.stderr)
        self.assertIn("root was built with FZ_SLOTS=0", result.stderr)
        self.assertFalse((self.tmp / "out").exists())


    def test_update_key_option_takes_only_a_public_ed25519_key_of_a_slots_image(self):
        openssl = shutil.which("openssl")
        if not openssl:
            self.skipTest("openssl not installed")
        key, pub, rsa = self.tmp / "k", self.tmp / "k.pub", self.tmp / "rsa.pub"
        subprocess.run([openssl, "genpkey", "-algorithm", "ed25519", "-out", key], check=True, capture_output=True)
        subprocess.run([openssl, "pkey", "-in", key, "-pubout", "-out", pub], check=True, capture_output=True)
        made = subprocess.run([openssl, "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"], check=True, capture_output=True)
        subprocess.run([openssl, "pkey", "-pubout", "-out", rsa], input=made.stdout, check=True, capture_output=True)
        for path, slots, message in ((pub, "0", "needs FZ_SLOTS=1"), (key, "1", "holds a private key"),
                                     (rsa, "1", "not an Ed25519 public key"), (self.tmp / "none", "1", "no such file"),
                                     (pub, "1", "CAND_COMMIT is not set")):   # the last one: the key is accepted, the next check stops
            with self.subTest(message=message):
                env = {k: v for k, v in os.environ.items() if not k.startswith("CAND_")}
                env.update(FZ_SLOTS=slots, FZ_UPDATE_PUB=str(path), PYTHONDONTWRITEBYTECODE="1")
                result = subprocess.run([BASH, str(CANDIDATE), "check"], env=env, capture_output=True, text=True, timeout=60)
                self.assertEqual(2, result.returncode, result.stdout + result.stderr)
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
