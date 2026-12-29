#!/bin/bash
# trial-lite.sh - tries the small static builds NEXT TO the running system (run on the laptop as root, detached with
# setsid: the Wi-Fi test drops the SSH connection for a few seconds). Every failure path goes back on its own.
#   trial-lite.sh install   copies $W/out into /usr/libexec/bongo/{lite,ssh} (the running bongo-init does not use them yet)
#   trial-lite.sh wpa       stops Arch's wpa_supplicant, runs the small one until the Wi-Fi is up and the router answers,
#                           measures it, then gives the Wi-Fi back to the normal service. Result: /var/tmp/lite-trial.txt
#   trial-lite.sh sshd      the small sshd as a test server on port 2222 for 10 minutes (test it from the PC)
B=${W:-/var/tmp/litebuild}/out; L=/usr/libexec/bongo/lite; S=/usr/libexec/bongo/ssh; R=/var/tmp/lite-trial.txt
log() { echo "[$(date +%T)] $*" >> "$R"; }
case "$1" in
  install)
    mkdir -p "$L" "$S"
    install -m 755 "$B/wpa_supplicant" "$L/wpa_supplicant"
    for f in sshd sshd-session sshd-auth; do install -m 755 "$B/ssh/$f" "$S/$f"; done
    ls -la "$L" "$S" ;;
  wpa)
    : > "$R"; I=wlan0; GW=$(ip route | awk '/^default/{print $3; exit}')
    log "gateway $GW; stopping the normal wpa_supplicant"
    /usr/libexec/bongo/bongo-init ctl stop "wpa@$I"; sleep 1; pkill -x wpa_supplicant; sleep 0.5
    "$L/wpa_supplicant" -i "$I" -c /run/bongo/wpa.conf -D nl80211,wext > /var/tmp/wpa-lite.log 2>&1 &
    p=$!; ok=0
    for i in $(seq 1 45); do
      sleep 1; kill -0 $p 2>/dev/null || { log "the small wpa_supplicant exited"; break; }
      if wpa_cli -p /run/wpa_supplicant -i "$I" status 2>/dev/null | grep -q '^wpa_state=COMPLETED' && ping -c1 -W2 "$GW" >/dev/null 2>&1; then ok=1; log "connected after $i s"; break; fi
    done
    if [ $ok = 1 ]; then
      sleep 20                                                  # let it settle (DHCP renew, scans) before measuring
      ping -c3 -W2 "$GW" >/dev/null 2>&1 && log "router still answers after 20 s" || { ok=0; log "router stopped answering"; }
      log "PSS $(awk '/^Pss:/{print $2}' /proc/$p/smaps_rollup) kB, RSS $(awk '/^VmRSS/{print $2}' /proc/$p/status) kB"
      wpa_cli -p /run/wpa_supplicant -i "$I" status 2>/dev/null | grep -E '^(ssid|key_mgmt|pairwise_cipher|wpa_state|freq)=' >> "$R"
    fi
    kill $p 2>/dev/null; sleep 1
    /usr/libexec/bongo/bongo-init ctl start "wpa@$I"
    log "normal wpa_supplicant back; RESULT: $([ $ok = 1 ] && echo PASS || echo FAIL)" ;;
  sshd)
    "$S/sshd" -D -e -p 2222 -o PidFile=none > /var/tmp/sshd-lite.log 2>&1 &
    p=$!; echo "small sshd on port 2222 (pid $p) for 10 minutes"; ( sleep 600; kill $p 2>/dev/null ) >/dev/null 2>&1 & ;;
  *) echo "usage: trial-lite.sh install|wpa|sshd" ;;
esac
