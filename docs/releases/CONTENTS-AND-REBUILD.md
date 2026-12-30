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

## Likely differences between two rebuilds (from reading the build scripts)

- `builder/public-image/build-root.sh:59` `--gpgdir` is the merged root keyring; pacman signature checks can update trustdb or random seed there. Line 19 already creates `$BASE/gnupg`: copy the keyring there and use it as `--gpgdir`.
- `builder/public-image/build-root.sh:80` `$PAC -Sy` refreshes the sync database inside the root at build time, and lines 81 and 85 install whatever the live mirror has. Fix: put the sync database outside the root and pin package versions or a mirror snapshot.
- `builder/public-image/build-root.sh:81` installation writes `%INSTALLDATE%` in `var/lib/pacman/local/*/desc` and current-time lines in `var/log/pacman.log`. Fix: add `--logfile /dev/null` to `PAC` and scrub `INSTALLDATE`, or build under a fixed clock.
- `builder/public-image/build-root.sh:103` `install` writes overlay files with current mtimes (also 106, 116, 178, 189, 206, 226, 227). Fix: add `--preserve-timestamps`, or let `mksquashfs -reproducible` normalize them.
- `builder/public-image/build-root.sh:273` `mksquashfs -mkfs-time` fixes only the filesystem creation time; file and directory times still come from the build. Fix: add `-reproducible` or `-all-time 1794400000`.
- `builder/public-image/build-root.sh:268` `ldconfig -r` rebuilds `etc/ld.so.cache`, a cache that can change with libraries or ldconfig version. Fix: compare only after pinning packages, then accept that path with a reason if it still differs.
- `builder/public-image/build-root.sh:187` `depmod` writes `modules.*` with current mtimes. Fix: covered by `mksquashfs -reproducible`.
- `builder/public-image/build-candidate.sh:104` the record stores `uname -srm` and the current UTC time. Fix: keep them in a separate log or drop the date.
- `builder/public-image/build-candidate.sh:130` passes `BUILD_ID`, and `build-root.sh:253` writes it into `etc/os-release` and `usr/lib/os-release`. Fix: use the same build ID for a rebuild comparison, or accept those two paths.
- `builder/public-image/build-gfx-variant-uki.py:117` runs `stubblify` without `SOURCE_DATE_EPOCH`; PE timestamps or IDs can vary. Fix: add a fixed `SOURCE_DATE_EPOCH` to that environment.
- `builder/public-image/make-usb-image.sh:44` `sfdisk` generates a random disk GUID and partition unique GUID. Fix: give a fixed `label-id` and partition `uuid` in the script.
- `builder/public-image/make-usb-image.sh:46` `mkfs.vfat` generates a random FAT volume serial. Fix: pass a fixed `-i` volume ID.
- `builder/public-image/make-usb-image.sh:48` mounting and copying at lines 50 to 56 gives FAT directory entries current timestamps. Fix: run that section under a fixed clock (faketime) or use SOURCE_DATE_EPOCH-aware tools.
- `builder/public-image/make-usb-image.sh:36` `grub-mkstandalone` embeds the temporary `embedded.cfg` created at line 30 with the current mtime. Fix: `touch -d @1794400000` that file before packaging, or set `SOURCE_DATE_EPOCH`.
- `builder/public-image/make-usb-image.sh:62` the final `.sha256` changes whenever any item above changes. Fix is the items above, not the hash step.
