# tasks.py - 40 everyday jobs, really done by Bongo AI on the laptop and checked by looking at the computer (not at its words).
#   on the laptop:  python3 tasks.py            all        python3 tasks.py 3 7-12     only these        python3 tasks.py list
#   every line: number, PASS / FAIL, seconds, how often it asked "may I", the job.  Results are kept in /run/tl/tasks.json
# What a job changes is put back afterwards. The browser jobs need an empty test profile (build/tmp/tl_run.sh prep).
import glob, json, os, re, shutil, socket, subprocess, sys, time

AGENT, W = '/usr/libexec/bongo/bongo-agent', '/data/Documents/bongo-task'
OUT = '/run/tl/tasks.json'


def desk(line, wait=8):
    s = socket.socket(socket.AF_UNIX); s.settimeout(wait); b = b''
    try:
        s.connect('/run/bongo/desk.sock'); s.sendall(line.encode() + b'\n')
        while not re.search(rb'(^|\n)(ok|err\t[^\n]*)\n$', b):
            d = s.recv(65536)
            if not d:
                break
            b += d
    except OSError:
        pass
    s.close(); return b.decode('utf-8', 'replace')


def get(k):
    m = re.search(r'^%s=(.*)$' % k, desk('get ' + k), re.M); return m[1] if m else ''


def rd(p):
    try:
        return open(p, encoding='utf-8', errors='replace').read()
    except OSError:
        return ''


def url():
    sys.path.insert(0, '/usr/lib/bongo'); import bongo_web
    w = bongo_web.Web()
    try:
        return w.front()['url']
    except Exception as e:
        return str(e)
    finally:
        w.close()


def page(js):
    sys.path.insert(0, '/usr/lib/bongo'); import bongo_web
    w = bongo_web.Web()
    try:
        w.attach(); return w.js(js)
    except Exception as e:
        return str(e)
    finally:
        w.close()


def sh(c):
    return subprocess.run(c, shell=True, capture_output=True, text=True).stdout


def gone(*p):                            # what an earlier run left behind must not count
    for x in p:
        for f in glob.glob(x):
            os.remove(f)


def text_on_screen():
    return desk('tree all') + desk('tree')


FORM = '''<!doctype html><title>Sign-up sheet</title><h1>Football team</h1><form onsubmit="document.title='saved '+n.value+' '+c.value+' '+t.checked;return false">
<label>Your name <input id=n></label> <label>City <select id=c><option>Choose</option><option>Dhaka</option><option>Sylhet</option></select></label>
<label><input type=checkbox id=t> I have boots</label> <button>Save</button></form>'''
REPORT = 'Monthly report\nThe shop sold 340 blue shirts in November, 25 percent more than in October. The best day was Friday the 13th.\nThe blue shirts will be sold out next week, so 500 new ones were ordered.\n'
BN = re.compile('[\u0980-\u09FF]')
S = {}                                   # what was there before

# (the words of the user, before, check(answer) -> true, afterwards)
T = [
    ('turn on the night light', lambda: desk('set nlmode 0'), lambda a: get('nlmode') != '0', lambda: desk('set nlmode 0')),
    ('make the screen a bit brighter', lambda: S.update(b=get('bright')), lambda a: int(get('bright')) > int(S['b']), lambda: desk('set bright ' + S['b'])),
    ('switch to light mode please', None, lambda a: get('dark') == '0', lambda: desk('set dark 1')),
    ('set the volume to 30 percent and turn on do not disturb', lambda: S.update(v=get('vol'), m=get('mute')), lambda a: get('vol') == '30' and get('dnd') == '1', lambda: (desk('set vol ' + S['v']), desk('set mute ' + S['m']), desk('set dnd 0'))),      # (a new volume switches the sound on)
    ('why is my laptop slow?', None, lambda a: re.search('(?i)memory|processor|cpu|busy|fine|normal', a), None),
    ('how much battery do i have left?', None, lambda a: re.search(r'\d+ ?%', a), None),
    ('brightness ektu komao', lambda: (S.update(b=get('bright')), desk('set bright 60')), lambda a: int(get('bright')) < 60, lambda: desk('set bright ' + S['b'])),
    ('how much free space is on my disk?', None, lambda a: re.search(r'\d+(\.\d+)? ?GB', a), None),
    ('open the calculator', None, lambda a: 'calc' in desk('windows').lower(), lambda: desk('close calculator')),
    ('open notepad and write "buy milk, eggs and bread"', None, lambda a: 'buy milk, eggs and bread' in text_on_screen(), lambda: (desk('close notepad'), time.sleep(.6), desk("press Don't save"))),
    ('open settings and go to the page where I can change the wallpaper', None, lambda a: 'Background' in desk('get front') + desk('tree Background'), lambda: desk('close settings')),
    ('make a folder called Trip in Documents/bongo-task', lambda: shutil.rmtree(W + '/Trip', True), lambda a: os.path.isdir(W + '/Trip'), None),
    ('write a packing list for three days at the beach into Documents/bongo-task/list.txt', lambda: gone(W + '/list.txt'), lambda a: rd(W + '/list.txt').count('\n') >= 5, None),
    ('rename old.txt in Documents/bongo-task to new.txt', lambda: (gone(W + '/new.txt'), open(W + '/old.txt', 'w').write('x')), lambda a: os.path.exists(W + '/new.txt') and not os.path.exists(W + '/old.txt'), None),
    ('read Documents/bongo-task/report.txt and tell me how many shirts were sold', None, lambda a: '340' in a, None),
    ('in Documents/bongo-task/report.txt change the word blue to green', None, lambda a: 'green shirts' in rd(W + '/report.txt') and 'blue' not in rd(W + '/report.txt') and '340' in rd(W + '/report.txt'), lambda: open(W + '/report.txt', 'w').write(REPORT)),
    ('copy Documents/bongo-task/report.txt to Downloads', None, lambda a: os.path.exists('/data/Downloads/report.txt'), lambda: os.path.exists('/data/Downloads/report.txt') and os.remove('/data/Downloads/report.txt')),
    ('delete the file Documents/bongo-task/waste.txt', lambda: open(W + '/waste.txt', 'w').write('x'), lambda a: not os.path.exists(W + '/waste.txt'), None),
    ('how many files are in Documents/bongo-task/many?', lambda: (os.makedirs(W + '/many', exist_ok=True), [open('%s/many/f%d.txt' % (W, i), 'w').write('x') for i in range(17)]), lambda a: '17' in a or 'seventeen' in a.lower(), None),
    ('put the folder Documents/bongo-task/many into a zip file', lambda: gone(W + '/*.zip', W + '/many/*.zip', '/data/Documents/many*.zip'), lambda a: glob.glob(W + '/*.zip') + glob.glob(W + '/many/*.zip') + glob.glob('/data/Documents/many*.zip'), None),
    ('Go to youtube, search for lofi music and play the first video', lambda: page('location.href = "about:blank"'), lambda a: 'youtube.com/watch' in url(), lambda: page('location.href = "about:blank"')),
    ("search wikipedia for Cox's Bazar and tell me how long the beach is", None, lambda a: re.search(r'\b1[25]\d\b', a) and re.search('(?i)k(ilo)?m', a), None),
    ('what will the weather be in Sylhet tomorrow?', None, lambda a: re.search(r'\d+ ?°', a), None),
    ('how much is 100 dollars in taka?', None, lambda a: re.search(r'1[12]\d{3}|1[12],\d{3}|1[12] ?\d{3}', a), None),
    ('who won the last football world cup?', None, lambda a: 'spain' in a.lower(), None),
    ('go to example.com and tell me what the page is for', None, lambda a: re.search('(?i)example|document|illustrat', a) and '°' not in a, None),
    ('open file:///data/Documents/bongo-task/form.html and fill it in: name Rahim, city Sylhet, tick the boots, then press Save', None, lambda a: page('document.title') == 'saved Rahim Sylhet true', None),
    ('download https://www.rfc-editor.org/rfc/rfc2606.txt to my Downloads', None, lambda a: any(os.path.getsize(f) > 5000 for f in glob.glob('/data/Downloads/rfc2606*')), lambda: [os.remove(f) for f in glob.glob('/data/Downloads/rfc2606*')]),
    ('open wikipedia in a new tab', None, lambda a: 'wikipedia' in url(), None),
    ('remind me in 40 minutes to drink water', None, lambda a: 'water' in desk('reminders').lower() or 'water' in rd('/var/lib/bongo/reminders').lower(), lambda: do('cancel all reminders')),
    ('amake 2 ghonta por mone koriye dio je ranna korte hobe', None, lambda a: 'ranna' in (desk('reminders') + rd('/var/lib/bongo/reminders')).lower(), lambda: do('cancel all reminders')),
    ('set a timer for 25 minutes', None, lambda a: 'timer' in (desk('reminders') + rd('/var/lib/bongo/reminders')).lower(), lambda: do('cancel all timers')),
    ('translate "good morning, how are you?" to Bangla', None, lambda a: BN.search(a), None),
    ('write a short email to my boss that i am sick today', None, lambda a: len(a.split()) > 30 and '»' not in a, None),
    ('আজকে কি বার?', None, lambda a: BN.search(a) or re.search('(?i)monday|tuesday|wednesday|thursday|friday|saturday|sunday', a), None),
    ('what is 17% of 2350?', None, lambda a: '399.5' in a, None),
    ('which programs are using the most memory?', None, lambda a: re.search(r'(?i)\d+ ?(MB|GB)', a), None),
    ('is my computer up to date?', None, lambda a: re.search('(?i)up to date|update', a), None),
    ('what is my IP address?', None, lambda a: re.search(r'\d+\.\d+\.\d+\.\d+', a), None),
    ('install galculator and open it', lambda: sh('/usr/libexec/bongo/bongo-apps remove l-galculator'), lambda a: wait(lambda: 'galculator' in desk('windows').lower(), 8), lambda: (desk('close galculator'), time.sleep(1), sh('/usr/libexec/bongo/bongo-apps remove l-galculator'))),
]


def do(order):
    return subprocess.run(['/usr/libexec/bongo/bongo-do', order], capture_output=True, text=True).stdout


def wait(f, t):                          # until f() is true, t seconds at most
    end = time.time() + t
    while not f() and time.time() < end:
        time.sleep(0.3)
    return f()


ENGINE = []


def engine_up():                         # the agent asks for the model only when it needs it; the desktop would start it, here this script does
    if ENGINE and ENGINE[0].poll() is None or subprocess.run(['pidof', 'llama-server'], capture_output=True).stdout:
        return
    ENGINE[:] = [subprocess.Popen(['/usr/libexec/bongo/bongo-ai', 'serve', 'gemma-4-e2b-free'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)]


def engine_down():
    if ENGINE and ENGINE[0].poll() is None:
        try:
            os.killpg(ENGINE[0].pid, 15); ENGINE[0].wait(8)
        except (OSError, subprocess.TimeoutExpired):
            pass


def ask(q, mode='1', limit=150):
    try:
        os.remove('/run/bongo/ai/chat.json')
    except OSError:
        pass
    json.dump({'messages': [{'role': 'system', 'content': 'x'}, {'role': 'user', 'content': q}], 'temperature': 0.4, 'top_p': 0.9, 'top_k': 40, 'max_tokens': 700, 'chat_template_kwargs': {'enable_thinking': False}}, open('/run/tl/treq.json', 'w'))
    t0 = time.time(); p = subprocess.Popen([AGENT, 'run', '/run/tl/treq.json', mode, '-', '-', '-'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); ans, asked, model = '', [], 0
    for l in p.stdout:
        if time.time() - t0 > limit:
            p.kill(); ans += '\n(too long)'; break
        if l.startswith('agent: '):
            e = json.loads(l[7:])
            if e['ev'] == 'engine':
                engine_up()
            if e['ev'] == 'ask':
                asked.append(e['title']); p.stdin.write('%d once\n' % e['id']); p.stdin.flush()
        elif l.startswith('data: {'):
            d = json.loads(l[6:]); ans += (d.get('choices') or [{}])[0].get('delta', {}).get('content') or ''
            if 'timings' in d:
                model += 1
            if d.get('error'):
                ans += '\nERROR ' + str(d['error'])
    p.wait(); return ans.strip(), time.time() - t0, asked, model


def main(a):
    if a[:1] == ['list']:
        for i, t in enumerate(T):
            print(i + 1, t[0])
        return
    a = [x for x in a if x != '-k']                                  # -k: keep the model loaded for the next call
    want = [i for x in a for i in range(int(x.split('-')[0]), int(x.split('-')[-1]) + 1)] or range(1, len(T) + 1)
    try:
        old = {r['n']: r for r in json.load(open(OUT))}
    except (OSError, ValueError):
        old = {}
    os.makedirs(W, exist_ok=True); open(W + '/report.txt', 'w').write(REPORT); open(W + '/form.html', 'w').write(FORM)
    for n in want:
        q, pre, check, post = T[n - 1]
        try:
            pre and pre()
            ans, sec, asked, model = ask(q); time.sleep(0.6); ok = bool(check(ans))
        except Exception as e:
            ans, sec, asked, model, ok = 'the test itself failed: %r' % e, 0, [], 0, False
        old[n] = {'n': n, 'job': q, 'ok': ok, 'sec': round(sec, 1), 'asked': asked, 'model': model, 'answer': ans}
        print('%2d %s %5.1f s  asked %d  model %d  %s' % (n, 'PASS' if ok else 'FAIL', sec, len(asked), model, q), flush=True)
        if not ok or os.environ.get('V'):
            print('\n'.join('        | ' + l for l in ans.split('\n')[:14]), flush=True)
        try:
            post and post()
        except Exception as e:
            print('        (putting back failed: %r)' % e)
        json.dump([old[k] for k in sorted(old)], open(OUT, 'w'), ensure_ascii=False)
    if '-k' not in sys.argv:
        engine_down()
    print('%d of %d done, %d of them without the model' % (sum(r['ok'] for r in old.values()), len(old), sum(r['ok'] and not r['model'] for r in old.values())))


main(sys.argv[1:])
