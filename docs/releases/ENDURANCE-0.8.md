# FroodzOS 0.8 endurance goals

The 0.8 endurance goals are:

- 20 sleep cycles.
- One 45-minute load run that stays below 85 C. Met by the test image d10 on 2026-12-31: 83.6 C at most.
- 10 clean starts in a row.
- Two kernel updates and one undone update.

## How a boot is counted

The tool reads each `Logs/boot-<id>/` folder. Reports found means the
`fz-*.json` report files in that boot folder. Counts are the totals from
those reports.

A boot is clean only when all three are true:

- It has a report with 0 failures.
- Its journal (`03-userspace-journal.log`) has no kernel fault line:
  Oops, BUG:, Internal error, hung task or panic.
- The journal is present.

Otherwise the boot is `not clean` or `unknown`, with the reason shown.
An unknown boot never counts as clean. Kernel command lines, DRM panic
messages and Android init lines are not treated as kernel faults.

The same boot id in two evidence folders counts once. The 10 clean starts
goal is ordered by the recorded report time. A not-clean or unknown boot
breaks the row, and so does a change to another image or an unrecorded image name.
The tool does not use folder order.

The load goal uses the recorded `load.minutes` and `load.max_c` values in
the report: at least 45 minutes, a completed run, and `max_c` below 85 C.
The highest temperature shown is the recorded report value, not a value
calculated again from thermal samples.

Updates are counted from `Logs/update-history.jsonl`, which `fz-update` writes. A kernel update counts when the new copy came up in a later
start, was marked good, and runs another kernel than before. An undone update counts when the other copy came up after a rollback, or when a
new copy did not come up and the old one did. Broken lines are skipped and their number is shown.

## How to run it

```
python -B tools/endurance-report.py FOLDER [FOLDER...] [--json]
```

For example, pass the stored evidence folders as arguments. The tool is
read-only, uses only the Python standard library and writes no files.
It exits 0 when the report is made and 2 for bad input.

## What cannot be counted yet

Sleep cycles have no evidence format yet; that goal always says `unknown`.

A start that stopped before it could write a log is not in the files, so the tool cannot see it. Compare the number of boots in the
report with the number of starts that were asked for.
