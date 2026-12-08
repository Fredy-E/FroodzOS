#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Fail-closed checks for the early internal-NVMe read-only rule in an initramfs."""
import os
from pathlib import Path

RULE_PATH = 'etc/udev/rules.d/90-froodzos-internal-ro.rules'
KERNEL_MATCH = 'KERNEL=="nvme[0-9]*n[0-9]*"'
SET_READ_ONLY = 'RUN+="/usr/bin/blockdev --setro $devnode"'
# The whole rule line: a wider match or an extra condition must fail the build.
EXPECTED = ('ACTION=="add|change", SUBSYSTEM=="block", ' + KERNEL_MATCH + ', ENV{UDISKS_AUTO}="0", '
            'ENV{UDISKS_MOUNT_OPTIONS_DEFAULTS}="ro,nosuid,nodev,noexec", ' + SET_READ_ONLY)


def check_disk_ro(root):
    root = Path(root)
    rule = root / RULE_PATH
    raw = rule.read_bytes() if rule.is_file() else b''
    text = raw.decode('utf-8', errors='replace')
    code = [line.strip() for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith('#')]
    line = code[0] if len(code) == 1 else ''
    blockdev = root / 'usr/bin/blockdev'
    driver = any(root.glob('usr/lib/modules/*/kernel/drivers/nvme/host/nvme.ko*')) or any(
        listing.read_text(encoding='utf-8', errors='replace').find('/nvme/host/nvme.ko') >= 0
        for listing in root.glob('usr/lib/modules/*/modules.builtin'))
    return {
        'disk_ro_rule_present': rule.is_file(),
        'disk_ro_rule_has_no_cr': b'\r' not in raw,
        'disk_ro_rule_single_line': len(code) == 1,
        'disk_ro_rule_is_exact': line == EXPECTED,
        'disk_ro_rule_matches_nvme_only': bool(line)
        and line.startswith('ACTION=="add|change", SUBSYSTEM=="block"')
        and KERNEL_MATCH in line
        and 'sd[a-z]' not in line,
        'disk_ro_rule_sets_read_only': SET_READ_ONLY in line,
        'disk_ro_rule_sets_udisks_defaults': 'UDISKS_AUTO}="0"' in line
        and 'ro,nosuid,nodev,noexec' in line,
        'disk_ro_blockdev_present': blockdev.is_file() and os.access(blockdev, os.X_OK),
        'disk_ro_nvme_driver_present': driver,
    }
