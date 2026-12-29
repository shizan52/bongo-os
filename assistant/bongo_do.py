# bongo_do.py - all of Bongo OS as verbs: "volume 40", "why is it slow", "১০ মিনিট পর চা খাওয়ার কথা মনে করিয়ে দাও", "wifi bondho koro",
# "25% of 640", "close vlc". Sentences in English, Bangla and Bangla in Latin letters are understood here without an AI
# model, in a few thousandths of a second. Who uses it:
#   Start's search and the Ask panel   bongo-do serve        (runs only while they are open)
#   the Terminal                       bongo do "TEXT"
#   Bongo AI and the user's own AI     the tool "do" (bongo-agent, bongo-mcp): they say it in words as well
# An action is a function below with a risk: 'a' only an answer, 'r' looks at something or opens it, 'c' changes something
# that can be taken back, 'd' cannot be taken back or ends other people's work: whoever calls asks the user first.
import ast, datetime, json, math, os, re, select, shutil, signal, socket, subprocess, sys, time, unicodedata

LIB = '/usr/libexec/bongo'
DATA = '/data'
SOCK = os.environ.get('BONGO_DESK', '/run/bongo/desk.sock')
_T = '' if SOCK.startswith('/run/bongo/') else os.path.dirname(SOCK)      # (the hidden desktop of tests has its own files)
KEEP = _T + '/reminders' if _T else '/var/lib/bongo/reminders'
UNDO = _T + '/do-undo' if _T else '/run/bongo/do-undo'
PLACE = _T + '/place' if _T else '/var/lib/bongo/place'
DIRS = {'desktop': 'Desktop', 'documents': 'Documents', 'downloads': 'Downloads', 'music': 'Music', 'pictures': 'Pictures', 'videos': 'Videos'}


class Bad(Exception):            # "that did not work, because ..." in words for the user
    pass


# ------------------------------------------------------------------ small helpers
def rd(p, d=''):
    try:
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read().strip()
    except OSError:
        return d


def rdn(p, d=0):
    try:
        return int(rd(p) or d)
    except ValueError:
        return d


def sh(*a, t=20, inp=None):      # -> (exit code, output)
    try:
        r = subprocess.run(a, input=inp, stdin=None if inp is not None else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors='replace', timeout=t)
        return r.returncode, r.stdout.strip()
    except subprocess.TimeoutExpired:
        return 124, 'It took too long.'
    except OSError as e:
        return 127, str(e)


def desk(line, wait=4.0):        # one order to the desktop -> its answer (a list of lines); "err ..." raises Bad
    if not line.startswith('get '):
        LIVE['t'] = 0.0
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM | socket.SOCK_CLOEXEC)
    s.settimeout(wait)
    try:
        s.connect(SOCK); s.sendall(line.replace('\n', '\x1f').encode() + b'\n')
        buf = b''
        while True:
            d = s.recv(65536)
            if not d:
                break
            buf += d
            m = re.search(rb'(?:^|\n)(ok|err)(?:\t([^\n]*))?\n$', buf)
            if m:
                rows = buf[:m.start()].decode('utf-8', 'replace').strip('\n')
                if m.group(1) == b'err':
                    raise Bad((m.group(2) or b'The desktop said no.').decode('utf-8', 'replace'))
                out = rows.split('\n') if rows else []
                if m.group(2):
                    out.append(m.group(2).decode('utf-8', 'replace'))
                return out
    except (OSError, socket.timeout):
        pass
    finally:
        s.close()
    raise Bad('The desktop does not answer.')


LIVE = {'t': 0.0, 'd': {}}        # one question to the desktop for all of these, good for a moment: a sentence can match several rules
KEYS = 'vol mute sound bright dark nlmode wkind wall accent scale wifi bt air micoff dnd lang online locked front'.split()


def dget(*keys):                 # settings and live values of the desktop
    if time.monotonic() - LIVE['t'] > 0.25 or any(k not in LIVE['d'] for k in keys):
        LIVE['d'] = dict(x.split('=', 1) for x in desk('get ' + ' '.join(KEYS + [k for k in keys if k not in KEYS])) if '=' in x)
        LIVE['t'] = time.monotonic()
    d = LIVE['d']
    return {k: d.get(k, '') for k in keys} if len(keys) != 1 else d.get(keys[0], '')


def size(n, unit=1024):
    n = float(n)
    for u in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < unit or u == 'TB':
            return ('%d %s' if u in ('B', 'KB', 'MB') or n >= 100 else '%.1f %s') % (n, u)
        n /= unit


def span(s):                     # seconds in words
    s = int(round(s)); d, h, m = s // 86400, s % 86400 // 3600, s % 3600 // 60
    if d:
        return '%d day%s%s' % (d, 's' * (d > 1), ' %d h' % h if h else '')
    if h:
        return '%d h%s' % (h, ' %d min' % m if m else '')
    return '%d min' % m if m and not s % 60 else '%d min %d s' % (m, s % 60) if m else '%d s' % s


def clock(t):
    a, b = datetime.datetime.fromtimestamp(t), datetime.datetime.now()
    d = (a.date() - b.date()).days
    return a.strftime('%H:%M') + ('' if d == 0 else ' tomorrow' if d == 1 else a.strftime(' on %A') if 0 < d < 7 else a.strftime(' on %d %B'))


def nice(x):                     # a number for people: 1,234.5
    if isinstance(x, float) and (math.isinf(x) or math.isnan(x)):
        return 'not a number'
    if abs(x - round(x)) < 1e-9 and abs(x) < 1e15:
        return '{:,}'.format(int(round(x)))
    s = '{:,.10g}'.format(x) if abs(x) >= 1e-6 else '%g' % x
    return s


# ------------------------------------------------------------------ the words
# CONCEPT  words (English, Bangla in Latin letters, Bangla); a_b = words that stand next to each other
WORDS = '''
VOL       volume sound audio speaker speakers awaz awaj aoaj aowaj shobdo sobdo shobdho শব্দ আওয়াজ ভলিউম ভলিয়ম সাউন্ড স্পিকার
MUTE      mute muted silent silence nirob chup মিউট নীরব চুপ সাইলেন্ট
UNMUTE    unmute আনমিউট
LOUDER    louder loud jore too_quiet cant_hear_it জোরে
QUIETER   quieter softer too_loud আস্তে
BRIGHT    brightness bright brighter ujjolota ujjalota uzzolota alo আলো উজ্জ্বলতা ব্রাইটনেস ব্রাইট
DIM       dim dimmer darker too_bright
BRIGHTER  brighter lighter too_dark ondhokar অন্ধকার
TOOMUCH   beshi_lagche onek_beshi khub_beshi eto_beshi too_much too_high বেশি_লাগছে অনেক_বেশি খুব_বেশি এত_বেশি
TOOFEW    kom_lagche onek_kom khub_kom eto_kom too_low কম_লাগছে অনেক_কম খুব_কম এত_কম
SCREEN    screen display monitor porda স্ক্রিন স্ক্রীন ডিসপ্লে মনিটর পর্দা
UP        up increase raise higher more barao baraw barau barai baray baran bariye beshi besi বাড়াও বাড়িয়ে বেশি বাড়ান
DOWN      down decrease lower reduce less komao komaw komau komai komay koman komiye kom কমাও কমিয়ে কম কমান
MAX       max maximum all_the_way full highest puro purota পুরো পুরা সর্বোচ্চ ফুল
MIN       min minimum lowest সর্বনিম্ন
HALF      half ordhek orddhek অর্ধেক হাফ
ON        on enable activate chalu calu chalao chalaw jalao jalaw start চালু চালাও জ্বালাও অন
OFF       off disable deactivate stop switch_off disconnect bondho bondo bandho bandh nibhao nebhao বন্ধ অফ নিভাও
OPEN      open launch start run show take_me_to bring_up kholo khulo khule khulen kholen khol kule chalao chalaw dekhao dekhaw dekhan খোলো খুলো খুলে খোল ওপেন চালাও দেখাও দেখান go_to
CLOSE     close exit quit bondho bondo bandho বন্ধ ক্লোজ
KILL      kill end force_close force_quit
HUNG      not_responding stopped_responding doesnt_respond wont_close frozen freezes froze stuck hung atke_ache atke_geche আটকে_গেছে আটকে_আছে
DARK      dark black kalo অন্ধকার_মোড কালো ডার্ক
LIGHT     light white sada shada লাইট সাদা
THEME     theme mode look colours colors থিম মোড
EVENING   evening evenings every_evening in_the_evening at_night every_night after_sunset sunset shondha sondha shondhay sondhay raate রাতে সন্ধ্যা সন্ধ্যায় সন্ধ্যায়
NIGHTL    night_light night_mode blue_light eye_comfort nait_lait eyes_hurt eye_strain eyes_are_tired warmer warmer_colours warmer_colors chokh_betha নাইট_লাইট চোখ_ব্যথা
WIFI      wifi wi-fi wireless oyaifai ওয়াইফাই
NET       internet net network online connection ইন্টারনেট নেট নেটওয়ার্ক
BT        bluetooth blutooth blututh bluetuth ব্লুটুথ ব্লুটুত
AIR       airplane aeroplane flight plane biman বিমান এয়ারপ্লেন ফ্লাইট
MIC       microphone mic mike মাইক মাইক্রোফোন
CAMERA    camera webcam cam ক্যামেরা
BATTERY   battery charge batteri চার্জ ব্যাটারি ব্যাটারী
POWER     power পাওয়ার
SAVER     saver saving save power_saving battery_saver
FAST      fast turbo druto দ্রুত
DRAIN     drain drains draining dies die dying runs_out running_out drains_fast drops_fast furiye furay taratari quickly ফুরিয়ে তাড়াতাড়ি
FAN       fan fans noisy pakha পাখা ফ্যান
PERF      performance best_performance high_performance performance_mode
HEADSET   headphone headphones earphone earphones earbuds earbud headset airpods hedphone হেডফোন ইয়ারফোন
CONNECT   connect connected connecting join pair pairing jukto সংযোগ কানেক্ট যুক্ত
HEAR      hear shunte shuni শুনতে শুনি
SPEED     speed goti গতি স্পিড
BALANCED  balanced normal automatic
LOCK      lock log_out logout sign_out tala লক তালা
SLEEP     sleep suspend ghum ঘুম
RESTART   restart reboot রিস্টার্ট রিবুট
SHUT      shutdown shut_down poweroff power_off switch_off শাটডাউন
COMPUTER  computer laptop pc system machine os operating_system কম্পিউটার ল্যাপটপ সিস্টেম পিসি
MEMORY    memory ram মেমোরি মেমরি র্যাম র‍্যাম
GPU       gpu graphics graphics_card video_card গ্রাফিক্স
CPU       cpu processor প্রসেসর সিপিইউ
USE       use uses using usage used eating taking khacche khache nicche niche bebohar খাচ্ছে নিচ্ছে ব্যবহার
WHAT      what which who whats ki kon konta kise কি কী কোন কোনটা কে
WHY       why keno kno কেন কেনো
HOW       how kivabe kibhabe kemne কিভাবে কীভাবে কেমনে
WHERE     where wheres kothay kothai kothae কোথায় কই
MUCH      much many how_much how_many how_long kotokkhon kotokkhn কতক্ষণ koto kotota kototuku left remaining baki কত কতটা কতটুকু বাকি
SLOW      slow sluggish laggy lag lagging hang hanging dhire dhir ধীর ধীরে স্লো হ্যাং
PROBLEM   problem not_working working broken fix disconnects disconnecting drops dropping unstable doesnt isnt cant wont no not nai nei na somossa shomossha somossha সমস্যা নেই নাই না ঠিক
DISK      disk harddisk hard_disk hard_drive ssd storage space drive jayga jaiga জায়গা ডিস্ক হার্ডডিস্ক হার্ড_ডিস্ক স্টোরেজ ড্রাইভ
FREE      free khali খালি available
BIG       biggest big largest large boro বড়
FILE      file files document documents ফাইল ফাইলগুলো
FOLDER    folder directory ফোল্ডার
TRASH     trash bin recycle_bin rubbish ট্র্যাশ রিসাইকেল
EMPTY     empty clear khali খালি
CLEAN     clean cleanup clean_up free_up temporary_files temp_files junk junk_files porishkar poriskar পরিষ্কার
TEMP      temperature temp heat hot warm gorom গরম তাপমাত্রা টেম্পারেচার
VERSION   version ভার্সন
UPTIME    uptime
IP        ip ip_address
UPDATE    update updates upgrade up_to_date আপডেট
CHECK     check look dekho চেক
INSTALL   install ইনস্টল ইন্সটল
REMOVE    uninstall remove delete muche mucho sorao shorao মুছে সরাও আনইনস্টল
FIND      find search locate khojo khuje khujo khoj খোঁজো খুঁজে খোঁজ খুঁজো সার্চ
LATEST    latest last newest recent shesh sesh শেষ সর্বশেষ
DOWNLOAD  download downloads downloaded ডাউনলোড
SHOT      screenshot screen_shot screen_capture স্ক্রিনশট স্ক্রীনশট
PICTURE   picture photo image pic drawing chobi chhobi ছবি
VIDEO     video ভিডিও
MAKE      make create draw generate banao banaw baniye toiri ako aako বানাও বানিয়ে তৈরি আঁকো
NEW       new notun নতুন
NOTE      note notes write_down likhe_rakho নোট লিখে_রাখো
TIMER     timer countdown টাইমার
YDAY      yesterday gotokal goto_kal গতকাল
REMIND    remind reminder alarm wake_me wake_me_up ghum_theke_deke ghum_theke_tule ghum_theke_uthiye jagiye ঘুম_থেকে_ডেকে ঘুম_থেকে_তুলে ঘুম_থেকে_উঠিয়ে জাগিয়ে mone_koriye mone_korio মনে_করিয়ে অ্যালার্ম এলার্ম
TIME      time clock somoy shomoy baje সময় বাজে ঘড়ি ghori
DATE      date day today tarikh aj ajke ki_bar কি_বার কী_বার তারিখ আজ আজকে
TOMO      tomorrow agamikal agami_kal kal kalke agamikalke আগামীকাল আগামিকাল কাল কালকে
WEATHER   weather forecast abohawa আবহাওয়া
RAIN      rain umbrella brishti brishty বৃষ্টি
TRANSLATE translate translation onubad অনুবাদ
KEYBOARD  keyboard typing type write_bangla write_in_bangla likhbo input_language কীবোর্ড কিবোর্ড
BANGLA    bangla bengali বাংলা
ENGLISH   english ingreji ইংরেজি ইংলিশ
TEXT      text font letters lekha লেখা
BIGGER    bigger larger big boro too_small onek_choto khub_choto beshi_choto eto_choto বড় অনেক_ছোট খুব_ছোট বেশি_ছোট এত_ছোট
SMALLER   smaller small choto chhoto too_big onek_boro khub_boro beshi_boro eto_boro ছোট অনেক_বড় খুব_বড় বেশি_বড় এত_বড়
AIMODEL   ai_model ai_models language_model language_models chat_model chat_models local_model local_models ai_er_model models এআই_মডেল
WALL      wallpaper background ওয়ালপেপার ব্যাকগ্রাউন্ড
TASKBAR   taskbar টাস্কবার
LEFT      left bame bam বামে
CENTRE    center centre middle majhe মাঝে
HIDE      hide auto_hide লুকাও
UNDO      undo put_it_back ager_moto আগের_মতো
HELP      help what_can_you_do ki_ki_paro ki_paro কি_কি_পারো কী_কী_পারো
NOTIF     notification notifications নোটিফিকেশন
DND       do_not_disturb dnd dont_disturb
KERNEL    kernel karnal কার্নেল
DRIVER    driver drivers module modules
MAIL      email emails e-mail mail mails inbox ইমেইল ইমেল মেইল
SEND      send pathao patao পাঠাও
NEXT      next skip porer পরের
PREV      previous ager আগের
PAUSE     pause thamao thamaw থামাও থামান পজ
RESUME    resume unpause continue
MESSAGE   message messages log logs error errors
USB       usb pendrive pen_drive flash_drive stick পেনড্রাইভ ইউএসবি
EJECT     eject unmount safely_remove ber
HARDWARE  hardware specs specification device devices হার্ডওয়্যার
SSH       ssh remote_access remote
PROGRAM   program programs app apps software softwares সফটওয়্যার প্রোগ্রাম অ্যাপ
ALL       all every everything sob shob সব
LIST      list
WINDOW    window windows উইন্ডো
CANCEL    cancel batil বাতিল
TOUCHPAD  touchpad trackpad টাচপ্যাড
ACCENT    accent colour color rong রং রঙ
SHOWDESK  show_desktop minimise_all minimize_all minimise_everything minimize_everything hide_all_windows desktop_dekhao
SPLITW    split side_by_side half_screen split_screen two_windows
SWITCHW   switch_windows switch_window change_window switch_programs switch_program switch_apps switch_between_windows switch_between_programs switch_between_apps
CLIP      copy paste clipboard kopi কপি পেস্ট
PINW      pin pin_a_program pin_to_taskbar pin_an_app
PINCODE   set_a_pin set_pin pin_code pin_lock password lock_with_pin
TESTSOUND test_sound sound_test test_the_sound speaker_test test_speaker test_speakers test_the_speakers
PLAYING   playing bajche bajtese বাজছে
NAMEOF    name nam naam নাম
PLAY      play bajao shunao shonao বাজাও শোনাও
MUSIC     music song songs gan gaan playback track গান
'''
FILL = set('''please there take the a an my me it its this that to of in is are am be at by for with set turn put change get give do does did i want need would like could can you hey bongo ok okay just now then and
koro korun koren kore korte korbo dao den din daw de dio diye amar amake ekta ekti ta ti go ekhon er ke te chai lagbe hobe ache achhe acche hoy hocche ei oi se eta ota please plz kindly from too very so
করো করুন করে করতে দাও দিন দেন দে আমার আমাকে একটা একটি এখন টা চাই লাগবে হবে আছে হয় হচ্ছে করছে করতেছে কাজ এই ওই এটা এত প্লিজ একটু ektu eto kaj korche korteche korse some bit little really currently right see tell take nao naw নাও নিন tolo তোলো will would e tay এ anything switch level percent shotangsho শতাংশ পার্সেন্ট
onek khub khubi geche gese gechhe gelo cholche cholse choltese colche pacchi paschi pachchi pai pari parchi parsi kono kisu kichu gulo gula bodlao bodle bodla bodol paltao palte lagabo lagano lagate koyta koita kota kotar sundor bhalo valo naki kina
নাকি কিনা অনেক খুব গেছে গেলো গেল চলছে চলতেছে পাচ্ছি পাই পারি পারছি কোনো কোন কিছু গুলো গুলা গুলি বদলাও বদলে বদল পাল্টাও পাল্টে লাগাব লাগাবো লাগানো কয়টা কয়টায় কটা তোলে তুলো'''.split())
SOFT = set('''make made have has got most still left remaining until till size long we there here currently kind own going will like lot keeps keep mine lagche lagtese cholbe thakbe hoye hoy jay jabe jacche jachche লাগছে চলবে থাকবে হয়ে যায় যাবে যাচ্ছে'''.split())       # passed over where no name is expected: "make the screen a bit brighter"
NUMW = {'zero': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'fifteen': 15, 'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50,
        'sixty': 60, 'seventy': 70, 'eighty': 80, 'ninety': 90, 'hundred': 100, 'ek': 1, 'dui': 2, 'tin': 3, 'char': 4, 'pach': 5, 'panch': 5, 'choy': 6, 'chhoy': 6, 'sat': 7, 'shat': 7, 'at': 8, 'noy': 9,
        'dosh': 10, 'dos': 10, 'ponero': 15, 'bish': 20, 'bis': 20, 'kuri': 20, 'trish': 30, 'tris': 30, 'chollish': 40, 'collish': 40, 'ponchash': 50, 'poncas': 50, 'shaat': 60, 'shottor': 70, 'ashi': 80,
        'nobboi': 90, 'eksho': 100, 'এক': 1, 'দুই': 2, 'তিন': 3, 'চার': 4, 'পাঁচ': 5, 'ছয়': 6, 'সাত': 7, 'আট': 8, 'নয়': 9, 'দশ': 10, 'পনেরো': 15, 'বিশ': 20, 'কুড়ি': 20, 'ত্রিশ': 30, 'তিরিশ': 30, 'চল্লিশ': 40,
        'পঞ্চাশ': 50, 'ষাট': 60, 'সত্তর': 70, 'আশি': 80, 'নব্বই': 90, 'একশ': 100, 'একশো': 100}
AMBIG = {'at', 'sat', 'char', 'ek'}                    # number words that mean something else in English
BN_DIG = str.maketrans('০১২৩৪৫৬৭৮৯', '0123456789')
NUKTA = (('\u09af\u09bc', '\u09df'), ('\u09a1\u09bc', '\u09dc'), ('\u09a2\u09bc', '\u09dd'))      # one spelling for য় ড় ঢ় (NFC takes them apart)
SUF_BN = ('গুলোকে', 'গুলোর', 'গুলো', 'গুলি', 'গুলা', 'টাকে', 'টিকে', 'টার', 'টির', 'টায়', 'টাতে', 'খানা', 'ের', 'টা', 'টি', 'তে', 'কে', 'য়ে', 'র', 'ে', 'য়')
SUF_LA = ('gulo', 'gula', 'take', 'tike', 'tar', 'tir', 'tay', 'ta', 'ti', 'er', 'ke', 'te', 'r', 's')
C, PHR = {}, []


def bn(s):
    for a, b in NUKTA:
        s = s.replace(a, b)
    return s


for _l in bn(WORDS).strip().split('\n'):
    _c, *_w = _l.split()
    for _x in _w:
        if '_' in _x:
            PHR.append((tuple(_x.split('_')), _c))
        C.setdefault(_x, []).append(_c)
PHR.sort(key=lambda p: -len(p[0]))
FILL = {bn(x) for x in FILL}
SOFT = {bn(x) for x in SOFT}
NUMW = {bn(k): v for k, v in NUMW.items()}


# Bangla typed with English letters: words that no English sentence has, and (count half) words that can be English too
BNL = set('''ami amar amr amake amader amra tumi tomar tmr tomake tomra apni apnar apnake apnader tahole eta eita ota oita ekta ekti ekhon ekhn akhon akhn kokhon takhon jokhon tokhon ektu
arektu arekta kichu kisu shob sob shobai sobai shobar sobar shomoy somoy keno kano kemon kivabe kibhabe kibabe kemne kmne kmn kothay kothai koto kobe konta konti kake karo hoy hoyna hobe hobena
hoyeche hoyese hoise hocche hosse hoye hote holo hole ache achhe ase achen asen acho aso achi asi nai chilo silo chilen thake thaken thakbe thakle korbo korba korbe korben korchi korche korcho
korchen korse korsi korte korle korlam koro koren korun koris kora korar koray kore korsen korina dao daw diyo dio diben dibe diye dite dile dilam niye nite nibo jabo jabe jaben jete jacche jai
gele gelo gechi geche esho asho ashe ashbe bolo bolun bolte bolen bolbe bolbo bolbe bolchi bole likho likhe likhte likhun poro poren porte porchi dekho dekhao dekhaw dekhte dekhi dekhbo shuno
shunao shunte chalao chalu bondho kholo khulo khule khulte banao baniye banate banabo valo bhalo vlo kharap boro choto chhoto shundor sundor notun purono beshi besi onek khub ajke aaj kalke
porshu shokal sokal shokale sokale bikal bikale dupur dupure shondha sondha raat raater jonno jonne theke thekhe shathe sathe moddhe modhye upore niche samne pashe ebong kintu jodi noyto nahole
karon mane ortho lagbe lage lagche chai chao chaan chacchi parbo parbe paren pari parchi parchina parina paro jani jano janina janen janao bujhi bujhte bujhiye shikhte shikhbo shikhao shekhao
bangla golpo kobita chithi chobi chhobi khabar khabo khete khabor desh manush manusher meye chele baba bhai bondhu bacchar baccha taka dam pani bari ghor rasta gari akash prithibi rajdhani
upay niyom kaj kotha kothar naam dhonnobad thik accha acha haa hae hyan nah keu kothao kono shuru shesh sesh age agey pore
ki ke chakri prodhan montri awaj aowaj alo koman komao komaw kombe baran barao baraw cholo cholen jonmodin jonmodiner shuveccha biye biyer daowat gacher pata sobuj shobuj matha betha byatha gulo gula alada
rakho rakha rakhte masher mash khoroch hisab lomba nodi nodir pahar brishti rod gorom thanda shorir osukh oshudh porikkha boi khela khelte chuti bochor protidin bangladesher'''.split())
BNH = set('na ar er te ta ti ei oi se she tar tara tader take kar kon ken ma din rat gan gaan ek dui tin bar aj kal jol gach mon nil lal ba ja je jor kom ram tok pet'.split())


def banglish(q):
    """Is this sentence Bangla typed with English letters ("kano akash nil hoy")?"""
    w = re.findall(r"[a-z]+", q[:600].lower())
    if not w or re.search('[\u0980-\u09ff]', q):
        return False
    n = sum(1 if x in BNL else .5 if x in BNH or len(x) > 4 and re.search('(chh?(i|e|o|en)|t[eo]s[ie]|lam)$', x) else 0 for x in w)
    return n >= 1 and n / len(w) >= .24


def bangla(q):
    """The same sentence in Bangla script; the desktop knows how the words are written. '' when there is no desktop."""
    out, part = [], ''
    try:
        for w in re.findall(r'\S+|\n', q)[:400] + [None]:
            if w is None or w == '\n' or len(part) + len(w) > 260:
                if part.strip():
                    out.append(' '.join(desk('bangla ' + part.strip())).strip())
                part = ''
                if w == '\n':
                    out.append('\n')
            if w and w != '\n':
                part += ' ' + w
        return re.sub(r' *\n *', '\n', ' '.join(out)).strip()
    except Exception:
        return ''


def near(a, b):                  # at most one letter wrong, missing, too many or two swapped
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    i = 0
    while i < min(la, lb) and a[i] == b[i]:
        i += 1
    ra, rb = a[i:], b[i:]
    return ra[1:] == rb[1:] or ra[1:] == rb or ra == rb[1:] or (len(ra) > 1 and len(rb) > 1 and ra[0] == rb[1] and ra[1] == rb[0] and ra[2:] == rb[2:])


WHOLE = set('for and are can you not but all any how who why get has had was her his our out now new one two see say use its too did let put end own may yes day the with from this that then than when will your have been some more most very just also only here '
            'there about page ami tumi amar tomar eta oita ekta'.split())      # never the beginning of another word


def concepts(w, last=False):     # a word -> (its concepts, how sure: 1 exact, .9 with an ending, .8 begun or mistyped)
    if w in C:
        return C[w], 1.0
    for suf in (SUF_BN if ord(w[0]) > 0x900 else SUF_LA):
        if w.endswith(suf) and len(w) - len(suf) >= 3 and w[:-len(suf)] in C:
            return C[w[:-len(suf)]], .9
    if last and len(w) >= 3 and w not in WHOLE:
        hit = [k for k in C if k.startswith(w) and '_' not in k]
        if hit:
            return C[min(hit, key=len)], .8
    if len(w) >= 5 and w not in FILL:
        for k in C:
            if len(k) >= 5 and k[0] == w[0] and near(w, k):
                return C[k], .8
    return [], 0.0


class Tok:
    __slots__ = ('w', 'c', 'sure', 'num', 'pct', 'raw', 'fill')

    def __init__(self, raw, w, last):
        self.raw, self.w, self.num, self.pct = raw, w, None, False
        m = re.fullmatch(r'(\d+(?:[.,]\d+)?)(%|percent)?', w)
        if m:
            self.num, self.pct = float(m.group(1).replace(',', '.')), bool(m.group(2))
        elif w in NUMW:
            self.num = float(NUMW[w])
        self.c, self.sure = concepts(w, last)
        self.fill = w in FILL


def norm(s):
    s = bn(unicodedata.normalize('NFC', s)).translate(BN_DIG).lower()
    return re.sub(r"[’'`]", '', s)


def split(text):                 # -> list of Tok; words that belong together ("night light") become one
    raw = [x for x in re.split(r'[\s,;!?।"“”()]+', text.strip()) if x]
    low = [re.sub(r'\.$', '', norm(x)) for x in raw]
    raw, low = [r for r, l in zip(raw, low) if l], [l for l in low if l]
    out, i, n = [], 0, len(low)
    while i < n:
        for words, c in PHR:
            k = len(words)
            if k <= n - i and tuple(low[i:i + k]) == words:
                t = Tok(' '.join(raw[i:i + k]), '_'.join(words), False); t.c, t.sure, t.fill = C['_'.join(words)], 1.0, False
                out.append(t); i += k; break
        else:
            if low[i] == '%' and out and out[-1].num is not None:
                out[-1].pct = True
            else:
                out.append(Tok(raw[i], low[i], i == n - 1 and not text.endswith(' ') and (not PATIENT or n < 3)))
            i += 1
    return out


# ------------------------------------------------------------------ what a row in the list is
class Hit:
    __slots__ = ('title', 'sub', 'icon', 'col', 'risk', 'fn', 'args', 'score', 'ask')

    def __init__(self, title, sub='', icon='e6a2', col='4F8CFF', risk='r', fn=None, args=(), score=0, ask=''):
        self.title, self.sub, self.icon, self.col, self.risk, self.fn, self.args, self.score, self.ask = title, sub, icon, col, risk, fn, tuple(args), score, ask


ACT = {}                         # name -> (function, risk): the only things a row can start


def act(risk):
    def deco(f):
        ACT[f.__name__] = (f, risk); return f
    return deco


def hit(f, args, title, sub='', icon='e6a2', col='4F8CFF', score=0, ask=''):
    return Hit(title, sub, icon, col, ACT[f.__name__][1], f.__name__, args, score, ask)


def answer(title, sub='', icon='e2ce', col='2FD18F', score=0):
    return Hit(title, sub, icon, col, 'a', None, (), score)


class Done:                      # what an action gives back: words, a way back, more rows, "close Start"
    def __init__(self, text, undo=None, rows=(), close=False):
        self.text, self.undo, self.rows, self.close = text, undo, list(rows), close


def run(fn, args, sure=False):   # start an action; 'd' only when the caller has asked the user
    f, risk = ACT[fn]
    if risk == 'd' and not sure:
        raise Bad('This needs a yes from the user first.')
    r = f(*args)
    if not isinstance(r, Done):
        r = Done(r or 'Done.')
    if r.undo:
        try:
            with open(UNDO, 'w') as w:
                json.dump({'t': time.time(), 'fn': r.undo[0], 'args': list(r.undo[1]), 'text': r.text}, w)
        except OSError:
            pass
    return r


# ------------------------------------------------------------------ sound, screen, looks (the desktop does it, so that its switches stay right)
def setk(key, val, text):        # one of the desktop's settings, with the way back
    old = dget(key)
    desk('set %s %s' % (key, val))
    return Done(text, ('back', [[[key, old]]]) if old != '' and str(old) != str(val) else None)


@act('c')
def back(pairs):                 # the way back of a change
    for k, v in pairs:
        desk('set %s %s' % (k, v))
    return 'It is as before.'


@act('c')
def volume(v, rel=False):
    d = dget('vol', 'mute'); old = int(d['vol']); n = max(0, min(100, old + v if rel else v))
    desk('set vol %d' % n)
    return Done('The volume is %d %%.' % n, ('back', [[['vol', old], ['mute', d['mute']]]]))


@act('r')
def why_sound():
    d = dget('vol', 'mute', 'sound')
    if d.get('sound') == '0':
        return Done('No speaker or headphone was found on this computer.', rows=[hit(kernel_messages, [], 'Warnings of the kernel', 'Perhaps the sound chip did not start', 'e4e0', 'FF9F43')])
    if d['mute'] == '1':
        return Done('The sound is switched off.', rows=[hit(mute, [False], 'Switch the sound on', '', 'e44a', '7B6DFF')])
    if int(d['vol']) < 15:
        return Done('The volume is only %s %%.' % d['vol'], rows=[hit(volume, [60], 'Set the volume to 60 %', '', 'e44a', '7B6DFF')])
    return Done('The sound is on and the volume is %s %%. If a video is silent, look for its own speaker button.' % d['vol'],
                rows=[hit(test_sound, [], 'Play a test sound', 'Three soft notes', 'e44a', '7B6DFF'), hit(open_page, ['Sound'], 'Open sound settings', 'Volume, microphone', 'e270', '7B6DFF')])


@act('r')
def test_sound():
    if dget('sound') == '0':
        raise Bad('No speaker or headphone was found on this computer.')
    desk('chime'); return Done('Listen: three soft notes, twice.%s' % (' (The sound is switched off now.)' if dget('mute') == '1' else ''))


@act('c')
def mute(on):
    return setk('mute', int(on), 'The sound is off.' if on else 'The sound is on: %s %%.' % dget('vol'))


@act('c')
def brightness(v, rel=False):
    old = int(dget('bright')); n = max(2, min(100, old + v if rel else v))
    desk('set bright %d' % n)
    return Done('The brightness is %d %%.' % n, ('back', [[['bright', old]]]))


def bright_now():                # 0: a screen without a light that can be set (a desktop computer's)
    n = dget('bright')
    return 'Brightness now: %s %%' % n if n not in ('', '0') else 'This screen has its own buttons for that'


@act('c')
def dark(on):
    return setk('dark', int(on), 'Dark mode is on.' if on else 'Light mode is on.')


@act('c')
def night_light(on):             # True, False, or 2 = by the clock (Settings > Display: from .. to ..)
    if on == 2 and on is not True:
        a, z = (int(x or 0) for x in dget('nlfrom', 'nlto').values())
        return setk('nlmode', 2, 'Night light comes on by itself every evening: warmer colours from %d:%02d to %d:%02d.' % (a // 60, a % 60, z // 60, z % 60))
    return setk('nlmode', int(on), 'Night light is on: warmer colours, easier on the eyes.' if on else 'Night light is off.')


@act('c')
def dnd(on):
    return setk('dnd', int(on), 'Do not disturb is on: no banners.' if on else 'Notifications show again.')


@act('c')
def mic(on):
    return setk('micoff', int(not on), 'The microphone is on.' if on else 'The microphone is off.')


@act('c')
def radio(which, on):
    if which == 'air':
        desk('radio all %s' % ('off' if on else 'on')); return Done('Airplane mode is on.' if on else 'Airplane mode is off.', ('radio', ['air', not on]))
    desk('radio %s %s' % (which, 'on' if on else 'off'))
    return Done('%s is %s.' % ({'wifi': 'Wi-Fi', 'bt': 'Bluetooth'}[which], 'on' if on else 'off'), ('radio', [which, not on]))


@act('c')
def scale(step):
    old = int(dget('scale')); n = max(0, min(3, old + step))
    if n == old:
        return 'It is already the %s size.' % ('biggest' if step > 0 else 'smallest')
    return setk('scale', n, 'Text and buttons are %s now.' % ('bigger' if step > 0 else 'smaller'))


ACCENTS = ('blue', 'indigo', 'purple', 'pink', 'coral', 'orange', 'green', 'teal', 'ocean blue', 'red', 'pumpkin', 'gold', 'forest', 'turquoise', 'lavender', 'storm')
WALLS = ('Aurora', 'Dusk', 'Ocean', 'Graphite', 'Daylight')


@act('c')
def accent(i):
    return setk('accent', i, 'The accent colour is %s.' % ACCENTS[i])


@act('c')
def wallpaper(i):
    d = dget('wkind', 'wall'); desk('set wall %d' % i); desk('set wkind 0')
    return Done('The background is %s.' % WALLS[i], ('back', [[['wall', d['wall']], ['wkind', d['wkind']]]]))


@act('c')
def setting(key, val, text):     # the simple switches of the table SWITCHES
    return setk(key, val, text)


SWITCHES = [                     # words, key, value, title, what it says afterwards, icon
    ('TASKBAR LEFT', 'tbleft', 1, 'Move the taskbar buttons to the left', 'The taskbar buttons are on the left.', 'e6d6'),
    ('TASKBAR CENTRE', 'tbleft', 0, 'Move the taskbar buttons to the centre', 'The taskbar buttons are in the centre.', 'e6d6'),
    ('TASKBAR HIDE OFF', 'tbauto', 0, 'Always show the taskbar', 'The taskbar stays on the screen.', 'e6d6'),
    ('TASKBAR HIDE', 'tbauto', 1, 'Hide the taskbar by itself', 'The taskbar hides until the pointer touches the bottom.', 'e6d6'),
    ('TOUCHPAD OFF', 'padon', 0, 'Switch the touchpad off', 'The touchpad is off.', 'e29a'),
    ('TOUCHPAD ON', 'padon', 1, 'Switch the touchpad on', 'The touchpad is on.', 'e29a'),
]


@act('c')
def key_language(bangla):
    desk('set lang %d' % int(bangla))
    return Done('You type %s now. Win+Space changes it.' % ('Bangla' if bangla else 'English'), ('key_language', [not bangla]))


@act('r')
def screen_off():
    desk('screen off'); return Done('The screen is off.', close=True)


@act('r')
def lock_screen():
    desk('lock'); return Done('Locked.', close=True)


@act('r')
def screenshot():
    desk('key meta+sysrq'); return Done('The picture is in Pictures > Screenshots.', close=True)


@act('c')
def undo():
    try:
        d = json.loads(rd(UNDO))
    except ValueError:
        raise Bad('There is nothing to undo.')
    os.remove(UNDO)
    f, _r = ACT[d['fn']]; r = f(*d['args'])
    return r if d['fn'] == 'put_back' else 'Taken back: %s' % d['text']


# ------------------------------------------------------------------ power
@act('d')
def power(what):
    desk('power %s' % what); return Done('Restarting ...' if what == 'reboot' else 'Switching off ...', close=True)


@act('c')
def power_later(what, at):
    remind_add(at, 'power', what)
    return Done('The computer %s at %s. Say "cancel" to stop that.' % ('restarts' if what == 'reboot' else 'switches off', clock(at)), ('cancel_all', ['power']))


EPP = {'saver': ('power', 'Battery saver'), 'balanced': ('balance_performance', 'Balanced'), 'fast': ('performance', 'Best performance')}


@act('c')
def power_mode(m):
    v, name = EPP[m]; base = '/sys/devices/system/cpu'; n = 0; old = rd(base + '/cpu0/cpufreq/energy_performance_preference')
    for c in os.listdir(base):
        p = '%s/%s/cpufreq/energy_performance_preference' % (base, c)
        if re.fullmatch(r'cpu\d+', c) and os.path.exists(p):
            with open(p, 'w') as f:
                f.write(v)
            n += 1
    if not n:
        raise Bad('This processor has no power modes.')
    was = next((k for k, x in EPP.items() if x[0] == old), 'balanced')
    return Done('Power mode: %s.' % name, ('power_mode', [was]))


def battery():
    b = next((d for d in sorted(os.listdir('/sys/class/power_supply')) if d.startswith('BAT')), None) if os.path.isdir('/sys/class/power_supply') else None
    if not b:
        return None
    p = '/sys/class/power_supply/%s/' % b; g = lambda k: rdn(p + k)
    st, pct = rd(p + 'status'), g('capacity'); now, full, cur = g('charge_now') or g('energy_now'), g('charge_full') or g('energy_full'), g('current_now') or g('power_now')
    left = 3600 * (now / cur if st == 'Discharging' else (full - now) / cur if st == 'Charging' else 0) if cur else 0
    des = g('charge_full_design') or g('energy_full_design')
    return {'pct': pct, 'state': st, 'left': left, 'health': round(100 * full / des) if des else 0}


@act('r')
def why_battery():
    b = battery(); r = usage(.8); tot = sum(x[2] for x in r); top = [x for x in sorted(r, key=lambda x: -x[2]) if x[2] >= 5][:2]; br = int(dget('bright') or 0); find, rows = [], []
    if b['state'] != 'Discharging':
        find.append('The charger is plugged in: %d %%.' % b['pct'])
    elif b['left']:
        find.append('%d %%, about %s left.' % (b['pct'], span(b['left'] // 60 * 60)))
    if top:
        find.append('%s work%s now (%s).' % (' and '.join(x[0] for x in top), 's' if len(top) == 1 else '', ', '.join('%d %%' % round(x[2]) for x in top))); rows += used_rows(top, 2, 2)
    if br > 60:
        find.append('The screen is bright (%d %%), it needs a lot.' % br); rows.append(hit(brightness, [40], 'Set the brightness to 40 %', 'Now: %d %%' % br, 'e472', 'FFB020'))
    if 0 < b['health'] < 70:
        find.append('The battery is worn: it holds %d %% of what it did when it was new.' % b['health'])
    if rd('/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference') != 'power':
        rows.append(hit(power_mode, ['saver'], 'Battery saver', 'Slower, but it lasts longer', 'e0c2', '2FD18F'))
    return Done(' '.join(find + ([] if top or br > 60 else ['Nothing works hard at the moment.'])), rows=rows)


# ------------------------------------------------------------------ what runs here
def procs():                     # pid -> (name, uid, ticks, session's terminal)
    out = {}
    for p in os.listdir('/proc'):
        if not p.isdigit():
            continue
        s = rd('/proc/%s/stat' % p)
        try:
            i = s.rindex(')'); f = s[i + 2:].split()
            out[int(p)] = (s[s.index('(') + 1:i], os.stat('/proc/' + p).st_uid, int(f[11]) + int(f[12]), int(f[4]), int(f[21]))
        except (ValueError, IndexError, OSError):
            pass
    return out


NAMES = {'bongo-home': 'The desktop', 'llama-server': 'Bongo AI', 'chromium': 'Freedom', 'sshd': 'Remote access', 'sshd-session': 'Remote access', 'wineserver': 'Windows programs', 'labwc': 'Windows of programs',
         'wpa_supplicant': 'Wi-Fi', 'pipewire': 'Sound', 'python3': 'A small helper', 'bongo-init': 'The system', 'Xwayland': 'Windows of programs'}


def usage(secs=.5):              # [(name, bytes of memory, % of all processors, [pids])], the biggest first
    vt = {}
    try:
        for l in desk('windows'):
            f = l.split('\t')
            if len(f) >= 4 and f[0].startswith('vt'):
                vt[int(f[0][2:])] = f[2]
    except (Bad, ValueError):
        pass
    a = procs(); t0 = time.monotonic(); time.sleep(secs); b = procs(); dt = time.monotonic() - t0
    hz, cpus, grp = os.sysconf('SC_CLK_TCK'), os.cpu_count() or 1, {}
    page = os.sysconf('SC_PAGE_SIZE')
    for p, (nm, uid, tk, tty, rss) in b.items():
        if p == os.getpid():
            continue
        who = vt.get(tty & 0xff) if tty >> 8 == 4 else None
        name = who or NAMES.get(nm) or ('Freedom' if uid == 1000 else nm)
        m = re.search(r'^Pss:\s+(\d+)', rd('/proc/%d/smaps_rollup' % p), re.M)
        mem = int(m.group(1)) * 1024 if m else rss * page
        if not mem and p not in a:
            continue
        g = grp.setdefault(name, [0, 0.0, []]); g[0] += mem; g[2].append(p)
        if p in a:
            g[1] += 100.0 * (tk - a[p][2]) / hz / dt / cpus
    return sorted(((n, *v) for n, v in grp.items()), key=lambda x: -x[1])


def meminfo():
    return {k: int(v.split()[0]) * 1024 for k, v in (x.split(':') for x in rd('/proc/meminfo').split('\n') if ':' in x)}


def used_rows(rows, by, k=5):
    out, op = [], open_names()
    for n, m, c, _p in sorted(rows, key=lambda x: -x[by])[:k]:
        t, s = n, '%s of memory · %d %% of the processor' % (size(m), round(c))
        if n.lower() in op:
            out.append(hit(close_program, [n], 'Close ' + t, s, 'e4f8', 'FF5C6C'))
        else:
            out.append(answer(t, s, 'e5da', '8E9BB8'))
    return out


@act('r')
def memory_use():
    m, r = meminfo(), usage(.3)
    return Done('%s of %s of memory is in use. The most: %s.' % (size(m['MemTotal'] - m['MemAvailable']), size(m['MemTotal']), ', '.join('%s %s' % (n, size(b)) for n, b, _c, _p in r[:3])), rows=used_rows(r, 1))


@act('r')
def cpu_use():
    r = usage(.8); tot = sum(x[2] for x in r); top = [x for x in sorted(r, key=lambda x: -x[2]) if x[2] >= 1][:3]
    return Done('The processor is %d %% busy.%s' % (round(tot), ' The most: %s.' % ', '.join('%s %d %%' % (n, round(c)) for n, _m, c, _p in top) if top else ' Nothing works hard at the moment.'), rows=used_rows(r, 2) if top else [])


@act('r')
def why_slow():
    m, find, rows = meminfo(), [], []
    io0 = rd('/proc/pressure/io'); r = usage(1.0); io1 = rd('/proc/pressure/io')
    tot = sum(x[2] for x in r); top = max(r, key=lambda x: x[2]) if r else None
    big = r[0] if r else None
    if tot > 70 and top:
        find.append('%s keeps the processor busy (%d %%).' % (top[0], round(top[2]))); rows += used_rows([top], 2, 1)
    if m['MemAvailable'] < m['MemTotal'] * .12 and big:
        find.append('The memory is almost full: %s has the most, %s.' % (big[0], size(big[1])))
        rows += [x for x in used_rows(r, 1, 3) if x.title not in [y.title for y in rows]]
    tot_us = lambda s: int((re.search(r'some .*total=(\d+)', s) or [0, 0])[1])
    if tot_us(io1) - tot_us(io0) > 400000:
        find.append('Programs are waiting for the disk.')
    hot = max(sensors() or [('', 0)], key=lambda x: x[1])
    if hot[1] >= 85:
        find.append('The processor is hot (%d °C), so it slows itself down. Give it air.' % hot[1])
    if rd('/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference') == 'power':
        find.append('Battery saver is on.'); rows.append(hit(power_mode, ['balanced'], 'Balanced power mode', 'Faster than battery saver', 'e2de', '2FD18F'))
    du = shutil.disk_usage(DATA if os.path.isdir(DATA) else '/')
    if du.free < 3 << 30:
        find.append('Only %s are free on the disk.' % size(du.free)); rows.append(hit(clean_look, [], 'Free up space', 'Shows what can go', 'ec54', 'FF9F43'))
    if not find:
        return Done('Nothing is wrong now: the processor is %d %% busy, %s of memory are free, %d °C.' % (round(tot), size(m['MemAvailable']), hot[1]), rows=used_rows(r, 1, 3))
    return Done(' '.join(find), rows=rows)


def sensors():                   # [(what, °C)]
    out = []
    for z in (os.listdir('/sys/class/thermal') if os.path.isdir('/sys/class/thermal') else []):
        if z.startswith('thermal_zone'):
            t, v = rd('/sys/class/thermal/%s/type' % z), rdn('/sys/class/thermal/%s/temp' % z) / 1000
            if 10 < v < 120:
                out.append((t, v))
    return out


@act('r')
def temperature():
    s = sensors()
    if not s:
        raise Bad('This computer does not tell its temperature.')
    c = next((v for t, v in s if t == 'x86_pkg_temp'), max(v for _t, v in s))
    return 'The processor is at %d °C%s.' % (c, ' - that is fine' if c < 75 else ' - warm, it works hard' if c < 90 else ' - too hot, give it air')


@act('r')
def system_info():
    v = rd('/etc/bongo-release') or rd('/usr/share/bongo/version') or sh('bongo', 'version')[1]
    m = meminfo(); du = shutil.disk_usage('/')
    return 'Bongo OS %s, kernel %s\n%s, %d threads\n%s of memory, %s disk (%s free)\nRunning for %s' % (v.split('\n')[0], os.uname().release, cpu_name(), os.cpu_count() or 1, size(m['MemTotal']), size(du.total),
                                                                                                size(du.free), span(float(rd('/proc/uptime', '0').split()[0])))


def gpus():                      # "Intel Corporation WhiskeyLake-U GT2 [UHD Graphics 620]" -> "Intel UHD Graphics 620"
    l = re.findall(r'(?:VGA|3D|Display)[^:]*: (.+?)(?: \(rev|$)', sh('lspci')[1], re.M)
    return [re.sub(r'^(\S+).*\[(.+)\]$', r'\1 \2', x).replace('Advanced ', 'AMD ') for x in l]


def cpu_name():
    return ' '.join(re.sub(r'\((R|TM)\)|CPU|@.*', '', (re.search(r'model name\s*:\s*(.+)', rd('/proc/cpuinfo')) or [0, 'unknown'])[1]).split())


@act('r')
def devices():
    out = []
    for d in sorted(os.listdir('/sys/bus/usb/devices')) if os.path.isdir('/sys/bus/usb/devices') else []:
        n = rd('/sys/bus/usb/devices/%s/product' % d)
        if n and 'Host Controller' not in n:
            out.append(' '.join(x for x in (rd('/sys/bus/usb/devices/%s/manufacturer' % d), n) if x))
    gpu = gpus()
    return 'Graphics: %s\nInside or plugged in by USB: %s' % (', '.join(gpu) or 'unknown', ', '.join(out) or 'nothing')


@act('r')
def kernel_messages():
    try:
        fd = os.open('/dev/kmsg', os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        raise Bad('Only the administrator may read them.')
    bad = []
    while True:
        try:
            l = os.read(fd, 8192).decode('utf-8', 'replace')
        except BlockingIOError:
            break
        except OSError:
            continue
        h, _s, t = l.partition(';')
        if int(h.split(',')[0]) & 7 <= 4:
            bad.append((int(h.split(',')[2]) / 1e6, t.split('\n')[0]))
    os.close(fd)
    if not bad:
        return 'The kernel has no warnings and no errors since the start.'
    return 'The last of %d warnings of the kernel:\n%s' % (len(bad), '\n'.join('%.1f s  %s' % (t, x[:150]) for t, x in bad[-6:]))


@act('r')
def kernel_info():
    mods = [l.split()[0] for l in rd('/proc/modules').split('\n') if l]
    return 'Kernel %s, %s\n%d drivers loaded as modules: %s%s' % (os.uname().release, os.uname().version, len(mods), ', '.join(sorted(mods)[:24]), ' ...' if len(mods) > 24 else '')


# ------------------------------------------------------------------ network
@act('r')
def why_net():
    rows = [hit(wifi_again, [], 'Start the Wi-Fi again', 'Helps when the connection hangs', 'e4ea', '4F8CFF'), hit(open_page, ['Wi-Fi'], 'Open Wi-Fi settings', '', 'e4ea', '5B9BFF')]
    g = {}
    try:
        g = dget('wifi', 'air')
    except Bad:
        pass
    if g.get('air') == '1':
        return Done('Airplane mode is on, so there is no internet.', rows=[hit(radio, ['air', False], 'Switch airplane mode off', '', 'e5d6', 'FF9F43')])
    if g.get('wifi') == '0':
        return Done('Wi-Fi is switched off.', rows=[hit(radio, ['wifi', True], 'Switch Wi-Fi on', '', 'e4ea', '4F8CFF')])
    gw = (re.search(r'default via (\S+) dev (\S+)', sh('ip', '-4', 'route', 'show', 'default')[1]) or [0, '', ''])
    if not gw[1]:
        try:
            air = bool(os.listdir('/sys/class/ieee80211'))
        except OSError:
            air = False
        if not air:              # a desktop computer: only the cable can bring the internet
            return Done('The network cable is not connected: plug it in at both ends. The lights beside the socket should shine.')
        return Done('This computer is not connected to a network.', rows=rows[::-1])
    sig = next((l.split() for l in rd('/proc/net/wireless').split('\n') if l.strip().startswith(gw[2] + ':')), None)
    db = float(sig[3].rstrip('.')) if sig else 0
    if not reach(('1.1.1.1', 443)) and not reach(('8.8.8.8', 443)):
        if sh('ping', '-c1', '-W1', gw[1], t=4)[0]:
            return Done('The router (%s) does not answer%s.' % (gw[1], ': the signal is very weak' if db < -80 else ''), rows=rows)
        return Done('The Wi-Fi and the router are fine, but the router has no internet. Restart the router, or ask your provider.', rows=rows[:1])
    t0 = time.monotonic()
    try:
        socket.getaddrinfo('www.google.com', 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        return Done('The internet works, but names of websites are not found (DNS).', rows=rows[:1])
    ms = 1000 * (time.monotonic() - t0)
    try:
        import http.client
        c = http.client.HTTPConnection('connectivitycheck.gstatic.com', timeout=4); c.request('GET', '/generate_204'); st = c.getresponse().status
        if st != 204:
            return Done('This network wants you to sign in first.', rows=[hit(open_web, ['http://neverssl.com'], 'Open the sign-in page', 'In Freedom', 'e288', '9B6BFF')])
    except OSError:
        pass
    return Done('The internet works. A name is found in %d ms%s.' % (ms, ', but the Wi-Fi signal is weak: go nearer to the router' if db and db < -75 else ''), rows=rows[:1] if db < -75 else [])


def reach(addr, t=2.0):
    try:
        socket.create_connection(addr, t).close(); return True
    except OSError:
        return False


@act('r')
def net_speed():
    import urllib.request
    n, t0, t1 = 0, time.monotonic(), 0
    try:
        with urllib.request.urlopen(urllib.request.Request('https://speed.cloudflare.com/__down?bytes=100000000', headers={'User-Agent': 'BongoOS'}), timeout=6) as r:
            t1 = time.monotonic()
            while time.monotonic() - t1 < 5:
                d = r.read(65536)
                if not d:
                    break
                n += len(d)
    except OSError:
        if not n:
            raise Bad('The internet did not answer. Say "why is there no internet".')
    mb = 8 * n / max(.2, time.monotonic() - t1) / 1e6
    return '%s Mbit/s download. %s' % (nice(round(mb, 1) if mb < 10 else round(mb)), 'Enough for 4K films.' if mb > 25 else 'Enough for Full HD videos.' if mb > 6 else 'Enough for simple videos and calls.' if mb > 2 else 'Slow: pages take a while.')


@act('c')
def wifi_again():
    desk('radio wifi off'); time.sleep(1.5); desk('radio wifi on')
    for _i in range(40):
        time.sleep(.5)
        if re.search(r'default via', sh('ip', '-4', 'route', 'show', 'default')[1]):
            return 'The Wi-Fi is connected again.'
    raise Bad('It did not connect again. Look at Settings > Wi-Fi.')


@act('r')
def wifi_info():
    c, o = sh(LIB + '/bongo-wifi', 'status'); m = re.search(r"network '([^']*)'\s+ip (\S+)", o)
    if not m:
        return Done('Wi-Fi is not connected.', rows=[hit(open_page, ['Wi-Fi'], 'Choose a network', 'Settings > Wi-Fi', 'e4ea', '4F8CFF')])
    l = [x.split() for x in rd('/proc/net/wireless').split('\n')[2:] if x.split()]
    db = float(l[0][3].rstrip('.')) if l else 0; q = 'very good' if db > -55 else 'good' if db > -67 else 'weak' if db > -80 else 'very weak'
    return 'Connected to "%s", the signal is %s.' % (m.group(1), q)


@act('c')
def wifi_join(name):
    known = [x.strip() for x in sh(LIB + '/bongo-wifi', 'list')[1].split('\n')]
    if name not in known:
        desk('page Wi-Fi'); return Done('Choose "%s" there and type its password.' % name, close=True)
    c, o = sh(LIB + '/bongo-wifi', 'connect', name, t=45)
    if c:
        raise Bad(o.split('\n')[-1] or 'It did not connect.')
    return 'Connected to "%s".' % name


@act('r')
def ip_info():
    o = re.findall(r'^\d+: (\S+)\s+inet ([\d.]+)', sh('ip', '-4', '-o', 'addr', 'show', 'scope', 'global')[1], re.M)
    return 'In this network: %s' % ', '.join('%s (%s)' % (b, 'Wi-Fi' if a.startswith('wl') else a) for a, b in o) if o else 'No address: this computer is not connected.'


# ------------------------------------------------------------------ disk and files
def drives():
    out, seen = [], set()
    for l in rd('/proc/mounts').split('\n'):
        d, m, fs = (l.split() + ['', '', ''])[:3]
        if d.startswith('/dev/') and d not in seen and fs not in ('squashfs', 'vfat') or m.startswith('/run/media'):
            seen.add(d); m = m.replace('\\040', ' ')
            try:
                u = shutil.disk_usage(m); out.append((m, u.total, u.free))
            except OSError:
                pass
    return out


@act('r')
def disk_space():
    d = drives(); u = d[0] if d else ('/', *shutil.disk_usage('/')[::2])
    t = '%s of %s are free.' % (size(u[2]), size(u[1])) + ''.join('\n%s: %s of %s free' % (os.path.basename(m) or m, size(f), size(t)) for m, t, f in d[1:])
    return Done(t, rows=[hit(big_files, [], 'Show the biggest files', '', 'e230', 'FF9F43'), hit(clean_look, [], 'Free up space', 'Shows what can go', 'ec54', 'FF9F43')])


def walk(top=DATA, limit=60000, secs=3.0):
    t0, n = time.monotonic(), 0
    for r, ds, fs in os.walk(top):
        ds[:] = [d for d in ds if not d.startswith('.') and d not in ('node_modules', '__pycache__', 'bongo-test')]
        for f in fs + ds:
            if not f.startswith('.'):
                yield r + '/' + f
                n += 1
        if n > limit or time.monotonic() - t0 > secs:
            return


def short(p):                    # D:\Documents\a.txt
    return 'D:' + p[len(DATA):].replace('/', '\\') if p.startswith(DATA) else p


def file_row(p, sub=None):
    d = os.path.isdir(p); st = os.stat(p); e = os.path.splitext(p)[1].lower()
    ic = 'e24a' if d else 'e2ca' if e in ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg') else 'e792' if e in ('.mp4', '.mkv', '.webm', '.avi', '.mov') else 'e23a'
    return hit(open_file, [p], os.path.basename(p), sub or '%s%s · %s' % (short(os.path.dirname(p)), '' if d else ' · ' + size(st.st_size), time.strftime('%d %b %Y', time.localtime(st.st_mtime))), ic, 'FFB84D' if d else '4F8CFF')


@act('r')
def big_files():
    l = []
    for p in walk(secs=8):
        try:
            if not os.path.isdir(p):
                l.append((os.stat(p).st_size, p))
        except OSError:
            pass
    l.sort(reverse=True)
    return Done('The biggest of your files:' if l else 'There are no files on D: yet.', rows=[file_row(p) for _s, p in l[:6]])


_index = [0.0, []]


def index():                     # [(name for looking, path)]; walked again after two minutes
    if time.monotonic() - _index[0] > 120 or not _index[0]:
        _index[:] = [time.monotonic(), [(norm(os.path.basename(p)), p) for p in walk(secs=4)]]
    return _index[1]


def file_hits(q, k=4, now=True): # names that contain all the words; now=False: only when the index is there already
    w = [x for x in norm(q).split() if x]
    if not w or not now and not _index[0]:
        return []
    out = [(not n.startswith(w[0]), len(p), p) for n, p in index() if all(x in n for x in w)]
    return [file_row(p) for _a, _b, p in sorted(out)[:k] if os.path.exists(p)]


@act('r')
def find_files(q):
    r = file_hits(q, 8)
    if not r:
        raise Bad('No file or folder on D: has "%s" in its name.' % q)
    return Done('%d found:' % len(r) if len(r) < 8 else 'The best matches:', rows=r)


@act('r')
def open_file(p):
    if not os.path.exists(p):
        raise Bad('%s is not there any more.' % short(p))
    desk('file %s' % p); return Done('Opened.', close=True)


@act('r')
def latest_download():
    d = DATA + '/Downloads'; l = [os.path.join(d, x) for x in (os.listdir(d) if os.path.isdir(d) else []) if not x.startswith('.') and not x.endswith(('.crdownload', '.part'))]
    if not l:
        raise Bad('Downloads is empty.')
    l.sort(key=os.path.getmtime, reverse=True)
    return Done('Your latest downloads:', rows=[file_row(p) for p in l[:5]])


TRASH = '/root/.trash'


@act('d')
def empty_trash():
    n = len([x for x in os.listdir(TRASH) if not x.startswith('.')]) if os.path.isdir(TRASH) else 0
    if not n:
        return 'The bin is already empty.'
    for x in os.listdir(TRASH):
        p = os.path.join(TRASH, x)
        shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
    return 'The bin is empty now.'


def du(p):
    n = 0
    for r, _d, fs in os.walk(p):
        for f in fs:
            try:
                n += os.lstat(os.path.join(r, f)).st_blocks * 512
            except OSError:
                pass
    return n


JUNK = [('Installation files that were used already', '/var/cache/pacman/pkg'), ('Kali: installation files that were used already', '/var/lib/bongo/kali/var/cache/apt/archives')]


@act('r')
def clean_look():
    l = [(n, p, du(p)) for n, p in JUNK]; tot = sum(x[2] for x in l); tr = du(TRASH); rows = []
    if tot > 1 << 20:
        rows.append(hit(clean_do, [], 'Free %s' % size(tot), 'Files that programs needed only while they were installed', 'ec54', '2FD18F'))
    if tr > 1 << 20:
        rows.append(hit(empty_trash, [], 'Empty the bin: %s' % size(tr), 'What you deleted in Files. It cannot be taken back.', 'e4a6', 'FF5C6C'))
    rows.append(hit(big_files, [], 'Show the biggest files', '', 'e230', 'FF9F43'))
    return Done('%s can go without losing anything of yours.' % size(tot) if tot > 1 << 20 else 'There is nothing left over that could go.', rows=rows)


@act('c')
def clean_do():
    b = shutil.disk_usage('/').free
    for _n, p in JUNK:
        for r, _d, fs in os.walk(p):
            for f in fs:
                if f != 'lock':
                    try:
                        os.remove(os.path.join(r, f))
                    except OSError:
                        pass
    return 'Done: %s more free space.' % size(max(0, shutil.disk_usage('/').free - b))


@act('c')
def new_folder(name, d=DATA + '/Documents'):
    name = re.sub(r'[/\\:*?"<>|]', ' ', name).strip()[:80]
    if not name:
        raise Bad('The folder needs a name.')
    p = os.path.join(d, name)
    if os.path.exists(p):
        raise Bad('There is already a folder "%s" in %s.' % (name, short(d)))
    os.makedirs(p); own(p); index_later(); desk('file %s' % p)
    return Done('The folder "%s" is in %s.' % (name, short(d)), ('drop_folder', [p]))


@act('c')
def drop_folder(p):              # (the way back of new_folder: only when it is still empty)
    os.rmdir(p); return 'The folder is gone again.'


def own(p):                      # as its parent folder: programs of the user can use it too
    st = os.stat(os.path.dirname(p))
    try:
        os.chown(p, st.st_uid, st.st_gid)
    except OSError:
        pass


@act('c')
def note(text):
    p = DATA + '/Documents/Notes.txt'; new = not os.path.exists(p)
    with open(p, 'a', encoding='utf-8') as f:
        f.write('%s  %s\n' % (time.strftime('%Y-%m-%d %H:%M'), text))
    if new:
        own(p)
    return Done('Written down in Documents\\Notes.txt.', rows=[file_row(p, 'Open your notes')])


@act('c')
def eject():
    m = [m for m, _t, _f in drives() if m.startswith('/run/media')]
    if not m:
        raise Bad('No USB drive is plugged in.')
    sh('sync', t=60)
    for x in m:
        c, o = sh('umount', x)
        if c:
            raise Bad('%s is still being used. Close its files first.' % os.path.basename(x))
    return 'You can pull out the USB drive now.'


# ------------------------------------------------------------------ programs
_apps = [0.0, [], []]


def apps():                      # [(id, name, kind, words, open?)] of Start, the settings pages, the open windows
    if time.monotonic() - _apps[0] > 2.0 or not _apps[1]:
        try:
            a, p = [], []
            for l in desk('apps'):
                f = l.split('\t')
                if len(f) >= 5:
                    (p if f[2] == 'page' else a).append((f[0], f[1], f[2], f[3], f[4] == '1'))
            _apps[:] = [time.monotonic(), a, p]
        except Bad:
            _apps[0] = time.monotonic()
    return _apps[1]


def pages():
    apps(); return _apps[2]


def open_names():
    return {a[1].lower() for a in apps() if a[4]}


BN_APP = {'ফাইল': 'files', 'সেটিংস': 'settings', 'সেটিং': 'settings', 'টার্মিনাল': 'terminal', 'ক্যালকুলেটর': 'calculator', 'ব্রাউজার': 'freedom', 'ফ্রিডম': 'freedom', 'নোটপ্যাড': 'notepad', 'ছবি': 'photos', 'browser': 'freedom',
          'chobi': 'photos', 'shetings': 'settings', 'explorer': 'files', 'my computer': 'files', 'this pc': 'files', 'task manager': 'task manager', 'cmd': 'terminal', 'command prompt': 'terminal', 'powershell': 'terminal',
          'control panel': 'settings', 'setting': 'settings', 'chatgpt': 'bongo ai', 'ai': 'bongo ai', 'এআই': 'bongo ai'}
BN_APP = {bn(k): v for k, v in BN_APP.items()}


def flat(s):
    return re.sub(r'[^0-9a-z\u0980-\u09ff]', '', norm(s))


_SK = {'k': 'কখচছ', 'g': 'গঘ', 'j': 'জঝয', 't': 'টঠতথৎ', 'd': 'ডঢদধ', 'n': 'ণনঞ', 'ng': 'ংঙ', 'p': 'প', 'f': 'ফ', 'b': 'বভ', 'm': 'ম', 'r': 'রড়ঢ়', 'l': 'ল', 's': 'শষস', 'h': 'হ'}
_SK = {c: k for k, v in _SK.items() for c in bn(v) if '\u0995' <= c <= '\u09df' and c != '\u09bc'} | {bn('ং'): 'ng'}
_ABC = dict(b='b', c='s', d='d', f='f', g='j', h='k', j='j', k='k', l='l', m='m', n='n', p='p', q='k', r='r', s='s', t='t', v='b', w='dbl', x='ks', z='jd')


def sound(s):                    # the consonants one hears: "ভিএলসি" and "VLC", "ফেসবুক" and "Facebook" give the same
    if re.search('[\u0980-\u09ff]', s):
        o = ''.join(_SK.get(c, '') for c in bn(unicodedata.normalize('NFC', s)).replace('\u09cd\u09af', ''))
    elif s.isupper() and len(s) < 5:
        o = ''.join(_ABC.get(c, '') for c in s.lower())
    else:
        o = s.lower()
        for a, b in (('ph', 'f'), ('sh', 's'), ('th', 't'), ('xc', 'ks'), ('x', 'ks'), ('ch', 'k'), ('ck', 'k'), ('q', 'k'), ('v', 'b'), ('z', 'j')):
            o = o.replace(a, b)
        o = re.sub(r'[^bdfghjklmnprst]', '', re.sub(r'c(?=[eiy])', 's', o).replace('c', 'k'))
    return re.sub(r'(.)\1+', r'\1', o.replace('j', 'g'))


def rank(q, name, words=''):     # how well does a name fit: 0-100
    a, b = flat(q), flat(name)
    if not a or not b:
        return 0
    if '\u0980' <= a[0] <= '\u09ff' and not '\u0980' <= b[0] <= '\u09ff':
        k = sound(a)
        if len(k) > 1 and (k == sound(name) or k in (sound(name.split()[0]), sound(name.split()[-1]))):
            return 88
    if a == b:
        return 100
    if b.startswith(a):
        return 90 if len(a) > 2 else 70
    if any(flat(w).startswith(a) for w in name.split()) and len(a) > 1:
        return 82
    if len(a) >= 3 and a in b:
        return 66
    if len(b) >= 4 and a.startswith(b):
        return 60
    if len(a) >= 4 and near(a, b[:len(a) + 1] if len(b) > len(a) + 1 else b):
        return 64
    ws = norm(words).split(); qs = [x for x in norm(q).split() if x not in FILL]
    if qs and all(any(w.startswith(x) for w in ws) for x in qs):
        return 58
    return 0


def pick(q, items, need=58):     # the best of (.., name, .., words, ..)
    q = BN_APP.get(norm(q).strip(), q)
    best = max(((rank(q, i[1], i[3]), i) for i in items), key=lambda x: x[0], default=(0, None))
    return best if best[0] >= need else (0, None)


@act('r')
def open_app(i, name):
    desk('open %s' % i); return Done('%s is open.' % name, close=True)


@act('r')
def open_page(name):
    desk('page %s' % name); return Done('Bongo AI > Models' if name == 'AI models' else 'Settings > %s' % name, close=True)


@act('r')
def open_folder(name):
    desk('file %s/%s' % (DATA, name)); return Done('%s is open.' % name, close=True)


@act('c')
def close_program(name):
    s, a = pick(name, [x for x in apps() if x[4]])
    if not a:
        raise Bad('%s is not open.' % name)
    desk('close %s' % a[0]); _apps[0] = 0
    for _i in range(20):
        time.sleep(.15)
        if not any(l.split('\t')[1] == a[0] for l in desk('windows') if '\t' in l):
            return '%s is closed.' % a[1]
    return '%s was asked to close.' % a[1]


@act('c')
def close_all():
    l = [x for x in apps() if x[4]]
    if not l:
        return 'Nothing is open.'
    for a in l:
        desk('close %s' % a[0])
    _apps[0] = 0
    return 'Asked %s to close.' % (l[0][1] if len(l) == 1 else '%d programs' % len(l))


@act('r')
def show_desktop():
    desk('desktop'); return Done('This is the desktop.', close=True)


@act('d')
def uninstall(i, name):
    desk('uninstall %s' % i); return Done('Removing %s ...' % name, close=True)


KALI = '/var/lib/bongo/kali'
KTOOLS = set('''nmap ncat netcat hydra medusa sqlmap aircrack-ng metasploit metasploit-framework msfconsole john hashcat wireshark tshark burpsuite nikto gobuster dirb ffuf ettercap bettercap wpscan maltego zaproxy
beef-xss responder netexec crackmapexec reaver wifite kismet recon-ng autopsy binwalk radare2 ghidra theharvester amass masscan sleuthkit steghide exploitdb searchsploit dnsrecon enum4linux smbmap evil-winrm feroxbuster
wfuzz commix macchanger mitmproxy sslscan tcpdump proxychains4 foremost volatility3 subfinder nuclei social-engineer-toolkit'''.split())


@act('r')
def install_kali(q):             # in Kali's own tab, in the user's sight: the command stands there, Enter is the user's
    ready = os.path.exists(KALI + '/.bongo-set'); there = os.path.exists(KALI + '/usr/bin/' + q)
    if not ready:
        with open('/run/bongo/kali-want', 'w') as f:
            f.write(q)
        desk('open kali'); return Done('Kali Linux gets ready first. %s comes with it.' % q, close=True)
    desk('open kali')
    time.sleep(1.5); desk('type %s' % (q if there else 'apt install -y ' + q))
    return Done('%s Press Enter in the Kali window.' % ('%s is there already.' % q if there else 'The command is written.'), close=True)


@act('r')
def install(q):
    c, o = sh(LIB + '/bongo-apps', 'search', q, t=150)
    r = [l.split('\t') for l in o.split('\n') if l.startswith('R\t')]
    k = q.strip().lower(); k = {'metasploit': 'metasploit-framework', 'netcat': 'ncat', 'msfconsole': 'metasploit-framework', 'searchsploit': 'exploitdb'}.get(k, k)
    rows = [hit(install_go, [f[1], f[3], f[4] if len(f) > 4 else ''], f[3], '%s program%s' % ({'linux': 'Linux', 'windows': 'Windows'}.get(f[2], f[2]), ' · ' + f[4] if len(f) > 4 and f[4] else ''), 'e390', '34C3FF') for f in r[:4] if len(f) > 3]
    if k in KTOOLS:              # a tool of Kali Linux: that one first
        ready = os.path.exists(KALI + '/.bongo-set')
        rows.insert(0, hit(install_kali, [k], '%s from Kali Linux' % k, 'In the Terminal, tab Kali Linux' if ready else 'Kali Linux gets ready first, only once', 'e916', '367BF0'))
    if not rows:
        raise Bad('No free program with the name "%s" was found. Programs from a website: download the file and open it.' % q)
    return Done('Choose one:', rows=rows)


@act('r')
def install_go(ref, name, words):
    kind, _x, pkg = ref.partition(':')
    if kind == 'linux':
        desk('install %s\t%s\t%s' % (pkg, name, words)); return Done('App Installer is open.', close=True)
    c, o = sh(LIB + '/bongo-apps', 'install', ref, t=1800)
    if c:
        raise Bad((re.findall(r'^@ error (.+)', o, re.M) or ['It could not be installed.'])[-1])
    return '%s is installed. It is in Start.' % name


@act('r')
def what_runs():
    a = [x[1] for x in apps() if x[4]]
    return Done('Open now: %s.' % ', '.join(a) if a else 'No program is open.', rows=[hit(close_program, [x], 'Close ' + x, '', 'e4f8', 'FF5C6C') for x in a[:6]])


@act('c')
def switch(name, on, say):       # parts of the system: camera ssh beacon bluetooth ...
    c, o = sh('bongo', 'switch', name, 'on' if on else 'off', t=40)
    if c:
        raise Bad(o.split('\n')[-1] or 'It did not work.')
    return Done(say, ('switch', [name, not on, 'It is as before.']))


MEDIA = ('.mp3', '.m4a', '.flac', '.ogg', '.opus', '.wav', '.mp4', '.mkv', '.webm', '.mov', '.avi')


_play = [0.0, []]


def buses():                     # the message buses of the user's programs: {address: (uid, gid)}; one in a box has its path seen from outside
    out = {}
    for p in os.listdir('/proc'):
        if p.isdigit():
            try:
                st = os.stat('/proc/' + p)
                if st.st_uid < 1000 or st.st_uid > 60000:
                    continue
                m = re.search(rb'(?:^|\0)DBUS_SESSION_BUS_ADDRESS=unix:path=([^\0,]+)', open('/proc/%s/environ' % p, 'rb').read())
                if not m:
                    continue
                a = m[1].decode(); s = os.stat('/proc/%s/root%s' % (p, a)); k = (s.st_dev, s.st_ino)
                if k not in out:
                    out[k] = (a if os.path.exists(a) and os.stat(a).st_ino == s.st_ino else '/proc/%s/root%s' % (p, a), st.st_uid, st.st_gid)
            except OSError:
                pass
    return list(out.values())


def bus(b, *a):                  # one call as the user of that bus
    c, o = sh('setpriv', '--reuid', str(b[1]), '--regid', str(b[2]), '--clear-groups', 'env', 'DBUS_SESSION_BUS_ADDRESS=unix:path=' + b[0], *a, t=3)
    return o if c == 0 else ''


def players():                   # [{bus, name, who, on, title, by, next, prev}], what plays first
    if time.monotonic() - _play[0] < 1.0:
        return _play[1]
    out = []
    for b in buses():
        for n in re.findall(r'org\.mpris\.MediaPlayer2\.\S+', bus(b, 'dbus-send', '--session', '--print-reply=literal', '--dest=org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus.ListNames')):
            o = bus(b, 'busctl', '--user', '--json=short', 'get-property', n, '/org/mpris/MediaPlayer2', 'org.mpris.MediaPlayer2.Player', 'PlaybackStatus', 'Metadata', 'CanGoNext', 'CanGoPrevious')
            try:
                s, m, nx, pv = (json.loads(x)['data'] for x in o.strip().split('\n')[:4])
            except (ValueError, KeyError, TypeError):
                continue
            g = lambda k: (m.get(k) or {}).get('data') or ''
            if s != 'Stopped':
                by = g('xesam:artist'); w = n.split('.')[3]
                out.append({'bus': b, 'name': n, 'who': 'Freedom' if w == 'chromium' and b[1] == 1000 else w[:1].upper() + w[1:], 'on': s == 'Playing', 'title': g('xesam:title') or 'a video', 'by': ', '.join(by) if isinstance(by, list) else str(by), 'next': nx, 'prev': pv})
    out.sort(key=lambda x: not x['on']); _play[:] = [time.monotonic(), out]
    return out


@act('c')
def media(what):                 # pause play next prev
    l = players(); _play[0] = 0
    l = [x for x in l if x['on'] != (what == 'play')] or (l if what != 'pause' else [])
    if not l:
        raise Bad('Nothing is playing.' if what != 'play' else 'There is nothing to go on with.')
    done = []
    for x in l if what == 'pause' else l[:1]:
        if what in ('next', 'prev') and not x[what]:
            if x['who'] == 'Freedom' and page_next(what):    # YouTube tells only for playlists that there is a next one
                return Done('Next.' if what == 'next' else 'Back.')
            raise Bad('%s has no %s one here.' % (x['who'], 'next' if what == 'next' else 'previous'))
        bus(x['bus'], 'busctl', '--user', 'call', x['name'], '/org/mpris/MediaPlayer2', 'org.mpris.MediaPlayer2.Player', {'pause': 'Pause', 'play': 'Play', 'next': 'Next', 'prev': 'Previous'}[what]); done.append(x['title'])
    return Done({'pause': 'Paused: %s.', 'play': 'Goes on: %s.', 'next': 'Next one after %s.', 'prev': 'Back from %s.'}[what] % done[0], ('media', ['play' if what == 'pause' else 'pause']) if what in ('pause', 'play') else None)


def page_next(what):
    try:
        import bongo_web
        w = bongo_web.Web(); w.attach()
        ok = w.js("(()=>{const b=document.querySelector('%s');if(!b||b.getAttribute('aria-disabled')=='true')return 0;b.click();return 1})()" % ('.ytp-next-button' if what == 'next' else '.ytp-prev-button')); w.close()
        return bool(ok)
    except Exception:
        return False


# ------------------------------------------------------------------ files by their names: to the bin, another name, another folder, a copy, zip
def where(p):
    return short(os.path.dirname(p))


def free_name(p):                # "a.txt" -> "a (2).txt" when there is one already
    if not os.path.lexists(p):
        return p
    b, e = os.path.splitext(p) if not os.path.isdir(p) else (p, '')
    return next(x for x in ('%s (%d)%s' % (b, i, e) for i in range(2, 9999)) if not os.path.lexists(x))


def there(p):
    if not os.path.lexists(p):
        raise Bad('%s is not there any more.' % short(p))


@act('c')
def trash_file(p):
    there(p); os.makedirs(TRASH, exist_ok=True); d = os.path.join(TRASH, os.path.basename(p)); d = d if not os.path.lexists(d) else '%s.%d' % (d, time.time())
    shutil.move(p, d); index_later()
    return Done('"%s" is in the bin.' % os.path.basename(p), ('put_back', [d, p]))


@act('c')
def put_back(a, b):
    if os.path.lexists(b):
        raise Bad('There is another "%s" now.' % os.path.basename(b))
    shutil.move(a, b); index_later(); return '"%s" is back in %s.' % (os.path.basename(b), where(b))


@act('c')
def rename_file(p, new):
    there(p); new = re.sub(r'[/\\:*?"<>|]', ' ', new).strip()[:200]; e = os.path.splitext(p)[1]
    if not new:
        raise Bad('It needs a name.')
    if e and not os.path.isdir(p) and not os.path.splitext(new)[1]:
        new += e
    d = os.path.join(os.path.dirname(p), new)
    if os.path.lexists(d):
        raise Bad('There is already "%s" in %s.' % (new, where(p)))
    os.rename(p, d); index_later(); return Done('It is called "%s" now.' % new, ('put_back', [d, p]), [file_row(d)])


@act('c')
def move_file(p, d):
    there(p); n = free_name(os.path.join(d, os.path.basename(p)))
    if os.path.dirname(p) == d:
        raise Bad('It is in %s already.' % short(d))
    if (d + '/').startswith(p + '/'):
        raise Bad('A folder cannot go into itself.')
    shutil.move(p, n); index_later(); return Done('"%s" is in %s now.' % (os.path.basename(n), short(d)), ('put_back', [n, p]), [file_row(n)])


@act('c')
def copy_file(p, d):
    there(p); n = free_name(os.path.join(d, os.path.basename(p)))
    if shutil.disk_usage(d).free < (du(p) if os.path.isdir(p) else os.path.getsize(p)) + (64 << 20):
        raise Bad('There is not enough room in %s.' % short(d))
    c, o = sh('cp', '-a', '--', p, n, t=1800)
    if c and not d.startswith('/run/media'):
        raise Bad('It could not be copied: %s' % o.split('\n')[-1][:120])
    index_later(); return Done('A copy is in %s.' % short(d), ('trash_file', [n]), [file_row(n)])


@act('c')
def zip_file(p):
    there(p); n = free_name(os.path.splitext(p)[0] + '.zip' if not os.path.isdir(p) else p + '.zip'); c, o = sh('7z', 'a', '-tzip', '-bd', '-y', n, p, t=1800)
    if c:
        raise Bad('It could not be packed: %s' % (o.strip().split('\n') or [''])[-1][:120])
    own(n); index_later(); return Done('%s is ready (%s).' % (os.path.basename(n), size(os.path.getsize(n))), ('trash_file', [n]), [file_row(n)])


PLAIN = {'.txt', '.md', '.csv', '.html', '.htm', '.json', '.xml', '.ini', '.conf', '.log', '.py', '.js', '.css', '.srt', '.tex', '.yml', '.yaml', '.sh', '.c', '.h', '.cpp', '.java', ''}
ARCH = ('.zip', '.7z', '.rar', '.tar', '.tar.gz', '.tgz', '.tar.xz', '.txz', '.tar.bz2', '.tar.zst')


@act('r')
def unzip_file(p):               # Files does it: it asks for the password and shows what came out
    there(p); desk('file %s' % p); return Done('Files unpacks it.', close=True)


UNDO_DIR = _T + '/undo' if _T else '/var/lib/bongo/undo'


def text_of(p):
    if os.path.isdir(p) or os.path.getsize(p) > 4 << 20:
        raise Bad('%s is not a text file.' % os.path.basename(p))
    try:
        s = open(p, encoding='utf-8', newline='').read()
    except UnicodeDecodeError:
        s = '\0'
    if '\0' in s:
        raise Bad('%s is not a plain text file. Open it in its program for this.' % os.path.basename(p))
    return s


def put_text(p, s):              # the file as it was is kept for "undo"
    os.makedirs(UNDO_DIR, exist_ok=True); b = os.path.join(UNDO_DIR, os.path.basename(p)); shutil.copyfile(p, b)
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(s)
    return ('old_text', [p, b])


@act('c')
def old_text(p, b):
    shutil.copyfile(b, p); return '%s is as it was.' % os.path.basename(p)


@act('c')
def replace_text(p, a, b):       # "in report.txt change the word blue to green"
    there(p); s = text_of(p); e = re.escape(a); fix = lambda m: b.capitalize() if m[0][:1].isupper() and not a[:1].isupper() and b == b.lower() else b
    for r in (r'(?<!\w)%s(?!\w)' % e, e):
        t, n = re.subn(r, fix, s)
        if not n:
            t, n = re.subn(r, fix, s, flags=re.I)
        if n:
            return Done('"%s" is "%s" now in %s, %s.' % (a, b, os.path.basename(p), 'once' if n == 1 else '%d times' % n), put_text(p, t), [file_row(p)])
    raise Bad('"%s" is not in %s.' % (a, os.path.basename(p)))


@act('c')
def add_text(p, a):              # "add eggs to my shopping list"
    there(p); s = text_of(p); nl = '\r\n' if '\r\n' in s else '\n'; l = [x for x in s.split(nl) if x.strip()]; m = re.match(r'\s*(?:[-*•]|\[ \]|- \[ \])\s+', l[-1]) if l else None
    return Done('Added to %s: %s' % (os.path.basename(p), a), put_text(p, s + (nl if s and not s.endswith('\n') else '') + (m[0] if m else '') + a + nl), [file_row(p)])


@act('r')
def count_files(p):
    fs = ds = 0
    for _r, d, f in os.walk(p):
        d[:] = [x for x in d if not x.startswith('.')]; n = len([x for x in f if not x.startswith('.')]); fs += n; ds += len(d)
        if _r == p:
            a, b = n, len(d)
    t = lambda n, w: '%d %s%s' % (n, w, 's' * (n != 1))
    return Done('%s%s in %s%s.' % (t(a, 'file'), ' and ' + t(b, 'folder') if b else '', short(p), ', %s with everything inside' % t(fs, 'file') if fs != a else ''), rows=[file_row(p)])


@act('r')
def file_size(p):
    there(p); return Done('"%s" has %s.' % (os.path.basename(p), size(du(p) if os.path.isdir(p) else os.path.getsize(p))), rows=[file_row(p)])


def index_later():               # names have changed: the list is read again, not while somebody waits
    _index[0] = 0.0; import threading; threading.Thread(target=index, daemon=True).start()


_the = r'(?:the |my |a |this )?(?:(?:file|folder|document|photo|picture|video|song|ফাইল|ফোল্ডার)s? )?(?:called |named )?'
_WHAT = r'(?:file|folder|document|photo|picture|video|song|ফাইল|ফোল্ডার)'
_TA = r'(?: ?(?:file|folder|ফাইল|ফোল্ডার))?(?: ?(?:ta|ti|ke|take|টা|টি|কে|টাকে))?'
FILEOP = [(re.compile(bn(a), re.I), b) for a, b in (
    (r'^(?:please )?(?:delete|remove|trash|throw away|get rid of) (?:the |my )?' + _WHAT + r's? (?:called |named )?(?P<a>.+)$', 'trash'),
    (r'^(?:please )?(?:delete|remove|trash|throw away|get rid of) (?:the |my )?(?P<a>\S.*\.[a-z0-9]{2,5})$', 'trash'),
    (r'^(?P<a>.+?)(?: ?' + _WHAT + r')(?: ?(?:ta|ti|টা|টি))? (?:delete koro|delete kore dao|muche dao|muche felo|mucho|ডিলিট করো|ডিলিট করে দাও|মুছে দাও|মুছে ফেলো|মুছো)$', 'trash'),
    (r'^(?:please )?rename ' + _the + r'(?P<a>.+?) (?:to|as|into) (?P<b>.+)$', 'rename'),
    (r'^(?P<a>.+?)' + _TA + r' ?(?:r|er|র|এর|ের)? (?:nam|naam|নাম) (?:change kore |poriborton kore |bodle |বদলে |পরিবর্তন করে )?(?P<b>.+?) (?:koro|kore dao|dao|rakho|করো|করে দাও|দাও|রাখো)$', 'rename'),
    (r'^(?:please )?(?:move|put|send) ' + _the + r'(?P<a>.+?) (?:to|into|in|onto|on) (?:the |my )?(?P<b>.+?)(?: folder)?$', 'move'),
    (r'^(?:please )?copy ' + _the + r'(?P<a>.+?) (?:to|into|onto|on) (?:the |my )?(?P<b>.+?)(?: folder)?$', 'copy'),
    (r'^(?P<a>.+?)' + _TA + r' (?P<b>\S+?)(?: folder| ফোল্ডার)? ?(?:e|te|এ|তে|ে|-এ) (?:rakho|niye jao|nao|move koro|soriye dao|soriye nao|রাখো|নিয়ে যাও|নাও|সরাও|সরিয়ে দাও)$', 'move'),
    (r'^(?P<a>.+?)' + _TA + r' (?P<b>\S+?)(?: folder| ফোল্ডার)? ?(?:e|te|এ|তে|ে|-এ) (?:copy koro|copy kore dao|kopi koro|কপি করো|কপি করে দাও)$', 'copy'),
    (r'^(?:please )?(?:zip|compress|make a zip (?:file )?(?:of|from)) (?:up )?' + _the + r'(?P<a>.+)$', 'zip'),
    (r'^in ' + _the + r'(?P<a>.+?),? (?:change|replace|swap) (?:the |every |all )?(?:words? |text |name )?["“\']?(?P<x>.+?)["”\']? (?:to|with|by|into|for) ["“\']?(?P<b>.+?)["”\']?$', 'replace'),
    (r'^(?:change|replace|swap) (?:the |every |all )?(?:words? |text |name )?["“\']?(?P<x>.+?)["”\']? (?:to|with|by|into|for) ["“\']?(?P<b>.+?)["”\']? in ' + _the + r'(?P<a>.+)$', 'replace'),
    (r'^(?P<a>\S+\.[a-z0-9]{2,5}) ?(?:e|te|er moddhe|এ|তে|এর মধ্যে) (?P<x>\S+) ?(?:er bodole|er jaygay|er jaigay|এর বদলে|এর জায়গায়|র বদলে|র জায়গায়) (?P<b>.+?) (?:koro|likho|dao|boshao|kore dao|করো|লিখো|লেখো|দাও|বসাও)$', 'replace'),
    (r'^(?:please )?(?:add|append|write) ["“\']?(?P<x>.+?)["”\']? (?:to|into|at the end of) ' + _the + r'(?P<a>.+)$', 'add'),
    (r'^(?:please )?(?:put|pack|make|turn) ' + _the + r'(?P<a>.+?) (?:in|into|as) (?:a |one )?(?:zip|zip file|archive|\.zip)$', 'zip'),
    (r'^how many (?:files|things|photos|pictures|songs|videos|documents)(?: and folders)? (?:are |are there |do i have |is )?(?:there )?(?:in|inside) ' + _the + r'(?P<a>.+?)(?: folder)?$', 'count'),
    (r'^(?P<a>.+?)(?: ফোল্ডার| folder)?(?:e|te| e| te|এ|তে|ে| এ| er moddhe|ের মধ্যে) (?:koyta|koita|koto gulo|kotogulo|কয়টা|কয়টি|কতগুলো) (?:file|ফাইল|chobi|ছবি|gan|গান)(?: ache| আছে)?$', 'count'),
    (r'^(?:please )?(?:unzip|extract|unpack|decompress) (?:the |my )?(?:file |archive |zip )?(?P<a>.+)$', 'unzip'),
    (r'^(?:how big is|how large is|(?:what is |whats )?the size of|size of) ' + _the + r'(?P<a>.+)$', 'size'))]


PATIENT = True                   # False while somebody types: then only names that are known already


def path_of(q):                  # "D:\\Documents\\a.txt", "Documents/bongo/a.txt", "/data/Music" -> the real path, or None
    q = q.strip(' "\'“”').replace('\\', '/')
    if '/' not in q:
        return None
    q = re.sub(r'^d:/?', '', q, flags=re.I); l = [q] if q.startswith('/') else [DATA + '/' + q, DATA + '/Documents/' + q]
    for p in l:
        p = os.path.normpath(p)
        if (p + '/').startswith((DATA + '/', '/run/media/')) and p != DATA and os.path.lexists(p):
            return p
    return None


def named(q, dirs=False):        # the files that are meant by a name: the whole name first, then its beginning, then all its words
    p = path_of(q)
    if p:
        return [p] if not dirs or os.path.isdir(p) else []
    m = re.match(r'(.+?) (?:in|inside|from) (?:the |my )?(.+?)(?: folder)?$', q, re.I); d = m and place(m[2])
    if d:                        # "old.txt in Documents/bongo"
        n = norm(m[1]).strip(' "\'“”.'); l = [x for x in os.listdir(d) if not x.startswith('.')]
        return [d + '/' + x for x in l if norm(x) == n or norm(os.path.splitext(x)[0]) == n][:4] or sorted(d + '/' + x for x in l if norm(x).startswith(n))[:4]
    n = norm(q).strip(' "\'“”.'); out = []
    if len(n) < 2 or not _index[0] and not PATIENT:
        return []
    w = n.split()
    for x, p in index():
        b = os.path.splitext(x)[0]; s = 3 if n in (x, b) else 2 if x.startswith(n) else 1 if all(y in x for y in w) else 0
        if s and (not dirs or os.path.isdir(p)):
            out.append((-s, p.count('/'), p))
    out.sort(); return [p for s, _d, p in out if s == out[0][0]][:4]


def place(q):                    # a folder by its name: "documents", "my usb drive", "Trip", "Documents/Trip"
    p = path_of(q)
    if p:
        return p if os.path.isdir(p) else None
    n = re.sub(r'\b(folder|the|my|drive|stick)\b|ফোল্ডার', ' ', norm(q)).strip()
    d = next((DIRS[x] for x in (n, n + 's', n.rstrip('s') + 's') if x in DIRS), None) or next((HOLDS[c] for c in concepts(n)[0] if c in HOLDS), None)
    if d:
        return DATA + '/' + d
    if n in ('usb', 'pendrive', 'pen', 'flash', 'পেনড্রাইভ') or 'USB' in concepts(n)[0] if n else False:
        return next((m for m, _t, _f in drives() if m.startswith('/run/media')), None)
    if n in ('d', 'd:'):
        return DATA
    l = [p for p in named(n, True) if norm(os.path.basename(p)) == n]
    return l[0] if l else None


COMPOSE = re.compile(bn(r"""^(?:me |us )?(?:an?|the|some|my|your|short|long|\d+|two|three|five|ten|ekta|ekti|একটা|একটি|কিছু)\b.*\b(?:lists?|letter|e-?mail|message|story|stories|poems?|essay|article|report|summary|plan|schedule|routine|recipes?|speech|song|lyrics|
jokes?|ideas|tips|facts|names|questions|answers|script|code|program|table|description|introduction|cv|resume|application|invitation|review|post|caption|quotes?|paragraphs?|explanation|biography|dialogue|golpo|kobita|chithi|talika|তালিকা|গল্প|কবিতা|চিঠি|রচনা)\b""".replace('\n', '')), re.I)      # something that has to be thought up


def file_op(text):               # "rename notes.txt to plan", "move invoice to Documents", "photo.zip khule dao"
    t = re.sub(r'\s+', ' ', bn(unicodedata.normalize('NFC', text))).strip(' .!?।')
    for r, op in FILEOP:
        m = r.match(t)
        if not m:
            continue
        if op == 'add' and COMPOSE.match(m['x']) and not re.search('["“]', text):
            continue             # "write a packing list for three days into list.txt": the model's work, not these words
        l = named(m['a'], op == 'count') if op != 'count' or not place(m['a']) else [place(m['a'])]; d = place(m['b']) if op in ('move', 'copy') else None
        if op == 'unzip':
            l = [p for p in l if p.lower().endswith(ARCH)]
        if op in ('replace', 'add'):
            l = [p for p in l if os.path.splitext(p)[1].lower() in PLAIN and not os.path.isdir(p)]
        if not l or op in ('move', 'copy') and not d:
            continue
        out = []
        for p in l:
            b = os.path.basename(p)
            h = {'trash': lambda: hit(trash_file, [p], 'Move "%s" to the bin' % b, where(p), 'e4a6', R_), 'rename': lambda: hit(rename_file, [p, m['b'].strip(' "\'“”')], 'Rename "%s" to "%s"' % (b, m['b'].strip(' "\'“”')), where(p), 'e3b4', B),
                 'move': lambda: hit(move_file, [p, d], 'Move "%s" to %s' % (b, short(d or '')), 'From %s' % where(p), 'e258', B), 'copy': lambda: hit(copy_file, [p, d], 'Copy "%s" to %s' % (b, short(d or '')), 'From %s' % where(p), 'e1ca', B),
                 'replace': lambda: hit(replace_text, [p, m['x'], m['b']], 'Change "%s" to "%s" in %s' % (m['x'], m['b'], b), where(p), 'e3b4', B), 'add': lambda: hit(add_text, [p, m['x']], 'Add "%s" to %s' % (m['x'], b), where(p), 'e34c', B),
                 'count': lambda: hit(count_files, [p], 'How many files are in %s?' % b, short(p), 'e24a', B),
                 'zip': lambda: hit(zip_file, [p], 'Pack "%s" into a .zip' % b, where(p), 'eb2a', B), 'unzip': lambda: hit(unzip_file, [p], 'Unpack "%s"' % b, where(p), 'eb2a', B), 'size': lambda: hit(file_size, [p], 'How big is "%s"?' % b, where(p), 'e230', O)}[op]()
            h.score = 96
            if len(l) > 1 and h.risk == 'c':             # which of them? The user chooses, nothing is done at once
                h.risk, h.ask = 'd', h.title + ' (%s)?' % where(p)
            out.append(h)
        return out
    return []


OPENP = re.compile(bn(r'^(?:please\s+)?(?:open|show(?:\s+me)?|view|start|khulo|kholo|খোলো)\s+(?:the\s+)?(?:file\s+|folder\s+|page\s+)?["“]?(?P<p>(?:file://|[a-z]:[\\/]|/|\w[^\s\\/:]*[\\/])[^"”]*?)["”]?$|'
                      r'^["“]?(?P<q>(?:file://|[a-z]:[\\/]|/)[^"”]*?)["”]?\s+(?:khulo|kholo|open koro|khule dao|খোলো|খুলে দাও|ওপেন করো)$'), re.I)
GETIT = re.compile(bn(r'^(?:please\s+)?(?:download|save|fetch|ডাউনলোড)\s+(?:the\s+)?(?:file\s+)?(?:from\s+)?(?P<u>https?://\S+?)(?:\s+(?:to|into|in|as)\s+(?:the\s+|my\s+)?(?P<d>.+?)(?:\s+folder)?)?$|'
                      r'^(?P<v>https?://\S+)\s+(?:theke\s+|থেকে\s+)?(?:download|namao|namaw|ডাউনলোড)\s*(?:koro|kore dao|dao|করো|করে দাও)?$'), re.I)


def by_address(text):            # "open D:\\Documents\\a.html", "open file:///data/...", "download https://... to Music"
    t = bn(unicodedata.normalize('NFC', text)).strip(' .।'); m = OPENP.match(t)
    if m:
        from urllib.parse import unquote
        q = m['p'] or m['q']; p = path_of(unquote(re.sub(r'(?i)^file://', '', q)) if q.lower().startswith('file:') else q)
        if p:
            return [hit(open_file, [p], 'Open %s' % os.path.basename(p), where(p), 'e256' if os.path.isdir(p) else 'e230', B, 97)]
        if re.match(r'(?i)file://|[a-z]:[\\/]', q):
            return [answer('There is no "%s".' % q, 'Look at the name again, or say only a part of it: "find %s"' % os.path.splitext(os.path.basename(q.replace('\\', '/')))[0], 'e2ce', O, 90)]
    m = GETIT.match(t)
    if m:
        d = place(m['d']) if m['d'] else DATA + '/Downloads'; u = m['u'] or m['v']; name = u.split('?')[0].rstrip('/').split('/')[-1]
        if d:
            return [hit(download, [u, d], 'Download %s' % (name if name and '.' in name and u.count('/') > 2 else URLHOST.sub(r'\1', u)), 'To %s' % short(d), 'e20c', '34C3FF', 97)]
    return []


URLHOST = re.compile(r'^https?://(?:www\.)?([^/]+).*$')


@act('c')
def download(u, d):              # in the background; a banner says when the file is there
    subprocess.Popen([LIB + '/bongo-do', '--fetch', u, d], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return Done('It is being downloaded to %s. I tell you when it is there.' % short(d))


def fetch_file(u, d):            # -> the finished file (its name comes from the website), or Bad
    tmp = os.path.join(d, '.bongo-download-%d' % os.getpid()); shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    try:
        c, o = sh('curl', '-L', '--fail', '-sS', '--retry', '2', '--connect-timeout', '20', '-A', 'BongoOS', '-J', '-O', '--output-dir', tmp, '--', u, t=86400); l = os.listdir(tmp)
        if c or not l:
            raise Bad('The download did not work: %s' % ('the website says that there is no such file' if '404' in o else re.sub(r'^curl: \(\d+\) ', '', o)[-120:] or 'no answer'))
        p = free_name(os.path.join(d, l[0])); shutil.move(os.path.join(tmp, l[0]), p); os.chmod(p, 0o644); own(p); return p
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@act('r')
def ask_ai(text):                # to the chat model, with its tools
    desk('ask %s' % text); return Done('Bongo AI has it.', close=True)


@act('r')
def updates():
    desk('page Bongo Update'); return Done('Settings > Bongo Update looks now.', close=True)


# ------------------------------------------------------------------ the web
SITES = {'youtube': 'https://www.youtube.com', 'facebook': 'https://www.facebook.com', 'gmail': 'https://mail.google.com', 'whatsapp': 'https://web.whatsapp.com', 'google': 'https://www.google.com', 'github': 'https://github.com',
         'messenger': 'https://www.messenger.com', 'instagram': 'https://www.instagram.com', 'wikipedia': 'https://www.wikipedia.org', 'maps': 'https://maps.google.com', 'google maps': 'https://maps.google.com', 'google drive':
         'https://drive.google.com', 'chatgpt': 'https://chatgpt.com', 'claude': 'https://claude.ai', 'x': 'https://x.com', 'twitter': 'https://x.com', 'linkedin': 'https://www.linkedin.com', 'netflix': 'https://www.netflix.com',
         'reddit': 'https://www.reddit.com', 'telegram': 'https://web.telegram.org', 'prothom alo': 'https://www.prothomalo.com', 'daraz': 'https://www.daraz.com.bd', 'bkash': 'https://www.bkash.com', 'amazon': 'https://www.amazon.com'}
FINDERS = {'google': ('Google', 'https://www.google.com/search?q='), 'youtube': ('YouTube', 'https://www.youtube.com/results?search_query='), 'wikipedia': ('Wikipedia', 'https://en.wikipedia.org/w/index.php?search='),
           'github': ('GitHub', 'https://github.com/search?q='), 'maps': ('Google Maps', 'https://www.google.com/maps/search/'), 'daraz': ('Daraz', 'https://www.daraz.com.bd/catalog/?q=')}
FINDERS.update({'ইউটিউব': FINDERS['youtube'], 'গুগল': FINDERS['google'], 'উইকিপিডিয়া': FINDERS['wikipedia']})
SITES_BN = {'youtube': 'ইউটিউব', 'facebook': 'ফেসবুক ফেইসবুক', 'google': 'গুগল গুগুল', 'gmail': 'জিমেইল জিমেল', 'whatsapp': 'হোয়াটসঅ্যাপ হোয়াটসএপ', 'messenger': 'মেসেঞ্জার ম্যাসেঞ্জার', 'instagram': 'ইনস্টাগ্রাম', 'wikipedia': 'উইকিপিডিয়া',
            'telegram': 'টেলিগ্রাম', 'netflix': 'নেটফ্লিক্স', 'daraz': 'দারাজ', 'twitter': 'টুইটার', 'linkedin': 'লিংকডইন', 'bkash': 'বিকাশ', 'chatgpt': 'চ্যাটজিপিটি'}
SITES.update({norm(w): SITES[k] for k, v in SITES_BN.items() for w in v.split()}); SITES['প্রথম আলো'] = SITES['prothom alo']
FINDERS.update({'you tube': FINDERS['youtube'], 'yt': FINDERS['youtube'], 'wiki': FINDERS['wikipedia'], 'google maps': FINDERS['maps'], 'google map': FINDERS['maps']})
_S = r'(?P<s>google maps?|google|youtube|you tube|yt|wikipedia|wiki|github|maps|daraz|ইউটিউব|গুগল|উইকিপিডিয়া)'
_BN = r'(?:search (?:koro|kore dao|dao)|search|khujo|khojo|khoj koro|khuje dao|dekhao|dekhaw|chalao|chalaw|bajao|play koro|সার্চ করো|সার্চ দাও|খোঁজো|খোঁজ করো|খুঁজে দাও|দেখাও|চালাও|বাজাও)'
WEBQ = [re.compile(bn(x), re.I) for x in (
    r'^(?:(?:go to|open|visit)\s+)?' + _S + r'\s*(?:,|\band then\b|\band\b|\bthen\b|\s)\s*(?:and |then )?(?:search|find|look)(?:\s+(?:for|up))?\s+(?P<q>.+)$',   # go to youtube and search for X
    r'^(?:search|find|look\s*up|look for|look)\s+(?:on |in )?' + _S + r'\s+(?:for\s+|about\s+)?(?P<q>.+)$',                                                           # search youtube for X
    r'^(?:search|find|look\s*up|look for|play|show me|watch|listen to|google)\s+(?:for\s+)?(?P<q>.+?)\s+(?:on|in|at|from|e|te|এ|তে)\s+' + _S + r'$',                   # play X on youtube
    r'^' + _S + r'(?:\s+(?:e|te|theke|এ|তে|থেকে)|ে|-এ|এ|তে)\s+(?P<q>.+?)\s+' + _BN + r'$',                                                                               # youtube e X chalao
    r'^' + _S + r'\s+(?P<q>.+)$')]                                                                                                                                        # google X
STEP = re.compile(bn(r'(?:,|;|\.\s|\band\b|\bthen\b|\bafter that\b|\bar\b|\bebong\b|\btarpor\b|এবং|তারপর|আর)\s*(?:and\s+|then\s+)*(?:please\s+)?'
                  r'(?P<v>(?:play|open|click|press|tap|buy|order|download|send|write|read|tell|show|give|choose|pick|select|add|put|save|make|create|post|like|subscribe|summari[sz]e|compare|copy|paste|find|close|search|look|type|go|scroll|'
                  r'translate|explain|turn|set|get|start|stop|install|say|fill|tick|untick|submit|watch|listen|delete|remove|rename|move|check|book|pay|sign|log|reply|message|call|draw|count|list|chalao|bajao|khulo|kholo|dekhao|bolo|likho|lekho|koro|'
                  r'চালাও|বাজাও|খোলো|দেখাও|বলো|লিখো|লেখো|করো|দাও|পড়ো|খোঁজো|পাঠাও)\b)'), re.I)


def find_web(text):              # -> a hit, None (no search on a website) or False (more than a search: "... and play the first one")
    t = re.sub(r'(?i)^(?:please|pls|hey bongo|bongo|can you|could you)[,\s]+', '', bn(unicodedata.normalize('NFC', text)).strip(' .?!।'))
    for i, rx in enumerate(WEBQ):
        m = rx.match(t)
        if m and m['q'].strip(' "“”'):
            q = m['q'].strip(' "“”')
            if re.fullmatch(bn(r'(?:(?:e|te|ta|এ|তে|টা)\s+)?(?:khulo|kholo|khule dao|open koro|open|chalu koro|jao|dhuko|খোলো|খুলে দাও|ওপেন করো|চালু করো|যাও|ঢুকো)'), q, re.I):
                return None                              # "youtube khulo": the site itself
            if STEP.search(q):
                return False
            g = FINDERS[' '.join(m['s'].lower().split())]
            return hit(open_web, [g[1] + quote(q)], 'Search %s for "%s"' % (g[0], q), 'In Freedom', 'e30c', P, 90 if i == 4 else 96)
    return None


def many(text):                  # several steps in one sentence?
    return bool(STEP.search(bn(unicodedata.normalize('NFC', text))))


_O = {'first': 'first 1st prothom protom প্রথম', 'second': 'second 2nd ditio dwitiyo dittio দ্বিতীয়', 'third': 'third 3rd tritio তৃতীয়', 'last': 'last sesh shesh শেষ'}
_O = {bn(w): k for k, v in _O.items() for w in v.split()}
_K = {'video': 'video movie song gaan gan ভিডিও গান', 'result': 'result', 'link': 'link লিংক', 'picture': 'picture image photo chobi ছবি', 'one': 'one item product article post story news'}
_K = {bn(w): k for k, v in _K.items() for w in v.split()}
_NTH = r'(?P<o>' + '|'.join(_O) + r')\s+(?:\w+\s+)?(?P<k>' + '|'.join(_K) + r')(?:s|\s?ta|\s?ti|\s?টা|\s?টি)?'
_END = re.compile(bn(r'(?:khulo|kholo|khujo|khojo|chalao|bajao|koro|dao|dekhao|bondho|খোলো|খোঁজো|চালাও|বাজাও|করো|দাও|দেখাও|বন্ধ)(\s*,\s*)'), re.I)       # Bangla has its verb at the end: "youtube khulo, gaan khujo"
WSTEP = [(re.compile(bn(x), re.I), f) for x, f in (
    (r'^(?:play|open|click(?: on)?|press|tap(?: on)?|choose|pick|select|watch|show|go to|read)\s+(?:me\s+)?(?:the\s+)?' + _NTH + r'$', lambda m: {'action': 'click', 'what': '%s %s' % (_O[bn(m['o'].lower())], _K[bn(m['k'].lower())])}),
    (r'^' + _NTH + r'\s+(?:chalao|chalaw|bajao|khulo|kholo|open koro|play koro|click koro|dekhao|চালাও|বাজাও|খোলো|দেখাও)$', lambda m: {'action': 'click', 'what': '%s %s' % (_O[bn(m['o'].lower())], _K[bn(m['k'].lower())])}),
    (r'^(?:search|look|find)(?:\s+(?:for|up))?\s+(?P<q>.+)$', lambda m: {'action': 'type', 'what': '', 'text': m['q'].strip(' "“”'), 'enter': True}),
    (r'^(?P<q>.+?)\s+(?:search koro|khujo|khojo|সার্চ করো|খোঁজো)$', lambda m: {'action': 'type', 'what': '', 'text': m['q'].strip(' "“”'), 'enter': True}),
    (r'^(?:type|write|enter|put)\s+["“]?(?P<q>.+?)["”]?\s+(?:in|into|in to)\s+(?:the\s+)?(?P<b>.+?)(?:\s+(?:box|field))?$', lambda m: {'action': 'type', 'what': m['b'], 'text': m['q']}),
    (r'^(?:click|press|tap)(?:\s+on)?\s+(?:the\s+)?(?P<q>.+?)(?:\s+(?:button|link))?$', lambda m: {'action': 'click', 'what': m['q'].strip(' "“”')}),
    (r'^scroll(?:\s+(?P<q>down|up))?(?: a bit| a little| more)?$', lambda m: {'action': 'scroll', 'what': (m['q'] or 'down').lower()}),
    (r'^(?:submit|send|save)(?:\s+(?:it|this|the\s+form|form))?(?:\s+(?:now|please))?$|^(?:press|click)\s+(?:the\s+)?(?:submit|send)(?:\s+button)?$|^(?:submit|save)\s+(?:koro|kore dao)$', lambda m: {'action': 'click', 'what': 'save' if 'save' in m[0].lower() else 'submit'}),
    (r'^(?:go\s+)?back$', lambda m: {'action': 'back'}))]


_F = bn(r'(?:form|ফর্ম)\s?(?:ta|ti|টা|টি)?'); _FV = bn(r'(?:puron|purno|fill ?up|fill ?in|fill|পূরণ|পুরন|ফিলাপ|ফিল আপ)\s*(?:koro|korun|kore dao|kore daw|করো|করুন|করে দাও)?')
_FILL = [re.compile(bn(x), re.I) for x in (                    # the words of a form: bongo_web.fill finds the boxes for them on the page itself
    r'^(?:fill|complete)(?:\s+(?:it|this|that|them|the|form|page|in|out|up|with|everything|sign-?up|registration|contact|order|boxes|fields))*\s*[:,-]?\s*(?P<q>.+)$',
    r'^(?:(?:ei|the|এই)\s+)?' + _F + r'\s*' + _FV + r'\s*[:,-]?\s*(?P<q>.+)$',
    r'^(?P<q>.+?)\s+(?:diye|dia|দিয়ে)\s+(?:(?:ei|the|এই)\s+)?' + _F + r'\s*' + _FV + r'$',
    r'^(?P<q>(?:tick|untick|uncheck|mark|(?:do not|don.?t) tick)\s+.+)$', r'^(?P<q>check\s+.+\s+(?:box|checkbox))$', r'^(?P<q>.+\s(?:tick|টিক)\s*(?:dao|daw|koro|দাও|করো))$')]
_LIKE = re.compile(r'(?i)^(?:set|choose|select|pick|put|enter)\s+(?!the (?:first|second|third|last))(?!.*\b(?:e-?mail to|letter|order)\b)\S.*\s(?:to|as|for|in|into|from)\s+\S.*$')      # "set the city to Sylhet": when it is nothing of the computer's


def form_step(p, weak=False):
    p = re.sub(r'(?i)^(?:please|now|then|and|also)\s+', '', p)
    if weak:
        return {'action': 'fill', 'text': p} if _LIKE.match(p) else None
    m = next((m for m in (rx.match(p) for rx in _FILL) if m), None)
    return {'action': 'fill', 'text': m['q'].strip()} if m and not re.fullmatch(r'(?i)(?:it|this|that|the form|in|out|the boxes)', m['q'].strip()) else None


def web_step(text):              # one step on the page in front, in plain words -> what the AI's tool "web" has to do, or None
    t = re.sub(r'(?i)^(?:please|now|then|and|ok|okay|ekhon|tarpor)[,\s]+', '', bn(unicodedata.normalize('NFC', text)).strip(' .?!।,'))
    s = form_step(t)
    for rx, f in WSTEP if not s else ():
        m = rx.match(t)
        if m:
            return f(m)
    return s


def plan(text, ctx=''):          # "go to youtube, search for lofi and play the first video" -> ([(tool, its arguments), ...], the words from where it is no longer plain)
    t = bn(unicodedata.normalize('NFC', re.sub(r'\s+', ' ', text.strip()))); cut = [0]; end = []; said = [m.span() for m in re.finditer(r'["“][^"”]*["”]', t)]      # (what stands in quotes is one piece)
    for m in STEP.finditer(t):
        if m.start() > 0 and not any(a < m.start('v') < e for a, e in said):
            end.append(m.start()); cut.append(m.start('v'))
    more = [(m.start(1), m.end(1)) for m in _END.finditer(t)] + ([m.span() for m in SPLIT.finditer(t)] if len(cut) == 1 else [])
    for a, e in more:
        if a not in end and e < len(t):
            end.append(a); cut.append(e)
    cut.sort(); end.sort(); end.append(len(t)); steps = []; last = ''
    for a, e in zip(cut, end):
        p = t[a:e].strip(' ,.;!।'); s = None
        if last and re.match(r'(?i)^(?:close|quit|exit) (?:it|that|this)(?: again)?$', p):
            p = 'close ' + last
        if last and re.match(bn(r'(?i)^(?:(?:open|start|run|launch)\s+(?:it|that|this)(?:\s+(?:now|then))?|(?:(?:eta|oita|ota|seta|এটা|ওটা)\s+)?(?:khulo|kholo|chalu koro|open koro|খোলো|চালু করো))$'), p):      # "install gimp and open it"
            p = 'open ' + last
        if ctx == 'web':
            s = web_step(p); s = ('web', s) if s else None
            if s and s[1]['action'] == 'fill' and steps and steps[-1][0] == 'web' and steps[-1][1]['action'] == 'fill':      # one form, one go
                steps[-1][1]['text'] += '; ' + s[1]['text']; continue
        if not s:
            h = next(iter(one(p) if find_web(p) is not False else []), None)
            if h and h.fn and h.score >= 84 and h.risk in 'rc' and h.fn not in ('ask_ai', 'show_how', 'several'):
                page = h.args[0] if h.fn == 'open_web' else 'file://' + quote(h.args[0]).replace('%2F', '/') if h.fn == 'open_file' and re.search(r'(?i)\.x?html?$', h.args[0]) else ''      # a saved web page is a page, too
                s = ('web', {'action': 'open', 'what': page}) if page else ('computer', {'order': p}); ctx = 'web' if page else 'app' if h.fn in ('open_app', 'open_file') else ctx
                last = 'freedom' if page else {'open_app': str(h.args[-1]), 'open_page': 'settings', 'install': str(h.args[0])}.get(h.fn, last)
        if not s and ctx == 'web':
            s = form_step(p, True); s = ('web', s) if s else None
            if s and steps and steps[-1][0] == 'web' and steps[-1][1]['action'] == 'fill':
                steps[-1][1]['text'] += '; ' + s[1]['text']; continue
        if not s and ctx == 'app':
            m = re.match(r'(?i)^(?:write|type)\s+["“](.+)["”]$', p); s = ('screen', {'action': 'type', 'what': m[1]}) if m else None
        if not s and steps and steps[-1][0] == 'web' and steps[-1][1]['action'] == 'fill' and re.match(r'(?i)(?:message|post|book|call|sign|list|order|count|check)\b', p):      # "... and message "hello"": the name of a box, not an order
            steps[-1][1]['text'] += '; ' + p; continue
        if not s:
            return steps, t[a:]
        steps.append(s)
    return steps, ''


URL = re.compile(r'^(https?://\S+|(?:[a-z0-9-]+\.)+(?:com|org|net|io|dev|ai|app|me|bd|in|uk|edu|gov|info|tv|co|gg|xyz)(?:/\S*)?)$', re.I)


@act('r')
def open_web(u):
    desk('web %s' % (u if '://' in u else 'https://' + u)); return Done('Opened in Freedom.', close=True)


def quote(s):
    from urllib.parse import quote as q
    return q(s, safe='')


def fetch(u, t=12):
    import urllib.request
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'BongoOS'}), timeout=t) as r:
            return json.loads(r.read(1 << 20))
    except (OSError, ValueError):
        raise Bad('The internet did not answer.')


WMO = {0: 'clear', 1: 'mostly clear', 2: 'some clouds', 3: 'cloudy', 45: 'fog', 48: 'fog', 51: 'light drizzle', 53: 'drizzle', 55: 'drizzle', 61: 'light rain', 63: 'rain', 65: 'heavy rain', 71: 'light snow', 73: 'snow',
       75: 'heavy snow', 80: 'showers', 81: 'showers', 82: 'heavy showers', 95: 'thunderstorm', 96: 'thunderstorm with hail', 99: 'thunderstorm with hail'}


def my_place():
    p = rd(PLACE)
    if p:
        return p
    z = os.path.realpath('/etc/localtime'); return z.rsplit('/', 1)[-1].replace('_', ' ') if 'zoneinfo' in z else ''


@act('r')
def weather(place):              # Open-Meteo: free, no key, sends nothing but the name of the place
    q = place or my_place()
    if not q or q in ('UTC', 'localtime'):
        raise Bad('Say the place too: "weather Dhaka".')
    g = (fetch('https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&name=' + quote(q)).get('results') or [None])[0]
    if not g:
        raise Bad('There is no place with the name "%s".' % q)
    if place:
        try:
            with open(PLACE, 'w') as f:
                f.write(g['name'])
        except OSError:
            pass
    w = fetch('https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m&daily=temperature_2m_max,temperature_2m_min,'
              'precipitation_probability_max,weather_code&forecast_days=4&timezone=auto' % (g['latitude'], g['longitude']))
    c, d = w['current'], w['daily']
    day = lambda i: '%s: %d to %d °C, %s, rain %d %%' % ('Today' if i == 0 else 'Tomorrow' if i == 1 else datetime.date.fromisoformat(d['time'][i]).strftime('%A'), round(d['temperature_2m_min'][i]), round(d['temperature_2m_max'][i]),
                                                         WMO.get(d['weather_code'][i], 'mixed'), d['precipitation_probability_max'][i] or 0)
    return '%s: %d °C, %s. It feels like %d °C, humidity %d %%, wind %d km/h.\n%s' % (g['name'], round(c['temperature_2m']), WMO.get(c['weather_code'], 'mixed'), round(c['apparent_temperature']), c['relative_humidity_2m'],
                                                                                 round(c['wind_speed_10m']), '\n'.join(day(i) for i in range(len(d['time'])))) + '\nOpen-Meteo.com'


CUR = {'usd': 'USD', 'dollar': 'USD', 'dollars': 'USD', '$': 'USD', 'ডলার': 'USD', 'bdt': 'BDT', 'taka': 'BDT', 'tk': 'BDT', '৳': 'BDT', 'টাকা': 'BDT', 'eur': 'EUR', 'euro': 'EUR', 'euros': 'EUR', '€': 'EUR', 'ইউরো': 'EUR', 'inr': 'INR',
       'rupee': 'INR', 'rupees': 'INR', 'রুপি': 'INR', 'rupi': 'INR', 'gbp': 'GBP', 'pound': 'GBP', 'pounds': 'GBP', '£': 'GBP', 'jpy': 'JPY', 'yen': 'JPY', 'cny': 'CNY', 'yuan': 'CNY', 'sar': 'SAR', 'riyal': 'SAR', 'aed': 'AED',
       'dirham': 'AED', 'myr': 'MYR', 'ringgit': 'MYR', 'cad': 'CAD', 'aud': 'AUD', 'sgd': 'SGD', 'qar': 'QAR', 'kwd': 'KWD', 'pkr': 'PKR', 'try': 'TRY', 'krw': 'KRW'}


@act('r')
def currency(n, a, b):           # ExchangeRate-API's open list: one look a day is enough
    p = '/run/bongo/rates.json'
    try:
        if time.time() - os.path.getmtime(p) > 43200:
            raise OSError
        with open(p) as f:
            r = json.load(f)
    except (OSError, ValueError):
        r = fetch('https://open.er-api.com/v6/latest/USD').get('rates') or {}
        try:
            with open(p, 'w') as f:
                json.dump(r, f)
        except OSError:
            pass
    if a not in r or b not in r:
        raise Bad('No rate for that.')
    return '%s %s = %s %s\nToday\'s rate, exchangerate-api.com' % (nice(n), a, nice(round(n * r[b] / r[a], 2)), b)


# ------------------------------------------------------------------ time, reminders
@act('c')
def remind(at, text, kind='remind'):
    remind_add(at, kind, text)
    return Done('%s: %s.' % ('Timer' if kind == 'timer' else 'I will remind you', ('it rings at ' if kind == 'timer' else 'at ') + clock(at)), ('cancel_all', [kind]))


def remind_list():
    out = []
    for l in rd(KEEP).split('\n'):
        f = (l + '\t\t').split('\t')                    # (a timer without a name: the tab at the end of the file is gone)
        if f[0].isdigit() and f[1]:
            out.append((int(f[0]), f[1], f[2]))
    return sorted(out)


def remind_save(l):
    os.makedirs(os.path.dirname(KEEP), exist_ok=True)
    with open(KEEP + '.new', 'w', encoding='utf-8') as f:
        f.write(''.join('%d\t%s\t%s\n' % x for x in sorted(l)))
    os.replace(KEEP + '.new', KEEP); desk('reminders')


def remind_add(at, kind, text):
    l = remind_list()
    if kind == 'power':
        l = [x for x in l if x[1] != 'power']
    remind_save(l + [(int(at), kind, re.sub(r'[\t\n\x1f]+', ' ', text)[:200])])


@act('c')
def cancel_all(kind=''):
    l = remind_list(); k = [x for x in l if kind and x[1] != kind]
    if len(k) == len(l):
        return 'Nothing was planned.'
    remind_save(k); return 'Cancelled.' if len(l) - len(k) == 1 else '%d cancelled.' % (len(l) - len(k))


@act('c')
def cancel_one(at, text):
    remind_save([x for x in remind_list() if not (x[0] == at and x[2] == text)]); return 'Cancelled.'


@act('r')
def planned():
    l = remind_list()
    nm = lambda k, t: 'Timer' + (': ' + t if t else '') if k == 'timer' else ('Restart' if t == 'reboot' else 'Switch off') if k == 'power' else t
    return Done('Planned:' if l else 'Nothing is planned. Try: "remind me in 10 minutes to call Rafi".', rows=[hit(cancel_one, [a, t], '%s · %s' % (clock(a), nm(k, t)), 'Enter cancels it', 'e492', 'FF9F43') for a, k, t in l[:8]])


UNIT_T = {'s': 1, 'sec': 1, 'secs': 1, 'second': 1, 'seconds': 1, 'সেকেন্ড': 1, 'm': 60, 'min': 60, 'mins': 60, 'minute': 60, 'minutes': 60, 'mint': 60, 'minit': 60, 'miniter': 60, 'মিনিট': 60, 'মিনিটের': 60, 'h': 3600, 'hr': 3600,
          'hrs': 3600, 'hour': 3600, 'hours': 3600, 'ghonta': 3600, 'ghanta': 3600, 'ghontar': 3600, 'ঘণ্টা': 3600, 'ঘন্টা': 3600, 'ঘণ্টার': 3600, 'ঘন্টার': 3600, 'day': 86400, 'days': 86400, 'din': 86400, 'দিন': 86400}
AFTER = {bn(x) for x in ('in', 'after', 'por', 'pore', 'পর', 'পরে', 'later', 'time', 'moddhe')}
PART = {'am': 0, 'pm': 12, 'a.m': 0, 'p.m': 12, 'morning': 0, 'shokal': 0, 'sokal': 0, 'shokale': 0, 'sokale': 0, 'সকাল': 0, 'সকালে': 0, 'ভোর': 0, 'ভোরে': 0, 'bhor': 0, 'vor': 0, 'vore': 0, 'noon': 12, 'afternoon': 12, 'dupur': 12, 'dupure': 12,
        'দুপুর': 12, 'দুপুরে': 12, 'bikal': 12, 'bikel': 12, 'bikale': 12, 'bikele': 12, 'বিকাল': 12, 'বিকেল': 12, 'বিকালে': 12, 'বিকেলে': 12, 'evening': 12, 'shondha': 12, 'sondha': 12, 'shondhay': 12, 'সন্ধ্যা': 12, 'সন্ধ্যায়': 12,
        'tonight': 13, 'raat': 13, 'rat': 13, 'rate': 13, 'raate': 13, 'রাত': 13, 'রাতে': 13}
TOMO = {bn(x) for x in ('tomorrow', 'agamikal', 'agamikale', 'kal', 'kalke', 'আগামীকাল', 'আগামিকাল', 'কাল', 'কালকে')}
UNIT_T, PART = {bn(k): v for k, v in UNIT_T.items()}, {bn(k): v for k, v in PART.items()}


TAY = {bn(x) for x in ('tay', 'ta', 'tar', 'baje', 'bajey', 'টায়', 'টা', 'টার', 'বাজে', 'oclock')}
HOUR = re.compile(bn(r'(\d{1,2})()(am|pm|tay|ta|টায়|টা|টার)'))


def when(ts):                    # words -> (moment, how long or None, the words that were not used) or None
    w = [t.w for t in ts]; used, dur, at = set(), 0.0, None
    for i, x in enumerate(w):                                   # "10 minutes", "10min", "1 ghonta 30 minit"
        m = re.fullmatch(r'(\d+(?:\.\d+)?)([^\d.:%]+)', x)
        if m and m.group(2) in UNIT_T:
            dur += float(m.group(1)) * UNIT_T[m.group(2)]; used.add(i)
        elif x in UNIT_T and i and ts[i - 1].num is not None and i - 1 not in used:
            dur += ts[i - 1].num * UNIT_T[x]; used |= {i, i - 1}
        elif x in ('hour', 'ghonta', 'ঘণ্টা', 'ঘন্টা', 'minute', 'মিনিট') and i and w[i - 1] in ('an', 'a', 'half', 'আধা', 'adha', 'aadh', 'ordhek'):
            dur += UNIT_T[x] * (1 if w[i - 1] in ('an', 'a') else .5); used |= {i, i - 1}
            if w[i - 1] == 'half' or i > 1 and w[i - 2] == 'half':
                dur = UNIT_T[x] * .5; used |= {max(0, i - 2)} if i > 1 and w[i - 2] == 'half' else set()
    if dur > 0:
        used |= {i for i, x in enumerate(w) if x in AFTER}
        return time.time() + dur, dur, [t for i, t in enumerate(ts) if i not in used]
    part = next(((i, PART[x]) for i, x in enumerate(w) if x in PART), None); tomo = next((i for i, x in enumerate(w) if x in TOMO), None)
    for i, x in enumerate(w):
        m = re.fullmatch(r'(\d{1,2})[:.](\d{2})(am|pm)?', x) or HOUR.fullmatch(x)
        n = None
        if m:
            n = (int(m.group(1)), int(m.group(2) or 0)); p = {'am': 0, 'pm': 12}.get(m.group(3) or '', None); used.add(i)
        elif ts[i].num is not None and not ts[i].pct and ts[i].num < 24 and ts[i].num == int(ts[i].num) and \
                (i + 1 < len(w) and (w[i + 1] in TAY or w[i + 1] in ('am', 'pm')) or i and w[i - 1] == 'at' or part and abs(part[0] - i) == 1):
            n = (int(ts[i].num), 0); p = None; used.add(i)
            if i + 1 < len(w) and w[i + 1] in TAY:
                used.add(i + 1)
        if n and n[0] < 25 and n[1] < 60:
            h = n[0]; p = part[1] if part and p is None else p
            if part:
                used.add(part[0])
            if p == 13:
                h = h % 24 if h >= 12 and h != 12 else 0 if h == 12 else h + 12 if h >= 6 else h                     # "raat 11" 23:00, "raat 2" 02:00
            elif p == 12:
                h = h if h >= 12 else h + 12
            elif p == 0:
                h = 0 if h == 12 else h
            now = datetime.datetime.now(); d = now.replace(hour=h % 24, minute=n[1], second=0, microsecond=0)
            if tomo is not None:
                d += datetime.timedelta(days=1); used.add(tomo)
            elif d <= now:
                d += datetime.timedelta(hours=12) if p is None and h < 12 and d + datetime.timedelta(hours=12) > now else datetime.timedelta(days=1)
            at = d.timestamp(); break
    if at is None:
        return None
    return at, None, [t for i, t in enumerate(ts) if i not in used and not (t.w == 'at' and i + 1 in used)]


# ------------------------------------------------------------------ sums, units
CALC_W = [(r'(?<=\d)\s*(?:%|percent|shotangsho|শতাংশ|পার্সেন্ট)\s*(?:of|er|এর)\s*(?=[\d(])', '/100*'), (r'\bsquare root of\b|\broot\b|√', 'sqrt '), (r'\b(?:multiplied by|times|gun|goon|গুণ|গুন)\b', '*'), (r'(?<=[\d)])\s*[x×]\s*(?=[\d(])', '*'),
          (r'\b(?:divided by|over|bhag|vag|ভাগ)\b|÷', '/'), (r'\b(?:plus|jog|যোগ)\b', '+'), (r'\b(?:minus|biyog|বিয়োগ)\b|−|–', '-'), (r'\bto the power(?: of)?\b|\^', '**')]
CALC_W = [(re.compile(bn(a)), b) for a, b in CALC_W]
PCT_BN = re.compile(bn(r'^(\d[\d.]*)\s*(?:taka|টাকা)?\s*(?:er|r|এর|র)\s+(\d[\d.]*)\s*(?:%|percent|persent|shotangsho|শতাংশ|পার্সেন্ট|ভাগ)$'))
FN = {k: getattr(math, k) for k in ('sqrt', 'sin', 'cos', 'tan', 'log10', 'exp', 'floor', 'ceil', 'radians', 'degrees')}
FN.update(ln=math.log, log=math.log10, abs=abs, round=round)


def calc(text):                  # -> a number or None
    s = norm(text).strip().rstrip('=?').strip()
    s = re.sub(r'^(what is|whats|calculate|koto|how much is|কত|হিসাব করো|hishab koro)\s+', '', s); s = re.sub(r'\s*(koto|কত|=)$', '', s)
    s = PCT_BN.sub(r'(\2*\1/100)', s)
    for a, b in CALC_W:
        s = a.sub(b, s)
    s = re.sub(r'(?<=\d),(?=\d{2,3}\b)', '', s); s = re.sub(r'sqrt\s+(\d+(?:\.\d+)?)', r'sqrt(\1)', s); s = re.sub(r'(\d+(?:\.\d+)?)\s*%', r'(\1/100)', s)
    if not re.search(r'\d', s) or not re.search(r'[-+*/(]', s) or re.fullmatch(r'[-+]?[\d.]+', s) or re.search(r'[^\d\s.+\-*/()a-z,]', s):
        return None
    if re.fullmatch(r'\d{1,4}([-/])\d{1,2}\1\d{1,4}', s.replace(' ', '')):          # a date
        return None

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return n.value
        if isinstance(n, ast.Name) and n.id in ('pi', 'e'):
            return getattr(math, n.id)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -ev(n.operand) if isinstance(n.op, ast.USub) else ev(n.operand)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FN and len(n.args) == 1 and not n.keywords:
            return FN[n.func.id](ev(n.args[0]))
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right); o = type(n.op)
            if o is ast.Pow and (abs(b) > 1000 or abs(a) > 1e6):
                raise ValueError
            return {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b, ast.FloorDiv: lambda: a // b, ast.Pow: lambda: a ** b}[o]()
        raise ValueError
    try:
        v = ev(ast.parse(s, mode='eval'))
        return v if isinstance(v, (int, float)) and abs(v) < 1e300 else None
    except (SyntaxError, ValueError, KeyError, ZeroDivisionError, OverflowError, TypeError, RecursionError, MemoryError):
        return None


UNITS = {}
for _k, _l in {'length': 'mm=.001 cm=.01 m,meter,metre,meters,metres=1 km,kilometer,kilometers,kilometre,kilometres=1000 inch,inches=.0254 ft,foot,feet=.3048 yd,yard,yards=.9144 mile,miles,mi=1609.344',
               'weight': 'mg=.000001 g,gram,grams=.001 kg,kilo,kilos,kilogram,kilograms=1 ton,tonne,tonnes=1000 lb,lbs,pound,pounds=.45359237 oz,ounce,ounces=.028349523 bhori,vori,ভরি=.01166380',
               'data': 'byte,bytes=1 kb=1024 mb=1048576 gb=1073741824 tb=1099511627776', 'volume': 'ml=.001 cl=.01 l,liter,litre,liters,litres=1 gallon,gallons=3.785411784 cup,cups=.2365882',
               'area': 'sqm=1 sqft=.09290304 acre,acres=4046.8564 hectare,hectares=10000 decimal,shotok,শতক=40.468564 katha,kata,কাঠা=66.890 bigha,বিঘা=1337.80', 'speed': 'kmh=1 mph=1.609344 knot,knots=1.852',
               'time': 'second,seconds=1 minute,minutes=60 hour,hours=3600 day,days=86400 week,weeks=604800 year,years=31557600'}.items():
    for _p in _l.split():
        _n, _v = _p.split('=')
        for _x in _n.split(','):
            UNITS[bn(_x)] = (_k, float(_v), _n.split(',')[0])


def convert(text):               # "5 km in miles" -> words; currencies -> an action
    s = norm(text).strip(' ?!।'); s = re.sub(r'°\s*', '', s); s = re.sub(r'([$€£৳])\s*(\d[\d.,]*)', r'\2 \1', s)
    m = re.fullmatch(r'how many ([^\d\s]+) (?:is|are|in|for|do i get for|make|makes)\s+(\d[\d,.]*|an?|one)\s*([^\d\s]+)', s) or re.fullmatch(bn(r'(\d[\d,.]*)\s*([^\d\s]+?)(?:\s+(?:e|te|mane|=)|এ|ে|\s+এ|\s+মানে)?\s+(?:koto|কত)\s+([^\d\s]+)'), s)
    if m:                                                # "how many miles is 5 km", "5 dollar koto taka"
        g = m.groups(); s = '%s %s to %s' % ((g[1] if g[1][0].isdigit() else '1', g[2], g[0]) if s.startswith('how') else (g[0], g[1], g[2]))
    m = re.fullmatch(r'\s*(?:convert\s+|how much (?:is|are)\s+|what(?: i|)s\s+)?(\d[\d,]*(?:\.\d+)?)?\s*([^\d\s]+)\s+(?:to|in|into|=|e|te|=\s*\?|equals)\s+([^\d\s]+)\s*(?:koto|কত|\?)?', s)
    if not m:
        return None
    n, a, b = float((m.group(1) or '1').replace(',', '')), m.group(2), m.group(3)
    if a in CUR and b in CUR:
        return (n, CUR[a], CUR[b])
    if a in ('c', 'celsius') and b in ('f', 'fahrenheit'):
        return '%s °C = %s °F' % (nice(n), nice(round(n * 9 / 5 + 32, 1)))
    if a in ('f', 'fahrenheit') and b in ('c', 'celsius'):
        return '%s °F = %s °C' % (nice(n), nice(round((n - 32) * 5 / 9, 1)))
    if a in UNITS and b in UNITS and UNITS[a][0] == UNITS[b][0]:
        v = n * UNITS[a][1] / UNITS[b][1]
        return '%s %s = %s %s' % (nice(n), a, nice(float('%.6g' % v)), b)
    return None


CITY = {'london': 'Europe/London', 'new york': 'America/New_York', 'dhaka': 'Asia/Dhaka', 'kolkata': 'Asia/Kolkata', 'delhi': 'Asia/Kolkata', 'india': 'Asia/Kolkata', 'dubai': 'Asia/Dubai', 'tokyo': 'Asia/Tokyo', 'japan': 'Asia/Tokyo',
        'riyadh': 'Asia/Riyadh', 'saudi arabia': 'Asia/Riyadh', 'mecca': 'Asia/Riyadh', 'makkah': 'Asia/Riyadh', 'kuala lumpur': 'Asia/Kuala_Lumpur', 'malaysia': 'Asia/Kuala_Lumpur', 'singapore': 'Asia/Singapore', 'paris': 'Europe/Paris',
        'berlin': 'Europe/Berlin', 'germany': 'Europe/Berlin', 'italy': 'Europe/Rome', 'rome': 'Europe/Rome', 'los angeles': 'America/Los_Angeles', 'california': 'America/Los_Angeles', 'san francisco': 'America/Los_Angeles', 'toronto': 'America/Toronto',
        'canada': 'America/Toronto', 'sydney': 'Australia/Sydney', 'australia': 'Australia/Sydney', 'beijing': 'Asia/Shanghai', 'china': 'Asia/Shanghai', 'moscow': 'Europe/Moscow', 'istanbul': 'Europe/Istanbul', 'karachi': 'Asia/Karachi',
        'pakistan': 'Asia/Karachi', 'usa': 'America/New_York', 'uk': 'Europe/London', 'qatar': 'Asia/Qatar', 'doha': 'Asia/Qatar', 'kuwait': 'Asia/Kuwait', 'seoul': 'Asia/Seoul', 'korea': 'Asia/Seoul', 'utc': 'UTC'}


def days_until(text):            # "days until 2027-02-17", "16 december koto din baki"
    s = norm(text)
    if not re.search(r'\b(until|till|baki|left|to)\b|বাকি', s) or not re.search(r'\bdays?\b|\bdin\b|দিন', s):
        return None
    d = None; today = datetime.date.today(); m = re.search(r'(\d{4})-(\d{1,2})-(\d{1,2})', s)
    mon = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
    try:
        if m:
            d = datetime.date(*map(int, m.groups()))
        else:
            m = re.search(r'(\d{1,2})(?:st|nd|rd|th)?\s+(%s)[a-z]*(?:\s+(\d{4}))?' % '|'.join(mon), s) or re.search(r'(%s)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s+(\d{4}))?' % '|'.join(mon), s)
            if m:
                g = m.groups(); day, mo = (int(g[0]), mon.index(g[1])) if g[0].isdigit() else (int(g[1]), mon.index(g[0]))
                d = datetime.date(int(g[2]) if g[2] else today.year, mo + 1, day)
                if not g[2] and d < today:
                    d = d.replace(year=today.year + 1)
    except ValueError:
        return None
    return '%d days until %s' % ((d - today).days, d.strftime('%A, %d %B %Y')) if d else None


# ------------------------------------------------------------------ sentences -> rows
RULES = []


def rule(needs, base=88, opts='', slot=None):          # needs: 'A B | C' = the words of A and B, or of C
    def deco(f):
        for alt in needs.split('|'):
            RULES.append((alt.split(), base, set(opts.split()), slot, f))
        return f
    return deco


def match(ts, need, opts, slot, tw=()):  # -> (score, name words, a word was only begun or misspelt) or None
    used = {}; opts = opts | set(need)
    for c in sorted(need, key=lambda c: sum(c in t.c for t in ts)):
        k = [i for i, t in enumerate(ts) if c in t.c and i not in used]
        if not k:
            return None
        i = min(k, key=lambda i: (-ts[i].sure, len(ts[i].c))); used[i] = c
    pen, rest = sum((1 - ts[i].sure) * 25 for i in used), []
    for i, t in enumerate(ts):
        if i in used:
            continue
        if slot == 'name':
            rest.append((i, t))
        elif t.num is not None and slot == 'num' or slot == 'when' and i in tw:
            continue
        elif t.fill or t.w in SOFT or set(t.c) & opts:
            continue
        else:
            pen += 40
    while rest and rest[0][1].fill:
        rest.pop(0)
    while rest and rest[-1][1].fill:
        rest.pop()
    return pen, [t for _i, t in rest], any(ts[i].sure < 1 for i in used)


def num(ts):
    return next((t.num for t in ts if t.num is not None), None)


def asks(ts):                    # "is the wifi on?", "wifi ki chalu": a question, not an order
    return ts[0].w in ('is', 'are') or any(t.w in ASKEND for t in ts[1:])


ASKEND = {bn(x) for x in 'ki kina naki কি কিনা নাকি'.split()}


def is_on(name, on, change, ic='e2ce', col='4F8CFF'):     # its answer, and the row that changes it
    change.score = 70
    return [answer('%s is %s' % (name, 'on' if on else 'off'), '', ic, col, 92), change]


def words(ts):
    return ' '.join(t.raw for t in ts)


V, B, G, O, P, R_ = '7B6DFF', 'FFB020', '2FD18F', 'FF9F43', '9B6BFF', 'FF5C6C'


@rule('VOL UP | LOUDER | VOL TOOFEW', 90, 'VOL COMPUTER', 'num')
def r_volup(ts, rest):
    n = num(ts)
    if n and n >= 25:
        return hit(volume, [int(n)], 'Set the volume to %d %%' % n, 'Now: %s %%' % dget('vol'), 'e44a', V)
    return hit(volume, [int(n or 10), True], 'Louder', 'Volume now: %s %%' % dget('vol'), 'e44a', V)


@rule('VOL DOWN | QUIETER | VOL TOOMUCH', 90, 'VOL COMPUTER', 'num')
def r_voldown(ts, rest):
    n = num(ts)
    return hit(volume, [-int(n or 10), True], 'Quieter', 'Volume now: %s %%' % dget('vol'), 'e44c', V)


@rule('VOL', 80, 'COMPUTER WHAT MUCH HOW', 'num')
def r_vol(ts, rest):
    n = num(ts); d = dget('vol', 'mute')
    if n is not None and 0 <= n <= 100:
        return [hit(volume, [int(n)], 'Set the volume to %d %%' % n, 'Now: %s %%' % d['vol'], 'e44a', V, 94)]
    return [answer('Volume: %s %%%s' % (d['vol'], ' (sound off)' if d['mute'] == '1' else ''), 'Say "volume 40", "louder" or "mute"', 'e44a', V), hit(mute, [d['mute'] != '1'], 'Sound on' if d['mute'] == '1' else 'Sound off', '', 'e45a', V, 70)]


@rule('VOL MAX', 90, 'UP')
def r_volmax(ts, rest):
    return hit(volume, [100], 'Set the volume to 100 %', 'Now: %s %%' % dget('vol'), 'e44a', V)


@rule('VOL HALF', 90)
def r_volhalf(ts, rest):
    return hit(volume, [50], 'Set the volume to 50 %', 'Now: %s %%' % dget('vol'), 'e44a', V)


@rule('MUTE | VOL OFF', 90, 'VOL COMPUTER WHAT ON')
def r_mute(ts, rest):
    if asks(ts):
        m = dget('mute') == '1'; return is_on('The sound', not m, hit(mute, [not m], 'Sound on' if m else 'Sound off', '', 'e44a' if m else 'e45a', V), 'e44a', V)
    return hit(mute, [True], 'Sound off', '', 'e45a', V)


@rule('UNMUTE | VOL ON', 90, 'VOL COMPUTER WHAT')
def r_unmute(ts, rest):
    if asks(ts):
        return r_mute(ts, rest)
    return hit(mute, [False], 'Sound on', '', 'e44a', V)


@rule('BRIGHT UP | BRIGHTER | BRIGHT TOOFEW', 90, 'SCREEN BRIGHT LIGHT', 'num')
def r_brup(ts, rest):
    n = num(ts); return hit(brightness, [int(n), False] if n and n >= 25 else [int(n or 15), True], 'Brighter' if not n or n < 25 else 'Set the brightness to %d %%' % n, bright_now(), 'e472', B)


@rule('BRIGHT DOWN | DIM SCREEN | DIM | BRIGHT TOOMUCH', 90, 'SCREEN BRIGHT', 'num')
def r_brdown(ts, rest):
    return hit(brightness, [-int(num(ts) or 15), True], 'Darker screen', bright_now(), 'e474', B)


@rule('BRIGHT', 80, 'SCREEN WHAT MUCH HOW', 'num')
def r_bright(ts, rest):
    n = num(ts); v = dget('bright')
    if n is not None and 0 <= n <= 100:
        return hit(brightness, [int(n)], 'Set the brightness to %d %%' % n, 'Now: %s %%' % v, 'e472', B, 94)
    return answer('Brightness: %s %%' % v, 'Say "brightness 60" or "brighter"', 'e472', B)


@rule('BRIGHT MAX', 90, 'SCREEN UP')
def r_brmax(ts, rest):
    return hit(brightness, [100], 'Set the brightness to 100 %', '', 'e472', B)


@rule('BRIGHT HALF', 90, 'SCREEN')
def r_brhalf(ts, rest):
    return hit(brightness, [50], 'Set the brightness to 50 %', '', 'e472', B)


@rule('DARK | DARK ON | LIGHT THEME OFF', 88, 'THEME ON SCREEN WHAT')
def r_dark(ts, rest):
    if asks(ts):
        d = dget('dark') == '1'; return is_on('Dark mode', d, hit(dark, [not d], 'Light mode' if d else 'Dark mode', '', 'e472' if d else 'e330', V), 'e330', V)
    if any('OFF' in t.c for t in ts) and not any('LIGHT' in t.c for t in ts):
        return None
    return hit(dark, [True], 'Dark mode', 'On now' if dget('dark') == '1' else 'Dark windows and taskbar', 'e330', V)


@rule('LIGHT THEME | DARK OFF | LIGHT ON THEME', 90, 'THEME ON WHAT')
def r_light(ts, rest):
    if asks(ts):
        return r_dark(ts, rest)
    return hit(dark, [False], 'Light mode', 'On now' if dget('dark') != '1' else 'Light windows and taskbar', 'e472', B)


NLNAME = {'night_light', 'night_mode', 'blue_light', 'nait_lait', 'নাইট_লাইট'}


@rule('NIGHTL | NIGHTL ON', 88, 'WHAT SCREEN')
def r_nl(ts, rest):
    on = dget('nlmode') != '0'
    if asks(ts):
        return is_on('Night light', on, hit(night_light, [not on], 'Night light %s' % ('off' if on else 'on'), '', 'e58e', O), 'e58e', O)
    want = any('ON' in t.c or 'NIGHTL' in t.c and t.w not in NLNAME for t in ts) or not on       # "warmer", "my eyes hurt": on, never the other way round; only its bare name switches it over
    return hit(night_light, [want], 'Night light %s' % ('on' if want else 'off'), 'On now' if on else 'Warmer colours, easier on the eyes', 'e58e', O)


@rule('NIGHTL EVENING', 90, 'SCREEN MAKE ON ALL WHAT')
def r_nlauto(ts, rest):
    return hit(night_light, [2], 'Night light every evening', 'Warmer colours by the clock; the times are in Settings > Display', 'e58e', O) if not asks(ts) and not any('OFF' in t.c for t in ts) else None


@rule('NIGHTL OFF', 91, 'WHAT')
def r_nloff(ts, rest):
    if asks(ts):
        return r_nl(ts, rest)
    return hit(night_light, [False], 'Night light off', '', 'e58e', O)


def r_switch(c, name, get, fn, ic, icoff, col, on_first=True):
    def on(ts, rest):
        return both(ts, rest) if asks(ts) else hit(fn, ON[c], '%s on' % name, 'On now' if get() else '', ic, col)

    def off(ts, rest):
        return both(ts, rest) if asks(ts) else hit(fn, OFF[c], '%s off' % name, '' if get() else 'Off now', icoff, col)

    def both(ts, rest):
        o = get(); r = hit(fn, OFF[c] if o else ON[c], '%s %s' % (name, 'off' if o else 'on'), 'On now' if o else 'Off now', icoff if o else ic, col); return is_on(name, o, r, ic, col) if asks(ts) else r
    rule(c + ' ON', 91, 'COMPUTER THEME WHAT')(on); rule(c + ' OFF', 91, 'COMPUTER THEME WHAT')(off); rule(c, 78, 'COMPUTER THEME')(both)


ON = {'WIFI': ['wifi', True], 'BT': ['bt', True], 'AIR': ['air', True], 'MIC': [True], 'DND': [True], 'CAMERA': ['camera', True, 'The camera is on.'], 'SSH': ['ssh', True, 'Remote access is on: Bongo Link can connect.']}
OFF = {'WIFI': ['wifi', False], 'BT': ['bt', False], 'AIR': ['air', False], 'MIC': [False], 'DND': [False], 'CAMERA': ['camera', False, 'The camera is off: no program can use it.'], 'SSH': ['ssh', False, 'Remote access is off.']}
_svc = [0, '']


def svc(n):                      # is a part of the system switched on? (bongo switch)
    if time.monotonic() - _svc[0] > 5:
        _svc[:] = [time.monotonic(), sh('bongo', 'switch')[1]]
    return re.search(r'switch %s\s+on' % n, _svc[1]) is not None


r_switch('WIFI', 'Wi-Fi', lambda: dget('wifi') == '1', radio, 'e4ea', 'e4f2', '4F8CFF')
r_switch('BT', 'Bluetooth', lambda: dget('bt') == '1', radio, 'e0da', 'e0de', '2D7FF0')
r_switch('AIR', 'Airplane mode', lambda: dget('air') == '1', radio, 'e5d6', 'e5d6', O)
r_switch('MIC', 'Microphone', lambda: dget('micoff') != '1', mic, 'e326', 'e328', '19C3D4')
r_switch('DND', 'Do not disturb', lambda: dget('dnd') == '1', dnd, 'e0d4', 'e0ce', V)
r_switch('CAMERA', 'Camera', lambda: svc('camera'), switch, 'e10e', 'e10e', '19C3D4')
r_switch('SSH', 'Remote access', lambda: svc('ssh'), switch, 'e40c', 'e40c', '8E9BB8')


@rule('NOTIF OFF', 90)
def r_ntoff(ts, rest):
    return hit(dnd, [True], 'Do not disturb on', 'No banners', 'e0d4', V)


@rule('NOTIF ON', 90)
def r_nton(ts, rest):
    return hit(dnd, [False], 'Notifications on', '', 'e0ce', V)


@rule('WIFI NET | WIFI WHAT | WIFI MUCH | WIFI LIST', 84, 'NET WHAT')
def r_wifiinfo(ts, rest):
    return hit(wifi_info, [], 'Which Wi-Fi is this?', 'Name and signal', 'e4ea', '4F8CFF')


@rule('WIFI CONNECT | NET CONNECT', 88, 'NET WIFI WHAT COMPUTER')
def r_join(ts, rest):
    return hit(open_page, ['Wi-Fi'], 'Choose a Wi-Fi network', 'Settings > Wi-Fi', 'e4ea', '4F8CFF')


@rule('CONNECT BT | CONNECT HEADSET | BT HEADSET | BT PROBLEM', 88, 'BT HEADSET VOL COMPUTER WHY WHAT')
def r_pair(ts, rest):
    return hit(open_page, ['Bluetooth'], 'Connect headphones, a mouse or a phone', 'Settings > Bluetooth', 'e0da', '2D7FF0')


@rule('WIFI PINCODE', 90, 'WHAT NET')
def r_wifipw(ts, rest):
    return answer('Bongo does not know the Wi-Fi password any more', 'It keeps only the key made from it. The password is on the label of the router, or in a phone that uses the same Wi-Fi.', 'e4ea', '4F8CFF')


@rule('MAIL OPEN | MAIL CHECK | MAIL NEW | MAIL SEND | MAIL', 82, 'WHAT NEW')
def r_mail(ts, rest):
    return hit(open_web, [SITES['gmail']], 'Open your mail', 'Gmail, in Freedom', 'e288', P)


@rule('HUNG | PROGRAM HUNG', 88, 'PROGRAM COMPUTER WINDOW WHY', 'name')
def r_hung(ts, rest):
    q = words([t for t in rest if not set(t.c) & {'PROGRAM', 'COMPUTER', 'WINDOW', 'WHY'}]); s, a = pick(q, [x for x in apps() if x[4]]) if q else (0, None)
    if q and not a:
        return None
    r = [hit(open_app, ['monitor', 'Task Manager'], 'Open Task Manager', 'It can end a program that hangs: Ctrl+Shift+Esc', 'e7ea', R_, 78 if a else 90)]
    return [hit(close_program, [a[1]], 'Close %s' % a[1], 'It is asked first and ended if it does not answer', 'e4f8', R_)] + r if a else r


@rule('BATTERY', 86, 'WHAT MUCH TIME COMPUTER WHY HOW LATEST EMPTY MAX')
def r_bat(ts, rest):
    b = battery()
    if not b:
        return answer('This computer has no battery', '', 'e0c0', G)
    s = 'plugged in, charging' if b['state'] == 'Charging' else 'plugged in' if b['state'] in ('Full', 'Not charging') else 'on battery'
    if b['left']:
        s += ', %s %s' % (span(b['left'] // 60 * 60), 'until full' if b['state'] == 'Charging' else 'left')
    return answer('Battery: %d %%' % b['pct'], s + (' · holds %d %% of what it did when new' % b['health'] if 0 < b['health'] < 97 else ''), 'e2de' if b['state'] == 'Charging' else 'e0c2', G)


@rule('BATTERY DRAIN | BATTERY PROBLEM | BATTERY FAST | WHY BATTERY LATEST', 91, 'WHY WHAT COMPUTER LATEST EMPTY ON OFF FAST MAX')
def r_drain(ts, rest):
    return hit(why_battery, [], 'What uses the battery?', 'Looks at the processor, the screen and what it still holds', 'e7ea', G) if battery() else None


@rule('POWER SAVER | BATTERY SAVER | SAVER THEME | SAVER', 88, 'POWER BATTERY ON THEME')
def r_saver(ts, rest):
    return hit(power_mode, ['saver'], 'Battery saver', 'Slower, but the battery lasts longer', 'e0c2', G)


@rule('PERF | POWER FAST | FAST THEME', 88, 'POWER THEME ON MAX')
def r_perf(ts, rest):
    return hit(power_mode, ['fast'], 'Best performance', 'Faster, uses more battery', 'e3fe', O)


@rule('BALANCED THEME | BALANCED POWER | SAVER OFF', 88, 'POWER BATTERY THEME')
def r_bal(ts, rest):
    return hit(power_mode, ['balanced'], 'Balanced power mode', '', 'e628', '4F8CFF')


@rule('SHOT | MAKE SCREEN PICTURE | SCREEN PICTURE', 90, 'SCREEN MAKE')
def r_shot(ts, rest):
    return hit(screenshot, [], 'Take a screenshot', 'Win+Print', 'e10e', '19C3D4')


@rule('LOCK', 88, 'COMPUTER SCREEN')
def r_lock(ts, rest):
    return hit(lock_screen, [], 'Lock the screen', 'Win+L', 'e2fa', '4F8CFF')


@rule('SCREEN OFF | SLEEP', 90, 'COMPUTER SCREEN')
def r_scroff(ts, rest):
    return hit(screen_off, [], 'Screen off', 'A touch or a key brings it back', 'e32e', V)


def r_power(what, title, ic):
    def f(ts, rest):
        w = when(ts)
        if w and w[0] > time.time() + 5:
            return hit(power_later, [what, int(w[0])], '%s at %s' % (title, clock(w[0])), 'You can cancel it until then', ic, O, 92)
        return hit(power, [what], title, 'Programs are closed first', ic, R_, ask='%s now?' % title)
    return f


rule('RESTART', 88, 'COMPUTER TIME', 'when')(r_power('reboot', 'Restart the computer', 'e094'))
rule('SHUT | COMPUTER OFF | COMPUTER CLOSE', 88, 'COMPUTER TIME', 'when')(r_power('off', 'Switch the computer off', 'e3da'))


@rule('CANCEL SHUT | CANCEL RESTART | CANCEL TIMER | CANCEL REMIND | CANCEL', 90, 'ALL')
def r_cancel(ts, rest):
    l = remind_list()
    k = 'power' if any(set(t.c) & {'SHUT', 'RESTART'} for t in ts) else 'timer' if any('TIMER' in t.c for t in ts) else 'remind' if any('REMIND' in t.c for t in ts) else ''
    l = [x for x in l if not k or x[1] == k]
    return hit(cancel_all, [k], 'Cancel %s' % ('what is planned' if len(l) > 1 else 'the timer' if l[0][1] == 'timer' else 'the reminder' if l[0][1] == 'remind' else 'switching off'), ', '.join(clock(x[0]) for x in l[:3]), 'e4f8', O) if l else answer('Nothing is planned', 'No timer, no reminder, no switching off', 'e492', O) if k or len(ts) == 1 else None


@rule('SLOW | WHY SLOW', 88, 'COMPUTER WHY WHAT PROBLEM')
def r_slow(ts, rest):
    if any(set(t.c) & {'NET', 'WIFI'} for t in ts):
        return None
    return hit(why_slow, [], 'Why is the computer slow?', 'Looks at the processor, memory, disk and heat', 'e7ea', R_)


@rule('NET PROBLEM | WIFI PROBLEM | NET SLOW | WIFI SLOW | WHY NET', 90, 'NET WIFI WHY WHAT PROBLEM')
def r_net(ts, rest):
    return hit(why_net, [], 'Why is there no internet?', 'Checks Wi-Fi, router, provider and names, one after the other', 'e7ea', '4F8CFF')


@rule('VOL PROBLEM | HEAR PROBLEM', 91, 'WHY WHAT VOL COMPUTER')
def r_sound(ts, rest):
    return hit(why_sound, [], 'Why is there no sound?', 'Checks the switch, the volume and the speakers', 'e7ea', V)


@rule('MIC PROBLEM', 91, 'WHY WHAT VOL COMPUTER')
def r_micbad(ts, rest):
    return hit(open_page, ['Sound'], 'Test the microphone', 'Settings > Sound shows how loud it hears you', 'e326', '19C3D4')


@rule('NET', 80, 'CHECK')
def r_net1(ts, rest):
    return hit(why_net, [], 'Check the internet connection', 'Wi-Fi, router, provider and names', 'e288', '4F8CFF')


@rule('MEMORY USE | MEMORY MUCH | MEMORY FREE | WHAT MEMORY | MEMORY MAX', 90, 'WHAT MUCH USE PROGRAM FREE MAX COMPUTER ON UP')
def r_mem(ts, rest):
    m = meminfo(); tot, av = m.get('MemTotal', 0), m.get('MemAvailable', 0); r = hit(memory_use, [], 'What uses the memory?', '%s of %s in use' % (size(tot - av), size(tot)), 'e9c4', '4F8CFF')
    if any(t.w in HAVE for t in ts) and not any({'USE', 'FREE'} & set(t.c) for t in ts):      # "how much ram do I have"
        r.score = 78; return [answer('%s of memory' % size(tot), '%s of it are free now' % size(av), 'e9c4', '4F8CFF'), r]
    return r


@rule('MEMORY', 82)
def r_mem1(ts, rest):
    return r_mem(ts, rest)


HAVE = {bn(x) for x in 'have has kind model name type which ache আছে'.split()}


@rule('CPU | CPU USE | WHAT CPU', 86, 'WHAT MUCH USE PROGRAM COMPUTER UP')
def r_cpu(ts, rest):
    if any(t.w in HAVE for t in ts) and not any('USE' in t.c for t in ts):       # "what processor do I have"
        return answer(cpu_name(), '%d threads' % (os.cpu_count() or 1), 'e610', V)
    return hit(cpu_use, [], 'What keeps the processor busy?', '', 'e610', '4F8CFF')


@rule('DISK | DISK FREE | DISK MUCH | DISK MAX', 86, 'FREE MUCH WHAT USE COMPUTER MAX ON')
def r_disk(ts, rest):
    u = shutil.disk_usage(DATA if os.path.isdir(DATA) else '/')
    return hit(disk_space, [], '%s of %s are free' % (size(u.free), size(u.total)), 'Show the drives and what can go', 'e2a0', O)


@rule('BIG FILE', 92, 'FIND OPEN WHAT DISK ON')
def r_big(ts, rest):
    return hit(big_files, [], 'Show the biggest files', 'On D:', 'e230', O)


@rule('CLEAN | CLEAN DISK', 86, 'DISK COMPUTER FILE UP REMOVE ALL FREE')
def r_clean(ts, rest):
    return hit(clean_look, [], 'Free up space', 'Shows what can go, before anything is deleted', 'ec54', G)


@rule('EMPTY TRASH', 92)
def r_trash(ts, rest):
    n = len(os.listdir(TRASH)) if os.path.isdir(TRASH) else 0
    return hit(empty_trash, [], 'Empty the bin', '%d file%s, for good' % (n, 's' * (n != 1)) if n else 'It is empty', 'e4a6', R_, ask='Delete everything in the bin for good?')


@rule('TEMP | TEMP COMPUTER', 84, 'COMPUTER WHAT MUCH CPU WHY HOW')
def r_temp(ts, rest):
    s = sensors(); c = next((v for t, v in s if t == 'x86_pkg_temp'), max((v for _t, v in s), default=0))
    return answer('The processor is at %d °C' % c, 'Fine' if c < 75 else 'Warm: it works hard' if c < 90 else 'Too hot: give it air', 'e5c6', O) if c else None


@rule('FAN', 86, 'FAN LOUDER VOL COMPUTER WHY WHAT ON PROBLEM MUCH ALL TIME FAST')
def r_fan(ts, rest):
    s = sensors(); return hit(cpu_use, [], 'Why does the fan run?', 'What keeps the processor busy' + (', %d °C now' % max(v for _t, v in s) if s else ''), 'e610', O)


@rule('GPU', 84, 'WHAT COMPUTER HARDWARE')
def r_gpu(ts, rest):
    g = gpus(); return answer(', '.join(g), 'The graphics of this computer', 'e610', V) if g else None


@rule('VERSION | HARDWARE | COMPUTER WHAT', 80, 'COMPUTER WHAT KERNEL')
def r_info(ts, rest):
    if any('KERNEL' in t.c for t in ts):
        return hit(kernel_info, [], 'Kernel %s' % os.uname().release, 'Our own build of Linux: version and drivers', 'e610', V)
    return [hit(system_info, [], 'About this computer', 'Versions, processor, memory, disk', 'e2ce', '8E9BB8'), hit(devices, [], 'Devices of this computer', 'Graphics, USB', 'e956', '8E9BB8', 74)]


@rule('KERNEL | DRIVER | KERNEL DRIVER', 84, 'KERNEL WHAT LIST OPEN')
def r_kernel(ts, rest):
    return hit(kernel_info, [], 'Kernel %s' % os.uname().release, 'Version and loaded drivers', 'e610', V)


@rule('KERNEL MESSAGE | KERNEL PROBLEM', 91, 'WHAT OPEN LATEST')
def r_kmsg(ts, rest):
    return hit(kernel_messages, [], 'Warnings of the kernel', 'What it said since the start', 'e4e0', O)


@rule('UPTIME | COMPUTER ON MUCH', 88, 'COMPUTER WHAT MUCH TIME')
def r_up(ts, rest):
    return answer('Running for %s' % span(float(rd('/proc/uptime', '0').split()[0]) // 60 * 60), '', 'e19a', '19C3D4')


@rule('IP', 88, 'WHAT COMPUTER NET MUCH')
def r_ip(ts, rest):
    return hit(ip_info, [], 'IP address of this computer', '', 'e288', '4F8CFF')


@rule('UPDATE | UPDATE CHECK', 86, 'CHECK COMPUTER PROGRAM ALL FIND')
def r_upd(ts, rest):
    return hit(updates, [], 'Look for updates', 'Settings > Bongo Update', 'e094', G)


@rule('EJECT USB | EJECT | USB REMOVE', 88, 'USB DISK')
def r_eject(ts, rest):
    return hit(eject, [], 'Take out the USB drive', 'Writes everything first, then you can pull it out', 'e956', '19C3D4') if any(m.startswith('/run/media') for m, _t, _f in drives()) else None


@rule('LATEST DOWNLOAD', 92, 'FILE OPEN FIND WHAT WHERE')
def r_latest(ts, rest):
    return hit(latest_download, [], 'Your latest downloads', 'D:\\Downloads', 'e20c', '4F8CFF')


@rule('TEXT BIGGER | ALL BIGGER | TEXT UP', 90, 'SCREEN')
def r_bigger(ts, rest):
    return hit(scale, [1], 'Bigger text and buttons', '', 'e6ee', '19C3D4')


@rule('TEXT SMALLER | ALL SMALLER | TEXT DOWN', 90, 'SCREEN')
def r_smaller(ts, rest):
    return hit(scale, [-1], 'Smaller text and buttons', '', 'e6ee', '19C3D4')


@rule('KEYBOARD BANGLA | BANGLA TEXT', 90, 'TEXT KEYBOARD ON')
def r_kbn(ts, rest):
    return hit(key_language, [True], 'Type Bangla', 'Win+Space', 'e2d8', '19C3D4')


@rule('KEYBOARD ENGLISH | ENGLISH TEXT', 90, 'TEXT KEYBOARD ON')
def r_ken(ts, rest):
    return hit(key_language, [False], 'Type English', 'Win+Space', 'e2d8', '19C3D4')


@rule('ACCENT', 84, 'THEME', 'name')
def r_accent(ts, rest):
    q = norm(words([t for t in rest if not set(t.c) & {'ACCENT', 'THEME'}])); i = next((i for i, a in enumerate(ACCENTS) if q and a.startswith(q)), None)
    return hit(accent, [i], 'Accent colour: %s' % ACCENTS[i], '', 'e6c8', 'FF5FA2') if i is not None else None


@rule('AIMODEL', 88, 'DOWNLOAD INSTALL NEW BIG SMALL FAST SLOW ALL WHAT HOW')
def r_aimodel(ts, rest):
    return hit(open_page, ['AI models'], 'Choose the AI model', 'Bongo AI > Models: download one, test its speed', 'e6a2', '4F8CFF')


@rule('WALL', 82, 'NEW', 'name')
def r_wall(ts, rest):
    q = norm(words([t for t in rest if 'NEW' not in t.c])); i = next((i for i, a in enumerate(WALLS) if q and a.lower().startswith(q)), None)
    if i is not None:
        return hit(wallpaper, [i], 'Background: %s' % WALLS[i], '', 'e2ca', O)
    return hit(open_page, ['Background'], 'Change the background', 'Settings > Background', 'e2ca', O) if not q else None


for _w, _k, _v, _t, _s, _i in SWITCHES:
    rule(_w, 91)(lambda ts, rest, k=_k, v=_v, t=_t, s=_s, i=_i: hit(setting, [k, v, s], t, '', i, '19C3D4'))


@rule('UNDO', 90)
def r_undo(ts, rest):
    try:
        d = json.loads(rd(UNDO))
    except ValueError:
        return answer('There is nothing to undo', '', 'e08a', '8E9BB8')
    return hit(undo, [], 'Undo', d['text'], 'e08a', '4F8CFF')


@rule('TIMER | TIMER NEW', 86, '', 'name')
def r_timer(ts, rest):
    w = when(ts)
    if not w or not w[1]:
        return hit(planned, [], 'Timers and reminders', 'Say "timer 10 minutes"', 'e492', O) if len(ts) < 3 else None
    t = words([x for x in w[2] if 'TIMER' not in x.c and not x.fill and x.w not in UNIT_T and 'NEW' not in x.c and 'ON' not in x.c])
    return hit(remind, [int(w[0]), t, 'timer'], 'Timer: %s%s' % (span(w[1]), ' - ' + t if t else ''), 'Rings at %s' % clock(w[0]), 'e492', O, 93)


PLEASE = {bn(x) for x in 'please plz ok okay প্লিজ'.split()}
SAYW = {bn(x) for x in 'je যে about that bolo bolio bolba bole বলো বলবে কথা kotha dio diyo দিও দিয়ো'.split()}


@rule('REMIND', 86, '', 'name')
def r_remind(ts, rest):
    w = when(ts)
    if not w:
        return hit(planned, [], 'Reminders', 'Say "remind me at 7 pm to call Rafi"', 'e006', O) if len(ts) < 4 else None
    l = [x for x in w[2] if 'REMIND' not in x.c]
    while l and (l[0].fill or l[0].w in SAYW):
        l.pop(0)
    first = next(i for i, x in enumerate(ts) if 'REMIND' in x.c); after = l and ts.index(l[0]) > first       # "mone koriye dio je chula bondho korte hobe"
    while l and (l[-1].w in PLEASE if after else l[-1].fill or l[-1].w in SAYW):
        l.pop()
    t = words(l); return hit(remind, [int(w[0]), t or 'Reminder', 'remind'], 'Remind me: %s' % t if t else 'Alarm', 'At %s' % clock(w[0]), 'e006', O, 93)


@rule('NOTE', 84, 'NEW', 'name')
def r_note(ts, rest):
    t = words([x for x in rest if not ('NEW' in x.c and x is rest[0])]); return hit(note, [t], 'Write down: %s' % t, 'In Documents\\Notes.txt', 'e34c', B) if len(t) > 2 and not COMPOSE.match(re.sub(r'^(?:write|make|create|draft|compose|give|likho)\s+', '', t)) else None


@rule('FOLDER NEW | FOLDER MAKE', 90, 'NEW MAKE', 'name')
def r_mkdir(ts, rest):
    t = words([x for x in rest if not set(x.c) & {'NEW', 'MAKE'} and x.w not in NAMED])
    if not t:
        return None
    m = re.match(r'(.+?) (?:in|inside|under) (?:the |my )?(.+?)(?: folder)?$', t, re.I); d = place(m[2]) if m else None; t2 = m[1] if m else ''
    if not m:
        k = re.match(bn(r'(?P<b>\S+?) ?(?:e|te|er moddhe|এ|তে|ে|ের মধ্যে) (?P<a>.+)$'), bn(t)); d = place(k['b']) if k else None; t2 = k['a'] if k else ''
    if d:                        # "make a folder called Trip in Documents/Holidays"
        return hit(new_folder, [t2, d], 'New folder "%s"' % t2, 'In ' + short(d), 'e258', B)
    return hit(new_folder, [t], 'New folder "%s"' % t, 'In Documents', 'e258', B) if not m else None      # (a place that is not there: no folder with a strange name)


@rule('TIME', 80, 'WHAT MUCH', 'name')
def r_time(ts, rest):
    q = norm(words([t for t in rest if not set(t.c) & {'WHAT', 'MUCH'} and not t.fill])).strip()
    if not q:
        return answer(time.strftime('%H:%M'), time.strftime('%A, %d %B %Y'), 'e19a', '19C3D4')
    z = CITY.get(q)
    if not z:
        return None
    try:
        import zoneinfo
        t = datetime.datetime.now(zoneinfo.ZoneInfo(z))
    except Exception:
        return None
    return answer('%s in %s' % (t.strftime('%H:%M'), q.title() if len(q) > 3 else q.upper()), t.strftime('%A, %d %B'), 'e19a', '19C3D4', 92)


@rule('DATE TOMO | DATE YDAY', 88, 'WHAT MUCH DATE')
def r_date2(ts, rest):
    t = time.localtime(time.time() + (86400 if any('TOMO' in t.c for t in ts) else -86400))
    return answer(time.strftime('%A, %d %B %Y', t), '', 'e108', '4F8CFF')


@rule('DATE', 80, 'WHAT MUCH')
def r_date(ts, rest):
    return answer(time.strftime('%A, %d %B %Y'), 'Week %d' % datetime.date.today().isocalendar()[1], 'e108', '4F8CFF')


def of_place(q):                 # "Dhakar" (of Dhaka) -> "Dhaka"; Rangpur and Cox's Bazar keep their r
    q = bn(q); m = re.fullmatch(r'(.{3,}?)(?:ের|(?<=[া-ৌ])র)', q)
    if m and not re.search(r'(?:বাজার|পুর|নগর|গড়)$', q):
        return m[1]
    return q


@rule('WEATHER | RAIN', 88, '', 'name')
def r_weather(ts, rest):
    l = [t for t in rest if not t.fill and t.w not in SOFT and not set(t.c) & {'WHAT', 'DATE', 'MUCH', 'RAIN', 'WEATHER', 'HOW', 'TOMO'} and t.w not in TOMO and t.w not in ('kemon', 'কেমন', 'hobe', 'hbe', 'week', 'next')]
    if len(l) > 3 or any(t.c for t in l) or l and not any('WEATHER' in t.c for t in ts) and not re.search(r'\bin\b', norm(words(ts))):
        return None
    q = of_place(words(l))
    return hit(weather, [q], 'Weather in %s' % (q[:1].upper() + q[1:] if q else my_place() or '...'), 'Now and the next days', 'e540', '4FB3FF')


@rule('TRANSLATE', 86, 'BANGLA ENGLISH', 'name')
def r_translate(ts, rest):
    to = 'en' if any('ENGLISH' in t.c for t in ts) else 'bn'
    t = words([x for x in rest if not set(x.c) & {'BANGLA', 'ENGLISH'}]); u = 'https://translate.google.com/?sl=auto&tl=%s&op=translate' % to
    return hit(open_web, [u + ('&text=' + quote(t) if t else '')], 'Translate%s to %s' % (' "%s"' % t if t else '', 'English' if to == 'en' else 'Bangla'), 'Google Translate, in Freedom', 'e4a2', '4F8CFF')


@rule('OPEN', 84, '', 'name')
def r_open(ts, rest):
    q = re.sub(r'\s+(?:in|on|with|using)\s+(?:(?:a|the|my)\s+)?(?:new\s+)?(?:tab|window|browser|freedom)$', '', words(rest), flags=re.I)
    if not q:
        return None
    n = norm(q).strip(); nf = re.sub(bn(r'\s*folder$|\s*ফোল্ডার$'), '', n); d = next((DIRS[x] for x in (n, n.rstrip('s') + 's', nf, nf + 's') if x in DIRS), None)
    kind = [set(t.c) & set(HOLDS) for t in rest if not t.fill and t.w not in ('folder', 'ফোল্ডার')]
    if not d and len(kind) == 1 and kind[0]:
        d = HOLDS[min(kind[0])]
    if d:
        return hit(open_folder, [d], 'Open %s' % d, short(DATA + '/' + d), 'e256', B)
    if URL.match(q):
        return hit(open_web, [q], 'Open %s' % q, 'In Freedom', 'e288', P)
    out = []; s, a = pick(q, apps())
    if a:
        out.append(hit(open_app, [a[0], a[1]], 'Open %s' % a[1], a[2] if a[2] != 'app' else 'App', 'e5da', '4F8CFF', 84 + (s - 80) / 4))
    s2, p = pick(re.sub(r'\s*(settings?|সেটিংস?)$', '', n) or n, pages())
    if p and s2 > s:
        out.insert(0, hit(open_page, [p[1]], 'Open %s' % p[1], 'Settings', 'e5da', '8E9BB8', 84 + (s2 - 80) / 4))
    if n in SITES and s < 90:
        out.append(hit(open_web, [SITES[n]], 'Open %s' % q, 'The website, in Freedom', 'e288', P, 86))
    if not out and s2 == s == 0 and not url_like(n) and len(rest) < 3 and not any(t.num is not None or t.c for t in rest if n not in OFFICE) and not n.startswith('source') and not file_hits(n, 1, False):
        o = OFFICE.get(n); out.append(hit(install, [o or q], 'Get %s' % (o or q[:1].upper() + q[1:]), 'It opens Word, Excel and PowerPoint files, free' if o else 'It is not installed yet: looks for a free program with this name', 'e20c', '34C3FF', 66))
    return out or None


@rule('ON', 80, '', 'name')
def r_start(ts, rest):           # "vlc chalu koro"
    q = words(rest); s, a = pick(q, apps(), 80) if q else (0, None)
    return hit(open_app, [a[0], a[1]], 'Open %s' % a[1], a[2] if a[2] != 'app' else 'App', 'e5da', '4F8CFF') if a else None


HOLDS = {'PICTURE': 'Pictures', 'DOWNLOAD': 'Downloads', 'VIDEO': 'Videos', 'MUSIC': 'Music'}
OFFICE = {k: 'LibreOffice' for k in 'word excel powerpoint office msword microsoft-word ms-word'.split()}
OFFICE.update({a + b: 'LibreOffice' for a in ('microsoft ', 'ms ') for b in ('word', 'excel', 'powerpoint', 'office')})


def url_like(n):
    return n in SITES or bool(URL.match(n))


@rule('CLOSE | KILL', 86, '', 'name')
def r_close(ts, rest):
    q = words([t for t in rest if 'PROGRAM' not in t.c or len(rest) == 1])
    if not q:
        return None
    if any('ALL' in t.c for t in rest) or norm(q) in ('all', 'everything', 'sob', 'shob', 'সব'):
        return hit(close_all, [], 'Close all programs', 'They are asked first', 'e4f8', R_, 90)
    s, a = pick(q, [x for x in apps() if x[4]])
    return hit(close_program, [a[1]], 'Close %s' % a[1], '', 'e4f8', R_, 86 + (s - 80) / 4) if a else None


@rule('REMOVE', 86, 'PROGRAM', 'name')
def r_remove(ts, rest):
    q = words([t for t in rest if 'PROGRAM' not in t.c]); s, a = pick(q, [x for x in apps() if x[2] not in ('app', 'page')]) if q else (0, None)
    return hit(uninstall, [a[0], a[1]], 'Uninstall %s' % a[1], a[2], 'e4a6', R_, ask='Uninstall %s? Your own files stay.' % a[1]) if a else None


@rule('INSTALL', 86, 'PROGRAM NEW', 'name')
def r_install(ts, rest):
    q = words([t for t in rest if 'PROGRAM' not in t.c]); return hit(install, [q], 'Install %s' % q, 'Looks for a free program with this name', 'e20c', '34C3FF') if len(q) > 1 else hit(open_app, ['inst', 'App Installer'], 'Install a program', 'App Installer', 'e390', '34C3FF')


@rule('PROGRAM ON | WHAT ON | WHAT OPEN | PROGRAM LIST | WINDOW LIST', 82, 'WHAT LIST PROGRAM')
def r_runs(ts, rest):
    return hit(what_runs, [], 'Which programs are open?', '', 'e464', '4F8CFF')


NAMED = {bn(x) for x in 'named called name naam namer namei নামে নামের নামক'.split()}


@rule('FIND FILE | WHERE FILE | WHERE | FIND', 82, 'FILE', 'name')
def r_find(ts, rest):
    if any('WHERE' in t.c for t in ts) and {'i', 'we', 'korbo', 'kori', 'করব', 'করবো', 'করি'} & {t.w for t in ts}:      # "where can I change the mouse speed": a place in Settings, not a file
        q = words([t for t in rest if not t.fill and t.w not in ('set', 'edit', 'adjust', 'korbo', 'kori', 'করব', 'করবো', 'করি')]); p = pick(q, pages(), 58)[1] if q else None
        if p:
            return hit(open_page, [p[1]], 'Show me: Settings > %s' % p[1], '', 'e316', '8E9BB8', 88)
    q = words([t for t in rest if t.w not in NAMED and (not set(t.c) & {'FILE', 'FOLDER'} or len(rest) == 1)])
    if not q or len(q) < 2:
        return None
    s, p = pick(q, pages(), 66)
    if any('WHERE' in t.c for t in ts) and p:
        return hit(open_page, [p[1]], 'Show me: Settings > %s' % p[1], '', 'e316', '8E9BB8', 88)
    if any('WHERE' in t.c for t in ts) and not any('FILE' in t.c for t in ts) and not file_hits(q, 1, False):
        return None                                      # "where is Sylhet" is for the web
    if _index[0] and not any(set(t.c) & {'FILE', 'FOLDER'} for t in ts) and not file_hits(q, 1, False):
        return hit(open_web, [FINDERS['google'][1] + quote(q)], 'Search the web for "%s"' % q, 'No file on D: has this name', 'e288', P, 84)
    return hit(find_files, [q], 'Find files with "%s"' % q, 'On D:', 'e30c', '4F8CFF')


@rule('HOW', 80, '', 'name')
def r_how(ts, rest):
    q = words([t for t in rest if not t.fill and 'ON' not in t.c and 'OFF' not in t.c]); s, p = pick(q, pages(), 58) if q else (0, None)
    return hit(open_page, [p[1]], 'Show me: Settings > %s' % p[1], '', 'e316', '8E9BB8', 82) if p else None


@rule('SHOWDESK', 90)
def r_desk(ts, rest):
    return hit(show_desktop, [], 'Show the desktop', 'Win+D', 'e560', '4F8CFF')


@rule('SPEED NET | SPEED WIFI', 91, 'NET WIFI CHECK WHAT MUCH')
def r_speed(ts, rest):
    return hit(net_speed, [], 'How fast is the internet?', 'Loads for five seconds and measures', 'e628', '4F8CFF')


@rule('TESTSOUND', 90)
def r_testsound(ts, rest):
    return hit(test_sound, [], 'Play a test sound', 'Three soft notes, twice', 'e44a', V)


def r_media(what, title, ic):
    def f(ts, rest):
        l = players(); on = [x for x in l if x['on'] != (what == 'play')] or (l if what in ('next', 'prev') else [])
        if not on:
            return answer('Nothing is playing', 'In the browser or in another program', ic, 'FF5FA2', 80) if what != 'play' else None
        return hit(media, [what], title, '%s%s · %s' % (on[0]['title'], ' - ' + on[0]['by'] if on[0]['by'] else '', on[0]['who']), ic, 'FF5FA2')
    return f


rule('PAUSE | PAUSE MUSIC | PAUSE VIDEO | OFF MUSIC | OFF VIDEO', 92, 'MUSIC VIDEO OFF CLOSE')(r_media('pause', 'Pause', 'e39e'))
rule('RESUME | RESUME MUSIC | RESUME VIDEO', 90, 'MUSIC VIDEO PLAY ON')(r_media('play', 'Go on playing', 'e3d0'))
rule('NEXT MUSIC | NEXT VIDEO | NEXT', 92, 'MUSIC VIDEO PLAY OPEN')(r_media('next', 'Next one', 'e5a4'))
rule('PREV MUSIC | PREV VIDEO', 92, 'MUSIC VIDEO PLAY OPEN')(r_media('prev', 'The one before', 'e5a2'))


@rule('WHAT PLAYING | WHAT MUSIC', 88, 'WHAT MUSIC VIDEO PLAYING NAMEOF')
def r_playing(ts, rest):
    l = [x for x in players() if x['on']]
    return answer(l[0]['title'], (l[0]['by'] + ' · ' if l[0]['by'] else '') + l[0]['who'], 'e33c', 'FF5FA2') if l else answer('Nothing is playing', '', 'e33c', 'FF5FA2')


@rule('PLAY | MUSIC ON', 84, 'MUSIC VIDEO', 'name')
def r_play(ts, rest):
    q = words([t for t in rest if not (len(rest) > 1 and set(t.c) & {'MUSIC', 'VIDEO'})])
    if not q or norm(q) in ('music', 'song', 'gan', 'গান', 'songs', 'gaan', 'video', 'ভিডিও'):
        r = r_media('play', 'Go on playing', 'e3d0')(ts, rest); o = hit(open_folder, ['Music'], 'Open your music', 'D:\\Music', 'e33c', 'FF5FA2')
        if r:
            r.score = 90
        return [r, o] if r else o
    if re.match(r'(the )?(first|second|third|next|last|this|that|it|video|one)\b', norm(q)):
        return None                                      # "play the first video": of what? The AI model knows
    l = [h for h in file_hits(q, 8, False) if h.args[0].lower().endswith(MEDIA)][:2]
    for h in l:
        h.title, h.score = 'Play %s' % h.title, 90
    return l + [hit(open_web, [FINDERS['youtube'][1] + quote(q)], 'Play "%s" on YouTube' % q, 'In Freedom', 'e4fc', 'FF5C6C')]


@rule('MAKE PICTURE', 90, 'NEW', 'name')
def r_picture(ts, rest):
    t = words([x for x in rest if 'NEW' not in x.c]); return hit(ask_ai, [words(ts)], 'Make a picture: %s' % t, 'Bongo AI draws it on this computer', 'e2ca', P) if len(t) > 2 else None


@rule('MAKE VIDEO', 90, 'NEW', 'name')
def r_video(ts, rest):
    t = words([x for x in rest if 'NEW' not in x.c]); return hit(ask_ai, [words(ts)], 'Make a video: %s' % t, 'Bongo AI makes it on this computer', 'e792', P) if len(t) > 2 else None


@rule('HELP', 88)
def r_help(ts, rest):
    return hit(can_do, [], 'What can I say here?', 'Examples for every part of the computer', 'e3e8', '4F8CFF')


EXAMPLES = [('Sound and screen', 'volume 40', 'mute · brighter · night light · dark mode · bigger text · green accent', 'e44a', '7B6DFF'),
            ('Internet', 'why is there no internet', 'wifi off · ip address · internet speed · weather Dhaka · youtube lofi music', 'e4ea', '4F8CFF'),
            ('Programs', 'install vlc', 'open files · close freedom · uninstall vlc · what is open · close everything', 'e464', '2FD18F'),
            ('Files', 'biggest files', 'find invoice · latest download · free up space · new folder Trip', 'e24a', 'FFB020'),
            ('This computer', 'why is it slow', 'what uses memory · temperature · battery · kernel messages · updates', 'e610', 'FF9F43'),
            ('Time', 'remind me in 10 minutes to drink water', 'timer 5 minutes · time in London · days until 1 january', 'e19a', '9B6BFF'),
            ('Sums', '25% of 640', '5 km in miles · 100 usd to bdt · 98 f in c', 'e538', 'FF9F43'),
            ('Power', 'restart in 30 minutes', 'lock · screen off · battery saver · shut down at 11 pm', 'e3da', 'FF5C6C'),
            ('Bongo AI', 'write a letter to my bank', 'explain, translate, summarise, make a picture: the AI on this computer answers', 'e6a2', '9B6BFF')]


@act('r')
def can_do():
    r = Done('Say it in English, বাংলা or Banglish. For example:', rows=[answer(b, a + ':  ' + c, i, k) for a, b, c, i, k in EXAMPLES])
    for x in r.rows:
        x.risk = 'e'                 # an example: a click puts it into the text box
    return r


# ------------------------------------------------------------------ "how do I ...", "where is ...": the place is opened and a ring shows it; or the keys are told
GUIDE = [                        # words, the answer, more about it, icon
    ('SHOT', 'Press Print Screen', 'The picture goes to Pictures > Screenshots. Saying "screenshot" here does the same.', 'e10e'),
    ('SPLITW | WINDOW LEFT | WINDOW HALF', 'Win + Left or Win + Right', 'The window takes that half of the screen. Win + Up: whole screen. Win + Down: small again.', 'e6d6'),
    ('SWITCHW', 'Alt + Tab', 'Win + Tab shows all open windows side by side.', 'e5da'),
    ('CLOSE PROGRAM | CLOSE WINDOW | CLOSE', 'Alt + F4, or the X at the top right', 'A program that hangs: Ctrl + Shift + Esc opens Task Manager, where it can be ended.', 'e4f6'),
    ('CLIP', 'Ctrl + C copies, Ctrl + V pastes', 'Win + V shows what was copied before. In the Terminal: Ctrl + Shift + C and V.', 'e196'),
    ('INSTALL | PROGRAM INSTALL', 'Download the program\'s file and open it', 'App Installer takes files for Windows (.exe, .msi) and for Linux (.deb, .AppImage). Or say: install vlc', 'e20c'),
    ('PINW', 'Hold or right-click a program in Start', 'The menu has "Pin to taskbar" and "Pin to Start".', 'e3e2'),
    ('SHUT | RESTART | COMPUTER OFF | SLEEP COMPUTER', 'Start, then the power button at the bottom right', 'Or just say: shut down, restart, lock, screen off.', 'e3da'),
    ('PINCODE', 'Settings > Lock screen > Set up a PIN', 'The computer then asks for it when it is unlocked.', 'e308'),
]
SHOW = {                         # action -> page of Settings, title of the row on it
    'volume': ('Sound', 'Volume'), 'mute': ('Sound', 'Mute'), 'mic': ('Sound', 'Switch the microphone off'), 'brightness': ('Display', 'Brightness'), 'night_light': ('Display', 'Night light'),
    'screen_off': ('Power & battery', 'Turn the screen off after'), 'dark': ('Colours', 'Choose your mode'), 'accent': ('Colours', 'Accent'), 'wallpaper': ('Background', 'Personalise your background'),
    'dnd': ('Notifications', 'Do not disturb'), 'scale': ('Accessibility', 'Text size'), 'wifi_join': ('Wi-Fi', 'Wi-Fi'), 'updates': ('Bongo Update', ''), 'disk_space': ('Storage', ''), 'clean_look': ('Storage', ''),
    'lock_screen': ('Lock screen', 'Lock now'), 'key_language': ('', 'Typing language'), 'uninstall': lambda a: ('Installed apps', a[1]), 'open_page': lambda a: (a[0], ''),
    'radio': lambda a: {'wifi': ('Wi-Fi', 'Wi-Fi'), 'bt': ('Bluetooth', 'Bluetooth')}.get(a[0], ('', 'Quick settings')), 'setting': lambda a: ('Touchpad', 'Touchpad') if a[0] == 'padon' else ('Taskbar', 'Automatically hide the taskbar') if a[0] == 'tbauto' else ('Taskbar', 'Alignment')}


@act('r')
def show_how(page, ctl, text='Here it is'):
    if page:
        desk('page %s' % page); time.sleep(0.35)
    if ctl:
        try:
            desk('ring %s\t%s' % (ctl, text))
        except Bad:
            pass
    return Done('Here it is.', close=True)


PLACEW = {bn(x) for x in 'page place option options button section part spot settings setting menu jayga jaygay পেজ জায়গায় সেটিংস'.split()}


def how_rows(ts):
    if not any({'HOW', 'WHERE'} & set(t.c) for t in ts) or any('MUCH' in t.c for t in ts):
        return []
    go = any('OPEN' in t.c for t in ts) and any('WHERE' in t.c for t in ts)      # "go to the page where I can change the wallpaper"
    rest, out = [t for t in ts if not {'HOW', 'WHERE'} & set(t.c) and t.w not in PLACEW and not (go and 'OPEN' in t.c)], []
    while rest and rest[0].w in ('is', 'are'):
        rest.pop(0)
    if not rest:
        return []
    for need, title, sub, icon in GUIDE:
        m = [x for x in (match(rest, a.split(), {'COMPUTER', 'SCREEN', 'USE', 'TWO', 'NEW'}, None) for a in need.split('|')) if x and x[0] < 25]
        if m:
            out.append(answer(title, sub, icon, '4F8CFF', 96 - min(x[0] for x in m))); break
    for h in rules(rest)[:1]:
        if h.fn is None:                                 # "how hot is my laptop"
            h.score = min(h.score, 92); return [h]
        s = SHOW.get(h.fn); s = s(h.args) if callable(s) else s
        if s:
            where = 'Settings > ' + s[0] + (' > ' + s[1] if s[1] and s[1] != s[0] else '') if s[0] else 'the taskbar'
            out.append(hit(show_how, [s[0], s[1]], 'Show me: ' + where, 'Opens the page and points at the place' if s[0] else 'Points at the place', 'e7c8', '4F8CFF', 94))
        if s and h.fn != 'open_page' or out:
            h.title, h.score = 'Do it for me: ' + h.title[:1].lower() + h.title[1:], 84; out.append(h)
    return out


SPLIT = re.compile(bn(r'\s+(?:and then|and|then|ebong|tarpor|এবং|তারপর|আর)\s+|\s*;\s*'))


TALK = [(bn(a).split('|'), b, c) for a, b, c in (
    ('hello|hi|hey|hallo|helo|good morning|good evening|good afternoon|hello bongo|hi bongo|hey bongo|হ্যালো|হাই|হেলো|শুভ সকাল', 'Hello! What shall I do?', 'For example: "volume 40", "why is it slow", "play lofi on youtube"'),
    ('salam|assalamu alaikum|assalamualaikum|as salamu alaikum|asalamu alaikum|আসসালামু আলাইকুম|সালাম', 'Wa alaikum assalam! What shall I do?', 'For example: "volume 40", "why is it slow", "play lofi on youtube"'),
    ('nomoshkar|namaskar|adab|নমস্কার|আদাব', 'Nomoshkar! What shall I do?', 'For example: "volume 40", "why is it slow"'),
    ('thanks|thank you|thank you very much|thanks a lot|thx|dhonnobad|onek dhonnobad|ধন্যবাদ|অনেক ধন্যবাদ', 'You are welcome.', ''),
    ('who are you|what are you|tumi ke|tumi k|apni ke|তুমি কে|আপনি কে|whats your name|what is your name|tomar nam ki|তোমার নাম কি|তোমার নাম কী', 'I am Bongo, the assistant of this computer', 'I live on this computer, not on the internet: ask anything, or say what to do'),
    ('how are you|how are you doing|kemon acho|kemon aso|kemon achen|কেমন আছ|কেমন আছো|কেমন আছেন', None, ''))]


def talk(text):
    n = norm(text).strip(' ?!.।,')
    for l, a, s in TALK:
        if n in l:
            if a is None:
                m = meminfo(); t = sensors(); a = 'Fine, thank you%s' % (': %d °C, %s of memory free' % (max(v for _n, v in t), size(m.get('MemAvailable', 0))) if t and m else '')
            return answer(a, s, 'e436', V, 95)


def one(text):                   # the rows for one sentence, the best first
    ts = split(text); out = []
    if not ts:
        return []
    v = talk(text)
    if v:
        return [v]
    v = calc(text)
    if v is not None:
        out.append(answer('= ' + nice(v), text.strip().rstrip('='), 'e538', O, 99))
    k = convert(text)
    if isinstance(k, str):
        out.append(answer(k, '', 'e6b8', O, 98))
    elif k:
        out.append(hit(currency, k, '%s %s in %s' % (nice(k[0]), k[1], k[2]), 'With today\'s rate', 'e550', G, 97))
    d = days_until(text)
    if d:
        out.append(answer(d, '', 'e108', '4F8CFF', 97))
    if out:
        return out
    fo = by_address(text) or file_op(text)
    if fo:
        return fo
    w0 = ts[0].w; web = find_web(text)
    if web is False:
        return []
    if web:
        out.append(web)
    if len(ts) == 1 and w0 in DIRS:
        out.append(hit(open_folder, [DIRS[w0]], 'Open %s' % DIRS[w0], short(DATA + '/' + DIRS[w0]), 'e256', B, 80))
    n = norm(text).strip(' .!?।'); m = re.fullmatch(bn(r'(.+?)(?:\s+(?:e|te|এ|তে)|ে|তে|-এ)\s+(?:jao|jan|jaw|dhuko|যাও|যান|ঢুকো|ঢোকো)'), n)
    if m and m[1] in SITES:                                      # "facebook e jao"
        out.append(hit(open_web, [SITES[m[1]]], 'Open %s' % ts[0].raw, 'The website, in Freedom', 'e288', P, 90))
    if n in SITES and len(n) > 2 and pick(n, apps())[0] < 90:   # just "youtube"
        out.append(hit(open_web, [SITES[n]], 'Open %s' % text.strip(), 'The website, in Freedom', 'e288', P, 86))
    if len(ts) == 1 and URL.match(ts[0].raw):
        out.append(hit(open_web, [ts[0].raw], 'Open %s' % ts[0].raw, 'In Freedom', 'e288', P, 90))
    out += how_rows(ts)
    k = {x.args[0] for x in out if x.fn == 'show_how'}
    return ranked(out + [x for x in rules(ts) if not (x.fn == 'open_page' and x.args[0] in k)])


def rules(ts):                   # the rows of all rules that fit these words
    out = []
    w = when(ts); tw = {i for i, t in enumerate(ts) if t not in w[2]} if w else ()
    for need, base, opts, slot, f in RULES:
        m = match(ts, need, opts, slot, tw)
        if not m or base - m[0] + 4 * len(need) < 55:
            continue
        try:
            h = f(ts, m[1])
        except Bad:
            continue
        for x in (h if isinstance(h, list) else [h] if h else []):
            x.score = (x.score or base) - m[0] + 4 * len(need) - (10 if x.risk == 'd' and m[2] else 0); out.append(x)
    return ranked(out)


def ranked(out):
    seen, best = set(), []
    for x in sorted(out, key=lambda x: -x.score):
        k = (x.fn, str(x.args), x.title if x.fn is None else '')
        if k not in seen and x.score >= 55:
            seen.add(k); best.append(x)
    return best


@act('c')
def several(steps):              # "dark mode and volume 30"
    said = []
    for fn, args in steps:
        r = run(fn, args); said.append(r.text.split('\n')[0])
    return ' '.join(said)


ASKW = set(bn('write make explain summarise summarize translate draft compose plan help describe compare suggest create generate tell teach solve correct rewrite who what why how when where which is are can could should '
              'likho likhe লিখো লিখে লেখো banao বানাও bojhao bujhiye বোঝাও বুঝিয়ে onubad অনুবাদ bolo বলো keno কেন kivabe kibhabe কিভাবে কীভাবে ki কি কী ke কে').split())


AIW = set(bn('joke story poem essay recipe idea ideas advice letter likho likhe lekho likhte bojhao bujhiye onubad golpo kobita koutuk chithi rochona jokes stories poems লিখো লিখে লেখো বোঝাও বুঝিয়ে অনুবাদ গল্প কবিতা কৌতুক চিঠি রচনা').split())


def ai_row(text, r):                 # "Ask Bongo AI": first when it is plainly a question or a writing job that nothing else understood, else the last row
    w = re.sub(r'(?i)^(?:(?:and|then|also|so|ok|okay|please|now|but|well|hey|hi|ar|tahole|accha)\s+)+', '', text.lower()).split()
    if len(w) < 2:
        return None
    return hit(ask_ai, [text], 'Ask Bongo AI', '“%s”' % text, 'e6a2', P, 90 if (w[0].strip('?,.!') in ASKW or text.rstrip().endswith('?') or any(norm(x).strip('?,.!।') in AIW for x in w)) and len(w) > 2 and (not r or r[0].score < 70) else 40)


DEFINE = re.compile(bn(r'(?:what(?:s| is| are| was| does)|explain|define|describe|tell me about) (?:an?|the (?:meaning|definition|difference|purpose|history|best|point)|meant by) |.* (?:mane ki|mane koi|meaning|মানে কি|মানে কী|কাকে বলে|bolte ki bojhay)$'))


def hits(text, k=4):
    text = re.sub(r'\s+', ' ', text.strip())
    if len(text) < 2:
        return []
    if DEFINE.match(norm(text).strip(' ?!.।')) and calc(text) is None:      # "what is a processor": knowledge, not this computer
        return [hit(ask_ai, [text], 'Ask Bongo AI', '“%s”' % text, 'e6a2', P, 90)]
    if find_web(text) is False:                          # several steps on a website: the AI model's job
        return [hit(ask_ai, [text], 'Ask Bongo AI', '“%s”' % text, 'e6a2', P, 90)]
    r = one(text); p = [x for x in SPLIT.split(text) if x and x.strip()]
    if len(p) > 1 and (not r or r[0].score < 92):
        b = [one(x) for x in p]
        if all(x and x[0].fn and x[0].score >= 78 and x[0].risk in 'rc' for x in b):
            r.insert(0, hit(several, [[[x[0].fn, list(x[0].args)] for x in b]], ', '.join(x[0].title for x in b), '%d things, one after the other' % len(b), 'e2f2', G, 95))
    if r:
        r = [x for x in r if x.score >= r[0].score - 14]
    if len(text) > 2 and (not r or r[0].score < 86):              # files with these words in their names (when the index is ready)
        for h in file_hits(text, 3, False):
            h.score = 60; r.append(h)
    a = ai_row(text, r)
    if a and a.score > 80:
        return [a] + r[:k - 1]
    return r[:k] + ([a] if a else [])


# ------------------------------------------------------------------ Start talks to this:   q SEQ TEXT -> hit rows, end;   do SEQ NUMBER | say SEQ TEXT -> rows, done / fail
def serve():
    global PATIENT
    table, n, PATIENT = {}, 0, False
    enc = lambda s: str(s).replace('\t', ' ').replace('\r', '').replace('\n', '\x1f')

    def put(*f):
        sys.stdout.write('\t'.join(enc(x) for x in f) + '\n')

    def row(seq, h):
        nonlocal n
        n += 1
        if h.fn:
            table[n] = h
            if n > 400:
                table.pop(n - 400, None)
        put('hit', seq, round(h.score), h.icon, h.col, h.risk, n if h.fn else 0, h.title, h.sub, h.ask)
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    put('ready', 0); sys.stdout.flush()
    import threading
    threading.Thread(target=index, daemon=True).start()
    buf = b''
    while True:
        d = os.read(0, 65536)
        if not d:
            return
        buf += d
        while b'\n' in buf:
            l, buf = buf.split(b'\n', 1); f = l.decode('utf-8', 'replace').split('\t', 2)
            if len(f) < 3:
                continue
            if f[0] == 'q':
                if buf.count(b'\n') and buf.startswith(b'q'):     # a newer text is waiting already
                    continue
                try:
                    for h in hits(f[2]):
                        row(f[1], h)
                except Exception as e:
                    sys.stderr.write('bongo-do: %r\n' % e)
                put('end', f[1])
            elif f[0] in ('do', 'say'):                       # say: the best row for this text, at once (never one that asks first)
                h = table.get(int(f[2]) if f[2].isdigit() else -1) if f[0] == 'do' else next((x for x in hits(f[2]) if x.fn and x.risk in 'rc'), None)
                try:
                    if not h:
                        raise Bad('That is not possible any more.')
                    r = run(h.fn, h.args, True)
                    for x in r.rows:
                        row(f[1], x)
                    put('done', f[1], r.text, 'u' if r.undo else '', 'x' if r.close else '')
                except Bad as e:
                    put('fail', f[1], e)
                except Exception as e:
                    sys.stderr.write('bongo-do: %r\n' % e); put('fail', f[1], 'It did not work (%s).' % type(e).__name__)
            sys.stdout.flush()


def say_it(text, yes=False, ask=None):                 # for the Terminal and for AI models: -> (exit code, words)
    h = hits(text)
    if not h:
        return 3, 'I do not know this one. "bongo do help" shows examples.'
    h = h[0]
    if not h.fn:
        return 0, h.title + (' - ' + h.sub if h.sub else '')
    if h.risk == 'd' and not yes and not (ask and ask(h.ask or h.title + '?')):
        return 4, 'Not done: "%s" needs a yes first.' % h.title
    try:
        r = run(h.fn, h.args, True)
    except Bad as e:
        return 1, str(e)
    return 0, '\n'.join([r.text] + ['- %s%s' % (x.title, ' (%s)' % x.sub if x.sub else '') for x in r.rows])


def main(a):
    if a[:1] == ['serve']:
        return serve()
    if a[:1] == ['--fetch'] and len(a) == 3:         # a download that goes on by itself
        try:
            p = fetch_file(a[1], a[2]); desk('say %s is in %s' % (os.path.basename(p), where(p)))
        except (Bad, OSError) as e:
            desk('say %s' % e)
        return 0
    if a[:1] == ['--hits']:                          # what would it do? (tests)
        for h in hits(' '.join(a[1:]), 6):
            print('%3d %s %-14s %s | %s' % (h.score, h.risk, h.fn or 'answer', h.title, h.sub))
        return 0
    yes = a[:1] == ['--yes']; a = a[1:] if yes else a
    if not a:
        print('bongo do "volume 40" | "why is it slow" | "remind me in 10 minutes to drink water" ...\n')
        for t, e, more, _i, _c in EXAMPLES:
            print('  %-18s %s · %s' % (t, e, more))
        return 0

    def ask(q):
        if not sys.stdin.isatty():
            return False
        return input(q + ' [y/N] ').strip().lower() in ('y', 'yes', 'ha', 'hae', 'হ্যাঁ')
    c, t = say_it(' '.join(a), yes, ask); print(t); return c
