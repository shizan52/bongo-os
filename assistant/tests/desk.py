# desk.py - on the laptop: orders for the desktop (/run/bongo/desk.sock, home/ui_desk.inc), one per argument; prints the answers and how long each took
#   python3 desk.py "get vol dark" "tree" "press Settings"        BONGO_DESK=/run/t/desk.sock = the hidden test desktop
import os, socket, sys, time
P = os.environ.get('BONGO_DESK', '/run/bongo/desk.sock')
for o in sys.argv[1:]:
    if o.startswith('sleep '):
        time.sleep(float(o[6:])); continue
    s = socket.socket(socket.AF_UNIX); s.settimeout(20); s.connect(P); t = time.monotonic(); s.sendall(o.replace('\\t', '\t').encode() + b'\n'); b = b''
    while not b.endswith(b'\n') or b.rstrip(b'\n').split(b'\n')[-1].split(b'\t')[0] not in (b'ok', b'err'):
        d = s.recv(65536)
        if not d: break
        b += d
    print('> %s   (%.1f ms)\n%s' % (o, 1000 * (time.monotonic() - t), b.decode('utf-8', 'replace').rstrip()))
