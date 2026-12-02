"""Tests for fz-open, its desktop entries and its KDE service menu.

The behaviour tests need a POSIX host and tiny /bin/sh fake handlers; the file tests run everywhere.
"""
import importlib.machinery
import importlib.util
import json
import os
import sys
import tarfile
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
OVERLAY = HERE / "builder/public-image/rootfs-overlay"
OPEN = OVERLAY / "usr/local/bin/fz-open"
APP_DESK = OVERLAY / "usr/share/applications/fz-open-anything.desktop"
MENU_DESK = OVERLAY / "usr/share/kio/servicemenus/fz-open-anything.desktop"

FAKE = '#!/bin/sh\nprintf "%s\\n" "$0 $*" >> "$FZ_FAKE_LOG"\nexit 0\n'
ALL_HANDLERS = ["fz-wine-run", "fz-mount-image", "flatpak", "ark", "libreoffice", "okular",
                "gwenview", "haruna", "kate", "xdg-open", "dolphin", "bsdtar"]


def load():
    loader = importlib.machinery.SourceFileLoader("fz_open", str(OPEN))
    spec = importlib.util.spec_from_loader("fz_open", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def make_bin(root, names):
    directory = Path(root) / "bin"
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        path = directory / name
        path.write_text(FAKE)
        path.chmod(0o755)
    return directory


def fake_pe(path):
    head = bytearray(64)
    head[:2] = b"MZ"
    head[60:64] = (64).to_bytes(4, "little")
    Path(path).write_bytes(bytes(head) + b"PE\0\0" + b"\xaa\x64")


def make_zip(path, names):
    with zipfile.ZipFile(path, "w") as zf:
        for name in names:
            zf.writestr(name, b"x")


def make_tar_gz(path, name="hello.txt"):
    with tarfile.open(path, "w:gz") as tf:
        import io
        data = b"hello\n"
        info = tarfile.TarInfo(name)
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))


def iso_stub(path):
    data = bytearray(0x8006)
    data[0x8001:0x8006] = b"CD001"
    Path(path).write_bytes(bytes(data))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.fakelog = self.root / "handlers.log"
        self.bin = make_bin(self.root, ALL_HANDLERS)
        self.env = dict(os.environ, HOME=str(self.home), FZ_OPEN_HOME=str(self.home),
                        FZ_OPEN_PATH=str(self.bin), FZ_FAKE_LOG=str(self.fakelog),
                        PATH="/nonexistent")
        self.env.pop("FZ_OPEN_NOLOG", None)
        self.env.pop("DISPLAY", None)
        self.env.pop("WAYLAND_DISPLAY", None)
        self.files = {}

        for name in ("a.exe", "app.apk", "tool.AppImage", "pkg.deb", "pkg.rpm",
                     "app.flatpakref", "bundle.zip", "bundle.tar.gz", "disk.iso",
                     "report.docx", "book.epub", "manual.pdf", "photo.png", "song.mp3",
                     "notes.txt", "page.html", "blob.bin"):
            self.files[name] = self.home / name

        fake_pe(self.files["a.exe"])
        make_zip(self.files["app.apk"], ["AndroidManifest.xml", "classes.dex"])
        self.files["tool.AppImage"].write_bytes(
            b"\x7fELF\x02\x01\x01\x00" + b"AI\x02" + b"\x00" * 64)
        self.files["pkg.deb"].write_bytes(
            b"!<arch>\ndebian-binary   0           0     0     100644  4         `\n2.0\n")
        self.files["pkg.rpm"].write_bytes(b"\xed\xab\xee\xdb" + b"\x00" * 32)
        self.files["app.flatpakref"].write_text("[Flatpak Ref]\nName=org.example.App\n")
        make_zip(self.files["bundle.zip"], ["inside.txt"])
        make_tar_gz(self.files["bundle.tar.gz"])
        iso_stub(self.files["disk.iso"])
        make_zip(self.files["report.docx"], ["word/document.xml"])
        make_zip(self.files["book.epub"], ["mimetype", "META-INF/container.xml"])
        self.files["manual.pdf"].write_bytes(b"%PDF-1.4\n%%EOF\n")
        self.files["photo.png"].write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
        self.files["song.mp3"].write_bytes(b"ID3\x04\x00" + b"\x00" * 32)
        self.files["notes.txt"].write_text("hello\n")
        self.files["page.html"].write_text("<html><body>hi</body></html>\n")
        self.files["blob.bin"].write_bytes(b"\x00\x01\x02\x03" * 16)
        self.folder = self.home / "folder"
        self.folder.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def run_open(self, *args, env=None):
        return subprocess_run([sys.executable, str(OPEN), *map(str, args)], env or self.env)

    def env_with(self, bindir, **extra):
        env = dict(self.env, FZ_OPEN_PATH=str(bindir), **extra)
        return env

    def json_for(self, path, env=None):
        result = self.run_open("--json", path, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["files"][0]

    def wait_log(self, count=1, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            lines = self.fakelog.read_text().splitlines() if self.fakelog.exists() else []
            if len(lines) >= count:
                return lines
            time.sleep(0.02)
        return self.fakelog.read_text().splitlines() if self.fakelog.exists() else []


def subprocess_run(argv, env):
    import subprocess
    return subprocess.run(argv, env=env, capture_output=True, text=True, input="", timeout=60)


@unittest.skipIf(sys.platform == "win32", "needs a POSIX host and /bin/sh fake handlers")
class Refusals(Fixture):
    """A refused file must show something when it was clicked (--gui): a dialog, or else a notification."""

    def calls(self, *args, tools=()):
        make_bin(self.root, tools)
        self.fakelog.unlink(missing_ok=True)
        result = self.run_open(*args)
        self.assertEqual(result.returncode, 8, result.stderr)
        return self.fakelog.read_text().splitlines() if self.fakelog.exists() else []

    def test_a_click_without_kdialog_sends_a_notification(self):
        lines = self.calls("--gui", self.files["pkg.deb"], tools=["notify-send"])
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("notify-send --app-name=Open Anything", lines[0])
        self.assertIn(" -- Open Anything ", lines[0])

    def test_kdialog_is_preferred_and_no_gui_stays_silent(self):
        lines = self.calls("--gui", self.files["pkg.deb"], tools=["notify-send", "kdialog"])
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("kdialog --msgbox", lines[0])
        self.assertEqual(self.calls(self.files["pkg.deb"], tools=["notify-send"]), [])


@unittest.skipIf(sys.platform == "win32", "needs a POSIX host and /bin/sh fake handlers")
class Opening(Fixture):
    def test_each_category_picks_its_handler(self):
        cases = [("a.exe", "windows", "fz-wine-run"),
                 ("app.apk", "android", "fz-wine-run"),
                 ("tool.AppImage", "appimage", None),
                 ("pkg.deb", "deb", None),
                 ("pkg.rpm", "rpm", None),
                 ("app.flatpakref", "flatpak", "flatpak"),
                 ("bundle.zip", "archive", "ark"),
                 ("bundle.tar.gz", "archive", "ark"),
                 ("disk.iso", "diskimage", "fz-mount-image"),
                 ("report.docx", "document", "libreoffice"),
                 ("book.epub", "pdf", "okular"),
                 ("manual.pdf", "pdf", "okular"),
                 ("photo.png", "image", "gwenview"),
                 ("song.mp3", "media", "haruna"),
                 ("notes.txt", "text", "kate"),
                 ("page.html", "web", "xdg-open"),
                 ("blob.bin", "unknown", "xdg-open")]
        for name, kind, handler in cases:
            entry = self.json_for(self.files[name])
            self.assertEqual(entry["kind"], kind, name)
            if handler:
                self.assertEqual(os.path.basename(entry["argv"][0]), handler, name)
            else:
                self.assertIsNone(entry["argv"], name)
                self.assertEqual(entry["status"], "hint", name)
        self.assertFalse(self.fakelog.exists())

    def test_first_missing_handler_falls_back(self):
        bindir = make_bin(self.root / "fallback", ["xdg-open"])
        env = self.env_with(bindir)
        entry = self.json_for(self.files["photo.png"], env)
        self.assertEqual(os.path.basename(entry["argv"][0]), "xdg-open")
        result = self.run_open("--dry-run", self.files["photo.png"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("xdg-open", result.stdout)

    def test_no_handler_is_exit_5(self):
        bindir = make_bin(self.root / "empty", [])
        result = self.run_open(self.files["photo.png"], env=self.env_with(bindir))
        self.assertEqual(result.returncode, 5)
        self.assertIn("no handler", result.stderr)

    def test_archive_extraction_fallback_never_overwrites(self):
        bindir = make_bin(self.root / "extract", ["bsdtar"])
        env = self.env_with(bindir)
        first = self.run_open(self.files["bundle.tar.gz"], env=env)
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.run_open(self.files["bundle.tar.gz"], env=env)
        self.assertEqual(second.returncode, 0, second.stderr)
        dest = self.home / "Extracted"
        self.assertTrue((dest / "bundle").is_dir())
        self.assertTrue((dest / "bundle-2").is_dir())
        calls = self.fakelog.read_text().splitlines()
        self.assertEqual(len(calls), 2)
        self.assertIn(str(dest / "bundle"), calls[0])
        self.assertIn(str(dest / "bundle-2"), calls[1])

    def test_appimage_and_deb_only_hint(self):
        appimage = self.run_open(self.files["tool.AppImage"])
        self.assertEqual(appimage.returncode, 8)
        self.assertIn("chmod +x", appimage.stderr)
        deb = self.run_open(self.files["pkg.deb"])
        self.assertEqual(deb.returncode, 8)
        self.assertIn("fz-addon", deb.stderr)
        rpm = self.run_open(self.files["pkg.rpm"])
        self.assertEqual(rpm.returncode, 8)
        self.assertIn("distrobox", rpm.stderr)
        self.assertFalse(self.fakelog.exists())
        logfile = self.home / ".local/state/fz-open/runs.jsonl"
        before = logfile.read_text().splitlines()
        dry = self.run_open("--dry-run", self.files["tool.AppImage"])
        self.assertEqual(dry.returncode, 8)
        self.assertEqual(len(logfile.read_text().splitlines()), len(before))

    def test_flatpak_missing_points_to_discover(self):
        bindir = make_bin(self.root / "noflatpak", ["ark"])
        result = self.run_open(self.files["app.flatpakref"], env=self.env_with(bindir))
        self.assertEqual(result.returncode, 8)
        self.assertIn("Discover", result.stderr)

    def test_missing_file_and_usage(self):
        self.assertEqual(self.run_open(self.home / "nope.txt").returncode, 3)
        self.assertEqual(self.run_open().returncode, 2)
        self.assertEqual(self.run_open("--bogus", self.files["notes.txt"]).returncode, 2)

    def test_explain_and_json_run_nothing(self):
        explained = self.run_open("--explain", self.files["notes.txt"])
        self.assertEqual(explained.returncode, 0, explained.stderr)
        self.assertIn("Kind:  text", explained.stdout)
        self.assertIn("kate", explained.stdout)
        result = self.run_open("--json", self.files["a.exe"], self.files["photo.png"])
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual([f["kind"] for f in data["files"]], ["windows", "image"])
        self.assertEqual(os.path.basename(data["files"][0]["argv"][0]), "fz-wine-run")
        self.assertFalse(self.fakelog.exists())

    def test_directory_opens_file_manager(self):
        result = self.run_open(self.folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.wait_log()
        self.assertTrue(any("dolphin" in line and str(self.folder) in line for line in lines), lines)

    def test_multiple_files_are_grouped(self):
        second = self.home / "more.txt"
        second.write_text("more\n")
        result = self.run_open(self.files["notes.txt"], second)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.wait_log()
        time.sleep(0.2)
        lines = self.fakelog.read_text().splitlines()
        kate_calls = [line for line in lines if os.path.basename(line.split()[0]) == "kate"]
        self.assertEqual(len(kate_calls), 1, lines)
        self.assertIn(str(self.files["notes.txt"]), kate_calls[0])
        self.assertIn(str(second), kate_calls[0])

    def test_run_log_and_nolog(self):
        result = self.run_open(self.files["photo.png"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.wait_log()
        logfile = self.home / ".local/state/fz-open/runs.jsonl"
        lines = logfile.read_text().splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["path"], os.path.abspath(self.files["photo.png"]))
        self.assertEqual(record["kind"], "image")
        self.assertIn("gwenview", record["handler"])
        self.assertEqual(record["rc"], 0)
        env = dict(self.env, FZ_OPEN_NOLOG="1")
        result = self.run_open(self.files["manual.pdf"], env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.wait_log(count=2)
        self.assertEqual(len(logfile.read_text().splitlines()), 1)

    def test_root_is_refused(self):
        mod = load()
        with mock.patch.object(mod.os, "geteuid", return_value=0, create=True):
            with self.assertRaises(SystemExit) as caught:
                mod.main([str(self.files["notes.txt"])])
        self.assertEqual(caught.exception.code, 4)


class Files(unittest.TestCase):
    def test_application_desktop(self):
        raw = APP_DESK.read_bytes()
        self.assertNotIn(b"\r", raw)
        text = raw.decode()
        for key in ("Name=Open Anything", "Exec=/usr/local/bin/fz-open --gui %F",
                    "MimeType=application/octet-stream;", "NoDisplay=false",
                    "Categories=Utility;", "Icon=document-open"):
            self.assertIn(key, text)

    def test_service_menu_desktop(self):
        raw = MENU_DESK.read_bytes()
        self.assertNotIn(b"\r", raw)
        text = raw.decode()
        for key in ("Name=Open with Open Anything", "ServiceTypes=KonqPopupMenu/Plugin",
                    "MimeType=all/allfiles;", "Exec=/usr/local/bin/fz-open --gui %F"):
            self.assertIn(key, text)

    def test_script_header(self):
        text = OPEN.read_text()
        self.assertTrue(text.startswith("#!/usr/bin/python3\n"))
        self.assertIn("# SPDX-License-Identifier: GPL-2.0-or-later", text)


if __name__ == "__main__":
    unittest.main()
