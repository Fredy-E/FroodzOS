# Support scope of the 0.3 Hellcat alpha (Lenovo 83N3 only)

**Accepted by the owner on 2026-12-04 and released the same day as `v0.3.0-alpha.1`.** `POLICY.md` asks every release to name its
declared support scope and to qualify only that.

## What 0.3 adds to the 0.2 scope
Everything in [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md) "What 0.2 adds" stays. 0.3 is the "Windows programs through Wine with FEX"
step of [ROADMAP.md](ROADMAP.md). The claim is deliberately narrow: **the pinned test programs**, not Windows programs in general.

| Area | Claim | Check in `fz-accept` |
|---|---|---|
| Windows ARM64 programs | The official 7-Zip 26.06 ARM64 installer run with `fz-wine-run` installs, and the installed program starts | `windows-install-arm64`, `windows-run-arm64` |
| Windows x64 programs (emulated by FEX) | The same with the official 7-Zip 26.06 x64 installer | `windows-install-x64`, `windows-run-x64` |
| Installed programs survive a restart | On a boot that keeps files, both installed programs still start after a normal shutdown and restart | `windows-survived-arm64`, `windows-survived-x64`, `windows-cleanup` |
| Containment | A program run with `fz-wine-run` cannot read the user's home folder (on a boot that keeps files this includes the kept home) and cannot reach the desktop's D-Bus session bus. Software kept outside the home folder (Flatpak apps, downloaded packages, the Nix store, Waydroid's images) stays visible to it, read-only; containment, not a guarantee (see "Safety rules" in [WINDOWS-PROGRAMS.md](WINDOWS-PROGRAMS.md)) | unit tests; builder probe of the r46 release candidate (2026-12-03); last laptop probe on `0.2.0-alpha.2` |

## Experimental (shipped, no claim of working)
- Any other Windows program, including 32-bit x86 programs.
- **Microsoft Office / Microsoft 365:** the web apps open in their own window. Trial asked for by the roadmap (2026-12-04, release
  candidate r46, owner's report): signing in to Word for the web **worked** and was still there after a restart. No other web app is
  reported. A desktop Microsoft Office through Wine is not supported and no working result exists.
- The persistent Nix store, Debian containers and the COSMIC session added with `fz-addon`, Waydroid, the record mode.

## Not supported
- Windows programs that need DirectX 3D, Vulkan or anti-cheat (no GPU driver); a Windows VM.
- Everything listed as not supported in [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md): suspend, external displays, GPU acceleration,
  camera and microphones, installing to the internal disk, in-place update, any other board.

## Evidence
- Laptop, 2026-12-03, `0.3.0-dev.1` test image r43 from the test boot menu: stage 1 34 passed, 0 failed; after a restart stage 2 23
  passed, 0 failed, with both 7-Zip programs installed and still starting. The Open Anything click was confirmed from the log.
- That image still made the shared Windows files on the stick (first program ever: 183 s).
- Laptop, 2026-12-03, test image r44 from the test boot menu, with the shared Windows files in the image: stage 1 34 passed, 0 failed; stage 2 23 passed,
  0 failed; first program ever 23 s. One run each; r44 is a test image, not a release candidate.
- Laptop, 2026-12-04, release candidate r46 (build `hellcat-public-alpha-20261203.2`) from the test boot menu: stage 1 34 passed,
  0 failed, 5 skipped; after a restart stage 2 23 passed, 0 failed, 1 skipped, with both 7-Zip programs still starting. First program
  ever 24 s; first start of the ARM64 program after the restart 40 s. One run each.

## Not done for this alpha
1. Native boot of the **release image's own menu** from a freshly written image (never done for any release so far).
2. The record-mode screen-capture stop timeout seen on r44 was not seen on either r46 boot, but no journal backlog was waiting then.
3. `POLICY.md` gate 1 was not run, and the two Helium rights points stay open (owner decision, see [CURRENT.md](CURRENT.md)).
