/* freedom-tornet - the Tor window's cage: runs a program that has no network at all except Tor.
 *   freedom-tornet /path/of/tor.socket PROGRAM [ARGS...]
 * The program gets a network namespace of its own (made without root rights, in a user namespace): no Wi-Fi, no DNS, nothing but its
 * own 127.0.0.1. There, port 9050 is Tor: every connection is passed on to Tor's socket file. So nothing can go around Tor - not
 * a name lookup, not WebRTC, not a mistake in the browser's proxy settings: without Tor there is simply no way out.
 * Ends with the program (and with its exit code).
 * Build (Windows):  tools\zig\zig.exe cc -target x86_64-linux-gnu -Os -s tools\freedom\freedom-tornet.c -o arch\overlay\usr\libexec\bongo\freedom-tornet */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <net/if.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/wait.h>
#include <unistd.h>

static const char *tor;
typedef struct { int fd[2]; int left; pthread_mutex_t m; } pair_t;       /* the program's end, Tor's end */
typedef struct { pair_t *p; int from; } dir_t;

static void die(const char *what) { fprintf(stderr, "freedom-tornet: %s: %s\n", what, strerror(errno)); exit(1); }
static void put(const char *path, const char *text) {
    int fd = open(path, O_WRONLY | O_CLOEXEC);
    if (fd < 0 || write(fd, text, strlen(text)) < 0) die(path);
    close(fd);
}
static void *pump(void *a) {                                            /* one direction of one connection */
    dir_t *d = a; pair_t *p = d->p; int in = p->fd[d->from], out = p->fd[!d->from], last; char b[16384]; ssize_t n;
    while ((n = read(in, b, sizeof b)) > 0 || (n < 0 && errno == EINTR)) {
        ssize_t o = 0, w;
        while (o < n) { w = write(out, b + o, (size_t)(n - o)); if (w < 0 && errno == EINTR) continue; if (w <= 0) goto end; o += w; }
    }
end:
    shutdown(out, SHUT_WR); if (n > 0) shutdown(in, SHUT_RD);
    pthread_mutex_lock(&p->m); last = --p->left == 0; pthread_mutex_unlock(&p->m);
    if (last) { close(p->fd[0]); close(p->fd[1]); free(p); }
    free(d);
    return NULL;
}
static void serve(int l, pthread_attr_t *at) {
    struct sockaddr_un sa; int c = accept4(l, NULL, NULL, SOCK_CLOEXEC), t; pair_t *p;
    if (c < 0) return;
    memset(&sa, 0, sizeof sa); sa.sun_family = AF_UNIX; snprintf(sa.sun_path, sizeof sa.sun_path, "%s", tor);
    t = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (t < 0 || connect(t, (struct sockaddr *)&sa, sizeof sa) < 0) { if (t >= 0) close(t); close(c); return; }
    p = calloc(1, sizeof *p); p->fd[0] = c; p->fd[1] = t; p->left = 2; pthread_mutex_init(&p->m, NULL);
    for (int i = 0; i < 2; i++) {
        pthread_t th; dir_t *d = malloc(sizeof *d); d->p = p; d->from = i;
        if (pthread_create(&th, at, pump, d)) { shutdown(c, SHUT_RDWR); shutdown(t, SHUT_RDWR); pthread_mutex_lock(&p->m); p->left--; pthread_mutex_unlock(&p->m); free(d); }
    }
}
static pid_t child;
static void on_term(int s) { if (child > 0) kill(child, s); }
int main(int argc, char **argv) {
    char m[64]; uid_t u = getuid(); gid_t g = getgid(); struct ifreq r; struct sockaddr_in a; int s, l, on = 1, st; pthread_attr_t at; sigset_t set, old;
    if (argc < 3) { fprintf(stderr, "use: freedom-tornet /path/of/tor.socket PROGRAM [ARGS...]\n"); return 2; }
    tor = argv[1];
    if (unshare(CLONE_NEWUSER | CLONE_NEWNET)) die("no network namespace");
    put("/proc/self/setgroups", "deny"); snprintf(m, sizeof m, "%u %u 1", u, u); put("/proc/self/uid_map", m); snprintf(m, sizeof m, "%u %u 1", g, g); put("/proc/self/gid_map", m);
    memset(&r, 0, sizeof r); strcpy(r.ifr_name, "lo"); s = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0);
    if (s < 0 || ioctl(s, SIOCGIFFLAGS, &r)) die("lo");
    r.ifr_flags |= IFF_UP; if (ioctl(s, SIOCSIFFLAGS, &r)) die("lo up");
    close(s);
    l = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0); setsockopt(l, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
    memset(&a, 0, sizeof a); a.sin_family = AF_INET; a.sin_port = htons(9050); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (l < 0 || bind(l, (struct sockaddr *)&a, sizeof a) || listen(l, 128)) die("port 9050");
    signal(SIGPIPE, SIG_IGN); signal(SIGTERM, on_term); signal(SIGINT, on_term); signal(SIGHUP, on_term);
    sigemptyset(&set); sigaddset(&set, SIGCHLD); sigprocmask(SIG_BLOCK, &set, &old);
    child = fork();
    if (child < 0) die("fork");
    if (!child) { signal(SIGPIPE, SIG_DFL); sigprocmask(SIG_SETMASK, &old, NULL); execvp(argv[2], argv + 2); die(argv[2]); }
    pthread_attr_init(&at); pthread_attr_setstacksize(&at, 65536); pthread_attr_setdetachstate(&at, PTHREAD_CREATE_DETACHED);
    for (;;) {
        fd_set f; struct timeval tv = {1, 0}; FD_ZERO(&f); FD_SET(l, &f);
        if (select(l + 1, &f, NULL, NULL, &tv) > 0) serve(l, &at);
        if (waitpid(child, &st, WNOHANG) == child) return WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st);
    }
}
