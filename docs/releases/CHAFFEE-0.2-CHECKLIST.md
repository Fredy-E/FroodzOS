# 0.2 "Chaffee" progress checklist

Roadmap line (`ROADMAP.md`): *Qualify a repeatable persistent live workspace: preserve the already accepted HOME proof and add real
installed-application / settings / tool persistence. Do not repeat the sealed HOME challenge.* Main-goal slice for 0.2: *archive,
document, image and media handlers in the image and a first "Open Anything" launcher.*

Status on 2026-12-02. **0.2 is not reached: the `0.2.0-alpha.1` candidate has not been booted on the laptop.** The proposed scope is
[SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md). Evidence classes follow `POLICY.md`: *unit* = repository tests, *emulator* = QEMU (TCG
virt machine, no laptop hardware), *laptop* = booted on the 83N3 by the owner. The laptop evidence below is from the `0.1.0-alpha.1`
candidate (two boots, 2026-12-02; stage 2 18 pass, 0 fail) and has to be repeated on the 0.2 image.

| # | Criterion | State on the 0.1 alpha candidate | What 0.2 still needs |
|---|---|---|---|
| 1 | Accepted HOME proof preserved | Met on the laptop: home, Wi-Fi and Waydroid binds mounted, home marker survived the reboot | Same checks on the 0.2 image |
| 2 | Installed-application persistence | Met on the laptop: `htop` and a Flatpak Calculator came back after the reboot | Same checks on the 0.2 image |
| 3 | Settings persistence | Met for the home folder and saved Wi-Fi networks; settings outside the home are not covered | Same checks on the 0.2 image |
| 4 | Tool persistence | AppImage helper tested in unit tests only; Nix and Debian add-ons never run on the laptop | The new `appimage-*` checks on the laptop; Nix and Debian stay experimental |
| 5 | "Open Anything" launcher | Unit and emulator only; never clicked, and a refused file showed nothing | One click on the laptop (`human-open-anything`) |
| 6 | Archive / document / image / media handlers | Met: handlers in the image, checked by the emulator markers; fidelity and codecs not measured | Nothing new |
| 7 | Repeatable (more than one boot) | Met: two laptop boots with the persistence partition | Two boots of the 0.2 image |

## What qualification still needs (see `POLICY.md` for the formal gates; this is the project's own reading)
1. The 0.2 image booted on the laptop twice from the keep-files entry, with `fz-accept` stage 1 and stage 2.
2. A signed pre-release whose notes list tested and untested items without softening, published only with the owner's authorisation.
3. The open hardware items stay in the notes: left/right swap on some boots, Wi-Fi after resume (suspend is disabled), HDMI and USB-C display, GPU acceleration.

## How to try the new pieces (for the owner)
See "Using fz-app" in `docs/PERSISTENT-APPS.md` and "Categories" in `docs/FZ-OPEN.md`.
