#!/bin/bash
# build-kernel.sh - builds the Bongo kernel (Linux from kernel.org + tools/kernel/bongo-config.sh) ON THE LAPTOP, as root,
# inside a throw-away Arch chroot (the same one the media player was built in), so the running system gets no compiler.
#   bash build-kernel.sh [version]     version defaults to the running kernel's (6.18.66 for 6.18.66-1-lts)
#   log: $W/build.log ; result: $W/out/{vmlinuz-linux-bongo, kernelrelease, config, mod/lib/modules/<release>/}
#   then: bash install-kernel.sh   (puts it in /boot + /usr/lib/modules and makes its initramfs; does not change the boot menu)
set -euo pipefail
V=${1:-$(uname -r | sed 's/-.*//')}
W=${W:-/var/tmp/kbuild}; R=${R:-/var/tmp/mediabuild/root.x86_64}; HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W"; cd "$W"
exec >> "$W/build.log" 2>&1
echo "== $(date '+%F %T') start: Linux $V"
if [ ! -x "$R/usr/bin/pacman" ]; then
  R=$W/root.x86_64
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
grep -q '^DisableSandbox' "$R/etc/pacman.conf" || sed -i '/^\[options\]/a DisableSandbox' "$R/etc/pacman.conf"
if [ ! -f "$R/build/.ktoolchain" ]; then
  [ -f "$R/build/.toolchain" ] || chroot "$R" /bin/bash -c 'pacman-key --init && pacman-key --populate archlinux'
  chroot "$R" /bin/bash -c 'pacman -Syu --noconfirm --needed base-devel bc cpio libelf openssl perl python xz zstd kmod'
  mkdir -p "$R/build"; touch "$R/build/.ktoolchain"
fi
echo "== $(date '+%F %T') toolchain ready ($(chroot "$R" gcc --version | head -1))"
mkdir -p "$R/build/kernel"
case "$(uname -r)" in       # the base is always the STOCK Arch config: on a Bongo kernel /proc/config.gz is ours
  *-bongo*) [ -s "$R/build/kernel/stock.config" ] || { echo "no saved stock config - build once on the Arch kernel"; exit 1; } ;;
  *) zcat /proc/config.gz > "$R/build/kernel/stock.config" ;;
esac
cp "$HERE/bongo-config.sh" "$R/build/kernel/bongo-config.sh"
cat > "$R/build/kernel/inner.sh" <<EOF
set -euo pipefail
cd /build/kernel
[ -s linux-$V.tar.xz ] || curl -fL --retry 5 --retry-delay 5 -o linux-$V.tar.xz https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-$V.tar.xz
[ -d linux-$V ] || tar -xf linux-$V.tar.xz
cd linux-$V
cp ../stock.config .config
sh ../bongo-config.sh
make olddefconfig
echo "== \$(date '+%F %T') compiling \$(make -s kernelrelease) (\$(grep -c '=m\$' .config) modules)"
make -j\$(nproc) bzImage modules
rm -rf /build/kernel/out; mkdir -p /build/kernel/out
make INSTALL_MOD_PATH=/build/kernel/out/mod INSTALL_MOD_STRIP=1 modules_install
cp arch/x86/boot/bzImage /build/kernel/out/vmlinuz-linux-bongo
cp .config /build/kernel/out/config
make -s kernelrelease > /build/kernel/out/kernelrelease
EOF
nice -n 10 chroot "$R" /bin/bash /build/kernel/inner.sh
rm -rf "$W/out"; cp -a "$R/build/kernel/out" "$W/out"
echo "== $(date '+%F %T') done: $(cat "$W/out/kernelrelease"), $(du -sh "$W/out/mod" | cut -f1) of modules"
