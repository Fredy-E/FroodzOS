# FroodzOS 0.6 signed updates (first working part)

This is the design and safety contract for the two-copy update path.  It is the first working part of 0.6 Pershing, not a finished release or repository service.

## Slots and state

- Slot A is the existing boot partition, label `KESTREL_A64`; it keeps `/EFI/BOOT/BOOTAA64.EFI`, `/boot/grub/grub.cfg`, `/boot/grub/grubenv` and fonts, which updates never replace.
- Slot B is a separate partition on the SAME physical disk, label `FROODZ_B`, with the same system tree: `/EFI/Linux/*.efi` and `/froodzos/aarch64/airootfs.sfs`.
- State lives only in slot A's `boot/grub/grubenv` (1024 bytes): `fz_slot=a|b` is the known-good default, `fz_try=a|b` a one-shot trial.  Missing `fz_slot` means A; a missing `FROODZ_B` always means A.
- Every FroodzOS menu entry calls `fz_pick_slot`: a set `fz_try` is cleared and saved, then that slot starts once; if it cannot be saved, `fz_slot` starts, so a broken copy is never tried twice.  Windows and the firmware menu leave the trial untouched.
- The running system sees its slot from the label of the mounted boot source.  A tried slot is marked good only after the desktop is up: `fz-update-mark-good.service` runs `fz-update mark-good --wait-desktop`, which needs KWin and Plasma running for 60 s without a gap; it sets `fz_slot` only when the running slot differs from the effective `fz_slot` (the tried case).  If the desktop never starts, `fz_try` was cleared by the menu, so the old `fz_slot` starts again.  The unit is installed but not enabled by default; a `--slots` image enables it.
- `fz-update rollback --yes` sets the one-shot `fz_try` to the other slot (the previous copy) after checking that the other slot has a system tree.

## Update folder, manifest and signature

An update is a folder with `manifest.json`, `manifest.sig` and the update files at the same relative target paths, for example:

    manifest.json
    manifest.sig
    EFI/Linux/froodzos-next.efi
    froodzos/aarch64/airootfs.sfs

`manifest.json` is ASCII JSON with these keys:

- `version`: update version (same form as `VERSION_ID`, e.g. `0.6.0-alpha.1`)
- `build_id`: build identifier string
- `min_version`: minimum installed version allowed to apply it
- `files`: non-empty list of `{ "target": "relative/path", "size": N, "sha256": "64 lowercase hex" }`

Allowed target folders are only `EFI/Linux/` and `froodzos/`.  Absolute paths, `..`, `.`, empty components, backslashes, drive letters, duplicate targets (also differing only by case, because the slots are FAT) and paths outside those folders are refused.  A manifest must hold a complete system (`airootfs.sfs` and `froodzos-next.efi`).  Limits: at most 64 files, each up to 4294967295 bytes (FAT32 limit) and 6 GiB total.

`manifest.sig` is a detached Ed25519 signature over the exact bytes of `manifest.json`, made with OpenSSL, for example:

    openssl pkeyutl -sign -inkey update.key -rawin -in manifest.json -out manifest.sig
    openssl pkeyutl -verify -pubin -inkey update.pub -rawin -in manifest.json -sigfile manifest.sig

The public key is `/etc/froodzos/update.pub` in the root image.  The shipped file is a documented placeholder that contains no key: every update is refused with `no update key in this image`.  No real key is stored in this repository; tests create throw-away keys in temporary folders only.  Version rules: a manifest version older than the running version is refused unless `--allow-older` is given by hand; a running version older than `min_version` is always refused.

## Building with the switch

Without the switch an image is built as before and has only `KESTREL_A64`.

- `FZ_SLOTS=1 CAND_COMMIT=... CAND_NAME=... CAND_BUILD_ID=... build-candidate.sh all` (or `root uki menu image`) passes `--slots` to `make-menu-release.py`, sets a suitable `FZ_SLOT_B_MIB` for `make-usb-image.sh` (system files plus 64 MiB), and passes `FZ_SLOTS=1` to `build-root.sh`, which enables `fz-update-mark-good.service`.  Resuming with `CAND_RESUME=1` refuses if the existing root and the menu or image stage disagree about `FZ_SLOTS`.
- `FZ_UPDATE_PUB=<file>` (only with `FZ_SLOTS=1`) puts that Ed25519 public key into the image in place of the placeholder and notes its SHA-256 in the build record.  A private key is refused.  Test images use a throw-away test key and are never published.
- `FZ_SLOT_B_MIB=<whole MiB> make-usb-image.sh ...` adds an empty FAT32 partition named and labelled `FROODZ_B` directly after `KESTREL_A64`, aligned to 1 MiB, with the GPT backup area kept free.  Sizes that are not whole numbers or are smaller than the image's system files plus 64 MiB are refused.  `FZ_SLOT_B_MIB` unset or 0 keeps the old image byte for byte.

## Making an update

Put the image's system files in a folder as `froodzos/aarch64/airootfs.sfs` and `EFI/Linux/*.efi` (including `froodzos-next.efi`), then run:

    tools/make-update.py --source IMAGE_TREE --out UPDATES/0.6.0 \
        --key /outside/repo/update.key --pub /outside/repo/update.pub \
        --version 0.6.0 --build-id BUILD_ID --min-version 0.4.0

The tool copies the files, writes `manifest.json`, signs `manifest.sig` with `openssl`, verifies its own result with the public key, and prints the file count, total size and version.  It refuses an existing output folder and a private key inside the repository or the output folder; it never creates, prints, copies or logs the private key.  On the stick, check with `fz-update verify DIR`, then apply with `fz-update apply DIR --yes`.

## The signing key

The owner still has to choose: where the update private key lives (offline medium, password manager, hardware token), whether it has a passphrase and how that is entered, and who can use it.  If the key is lost, no further updates can be signed for existing images; if it is stolen, an attacker can sign an update that every image with its public key accepts.  A second key could be introduced by shipping a new image whose `/etc/froodzos/update.pub` holds both public keys (or a new key), with `fz-update` changed to try a list; this is not implemented.  No real key is created or stored in this repository.

## Commands

- `fz-update status`: show running slot, `fz_slot`, `fz_try`, both slot trees and slot records, and whether an update key is present.
- `fz-update verify DIR`: check signature, manifest rules, version rules and the size/SHA-256 of every source file; writes nothing.
- `fz-update apply DIR --yes`: verify as above, then update the unused slot.  It refuses while the running slot is itself still on trial.  A leftover `fz_try` is cleared, then the old slot record and the old system files of the unused slot are removed before the first write, because a slot has no room for two systems.  Order: verify signature; manifest rules; hash every source file; check that the update fits (otherwise nothing is changed); clear the unused slot; write each target to a temporary name in the unused slot; fsync; read back and compare SHA-256; rename; write the slot record (`fz-slot.json`) last; only then write `fz_try=<target>` to slot A's grubenv.  The slot in use is never written (its system files are untouched); only the slot A grubenv state changes.
- `fz-update mark-good`: set `fz_slot` to the running slot only for a tried slot; no write when the running slot is already the known-good slot.
- `fz-update rollback --yes`: write `fz_try=<other slot>` after checking the other slot holds a system tree.
- `apply` and `rollback` need `--yes`; without it they change nothing.
- `apply`, `mark-good` and `rollback` run one at a time (`/run/fz-update.lock`): a second one waits up to 30 minutes, so the automatic `mark-good` after a start can never undo a choice made at the same moment.
- The target partition must be on the same disk as the running stick and have the exact label of the target slot (`FROODZ_B` for slot B, `KESTREL_A64` for slot A when running from B).  Internal disks (and any other disk) are refused even with the right label.  The `FROODZ_PERSIST` partition is never searched, mounted or written by this tool.

## Update history

`apply`, `rollback` and `mark-good` each add one line to `Logs/update-history.jsonl` on slot A, whichever copy runs: time, start number (boot id),
action, result, running slot, target slot and running kernel, for `apply` also version and build ID. An ordinary start writes nothing. Refusals
before the slots are opened (a bad signature, an older version) are not noted. If the line cannot be written, there is a warning and the result
of the command stays the same. The file stops at 1 MiB. `tools/endurance-report.py` counts it for the 0.8 goals.

## Copy A while copy B runs

The test request, archived requests, `FroodzOS-autorun`, `FroodzOS-addons`, `boot/grub/grubenv` and `boot/grub/grub.cfg` live on copy A.  `fz_diag.copy_a(write=False)` yields the running boot medium unchanged for any `archisolabel` other than `FROODZ_B` (copy A or a one-copy image), with no lock and no command.  When `FROODZ_B` runs it finds `KESTREL_A64` only on the SAME physical disk, refuses another disk, an internal disk or a missing copy A, and mounts copy A at `/run/froodzos/copy-a` (root only, read-only or read-write as asked) only for the context; it always syncs and unmounts again, also after an error.  The re-entrant process lock `fz_diag.stick_lock()` (`FZ_UPDATE_LOCK`, default `/run/fz-update.lock`) is shared with `fz-update` and `fz-update-cycle`; a `fz-update` subprocess is never started while it is held.  Android APKs are copied once per process from copy A into a private folder under `/run/froodzos` (refused above 300 MB) when B runs.  The autorun units no longer check the path on the running medium: the tools look for the request themselves and exit at once without one.

## What happens if power fails at step N

Steps below are the write steps of `apply`; all happen after signature, manifest and source-hash checks pass.  The old slot is the default until the final `fz_try` write commits the trial.

| N | What was being written | State after power returns | What starts |
|---|---|---|---|
| 0 | removal of the unused slot's old system | unused slot without record, partly or fully empty; no rollback until the next apply | old slot (`fz_slot`) |
| 1 | temporary file for a target, before data is complete | target has a partial temp file; old slot and old `fz_try` unchanged | old slot (`fz_slot`) |
| 2 | temporary file data, flushed but not fsynced | target temp may be short or stale; final target name untouched | old slot |
| 3 | temporary file fsync done | target temp complete, final target name untouched | old slot |
| 4 | read-back hash check of temp | temp only; mismatch cleans temp or leaves it for retry | old slot |
| 5 | rename of one target file | target slot holds some of the new files; no slot record yet; `fz_try` unset | old slot |
| 6 | later target files (same as 1-5) | target slot partially or fully replaced; old slot intact | old slot |
| 7 | slot record `fz-slot.json` temp / rename | target slot complete but not committed; `fz_try` unset | old slot |
| 8 | `fz_try` in grubenv (1024 bytes in place, no folder change) | old values or complete new `fz_try`; a damaged block counts as empty: slot A | a complete slot in every case |
| 9 | after `fz_try` is saved | all target files, hashes, fsync and slot record are complete; old slot still intact | new slot as a trial; fallback to old slot if it fails |

A power cut during any step leaves the old slot's system files intact and usable.  The next apply overwrites stale temp files.

## FROODZ_B and FROODZ_PERSIST

On the owner's test stick the persistent partition is P2 at byte offset 17180917760 (sector 33556480 = 16 GiB + 1 MiB).  An image of M MiB puts `KESTREL_A64` at sector 2048 and ends its filesystem at `(M-1)*2048`; `FROODZ_B` of B MiB starts at `(M-1)*2048` and ends at `(M-1+B)*2048`.  It fits before the fixed start when `(M-1+B)*2048 <= 33556480`, i.e. `M+B <= 16386` MiB.  Example: M=1584 and B=3200 give 4784 <= 16386, leaving 11602 MiB before `FROODZ_PERSIST`; the image build does not create, move or touch `FROODZ_PERSIST`.

## Code notes

- `fz_diag.copy_a()` and the grubenv/grub.cfg helpers find copy A (`KESTREL_A64`) without following copy B; `fz-update` still finds slot A through its own slot discovery and `SlotMounts`.
- `make-usb-image.sh` creates `FROODZ_B` only with `FZ_SLOT_B_MIB` set.  `build-candidate.sh` wires `--slots`, `FZ_SLOT_B_MIB` and `FZ_SLOTS=1` into the menu, image and root; `build-root.sh` enables `fz-update-mark-good.service` and `fz-update-cycle.service` only with `FZ_SLOTS=1`.  `tools/make-update.py` makes signed update folders and needs the `openssl` program.

## Update cycle on the laptop

`fz-update-cycle` runs the hands-off update proof on the real laptop: two signed updates in a row and one undone update, each with a restart. The state file is `FroodzOS-autorun/update-cycle.json` on copy A (`KESTREL_A64`), so both copies see it; the folders `update-1` and `update-2` live on a third partition of the same stick labelled `FZ_UPDATES` (FAT32), mounted read-only under `/run` while they are used.

- Start 1 (slot A): checks slots, the update key and both folders with `fz-update verify`; applies `update-1` to slot B; restarts.
- Start 2 (slot B, build of `update-1`): waits for the desktop, marks the slot good, applies `update-2` to slot A; restarts.
- Start 3 (slot A, build of `update-2`): marks the slot good, runs `fz-update rollback --yes`; restarts.
- Start 4 (slot B again, build of `update-1`): marks the slot good, writes the summary, clears the state and ends as asked (`windows`, `poweroff` or `stay`).

Every start writes its step into the state file before it acts. A step that was begun but not finished, a wrong slot or build id, a missing charger, a failed verify, apply, mark-good or rollback, a failed arming of the menu one-shot entry or the firmware one-time start, or a cycle older than 12 hours ends the cycle as FAIL: nothing more is applied, the summary is written, the state is cleared and the laptop ends as asked. Each start writes `Logs/boot-<id>/fz-update-cycle-<UTC>.json` and `.txt`; the last start's text report has one line each for update 1, update 2 and undo, with the kernels before and after.

From Windows: `tools/fz-stick-test.ps1 OneShot -Yes -Then windows -Restart -UpdateCycle`. The request field is `"update_cycle": true` and cannot be combined with load, recovery, gate05, fan_compare, android or extra. `fz-update-cycle.service` runs `fz-update-cycle --resume` only with `fz_test_autorun=1` on the kernel command line and exits at once when copy A has no state file.

What is NOT proven yet: the laptop run itself is still to come. `tests/test_fz_update_cycle.py` covers the state machine and its failure paths on a fake environment, and `builder/public-image/qemu-slots.py` covers the same update idea in QEMU, but no real laptop has run these four starts.
