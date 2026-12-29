# do_test.py - are sentences understood? (arch/overlay/usr/lib/bongo/bongo_do.py, without a laptop: nothing is really done)
#   python tools/do_test.py            all sentences      python tools/do_test.py "volume komao"     what this one means
import os, re, sys, time, types
sys.dont_write_bytecode = True
H = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [os.path.join(H, '..', 'arch', 'overlay', 'usr', 'lib', 'bongo'), os.path.join(H, '..')]
sys.stdout.reconfigure(encoding='utf-8')
import bongo_do as b

norm_ = lambda q: q.strip().lower()
STATE = {'vol': '40', 'mute': '0', 'bright': '30', 'dark': '1', 'nlmode': '0', 'wifi': '1', 'bt': '0', 'air': '0', 'micoff': '0', 'dnd': '0', 'scale': '1'}
b.dget = lambda *k: {x: STATE.get(x, '0') for x in k} if len(k) != 1 else STATE.get(k[0], '0')
A = [('files', 'Files', 'app', 'file folder explorer', True), ('settings', 'Settings', 'app', '', False), ('terminal', 'Terminal', 'app', 'shell', False), ('calculator', 'Calculator', 'app', '', False), ('freedom', 'Freedom', 'app', 'browser web internet', True),
     ('notepad', 'Notepad', 'app', 'text', False), ('photos', 'Photos', 'app', 'pictures', False), ('monitor', 'Task Manager', 'app', 'processes', False), ('ai', 'Bongo AI', 'app', 'chat', False), ('a-vlc', 'VLC media player', 'Linux program', '', True),
     ('w-npp', 'Notepad++', 'Windows program', '', False), ('k-wireshark', 'Wireshark', 'Kali program', '', False)]
P = [(n, n, 'page', w, False) for n, w in (('Wi-Fi', 'wifi network'), ('Bluetooth', 'headphones pair'), ('Display', 'brightness screen night light scale'), ('Sound', 'volume audio microphone'), ('Background', 'wallpaper picture'), ('Mouse', 'pointer speed'),
     ('Taskbar', 'alignment auto hide'), ('Date & time', 'time zone clock'), ('Bongo Update', 'updates'), ('Lock screen', 'pin password'), ('Power & battery', 'sleep'), ('Your info', 'account name pin'), ('Default apps', 'open with'))]
b.apps = lambda: A
b.pages = lambda: P
b.svc = lambda n: False
b.battery = lambda: {'pct': 71, 'state': 'Discharging', 'left': 7200, 'health': 68}
b.drives = lambda: [('/', 10 ** 11, 5 * 10 ** 10), ('/run/media/STICK', 8 * 10 ** 9, 10 ** 9)]
b.sensors = lambda: [('x86_pkg_temp', 48.0)]
b.meminfo = lambda: {'MemTotal': 4 << 30, 'MemAvailable': 3 << 30}
b.remind_list = lambda: [(int(time.time()) + 600, 'timer', '')]
b.my_place = lambda: 'Dhaka'
b.walk = lambda *a, **k: iter(['/data/Documents/invoice 2026.pdf', '/data/Music/Ekla.mp3', '/data/Documents/notes.txt', '/data/Downloads/notes.txt', '/data/Downloads/trip.zip', '/data/Documents/Trip'])
b.file_row = lambda p, sub=None: b.hit(b.open_file, [p], os.path.basename(p))
b.os.path.exists, _ex = (lambda p: p.startswith('/data/') or _ex(p)), os.path.exists
b.path_of, _po = (lambda q: '/data/Documents/Trip' if norm_(q) == 'documents/trip' else None), b.path_of
b.os.path.isdir, _isd = (lambda p: p in ('/data/Documents/Trip', '/data/Downloads', '/data/Documents', '/data/Pictures') or _isd(p)), os.path.isdir
b.os.listdir, _ld = (lambda p='.': ['notes.txt', 'trip.zip'] if p == '/data/Downloads' else _ld(p)), os.listdir
b.players = lambda: [{'bus': ('x', 1000, 1000), 'name': 'm', 'who': 'Freedom', 'on': True, 'title': 'Lofi', 'by': 'Girl', 'next': False, 'prev': False}]
b.index()
try:
    import zoneinfo; zoneinfo.ZoneInfo('Europe/London'); ZONES = True
except Exception:
    ZONES = False                    # (Windows' Python has no list of time zones)
if not hasattr(os, 'uname'):
    os.uname = lambda: type('U', (), {'release': '6.18.66-bongo2', 'version': '#1'})()

CASES = '''
volume 40                                  | volume 40
set the volume to 35%                      | volume 35
volume barao                               | volume 10 True
awaz komao                                 | volume -10 True
আওয়াজ কমাও                                 | volume -10 True
ভলিউম ৫০ করো                                | volume 50
sound ta ektu baraw                        | volume 10 True
louder                                     | volume 10 True
sound bondho koro                          | mute True
mute                                       | mute True
unmute                                     | mute False
সাউন্ড বন্ধ করো                              | mute True
brightness 60                              | brightness 60
alo komao                                  | brightness -15 True
screen er alo barao                        | brightness 15 True
স্ক্রিনের আলো কমাও                            | brightness -15 True
dim the screen                             | brightness -15 True
brightnes 70                               | brightness 70
dark mode                                  | dark True
turn on dark mode                          | dark True
light mode on koro                         | dark False
turn off dark mode                         | dark False
night light on                             | night_light True
turn off night light                       | night_light False
wifi off                                   | radio wifi False
wifi bondho koro                           | radio wifi False
ওয়াইফাই বন্ধ করো                             | radio wifi False
wifi chalu koro                            | radio wifi True
turn on bluetooth                          | radio bt True
bluetooth bondho koro                      | radio bt False
airplane mode on                           | radio air True
mic off                                    | mic False
do not disturb on                          | dnd True
turn off notifications                     | dnd True
camera on                                  | switch camera True
battery                                    | =Battery: 71 %
koto charge ache                           | =Battery: 71 %
battery koto ache                          | =Battery: 71 %
চার্জ কত আছে                                 | =Battery: 71 %
battery saver on                           | power_mode saver
best performance                           | power_mode fast
performance mode                           | power_mode fast
take a screenshot                          | screenshot
স্ক্রিনশট নাও                                 | screenshot
lock the computer                          | lock_screen
lock                                       | lock_screen
turn off the screen                        | screen_off
screen off                                 | screen_off
restart                                    | power reboot
computer bondho koro                       | power off
কম্পিউটার বন্ধ করো                            | power off
shut down                                  | power off
turn off the computer                      | power off
restart in 30 minutes                      | power_later reboot
30 minute por computer bondho koro         | power_later off
why is it slow                             | why_slow
computer ta slow keno                      | why_slow
কম্পিউটার এত স্লো কেন                         | why_slow
laptop hang korche keno                    | why_slow
why is there no internet                   | why_net
internet nai keno                          | why_net
wifi not working                           | why_net
ইন্টারনেট কাজ করছে না কেন                     | why_net
what uses memory                           | memory_use
ram ke khacche                             | memory_use
how much memory is free                    | memory_use
cpu usage                                  | cpu_use
how much space is left                     | disk_space
disk e koto jayga ache                     | disk_space
কত জায়গা খালি আছে                            | disk_space
biggest files                              | big_files
boro file gulo dekhao                      | big_files
clean up                                   | clean_look
empty the recycle bin                      | empty_trash
temperature                                | =The processor is at 48 °C
laptop koto gorom                          | =The processor is at 48 °C
kernel messages                            | kernel_messages
kernel version                             | kernel_info
ip address                                 | ip_info
check for updates                          | updates
eject usb                                  | eject
latest download                            | latest_download
shesh download ta dekhao                   | latest_download
bigger text                                | scale 1
lekha boro koro                            | scale 1
লেখা বড় করো                                 | scale 1
bangla keyboard                            | key_language True
accent colour red                          | accent 9
ai models                                  | open_page AI models
download ai model                          | open_page AI models
wallpaper dusk                             | wallpaper 1
change wallpaper                           | open_page Background
move the taskbar to the left               | setting tbleft 1
undo                                       | =There is nothing to undo
timer 10 minutes                           | remind @600 timer
10 minute er timer dao                     | remind @600 timer
১০ মিনিটের টাইমার                            | remind @600 timer
remind me in 10 minutes to drink water     | remind @600 drink water
10 minute por pani khete mone koriye dio   | remind @600 pani khete
১০ মিনিট পর চা খেতে মনে করিয়ে দিও              | remind @600 চা খেতে
remind me at 7 pm to call Rafi             | remind 19:00 call Rafi
alarm 6:30                                 | remind ~6:30
sokal 7 tay alarm dao                      | remind 7:00
cancel timer                               | cancel_all timer
note buy milk and bread                    | note buy milk and bread
new folder Trip photos                     | new_folder Trip photos
notun folder banao naam Bari               | new_folder Bari
time                                       | =:
koyta baje                                 | =:
time in london                             | =:
what day is it                             | =day
aj ki bar                                  | =day
weather dhaka                              | weather dhaka
ajker abohawa kemon                        | weather
আজকের আবহাওয়া কেমন                           | weather
weather in chittagong                      | weather chittagong
translate good morning to bangla           | open_web https://translate.google.com
open files                                 | open_app files
files kholo                                | open_app files
ফাইল খোলো                                   | open_app files
সেটিংস খোলো                                  | open_app settings
open youtube                               | open_web https://www.youtube.com
youtube                                    | open_web https://www.youtube.com
youtube khulo                              | open_web https://www.youtube.com
ইউটিউব খোলো                                 | open_web https://www.youtube.com
facebook e jao                             | open_web https://www.facebook.com
ফেসবুকে যাও                                 | open_web https://www.facebook.com
open downloads                             | open_folder Downloads
open github.com/shizan52                   | open_web github.com/shizan52
open wifi settings                         | open_page Wi-Fi
open vlc                                   | open_app a-vlc
ভিএলসি খোলো                                  | open_app a-vlc
ওয়্যারশার্ক চালু করো                          | open_app k-wireshark
টাস্ক ম্যানেজার খোলো                          | open_app monitor
make the screen a bit brighter             | brightness 15 True
brighter                                   | brightness 15 True
the screen is too dark                     | brightness 15 True
the screen is too bright                   | brightness -15 True
turn the brightness all the way up         | brightness 100
alo ta ektu barao                          | brightness 15 True
my eyes hurt, make it warmer               | night_light True
chokh betha korche                         | night_light True
too loud                                   | volume -10 True
make it louder                             | volume 10 True
can you lower the volume a little          | volume -10 True
is the wifi on?                            | =Wi-Fi is on
wifi ki chalu?                             | =Wi-Fi is on
ওয়াইফাই কি চালু আছে?                         | =Wi-Fi is on
is bluetooth off?                          | =Bluetooth is off
is dark mode on                            | =Dark mode is on
is the sound off                           | =The sound is on
night light ki on                          | =Night light is off
how much battery do i have left?           | =Battery: 71 %
how long will the battery last             | =Battery: 71 %
how long until the battery is empty        | =Battery: 71 %
battery kotokkhon cholbe                   | =Battery: 71 %
ব্যাটারি কতক্ষণ চলবে                         | =Battery: 71 %
my battery drains fast                     | why_battery
why is my battery draining so fast         | why_battery
battery taratari shesh hoye jay            | why_battery
how hot is my laptop                       | =The processor is at 48 °C
the fan is loud                            | cpu_use
why is the fan so loud                     | cpu_use
pakha eto awaz kore keno                   | cpu_use
which programs are using the most memory?  | memory_use
how much ram do i have                     | =4.0 GB of memory
what processor do i have                   | =
how much free space is on my disk?         | disk_space
delete temporary files                     | clean_look
is my computer up to date?                 | updates
update my computer                         | updates
make the text bigger                       | scale 1
increase font size                         | scale 1
take a picture of the screen               | screenshot
connect to wifi                            | open_page Wi-Fi
my wifi keeps disconnecting                | why_net
how do i connect bluetooth headphones      | show_how Bluetooth
connect my headphones                      | open_page Bluetooth
what's my wifi password                    | =Bongo does not know
check my email                             | open_web https://mail.google.com
open my mail                               | open_web https://mail.google.com
send an email to my boss about the rent    | ?
vlc is not responding                      | close_program VLC
my computer froze                          | open_app monitor
what day is tomorrow                       | =day
wake me up at 6 am                         | remind 6:00 Reminder
is it going to rain tomorrow               | weather
do i need an umbrella                      | weather
open the download folder                   | open_folder Downloads
open my pictures                           | open_folder Pictures
open wikipedia in a new tab                | open_web https://www.wikipedia.org
take me to the sound settings              | open_page Sound
open word                                  | install LibreOffice
open paint                                 | install paint
search for lofi beats                      | open_web https://www.google.com/search?q=lofi%20beats
search for invoice                         | find_files invoice
how much is 100 dollars in taka?           | currency 100.0 USD
how many miles is 5 km?                    | =5 km = 3.10686
5 dollar koto taka                         | currency 5.0 USD
log out                                    | lock_screen
what is a processor                        | ask_ai
screen er alo ektu komao                   | brightness -15 True
screen ta onek ondhokar                    | brightness 15 True
স্ক্রিনটা অনেক অন্ধকার লাগছে                  | brightness 15 True
alo onek beshi                             | brightness -15 True
শব্দ অনেক কম                                | volume 10 True
sound shunte pacchi na                     | why_sound
কোনো শব্দ শুনতে পাচ্ছি না                      | why_sound
net cholche na                             | why_net
ইন্টারনেট চলছে না                            | why_net
net onek slow                              | why_net
laptop ta onek gorom hoye geche            | =The processor is at
ল্যাপটপ খুব গরম হয়ে গেছে                     | =The processor is at
laptop ta khub slow cholche                | why_slow
ল্যাপটপ অনেক ধীরে চলছে                       | why_slow
কোন প্রোগ্রাম বেশি মেমোরি খাচ্ছে                | memory_use
হার্ডডিস্কে কত জায়গা আছে                       | disk_space
amar download gulo dekhao                  | open_folder Downloads
আমার ডাউনলোড দেখাও                           | open_folder Downloads
আমার ছবিগুলো দেখাও                            | open_folder Pictures
গান চালাও                                   | open_folder Music
invoice namer file ta kothay               | find_files invoice
স্ক্রিনের ছবি তোলো                            | screenshot
kal ki bar                                 | =day
কাল কি বার                                  | =day
এখন কয়টা বাজে                                | =:
কালকে বৃষ্টি হবে নাকি                         | weather
ঢাকার আবহাওয়া কেমন                          | weather ঢাকা
রংপুরের আবহাওয়া                             | weather রংপুর
কক্সবাজার আবহাওয়া                           | weather কক্সবাজার
sokal 6 tay ghum theke deke dio            | remind 6:00 Reminder
কাল সকাল ৭টায় ঘুম থেকে ডেকে দিও               | remind 7:00 Reminder
5 minute por mone koriye dio je chula bondho korte hobe | remind @300 chula bondho korte hobe
৫ মিনিট পরে মনে করিয়ে দিও চুলা বন্ধ করতে হবে     | remind @300 চুলা বন্ধ করতে হবে
১০০ ডলারে কত টাকা                            | currency 100.0 USD
৫০০ টাকার ১৫ শতাংশ কত                       | == 75
500 er 15% koto                            | == 75
laptop bondho kore dao                     | power off
amar ip koto                               | ip_info
bluetooth headphone lagabo                 | open_page Bluetooth
লেখা খুব ছোট                                | scale 1
lekha gulo onek choto                      | scale 1
লেখা ছোট করো                                | scale -1
wallpaper bodlao                           | open_page Background
theme kalo koro                            | dark True
pause the music                            | media pause
pause                                      | media pause
stop the video                             | media pause
gan bondho koro                            | media pause
গান থামাও                                   | media pause
next song                                  | media next
porer gan                                  | media next
what song is this                          | =Lofi
ki gan bajche                              | =Lofi
delete the file invoice 2026.pdf           | trash_file /data/Documents/invoice 2026.pdf
delete invoice 2026.pdf                    | trash_file /data/Documents/invoice 2026.pdf
invoice file ta delete koro                | trash_file /data/Documents/invoice 2026.pdf
invoice ফাইলটা মুছে দাও                      | trash_file /data/Documents/invoice 2026.pdf
rename the file invoice to Bill December   | rename_file /data/Documents/invoice 2026.pdf Bill December
rename ekla.mp3 to song                    | rename_file /data/Music/Ekla.mp3 song
invoice file er nam bill koro              | rename_file /data/Documents/invoice 2026.pdf bill
move invoice to downloads                  | move_file /data/Documents/invoice 2026.pdf /data/Downloads
move invoice 2026.pdf to the pictures folder | move_file /data/Documents/invoice 2026.pdf /data/Pictures
invoice file ta downloads e rakho          | move_file /data/Documents/invoice 2026.pdf /data/Downloads
copy invoice to my usb drive               | copy_file /data/Documents/invoice 2026.pdf /run/media/STICK
zip the folder trip                        | zip_file /data/Documents/Trip
unzip trip                                 | unzip_file /data/Downloads/trip.zip
how big is the file invoice                | file_size /data/Documents/invoice 2026.pdf
make a folder called Oslo in Documents/Trip | new_folder Oslo /data/Documents/Trip
make a folder called Oslo in pictures      | new_folder Oslo /data/Pictures
make a folder called Oslo in nowhere       | ?
documents e notun folder banao naam Bari   | new_folder Bari /data/Documents
rename notes.txt in downloads to plan      | rename_file /data/Downloads/notes.txt plan
in notes.txt in downloads change the word blue to green | replace_text /data/Downloads/notes.txt blue green
replace "Mr X" with "Mr Y" in the file notes.txt | replace_text /data/Documents/notes.txt Mr X Mr Y
notes.txt e blue er jaygay green likho     | replace_text /data/Documents/notes.txt blue green
add eggs to my notes                       | add_text /data/Documents/notes.txt eggs
write a packing list for three days into my notes | ask_ai
write a short poem about rain into notes.txt | ask_ai
write call the doctor into my notes        | add_text /data/Documents/notes.txt call the doctor
add a pinch of salt to the soup            | ?
how many files are in Documents/Trip?      | count_files /data/Documents/Trip
put the folder trip into a zip file        | zip_file /data/Documents/Trip
delete vlc                                 | uninstall a-vlc
put the computer to sleep                  | screen_off
move the taskbar to the centre             | setting tbleft 0
what is a good battery                     | ask_ai
close vlc                                  | close_program VLC
vlc bondho koro                            | close_program VLC
close everything                           | close_all
uninstall wireshark                        | uninstall k-wireshark
install gimp                               | install gimp
gimp install koro                          | install gimp
find invoice                               | find_files invoice
invoice file ta khuje dao                  | find_files invoice
where is bluetooth                         | show_how Bluetooth
how do i take a screenshot                 | =Print Screen
how can i turn on the night light          | show_how Display Night light
kivabe wallpaper change korbo              | show_how Background
কিভাবে ওয়াইফাই বন্ধ করব                      | show_how Wi-Fi
how to install a program                   | =Download the program
how do i shut down                         | =power button
how do i split the screen                  | =Win + Left
how do i switch between windows            | =Alt + Tab
how do i set a pin                         | =Lock screen
where is dark mode                         | show_how Colours
how do i type in bangla                    | show_how  Typing language
how do i uninstall notepad++               | show_how Installed apps Notepad++
go to the page where I can change the wallpaper | show_how Background
open settings and go to the page where I can change the wallpaper | show_how Background
how do i boil an egg                       | ask_ai
how do i change the mouse speed            | open_page Mouse
where can i change the mouse speed          | open_page Mouse
where do i set the mouse speed              | open_page Mouse
where can i change my name                  | open_page Your info
where did i put my passport                 | ?
make the screen warmer in the evening       | night_light 2
turn night light on every evening           | night_light 2
make the screen warmer                      | night_light True
my eyes hurt                                | night_light True
youtube lofi music                         | open_web https://www.youtube.com/results
search bangladesh cricket on youtube       | open_web https://www.youtube.com/results?search_query=bangladesh%20cricket
search youtube for lofi music              | open_web https://www.youtube.com/results?search_query=lofi%20music
play lofi music on youtube                 | open_web https://www.youtube.com/results?search_query=lofi%20music
youtube e bangla gaan chalao               | open_web https://www.youtube.com/results?search_query=bangla%20gaan
ইউটিউবে বাংলা গান চালাও                      | open_web https://www.youtube.com/results?search_query=
go to google and search for cheap flights  | open_web https://www.google.com/search?q=cheap%20flights
search wikipedia for Cox's Bazar           | open_web https://en.wikipedia.org/w/index.php?search=Cox%27s%20Bazar
google salt and pepper chicken             | open_web https://www.google.com/search?q=salt%20and%20pepper%20chicken
Go to youtube, search for lofi music and play the first video | ?
search daraz for headphones and open the cheapest one | ?
google best laptop 2026                    | open_web https://www.google.com/search
25% of 640                                 | == 160
12*(3+4)                                   | == 84
15 plus 27                                 | == 42
২৫ + ১৭                                     | == 42
sqrt 144                                   | == 12
5 km in miles                              | =5 km = 3.10686
100 f to c                                 | =100 °F
100 usd to bdt                             | currency 100.0 USD
১০০ ডলার to টাকা                             | currency 100.0 USD
days until 2027-02-17                      | =days until
16 december koto din baki                  | =days until
what is open                               | what_runs
dark mode and volume 30                    | several
help                                       | can_do
ki ki paro                                 | can_do
make a poem about rain                     | ?
write an email to my boss                  | ?
who is the president of france             | ?
2026-12-28                                 | ?
hello                                      | =Hello!
assalamu alaikum                           | =Wa alaikum
how are you?                               | =Fine
তুমি কে?                                    | =I am Bongo
dhonnobad                                  | =You are welcome
dark souls                                 | ?
memory card price                          | ?
clean code book                            | ?
restart modem                              | ?
sleep music                                | ?
lock and key                               | ?
kill bill                                  | ?
time table                                 | ?
today news                                 | ?
where is sylhet                            | ?
how to cook rice                           | ?
what is the capital of japan               | ?
open source licenses                       | ?
rainy day poem                             | ?
light bulb price                           | ?
best phone under 20000 taka                | ?
internet speed                             | net_speed
i can't hear anything                      | why_sound
sound nai keno                             | why_sound
turn the volume all the way up             | volume 100
net speed koto                             | net_speed
show desktop                               | show_desktop
test sound                                 | test_sound
write a letter to my landlord about rent   | ask_ai
explain how a rainbow works                | ask_ai
who was the first person on the moon?      | ask_ai
amake ekta golpo likhe dao                 | ask_ai
play lofi                                  | open_web https://www.youtube.com/results
gan bajao                                  | open_folder Music
make a picture of a red boat               | ask_ai make a picture of a red boat
নদীর একটা ছবি বানাও                          | ask_ai নদীর একটা ছবি বানাও
will it rain tomorrow                      | weather
downloads                                  | open_folder Downloads
amar nam ki                                | ?
and tell me a joke instead | ask_ai
what is it for | ?
what is this for | ?
ekta golpo bolo amake | ask_ai
brishti niye ekta kobita likho | ask_ai
বৃষ্টি নিয়ে একটা কবিতা লিখো | ask_ai
download https://a.org/files/x.zip | download https://a.org/files/x.zip /data/Downloads
https://a.org/files/x.zip download koro | download https://a.org/files/x.zip /data/Downloads
open D:\\nope\\x.html | =There is no
'''


# a sentence with several steps -> the steps (o: open a page, c: click, t: type, f: fill in, s: scroll, b: back, =: an order to the computer, w: type into the program) and what is left for the AI model
PLANS = '''
install galculator and open it | = install galculator | = open galculator
go to example.com and tell me what the page is for | o example.com | ? tell me what the page is for
open file:///data/Documents/x/form.html and fill it in: name Rahim, city Sylhet, tick the boots, then press Save | o file:///data/Documents/x/form.html | f name Rahim, city Sylhet; tick the boots | c Save
open D:\\Documents\\my form.html, fill in name Rahim and city Sylhet and submit it | o file:///data/Documents/my%20form.html | f name Rahim and city Sylhet | c submit
web: fill the form with name Rahim, email a@b.com and message "please call me and send the papers" | f name Rahim, email a@b.com; message "please call me and send the papers"
web: name Rahim, shohor Sylhet diye form ta puron koro | f name Rahim, shohor Sylhet
web: ফর্মটা পূরণ করো: নাম রহিম, শহর সিলেট | f নাম রহিম, শহর সিলেট
web: tick the newsletter and press Save | f tick the newsletter | c Save
web: set the city to Sylhet | f set the city to Sylhet
web: set the volume to 40 | = set the volume to 40
web: choose Dhaka for the city, then click Next | f choose Dhaka for the city | c Next
web: fill it in | ? fill it in
web: save it | c save
web: go back | b
web: type rahim in the name box and press Save | t rahim > name | c Save
download https://a.org/x.txt to my Downloads | = download https://a.org/x.txt to my Downloads
go to youtube, search for lofi music and play the first video | o https://www.youtube.com | t lofi music | c first video
open gmail and write an email to rahim | o https://mail.google.com | ? write an email to rahim
open notepad and write "please open the door and close the window" | = open notepad | w please open the door and close the window
open vlc, set the volume to 50 and turn on night light | = open vlc | = set the volume to 50 | = turn on night light
'''


def field(n, k, name, alt='', type='text', opts='', group='', key='', on=False):
    return {'n': n, 'k': k, 'name': name, 'alt': alt, 'type': type if k == 'box' else '', 'opts': [x for x in opts.split('/') if x], 'group': group, 'key': key, 'on': on, 'need': False, 'val': '', 'auto': False, 'bad': '', 'pass': type == 'password'}


SMALLF = [field(10, 'box', 'Your name', 'n'), field(11, 'list', 'City', 'c', opts='Choose/Dhaka/Sylhet'), field(12, 'checkbox', 'I have boots', 't')]
BIGF = [field(10, 'box', 'First name *', 'fname'), field(11, 'box', 'Last name *', 'lname'), field(12, 'box', 'E-mail address', 'email', 'email'), field(13, 'box', 'Phone number', 'tel', 'tel'), field(14, 'box', 'Date of birth', 'dob', 'date'),
        field(15, 'choice', 'Male', group='Gender', key='sex|'), field(16, 'choice', 'Female', group='Gender', key='sex|'), field(17, 'choice', 'Other', group='Gender', key='sex|'),
        field(18, 'list', 'Country', 'country', opts='Select a country/Bangladesh/India/United Kingdom/United States'), field(19, 'box', 'Street address', 'address1'), field(20, 'box', 'Town / City', 'city'), field(21, 'box', 'Postcode / ZIP', 'zip'),
        field(22, 'checkbox', 'I agree to the Terms and Conditions', 'terms'), field(23, 'checkbox', 'Send me the newsletter', 'news', on=True), field(24, 'box', 'Password', 'pw', 'password'), field(25, 'box', 'Message', 'msg', 'textarea'),
        field(26, 'checkbox', 'Football', group='Sports'), field(27, 'checkbox', 'Cricket', group='Sports'), field(28, 'box', 'Age', 'age', 'number')]
# the form (S small, B big), the words, what comes into which box (+ ticked, - not ticked), ? words that fit nowhere
FORMS = '''
S | name Rahim, city Sylhet, tick the boots | Your name=Rahim | City=Sylhet | I have boots=+
S | my name is Rahim Uddin and the city is dhaka | Your name=Rahim Uddin | City=Dhaka
S | Name: Karim; City: Sylhet; Boots: yes | Your name=Karim | City=Sylhet | I have boots=+
S | boots no | I have boots=-
S | put Rahim in the name box and choose Sylhet for the city | Your name=Rahim | City=Sylhet
S | set the city to Dhaka | City=Dhaka
S | naam Rahim, shohor Sylhet, boots e tick dao | Your name=Rahim | City=Sylhet | I have boots=+
S | নাম রহিম, শহর Sylhet, boots টিক দাও | Your name=রহিম | City=Sylhet | I have boots=+
S | name=Rahim, city=Sylhet | Your name=Rahim | City=Sylhet
S | I am Rahim and I live in Sylhet | City=Sylhet | ?
B | name Rahim Uddin, email rahim.u@example.com, phone 01712345678 | First name *=Rahim | Last name *=Uddin | E-mail address=rahim.u@example.com | Phone number=01712345678
B | first name Rahim, last name Uddin, date of birth March 5, 1990, gender male | First name *=Rahim | Last name *=Uddin | Date of birth=March 5, 1990 | Gender=Male
B | country Bangladesh, address House 12, Road 5, Dhanmondi, city Dhaka, zip 1205 | Country=Bangladesh | Street address=House 12, Road 5, Dhanmondi | Town / City=Dhaka | Postcode / ZIP=1205
B | tick football and cricket, untick the newsletter, accept the terms | Football=+ | Cricket=+ | Send me the newsletter=- | I agree to the Terms and Conditions=+
B | choose female, select United Kingdom | Gender=Female | Country=United Kingdom
B | message "I would like to come on Friday, with two friends and a dog", age 30 | Message=I would like to come on Friday, with two friends and a dog | Age=30
B | message I would like rice and fish | Message=I would like rice and fish
B | rahim@example.com, 01712-345678, 30 years old | E-mail address=rahim@example.com | Phone number=01712-345678 | Age=30
B | favourite colour blue | ?
B | don't tick the newsletter | Send me the newsletter=-
'''


def more():                      # -> (how many, how many are wrong)
    sys.modules.setdefault('pwd', types.ModuleType('pwd'))                # (there is none on Windows)
    import bongo_web as w
    n = bad = 0; short = {'open': 'o', 'click': 'c', 'type': 't', 'fill': 'f', 'scroll': 's', 'back': 'b'}; keep, b.path_of = b.path_of, lambda q: '/data/' + re.sub(r'(?i)^(?:d:/|/data/)', '', q.replace('\\', '/')) if re.search(r'[\\/]', q) else None
    for l in PLANS.strip().split('\n'):
        q, *want = [x.strip() for x in l.split(' | ')]; web = q.startswith('web: '); steps, rest = b.plan(q[5:] if web else q, 'web' if web else ''); got = []
        for tool, a in steps:
            got.append('= ' + a['order'] if tool == 'computer' else 'w ' + a['what'] if tool == 'screen' else ('%s %s' % (short[a['action']], a.get('text') or a.get('what') or '')).strip() + (' > ' + a['what'] if a['action'] == 'type' and a.get('what') else ''))
        got += ['? ' + rest] if rest else []; n += 1
        if got != want:
            bad += 1; print('BAD  %s\n     want %s\n     got  %s' % (q, want, got))
    b.path_of = keep
    for l in FORMS.strip().split('\n'):
        k, q, *want = [x.strip() for x in l.split(' | ')]; got, miss = w.understand(q, SMALLF if k == 'S' else BIGF); n += 1
        got = ['%s=%s' % (f['name'], '+' if v is True else '-' if v is False else v) for f, v in got] + ['?'] * len(miss)
        if sorted(got) != sorted(want):
            bad += 1; print('BAD  %s\n     want %s\n     got  %s' % (q, want, got))
    return n, bad


def main():
    if len(sys.argv) > 1:
        for h in b.hits(' '.join(sys.argv[1:]), 6):
            print('%3d %s %-14s %-50s %s' % (h.score, h.risk, h.fn or 'answer', h.title, h.args))
        return 0
    bad = n = 0; worst = (0, '')
    for l in CASES.strip().split('\n'):
        q, want = (x.strip() for x in l.split('|'))
        if q.startswith('time in') and not ZONES:
            continue
        n += 1; t0 = time.perf_counter(); r = b.hits(q); ms = 1000 * (time.perf_counter() - t0); h = r[0] if r else None
        worst = max(worst, (ms, q))
        if want == '?':                          # nothing that is done at once: at most the row "Ask Bongo AI"
            ok = h is None or h.fn == 'ask_ai'
        elif h is None:
            ok = False
        elif want.startswith('='):
            ok = h.fn is None and want[1:] in h.title
        else:
            f, *a = want.split(); ok = h.fn == f; got = ' '.join(str(x) for x in h.args)
            if f == 'remind' and ok:
                at = h.args[0]
                if a[0].startswith('@'):
                    ok = abs(at - time.time() - int(a[0][1:])) < 5
                else:
                    ok = '%d:%02d' % (time.localtime(at)[3:5]) == a[0] or a[0][0] == '~' and at - time.time() <= 43200 and '%d:%02d' % ((time.localtime(at)[3] - 1) % 12 + 1, time.localtime(at)[4]) == a[0][1:]      # ~6:30: the next one, morning or evening
                ok = ok and (len(a) == 1 or ' '.join(a[1:]) in ' '.join(map(str, h.args[1:])))
            elif a and ok:
                ok = got.strip().startswith(' '.join(a))
        if not ok:
            bad += 1; print('BAD  %-44s want %-28s got %s' % (q, want, '%s %s "%s" %d' % (h.fn, h.args, h.title, h.score) if h else 'nothing'))
    print('%d of %d sentences understood, the slowest took %.1f ms: %s' % (n - bad, n, *worst))
    m, wrong = more(); print('%d of %d sentences with several steps or for a form understood' % (m - wrong, m))
    return bad + wrong > 0


if __name__ == '__main__':
    sys.exit(main())
