# 0.2 "Chaffee" progress checklist

Roadmap line (`ROADMAP.md`): *Qualify a repeatable persistent live workspace: preserve the already accepted HOME proof and add real
installed-application / settings / tool persistence. Do not repeat the sealed HOME challenge.* Main-goal slice for 0.2: *archive,
document, image and media handlers in the image and a first "Open Anything" launcher.*

Status on 2026-12-02. **The criteria below are met on the `0.2.0-alpha.1` candidate; 0.2 is not released.** The proposed scope and the
laptop evidence are in [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md). Evidence classes follow `POLICY.md`: *unit* = repository tests,
*emulator* = QEMU (TCG virt machine, no laptop hardware), *laptop* = booted on the 83N3 by the owner (2026-12-02: stage 1 29 pass, 1
fail; stage 2 21 pass, 0 fail; a third boot for Open Anything).

| # | Criterion | State on the 0.2.0-alpha.1 candidate | Limit |
|---|---|---|---|
| 1 | Accepted HOME proof preserved | Met on the laptop: home, Wi-Fi and Waydroid binds mounted, home marker survived the reboot | |
| 2 | Installed-application persistence | Met on the laptop: `htop` and a Flatpak Calculator came back after the reboot | |
| 3 | Settings persistence | Met for the home folder and saved Wi-Fi networks | Settings outside the home are not covered |
| 4 | Tool persistence | Met on the laptop for AppImage (`appimage-*` checks) | Nix and Debian add-ons never run on the laptop (experimental) |
| 5 | "Open Anything" launcher | Met on the laptop: the right-click entry opened a text file and showed a notification for a `.deb` | The stage 1 answer was a fail given without using Dolphin |
| 6 | Archive / document / image / media handlers | Met: handlers in the image, checked by the emulator markers | Fidelity and codecs not measured |
| 7 | Repeatable (more than one boot) | Met: three laptop boots with the persistence partition | Test boot menu, not the release menu |

## What qualification still needs (see `POLICY.md` for the formal gates; this is the project's own reading)
1. The owner's acceptance of the proposed scope.
2. A signed pre-release whose notes list tested and untested items without softening, published only with the owner's authorisation.
3. The open hardware items stay in the notes: left/right swap on some boots, Wi-Fi after resume (suspend is disabled), HDMI and USB-C display, GPU acceleration.

## How to try the new pieces (for the owner)
See "Using fz-app" in `docs/PERSISTENT-APPS.md` and "Categories" in `docs/FZ-OPEN.md`.
