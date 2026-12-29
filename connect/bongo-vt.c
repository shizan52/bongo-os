/* bongo-vt - consoles and sockets for programs with windows (bongo-gui).
 *   bongo-vt go N                     console N comes to the front, and nothing is drawn on the way: the picture on the screen (the desktop with the
 *                                     opening window) stays until the program draws its own
 *   bongo-vt text N                   the same as a text console: a script wants to say something
 *   bongo-vt session N SOCKET CMD...  makes the Wayland socket SOCKET, brings console N to the front and becomes CMD (labwc). The socket is there
 *                                     before the compositor is: the desktop and the browser may connect at once and are answered when it is ready.
 *                                     labwc takes it over through gui-socket.so (LD_PRELOAD), its number is in BONGO_WL_FD
 *   bongo-vt x N USER CMD...          the same for X11 programs: display :N (both sockets, descriptors 40 and 41) is there before Xwayland is. USER may use it:
 *                                     the key is in /run/bongo/apps/xN.auth, which USER can read, and XAUTHORITY names it ("-": only root may, without a key).
 *                                     Then CMD. BONGO_X=N says that it worked, 0 that it did not; "session" does it too when nobody has yet (USER: BONGO_X_USER)
 *   Xwayland ...                      (the name by which labwc starts it, WLR_XWAYLAND) the real one, which asks for that key
 * Build (Windows):  python tools/gui/build.py */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/kd.h>
#include <linux/vt.h>
#include <pwd.h>
#include <signal.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/random.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <unistd.h>

static void on_alarm(int s) { (void)s; }
static int go(int n, int mode) {
    char p[24]; int fd, r; struct vt_stat st; struct sigaction sa = {0};
    snprintf(p, sizeof p, "/dev/tty%d", n); fd = open(p, O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (fd < 0) { perror(p); return 1; }
    if (mode == KD_GRAPHICS) {                                                /* a session that ended here before may have left the console to a process that is gone: at the switch the kernel would then go back to text, */
        struct vt_mode m = {.mode = VT_AUTO}; ioctl(fd, VT_SETMODE, &m);      /* and what programs have printed would show for a moment */
        if (write(fd, "\033[H\033[2J\033[3J", 11) < 0) {}
    }
    ioctl(fd, KDSETMODE, mode);
    sa.sa_handler = on_alarm; sigaction(SIGALRM, &sa, NULL);                 /* (no SA_RESTART: the wait below ends) */
    r = ioctl(fd, VT_ACTIVATE, n); alarm(2);
    if (!r) r = ioctl(fd, VT_WAITACTIVE, n);
    alarm(0);
    if (ioctl(fd, VT_GETSTATE, &st) == 0 && st.v_active == n) r = 0;
    close(fd); return r ? 1 : 0;
}
#define XFD 40
static int x_socket(int n, int abstract, int fd) {                           /* a listening socket for display :n */
    struct sockaddr_un a = {.sun_family = AF_UNIX}; int s = socket(AF_UNIX, SOCK_STREAM, 0), k;
    k = snprintf(a.sun_path + abstract, sizeof a.sun_path - 1, "/tmp/.X11-unix/X%d", n) + abstract;
    if (!abstract) unlink(a.sun_path);
    if (s < 0 || bind(s, (struct sockaddr *)&a, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + (size_t)k + !abstract)) || listen(s, 32)) { if (s >= 0) close(s); return -1; }
    if (!abstract) chmod(a.sun_path, 0777);
    if (s != fd) { dup2(s, fd); close(s); }
    return 0;
}
static void x_make(int n, const char *user) {
    char p[64], b[16] = ""; int fd; ssize_t k; pid_t pid; struct passwd *pw = user && *user && strcmp(user, "-") ? getpwnam(user) : NULL;
    if (getenv("BONGO_X") && atoi(getenv("BONGO_X")) == n && fcntl(XFD, F_GETFD) >= 0 && fcntl(XFD + 1, F_GETFD) >= 0) return;      /* made already */
    setenv("BONGO_X", "0", 1);
    if (n < 8 || n > 32 || fcntl(XFD, F_GETFD) >= 0 || fcntl(XFD + 1, F_GETFD) >= 0) return;
    snprintf(p, sizeof p, "/tmp/.X%d-lock", n);
    if ((fd = open(p, O_RDONLY | O_CLOEXEC)) >= 0) { k = read(fd, b, sizeof b - 1); close(fd); if (k > 0 && (pid = (pid_t)atoi(b)) > 1 && kill(pid, 0) == 0) return; unlink(p); }      /* somebody else's */
    if (mkdir("/tmp/.X11-unix", 01777) == 0) chmod("/tmp/.X11-unix", 01777);
    unsetenv("XAUTHORITY"); snprintf(p, sizeof p, "/run/bongo/apps/x%d.auth", n); unlink(p);
    if (pw) {                                                                /* one entry: any address, display n, a new key */
        unsigned char e[64] = {0xFF, 0xFF, 0, 0}, *w = e + 4; const char *nm = "MIT-MAGIC-COOKIE-1"; int l = snprintf(b, sizeof b, "%d", n);
        if (mkdir("/run/bongo/apps", 0750) == 0) { (void)!chown("/run/bongo/apps", 0, pw->pw_gid); chmod("/run/bongo/apps", 02750); }
        *w++ = 0; *w++ = (unsigned char)l; memcpy(w, b, (size_t)l); w += l; *w++ = 0; *w++ = 18; memcpy(w, nm, 18); w += 18; *w++ = 0; *w++ = 16;
        if (getrandom(w, 16, 0) != 16) return;
        w += 16;
        if ((fd = open(p, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600)) < 0) return;
        k = write(fd, e, (size_t)(w - e)); if (fchown(fd, 0, pw->pw_gid) || fchmod(fd, 0640)) k = 0;
        close(fd); if (k != w - e) { unlink(p); return; }
        setenv("XAUTHORITY", p, 1);
    }
    if (x_socket(n, 1, XFD)) return;
    if (x_socket(n, 0, XFD + 1)) { close(XFD); return; }
    snprintf(b, sizeof b, "%d", n); setenv("BONGO_X", b, 1);
    if (getenv("BONGO_X_NOW")) {                                             /* a program that is sure to need it (Windows): one knock on the door, and labwc starts Xwayland as soon as it can */
        struct sockaddr_un a = {.sun_family = AF_UNIX}; int s = socket(AF_UNIX, SOCK_STREAM | SOCK_NONBLOCK, 0), l = snprintf(a.sun_path + 1, sizeof a.sun_path - 1, "/tmp/.X11-unix/X%d", n);
        (void)!connect(s, (struct sockaddr *)&a, (socklen_t)(offsetof(struct sockaddr_un, sun_path) + 1 + (size_t)l)); close(s); unsetenv("BONGO_X_NOW");
    }
}
int main(int c, char **v) {
    int n = c > 2 ? atoi(v[2]) : 0;
    if (c > 1 && !strcmp(v[0], "Xwayland")) {
        const char *key = getenv("XAUTHORITY"); char **a = calloc((size_t)c + 3, sizeof *a); int i;
        for (i = 0; i < c; i++) a[i] = v[i];
        if (key && !strncmp(key, "/run/bongo/apps/x", 17)) { a[i++] = "-auth"; a[i++] = (char *)key; }
        unsetenv("WLR_XWAYLAND"); execv("/usr/bin/Xwayland", a); perror("Xwayland"); return 127;
    }
    if (c == 3 && n > 0 && n < 64 && !strcmp(v[1], "go")) return go(n, KD_GRAPHICS);
    if (c == 3 && n > 0 && n < 64 && !strcmp(v[1], "text")) return go(n, KD_TEXT);
    if (c > 4 && !strcmp(v[1], "x")) { x_make(n, v[3]); execvp(v[4], v + 4); perror(v[4]); return 127; }
    if (c > 4 && !strcmp(v[1], "session")) {
        struct sockaddr_un a = {.sun_family = AF_UNIX}; char num[12]; int s = socket(AF_UNIX, SOCK_STREAM, 0);
        if (strlen(v[3]) >= sizeof a.sun_path || s < 0) { fprintf(stderr, "bongo-vt: no socket\n"); return 1; }
        x_make(n, getenv("BONGO_X_USER"));
        strcpy(a.sun_path, v[3]); unlink(v[3]);
        if (bind(s, (struct sockaddr *)&a, sizeof a) || listen(s, 64)) { perror(v[3]); return 1; }
        snprintf(num, sizeof num, "%d", s); setenv("BONGO_WL_FD", num, 1); setenv("BONGO_WL_NAME", strrchr(v[3], '/') ? strrchr(v[3], '/') + 1 : v[3], 1);
        if (n > 0 && go(n, KD_GRAPHICS)) fprintf(stderr, "bongo-vt: console %d did not come to the front\n", n);
        execvp(v[4], v + 4); perror(v[4]); return 127;
    }
    fprintf(stderr, "usage: bongo-vt go|text N | session N SOCKET CMD... | x N USER CMD...\n"); return 2;
}
