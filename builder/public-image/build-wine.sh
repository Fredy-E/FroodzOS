#!/bin/bash
# FroodzOS: build Hangover 11.16 (Wine with arm64ec, aarch64 and i386 PE parts, plus the FEX-Emu DLLs libarm64ecfex.dll and libwow64fex.dll)
# in the aarch64 builder and pack /opt/wine as fz-wine-hangover-11.16-aarch64.tar.zst. Licences: Wine LGPL-2.1+, FEX MIT, llvm-mingw Apache-2.0 with LLVM exception.
# SPDX-License-Identifier: GPL-2.0-or-later
set -euo pipefail
H=${FZ_WINE_WORK:-$HOME/hangover-proto}
mkdir -p "$H"; cd "$H"
BYL=llvm-mingw-20250920-ucrt-ubuntu-22.04-aarch64
[ -d "$BYL" ] || { curl -fsSLO https://github.com/bylaws/llvm-mingw/releases/download/20250920/$BYL.tar.xz; tar xf $BYL.tar.xz; }
MSTN=llvm-mingw-20261117-ucrt-ubuntu-22.04-aarch64; MST=$H/$MSTN
if [ ! -d "$MST" ]; then
  curl -fsSLO https://github.com/mstorsjo/llvm-mingw/releases/download/20261117/$MSTN.tar.xz
  echo "6d9442ead9ace3b3e4c3389bfef69f93f873305e0705e6cc60978ac895320872  $MSTN.tar.xz" | sha256sum -c && tar xf $MSTN.tar.xz
fi
if [ ! -d hangover ]; then
  git clone --depth 1 -b hangover-11.16 https://github.com/AndreRH/hangover.git
  (cd hangover && git submodule update --init --recursive --depth 1)
fi
cd hangover; git rev-parse HEAD; git submodule status | cut -c1-90
if [ ! -f "$H/stage/opt/wine/bin/wine" ]; then
echo "== wine $(date +%T)"
mkdir -p wine/build && cd wine/build
export PATH=$MST/bin:$PATH
[ -f Makefile ] || ../configure --prefix=/opt/wine --disable-tests --disable-win16 --with-mingw=clang --enable-archs=arm64ec,aarch64,i386 \
  --without-vulkan --without-cups --without-gstreamer --without-opencl --without-gphoto --without-sane --without-pcap --without-pcsclite \
  --without-netapi --without-krb5 --without-oss --without-capi --without-coreaudio --without-v4l2 > configure.log 2>&1 || { tail -30 configure.log; exit 1; }
make -j6 > make.log 2>&1 || { tail -40 make.log; exit 1; }
rm -rf "$H/stage"; make install DESTDIR="$H/stage" > install.log 2>&1
cd ../..
else cd "$H/hangover"; echo "wine stage exists, skipped"; fi
echo "== FEX arm64ec $(date +%T)"
export PATH=$H/$BYL/bin:$PATH
mkdir -p fex/build_ec && cd fex/build_ec
cmake -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_TOOLCHAIN_FILE=../Data/CMake/toolchain_mingw.cmake -DENABLE_LTO=False -DMINGW_TRIPLE=arm64ec-w64-mingw32 -DBUILD_TESTS=False .. > cmake.log 2>&1 || { tail -30 cmake.log; exit 1; }
make -j6 arm64ecfex > make.log 2>&1 || { tail -40 make.log; exit 1; }
install -Dm755 Bin/libarm64ecfex.dll "$H/stage/opt/wine/lib/wine/aarch64-windows/libarm64ecfex.dll"
cd ../..
echo "== FEX wow64 $(date +%T)"
mkdir -p fex/build_pe && cd fex/build_pe
cmake -DCMAKE_BUILD_TYPE=RelWithDebInfo -DCMAKE_TOOLCHAIN_FILE=../Data/CMake/toolchain_mingw.cmake -DENABLE_LTO=False -DMINGW_TRIPLE=aarch64-w64-mingw32 -DBUILD_TESTS=False .. > cmake.log 2>&1 || { tail -30 cmake.log; exit 1; }
make -j6 wow64fex > make.log 2>&1 || { tail -40 make.log; exit 1; }
install -Dm755 Bin/libwow64fex.dll "$H/stage/opt/wine/lib/wine/aarch64-windows/libwow64fex.dll"
du -sh "$H/stage/opt/wine"; echo "HANGOVER_DONE $(date +%T)"
cd $H; rm -rf pack; cp -a stage pack
R=pack/opt/wine
find $R -name '*.a' -delete; rm -rf $R/include $R/share/man $R/share/applications
find $R -type f \( -name '*.so' -o -name '*.so.*' \) -exec strip --strip-unneeded {} + 2>/dev/null
for b in $R/bin/*; do [ -f "$b" ] && file "$b" | grep -q ELF && strip --strip-unneeded "$b" 2>/dev/null; done
find $R/lib/wine -type f \( -name '*.dll' -o -name '*.exe' -o -name '*.sys' -o -name '*.drv' -o -name '*.ocx' -o -name '*.acm' -o -name '*.cpl' -o -name '*.ax' -o -name '*.tlb' -o -name '*.vxd' -o -name '*.mui' -o -name '*.so' \) -exec llvm-strip --strip-unneeded {} + 2>/dev/null
du -sh $R; du -sh $R/lib/wine/* | sed 's/^/  /'; ls -la $R/lib/wine/aarch64-windows/*fex*
mkdir -p $R/share/doc-fz; cp hangover/wine/LICENSE hangover/wine/COPYING.LIB hangover/wine/AUTHORS $R/share/doc-fz/ 2>/dev/null; cp hangover/LICENSE $R/share/doc-fz/HANGOVER-LICENSE 2>/dev/null
cp hangover/fex/LICENSE $R/share/doc-fz/FEX-LICENSE 2>/dev/null; ls $R/share/doc-fz
tar --sort=name --mtime=@1794400000 --owner=0 --group=0 --numeric-owner -C pack -cf - opt/wine | zstd -19 -T4 -q -o fz-wine-hangover-11.16-aarch64.tar.zst
ls -l fz-wine-hangover-11.16-aarch64.tar.zst; sha256sum fz-wine-hangover-11.16-aarch64.tar.zst
sha256sum fz-wine-hangover-11.16-aarch64.tar.zst
