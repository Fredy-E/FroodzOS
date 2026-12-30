# fz-open — Open Anything

`fz-open` picks the right viewer, helper or compatibility layer for a file and starts it. It never
executes the selected file as a program. The desktop entry **Open Anything** and the Dolphin
right-click action **Open with Open Anything** both call it, and the command line is:

```sh
fz-open [--explain] [--dry-run] [--json] [--gui] [--yes] FILE...
```

The kind is detected from magic bytes first, then the extension, then `file --mime-type -b` or
`xdg-mime query filetype`. With several files, files that share a handler are started together in
one process; Windows and Android files are run one at a time because `fz-wine-run --confirm` asks
first. A directory opens in Dolphin.

## Categories

| Kind | Examples | Handler |
| --- | --- | --- |
| windows | `.exe` `.msi` `.lnk` `.bat` `.cmd`, PE `MZ` header | `fz-wine-run --confirm` |
| android | `.apk`, ZIP with `AndroidManifest.xml` | `fz-wine-run --confirm` (Waydroid) |
| appimage | `.AppImage`, ELF `AI\x02` header | hint only, never started |
| deb / rpm | `.deb` `.rpm` with package magic | hint only: Debian add-on / distrobox |
| flatpak | `.flatpak` `.flatpakref` `.flatpakrepo` | `flatpak install --user --from` |
| archive | ZIP, 7z, RAR, tar, gz, xz, zst, bz2, cab, cpio | `ark`, else extract with `bsdtar`/`7z`/`unar` |
| disk image | `.iso` `.img` `.vhd(x)` `.vmdk` `.qcow2`, `CD001` | `fz-mount-image` |
| document | `.odt` `.ods` `.odp` `.docx` `.xlsx` `.pptx` `.doc` `.rtf` `.csv` | `libreoffice` when installed, else Microsoft 365 for the web (`fz-webapp m365`; you upload the file there) |
| pdf/ebook | `.pdf` `.epub` `.djvu` | `okular` |
| image | PNG, JPEG, GIF, WebP, SVG, … | `gwenview` |
| audio/video | MP3, FLAC, OGG, WAV, MP4, MKV, … | `vlc` (then `haruna`) |
| text/source | `.txt` `.md` `.json` `.log` `.py` `.sh` `.conf` … | `kwrite` (then `kate`) |
| web | `.html` `.htm` `.url` `.webloc` | `xdg-open` |
| unknown | anything not recognised | `xdg-open`, or a description and exit 5 |

Archives are extracted to `~/Extracted/<name>` only when Ark is missing. An existing name gets a
numeric suffix (`<name>-2`, `<name>-3`, …); nothing is overwritten.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | a handler was started (or, with `--explain`/`--json`, the report was produced) |
| 2 | usage error |
| 3 | missing or unreadable file |
| 4 | refusing to run as root |
| 5 | no installed handler |
| 6 | a handler failed to start |
| 8 | hint only: the file was not started (AppImage, deb, rpm, missing Flatpak) |

`--explain` prints the path, the detected kind and how it was detected, the chosen command,
installed alternatives and any refusal. `--json` prints the same as one JSON object. `--dry-run`
prints the command that would run. None of the three starts a process.

Each handled file is appended as one JSON line to `~/.local/state/fz-open/runs.jsonl` (path, kind,
handler, return code). Set `FZ_OPEN_NOLOG=1` to disable it. `FZ_OPEN_HOME` overrides `HOME` and
`FZ_OPEN_PATH` overrides the search path, which is useful in tests.

## Adding a handler

Handlers are data near the top of `/usr/local/bin/fz-open`:

```python
CATEGORIES = {
    "image": [(["gwenview", "{files}"], False), (["xdg-open", "{file}"], False)],
    ...
}
```

Use `{file}` for a one-file command or `{files}` to pass a whole group. The second item is `True`
for an interactive handler that must stay attached (a confirmation prompt). The first installed
program in the list wins; add alternatives lower in the list. To support a new extension or magic
signature, add it to `EXTENSIONS` or `kind_from_magic()`. To add a refusal with instructions,
return the kind from classification and put its text in `HINTS`.

## Test

`fz-open-test` proves that opening a file really shows it: a window with no visible content
fails. It creates small sample files at run time in a private temporary folder of the live user
(PNG, BMP, SVG, PDF, plain text, Markdown, HTML, JSON, CSV, ZIP, tar.gz, WAV and an EPUB), opens
each one through `fz-open`, waits for a new window whose title contains the unique sample name
(or a new process holding the file open), takes a screen picture with `spectacle` and judges it
in plain Python. Image, SVG and PDF samples must show large red, green, blue and yellow fields;
the other samples must show enough varied pixels in the area that changed since the picture
taken before opening. A blank or single-colour window fails. Windows are then closed politely
through a temporary KWin script, and only processes started by the test are ended if needed.
Window titles are read from the user journal after a temporary KWin script, loaded through
`busctl --user`; both `spectacle` and `busctl` are in the image.

```sh
fz-open-test [--json] [--seconds N] [--only a,b] [--list] [--keep-pictures DIR]
```

`--json` prints one JSON object with `result`, `reason` and `files` (`name`, `kind`, `handler`,
`window_found`, `verdict` and `seconds`). `--seconds N` is the overall limit (default 240); when
it runs out the remaining files are marked not run and the result is FAIL. `--only a,b` picks
sample ids (`png`, `bmp`, `svg`, `pdf`, `txt`, `md`, `html`, `json`, `zip`, `targz`, `wav`,
`epub`), `--list` prints them, and `--keep-pictures DIR` copies the before and after pictures
there. Exit codes: 0 PASS, 1 FAIL, 2 usage, 3 SKIP (no desktop session or no usable screenshot
tool). It may run as root, reaching the live user's session through `runuser`, or as the live
user. It never opens Windows, Android, AppImage or package files, never uses the network,
changes no setting or default application, leaves no files behind, and leaves windows that were
open before untouched. Screenshots stay in memory or the private folder and are deleted unless
`--keep-pictures` is given. The reason line is short, for example:
`11 of 12 shown; not shown: fz-open-test-a1b2c3d4-epub.epub (no window)`.
