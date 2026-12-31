# Selected identities and recommended engineering milestones

All 25 names/classes are selected by the owner in [CODENAMES.md](CODENAMES.md).
The following engineering scopes retain the previously supplied structure
draft's recommendations. They are **not** completed releases, committed dates,
owner-promised feature lists or publication permission. Features can land early;
a later series does not defer work on the current main goal. A failed gate stops promotion,
not all safe source/test work. Current identity is **0.4.0-alpha.1 Viper**; the next series is 0.5 Raptor.

**Reviewed 2026-12-27** after the 0.4 release, with a research round on hardware, virtual machines, Windows programs, updates and security,
Android and file types, and other distributions. What it changed is in "Working order" and the sections after it. "Reported" means that
another project says so; nothing in that round was tested on FroodzOS.

**Cross-cutting main goal (all series):** open every kind of file and run other platforms' apps and operating systems as natively as feasible; plan and
feasibility in [UNIVERSAL-COMPATIBILITY.md](UNIVERSAL-COMPATIBILITY.md). It is a direction, not a delivered feature or a dated promise.

| Series | Selected codename | Intended class | Recommended qualification focus — not delivered status |
|---|---|---|---|
| 0.1 | Maverick | Alpha | Qualify the first experimental, board-specific live baseline: native boot, usable text console/input, documented networking, safe shutdown and tested recovery. Establish release provenance and legal/publication gates. |
| 0.2 | Chaffee | Alpha | Qualify a repeatable persistent live workspace: preserve the already accepted HOME proof and add real installed-application/settings/tool persistence. Do not repeat the sealed HOME challenge. |
| 0.3 | Hellcat | Alpha | Qualify Windows programs through Wine with FEX: test programs run automatically by `fz-accept`, installed programs survive a reboot, fix launcher problems, and try Microsoft Office / Microsoft 365 web sign-in and state the result either way. Carry over the `fz-accept` Open Anything confirmation, native boot of the release menu, the record-mode screen-capture stop timeout and the stale compatibility docs. Then the release steps. DXVK/VKD3D (needs GPU), HDMI/USB-C display, suspend, a Windows VM and installer/updates are not in 0.3. |
| 0.4 | Viper | Alpha | Consolidate the primary laptop desktop and input experience; resolve or explicitly delimit graphics, touchpad, diagnostics and usability gaps. Close beta-blocking safety defects. |
| 0.5 | Raptor | Beta | First qualified beta of the declared target configuration: cohesive desktop/live workflow, critical input/network/power/thermal behavior verified, support matrix and known limitations published. |
| 0.6 | Pershing | Beta | Qualify the maintained update lifecycle: project-controlled signed package/repository integration, tested updates and recovery. This is not permission to postpone artifact integrity or redistribution checks until 0.6. |
| 0.7 | Apache | Beta | Qualify installation and migration on disposable targets first, then separately approved owner targets; include interruption/data-preservation/recovery tests. A live-only alpha does not imply an installer. |
| 0.8 | Wolverine | Beta | Run bounded endurance, regression and fault-injection qualification after thermal/power safety is established; verify persistence, updates, suspend and recovery under the declared support contract. |
| 0.9 | Nighthawk | RC | Freeze the intended first-stable feature set and qualify release candidates. Basic security work (see Security timing). No open critical safety/data-loss defects in the supported configuration. Rebuild/revalidate actual Sherman artifacts rather than just renaming Nighthawk binaries. |
| 1.0 | Sherman | Stable / major generation | The universal ARM64 release (see "Device reach"): first maintained stable baseline, one image for several ARM64 devices, each listed with its proof. Documented support/security policy, signed distribution/update path, matching sources, tested install/live/recovery workflows and accepted supported features. Basic security work finished. |
| 1.1 | Mustang | Stable feature release | Apple computers with Apple chips and further ARM64 device families (see "Device reach"), each qualified on its own; a shared chip family alone proves nothing. |
| 1.2 | Bulldog | Stable feature release | Strengthen stable-platform reliability, security maintenance and recovery behavior; security is already a requirement before this release, not a feature deferred until Bulldog. |
| 1.3 | Corsair | Stable feature release | Add a deliberately selected and qualified workload/profile or use case on supported targets; preserve compatibility and maintenance commitments. |
| 1.4 | Phantom | Stable feature release | Deliver measured kernel/desktop/device compatibility improvements across the supported matrix, retaining the stable upgrade contract. |
| 1.5 | Super Sherman | Enhanced stable | Enhanced stable 1.x consolidation: mature supported features, maintenance and upgrade preparation before Abrams. Advanced security. Retain both Sherman 1.0 and Super Sherman 1.5 as separate selected identities. |
| 2.0 | Abrams | Stable / major generation | Intended for x64, then x86, after ARM64 (see "Device reach"). Second major platform generation, only when a substantial approved baseline/architecture/compatibility change justifies a major version; provide migration and recovery evidence. |
| 2.1 | Thunderbolt | Stable feature release | Measured reliability/performance refinements to the qualified Abrams generation; no speed claims from the aircraft name. |
| 2.2 | Bradley | Stable feature release | Deeper integration of approved desktop, device and management capabilities within the maintained 2.x contract. |
| 2.3 | Stryker | Stable feature release | Qualified portability and laptop/mobile-operation improvements on explicitly tested targets. |
| 2.4 | Paladin | Stable feature release | Mature the 2.x support, maintenance and migration path before the next major generation. |
| 3.0 | Blackbird | Stable / major generation | Third justified major platform baseline with qualified migrations, maintenance and support scope—not a date-based renumbering. |
| 3.1 | Spectre | Stable feature release | Add qualified specialized capabilities/workloads appropriate to the supported platform. |
| 3.2 | Hornet | Stable feature release | Broaden verified use cases and target profiles while retaining the 3.x maintenance contract. |
| 3.3 | Valkyrie | Stable feature release | Graduate sufficiently validated experimental engineering into the stable feature line. The Valkyrie name does not make unstable defaults acceptable. |
| 4.0 | Banshee | Stable / major generation | Fourth justified major generation, with its own approved scope, migrations and evidence. No 4.1+ codename is assigned. |

## Device reach (owner direction, 2026-12-29)

The owner's order: **first a great universal release for ARM64 devices; Apple and other ARM64 devices later; x64 and x86 systems after that.**
FroodzOS should also build systems of its own that are new and better than what exists, not only collect what others made. The order is the
owner's; the steps and versions below are a recommendation. Today only one laptop (83N3) is supported.

| Stage | Aim | Reach | What has to be built | Finish line |
|---|---|---|---|---|
| R1 | 0.6 | The laptop and ARM64 virtual machines, from **one** image | Everything that belongs to one device (device tree, sound, touchpad, fan, heat limits, firmware names) moves into one folder per device; the start menu recognises the machine; an unknown machine gets a safe, plain start | The same image file passes on the laptop and in a virtual machine; nothing made for the laptop runs elsewhere |
| R2 | 0.7 to 0.9 | Other Snapdragon X laptops whose device trees are in our kernel source | A test start that changes nothing on the device and writes a report without personal data, so that owners of other laptops can tell what works | Three other models with a stored report; at least one of them passes the full laptop test |
| R3 | 1.0 | **Universal ARM64 release** | A public device list; ARM64 computers and servers that start through standard UEFI | Every listed device links to its stored result; an unlisted device starts safely or says clearly why it cannot |
| R4 | 1.1 and later | Apple computers with Apple chips, boards such as Raspberry Pi, other ARM64 families | A separate start path for each family; for Apple computers the work of the Asahi Linux project is the base | As R3, family by family |
| R5 | 2.0 and later | x64, then x86 | A second build from the same recipes with its own kernel and packages. Program translation turns round: ARM64 programs are then the foreign ones | The same acceptance test passes on an x64 computer; 32-bit x86 is decided after a check of what still maintains it |

Starting point for R2: the source of our newer kernel (7.3.10) contains 70 device trees for other Snapdragon X and X2 computers (Acer, ASUS, Dell,
HP, Lenovo, Microsoft, Samsung and others; some models have more than one). A device tree is a description, not a proof that the model works.

Rules:

- "Universal" means one image that recognises the device. It does not mean that every device works. Each device is listed as **proven**
  (our full test passed on it), **reported** (its owner sent a test report) or **unknown**.
- Heat protection comes first on every device: without a known temperature sensor and limit the image does not run load tests or raise speeds.
- Internal disks stay read-only on every device until the installer is qualified there.
- We have one laptop. R2 and later need borrowed devices or volunteers; without them those lines stay open and 1.0 names a shorter list.
- iPhones and iPads are not in this plan: they do not let another system start.
- "Better than what exists" is claimed only with a published comparison against the best existing system, with the same test on both. The
  candidates are under "Breakthrough candidates"; the first is proven "open anything".

## Security timing (owner decision, 2026-12-03)

- **Basic security belongs to 0.9 Nighthawk and 1.0 Sherman.** Recommended content, not a promise: an administrator password of
  the user's own instead of password-free access, hardening of the persistent partition, a firewall for incoming connections,
  encryption of kept files, routine browser, package and kernel updates, and no network for Windows programs unless asked.
- **Advanced security is for 1.5 Super Sherman and later.** Recommended content: Secure Boot support, isolating display and
  sound from foreign programs and further system hardening.

**Change (owner decision, 2026-12-27): three items move from 0.9 to before the first beta**, because a beta reaches more people:

| Item | Finish line |
|---|---|
| A password of the user's own, and a locked root account | No program becomes administrator without the password; recovery still works; no password is stored in the image or the repository |
| A firewall that refuses incoming connections | Another device cannot connect to the laptop; Wi-Fi, printing and Android apps still work |
| "Keep files" accepts only the user's own enrolled partition | A second drive with the label `FROODZ_PERSIST` is ignored with a clear message; the owner's present stick keeps its files |

**Change (owner decision, 2026-12-28): the own password goes back to 0.9.** On the laptop the question ran for its 90 seconds without
being visible. The code stays in the repository and is built in only with `FZ_OWN_PASSWORD=1`; until 0.9 administrator rights work as in
0.4 (user `live`, no password needed for `sudo`). The firewall and the own-stick rule stay in 0.5. Before it returns, the question must be
seen and answered on the laptop's own screen. Encryption
of kept files, the hardened partition contents and all advanced security stay where the decision above puts them.

Until then known weaknesses are stated in the release notes and documents. The privacy, integrity, rights and signing checks
of every release are unchanged.

## Working order (recommendation, 2026-12-27)

The main finding: other projects report graphics acceleration, HDMI, both speakers, sleep and a working fan on this exact laptop model
(83N3). FroodzOS runs a kernel tree from September that lacks several of those fixes. So the hardware work starts with the kernel, and
each later step reuses published work after a licence check instead of repeating it.

One change per boot. Every step gets its own boot-menu entry; the entry that works today stays the default until the new one has passed.

| Step | Goal | Aim | Finish line | Stop when |
|---|---|---|---|---|
| H1 (**done 2026-12-30**, four clean starts) | Newer kernel: move from 7.3-rc3 to the current 7.3.x of the same source tree, with its corrected device tree and our own safety settings | 0.5 | Three clean starts; Wi-Fi, sound, USB, 20 heat sensors and the internal-disk guard pass | Two failed starts, or anything that worked is worse: keep the present kernel and compare |
| H2 | Both speakers, microphones and the F4 microphone key | 0.5 | The laptop's own microphones pick up a tone from each speaker separately; F4 mutes | Still silent after two corrected device trees |
| H3 (**done 2026-12-31**, fan on at 59 C, 83.2 C at most) | Fan control by a small helper program | 0.5 | Fan runs by 60 C, speed can be read, firmware control returns on stop; 10-minute full load at or below 85 C | Fan does not run by 60 C or the controller misbehaves |
| H4 | Sleep and wake | 0.5 if it passes, else 0.6 | Five 60-second cycles and one 30-minute lid close, with a real download after each | Any hang, or Wi-Fi dead until restart: sleep stays off |
| H5 | Graphics acceleration on the built-in screen | Experimental entry in 0.5.x, default in 0.6 | Plasma on the Adreno GPU at 1920x1200 for 30 minutes, brightness works, no GPU fault in the log | Black screen or fault twice: back to software rendering, study the log |
| H6 | HDMI, then USB-C screens | 0.6 | HDMI 1920x1080 at 60 Hz, then USB-C in both plug directions, 30 minutes each | Reset when a cable is plugged or unplugged |
| H7 | Hardware video decoding | 0.6 to 0.8 | A 90-frame H.264 clip decodes identically to software | Faults, or patches that nobody maintains |

Rules for these steps:

- **Fan before graphics.** The GPU adds heat, and today only the processor guard (90 C) limits it. The guard stays in every case.
- The kernel's own `qcom-hamoa-ec` fan driver stays off: two projects report that it writes to the wrong registers on this laptop.
- Graphics needs a file signed for this laptop (`qcdxkmsucpurwa.mbn`), video decoding another. Both are read from the owner's own Windows
  at run time and never shipped.
- [GPU test A](../GPU-TEST-A.md) becomes a diagnostic fallback. It tests the GPU without the screen, which no other project uses for a desktop;
  H5 follows the full set-up that is reported to work.
- The reversed left and right speakers on some starts remain unexplained. The released image already gives each amplifier its own reset line
  (12 and 13); only the board source file in `boards/` still shows the older wiring.

## Versions 0.5 to 1.0 in detail (recommendation, not a promise or a date)

**0.5 Raptor, first beta.** Gate: [BETA-CRITERIA.md](BETA-CRITERIA.md). None of H2 to H7 is required for the beta.
- The firewall and "keep files" only from the own stick are required for it. The own password is not (0.9).
- H1 first, then H2, H3 and H4 as far as they pass. If H1 fails, the beta ships on the present kernel.
- `fz-wine-probe`: one command installs, starts and checks a fixed list of 15 free Windows programs and writes a result table. The
  research found almost no published results for ARM64 laptops, so the table is useful beyond this project.
- Keep Wine 11.16. A newer Wine or FEX replaces it only if the same table is no worse. Microsoft 365 and Teams stay web apps.
- A file-opening test that proves a window really shows the file: a blank window must fail. First 30 sample files with clear licences.
- PDF Arranger and Xournal++ in the image (about 11 MB): merge, split, sign and mark up PDFs offline.
- OnlyOffice or LibreOffice as a one-command add-on, not in the image (LibreOffice alone is 467 MB installed).
- Android stays at version 13 with pinned images. The upstream fault on ARM64-only processors (Files app, ringtone picker) is listed.

**0.6 Pershing, signed updates.** Also stage R1 of "Device reach".
- Two system copies on the stick. An update is checked against a signed list, written to the unused copy, and used at the next start. If it
  does not reach the desktop, the old copy starts again. Kept files are never touched.
- Finish line: a good update works; a changed or unsigned one is refused; a broken one falls back; a power cut during writing leaves the
  old copy usable. If automatic fallback cannot be proven, ship a manual choice in the boot menu and say so.
- Two copies leave about 11 GB for files on a 16 GB stick, so 32 GB becomes the recommendation for Android.
- The release key gets a passphrase, and updates get a separate key. Every kernel patch we carry has an owner, a reason and a source link.
- H5 becomes the default and H6 follows. Add-ons are recorded with version and checksum.

**0.7 Apache, installer.** First target is an external SSD chosen by model, serial number and size; internal disks are refused. Installing
next to Windows comes only after that works, with a saved BitLocker recovery key and a tested way back. Stop if Windows asks for the
recovery key in a run that followed the steps.

**0.8 Wolverine, endurance.** 20 sleep cycles with Wi-Fi, 45-minute processor and graphics load below 85 C, 10 clean starts, two kernel
updates in a row, one undone update. Laboratory side task: check once whether this laptop can start Linux at the level that virtual
machines need (EL2), with the owner's own Windows file; two weekends at most.

**0.9 Nighthawk, freeze.** The rest of the basic security, including encryption of kept files; list of all contents (SBOM) and build record with each
release; two rebuilds of the system image compared.

**1.0 Sherman, stable and universal for ARM64** (stage R3 of "Device reach"). Every line in the support matrix links to a stored result from the exact signed image. The kernel is less than six months
behind. Two updates in a row are proven. A feature that breaks later is moved back to "experimental". The release names what it does not
do. Until someone else repeats the tests, it says "checked by one maintainer".

## After 1.0

Phases refer to [UNIVERSAL-COMPATIBILITY.md](UNIVERSAL-COMPATIBILITY.md). The order of names is the owner's and does not change.

| Version | Codename | Focus (recommended) |
|---|---|---|
| 1.1 | Mustang | Stage R4 of "Device reach": Apple computers and other ARM64 families. The virtual-machine target and the second laptop (closest relative: IdeaPad Slim 5x, 83HL) moved before 1.0. Creative add-on set (GIMP, Krita, Inkscape, Scribus, darktable, Kdenlive) with measured limits. |
| 1.2 | Bulldog | Reliability and security maintenance; Intel/AMD **Linux** programs through FEX; offline reading of files (breakthrough 2). |
| 1.3 | Corsair | **Phase 4:** optional "virtual machine mode" start entry. ARM64 Linux guests first, then a Windows 11 recipe with the user's own licence and without 3D. Needs the 0.8 check to succeed; otherwise only small, slow guests. |
| 1.4 | Phantom | Windows games and 3D programs on the GPU (DXVK, VKD3D-Proton), with measured frame rates. Trials may start as soon as H5 is stable. |
| 1.5 | Super Sherman | Advanced security: Secure Boot, stronger isolation, and a badge that shows what each opened program can reach. |
| 2.0 | Abrams | Second generation: x64, then x86 (stage R5 of "Device reach"). |
| 2.1 | Thunderbolt | Measured translation-speed improvements. |
| 2.2 | Bradley | "Open Anything" fully integrated in the desktop. |
| 2.3 | Stryker | Laptop and mobile operation, including Android apps. |
| 2.4 | Paladin | Mature the 2.x maintenance and migration path. |
| 3.0 | Blackbird | Third generation. |
| 3.1 | Spectre | Specialised emulation: legacy and console platforms. |
| 3.2 | Hornet | Broaden use cases and target profiles. |
| 3.3 | Valkyrie | Validated experimental capabilities, for example macOS command-line tools through Darling, once a tagged Darling release supports ARM64. |
| 4.0 | Banshee | Whatever remains feasible. |

### Breakthrough candidates, strongest first

Hardware support alone will not set FroodzOS apart; other projects already have it. Each candidate starts with a cheap test.

1. **Proven "open anything".** Every release publishes a table of files and programs that were really opened on the laptop, repeatable by
   others. First test: 30 files and 15 programs in 0.5.
2. **Read any file offline.** Turn speech into text, read scans, and summarise with a small local model. First test: a 60-second recording
   and one small model under the heat guard. Offer only speech and scans if the model writes fewer than 8 tokens (about 6 words) per second.
3. **Intel/AMD Linux programs** beside Windows ones. The kernel already uses the 4 KB memory pages that they expect. First test: one
   command-line and one desktop program.
4. **Virtual machine mode from a USB stick.** Reported on this laptop by one project. It needs Secure Boot off, a file from the owner's own
   Windows and extra drivers to keep sound and battery status.
5. **Windows 3D programs on this GPU.** Reported on a faster Snapdragon (about 120 frames per second in one game); no figures for this chip.
6. **AI chip (NPU).** Experiment only. In the one side-by-side test found, on a faster chip, the processor wrote text faster.

### Not planned

Bundling firmware, Windows files or the Steam client; Microsoft 365 or Adobe desktop programs in Wine; opening InDesign files; Blender
until it has a finished ARM64 Linux release; the Windows-side hypervisor (Gunyah) for guests; a change of base distribution before 1.0.

## Sources of the 2026-12-27 review

- Kernel tree with the fixes for this laptop: <https://github.com/jglathe/linux_ms_dev_kit> and its issue 112. Checked in the source: the
  Wi-Fi-after-sleep fix is in the current branch and not in the version FroodzOS uses.
- Reports for the same laptop: <https://arewearmyet.com/models/lenovo-ideapad-slim-3x-15q8x10/>, <https://github.com/SatoruGoj0/DebianOnDragon>,
  <https://github.com/piannelli/popos-ideapad-slim-3x>, <https://gitlab.com/openresearchtools/omarchy-slim3x> (also virtual machines and fan).
- Windows programs: <https://github.com/AndreRH/hangover/releases>, <https://github.com/omacom/omarchy/discussions/22087> (another chip),
  <https://github.com/virtio-win/kvm-guest-drivers-windows/issues/1558>.
- Updates and Secure Boot: <https://www.freedesktop.org/software/systemd/man/latest/systemd-sysupdate.html> (experimental, so not chosen),
  <https://learn.microsoft.com/en-us/windows-hardware/manufacture/desktop/linux-distribution-guidance-handling-2023keys>.
- Android and office: <https://github.com/waydroid/waydroid/issues/2329>, <https://github.com/ONLYOFFICE/DesktopEditors/releases>,
  <https://github.com/darlinghq/darling/pull/1818>.
- AI chip: <https://pkowalski.com/local-llms-snapdragon-x-elite/>.

iOS apps and macOS GUI apps stay *not feasible* unless the technology or the law changes.

There is no automatic date/percentage progression. Security, integrity and legal
checks apply before each artifact, not only at their named later milestone.
Support stays board/configuration-specific. No 4.1+ name or release date is
assigned. See [POLICY.md](POLICY.md) for admission and promotion gates.
