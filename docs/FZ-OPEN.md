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
