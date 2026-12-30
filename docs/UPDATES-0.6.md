# FroodzOS 0.6 signed updates (first working part)

This is the design and safety contract for the two-copy update path.  It is the
first working part of 0.6 Pershing, not a finished release or repository service.

## Slots and state

- Slot A is the existing boot partition, label `KESTREL_A64`.  It keeps
  `/EFI/BOOT/BOOTAA64.EFI`, `/boot/grub/grub.cfg`, `/boot/grub/grubenv` and
  fonts; updates never replace those files.
- Slot B is a separate partition on the SAME physical disk, label `FROODZ_B`.
  It has the same system tree as slot A: `/EFI/Linux/*.efi` and
  `/froodzos/aarch64/airootfs.sfs` (the system directory with the root image).
- State lives only in slot A's `boot/grub/grubenv` (1024 bytes):
  `fz_slot=a|b` is the known-good default slot; `fz_try=a|b` is a one-shot
  trial slot.  Missing `fz_slot` means slot A.  A missing `FROODZ_B`
  partition always means slot A.
- Every FroodzOS menu entry calls `fz_pick_slot`: a set `fz_try` is cleared and
  saved, then that slot starts once.  If it cannot be saved, `fz_slot` starts,
  so a broken copy is never tried twice.  Windows and the firmware menu leave
  the trial untouched.
- The running system sees its slot from the label of the mounted boot source.
  A boot from a tried slot marks it good only after the desktop is up: the
  unit `fz-update-mark-good.service` runs `fz-update mark-good --wait-desktop`,
  which needs KWin and Plasma running for 60 s without a gap.  It sets `fz_slot` to the running
  slot only when the running slot differs from the effective `fz_slot` (the
  tried case).  Otherwise it changes nothing.  If the desktop never starts,
  `fz_try` was already cleared by the menu, so the next start uses the old
  `fz_slot` again.  The unit is installed but not enabled by default; the
  image build that uses `--slots` enables it explicitly.
- `fz-update rollback --yes` sets the one-shot `fz_try` to the other slot
  (the previous copy) after checking that the other slot has a system tree.

## Update folder, manifest and signature

An update is a folder containing `manifest.json`, `manifest.sig` and the update
files at the same relative target paths, for example:

    manifest.json
    manifest.sig
    EFI/Linux/froodzos-next.efi
    froodzos/aarch64/airootfs.sfs

`manifest.json` is ASCII JSON with these keys:

- `version`: update version (same form as `VERSION_ID`, e.g. `0.6.0-alpha.1`)
- `build_id`: build identifier string
- `min_version`: minimum installed version allowed to apply it
- `files`: non-empty list of `{ "target": "relative/path", "size": N,
  "sha256": "64 lowercase hex" }`

Allowed target folders are only `EFI/Linux/` and `froodzos/`.  Absolute paths,
`..`, `.`, empty components, backslashes, drive letters, duplicate targets
(also differing only by case, because the slots are FAT) and paths outside
those folders are refused.  A manifest must hold a
complete system (`airootfs.sfs` and `froodzos-next.efi`).  Limits: at most 64 files, each up to 4294967295
bytes (FAT32 limit) and 6 GiB total.

`manifest.sig` is a detached Ed25519 signature over the exact bytes of
`manifest.json`, made with OpenSSL, for example:

    openssl pkeyutl -sign -inkey update.key -rawin -in manifest.json -out manifest.sig
    openssl pkeyutl -verify -pubin -inkey update.pub -rawin -in manifest.json -sigfile manifest.sig

The public key is `/etc/froodzos/update.pub` in the root image.  The shipped
file is a documented placeholder that contains no key: every update is refused
with `no update key in this image`.  No real key is stored in this repository;
tests create throw-away keys in temporary folders only.

Version rules: a manifest version older than the running version is refused
unless `--allow-older` is given by hand.  A running version older than
`min_version` is always refused.

## Commands

- `fz-update status`: show running slot, `fz_slot`, `fz_try`, both slot trees
  and slot records, and whether an update key is present.
- `fz-update verify DIR`: check signature, manifest rules, version rules and
  the size/SHA-256 of every source file; writes nothing.
- `fz-update apply DIR --yes`: verify as above, then update the unused slot.
  It refuses while the running slot is itself still on trial.  A leftover
  `fz_try` is cleared and the old slot record removed before the first write.
  Order: verify signature; manifest rules; hash every source file; write each
  target to a temporary name in the unused slot; fsync; read back and compare
  SHA-256; rename; write the slot record (`fz-slot.json`) last; only then write
  `fz_try=<target>` to slot A's grubenv.  The slot in use is never written
  (its system files are untouched); only the slot A grubenv state changes.
- `fz-update mark-good`: set `fz_slot` to the running slot only for a tried
  slot; no write when the running slot is already the known-good slot.
- `fz-update rollback --yes`: write `fz_try=<other slot>` after checking the
  other slot holds a system tree.
- `apply` and `rollback` need `--yes`; without it they change nothing.
- The target partition must be on the same disk as the running stick and have
  the exact label of the target slot (`FROODZ_B` for slot B, `KESTREL_A64`
  for slot A when running from B).  Internal disks (and any other disk) are
  refused even with the right label.  The `FROODZ_PERSIST` partition is never
  searched, mounted or written by this tool.

## What happens if power fails at step N

Steps below are the write steps of `apply`; all happen after signature,
manifest and source-hash checks pass.  The old slot is the default until the
final `fz_try` write commits the trial.

| N | What was being written | State after power returns | What starts |
|---|---|---|---|
| 1 | temporary file for a target, before data is complete | target has a partial temp file; old slot and old `fz_try` unchanged | old slot (`fz_slot`) |
| 2 | temporary file data, flushed but not fsynced | target temp may be short or stale; final target name untouched | old slot |
| 3 | temporary file fsync done | target temp complete, final target name untouched | old slot |
| 4 | read-back hash check of temp | temp only; mismatch cleans temp or leaves it for retry | old slot |
| 5 | rename of one target file | target slot may hold some new files and some old; no slot record yet; `fz_try` unset | old slot |
| 6 | later target files (same as 1-5) | target slot partially or fully replaced; old slot intact | old slot |
| 7 | slot record `fz-slot.json` temp / rename | target slot complete but not committed; `fz_try` unset | old slot |
| 8 | `fz_try` in grubenv (1024 bytes in place, no folder change) | old values or complete new `fz_try`; a damaged block counts as empty: slot A | a complete slot in every case |
| 9 | after `fz_try` is saved | all target files, hashes, fsync and slot record are complete; old slot still intact | new slot as a trial; fallback to old slot if it fails |

A power cut during any step leaves the old slot's system files intact and
usable.  The next apply overwrites stale temp files.

## Code notes from reading the existing tree

- `fz_diag.grubenv_path()` is based on `/run/archiso/bootmnt`; when slot B is
  running that is the `FROODZ_B` partition, while the design keeps grubenv on
  slot A only.  `fz-update` therefore finds slot A by exact label and reads or
  writes `KESTREL_A64/boot/grub/grubenv`, using `fz_diag` encode/decode helpers.
- `make-usb-image.sh` currently creates only one FAT32 partition
  (`KESTREL_A64`); it does not create or populate `FROODZ_B`.  The update tool
  refuses to apply until that partition exists on the stick disk.
- `build-candidate.sh` does not pass `--slots` to `make-menu-release.py`
  (the option is off by default so existing images stay byte for byte the
  same); wiring the slot menu into a build is a separate build step.
- `fz-update-mark-good.service` is installed by `build-root.sh` but not
  enabled there, as required; an image that uses the slot menu must enable it.
