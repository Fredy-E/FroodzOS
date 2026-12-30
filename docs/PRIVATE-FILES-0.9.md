# fz-private 0.9: private files on the keep-files stick

`fz-private` keeps selected files in an encrypted LUKS2 container file on the
stick's keep-files partition (`FROODZ_PERSIST`, normally mounted at
`/run/fz-persist`). The container is the file `/run/fz-persist/private.luks`:
an ext4 filesystem inside the LUKS2 container. Existing files on the stick are
not touched, and the partition itself is not encrypted.

## What it protects

- Files stored inside the container while it is closed. The container file is protected by LUKS2 with argon2id (1 GiB memory cost) and stays mode 0600.
- Opening it needs the passphrase, typed directly into cryptsetup's own terminal prompt. The container is one file, so it can be copied or backed up.

## What it does not protect

- An open container: the files are readable and writable at `/run/fz-private` by the user `live` and by root. Anyone who can use the unlocked desktop can read them.
- Memory: passphrases and file contents can be in RAM while the container is open or being opened. Swap is not controlled by this tool.
- Files outside it: everything else on the keep-files partition (home folder,
  browser profiles, saved Wi-Fi networks, apps) remains readable on the stick.
- A lost passphrase means lost files. There is no recovery key and no delete command; keep a backup of the passphrase and of the container file.
- A damaged container or a pulled stick during a write can lose the files in
  it. Close it before unplugging the stick.
- Other programs running as root, kernel bugs and physical access to an open
  session are outside this design.

## How to use it

Use a terminal. Root is needed for `create`, `open` and `close`; `status` does
not need root.

1. Boot with the "keep files" menu entry so the keep-files partition is really
   mounted at `/run/fz-persist` (not the temporary RAM overlay).
2. Create a container once, with a size in MiB (at least 64; at least 512 MiB
   must stay free on the partition):

       sudo fz-private create --size-mib 1024

   Cryptsetup asks for a new passphrase twice, then once more to prepare the
   file system inside. If any step fails, the file created by
   that run is removed and the tool says so.
3. Open it after login:

       sudo fz-private open

   Type the passphrase at cryptsetup's prompt. The container is mounted at
   `/run/fz-private` (owner `live`, mode 0700, options `nosuid,nodev`). Put
   private files there. If it is already open, `open` says so and exits 0.
4. Close it before logging out or unplugging the stick:

       sudo fz-private close

   The tool unmounts `/run/fz-private` and closes the LUKS2 mapping. If a
   program still uses the folder, the unmount is refused and the container
   stays open; close the program and try again. There is no lazy or forced
   unmount.
5. Check the state at any time: `fz-private status` or `status --json`.

`create` needs `cryptsetup`, `fallocate`, `mkfs.ext4`, device-mapper, loop
devices and dm-crypt kernel support. `open` and `close` need `cryptsetup` and
the kernel support. Before changing anything the tool checks what is missing
and explains it. Without a terminal, `create` and `open` refuse. Symlinks at
the container path or the mount point are refused. The container is not
mounted at start; do not add it to `/etc/fstab`, because a boot prompt is not
visible on the target laptop.

## Status

Unit tests use a fake command runner. `builder/public-image/qemu-private.py` runs the real encryption in the emulator (2026-12-30: 14 of 14
checks passed). This feature is not proven on the laptop yet.
