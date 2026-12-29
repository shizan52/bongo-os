#!/bin/bash
# stage.sh - step 2 of the media player build; runs INSIDE the build chroot after build-media.sh:
#   cp stage.sh $R/build/ && chroot $R /bin/bash /build/stage.sh && tar -C $R/build/stage -cf /var/tmp/mediabuild/out/stage.tar .
# Moves mpv + its libraries to usr/libexec/bongo-media (exec bits survive bongo.exe pack), one plain file per SONAME (a layer has no symlinks).
set -e
T=/build/out/root/opt/bongo/media; S=/build/stage/usr/libexec/bongo-media
rm -rf /build/stage; mkdir -p $S/bin $S/lib $S/share
cp $T/bin/mpv $S/bin/
for f in $T/lib/*.so*; do [ -L "$f" ] && continue; so=$(objdump -p "$f" | awk '/SONAME/{print $2}'); [ -n "$so" ] && cp -L "$f" "$S/lib/$so"; done
cp -rL $T/share/alsa $S/share/alsa
for f in $S/bin/mpv $S/lib/*; do objdump -p "$f" | awk '/NEEDED/{print $2}'; done | sort -u > /build/needed.txt
for n in $(cat /build/needed.txt); do [ -f "$S/lib/$n" ] || echo "from the base system: $n"; done
du -sh $S
