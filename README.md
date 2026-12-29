# FroodzOS

**An unofficial, experimental ARM64 Linux distribution project, starting with native bring-up on the Lenovo IdeaPad Slim 3 15Q8X10 (83N3 / Snapdragon X1-26-100).**

| | |
|---|---|
| Current version | **`0.4.0-alpha.1`, codename Viper**: FroodzOS 0.4 Viper — ARM64 Alpha, for one laptop and a [declared scope](docs/releases/SUPPORT-MATRIX-0.4.md) |
| Next milestone | 0.5 Raptor, the first beta (not released; see the [roadmap](docs/releases/ROADMAP.md)) |
| Binaries | One signed **alpha image** for the 83N3 only, as a GitHub pre-release ([`v0.4.0-alpha.1`](https://github.com/Fredy-E/FroodzOS/releases/tag/v0.4.0-alpha.1); earlier images stay on the [releases page](https://github.com/Fredy-E/FroodzOS/releases)). No vendor firmware, no installer |
| Licence | Original FroodzOS code and tools: **GPL-2.0-or-later** (see [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md)); third-party material keeps its own licences |

> **Early alpha.** A live desktop on one laptop is not general ARM64 compatibility, and not yet a finished operating system.
> Release dates are not assigned; see the [release policy](docs/releases/POLICY.md).

## Main goal

**FroodzOS must open every kind of file and run the apps and operating systems of every other platform directly on your own machine —
as natively as technically possible. It starts with a few formats and has no fixed limit.**

| Pillar | What it means |
|---|---|
| **Open any file** | Archives, disk images, documents, spreadsheets, presentations, e-books, photos and RAW, audio, video, fonts, 3D and CAD, databases, mail, certificates, packages, scripts — `.zip` `.rar` `.7z` `.iso` `.dmg` `.vhdx` `.docx` `.xlsx` `.pptx` `.pdf` `.epub` `.heic` `.cr2` `.mkv` `.flac` `.stl` `.dwg` `.sqlite` `.eml` `.pfx` `.deb` and more. **372 extensions in 18 categories are catalogued already** ([list](docs/compat/SUMMARY.md)); unknown types are sniffed by content and offered the best available handler. |
| **Run any app** | Linux ARM64 and x86-64 programs, Windows `.exe` `.msi` (ARM64 and x86-64), Android `.apk`, Java `.jar`, .NET, WebAssembly `.wasm`, AppImage/Flatpak, scripts — and, where law and technology allow, more. |
| **Run any operating system** | Other systems as guests (QEMU/KVM) and legacy platforms through emulators. |
| **As native as possible** | Native code first, then a compatibility layer inside the same desktop, then a virtual machine — and FroodzOS says which one is in use, instead of silently falling back. |
| **Open Anything** | One launcher and file-association layer that picks the right handler for any file, explains what it needs, and installs it on request. |
| **Honest status** | Every format shows its realistic ceiling (native, compat, VM, limited, not feasible) and whether the published image can do it today. |

This is the direction of the project, **not something it does fully today**: the current image (`0.4.0-alpha.1`) is a desktop with Wi-Fi, keyboard
and touchpad on one laptop, plus first file handlers (Ark, 7zip, Okular, Gwenview, VLC, Kate and archive/filesystem
tools; see [docs/compat/HANDLERS-PHASE1.md](docs/compat/HANDLERS-PHASE1.md)), a first **Open Anything** launcher (`fz-open`, [docs/FZ-OPEN.md](docs/FZ-OPEN.md)) and persistent apps on a USB partition (`fz-app`, [docs/PERSISTENT-APPS.md](docs/PERSISTENT-APPS.md)), a one-command laptop acceptance test (`fz-accept`, [docs/releases/ACCEPTANCE.md](docs/releases/ACCEPTANCE.md); declared scope: [SUPPORT-MATRIX-0.4.md](docs/releases/SUPPORT-MATRIX-0.4.md); 0.2 criteria: [docs/releases/CHAFFEE-0.2-CHECKLIST.md](docs/releases/CHAFFEE-0.2-CHECKLIST.md)). Most of the catalogue is still *planned*, and none of the new handlers has been
tested on real sample files on the laptop yet. Where technology (a different CPU
instruction set) or law (a licence or DRM that forbids it) stands in the way — for example iOS apps — the plan says so instead of
promising it. Plan, feasibility and phases: [docs/releases/UNIVERSAL-COMPATIBILITY.md](docs/releases/UNIVERSAL-COMPATIBILITY.md).

## What this repository is

The source, development history, diagnostic revisions, failed experiments, tests and evidence from the
first research on **7 October 2026** onward. It documents how a CachyOS-derived, Arch Linux ARM based live
system was brought up natively on the 83N3 laptop, and how the first release (0.1 Maverick) was
qualified. Failed and rejected revisions are kept on purpose; nothing is retroactively relabelled as a pass.

## Download (alpha image)

A firmware-free **alpha image for the Lenovo IdeaPad Slim 3 15Q8X10 (83N3) only** is available as a signed GitHub pre-release:
[`v0.4.0-alpha.1`](https://github.com/Fredy-E/FroodzOS/releases/tag/v0.4.0-alpha.1) (1.4 GB compressed raw USB image, SHA256SUMS and signature, package list, source offer).
It adds heat protection, Bluetooth and an automatic self-test. Images up to `0.2.0-alpha.1` leak from their Windows sandbox: do not run Windows programs on them.
Read the [release notes](docs/releases/RELEASE-NOTES-0.4.0-alpha.1-viper.md) first: Secure Boot must be off; there is no HDMI or
USB-C display output, no GPU acceleration and no suspend; sound needs the laptop's own firmware, which the "with sound setup" entry
reads from your Windows partition (the internal disk stays read-only); keeping files needs a second partition and the "keep files, with sound" boot entry; left
and right can come out reversed on some boots (`fz-swap-lr`); writing the image erases the target USB stick. Verification steps are in
[docs/releases/SIGNING.md](docs/releases/SIGNING.md); rights and open points in [docs/releases/RIGHTS-REVIEW.md](docs/releases/RIGHTS-REVIEW.md).

## Status (evidence as of 27 December 2026)

| Area | Evidence-backed status |
|---|---|
| Native USB boot | Verified on the 83N3 with the exact released image, from its own menu: desktop, internal disk read-only, clean shutdown, recovery console. |
| Desktop and display | Plasma with software rendering on the built-in 1920x1200 panel. **No GPU acceleration; no HDMI or USB-C display output.** |
| Input | Keyboard, external mouse and the built-in touchpad (tap, two-finger and natural scrolling) work. Three-finger gestures are not implemented. |
| Networking | Built-in Wi-Fi works (WCN7850 / ath12k). USB Ethernet is unexercised. |
| Persistence | Home, saved Wi-Fi networks, apps installed with `fz-app` and an AppImage survived a normal reboot (needs a `FROODZ_PERSIST` partition and the "keep files, with sound" entry). |
| Audio | Built-in speakers play after the sound set-up with the laptop's own firmware; left and right reversed on 1 of 5 recorded tests. |
| Battery and thermal | Battery readable; a 45-minute full load peaked at 90.7 C with the processor slowed by the heat protection. No fan control. |
| Camera, Bluetooth | The camera gives a picture and one Bluetooth device was paired on an earlier 0.4 candidate (owner's answers). Suspend is switched off. |
| Hermes workstation integration | Out of scope (owner decision 2026-12-02); not scheduled. |
| Public binary image | Signed pre-releases for the 83N3 only, no vendor firmware ([`v0.4.0-alpha.1`](https://github.com/Fredy-E/FroodzOS/releases/tag/v0.4.0-alpha.1) is the latest); rights position and open points in [docs/releases/RIGHTS-REVIEW.md](docs/releases/RIGHTS-REVIEW.md). |
| Other devices | Not supported yet. The order is: universal ARM64 release first, then Apple and other ARM64 devices, then x64 and x86 ([device reach](docs/releases/ROADMAP.md#device-reach-owner-direction-2026-12-29)). |

Details and the evidence classes behind each row are in [docs/releases/CURRENT.md](docs/releases/CURRENT.md).

## Versions and codenames

The owner selected 25 version and codename pairings (0.1 Maverick through 4.0 Banshee); they are kept
exact, for example `1.0 Sherman` is not `1.5 Super Sherman`. Component, fixture, board and build identifiers
are separate namespaces and never mean a product release. See [docs/releases/](docs/releases/README.md),
the [roadmap](docs/releases/ROADMAP.md) and the [changelog](CHANGELOG.md).

## Start here

- [Main goal and compatibility plan](docs/releases/UNIVERSAL-COMPATIBILITY.md)
- [Release status, evidence boundaries and blockers](docs/releases/CURRENT.md)
- [Download the alpha image](https://github.com/Fredy-E/FroodzOS/releases/tag/v0.4.0-alpha.1) and its [release notes](docs/releases/RELEASE-NOTES-0.4.0-alpha.1-viper.md)
- [0.1 Maverick scope](docs/releases/0.1-maverick.md) and [promotion policy](docs/releases/POLICY.md)
- [Changelog](CHANGELOG.md)
- [Documentation index](docs/README.md)
- [Project timeline](docs/TIMELINE.md), [task list](docs/TASKS.md), [complete history index](docs/history/README.md)
- [Native desktop evidence](docs/dt26-native-desktop-success.md)
- [Source inputs, pins and replayable deltas](reproducibility/README.md)
- [Publication scope, exclusions and provenance](docs/PUBLICATION.md)
- [Security policy](SECURITY.md) and [contributing](CONTRIBUTING.md)

## Repository layout

| Path | Contents |
|---|---|
| `builder/` | Build recipes, initramfs hooks, platform gates, supervisors and logger sources. |
| `pkgs/` | Packaging records and the retained numbered diagnostic-patch history. Some old patch documents are malformed; do not replay them blindly. |
| `boards/lenovo-83n3/` | Captured kernel configuration, board device-tree source and the touchpad polling driver. |
| `reproducibility/` | Pinned upstream references and byte-tested cumulative source deltas. |
| `release/` | Machine-readable development identity, the 25 codenames and the board profile. |
| `testing/` | Diagnostic and test scripts and reviewed receipts, including failed runs. |
| `docs/` | Decisions, research, phase reports, current state, release documents and chronological history. |
| `third_party/` | Applicable upstream licence texts and notices; no vendor firmware. |
| `tools/`, `tests/` | Publication integrity verification, the release-metadata validator, SPDX and privacy helpers, and tests. |
| `research/` | Raw research data (JSON and JSONL); not documentation. Prose research is under `docs/research/`. |
| `.github/` | Issue and pull-request templates, CODEOWNERS and CI workflows. |

## Verification

```bash
python tools/verify-publication.py        # every file listed in SHA256SUMS, no binaries or private paths
python tools/validate_release.py          # release identity and codename catalogue consistency
python -m unittest discover -s tests      # portable fixture tests
```

These checks establish record consistency and publication hygiene, **not** hardware, package or release
readiness. Do **not** run the historical scripts as an unattended installer: some modify a dedicated builder,
create fixtures or write specifically authorised removable-media targets, and they retain absolute
workspace paths. No script here is permission to change Windows, firmware, security settings or internal storage.

## Upstream credit and licensing

FroodzOS is not affiliated with or endorsed by CachyOS, Arch Linux, Arch Linux ARM, Lenovo, Qualcomm,
Ubuntu, KDE or Nous Research. The bring-up uses a pinned community hardware-enablement kernel and stubble
with an Arch Linux ARM based userland. Kestrel is the historical implementation name; working USB labels,
boot identifiers and logger contracts have intentionally not been renamed.

Original FroodzOS source code and tools are licensed **GPL-2.0-or-later** (owner decision, 2026-11-10).
Files that carry their own licence headers, upstream kernel code, the board device tree and stubble keep
those terms. Documentation prose has no separate licence selected yet; see [NOTICE.md](NOTICE.md).
Private firmware, keys and raw private machine logs are not covered or redistributed by this archive.
