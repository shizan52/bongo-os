#!/bin/sh
# bongo-config.sh - the Bongo kernel = the Arch linux-lts configuration with the changes below.
# Run inside the kernel source tree after copying the stock config to .config; then `make olddefconfig`.
#
# Goal: the smallest idle memory WITHOUT losing hardware support. Every driver stays a module (a module costs no RAM
# until a device needs it), so the kernel still adapts to any laptop or desktop. What goes: debugging and tracing
# data, big-server sizing (8192 CPUs, NUMA), hypervisor-host support, security frameworks Bongo loads no policy for.
#
# Kept on purpose (README: Windows programs through Wine, Linux and Kali tools, containers, virtual machines):
#   32-bit programs (IA32_EMULATION), binfmt_misc, ntsync (Wine), user namespaces + overlayfs + cgroups (containers,
#   a Kali userland), FUSE, KVM, TUN/WireGuard, nf_tables, Wi-Fi monitor mode (mac80211), Bluetooth, webcams, all GPUs.
set -e
c() { ./scripts/config "$@"; }

c --set-str LOCALVERSION "-bongo2" --disable LOCALVERSION_AUTO   # -bongoN: a new build never overwrites the modules of the one that runs

# debugging + tracing: DWARF/BTF data (BTF alone is MBs in the kernel and in every module), ftrace (thousands of
# event descriptors in RAM), kprobes, KFENCE (a 2 MB pool), SLUB debug (per-cache metadata + sysfs files)
c --disable DEBUG_INFO_DWARF5 --disable DEBUG_INFO_DWARF4 --disable DEBUG_INFO_DWARF_TOOLCHAIN_DEFAULT --enable DEBUG_INFO_NONE
c --disable DEBUG_INFO_BTF --disable DEBUG_INFO_BTF_MODULES
c --disable FTRACE --disable KPROBES --disable UPROBES --disable KPROBE_EVENTS --disable UPROBE_EVENTS --disable BPF_EVENTS
c --disable KFENCE --disable SLUB_DEBUG --disable KALLSYMS_ALL --disable PRINTK_INDEX --disable PAGE_TABLE_CHECK
c --disable DEBUG_FS_ALLOW_ALL --enable DEBUG_FS_ALLOW_NONE          # boot with debugfs=on when a tool needs it

# a laptop or desktop, not a big server: cpumasks back on the stack (8192-CPU masks were 1 kB allocations each)
c --disable MAXSMP --set-val NR_CPUS 64 --disable CPUMASK_OFFSTACK --disable NUMA

# we run inside QEMU/KVM for tests (kept); Xen guest support goes, Hyper-V becomes a module
c --disable XEN --module HYPERV

# security frameworks without a policy on Bongo (their per-inode/per-task blobs cost memory); Yama + lockdown stay
c --disable AUDIT --disable SECURITY_SELINUX --disable SECURITY_APPARMOR --disable SECURITY_SMACK --disable SECURITY_TOMOYO
c --disable SECURITY_LANDLOCK --disable BPF_LSM --disable IMA --disable EVM --disable INTEGRITY --disable SECURITY_IPE
c --disable SECURITY_LOADPIN --disable SECURITY_SAFESETID
c --set-str LSM "lockdown,yama"

# no Rust toolchain in the build; modules are not signed (Bongo signs whole update bundles instead)
c --disable RUST --disable MODULE_SIG --disable MODULE_SIG_ALL

# hardware nobody puts in a laptop or desktop (shorter build; no memory change because they were modules anyway)
c --disable INFINIBAND --disable ISDN --disable ATM --disable MEDIA_PCI_SUPPORT
c --disable FUSION --disable NET_DSA --disable RDS --disable TIPC --disable FPGA --disable GREYBUS
c --disable COMEDI --disable MOST --disable NET_VENDOR_MELLANOX --disable NET_VENDOR_CHELSIO --disable NET_VENDOR_QLOGIC
c --disable NET_VENDOR_CAVIUM --disable NET_VENDOR_HUAWEI --disable NET_VENDOR_SOLARFLARE --disable NET_VENDOR_EMULEX
c --disable NET_VENDOR_BROCADE --disable NET_VENDOR_NETRONOME --disable NET_VENDOR_PENSANDO --disable NET_VENDOR_MICROSOFT
c --disable SCSI_QLA_FC --disable SCSI_LPFC --disable SCSI_BFA_FC --disable MEGARAID_SAS --disable SCSI_MPT3SAS --disable SCSI_MPI3MR
c --disable OCFS2_FS --disable GFS2_FS --disable CEPH_FS --disable AFS_FS --disable CODA_FS --disable ORANGEFS_FS

# kept on purpose (see the top)
c --enable IA32_EMULATION --enable BINFMT_MISC --module NTSYNC --enable USER_NS --module OVERLAY_FS --module FUSE_FS --module KVM

# Kali Linux tools (2026-12-16, "all of Kali's functionality"): CAN bus (can-utils, car hacking), IEEE 802.15.4 / Zigbee
# sniffing, AX.25 amateur radio - modules again (the first build had them off; a module costs no RAM until it is used)
c --module CAN --module CAN_RAW --module CAN_BCM --module CAN_GW --module CAN_ISOTP --module CAN_J1939 --module CAN_VCAN --module CAN_VXCAN
c --module CAN_SLCAN --module CAN_GS_USB --module CAN_PEAK_USB --module CAN_KVASER_USB --module CAN_8DEV_USB --module CAN_MCBA_USB --module CAN_UCAN
c --module IEEE802154 --module MAC802154 --module IEEE802154_SOCKET --module IEEE802154_6LOWPAN --module IEEE802154_ATUSB --module IEEE802154_HWSIM
c --enable HAMRADIO --module AX25 --module NETROM --module ROSE --module MKISS --module 6PACK --module BPQETHER
