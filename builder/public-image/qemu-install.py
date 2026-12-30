#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""fz-install (0.7) installer in QEMU: two USB disks, install, boot the SSD, then boot without loader.

One writable USB stick holds the image plus fz-install and a small test script in copy A; an empty
10 GiB USB SSD is the target.  Three starts:
  s1  stick + ssd: list, refused wrong confirm (first 4 MiB still zero), plan, right install, power off
  s2  ssd only: firmware removable path EFI/BOOT/BOOTAA64.EFI, login with archisolabel=KESTREL_A64,
      three labelled partitions, machine-id different from s1
  s3  the same ssd with EFI/BOOT/BOOTAA64.EFI removed by mdel: must not reach a login
FZ_IMG (image name), FZ_TAG and FZ_VERSION select the run.  This needs a POSIX host with QEMU, mtools
and KVM/TCG; it proves nothing about real USB hardware or the laptop.
"""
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
TOOL = HERE / 'rootfs-overlay/usr/local/sbin/fz-install'
SSD_BYTES = 10 * 1024 * 1024 * 1024
STICK_SERIAL = 'FZSTICK0001'
SSD_SERIAL = 'FZSSD0002'
LABELS = ('KESTREL_A64', 'FROODZ_B', 'FROODZ_PERSIST')

SETUP = ('M=/run/archiso/bootmnt; [ -d $M/install-test ] || { M=$(mktemp -d); '
         'sudo -n mount -o ro /dev/disk/by-label/KESTREL_A64 $M; }; '
         'sudo -n install -D -m755 $M/install-test/fz-install /usr/local/sbin/fz-install; '
         'sudo -n install -D -m755 $M/install-test/test-install.sh /tmp/test-install.sh; '
         '[ $M = /run/archiso/bootmnt ] || sudo -n umount $M; echo SETUP=$?_END')

TEST_SCRIPT = """\
#!/bin/sh
FZ=/usr/local/sbin/fz-install
STICK=$(lsblk -rno PKNAME /dev/disk/by-label/KESTREL_A64 | head -n1)
SSD=$(lsblk -rno NAME,TYPE | awk '$2 == "disk" && $1 ~ /^sd/ {print $1}' | grep -vx "$STICK" | head -n1)
echo LIST_BEGIN
sudo -n "$FZ" list > /tmp/list.out 2>&1
echo LIST_RC=$?_END
cat /tmp/list.out
echo LIST_END
sudo -n "$FZ" install "/dev/$SSD" --confirm "wrong confirm text" > /tmp/wrong.out 2>&1
echo WRONG_RC=$?_END
grep -q "confirmation text does not match" /tmp/wrong.out
echo WRONGMSG_RC=$?_END
sudo -n cmp -n 4194304 -s "/dev/$SSD" /dev/zero
echo ZERO_RC=$?_END
sudo -n "$FZ" plan "/dev/$SSD" > /tmp/plan.out 2>&1
echo PLAN_RC=$?_END
CONFIRM=$(sed -n 's/^confirm: //p' /tmp/plan.out | head -n1)
sudo -n "$FZ" install "/dev/$SSD" --confirm "$CONFIRM" > /tmp/install.out 2>&1
echo INSTALL_RC=$?_END
cat /tmp/install.out
sudo -n udevadm settle
sudo -n mkdir -p /tmp/pm
sudo -n mount /dev/disk/by-label/FROODZ_PERSIST /tmp/pm
cat /etc/machine-id | sudo -n tee /tmp/pm/start1-machine-id > /dev/null
sudo -n umount /tmp/pm
echo MACHINEID_SAVED=$?_END
"""

S1_COMMANDS = [
    'echo ===S===', SETUP, 'sh /tmp/test-install.sh', 'sudo -n sync; echo ===SEND===',
]
S2_COMMANDS = [
    'echo ===S2===',
    'echo BOOTARCH=$(grep -o "archisolabel=[A-Z0-9_]*" /proc/cmdline)_END',
    'echo PARTS_COUNT=$(lsblk -rno TYPE | grep -cx part)_END',
    'for L in KESTREL_A64 FROODZ_B FROODZ_PERSIST; do '
    'echo LABEL_${L}=$(lsblk -rno LABEL | grep -cx "$L")_END; done',
    'R=same; sudo -n mkdir -p /tmp/pm; sudo -n mount /dev/disk/by-label/FROODZ_PERSIST /tmp/pm; '
    'if sudo -n test -s /tmp/pm/start1-machine-id && '
    '[ "$(cat /etc/machine-id)" != "$(sudo -n cat /tmp/pm/start1-machine-id)" ]; '
    'then R=different; fi; echo MACHINEID_RESULT=${R}_END; sudo -n umount /tmp/pm',
    'sudo -n sync; echo ===S2END===',
]
STARTS = {'s1': S1_COMMANDS, 's2': S2_COMMANDS, 's3': []}


def seg(text, a, b):
    return text[text.rfind(a):text.rfind(b)] if a in text else ''


def code(text, label, name):
    found = re.findall(r'%s=(\d+)_END' % name, text)
    return found[-1] if found else None


def machine_id_result(text):
    found = re.findall(r'MACHINEID_RESULT=(different|same)_END', text)
    return found[-1] if found else 'same'


def evaluate(texts, reasons):
    """Markers from the console text of the three starts (pure, no emulator)."""
    s1 = texts.get('s1', '')
    s2 = texts.get('s2', '')
    s3 = texts.get('s3', '')
    listing = seg(s1, 'LIST_BEGIN', 'LIST_END')
    return {
        's1_stick_refused': bool(re.search(r'REFUSED /dev/\w+: disk the system runs from', listing)),
        's1_ssd_allowed': bool(re.search(r'ALLOWED /dev/\w+ .+ \d+ bytes', listing)),
        's1_list_ok': code(s1, 's1', 'LIST_RC') == '0',
        's1_wrong_confirm_refused': code(s1, 's1', 'WRONG_RC') == '1' and code(s1, 's1', 'WRONGMSG_RC') == '0',
        's1_ssd_still_zero': code(s1, 's1', 'ZERO_RC') == '0',
        's1_plan_ok': code(s1, 's1', 'PLAN_RC') == '0',
        's1_install_ok': code(s1, 's1', 'INSTALL_RC') == '0',
        's1_machine_id_saved': code(s1, 's1', 'MACHINEID_SAVED') == '0',
        's1_powered_off': reasons.get('s1') == 'powered-off',
        's2_reached_login': 'login:' in s2 and reasons.get('s2') == 'powered-off',
        's2_archisolabel_kestrel': 'BOOTARCH=archisolabel=KESTREL_A64_END' in s2,
        's2_three_partitions': code(s2, 's2', 'PARTS_COUNT') == '3',
        's2_right_labels': all(('LABEL_%s=1_END' % label) in s2 for label in LABELS),
        's2_machine_id_different': machine_id_result(s2) == 'different',
        's3_no_login': 'login:' not in s3 and reasons.get('s3') not in (None, 'powered-off'),
    }


def build_summary(tag, texts, reasons, seconds):
    markers = evaluate(texts, reasons)
    return {
        'tag': tag,
        'passed': all(markers.values()),
        'markers': markers,
        'stop_reason': reasons,
        'seconds': seconds,
        'machine_id': 'different' if markers['s2_machine_id_different'] else 'same',
        'hardware_validated': False,
    }


def run_settings(environ):
    return B / environ['FZ_IMG'], environ['FZ_TAG'], environ['FZ_VERSION']


def refuse_existing(result, log):
    if result.exists() or log.exists():
        raise SystemExit('refusing to overwrite %s' % result)


def add_disks(cmd, disks):
    # usb-storage is QEMU's usb-bot + scsi-disk pair.  serial= supplies distinct lsblk SERIAL values;
    # removable=off on the SSD selects the fixed non-removable SCSI product name (MODEL) instead of a
    # removable USB product, so lsblk has both MODEL and SERIAL for fz-install's identity check.
    for drive_id, path, serial, extra in disks:
        cmd += ['-drive', 'if=none,id=%s,format=raw,cache=writeback,file=%s' % (drive_id, path)]
        device = 'usb-storage,drive=%s,serial=%s' % (drive_id, serial)
        if extra:
            device += ',' + extra
        cmd += ['-device', device]
    return cmd


def qemu_command(cycle, disks):
    cmd = ['qemu-system-aarch64', '-M', 'virt,gic-version=3', '-cpu', 'cortex-a53', '-accel', 'tcg']
    cmd += ['-m', '3072', '-smp', os.environ.get('FZ_SMP', '4'), '-bios', str(cycle.FW), '-device', 'qemu-xhci']
    add_disks(cmd, disks)
    return cmd + ['-nographic', '-no-reboot', '-monitor', 'none', '-nic', 'none']


def run(*argv):
    return subprocess.run([str(a) for a in argv], check=True, stdout=subprocess.PIPE).stdout


def make_stick(image, disk, menu, work):
    """Writable image copy plus fz-install, the test script and the slots menu in copy A."""
    shutil.copyfile(image, disk)
    test = work / 'install-test'
    test.mkdir(parents=True)
    shutil.copyfile(TOOL, test / 'fz-install')
    (test / 'test-install.sh').write_text(TEST_SCRIPT, encoding='ascii', newline='\n')
    a = str(disk) + '@@1M'
    run('mcopy', '-s', '-i', a, test, '::/install-test')
    run('mcopy', '-o', '-i', a, menu, '::/boot/grub/grub.cfg')


def main():
    spec = importlib.util.spec_from_file_location('qemu_cycle', HERE / 'qemu-cycle.py')
    cycle = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cycle)
    image, tag, version = run_settings(os.environ)
    result, log = C / (tag + '-result.json'), C / (tag + '.log')
    refuse_existing(result, log)
    disks = [B / 'qemu-install-stick.img', B / 'qemu-install-ssd.img']
    stick, ssd = disks
    texts, reasons, seconds = {}, {}, {}
    current = {'disks': []}
    cycle.qemu_cmd = lambda online: qemu_command(cycle, current['disks'])
    try:
        with tempfile.TemporaryDirectory(prefix='fz-install-qemu-', dir='/var/tmp') as tmp:
            menu = Path(tmp) / 'grub.cfg'
            run(sys.executable, '-B', HERE / 'make-menu-release.py', '--version', version,
                '--next-kernel', '7.3.10', '--slots', '--out', menu)
            text = menu.read_text(encoding='utf-8')
            menu.write_text(text.replace('set timeout=10', 'set timeout=1').replace(
                ' kestrel_efilog=0', ' kestrel_efilog=0 console=ttyAMA0,115200'),
                encoding='utf-8', newline='\n')
            make_stick(image, stick, menu, Path(tmp))
            with ssd.open('wb') as handle:
                handle.truncate(SSD_BYTES)
            both = [('stick', stick, STICK_SERIAL, ''),
                    ('ssd', ssd, SSD_SERIAL, 'removable=off')]
            only_ssd = [('ssd', ssd, SSD_SERIAL, 'removable=off')]
            current['disks'] = both
            text, reasons['s1'], seconds['s1'], _ = cycle.run_boot(
                's1', S1_COMMANDS, '===SEND===', False, log, cycle.new_password(), 1500)
            texts['s1'] = text
            print('s1', reasons['s1'], seconds['s1'], flush=True)
            current['disks'] = only_ssd
            text, reasons['s2'], seconds['s2'], _ = cycle.run_boot(
                's2', S2_COMMANDS, '===S2END===', False, log, cycle.new_password(), 1500)
            texts['s2'] = text
            print('s2', reasons['s2'], seconds['s2'], flush=True)
            run('mdel', '-i', str(ssd) + '@@1M', '::/EFI/BOOT/BOOTAA64.EFI')
            text, reasons['s3'], seconds['s3'], _ = cycle.run_boot(
                's3', [], '===S3END===', False, log, cycle.new_password(), 240)
            texts['s3'] = text
            print('s3', reasons['s3'], seconds['s3'], flush=True)
    finally:
        for disk in disks:
            disk.unlink(missing_ok=True)
    summary = build_summary(tag, texts, reasons, seconds)
    result.write_text(json.dumps(summary, indent=2))
    print('machine-id:', summary['machine_id'])
    print(json.dumps(summary, indent=2))
    return 0 if summary['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
