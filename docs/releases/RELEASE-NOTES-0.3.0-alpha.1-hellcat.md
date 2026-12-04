# FroodzOS 0.3 Hellcat — ARM64 Alpha (`0.3.0-alpha.1`, Lenovo 83N3 only)

**An alpha for one laptop only:** the Lenovo IdeaPad Slim 3 15Q8X10 (83N3, Snapdragon X1-26-100). It will not boot on other machines.
It is a live system that runs from a USB stick. The internal disk is visible to it and set read-only; nothing in this image mounts it
writable (see Known problems). Build id `hellcat-public-alpha-20261203.2`, built from the source at commit `7fa664c`, which carries
the tag. The scope is `docs/releases/SUPPORT-MATRIX-0.3.md`.

> **⚠️ Security warning: "keep files" trusts any drive labelled `FROODZ_PERSIST`.**
>
> The "keep files" boot entry (and the option `fz_persist=1`) takes a partition with that label from **any attached drive** and
> trusts what is on it, including the home folder it brings. A drive that someone else prepared could therefore run programs with
> administrator rights. Before starting that entry, unplug every drive you did not prepare yourself, and do not boot a FroodzOS
> stick that has been in someone else's hands. A fix is planned with the basic security work for 0.9 to 1.0.

## What changes since `0.2.0-alpha.2`
- **Windows programs start much faster.** The image carries one shared set of Windows files; a program's folder keeps only its own
  changes instead of a full copy of about 950 MB. Measured on the laptop with this release (7-Zip, one run): installing the first
  program ever took 24 s and a further program 4 s; starting an installed program took under 1 s; the first start after a restart
  took 40 s (ARM64 build; 21 s in one run of an earlier test build) and 1 s (x64 build).
- A program installed with an installer now runs in the installer's folder, so what the installer wrote to the registry is kept.
  On the laptop this was run with the two pinned 7-Zip installers only (you supply them; they are not part of the image).
- A program that shares the Windows files can run **once at a time**; a second start is refused with a message.
- The launcher's small state files are replaced in one step, so a power cut cannot leave a program's setup marker empty, and two new
  programs starting at the same moment no longer share a temporary registry file.
- `fz-accept` installs and runs two pinned Windows test programs, checks them again after a restart, and removes them.
- The USB log service gets more time to stop (45 s). The screen recorder (record mode only) starts no new capture once told to stop
  and leaves its journal backlog.
- The system calls itself `0.3.0-alpha.1 Hellcat`. The 764 packages, the boot images and the boot loader are unchanged since
  `0.2.0-alpha.2`.

## Test results
**On the laptop (owner, 2026-12-04, this release's root file system and boot image), `fz-accept`, one run.** The laptop was started
from the project's test stick with its own test menu and record logging. It was **not** started from a freshly written copy of the
downloadable image.
- Stage 1: **PASS**, 34 passed, 0 failed, 5 skipped. After a normal shutdown and start, stage 2: **PASS**, 23 passed, 0 failed,
  1 skipped.
- Both pinned 7-Zip programs (ARM64 and x64) installed, started, and still started after the restart.
- A file in the home folder, an Arch package and a test AppImage survived the restart; the five device nodes of the internal disk
  were read-only; Wi-Fi connected and downloaded.
- The owner reports that signing in to Word for the web worked and that the sign-in was still there after the restart.
- The record-mode screen recorder stopped normally on both boots.

**Not repeated on the laptop for this build:** a Flatpak app across a restart (last shown on `0.2.0-alpha.1`); the desktop, touchpad
and brightness questions and the sound test (not asked again; they rest on earlier laptop tests); external displays (not supported).

**Repository:** 431 unit tests run at the tagged commit, OK (24 skipped).

**In a builder container on this laptop's processor (not a hardware test of the system):** first program 14.7 s, next 2.4 s,
installed program 0.7 s. 7-Zip from its ARM64, x64, x86 and x64 `.msi` installers installed and ran. A sandbox probe could not reach
the desktop's D-Bus bus, a file in the home folder or a file on a stand-in kept partition; a planted log link was not followed, and a
changed program folder did not run anything outside the sandbox.

**In the emulator (QEMU, this exact image with a test copy of the menu; no hardware evidence):** the install, power off, boot and
restore cycle, the feature run, and the sound, "keep files, with sound", fallback and recovery entries passed their checks. The login
prompt appeared before the "Multi-User System" message, as with 0.2. The sound entries had one expected failed unit
(`fz-sound-setup`, which refuses to run on a machine that is not the 83N3). `fz-accept` itself reports FAIL in the emulator because
it checks laptop hardware that QEMU does not provide. With a stand-in internal NVMe disk, the disk and its partitions were read-only
and refused a write.

## Supported, not supported, experimental
The declared scope is `docs/releases/SUPPORT-MATRIX-0.3.md`: everything declared for 0.2, plus the **two pinned 7-Zip test programs**
(they install, start, survive a restart on a boot that keeps files, and run inside the sandbox). It is a claim about those programs,
not about Windows programs in general.

**Not supported:** external displays, HDMI and USB-C; GPU acceleration; DirectX, Vulkan and anti-cheat; a Windows virtual machine;
suspend and resume; hibernation; camera, microphone array, fingerprint reader, sensors, Bluetooth audio; installing to the internal
disk; any other board or laptop; in-place update; the Hermes workstation integration.

**Experimental (shipped, no claim of working):**
- Any other Windows program, including 32-bit x86 programs; x86 and x64 programs are emulated.
- Microsoft 365 as web apps (internet and a Microsoft account needed). Only signing in to Word for the web is reported to work; no
  other web app is reported. A desktop Microsoft Office through Wine is not supported and no working result exists.
- Waydroid: slow, no Google Play, ARM64 Android apps only, needs the persistent partition and several GB of memory.
- The persistent Nix store, Debian containers and the COSMIC session added with `fz-addon`, and the record mode.

## Known problems
- **The desktop user can become root without a password** (the system logs in by itself; user `live`, password `live`). A program
  you run directly, not through `fz-wine-run`, can therefore change the whole system and clear the internal disk's read-only flag.
  Run only software you trust.
- **The sandbox around Windows programs is containment, not a guarantee.** The network is open by default
  (`fz-wine-run --no-network` turns it off), and the display and sound servers are shared with the program. Software kept outside
  the home folder (Flatpak apps, downloaded packages, the Nix store, Waydroid's images) stays visible to the program, read-only.
- The shared Windows files in the image belong to the desktop user: a program you run **outside** `fz-wine-run` could change them
  until the next restart.
- No menu entry is made for an installed Windows program.
- Where nothing is kept across restarts, the first start of each Windows program still sets up a full copy of the Windows files.
- **A web sign-in stays on the stick.** On a boot that keeps files, the browser profile of the Microsoft 365 web apps (sign-in and
  cookies) is kept on the unencrypted partition, and whoever holds the stick can use it. Sign out before you lend or lose the stick.
- **KDE Wallet is switched off**, so passwords saved in the browser are not protected by encryption, and the persistent partition is
  not encrypted either.
- **Left and right speakers are reversed on some boots** (cause unknown). `fz-swap-lr` swaps them.
- `speaker-test` run from a terminal made no sound on the laptop on 2026-12-02, while the speaker test in System Settings worked.
- The internal disk is set read-only by a rule when it appears, so there is a fraction of a second before that applies. Keep a backup
  of anything important on it.
- The boot loader and kernel are unsigned: **Secure Boot must be off.**
- An encrypted (BitLocker) Windows partition cannot be read.
- The record-mode screen-capture service was killed at its stop timeout on an earlier test build. It stopped normally on both boots
  of this one, where no journal backlog was waiting, so the change has not been proven under the condition that caused it.
- Reinstalling Arch packages into a running live system is a partial upgrade: safe for self-contained programs, not for anything that
  replaces libraries the desktop uses.
- Settings that a program keeps outside the home folder are not preserved.
- RAR is extract-only. A memory-bandwidth monitor driver (`bwmon`) fails to load its table.
- Browsers and Waydroid need unprivileged user namespaces; the image sets `kernel.apparmor_restrict_unprivileged_userns=0`.
- **No in-place update.** A newer release is installed by writing its image to the stick again, which replaces the partition table,
  including the persistent partition. Copy your files off first. The recovery entry is a text console on the same system.

## What was not done for this release
- The release image's own boot menu was not booted on the laptop (this has not been done for any release so far). The recovery and
  fallback entries of this build ran in the emulator only.
- Gate 1 of `docs/releases/POLICY.md` (the two-stage source review written for the Hermes workstation track) was not run. Hermes is not
  part of 0.3, and the owner released the alpha without it.
- Two rights points stay open in `RIGHTS-REVIEW.md`: the trademark and artwork terms of Helium, and independent certification of the
  Helium signing key. The other open points listed there are unchanged from 0.2.
- The image does not carry Hangover's own copy of the LGPL 2.1 text; the identical text is in it as Wine's `COPYING.LIB`.

## Get it
1. Download all assets. Verify: `gpg --import froodzos-release-public.asc`, compare the fingerprint
   `1432 DC7D B541 96FF 471E FD57 A558 604E 9E92 C7EA` with `docs/releases/SIGNING.md` in the repository,
   `gpg --verify SHA256SUMS.asc SHA256SUMS`, then `sha256sum -c SHA256SUMS --ignore-missing`.
2. Decompress: `zstd -d FroodzOS-0.3.0-alpha.1-hellcat-arm64-83n3.img.zst` (raw image about 1.7 GB).
3. Write the raw image to a USB stick with `dd` or a raw-image writer (Rufus in DD mode, balenaEtcher). Use at least 4 GB, more if you
   want to keep files. **This erases the whole stick. Double-check the target device.**
4. Boot the laptop from the stick (firmware boot menu). Entries: the plain image, "with sound setup", "keep files, with sound", a
   fallback with the user-space touchpad driver, a text-console recovery entry, and the firmware boot menu. Default account: user
   `live`, password `live`.

## Keeping your files and apps
Without this, the live system keeps nothing after power off.
1. Create a second partition on the stick: ext4, label `FROODZ_PERSIST`.
2. Boot **"keep files, with sound (needs FROODZ_PERSIST)"**.
3. Install apps with `fz-app` (`fz-app appimage FILE` for an AppImage) so that they are recorded and restored. Do not pull the stick
   while `fz-app` is running.

Details: `docs/PERSISTENT-APPS.md`.

## What you need for sound
Windows must still be installed on the internal disk with the Qualcomm audio driver, and not encrypted with BitLocker. Boot an entry
with sound: the sound card appears by itself about a minute and a half after power-on. Or run `sudo fz-sound-setup` in Konsole. Test it
with the speaker test in System Settings. Fallback: a `FroodzOS-firmware` folder on the stick (see `FIRMWARE.md`).

## Firmware, legal, source
No firmware extracted from Windows and no Android image are included; the sound set-up copies firmware that is already on your own
Windows partition (or that you supply) into memory only (`FIRMWARE.md`), and `fz-waydroid init` downloads the Android image from the
Waydroid project at your request. Based on unmodified Arch Linux ARM packages plus one self-built kernel package, a self-built Wine
11.16 with the FEX-Emu DLLs (Hangover; LGPL-2.1-or-later and MIT; recipe in `builder/public-image/build-wine.sh`) with the shared
Windows base generated from it, and the unmodified Helium (GPL-3.0) release. Not affiliated with Arch Linux, Arch Linux ARM, CachyOS,
Mozilla, VideoLAN, Qualcomm, Lenovo, Microsoft (Windows, Office, Word, Excel, PowerPoint, OneNote, Outlook, Teams and OneDrive are
Microsoft trademarks; menu entries only name what they open), Google, Canonical, the Waydroid project, the 7-Zip project or Helium.
Android is a trademark of Google LLC. Mozilla Firefox is not included. Original code is GPL-2.0-or-later. Source: this repository at
the tag and the written offer in `SOURCE-OFFER.md`; package list: `pkglist.tsv`; review notes and open points: `RIGHTS-REVIEW.md`.

## Use at your own risk
Development software with no warranty. Do not use it as your only operating system or on data you cannot lose.
