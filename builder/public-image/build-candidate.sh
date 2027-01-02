#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# FroodzOS candidate recipe (0.4 and 0.5, Lenovo IdeaPad Slim 3 15Q8X10 / 83N3 only).
#
# Builds the root, the two boot images, the release menu and the raw USB image of ONE candidate from one committed source tree and
# pinned inputs, then runs the emulator tests and the content comparison with the earlier roots.  Run it in the WSL builder distro
# (CachyOSBuilder) as the user builder, from the source tree that was exported from the commit (git archive); the tree is checked
# against SHA256SUMS first, so what is built is what is committed.
#
#   CAND_COMMIT=<40 hex commit> CAND_NAME=<short build name> CAND_BUILD_ID=<build id> \
#       build-candidate.sh check root uki menu image contents qemu compare        (or: all)
#
# Inputs (pinned below; the build stops when one differs):
#   * root: the released-0.3 test root r46 (squashfs) plus the committed rootfs-overlay plus the extra packages of pkgs-0.4-extra.txt
#     installed with FZ_ADD_ONLY=1 (no system upgrade, so the tested desktop and graphics stack stays as it is);
#   * boot images: the shipped main and fallback-touchpad UKIs (previous kernel 7.3-rc3) with ONLY the kernel (.linux: Image rebuilt with
#     CONFIG_THERMAL_EMERGENCY_POWEROFF_DELAY_MS=10000 on a copy of the pinned tree, see docs/releases/SAFETY-0.4.md) and the device tree
#     (.dtbauto: the --mic-vdd-micb rule of fz-dtb-fixup.py) replaced; the initramfs, command line and every other section stay;
#   * default kernel 7.3.10 (output of builder/build-kernel-next.sh, pinned through its next.env): its boot image is the main one with kernel,
#     device tree, initramfs modules and release text exchanged; the disk guard and hooks stay. The previous kernel's two entries use the
#     main UKI above and the fallback-touchpad entry keeps its pinned UKI.
#   * /etc/froodzos/kernel-backstop and /etc/froodzos/kernel-backstop-<release>: the pins the device check compares with the running uname -v.
# Output names: $FZ_BUILD_DIR/airootfs-$CAND_NAME.sfs, uki-$CAND_NAME/, FroodzOS-$VER-<codename>-$CAND_NAME.img (+ .sha256), and a record
# file $FZ_BUILD_DIR/v04/cand-$CAND_NAME/record.txt.  Nothing existing is overwritten.
set -uo pipefail

PI=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
SRC=$(CDPATH= cd -- "$PI/../.." && pwd)
B=${FZ_BUILD_DIR:-/mnt/d/FroodzOS-build}
T=$B/v04
KERNEL_DIR=${FZ_KERNEL_DIR:-$T/kernel-r53}
NEXT_DIR=${FZ_NEXT_KERNEL_DIR:-$T/kernel-next}
C=${FZ_CANDIDATE_DIR:-/mnt/d/FroodzOS-ARM64/maverick-dev-candidate-20261110}   # where qemu-public.py reads the menu and writes its logs
VER=${CAND_VER:-0.5.0-dev.1}
case "${FZ_SLOTS:-}" in ''|0|1) ;; *) echo "FZ_SLOTS must be 1 or unset" >&2; exit 2 ;; esac
SLOTS=${FZ_SLOTS:-0}
# FZ_UPDATE_PUB=<file>: the public update key of this image. Without it the placeholder stays and every update is refused.
UPDATE_PUB=${FZ_UPDATE_PUB:-}
if [ -n "$UPDATE_PUB" ]; then
  [ "$SLOTS" = 1 ] || { echo "FZ_UPDATE_PUB needs FZ_SLOTS=1" >&2; exit 2; }
  [ -f "$UPDATE_PUB" ] || { echo "FZ_UPDATE_PUB: no such file" >&2; exit 2; }
  ! grep -q "PRIVATE" "$UPDATE_PUB" || { echo "FZ_UPDATE_PUB holds a private key" >&2; exit 2; }
  openssl pkey -pubin -in "$UPDATE_PUB" -noout -text 2>/dev/null | grep -qi "ed25519" || { echo "FZ_UPDATE_PUB is not an Ed25519 public key" >&2; exit 2; }
fi
case "${FZ_EPOCH:-}" in
  '') EPOCH_SET=0 ;;
  *[!0-9]*) echo "FZ_EPOCH must be digits only (seconds since 1970)" >&2; exit 2 ;;
  *) EPOCH_SET=1 ;;
esac

# pins
LOWER_SFS=$B/airootfs-r46.sfs
LOWER_SHA=ba1b79a8209799a180718a267316c9eb906453b73459c78f72ac878ac747b0ad
UKI_MAIN_SRC=$B/uki-final2/froodzos-maverick-dspN2.efi
UKI_MAIN_SHA=b39e580dddcccb4eb5d2a04656424a5869cb43374bef5f84e8ffa7749593542a
UKI_TP_SRC=$B/uki-final2/froodzos-maverick-tp.efi
UKI_TP_SHA=87554573e1c8e7f7a6ee6ee8674679d7e367fe5963005745d7a6c9bc71352e0e
KERNEL_IMAGE=$KERNEL_DIR/Image-r53
KERNEL_SHA=efceebe3c0e1f2216617970b21f5191126cf25e87eed2168ba81dd9ed2bd3808
KERNEL_UNAME_V='#4 SMP PREEMPT_DYNAMIC Tue Dec  8 21:26:37 EET 2026'

NEXT_ENV_SHA=da402e5e9061113159524abaf0e666a9c3f1649932e9e26581acac4210050717   # next.env names and hashes every file of the newer kernel

die() { echo "FAIL: $*" >&2; exit 2; }
sha() { sha256sum "$1" | cut -d' ' -f1; }
need_env() { [ -n "${!1:-}" ] || die "$1 is not set"; }
need_env CAND_COMMIT; need_env CAND_NAME; need_env CAND_BUILD_ID
EXPECT_PACKAGES=${FZ_EXPECT_PACKAGES:-}
if [ -n "$EXPECT_PACKAGES" ] && [ ! -f "$EXPECT_PACKAGES" ]; then die "FZ_EXPECT_PACKAGES file not found: $EXPECT_PACKAGES"; fi
case "$CAND_COMMIT" in *[!0-9a-f]*|"") die "CAND_COMMIT must be 40 lowercase hex digits" ;; esac
[ "${#CAND_COMMIT}" = 40 ] || die "CAND_COMMIT must be 40 lowercase hex digits"
case "$CAND_NAME" in *[!A-Za-z0-9._-]*|"") die "CAND_NAME may use letters, digits, dot, dash, underscore" ;; esac
[ "$#" -gt 0 ] || die "usage: build-candidate.sh check|root|uki|menu|image|contents|qemu|compare ... | all"
stages=("$@")
[ "${stages[0]}" = all ] && stages=(check root uki menu image contents qemu compare)
for s in "${stages[@]}"; do
  case "$s" in check|root|uki|menu|image|contents|qemu|compare) ;; *) die "unknown stage: $s" ;; esac
done
NAME=$CAND_NAME
W=$T/cand-$NAME
SFS=$B/airootfs-$NAME.sfs
UKIDIR=$B/uki-$NAME
UKI1=$UKIDIR/froodzos-maverick-dspN2.efi
UKI2=$UKIDIR/froodzos-maverick-tp.efi
UKI3=$UKIDIR/froodzos-next.efi
SLUG=$(python3 -B -c 'import sys; sys.path.insert(0, sys.argv[1]); from release_identity import slug_for; print(slug_for(sys.argv[2]))' "$PI" "$VER") || die "no codename for $VER"
next_value() { sed -n "s/^$1=//p" "$NEXT_DIR/next.env"; }
CFGN=grub.cfg.$NAME
CFG=$C/output/$CFGN
IMG=$B/FroodzOS-$VER-$SLUG-$NAME.img
REC=$W/record.txt
export FZ_FONT_DIR=$B/fonts PYTHONDONTWRITEBYTECODE=1
if [ "$EPOCH_SET" = 1 ]; then
  export FZ_EPOCH SOURCE_DATE_EPOCH="$FZ_EPOCH" FZ_BUILD_ID="$CAND_BUILD_ID"
fi

rec() { mkdir -p "$W"; echo "$*" >> "$REC"; }
record_epoch() {
  [ "$EPOCH_SET" = 1 ] || return 0
  grep -qx "epoch $FZ_EPOCH" "$REC" 2>/dev/null || rec "epoch $FZ_EPOCH"
}

root_slots() {
  if [ -f "$REC" ] && grep -qx 'slots 1' "$REC"; then echo 1; return; fi
  if [ -f "$W/root-build.log" ] && grep -qF 'update slots: fz-update-mark-good.service enabled' "$W/root-build.log"; then echo 1; return; fi
  echo 0
}
check_slots_match() {
  built=$(root_slots)
  [ "$built" = "$SLOTS" ] || die "root was built with FZ_SLOTS=$built but this stage has FZ_SLOTS=$SLOTS; rebuild the root with the same switch"
}

stage_check() {
  [ -e "$W" ] && [ -z "${CAND_RESUME:-}" ] && die "$W exists (a candidate name is used once; CAND_RESUME=1 to continue the same build)"
  mkdir -p "$W"
  python3 -B "$SRC/tools/verify-publication.py" > "$W/verify-publication.out" 2>&1 || { tail -n 5 "$W/verify-publication.out"; die "source tree does not match SHA256SUMS"; }
  [ "$(sha "$LOWER_SFS")" = "$LOWER_SHA" ] || die "r46 root does not match its pin"
  [ "$(sha "$UKI_MAIN_SRC")" = "$UKI_MAIN_SHA" ] || die "main boot image does not match its pin"
  [ "$(sha "$UKI_TP_SRC")" = "$UKI_TP_SHA" ] || die "fallback boot image does not match its pin"
  [ "$(sha "$KERNEL_IMAGE")" = "$KERNEL_SHA" ] || die "rebuilt kernel Image does not match its pin"
  grep -a -c -F "$KERNEL_UNAME_V" "$KERNEL_IMAGE" > /dev/null || die "the kernel Image does not contain the pinned uname -v"
  [ "$(sha "$NEXT_DIR/next.env")" = "$NEXT_ENV_SHA" ] || die "next.env of the default newer kernel does not match its pin"
  for f in Image-next slim3-next.dtb modules-next.tar kernel-next.config; do
    [ "$(sha "$NEXT_DIR/$f")" = "$(next_value "$f")" ] || die "$f of the newer kernel does not match next.env"
  done
  grep -a -c -F "$(next_value uname_version)" "$NEXT_DIR/Image-next" > /dev/null || die "the newer kernel Image does not contain the pinned uname -v"
  for t in depmod objcopy dtc fdtput grub-script-check mcopy mkfs.vfat unsquashfs sfdisk; do command -v "$t" > /dev/null || die "tool missing: $t"; done
  [ -e "$SFS" ] && die "$SFS exists"
  [ -e "$IMG" ] && die "$IMG exists"
  [ -e "$UKIDIR" ] && [ -z "${CAND_RESUME:-}" ] && die "$UKIDIR exists"
  free_gb=$(df -BG --output=avail "$B" | tail -n 1 | tr -dc 0-9)
  [ "${free_gb:-0}" -ge 40 ] || die "less than 40 GB free on $B"
  : > "$REC"
  rec "candidate $NAME version $VER build $CAND_BUILD_ID"
  rec "source commit $CAND_COMMIT (tree verified against SHA256SUMS)"
  rec "pins: r46 root $LOWER_SHA; main UKI $UKI_MAIN_SHA; tp UKI $UKI_TP_SHA; kernel Image $KERNEL_SHA; uname -v '$KERNEL_UNAME_V'"
  rec "default newer kernel $(next_value release): next.env $NEXT_ENV_SHA; uname -v '$(next_value uname_version)'"
  rec "builder: $(uname -srm); $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  record_epoch
  echo "CHECK_OK"
}

stage_root() {
  [ -e "$SFS" ] && die "$SFS exists"
  record_epoch
  # the pin file for the device check, inside a private copy of the build directory (the committed tree stays untouched)
  pin=$W/kernel-backstop
  {
    echo "# FroodzOS 0.4 pinned rebuilt kernel, written by build-candidate.sh"
    echo "uname_version=$KERNEL_UNAME_V"
    echo "thermal_emergency_poweroff_delay_ms=10000"
    echo "kernel_image_sha256=$KERNEL_SHA"
    echo "source_commit=$CAND_COMMIT"
  } > "$pin"
  npin=$W/kernel-backstop-next
  {
    echo "# FroodzOS default newer kernel, written by build-candidate.sh"
    echo "uname_version=$(next_value uname_version)"
    echo "thermal_emergency_poweroff_delay_ms=10000"
    echo "kernel_image_sha256=$(next_value Image-next)"
    echo "source_commit=$CAND_COMMIT"
  } > "$npin"
  pkgs=$(sed 's/#.*//' "$PI/pkgs-0.4-extra.txt" | xargs)
  [ -n "$pkgs" ] || die "no extra packages listed"
  echo "extra packages: $pkgs"
  env LOWERSFS="$LOWER_SFS" PINSHA="$LOWER_SHA" FZ_ADD_ONLY=1 OUTNAME="$NAME" VER_ID="$VER" BUILD_ID="$CAND_BUILD_ID" \
      PKGS="$pkgs" OVL="$PI/rootfs-overlay" FZ_KERNEL_BACKSTOP_FILE="$pin" FZ_NEXT_KERNEL_DIR="$NEXT_DIR" FZ_NEXT_KERNEL_PIN="$npin" \
      FZ_SLOTS="$SLOTS" FZ_UPDATE_PUB="$UPDATE_PUB" \
      bash "$PI/build-root.sh" > "$W/root-build.log" 2>&1
  rc=$?
  tail -n 6 "$W/root-build.log"
  [ "$rc" = 0 ] && [ -f "$SFS" ] || die "root build failed (rc=$rc), see $W/root-build.log"
  grep -q "kernel backstop pin installed" "$W/root-build.log" || die "the kernel pin was not installed"
  grep -q "newer kernel $(next_value release) installed" "$W/root-build.log" || die "the newer kernel's modules were not installed"
  grep -q "bluetooth.service enabled" "$W/root-build.log" || die "bluetooth.service was not enabled (is bluez in the root?)"
  if [ "$SLOTS" = 1 ]; then
    grep -q "update slots: fz-update-mark-good.service enabled" "$W/root-build.log" || die "fz-update-mark-good.service was not enabled"
    rec "slots 1"
  fi
  if [ -n "$UPDATE_PUB" ]; then
    grep -q "update key installed" "$W/root-build.log" || die "the update key was not installed"
    rec "update key sha256 $(sha "$UPDATE_PUB")"
  fi
  if [ -n "$EXPECT_PACKAGES" ]; then
    if cmp -s "$EXPECT_PACKAGES" "$B/$NAME-installed.txt"; then
      echo "installed package list matches FZ_EXPECT_PACKAGES"
    else
      diff -u "$EXPECT_PACKAGES" "$B/$NAME-installed.txt" | head -n 40 >&2 || true
      die "installed package list differs from FZ_EXPECT_PACKAGES=$EXPECT_PACKAGES"
    fi
  fi
  sha256sum "$SFS" | tee "$SFS.sha256"
  rec "root $SFS sha256 $(sha "$SFS") size $(stat -c %s "$SFS")"
  rec "extra packages: $pkgs"
  echo "ROOT_OK"
}

uki_one() {  # <source uki> <output uki> <label>
  src=$1; out=$2; label=$3
  objcopy -O binary --only-section=.dtbauto "$src" "$W/$label.dtb.in" || die "cannot extract the device tree of $label"
  python3 -B "$PI/fz-dtb-fixup.py" "$W/$label.dtb.in" "$W/$label.dtb.out" --mic-vdd-micb > "$W/$label.fixup.out" 2>&1
  rc=$?
  cat "$W/$label.fixup.out"
  [ "$rc" = 0 ] || die "fz-dtb-fixup failed on $label"
  grep -q "added \"VA DMIC0\"" "$W/$label.fixup.out" || die "the microphone rule did not apply to $label (already there or refused)"
  python3 -B "$PI/build-gfx-variant-uki.py" "$src" - "$out" "@linux=$KERNEL_IMAGE" "@dtb=$W/$label.dtb.out" > "$W/$label.uki.out" 2>&1
  rc=$?
  tail -n 3 "$W/$label.uki.out"
  [ "$rc" = 0 ] && [ -f "$out" ] || die "boot image build failed for $label"
  rec "boot image $label $(basename "$out") sha256 $(sha "$out") size $(stat -c %s "$out") (from $(sha "$src"))"
}

uki_next() {  # the main boot image with the default newer kernel, its device tree and its modules
  rel=$(next_value release)
  mods=$W/next-modules
  mkdir -p "$mods" && tar -xf "$NEXT_DIR/modules-next.tar" -C "$mods" || die "cannot unpack the newer kernel's modules"
  objcopy -O binary --only-section=.initrd "$UKI1" "$W/next.initrd.in" || die "cannot extract the initramfs"
  python3 -B "$PI/swap-initrd-modules.py" "$W/next.initrd.in" "$mods" "$rel" "$W/next.initrd.out" > "$W/next.swap.out" 2>&1 || { tail -n 5 "$W/next.swap.out"; die "module exchange failed"; }
  cat "$W/next.swap.out"
  # the display stays with the firmware, so the sound card must not wait for DisplayPort audio
  python3 -B "$PI/fz-dtb-fixup.py" "$NEXT_DIR/slim3-next.dtb" "$W/next.dtb.out" --sound-nodp > "$W/next.fixup.out" 2>&1 || { cat "$W/next.fixup.out"; die "fz-dtb-fixup failed on the newer device tree"; }
  cat "$W/next.fixup.out"
  python3 -B "$PI/build-gfx-variant-uki.py" "$UKI1" - "$UKI3" "@linux=$NEXT_DIR/Image-next" "@dtb=$W/next.dtb.out" "@initrd=$W/next.initrd.out" "@uname=$rel" > "$W/next.uki.out" 2>&1
  rc=$?
  tail -n 3 "$W/next.uki.out"
  [ "$rc" = 0 ] && [ -f "$UKI3" ] || die "boot image build failed for the newer kernel"
  rec "boot image next $(basename "$UKI3") sha256 $(sha "$UKI3") size $(stat -c %s "$UKI3") (kernel $rel)"
}

stage_uki() {
  record_epoch
  mkdir -p "$UKIDIR"
  [ -e "$UKI1" ] || [ -e "$UKI2" ] || [ -e "$UKI3" ] && die "boot images already exist in $UKIDIR"
  uki_one "$UKI_MAIN_SRC" "$UKI1" main
  uki_one "$UKI_TP_SRC" "$UKI2" tp
  uki_next
  # the kernel inside each boot image must be the pinned one (both releases)
  for u in "$UKI1" "$UKI2"; do
    objcopy -O binary --only-section=.linux "$u" "$W/check-linux.bin" || die "cannot read .linux of $u"
    [ "$(sha "$W/check-linux.bin")" = "$KERNEL_SHA" ] || die "$u does not carry the pinned previous kernel"
  done
  objcopy -O binary --only-section=.linux "$UKI3" "$W/check-linux-next.bin" || die "cannot read .linux of $UKI3"
  [ "$(sha "$W/check-linux-next.bin")" = "$(next_value Image-next)" ] || die "$UKI3 does not carry the pinned newer kernel"
  objcopy -O binary --only-section=.uname "$UKI3" "$W/check-uname-next.bin" || die "cannot read .uname of $UKI3"
  [ "$(tr -d '\0\n' < "$W/check-uname-next.bin")" = "$(next_value release)" ] || die "$UKI3 does not carry the pinned newer kernel release"
  echo "UKI_OK"
}

stage_menu() {
  record_epoch
  check_slots_match
  mkdir -p "$(dirname "$CFG")"
  [ -e "$CFG" ] && die "$CFG exists"
  if [ "$SLOTS" = 1 ]; then
    python3 -B "$PI/make-menu-release.py" --version "$VER" --next-kernel "$(next_value release | cut -d- -f1)" --slots --out "$CFG" || die "menu generation failed"
  else
    python3 -B "$PI/make-menu-release.py" --version "$VER" --next-kernel "$(next_value release | cut -d- -f1)" --out "$CFG" || die "menu generation failed"
  fi
  grub-script-check "$CFG" || die "grub-script-check failed on the menu"
  rec "menu $CFG sha256 $(sha "$CFG")"
  echo "MENU_OK"
}

stage_image() {
  record_epoch
  check_slots_match
  [ -e "$IMG" ] && die "$IMG exists"
  if [ "$SLOTS" = 1 ]; then
    payload_mib=$(stat -c %s "$SFS" "$CFG" "$UKI1" "$UKI2" "$UKI3" | awk '{s+=$1} END {print int((s + 1048575) / 1048576)}')
    grub_bytes=$(du -sb /usr/lib/grub/arm64-efi 2>/dev/null | cut -f1) || grub_bytes=0
    grub_mib=$(( (${grub_bytes:-0} + 1048575) / 1048576 ))
    slot_b_mib=$(( payload_mib + grub_mib + 8 + 64 ))
    env FZ_SLOT_B_MIB="$slot_b_mib" bash "$PI/make-usb-image.sh" "$IMG" "$SFS" froodzos "$CFG" "$UKI1" "$UKI2" "$UKI3" > "$W/mkimg.out" 2>&1 || { tail -n 8 "$W/mkimg.out"; die "image build failed"; }
    rec "slots 1 slot_b_mib $slot_b_mib"
  else
    env FZ_SLOT_B_MIB=0 bash "$PI/make-usb-image.sh" "$IMG" "$SFS" froodzos "$CFG" "$UKI1" "$UKI2" "$UKI3" > "$W/mkimg.out" 2>&1 || { tail -n 8 "$W/mkimg.out"; die "image build failed"; }
  fi
  tail -n 4 "$W/mkimg.out"
  rec "image $IMG sha256 $(cat "$IMG.sha256") size $(stat -c %s "$IMG")"
  echo "IMAGE_OK"
}

stage_contents() {  # contents list and build record of the finished image (docs/releases/CONTENTS-AND-REBUILD.md); both are unsigned
  record_epoch
  [ -f "$SFS" ] && [ -f "$IMG" ] || die "root or image missing"
  [ -e "$W/contents.spdx.json" ] || [ -e "$W/build-record.json" ] && die "contents list or build record exists in $W"
  db=$(mktemp -d /var/tmp/fz-contents.XXXXXX) || die "no temporary folder"
  unsquashfs -q -n -d "$db/root" "$SFS" var/lib/pacman/local > "$W/contents.out" 2>&1 \
    && python3 -B "$SRC/tools/make-sbom.py" "$db/root" --overlay "$PI/rootfs-overlay" --file "main=$UKI1" --file "tp=$UKI2" --file "next=$UKI3" \
         --created "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --out "$W/contents.spdx.json" >> "$W/contents.out" 2>&1
  rc=$?
  chmod -R u+rwX "$db"; rm -rf "$db"
  [ "$rc" = 0 ] || { tail -n 5 "$W/contents.out"; die "contents list failed"; }
  python3 -B "$SRC/tools/make-build-record.py" --record "$REC" --package-file "$B/$NAME-installed.txt" --out "$W/build-record.json" >> "$W/contents.out" 2>&1 \
    || { tail -n 5 "$W/contents.out"; die "build record failed"; }
  rec "contents list contents.spdx.json sha256 $(sha "$W/contents.spdx.json"); build record build-record.json sha256 $(sha "$W/build-record.json")"
  echo "CONTENTS_OK"
}

stage_qemu() {
  cd "$PI" || die "cannot enter $PI"
  env FZ_SMP=4 FZ_IMG="$(basename "$IMG")" FZ_EXPECT_BUILD="$CAND_BUILD_ID" FZ_CFG="$CFGN" FZ_NVME=1 FZ_TAG="public-image-$NAME-qemu-main" \
      python3 -B qemu-public.py > "$W/qemu-main.log" 2>&1
  echo "MAIN_EXIT=$?"; tail -n 5 "$W/qemu-main.log"
  env FZ_SMP=4 FZ_IMG="$(basename "$IMG")" FZ_EXPECT_BUILD="$CAND_BUILD_ID" FZ_CFG="$CFGN" FZ_WINDOWS_DIR="$B/tmp/rc-task/emu-windows-tests" FZ_PERSIST_MB=3072 \
      FZ_TAG="public-image-$NAME-qemu-cycle" python3 -B qemu-cycle.py > "$W/qemu-cycle.log" 2>&1
  echo "CYCLE_EXIT=$?"; tail -n 5 "$W/qemu-cycle.log"
  rec "emulator logs: $W/qemu-main.log, $W/qemu-cycle.log (emulator results are not hardware evidence)"
}

stage_compare() {
  for old in r46 r52; do
    bash "$B/v03/compare-roots.sh" "$B/airootfs-$old.sfs" "$SFS" > "$W/compare-$old.out" 2>&1
    echo "COMPARE_$old EXIT=$?"; grep -v "^  opt/wine-base/" "$W/compare-$old.out" | head -n 60
  done
  echo "COMPARE_DONE"
}

for s in "${stages[@]}"; do
  echo "== stage $s $(date -u +%T)"; "stage_$s"
done
echo "CANDIDATE_STAGES_DONE"
