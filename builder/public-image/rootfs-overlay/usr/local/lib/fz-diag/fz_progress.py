# SPDX-License-Identifier: GPL-2.0-or-later
"""A moving progress bar for the hands-off laptop test, so that a working laptop does not look like a frozen one.

The test (fz-04-all) keeps its current step in a small file under /run.  The bar is drawn from that file, twice a second:
on a text screen on the bottom line, which the scrolling text above never reaches, and on the desktop in a small window
(fz-04-all --watch).  Nothing here decides anything about the test, and every error only means "no bar".

What it shows is honest: the moving parts stop when the system stops, the window says so when the test's process is gone,
and a step that takes longer than usual is shown as that instead of as finished.
"""
import json
import os
import shutil
import sys
import threading
import time

STATE_PATH = os.environ.get("FZ_PROGRESS_STATE", "/run/fz-04-all-progress.json")
FRAME_S = 0.5
SPINNER = "|/-\\"


def write_step(step, steps, label, expected_s, path=None, clock=time.monotonic):
    """Record the step that starts now.  Returns False when it cannot be written (then there is just no bar)."""
    path = path or STATE_PATH
    temp = "%s.%d" % (path, os.getpid())
    try:
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump({"step": step, "steps": steps, "label": label, "expected_s": max(1.0, float(expected_s)),
                       "began": clock(), "pid": os.getpid()}, handle)
        os.chmod(temp, 0o644)      # the desktop user's window reads it
        os.replace(temp, path)
        return True
    except OSError:
        return False


def read_step(path=None):
    try:
        with open(path or STATE_PATH, encoding="utf-8") as handle:
            data = json.load(handle)
        return {"step": int(data["step"]), "steps": int(data["steps"]), "label": str(data["label"]),
                "expected_s": max(1.0, float(data["expected_s"])), "began": float(data["began"]), "pid": int(data["pid"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def clear_step(path=None):
    try:
        os.unlink(path or STATE_PATH)
    except OSError:
        pass


def clock_text(seconds):
    seconds = max(0, int(seconds))
    return "%d:%02d" % (seconds // 60, seconds % 60)


def bar(fraction, frame, width):
    """[=====>   ] with one brighter mark that runs through the whole bar, so that it moves even in a slow step."""
    done = int(max(0.0, min(1.0, fraction)) * width)
    cells = ["="] * done + [" "] * (width - done)
    if done < width:
        cells[done] = ">"
    if width:
        spot = frame % width
        cells[spot] = "#" if spot < done else "."
    return "[" + "".join(cells) + "]"


def render(data, frame, columns, now):
    """One line of at most columns - 1 characters (a full line would make some terminals wrap)."""
    elapsed = max(0.0, now - data["began"])
    expected = data["expected_s"]
    late = elapsed > expected
    percent = 99 if late else min(99, int(100 * elapsed / expected))
    head = "%s Step %d of %d: %s " % (SPINNER[frame % len(SPINNER)], data["step"], data["steps"], data["label"])
    tail = " %2d%% %s of about %s" % (percent, clock_text(elapsed), clock_text(expected))
    if late:
        tail += ", taking longer than usual"
    room = columns - 1 - len(head) - len(tail) - 2
    if room < 5:
        return (head.rstrip() + tail)[:max(0, columns - 1)]
    return head + bar(percent / 100.0, frame, min(room, 40)) + tail


class ScreenBar:
    """The bar on the bottom line of a text screen; everything else keeps scrolling above it."""

    def __init__(self, path, state_path=None, frame_s=FRAME_S, clock=time.monotonic):
        self.path = path
        self.state_path = state_path
        self.frame_s = frame_s
        self.clock = clock
        self.fd = None
        self.size = None
        self.thread = None
        self.stopping = threading.Event()

    def start(self):
        """True when the bar runs; False (and nothing changed) when this is not a usable text screen."""
        try:
            fd = os.open(self.path, os.O_WRONLY | getattr(os, "O_NOCTTY", 0))
        except OSError:
            return False
        try:
            if not os.isatty(fd) or os.get_terminal_size(fd).lines < 5:
                raise OSError("not a usable text screen")
        except OSError:
            os.close(fd)
            return False
        self.fd = fd
        self.thread = threading.Thread(target=self._run, name="fz-progress", daemon=True)
        self.thread.start()
        return True

    def _write(self, text):
        os.write(self.fd, text.encode("ascii", "replace"))

    def _reserve(self, size):
        """Keep the last line out of the scrolling area.  The cursor is saved, because setting the area moves it."""
        self._write("\n\0337\033[1;%dr\0338\033[1A" % (size.lines - 1))
        self.size = size

    def _run(self):
        frame = 0
        try:
            while not self.stopping.is_set():
                size = os.get_terminal_size(self.fd)
                if size != self.size:
                    self._reserve(size)
                data = read_step(self.state_path)
                line = render(data, frame, size.columns, self.clock()) if data else ""
                self._write("\0337\033[%d;1H\033[2K\033[7m%s\033[0m\0338" % (size.lines, line))
                frame += 1
                self.stopping.wait(self.frame_s)
        except (OSError, ValueError):
            pass    # the screen went away: the test does not care

    def stop(self):
        """Give the whole screen back."""
        if self.fd is None:
            return
        self.stopping.set()
        self.thread.join(5)
        try:
            if self.size is not None:
                self._write("\0337\033[r\033[%d;1H\033[2K\0338" % self.size.lines)
        except OSError:
            pass
        os.close(self.fd)
        self.fd = None


def process_alive(pid):
    return os.path.isdir("/proc/%d" % pid)


def watch(out=None, state_path=None, sleep=time.sleep, clock=time.monotonic, alive=process_alive, grace_s=10):
    """The desktop window: draw the bar until the test ends or its process is gone."""
    out = out or sys.stdout
    frame = 0
    missing = 0
    out.write("\033[2J\033[H\033[?25lFroodzOS laptop test\n\nThe test runs by itself. Please leave the laptop alone and keep the "
              "charger in.\nWhile the bar moves, the system is working. If it stands still for a minute, the system hangs.\n"
              "Closing this window does not stop the test.\n\n")
    try:
        while True:
            data = read_step(state_path)
            if data is not None and alive(data["pid"]):
                missing = 0
                columns = shutil.get_terminal_size((80, 24)).columns
                out.write("\r\033[2K" + render(data, frame, columns, clock()))
                out.flush()
            else:
                missing += 1
                if missing * FRAME_S >= grace_s:
                    out.write("\r\033[2K" + "The test is not running any more. The reports are on the stick.\n")
                    out.flush()
                    return 0
            frame += 1
            sleep(FRAME_S)
    except (KeyboardInterrupt, OSError, ValueError):
        return 0
    finally:
        try:
            out.write("\033[?25h")
            out.flush()
        except (OSError, ValueError):
            pass
