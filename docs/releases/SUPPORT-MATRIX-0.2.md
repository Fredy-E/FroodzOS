# Proposed support scope of the 0.2 Chaffee alpha (Lenovo 83N3 only)

**Proposed, not accepted.** `POLICY.md` asks every release to name its declared support scope and to qualify only that. This page is
the proposal for `0.2.0-alpha.1`. No tag or release exists; the owner decides after the laptop test.

## What 0.2 adds to the 0.1 scope
Everything in [SUPPORT-MATRIX-0.1.md](SUPPORT-MATRIX-0.1.md) "Supported" is carried over and must pass again on the 0.2 image. 0.2 is the
"repeatable persistent live workspace" of [ROADMAP.md](ROADMAP.md):

| Area | Claim | Check in `fz-accept` |
|---|---|---|
| Repeatable persistent boot | Two boots of the same image from the boot menu entry "keep files, with sound (needs FROODZ_PERSIST)", with a normal shutdown between them | `persist`, `prev-shutdown`, `home-survived` |
| Installed apps survive | Arch packages and Flatpak apps installed with `fz-app` are there after the reboot (cached packages are reinstalled without the network) | `app-install`, `app-record`, `app-survived`, `restore-unit`, `flatpak`, `flatpak-survived` |
| Added tools survive | A program added as an AppImage with `fz-app appimage` is still there, still runs and still has its menu entry after the reboot | `appimage-install`, `appimage-copy`, `appimage-menu`, `appimage-survived`, `appimage-runs`, `appimage-cleanup` |
| Settings survive | KDE and application settings in the home folder, and saved Wi-Fi networks | `home-survived`, `wifi` |
| "Open Anything" | The Dolphin right-click entry and the launcher open a file in its viewer, or show a notification for a kind they only explain; the file is never executed by `fz-open` | `open-anything`, `open-anything-menu`, `human-open-anything` |
| Archive, document, image and media files | Ark, Okular, Gwenview, Kate and VLC are in the image | emulator package and handler markers; layout fidelity and codec coverage are not measured |

## Experimental (shipped, no claim of working)
- The persistent Nix store, Debian containers and the COSMIC session added with `fz-addon`: never run on the laptop.
- Windows programs through Wine and FEX, Microsoft 365 as web apps (needs a Microsoft account), Waydroid, the record mode.

## Not supported (same as 0.1)
- Suspend and resume, and Wi-Fi after resume (suspend is disabled).
- HDMI and USB-C display output (the display driver is switched off), GPU acceleration.
- Camera, microphone array, fingerprint reader, sensors, Bluetooth audio, hibernation.
- Installing to the internal disk; any other board or laptop; in-place update from 0.1; the native Hermes workstation.

## Known limits
- The left and right speakers were swapped on 1 of the 5 boots whose speaker test was recorded; the cause is unknown and `fz-swap-lr`
  swaps them back.
- Reinstalling pacman packages onto a newer base image can partially upgrade it (`PERSISTENT-APPS.md`, "Honest limitation").
- Settings that a program keeps outside the home folder are not preserved.

## Evidence
None for the 0.2 image yet. Emulator results are never hardware evidence. The persistence rows for home, packages and Flatpak passed on
the laptop with the 0.1 alpha candidate (2026-12-02); they have to pass again on the 0.2 image.
