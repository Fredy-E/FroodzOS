#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""The internal NVMe disk must be read-only before udev, udisks2 or the desktop can see it.

Covers the early initramfs rule, the pre-udev oneshot service, the public-UKI
injection and the cpio editor. Nothing here opens a real block device.
"""
import os
import shutil
import re
import shlex
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / 'builder/public-image'
OVL = PUBLIC / 'rootfs-overlay'
sys.path.insert(0, str(ROOT / 'builder'))
sys.path.insert(0, str(PUBLIC))

import initramfs_edit  # noqa: E402
from initramfs_disk_ro_gate import RULE_PATH, check_disk_ro  # noqa: E402

RULE = OVL / RULE_PATH
HOOK = ROOT / 'builder/initcpio/install/kestrel_disk_ro'
SCRIPT = OVL / 'usr/local/sbin/fz-internal-disk-ro'
UNIT = OVL / 'etc/systemd/system/fz-internal-disk-ro.service'
BUILD_ROOT = PUBLIC / 'build-root.sh'
BUILD_LIVE = ROOT / 'builder/build-live-uki.sh'
BUILD_PUBLIC = PUBLIC / 'build-public-uki.py'
VALIDATE = ROOT / 'builder/validate-live-initramfs.py'
MAKE_USB = PUBLIC / 'make-usb-image.sh'

PROTECTION = ('usr/local/sbin/fz-internal-disk-ro',
              'etc/systemd/system/fz-internal-disk-ro.service',
              'etc/systemd/system/sysinit.target.wants/fz-internal-disk-ro.service')

HOOKS_EXPECTED = ('HOOKS=(base kestrel_disk_ro udev archiso modconf kestrel_firmware '
                  'kestrel_efilog kestrel_log kestrel_text kestrel_graphics kms block filesystems keyboard)')


def cpio_entry(name, data=b'', mode=0o100644, ino=1, nlink=1):
    name_bytes = name.encode() + b'\0'
    fields = (ino, mode, 0, 0, nlink, 0, len(data), 0, 0, 0, 0, len(name_bytes), 0)
    head = b'070701' + b''.join(('%08X' % v).encode() for v in fields) + name_bytes
    head += b'\0' * ((4 - len(head) % 4) % 4)
    body = head + data
    return body + b'\0' * ((4 - len(body) % 4) % 4)


def cpio(entries):
    return b''.join(cpio_entry(n, d, m, i) for i, (n, d, m) in enumerate(entries, 1)) + \
        cpio_entry('TRAILER!!!', b'', 0, 999)


class RuleTests(unittest.TestCase):
    def code_lines(self):
        return [line for line in RULE.read_text().splitlines()
                if line.strip() and not line.lstrip().startswith('#')]

    def test_rule_matches_only_internal_nvme_and_sets_the_block_flag(self):
        code = self.code_lines()
        self.assertEqual(len(code), 1)
        self.assertIn('KERNEL=="nvme[0-9]*n[0-9]*"', code[0])
        self.assertIn('SUBSYSTEM=="block"', code[0])
        self.assertIn('RUN+="/usr/bin/blockdev --setro $devnode"', code[0])
        self.assertIn('UDISKS_AUTO}="0"', code[0])
        self.assertIn('ro,nosuid,nodev,noexec', code[0])
        self.assertNotIn('ATTR{ro}', code[0])
        self.assertNotIn('sd[a-z]', code[0])

    def test_rule_is_the_one_source_for_root_initramfs_and_public_build(self):
        self.assertIn(RULE_PATH, HOOK.read_text())
        self.assertIn('rootfs-overlay', BUILD_PUBLIC.read_text())
        self.assertIn(RULE_PATH, BUILD_PUBLIC.read_text())
        self.assertIn('etc/udev/rules.d/90-froodzos-internal-ro.rules', BUILD_ROOT.read_text())

    def test_rule_has_no_cr_bytes(self):
        self.assertNotIn(b'\r', RULE.read_bytes())


class GateTests(unittest.TestCase):
    def make_root(self, d, rule=None, blockdev=True, driver=True):
        root = Path(d)
        if driver:
            host = root / 'usr/lib/modules/7.3.0/kernel/drivers/nvme/host'
            host.mkdir(parents=True, exist_ok=True)
            (host / 'nvme.ko.zst').write_bytes(b'')
        (root / RULE_PATH).parent.mkdir(parents=True, exist_ok=True)
        (root / RULE_PATH).write_bytes(RULE.read_bytes() if rule is None else rule)
        if blockdev:
            (root / 'usr/bin').mkdir(parents=True, exist_ok=True)
            (root / 'usr/bin/blockdev').write_bytes(b'')
            (root / 'usr/bin/blockdev').chmod(0o755)
        return root

    def test_missing_nvme_driver_fails_unless_built_in(self):
        # without the driver the disk never appears in the initramfs and the rule does nothing
        with tempfile.TemporaryDirectory() as d:
            root = self.make_root(d, driver=False)
            self.assertFalse(check_disk_ro(root)['disk_ro_nvme_driver_present'])
            builtin = root / 'usr/lib/modules/7.3.0/modules.builtin'
            builtin.parent.mkdir(parents=True)
            builtin.write_text('kernel/drivers/nvme/host/nvme.ko\n', encoding='utf-8')
            self.assertTrue(check_disk_ro(root)['disk_ro_nvme_driver_present'])

    @unittest.skipIf(sys.platform == 'win32', 'no executable bit on Windows')
    def test_blockdev_must_be_executable(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.make_root(d)
            (root / 'usr/bin/blockdev').chmod(0o644)
            self.assertFalse(check_disk_ro(root)['disk_ro_blockdev_present'])

    def test_good_initramfs_passes(self):
        with tempfile.TemporaryDirectory() as d:
            checks = check_disk_ro(self.make_root(d))
            self.assertTrue(all(checks.values()), checks)

    def test_missing_rule_fails(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.make_root(d)
            (root / RULE_PATH).unlink()
            checks = check_disk_ro(root)
            self.assertFalse(checks['disk_ro_rule_present'])
            self.assertFalse(checks['disk_ro_rule_sets_read_only'])

    def test_missing_blockdev_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            checks = check_disk_ro(self.make_root(d, blockdev=False))
            self.assertFalse(checks['disk_ro_blockdev_present'])

    def test_rule_for_all_scsi_disks_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            bad = RULE.read_text().replace('KERNEL=="nvme[0-9]*n[0-9]*"', 'KERNEL=="sd[a-z]*"')
            checks = check_disk_ro(self.make_root(d, bad.encode()))
            self.assertFalse(checks['disk_ro_rule_matches_nvme_only'])

    def test_a_wider_match_or_an_extra_condition_is_rejected(self):
        good = RULE.read_text()
        for bad in (good.replace('KERNEL=="nvme[0-9]*n[0-9]*"', 'KERNEL=="nvme[0-9]*n[0-9]*|mmcblk*"'),
                    good.replace('SUBSYSTEM=="block",', 'SUBSYSTEM=="block", ENV{ID_MODEL}=="x",')):
            self.assertNotEqual(bad, good)
            with tempfile.TemporaryDirectory() as d:
                checks = check_disk_ro(self.make_root(d, bad.encode()))
                self.assertFalse(checks['disk_ro_rule_is_exact'])

    def test_extra_code_line_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            bad = RULE.read_bytes() + b'ACTION=="add", RUN+="/bin/false"\n'
            checks = check_disk_ro(self.make_root(d, bad))
            self.assertFalse(checks['disk_ro_rule_single_line'])

    def test_crlf_rule_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            bad = RULE.read_bytes().replace(b'\n', b'\r\n')
            checks = check_disk_ro(self.make_root(d, bad))
            self.assertFalse(checks['disk_ro_rule_has_no_cr'])


class EditorTests(unittest.TestCase):
    def test_adds_missing_parents_and_keeps_existing_entries_byte_identical(self):
        base = cpio([('init', b'#!/bin/sh\n', 0o100755), ('usr/bin/blockdev', b'ELF', 0o100755)])
        old = initramfs_edit.entries(base)[0]
        new = initramfs_edit.add_or_replace(base, RULE_PATH, b'rule one\n')
        parsed, _ = initramfs_edit.entries(new)
        names = [e.name for e in parsed]
        for parent in ('etc/', 'etc/udev/', 'etc/udev/rules.d/'):
            self.assertIn(parent, names)
        self.assertEqual(names[-1], 'TRAILER!!!')
        self.assertEqual(initramfs_edit.read_file(new, RULE_PATH), b'rule one\n')
        kept = {e.name: e.raw for e in old if e.name not in ('TRAILER!!!',)}
        for entry in parsed:
            if entry.name in kept:
                self.assertEqual(entry.raw, kept[entry.name])
        self.assertEqual(names.count(RULE_PATH), 1)

    def test_replace_is_in_place_and_keeps_one_entry(self):
        base = cpio([('init', b'x', 0o100755)])
        once = initramfs_edit.add_or_replace(base, RULE_PATH, b'old\n')
        twice = initramfs_edit.add_or_replace(once, RULE_PATH, b'new\n')
        parsed, _ = initramfs_edit.entries(twice)
        names = [e.name for e in parsed]
        self.assertEqual(names.count(RULE_PATH), 1)
        self.assertEqual(initramfs_edit.read_file(twice, RULE_PATH), b'new\n')
        self.assertEqual([e.name for e in initramfs_edit.entries(once)[0]],
                         [e.name for e in parsed])

    def test_bytes_after_the_trailer_are_preserved(self):
        base = cpio([('init', b'x', 0o100755)]) + b'PAD!'
        new = initramfs_edit.add_or_replace(base, RULE_PATH, b'r\n')
        self.assertTrue(new.endswith(b'PAD!'))
        self.assertEqual(initramfs_edit.read_file(new, RULE_PATH), b'r\n')

    def test_existing_parent_directories_are_not_duplicated(self):
        base = cpio([('etc/udev/rules.d/', b'', 0o040755), ('init', b'x', 0o100755)])
        new = initramfs_edit.add_or_replace(base, RULE_PATH, b'r\n')
        names = [e.name for e in initramfs_edit.entries(new)[0]]
        self.assertEqual(names.count('etc/udev/rules.d/'), 1)

    def test_not_a_newc_archive_is_rejected(self):
        with self.assertRaises(ValueError):
            initramfs_edit.add_or_replace(b'not cpio', RULE_PATH, b'r\n')

    def test_replacing_a_hard_linked_entry_is_rejected(self):
        base = cpio_entry('one', b'x', nlink=2, ino=1) + cpio_entry('two', b'x', nlink=2, ino=1) + \
            cpio_entry('TRAILER!!!', b'', mode=0, ino=999)
        with self.assertRaises(ValueError):
            initramfs_edit.add_or_replace(base, 'one', b'y')


class BuildWiringTests(unittest.TestCase):
    def test_early_hook_is_installed_before_udev_and_validated(self):
        t = BUILD_LIVE.read_text()
        self.assertIn('builder/initcpio/install/kestrel_disk_ro', t)
        self.assertIn('HOOKS=(base kestrel_disk_ro udev', t)
        self.assertIn('--require-disk-ro', t)
        self.assertIn('nvme)', t)                       # the module is packed, so the rule sees the disk in the initramfs
        hook = HOOK.read_text()
        self.assertIn(RULE_PATH, hook)
        self.assertIn('add_binary blockdev', hook)
        self.assertNotIn('curl', hook)
        self.assertNotIn('wget', hook)

    def test_public_uki_build_injects_the_rule_and_fails_closed(self):
        t = BUILD_PUBLIC.read_text()
        self.assertIn('from initramfs_edit import add_or_replace', t)
        self.assertIn('DISK_RO_NAME', t)
        self.assertIn('add_or_replace(new_main, DISK_RO_NAME, rule)', t)
        self.assertIn("assert DISK_RO_NAME in names", t)
        self.assertIn("assert 'usr/bin/blockdev' in names", t)
        self.assertIn('read_file(lzma.decompress(new_xz), DISK_RO_NAME) == rule', t)

    def test_public_uki_report_states_the_initramfs_rule_is_inert(self):
        t = BUILD_PUBLIC.read_text()
        self.assertIn('disk_ro_rule_inert_in_initramfs', t)
        self.assertIn('no nvme.ko', t)
        self.assertIn('fz-internal-disk-ro.service', t)
        self.assertNotIn("assert nvme_module", t)

    def test_build_root_installs_and_enables_the_pre_udev_service(self):
        t = BUILD_ROOT.read_text()
        self.assertIn('etc/systemd/system/fz-internal-disk-ro.service', t)
        self.assertIn('usr/local/sbin/fz-internal-disk-ro', t)
        self.assertIn('usr/local/sbin/fz-internal-disk-ro|', t)     # mode 755
        self.assertIn('sysinit.target.wants/fz-internal-disk-ro.service', t)

    def test_validator_has_the_gate(self):
        t = VALIDATE.read_text()
        self.assertIn('from initramfs_disk_ro_gate import check_disk_ro', t)
        self.assertIn("'--require-disk-ro'", t)
        self.assertIn('checks.update(check_disk_ro(dest))', t)

    def test_make_usb_image_requires_the_protection_before_touching_out(self):
        t = MAKE_USB.read_text()
        self.assertIn('command -v unsquashfs', t)
        self.assertIn('unsquashfs not found', t)
        self.assertIn('unsquashfs -l "$SFS"', t)
        for f in PROTECTION:
            self.assertIn(f, t)
        self.assertLess(t.index('unsquashfs -l "$SFS"'), t.index('rm -f "$OUT"'))

    def test_service_runs_before_udev_and_only_touches_nvme(self):
        u = UNIT.read_text()
        self.assertIn('DefaultDependencies=no', u)
        self.assertIn('Before=systemd-udevd.service', u)
        self.assertIn('ExecStart=/usr/local/sbin/fz-internal-disk-ro', u)
        self.assertIn('TimeoutStartSec=20', u)
        self.assertIn('TimeoutStopSec=5', u)
        self.assertIn('StandardError=journal+console', u)  # a failed flag is visible during boot
        self.assertIn('could not be set read-only" >&2', SCRIPT.read_text(encoding='utf-8'))
        self.assertIn('WantedBy=sysinit.target', u)
        s = SCRIPT.read_bytes()
        self.assertTrue(s.startswith(b'#!/bin/sh'))
        self.assertNotIn(b'\r', s)
        s = s.decode('utf-8')
        self.assertIn('modprobe nvme', s)
        self.assertIn('"$DEV"/nvme[0-9]*n[0-9]*', s)
        self.assertIn('FZ_DEV_DIR:-/dev', s)
        self.assertIn('FZ_PCI_DEVICES:-/sys/bus/pci/devices', s)
        self.assertIn('blockdev --setro', s)
        self.assertNotIn('sd[a-z]', s)
        for forbidden in ('mount ', 'umount ', 'mkfs', 'wipefs', 'dd '):
            self.assertNotIn(forbidden, s.replace('never fails', ''))
        self.assertTrue(s.rstrip().endswith('exit "$rc"'))

    @unittest.skipUnless(shutil.which('sh'), 'sh not installed')
    def test_script_syntax(self):
        self.assertEqual(subprocess.run(['sh', '-n', str(SCRIPT)]).returncode, 0)


@unittest.skipIf(sys.platform == 'win32', 'runs bash with a fake unsquashfs on PATH')
class MakeUsbImageTests(unittest.TestCase):
    """A root without the protection is refused before anything is written to OUT."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        self.bin = d / 'bin'
        self.bin.mkdir()
        self.listing = d / 'listing'
        self.out = d / 'out.img'
        self.out.write_bytes(b'untouched')
        self.bash = shutil.which('bash')
        if not self.bash:
            self.skipTest('bash not installed')
        for tool in ('grep', 'sed'):
            real = shutil.which(tool)
            if not real:
                self.skipTest('needs %s' % tool)
            (self.bin / tool).symlink_to(real)
        # stop after the check even on a builder that has the ARM64 GRUB package
        grub = self.bin / 'grub-mkstandalone'
        grub.write_text('#!/bin/sh\necho "fake grub-mkstandalone" >&2\nexit 1\n')
        grub.chmod(0o755)
        self.env = dict(os.environ, PATH=self.bin.as_posix() + os.pathsep + os.environ.get('PATH', ''),
                        FAKE_SFS_LIST=str(self.listing))

    def fake_unsquashfs(self, body='cat "$FAKE_SFS_LIST"'):
        path = self.bin / 'unsquashfs'
        path.write_text('#!%s\n%s\n' % (self.bash, body))
        path.chmod(0o755)

    def run_make(self, entries=PROTECTION, unsquashfs=True, body='cat "$FAKE_SFS_LIST"', env=None):
        self.listing.write_text(''.join('squashfs-root/%s\n' % e for e in entries))
        if unsquashfs:
            self.fake_unsquashfs(body)
        return subprocess.run(
            [self.bash, str(MAKE_USB), str(self.out), 'root.sfs', 'froodzos', 'grub.cfg', 'uki.efi'],
            env=env or self.env, capture_output=True, text=True, timeout=60)

    def assert_refused(self, p, missing):
        output = p.stdout + p.stderr
        self.assertEqual(p.returncode, 2, output)
        self.assertIn('internal-disk read-only', output)
        for name in missing:
            self.assertIn(name, output)
        self.assertEqual(self.out.read_bytes(), b'untouched')

    def test_each_missing_entry_is_named(self):
        for gone in PROTECTION:
            with self.subTest(gone=gone):
                self.assert_refused(self.run_make([f for f in PROTECTION if f != gone]), [gone])

    def test_all_missing_entries_are_named_at_once(self):
        self.assert_refused(self.run_make([]), PROTECTION)

    def test_missing_unsquashfs_fails_instead_of_skipping(self):
        p = self.run_make(unsquashfs=False, env=dict(self.env, PATH=self.bin.as_posix()))
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn('unsquashfs not found', p.stdout + p.stderr)
        self.assertEqual(self.out.read_bytes(), b'untouched')

    def test_an_unlistable_sfs_is_refused(self):
        p = self.run_make(body='echo "not a squashfs" >&2; exit 1')
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn('cannot list', p.stdout + p.stderr)
        self.assertEqual(self.out.read_bytes(), b'untouched')

    def test_a_complete_root_passes_the_check(self):
        p = self.run_make(PROTECTION + ('usr/bin/unrelated',))
        self.assertNotIn('internal-disk read-only', p.stdout + p.stderr)
        self.assertEqual(self.out.read_bytes(), b'untouched')

    @unittest.skipUnless(shutil.which('bash'), 'bash not installed')
    def test_shell_syntax(self):
        self.assertEqual(subprocess.run([self.bash, '-n', str(MAKE_USB)]).returncode, 0)


@unittest.skipIf(sys.platform == 'win32', 'replays POSIX paths through bash (Windows bash is WSL or MSYS)')
class HooksReplayTests(unittest.TestCase):
    def test_script_heredoc_and_sed_commands_build_the_expected_hooks_line(self):
        if not shutil.which('bash') or not shutil.which('sed'):
            self.skipTest('needs bash and sed')
        t = BUILD_LIVE.read_text()
        heredoc = re.search(r"cat > \"\$OUT/live-mkinitcpio\.conf\" <<'EOF'\n(.*?)\nEOF\n", t, re.S)
        self.assertIsNotNone(heredoc, 'live-mkinitcpio heredoc not found')
        seds = re.findall(r'^sed -i .*"\$OUT/live-mkinitcpio\.conf"$', t, re.M)
        self.assertTrue(seds, 'no HOOKS sed commands found')
        with tempfile.TemporaryDirectory() as d:
            script = ['set -e', 'OUT=%s' % shlex.quote(d),
                      "cat > \"$OUT/live-mkinitcpio.conf\" <<'EOF'", heredoc.group(1), 'EOF']
            script.extend(seds)
            script.append('grep "^HOOKS=" "$OUT/live-mkinitcpio.conf"')
            p = subprocess.run(['bash', '-c', '\n'.join(script)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(p.stdout.strip().splitlines()[-1], HOOKS_EXPECTED)


@unittest.skipUnless(sys.platform.startswith('linux') and shutil.which('sh'), 'needs a Linux sh')
class ScriptBehaviourTests(unittest.TestCase):
    """Run the real script against a fake sysfs and /dev; blockdev, modprobe and sleep are stubs."""

    def run_script(self, d, controller='0x010802', nodes=(), late=None, blockdev_status=0,
                   late_after=1, controller_newline=True, broken_class=False):
        d = Path(d)
        for name, value in (('0000:00:00.0', '0x060400'), ('0001:01:00.0', controller)):
            if value:
                (d / 'pci' / name).mkdir(parents=True)
                class_file = d / 'pci' / name / 'class'
                if broken_class and name == '0000:00:00.0':
                    class_file.mkdir()
                else:
                    class_file.write_text(value + ('\n' if controller_newline else ''))
        (d / 'pci').mkdir(exist_ok=True)
        (d / 'dev').mkdir()
        (d / 'bin').mkdir()
        for node in tuple(nodes) + ('sda', 'sda1'):
            (d / 'dev' / node).write_text('')
        sleep = ('echo sleep >> "%s/calls"; n=$(cat "%s/sleeps" 2>/dev/null || echo 0); '
                 'n=$((n + 1)); echo "$n" > "%s/sleeps"' % (d, d, d))
        if late:
            sleep += '; if [ "$n" -ge %d ]; then : > "%s/dev/%s"; fi' % (late_after, d, late)
        stubs = {
            'modprobe': 'echo modprobe "$@" >> "%s/calls"' % d,
            'blockdev': 'echo blockdev "$@" >> "%s/calls"; exit %d' % (d, blockdev_status),
            'sleep': sleep,
        }
        for name, body in stubs.items():
            (d / 'bin' / name).write_text('#!/bin/sh\n%s\n' % body)
            (d / 'bin' / name).chmod(0o755)
        env = {'FZ_PATH': '%s/bin:/usr/bin:/bin' % d, 'FZ_PCI_DEVICES': '%s/pci' % d,
               'FZ_DEV_DIR': '%s/dev' % d, 'FZ_INTERNAL_DISK_RO_WAIT': '2'}
        p = subprocess.run(['sh', str(SCRIPT)], env=env, capture_output=True, text=True, timeout=60)
        calls = (d / 'calls').read_text().splitlines() if (d / 'calls').exists() else []
        flagged = [c.rsplit('/', 1)[1] for c in calls if c.startswith('blockdev --setro ')]
        return p, calls, flagged

    def test_without_an_nvme_controller_it_leaves_at_once(self):
        with tempfile.TemporaryDirectory() as d:
            p, calls, flagged = self.run_script(d, controller=None)
            self.assertEqual((p.returncode, calls), (0, []), p.stdout + p.stderr)

    def test_an_nvme_node_is_flagged_even_without_a_listed_controller(self):
        with tempfile.TemporaryDirectory() as d:
            p, _, flagged = self.run_script(d, controller=None, nodes=('nvme0n1', 'nvme0n1p1'))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(flagged, ['nvme0n1', 'nvme0n1p1'])

    def test_a_class_file_that_cannot_be_read_does_not_abort(self):
        with tempfile.TemporaryDirectory() as d:
            p, _, flagged = self.run_script(d, nodes=('nvme0n1',), broken_class=True)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(flagged, ['nvme0n1'])

    def test_a_class_value_without_a_trailing_newline_is_seen(self):
        with tempfile.TemporaryDirectory() as d:
            p, _, flagged = self.run_script(d, controller_newline=False, nodes=('nvme0n1',))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(flagged, ['nvme0n1'])

    def test_flags_the_disk_and_partitions_and_never_the_usb_stick(self):
        with tempfile.TemporaryDirectory() as d:
            p, calls, flagged = self.run_script(d, nodes=('nvme0', 'nvme0n1', 'nvme0n1p1'))
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(flagged, ['nvme0n1', 'nvme0n1p1'])
            self.assertEqual(calls.count('sleep'), 2)     # three equal samples, then stop

    def test_a_partition_that_appears_just_after_the_disk_is_flagged_too(self):
        with tempfile.TemporaryDirectory() as d:
            p, _, flagged = self.run_script(d, nodes=('nvme0n1',), late='nvme0n1p1')
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(flagged, ['nvme0n1', 'nvme0n1p1'])

    def test_a_partition_after_two_unchanged_samples_is_still_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            p, _, flagged = self.run_script(d, nodes=('nvme0n1',), late='nvme0n1p1', late_after=2)
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertEqual(flagged, ['nvme0n1', 'nvme0n1p1'])

    def test_controller_without_a_disk_does_not_fail_the_boot(self):
        with tempfile.TemporaryDirectory() as d:
            p, calls, flagged = self.run_script(d)
            self.assertEqual((p.returncode, flagged), (0, []), p.stdout + p.stderr)
            self.assertEqual(calls.count('sleep'), 10)    # WAIT=2 seconds in steps of 0.2

    def test_a_refused_flag_fails_the_unit(self):
        with tempfile.TemporaryDirectory() as d:
            p, _, _ = self.run_script(d, nodes=('nvme0n1',), blockdev_status=1)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)


if __name__ == '__main__':
    unittest.main()
