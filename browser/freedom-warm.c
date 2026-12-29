/* freedom-warm - makes the first start of Freedom after switching on as quick as the next ones.
 *   freedom-warm record LIST PID...   writes down which parts of which program files these processes really use (about 260 of 700 MB)
 *   freedom-warm read [-idle] LIST    reads those parts from the disk into the file cache, if they are not there yet
 * The file cache is memory that nobody else needs at the moment: Linux gives it back at once when a program asks for memory.
 * bongo-home calls "read -idle" when the desktop has been quiet for a moment after the start; bongo-freedom calls "read" when it
 * is opened before that, and "record" once after the browser was installed or updated. Runs as root, ends by itself.
 * Build (Windows):  tools\zig\zig.exe cc -target x86_64-linux-gnu -Os -s -lpthread tools\freedom\freedom-warm.c -o arch\overlay\usr\libexec\bongo\freedom-warm */
#define _GNU_SOURCE
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

#define PG 4096ul
#define CHUNK (64 * PG)                                                 /* read in pieces of 256 KB */
#define GAP 16                                                          /* pages: smaller holes are read too */
#define MAXF 400
static struct { char *path; uint8_t *used; size_t pages; } F[MAXF]; static int nf;

static int file_of(const char *path) {
    struct stat st;
    for (int i = 0; i < nf; i++) if (!strcmp(F[i].path, path)) return i;
    if (nf == MAXF || stat(path, &st) || !S_ISREG(st.st_mode) || !st.st_size) return -1;
    F[nf].pages = (size_t)(st.st_size + PG - 1) / PG; F[nf].used = calloc(F[nf].pages, 1); F[nf].path = strdup(path);
    return F[nf].used && F[nf].path ? nf++ : -1;
}
static void add_process(const char *pid) {
    char p[64], ln[1024], path[900]; FILE *m; int pm;
    snprintf(p, sizeof p, "/proc/%.20s/maps", pid); m = fopen(p, "r"); if (!m) return;
    snprintf(p, sizeof p, "/proc/%.20s/pagemap", pid); pm = open(p, O_RDONLY | O_CLOEXEC);
    while (pm >= 0 && fgets(ln, sizeof ln, m)) {
        unsigned long a, b, off; int k; uint64_t e[512];
        path[0] = 0;
        if (sscanf(ln, "%lx-%lx %*s %lx %*s %*s %899[^\n]", &a, &b, &off, path) < 4 || strncmp(path, "/usr/", 5) || strstr(path, " (deleted)") || (k = file_of(path)) < 0) continue;
        for (unsigned long v = a; v < b;) {
            size_t want = (b - v) / PG; ssize_t r; if (want > 512) want = 512;
            r = pread(pm, e, want * 8, (off_t)(v / PG * 8)); if (r < 8) break;
            for (ssize_t i = 0; i < r / 8; i++) {
                size_t pg = (off + (v - a)) / PG + (size_t)i;
                if ((e[i] >> 63 & 1) && (e[i] >> 61 & 1) && pg < F[k].pages) F[k].used[pg] = 1;      /* there, and a page of the file (not a changed copy) */
            }
            v += (size_t)(r / 8) * PG;
        }
    }
    if (pm >= 0) close(pm);
    fclose(m);
}
static int record(const char *out, char **pid) {
    char tmp[600]; FILE *f; size_t sum = 0;
    for (; *pid; pid++) add_process(*pid);
    snprintf(tmp, sizeof tmp, "%s.new", out); f = fopen(tmp, "w"); if (!f) { perror(tmp); return 1; }
    for (int i = 0; i < nf; i++) for (size_t p = 0; p < F[i].pages;) {
        size_t s, last;
        if (!F[i].used[p]) { p++; continue; }
        for (s = last = p; p < F[i].pages && p - last <= GAP; p++) if (F[i].used[p]) last = p;
        fprintf(f, "%zu %zu %s\n", s, last - s + 1, F[i].path); sum += last - s + 1; p = last + 1;
    }
    if (fclose(f) || !sum || rename(tmp, out)) { unlink(tmp); return 1; }
    printf("%zu MB of %d files\n", sum * PG >> 20, nf);
    return 0;
}
static long available_mb(void) {
    FILE *f = fopen("/proc/meminfo", "r"); char ln[128]; long kb = 0;
    while (f && fgets(ln, sizeof ln, f)) if (sscanf(ln, "MemAvailable: %ld", &kb) == 1) break;
    if (f) fclose(f);
    return kb / 1024;
}
/* the pieces that are missing, read by several threads: a solid state disk answers four questions at once a good deal quicker than one after the other (289 MB: 1.3 s instead of 2.0 s) */
static struct { int file; size_t off, len; } *P; static size_t np, next_p, got; static char (*names)[900]; static int nn;
static pthread_mutex_t mx = PTHREAD_MUTEX_INITIALIZER;
static void *reader(void *a) {
    char *buf = malloc(CHUNK); int fd = -1, cur = -1; (void)a;
    while (buf) {
        size_t i; ssize_t r;
        pthread_mutex_lock(&mx); i = next_p++; pthread_mutex_unlock(&mx);
        if (i >= np) break;
        if (P[i].file != cur) { if (fd >= 0) close(fd); cur = P[i].file; fd = open(names[cur], O_RDONLY | O_CLOEXEC); }
        r = fd >= 0 ? pread(fd, buf, P[i].len, (off_t)P[i].off) : 0;
        if (r > 0) { pthread_mutex_lock(&mx); got += (size_t)r; pthread_mutex_unlock(&mx); }
    }
    if (fd >= 0) close(fd);
    free(buf); return NULL;
}
static int warm(const char *list, int threads) {
    char ln[1024], path[900]; int fd = -1; size_t cap = 0; FILE *f = fopen(list, "r"); pthread_t t[8]; int nt = 0;
    if (!f || available_mb() < 900 || !(names = calloc(MAXF, sizeof *names))) return 1;      /* (little memory left: others need it more) */
    while (fgets(ln, sizeof ln, f)) {
        size_t s, n, off, end; unsigned char *vec; void *map; struct stat st;
        if (sscanf(ln, "%zu %zu %899[^\n]", &s, &n, path) != 3) continue;
        if (!nn || strcmp(path, names[nn - 1])) { if (nn == MAXF) break; if (fd >= 0) close(fd); fd = open(path, O_RDONLY | O_CLOEXEC); snprintf(names[nn++], sizeof names[0], "%s", path); }
        if (fd < 0 || fstat(fd, &st)) continue;
        off = s * PG; end = off + n * PG; if (end > (size_t)st.st_size) end = (size_t)st.st_size;
        if (off >= end) continue;
        map = mmap(NULL, end - off, PROT_READ, MAP_SHARED, fd, (off_t)off); vec = calloc((end - off) / PG + 1, 1);
        if (map != MAP_FAILED && vec && !mincore(map, end - off, vec)) for (size_t o = off; o < end; o += CHUNK) {
            size_t L = end - o < CHUNK ? end - o : CHUNK, i;
            for (i = 0; i < (L + PG - 1) / PG; i++) if (!(vec[(o - off) / PG + i] & 1)) break;
            if (i == (L + PG - 1) / PG) continue;                         /* all of it is in memory already */
            if (np == cap) { void *q = realloc(P, (cap = cap ? cap * 2 : 512) * sizeof *P); if (!q) return 1; P = q; }
            P[np].file = nn - 1; P[np].off = o; P[np++].len = L;
        }
        if (map != MAP_FAILED) munmap(map, end - off);
        free(vec);
    }
    if (np) { while (nt < threads - 1 && !pthread_create(&t[nt], NULL, reader, NULL)) nt++; reader(NULL); while (nt) pthread_join(t[--nt], NULL); }
    printf("%zu MB read\n", got >> 20);
    return 0;
}
int main(int c, char **v) {
    if (c > 3 && !strcmp(v[1], "record")) return record(v[2], v + 3);
    if (c == 4 && !strcmp(v[1], "read") && !strcmp(v[2], "-idle")) { syscall(SYS_ioprio_set, 1, 0, 3 << 13); (void)!nice(19); return warm(v[3], 1); }
    if (c == 3 && !strcmp(v[1], "read")) return warm(v[2], 4);
    fprintf(stderr, "freedom-warm record LIST PID... | read [-idle] LIST\n"); return 2;
}
