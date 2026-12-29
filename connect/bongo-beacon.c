/* bongo-beacon: the laptop's small door on the home network, about 100 kB while it waits.
 *   UDP 24801   "BONGO?"  ->  "BONGO! <name> <version> <ssh port> <id>"          (id: which laptop this is, the same after every start)
 *   TCP 24801   pairing from Bongo Link, and a web page to download Bongo Link from this laptop: bongo-door is started for each visitor
 * Only computers of the home network (private addresses) are answered.  Switch: Settings > Bongo Link, `bongo switch beacon off`. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define DOOR "/usr/libexec/bongo/bongo-door"
static int home_net(uint32_t a) {              /* host order */
    return a >> 24 == 10 || a >> 24 == 127 || a >> 20 == 0xAC1 || a >> 16 == 0xC0A8 || a >> 16 == 0xA9FE || a >> 22 == 0x191;     /* 10/8 127/8 172.16/12 192.168/16 169.254/16 100.64/10 */
}
static void line(const char *p, char *o, size_t n) { FILE *f = fopen(p, "r"); if (f) { if (fgets(o, (int)n, f)) o[strcspn(o, "\r\n")] = 0; fclose(f); } }
static void ident(char *o) {                   /* from the laptop's public SSH key: FNV-1a, 64 bits */
    char k[900] = ""; uint64_t h = 1469598103934665603ull; char *b;
    line("/etc/ssh/ssh_host_ed25519_key.pub", k, sizeof k); b = strchr(k, ' '); if (!b) { strcpy(o, "-"); return; }
    for (b++; *b && *b != ' '; b++) h = (h ^ (unsigned char)*b) * 1099511628211ull;
    sprintf(o, "%016llx", (unsigned long long)h);
}
static int sock(int type) {
    struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(24801)}; int one = 1, s = socket(AF_INET, type | SOCK_CLOEXEC, 0);
    if (s < 0) return -1;
    setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    if (bind(s, (struct sockaddr *)&a, sizeof a) < 0) { close(s); return -1; }
    return s;
}
int main(int argc, char **argv) {
    int u = sock(SOCK_DGRAM), t = sock(SOCK_STREAM), kids = 0; time_t win = 0; int inwin = 0;
    if (u < 0) return 2;
    if (t >= 0 && listen(t, 8) < 0) { close(t); t = -1; }
    if (!(argc > 1 && !strcmp(argv[1], "-f"))) { if (fork() > 0) return 0; setsid(); }
    for (;;) {
        struct pollfd p[2] = {{.fd = u, .events = POLLIN}, {.fd = t, .events = POLLIN}}; struct sockaddr_in from; socklen_t fl = sizeof from;
        int r = poll(p, 2, kids ? 2000 : -1);
        while (kids && waitpid(-1, NULL, WNOHANG) > 0) kids--;
        if (r <= 0) continue;
        if (p[0].revents) {
            char b[64], host[65] = "bongo", ver[32] = "0", id[24], o[200]; ssize_t n = recvfrom(u, b, sizeof b - 1, 0, (struct sockaddr *)&from, &fl);
            if (n >= 6 && !strncmp(b, "BONGO?", 6) && home_net(ntohl(from.sin_addr.s_addr))) {
                gethostname(host, sizeof host - 1); line("/etc/bongo/version", ver, sizeof ver); ident(id);
                int m = snprintf(o, sizeof o, "BONGO! %s %s 22 %s\n", host, ver, id); sendto(u, o, (size_t)m, 0, (struct sockaddr *)&from, fl);
            }
        }
        if (p[1].revents) {
            int c = accept4(t, (struct sockaddr *)&from, (fl = sizeof from, &fl), SOCK_CLOEXEC); time_t now = time(NULL); struct timeval tv = {20, 0};
            if (c < 0) { if (errno == EMFILE) sleep(1); continue; }
            if (now - win > 10) { win = now; inwin = 0; }
            if (!home_net(ntohl(from.sin_addr.s_addr)) || kids >= 6 || ++inwin > 60) { close(c); continue; }
            setsockopt(c, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv); setsockopt(c, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
            pid_t k = fork();
            if (k == 0) {
                char ip[INET_ADDRSTRLEN]; int nul = open("/dev/null", O_RDWR); inet_ntop(AF_INET, &from.sin_addr, ip, sizeof ip);
                dup2(c, 0); dup2(c, 1); dup2(nul, 2); execl(DOOR, DOOR, ip, (char *)NULL); _exit(127);
            }
            close(c); if (k > 0) kids++;
        }
    }
}
