/* gui-socket.so - five small things for labwc.  Only labwc gets it (LD_PRELOAD); the programs it starts do not.
 *  1. labwc uses the Wayland socket that bongo-vt has made already (see there), instead of making its own.
 *  2. No black moment when a program opens (BONGO_HOLD=1): labwc's first pictures are empty, because nobody could draw yet.  Until the desktop has drawn its
 *     taskbar in the new session (it makes the file /run/bongo/gui/drawn-NAME then), the panel goes on showing the picture that was there before: every
 *     "show this frame buffer" for the screen's main plane gets the old frame buffer's number.  It ends after 0.4 s in any case, and at the first refusal.
 *  3. The sockets for X11 programs are there already too (bongo-vt x, descriptors 40 and 41): labwc looks for a free display number, is told that all but ours are
 *     taken, and "binding" its own socket gives it ours.  So a program - Wine above all - can start beside labwc, and knows its screen from the beginning.
 *  4. A Windows program that asks something before it shows its main window ("Privacy ...", "Tip of the day"): that window is switched off while the question is
 *     open, Wine says "takes no keys", and labwc never puts it into the list of windows - the desktop would think that the program has none.  Here it counts as
 *     a window like the others (Wine itself hands the keys on to the question).
 *  5. An X11 or Windows program that makes its window bigger by itself (VLC takes the size of the film) would grow over the edge of the screen, because the window
 *     stood in the middle: it is put into the middle again, or under the top edge if it is too big for that. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>
struct wl_display;
typedef struct { uint32_t prop_id, flags; char name[32]; } prop_t;         /* (the beginning of libdrm's drmModePropertyRes ...) */
typedef struct { uint32_t n_formats; uint32_t *formats; uint32_t plane_id, crtc_id, fb_id; } plane_t;      /* (... and of its drmModePlane) */
static char drawn[160]; static int hold, fd_card = -1, nl, seen; static uint32_t p_fb, plane, old_fb; static double t0;
static struct { uint32_t o, p; uint64_t v; } ln[256];                      /* what labwc has put into the request */
static int x_nr, x_left; static char x_path[40];                           /* the display that is ready, and how many of its two sockets labwc has not got yet */
enum { XFD = 40, NET_WM_WINDOW_TYPE_NORMAL = 13 };
#define REAL(name) static __typeof__(&name) real; if (!real) real = (__typeof__(&name))dlsym(RTLD_NEXT, #name)
#define LIB(name, type) static __typeof__(type) name; if (!name) name = (type)dlsym(RTLD_DEFAULT, #name)
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return (double)t.tv_sec * 1000 + (double)t.tv_nsec / 1e6; }

__attribute__((constructor)) static void start(void) {
    const char *h = getenv("BONGO_HOLD"), *n = getenv("BONGO_WL_NAME");
    if (h && *h == '1' && n && strlen(n) < 60 && !strchr(n, '/')) { hold = 1; snprintf(drawn, sizeof drawn, "/run/bongo/gui/drawn-%s", n); unlink(drawn); }
    if ((n = getenv("BONGO_X")) && atoi(n) > 0 && fcntl(XFD, F_GETFD) >= 0 && fcntl(XFD + 1, F_GETFD) >= 0) {
        x_nr = atoi(n); x_left = 2; snprintf(x_path, sizeof x_path, "/tmp/.X11-unix/X%d", x_nr); fcntl(XFD, F_SETFD, FD_CLOEXEC); fcntl(XFD + 1, F_SETFD, FD_CLOEXEC);
    }
    unsetenv("LD_PRELOAD"); unsetenv("BONGO_HOLD"); unsetenv("BONGO_X"); unsetenv("BONGO_X_USER");
}
/* (the window library: for (display = 0 .. 32) { open("/tmp/.X%d-lock", new); unlink + bind + listen for the socket without a file and the one with a file }) */
static int x_other(const char *p) { int n; return x_left > 0 && p && !strncmp(p, "/tmp/.X", 7) && sscanf(p + 7, "%d-lock", &n) == 1 && n != x_nr; }
int open64(const char *p, int fl, ...) {
    REAL(open64); int m = 0;
    if (fl & (O_CREAT | O_TMPFILE)) { va_list a; va_start(a, fl); m = va_arg(a, int); va_end(a); }
    if (x_other(p)) { errno = fl & O_CREAT ? EEXIST : ENOENT; return -1; }
    return real(p, fl, m);
}
int open(const char *p, int fl, ...) {
    REAL(open); int m = 0;
    if (fl & (O_CREAT | O_TMPFILE)) { va_list a; va_start(a, fl); m = va_arg(a, int); va_end(a); }
    if (x_other(p)) { errno = fl & O_CREAT ? EEXIST : ENOENT; return -1; }
    return real(p, fl, m);
}
int unlink(const char *p) { REAL(unlink); return x_left > 0 && !strcmp(p, x_path) ? 0 : real(p); }
int bind(int fd, const struct sockaddr *a, socklen_t len) {
    REAL(bind); const struct sockaddr_un *u = (const struct sockaddr_un *)a; size_t n = strlen(x_path);
    if (x_left > 0 && a && a->sa_family == AF_UNIX && len > offsetof(struct sockaddr_un, sun_path) + n) {
        int file = u->sun_path[0] != 0;
        if (!memcmp(u->sun_path + !file, x_path, n) && (file ? u->sun_path[n] == 0 : len == offsetof(struct sockaddr_un, sun_path) + 1 + n || u->sun_path[1 + n] == 0) && fcntl(XFD + file, F_GETFD) >= 0) {
            if (dup3(XFD + file, fd, O_CLOEXEC) < 0) return -1;
            close(XFD + file); x_left--; return 0;
        }
    }
    return real(fd, a, len);
}
const char *wl_display_add_socket_auto(struct wl_display *d) {
    static const char *(*own)(struct wl_display *); const char *e = getenv("BONGO_WL_FD"), *name = getenv("BONGO_WL_NAME"); int fd = e ? atoi(e) : -1;
    if (fd > 2 && name) {
        static char keep[108]; int i = 0; for (; name[i] && i < 107; i++) keep[i] = name[i]; keep[i] = 0;
        fcntl(fd, F_SETFD, FD_CLOEXEC); unsetenv("BONGO_WL_FD"); unsetenv("BONGO_WL_NAME");
        int (*add)(struct wl_display *, int) = (int (*)(struct wl_display *, int))dlsym(RTLD_DEFAULT, "wl_display_add_socket_fd");
        if (add && !add(d, fd)) return keep;
    }
    if (!own) own = (const char *(*)(struct wl_display *))dlsym(RTLD_NEXT, "wl_display_add_socket_auto");
    return own ? own(d) : NULL;
}
prop_t *drmModeGetProperty(int fd, uint32_t id) {                          /* labwc asks for the names at its start: which number is "FB_ID"? */
    REAL(drmModeGetProperty); prop_t *p = real(fd, id);
    if (hold && p && !strcmp(p->name, "FB_ID")) { p_fb = id; fd_card = fd; }
    return p;
}
/* the request as it goes to the kernel: does it put a new picture on the main plane while it is still too early for that?  Then the old one follows, and libdrm keeps the later value */
static uint32_t too_early(void) {
    uint32_t o = 0;
    for (int i = 0; i < nl && !o; i++) if (ln[i].p == p_fb && ln[i].v)
        for (int k = 0; k < nl; k++) if (ln[k].o == ln[i].o && ln[k].v >= 640u << 16 && ln[k].v >> 32 == 0) o = ln[i].o;      /* (its width, 16.16: the mouse pointer's plane is smaller) */
    if (!o) return 0;
    if (!old_fb) {
        LIB(drmModeGetPlane, plane_t *(*)(int, uint32_t)); LIB(drmModeFreePlane, void (*)(plane_t *));
        plane_t *p = drmModeGetPlane && drmModeFreePlane && fd_card >= 0 ? drmModeGetPlane(fd_card, o) : NULL;
        if (p) { old_fb = p->fb_id; drmModeFreePlane(p); }
        if (!old_fb) { hold = 0; return 0; }
        plane = o; t0 = now();
    }
    if (o != plane) return 0;
    if (now() - t0 > 400 || (access(drawn, F_OK) == 0 && seen++ > 0)) { hold = 0; return 0; }      /* (the first look may be a moment before labwc has read what the desktop drew: one picture more) */
    return o;
}
int drmModeAtomicAddProperty(void *req, uint32_t obj, uint32_t prop, uint64_t val) {
    REAL(drmModeAtomicAddProperty); LIB(drmModeAtomicGetCursor, int (*)(void *));
    if (hold && p_fb && drmModeAtomicGetCursor) {
        if (drmModeAtomicGetCursor(req) == 0) nl = 0;
        if (nl == 256) hold = 0; else { ln[nl].o = obj; ln[nl].p = prop; ln[nl].v = val; nl++; }
    }
    return real(req, obj, prop, val);
}
int drmModeAtomicCommit(int fd, void *req, uint32_t flags, void *data) {
    REAL(drmModeAtomicCommit); LIB(drmModeAtomicGetCursor, int (*)(void *)); LIB(drmModeAtomicSetCursor, void (*)(void *, int)); static __typeof__(&drmModeAtomicAddProperty) add;
    uint32_t o; int c, r;
    if (!add) add = (__typeof__(add))dlsym(RTLD_NEXT, "drmModeAtomicAddProperty");
    if (!hold || !p_fb || !add || !drmModeAtomicGetCursor || !drmModeAtomicSetCursor || !(o = too_early())) return real(fd, req, flags, data);
    c = drmModeAtomicGetCursor(req);
    if (add(req, o, p_fb, old_fb) >= 0 && !(r = real(fd, req, flags, data))) { drmModeAtomicSetCursor(req, c); return 0; }
    drmModeAtomicSetCursor(req, c); hold = 0;                              /* refused with the old picture: exactly what labwc wanted, and no more of this */
    return real(fd, req, flags, data);
}

typedef struct { int x, y, w, h; } box_t;
static box_t work;                                                         /* the screen without the taskbar, as labwc knows it */
static int v20(void) {                                                     /* the structs below are those of wlroots 0.20 */
    LIB(wlr_version_get_major, int (*)(void)); LIB(wlr_version_get_minor, int (*)(void));
    return wlr_version_get_major && wlr_version_get_minor && wlr_version_get_major() == 0 && wlr_version_get_minor() == 20;
}
void wlr_xwayland_set_workareas(void *xw, const box_t *a, size_t n) { REAL(wlr_xwayland_set_workareas); if (n > 0 && a) work = a[0]; real(xw, a, n); }
typedef struct {                                                           /* the beginning of wlroots 0.20's struct wlr_xwayland_surface */
    uint32_t window_id; void *xwm; uint32_t surface_id; uint64_t serial; void *link[6], *surface, *addon[4]; int16_t x, y; uint16_t w, h; _Bool over; float opacity;
    char *title, *class;
} xsurf_t;
int wlr_xwayland_surface_icccm_input_model(const xsurf_t *s) {             /* 0: it takes no keys, 1: it does */
    REAL(wlr_xwayland_surface_icccm_input_model); size_t n; int m = real(s);
    if (m || !v20()) return m;
    LIB(wlr_xwayland_surface_has_window_type, _Bool (*)(const xsurf_t *, int));
    if (s->over || !s->class || (n = strlen(s->class)) < 5 || strcasecmp(s->class + n - 4, ".exe") || !s->title || !s->title[0]) return m;
    return wlr_xwayland_surface_has_window_type && wlr_xwayland_surface_has_window_type(s, NET_WM_WINDOW_TYPE_NORMAL) ? 1 : m;
}
typedef struct { xsurf_t *s; int16_t x, y; uint16_t w, h, mask; } xconf_t;                     /* struct wlr_xwayland_surface_configure_event: "I want to be there, this big" */
enum { AT_CONFIGURE = 336, TITLE = 32, WANT_X = 1, WANT_Y = 2, WANT_W = 4, WANT_H = 8 };        /* (offsetof(struct wlr_xwayland_surface, events.request_configure)) */
void wl_signal_emit_mutable(void *signal, void *data) {
    REAL(wl_signal_emit_mutable); static int ok = -1; xconf_t *e = data;
    if (work.w > 0 && data && (ok < 0 ? (ok = v20()) : ok) && (char *)signal == (char *)e->s + AT_CONFIGURE && !e->s->over && (e->mask & (WANT_W | WANT_H)) && !(e->mask & (WANT_X | WANT_Y)) &&
        (e->x + e->w > work.x + work.w || e->y + e->h > work.y + work.h)) {
        int x = work.x + (work.w - e->w) / 2, y = work.y + TITLE + (work.h - TITLE - e->h) / 2;
        e->x = (int16_t)(x < work.x ? work.x : x); e->y = (int16_t)(y < work.y + TITLE ? work.y + TITLE : y); e->mask |= WANT_X | WANT_Y;
    }
    real(signal, data);
}
