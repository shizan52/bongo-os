/* freedom-pipe SOCKET PROGRAM [ARGS] - starts the browser with its remote control on a pipe (--remote-debugging-pipe: orders on fd 3, answers on fd 4) instead of
 * a network port, and passes on what root says at SOCKET.  Bongo AI reads and uses pages this way (usr/lib/bongo/bongo_web.py); no website, no other user and
 * no other computer can reach it.  One customer at a time.  What he leaves attached is detached for him, so that the pages run undisturbed afterwards. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

static char ses[32][72]; static int nses, seq = 900000000;
static int put(int fd, const char *p, size_t n) { while (n) { ssize_t w = write(fd, p, n); if (w < 0) { if (errno == EINTR) continue; return -1; } p += w; n -= (size_t)w; } return 0; }
static void seen(const char *b, size_t n) {                               /* "Target.attachedToTarget" with "sessionId":"..." in the browser's words */
    static char t[400]; static size_t k;                                  /* the head of the message that is coming in */
    for (size_t i = 0; i < n; i++) {
        if (b[i]) { if (k < sizeof t - 1) t[k++] = b[i]; continue; }
        t[k] = 0; k = 0;
        if (strstr(t, "\"Target.attachedToTarget\"")) {
            char *s = strstr(t, "\"sessionId\":\""), *e; if (!s) continue;
            s += 13; if (!(e = strchr(s, '"')) || e - s > 70) continue;
            *e = 0; if (nses < 32) strcpy(ses[nses++], s);
        }
    }
}
static void relay(const char *path, int in, int out) {
    struct sockaddr_un a = {.sun_family = AF_UNIX}; int ls = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0), c = -1; static char b[65536];
    snprintf(a.sun_path, sizeof a.sun_path, "%s", path); unlink(path); umask(0077);
    if (ls < 0 || bind(ls, (struct sockaddr *)&a, sizeof a) || listen(ls, 2)) { close(ls); ls = -1; }
    for (;;) {
        struct pollfd p[3] = {{out, POLLIN, 0}, {ls, POLLIN, 0}, {c, POLLIN, 0}}; ssize_t n;
        if (poll(p, 3, -1) < 0) { if (errno == EINTR) continue; break; }
        if (p[0].revents) {
            if ((n = read(out, b, sizeof b)) <= 0) break;                 /* the browser has ended */
            seen(b, (size_t)n); if (c >= 0 && put(c, b, (size_t)n)) { p[2].revents = 0; shutdown(c, SHUT_RDWR); }
        }
        if (c >= 0 && p[2].revents) {
            if ((n = read(c, b, sizeof b)) > 0) { if (put(in, b, (size_t)n)) break; }
            else {
                close(c); c = -1;
                for (int i = 0; i < nses; i++) { char m[200]; int L = snprintf(m, sizeof m, "{\"id\":%d,\"method\":\"Target.detachFromTarget\",\"params\":{\"sessionId\":\"%s\"}}", seq++, ses[i]); if (put(in, m, (size_t)L + 1)) break; }
                nses = 0;
            }
        }
        if (ls >= 0 && p[1].revents) {
            struct ucred u; socklen_t L = sizeof u; int s = accept4(ls, NULL, NULL, SOCK_CLOEXEC);
            if (s >= 0 && (c >= 0 || getsockopt(s, SOL_SOCKET, SO_PEERCRED, &u, &L) || u.uid != 0)) close(s); else if (s >= 0) c = s;
        }
    }
    unlink(path); _exit(0);
}
int main(int n, char **v) {
    int in[2], out[2]; pid_t k;
    if (n < 3) return 2;
    if (pipe2(in, O_CLOEXEC) || pipe2(out, O_CLOEXEC)) goto plain;
    k = fork();
    if (k == 0) {                                                         /* the relay: nobody's child, so that the browser never has to wait for it */
        if (fork()) _exit(0);
        for (int i = 0; i < 256; i++) if (i != in[1] && i != out[0] && i > 2) close(i);
        setsid(); signal(SIGPIPE, SIG_IGN); signal(SIGINT, SIG_IGN); signal(SIGHUP, SIG_IGN); relay(v[1], in[1], out[0]);
    }
    if (k > 0) waitpid(k, NULL, 0);
    { int r = fcntl(in[0], F_DUPFD, 20), w = fcntl(out[1], F_DUPFD, 20), keep = fcntl(in[1], F_DUPFD, 20);      /* keep: the browser would end itself if its order pipe ever closed */
      if (k < 0 || r < 0 || w < 0 || keep < 0 || dup2(r, 3) < 0 || dup2(w, 4) < 0) goto plain;
      close(r); close(w); }
    { char **a = calloc((size_t)n + 3, sizeof *a); int j = 0; if (!a) goto plain;
      /* With this pipe the engine tells every website "I am driven by a program" (navigator.webdriver) all the time, also while the owner browses by hand:
       * robot questions everywhere.  So that is off here, and bongo_web.py switches it on for the tab in which the AI presses or writes something. */
      a[j++] = v[2]; a[j++] = "--remote-debugging-pipe"; a[j++] = "--disable-blink-features=AutomationControlled"; for (int i = 3; i < n; i++) a[j++] = v[i];
      execv(v[2], a); }
plain:
    execv(v[2], v + 2); return 127;
}
