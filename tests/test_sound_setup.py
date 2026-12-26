#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-sound-setup: stages the laptop's own audio firmware (dry run), refuses an incomplete set, and is wired into the root build."""
import os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVL = ROOT / 'builder/public-image/rootfs-overlay'
SCRIPT = OVL / 'usr/local/sbin/fz-sound-setup'
UNIT = OVL / 'etc/systemd/system/fz-sound-setup.service'
TIMER = OVL / 'etc/systemd/system/fz-sound-setup.timer'
SWAP = OVL / 'usr/local/bin/fz-swap-lr'
BUILD = ROOT / 'builder/public-image/build-root.sh'
NEEDED = ['qcadsp8380.mbn', 'adsp_dtbs.elf', 'adspr.jsn', 'adsps.jsn', 'adspua.jsn', 'battmgr.jsn']
POSIX = sys.platform != 'win32' and shutil.which('bash') and shutil.which('find')


class SoundSetup(unittest.TestCase):
    def run_script(self, src, *extra):
        env = dict(os.environ, FZ_SOUND_TEST='1', FZ_SOUND_LOG=str(Path(src) / 'log.txt'))
        return subprocess.run(['bash', str(SCRIPT), '--dry-run', '--force', '--source', str(src), *extra], capture_output=True, text=True, env=env)

    def test_unit_is_opt_in_by_kernel_option(self):
        t = UNIT.read_text()
        self.assertIn('ConditionKernelCommandLine=fz_sound=1', t)
        self.assertIn('ExecStart=/usr/local/sbin/fz-sound-setup', t)
        self.assertNotIn('[Install]', t)                          # started by the timer only, never part of the boot transaction
        self.assertNotIn('After=multi-user.target', t)
        tm = TIMER.read_text()
        self.assertIn('ConditionKernelCommandLine=fz_sound=1', tm)
        self.assertIn('OnBootSec=', tm)
        self.assertIn('WantedBy=timers.target', tm)

    def test_script_only_reads_windows_and_writes_to_the_live_firmware_overlay(self):
        t = SCRIPT.read_text()
        self.assertNotIn('\r', t)
        self.assertIn('mount -t ntfs3 -o ro,', t)                 # the Windows partition is only ever mounted read-only
        self.assertIn('ntfs-3g -o ro,', t)
        self.assertIn('/usr/lib/firmware/updates/', t)            # RAM overlay, never the boot stick
        self.assertNotIn('curl', t); self.assertNotIn('wget', t)  # nothing is downloaded or uploaded

    def test_build_root_installs_and_enables_it(self):
        b = BUILD.read_text()
        self.assertIn('usr/local/sbin/fz-sound-setup etc/systemd/system/fz-sound-setup.service', b)
        self.assertIn('usr/local/sbin/fz-sound-setup|', b)        # mode 755
        self.assertIn('timers.target.wants/fz-sound-setup.timer', b)
        self.assertIn('rm -f "$BASE/merged/etc/systemd/system/multi-user.target.wants/fz-sound-setup.service"', b)
        self.assertIn('usr/local/bin/fz-swap-lr', b)
        self.assertIn('usr/local/bin/fz-swap-lr|', b)             # mode 755

    def test_dry_run_stops_before_the_dsp_restart_even_when_firmware_is_staged(self):
        t = SCRIPT.read_text()
        staged = t.index('firmware already staged in')
        self.assertIn('[ "$DRY" = 1 ] && { say "dry run: nothing written"; exit 0; }', t[staged:staged + 200])

    def test_channel_report_is_read_only_and_cannot_fail_the_script(self):
        t = SCRIPT.read_text()
        i = t.index('channel report: soundwire devices')
        block = t[i - 120:t.index('say "done. Try:')]
        self.assertIn('>>"$LOG" 2>&1 || true', block)           # a diagnostic only
        self.assertIn('wpctl inspect @DEFAULT_AUDIO_SINK@', block)
        self.assertNotIn('amixer -c 0 sset', block); self.assertNotIn('amixer -c 0 cset', block)    # never changes a mixer value
        self.assertLess(t.index('sound card: $('), i)           # runs only after the card exists

    def test_waydroid_helper_is_registered_and_never_pipes_a_download_into_a_shell(self):
        w = (OVL / 'usr/local/sbin/fz-waydroid').read_text()
        self.assertNotIn(chr(13), w)
        self.assertNotIn('| sh', w); self.assertNotIn('| bash', w)
        probe = '"curl -sS -f -L -m 45 -o /dev/null"'                # the lifecycle check's HTTPS probe inside Android: discards what it gets
        self.assertEqual(w.count(probe), 1)
        code = '\n'.join(line for line in w.replace(probe, '').splitlines() if not line.lstrip().startswith('#'))
        self.assertNotIn('curl ', code)                              # no other use of curl
        self.assertIn('waydroid init -s VANILLA', w)                 # the image is fetched by waydroid itself, at the user's request
        self.assertIn('mountpoint -q "$P"', w)                       # data goes to the persistent partition, not the stick's boot files
        b = BUILD.read_text()
        self.assertIn('usr/local/sbin/fz-waydroid usr/local/sbin/fz-sound-setup etc/systemd', b)
        self.assertIn('usr/local/sbin/fz-waydroid|', b)              # mode 755
        if POSIX:
            self.assertEqual(subprocess.run(['bash', '-n', str(OVL / 'usr/local/sbin/fz-waydroid')]).returncode, 0)

    def test_swap_command_writes_and_removes_a_wireplumber_rule(self):
        t = SWAP.read_text()
        self.assertNotIn('\r', t)
        self.assertIn('audio.position = [ "FR" "FL" ]', t)
        self.assertIn('wireplumber.conf.d', t); self.assertIn('51-fz-swap-lr.conf', t)
        self.assertNotIn('sudo', t.replace('without sudo', ''))
        if POSIX:
            self.assertEqual(subprocess.run(['bash', '-n', str(SWAP)]).returncode, 0)

    def test_internal_disk_is_read_only_and_shown_without_automount(self):
        rule = OVL / 'etc/udev/rules.d/90-froodzos-internal-ro.rules'
        t = rule.read_text()
        self.assertIn('KERNEL=="nvme[0-9]*n[0-9]*"', t)          # the disk and its partitions
        code = [l for l in t.splitlines() if l.strip() and not l.lstrip().startswith('#')]
        self.assertEqual(len(code), 1)
        self.assertIn('RUN+="/usr/bin/blockdev --setro $devnode"', code[0])    # the sysfs ro attribute cannot be written (dev.5/dev.6 rule never worked)
        self.assertNotIn('ATTR{ro}', code[0])
        self.assertIn('UDISKS_AUTO', code[0]); self.assertIn('ro,nosuid,nodev,noexec', code[0])    # shown by the desktop, never mounted automatically, offered mounts are read-only
        self.assertNotIn('UDISKS_IGNORE', code[0])
        self.assertIn('etc/udev/rules.d/90-froodzos-internal-ro.rules', BUILD.read_text())

    def test_internal_disk_mount_needs_no_password_only_for_local_active_sessions(self):
        r = (OVL / 'etc/polkit-1/rules.d/90-froodzos-mount-internal.rules').read_text()
        self.assertIn('org.freedesktop.udisks2.filesystem-mount-system', r)
        self.assertIn('subject.local && subject.active', r)
        for other in ('modify-device', 'format', 'unmount-others', 'eject'):       # nothing else is opened up
            self.assertNotIn(other, r.replace('nothing here allows writing, formatting or unmounting other users', ''))
        self.assertIn('etc/polkit-1/rules.d/90-froodzos-mount-internal.rules', BUILD.read_text())

    def test_waydroid_data_is_bound_to_the_persistent_partition_at_boot(self):
        sc = (OVL / 'usr/local/sbin/fz-persist').read_text()
        self.assertIn('mount --bind "$M/waydroid" /var/lib/waydroid', sc)
        self.assertLess(sc.index('/var/lib/waydroid'), sc.rindex('exit 0'))
        self.assertIn('waydroid-container.service', (OVL / 'etc/systemd/system/fz-persist.service').read_text())
        waydroid = (OVL / 'usr/local/sbin/fz-waydroid').read_text()
        self.assertIn('W=${FZ_WAYDROID_DIR:-/var/lib/waydroid}', waydroid)
        self.assertIn('mountpoint -q "$W"', waydroid)

    def test_suspend_is_disabled_until_wifi_resume_works(self):
        sl = (OVL / 'etc/systemd/sleep.conf.d/90-froodzos-nosuspend.conf').read_text()
        for k in ('AllowSuspend=no', 'AllowHibernation=no', 'AllowHybridSleep=no'):
            self.assertIn(k, sl)
        lg = (OVL / 'etc/systemd/logind.conf.d/90-froodzos-nosuspend.conf').read_text()
        self.assertIn('HandleLidSwitch=ignore', lg)
        self.assertIn('IdleAction=ignore', lg)
        b = BUILD.read_text()
        self.assertIn('etc/systemd/sleep.conf.d/90-froodzos-nosuspend.conf', b)
        self.assertIn('etc/systemd/logind.conf.d/90-froodzos-nosuspend.conf', b)

    @unittest.skipUnless(POSIX, 'needs bash and find')
    def test_script_syntax(self):
        self.assertEqual(subprocess.run(['bash', '-n', str(SCRIPT)]).returncode, 0)

    @unittest.skipUnless(POSIX, 'needs bash and find')
    def test_dry_run_lists_every_file_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            sub = Path(d) / 'qcadsp8380.inf_arm64_deadbeef'; sub.mkdir()
            for n in NEEDED: (sub / n).write_bytes(b'x' * 10)
            r = self.run_script(d)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            for n in NEEDED: self.assertIn('stage ' + n, r.stdout)
            self.assertIn('dry run: nothing written', r.stdout)

    @unittest.skipUnless(POSIX, 'needs bash and find')
    def test_incomplete_set_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            for n in NEEDED[:-1]: (Path(d) / n).write_bytes(b'x')
            r = self.run_script(d)
            self.assertEqual(r.returncode, 1)
            self.assertIn('MISSING battmgr.jsn', r.stdout)


if __name__ == '__main__':
    unittest.main()
