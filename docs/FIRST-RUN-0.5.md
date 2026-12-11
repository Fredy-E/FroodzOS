# First-run help in 0.5

The 0.5 workflow row in [releases/BETA-CRITERIA.md](releases/BETA-CRITERIA.md) asks for first-run
help, alongside the update/data-loss and partial-upgrade warnings. `fz-help` already prints those
warnings, but nothing showed it at the first desktop login. Since this change that screen exists as
a KDE autostart entry.

## What runs

At the first Plasma login, `etc/xdg/autostart/fz-first-run-help.desktop` starts
`usr/local/lib/fz-first-run-help/fz-first-run-help`. The helper writes the marker
`$XDG_STATE_HOME/froodzos/first-run-help`, defaulting to `~/.local/state/froodzos/first-run-help`,
and opens `fz-help` in Konsole with `--hold`, so the command list and its warnings stay on screen
after `fz-help` exits. Konsole is already in the image; no package is added.

The guard is per user. A later login finds the marker and exits without a window. `fz-help` itself
is unchanged and can still be run by hand at any time. If Konsole is missing, the helper leaves the
marker unset and tells the log to run `fz-help` by hand.

## Persistence caveat

The marker only helps while it survives. Without the keep-files boot entry (`fz_persist=1`) the
live home directory is in RAM: the marker then lasts for that session only, and the help appears
again after the next power-on. With the keep-files entry the home is on `FROODZ_PERSIST`, so the
help appears once per persistent home.

## Showing it again

```
rm ~/.local/state/froodzos/first-run-help
```

The next login shows it again; the helper can also be run directly from a terminal.

## Tests and status

`tests/test_fz_first_run_help.py` checks the desktop entry, the build install (helper 755, entry
644, both in the overlay list), one window across two runs, the `XDG_STATE_HOME` override and the
missing-Konsole case. `tests/test_fz_help.py` keeps checking the command list and the warning text.

This is code and unit tests only. Nothing here was run on a real desktop or in a 0.5 image, and the
0.5 support-matrix row stays "code only" until a candidate shows the window in a B1/B2 session.
