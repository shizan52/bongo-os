<p align="center">
  <img src="docs/images/map.jpg" alt="Bangladesh at night, seen from above: rivers and the golden lights of towns" width="100%">
</p>

<h1 align="center">Bongo OS</h1>

<p align="center">
  <b>A new system for the laptop you already have.</b><br>
  Its own start-up program, its own desktop, a fast browser and a private AI that runs on the computer itself.<br>
  Built in Bangladesh on a 4 GB laptop without a graphics card.
</p>

<p align="center">
  <img alt="Kernel" src="https://img.shields.io/badge/kernel-Linux%206.18%2C%20own%20build-FCC624?logo=linux&logoColor=black">
  <img alt="C" src="https://img.shields.io/badge/C-start--up%20and%20desktop-00599C?logo=c&logoColor=white">
  <img alt="Python" src="https://img.shields.io/badge/Python-assistant-3776AB?logo=python&logoColor=white">
  <img alt="Go" src="https://img.shields.io/badge/Go-Bongo%20Link-00ADD8?logo=go&logoColor=white">
  <img alt="AI" src="https://img.shields.io/badge/AI-local%2C%20llama.cpp-17603f">
  <img alt="Tests" src="https://img.shields.io/badge/sentences%20understood-436%20of%20436-brightgreen">
  <img alt="Licence" src="https://img.shields.io/badge/licence-look%2C%20learn%2C%20contribute-lightgrey">
</p>

<p align="center">
  <a href="https://bongo.shizanvps.me">Website</a> ·
  <a href="https://bongo.shizanvps.me/get">Get Bongo OS</a> ·
  <a href="#-what-is-in-this-repository">What is here</a> ·
  <a href="#-how-it-fits-together">How it fits together</a> ·
  <a href="#-measured-not-promised">Numbers</a> ·
  <a href="#-work-on-it-with-us">Work on it with us</a>
</p>

> **The pictures use test data.** The files, names and chats in them are made up. Everything you see is a photo of the running system.

---

## 💡 What it is

Old and small laptops are often thrown away because the system on them has become too heavy, and the new AI tools ask for a card that costs more than the laptop. Bongo OS starts from the other end: one weak computer (an Intel i3-8145U with 4 GB of memory and no graphics card) that must do everything a person needs in a day, including the AI.

- **It is light.** One small program replaces the usual chain of start-up services. The core of the system uses 53 MB of memory at rest.
- **The AI lives on the computer.** Chat, pictures and an assistant that presses buttons, fills in forms and sorts files. It works without the internet, and what you ask stays with you.
- **It asks before it matters.** Deleting, sending and buying always need your yes. One key combination stops it at once.
- **It runs what you know.** Many Windows programs, Linux programs and the tools of Kali open from the same Start button.
- **Your own AI may rebuild it.** People who use Bongo OS get the source of the system with their free key. Claude, ChatGPT or another assistant can change it, test the change on a hidden desktop and put it in. When our next version comes, both are merged, and there is always a way back.

---

## 📸 Pictures

<table>
  <tr>
    <td width="50%"><img src="docs/images/start.jpg" alt="Start menu over two windows"><br><sub><b>Start is also the place to ask.</b> Type the name of a program or a wish such as "make it darker".</sub></td>
    <td width="50%"><img src="docs/images/ask-first.jpg" alt="The assistant asks before it writes a file"><br><sub><b>May I?</b> The assistant shows what it is about to write and waits for you.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/picture.jpg" alt="Bongo AI with a picture that it made"><br><sub><b>A picture made on the laptop</b>, without a graphics card and without the internet.</sub></td>
    <td width="50%"><img src="docs/images/freedom.jpg" alt="The browser Freedom with an article of Wikipedia"><br><sub><b>Freedom, the browser.</b> Built on Chromium, without adverts, with a separate Tor window. Article: Wikipedia, CC BY-SA 4.0.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/windows-program.jpg" alt="The App Installer in front of a Windows game"><br><sub><b>A Windows installer, opened with a double-click.</b> It says who made it and offers the Linux version when there is one. The game is SuperTux, GPL-3.0.</sub></td>
    <td width="50%"><img src="docs/images/bongo-link.jpg" alt="Bongo Link shows the laptop on another computer"><br><sub><b>Bongo Link.</b> See and use the laptop from Windows, Linux or a Mac: screen, files, clipboard, terminal.</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/your-ai.jpg" alt="Settings, Your AI"><br><sub><b>Your AI.</b> Which assistant may change the system, what it has changed, and a switch to turn it all off.</sub></td>
    <td width="50%"><img src="docs/images/update.jpg" alt="A message about a new version"><br><sub><b>A new version.</b> Nothing is installed without you, and the version before stays on the computer.</sub></td>
  </tr>
</table>

---

## 🧩 How it fits together

```text
   you ──── touch, mouse, keyboard ─────┐                 your other computer
                                        v                         │
 ┌──────────────────────────────  the desktop  ─────────────┐     │  Bongo Link
 │  Start, taskbar, files, photos, settings, terminal       │     │  (link/)
 └───┬───────────────┬─────────────────┬────────────────┬───┘     │
     │ one socket    │ window sessions │                │         │ encrypted (SSH)
     v               v                 v                v         v
 ┌─────────┐   ┌───────────┐   ┌──────────────┐   ┌───────────────────┐
 │assistant│   │  browser  │   │ programs     │   │ door, screen,     │
 │ local AI│<─>│  Freedom  │   │ Linux, Wine, │   │ mouse, clipboard  │
 │         │   │           │   │ Kali box     │   │ (connect/)        │
 └────┬────┘   └─────┬─────┘   └──────┬───────┘   └─────────┬─────────┘
      └──────────────┴───────┬────────┴─────────────────────┘
                             v
 ┌──────────────────────────────────────────────────────────┐
 │  bongo-init: the first process.  Hardware, network,      │
 │  clock, power, services on demand            (init/)     │
 ├──────────────────────────────────────────────────────────┤
 │  Linux, built with our own configuration     (kernel/)   │
 └──────────────────────────────────────────────────────────┘
```

The rule behind all of it: **nothing waits in memory for a job that may never come.** The browser, the AI engine, the remote screen and even the SSH server start when somebody needs them and go away afterwards.

---

## 📁 What is in this repository

This is the part of the source that we show to everybody. The desktop, the installer of programs and the system of keys and updates are not here; people who run Bongo OS get their source on the computer, for their own AI.

| Folder | What it does | Worth a look |
|---|---|---|
| [`init/`](init) | `bongo-init`, the first process, in one C file. It mounts, finds the hardware, starts Wi-Fi, gets an address, sets the clock and carries the desktop. | A failed start repairs itself: a trial start that does not reach the network goes back to the old start-up by itself. [`dns.inc`](init/dns.inc) is a small DNS helper that asks the next server when the first has not answered after a tenth of a second. |
| [`kernel/`](kernel) | The configuration and the scripts that build our Linux from the sources of kernel.org. | What a laptop of 2018 really needs, with reasons, in [`bongo-config.sh`](kernel/bongo-config.sh). |
| [`assistant/`](assistant) | The assistant. [`bongo_do.py`](assistant/bongo_do.py) understands everyday sentences in English and Bangla without a model, [`bongo-agent`](assistant/bongo-agent) uses the local model for the rest. | [`ai-map.c`](assistant/ai-map.c) starts a language model three times faster by leaving on the disk what no answer needs yet. |
| [`browser/`](browser) | What turns Chromium into Freedom: the start page, the panel, the Tor window, the launcher. | [`freedom-pipe.c`](browser/freedom-pipe.c) lets the assistant read a page through a pipe, so no debugging port is ever open. |
| [`connect/`](connect) | The threads between the kernel and everything above it: window sessions, screen sharing, display, Wi-Fi, power, the door for Bongo Link. | [`gui-socket.c`](connect/gui-socket.c) and [`bongo-vt.c`](connect/bongo-vt.c) give each program its own session, so the desktop needs no display server of its own. |
| [`link/`](link) | Bongo Link for Windows, Linux and macOS, one Go program without an installer. It is also an MCP server for your own AI. | [`conn.go`](link/conn.go) comes back by itself after the Wi-Fi was gone. |
| [`small-parts/`](small-parts) | How we build smaller versions of OpenSSH, wpa_supplicant, mpv and FFmpeg. | |

### Build it

```bash
pip install ziglang==0.17.1            # a C compiler for every system, no Linux needed
make ZIG="python3 -m ziglang"          # all C programs into out/
make test                              # 436 sentences and the tests of Bongo Link
make link                              # Bongo Link for the computer you sit at (needs Go 1.27)
```

To look at the start page of the browser, load `browser/extension` as an unpacked extension in any Chromium.

---

## 📏 Measured, not promised

All on the same laptop: Intel i3-8145U, 4 GB of memory, Intel UHD 620, a slow SATA SSD, December 2026.

| | |
|---|---|
| Kernel start to a desktop you can use | 6.3 seconds |
| Memory of the core of the system at rest | 53 MB, or 69 MB with Bongo Link connected |
| Processor use of the resting desktop | 0.4 % |
| Freedom from the click to a page you can read | 1.2 seconds |
| Heavy websites open at the same time before one had to be closed | 34 of 34, none closed |
| A Windows program from the click to its own process | 0.66 seconds |
| First answer of the local AI when it was not loaded | about 11 seconds to load, then 2.3 seconds |
| Writing speed of the local AI (Gemma 4 E2B) | 8 to 11 words or parts of words a second |
| Everyday jobs that the assistant finished, checked by looking at the computer | 39 of 40, and 33 of them without the model |
| A key pressed in Bongo Link until the picture changes | 44 to 87 milliseconds on home Wi-Fi |

The list of the 40 jobs and the program that checks them: [`assistant/tests/tasks.py`](assistant/tests/tasks.py).

---

## 🔍 Things we learned on the way

- **The first page took four seconds, and it was not the browser.** Programs ask for the old and the new kind of internet address in the same moment from the same port. The router lost one of the two in 34 of 120 tries, and Linux waits five seconds before it asks again. Our helper gives every question a port of its own: 0 of 120 lost, and four seconds became 0.4.
- **A model that fits in memory can still take 40 seconds to load.** More than half of the file is one large table, of which a chat needs a few hundred lines. We leave it on the disk, fetch lines when a word needs them and read the rest in one go. That brought it to 11 seconds.
- **A clever assistant needs few clever moments.** Most wishes ("volume 30", "ami kal shokal 7 tay uthbo") have one meaning. Understanding them with plain code is instant and never wrong in a new way. The model gets the rest.
- **Clicking by looking at a picture fails on small models.** Ours reads the names of the buttons instead, in the desktop and in web pages.

---

## 🚧 What it cannot do yet

Honesty first, so that nobody loses an evening: Secure Boot has to be switched off, there is no keyboard layout besides US English and Bangla, Bluetooth devices are paired in the terminal, the PIN locks the screen but does not encrypt the disk, and the local AI is small, so it can be wrong. Some Windows programs, most of all those with their own drivers or copy protection, will never run.

---

## 🤝 Work on it with us

Bongo OS was started by one person and has outgrown one person. There are open jobs for design, security, drivers, Windows programs, languages, testing and more. They are volunteer work: we cannot pay. What we give is your name in the system and on the website, and a certificate with its own page that anybody can check.

1. Choose a job on **[bongo.shizanvps.me/jobs](https://bongo.shizanvps.me/jobs)** or an issue here.
2. For small things send a pull request. For bigger ones write in the issue first how you would do it.
3. Run `make test` before you send it.

Found a security hole? Please do not open an issue. [Write to us](https://bongo.shizanvps.me/contact) and give us time to repair it.

---

## 📜 Licence and thanks

Copyright © 2026 Tayb Hassan Shizan, founder of Bongo OS. You may read this source, learn from it, try it on your own computers and send changes; publishing or selling it elsewhere needs permission. The build scripts of the kernel and of the small parts are under the GPL-2.0. The exact words are in [LICENSE](LICENSE).

Bongo OS stands on the work of others: Linux, Arch Linux, Wine, Chromium, llama.cpp, stable-diffusion.cpp, LVGL, labwc, mpv, FFmpeg, uBlock Origin, the Tor Project, Kali Linux, Go, xterm.js, Inter, Phosphor and Natural Earth. The [list with all licences](https://bongo.shizanvps.me/open-source) is on the website and on every computer with Bongo OS. Names and signs of other products belong to their owners, who have nothing to do with this project.

More projects by the same maker: [portfolio.shizanvps.me](https://portfolio.shizanvps.me)
