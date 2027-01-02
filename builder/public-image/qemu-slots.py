#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Two system copies and signed updates (0.6) in QEMU: real boot loader, real partitions, power off between the starts.

One writable USB disk holds the image (copy A) and an empty partition FROODZ_B on the same disk.  The menu is made with --slots,
fz-update of this checkout is used, and the updates are signed with a throw-away key made for this run.  Seven starts:
  s1 A   a changed manifest is refused, then the good update goes to B
  s2 B   tried once; nobody marks it good                         -> must be B
  s3 A   the unmarked copy is not tried again; the update goes to B a second time, then rollback -> must be A
  s4 B   marked good                                              -> must be B
  s5 B   B is the default now; a signed but broken update goes to A
  s6 -   the broken copy is tried once and must not reach a login
  s7 B   the good copy starts by itself                           -> must be B
FZ_IMG (image name), FZ_TAG and FZ_VERSION select the run.  It proves nothing about the laptop or the stick's speed.
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
C = Path('/mnt/d/FroodzOS-ARM64/maverick-dev-candidate-20261110/output')
B = Path('/mnt/d/FroodzOS-build')
SECTOR = 512
B_MIB = 1800   # room for one system copy, not for two: the second update must replace the first
ROOTFS = 'froodzos/aarch64/airootfs.sfs'
KERNEL = 'EFI/Linux/froodzos-next.efi'
TOOL = HERE / 'rootfs-overlay/usr/local/sbin/fz-update'
FALLBACK_KERNELS = ('EFI/Linux/froodzos-maverick-dspN2.efi', 'EFI/Linux/froodzos-maverick-tp.efi')
WHERE = 'echo SLOT=$(grep -o "archisolabel=[A-Z0-9_]*" /proc/cmdline)_END; sudo -n fz-update status'
# the test files are copied and copy A is unmounted again: fz-update must be able to mount it for writing
SETUP = ('M=/run/archiso/bootmnt; [ -d $M/slot-test ] || { M=$(mktemp -d); sudo -n mount -o ro /dev/disk/by-label/KESTREL_A64 $M; }; '
         'cp -r $M/slot-test /tmp/st; [ $M = /run/archiso/bootmnt ] || sudo -n umount $M; '
         'sudo -n install -m755 /tmp/st/fz-update /usr/local/sbin/fz-update; '
         'sudo -n install -D -m644 /tmp/st/update.pub /etc/froodzos/update.pub; echo SETUP=$?_END')
# the update's big files are the image's own ones, shown in the update folder without copying them
GOOD = ('U=$(mktemp -d); mkdir -p $U/EFI/Linux $U/froodzos/aarch64; cp /tmp/st/good/* $U/; '
        'sudo -n mount --bind $M/EFI/Linux $U/EFI/Linux; sudo -n mount --bind $M/froodzos/aarch64 $U/froodzos/aarch64; ls $U')

HISTORY = ['apply', 'apply', 'rollback', 'mark-good', 'apply']   # what s1 to s5 must leave in Logs/update-history.jsonl on copy A


def steps(*commands):
    return ['echo ===S===', SETUP, WHERE] + list(commands) + ['sudo -n sync; echo ===SEND===']


STARTS = (
    ('s1', 'a', steps(GOOD, 'cp $U/manifest.json /tmp/m; sed -i "s/9.9.0/9.9.1/" $U/manifest.json; sudo -n fz-update apply $U --yes; '
                      'echo CHANGED=$?_END; cp /tmp/m $U/manifest.json',
                      'sudo -n fz-update apply $U --yes; echo APPLY=$?_END', 'sudo -n fz-update status')),
    ('s2', 'b', steps()),
    ('s3', 'a', steps(GOOD, 'sudo -n fz-update apply $U --yes; echo REAPPLY=$?_END', 'sudo -n fz-update rollback --yes; echo ROLLBACK=$?_END')),
    ('s4', 'b', steps('sudo -n fz-update mark-good; echo GOOD=$?_END')),
    ('s5', 'b', steps('sudo -n fz-update apply /tmp/st/broken --yes; echo BROKEN=$?_END')),
    ('s6', None, steps()),
    ('s7', 'b', steps()),
)


def slot_of(text):
    found = re.findall(r'SLOT=archisolabel=([A-Z0-9_]+)_END', text)
    return {'KESTREL_A64': 'a', 'FROODZ_B': 'b'}.get(found[-1]) if found else None


def evaluate(texts, reasons):
    """Markers from the console text of every start."""
    def code(label, name):
        found = re.findall(r'%s=(\d+)_END' % name, texts.get(label, ''))
        return found[-1] if found else None
    markers = {'%s_started_%s' % (label, slot or 'nothing'): slot_of(texts.get(label, '')) == slot for label, slot, _ in STARTS}
    markers.update({
        'changed_manifest_refused': code('s1', 'CHANGED') == '1' and 'signature verification failed' in texts.get('s1', ''),
        'good_update_applied': code('s1', 'APPLY') == '0',
        'try_used_up_by_the_menu': 'one-shot slot (fz_try): none' in texts.get('s2', ''),
        'second_update_replaced_the_first': code('s3', 'REAPPLY') == '0',
        'rollback_staged': code('s3', 'ROLLBACK') == '0',
        'marked_good': code('s4', 'GOOD') == '0' and 'slot b marked good' in texts.get('s4', ''),
        'broken_update_applied': code('s5', 'BROKEN') == '0',
        'broken_copy_reached_no_login': 's6' in reasons and reasons['s6'] != 'powered-off',
        'good_copy_still_known': 'known-good slot (fz_slot): b' in texts.get('s7', ''),
        'all_others_powered_off': all(reasons.get(label) == 'powered-off' for label, slot, _ in STARTS if slot),
    })
    return markers


def run(*argv):
    return subprocess.run([str(a) for a in argv], check=True, stdout=subprocess.PIPE).stdout


def manifest(files, version):
    return json.dumps({'version': version, 'build_id': 'slot-test', 'min_version': '0.1.0', 'files': [
        {'target': name, 'size': path.stat().st_size, 'sha256': hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()}
        for name, path in files.items()]}, indent=1)


def signed_folder(folder, files, version, key):
    folder.mkdir(parents=True)
    (folder / 'manifest.json').write_text(manifest(files, version), newline='\n')
    run('openssl', 'pkeyutl', '-sign', '-inkey', key, '-rawin', '-in', folder / 'manifest.json', '-out', folder / 'manifest.sig')


def second_copy(table):
    """(start, size) in bytes of the image's own FROODZ_B partition in an sfdisk JSON table, or None."""
    found = [p for p in json.loads(table)['partitiontable']['partitions'] if p.get('name') == 'FROODZ_B']
    if len(found) > 1:
        raise SystemExit('the image has more than one partition FROODZ_B')
    return (found[0]['start'] * SECTOR, found[0]['size'] * SECTOR) if found else None


def make_disk(image, disk, menu, work):
    """The image with an empty FROODZ_B (its own one, or one added behind it), the slots menu, the tool and two signed updates."""
    shutil.copyfile(image, disk)
    table = subprocess.run(['sfdisk', '-J', str(disk)], check=True, stdout=subprocess.PIPE, text=True).stdout
    if not second_copy(table):
        start = (image.stat().st_size + 2 ** 20 - 1) // 2 ** 20 * 2 ** 20
        os.truncate(disk, start + (B_MIB + 2) * 2 ** 20)
        run('sfdisk', '-q', '--relocate', 'gpt-bak-std', disk)
        subprocess.run(['sfdisk', '-q', '--append', str(disk)], check=True, text=True,
                       input='start=%d, size=%d, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7\n' % (start // SECTOR, B_MIB * 2 ** 20 // SECTOR))
        run('mkfs.vfat', '-F', '32', '-n', 'FROODZ_B', '--offset', start // SECTOR, disk, B_MIB * 1024)
    a = str(disk) + '@@1M'
    test = work / 'slot-test'
    files = {}
    for name in (ROOTFS, KERNEL) + FALLBACK_KERNELS:
        files[name] = work / Path(name).name
        run('mcopy', '-i', a, '::/' + name, files[name])
    key = work / 'key'
    run('openssl', 'genpkey', '-algorithm', 'ED25519', '-out', key)
    signed_folder(test / 'good', files, '9.9.0', key)
    broken = {name: test / 'broken' / name for name in (ROOTFS, KERNEL)}
    signed = work / 'broken-files'
    (signed / 'a').mkdir(parents=True)
    (signed / 'a/root').write_bytes(b'this is no system\n' * 4096)
    signed_folder(test / 'broken', {ROOTFS: signed / 'a/root', KERNEL: files[KERNEL]}, '9.9.2', key)
    for name, source in ((ROOTFS, signed / 'a/root'), (KERNEL, files[KERNEL])):
        broken[name].parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, broken[name])
    run('openssl', 'pkey', '-in', key, '-pubout', '-out', test / 'update.pub')
    shutil.copyfile(TOOL, test / 'fz-update')
    run('mcopy', '-s', '-i', a, test, '::/slot-test')
    run('mcopy', '-o', '-i', a, menu, '::/boot/grub/grub.cfg')


def main():
    spec = importlib.util.spec_from_file_location('qemu_cycle', HERE / 'qemu-cycle.py')
    cycle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cycle)
    image, tag = B / os.environ['FZ_IMG'], os.environ['FZ_TAG']
    result, log = C / (tag + '-result.json'), C / (tag + '.log')
    if result.exists() or log.exists():
        raise SystemExit('refusing to overwrite %s' % result)
    disk = B / 'qemu-slots-test.img'
    cycle.qemu_cmd = lambda online: [
        'qemu-system-aarch64', '-M', 'virt,gic-version=3', '-cpu', 'cortex-a53', '-accel', 'tcg', '-m', '3072',
        '-smp', os.environ.get('FZ_SMP', '4'), '-bios', str(cycle.FW), '-device', 'qemu-xhci',
        '-drive', 'if=none,id=stick,format=raw,cache=writeback,file=' + str(disk), '-device', 'usb-storage,drive=stick',
        '-nographic', '-no-reboot', '-monitor', 'none', '-nic', 'none']
    texts, reasons, seconds = {}, {}, {}
    try:
        with tempfile.TemporaryDirectory(prefix='fz-slots-', dir='/var/tmp') as tmp:
            menu = Path(tmp) / 'grub.cfg'
            run(sys.executable, '-B', HERE / 'make-menu-release.py', '--version', os.environ['FZ_VERSION'],
                '--next-kernel', '7.3.10', '--slots', '--out', menu)
            text = menu.read_text(encoding='utf-8')
            menu.write_text(text.replace('set timeout=10', 'set timeout=1').replace(
                ' kestrel_efilog=0', ' kestrel_efilog=0 console=ttyAMA0,115200'), encoding='utf-8', newline='\n')
            make_disk(image, disk, menu, Path(tmp))
        for label, slot, commands in STARTS:
            text, reasons[label], seconds[label], _ = cycle.run_boot(
                label, commands, '===SEND===', False, log, cycle.new_password(), 1500 if slot else 420)
            texts[label] = text
            print(label, 'expected', slot or 'no login', 'got', slot_of(text), reasons[label], seconds[label], flush=True)
            if slot and slot_of(text) != slot:
                break
        done = subprocess.run(['mtype', '-i', str(disk) + '@@1M', '::/Logs/update-history.jsonl'], stdout=subprocess.PIPE)
        history = [(row['action'], row['result']) for row in map(json.loads, done.stdout.decode('ascii').splitlines())]
    finally:
        disk.unlink(missing_ok=True)
    markers = evaluate(texts, reasons)
    markers['history_written'] = [action for action, _ in history] == HISTORY
    summary = {'tag': tag, 'passed': all(markers.values()), 'markers': markers, 'history': history, 'stop_reason': reasons, 'seconds': seconds,
               'hardware_validated': False}
    result.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
