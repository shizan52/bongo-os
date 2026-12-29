/* ai-map.so - (LD_PRELOAD for llama-server) loads a chat model without reading what is not needed yet.
 * A model file is mapped into memory and the engine asks for all of it at once.  In Gemma's small models more than half of the file is one table
 * (per_layer_token_embd.weight: a line of 7 KB for every one of 262,144 word pieces), of which a chat needs a few hundred lines.  Reading it all took
 * ten seconds of this laptop's disk and pushed 1.9 GB of other programs' files out of the memory.  Here the table is left on the disk (its lines come one by
 * one when a word needs them) and the rest is read in one go, in the order of the file.  Built by tools/ai/build.py. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <unistd.h>

#define BIG (300ul << 20)
static struct { char *p; size_t n; uint64_t a, b; int fd; } m;             /* the model's mapping; a ... b: the table */

static void *sys_mmap(void *a, size_t n, int prot, int fl, int fd, off_t off) { return (void *)syscall(SYS_mmap, a, n, prot, fl, fd, off); }

/* the place of the table, from the head of the GGUF file */
static const unsigned char *q, *qe;
static uint64_t num(int k) { uint64_t v = 0; if (q + k > qe) { q = qe; return 0; } memcpy(&v, q, (size_t)k); q += k; return v; }
static void skip(uint64_t n) { if (n > (uint64_t)(qe - q)) q = qe; else q += n; }
static void value(uint32_t t) {
    static const unsigned char w[13] = {1, 1, 2, 2, 4, 4, 4, 1, 0, 0, 8, 8, 8};
    if (t == 8) skip(num(8));
    else if (t == 9) { uint32_t et = (uint32_t)num(4); uint64_t n = num(8); if (et == 8) { while (n-- && q < qe) skip(num(8)); } else if (et < 13) skip(n * w[et]); else q = qe; }
    else if (t < 13) skip(w[t]); else q = qe;
}
static int table(void) {
    uint64_t nt, nk, off = 0, next = UINT64_MAX, align = 32, base; const unsigned char *t0; int have = 0;
    q = (const unsigned char *)m.p; qe = q + m.n;
    if (memcmp(q, "GGUF", 4)) return 0;
    q += 8; nt = num(8); nk = num(8);
    if (nt > 100000 || nk > 100000) return 0;
    while (nk-- && q < qe) {
        uint64_t L = num(8); const char *k = (const char *)q; uint32_t t; skip(L); t = (uint32_t)num(4);
        if (L == 17 && t == 4 && !memcmp(k, "general.alignment", 17)) { align = num(4); if (!align) return 0; } else value(t);
    }
    t0 = q;
    for (int pass = 0; pass < 2; pass++) {                                /* first where it begins, then what comes after it */
        q = t0;
        for (uint64_t i = 0; i < nt && q < qe; i++) {
            uint64_t L = num(8), o; const char *k = (const char *)q; uint32_t d; skip(L); d = (uint32_t)num(4); if (d > 8) return 0; skip(8ull * d + 4); o = num(8);
            if (!pass && L == 27 && !memcmp(k, "per_layer_token_embd.weight", 27)) { off = o; have = 1; }
            if (pass && o > off && o < next) next = o;
        }
        if (!have || q >= qe) return 0;
    }
    base = ((uint64_t)(q - (const unsigned char *)m.p) + align - 1) / align * align;
    m.a = (base + off + 4095) & ~4095ull; m.b = (next == UINT64_MAX ? m.n : base + next) & ~4095ull;
    return m.b <= m.n && m.b > m.a + (64u << 20);
}
static void *reader(void *x) {                                            /* the rest of the file, 8 MB at a time, in its order */
    (void)x;
    for (uint64_t o = 0; o < m.n; o += 8u << 20) {
        if (o >= m.a && o < m.b) { o = (m.b & ~((8ull << 20) - 1)); if (o < m.a) o = m.a; }
        readahead(m.fd, (off64_t)o, 8u << 20);
    }
    close(m.fd); m.fd = -1; return NULL;
}
void *mmap(void *a, size_t n, int prot, int fl, int fd, off_t off) {
    void *p; pthread_t t;
    if (fd < 0 || n < BIG || !(fl & MAP_POPULATE) || (prot & PROT_WRITE) || m.p) return sys_mmap(a, n, prot, fl, fd, off);
    p = sys_mmap(a, n, prot, fl & ~MAP_POPULATE, fd, off);
    if (p == MAP_FAILED) return p;
    m.p = p; m.n = n;
    if (table() && (m.fd = dup(fd)) >= 0) {
        posix_fadvise(fd, 0, 0, POSIX_FADV_NORMAL); madvise(m.p + m.a, m.b - m.a, MADV_RANDOM);
        if (pthread_create(&t, NULL, reader, NULL) == 0) { pthread_detach(t); return p; }
        close(m.fd);
    }
    m.p = NULL; madvise(p, n, MADV_WILLNEED);                             /* another kind of model: as the engine wanted it */
    return p;
}
void *mmap64(void *a, size_t n, int prot, int fl, int fd, off_t off) { return mmap(a, n, prot, fl, fd, off); }
int posix_madvise(void *a, size_t n, int adv) {
    if (m.p && (char *)a == m.p && adv == POSIX_MADV_WILLNEED) return 0;
    return madvise(a, n, adv) ? 1 : 0;
}
