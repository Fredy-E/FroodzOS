# Source code for the FroodzOS development image

The image combines the project's own components with **unmodified binary packages from Arch Linux ARM** (ALARM). Most are
licensed under the GNU General Public License (GPL), the GNU Lesser General Public License (LGPL) or compatible free licences.
This page says where the corresponding source is and how to get it.

## Written offer (GPL-2.0 section 3(b), GPL-3.0 section 6(b))

For at least **three years after the last date on which we distribute this image**, we will give anyone who asks a complete
machine-readable copy of the corresponding source code of every GPL- or LGPL-licensed component contained in it, for a charge
no more than the cost of physically performing the distribution. Ask by opening an issue at
<https://github.com/Fredy-E/FroodzOS/issues> with the release name (for example `v0.1.0-dev-maverick`). This offer is valid for
anyone who received the image, from us or from someone who passed it on.

## Where the source is

| Component | Source |
|---|---|
| FroodzOS code, tools, board files, kernel patches, device tree, touchpad driver | This repository at the release tag. |
| Linux kernel (package `linux-froodzos-arm64`) | The pinned upstream tree and the cumulative patches in `reproducibility/` and `pkgs/`; build recipe in `pkgs/linux-cachyos-arm64/PKGBUILD` (the package was renamed after the build). Since `0.4.0-alpha.1` the kernel image is rebuilt from the same tree with `CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS=10000`; its configuration is `boards/lenovo-83n3/kernel.config` without the line `CONFIG_QCOM_SPMI_ADC5_GEN3=m`. |
| Unified kernel image stub (stubble) | `third_party/stubble/` licence and the pinned source in `reproducibility/`. |
| GRUB EFI binary and modules | Unmodified ALARM package `grub` 2:2.16-1 (installed on the build host to make the EFI binary, so it is not listed in `pkglist.tsv`), GPL-3.0-or-later; source via the ALARM PKGBUILD and the upstream GRUB tarball. |
| Helium browser 0.21.2.1 (`/opt/helium`) | Upstream release with translations other than English, Arabic and French removed; the binaries are otherwise unmodified. Source: <https://github.com/imputnet/helium-linux> (tag `0.21.2.1`) and <https://github.com/imputnet/helium>; licence texts in `/usr/share/licenses/helium/`. |
| Wine, FEX-Emu DLLs and llvm-mingw output (`/opt/wine`) | Built by the project, not an Arch Linux ARM package: the Hangover git tag `hangover-11.16` <https://github.com/AndreRH/hangover> (the Wine tree, LGPL-2.1-or-later, and FEX-Emu 2608, MIT, are its submodules), compiled with llvm-mingw 20261117 (<https://github.com/mstorsjo/llvm-mingw>, Apache-2.0 with LLVM exception) and, for the FEX DLLs, the bylaws llvm-mingw 20250920 fork (<https://github.com/bylaws/llvm-mingw>). Recipe: `builder/public-image/build-wine.sh` in this repository; packed tarball sha256 `0ca31b5d487eeca466ebfa899bcdd6b7578296ed6262558b676d645b2b296b44`; licence texts in `/usr/share/licenses/wine/`. |
| The shared Windows base (`/opt/wine-base`) | Generated at image build by the image's own launcher (`builder/public-image/make-wine-base.sh`) from the same pinned Hangover 11.16 Wine build, offline and without Wine Mono or Wine Gecko. It is derived from the Wine tree above; the same source, recipe and licence texts apply. |
| Every other package | `pkglist.tsv` lists name, version, repository, licences and upstream URL. Sources are the ALARM package sources (`https://github.com/archlinuxarm/PKGBUILDs`, one directory per package) and the upstream archives those recipes reference. |

## What is not in the image

No firmware extracted from a Windows installation, no Microsoft software (Windows, Office, Teams), no Wine Mono or Wine Gecko (including in `/opt/wine-base`), no CachyOS repository package, no Mozilla Firefox and no Firefox-based browser. See `FIRMWARE.md` and
`docs/releases/RIGHTS-REVIEW.md`.

## Verify what you have

`SHA256SUMS` and its signature `SHA256SUMS.asc` accompany the release; the signing key is described in
`docs/releases/SIGNING.md`. `pkglist.tsv` lists the contents of the root file system. This text is a good-faith statement of
the project's obligations, not legal advice.
