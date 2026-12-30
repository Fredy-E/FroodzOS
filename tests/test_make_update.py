#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""tools/make-update.py: signed update folders accepted and refused by fz-update."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "make-update.py"
FZ_UPDATE = ROOT / "builder/public-image/rootfs-overlay/usr/local/sbin/fz-update"
OPENSSL = shutil.which("openssl")


def generate_keypair(directory, stem):
    key = Path(directory) / (stem + ".key")
    pub = Path(directory) / (stem + ".pub")
    subprocess.run([OPENSSL, "genpkey", "-algorithm", "ED25519", "-out", str(key)],
                   check=True, capture_output=True, timeout=60)
    subprocess.run([OPENSSL, "pkey", "-in", str(key), "-pubout", "-out", str(pub)],
                   check=True, capture_output=True, timeout=60)
    return key, pub


def make_source(root):
    files = {
        "EFI/Linux/froodzos-next.efi": b"next-uki-data",
        "EFI/Linux/froodzos-maverick-tp.efi": b"fallback-uki",
        "froodzos/aarch64/airootfs.sfs": b"root-squashfs-data",
    }
    root = Path(root)
    for target, data in files.items():
        path = root.joinpath(*target.split("/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return root, files


def run_tool(*args):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-B", str(TOOL), *args], capture_output=True,
                          text=True, timeout=120, env=env)


def run_verify(update, pub, version="0.5.0"):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", FZ_UPDATE_PUB=str(pub),
               FZ_UPDATE_VERSION=version)
    return subprocess.run([sys.executable, "-B", str(FZ_UPDATE), "verify", str(update)],
                          capture_output=True, text=True, timeout=90, env=env)


class MakeUpdateRefusals(unittest.TestCase):
    def test_refuses_to_overwrite_an_existing_folder(self):
        with tempfile.TemporaryDirectory(prefix="fz-make-update-out-") as tmp:
            tmp = Path(tmp)
            source, _ = make_source(tmp / "source")
            out = tmp / "update"
            out.mkdir()
            (out / "sentinel").write_text("keep", encoding="ascii")
            result = run_tool("--source", str(source), "--out", str(out), "--key", str(tmp / "k.key"),
                              "--pub", str(tmp / "k.pub"), "--version", "0.6.0")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("already exists", result.stderr)
            self.assertEqual("keep", (out / "sentinel").read_text(encoding="ascii"))
            self.assertFalse((out / "manifest.json").exists())

    def test_refuses_a_key_inside_the_repository_or_output_folder(self):
        with tempfile.TemporaryDirectory(prefix="fz-make-update-keyloc-") as tmp:
            tmp = Path(tmp)
            source, _ = make_source(tmp / "source")
            out = tmp / "update"
            in_repo = ROOT / "tests" / "never-created-update-key.pem"
            self.assertFalse(in_repo.exists())
            result = run_tool("--source", str(source), "--out", str(out), "--key", str(in_repo),
                              "--pub", str(tmp / "k.pub"), "--version", "0.6.0")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("inside the repository", result.stderr)
            self.assertFalse(out.exists())
            result = run_tool("--source", str(source), "--out", str(out), "--key", str(out / "k.key"),
                              "--pub", str(tmp / "k.pub"), "--version", "0.6.0")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("inside the output folder", result.stderr)
            self.assertFalse(out.exists())


@unittest.skipUnless(OPENSSL, "openssl not installed; signing tests skipped")
class MakeUpdateEndToEnd(unittest.TestCase):
    def test_builds_an_update_that_fz_update_verifies_and_prints_no_private_key(self):
        with tempfile.TemporaryDirectory(prefix="fz-make-update-good-") as tmp:
            tmp = Path(tmp)
            key, pub = generate_keypair(tmp, "good")
            source, files = make_source(tmp / "source")
            out = tmp / "update"
            result = run_tool("--source", str(source), "--out", str(out), "--key", str(key),
                              "--pub", str(pub), "--version", "0.6.0", "--build-id", "build-2",
                              "--min-version", "0.4.0")
            self.assertEqual(0, result.returncode, result.stderr)
            total = sum(len(data) for data in files.values())
            self.assertIn("3 file(s)", result.stdout)
            self.assertIn("%d bytes" % total, result.stdout)
            self.assertIn("0.6.0", result.stdout)
            key_text = key.read_text(encoding="ascii")
            self.assertNotIn(key_text, result.stdout)
            self.assertNotIn(key_text, result.stderr)
            doc = json.loads((out / "manifest.json").read_text(encoding="ascii"))
            self.assertEqual({"version", "build_id", "min_version", "files"}, set(doc))
            self.assertEqual(("0.6.0", "build-2", "0.4.0"),
                             (doc["version"], doc["build_id"], doc["min_version"]))
            self.assertEqual(sorted(files), [item["target"] for item in doc["files"]])
            for item in doc["files"]:
                data = files[item["target"]]
                self.assertEqual(len(data), item["size"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), item["sha256"])
                copied = out.joinpath(*item["target"].split("/"))
                self.assertEqual(data, copied.read_bytes())
            self.assertTrue((out / "manifest.sig").is_file())
            checked = run_verify(out, pub)
            self.assertEqual(0, checked.returncode, checked.stderr)
            self.assertIn("verified", checked.stdout)

    def test_changed_file_changed_manifest_and_wrong_key_are_refused(self):
        with tempfile.TemporaryDirectory(prefix="fz-make-update-refuse-") as tmp:
            tmp = Path(tmp)
            key, pub = generate_keypair(tmp, "good")
            bad_key, bad_pub = generate_keypair(tmp, "bad")
            source, _ = make_source(tmp / "source")
            update = tmp / "update"
            args = ["--source", str(source), "--out", str(update), "--version", "0.6.0",
                    "--build-id", "b2", "--min-version", "0.4.0"]
            result = run_tool(*args, "--key", str(key), "--pub", str(pub))
            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(0, run_verify(update, pub).returncode)

            target = update / "EFI" / "Linux" / "froodzos-next.efi"
            data = target.read_bytes()
            target.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            result = run_verify(update, pub)
            self.assertNotEqual(0, result.returncode)
            self.assertIn("SHA-256", result.stderr)
            target.write_bytes(data)

            with open(update / "manifest.json", "ab") as handle:
                handle.write(b" ")
            result = run_verify(update, pub)
            self.assertNotEqual(0, result.returncode)
            self.assertIn("signature", result.stderr)

            wrong = tmp / "wrong-key-update"
            result = run_tool("--source", str(source), "--out", str(wrong), "--version", "0.6.0",
                              "--build-id", "b3", "--min-version", "0.4.0",
                              "--key", str(bad_key), "--pub", str(bad_pub))
            self.assertEqual(0, result.returncode, result.stderr)
            result = run_verify(wrong, pub)
            self.assertNotEqual(0, result.returncode)
            self.assertIn("signature", result.stderr)

    def test_refuses_a_wrong_public_key_and_leaves_no_output_folder(self):
        with tempfile.TemporaryDirectory(prefix="fz-make-update-wrongpub-") as tmp:
            tmp = Path(tmp)
            key, _pub = generate_keypair(tmp, "good")
            _bad_key, bad_pub = generate_keypair(tmp, "bad")
            source, _ = make_source(tmp / "source")
            out = tmp / "update"
            result = run_tool("--source", str(source), "--out", str(out), "--key", str(key),
                              "--pub", str(bad_pub), "--version", "0.6.0")
            self.assertNotEqual(0, result.returncode)
            self.assertIn("signature", result.stderr)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
