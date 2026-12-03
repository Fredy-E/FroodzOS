# FroodzOS 0.3 Hellcat — ARM64 Alpha (`0.3.0-alpha.1`, Lenovo 83N3 only) — DRAFT

> **Draft of 2026-12-03. Nothing is released.** Items marked *TO FILL* have no value yet. Do not publish this file as release notes
> before the owner has authorised the release (`POLICY.md`, gate 6).

**An alpha for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on other machines.
It is a live system that runs from a USB stick. The internal disk is visible to it, **read-only**; nothing in this image writes to it.
Build id: *TO FILL*.

> **⚠️ Security warning: "keep files" trusts any drive labelled `FROODZ_PERSIST`.** The "keep files" boot entry (and the option
> `fz_persist=1`) takes a partition with that label from **any attached drive** and trusts what is on it. Before starting that entry,
> unplug every drive you did not prepare yourself, and do not boot a FroodzOS stick that has been in someone else's hands. A fix is
> planned with the basic security work for 0.9 to 1.0.

## What changes since `0.2.0-alpha.2`
- **Windows programs start much faster.** The image carries one shared set of Windows files; a program's folder keeps only its own
  changes instead of a full copy of about 950 MB. Measured once on the laptop with a test build (7-Zip): first program ever
  23 s, a further program 4 s, a start under 1 s, first start after a restart 1 to 21 s.
- A program installed with an installer runs in the installer's folder and keeps what the installer wrote to the registry.
- A program that shares the Windows files can run **once at a time**; a second start is refused with a message.
- `fz-accept` installs and runs two pinned Windows test programs, checks them again after a restart, and removes them.
- The USB log service gets more time to stop. The screen recorder (record mode) starts no new capture and leaves its
  backlog once told to stop.

## Test results
*TO FILL* after the release candidate was tested: laptop (both `fz-accept` stages, release menu from a freshly written image),
emulator, builder. Emulator results are never hardware evidence.

## Supported, not supported, experimental
Proposed scope: `docs/releases/SUPPORT-MATRIX-0.3.md` (not yet accepted). The supported claim for Windows programs is limited to the
pinned 7-Zip test programs. Microsoft 365 sign-in: *TO FILL* (not tried yet).

## Known problems
- **The desktop user can become root without a password** (user `live`, password `live`). Run only software you trust.
- **The sandbox around Windows programs is containment, not a guarantee.** The network is open by default
  (`fz-wine-run --no-network` turns it off), and the display and sound servers are shared with the program.
- The shared Windows files in the image belong to the desktop user: a program you run **outside** `fz-wine-run` could change them
  until the next restart.
- No menu entry is made for an installed Windows program.
- Where nothing is kept across restarts, the first start of each Windows program still sets up a full copy of the Windows files.
- Left and right speakers are reversed on some boots; `fz-swap-lr` swaps them.
- Secure Boot must be off. KDE Wallet is off and the persistent partition is not encrypted.
- No in-place update.

The remaining sections (get it, keeping files, sound, firmware, legal, use at your own risk) follow the
[0.2.0-alpha.2 notes](RELEASE-NOTES-0.2.0-alpha.2-chaffee.md) and are completed at release.
