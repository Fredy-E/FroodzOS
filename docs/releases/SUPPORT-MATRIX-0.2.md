# Support scope of the 0.2 Chaffee alpha (Lenovo 83N3 only)

**Accepted by the owner on 2026-12-02** for `0.2.0-alpha.1` ([release notes](RELEASE-NOTES-0.2.0-alpha.1-chaffee.md)). `POLICY.md` asks
every release to name its declared support scope and to qualify only that.

`0.2.0-alpha.2` (2026-12-03, a security update of the Windows launcher) keeps this scope unchanged; its
[release notes](RELEASE-NOTES-0.2.0-alpha.2-chaffee.md) say what was and was not repeated on it.

## What 0.2 adds to the 0.1 scope
Everything in [SUPPORT-MATRIX-0.1.md](SUPPORT-MATRIX-0.1.md) "Supported" is carried over. Not all of it was repeated on the 0.2 image:
the desktop, touchpad, brightness and left/right speaker checks rest on earlier images (see "Evidence"). 0.2 is the "repeatable
persistent live workspace" of [ROADMAP.md](ROADMAP.md):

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
- `speaker-test` run from a terminal made no sound on the laptop on 2026-12-02, while the speaker test in System Settings worked. The
  cause was not investigated.
- Reinstalling pacman packages onto a newer base image can partially upgrade it (`PERSISTENT-APPS.md`, "Honest limitation").
- Settings that a program keeps outside the home folder are not preserved.

## Evidence
Laptop, 2026-12-02, with the `0.2.0-alpha.1` root (`airootfs.sfs` SHA-256 starting `70d57bf2`, build
`chaffee-public-alpha-20261202.1`). It was booted from a test boot menu on the stick with `fz_sound=1 fz_persist=1` and record logging:
the same root and boot image as the release image, not the release image's own menu. Emulator results are never hardware evidence.

- `fz-accept` stage 1: 29 pass, 1 fail, 5 skipped. Stage 2: 21 pass, 0 fail. The home marker, the `htop` package, a Flatpak Calculator
  and the test AppImage were there after the reboot, and the previous shutdown had left the stick clean.
- The stage 1 failure was the Open Anything question. The record log shows that Dolphin was not used while it was asked, so it was
  repeated on a third boot: "Open with Open Anything" opened a text file in KWrite and showed a notification for a `.deb` file (owner
  report; the log shows both launches).
- Audio: the voice question was skipped. The owner reported that the speaker test in System Settings worked. Left/right order was not
  recorded on this image. The 0.1 check `human-sound` is retired at the owner's request after this image.
- The desktop, touchpad and brightness questions were not asked again on this image (confirmed on earlier images).
