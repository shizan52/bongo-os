/* bongo-portal - tells Linux programs how the desktop looks: dark or light, the accent colour.  They ask on their message bus (D-Bus) for "org.freedesktop.portal.Desktop",
 * interface "Settings"; the bus starts this program then (dbus-1/services in /usr/local/share).  LibreOffice, GTK 4, Qt 6, Firefox, Chromium and Electron programs follow it,
 * and change at once when the user switches: bongo-home writes /run/bongo/look ("dark=1 accent=4F8CFF contrast=0"), always the same length, and we watch that file.
 * One small static program, no library: it speaks the bus' language itself.  It ends with the bus, that is with the program that asked.
 * When the real xdg-desktop-portal is installed (Flatpak brings it), that one is started instead. */
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/inotify.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <fcntl.h>
#include <unistd.h>
#define LOOK "/run/bongo/look"
#define DESK "org.freedesktop.portal.Desktop"
#define PATH "/org/freedesktop/portal/desktop"
#define SET "org.freedesktop.portal.Settings"
#define APPEAR "org.freedesktop.appearance"
#define GNOME "org.gnome.desktop.interface"
#define WM "org.gnome.desktop.wm.preferences"
static int fd = -1, dark = 1, contrast; static unsigned accent = 0x4F8CFF; static uint32_t serial;
typedef struct { uint8_t b[8192]; size_t n; } buf_t;                       /* (what we say is short: under 2 KB) */
static void al(buf_t *b, size_t a) { while (b->n % a) b->b[b->n++] = 0; }
static void u32(buf_t *b, uint32_t v) { al(b, 4); memcpy(b->b + b->n, &v, 4); b->n += 4; }
static void dbl(buf_t *b, double v) { al(b, 8); memcpy(b->b + b->n, &v, 8); b->n += 8; }
static void str(buf_t *b, const char *s) { uint32_t n = (uint32_t)strlen(s); u32(b, n); memcpy(b->b + b->n, s, n + 1); b->n += n + 1; }
static void sig(buf_t *b, const char *s) { size_t n = strlen(s); b->b[b->n++] = (uint8_t)n; memcpy(b->b + b->n, s, n + 1); b->n += n + 1; }

static void look_read(void) {
    char t[128]; int f = open(LOOK, O_RDONLY | O_CLOEXEC); ssize_t n = f >= 0 ? read(f, t, sizeof t - 1) : 0; int d, c; unsigned a;
    if (f >= 0) close(f);
    if (n > 0) { t[n] = 0; if (sscanf(t, "dark=%d accent=%x contrast=%d", &d, &a, &c) == 3) { dark = d; accent = a; contrast = c; } }
}
/* ------------------------------------------------------------------ the settings: a variant each */
static const struct { const char *ns, *key; char t; } S[] = {
    {APPEAR, "color-scheme", 'u'}, {APPEAR, "accent-color", 'a'}, {APPEAR, "contrast", 'u'},
    {GNOME, "color-scheme", 's'}, {GNOME, "gtk-theme", 's'}, {GNOME, "icon-theme", 's'}, {GNOME, "font-name", 's'}, {GNOME, "document-font-name", 's'}, {GNOME, "monospace-font-name", 's'},
    {GNOME, "cursor-theme", 's'}, {GNOME, "cursor-size", 'i'}, {GNOME, "text-scaling-factor", 'd'}, {GNOME, "enable-animations", 'b'}, {WM, "button-layout", 's'}};
enum { NS = sizeof S / sizeof *S };
static void value(buf_t *b, int i) {
    const char *k = S[i].key;
    if (S[i].t == 'a') { sig(b, "(ddd)"); al(b, 8); for (int s = 16; s >= 0; s -= 8) dbl(b, (accent >> s & 255) / 255.0); }
    else if (S[i].t == 'u') { sig(b, "u"); u32(b, !strcmp(k, "contrast") ? (contrast ? 1 : 0) : dark ? 1 : 2); }
    else if (S[i].t == 'i') { sig(b, "i"); u32(b, 24); }
    else if (S[i].t == 'd') { sig(b, "d"); dbl(b, 1.0); }
    else if (S[i].t == 'b') { sig(b, "b"); u32(b, 1); }
    else { sig(b, "s"); str(b, !strcmp(k, "color-scheme") ? dark ? "prefer-dark" : "prefer-light" : !strcmp(k, "gtk-theme") ? dark ? "Adwaita-dark" : "Adwaita" : !strcmp(k, "button-layout") ? ":minimize,maximize,close"
                               : !strcmp(k, "monospace-font-name") ? "Adwaita Mono 11" : strstr(k, "font-name") ? "Adwaita Sans 11" : "Adwaita"); }
}
static int find(const char *ns, const char *key) { for (int i = 0; i < NS; i++) if (!strcmp(S[i].ns, ns) && !strcmp(S[i].key, key)) return i; return -1; }

/* ------------------------------------------------------------------ messages */
static void put(const void *p, size_t n) { const uint8_t *q = p; while (n) { ssize_t r = write(fd, q, n); if (r < 0) { if (errno == EINTR) continue; _exit(0); } q += r; n -= (size_t)r; } }
static void hs(buf_t *h, int code, const char *t, const char *v) { al(h, 8); h->b[h->n++] = (uint8_t)code; sig(h, t); if (*t == 'g') sig(h, v); else str(h, v); }
static void send_msg(int type, uint32_t reply, const char *dest, const char *path, const char *iface, const char *member, const char *err, const char *sg, const buf_t *body) {
    static buf_t h; uint32_t n; h.n = 0;
    h.b[0] = 'l'; h.b[1] = (uint8_t)type; h.b[2] = (uint8_t)(type == 1 ? 0 : 1); h.b[3] = 1; h.n = 4;
    u32(&h, body ? (uint32_t)body->n : 0); u32(&h, ++serial); u32(&h, 0);
    if (path) hs(&h, 1, "o", path);
    if (iface) hs(&h, 2, "s", iface);
    if (member) hs(&h, 3, "s", member);
    if (err) hs(&h, 4, "s", err);
    if (reply) { al(&h, 8); h.b[h.n++] = 5; sig(&h, "u"); u32(&h, reply); }
    if (dest) hs(&h, 6, "s", dest);
    if (sg) hs(&h, 8, "g", sg);
    n = (uint32_t)h.n - 16; memcpy(h.b + 12, &n, 4); al(&h, 8);
    put(h.b, h.n); if (body) put(body->b, body->n);
}
static void error(uint32_t reply, const char *dest, const char *name, const char *text) { static buf_t b; b.n = 0; str(&b, text); send_msg(3, reply, dest, NULL, NULL, NULL, name, "s", &b); }

typedef struct { const uint8_t *p; size_t n, i; int bad; } rd_t;
static uint32_t r32(rd_t *r) { uint32_t v = 0; r->i = (r->i + 3) & ~(size_t)3; if (r->i + 4 > r->n) { r->bad = 1; return 0; } memcpy(&v, r->p + r->i, 4); r->i += 4; return v; }
static const char *rstr(rd_t *r) { uint32_t l = r32(r); const char *s = (const char *)r->p + r->i; if (r->bad || l >= r->n - r->i || s[l]) { r->bad = 1; return ""; } r->i += l + 1; return s; }
static const char *rsig(rd_t *r) { uint8_t l; const char *s; if (r->i >= r->n) { r->bad = 1; return ""; } l = r->p[r->i++]; s = (const char *)r->p + r->i; if (l >= r->n - r->i || s[l]) { r->bad = 1; return ""; } r->i += l + 1u; return s; }
static int ns_match(const char *want, const char *ns) { size_t n = strlen(want); return !n || !strcmp(want, ns) || (n > 1 && want[n - 1] == '*' && !strncmp(want, ns, n - 1)); }

static void call(uint32_t ser, const char *from, const char *iface, const char *member, const char *sg, rd_t *a, int quiet) {
    static buf_t b; int i; b.n = 0;
#define REPLY(s) do { if (!quiet) send_msg(2, ser, from, NULL, NULL, NULL, NULL, s, &b); return; } while (0)
    if (!strcmp(iface, SET) || !*iface) {
        if ((!strcmp(member, "Read") || !strcmp(member, "ReadOne")) && !strcmp(sg, "ss")) {
            const char *ns = rstr(a), *k = rstr(a);
            if (a->bad || (i = find(ns, k)) < 0) { error(ser, from, "org.freedesktop.portal.Error.NotFound", "Requested setting not found"); return; }
            if (!strcmp(member, "Read")) sig(&b, "v");                     /* (the old call wraps it twice) */
            value(&b, i); REPLY("v");
        }
        if (!strcmp(member, "ReadAll") && !strcmp(sg, "as")) {             /* a{sa{sv}} of the namespaces asked for */
            const char *w[16]; int nw = 0, any = 0; uint32_t l = r32(a); size_t end = a->i + l, len0, len1, st0, st1; uint32_t v;
            while (!a->bad && a->i < end && nw < 16) { w[nw] = rstr(a); if (!a->bad) nw++; }
            u32(&b, 0); len0 = b.n - 4; al(&b, 8); st0 = b.n;
            for (i = 0; i < NS;) {
                int j = i, hit = !nw; const char *ns = S[i].ns;
                for (int k = 0; k < nw; k++) if (ns_match(w[k], ns)) hit = 1;
                while (j < NS && S[j].ns == ns) j++;
                if (hit) {
                    al(&b, 8); str(&b, ns); u32(&b, 0); len1 = b.n - 4; al(&b, 8); st1 = b.n;
                    for (int k = i; k < j; k++) { al(&b, 8); str(&b, S[k].key); value(&b, k); }
                    v = (uint32_t)(b.n - st1); memcpy(b.b + len1, &v, 4); any = 1;
                }
                i = j;
            }
            (void)any; v = (uint32_t)(b.n - st0); memcpy(b.b + len0, &v, 4); REPLY("a{sa{sv}}");
        }
    }
    if (!strcmp(iface, "org.freedesktop.DBus.Properties")) {
        const char *of = rstr(a), *p = !strcmp(member, "Get") ? rstr(a) : "version";
        if (!a->bad && !strcmp(of, SET) && !strcmp(p, "version")) {
            if (!strcmp(member, "Get")) { sig(&b, "u"); u32(&b, 2); REPLY("v"); }
            if (!strcmp(member, "GetAll")) { u32(&b, 0); al(&b, 8); size_t st = b.n; str(&b, "version"); sig(&b, "u"); u32(&b, 2); uint32_t v = (uint32_t)(b.n - st); memcpy(b.b, &v, 4); REPLY("a{sv}"); }
        }
        error(ser, from, "org.freedesktop.DBus.Error.InvalidArgs", "No such interface"); return;
    }
    if (!strcmp(iface, "org.freedesktop.DBus.Peer") && !strcmp(member, "Ping")) { if (!quiet) send_msg(2, ser, from, NULL, NULL, NULL, NULL, NULL, NULL); return; }
    if (!strcmp(iface, "org.freedesktop.DBus.Introspectable")) {
        str(&b, "<node><interface name=\"" SET "\"><method name=\"ReadAll\"><arg type=\"as\" direction=\"in\"/><arg type=\"a{sa{sv}}\" direction=\"out\"/></method>"
                "<method name=\"Read\"><arg type=\"s\" direction=\"in\"/><arg type=\"s\" direction=\"in\"/><arg type=\"v\" direction=\"out\"/></method>"
                "<method name=\"ReadOne\"><arg type=\"s\" direction=\"in\"/><arg type=\"s\" direction=\"in\"/><arg type=\"v\" direction=\"out\"/></method>"
                "<signal name=\"SettingChanged\"><arg type=\"s\"/><arg type=\"s\"/><arg type=\"v\"/></signal><property name=\"version\" type=\"u\" access=\"read\"/></interface></node>");
        REPLY("s");
    }
    if (!quiet) error(ser, from, "org.freedesktop.DBus.Error.UnknownMethod", "Not available in Bongo OS");
}
static void changed(int i) { static buf_t b; b.n = 0; str(&b, S[i].ns); str(&b, S[i].key); value(&b, i); send_msg(4, 0, NULL, PATH, SET, "SettingChanged", NULL, "ssv", &b); }

static int bus(void) {                                                     /* unix:path=... or unix:abstract=... */
    const char *a = getenv("DBUS_SESSION_BUS_ADDRESS"), *p; struct sockaddr_un u = {.sun_family = AF_UNIX}; size_t n; int s, abs_ = 0; char t[256], hex[32]; ssize_t r;
    if (!a) return -1;
    if ((p = strstr(a, "unix:path="))) p += 10; else if ((p = strstr(a, "unix:abstract="))) { p += 14; abs_ = 1; } else return -1;
    n = strcspn(p, ",;"); if (n + 2 > sizeof u.sun_path) return -1;
    memcpy(u.sun_path + abs_, p, n); s = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (s < 0 || connect(s, (struct sockaddr *)&u, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + abs_ + n + !abs_))) return -1;
    snprintf(t, sizeof t, "%u", getuid()); n = 0; for (p = t; *p; p++) n += (size_t)snprintf(hex + n, sizeof hex - n, "%02x", *p);
    t[0] = 0; n = 1 + (size_t)snprintf(t + 1, sizeof t - 1, "AUTH EXTERNAL %s\r\n", hex);
    if (write(s, t, n) != (ssize_t)n || (r = read(s, t, sizeof t - 1)) < 3 || memcmp(t, "OK ", 3)) return -1;
    return write(s, "BEGIN\r\n", 7) == 7 ? s : -1;
}
int main(void) {
    static uint8_t in[65536]; size_t n = 0; static buf_t b; int ino; struct pollfd p[2];
    if (access("/usr/lib/xdg-desktop-portal", X_OK) == 0) execl("/usr/lib/xdg-desktop-portal", "xdg-desktop-portal", (char *)NULL);
    if (access("/usr/libexec/xdg-desktop-portal", X_OK) == 0) execl("/usr/libexec/xdg-desktop-portal", "xdg-desktop-portal", (char *)NULL);
    look_read(); if ((fd = bus()) < 0) return 1;
    send_msg(1, 0, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "Hello", NULL, NULL, NULL);
    str(&b, DESK); u32(&b, 4); send_msg(1, 0, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName", NULL, "su", &b);
    ino = inotify_init1(IN_CLOEXEC | IN_NONBLOCK); if (ino >= 0) inotify_add_watch(ino, LOOK, IN_CLOSE_WRITE);
    p[0] = (struct pollfd){fd, POLLIN, 0}; p[1] = (struct pollfd){ino, POLLIN, 0};
    for (;;) {
        if (poll(p, ino >= 0 ? 2 : 1, -1) < 0) { if (errno == EINTR) continue; return 1; }
        if (ino >= 0 && p[1].revents) {
            char e[512]; int d0 = dark, c0 = contrast; unsigned a0 = accent; while (read(ino, e, sizeof e) > 0) ;
            look_read();
            if (d0 != dark) { changed(find(APPEAR, "color-scheme")); changed(find(GNOME, "color-scheme")); changed(find(GNOME, "gtk-theme")); }
            if (a0 != accent) changed(find(APPEAR, "accent-color"));
            if (c0 != contrast) changed(find(APPEAR, "contrast"));
        }
        if (!p[0].revents) continue;
        ssize_t r = read(fd, in + n, sizeof in - n);
        if (r <= 0) return 0;                                              /* the bus is gone, and with it everybody who asked */
        n += (size_t)r;
        for (;;) {
            uint32_t blen, ser, flen; size_t head, all; if (n < 16) break;
            if (in[0] != 'l') return 1;
            memcpy(&blen, in + 4, 4); memcpy(&ser, in + 8, 4); memcpy(&flen, in + 12, 4);
            if (blen > sizeof in || flen > sizeof in) return 1;
            head = (16 + (size_t)flen + 7) & ~(size_t)7; all = head + blen; if (all > sizeof in) return 1;
            if (n < all) break;
            if (in[1] == 1) {
                rd_t h = {in, 16 + flen, 16, 0}, a = {in + head, blen, 0, 0}; const char *iface = "", *member = "", *from = NULL, *sg = "";
                while (!h.bad && h.i < h.n) {
                    int c; const char *t; h.i = (h.i + 7) & ~(size_t)7; if (h.i >= h.n) break;
                    c = h.p[h.i++]; t = rsig(&h);
                    if (*t == 's' || *t == 'o') { const char *v = rstr(&h); if (c == 2) iface = v; else if (c == 3) member = v; else if (c == 7) from = v; }
                    else if (*t == 'g') { const char *v = rsig(&h); if (c == 8) sg = v; }
                    else if (*t == 'u') r32(&h); else break;
                }
                if (!h.bad) call(ser, from, iface, member, sg, &a, in[2] & 1);
            }
            memmove(in, in + all, n - all); n -= all;
        }
    }
}
