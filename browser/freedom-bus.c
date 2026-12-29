/* freedom-bus - the two desktop services a web browser asks for on its message bus, answered by the Bongo desktop:
 *   org.freedesktop.Notifications   a website's notification (Messenger, Gmail, WhatsApp ...) becomes a Bongo banner:
 *                                   one line "site<TAB>title<TAB>text<TAB>freedom:NUMBER" in /run/bongo/notify; when it is clicked,
 *                                   bongo-home writes "click NUMBER" into $FREEDOM_BUS and the browser opens that site's tab
 *   org.freedesktop.FileManager1    "Show in folder" of a download: "show PATH" in the launcher's pipe ($FREEDOM_CTL)
 * And it watches what plays (MPRIS: YouTube, Spotify's page ...): the line "\1media<TAB>P|H|N<TAB>title<TAB>maker<TAB>picture<TAB>np" goes the same way
 * whenever it changes (P plays, H holds, N nothing; the picture is 128 x 128 raw pixels, made by ffmpeg as this user); "media toggle|next|prev" comes back.
 * It runs as the browser's user, only while the browser is open (bongo-freedom starts it on a private bus and it ends with that
 * bus), about 1 MB of RAM. libsystemd's sd-bus does the talking; it is looked up at run time, so nothing is needed to build it.
 * Returns (and goes on in the background) when both names are ours, so that the browser finds them at its start.
 * Build (Windows):  tools\zig\zig.exe cc -target x86_64-linux-gnu -Os -s tools\freedom\freedom-bus.c -o arch\overlay\usr\libexec\bongo\freedom-bus */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

typedef struct sd_bus sd_bus;
typedef struct sd_bus_message msg;
typedef int (*handler)(msg *, void *, void *);
#define API(X) \
    X(int, sd_bus_open_user, (sd_bus **)) \
    X(int, sd_bus_request_name, (sd_bus *, const char *, uint64_t)) \
    X(int, sd_bus_add_object, (sd_bus *, void **, const char *, handler, void *)) \
    X(int, sd_bus_message_is_method_call, (msg *, const char *, const char *)) \
    X(int, sd_bus_message_read, (msg *, const char *, ...)) \
    X(int, sd_bus_message_read_strv, (msg *, char ***)) \
    X(int, sd_bus_reply_method_return, (msg *, const char *, ...)) \
    X(int, sd_bus_emit_signal, (sd_bus *, const char *, const char *, const char *, const char *, ...)) \
    X(int, sd_bus_process, (sd_bus *, msg **)) \
    X(int, sd_bus_flush, (sd_bus *)) \
    X(int, sd_bus_add_match, (sd_bus *, void **, const char *, handler, void *)) \
    X(int, sd_bus_call_method_async, (sd_bus *, void **, const char *, const char *, const char *, const char *, handler, void *, const char *, ...)) \
    X(const char *, sd_bus_message_get_sender, (msg *)) \
    X(int, sd_bus_message_is_method_error, (msg *, const char *)) \
    X(int, sd_bus_message_enter_container, (msg *, char, const char *)) \
    X(int, sd_bus_message_exit_container, (msg *)) \
    X(int, sd_bus_message_skip, (msg *, const char *)) \
    X(int, sd_bus_get_fd, (sd_bus *)) \
    X(int, sd_bus_get_events, (sd_bus *))
#define X(r, n, a) static r (*n) a;
API(X)
#undef X

#define NI "org.freedesktop.Notifications"
#define NP "/org/freedesktop/Notifications"
#define FI "org.freedesktop.FileManager1"
#define FP "/org/freedesktop/FileManager1"
static sd_bus *bus;
static uint32_t last_id;

static void put_line(const char *path, const char *line) {              /* one whole line into a pipe somebody reads, or nothing */
    int fd = path && *path ? open(path, O_WRONLY | O_NONBLOCK | O_CLOEXEC) : -1;
    if (fd < 0) return;
    if (write(fd, line, strlen(line)) < 0) { }
    close(fd);
}
static void clean(char *d, size_t n, const char *s) {                   /* no control characters, one line, cut at a whole character */
    size_t o = 0; int sp = 1;
    for (; s && *s && o + 1 < n; s++) {
        unsigned char c = (unsigned char)*s;
        if (c <= 32 || c == 127) { if (!sp) d[o++] = ' '; sp = 1; } else { d[o++] = (char)c; sp = 0; }
    }
    if (s && *s) while (o && ((unsigned char)d[o - 1] & 0xC0) == 0x80) o--;
    if (s && *s && o && (unsigned char)d[o - 1] >= 0xC0) o--;
    while (o && d[o - 1] == ' ') o--;
    d[o] = 0;
}
static int on_notify(msg *m, void *ud, void *err) {
    (void)ud; (void)err;
    if (sd_bus_message_is_method_call(m, NI, "GetCapabilities")) return sd_bus_reply_method_return(m, "as", 3, "body", "actions", "persistence");
    if (sd_bus_message_is_method_call(m, NI, "GetServerInformation")) return sd_bus_reply_method_return(m, "ssss", "Bongo", "Bongo OS", "1.0", "1.2");
    if (sd_bus_message_is_method_call(m, NI, "CloseNotification")) {
        uint32_t id = 0; sd_bus_message_read(m, "u", &id); sd_bus_reply_method_return(m, "");
        return sd_bus_emit_signal(bus, NP, NI, "NotificationClosed", "uu", id, 3u);
    }
    if (sd_bus_message_is_method_call(m, NI, "Notify")) {
        const char *app = "", *icon = "", *title = "", *body = "", *nl; uint32_t rep = 0; char site[80] = "", a[80], t[200], b[700], line[1100];
        if (sd_bus_message_read(m, "susss", &app, &rep, &icon, &title, &body) < 0) return -EINVAL;
        nl = strchr(body, '\n');                                          /* the browser puts the site's name in the first line */
        if (nl && nl - body > 3 && nl - body < 70 && memchr(body, '.', nl - body) && !memchr(body, ' ', nl - body)) {
            memcpy(site, body, nl - body); site[nl - body] = 0; body = nl;
        }
        clean(a, sizeof a, !site[0] ? "Freedom" : !strncmp(site, "www.", 4) ? site + 4 : site); clean(t, sizeof t, title); clean(b, sizeof b, body);
        if (!rep) rep = ++last_id ? last_id : ++last_id;
        snprintf(line, sizeof line, "%s\t%s\t%s\tfreedom:%u\n", a, t, b, rep);
        put_line(getenv("FREEDOM_NOTIFY") ? getenv("FREEDOM_NOTIFY") : "/run/bongo/notify", line);
        return sd_bus_reply_method_return(m, "u", rep);
    }
    return 0;
}
static int hexv(int c) { return c >= '0' && c <= '9' ? c - '0' : (c | 32) >= 'a' && (c | 32) <= 'f' ? (c | 32) - 'a' + 10 : -1; }
static int on_files(msg *m, void *ud, void *err) {
    char **l = NULL, line[4000]; int folder; (void)ud; (void)err;
    folder = sd_bus_message_is_method_call(m, FI, "ShowFolders");
    if (!folder && !sd_bus_message_is_method_call(m, FI, "ShowItems") && !sd_bus_message_is_method_call(m, FI, "ShowItemProperties")) return 0;
    if (sd_bus_message_read_strv(m, &l) >= 0 && l && l[0] && !strncmp(l[0], "file:///", 8)) {
        size_t o = (size_t)sprintf(line, "show ");
        for (const char *p = l[0] + 7; *p && o < sizeof line - 2; p++)
            if (*p == '%' && hexv(p[1]) >= 0 && hexv(p[2]) >= 0) { line[o++] = (char)(hexv(p[1]) * 16 + hexv(p[2])); p += 2; } else line[o++] = *p;
        line[o++] = '\n'; line[o] = 0;
        put_line(getenv("FREEDOM_CTL"), line);
    }
    for (char **p = l; p && *p; p++) free(*p);
    free(l);
    return sd_bus_reply_method_return(m, "");
}
/* ------------------------------------------------------------------ what plays now */
#define MP "/org/mpris/MediaPlayer2"
#define MI "org.mpris.MediaPlayer2.Player"
#define PI "org.freedesktop.DBus.Properties"
static char md_who[128], md_title[200], md_by[140], md_url[700], md_art[80], md_last[1000], md_st = 'N'; static int md_next, md_prev, md_n; static pid_t md_pid;

static void md_say(void) {                                               /* only when something is new */
    char line[1000];
    snprintf(line, sizeof line, "\1media\t%c\t%s\t%s\t%s\t%s%s\n", md_st, md_st == 'N' ? "" : md_title, md_st == 'N' ? "" : md_by, md_st == 'N' ? "" : md_art, md_next ? "n" : "", md_prev ? "p" : "");
    if (!strcmp(line, md_last)) return;
    strcpy(md_last, line); put_line(getenv("FREEDOM_NOTIFY") ? getenv("FREEDOM_NOTIFY") : "/run/bongo/notify", line);
}
static void md_picture(const char *url) {                                /* file:///tmp/... of the browser -> 128 x 128 pixels beside our own pipe */
    char in[700], tmp[96], vf[] = "scale=128:128:force_original_aspect_ratio=increase,crop=128:128"; size_t o = 0; const char *b = getenv("FREEDOM_BUS"), *e = b ? strrchr(b, '/') : NULL;
    if (!strcmp(url, md_url)) return;
    snprintf(md_url, sizeof md_url, "%s", url); if (md_art[0]) { unlink(md_art); md_art[0] = 0; }
    if (strncmp(url, "file:///", 8) || !e || e - b > 60) return;
    for (const char *p = url + 7; *p && o < sizeof in - 1; p++) if (*p == '%' && hexv(p[1]) >= 0 && hexv(p[2]) >= 0) { in[o++] = (char)(hexv(p[1]) * 16 + hexv(p[2])); p += 2; } else in[o++] = *p;
    in[o] = 0; snprintf(md_art, sizeof md_art, "%.*s/art/%d", (int)(e - b), b, ++md_n & 7);
    snprintf(tmp, sizeof tmp, "%s.new", md_art);
    if (md_pid > 0) waitpid(md_pid, NULL, 0);
    if (!(md_pid = fork())) {
        pid_t k = fork(); int st = 1;
        if (!k) { execlp("ffmpeg", "ffmpeg", "-v", "error", "-nostdin", "-y", "-i", in, "-vf", vf, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "bgra", tmp, (char *)NULL); _exit(127); }
        if (k < 0 || waitpid(k, &st, 0) < 0 || st || rename(tmp, md_art)) { unlink(tmp); _exit(1); }
        _exit(0);
    }
}
static int on_props(msg *m, void *ud, void *err) {                       /* the answer to GetAll: a{sv} */
    const char *k, *s, *url = ""; int b; (void)ud; (void)err;
    if (sd_bus_message_is_method_error(m, NULL)) return 0;
    md_title[0] = md_by[0] = 0; md_next = md_prev = 0; md_st = 'N';
    if (sd_bus_message_enter_container(m, 'a', "{sv}") < 0) return 0;
    while (sd_bus_message_enter_container(m, 'e', "sv") > 0) {
        if (sd_bus_message_read(m, "s", &k) <= 0) break;
        if (!strcmp(k, "PlaybackStatus")) { if (sd_bus_message_read(m, "v", "s", &s) > 0) md_st = !strcmp(s, "Playing") ? 'P' : !strcmp(s, "Paused") ? 'H' : 'N'; }
        else if (!strcmp(k, "CanGoNext")) { if (sd_bus_message_read(m, "v", "b", &b) > 0) md_next = b; }
        else if (!strcmp(k, "CanGoPrevious")) { if (sd_bus_message_read(m, "v", "b", &b) > 0) md_prev = b; }
        else if (!strcmp(k, "Metadata") && sd_bus_message_enter_container(m, 'v', "a{sv}") > 0) {
            sd_bus_message_enter_container(m, 'a', "{sv}");
            while (sd_bus_message_enter_container(m, 'e', "sv") > 0) {
                char **l = NULL;
                if (sd_bus_message_read(m, "s", &k) <= 0) break;
                if (!strcmp(k, "xesam:title")) { if (sd_bus_message_read(m, "v", "s", &s) > 0) clean(md_title, sizeof md_title, s); }
                else if (!strcmp(k, "mpris:artUrl")) { if (sd_bus_message_read(m, "v", "s", &s) > 0) url = s; }
                else if (!strcmp(k, "xesam:artist") && sd_bus_message_enter_container(m, 'v', "as") > 0) {
                    if (sd_bus_message_read_strv(m, &l) >= 0 && l && l[0]) clean(md_by, sizeof md_by, l[0]);
                    for (char **p = l; p && *p; p++) free(*p);
                    free(l); sd_bus_message_exit_container(m);
                } else sd_bus_message_skip(m, "v");
                sd_bus_message_exit_container(m);
            }
            sd_bus_message_exit_container(m); sd_bus_message_exit_container(m);
        } else sd_bus_message_skip(m, "v");
        sd_bus_message_exit_container(m);
    }
    if (!md_title[0]) md_st = 'N';
    if (md_st != 'N') md_picture(url);
    if (md_pid <= 0) md_say();                                           /* (with a new picture: when it is ready) */
    return 0;
}
static void md_look(const char *who) {
    if (who && *who) snprintf(md_who, sizeof md_who, "%s", who);
    if (md_who[0]) sd_bus_call_method_async(bus, NULL, md_who, MP, PI, "GetAll", on_props, NULL, "s", MI);
}
static int on_change(msg *m, void *ud, void *err) { (void)ud; (void)err; md_look(sd_bus_message_get_sender(m)); return 0; }
static int on_owner(msg *m, void *ud, void *err) {                       /* a player came or went */
    const char *n = "", *o = "", *w = ""; (void)ud; (void)err;
    if (sd_bus_message_read(m, "sss", &n, &o, &w) < 0) return 0;
    if (*w) md_look(w); else if (!strcmp(o, md_who)) { md_who[0] = 0; md_st = 'N'; md_say(); }
    return 0;
}
static void md_do(const char *what) {
    if (!strcmp(what, "again")) { md_last[0] = 0; md_say(); return; }     /* the desktop was started anew */
    const char *f = !strcmp(what, "toggle") ? "PlayPause" : !strcmp(what, "next") ? "Next" : !strcmp(what, "prev") ? "Previous" : !strcmp(what, "pause") ? "Pause" : !strcmp(what, "play") ? "Play" : NULL;
    if (f && md_who[0]) sd_bus_call_method_async(bus, NULL, md_who, MP, MI, f, NULL, NULL, NULL);
}
int main(void) {
    void *h = dlopen("libsystemd.so.0", RTLD_NOW); void *s1 = NULL, *s2 = NULL; const char *clicks = getenv("FREEDOM_BUS"); int cf = -1, rd[2]; char in[256]; size_t n = 0;
    if (!h) { fprintf(stderr, "freedom-bus: %s\n", dlerror()); return 1; }
#define X(r, n, a) if (!(n = (r (*) a)dlsym(h, #n))) { fprintf(stderr, "freedom-bus: no " #n "\n"); return 1; }
    API(X)
#undef X
    /* sd-bus refuses to work on after a fork: so the child does everything, and this process waits until it is ready */
    if (pipe2(rd, O_CLOEXEC)) return 1;
    switch (fork()) { case -1: return 1; case 0: break; default: close(rd[1]); _exit(read(rd[0], in, 1) == 1 ? 0 : 1); }
    close(rd[0]); setsid();
    if (sd_bus_open_user(&bus) < 0 || sd_bus_add_object(bus, &s1, NP, on_notify, NULL) < 0 || sd_bus_add_object(bus, &s2, FP, on_files, NULL) < 0
        || sd_bus_request_name(bus, NI, 0) < 0 || sd_bus_request_name(bus, FI, 0) < 0) { fprintf(stderr, "freedom-bus: the message bus did not answer\n"); return 1; }
    sd_bus_flush(bus);
    if (write(rd[1], "k", 1) != 1) return 1;
    close(rd[1]);
    { int z = open("/dev/null", O_RDWR); if (z >= 0) { dup2(z, 0); dup2(z, 1); dup2(z, 2); if (z > 2) close(z); } }     /* the caller's screen or pipe is let go */
    if (clicks && *clicks) cf = open(clicks, O_RDWR | O_NONBLOCK | O_CLOEXEC);     /* RDWR: no end-of-file when a writer closes it */
    sd_bus_add_match(bus, NULL, "type='signal',path='" MP "',interface='" PI "',member='PropertiesChanged'", on_change, NULL);
    sd_bus_add_match(bus, NULL, "type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',arg0namespace='org.mpris.MediaPlayer2'", on_owner, NULL);
    for (;;) {
        int r = sd_bus_process(bus, NULL); struct pollfd p[2];
        if (r < 0) { md_st = 'N'; md_say(); if (md_art[0]) unlink(md_art); return 0; }      /* the bus has ended: the browser is closed */
        if (r > 0) continue;
        p[0].fd = sd_bus_get_fd(bus); p[0].events = (short)sd_bus_get_events(bus); p[1].fd = cf; p[1].events = POLLIN;
        if (poll(p, 2, md_pid > 0 ? 30 : -1) < 0 && errno != EINTR) return 0;
        if (md_pid > 0 && waitpid(md_pid, &r, WNOHANG) == md_pid) { md_pid = 0; if (r) md_art[0] = 0; md_say(); }      /* the picture is ready */
        if (cf >= 0 && (p[1].revents & POLLIN)) {
            ssize_t k = read(cf, in + n, sizeof in - 1 - n); char *nl;
            if (k <= 0) continue;
            n += (size_t)k; in[n] = 0;
            while ((nl = strchr(in, '\n'))) {
                unsigned id = 0; char how = 0; *nl = 0;
                if (sscanf(in, "click %u", &id) == 1) how = 'c'; else if (sscanf(in, "close %u", &id) == 1) how = 'x';
                if (!strncmp(in, "media ", 6)) md_do(in + 6);
                if (how == 'c') sd_bus_emit_signal(bus, NP, NI, "ActionInvoked", "us", id, "default");
                if (how) sd_bus_emit_signal(bus, NP, NI, "NotificationClosed", "uu", id, 2u);
                n -= (size_t)(nl + 1 - in); memmove(in, nl + 1, n + 1);
            }
            if (n >= sizeof in - 1) n = 0;
        }
    }
}
