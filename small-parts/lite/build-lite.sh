#!/bin/bash
# build-lite.sh - small static versions of the two always-on helper programs, built ON THE LAPTOP (as root) inside a
# throw-away Arch chroot with musl:
#   wpa_supplicant (hostap, same version as Arch's): nl80211 + wext, WPA2-PSK, WPA3-SAE, open networks, the control
#     socket for wpa_cli. No EAP/WPS/P2P/D-Bus/systemd. Crypto: OpenSSL libcrypto (static).
#   OpenSSH server (sshd, sshd-session, sshd-auth; same version as Arch's) WITHOUT OpenSSL: ed25519 keys,
#     chacha20-poly1305 / aes-ctr, curve25519 / mlkem768x25519 / sntrup761x25519 key exchange - all built into OpenSSH.
#   bash build-lite.sh      log: $W/build.log ; result: $W/out/{wpa_supplicant, ssh/sshd, ssh/sshd-session, ssh/sshd-auth}
set -euo pipefail
W=${W:-/var/tmp/litebuild}; R=$W/root.x86_64; HERE=$(cd "$(dirname "$0")" && pwd)
WPA_V=${WPA_V:-2.12}; SSH_V=${SSH_V:-10.6p2}; SSL_V=${SSL_V:-3.5.4}; NL_V=${NL_V:-3.11.0}
mkdir -p "$W"; cd "$W"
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
grep -q '^DisableSandbox' "$R/etc/pacman.conf" || sed -i '/^\[options\]/a DisableSandbox' "$R/etc/pacman.conf"
if [ ! -f "$R/build/.toolchain" ]; then
  chroot "$R" /bin/bash -c 'pacman-key --init && pacman-key --populate archlinux'
  chroot "$R" /bin/bash -c 'pacman -Syu --noconfirm --needed base-devel musl kernel-headers-musl python'
  mkdir -p "$R/build"; touch "$R/build/.toolchain"
fi
echo "== $(date '+%F %T') toolchain ready"
mkdir -p "$R/build/lite"; cp "$HERE/inner-lite.sh" "$R/build/lite/inner.sh"
nice -n 15 chroot "$R" /usr/bin/env WPA_V=$WPA_V SSH_V=$SSH_V SSL_V=$SSL_V NL_V=$NL_V /bin/bash /build/lite/inner.sh
rm -rf "$W/out"; cp -a "$R/build/lite/out" "$W/out"
echo "== $(date '+%F %T') done"; ls -la "$W/out" "$W/out/ssh"
