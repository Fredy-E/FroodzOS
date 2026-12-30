#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build a signed FroodzOS update folder from an image's system files.

Usage:
  tools/make-update.py --source DIR --out DIR --key PRIVATE.pem --pub PUBLIC.pem \
      --version VERSION [--build-id ID] [--min-version VERSION]

SOURCE holds the image's system tree: froodzos/aarch64/airootfs.sfs and
EFI/Linux/*.efi (including froodzos-next.efi).  The private key is only passed
to openssl; this tool never creates, prints, copies or logs it.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

MAX_FILES = 64
MAX_FILE_BYTES = 4 * 1024 * 1024 * 1024 - 1
MAX_TOTAL_BYTES = 6 * 1024 * 1024 * 1024
CHUNK = 1024 * 1024
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-(dev|alpha|beta|rc)(?:\.(\d+))?)?$")
COMPONENT_RE = re.compile(r"[A-Za-z0-9._+-]+")


class MakeUpdateError(Exception):
    pass


def fail(message):
    raise MakeUpdateError(message)


def inside(path, parent):
    try:
        Path(os.path.realpath(str(path))).relative_to(Path(os.path.realpath(str(parent))))
        return True
    except ValueError:
        return False


def check_key_location(key, out):
    repo = Path(__file__).resolve().parents[1]
    if inside(key, repo):
        fail("refusing a private key inside the repository")
    if inside(key, out):
        fail("refusing a private key inside the output folder")


def check_plain_text(name, value, limit):
    if not isinstance(value, str) or not value:
        fail("manifest %s must be a non-empty string" % name)
    if len(value) > limit or not value.isascii() or any(ord(c) < 0x21 or ord(c) > 0x7e for c in value):
        fail("manifest %s must be printable ASCII without spaces" % name)


def check_version_value(name, value):
    check_plain_text(name, value, 64)
    if VERSION_RE.fullmatch(value) is None:
        fail("malformed %s: %s" % (name, value))


def check_target(value):
    if len(value) > 240 or not value.isascii() or any(ord(c) < 0x21 or ord(c) > 0x7e for c in value):
        fail("invalid target path: %r" % value)
    if value.startswith("/") or "\\" in value or ":" in value:
        fail("unsafe target path: %r" % value)
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        fail("unsafe target path: %r" % value)
    if any(COMPONENT_RE.fullmatch(part) is None for part in parts):
        fail("invalid target path: %r" % value)
    if not value.startswith(("EFI/Linux/", "froodzos/")):
        fail("target outside the allowed folders: %r" % value)
    return value


def collect_sources(source):
    root = Path(source)
    if not root.is_dir():
        fail("source folder not found: %s" % source)
    rootfs = root / "froodzos" / "aarch64" / "airootfs.sfs"
    if not rootfs.is_file():
        fail("source lacks froodzos/aarch64/airootfs.sfs")
    linux = root / "EFI" / "Linux"
    if not linux.is_dir():
        fail("source lacks EFI/Linux")
    ukis = sorted((p for p in linux.iterdir() if p.is_file() and p.name.lower().endswith(".efi")),
                  key=lambda p: p.name)
    if not (linux / "froodzos-next.efi").is_file():
        fail("source lacks EFI/Linux/froodzos-next.efi")
    pairs = [("froodzos/aarch64/airootfs.sfs", rootfs)]
    pairs.extend(("EFI/Linux/" + p.name, p) for p in ukis)
    pairs.sort(key=lambda item: item[0])
    if len(pairs) > MAX_FILES:
        fail("too many files (limit %d)" % MAX_FILES)
    seen = set()
    total = 0
    for target, path in pairs:
        check_target(target)
        folded = target.casefold()
        if folded in seen:
            fail("duplicate target: %s" % target)
        seen.add(folded)
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            fail("file is too large for FAT32: %s" % target)
        total += size
        if total > MAX_TOTAL_BYTES:
            fail("total size is above the allowed limit")
    return pairs


def hash_file(path):
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def openssl_program():
    found = os.environ.get("FZ_UPDATE_OPENSSL") or shutil.which("openssl")
    if not found:
        fail("openssl not found")
    return found


def run_openssl(args, message):
    try:
        result = subprocess.run([openssl_program()] + args, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, errors="replace", timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        fail("%s: %s" % (message, exc))
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        fail("%s%s" % (message, (": " + detail) if detail else ""))


def write_update(source, out, key, pub, version, build_id, min_version):
    pairs = collect_sources(source)
    entries = []
    total = 0
    for target, src in pairs:
        dest = out.joinpath(*target.split("/"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        size, digest = hash_file(dest)
        entries.append({"target": target, "size": size, "sha256": digest})
        total += size
    doc = {"version": version, "build_id": build_id, "min_version": min_version, "files": entries}
    manifest = out / "manifest.json"
    raw = (json.dumps(doc, sort_keys=True, indent=1, ensure_ascii=True) + "\n").encode("ascii")
    manifest.write_bytes(raw)
    signature = out / "manifest.sig"
    run_openssl(["pkeyutl", "-sign", "-inkey", str(key), "-rawin", "-in", str(manifest),
                 "-out", str(signature)], "openssl could not sign manifest.json")
    run_openssl(["pkeyutl", "-verify", "-pubin", "-inkey", str(pub), "-rawin", "-in", str(manifest),
                 "-sigfile", str(signature)], "signature check with the public key failed")
    return len(entries), total


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make a signed FroodzOS update folder.")
    parser.add_argument("--source", required=True, help="directory with the image's system files")
    parser.add_argument("--out", required=True, help="new output folder (must not exist)")
    parser.add_argument("--key", required=True, help="private Ed25519 key for openssl")
    parser.add_argument("--pub", required=True, help="public Ed25519 key for the self-check")
    parser.add_argument("--version", required=True, help="update version, e.g. 0.6.0-alpha.1")
    parser.add_argument("--build-id", default="local", help="build identifier string")
    parser.add_argument("--min-version", default="0.0.0", help="minimum installed version allowed to apply it")
    args = parser.parse_args(argv)
    out = Path(args.out)
    key = Path(args.key)
    pub = Path(args.pub)
    try:
        if os.path.lexists(str(out)):
            fail("output folder already exists: %s" % out)
        check_key_location(key, out)
        if not key.is_file():
            fail("private key file not found")
        if not pub.is_file():
            fail("public key file not found: %s" % pub)
        check_version_value("version", args.version)
        check_version_value("min_version", args.min_version)
        check_plain_text("build_id", args.build_id, 128)
        created = False
        try:
            out.mkdir(parents=True)
            created = True
            count, total = write_update(args.source, out, key, pub, args.version, args.build_id, args.min_version)
        except Exception:
            if created:
                shutil.rmtree(out, ignore_errors=True)
            raise
        print("make-update: %d file(s), %d bytes, version %s (build %s) -> %s"
              % (count, total, args.version, args.build_id, out))
        return 0
    except MakeUpdateError as exc:
        print("make-update: %s" % exc, file=sys.stderr)
        return 2
    except OSError as exc:
        print("make-update: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
