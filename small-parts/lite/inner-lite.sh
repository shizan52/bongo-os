#!/bin/bash
# inner-lite.sh - runs inside the build chroot (see build-lite.sh). Static musl builds; every step is skipped when its result exists.
set -euo pipefail
B=/build/lite; S=$B/src; P=$B/prefix; O=$B/out; J=$(nproc)
mkdir -p "$S" "$P" "$O/ssh"; cd "$S"
export CC=musl-gcc CFLAGS="-Os -ffunction-sections -fdata-sections" LDFLAGS="-static -Wl,--gc-sections"
get() { [ -s "$2" ] || curl -fL --retry 5 --retry-delay 5 -o "$2" "$1"; }

# --- OpenSSL libcrypto (static; the same crypto library Arch's wpa_supplicant uses, only the used parts get linked)
get https://github.com/openssl/openssl/releases/download/openssl-$SSL_V/openssl-$SSL_V.tar.gz openssl.tar.gz
if [ ! -f "$P/lib/libcrypto.a" ]; then
  rm -rf openssl-$SSL_V; tar -xf openssl.tar.gz; cd openssl-$SSL_V
  CC=musl-gcc ./Configure linux-x86_64 no-shared no-module no-tests no-docs no-engine no-async no-dso no-quic --prefix="$P" --libdir=lib \
    -Os -ffunction-sections -fdata-sections -idirafter /usr/lib/musl/include >/dev/null
  make -j$J build_libs >/dev/null; make install_dev >/dev/null
  cd "$S"; echo "== openssl ok"
fi

# --- libnl (netlink for the nl80211 driver)
get https://github.com/thom311/libnl/releases/download/libnl${NL_V//./_}/libnl-$NL_V.tar.gz libnl.tar.gz
if [ ! -f "$P/lib/libnl-genl-3.a" ]; then
  rm -rf libnl-$NL_V; tar -xf libnl.tar.gz; cd libnl-$NL_V
  ./configure --prefix="$P" --disable-shared --enable-static --disable-cli --disable-debug >/dev/null
  make -j$J; make install >/dev/null
  cd "$S"; echo "== libnl ok"
fi

# --- wpa_supplicant
get https://w1.fi/releases/wpa_supplicant-$WPA_V.tar.gz wpa.tar.gz
if [ ! -x "$O/wpa_supplicant" ]; then
  rm -rf wpa_supplicant-$WPA_V; tar -xf wpa.tar.gz; cd wpa_supplicant-$WPA_V/wpa_supplicant
  cat > .config <<EOF
CONFIG_DRIVER_NL80211=y
CONFIG_DRIVER_WEXT=y
CONFIG_LIBNL32=y
LIBNL_INC=$P/include/libnl3
CONFIG_CTRL_IFACE=y
CONFIG_BACKEND=file
CONFIG_ELOOP_EPOLL=y
CONFIG_SME=y
CONFIG_SAE=y
CONFIG_IEEE80211W=y
CONFIG_TLS=openssl
CFLAGS += -I$P/include
LIBS += -L$P/lib
EOF
  sed -i 's/-lnl-3 -lnl-genl-3/-lnl-genl-3 -lnl-3/' ../src/drivers/drivers.mak
  make -j$J CC=musl-gcc LDFLAGS="$LDFLAGS" wpa_supplicant
  strip wpa_supplicant; cp wpa_supplicant "$O/"
  cd "$S"; echo "== wpa_supplicant ok"
fi

# --- OpenSSH server without OpenSSL
get https://cdn.openbsd.org/pub/OpenBSD/OpenSSH/portable/openssh-$SSH_V.tar.gz openssh.tar.gz
if [ ! -x "$O/ssh/sshd" ]; then
  rm -rf openssh-$SSH_V; tar -xf openssh.tar.gz; cd openssh-$SSH_V
  # two musl spots (gcc 14+ refuses implicit declarations): auth-passwd.c misses <stdlib.h>, and with musl's realpath
  # configure picks OpenSSH's own sftp_realpath without declaring it
  sed -i '1i #include <stdlib.h>' auth-passwd.c
  sed -i '/define realpath(x, y)/i char *sftp_realpath(const char *, char *);' openbsd-compat/bsd-misc.h
  ./configure --prefix=/usr --sysconfdir=/etc/ssh --libexecdir=/usr/libexec/bongo/ssh --with-privsep-path=/usr/share/empty.sshd --with-privsep-user=nobody \
    --with-pid-dir=/run --without-openssl --without-zlib --without-pam --without-selinux --without-kerberos5 --without-libedit \
    --without-security-key-builtin --disable-utmp --disable-wtmp --disable-lastlog --disable-utmpx --disable-wtmpx --disable-strip \
    --with-ldflags=-static >/dev/null
  make -j$J sshd sshd-session sshd-auth
  for b in sshd sshd-session sshd-auth; do strip $b; cp $b "$O/ssh/"; done
  cd "$S"; echo "== openssh ok"
fi
ls -la "$O" "$O/ssh"
