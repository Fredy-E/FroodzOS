# Windows programs, Microsoft 365 and Teams on FroodzOS (Lenovo 83N3)

Status: research done 2026-11-29, shipped as **experimental** in `0.1.0-dev.12`; first run on the laptop with `0.2.0-alpha.2` on 2026-12-03 (two test programs and 7-Zip for ARM64); `0.3.0-dev.1` test image r43 introduced the shared base (made on the computer) and both pinned 7-Zip programs on 2026-12-03, r44 carried the base in the image, and `0.3.0-alpha.1` (released 2026-12-04) passed its two-boot acceptance run on the laptop (both pinned 7-Zip programs survived the restart; signing in to Word for the web worked, owner's report). Nothing from Microsoft is part of the image.
Worker findings below are from web research and are marked *confirmed* only where a primary source or our own log shows it.

## What "native" can mean here
Microsoft ships no Office or Teams for Linux. On an ARM64 Linux laptop the realistic routes are (best first):

| # | Route | How close to native | Works | Missing | In the image? |
|---|---|---|---|---|---|
| 1 | **Microsoft 365 for the web** in its own window (`fz-webapp`, Helium `--app`) | a browser app, no emulation | Word, Excel, PowerPoint, OneNote, Outlook, OneDrive and Teams on the web; co-authoring; Teams calls, camera, screen share (PipeWire/portal) | no offline Office; no OneDrive sync client; some Teams features (noise suppression, avatars) | **yes**: 7 menu entries, nothing installed |
| 2 | Teams for Linux (unofficial, Electron, GPL-3.0) | web engine in an app shell | Teams chat and calls, tray | same gaps as the web client | no: the user installs it (arm64 AppImage/Flatpak) |
| 3 | Android Office/Teams apps in **Waydroid** | ARM64 Android apps | offline cache, touch UI | no Google Play, editing on screens over 10.1 in needs a subscription, sign-in broker doubtful | Waydroid yes; the apps are the user's own download |
| 4 | **Wine, aarch64** (`fz-wine-run`) | ARM64 Windows programs run natively | simple ARM64 Windows programs | Office 365 and Teams are reported not to work; activation and WebView2 problems | experimental, optional tarball |
| 5 | x86/x64 programs: **Hangover** (Wine + FEX-Emu, MIT) | emulated x64, no x86 root file system | GDI programs first | D3D/anti-cheat; heavy | later milestone |
| 6 | Windows 11 ARM64 **in a VM** (Office ARM64 runs natively inside) | closest to native | everything | needs KVM, see below | later, experiment only |
| 7 | Cloud desktop (Windows 365, Azure Virtual Desktop, Citrix) | remote | full desktop Office/Teams | subscription and network | the user's account |
| 8 | LibreOffice (no longer in the image since dev.16; install it as a Flatpak), OnlyOffice (arm64 builds exist) | native ARM64 | offline docx/xlsx/pptx | layout fidelity varies | not in the image |

Microsoft retired its native Teams for Linux in December 2022 and offers the Teams PWA; Edge for Linux has no ARM64 build (research, sources in the vault note).

## KVM / Windows VM (route 6)
Our own laptop log (every boot): `kvm [1]: HYP mode not available`, `gunyah-hyp@80000000` reserved, `Broken CNTVOFF_EL2`. Linux starts at **EL1** under Qualcomm's Gunyah hypervisor, so `/dev/kvm` cannot exist today.
Research (unverified for this exact model): the only known way into EL2 is Microsoft Secure Launch through the community tools `slbounce` plus a `tcblaunch.exe` read from the laptop's own Windows partition, then an `-el2` device tree. It has worked on sibling X1E/X1P laptops; we have not tried it on the 83N3, and it needs Secure Boot off and a USB-stick-only boot chain. It is therefore an **experiment, not a feature**: nothing here changes firmware, BCD or the internal disk. A Windows guest would also need tens of gigabytes of free space and may need its own Windows licence, and we know of no 3D acceleration for it.

## Running Windows programs without Wine
We found no usable way to run a Windows program directly on Linux for ARM64 (research 2026-12-03: the loaders without Wine that we found are x86-64 prototypes or unverified). A Windows program needs Windows' own interfaces, so the choices are Wine, a real Windows in a virtual machine (above), or restarting into the Windows already on the laptop.

Wine is not an emulator for ARM64 programs: their code runs directly on the processor.

## Speed (measured 2026-12-03)
Same laptop processor (Snapdragon X1-26-100), but Wine measured in a build-machine copy of the `0.2.0-alpha.2` system under WSL2, **not** the laptop booted from the stick. 7-Zip benchmark, one thread, higher is better:

| Test | Real Windows, ARM64 program | Wine, the same ARM64 program | Wine + FEX, x64 program |
|---|---|---|---|
| CRC32 (processor only, buffers to 1 MB) | 7591 | 7553 | not measured |
| SHA-256 (processor only, buffers to 1 MB) | 2054 | 2051 | not measured |
| LZMA compression (memory heavy, 4 MB dictionary) | 6053 to 6211 | 4168 to 4603 | 3480 |

So processor-bound work runs at full speed and memory-heavy work was about a quarter to a third slower; why is not established. Screen drawing is done by the processor (no GPU driver yet), which this table does not measure.

## Safety rules of `fz-wine-run`
**These rules apply from `0.2.0-alpha.2` on. Released images up to `0.2.0-alpha.1` do not follow all of them:** there, a Windows program can read the persistent home on a keep-files boot and reach the desktop's D-Bus session bus. Use `0.2.0-alpha.2` or newer.

Never as root; never auto-run (a file in a Downloads folder is refused without confirmation; the file manager entry always asks); one Wine prefix per program under `~/.local/share/fz-wine/prefixes` (installed programs share their installer's; see "Start-up" for what is shared between prefixes from source after `0.2.0-alpha.2`), with the ready marker as the sibling `<prefix>.ready` (the old in-prefix `.fz-prefix-ok` is ignored); bubblewrap sandbox (`--unshare-all`; `/home`, `/tmp`, `/run`, `/mnt` and `/media` are replaced by empty tmpfs mounts, so the persistent home is hidden too; only the prefix, the private Wine home, the program location read-only, `/dev/dri`, `/dev/shm`, `/tmp/.X11-unix`, the Wayland and PulseAudio sockets, `XAUTHORITY` and, when networking is shared, the real `/etc/resolv.conf` are bound back; a program lying directly in the home folder, in `/tmp` or in a folder above the home folder is bound as the file alone, with a warning; the log folder is never bound); prefix setup (`wine wineboot -i`) runs inside the same sandbox and every Wine command waits for `wineserver -w`, so registry changes are saved before the sandbox ends; no `binfmt_misc` rule for PE files; Mono/Gecko are never shipped (Wine offers to download them only with `--install-addons`); every run leaves a log in `~/.local/state/fz-wine/logs` and one line in `runs.jsonl`. Software kept outside the home folder (Flatpak apps, downloaded packages, the Nix store, Waydroid's images) stays visible to the program, read-only; the sandbox does not hide all kept data.

## Menu entries for installed programs

After a run that exits 0 (or an MSI's 3010/1641), `fz-wine-run` looks at the Windows Start Menu folders inside the program's own prefix and writes one entry per shortcut under `~/.local/share/applications/fz-wine-*.desktop` (`--no-menu` skips this). Each entry runs `/usr/local/bin/fz-wine-run <exe>`; Wine is never called directly and no argument from the prefix becomes a command. The Windows `.lnk` file is untrusted data: only a local `C:\...` target that resolves to a regular `.exe` inside the same prefix's `drive_c`, with no `..`, control characters or symlink escape, is accepted. Files are opened component by component without following links and checked through the opened descriptor, so an ancestor swapped for a symlink cannot escape the prefix. Arguments, working directories, icons and any `.desktop` file the installer wrote are ignored (entries use the generic icon). Display names are cleaned and show the executable's own file name when it differs from the shortcut name, so a shortcut cannot hide what it runs. `Exec` follows the Desktop Entry specification's order: argument quoting first, then string-value escaping of the whole value.

Scanning is bounded (directory entries, `.lnk` files read, total bytes and elapsed time). If a limit stops a scan, entries already found are still written, existing entries are kept rather than removed on incomplete data, and the launcher prints one warning line; a scan problem never turns a successful program run into a failure. The prefix size shown before confirmation is also bounded.

The entries are per user and live in the home folder, so they survive a reboot only in a keep-files session (`fz_persist=1`); otherwise they are lost at power-off and the launcher says so. A program whose installer creates no Start Menu shortcut gets no entry. Running the uninstaller normally removes its shortcuts, and the next successful run removes the matching entries; `fz-wine-run --remove-menu FILE_OR_PREFIX` removes them explicitly. A shortcut the reader cannot parse is skipped rather than guessed.

## Start-up (in source after `0.2.0-alpha.2`, not in a released image yet)
In the sandbox a new program no longer gets a full copy of the Windows files. One shared base holds them, mounted read-only beneath each program's prefix, and the prefix keeps only that program's changes (overlayfs through bubblewrap). Where the base comes from:

1. **The image carries it** (`/opt/wine-base/<key>`, one per Wine build). `build-root.sh` runs the image's own launcher once (`make-wine-base.sh`: its own process and network namespace without a network, a neutral computer name, an empty home), so no copy of the Windows files has to be written to the stick before the first program. The files belong to the live user's id, because an overlay in an unprivileged user namespace can copy up only files of the user who mounts it. Each prefix gets a Windows `MachineGuid` of its own, so computers do not share the one made at build time.
2. **A base in the home folder** (`~/.local/share/fz-wine/base`) is still made for a user the image's base was not made for.
3. **A full prefix**, as before, where the home folder cannot carry an overlay (a boot without kept files).

New Windows files made on the computer are flushed to the disk before they are marked ready, so a power cut cannot leave a half-written set that counts as set up. Prefixes made by earlier releases keep working unchanged. After a system update that brings a newer Wine, a program set up on the image's base uses the new image's base, and the launcher has Wine update the program's folder on its next start (the folder's own registry file would otherwise hide the new one); if the image has no base, the launcher says to set the program up again. Tried only in the builder, with a changed copy of the same Wine: the installed program ran, its registry setting and `MachineGuid` were kept and the update run took 17 s, **but Wine rewrote the Windows files into the program's folder, which grew from 9 MB to 955 MB**. A program on a base made on the computer meets the same Wine update (not measured). Avoiding that copy belongs to the update work (0.6).

- A program installed into a prefix (it lies in that prefix's `drive_c`) now runs in that prefix, so it keeps what its installer wrote to the registry.
- A program with a shared base can run **once at a time**, together with anything installed with it: a second start is refused with a message.
- Wine's server now leaves with its last program (it lingered three seconds), and the sandbox passes `/dev/ntsync` (the kernel's Windows synchronisation objects) to Wine. The speed effect of the latter is not measured.

**On the laptop** (2026-12-03, `0.3.0-dev.1` test image r43, which still made the base on the computer): the first Windows program ever (7-Zip for ARM64, installing) took **183 s**; a further new x64 program 5 s; starting the installed program in the same boot under 1 s; its first start after a restart 17 s, then 2 s. Most of the 183 s is taken to be writing the 943 MB base to the stick (inferred; the parts were not timed separately). Putting the base into the image is the answer to that. **Measured on the laptop the same day with r44** (base carried by the image): the first Windows program ever took **23 s**; the new x64 program 4 s; starting an installed program under 1 s; its first start after a restart 21 s (ARM64, 17 s with r43) and 1 s (x64). One run of each image, so differences of a few seconds say little. The compressed system of that build (r44) is only 0.3 MB larger than `0.2.0-alpha.2`'s, which it was built from: nearly all of the base's files are identical to Wine's own and are stored once. In the emulator (not hardware evidence) the same first install took 90 s with the base in the image against 574 s without.

Measured in the builder copy described above, on a disk home, one run each:

| | `0.2.0-alpha.2` launcher | Base made on the computer | Base in the image (r44) |
|---|---|---|---|
| First Windows program ever | 66 s (cold cache) | 53 s (cold cache; the base is made then) | 14 s (cache state not controlled) |
| A further new program (installs 7-Zip) | about 23 s and 943 MB | 2.3 s and about 10 MB | 2.5 s and about 10 MB |
| Starting a program that is set up | 4.3 s | 0.6 to 0.9 s | 0.6 to 0.9 s |
| An installed program | a new prefix of its own (about 23 s) | 0.6 s, in the installer's prefix | 0.6 s, in the installer's prefix |

## Build recipe (pinned inputs; the generated base is not bit-reproducible)
Run in the aarch64 builder (the script is `builder/public-image/build-wine.sh`):
Hangover 11.16 (git tag `hangover-11.16` with its submodules: the Wine tree and FEX-Emu 2608) built with llvm-mingw 20261117 (UCRT, aarch64 Linux, sha256 `6d9442ead9ace3b3e4c3389bfef69f93f873305e0705e6cc60978ac895320872`, Apache-2.0 with LLVM exception) for Wine and the bylaws llvm-mingw 20250920 fork for the FEX DLLs, configured with `--enable-archs=arm64ec,aarch64,i386 --with-mingw=clang` and without Vulkan, CUPS, GStreamer, OpenCL and scanners. Stripped result: 950 MB installed, 97 MB as `tar.zst`; the first aarch64-only Wine 11.0 build (503 MB, 33 MB) was the milestone before it. `build-root.sh` takes `WINE_TAR`, `WINE_SHA` and `WINE_LICENSE_DIR` to place the tarball in the image. 32-bit programs need `HODLL=libwow64fex.dll` already when the prefix is created; `fz-wine-run` sets it whenever the DLL exists.

The base is generated by `make-wine-base.sh` through the image's own launcher, which runs `wineboot`; it contains generated registry data (including one `MachineGuid` that the launcher replaces per user) and is therefore not bit-for-bit reproducible. The build manifest must bind its digest.

## Licences (for `RIGHTS-REVIEW.md`)
Wine LGPL-2.1-or-later; llvm-mingw Apache-2.0 with LLVM exception and mingw-w64 (ZPL-2.1 and public-domain parts); FEX-Emu MIT; Box64 MIT; Hangover LGPL-2.1/MIT; Teams for Linux GPL-3.0. Wine Mono and Wine Gecko are downloaded by Wine at the user's request and are not shipped. Windows, Office and Teams are Microsoft products: nothing is redistributed, the image only opens the user's own web sessions and programs. Names such as Word, Excel, Outlook and Teams appear only to say what a menu entry opens; FroodzOS is not affiliated with or endorsed by Microsoft.

## The hybrid design (decided 2026-11-29)
One entry point, many layers: `fz-wine-run` reads what a file is and picks the layer; nothing is forced into Wine.

| Input | Layer | State |
|---|---|---|
| Windows ARM64 `.exe`, `.msi`, `.lnk`, `.bat` | Wine 11.16 (Hangover build, aarch64), bubblewrap sandbox, one prefix per program | **in the image, QEMU-verified** (an ARM64 test program ran in the sandbox, its exit code came back) |
| Windows x64 / x86 `.exe` | Wine + FEX-Emu DLLs (Hangover 11.16 build: `libarm64ecfex.dll` for x64, `libwow64fex.dll` for x86) | **in the image**; builder-verified for ARM64, x64 and x86 test programs (exit codes passed through), QEMU-verified for ARM64 and x64; GDI programs first, no D3D/Vulkan acceleration |
| Office / Teams installers | the web apps (`fz-webapp`) | in the image; the router points there instead of failing on Wine |
| `.apk` | Waydroid (`waydroid app install`) | routed; needs the user's Waydroid set-up |
| Debian arm64 `.deb` programs (for example vendor builds) | a Debian container (`fz-addon install debian`: debootstrap + systemd-nspawn) | add-on, on request |
| nixpkgs programs (fex, box64, teams-for-linux) | the Nix package manager (`fz-addon install nix`) | add-on, on request |
| A second desktop | COSMIC session beside Plasma (`fz-addon install cosmic`) | add-on, on request |
| A whole Windows | VM, only if KVM ever works | experiment, see above |

## What we take from other distributions (research 2026-11-29, worker reports; unverified items marked)
- **NixOS / Guix:** not as the base (NixOS on Snapdragon X needs out-of-tree device trees and hangs without them; Guix's Linux-libre ships no firmware). As an add-on, the Nix package manager is available in the Arch ARM repositories (`extra/nix` 2.36.0) and nixpkgs carries `fex`, `box64`, `wine` 11.0 and `teams-for-linux` for aarch64. Declarative ideas worth copying later: a lock file for the image inputs, one boot menu entry per root generation (we already have this by hand).
- **Bedrock:** cannot run on top of a read-only live system (it replaces the installed system's init chain); not used. Its purpose, running packages of another distribution, is served by `fz-addon install debian` (systemd-nspawn, present already).
- **Alpine:** a minirootfs plus the static `apk` is the cheapest command-line compatibility chroot; its diskless/overlay-tmpfs and `lbu` ideas could make the persistent partition smaller and faster later. **Chimera, Void:** no aarch64 support for this laptop yet; nothing reused (dinit/runit would save little and break logind/Plasma).
- **AerynOS (moss/boulder), Exherbo:** moss's content-addressed, atomic `/usr` transactions are a good model for updating the persistent partition later; x86_64-only today, not adopted.
- **COSMIC:** all 30 packages of COSMIC 1.12.0 are in the Arch Linux ARM `extra` repository (about 580 MB installed). It has a software renderer (pixman, `tiny-skia`), so it should start without a GPU; whether it is pleasant on the unaccelerated Adreno is untested. Offered as an optional second session.
