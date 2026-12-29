/* bongo-cast - the live screen for Bongo Link: this laptop's picture goes out, a keyboard, a pointer and a touchscreen come in.
 * Runs only while somebody looks (started over SSH), needs 7-9 % of one processor thread for 1920x1080 at 30 pictures a second:
 * the picture is taken from the graphics chip (kmsgrab), made into H.264 there (VA-API) and never copied by the processor.
 *
 *   bongo-cast [--fps 30] [--height 0] [--qp 24] [--name "MY-PC"] [--view]        (height 0 = as it is; --view: no input)
 *
 * out (stdout), big endian:   u8 kind, u32 length, bytes
 *      'C' decoder set-up (avcC)   'K' key picture   'D' picture that builds on the last one   'S' a line of JSON: {"w":1920,"h":1080} {"wait":"off"}
 * in (stdin), little endian:  u8 type, u8 sync, i16 code, i32 value - as bongo-input:  1 key/button, 2 wheel, 3 pointer (0..65535)
 *      0x40 pictures seen so far (the brake: never more than AHEAD pictures on their way, so a slow network does not pile up delay)
 *      0x41 pictures a second   0x42 height   0x43 quality (qp)   0x44 start afresh (key picture)   0x45 finger (code: slot, value: x<<16|y, -1 = up) */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/uinput.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define AHEAD 5
static int fps = 30, height, qp = 24, view_only;
static const char *who = "Bongo Link";
static long long ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000LL + t.tv_nsec / 1000000; }

/* ---------------------------------------------------------------- out */
static int put(const void *p, size_t n) {
    const char *c = p;
    while (n) { ssize_t r = write(1, c, n); if (r < 0 && errno == EINTR) continue; if (r <= 0) return 0; c += r; n -= (size_t)r; }
    return 1;
}
static int msg(char kind, const void *p, uint32_t n) {
    unsigned char h[5] = {(unsigned char)kind, (unsigned char)(n >> 24), (unsigned char)(n >> 16), (unsigned char)(n >> 8), (unsigned char)n};
    return put(h, 5) && put(p, n);
}
static int say(const char *json) { return msg('S', json, (uint32_t)strlen(json)); }

/* ---------------------------------------------------------------- in: virtual keyboard, pointer, touchscreen */
static int kb = -1, pt = -1, ts = -1; static unsigned char down[0x300]; static int slot_id[10], next_id = 1;
static void ev(int fd, int type, int code, int value) { struct input_event e; memset(&e, 0, sizeof e); e.type = (uint16_t)type; e.code = (uint16_t)code; e.value = value; if (write(fd, &e, sizeof e) < 0) { } }
static void absax(int fd, int code, int max) { struct uinput_abs_setup a; memset(&a, 0, sizeof a); a.code = (uint16_t)code; a.absinfo.maximum = max; ioctl(fd, UI_SET_ABSBIT, code); ioctl(fd, UI_ABS_SETUP, &a); }
static int mk(int kind, int wait) {                                   /* 0 keyboard, 1 pointer, 2 touchscreen */
    struct uinput_setup us; int fd = open("/dev/uinput", O_WRONLY | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) return -1;
    ioctl(fd, UI_SET_EVBIT, EV_KEY);
    if (kind == 0) { for (int k = 1; k < 249; k++) ioctl(fd, UI_SET_KEYBIT, k); }
    else if (kind == 1) {
        for (int k = BTN_LEFT; k <= BTN_TASK; k++) ioctl(fd, UI_SET_KEYBIT, k);
        ioctl(fd, UI_SET_EVBIT, EV_ABS); absax(fd, ABS_X, 65535); absax(fd, ABS_Y, 65535);
        ioctl(fd, UI_SET_EVBIT, EV_REL); ioctl(fd, UI_SET_RELBIT, REL_WHEEL); ioctl(fd, UI_SET_RELBIT, REL_HWHEEL); ioctl(fd, UI_SET_RELBIT, REL_WHEEL_HI_RES); ioctl(fd, UI_SET_RELBIT, REL_HWHEEL_HI_RES);
    } else {
        ioctl(fd, UI_SET_KEYBIT, BTN_TOUCH); ioctl(fd, UI_SET_PROPBIT, INPUT_PROP_DIRECT); ioctl(fd, UI_SET_EVBIT, EV_ABS);
        absax(fd, ABS_X, 65535); absax(fd, ABS_Y, 65535); absax(fd, ABS_MT_SLOT, 9); absax(fd, ABS_MT_TRACKING_ID, 65535); absax(fd, ABS_MT_POSITION_X, 65535); absax(fd, ABS_MT_POSITION_Y, 65535);
    }
    memset(&us, 0, sizeof us); us.id.bustype = BUS_USB; us.id.vendor = 0x1d6b; us.id.product = (uint16_t)(0xb003 + kind); us.id.version = 1;
    snprintf(us.name, UINPUT_MAX_NAME_SIZE, "Bongo Link %s", kind == 0 ? "Keyboard" : kind == 1 ? "Pointer" : "Touch");
    if (ioctl(fd, UI_DEV_SETUP, &us) < 0 || ioctl(fd, UI_DEV_CREATE) < 0) { close(fd); return -1; }
    if (wait) usleep(120000);                                          /* let the desktop notice it */
    return fd;
}
static void release_all(void) {                               /* never leave a key, a button or a finger down */
    for (int c = 0; c < 0x300; c++) if (down[c]) { int fd = c < 0x100 ? kb : pt; ev(fd, EV_KEY, c, 0); ev(fd, EV_SYN, SYN_REPORT, 0); down[c] = 0; }
    for (int s = 0; s < 10; s++) if (slot_id[s]) { ev(ts, EV_ABS, ABS_MT_SLOT, s); ev(ts, EV_ABS, ABS_MT_TRACKING_ID, -1); ev(ts, EV_KEY, BTN_TOUCH, 0); ev(ts, EV_SYN, SYN_REPORT, 0); slot_id[s] = 0; }
}
static void input(int type, int sync, int code, int value) {
    if (view_only) return;
    if (type == 0x45) {
        int s = code < 0 || code > 9 ? 0 : code, n = 0;
        if (ts < 0 && (ts = mk(2, 1)) < 0) return;
        if (value == -1 && !slot_id[s]) return;
        ev(ts, EV_ABS, ABS_MT_SLOT, s);
        if (value == -1) { slot_id[s] = 0; ev(ts, EV_ABS, ABS_MT_TRACKING_ID, -1); }
        else {
            int x = (value >> 16) & 0xffff, y = value & 0xffff;
            if (!slot_id[s]) { slot_id[s] = next_id = next_id % 60000 + 1; ev(ts, EV_ABS, ABS_MT_TRACKING_ID, slot_id[s]); }
            ev(ts, EV_ABS, ABS_MT_POSITION_X, x); ev(ts, EV_ABS, ABS_MT_POSITION_Y, y); if (!s) { ev(ts, EV_ABS, ABS_X, x); ev(ts, EV_ABS, ABS_Y, y); }
        }
        for (int i = 0; i < 10; i++) n += slot_id[i] != 0;
        ev(ts, EV_KEY, BTN_TOUCH, n > 0); ev(ts, EV_SYN, SYN_REPORT, 0); return;
    }
    if (type != EV_KEY && type != EV_REL && type != EV_ABS) return;
    int key = type == EV_KEY && code < 0x100; int *fd = key ? &kb : &pt;
    if (*fd < 0 && (*fd = mk(key ? 0 : 1, 1)) < 0) return;
    if (type == EV_KEY) { if (code <= 0 || code >= 0x300) return; down[code] = value != 0; }
    ev(*fd, type, code, value); if (sync) ev(*fd, EV_SYN, SYN_REPORT, 0);
}

/* ---------------------------------------------------------------- the desktop knows that somebody looks (a sign on the screen while this connection is open) */
static int desk = -1; static long long desk_at;
static void tell_desktop(void) {
    struct sockaddr_un a = {.sun_family = AF_UNIX}; const char *p = getenv("BONGO_DESK"); int s = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0); char b[160]; int n;
    snprintf(a.sun_path, sizeof a.sun_path, "%s", p ? p : "/run/bongo/desk.sock"); desk_at = ms() + 1000;
    if (s < 0 || connect(s, (struct sockaddr *)&a, sizeof a) < 0) { if (s >= 0) close(s); return; }
    n = snprintf(b, sizeof b, "cast %s\n", who); if (write(s, b, (size_t)n) < 0) { }
    desk = s;
}
static int hear_desktop(void) {                               /* 0: "Stop" was pressed on the laptop */
    char b[200]; ssize_t r = read(desk, b, sizeof b - 1);
    if (r <= 0) { if (r < 0 && errno == EINTR) return 1; close(desk); desk = -1; desk_at = ms() + 1000; return 1; }   /* the desktop starts anew: tell it again */
    b[r] = 0; return strstr(b, "stop") == NULL;
}

/* ---------------------------------------------------------------- the way out: the SSH connection this program was started over.  Pictures must not wait for
 * fuller packets (Nagle), and the Wi-Fi card sends them in its video queue (WMM, by the DSCP mark): with many networks around that halves the jitter. */
static int line = -1, line_tos;
static void tune(int on) {
    static const int yes = 1; int tos = 0xa0; socklen_t l = sizeof line_tos;
    if (!on) { if (line >= 0) { if (setsockopt(line, IPPROTO_IP, IP_TOS, &line_tos, sizeof line_tos) < 0) { } setsockopt(line, IPPROTO_IPV6, IPV6_TCLASS, &line_tos, sizeof line_tos); } return; }
    pid_t p = getppid();
    for (int up = 0; up < 4 && p > 1 && line < 0; up++) {
        int pf = (int)syscall(SYS_pidfd_open, p, 0); char b[300], *e; int f; ssize_t r;
        for (int fd = 0; pf >= 0 && fd < 32; fd++) {
            struct sockaddr_storage a; socklen_t n = sizeof a; int typ = 0; socklen_t tl = sizeof typ, s = (socklen_t)syscall(SYS_pidfd_getfd, pf, fd, 0);
            if ((int)s < 0) continue;
            if (!getpeername((int)s, (struct sockaddr *)&a, &n) && (a.ss_family == AF_INET || a.ss_family == AF_INET6) && !getsockopt((int)s, SOL_SOCKET, SO_TYPE, &typ, &tl) && typ == SOCK_STREAM) { line = (int)s; fcntl(line, F_SETFD, FD_CLOEXEC); break; }
            close((int)s);
        }
        if (pf >= 0) close(pf);
        snprintf(b, sizeof b, "/proc/%d/stat", (int)p); f = open(b, O_RDONLY | O_CLOEXEC); r = f >= 0 ? read(f, b, sizeof b - 1) : 0; if (f >= 0) close(f);
        b[r > 0 ? r : 0] = 0; e = strrchr(b, ')'); p = e ? (pid_t)atoi(e + 4) : 0;
    }
    if (line < 0) return;
    if (getsockopt(line, IPPROTO_IP, IP_TOS, &line_tos, &l) < 0) line_tos = 0;
    setsockopt(line, IPPROTO_TCP, TCP_NODELAY, &yes, sizeof yes); setsockopt(line, IPPROTO_IP, IP_TOS, &tos, sizeof tos); setsockopt(line, IPPROTO_IPV6, IPV6_TCLASS, &tos, sizeof tos);
}

/* ---------------------------------------------------------------- the encoder (ffmpeg), its FLV read here: every picture comes with its length */
static pid_t enc; static int efd = -1; static unsigned char *buf; static size_t bn, bcap; static int head_seen; static long long t_start;
static char card[64];
static int find_card(void) {                                  /* the graphics chip with a screen that is on */
    DIR *d = opendir("/sys/class/drm"); struct dirent *e; char p[300], v[24]; int f, found = 0;
    if (!d) return 0;
    while ((e = readdir(d))) {
        ssize_t r; char *dash = strchr(e->d_name, '-');
        if (strncmp(e->d_name, "card", 4) || !dash) continue;
        snprintf(p, sizeof p, "/sys/class/drm/%s/status", e->d_name); if ((f = open(p, O_RDONLY)) < 0) continue;
        r = read(f, v, sizeof v - 1); close(f); if (r <= 0 || strncmp(v, "connected", 9)) continue;
        snprintf(card, sizeof card, "/dev/dri/%.*s", (int)(dash - e->d_name), e->d_name); found = 1; break;
    }
    closedir(d); return found;
}
static void enc_stop(void) {
    if (enc > 0) { kill(enc, SIGKILL); waitpid(enc, NULL, 0); enc = 0; }
    if (efd >= 0) { close(efd); efd = -1; }
    bn = 0; head_seen = 0;
}
static int soft;                                              /* 1: this graphics chip cannot make H.264: the processor does it */
static int enc_start(void) {
    int p[2]; char vf[240], r[12], q[12], g[12], sz[48] = "";
    enc_stop();
    if (!find_card()) return 0;
    if (pipe2(p, O_CLOEXEC) < 0) return 0;
    fcntl(p[1], F_SETPIPE_SZ, 65536);
    snprintf(r, sizeof r, "%d", fps); snprintf(q, sizeof q, "%d", qp); snprintf(g, sizeof g, "%d", fps * 20);
    if (!soft) {
        if (height > 0) snprintf(sz, sizeof sz, "w=-2:h=%d:", height & ~1);
        snprintf(vf, sizeof vf, "hwmap=derive_device=vaapi,scale_vaapi=%sformat=nv12:out_color_matrix=bt709:out_range=tv", sz);
    } else {
        if (height > 0) snprintf(sz, sizeof sz, ",scale=-2:%d:flags=fast_bilinear", height & ~1);
        snprintf(vf, sizeof vf, "hwmap=mode=read,format=bgr0%s,format=yuv420p", sz);
    }
    enc = fork();
    if (enc == 0) {
        int nul = open("/dev/null", O_RDWR), lg = open("/run/bongo/cast.log", O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
        prctl(PR_SET_PDEATHSIG, SIGKILL); dup2(nul, 0); dup2(p[1], 1); dup2(lg >= 0 ? lg : nul, 2);
        char *a[60]; int n = 0;
#define A(x) a[n++] = (char *)(x)
        A("ffmpeg"); A("-hide_banner"); A("-loglevel"); A("error"); A("-nostdin"); A("-fflags"); A("nobuffer"); A("-probesize"); A("32"); A("-analyzeduration"); A("0");
        A("-device"); A(card); A("-framerate"); A(r); A("-f"); A("kmsgrab"); A("-i"); A("-"); A("-an"); A("-vf"); A(vf);
        if (!soft) { A("-c:v"); A("h264_vaapi"); A("-profile:v"); A("high"); A("-bf"); A("0"); A("-async_depth"); A("1"); A("-rc_mode"); A("CQP"); A("-qp"); A(q); }
        else { A("-c:v"); A("libx264"); A("-preset"); A("ultrafast"); A("-tune"); A("zerolatency"); A("-crf"); A(q); A("-threads"); A("2"); }
        A("-g"); A(g); A("-color_primaries"); A("bt709"); A("-color_trc"); A("bt709"); A("-colorspace"); A("bt709"); A("-color_range"); A("tv");
        A("-fps_mode"); A("passthrough"); A("-flush_packets"); A("1"); A("-flvflags"); A("no_duration_filesize"); A("-f"); A("flv"); A("-"); a[n] = NULL;
        execvp("ffmpeg", a); _exit(127);
    }
    close(p[1]); efd = p[0]; t_start = ms();
    if (enc < 0) { close(efd); efd = -1; return 0; }
    fcntl(efd, F_SETFL, O_NONBLOCK); return 1;
}
static unsigned long long sent, seen;                         /* pictures */
static int sps_size(const unsigned char *c, uint32_t n, int *w, int *h);
static int enc_read(void) {                                   /* 1 go on, 0 the encoder ended, -1 nobody listens */
    for (;;) {
        if (bcap - bn < 65536) { bcap = bcap ? bcap * 2 : 1 << 19; if (bcap > 64u << 20 || !(buf = realloc(buf, bcap))) return 0; }
        ssize_t r = read(efd, buf + bn, bcap - bn);
        if (r == 0) return 0;
        if (r < 0) { if (errno == EINTR) continue; if (errno == EAGAIN) break; return 0; }
        bn += (size_t)r; if (bn > 32u << 20) return 0;
        if (r < 4096) break;
    }
    size_t o = 0;
    if (!head_seen) { if (bn < 13) return 1; o = 13; head_seen = 1; }        /* "FLV", version, flags, header size, first back pointer */
    while (bn - o >= 11) {
        const unsigned char *t = buf + o; uint32_t n = (uint32_t)t[1] << 16 | (uint32_t)t[2] << 8 | t[3];
        if (bn - o < 11 + (size_t)n + 4) break;
        if ((t[0] & 31) == 9 && n > 5 && (t[11] & 15) == 7) {
            const unsigned char *v = t + 11; int ok = 1;
            if (v[1] == 0) {
                char j[80]; int w = 0, h = 0; if (sps_size(v + 5, n - 5, &w, &h)) { snprintf(j, sizeof j, "{\"w\":%d,\"h\":%d}", w, h); ok = say(j); }
                ok = ok && msg('C', v + 5, n - 5);
            } else if (v[1] == 1) { ok = msg((v[0] >> 4) == 1 ? 'K' : 'D', v + 5, n - 5); sent++; }
            if (!ok) return -1;
        }
        o += 11 + (size_t)n + 4;
    }
    if (o) { memmove(buf, buf + o, bn - o); bn -= o; }
    return 1;
}
/* the size of the picture stands in the decoder set-up (H.264 7.3.2.1.1) */
static const unsigned char *bs; static uint32_t bl, bp;
static uint32_t bit(void) { uint32_t v = bp / 8 < bl ? (bs[bp / 8] >> (7 - bp % 8)) & 1 : 0; bp++; return v; }
static uint32_t bits(int n) { uint32_t v = 0; while (n--) v = v << 1 | bit(); return v; }
static uint32_t ue(void) { int z = 0; while (!bit() && z < 31) z++; return (1u << z) - 1 + bits(z); }
static int sps_size(const unsigned char *c, uint32_t n, int *w, int *h) {
    static unsigned char b[512]; uint32_t l, k = 0, pr;
    if (n < 10 || (c[5] & 31) < 1) return 0;
    l = (uint32_t)c[6] << 8 | c[7]; if (l + 8 > n || l > sizeof b) return 0;
    for (uint32_t i = 0; i < l; i++) { if (i >= 2 && c[8 + i] == 3 && !c[7 + i] && !c[6 + i]) continue; b[k++] = c[8 + i]; }
    bs = b; bl = k; bp = 8; pr = bits(8); bits(16); ue();
    if (pr == 100 || pr == 110 || pr == 122 || pr == 244) { uint32_t cf = ue(); if (cf == 3) bit(); ue(); ue(); bit(); if (bit()) return 0; }
    ue(); { uint32_t t = ue(); if (!t) ue(); else if (t == 1) return 0; } ue(); bit();
    { uint32_t mw = ue() + 1, mh = ue() + 1, fr = bit(), l_ = 0, r_ = 0, t_ = 0, b_ = 0; if (!fr) bit(); bit(); if (bit()) { l_ = ue(); r_ = ue(); t_ = ue(); b_ = ue(); }
      *w = (int)(mw * 16 - (l_ + r_) * 2); *h = (int)((2 - fr) * mh * 16 - (t_ + b_) * 2 * (2 - fr)); }
    return *w > 0 && *h > 0 && *w < 16384 && *h < 16384;
}

int main(int argc, char **argv) {
    unsigned char ib[4096]; size_t in = 0; int fails = 0, waiting = 0; long long again = 0;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--view")) view_only = 1;
        else if (i + 1 < argc && !strcmp(argv[i], "--fps")) fps = atoi(argv[++i]);
        else if (i + 1 < argc && !strcmp(argv[i], "--height")) height = atoi(argv[++i]);
        else if (i + 1 < argc && !strcmp(argv[i], "--qp")) qp = atoi(argv[++i]);
        else if (i + 1 < argc && !strcmp(argv[i], "--name")) who = argv[++i];
        else { fprintf(stderr, "bongo-cast [--fps N] [--height N] [--qp N] [--name PC] [--view]\n"); return 2; }
    }
#define LIM(v, a, b) ((v) < (a) ? (a) : (v) > (b) ? (b) : (v))
    fps = LIM(fps, 1, 60); qp = LIM(qp, 14, 44); height = height > 0 ? LIM(height, 240, 4320) : 0;
    signal(SIGPIPE, SIG_IGN); if (!getenv("BONGO_CAST_PLAIN")) tune(1);
    tell_desktop();
    if (!view_only) { kb = mk(0, 0); pt = mk(1, 0); }            /* now, so that the first key is not lost */
    if (enc_start()) fails = 0;
    for (;;) {
        int brake = sent > seen + AHEAD, t = -1;
        struct pollfd p[3] = {{.fd = 0, .events = POLLIN}, {.fd = brake ? -1 : efd, .events = POLLIN}, {.fd = desk, .events = POLLIN}};
        if (efd < 0) { long long d = again - ms(); t = d > 0 ? (int)d : 0; }
        if (desk < 0 && (t < 0 || t > 1000)) t = 1000;
        if (poll(p, 3, t) < 0 && errno != EINTR) break;
        if (desk >= 0 && p[2].revents && !hear_desktop()) { say("{\"stopped\":1}"); break; }
        if (desk < 0 && ms() >= desk_at) tell_desktop();
        if (p[0].revents) {
            ssize_t r = read(0, ib + in, sizeof ib - in); size_t o = 0; int fresh = 0;
            if (r <= 0) { if (r < 0 && errno == EINTR) continue; break; }                       /* Bongo Link has left */
            in += (size_t)r;
            for (; in - o >= 8; o += 8) {
                int16_t code; int32_t val; memcpy(&code, ib + o + 2, 2); memcpy(&val, ib + o + 4, 4);
                switch (ib[o]) {
                case 0x40: seen = (unsigned)val; break;
                case 0x41: val = LIM(val, 1, 60); if (val != fps) { fps = val; fresh = 1; } break;
                case 0x42: val = val > 0 ? LIM(val, 240, 4320) : 0; if (val != height) { height = val; fresh = 1; } break;
                case 0x43: val = LIM(val, 14, 44); if (val != qp) { qp = val; fresh = 1; } break;
                case 0x44: fresh = 1; break;
                default: input(ib[o], ib[o + 1], code, val);
                }
            }
            if (o) { memmove(ib, ib + o, in - o); in -= o; }
            if (fresh) { enc_stop(); again = ms(); fails = 0; }
        }
        if (efd >= 0 && p[1].revents) {
            int r = enc_read();
            if (r < 0) break;
            if (r > 0 && head_seen && sent) { fails = 0; waiting = 0; }
            if (r == 0) {                                     /* the picture changed its kind (another program took the screen), or the screen is off */
                long long ran = ms() - t_start; enc_stop(); fails = ran > 1500 ? 0 : fails + 1; again = ms() + (fails == 0 ? 0 : fails < 4 ? 120 : 700);
                if (fails == 3 && !soft && !sent && access("/dev/dri/renderD128", F_OK) != 0) soft = 1;
                if (fails >= 4 && !waiting) { waiting = 1; if (!say("{\"wait\":\"off\"}")) break; }
            }
        }
        if (efd < 0 && ms() >= again && !enc_start()) { again = ms() + 700; if (!waiting) { waiting = 1; if (!say("{\"wait\":\"off\"}")) break; } }
    }
    release_all(); enc_stop(); tune(0);
    return 0;
}
