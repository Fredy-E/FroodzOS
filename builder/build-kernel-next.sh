#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Build the newer FroodzOS kernel (roadmap step H1): 7.3.10 of the jglathe tree, next to the proven 7.3.0-rc3 kernel.
# Run in the ARM64 builder as a normal user; about 270 MB download, 15 GB free space, over an hour.
#
#   build-kernel-next.sh fetch | build | pack        (or: all)
#
# Settings: boards/lenovo-83n3/kernel.config carried over with olddefconfig, plus the changes in stage_build.
# No source patch is needed: the fixes the older kernel needed (pkgs/linux-cachyos-arm64/patches 0001-0005) are solved upstream or
# concern files that build unchanged here, and the trouble-shooting patches 0006-0020 are not carried over.
# Output: $OUT/Image-next, $OUT/slim3-next.dtb, $OUT/modules-next.tar, $OUT/kernel-next.config, $OUT/next.env
set -euo pipefail
REPO=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
SRC_SHA=b3fe4916c2858b046c0702fa5c4b84ef57d06a68
TAR_SHA=a1505873cd7b5e0d8283917e25ee1921fad88689d8c88da9b08d4480c1745628
WORK=${FZ_KNEXT_WORK:-$HOME/k05}
OUT=${FZ_KNEXT_OUT:-/mnt/d/FroodzOS-build/v04/kernel-next}
JOBS=${FZ_JOBS:-5}
TREE=$WORK/linux_ms_dev_kit-$SRC_SHA
O=$WORK/out
DTB=qcom/x126100-lenovo-ideapad-slim3.dtb

stage_fetch() {
  mkdir -p "$WORK"
  [ -s "$WORK/$SRC_SHA.tar.gz" ] || curl -sSfL --retry 3 -o "$WORK/$SRC_SHA.tar.gz" "https://codeload.github.com/jglathe/linux_ms_dev_kit/tar.gz/$SRC_SHA"
  echo "$TAR_SHA  $WORK/$SRC_SHA.tar.gz" | sha256sum -c -
  [ -d "$TREE" ] || tar -xzf "$WORK/$SRC_SHA.tar.gz" -C "$WORK"
}

stage_build() {
  mkdir -p "$O"
  [ -e "$O/.config" ] || cp "$REPO/boards/lenovo-83n3/kernel.config" "$O/.config"
  # 10 s forced power-off behind an orderly one; an own release name; no fan driver that writes to wrong registers on this laptop;
  # the M.2 slot driver: this kernel's device tree describes the Wi-Fi/Bluetooth card as an M.2 slot, without it neither one appears
  "$TREE/scripts/config" --file "$O/.config" --set-val THERMAL_EMERGENCY_POWEROFF_DELAY_MS 10000 \
    --set-str LOCALVERSION "-fz1" -d LOCALVERSION_AUTO -d EC_QCOM_HAMOA -m POWER_SEQUENCING_PCIE_M2
  make -s -C "$TREE" O="$O" ARCH=arm64 olddefconfig
  grep -qx 'CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS=10000' "$O/.config"
  grep -qx '# CONFIG_EC_QCOM_HAMOA is not set' "$O/.config"
  grep -qx 'CONFIG_POWER_SEQUENCING_PCIE_M2=m' "$O/.config"
  export KBUILD_BUILD_USER=froodzos KBUILD_BUILD_HOST=builder
  nice -n 10 make -C "$TREE" O="$O" ARCH=arm64 -j"$JOBS" Image modules "$DTB" > "$WORK/build.log" 2>&1 || { grep -nE 'error:|Error ' "$WORK/build.log" | head; exit 1; }
}

stage_pack() {
  rel=$(cat "$O/include/config/kernel.release")
  [ ! -e "$OUT/next.env" ] || { echo "$OUT is already packed: move it away first"; exit 2; }
  mkdir -p "$OUT"
  M=$(mktemp -d "$WORK/mod.XXXXXX"); trap 'rm -rf "$M"' EXIT
  make -s -C "$TREE" O="$O" ARCH=arm64 INSTALL_MOD_PATH="$M/usr" INSTALL_MOD_STRIP=1 modules_install > "$WORK/modinst.log" 2>&1
  rm -f "$M/usr/lib/modules/$rel/build" "$M/usr/lib/modules/$rel/source"
  tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$M" -cf "$OUT/modules-next.tar" usr/lib/modules
  cp "$O/arch/arm64/boot/Image" "$OUT/Image-next"
  cp "$O/arch/arm64/boot/dts/$DTB" "$OUT/slim3-next.dtb"
  cp "$O/.config" "$OUT/kernel-next.config"
  ver=$(sed -n 's/^#define UTS_VERSION "\(#.*\)"$/\1/p' "$O/include/generated/utsversion.h")   # what uname -v prints
  [ -n "$ver" ] && grep -a -q -F "$ver" "$OUT/Image-next" || { echo "the kernel does not carry its version text"; exit 1; }
  {
    echo "release=$rel"
    echo "uname_version=$ver"
    echo "source_commit=$SRC_SHA"
    for f in Image-next slim3-next.dtb modules-next.tar kernel-next.config; do echo "$f=$(sha256sum "$OUT/$f" | cut -d' ' -f1)"; done
  } > "$OUT/next.env"
  cat "$OUT/next.env"
}

[ "$#" -gt 0 ] || { echo "usage: build-kernel-next.sh fetch|build|pack|all"; exit 2; }
stages=("$@"); [ "$1" = all ] && stages=(fetch build pack)
for s in "${stages[@]}"; do case "$s" in fetch|build|pack) "stage_$s"; echo "$s OK" ;; *) echo "unknown stage: $s"; exit 2 ;; esac; done
