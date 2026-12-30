#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for fz-open-test: samples, PNG decoding, picture judgement, matching and commands.

All sample data is made in temporary folders; no desktop, network or real viewer is used.
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import struct
import sys
import tarfile
import tempfile
import unittest
import wave
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY = ROOT / "builder/public-image/rootfs-overlay"
SCRIPT = OVERLAY / "usr/local/bin/fz-open-test"
HELP = OVERLAY / "usr/local/bin/fz-help"
BUILD = ROOT / "builder/public-image/build-root.sh"
DOC = ROOT / "docs/FZ-OPEN.md"


def load():
    loader = importlib.machinery.SourceFileLoader("fz_open_test", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


M = load()


def solid(width, height, colour):
    return M.Image(width, height, bytes(colour) * (width * height))


def stripes(width=160, height=120):
    out = bytearray()
    for y in range(height):
        for x in range(width):
            if y < 12:
                out.extend((40, 90, 160))
            elif (x // 8 + y // 8) % 3 == 0:
                out.extend((20, 20, 20))
            elif (x // 5) % 4 == 0:
                out.extend((200, 200, 200))
            else:
                out.extend((245, 245, 245))
    return M.Image(width, height, bytes(out))


class SampleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "samples"
        self.dir.mkdir()
        self.files = {e["id"]: e for e in M.create_samples(str(self.dir), "tok123")}

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_required_samples_exist_and_are_unique(self):
        required = {"png", "bmp", "svg", "pdf", "txt", "md", "html", "json", "zip",
                    "targz", "wav", "epub"}
        self.assertTrue(required.issubset(self.files))
        names = [e["name"] for e in self.files.values()]
        self.assertEqual(len(names), len(set(names)))
        for entry in self.files.values():
            self.assertIn("tok123", entry["name"])
            self.assertTrue(os.path.isfile(entry["path"]))
            self.assertFalse(any(entry["name"].lower().endswith(b)
                                 for b in M.FORBIDDEN_SUFFIXES))
            self.assertGreater(os.path.getsize(entry["path"]), 100)

    def test_png_and_bmp_are_valid_and_show_four_fields(self):
        png = Path(self.files["png"]["path"]).read_bytes()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        image = M.decode_png(png)
        self.assertEqual((image.width, image.height), M.PATTERN_SIZE)
        fields = M.detect_colour_fields(image)
        self.assertTrue(fields["ok"], fields)
        for key in ("red", "green", "blue", "yellow"):
            self.assertGreater(fields["fractions"][key], 0.2)
        bmp = Path(self.files["bmp"]["path"]).read_bytes()
        self.assertEqual(bmp[:2], b"BM")
        size, _r1, _r2, offset = struct.unpack("<IHHI", bmp[2:14])
        self.assertEqual(size, len(bmp))
        self.assertEqual(offset, 54)
        dib, width, height, planes, bits = struct.unpack("<IiiHH", bmp[14:30])
        self.assertEqual((dib, width, height, planes, bits),
                         (40, M.PATTERN_SIZE[0], M.PATTERN_SIZE[1], 1, 24))
        row_pad = (-width * 3) % 4
        self.assertEqual(len(bmp), 54 + (width * 3 + row_pad) * height)

    def test_svg_has_four_colour_rectangles(self):
        root = ET.fromstring(Path(self.files["svg"]["path"]).read_bytes())
        ns = "{http://www.w3.org/2000/svg}"
        rects = root.findall(ns + "rect")
        self.assertEqual(len(rects), 4)
        fills = sorted(r.attrib["fill"].lower() for r in rects)
        self.assertEqual(fills, ["#0000ff", "#00ff00", "#ff0000", "#ffff00"])
        for rect in rects:
            self.assertGreaterEqual(float(rect.attrib["width"]), 100)
            self.assertGreaterEqual(float(rect.attrib["height"]), 100)

    def test_pdf_is_minimal_and_has_correct_xref(self):
        data = Path(self.files["pdf"]["path"]).read_bytes()
        self.assertTrue(data.startswith(b"%PDF-1.4\n"))
        self.assertTrue(data.rstrip().endswith(b"%%EOF"))
        self.assertIn(b"/MediaBox [0 0 400 300]", data)
        self.assertIn(b"1 0 0 rg", data)
        self.assertIn(b"0 1 0 rg", data)
        self.assertIn(b"0 0 1 rg", data)
        self.assertIn(b"1 1 0 rg", data)
        marker = b"startxref\n"
        pos = data.rindex(marker) + len(marker)
        xref_off = int(data[pos:data.index(b"\n", pos)])
        self.assertTrue(data[xref_off:xref_off + 4] == b"xref")
        header = data[xref_off:].split(b"\n", 2)
        count = int(header[1].split()[1])
        self.assertEqual(count, 5)
        lines = data[xref_off:].split(b"\n")[2:2 + count]
        self.assertTrue(lines[0].startswith(b"0000000000 65535 f"))
        for number, line in enumerate(lines[1:], 1):
            offset = int(line[:10])
            self.assertTrue(data[offset:].startswith(b"%d 0 obj\n" % number), number)
        self.assertIn(b"/Root 1 0 R", data)

    def test_text_html_json_have_lots_of_text(self):
        txt = Path(self.files["txt"]["path"]).read_text(encoding="utf-8")
        self.assertGreater(len(txt.splitlines()), 60)
        self.assertIn("tok123", txt)
        md = Path(self.files["md"]["path"]).read_text(encoding="utf-8")
        self.assertTrue(md.startswith("# "))
        self.assertIn("quick brown fox", md)
        html = Path(self.files["html"]["path"]).read_text(encoding="utf-8")
        self.assertTrue(html.startswith("<!DOCTYPE html>"))
        self.assertGreater(html.count("<p>"), 40)
        data = json.loads(Path(self.files["json"]["path"]).read_text(encoding="utf-8"))
        self.assertEqual(len(data["items"]), 80)

    def test_zip_targz_wav_epub_are_valid(self):
        with zipfile.ZipFile(self.files["zip"]["path"]) as zf:
            self.assertIsNone(zf.testzip())
            self.assertIn("hello.txt", zf.namelist())
            self.assertGreater(len(zf.read("hello.txt")), 1000)
        with tarfile.open(self.files["targz"]["path"], "r:gz") as tf:
            names = tf.getnames()
            self.assertIn("hello.txt", names)
            self.assertGreater(tf.extractfile("hello.txt").read().count(b"\n"), 20)
        with wave.open(self.files["wav"]["path"], "rb") as wf:
            self.assertEqual((wf.getnchannels(), wf.getsampwidth(), wf.getframerate()),
                             (1, 2, 16000))
            self.assertGreater(wf.getnframes(), 4000)
        ep = self.files["epub"]["path"]
        with zipfile.ZipFile(ep) as zf:
            self.assertIsNone(zf.testzip())
            first = zf.infolist()[0]
            self.assertEqual(first.filename, "mimetype")
            self.assertEqual(first.compress_type, zipfile.ZIP_STORED)
            self.assertEqual(zf.read("mimetype"), b"application/epub+zip")
            container = ET.fromstring(zf.read("META-INF/container.xml"))
            rootfile = container.find(".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile")
            self.assertEqual(rootfile.attrib["full-path"], "OEBPS/content.opf")
            self.assertIn(b"chapter1.xhtml", zf.read("OEBPS/content.opf"))
            self.assertIn(b"Paragraph 60", zf.read("OEBPS/chapter1.xhtml"))

    def test_wav_header_sizes_match(self):
        data = Path(self.files["wav"]["path"]).read_bytes()
        self.assertEqual(data[:4], b"RIFF")
        self.assertEqual(data[8:12], b"WAVE")
        self.assertEqual(struct.unpack("<I", data[4:8])[0], len(data) - 8)
        self.assertIn(b"data", data)


class PictureTests(unittest.TestCase):
    def test_png_roundtrip_rgb_and_rgba(self):
        rgb = M.quadrant_rgb(40, 30)
        png = M.encode_png(40, 30, rgb)
        image = M.decode_png(png)
        self.assertEqual((image.width, image.height, image.rgb), (40, 30, rgb))
        rgba_rows = bytearray()
        row = bytes((10, 20, 30, 255)) * 3
        rgba_rows.append(0)
        rgba_rows.extend(row)
        ihdr = struct.pack(">IIBBBBB", 3, 1, 8, 6, 0, 0, 0)
        import zlib
        rgba = (b"\x89PNG\r\n\x1a\n" + M.png_chunk(b"IHDR", ihdr)
                + M.png_chunk(b"IDAT", zlib.compress(bytes(rgba_rows))) + M.png_chunk(b"IEND", b""))
        got = M.decode_png(rgba)
        self.assertEqual(got.rgb, bytes((10, 20, 30)) * 3)
        with self.assertRaises(ValueError):
            M.decode_png(b"not a png")

    def test_colour_fields_found_and_single_colour_fails(self):
        good = M.Image(160, 128, M.quadrant_rgb(160, 128))
        fields = M.detect_colour_fields(good)
        self.assertTrue(fields["ok"])
        self.assertEqual(fields["counts"], {"red": 5120, "green": 5120, "blue": 5120, "yellow": 5120})
        flat = solid(100, 100, (255, 0, 0))
        self.assertFalse(M.detect_colour_fields(flat)["ok"])
        self.assertLess(M.detect_colour_fields(flat)["fractions"]["green"], 0.002)

    def test_scattered_colours_and_a_wrong_order_are_not_the_pattern(self):
        colours = [bytes(c) for c in M.PATTERN_COLOURS]
        scattered = M.Image(160, 128, b"".join(colours[(x + y) % 4] for y in range(128) for x in range(160)))
        self.assertFalse(M.detect_colour_fields(scattered)["ok"])
        upside_down = b"".join(reversed([M.quadrant_rgb(160, 128)[y * 480:(y + 1) * 480] for y in range(128)]))
        fields = M.detect_colour_fields(M.Image(160, 128, upside_down))
        self.assertGreater(min(fields["fractions"].values()), 0.2)
        self.assertFalse(fields["ok"])

    def test_a_pattern_that_was_already_there_does_not_count(self):
        old = M.quadrant_rgb(160, 128)
        with_blank_window = bytearray(old)
        for y in range(40, 90):                       # a blank white window over a wallpaper that shows the pattern
            with_blank_window[(y * 160 + 50) * 3:(y * 160 + 110) * 3] = b"\xff" * 180
        ok, why = M.judge_picture("pattern", M.Image(160, 128, old), M.Image(160, 128, bytes(with_blank_window)))
        self.assertFalse(ok, why)

    def test_blank_window_fails_and_content_passes(self):
        before = solid(200, 150, (30, 30, 30))
        blank = solid(200, 150, (250, 250, 250))
        self.assertTrue(M.blank_window(before, blank))
        self.assertFalse(M.judge_picture("content", before, blank)[0])
        self.assertFalse(M.judge_picture("pattern", before, blank)[0])
        varied = stripes()
        self.assertFalse(M.blank_window(solid(160, 120, (30, 30, 30)), varied))
        self.assertTrue(M.judge_picture("content", solid(160, 120, (30, 30, 30)), varied)[0])
        self.assertFalse(M.judge_picture("content", before, before)[0])

    def test_pattern_sample_passes_pattern_and_wrong_content_fails(self):
        before = solid(200, 150, (30, 30, 30))
        pattern = M.Image(200, 150, M.quadrant_rgb(200, 150))
        self.assertTrue(M.judge_picture("pattern", before, pattern)[0])
        varied = stripes(200, 150)
        self.assertFalse(M.judge_picture("pattern", before, varied)[0])


class MatchAndCommandTests(unittest.TestCase):
    def test_window_matching_requires_name_or_open_process(self):
        fz = "fz-open-test-a1-txt.txt"
        wins = [{"title": "Tok - Kate", "pid": 50}, {"title": fz, "pid": 60}]
        found, how = M.window_matches(wins, fz, set())
        self.assertEqual((found["pid"], how), (60, "title"))
        self.assertEqual(M.window_matches([{"title": "other", "pid": 70}], fz, set()), (None, None))
        found, how = M.window_matches([wins[0]], fz, {50})
        self.assertEqual((found["pid"], how), (50, "process"))
        self.assertEqual(M.window_matches([wins[0]], fz, {51}), (None, None))

    def test_window_snapshot_parser_reads_newest(self):
        marker = "[FZ-OPEN-TEST-abc]"
        rec1 = {"seq": 1, "windows": [{"title": "old", "pid": 1}]}
        rec2 = {"seq": 2, "windows": [{"title": "new", "pid": 2}]}
        lines = [
            json.dumps({"MESSAGE": "js: " + marker + json.dumps(rec1)}),
            json.dumps({"MESSAGE": marker + json.dumps(rec2)}),
            "garbage",
        ]
        self.assertEqual(M.parse_window_snapshot("\n".join(lines), marker),
                         [{"title": "new", "pid": 2}])
        self.assertIsNone(M.parse_window_snapshot("", marker))
        self.assertIn(marker, M.kwin_window_script(marker))
        close = M.kwin_close_script("a.txt", 42)
        self.assertIn("a.txt", close)
        self.assertIn("w.close()", close)

    def test_exact_command_lines(self):
        self.assertEqual(M.screenshot_argv("/usr/bin/spectacle", "/tmp/a.png"),
                         ["/usr/bin/spectacle", "-b", "-n", "-f", "-o", "/tmp/a.png"])
        self.assertEqual(M.fz_open_argv("/usr/local/bin/fz-open", "/tmp/x.txt"),
                         ["/usr/local/bin/fz-open", "/tmp/x.txt"])
        self.assertEqual(M.fz_open_probe_argv("/usr/local/bin/fz-open", "/tmp/x.txt"),
                         ["/usr/local/bin/fz-open", "--json", "/tmp/x.txt"])
        self.assertEqual(
            M.busctl_call_argv("busctl", "loadScript", "ss", "/tmp/s.js", "fz-open-test-x"),
            ["busctl", "--user", "call", "org.kde.KWin", "/Scripting",
             "org.kde.kwin.Scripting", "loadScript", "ss", "/tmp/s.js", "fz-open-test-x"])
        self.assertEqual(
            M.busctl_call_argv("busctl", "unloadScript", "s", "fz-open-test-x"),
            ["busctl", "--user", "call", "org.kde.KWin", "/Scripting",
             "org.kde.kwin.Scripting", "unloadScript", "s", "fz-open-test-x"])
        self.assertEqual(
            M.busctl_call_argv("busctl", "start"),
            ["busctl", "--user", "call", "org.kde.KWin", "/Scripting",
             "org.kde.kwin.Scripting", "start"])
        self.assertEqual(M.journal_argv("journalctl", True)[:2], ["journalctl", "--user"])
        self.assertEqual(M.journal_argv("journalctl", False)[:1], ["journalctl"])


class FakeBackend(object):
    def __init__(self, workspace, pictures, advance_open=0.0, advance_after=0,
                 wrong_title=False, open_rc=0, window_pid=9001):
        self.workspace = workspace
        self.pictures = list(pictures)
        self.picture_index = 0
        self.t = 0.0
        self.took_any = False
        self.windows = []
        self.opened = []
        self.closed = []
        self.terminated = []
        self.advance_open = advance_open
        self.advance_after = advance_after
        self.wrong_title = wrong_title
        self.open_rc = open_rc
        self.window_pid = window_pid

    def now(self):
        return self.t

    def sleep(self, seconds):
        if seconds > 0:
            self.t += seconds

    def setup_watch(self):
        return False

    def finish(self):
        pass

    def probe_handler(self, item):
        return item["kind"], "fakeview"

    def screenshot(self, path):
        if self.picture_index >= len(self.pictures):
            data = self.pictures[-1]
        else:
            data = self.pictures[self.picture_index]
        self.picture_index += 1
        with open(path, "wb") as fh:
            fh.write(data)
        return data

    def open_file(self, path):
        self.opened.append(path)
        if self.advance_open and len(self.opened) > self.advance_after:
            self.t += self.advance_open
        if self.open_rc == 0:
            title = "Unrelated window" if self.wrong_title else "Fake - " + os.path.basename(path)
            self.windows.append({"title": title, "pid": self.window_pid + len(self.opened)})
        return self.open_rc

    def list_windows(self):
        return list(self.windows)

    def close_window(self, filename, pid):
        pass

    def close_and_cleanup(self, filename, pid, path, before_pids):
        self.closed.append((filename, pid, path))
        self.windows = [w for w in self.windows if filename not in str(w.get("title", ""))]

    def terminate_sample(self, path, before_pids):
        self.terminated.append(path)


class RuntimeTests(unittest.TestCase):
    def make_workspace(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        workspace = Path(tmp.name) / "work"
        workspace.mkdir()
        samples = M.create_samples(str(workspace), "rt42")
        return str(workspace), samples

    def pictures(self, before=None, after=None):
        before = before or solid(160, 120, (30, 30, 30))
        after = after or M.Image(160, 120, M.quadrant_rgb(160, 120))
        return [M.encode_png(before.width, before.height, before.rgb),
                M.encode_png(after.width, after.height, after.rgb)]

    def test_pass_result_shape_and_cleanup(self):
        workspace, samples = self.make_workspace()
        item = [s for s in samples if s["id"] == "txt"][0]
        backend = FakeBackend(workspace, self.pictures())
        payload, code = M.run_suite([item], workspace, {"seconds": 30, "keep_pictures": None},
                                    backend)
        self.assertEqual(code, 0)
        self.assertEqual(payload["result"], "PASS")
        self.assertEqual(payload["reason"], "1 of 1 shown")
        rec = payload["files"][0]
        for key in ("name", "kind", "handler", "window_found", "verdict", "seconds"):
            self.assertIn(key, rec)
        self.assertTrue(rec["window_found"])
        self.assertEqual(rec["verdict"], "pass")
        self.assertEqual(rec["handler"], "fakeview")
        self.assertEqual(backend.terminated, [])
        self.assertEqual(len(backend.closed), 1)
        self.assertEqual(backend.closed[0][0], item["name"])
        self.assertEqual([p.name for p in Path(workspace).glob("before-*.png")], [])
        self.assertEqual([p.name for p in Path(workspace).glob("after-*.png")], [])

    def test_window_that_shows_the_file_a_little_later_passes(self):
        workspace, samples = self.make_workspace()
        item = [s for s in samples if s["id"] == "txt"][0]
        blank = solid(160, 120, (250, 250, 250))
        before, content = self.pictures()[0], self.pictures()[-1]
        backend = FakeBackend(workspace, [before, self.pictures(after=blank)[-1], content])
        payload, code = M.run_suite([item], workspace, {"seconds": 30, "keep_pictures": None}, backend)
        self.assertEqual((code, payload["result"]), (0, "PASS"))
        self.assertEqual(backend.picture_index, 3)

    def test_blank_window_fails_and_window_is_closed(self):
        workspace, samples = self.make_workspace()
        item = [s for s in samples if s["id"] == "txt"][0]
        blank = solid(160, 120, (250, 250, 250))
        backend = FakeBackend(workspace, self.pictures(after=blank))
        payload, code = M.run_suite([item], workspace, {"seconds": 30, "keep_pictures": None},
                                    backend)
        self.assertEqual(code, 1)
        self.assertEqual(payload["result"], "FAIL")
        self.assertIn("blank window", payload["reason"])
        self.assertIn("blank window", payload["files"][0]["reason"])
        self.assertEqual(payload["files"][0]["verdict"], "fail")
        self.assertTrue(payload["files"][0]["window_found"])
        self.assertEqual(len(backend.closed), 1)

    def test_wrong_window_fails_with_no_window(self):
        workspace, samples = self.make_workspace()
        item = [s for s in samples if s["id"] == "txt"][0]
        backend = FakeBackend(workspace, self.pictures(), wrong_title=True)
        payload, code = M.run_suite([item], workspace, {"seconds": 30, "keep_pictures": None},
                                    backend)
        self.assertEqual(code, 1)
        self.assertEqual(payload["files"][0]["verdict"], "fail")
        self.assertEqual(payload["files"][0]["reason"], "no window")
        self.assertFalse(payload["files"][0]["window_found"])
        self.assertEqual(backend.terminated, [item["path"]])

    def test_open_failure_is_no_window(self):
        workspace, samples = self.make_workspace()
        item = [s for s in samples if s["id"] == "txt"][0]
        backend = FakeBackend(workspace, self.pictures(), open_rc=6)
        payload, code = M.run_suite([item], workspace, {"seconds": 30, "keep_pictures": None},
                                    backend)
        self.assertEqual(code, 1)
        self.assertIn("no window (fz-open exit 6)", payload["files"][0]["reason"])

    def test_time_limit_marks_remaining_not_run(self):
        workspace, samples = self.make_workspace()
        items = [s for s in samples if s["id"] in ("txt", "md", "json")]
        backend = FakeBackend(workspace, self.pictures(), advance_open=2.0, advance_after=1)
        payload, code = M.run_suite(items, workspace, {"seconds": 3.0, "keep_pictures": None},
                                    backend)
        self.assertEqual(code, 1)
        self.assertEqual(payload["result"], "FAIL")
        self.assertIn("time limit 3 s reached", payload["reason"])
        self.assertEqual(payload["files"][0]["verdict"], "pass")
        self.assertEqual(payload["files"][1]["verdict"], "not run")
        self.assertEqual(payload["files"][2]["verdict"], "not run")
        self.assertIn("not run: " + items[1]["name"], payload["reason"])

    def test_keep_pictures_saves_before_and_after(self):
        workspace, samples = self.make_workspace()
        item = [s for s in samples if s["id"] == "txt"][0]
        keep = Path(workspace) / "kept"
        backend = FakeBackend(workspace, self.pictures())
        payload, code = M.run_suite([item], workspace, {"seconds": 30,
                                                        "keep_pictures": str(keep)}, backend)
        self.assertEqual(code, 0)
        self.assertTrue((keep / "txt-before.png").is_file())
        self.assertTrue((keep / "txt-after.png").is_file())
        self.assertEqual([p.name for p in Path(workspace).glob("before-*.png")], [])
        self.assertEqual([p.name for p in Path(workspace).glob("after-*.png")], [])

    def test_command_line_parse_and_errors(self):
        opts = M.parse_args(["--json", "--seconds", "5", "--only", "png,txt",
                             "--keep-pictures", "pics"])
        self.assertEqual(opts["seconds"], 5.0)
        self.assertEqual(opts["only"], ["png", "txt"])
        self.assertTrue(opts["json"])
        self.assertEqual(opts["keep_pictures"], "pics")
        with self.assertRaises(M.UsageError):
            M.parse_args(["--seconds", "0"])
        with self.assertRaises(M.UsageError):
            M.parse_args(["--only", "nope"])
        with self.assertRaises(M.UsageError):
            M.parse_args(["--bogus"])
        out = io.StringIO()
        import contextlib
        with contextlib.redirect_stdout(out):
            code = M.main(["--list"])
        self.assertEqual(code, 0)
        self.assertIn("epub", out.getvalue())
        self.assertIn("targz", out.getvalue())

    def test_main_json_pass_and_workspace_removed(self):
        before = M.encode_png(160, 120, solid(160, 120, (30, 30, 30)).rgb)
        after = M.encode_png(160, 120, M.quadrant_rgb(160, 120))
        captured = {}
        real_geteuid = getattr(os, "geteuid", None)
        old = (M.desktop_env, M.shutil.which, M.RealBackend,
               getattr(M, "reexec_as_user", None))
        def fake_backend(tools, env, workspace, token, _shot_seconds):
            captured["workspace"] = workspace
            return FakeBackend(workspace, [before, after])
        M.desktop_env = lambda base=None: {"DISPLAY": ":0"}
        M.shutil.which = lambda name: "/fake/" + name
        M.RealBackend = fake_backend
        if hasattr(M, "reexec_as_user"):
            M.reexec_as_user = lambda argv: True
        try:
            import contextlib
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = M.main(["--json", "--only", "txt"])
        finally:
            M.desktop_env, M.shutil.which, M.RealBackend = old[0], old[1], old[2]
            if old[3] is not None:
                M.reexec_as_user = old[3]
        self.assertEqual(code, 0)
        data = json.loads(out.getvalue())
        self.assertEqual(data["result"], "PASS")
        self.assertTrue(data["files"][0]["name"].endswith("-txt.txt"))
        self.assertFalse(Path(captured["workspace"]).exists())

    def test_main_skip_reasons(self):
        old_env = M.desktop_env
        old_which = M.shutil.which
        old_reexec = getattr(M, "reexec_as_user", None)
        if old_reexec is not None:
            M.reexec_as_user = lambda argv: True
        try:
            M.desktop_env = lambda base=None: None
            out = io.StringIO()
            import contextlib
            with contextlib.redirect_stdout(out):
                code = M.main(["--json", "--only", "txt"])
            self.assertEqual(code, 3)
            self.assertEqual(json.loads(out.getvalue())["result"], "SKIP")
            self.assertIn("desktop session", json.loads(out.getvalue())["reason"])
            M.desktop_env = lambda base=None: {"DISPLAY": ":0"}
            M.shutil.which = lambda name: None
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = M.main(["--json", "--only", "txt"])
            self.assertEqual(code, 3)
            self.assertIn("screenshot tool", json.loads(out.getvalue())["reason"])
        finally:
            M.desktop_env, M.shutil.which = old_env, old_which
            if old_reexec is not None:
                M.reexec_as_user = old_reexec

    def test_real_backend_commands_and_screenshot_cleanup(self):
        workspace, _samples = self.make_workspace()
        backend = M.RealBackend({"spectacle": "/usr/bin/spectacle", "fz_open": "/usr/local/bin/fz-open"},
                                {"DISPLAY": ":0"}, workspace, "tok")
        calls = []
        png = M.encode_png(2, 1, bytes((255, 0, 0, 0, 255, 0)))

        def fake_run(argv, timeout=20, capture=False, env=None):
            calls.append((list(argv), dict(env or {})))
            if argv[0] == "/usr/bin/spectacle":
                with open(argv[-1], "wb") as fh:
                    fh.write(png)
            return 0, ""

        backend.run = fake_run
        path = os.path.join(workspace, "shot.png")
        data = backend.screenshot(path)
        self.assertEqual(data, png)
        self.assertEqual(calls[0][0], ["/usr/bin/spectacle", "-b", "-n", "-f", "-o", path])
        self.assertFalse(os.path.exists(path))
        self.assertEqual(backend.open_file("/tmp/sample.txt"), 0)
        argv, env = calls[-1]
        self.assertEqual(argv, ["/usr/local/bin/fz-open", "/tmp/sample.txt"])
        self.assertEqual(env["FZ_OPEN_NOLOG"], "1")

    def test_real_backend_screenshot_failure_raises(self):
        workspace, _samples = self.make_workspace()
        backend = M.RealBackend({"spectacle": "/usr/bin/spectacle"}, {"DISPLAY": ":0"},
                                workspace, "tok2")
        backend.run = lambda argv, timeout=20, capture=False, env=None: (1, "boom")
        path = os.path.join(workspace, "shot.png")
        with self.assertRaises(M.ScreenshotError):
            backend.screenshot(path)
        self.assertFalse(os.path.exists(path))

    def test_picture_from_the_display_driver_when_spectacle_saves_nothing(self):
        workspace, _samples = self.make_workspace()
        backend = M.RealBackend({"spectacle": "/usr/bin/spectacle", "fz_screen": "/usr/local/sbin/fz-screen"}, {}, workspace, "tok3")
        spectacle, driver = [], []
        backend.run = lambda argv, timeout=20, capture=False, env=None: (spectacle.append(argv), (0, ""))[1]
        old = M.subprocess.run

        def fake(argv, **_kw):
            driver.append(argv)
            return M.subprocess.CompletedProcess(argv, 0, b"PNG", b"")
        M.subprocess.run = fake
        try:
            path = os.path.join(workspace, "shot.png")
            self.assertEqual([backend.screenshot(path), backend.screenshot(path)], [b"PNG", b"PNG"])
        finally:
            M.subprocess.run = old
        self.assertEqual(len(spectacle), 1)   # not tried again once it saved nothing
        self.assertEqual(driver, [["sudo", "-n", "/usr/local/sbin/fz-screen", "-"]] * 2)
        self.assertIn("spectacle wrote no picture", backend.picture_tool)


if __name__ == "__main__":
    unittest.main()
