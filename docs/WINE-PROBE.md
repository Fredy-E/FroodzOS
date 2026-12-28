# Wine probe (`fz-wine-probe`)

`fz-wine-probe` installs, starts and checks a fixed list of 15 free Windows programs, one after the other, through
`fz-wine-run`, and writes one results table. It is for comparing a new Wine/FEX build with an earlier one on the
laptop: the tables are compared and the new one must be no worse. **The probe set has not yet run on the laptop.**

## What it does and does not do

- It uses only installers already in `--dir`; it never downloads a file and has no network code.
- Every installer and every launched program goes through `fz-wine-run`, so its sandbox, prefix, log and
  `runs.jsonl` record stay the same. The probe does not run Wine directly.
- It refuses to run as root.
- Each program has a time limit: 900 s for installation, the window check time from the table for GUI programs, and
  120 s for a version check. A hang or crash is recorded as `FAIL` and the next program still runs.
- Missing installer: `SKIP`. Wrong SHA-256: `FAIL`, and the installer is not started. A `-` hash in the table is
  reported as `hash not pinned` and skipped unless `--allow-unpinned` is given.
- It writes `results.json`, `results.tsv` and captured logs under `--out` (default: current directory).

## Commands

```
fz-wine-probe --dir DIR [--only id,...] [--out DIR] [--allow-unpinned]
fz-wine-probe --list
fz-wine-probe --compare OLD.json NEW.json
```

`--list` shows the 15 programs, their architecture, pinned state, licence and installer file name.
`--compare` ranks the statuses (`SKIP < FAIL < INSTALLED < STARTED < STAYED OPEN = ANSWERED`), prints every program that became
worse or better, and exits 1 if anything became worse; missing programs in the new table count as worse.

## The program table

`/usr/share/fz-wine-probe/programs.tsv` has 15 rows with these columns:

`id`, `name`, architecture, `version`, file name, official download URL, licence, `sha256`, silent-install
arguments, program to start, how it is checked.

The set covers ARM64 native (7-Zip, SumatraPDF, PuTTY, Notepad++, Python, VLC, LibreOffice MSI, Node.js), x64
through FEX (7-Zip, GIMP, Inkscape, Audacity), and x86 (7-Zip, WinSCP), plus EXE, MSI, Win32, .NET, Qt, GTK, office
and PDF programs. All are free/open-source software. Versions and URLs were checked on the official pages on
2026-12-28; the installer files themselves were not downloaded.

A SHA-256 is written only where the publisher states one or this repository already pinned it (`fz-accept` pins
7-Zip ARM64/x64 and SumatraPDF ARM64; the others come from official checksum pages). `7zip-x86` has `-` because
neither the publisher page nor this repository pins one.

The check column is either `window:<seconds>` or `version:<args>:<expected substring>`. A version check runs the
program itself and looks in its own output (the `fz-wine-run` log) for the expected text. A window check needs a
running desktop (`DISPLAY` or `WAYLAND_DISPLAY`); without one the result stops at `INSTALLED` and says the window
was not checked. With a desktop it starts the program, waits up to the table's seconds, and counts
`STAYED OPEN` only if the program is still running without Wine's `nodrv_CreateWindow` error (the same heuristic
`fz-accept` uses). It then stops the program.

## Statuses

- `SKIP`: installer missing, or hash not pinned and not allowed.
- `FAIL`: wrong hash, read error, install failure, timeout, missing installed program, crash or failed check.
- `INSTALLED`: installer succeeded and the program file exists, but no launch check was done (for example no
  desktop for a window check).
- `STARTED`: the program was launched and exited 0, but no window or matching version output was seen.
  **STARTED never claims that the program works.**
- `STAYED OPEN`: the program was still running after the check time without a display error. Nobody looked at the
  window: an error message that stays on the screen counts the same, so look at each program once by eye.
- `ANSWERED`: the program's own version output matched.

`results.tsv` columns: `id`, `name`, `arch`, `version`, `status`, `seconds`, `exit_code`, `log`, `detail`.
`results.json` also carries the tool name, time, input folder and per-program details. Each row has the total
seconds for that program, an exit code (install or check, blank when nothing ran) and a log path (fz-wine-run's
own log when present, otherwise the probe's captured output).

## Tested without Wine

The tests run against a fake `fz-wine-run` and cover a missing file, wrong hash, unpinned, allowed unpinned, version
output, stayed open, no display, no matching output (`STARTED`), install hang, install crash, and compare
worse/same/better. There is no Wine on the test machine; only the real laptop run can show whether the programs
themselves work.
