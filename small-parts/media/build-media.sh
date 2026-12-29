#!/bin/bash
# build-media.sh - builds the Bongo media player from source: mpv (github.com/mpv-player/mpv) on FFmpeg (github.com/FFmpeg/FFmpeg),
# with dav1d for AV1.  Runs ON THE LAPTOP as root (or on any x86_64 Linux with curl, tar, zstd).  Everything happens inside a throw-away
# Arch chroot in $W, so the running system gets no compiler and no partial upgrade.
#   bash build-media.sh         (about 40-70 minutes on the i3; log: $W/build.log; result: $W/out/media.tar = the files of the layer)
set -euo pipefail
W=${W:-/var/tmp/mediabuild}; R=$W/root.x86_64; HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W/out"; cd "$W"
exec >> "$W/build.log" 2>&1
echo "== $(date '+%F %T') start"

if [ ! -x "$R/usr/bin/pacman" ]; then
  [ -s bs.tar.zst ] || curl -fL --retry 5 --retry-delay 5 -o bs.tar.zst https://geo.mirror.pkgbuild.com/iso/latest/archlinux-bootstrap-x86_64.tar.zst
  rm -rf "$R"; tar -xf bs.tar.zst --zstd
fi

cleanup() { for m in dev/pts dev sys proc run; do umount -R "$R/$m" 2>/dev/null || true; done; umount "$R" 2>/dev/null || true; }
trap cleanup EXIT
mountpoint -q "$R" || mount --bind "$R" "$R"
mount -t proc proc "$R/proc"
mount --rbind /sys "$R/sys"; mount --make-rslave "$R/sys"
mount --rbind /dev "$R/dev"; mount --make-rslave "$R/dev"
mount -t tmpfs tmpfs "$R/run"
cp -L /etc/resolv.conf "$R/etc/resolv.conf" 2>/dev/null || true
grep -q '^nameserver' "$R/etc/resolv.conf" || echo 'nameserver 1.1.1.1' >> "$R/etc/resolv.conf"
echo 'Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch' > "$R/etc/pacman.d/mirrorlist"
sed -i 's/^#ParallelDownloads.*/ParallelDownloads = 5/' "$R/etc/pacman.conf"
grep -q '^DisableSandbox' "$R/etc/pacman.conf" || sed -i '/^\[options\]/a DisableSandbox' "$R/etc/pacman.conf"
grep -q '^DisableDownloadTimeout' "$R/etc/pacman.conf" || sed -i '/^\[options\]/a DisableDownloadTimeout' "$R/etc/pacman.conf"

mkdir -p "$R/build"; cp "$HERE/inner.sh" "$R/build/inner.sh"
if [ ! -f "$R/build/.toolchain" ]; then
  chroot "$R" /bin/bash -c 'pacman-key --init && pacman-key --populate archlinux'
  chroot "$R" /bin/bash -c 'pacman -Syu --noconfirm --needed base-devel git meson ninja nasm pkgconf libdrm alsa-lib libass dav1d fontconfig python libplacebo'
  touch "$R/build/.toolchain"
fi
chroot "$R" /bin/bash -c 'pacman -S --noconfirm --needed libplacebo libdisplay-info'      # mpv >= 0.37 needs libplacebo; drm output needs libdisplay-info
echo "== $(date '+%F %T') toolchain ready"
nice -n 10 chroot "$R" /bin/bash /build/inner.sh
cp "$R/build/out/media.tar" "$W/out/media.tar"
echo "== $(date '+%F %T') DONE: $W/out/media.tar ($(du -h "$W/out/media.tar" | cut -f1))"
