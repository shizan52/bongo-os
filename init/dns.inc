/* dns.inc - the DNS helper of bongo-init: "bongo-init dns", a service of its own that runs as nobody and answers only this computer (127.0.0.1:53).
 *
 * Why it exists (measured on 2026-12-28): programs ask for the IPv4 and the IPv6 address of a website at the same moment from the same port. Many
 * home routers lose one of two such packets (34 of 120 here), and Linux then waits FIVE SECONDS before it asks again: the first page of the browser,
 * downloads and updates stood still for no visible reason. This helper
 *   - asks every question from a new port of its own (0 of 120 lost),
 *   - asks the next name server when there is no answer after about 0.1 s, and uses the first good answer,
 *   - remembers answers for as long as the website allows, for all programs; keeps an old answer as a reserve for when the internet stutters,
 *   - says "not reachable" at once when there is no network, so that nothing hangs.
 * It changes and blocks nothing: every answer is the name server's own. Without a question it sleeps (no timer).
 * The name servers come from the network (DHCP): netd writes them to /run/bongo/dns.up; /etc/resolv.conf names 127.0.0.1 first and then the same servers,
 * so programs reach them directly if this helper should ever be missing.
 */
#include <grp.h>
#include <stdbool.h>
#include <sys/random.h>
#include <sys/resource.h>

#define DNS_UP  "/run/bongo/dns.up"      /* the name servers, one address per line */
#define DU_MAX  6                        /* name servers */
#define DQ_MAX  96                       /* questions that are being asked at the same moment */
#define DW_MAX  8                        /* programs that wait for the same answer */
#define DA_MAX  7                        /* attempts for one question */
#define DC_MAX  1024                     /* remembered answers */
#define DT_MAX  8                        /* open TCP conversations (very long answers) */
#define DK_MAX  264
#define DNS_STALE (24 * 3600)            /* an answer that ran out is kept this long as a reserve (seconds) */

typedef struct { struct sockaddr_in sa; int srtt, fails, pub; long long t_fail, t_ask; } dsv_t;
typedef struct dc { struct dc *next; uint32_t hash; long long born, dies, used; int klen, n; uint8_t b[]; } dc_t;      /* b: the key, then the answer */
typedef struct { struct sockaddr_in from; uint16_t id, flags; int max, ql; uint8_t q[DK_MAX]; } dw_t;                   /* a waiting program: q = its question, as it wrote it */
typedef struct {
    int used, klen, qn, nw, na, no, ord[DU_MAX], badn, gave; uint8_t key[DK_MAX], q[600], *bad; dw_t w[DW_MAX];
    struct { int fd, up, dead; uint16_t id; long long t; } a[DA_MAX]; long long t0, t_next;
} dq_t;
typedef struct { int c, u, up, cn; long long t; uint8_t b[600]; } dt_t;

static dsv_t dsv[DU_MAX]; static int ndsv; static struct stat dsv_st;
static dc_t *dtab[512]; static int ndc;
static dq_t *dq[DQ_MAX]; static dt_t dtc[DT_MAX];
static int dns_fd = -1, dns_tcp = -1;
static unsigned long d_asked, d_cached, d_stale, d_again, d_failed;

static unsigned b16(const uint8_t *p) { return (unsigned)p[0] << 8 | p[1]; }
static uint32_t b32(const uint8_t *p) { return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3]; }
static void s16(uint8_t *p, unsigned v) { p[0] = (uint8_t)(v >> 8); p[1] = (uint8_t)v; }
static uint16_t rnd16(void) { uint16_t v; if (getrandom(&v, sizeof v, 0) != sizeof v) v = (uint16_t)random(); return v; }

static int dn_skip(const uint8_t *p, int n, int o) {                     /* the end of a name inside a message, -1 = broken */
    while (o < n) { int c = p[o]; if (!c) return o + 1; if ((c & 0xC0) == 0xC0) return o + 2 <= n ? o + 2 : -1; if (c & 0xC0) return -1; o += c + 1; }
    return -1;
}
/* goes through the records of an answer: for how many seconds may it be remembered (-1 = broken message)? sub > 0: takes that many seconds off every record's life */
static long dn_life(uint8_t *p, int n, uint32_t sub) {
    int qd, an, ns, ar, o = 12; long ttl = -1, neg = -1;
    if (n < 12) return -1;
    qd = (int)b16(p + 4); an = (int)b16(p + 6); ns = (int)b16(p + 8); ar = (int)b16(p + 10);
    for (int i = 0; i < qd; i++) { o = dn_skip(p, n, o); if (o < 0 || o + 4 > n) return -1; o += 4; }
    for (int i = 0; i < an + ns + ar; i++) {
        unsigned type, len; uint32_t t;
        o = dn_skip(p, n, o); if (o < 0 || o + 10 > n) return -1;
        type = b16(p + o); t = b32(p + o + 4); len = b16(p + o + 8); if (o + 10 + (int)len > n) return -1;
        if (type != 41) {                                                 /* (41 = OPT: that field is no time) */
            if (t & 0x80000000u) t = 0;
            if (i < an) { if (ttl < 0 || (long)t < ttl) ttl = (long)t; }
            else if (i < an + ns && type == 6 && len >= 22) { uint32_t m = b32(p + o + 10 + len - 4); neg = (long)(m < t ? m : t); }      /* "no such name": the zone says how long */
            if (sub) { t = t > sub ? t - sub : 1; s16(p + o + 4, t >> 16); s16(p + o + 6, t & 0xffff); }
        }
        o += 10 + (int)len;
    }
    if ((p[3] & 15) != 0 && (p[3] & 15) != 3) return 0;
    if (neg > 300) neg = 300;
    if (an > 0) return neg >= 0 && neg < ttl ? neg : ttl;
    return neg < 0 ? 0 : neg;
}
/* a question from a program: the key under which its answer is remembered (the name in small letters, type, class, wishes); returns the end of the question, 0 = not understood */
static int dn_key(const uint8_t *p, int n, uint8_t *key, int *klen, int *max) {
    int o = 12, k = 0, f = 0;
    if (n < 17 || (p[2] & 0xF8) || b16(p + 4) != 1 || b16(p + 6) || b16(p + 8)) return 0;
    while (o < n && p[o]) { int c = p[o]; if (c > 63 || o + c + 1 >= n || k + c + 1 > 254) return 0; key[k++] = p[o++]; while (c--) key[k++] = (uint8_t)tolower(p[o++]); }
    if (o + 5 > n) return 0;
    key[k++] = 0; o++; memcpy(key + k, p + o, 4); k += 4; o += 4;
    *max = 512;
    if (b16(p + 10) && o + 11 <= n && p[o] == 0 && b16(p + o + 1) == 41) { int m = (int)b16(p + o + 3); *max = m < 512 ? 512 : m > 4096 ? 4096 : m; f |= 1; if (p[o + 7] & 0x80) f |= 2; }      /* EDNS: longer answers, signatures */
    if (p[2] & 1) f |= 4;
    if (p[3] & 0x20) f |= 8;
    if (p[3] & 0x10) f |= 16;
    key[k++] = (uint8_t)f; *klen = k;
    return o;
}
static uint32_t dn_hash(const uint8_t *k, int n) { uint32_t h = 2166136261u; while (n--) h = (h ^ *k++) * 16777619u; return h; }

/* -- remembered answers */
static dc_t *dc_find(const uint8_t *key, int klen) {
    uint32_t h = dn_hash(key, klen);
    for (dc_t *c = dtab[h & 511]; c; c = c->next) if (c->hash == h && c->klen == klen && !memcmp(c->b, key, (size_t)klen)) return c;
    return NULL;
}
static void dc_drop(dc_t *c) { dc_t **pp = &dtab[c->hash & 511]; while (*pp && *pp != c) pp = &(*pp)->next; if (*pp) { *pp = c->next; free(c); ndc--; } }
static void dc_flush(void) { for (int i = 0; i < 512; i++) while (dtab[i]) dc_drop(dtab[i]); }
static void dc_put(const uint8_t *key, int klen, const uint8_t *a, int n, long life) {
    dc_t *c = dc_find(key, klen); long long t = now_ms();
    if (c) dc_drop(c);
    if (life <= 0) return;
    if (life > 86400) life = 86400;
    if (ndc >= DC_MAX) { dc_t *old = NULL; for (int i = 0; i < 512; i++) for (c = dtab[i]; c; c = c->next) if (!old || c->used < old->used) old = c; dc_drop(old); }
    if (!(c = malloc(sizeof *c + (size_t)klen + (size_t)n))) return;
    c->hash = dn_hash(key, klen); c->born = c->used = t; c->dies = t + life * 1000LL; c->klen = klen; c->n = n;
    memcpy(c->b, key, (size_t)klen); memcpy(c->b + klen, a, (size_t)n);
    c->next = dtab[c->hash & 511]; dtab[c->hash & 511] = c; ndc++;
}

/* -- the name servers */
static void dsv_load(void) {
    struct stat st; char b[512], *l, *sv; dsv_t old[DU_MAX]; int nold = ndsv; bool same;
    if (stat(DNS_UP, &st) < 0) return;
    if (st.st_ino == dsv_st.st_ino && st.st_mtim.tv_sec == dsv_st.st_mtim.tv_sec && st.st_mtim.tv_nsec == dsv_st.st_mtim.tv_nsec) return;
    dsv_st = st; memcpy(old, dsv, sizeof old); ndsv = 0;
    if (read_file(DNS_UP, b, sizeof b) <= 0) b[0] = 0;
    for (l = strtok_r(b, "\n", &sv); l && ndsv < DU_MAX; l = strtok_r(NULL, "\n", &sv)) {
        struct in_addr a; bool pub = *l == '+', twice = false; dsv_t *u = &dsv[ndsv];      /* +address: a public one, only when the network's own do not answer */
        if (inet_pton(AF_INET, l + pub, &a) != 1 || (ntohl(a.s_addr) >> 24) == 127) continue;
        for (int i = 0; i < ndsv; i++) if (dsv[i].sa.sin_addr.s_addr == a.s_addr) twice = true;
        if (twice) continue;
        memset(u, 0, sizeof *u); u->sa.sin_family = AF_INET; u->sa.sin_port = htons(53); u->sa.sin_addr = a; u->pub = pub; u->srtt = 30 + 5 * ndsv;
        ndsv++;
    }
    same = nold == ndsv; for (int i = 0; i < ndsv && same; i++) if (old[i].sa.sin_addr.s_addr != dsv[i].sa.sin_addr.s_addr) same = false;
    if (same) memcpy(dsv, old, sizeof old); else dc_flush();              /* another network: nothing of the old one is remembered */
}
static bool dn_home(const uint8_t *k) {                                    /* a name of the home network (router.lan, nas, 10.in-addr.arpa): only that network's own servers know it */
    const char *own[] = {"\3lan", "\4home", "\5local", "\10internal", "\11localhost", "\4corp", "\7private"}; const uint8_t *last = k, *p = k; int labels = 0;
    while (*p) { last = p; labels++; p += *p + 1; }
    if (labels <= 1) return true;
    for (size_t i = 0; i < sizeof own / sizeof own[0]; i++) if (last[0] == (uint8_t)own[i][0] && !memcmp(last + 1, own[i] + 1, last[0])) return true;
    return last[0] == 4 && !memcmp(last + 1, "arpa", 4);
}
static bool ip_home(uint32_t a) { a = ntohl(a); return a >> 24 == 10 || a >> 20 == 0xAC1 || a >> 16 == 0xC0A8 || a >> 16 == 0xA9FE; }

/* -- answers to programs */
static void dw_send(const dw_t *w, uint8_t *a, int n) {                    /* a: may be changed */
    s16(a, w->id); if (w->ql && n >= 12 + w->ql && b16(a + 4) == 1) memcpy(a + 12, w->q, (size_t)w->ql);
    a[2] = (uint8_t)((a[2] & ~1) | (w->flags >> 8 & 1));
    if (n > w->max) { a[2] |= 2; s16(a + 6, 0); s16(a + 8, 0); s16(a + 10, 0); n = 12 + w->ql; }      /* too long for this program: "ask again over TCP" */
    sendto(dns_fd, a, (size_t)n, MSG_DONTWAIT | MSG_NOSIGNAL, (const struct sockaddr *)&w->from, sizeof w->from);
}
static void dw_error(const dw_t *w, int rcode) {
    uint8_t a[12 + DK_MAX] = {0}; a[2] = 0x80; a[3] = (uint8_t)(0x80 | rcode); if (w->ql) s16(a + 4, 1);
    dw_send(w, a, 12 + w->ql);
}
static int dc_send(dc_t *c, const dw_t *w, bool stale) {
    static uint8_t a[4200]; long long t = now_ms();
    if (c->n > (int)sizeof a) return 0;
    memcpy(a, c->b + c->klen, (size_t)c->n); c->used = t;
    dn_life(a, c->n, stale ? 0x7fffffffu : (uint32_t)((t - c->born) / 1000));      /* (stale: every record says 1 second) */
    dw_send(w, a, c->n); return 1;
}

/* -- questions to the name servers */
static void dq_end(int i) {
    dq_t *q = dq[i]; long long t = now_ms();
    for (int k = 0; k < q->na; k++) {
        if (q->a[k].fd >= 0) close(q->a[k].fd);
        if (!q->a[k].dead && t - q->a[k].t > 900) { dsv_t *u = &dsv[q->a[k].up]; if (q->a[k].up < ndsv) { u->fails++; u->t_fail = t; } }      /* silent for so long: another one is asked first for a while */
    }
    free(q->bad); free(q); dq[i] = NULL;
}
static void dq_give(dq_t *q, const uint8_t *a, int n) {                     /* the answer goes to everybody who waits */
    static uint8_t c[4200];
    for (int k = 0; k < q->nw; k++) if (n <= (int)sizeof c) { memcpy(c, a, (size_t)n); dw_send(&q->w[k], c, n); }
    q->nw = 0; q->gave = 1;
}
static bool dq_try(dq_t *q) {                                              /* one more attempt; false: nothing can be sent any more */
    long long t = now_ms();
    while (q->na < DA_MAX && q->no) {
        int k = q->na, up = q->ord[k % q->no], fd; dsv_t *u = &dsv[up]; uint16_t id = rnd16();
        q->a[k].fd = -1; q->a[k].up = up; q->a[k].t = t; q->a[k].id = id; q->a[k].dead = 1; q->na++;
        fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
        if (fd < 0) return false;
        s16(q->q, id); u->t_ask = t;
        if (connect(fd, (struct sockaddr *)&u->sa, sizeof u->sa) < 0 || send(fd, q->q, (size_t)q->qn, MSG_NOSIGNAL) != q->qn) { close(fd); continue; }      /* no way there: the next one */
        q->a[k].fd = fd; q->a[k].dead = 0; if (k) d_again++;
        { int d = k == 0 ? 2 * u->srtt + 40 : k == 1 ? 200 : k < q->no ? 200 : 500; if (k == 0) d = d < 80 ? 80 : d > 300 ? 300 : d; q->t_next = t + d; }
        return true;
    }
    return false;
}
static void dq_new(const uint8_t *key, int klen, const uint8_t *msg, int n, const dw_t *w) {
    dq_t *q; int i, sc[DU_MAX]; long long t = now_ms(); bool home = dn_home(key);
    for (i = 0; i < DQ_MAX && dq[i]; i++) {}
    if (i == DQ_MAX || n > (int)sizeof q->q || !(q = calloc(1, sizeof *q))) { if (w) dw_error(w, 2); return; }
    q->used = 1; q->klen = klen; memcpy(q->key, key, (size_t)klen); q->qn = n; memcpy(q->q, msg, (size_t)n); q->t0 = t;
    if (w) q->w[q->nw++] = *w;
    for (int u = 0; u < ndsv; u++) {                                       /* who is asked first: the quickest that answered lately; public ones last; for names of the home its own servers */
        int s = dsv[u].srtt + (dsv[u].pub ? 2000 : 0), k;
        if (dsv[u].pub && home) continue;
        if (dsv[u].srtt > 60 && t - dsv[u].t_ask > 60000) { dsv[u].srtt = 60; if (s > 60 && s < 2000) s = 60; }      /* once a minute a slow one gets another chance */
        if (dsv[u].fails && t - dsv[u].t_fail < 60000) s += 300 * (dsv[u].fails > 5 ? 5 : dsv[u].fails);
        if (home && !ip_home(dsv[u].sa.sin_addr.s_addr)) s += 5000;
        for (k = q->no++; k > 0 && sc[k - 1] > s; k--) { sc[k] = sc[k - 1]; q->ord[k] = q->ord[k - 1]; }
        sc[k] = s; q->ord[k] = u;
    }
    dq[i] = q; d_asked++;
    if (!dq_try(q)) { d_failed++; for (int k = 0; k < q->nw; k++) { dc_t *c = dc_find(key, klen); if (!c || !dc_send(c, &q->w[k], true)) dw_error(&q->w[k], 2); } dq_end(i); }      /* no network */
}
static void dq_answer(int i, int k) {
    dq_t *q = dq[i]; uint8_t a[4200], ak[DK_MAX]; dsv_t *u = &dsv[q->a[k].up]; long long t = now_ms(); long life; int n, o, rc, al = 0;
    n = (int)recv(q->a[k].fd, a, sizeof a, 0);
    if (n < 0 && (errno == EAGAIN || errno == EINTR)) return;
    if (n < 0) { close(q->a[k].fd); q->a[k].fd = -1; q->a[k].dead = 1; q->t_next = t; return; }      /* "nobody there": the next one now */
    if (n < 12 || b16(a) != q->a[k].id || !(a[2] & 0x80)) return;                                   /* not the answer to this question */
    if (b16(a + 4) == 1) {
        for (o = 12; o < n && a[o] && al < 254;) { int c = a[o]; if (c > 63 || o + c + 1 >= n) return; ak[al++] = a[o++]; while (c-- && al < DK_MAX - 8) ak[al++] = (uint8_t)tolower(a[o++]); }
        if (o + 5 > n) return;
        ak[al++] = 0; memcpy(ak + al, a + o + 1, 4); al += 4;
        if (al != q->klen - 1 || memcmp(ak, q->key, (size_t)al)) return;
    } else if ((a[3] & 15) == 0) return;
    if (q->a[k].up < ndsv) { int r = (int)(t - q->a[k].t); u->srtt = (3 * u->srtt + (r > 2000 ? 2000 : r)) / 4; u->fails = 0; }
    rc = a[3] & 15; life = dn_life(a, n, 0);
    if (life < 0 || (rc != 0 && rc != 3)) {                                /* the server has a problem of its own: another one may know it */
        if (life >= 0 && !q->bad && (q->bad = malloc((size_t)n))) { memcpy(q->bad, a, (size_t)n); q->badn = n; }
        close(q->a[k].fd); q->a[k].fd = -1; q->a[k].dead = 1;
        for (int j = 0; j < q->na; j++) if (!q->a[j].dead) return;         /* one of them is still thinking */
        if (q->na < q->no) q->t_next = t; else q->t_next = q->t0 = t - 10000;
        return;
    }
    if (!(a[2] & 2)) dc_put(q->key, q->klen, a, n, life);                  /* (a cut answer is not remembered) */
    dq_give(q, a, n); q->a[k].dead = 1;
    for (int j = 0; j < q->na; j++) if (!q->a[j].dead && q->a[j].up != q->a[k].up && q->a[j].up < ndsv) { dsv_t *v = &dsv[q->a[j].up]; if (t - q->a[j].t > 2 * v->srtt + 40) v->srtt = v->srtt + v->srtt / 2 + 30 > 1000 ? 1000 : v->srtt + v->srtt / 2 + 30; }      /* it let us wait: next time another one comes first */
    dq_end(i);
}
static void dq_time(int i) {                                               /* no answer yet */
    dq_t *q = dq[i]; long long t = now_ms(), age = t - q->t0;
    if (age > 200 && q->nw) {                                              /* a reserve? better an old address now than a program that waits */
        dc_t *c = dc_find(q->key, q->klen);
        if (c && c->n <= 4200) { d_stale++; for (int k = 0; k < q->nw; k++) dc_send(c, &q->w[k], true); q->nw = 0; q->gave = 1; }
    }
    if (age < 3500 && !(q->gave && age >= 1500)) {
        if (dq_try(q)) return;
        q->t_next = q->gave ? q->t0 + 1500 : q->t0 + 3500;
        for (int k = 0; k < q->na; k++) if (!q->a[k].dead) return;        /* one may still answer */
    }
    if (q->nw) { d_failed++; if (q->bad) dq_give(q, q->bad, q->badn); else for (int k = 0; k < q->nw; k++) dw_error(&q->w[k], 2); }
    dq_end(i);
}

/* -- a program asks */
static void dns_text(const dw_t *w) {                                      /* "stats.bongo", class CH, type TXT: how it is doing (dig @127.0.0.1 CH TXT stats.bongo) */
    uint8_t a[700]; char s[250]; int n = 12, l;
    l = snprintf(s, sizeof s, "asked=%lu remembered=%lu again=%lu reserve=%lu failed=%lu names=%d servers=%d", d_asked, d_cached, d_again, d_stale, d_failed, ndc, ndsv);
    memset(a, 0, 12); a[2] = 0x84; a[3] = 0x80; s16(a + 4, 1); s16(a + 6, 1);
    memcpy(a + n, w->q, (size_t)w->ql); n += w->ql; s16(a + n, 0xC00C); s16(a + n + 2, 16); s16(a + n + 4, 3); memset(a + n + 6, 0, 4); s16(a + n + 10, (unsigned)l + 1); a[n + 12] = (uint8_t)l;
    memcpy(a + n + 13, s, (size_t)l); dw_send(w, a, n + 13 + l);
}
static void dns_question(void) {
    uint8_t p[4200], key[DK_MAX]; dw_t w; socklen_t sl = sizeof w.from; int n, end, klen = 0; dc_t *c; long long t;
    n = (int)recvfrom(dns_fd, p, sizeof p, MSG_DONTWAIT, (struct sockaddr *)&w.from, &sl);
    if (n < 12 || (p[2] & 0x80)) return;
    memset(w.q, 0, sizeof w.q); w.ql = 0; w.id = (uint16_t)b16(p); w.flags = (uint16_t)b16(p + 2); w.max = 512;
    if (!(end = dn_key(p, n, key, &klen, &w.max))) { dw_error(&w, (p[2] & 0x78) ? 4 : 1); return; }
    w.ql = end - 12; memcpy(w.q, p + 12, (size_t)w.ql);
    if (klen == 18 && !memcmp(key, "\5stats\5bongo\0\0\20\0\3", 17)) { dns_text(&w); return; }
    dsv_load(); t = now_ms();
    if ((c = dc_find(key, klen)) && t < c->dies && dc_send(c, &w, false)) {
        d_cached++;
        if (c->dies - t > (c->dies - c->born) / 10 || c->dies - c->born < 30000) return;
        for (int i = 0; i < DQ_MAX; i++) if (dq[i] && dq[i]->klen == klen && !memcmp(dq[i]->key, key, (size_t)klen)) return;
        dq_new(key, klen, p, n, NULL); return;                            /* used often and nearly out of date: made new before anybody has to wait */
    }
    if (c && t - c->dies > DNS_STALE * 1000LL) dc_drop(c);
    for (int i = 0; i < DQ_MAX; i++) if (dq[i] && dq[i]->klen == klen && dq[i]->nw < DW_MAX && !dq[i]->gave && !memcmp(dq[i]->key, key, (size_t)klen)) { dq[i]->w[dq[i]->nw++] = w; return; }
    dq_new(key, klen, p, n, &w);
}

/* -- TCP: a very long answer goes straight through */
static void dt_end(dt_t *d) { if (d->c >= 0) close(d->c); if (d->u >= 0) close(d->u); d->c = d->u = -1; d->cn = 0; d->t = 0; }
static void dt_new(void) {
    int c = accept4(dns_tcp, NULL, NULL, SOCK_CLOEXEC | SOCK_NONBLOCK), i, best = -1;
    if (c < 0) return;
    dsv_load();
    for (i = 0; i < DT_MAX && dtc[i].t; i++) {}
    for (int u = 0; u < ndsv; u++) if (best < 0 || dsv[u].srtt + 300 * dsv[u].fails + 2000 * dsv[u].pub < dsv[best].srtt + 300 * dsv[best].fails + 2000 * dsv[best].pub) best = u;
    if (i == DT_MAX || best < 0) { close(c); return; }
    dtc[i].c = c; dtc[i].t = now_ms(); dtc[i].cn = 0; dtc[i].up = 0;
    dtc[i].u = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (dtc[i].u < 0 || (connect(dtc[i].u, (struct sockaddr *)&dsv[best].sa, sizeof dsv[best].sa) < 0 && errno != EINPROGRESS)) dt_end(&dtc[i]);
}
static void dt_move(dt_t *d, int rc, int ru) {
    static uint8_t b[16384]; int n;
    if (ru & POLLOUT) d->up = 1;
    if (rc & (POLLIN | POLLHUP | POLLERR)) { n = (int)recv(d->c, d->b + d->cn, sizeof d->b - (size_t)d->cn, 0); if (n <= 0) { dt_end(d); return; } d->cn += n; d->t = now_ms(); }
    if (d->up && d->cn) { n = (int)send(d->u, d->b, (size_t)d->cn, MSG_NOSIGNAL); if (n <= 0) { dt_end(d); return; } memmove(d->b, d->b + n, (size_t)(d->cn - n)); d->cn -= n; }
    if (ru & (POLLIN | POLLHUP | POLLERR)) { n = (int)recv(d->u, b, sizeof b, 0); if (n <= 0 || send(d->c, b, (size_t)n, MSG_NOSIGNAL) != n) { dt_end(d); return; } d->t = now_ms(); }
}

static int dns_main(int port) {
    struct sockaddr_in me = {.sin_family = AF_INET, .sin_port = htons((uint16_t)port), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)}; int one = 1;
    struct rlimit nf = {1024, 1024}, as = {64u << 20, 64u << 20}, np = {0, 0}; static struct pollfd pf[2 + DQ_MAX * DA_MAX + DT_MAX * 2]; static short who[2 + DQ_MAX * DA_MAX + DT_MAX * 2][2];
    signal(SIGPIPE, SIG_IGN); srandom((unsigned)(time(NULL) ^ getpid()));
    dns_fd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0); dns_tcp = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    setsockopt(dns_fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one); setsockopt(dns_tcp, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    if (bind(dns_fd, (struct sockaddr *)&me, sizeof me) < 0) { fprintf(stderr, "dns: 127.0.0.1:%d: %s\n", port, strerror(errno)); return 1; }
    if (bind(dns_tcp, (struct sockaddr *)&me, sizeof me) < 0 || listen(dns_tcp, 8) < 0) { close(dns_tcp); dns_tcp = -1; }
    for (int i = 0; i < DT_MAX; i++) dtc[i].c = dtc[i].u = -1;
    chdir("/"); setrlimit(RLIMIT_NOFILE, &nf); setrlimit(RLIMIT_AS, &as);
    if (getuid() == 0) { gid_t g = 65534; if (setgroups(1, &g) < 0 || setgid(65534) < 0 || setuid(65534) < 0) { fprintf(stderr, "dns: cannot give up root's rights\n"); return 1; } }
    setrlimit(RLIMIT_NPROC, &np); prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0);
    dsv_load();
    for (;;) {
        int n = 0, to = -1; long long t = now_ms();
        for (int i = 0; i < DQ_MAX; i++) if (dq[i] && t >= dq[i]->t_next) dq_time(i);
        t = now_ms();
        pf[n].fd = dns_fd; pf[n].events = POLLIN; n++;
        if (dns_tcp >= 0) { pf[n].fd = dns_tcp; pf[n].events = POLLIN; n++; }
        int first = n;
        for (int i = 0; i < DQ_MAX; i++) if (dq[i]) {
            int d = (int)(dq[i]->t_next - t); if (d < 0) d = 0; if (to < 0 || d < to) to = d;
            for (int k = 0; k < dq[i]->na; k++) if (dq[i]->a[k].fd >= 0) { pf[n].fd = dq[i]->a[k].fd; pf[n].events = POLLIN; who[n][0] = (short)i; who[n][1] = (short)k; n++; }
        }
        int tcp0 = n;
        for (int i = 0; i < DT_MAX; i++) if (dtc[i].t) {
            if (t - dtc[i].t > 10000) { dt_end(&dtc[i]); continue; }
            if (to < 0 || to > 2000) to = 2000;
            pf[n].fd = dtc[i].c; pf[n].events = dtc[i].cn < (int)sizeof dtc[i].b ? POLLIN : 0; who[n][0] = (short)i; n++;
            pf[n].fd = dtc[i].u; pf[n].events = (short)(POLLIN | (!dtc[i].up || dtc[i].cn ? POLLOUT : 0)); n++;
        }
        if (poll(pf, (nfds_t)n, to) <= 0) continue;
        if (pf[0].revents) for (int k = 0; k < 16; k++) { struct pollfd one1 = {dns_fd, POLLIN, 0}; dns_question(); if (poll(&one1, 1, 0) <= 0) break; }
        if (dns_tcp >= 0 && pf[1].revents) dt_new();
        for (int k = first; k < tcp0; k++) if (pf[k].revents && dq[who[k][0]] && who[k][1] < dq[who[k][0]]->na && dq[who[k][0]]->a[who[k][1]].fd == pf[k].fd) dq_answer(who[k][0], who[k][1]);
        for (int k = tcp0; k + 1 < n; k += 2) { dt_t *d = &dtc[who[k][0]]; if (d->t && d->c == pf[k].fd && (pf[k].revents || pf[k + 1].revents)) dt_move(d, pf[k].revents, pf[k + 1].revents); }
    }
}
