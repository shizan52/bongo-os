#!/bin/bash
# inner.sh - runs INSIDE the Arch chroot (started by build-media.sh): builds FFmpeg + mpv from their GitHub sources into /opt/bongo/media
# and collects everything the player needs at run time into /build/out/media.tar (paths relative to /).
set -euxo pipefail
export MAKEFLAGS=-j3
P=/opt/bongo/media
cd /build

tag() { git ls-remote --tags --refs "$1" "$2" | sed 's|.*refs/tags/||' | grep -E "$3" | sort -V | tail -1; }
FF=$(tag https://github.com/FFmpeg/FFmpeg.git 'n*' '^n[0-9]+\.[0-9]+(\.[0-9]+)?$')
MPV=$(tag https://github.com/mpv-player/mpv.git 'v*' '^v0\.[0-9]+\.[0-9]+$')
[ -n "$FF" ] && [ -n "$MPV" ] || { echo "could not find the release tags (network?)"; exit 1; }
echo "== FFmpeg $FF   mpv $MPV"
[ -d ffmpeg/.git ] || git clone --depth 1 --branch "$FF" https://github.com/FFmpeg/FFmpeg.git ffmpeg
[ -d mpv/.git ] || git clone --depth 1 --branch "$MPV" https://github.com/mpv-player/mpv.git mpv

# ---- FFmpeg: every native decoder / demuxer / parser / filter, no external codec library except dav1d (AV1), no network, no encoders but PNG+JPEG (screenshots)
if [ ! -f "$P/lib/libavcodec.so" ]; then
  cd ffmpeg
  ./configure --prefix=$P --libdir=$P/lib --incdir=$P/include --disable-programs --disable-doc --disable-debug --disable-autodetect \
    --enable-shared --disable-static --enable-pic --enable-zlib --enable-libdav1d --disable-avdevice --disable-network \
    --disable-encoders --enable-encoder=png,mjpeg --disable-muxers --extra-ldflags="-Wl,-rpath,$P/lib"
  make -j3
  make install
  cd ..
fi
echo "== $(date '+%F %T') FFmpeg done"

# ---- mpv: the DRM video output (straight to the screen, no X / Wayland) and ALSA sound; no OSC script, no Lua
if [ ! -x "$P/bin/mpv" ]; then
  cd mpv
  export PKG_CONFIG_PATH=$P/lib/pkgconfig
  OPTS=meson.options; [ -f "$OPTS" ] || OPTS=meson_options.txt
  ARGS=(--prefix=$P --libdir=lib -Dbuildtype=release -Dc_link_args="-Wl,-rpath,$P/lib" --auto-features=disabled)
  for o in libmpv=false cplayer=true gpl=true lua=disabled javascript=disabled drm=enabled alsa=enabled zlib=enabled iconv=enabled gl=disabled \
           manpage-build=disabled html-build=disabled pdf-build=disabled tests=false build-date=false; do
    n=${o%%=*}; grep -q "option('$n'" "$OPTS" && ARGS+=("-D$o")
  done
  rm -rf build; meson setup build "${ARGS[@]}"
  ninja -C build
  ninja -C build install
  cd ..
fi
echo "== $(date '+%F %T') mpv done"
"$P/bin/mpv" --version | head -3

# ---- collect: mpv + our FFmpeg + every library they need that the base system does not have (glibc and friends stay on the system)
OUT=/build/out/root; rm -rf /build/out; mkdir -p $OUT$P/bin $OUT$P/lib $OUT$P/share
cp $P/bin/mpv $OUT$P/bin/
cp -a $P/lib/libav*.so* $P/lib/libsw*.so* $OUT$P/lib/
for f in $OUT$P/bin/mpv $OUT$P/lib/lib*.so.*; do ldd "$f" 2>/dev/null; done | awk '/=> \//{print $3}' | sort -u \
  | grep -vE '/(libc|libm|libdl|libpthread|librt|libutil|libresolv|libnsl|libanl|libgcc_s|libstdc\+\+)\.so|/ld-linux' > /build/deps.txt
while read -r l; do case "$l" in $P/*) ;; *) cp -L "$l" "$OUT$P/lib/$(basename "$l")";; esac; done < /build/deps.txt
cp -a /usr/share/alsa $OUT$P/share/alsa
mkdir -p $OUT$P/fonts
strip --strip-unneeded $OUT$P/bin/mpv $OUT$P/lib/*.so* 2>/dev/null || true
# the run-time check: which GLIBC symbol versions do we need? (the system has 2.44)
for f in $OUT$P/bin/mpv $OUT$P/lib/*.so*; do objdump -T "$f" 2>/dev/null | grep -o 'GLIBC_[0-9.]*' ; done | sort -uV | tail -3 | sed 's/^/needs /'
tar -C $OUT -cf /build/out/media.tar .
du -sh $OUT$P /build/out/media.tar
