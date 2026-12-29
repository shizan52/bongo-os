#!/bin/bash
# install-kernel.sh - puts the kernel made by build-kernel.sh onto THIS machine (run as root on the laptop):
#   /usr/lib/modules/<release>/  (modules, depmod)   /boot/vmlinuz-linux-bongo   /boot/initramfs-linux-bongo.img (mkinitcpio)
# It does not touch the boot menu: test first with kexec (tools/kernel/kexec-test.sh), then `bongo kernel bongo`.
set -euo pipefail
W=${W:-/var/tmp/kbuild}; O=$W/out
KV=$(cat "$O/kernelrelease"); M=/usr/lib/modules/$KV
[ -s "$O/vmlinuz-linux-bongo" ] && [ -d "$O/mod/lib/modules/$KV" ] || { echo "no finished build in $O"; exit 1; }
rm -rf "$M.new"; cp -a "$O/mod/lib/modules/$KV" "$M.new"; rm -f "$M.new/build" "$M.new/source"
cp "$O/config" "$M.new/config"
rm -rf "$M"; mv "$M.new" "$M"; depmod "$KV"
cp "$O/vmlinuz-linux-bongo" /boot/vmlinuz-linux-bongo.new && mv -f /boot/vmlinuz-linux-bongo.new /boot/vmlinuz-linux-bongo
mkinitcpio -k "$KV" -g /boot/initramfs-linux-bongo.img.new && mv -f /boot/initramfs-linux-bongo.img.new /boot/initramfs-linux-bongo.img
sync
echo "installed $KV: $(du -sh "$M" | cut -f1) modules, kernel $(du -h /boot/vmlinuz-linux-bongo | cut -f1), initramfs $(du -h /boot/initramfs-linux-bongo.img | cut -f1)"
