# Contents list, build record and rebuild comparison (0.9 tools)

`build-candidate.sh` runs the first two in its stage `contents` and puts `contents.spdx.json` and `build-record.json` beside
the record of the candidate. The third one is run by hand. They can also be run on an older candidate as shown here.
They use only the Python 3 standard library and none of them signs anything.

## 1. Contents list (SBOM)

Unpack the candidate root (`unsquashfs -d root airootfs-<name>.sfs`), then:

```
python3 -B tools/make-sbom.py root --overlay builder/public-image/rootfs-overlay \
  --file main=build/uki-<name>/froodzos-maverick-dspN2.efi \
  --file tp=build/uki-<name>/froodzos-maverick-tp.efi \
  --file next=build/uki-<name>/froodzos-next.efi \
  --created 2026-12-30T00:00:00Z --out sbom.json
```

It writes SPDX 2.3 JSON from `var/lib/pacman/local/*/desc` and `files`: each package has
name, version, architecture, declared licence text, upstream URL and no packager name.
Each overlay file no package owns and each `--file` boot image is listed with its SHA-256.
A broken or missing package entry stops the tool. Licence text that is not a valid SPDX
expression becomes `NOASSERTION` with the declared text kept in `licenseComments`. Same
input and same `--created` give the same bytes; no build path, user or computer name is
written. It proves those packages and files existed with these hashes in the input root.
It does not prove package files on disk match the database, legal clearance, absence of
vulnerabilities, or that a boot image came from the same commit.

## 2. Build record

```
python3 -B tools/make-build-record.py \
  --record build/v04/cand-<name>/record.txt \
  --package-file build/<name>-installed.txt --out build-record.json
```

Arguments can replace or complete the record: `--source-commit <40 hex> --build-id <id>
--input LABEL=SHA256 --input-file LABEL=PATH --output LABEL=SHA256 --output-file
LABEL=PATH`. It writes an in-toto statement with a SLSA provenance v1 style predicate.
Source commit, build ID, pinned root hash, package files hash, kernel hash and at least
one output hash are required; a missing input is an error. It proves the named inputs
and outputs had these SHA-256 values when written. It does not claim any SLSA level: the
statement is unsigned and does not prove the builder, clean environment or repeatability.
Signing is a later owner decision.

## 3. Two unpacked roots compared

```
python3 -B tools/compare-roots.py root-a root-b --json compare.json --accept accepted.txt
```

It compares file list, type, mode, owner numbers (uid/gid), link target, content SHA-256
and modification time separately. It never follows a symlink out of a root folder; an
unreadable file or folder is an error. Exit 0 is equal after accepted lines, 1 is
different, 2 is error. JSON has `only_in_a`, `only_in_b`, `content_differs`,
`only_metadata_differs`, `timestamps_differ`, `details`, `accepted` and
`unused_acceptances`. Accepted lines are `GROUP PATH REASON`, for example
`timestamps usr/share/doc/gzip/README timestamps are not shipped`; groups are
`only-in-a`, `only-in-b`, `content`, `metadata`, `timestamps`. A line matching no current
difference is reported in `unused_acceptances`. It proves the unpacked trees are equal
under these rules and accepted lines; it does not prove squashfs or image bytes are
equal, bootability, or that an accepted difference is harmless.

## Repeatable build switch (FZ_EPOCH)

This is optional. With `FZ_EPOCH` unset, every command line and output stays as it was before. `FZ_EPOCH=<seconds>`
must be digits only: `build-candidate.sh` refuses any other value and exports `FZ_EPOCH`, `SOURCE_DATE_EPOCH` and
the build id to every stage; it writes `epoch <seconds>` into `record.txt` (on each stage, once).

### Controlled now with FZ_EPOCH

- **Root (`build-root.sh`)**:
  - `pacman` runs with `--logfile /dev/null`, so `var/log/pacman.log` is not written or changed in the image.
  - The image keyring is copied to `$BASE/gnupg` and used as `--gpgdir`. Signature checking is unchanged
    (`SigLevel = Required DatabaseOptional`, `LocalFileSigLevel = Required`); nothing is weakened.
  - `%INSTALLDATE%` in the local package database `desc` files copied up by this run (packages installed or
    upgraded in this run) is set to the epoch.
  - Files and folders that this run wrote and that are newer than the epoch get the epoch as their date. Older dates stay as the packages
    set them, because Python and the font system compare them with their caches. `mksquashfs` gets the epoch as the time of the file system.
- **Random and volatile files (what was already done and what changed)**:
  - Keyring random seed (`etc/pacman.d/gnupg/random_seed`) and trustdb (`trustdb.gpg`): `build-root.sh` already
    kept the image keyring in the input root, but used that root keyring directly as `--gpgdir`, so pacman could
    change it. Changed: with `FZ_EPOCH` pacman uses the copy under `$BASE/gnupg`, leaving the image keyring
    byte-for-byte as in the input root.
  - `etc/machine-id`: `build-root.sh` did not touch it; the input root is already built with an empty one. Changed:
    with `FZ_EPOCH` an existing `etc/machine-id` is truncated to 0 bytes (if absent it stays absent).
  - `var/lib/systemd/random-seed`: `build-root.sh` did not touch it. Changed: with `FZ_EPOCH` it is removed, so
    systemd creates it on first boot.
- **Prepared Windows settings (`opt/wine-base`)**: `fix-wine-registry.py` gives every registry key the epoch as its date and derives the
  three random ids from the build id. `var/cache/ldconfig/aux-cache` is left out; ldconfig makes it again.
- **Boot images (UKIs)**: `build-candidate.sh` exports `SOURCE_DATE_EPOCH` to every step, including the `objcopy`
  calls. `build-gfx-variant-uki.py` passes `SOURCE_DATE_EPOCH` (and `FZ_EPOCH`) to the `stubblify`/`ukify`
  environment and fixes the input file times. The newc archives written by `swap-initrd-modules.py` and
  `build-gfx-variant-uki.py` use the fixed time for their entries and a sorted file/directory order.
- **USB image (`make-usb-image.sh`)**: the disk GUID, each partition unique GUID and each FAT volume serial are
  derived from SHA-256 of the build id plus a fixed label (`disk`, `partition:<name>`, `fat:<name>`). The same
  build id therefore reproduces them and a different build id gives different values. `embedded.cfg` is touched to
  the epoch and `grub-mkstandalone` gets `SOURCE_DATE_EPOCH`. Files are copied with
  mtools, which takes creation and change times from the epoch; on a mounted FAT the creation time would always be the present time. Layout, sizes, types, labels and the `FZ_SLOT_B_MIB` second partition are unchanged.
- **Packages (`FZ_EXPECT_PACKAGES`)**: the mirror is not pinned. Optionally set `FZ_EXPECT_PACKAGES=<file>` to a
  recorded installed list; `build-candidate.sh` stage `root` compares it with `<build-dir>/<name>-installed.txt`
  after the root build and stops with a diff on any difference. A missing expected file is refused before the build.

### Not controlled

- **The mirror and package versions**: `pacman -Sy` still refreshes the mirror's sync database and installs
  whatever the live mirror has; without a matching `FZ_EXPECT_PACKAGES` list, package versions can differ between
  builds.
- **Tool versions and their output**: pacman and package scriptlets, `ldconfig` (`etc/ld.so.cache`), `depmod`,
  `objcopy`, `stubblify`/`ukify`, `grub-mkstandalone`, `sfdisk`, `mkfs.vfat`/dosfstools and the exact
  `mksquashfs` version (only the two required options are checked, not its version) are not pinned. `record.txt`
  still records the builder `uname` and UTC time, and the contents list uses the build time; those are not part of
  the root/boot-image/USB byte comparison. Package tools may also generate other files not listed above.
- **Two whole builds were compared on 2026-12-30:** system part, all three boot images and the finished USB image had the same bytes (image
  SHA-256 `b93c83074b523d2a...`). Same computer, same day, same package versions. A rebuild on another computer or on a later day has not
  been tried; for a later day the mirror must still have the recorded package versions (`FZ_EXPECT_PACKAGES`).