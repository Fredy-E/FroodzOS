#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-gpu-test: fake sysfs and FDT decision logic, no hardware and no root."""
import importlib.machinery
import importlib.util
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LOADER = importlib.machinery.SourceFileLoader('fzgputest', str(ROOT / 'builder/public-image/test-tools/fz-gpu-test'))
SPEC = importlib.util.spec_from_loader('fzgputest', LOADER)
fz = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(fz)


def fdt_prop(name, value, strings):
    if name not in strings:
        strings[name] = sum(len(item.encode()) + 1 for item in strings)
    return (struct.pack('>III', 3, len(value), strings[name]) + value +
            b'\0' * ((4 - len(value) % 4) % 4))


def fdt_node(name, props, children, strings):
    out = [struct.pack('>I', 1), name.encode() + b'\0' + b'\0' * ((4 - (len(name) + 1) % 4) % 4)]
    for prop, value in props:
        out.append(fdt_prop(prop, value, strings))
    for child_name, child_props, child_children in children:
        out.append(fdt_node(child_name, child_props, child_children, strings))
    out.append(struct.pack('>I', 2))
    return b''.join(out)


def make_fdt(statuses):
    strings = {}
    children = [(os.path.basename(path), [('status', (value + '\0').encode())], [])
                for path, value in statuses.items()]
    body = fdt_node('', [], [('soc@0', [], children)], strings) + struct.pack('>I', 9)
    string_blob = b''.join(name.encode() + b'\0' for name in strings)
    total = 56 + len(body) + len(string_blob)
    header = struct.pack('>10I', 0xd00dfeed, total, 56, 56 + len(body), 40, 17, 16, 0,
                         len(string_blob), len(body))
    return header + b'\0' * 16 + body + string_blob


GOOD_GPU = {fz.GEM_NOC: 'okay', fz.GPU: 'okay', fz.GMU: 'okay', fz.TSENS2: 'okay', fz.MDSS: 'disabled'}
GOOD_GEM = {fz.GEM_NOC: 'okay', fz.GPU: 'disabled', fz.GMU: 'disabled', fz.TSENS2: 'disabled', fz.MDSS: 'disabled'}


def zones(*types, temp=45000):
    return [{'name': 'thermal_zone%d' % index, 'type': name, 'temp': temp}
            for index, name in enumerate(types)]


class Zones(unittest.TestCase):
    def test_reads_every_zone_in_numeric_order(self):
        with tempfile.TemporaryDirectory() as directory:
            for index, (zone_type, temp) in enumerate((('cpu0-0-top-thermal', 44000),
                                                       ('gpuss-0-thermal', 47000),
                                                       ('gpuss-1-thermal', 46000))):
                root = os.path.join(directory, 'thermal_zone%d' % index)
                os.makedirs(root)
                Path(root, 'type').write_text(zone_type)
                Path(root, 'temp').write_text('%d\n' % temp)
            result = fz.read_zones(directory)
            self.assertEqual([zone['type'] for zone in result],
                             ['cpu0-0-top-thermal', 'gpuss-0-thermal', 'gpuss-1-thermal'])
            self.assertEqual([zone['temp'] for zone in result], [44000, 47000, 46000])

    def test_unreadable_temperature_is_none(self):
        with tempfile.TemporaryDirectory() as directory:
            os.makedirs(os.path.join(directory, 'thermal_zone0'))
            Path(directory, 'thermal_zone0', 'type').write_text('gpuss-0-thermal')
            self.assertIsNone(fz.read_zones(directory)[0]['temp'])

    def test_over_temp_uses_the_strict_limit(self):
        self.assertEqual(fz.over_temp(zones('gpuss-0-thermal', temp=80000)), [])
        self.assertEqual(len(fz.over_temp(zones('gpuss-0-thermal', temp=80001))), 1)

    def test_gpuss_presence(self):
        present = zones(*fz.GPUSS_TYPES)
        self.assertEqual(fz.existing_gpuss(present), list(fz.GPUSS_TYPES))
        self.assertEqual(fz.existing_gpuss(zones('gpuss-0-thermal')), ['gpuss-0-thermal'])

    def test_plausible_temperature_rejects_none_and_extremes(self):
        self.assertTrue(fz.plausible_temp(45000))
        self.assertFalse(fz.plausible_temp(None))
        self.assertFalse(fz.plausible_temp(-274000))
        self.assertFalse(fz.plausible_temp(999999))

    def test_gpuss_problems_flags_missing_and_unreadable_zones(self):
        self.assertEqual(fz.gpuss_problems(zones(*fz.GPUSS_TYPES)), [])
        unreadable = zones(*fz.GPUSS_TYPES, temp=None)
        self.assertEqual(len(fz.gpuss_problems(unreadable)), len(fz.GPUSS_TYPES))
        partial = zones('gpuss-0-thermal', 'gpuss-1-thermal', 'gpuss-2-thermal')
        self.assertEqual(len(fz.gpuss_problems(partial)), 1)

    def test_lost_zones_detects_a_reading_that_disappears(self):
        expected = {zone['name']: zone['type'] for zone in zones('gpuss-0-thermal', 'cpu0-0-top-thermal')}
        current = zones('gpuss-0-thermal', 'cpu0-0-top-thermal')
        self.assertEqual(fz.lost_zones(expected, current), [])
        current[1]['temp'] = None
        self.assertEqual(len(fz.lost_zones(expected, current)), 1)


class Decisions(unittest.TestCase):
    def test_gem_pass(self):
        verdict, detail = fz.decide('gem', zones('cpu0-0-top-thermal'), [], [], False, False, True)
        self.assertEqual(verdict, fz.PASS)
        self.assertIn('stayed up', detail)

    def test_gem_fails_without_zones(self):
        self.assertEqual(fz.decide('gem', [], [], [], False, False, True)[0], fz.FAIL)

    def test_gem_fails_on_over_temperature(self):
        self.assertEqual(fz.decide('gem', zones('gpuss-0-thermal', temp=81000), [], [], False, False, True)[0],
                         fz.FAIL)

    def test_gem_fails_on_a_fatal_line(self):
        self.assertEqual(fz.decide('gem', zones('cpu0-0-top-thermal'),
                                   ['gpucc-x1p42100: probe failed'], [], False, False, True)[0], fz.FAIL)

    def test_gem_fails_when_no_temperature_is_readable(self):
        self.assertEqual(fz.decide('gem', zones('cpu0-0-top-thermal', temp=None),
                                   [], [], False, False, True)[0], fz.FAIL)

    def test_gpu_fails_when_a_gpuss_zone_is_unreadable(self):
        unreadable = zones(*fz.GPUSS_TYPES, temp=None)
        self.assertEqual(fz.decide('gpu', unreadable, [], ['renderD128'], True, True, True)[0], fz.FAIL)

    def test_gpu_pass(self):
        verdict, detail = fz.decide('gpu', zones(*fz.GPUSS_TYPES), [], ['renderD128'], True, True, True)
        self.assertEqual(verdict, fz.PASS)
        self.assertIn('render node', detail)

    def test_gpu_fails_without_render_node(self):
        self.assertEqual(fz.decide('gpu', zones(*fz.GPUSS_TYPES), [], [], True, True, True)[0], fz.FAIL)

    def test_gpu_fails_without_msm(self):
        self.assertEqual(fz.decide('gpu', zones(*fz.GPUSS_TYPES), [], ['renderD128'], False, True, True)[0],
                         fz.FAIL)

    def test_gpu_fails_without_gpu_zones(self):
        self.assertEqual(fz.decide('gpu', zones('cpu0-0-top-thermal'), [], ['renderD128'], True, True, True)[0],
                         fz.FAIL)

    def test_gpu_fails_on_a_fatal_line(self):
        self.assertEqual(fz.decide('gpu', zones(*fz.GPUSS_TYPES), ['Kernel panic'], ['renderD128'],
                                   True, True, True)[0], fz.FAIL)

    def test_gpu_fails_without_the_gmu_marker(self):
        self.assertEqual(fz.decide('gpu', zones(*fz.GPUSS_TYPES), [], ['renderD128'], True, False, True)[0],
                         fz.FAIL)

    def test_gpu_fails_if_sampling_did_not_finish(self):
        self.assertEqual(fz.decide('gpu', zones(*fz.GPUSS_TYPES), [], ['renderD128'], True, True, False)[0],
                         fz.FAIL)


class TextChecks(unittest.TestCase):
    def test_fatal_patterns(self):
        self.assertEqual(len(fz.fatal_lines(['Kernel panic - not syncing'])), 1)
        self.assertEqual(len(fz.fatal_lines(['arm-smmu 3da0000.iommu: Unhandled context fault'])), 1)
        self.assertEqual(len(fz.fatal_lines(['msm 3d00000.gpu: failed to load firmware'])), 1)
        self.assertEqual(len(fz.fatal_lines(['gpucc-x1p42100: probe failed'])), 1)
        self.assertEqual(len(fz.fatal_lines(['gem_noc: error -5'])), 1)
        self.assertEqual(fz.fatal_lines(['Loaded GMU firmware v4.6.4']), [])
        self.assertEqual(fz.fatal_lines(['adreno 3d00000.gpu: probe finished']), [])

    def test_fatal_patterns_ignore_unrelated_devices(self):
        self.assertEqual(fz.fatal_lines(['nvme0n1: I/O stall detected']), [])
        self.assertEqual(fz.fatal_lines(['wlan0: firmware load failed']), [])
        self.assertEqual(fz.fatal_lines(['usb 1-1: device error -71']), [])

    def test_gmu_marker(self):
        self.assertTrue(fz.gmu_firmware_loaded(['Loaded GMU firmware v4.6.4']))
        self.assertFalse(fz.gmu_firmware_loaded(['gmu: waiting']))

    def test_new_dmesg_uses_the_baseline(self):
        self.assertEqual(fz.new_dmesg('a\nb\n', 'a\nb\nc\nd\n'), ['c', 'd'])

    def test_new_dmesg_falls_back_when_the_ring_changed(self):
        self.assertEqual(fz.new_dmesg('a\nb\n', 'c\nd\n'), ['c', 'd'])

    def test_cmdline_for_each_entry(self):
        gpu = ['modprobe.blacklist=msm', 'msm.separate_gpu_kms=1']
        self.assertEqual(fz.check_cmdline('gpu', gpu), [])
        self.assertTrue(fz.check_cmdline('gem', gpu))
        self.assertEqual(fz.check_cmdline('gem', ['console=tty0']), [])
        self.assertTrue(fz.check_cmdline('gpu', ['console=tty0']))

    def test_board_check(self):
        good = {'product': '83N3', 'vendor': 'LENOVO', 'compatible': 'lenovo,ideapad-slim3 qcom,x1p42100'}
        self.assertEqual(fz.check_board(good), [])
        bad = {'product': 'Other', 'vendor': 'Dell', 'compatible': 'x86'}
        self.assertEqual(len(fz.check_board(bad)), 3)


class Mounts(unittest.TestCase):
    def test_read_only_mount_is_accepted(self):
        line = '36 25 0:32 / /run/fz-gpu-win.abc ro,nosuid,nodev,noexec - ntfs3 /dev/nvme0n1p3 rw'
        self.assertTrue(fz.mount_is_read_only(line, '/run/fz-gpu-win.abc'))

    def test_writable_or_missing_mount_is_rejected(self):
        line = '36 25 0:32 / /run/fz-gpu-win.abc rw,nosuid,nodev - ntfs3 /dev/nvme0n1p3 rw'
        self.assertFalse(fz.mount_is_read_only(line, '/run/fz-gpu-win.abc'))
        self.assertFalse(fz.mount_is_read_only(line, '/run/other'))

    def test_escaped_mount_point_is_decoded(self):
        line = '36 25 0:32 / /run/fz\\040gpu ro - ntfs3 /dev/nvme0n1p3 rw'
        self.assertTrue(fz.mount_is_read_only(line, '/run/fz gpu'))


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class FakeProcess:
    def __init__(self, clock, finish_at, code=0):
        self.clock = clock
        self.finish_at = finish_at
        self.code = code
        self.killed = False

    def poll(self):
        return self.code if self.clock.now >= self.finish_at else None

    @property
    def returncode(self):
        return self.code if self.clock.now >= self.finish_at else None

    def kill(self):
        self.killed = True


class ProcessWaits(unittest.TestCase):
    def test_temperatures_are_sampled_while_the_command_runs(self):
        clock = FakeClock()
        ticks = []
        process = FakeProcess(clock, finish_at=2.0)
        code = fz.wait_process(process, 5, on_tick=lambda: ticks.append(clock.now),
                               clock=clock, sleep=clock.sleep)
        self.assertEqual(code, 0)
        self.assertGreaterEqual(len(ticks), 1)
        self.assertFalse(process.killed)

    def test_a_deadline_kills_the_child_and_returns(self):
        clock = FakeClock()
        process = FakeProcess(clock, finish_at=100.0)
        self.assertIsNone(fz.wait_process(process, 2, clock=clock, sleep=clock.sleep))
        self.assertTrue(process.killed)

    def test_load_refuses_a_preloaded_msm_without_touching_modules(self):
        log = []
        with mock.patch.object(fz, 'msm_loaded', return_value=True), \
                mock.patch.object(fz, 'run_bounded') as run_bounded:
            self.assertEqual(fz.load_msm(log), 1)
        run_bounded.assert_not_called()
        self.assertIn('reboot', ' '.join(log))


class Safety(unittest.TestCase):
    def test_mount_path_has_no_ntfs_3g_fallback(self):
        text = (ROOT / 'builder/public-image/test-tools/fz-gpu-test').read_text()
        self.assertNotIn('ntfs-3g', text)
        self.assertIn("'blockdev', '--setro'", text)
        self.assertIn("'/proc/self/mountinfo'", text)

    def test_nothing_in_the_tool_can_delete_a_directory_tree(self):
        # A failed unmount leaves the mount point being the Windows partition.
        text = (ROOT / 'builder/public-image/test-tools/fz-gpu-test').read_text()
        self.assertNotIn('rmtree', text)
        self.assertNotIn('import shutil', text)

    def test_mount_point_cleanup_keeps_anything_that_is_not_empty(self):
        with tempfile.TemporaryDirectory() as parent:
            busy = Path(parent) / 'still-mounted'
            busy.mkdir()
            (busy / 'windows-file').write_text('x')
            fz.remove_empty_dir(busy)
            self.assertEqual((busy / 'windows-file').read_text(), 'x')
            empty = Path(parent) / 'empty'
            empty.mkdir()
            fz.remove_empty_dir(empty)
            self.assertFalse(empty.exists())

    def test_abort_report_is_written_before_the_module_is_unloaded(self):
        text = (ROOT / 'builder/public-image/test-tools/fz-gpu-test').read_text()
        block = text[text.index('def finish_abort'):text.index('def main')]
        self.assertLess(block.index('write_report'), block.index('unload_msm'))


class Fdt(unittest.TestCase):
    def test_statuses_are_read_from_the_live_tree(self):
        blob = make_fdt(GOOD_GPU)
        self.assertEqual(fz.fdt_statuses(blob), GOOD_GPU)
        self.assertEqual(fz.check_fdt('gpu', fz.fdt_statuses(blob)), [])

    def test_gem_rejects_an_enabled_gpu(self):
        statuses = fz.fdt_statuses(make_fdt(GOOD_GPU))
        self.assertTrue(fz.check_fdt('gem', statuses))

    def test_gpu_rejects_a_disabled_gpu(self):
        statuses = fz.fdt_statuses(make_fdt(GOOD_GEM))
        self.assertTrue(fz.check_fdt('gpu', statuses))

    def test_gem_accepts_the_gem_tree(self):
        self.assertEqual(fz.check_fdt('gem', fz.fdt_statuses(make_fdt(GOOD_GEM))), [])

    def test_bad_magic_is_rejected(self):
        with self.assertRaises(ValueError):
            fz.fdt_statuses(b'\0' * 64)


class Runs(unittest.TestCase):
    BOARD = {'product': '83N3', 'vendor': 'LENOVO', 'compatible': 'qcom,x1p42100', 'model': 'm', 'kernel': 'k'}
    TOKENS = ['modprobe.blacklist=msm', 'msm.separate_gpu_kms=1']

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for target in (mock.patch.object(fz.os, 'geteuid', lambda: 0, create=True),
                       mock.patch.object(fz, 'board_info', lambda: dict(self.BOARD)),
                       mock.patch.object(fz, 'cmdline_tokens', lambda text=None: list(self.TOKENS)),
                       mock.patch.object(fz, 'boot_id', lambda: 'abc'),
                       mock.patch.object(fz, 'msm_loaded', lambda: False),
                       mock.patch.object(fz, 'read_zones', lambda: zones(*fz.GPUSS_TYPES)),
                       mock.patch('builtins.print')):
            target.start()
            self.addCleanup(target.stop)

    def report(self):
        files = sorted(self.dir.glob('gpu-test-*.txt'))
        self.assertEqual(len(files), 1)
        return files[0].read_text(encoding='utf-8').splitlines()

    def test_gpu_is_refused_without_a_readable_device_tree(self):
        with mock.patch.object(fz, 'read_bytes', lambda path, default=b'': b''), \
                mock.patch.object(fz, 'find_windows_firmware') as firmware:
            self.assertEqual(fz.main(['gpu', '--report-dir', str(self.dir)]), 1)
        firmware.assert_not_called()
        self.assertIn('cannot prove the gpu entry', '\n'.join(self.report()))
        self.assertEqual(self.report()[-1], 'RESULT: FAIL')

    def test_ctrl_c_still_ends_the_report_with_a_result(self):
        with mock.patch.object(fz, 'read_bytes', lambda path, default=b'': make_fdt(GOOD_GPU)), \
                mock.patch.object(fz, 'find_windows_firmware', side_effect=KeyboardInterrupt):
            self.assertEqual(fz.main(['gpu', '--report-dir', str(self.dir)]), 1)
        lines = self.report()
        self.assertIn('ABORT: interrupted by KeyboardInterrupt: ', lines)
        self.assertEqual(lines[-1], 'RESULT: FAIL')

    def test_ctrl_c_while_a_refusal_is_synced_keeps_the_result(self):
        written = []

        def sync_once():
            written.append(True)
            if len(written) == 1:
                raise KeyboardInterrupt

        with mock.patch.object(fz, 'read_bytes', lambda path, default=b'': make_fdt(GOOD_GPU)), \
                mock.patch.object(fz, 'find_windows_firmware', return_value=(None, None)), \
                mock.patch.object(fz, 'sync_filesystems', sync_once):
            self.assertEqual(fz.main(['gpu', '--report-dir', str(self.dir)]), 1)
        lines = self.report()
        self.assertEqual(lines[-1], 'RESULT: FAIL')
        self.assertEqual(len(written), 2)

    def test_abort_report_ends_with_the_result_after_unloading(self):
        def unload(log):
            log.append('modprobe -r msm: exit 0')
            return True
        with mock.patch.object(fz, 'msm_loaded', lambda: True), mock.patch.object(fz, 'unload_msm', unload):
            fz.finish_abort(self.dir, ['start'], '20260101T000000Z', 'hot', 'gpu')
        lines = self.report()
        self.assertEqual(lines[-2:], ['modprobe -r msm: exit 0', 'RESULT: FAIL'])
        self.assertEqual(lines.count('RESULT: FAIL'), 1)

    def run_search(self, still_mounted):
        point = self.dir / 'win'
        store = point / 'Windows/System32/DriverStore/FileRepository'
        store.mkdir(parents=True)
        source = store / fz.FIRMWARE
        source.write_bytes(b'zap')

        def sh(command, timeout=60):
            if command[0] == 'lsblk':
                return 0, '/dev/nvme0n1p3 ntfs\n'
            return 0, '1.0 %s\n' % source

        def run_bounded(command, deadline, on_tick=None):
            return (32, 'target is busy') if command[0] == 'umount' else (0, '')

        log = []
        with mock.patch.object(fz, 'sh', sh), mock.patch.object(fz, 'run_bounded', run_bounded), \
                mock.patch.object(fz.tempfile, 'mkdtemp', lambda **kwargs: str(point)), \
                mock.patch.object(fz, 'mount_is_read_only', lambda text, mount: True), \
                mock.patch.object(fz, 'is_mounted', lambda mount: still_mounted), \
                mock.patch.object(fz, 'FIRMWARE_DEST', str(self.dir / 'staged' / fz.FIRMWARE)):
            result = fz.find_windows_firmware(log)
        return result, '\n'.join(log)

    def test_a_windows_partition_that_stays_mounted_stops_the_run(self):
        result, log = self.run_search(still_mounted=True)
        self.assertEqual(result, (None, None))
        self.assertIn('still mounted read-only', log)

    def test_an_unmount_error_for_something_not_mounted_is_not_a_stop(self):
        result, log = self.run_search(still_mounted=False)
        self.assertIsNotNone(result[0])
        self.assertNotIn('still mounted', log)


class Report(unittest.TestCase):
    def test_writes_one_file_with_the_verdict(self):
        with tempfile.TemporaryDirectory() as directory:
            target = fz.write_report(Path(directory), ['line', 'RESULT: PASS'])
            self.assertTrue(target.is_file())
            self.assertIn('RESULT: PASS', target.read_text())
            leftovers = [path for path in Path(directory).iterdir() if path.name.startswith('.')]
            self.assertEqual(leftovers, [])


if __name__ == '__main__':
    unittest.main()
