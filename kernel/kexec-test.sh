#!/bin/bash
# kexec-test.sh - boots the installed Bongo kernel ONCE, straight from the running system (kexec: no firmware, no boot
# menu change). Needs a kexec binary (kexec-tools).   Run it detached:  setsid bash kexec-test.sh [kexec-binary] &
# Safety nets (the laptop is only reachable over Wi-Fi):
#   * panic=10, and for this one boot softlockup_panic=1 hung_task_panic=1 nmi_watchdog=panic - a crash or a stuck
#     kernel reboots by itself into the normal boot entry (stock Arch kernel)
#   * bongo-init trial - if Wi-Fi + SSH are not up within 150 s, bongo-init saves the details (kernel log too) into
#                        /var/log/bongo-init.log and restarts the machine itself (Arch kernel, old start-up systemd =
#                        reachable); softdog covers a stuck bongo-init. After a good test: bongo init keep
#   * the Wi-Fi driver is unloaded before the jump: iwlwifi has no shutdown hook, so the old kernel left the chip running
#     and the new kernel could not start it (first test, 2026-12-15: no wlan0)
#   * the disks are switched to read-only (sysrq u) just before the jump, so they are clean whatever happens next
#   * a power cycle always brings back the normal boot entry
# Output: /var/tmp/ktools/kexec-test.log (written before the disks go read-only)
set -euo pipefail
K=${1:-kexec}; L=/var/tmp/ktools/kexec-test.log
[ -s /boot/vmlinuz-linux-bongo ] && [ -s /boot/initramfs-linux-bongo.img ] || { echo "install the kernel first" | tee $L; exit 1; }
CMD=$(cat /proc/cmdline); case " $CMD " in *" panic="*) ;; *) CMD="$CMD panic=10" ;; esac
CMD="$CMD softlockup_panic=1 hung_task_panic=1 nmi_watchdog=panic"
"$K" -l /boot/vmlinuz-linux-bongo --initrd=/boot/initramfs-linux-bongo.img --command-line="$CMD" > $L 2>&1
mkdir -p /var/lib/bongo; echo trial > /var/lib/bongo/init-mode
echo "$(date '+%F %T') kexec: loaded ($CMD); switching now" >> $L
/usr/libexec/bongo/bongo-init ctl stop home 2>/dev/null || true
pkill -x wpa_supplicant 2>/dev/null || true; ip link set wlan0 down 2>/dev/null || true
for m in iwlmvm iwlmld iwlwifi; do lsmod | grep -q "^$m " && { modprobe -r $m >> $L 2>&1 || true; }; done
echo "$(date '+%F %T') wifi driver unloaded: $(lsmod | grep -c '^iwl') iwl modules left" >> $L
sync; echo u > /proc/sysrq-trigger
for i in $(seq 100); do [ "$(awk '$2=="/"{split($4,o,",");print o[1]}' /proc/mounts)" = ro ] && break; sleep 0.1; done
"$K" -e
