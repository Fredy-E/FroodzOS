# Support scope of the 0.3 Hellcat alpha (Lenovo 83N3 only) — DRAFT

**Proposed 2026-12-03. Not accepted by the owner; no 0.3 release exists.** `POLICY.md` asks every release to name its declared support
scope and to qualify only that.

## What 0.3 would add to the 0.2 scope
Everything in [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md) "What 0.2 adds" stays. 0.3 is the "Windows programs through Wine with FEX"
step of [ROADMAP.md](ROADMAP.md). The claim is deliberately narrow: **the pinned test programs**, not Windows programs in general.

| Area | Proposed claim | Check in `fz-accept` |
|---|---|---|
| Windows ARM64 programs | The official 7-Zip 26.06 ARM64 installer run with `fz-wine-run` installs, and the installed program starts | `windows-install-arm64`, `windows-run-arm64` |
| Windows x64 programs (emulated by FEX) | The same with the official 7-Zip 26.06 x64 installer | `windows-install-x64`, `windows-run-x64` |
| Installed programs survive a restart | On a boot that keeps files, both installed programs still start after a normal shutdown and restart | `windows-survived-arm64`, `windows-survived-x64`, `windows-cleanup` |
| Containment | A program run with `fz-wine-run` cannot read the home folder or the kept files and cannot reach the desktop's D-Bus session bus (see "Safety rules" in [WINDOWS-PROGRAMS.md](WINDOWS-PROGRAMS.md)); containment, not a guarantee | unit tests and a builder probe; last laptop probe on `0.2.0-alpha.2` |

## Experimental (shipped, no claim of working)
- Any other Windows program, including 32-bit x86 programs.
- **Microsoft Office / Microsoft 365:** the web apps open in their own window; **signing in has not been tried** on this laptop. The
  roadmap asks for that trial and a stated result before 0.3.
- The persistent Nix store, Debian containers and the COSMIC session added with `fz-addon`, Waydroid, the record mode.

## Not supported
- Windows programs that need DirectX 3D, Vulkan or anti-cheat (no GPU driver); a Windows VM.
- Everything listed as not supported in [SUPPORT-MATRIX-0.2.md](SUPPORT-MATRIX-0.2.md): suspend, external displays, GPU acceleration,
  camera and microphones, installing to the internal disk, in-place update, any other board.

## Evidence so far
- Laptop, 2026-12-03, `0.3.0-dev.1` test image r43 from the test boot menu: stage 1 34 passed, 0 failed; after a restart stage 2 23
  passed, 0 failed, with both 7-Zip programs installed and still starting. The Open Anything click was confirmed from the log.
- That image still made the shared Windows files on the stick (first program ever: 183 s).
- Laptop, 2026-12-03, test image r44 with the shared Windows files in the image: stage 1 34 passed, 0 failed; stage 2 23 passed,
  0 failed; first program ever 23 s. One run each; r44 is a test image, not a release candidate.

## Still open before a 0.3 alpha
1. Laptop run of the release candidate (both `fz-accept` stages).
2. Native boot of the **release image's own menu** from a freshly written image (never done for any release so far).
3. The Microsoft 365 web sign-in trial (needs the owner's account).
4. The record-mode screen-capture stop timeout: it happened again on the first r44 boot, so the first change did not fix it. The
   recorder was still writing a journal backlog; it now leaves the backlog when told to stop. Not yet tried on the laptop.
5. Release steps: owner authorisation (gate 6), signing, rights review, source offer.
