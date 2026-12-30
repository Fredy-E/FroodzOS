#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Give the registry files of the shared Windows base fixed dates and ids, for a repeatable build only.

Usage: fix-wine-registry.py EPOCH SEED FILE...

Wine writes the time of creation at every key and three random ids at set-up. EPOCH (seconds since 1970) replaces the
times; the ids are derived from SEED (the build id). fz-wine-run treats this base as it treats any other.
"""
import hashlib
import re
import sys

KEY = re.compile(rb"^(\[.*\]) \d+$", re.M)
TIME = re.compile(rb"^#time=[0-9a-f]+$", re.M)
IDS = re.compile(rb'^"(MachineGuid|MachineId|VideoID)"="(\{?)[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}(\}?)"$', re.M)


def fixed(data, epoch, seed):
    def new_id(match):
        digits = hashlib.sha256(("%s:%s" % (seed, match[1].decode("ascii"))).encode()).hexdigest()
        text = "-".join((digits[:8], digits[8:12], "4" + digits[13:16], "8" + digits[17:20], digits[20:32]))
        return b'"%s"="%s%s%s"' % (match[1], match[2], text.encode(), match[3])
    data = KEY.sub(rb"\g<1> %d" % epoch, data)
    data = TIME.sub(b"#time=%x" % (epoch * 10 ** 7 + 116444736000000000), data)      # Windows counts 100 ns steps since 1601
    return IDS.sub(new_id, data)


def main(argv):
    if len(argv) < 3 or not argv[0].isdigit() or not argv[1]:
        sys.exit("usage: fix-wine-registry.py EPOCH SEED FILE...")
    for name in argv[2:]:
        with open(name, "r+b") as handle:
            data = fixed(handle.read(), int(argv[0]), argv[1])
            handle.seek(0)
            handle.write(data)
            handle.truncate()


if __name__ == "__main__":
    main(sys.argv[1:])
