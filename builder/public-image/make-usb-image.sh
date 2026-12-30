#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Assemble a raw GPT disk image (one FAT32 partition labelled KESTREL_A64) from pre-built parts, without root:
#   standalone GRUB (own build from the Arch Linux ARM grub package), UKI(s), grub.cfg, fonts, and the live root squashfs.
#
#   make-usb-image.sh <out.img> <airootfs.sfs> <basedir> <grub.cfg> <uki.efi> [<uki.efi> ...]
#
# Layout written:  /EFI/BOOT/BOOTAA64.EFI  /EFI/Linux/<uki>  /boot/grub/grub.cfg  /boot/grub/arm64-efi/*.mod
#                  /<basedir>/aarch64/airootfs.sfs
# Environment: FZ_FONT_DIR (optional dir of .pf2 fonts copied to /boot/grub/fonts).
#              FZ_SLOT_B_MIB (optional whole MiB): add an empty FAT32 FROODZ_B partition after KESTREL_A64.
#              FZ_GRUBDIR (optional, default /usr/lib/grub/arm64-efi) for the GRUB module directory.
set -euo pipefail
OUT=$1; SFS=$2; BASE=$3; CFG=$4; shift 4
EPOCH_SET=0
case "${FZ_EPOCH:-}" in
  '') ;;
  *[!0-9]*) echo "FZ_EPOCH must be digits only (seconds since 1970)"; exit 2 ;;
  *) EPOCH_SET=1 ;;
esac
if [ "$EPOCH_SET" = 1 ]; then
  BUILD_ID=${FZ_BUILD_ID:-${CAND_BUILD_ID:-}}
  [ -n "$BUILD_ID" ] || { echo "FZ_BUILD_ID must be set when FZ_EPOCH is set"; exit 2; }
  export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH="$FZ_EPOCH"
  epoch_guid() {
    printf '%s:%s' "$BUILD_ID" "$1" | sha256sum | cut -c1-32 | sed -E 's/^(.{8})(.{4})(.{4})(.{4})(.{12})$/\1-\2-\3-\4-\5/'
  }
  epoch_serial() {
    printf '%s:%s' "$BUILD_ID" "$1" | sha256sum | cut -c1-8 | tr 'a-f' 'A-F'
  }
  DISK_GUID=$(epoch_guid disk)
  PART_A_GUID=$(epoch_guid partition:KESTREL_A64)
  PART_B_GUID=$(epoch_guid partition:FROODZ_B)
  FAT_A_SERIAL=$(epoch_serial fat:KESTREL_A64)
  FAT_B_SERIAL=$(epoch_serial fat:FROODZ_B)
fi

# The live root must carry the internal-disk read-only protection that build-root.sh installs, and its
# sysinit.target.wants enable link. Refuse an older or incomplete root before anything is written to OUT.
command -v unsquashfs >/dev/null || { echo "unsquashfs not found (install squashfs-tools)"; exit 2; }
SFS_LIST=$(unsquashfs -l "$SFS" | sed 's#^squashfs-root/##') || { echo "cannot list $SFS with unsquashfs"; exit 2; }
MISSING=
for f in usr/local/sbin/fz-internal-disk-ro etc/systemd/system/fz-internal-disk-ro.service etc/systemd/system/sysinit.target.wants/fz-internal-disk-ro.service; do
  grep -xF "$f" >/dev/null <<< "$SFS_LIST" || MISSING="${MISSING:+$MISSING, }$f"
done
[ -z "$MISSING" ] || { echo "root squashfs lacks the internal-disk read-only protection: $MISSING"; exit 2; }

W=$(mktemp -d /tmp/mkimg.XXXXXX)
trap 'rm -rf "$W"' EXIT
GRUBDIR=${FZ_GRUBDIR:-/usr/lib/grub/arm64-efi}
test -d "$GRUBDIR" || { echo "no $GRUBDIR (install the grub package)"; exit 2; }

# embedded config: find the partition by label, then load the real menu from it
cat > "$W/embedded.cfg" <<'EOF'
search --no-floppy --label KESTREL_A64 --set=root
set prefix=($root)/boot/grub
configfile $prefix/grub.cfg
EOF
MODS="mmap part_gpt part_msdos fat ext2 search search_label normal configfile linux chain gfxterm all_video efi_gop font echo test regexp smbios loadenv gzio terminal"
if [ "$EPOCH_SET" = 1 ]; then
  touch -d "@$FZ_EPOCH" "$W/embedded.cfg"
  SOURCE_DATE_EPOCH="$FZ_EPOCH" grub-mkstandalone -O arm64-efi -o "$W/BOOTAA64.EFI" --modules="$MODS" "boot/grub/grub.cfg=$W/embedded.cfg" >/dev/null
else
  grub-mkstandalone -O arm64-efi -o "$W/BOOTAA64.EFI" --modules="$MODS" "boot/grub/grub.cfg=$W/embedded.cfg" >/dev/null
fi

# size: payload + 5 percent + 64 MiB slack, rounded up to whole MiB, plus 2 MiB for the partition table and alignment
BYTES=$(stat -c %s "$SFS" "$CFG" "$W/BOOTAA64.EFI" "$@" | awk '{s+=$1} END {print s}')
MOD_BYTES=$(du -sb "$GRUBDIR" | cut -f1)
TOTAL=$(( (BYTES + MOD_BYTES) * 105 / 100 + 64*1024*1024 ))
SLOT_B_MIB=${FZ_SLOT_B_MIB:-0}
if [ -n "${FZ_SLOT_B_MIB:-}" ]; then
  case "$FZ_SLOT_B_MIB" in
    ''|*[!0-9]*) echo "FZ_SLOT_B_MIB must be a whole number of MiB (got: $FZ_SLOT_B_MIB)"; exit 2 ;;
  esac
  SLOT_B_MIB=$((10#$FZ_SLOT_B_MIB))
fi
SYS_BYTES=$(stat -c %s "$SFS" "$@" | awk '{s+=$1} END {print s}')
MIN_SLOT_B_MIB=$(( (SYS_BYTES + 64*1024*1024 + 1048575) / 1048576 ))
if [ "$SLOT_B_MIB" -ne 0 ] && [ "$SLOT_B_MIB" -lt "$MIN_SLOT_B_MIB" ]; then
  echo "FZ_SLOT_B_MIB=$SLOT_B_MIB MiB is too small: this image's system files need at least ${MIN_SLOT_B_MIB} MiB (system files plus 64 MiB free)"
  exit 2
fi
if [ "$SLOT_B_MIB" -eq 0 ]; then
  MIB=$(( (TOTAL + 1048575) / 1048576 + 2 + ${FZ_IMG_SLACK_MB:-0} ))   # FZ_IMG_SLACK_MB: extra free MiB (QEMU recorder tests need > 3 GB free on the stick)
  rm -f "$OUT"; truncate -s "${MIB}M" "$OUT"
  if [ "$EPOCH_SET" = 1 ]; then
    printf 'label: gpt\nlabel-id: %s\nstart=2048, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, uuid=%s, name="KESTREL_A64"\n' "$DISK_GUID" "$PART_A_GUID" | sfdisk --quiet "$OUT"
    PART_SECT=$(( (MIB * 2048) - 2048 - 2048 ))          # leave the GPT backup area at the end
    mkfs.vfat -F 32 -n KESTREL_A64 --offset 2048 -i "$FAT_A_SERIAL" "$OUT" $(( PART_SECT / 2 )) >/dev/null
  else
    printf 'label: gpt\nstart=2048, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="KESTREL_A64"\n' | sfdisk --quiet "$OUT"
    PART_SECT=$(( (MIB * 2048) - 2048 - 2048 ))          # leave the GPT backup area at the end
    mkfs.vfat -F 32 -n KESTREL_A64 --offset 2048 "$OUT" $(( PART_SECT / 2 )) >/dev/null
  fi
else
  A_MIB=$(( (TOTAL + 1048575) / 1048576 + 2 + ${FZ_IMG_SLACK_MB:-0} ))
  MIB=$(( A_MIB + SLOT_B_MIB ))
  PART_SECT=$(( (A_MIB - 2) * 2048 ))                   # KESTREL_A64 ends 1 MiB before the old end, on a 1 MiB boundary
  B_START=$(( 2048 + PART_SECT ))                       # directly after KESTREL_A64, aligned to 1 MiB
  B_SECT=$(( SLOT_B_MIB * 2048 ))
  rm -f "$OUT"; truncate -s "${MIB}M" "$OUT"
  if [ "$EPOCH_SET" = 1 ]; then
    printf 'label: gpt\nlabel-id: %s\nstart=2048, size=%d, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, uuid=%s, name="KESTREL_A64"\nstart=%d, size=%d, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, uuid=%s, name="FROODZ_B"\n' "$DISK_GUID" "$PART_SECT" "$PART_A_GUID" "$B_START" "$B_SECT" "$PART_B_GUID" | sfdisk --quiet "$OUT"
    mkfs.vfat -F 32 -n KESTREL_A64 --offset 2048 -i "$FAT_A_SERIAL" "$OUT" $(( PART_SECT / 2 )) >/dev/null
    mkfs.vfat -F 32 -n FROODZ_B --offset "$B_START" -i "$FAT_B_SERIAL" "$OUT" $(( B_SECT / 2 )) >/dev/null
  else
    printf 'label: gpt\nstart=2048, size=%d, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="KESTREL_A64"\nstart=%d, size=%d, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name="FROODZ_B"\n' "$PART_SECT" "$B_START" "$B_SECT" | sfdisk --quiet "$OUT"
    mkfs.vfat -F 32 -n KESTREL_A64 --offset 2048 "$OUT" $(( PART_SECT / 2 )) >/dev/null
    mkfs.vfat -F 32 -n FROODZ_B --offset "$B_START" "$OUT" $(( B_SECT / 2 )) >/dev/null
  fi
fi
if [ "$EPOCH_SET" = 1 ]; then
  # mtools writes creation and change times from SOURCE_DATE_EPOCH; a mounted FAT always gets the present time as creation time
  trap 'rm -rf "$W"' EXIT
  A="$OUT@@1048576"
  mmd -i "$A" ::/EFI ::/EFI/BOOT ::/EFI/Linux ::/boot ::/boot/grub ::/boot/grub/arm64-efi ::/boot/grub/fonts "::/$BASE" "::/$BASE/aarch64"
  mcopy -i "$A" "$W/BOOTAA64.EFI" ::/EFI/BOOT/BOOTAA64.EFI
  for u in "$@"; do mcopy -i "$A" "$u" "::/EFI/Linux/$(basename "$u")"; done
  mcopy -i "$A" "$CFG" ::/boot/grub/grub.cfg
  for f in "$GRUBDIR"/*.mod "$GRUBDIR"/*.lst; do [ ! -e "$f" ] || mcopy -i "$A" "$f" ::/boot/grub/arm64-efi/; done
  if [ -n "${FZ_FONT_DIR:-}" ]; then for f in "$FZ_FONT_DIR"/*.pf2; do mcopy -i "$A" "$f" ::/boot/grub/fonts/; done; fi
  mcopy -i "$A" "$SFS" "::/$BASE/aarch64/airootfs.sfs"
  sync
  echo "image: $OUT ($MIB MiB)"
else
MNT=$(mktemp -d /tmp/mkimg-mnt.XXXXXX)
sudo mount -t vfat -o loop,offset=1048576,uid="$(id -u)",gid="$(id -g)",umask=022 "$OUT" "$MNT"
trap 'sudo umount "$MNT" 2>/dev/null || true; rm -rf "$W" "$MNT"' EXIT
mkdir -p "$MNT/EFI/BOOT" "$MNT/EFI/Linux" "$MNT/boot/grub/arm64-efi" "$MNT/boot/grub/fonts" "$MNT/$BASE/aarch64"
cp "$W/BOOTAA64.EFI" "$MNT/EFI/BOOT/BOOTAA64.EFI"
for u in "$@"; do cp "$u" "$MNT/EFI/Linux/$(basename "$u")"; done
cp "$CFG" "$MNT/boot/grub/grub.cfg"
cp "$GRUBDIR"/*.mod "$GRUBDIR"/*.lst "$MNT/boot/grub/arm64-efi/" 2>/dev/null || true
if [ -n "${FZ_FONT_DIR:-}" ]; then cp "$FZ_FONT_DIR"/*.pf2 "$MNT/boot/grub/fonts/"; fi
cp "$SFS" "$MNT/$BASE/aarch64/airootfs.sfs"
sync
echo "image: $OUT ($MIB MiB)"
find "$MNT" -type f | head -n 12 || true
df -h "$MNT" | tail -1
sudo umount "$MNT"
fi
sha256sum "$OUT" | cut -d' ' -f1 > "$OUT.sha256"
