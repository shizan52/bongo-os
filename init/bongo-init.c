/* bongo-init - Bongo OS's own PID 1 (task 2, the RAM diet).
 *
 * One small static program instead of systemd + journald + udevd + networkd + resolved + timesyncd + logind + dbus + getty/login:
 *   - mounts the API file systems, applies sysctl, runs the Bongo start-up steps (layers, pairing, Wi-Fi config, display)
 *   - loads the drivers for the hardware it finds ("coldplug" over every modalias) and for hardware that appears later
 *     (kernel uevents); mounts USB sticks (bongo-port); starts wpa_supplicant for every Wi-Fi adapter
 *   - network: DHCP + clock in the "netd" child, the DNS helper in dns.inc (no networkd / resolved / timesyncd)
 *   - SSH only while someone is connected (inetd style: no sshd waiting in RAM)
 *   - the home screen on tty1 (text home as the fallback), the power button, clean power-off / reboot
 *   - a tiny syslog (/dev/log -> /run/log/syslog) and one log per service in /run/log (capped)
 *   - switches the user can flip: bluetooth, camera, ssh, beacon, timesync  (/var/lib/bongo/switches)
 *
 * Safety: /var/lib/bongo/init-mode = bongo | trial | systemd.  "trial" boots ONCE: the file is set back to "systemd" at once,
 * and if the network + SSH are not up within 150 s, trial-failed saves the details (kernel log too) into the log, makes the
 * Arch kernel the boot default again when the Bongo kernel runs, and we restart cleanly - the next boot is the old systemd
 * start-up.  The watchdogs (softdog + the chipset's iTCO, 60 s) only cover a stuck bongo-init.  Anything else (or no file) = exec systemd, exactly as before.  Kernel command line:
 * bongo.init=systemd forces systemd, bongo.init=bongo forces this init.
 *
 *   PID 1:  kernel command line  init=/usr/libexec/bongo/bongo-init
 *   bongo-init ctl poweroff|reboot|status|start|stop|restart <svc>|switch <name> on|off|recheck
 *   bongo-init hold <file> <token> [message]   wait for EOF on stdin, then delete <file> if it still holds token=<token>
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <stdint.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <signal.h>
#include <dirent.h>
#include <time.h>
#include <poll.h>
#include <ctype.h>
#include <ifaddrs.h>
#include <netdb.h>
#include <termios.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/ioctl.h>
#include <sys/signalfd.h>
#include <sys/time.h>
#include <sys/statfs.h>
#include <sys/prctl.h>
#include <linux/netlink.h>
#include <linux/rtnetlink.h>
#include <linux/if_packet.h>
#include <linux/if_ether.h>
#include <linux/filter.h>
#include <linux/watchdog.h>
#include <linux/input.h>
#include <linux/rtc.h>
#include <linux/vt.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <net/if.h>

#define LIBEXEC   "/usr/libexec/bongo"
#define SELF      LIBEXEC "/bongo-init"
#define MODEF     "/var/lib/bongo/init-mode"
#define SWITCHF   "/var/lib/bongo/switches"
#define CTLF      "/run/bongo/init.ctl"
#define STATUSF   "/run/bongo/init.status"
#define LOGDIR    "/run/log"
#define RESOLV    "/run/bongo/resolv.conf"
#define GUI       LIBEXEC "/bongo-home"
#define SYSTEMD   "/usr/lib/systemd/systemd"

static long long now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1000LL + t.tv_nsec / 1000000; }
static double up_s(void) { struct timespec t; clock_gettime(CLOCK_BOOTTIME, &t); return t.tv_sec + t.tv_nsec / 1e9; }

/* ------------------------------------------------------------------ logging: kernel log + /run/bongo/init.log + (this boot) /var/log/bongo-init.log */
static int kmsg_fd = -1, rlog_fd = -1, dlog_fd = -1, dlog_sync;
static void logm(const char *fmt, ...) {
    char m[600]; int n; va_list ap;
    n = snprintf(m, sizeof m, "[%7.2f] ", up_s());
    va_start(ap, fmt); n += vsnprintf(m + n, sizeof m - n - 2, fmt, ap); va_end(ap);
    if (n > (int)sizeof m - 2) n = sizeof m - 2;
    m[n++] = '\n';
    if (rlog_fd >= 0) (void)!write(rlog_fd, m, n);
    if (dlog_fd >= 0) { (void)!write(dlog_fd, m, n); if (dlog_sync) fdatasync(dlog_fd); }
    if (kmsg_fd >= 0) { char k[640]; int kn = snprintf(k, sizeof k, "<5>bongo-init: %.*s", n - 10, m + 10); (void)!write(kmsg_fd, k, kn); }
}

/* ------------------------------------------------------------------ small file helpers */
static int read_file(const char *p, char *buf, size_t n) {
    int fd = open(p, O_RDONLY | O_CLOEXEC), r; if (fd < 0) { if (n) buf[0] = 0; return -1; }
    r = read(fd, buf, n - 1); close(fd); if (r < 0) r = 0; buf[r] = 0; return r;
}
static int write_file(const char *p, const char *s) {
    int fd = open(p, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644), r; if (fd < 0) return -1;
    r = write(fd, s, strlen(s)) == (ssize_t)strlen(s) ? 0 : -1; close(fd); return r;
}
static void chomp(char *s) { size_t n = strlen(s); while (n && (s[n - 1] == '\n' || s[n - 1] == '\r' || s[n - 1] == ' ')) s[--n] = 0; }
static char cmdline[2048];
static int cmdline_has(const char *w) {
    size_t l = strlen(w); const char *p = cmdline;
    while ((p = strstr(p, w))) { if ((p == cmdline || p[-1] == ' ') && (p[l] == 0 || p[l] == ' ' || p[l] == '\n')) return 1; p += l; }
    return 0;
}

/* ------------------------------------------------------------------ switches the user can flip (Settings > Background) */
typedef struct { const char *name; int def; const char *what; const char *mods_bl; const char *mods_rm; } sw_t;
static const sw_t SW[] = {
    {"bluetooth", 0, "Bluetooth adapter", "btusb btintel btrtl btbcm btmtk bluetooth", "btusb btintel btrtl btbcm btmtk bluetooth"},
    {"camera", 0, "Web camera", "uvcvideo", "uvcvideo videobuf2_vmalloc videobuf2_v4l2 videobuf2_memops videobuf2_common videodev mc uvc"},
    {"ssh", 1, "Remote access (Bongo Link, PC files)", NULL, NULL},
    {"beacon", 1, "Let Bongo Link find this laptop", NULL, NULL},
    {"timesync", 1, "Set the clock from the internet", NULL, NULL},
    {"splash", 1, "Start-up and shut-down animation", NULL, NULL},
};
#define NSW ((int)(sizeof SW / sizeof SW[0]))
static int sw_get(const char *name) {
    char b[1024], *l, *sv; int v = -1;
    for (int i = 0; i < NSW; i++) if (!strcmp(SW[i].name, name)) v = SW[i].def;
    if (read_file(SWITCHF, b, sizeof b) >= 0)
        for (l = strtok_r(b, "\n", &sv); l; l = strtok_r(NULL, "\n", &sv)) {
            size_t n = strlen(name);
            if (!strncmp(l, name, n) && l[n] == '=') v = !strncmp(l + n + 1, "on", 2);
        }
    return v;
}
static void sw_set(const char *name, int on) {
    char b[1024], out[1200] = "", *l, *sv; size_t n = strlen(name);
    if (read_file(SWITCHF, b, sizeof b) < 0) b[0] = 0;
    for (l = strtok_r(b, "\n", &sv); l; l = strtok_r(NULL, "\n", &sv))
        if (!(strncmp(l, name, n) == 0 && l[n] == '=') && strlen(out) + strlen(l) + 2 < sizeof out) { strcat(out, l); strcat(out, "\n"); }
    snprintf(out + strlen(out), sizeof out - strlen(out), "%s=%s\n", name, on ? "on" : "off");
    mkdir("/var/lib/bongo", 0755); write_file(SWITCHF ".tmp", out); rename(SWITCHF ".tmp", SWITCHF);
}
static void sw_write_blacklist(void) {             /* drivers of switched-off hardware are not loaded (modprobe reads /run/modprobe.d) */
    char out[1024] = "# written by bongo-init from " SWITCHF "\n", w[64];
    mkdir("/run/modprobe.d", 0755);
    for (int i = 0; i < NSW; i++) {
        if (!SW[i].mods_bl || sw_get(SW[i].name)) continue;
        const char *p = SW[i].mods_bl;
        while (*p) { int k = 0; while (*p == ' ') p++; while (*p && *p != ' ' && k < 60) w[k++] = *p++; w[k] = 0;
                     if (k) snprintf(out + strlen(out), sizeof out - strlen(out), "blacklist %s\n", w); }
    }
    write_file("/run/modprobe.d/bongo-switches.conf", out);
    /* Sound: laptops that are known to play and record with the classic HD-Audio driver do not load the DSP stack (SOF, SoundWire: about 3 MB). */
    static const char *const classic[] = {"Spin SP314-52"}; char dmi[80] = ""; read_file("/sys/class/dmi/id/product_name", dmi, sizeof dmi); chomp(dmi);
    unlink("/run/modprobe.d/bongo-sound.conf");
    for (unsigned i = 0; i < sizeof classic / sizeof classic[0]; i++)
        if (!strcmp(dmi, classic[i])) write_file("/run/modprobe.d/bongo-sound.conf", "options snd_intel_dspcfg dsp_driver=1\nblacklist snd_sof_pci_intel_cnl\nblacklist snd_sof_pci_intel_tgl\nblacklist snd_soc_avs\n");
}

/* ------------------------------------------------------------------ child processes */
static char *ENVP[12]; static char env_lang[64] = "LANG=C.UTF-8";
static void env_init(void) {
    char b[256]; int n = 0;
    if (read_file("/etc/locale.conf", b, sizeof b) > 0) { char *p = strstr(b, "LANG="); if (p) { char *e = strchr(p, '\n'); if (e) *e = 0; snprintf(env_lang, sizeof env_lang, "%s", p); } }
    ENVP[n++] = "PATH=/usr/local/sbin:/usr/local/bin:/usr/bin"; ENVP[n++] = "HOME=/root"; ENVP[n++] = "TERM=linux";
    ENVP[n++] = env_lang; ENVP[n++] = "USER=root"; ENVP[n++] = "LOGNAME=root"; ENVP[n++] = "SHELL=/bin/bash";
    ENVP[n++] = "XDG_RUNTIME_DIR=/run/user/0"; ENVP[n] = NULL;
}
static sigset_t all_sigs;
static void child_reset(void) {
    sigset_t e; sigemptyset(&e); sigprocmask(SIG_SETMASK, &e, NULL);
    for (int s = 1; s < 32; s++) if (s != SIGKILL && s != SIGSTOP) signal(s, SIG_DFL);
    setsid(); umask(022);
}
static void log_cap(const char *p, long max) { struct stat st; char o[160]; if (stat(p, &st) == 0 && st.st_size > max) { snprintf(o, sizeof o, "%s.old", p); rename(p, o); } }
#define SP_TTY 1
static pid_t spawn_argv(char *const argv[], const char *logname, int flags) {
    pid_t p = fork();
    if (p != 0) return p;
    child_reset();
    int nul = open("/dev/null", O_RDWR), lf = -1;
    if (flags & SP_TTY) {
        int t = open("/dev/tty1", O_RDWR);
        if (t >= 0) { ioctl(t, TIOCSCTTY, 1); dup2(t, 0); dup2(t, 1); dup2(t, 2); if (t > 2) close(t); }
        chdir("/root");
    } else {
        if (logname) { char lp[128]; snprintf(lp, sizeof lp, LOGDIR "/%s.log", logname); log_cap(lp, 256 * 1024); lf = open(lp, O_WRONLY | O_CREAT | O_APPEND, 0644); }
        dup2(nul, 0); dup2(lf >= 0 ? lf : nul, 1); dup2(lf >= 0 ? lf : nul, 2);
        chdir("/");
    }
    for (int fd = 3; fd < 256; fd++) close(fd);
    execve(argv[0], argv, ENVP);
    _exit(127);
}
static pid_t spawn_cmd(const char *cmd, const char *logname, int flags) {      /* "prog arg arg" split on spaces */
    static char buf[1024]; char *argv[40]; int n = 0; char *p, *sv;
    snprintf(buf, sizeof buf, "%s", cmd);
    for (p = strtok_r(buf, " ", &sv); p && n < 39; p = strtok_r(NULL, " ", &sv)) argv[n++] = p;
    argv[n] = NULL;
    if (!n) return -1;
    return spawn_argv(argv, logname, flags);
}

/* ------------------------------------------------------------------ services */
enum { S_DAEMON, S_HOME };
typedef struct {
    char name[24], cmd[200], cond[96];       /* cond: run only while this file exists */
    int kind, want, starts, rc, fails, is_text;
    pid_t pid; long long t_start, t_next, t_post; char post[160];
} svc_t;
static svc_t svcs[16]; static int nsvc;
static svc_t *svc_find(const char *name) { for (int i = 0; i < nsvc; i++) if (!strcmp(svcs[i].name, name)) return &svcs[i]; return NULL; }
static svc_t *svc_add(const char *name, const char *cmd, int kind) {
    svc_t *s = svc_find(name);
    if (!s) { if (nsvc >= 16) return NULL; s = &svcs[nsvc++]; memset(s, 0, sizeof *s); snprintf(s->name, sizeof s->name, "%s", name); }
    snprintf(s->cmd, sizeof s->cmd, "%s", cmd); s->kind = kind; return s;
}

/* jobs = short helpers we only need to reap (modprobe, bongo-port, ...) + the special ones we wait for */
static pid_t coldplug_pid = -1, netd_pid = -1, ready_pid = -1, restore_pid = -1, rw_pid = -1, mp_pid = -1, splash_pid = -1; static long long splash_dead; static int ssh_sessions, rw_done, rw_st;
static long long netd_t;
static pid_t ssh_pids[16]; static long long ssh_t0[16]; static int ssh_quickfail, ssh_nolite, ssh_lite_proven;
/* the small static builds (tools/lite): used when present; bongo.lite=0 or /var/lib/bongo/lite-off = Arch's programs */
#define WPA_LITE LIBEXEC "/lite/wpa_supplicant"
#define SSHD_LITE LIBEXEC "/ssh/sshd"
static int lite_ok(const char *bin) { return access(bin, X_OK) == 0 && access("/var/lib/bongo/lite-off", F_OK) != 0 && !cmdline_has("bongo.lite=0"); }

static int mode_trial, wd_fd[2] = {-1, -1}, healthy, going_down, trial_failed;
static long long t_boot;

static int wd_on(void) { return wd_fd[0] >= 0 || wd_fd[1] >= 0; }
static void wd_pet(void) { for (int i = 0; i < 2; i++) if (wd_fd[i] >= 0) ioctl(wd_fd[i], WDIOC_KEEPALIVE, 0); }
static void wd_disarm(void) {
    if (!wd_on()) return;
    for (int i = 0; i < 2; i++) if (wd_fd[i] >= 0) { (void)!write(wd_fd[i], "V", 1); close(wd_fd[i]); wd_fd[i] = -1; }
    logm("watchdog disarmed");
}
/* trial: arm every watchdog there is (max. 2). softdog (a kernel timer) is the one sure to restart the machine: the chipset's
   iTCO watchdog was armed in a real test on the Acer (2026-12-15) and never reset it. It stays armed as a backstop. */
static void wd_arm_all(void) {
    char p[64], id[64]; int n = 0;
    for (int i = 0; i < 4 && n < 2; i++) {
        snprintf(p, sizeof p, "/sys/class/watchdog/watchdog%d/identity", i);
        if (read_file(p, id, sizeof id) <= 0) continue;
        chomp(id); snprintf(p, sizeof p, "/dev/watchdog%d", i);
        int fd = open(p, O_WRONLY | O_CLOEXEC), t = 60;
        if (fd < 0) { logm("watchdog %s (%s): %s", p, id, strerror(errno)); continue; }
        ioctl(fd, WDIOC_SETTIMEOUT, &t); wd_fd[n++] = fd; logm("watchdog armed (%d s): %s", t, id);
    }
    if (!n) logm("no watchdog - a failed trial still restarts by itself");
}

static void home_exited(svc_t *s, int rc);
static void child_exited(pid_t pid, int st) {
    int rc = WIFEXITED(st) ? WEXITSTATUS(st) : 128 + WTERMSIG(st);
    if (pid == rw_pid) { rw_done = 1; rw_st = st; return; }
    if (pid == restore_pid) { restore_pid = -1; return; }
    if (pid == mp_pid) { mp_pid = -1; return; }
    if (pid == coldplug_pid) { coldplug_pid = 0; logm("drivers loaded (modprobe exit %d)", rc); return; }
    if (pid == netd_pid) { netd_pid = -1; logm("netd ended (%d)", rc); return; }
    if (pid == ready_pid) { ready_pid = -1; return; }
    if (pid == splash_pid) {                       /* the start-up animation is done: the home screen can draw now */
        splash_pid = -1; for (int i = 0; i < nsvc; i++) if (svcs[i].kind == S_HOME && svcs[i].want && svcs[i].pid <= 0) svcs[i].t_next = now_ms();
        return;
    }
    for (int i = 0; i < 16; i++) if (ssh_pids[i] == pid) {
        ssh_pids[i] = 0; ssh_sessions--;
        if (!ssh_nolite && lite_ok(SSHD_LITE)) {
            /* A session that lived 3 s or ended with 0 proves the small sshd works. Before that, 3 quick exits with 255 in a
               row = it is broken -> Arch's sshd. (A client that simply disconnects ends with 255 too: two short sessions in a
               row used to switch to Arch's sshd by mistake - seen 2026-12-15 - which costs several MB per connection.) */
            long long ran = now_ms() - ssh_t0[i];
            if (ran >= 3000 || rc == 0) { ssh_lite_proven = 1; ssh_quickfail = 0; }
            else if (!ssh_lite_proven && rc == 255 && ran < 1500) { if (++ssh_quickfail >= 3) { ssh_nolite = 1; logm("ssh: the small sshd failed 3 times - using /usr/bin/sshd"); } }
            else ssh_quickfail = 0;
        }
        return;
    }
    for (int i = 0; i < nsvc; i++) {
        svc_t *s = &svcs[i];
        if (s->pid != pid) continue;
        s->pid = 0; s->rc = rc;
        if (s->kind == S_HOME) { home_exited(s, rc); return; }
        if (going_down) return;
        long long ran = now_ms() - s->t_start;
        s->fails = ran > 30000 ? 0 : s->fails + 1;
        s->t_next = now_ms() + (s->fails <= 1 ? 1000 : s->fails < 6 ? 1000LL << (s->fails - 1) : 30000);
        logm("%s ended (code %d after %lld s)%s", s->name, rc, ran / 1000, s->want ? " - restarting" : "");
        if (s->fails >= 2 && !strncmp(s->cmd, WPA_LITE, strlen(WPA_LITE))) {   /* the small wpa_supplicant keeps failing: Arch's */
            char c[200]; snprintf(c, sizeof c, "/usr/bin/wpa_supplicant%s", s->cmd + strlen(WPA_LITE)); snprintf(s->cmd, sizeof s->cmd, "%s", c);
            s->fails = 0; s->t_next = now_ms() + 500; logm("%s: the small wpa_supplicant failed - using /usr/bin/wpa_supplicant", s->name);
        }
        return;
    }
}
static void reap(void) { int st; pid_t p; while ((p = waitpid(-1, &st, WNOHANG)) > 0) child_exited(p, st); }

/* run and wait (start-up steps); other children are reaped meanwhile, the watchdog stays fed */
static int run_wait(const char *cmd, int timeout_s, const char *logname) {   /* never called from child_exited(): no nesting */
    long long end = now_ms() + timeout_s * 1000LL; pid_t p = spawn_cmd(cmd, logname, 0);
    if (p < 0) return -1;
    rw_pid = p; rw_done = 0;
    for (;;) {
        reap();
        if (rw_done) { int rc = WIFEXITED(rw_st) ? WEXITSTATUS(rw_st) : 128 + WTERMSIG(rw_st); rw_pid = -1; if (rc) logm("%s: exit %d", cmd, rc); return rc; }
        if (now_ms() > end) { int st; kill(-p, SIGKILL); kill(p, SIGKILL); waitpid(p, &st, 0); rw_pid = -1; logm("%s: TIMEOUT after %d s", cmd, timeout_s); return -2; }
        wd_pet(); usleep(10000);
    }
}

static int gui_ok(void) { return access(GUI, X_OK) == 0 && access("/dev/fb0", F_OK) == 0 && !cmdline_has("bongo.text=1") && !cmdline_has("bongo.safe=1"); }
static void svc_start(svc_t *s) {
    if (s->pid > 0 || going_down) return;
    if (s->cond[0] && access(s->cond, F_OK) != 0) { s->t_next = 0; return; }
    if (s->kind == S_HOME) {
        if (restore_pid > 0) { s->t_next = now_ms() + 200; return; }      /* the console is still being put back */
        if (splash_pid > 0) {                                               /* the animation finishes first (at most 6 s more) */
            if (!splash_dead) { kill(splash_pid, SIGUSR1); splash_dead = now_ms() + 6000; }
            if (now_ms() < splash_dead) { s->t_next = now_ms() + 50; return; }
            kill(splash_pid, SIGKILL); logm("splash: did not finish in time"); splash_pid = -1;
        }
        s->is_text = !(gui_ok() && s->fails < 3 && !s->is_text);
        s->pid = spawn_cmd(s->is_text ? LIBEXEC "/session --text" : GUI, NULL, SP_TTY);
    } else s->pid = spawn_cmd(s->cmd, s->name, 0);
    s->t_start = now_ms(); s->t_next = 0; s->starts++;
    if (s->post[0]) s->t_post = now_ms() + 2500;
    if (s->pid < 0) { s->pid = 0; s->t_next = now_ms() + 5000; }
    logm("started %s (pid %d)%s", s->name, s->pid, s->kind == S_HOME ? (s->is_text ? " - text home" : " - graphical home") : "");
}
static void svc_stop(svc_t *s) {
    s->want = 0; s->t_next = 0;
    if (s->pid > 0) { kill(-s->pid, SIGTERM); kill(s->pid, SIGTERM); logm("stopping %s", s->name); }
}
static void home_exited(svc_t *s, int rc) {
    long long ran = now_ms() - s->t_start;
    if (going_down) return;
    if (!s->is_text) {
        restore_pid = spawn_cmd(GUI " --restore", NULL, SP_TTY);
        if (rc == 10) { s->is_text = 1; s->fails = 0; }                      /* "Text mode" was chosen on the home screen */
        else { s->fails = ran < 20000 ? s->fails + 1 : 0; s->is_text = 0; if (rc) logm("bongo-home ended with code %d", rc); }
        if (s->fails >= 3) logm("the graphical home keeps stopping - text home");
    } else { s->is_text = 0; s->fails = 0; }                                 /* the text home returns when [G] is pressed */
    s->t_next = now_ms() + (s->is_text ? 300 : 1000);
}

/* ------------------------------------------------------------------ hardware: coldplug, uevents, power button */
static int ue_fd = -1;
static void walk_modalias(const char *dir, int depth, char **argv, int *n, char *pool, size_t *used, size_t cap) {
    DIR *d; struct dirent *e; char p[600]; static char b[8192];
    if (depth > 24 || !(d = opendir(dir))) return;
    while ((e = readdir(d)) && *n < 4000) {
        if (e->d_name[0] == '.') continue;
        if (snprintf(p, sizeof p, "%s/%s", dir, e->d_name) >= (int)sizeof p) continue;
        if (e->d_type == DT_DIR) { walk_modalias(p, depth + 1, argv, n, pool, used, cap); continue; }
        if (e->d_type != DT_REG || strcmp(e->d_name, "modalias") || read_file(p, b, sizeof b) <= 0) continue;
        chomp(b); size_t l = strlen(b) + 1;
        if (!b[0] || *used + l > cap) continue;
        int dup = 0; for (int i = 4; i < *n; i++) if (!strcmp(argv[i], b)) { dup = 1; break; }
        if (dup) continue;
        memcpy(pool + *used, b, l); argv[(*n)++] = pool + *used; *used += l;
    }
    closedir(d);
}
static void coldplug_start(void) {
    pid_t p = fork();
    if (p != 0) { coldplug_pid = p; return; }
    child_reset();
    /* every modalias under /sys/devices + modules-load.d, all in ONE modprobe call (-b = honour blacklists) */
    static char *argv[4096]; static char pool[256 * 1024]; size_t used = 0; int n = 0;
    argv[n++] = "/usr/bin/modprobe"; argv[n++] = "-a"; argv[n++] = "-b"; argv[n++] = "-q";
    DIR *d; struct dirent *e; char p2[600];
    walk_modalias("/sys/devices", 0, argv, &n, pool, &used, sizeof pool);
    if ((d = opendir("/etc/modules-load.d"))) {
        while ((e = readdir(d))) {
            if (e->d_name[0] == '.') continue;
            snprintf(p2, sizeof p2, "/etc/modules-load.d/%s", e->d_name);
            static char mb[2048]; char *l, *sv;
            if (read_file(p2, mb, sizeof mb) <= 0) continue;
            for (l = strtok_r(mb, "\n", &sv); l; l = strtok_r(NULL, "\n", &sv)) {
                while (*l == ' ') l++; chomp(l);
                if (!*l || *l == '#' || used + strlen(l) + 1 > sizeof pool || n >= 4090) continue;
                size_t k = strlen(l) + 1; memcpy(pool + used, l, k); argv[n++] = pool + used; used += k;
            }
        }
        closedir(d);
    }
    argv[n] = NULL;
    int nul = open("/dev/null", O_RDWR); dup2(nul, 0); dup2(nul, 1); dup2(nul, 2);
    execve(argv[0], argv, ENVP); _exit(127);
}
static void trigger(const char *cls) {                /* replay "add" for devices that were there before we listened */
    char p[300]; DIR *d = opendir(cls); struct dirent *e;
    if (!d) return;
    while ((e = readdir(d))) { if (e->d_name[0] == '.') continue; snprintf(p, sizeof p, "%s/%s/uevent", cls, e->d_name); write_file(p, "add"); }
    closedir(d);
}
static int pwr_fd[6], npwr;
static void power_scan_one(const char *ev) {
    char p[160], name[128]; int fd;
    snprintf(p, sizeof p, "/sys/class/input/%s/device/name", ev);
    if (read_file(p, name, sizeof name) <= 0) return;
    if (!strstr(name, "Power Button")) return;
    snprintf(p, sizeof p, "/dev/input/%s", ev);
    for (int i = 0; i < 20 && access(p, F_OK) != 0; i++) usleep(10000);
    if (npwr >= 6 || (fd = open(p, O_RDONLY | O_NONBLOCK | O_CLOEXEC)) < 0) return;
    pwr_fd[npwr++] = fd; chomp(name); logm("power button: %s (%s)", p, name);
}
static void power_scan(void) {
    DIR *d = opendir("/sys/class/input"); struct dirent *e;
    for (int i = 0; i < npwr; i++) close(pwr_fd[i]);
    npwr = 0;
    if (!d) return;
    while ((e = readdir(d))) if (!strncmp(e->d_name, "event", 5)) power_scan_one(e->d_name);
    closedir(d);
}
static char mp_buf[16384]; static int mp_len, mp_cnt;
static void mp_queue(const char *alias) {
    int l = strlen(alias) + 1;
    for (int i = 0; i < mp_len; i += strlen(mp_buf + i) + 1) if (!strcmp(mp_buf + i, alias)) return;
    if (mp_len + l > (int)sizeof mp_buf || mp_cnt >= 250) return;
    memcpy(mp_buf + mp_len, alias, l); mp_len += l; mp_cnt++;
}
static void mp_flush(void) {                          /* one modprobe for everything that appeared meanwhile */
    static char *argv[260]; int n = 0;
    if (!mp_cnt || mp_pid > 0) return;
    argv[n++] = "/usr/bin/modprobe"; argv[n++] = "-a"; argv[n++] = "-b"; argv[n++] = "-q";
    for (int i = 0; i < mp_len && n < 258; i += strlen(mp_buf + i) + 1) argv[n++] = mp_buf + i;
    argv[n] = NULL;
    mp_pid = spawn_argv(argv, NULL, 0);
    mp_len = mp_cnt = 0;
}
static void wpa_ensure(const char *ifn);
static void uevent_handle(char *buf, int len) {
    const char *action = "", *subsys = "", *devname = "", *devtype = "", *modalias = "", *iface = "";
    for (int i = 0; i < len;) {
        char *kv = buf + i; int l = strlen(kv);
        if (!strncmp(kv, "ACTION=", 7)) action = kv + 7;
        else if (!strncmp(kv, "SUBSYSTEM=", 10)) subsys = kv + 10;
        else if (!strncmp(kv, "DEVNAME=", 8)) devname = kv + 8;
        else if (!strncmp(kv, "DEVTYPE=", 8)) devtype = kv + 8;
        else if (!strncmp(kv, "MODALIAS=", 9)) modalias = kv + 9;
        else if (!strncmp(kv, "INTERFACE=", 10)) iface = kv + 10;
        i += l + 1;
    }
    if (!strcmp(action, "add") && *modalias) mp_queue(modalias);       /* new hardware gets its driver (batched) */
    if (!strcmp(subsys, "block") && *devname && strncmp(devname, "zram", 4) && strncmp(devname, "loop", 4) && strncmp(devname, "dm-", 3)      /* (swap in RAM, disk images: nothing to mount) */
        && (!strcmp(devtype, "partition") || !strcmp(devtype, "disk"))) {
        if (!strcmp(action, "add")) { char *a[] = {LIBEXEC "/bongo-port", "hotplug", (char *)devname, NULL}; spawn_argv(a, "port", 0); }
        else if (!strcmp(action, "remove")) { char *a[] = {LIBEXEC "/bongo-port", "remove", (char *)devname, NULL}; spawn_argv(a, "port", 0); }
    }
    if (!strcmp(subsys, "net") && *iface && !strcmp(action, "add")) wpa_ensure(iface);
    if (!strcmp(subsys, "net") && *iface && !strcmp(action, "remove")) { char n[40]; snprintf(n, sizeof n, "wpa@%s", iface); svc_t *s = svc_find(n); if (s) svc_stop(s); }
    if (!strcmp(subsys, "input") && !strcmp(action, "add") && !strncmp(devname, "input/event", 11)) power_scan_one(devname + 6);
}
static void wpa_ensure(const char *ifn) {
    char p[128], n[40], cmd[200], post[160]; svc_t *s;
    snprintf(p, sizeof p, "/sys/class/net/%s/wireless", ifn);
    if (access(p, F_OK) != 0) { snprintf(p, sizeof p, "/sys/class/net/%s/phy80211", ifn); if (access(p, F_OK) != 0) return; }
    snprintf(n, sizeof n, "wpa@%s", ifn);
    if ((s = svc_find(n)) && s->pid > 0) return;
    snprintf(cmd, sizeof cmd, "%s -i %s -c /run/bongo/wpa.conf -D nl80211,wext", lite_ok(WPA_LITE) ? WPA_LITE : "/usr/bin/wpa_supplicant", ifn);
    if (!(s = svc_add(n, cmd, S_DAEMON))) return;
    snprintf(s->cond, sizeof s->cond, "/run/bongo/wpa.conf");
    snprintf(post, sizeof post, "/usr/bin/iw dev %s set power_save off", ifn); snprintf(s->post, sizeof s->post, "%s", post);
    s->want = 1;
    if (access("/run/bongo/wpa.conf", F_OK) == 0) { run_wait("/usr/bin/rfkill unblock all", 5, NULL); svc_start(s); }
}

/* ------------------------------------------------------------------ SSH on demand (inetd style) */
static int ssh_fd = -1;
static void ssh_listen(int on) {
    if (!on) { if (ssh_fd >= 0) { close(ssh_fd); ssh_fd = -1; logm("ssh: not listening (switched off)"); } return; }
    if (ssh_fd >= 0) return;
    struct sockaddr_in6 a = {0}; int one = 1, zero = 0;
    ssh_fd = socket(AF_INET6, SOCK_STREAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (ssh_fd < 0) return;
    setsockopt(ssh_fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one); setsockopt(ssh_fd, IPPROTO_IPV6, IPV6_V6ONLY, &zero, sizeof zero);
    a.sin6_family = AF_INET6; a.sin6_port = htons(22); a.sin6_addr = in6addr_any;
    if (bind(ssh_fd, (struct sockaddr *)&a, sizeof a) < 0 || listen(ssh_fd, 16) < 0) { logm("ssh: cannot listen: %s", strerror(errno)); close(ssh_fd); ssh_fd = -1; return; }
    logm("ssh: listening on port 22 (sshd starts per connection)");
}
static void ssh_accept(void) {
    int c = accept4(ssh_fd, NULL, NULL, SOCK_CLOEXEC);
    if (c < 0) return;
    if (ssh_sessions >= 16) { close(c); return; }
    for (int i = 0; i < 16; i++) if (ssh_pids[i] && now_ms() - ssh_t0[i] > 3000) ssh_lite_proven = 1;   /* a session is alive: it works */
    pid_t p = fork();
    if (p == 0) {
        child_reset();
        int nul = open("/dev/null", O_RDWR);
        dup2(c, 0); dup2(c, 1); dup2(nul, 2);
        for (int fd = 3; fd < 256; fd++) close(fd);
        char *a[] = {(char *)(!ssh_nolite && lite_ok(SSHD_LITE) ? SSHD_LITE : "/usr/bin/sshd"), "-i", NULL};
        execve(a[0], a, ENVP); _exit(127);
    }
    close(c);
    if (p > 0) for (int i = 0; i < 16; i++) if (!ssh_pids[i]) { ssh_pids[i] = p; ssh_t0[i] = now_ms(); ssh_sessions++; break; }
}

/* ------------------------------------------------------------------ syslog: /dev/log -> /run/log/syslog */
static int sl_fd = -1;
static void syslog_open(void) {
    struct sockaddr_un a = {.sun_family = AF_UNIX, .sun_path = "/dev/log"};
    unlink("/dev/log");
    sl_fd = socket(AF_UNIX, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
    if (sl_fd < 0 || bind(sl_fd, (struct sockaddr *)&a, sizeof a) < 0) { if (sl_fd >= 0) close(sl_fd); sl_fd = -1; return; }
    chmod("/dev/log", 0666);
}
static void syslog_read(void) {
    char b[1100], o[1200]; int n = recv(sl_fd, b, sizeof b - 1, 0), fd;
    if (n <= 0) return;
    b[n] = 0; char *m = b; if (*m == '<') { char *e = strchr(m, '>'); if (e) m = e + 1; }
    chomp(m);
    snprintf(o, sizeof o, "[%7.1f] %s\n", up_s(), m);
    log_cap(LOGDIR "/syslog", 512 * 1024);
    if ((fd = open(LOGDIR "/syslog", O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644)) >= 0) { (void)!write(fd, o, strlen(o)); close(fd); }
}

/* ------------------------------------------------------------------ the start-up animation (bongo-splash) */
static void splash_start(const char *bye) {
    if (access(LIBEXEC "/bongo-splash", X_OK) || !sw_get("splash") || cmdline_has("bongo.splash=0") || cmdline_has("bongo.text=1") || cmdline_has("bongo.safe=1")) return;
    char c[96]; snprintf(c, sizeof c, LIBEXEC "/bongo-splash%s%s", bye ? " --bye " : "", bye ? bye : "");
    splash_pid = spawn_cmd(c, "splash", 0); splash_dead = 0;
}
static void gpu_first(void) {                     /* the graphics driver before everything else: the animation moves to it early */
    static char al[4][300]; char p[300], b[64], *argv[10] = {"/usr/bin/modprobe", "-a", "-b", "-q"}; int n = 4, k = 0;
    DIR *d = opendir("/sys/bus/pci/devices"); struct dirent *e;
    if (!d) return;
    while ((e = readdir(d)) && k < 4) {
        if (e->d_name[0] == '.') continue;
        snprintf(p, sizeof p, "/sys/bus/pci/devices/%s/class", e->d_name);
        if (read_file(p, b, sizeof b) <= 0 || strncmp(b, "0x03", 4)) continue;
        snprintf(p, sizeof p, "/sys/bus/pci/devices/%s/modalias", e->d_name);
        if (read_file(p, al[k], sizeof al[k]) > 0) { chomp(al[k]); argv[n++] = al[k++]; }
    }
    closedir(d); argv[n] = NULL;
    if (k) { spawn_argv(argv, NULL, 0); logm("graphics driver first (%d device%s)", k, k > 1 ? "s" : ""); }
}

/* ------------------------------------------------------------------ going down */
static void shutdown_now(int how) {
    going_down = 1;
    logm("going down: %s", how == (int)RB_POWER_OFF ? "power off" : "reboot");
    svc_t *h = svc_find("home");
    if (h && h->pid > 0) {                              /* the home screen first: it saves its settings and gives the console back */
        kill(h->pid, SIGTERM);
        for (int i = 0; i < 300 && h->pid > 0; i++) { reap(); usleep(10000); }
    }
    if (splash_pid > 0) kill(splash_pid, SIGKILL);
    splash_start(how == (int)RB_AUTOBOOT ? "reboot" : "poweroff");   /* ignores SIGTERM: stays on screen until the SIGKILL below */
    for (int i = 0; i < nsvc; i++) if (svcs[i].pid > 0) { kill(-svcs[i].pid, SIGTERM); kill(svcs[i].pid, SIGTERM); }
    if (netd_pid > 0) kill(netd_pid, SIGTERM);
    for (int i = 0; i < 300; i++) { int left = 0; reap(); for (int k = 0; k < nsvc; k++) if (svcs[k].pid > 0) left++; if (!left) break; usleep(10000); }
    kill(-1, SIGTERM); for (int i = 0; i < 150; i++) { reap(); usleep(10000); }
    kill(-1, SIGKILL); for (int i = 0; i < 20; i++) { reap(); usleep(5000); }
    sync();
    char b[16384], *mp[128], *l, *sv; int n = 0;
    if (read_file("/proc/self/mounts", b, sizeof b) > 0)
        for (l = strtok_r(b, "\n", &sv); l && n < 128; l = strtok_r(NULL, "\n", &sv)) { char *s = strchr(l, ' '); if (s) { char *e = strchr(s + 1, ' '); if (e) *e = 0; mp[n++] = s + 1; } }
    for (int i = n - 1; i >= 0; i--) {                 /* real file systems, newest first; the API ones stay */
        const char *m = mp[i];
        if (!strcmp(m, "/") || !strncmp(m, "/proc", 5) || !strncmp(m, "/sys", 4) || !strncmp(m, "/dev", 4) || !strcmp(m, "/run") || !strcmp(m, "/tmp")) continue;
        if (umount2(m, 0) < 0) { sync(); umount2(m, MNT_DETACH); }
    }
    sync();
    logm("unmounted; root goes read-only");
    if (dlog_fd >= 0) { close(dlog_fd); dlog_fd = -1; }      /* our own log is the last file open for writing on / */
    if (mount(NULL, "/", NULL, MS_REMOUNT | MS_RDONLY, NULL) < 0) logm("root stays writable: %s", strerror(errno));
    sync();
    wd_disarm();
    reboot(how);
    for (;;) pause();
}

/* the kernel's slab caches: no per-CPU partial lists (a laptop does not need them) and the empty slabs go back to the page
   allocator - 24.8 -> 23.2 MB of unreclaimable slab on the Acer (2026-12-15). Merged caches appear as symlinks: skipped. */
static void slab_trim(void) {
    DIR *d = opendir("/sys/kernel/slab"); struct dirent *e; char p[300];
    if (!d) return;
    while ((e = readdir(d))) {
        if (e->d_name[0] == '.' || e->d_type == DT_LNK) continue;
        snprintf(p, sizeof p, "/sys/kernel/slab/%s/cpu_partial", e->d_name); write_file(p, "0");
        snprintf(p, sizeof p, "/sys/kernel/slab/%s/shrink", e->d_name); write_file(p, "1");
    }
    closedir(d);
}

/* ------------------------------------------------------------------ status + control fifo */
static void status_write(void) {
    char b[4096]; int n = 0; FILE *f;
    n += snprintf(b + n, sizeof b - n, "init bongo-init  mode %s  up %.0f s  healthy %d\n", mode_trial ? "trial" : "bongo", up_s(), healthy);
    for (int i = 0; i < nsvc; i++) { svc_t *s = &svcs[i];
        n += snprintf(b + n, sizeof b - n, "svc %-14s %-8s pid %-6d starts %d%s\n", s->name, s->pid > 0 ? "running" : s->want ? "waiting" : "stopped", s->pid, s->starts,
                      s->kind == S_HOME ? (s->is_text ? "  (text home)" : "  (graphical)") : ""); }
    n += snprintf(b + n, sizeof b - n, "svc %-14s %-8s pid %-6d\n", "netd", netd_pid > 0 ? "running" : "stopped", netd_pid > 0 ? netd_pid : 0);
    n += snprintf(b + n, sizeof b - n, "ssh %s  sessions %d\n", ssh_fd >= 0 ? "listening" : "off", ssh_sessions);
    for (int i = 0; i < NSW; i++) n += snprintf(b + n, sizeof b - n, "switch %-10s %-3s  %s\n", SW[i].name, sw_get(SW[i].name) ? "on" : "off", SW[i].what);
    if ((f = fopen(STATUSF ".tmp", "w"))) { fputs(b, f); fclose(f); rename(STATUSF ".tmp", STATUSF); }
}
static void netd_start(void);
static void coldplug_again(void) { if (coldplug_pid > 0) return; coldplug_start(); }
static void ctl_line(char *l) {
    char a[32] = "", b[48] = "", c[16] = ""; svc_t *s;
    sscanf(l, "%31s %47s %15s", a, b, c);
    logm("ctl: %s", l);
    if (!strcmp(a, "poweroff")) shutdown_now(RB_POWER_OFF);
    else if (!strcmp(a, "reboot")) shutdown_now(RB_AUTOBOOT);
    else if (!strcmp(a, "status")) status_write();
    else if (!strcmp(b, "netd") && (!strcmp(a, "restart") || !strcmp(a, "start"))) { if (netd_pid > 0) kill(netd_pid, SIGTERM); netd_pid = -2; }
    else if (!strncmp(b, "wpa@", 4) && (!strcmp(a, "start") || !strcmp(a, "restart"))) {
        if ((s = svc_find(b)) && s->pid > 0 && !strcmp(a, "restart")) { kill(s->pid, SIGTERM); s->want = 1; s->fails = 0; s->t_next = now_ms() + 300; }
        else { if (s) s->want = 1; wpa_ensure(b + 4); }
    }
    else if ((s = svc_find(b))) {
        if (!strcmp(a, "stop")) svc_stop(s);
        else if (!strcmp(a, "start")) { s->want = 1; s->fails = 0; if (s->pid <= 0) svc_start(s); }
        else if (!strcmp(a, "restart")) { s->want = 1; s->fails = 0; if (s->pid > 0) { kill(-s->pid, SIGTERM); kill(s->pid, SIGTERM); s->t_next = now_ms() + 300; } else svc_start(s); }
    }
    else if (!strcmp(a, "switch") && b[0] && c[0]) {
        int on = !strcmp(c, "on"); const sw_t *w = NULL;
        for (int i = 0; i < NSW; i++) if (!strcmp(SW[i].name, b)) w = &SW[i];
        if (!w) return;
        sw_set(b, on); sw_write_blacklist();
        if (w->mods_rm) {
            if (on) coldplug_again();
            else { char cmd[300]; snprintf(cmd, sizeof cmd, "/usr/bin/modprobe -r -q %s", w->mods_rm); spawn_cmd(cmd, NULL, 0); }
        }
        if (!strcmp(b, "ssh")) ssh_listen(on);
        if (!strcmp(b, "beacon") && (s = svc_find("beacon"))) { if (on) { s->want = 1; svc_start(s); } else svc_stop(s); }
        status_write();
    }
}

/* ================================================================== the DNS helper (a service of its own) */
#include "dns.inc"

/* ================================================================== netd: DHCP client + DNS + clock (a child of PID 1) */
typedef struct {
    int idx, used, wifi, carrier, st, tries, ll, pfd, ufd, ndns;
    char name[IFNAMSIZ]; uint8_t mac[6];
    uint32_t xid, ip, srv, mask, gw, dns[3], want_ip, lease, offer_ip, offer_srv;
    long long t_next, t_bound, t_lost, t_start;
} nif_t;
static nif_t nif[8];
static int rt_fd = -1, ntp_ok; static long long ntp_next;
static uint32_t ntp_srv[2]; static int nntp;
enum { D_DOWN, D_DISCOVER, D_REQUEST, D_BOUND, D_RENEW, D_REBIND };

static int nrun(const char *fmt, ...) {               /* run an `ip ...` command and wait */
    char cmd[300]; va_list ap; va_start(ap, fmt); vsnprintf(cmd, sizeof cmd, fmt, ap); va_end(ap);
    pid_t p = spawn_cmd(cmd, NULL, 0); int st = 0;
    if (p > 0) waitpid(p, &st, 0);
    return WIFEXITED(st) ? WEXITSTATUS(st) : -1;
}
static void nlog(const char *fmt, ...) {
    char m[400]; va_list ap; va_start(ap, fmt); vsnprintf(m, sizeof m, fmt, ap); va_end(ap);
    logm("net: %s", m);
}
static const char *ipstr(uint32_t a) { static char b[4][20]; static int k; struct in_addr x = {a}; k = (k + 1) & 3; inet_ntop(AF_INET, &x, b[k], 20); return b[k]; }
static uint16_t csum(const void *d, int n, uint32_t s) {
    const uint8_t *p = d; for (int i = 0; i + 1 < n; i += 2) s += (p[i] << 8) | p[i + 1];
    if (n & 1) s += p[n - 1] << 8;
    while (s >> 16) s = (s & 0xffff) + (s >> 16);
    return htons(~s & 0xffff);
}
struct dhcp { uint8_t op, htype, hlen, hops; uint32_t xid; uint16_t secs, flags; uint32_t ciaddr, yiaddr, siaddr, giaddr; uint8_t chaddr[16], sname[64], file[128]; uint32_t cookie; uint8_t opt[312]; } __attribute__((packed));

static void lease_load(nif_t *f) {
    char p[96], b[128]; snprintf(p, sizeof p, "/var/lib/bongo/dhcp-%s", f->name);
    if (read_file(p, b, sizeof b) > 0) { char *s = strstr(b, "ip="); if (s) { chomp(s); struct in_addr a; if (inet_pton(AF_INET, s + 3, &a) == 1) f->want_ip = a.s_addr; } }
}
static void lease_save(nif_t *f) { char p[96], b[64]; snprintf(p, sizeof p, "/var/lib/bongo/dhcp-%s", f->name); snprintf(b, sizeof b, "ip=%s\n", ipstr(f->ip)); write_file(p, b); }

static int dhcp_build(nif_t *f, struct dhcp *m, int type) {
    uint8_t *o = m->opt; char host[64] = "bongo";
    memset(m, 0, sizeof *m);
    m->op = 1; m->htype = 1; m->hlen = 6; m->xid = f->xid; m->cookie = htonl(0x63825363);
    memcpy(m->chaddr, f->mac, 6);
    m->secs = htons((uint16_t)((now_ms() - f->t_start) / 1000));
    if (f->st == D_RENEW || f->st == D_REBIND) m->ciaddr = f->ip; else m->flags = htons(0x8000);   /* broadcast replies: no IP yet */
    *o++ = 53; *o++ = 1; *o++ = type;
    *o++ = 61; *o++ = 7; *o++ = 1; memcpy(o, f->mac, 6); o += 6;
    if (type == 3 && f->st == D_REQUEST) { *o++ = 50; *o++ = 4; memcpy(o, &f->offer_ip, 4); o += 4; *o++ = 54; *o++ = 4; memcpy(o, &f->offer_srv, 4); o += 4; }
    if (type == 1 && f->want_ip) { *o++ = 50; *o++ = 4; memcpy(o, &f->want_ip, 4); o += 4; }
    gethostname(host, sizeof host - 1); host[63] = 0;
    { int hl = strlen(host); if (hl > 0 && hl < 60) { *o++ = 12; *o++ = hl; memcpy(o, host, hl); o += hl; } }
    *o++ = 57; *o++ = 2; *o++ = 0x05; *o++ = 0xdc;
    *o++ = 55; *o++ = 7; *o++ = 1; *o++ = 3; *o++ = 6; *o++ = 15; *o++ = 28; *o++ = 42; *o++ = 51;
    *o++ = 255;
    return (int)(o - (uint8_t *)m);
}
static void dhcp_send(nif_t *f, int type) {
    struct dhcp m; int len = dhcp_build(f, &m, type);
    if (len < 300) len = 300;
    if (f->st == D_RENEW || f->st == D_REBIND) {       /* we have an address: plain UDP */
        struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(67)};
        a.sin_addr.s_addr = f->st == D_RENEW ? f->srv : INADDR_BROADCAST;
        sendto(f->ufd, &m, len, 0, (struct sockaddr *)&a, sizeof a);
        return;
    }
    uint8_t pk[600]; int tot = 28 + len;                /* no address yet: hand-made IP/UDP through a packet socket */
    memset(pk, 0, 28);
    pk[0] = 0x45; pk[2] = tot >> 8; pk[3] = tot & 255; pk[8] = 64; pk[9] = 17;
    memset(pk + 16, 0xff, 4);
    *(uint16_t *)(pk + 10) = csum(pk, 20, 0);
    pk[20] = 0; pk[21] = 68; pk[22] = 0; pk[23] = 67; pk[24] = (len + 8) >> 8; pk[25] = (len + 8) & 255;
    memcpy(pk + 28, &m, len);
    { uint32_t s = 0xffff + 0xffff + 17 + len + 8; *(uint16_t *)(pk + 26) = csum(pk + 20, len + 8, s); if (!*(uint16_t *)(pk + 26)) *(uint16_t *)(pk + 26) = 0xffff; }
    struct sockaddr_ll a = {.sll_family = AF_PACKET, .sll_protocol = htons(ETH_P_IP), .sll_ifindex = f->idx, .sll_halen = 6};
    memset(a.sll_addr, 0xff, 6);
    sendto(f->pfd, pk, tot, 0, (struct sockaddr *)&a, sizeof a);
}
static void sock_open(nif_t *f) {
    if (f->pfd < 0) {
        static struct sock_filter code[] = {                       /* only UDP to port 68 */
            {0x30, 0, 0, 9}, {0x15, 0, 6, 17}, {0x28, 0, 0, 6}, {0x45, 4, 0, 0x1fff},
            {0xb1, 0, 0, 0}, {0x48, 0, 0, 2}, {0x15, 0, 1, 68}, {0x6, 0, 0, 0xffff}, {0x6, 0, 0, 0}};
        struct sock_fprog prog = {sizeof code / sizeof code[0], code};
        struct sockaddr_ll a = {.sll_family = AF_PACKET, .sll_protocol = htons(ETH_P_IP), .sll_ifindex = f->idx};
        f->pfd = socket(AF_PACKET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, htons(ETH_P_IP));
        if (f->pfd >= 0) { setsockopt(f->pfd, SOL_SOCKET, SO_ATTACH_FILTER, &prog, sizeof prog); bind(f->pfd, (struct sockaddr *)&a, sizeof a); }
    }
    if (f->ufd < 0) {
        int one = 1; struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(68)};
        f->ufd = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, 0);
        if (f->ufd >= 0) {
            setsockopt(f->ufd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one); setsockopt(f->ufd, SOL_SOCKET, SO_BROADCAST, &one, sizeof one);
            setsockopt(f->ufd, SOL_SOCKET, SO_BINDTODEVICE, f->name, strlen(f->name) + 1);
            if (bind(f->ufd, (struct sockaddr *)&a, sizeof a) < 0) nlog("%s: udp 68: %s", f->name, strerror(errno));
        }
    }
}
static void sock_close(nif_t *f, int both) { if (f->pfd >= 0) { close(f->pfd); f->pfd = -1; } if (both && f->ufd >= 0) { close(f->ufd); f->ufd = -1; } }
static int metric(nif_t *f) { return f->wifi ? 600 : 100; }
/* programs ask our DNS helper (dns.inc); the network's own server stands behind it, should the helper ever be missing */
static void resolv_write(const char *second) {
    char b[300];
    snprintf(b, sizeof b, "# written by bongo-init (netd); 127.0.0.1 is its DNS helper, the name servers it asks are in " DNS_UP "\nnameserver 127.0.0.1\nnameserver %s\noptions timeout:4 attempts:1\n", second);
    write_file(RESOLV ".tmp", b); rename(RESOLV ".tmp", RESOLV);
}
static void dns_write(void) {
    nif_t *best = NULL; char b[256] = "# written by bongo-init (netd)\n";
    for (int i = 0; i < 8; i++) if (nif[i].used && nif[i].st >= D_BOUND && nif[i].ndns && (!best || metric(&nif[i]) < metric(best))) best = &nif[i];
    if (!best) return;
    b[0] = 0; for (int k = 0; k < best->ndns; k++) snprintf(b + strlen(b), sizeof b - strlen(b), "%s\n", ipstr(best->dns[k]));
    snprintf(b + strlen(b), sizeof b - strlen(b), "+1.1.1.1\n+8.8.8.8\n");                   /* (+ = only when the network's own servers are silent) */
    write_file(DNS_UP ".tmp", b); rename(DNS_UP ".tmp", DNS_UP);
    resolv_write(ipstr(best->dns[0]));
}
static void ll_set(nif_t *f, int on) {
    if (on == f->ll) return;
    char a[24]; snprintf(a, sizeof a, "169.254.%d.%d", 1 + f->mac[4] % 254, 1 + f->mac[5] % 254);
    nrun("/usr/bin/ip addr %s %s/16 dev %s scope link", on ? "add" : "del", a, f->name);
    f->ll = on; if (on) nlog("%s: no DHCP answer - link-local address %s", f->name, a);
}
static void dhcp_flush(nif_t *f) { if (f->ip) nrun("/usr/bin/ip -4 addr flush dev %s scope global", f->name); f->ip = 0; }
static void dhcp_begin(nif_t *f) {
    f->st = D_DISCOVER; f->tries = 0; f->xid = (uint32_t)random(); f->t_start = now_ms(); f->t_next = now_ms();
    sock_open(f);
}
static void dhcp_bound(nif_t *f, struct dhcp *m, uint32_t lease, uint32_t mask, uint32_t gw, uint32_t *dns, int ndns) {
    int pfx = __builtin_popcount(ntohl(mask ? mask : htonl(0xffffff00)));
    uint32_t old = f->ip;
    if (old && old != m->yiaddr) dhcp_flush(f);
    f->ip = m->yiaddr; f->mask = mask; f->gw = gw; f->lease = lease ? lease : 3600; f->ndns = ndns; memcpy(f->dns, dns, sizeof f->dns);
    if (!f->srv) f->srv = f->offer_srv;
    nrun("/usr/bin/ip addr replace %s/%d brd + dev %s valid_lft %u preferred_lft %u", ipstr(f->ip), pfx, f->name, f->lease, f->lease);
    if (gw) nrun("/usr/bin/ip route replace default via %s dev %s metric %d proto dhcp", ipstr(gw), f->name, metric(f));
    if (old != f->ip) nlog("%s: address %s/%d, router %s, lease %u s", f->name, ipstr(f->ip), pfx, ipstr(gw), f->lease);
    f->st = D_BOUND; f->t_bound = now_ms(); f->t_next = now_ms() + f->lease * 500LL; f->tries = 0;
    sock_close(f, 0); ll_set(f, 0); lease_save(f); dns_write();
    if (!ntp_ok) ntp_next = now_ms() + 500;
}
static void dhcp_recv(nif_t *f, uint8_t *b, int n, int raw) {
    struct dhcp *m; uint8_t *o, *end; int type = 0, ndns = 0; uint32_t sid = 0, lease = 0, mask = 0, gw = 0, dns[3] = {0};
    if (raw) {                                                      /* strip IP + UDP */
        if (n < 28 || (b[0] >> 4) != 4) return;
        int ihl = (b[0] & 15) * 4; if (n < ihl + 8 || b[9] != 17 || b[ihl + 3] != 68) return;
        b += ihl + 8; n -= ihl + 8;
    }
    if (n < 240) return;
    m = (struct dhcp *)b;
    if (m->op != 2 || m->xid != f->xid || memcmp(m->chaddr, f->mac, 6) || m->cookie != htonl(0x63825363)) return;
    o = m->opt; end = b + n;
    while (o < end && *o != 255) {
        if (*o == 0) { o++; continue; }
        if (o + 2 > end || o + 2 + o[1] > end) break;
        int c = o[0], l = o[1]; uint8_t *v = o + 2;
        if (c == 53 && l >= 1) type = v[0];
        else if (c == 54 && l >= 4) memcpy(&sid, v, 4);
        else if (c == 51 && l >= 4) lease = ntohl(*(uint32_t *)v);
        else if (c == 1 && l >= 4) memcpy(&mask, v, 4);
        else if (c == 3 && l >= 4) memcpy(&gw, v, 4);
        else if (c == 6) for (int k = 0; k + 4 <= l && ndns < 3; k += 4) { uint32_t x; int seen = 0; memcpy(&x, v + k, 4); for (int j = 0; j < ndns; j++) if (dns[j] == x) seen = 1; if (!seen) dns[ndns++] = x; }
        else if (c == 42) for (int k = 0; k + 4 <= l && nntp < 2; k += 4) { uint32_t x; memcpy(&x, v + k, 4); int seen = 0; for (int j = 0; j < nntp; j++) if (ntp_srv[j] == x) seen = 1; if (!seen) ntp_srv[nntp++] = x; }
        o += 2 + l;
    }
    if (type == 2 && f->st == D_DISCOVER) {                          /* OFFER */
        f->offer_ip = m->yiaddr; f->offer_srv = sid; f->st = D_REQUEST; f->tries = 0; f->t_next = now_ms();
    } else if (type == 5 && (f->st == D_REQUEST || f->st == D_RENEW || f->st == D_REBIND)) {    /* ACK */
        if (sid) f->srv = sid;
        dhcp_bound(f, m, lease, mask, gw, dns, ndns);
    } else if (type == 6 && f->st != D_BOUND) {                     /* NAK */
        nlog("%s: the router said no (NAK) - asking again", f->name);
        f->want_ip = 0; dhcp_flush(f); dhcp_begin(f);
    }
}
static void dhcp_timer(nif_t *f) {
    long long t = now_ms();
    if (!f->carrier) {
        if (f->t_lost && t - f->t_lost > 5000 && (f->ip || f->ll || f->st != D_DOWN)) { nlog("%s: link down", f->name); dhcp_flush(f); ll_set(f, 0); f->st = D_DOWN; sock_close(f, 1); dns_write(); }
        return;
    }
    if (f->st == D_DOWN) dhcp_begin(f);
    if (t < f->t_next) return;
    switch (f->st) {
    case D_DISCOVER:
        if (f->tries == 0) f->xid = (uint32_t)random();
        dhcp_send(f, 1); f->tries++;
        if (t - f->t_start > 12000 && !f->ip) ll_set(f, 1);
        f->t_next = t + (f->tries < 4 ? 1000LL << (f->tries - 1) : (f->ll ? 20000 : 8000));
        break;
    case D_REQUEST:
        if (f->tries >= 4) { f->st = D_DISCOVER; f->tries = 0; f->t_next = t; break; }
        dhcp_send(f, 3); f->tries++; f->t_next = t + (1000LL << (f->tries - 1));
        break;
    case D_BOUND:                                                    /* T1: renew with the server */
        f->st = D_RENEW; f->tries = 0; f->xid = (uint32_t)random(); /* fall through */
    case D_RENEW:
        if (t - f->t_bound > f->lease * 875LL) { f->st = D_REBIND; f->tries = 0; f->t_next = t; break; }
        dhcp_send(f, 3); f->tries++; f->t_next = t + 60000;
        break;
    case D_REBIND:
        if (t - f->t_bound > f->lease * 1000LL) { nlog("%s: lease expired", f->name); dhcp_flush(f); dhcp_begin(f); break; }
        dhcp_send(f, 3); f->tries++; f->t_next = t + 30000;
        break;
    }
}
static nif_t *nif_get(int idx) { for (int i = 0; i < 8; i++) if (nif[i].used && nif[i].idx == idx) return &nif[i]; return NULL; }
static void link_msg(struct nlmsghdr *h) {
    struct ifinfomsg *ifi = NLMSG_DATA(h); struct rtattr *a; int len = IFLA_PAYLOAD(h); nif_t *f;
    char name[IFNAMSIZ] = ""; uint8_t mac[6] = {0}; int oper = -1, hasmac = 0;
    if (ifi->ifi_type != 1 /* ARPHRD_ETHER */ || (ifi->ifi_flags & IFF_LOOPBACK)) return;
    for (a = IFLA_RTA(ifi); RTA_OK(a, len); a = RTA_NEXT(a, len)) {
        if (a->rta_type == IFLA_IFNAME) snprintf(name, sizeof name, "%s", (char *)RTA_DATA(a));
        else if (a->rta_type == IFLA_ADDRESS && RTA_PAYLOAD(a) == 6) { memcpy(mac, RTA_DATA(a), 6); hasmac = 1; }
        else if (a->rta_type == IFLA_OPERSTATE) oper = *(uint8_t *)RTA_DATA(a);
    }
    f = nif_get(ifi->ifi_index);
    if (h->nlmsg_type == RTM_DELLINK) { if (f) { sock_close(f, 1); f->used = 0; } return; }
    if (!name[0] || !strncmp(name, "veth", 4) || !strncmp(name, "docker", 6) || !strncmp(name, "virbr", 5)) return;
    if (!f) {
        for (int i = 0; i < 8; i++) if (!nif[i].used) { f = &nif[i]; break; }
        if (!f) return;
        memset(f, 0, sizeof *f); f->used = 1; f->idx = ifi->ifi_index; f->pfd = f->ufd = -1;
        snprintf(f->name, sizeof f->name, "%s", name);
        { char p[96]; snprintf(p, sizeof p, "/sys/class/net/%s/wireless", name); f->wifi = access(p, F_OK) == 0; if (!f->wifi) { snprintf(p, sizeof p, "/sys/class/net/%s/phy80211", name); f->wifi = access(p, F_OK) == 0; } }
        lease_load(f);
        nlog("%s: %s adapter", name, f->wifi ? "Wi-Fi" : "wired");
    }
    if (hasmac) memcpy(f->mac, mac, 6);
    if (!(ifi->ifi_flags & IFF_UP) && !f->wifi) nrun("/usr/bin/ip link set %s up", name);
    int car = (ifi->ifi_flags & IFF_UP) && (oper == 6 || (oper <= 0 && (ifi->ifi_flags & IFF_LOWER_UP)));
    if (car && !f->carrier) {                                       /* (re)connected: ask again, hoping for the same address (it stays meanwhile) */
        f->carrier = 1; f->t_lost = 0;
        if (f->ip) f->want_ip = f->ip;
        dhcp_begin(f);
    } else if (!car && f->carrier) { f->carrier = 0; f->t_lost = now_ms(); }
}
static void rt_read(void) {
    char b[16384]; int n = recv(rt_fd, b, sizeof b, 0); struct nlmsghdr *h;
    if (n <= 0) return;
    for (h = (struct nlmsghdr *)b; NLMSG_OK(h, (unsigned)n); h = NLMSG_NEXT(h, n))
        if (h->nlmsg_type == RTM_NEWLINK || h->nlmsg_type == RTM_DELLINK) link_msg(h);
}
static void rt_open(void) {
    struct sockaddr_nl a = {.nl_family = AF_NETLINK, .nl_groups = RTMGRP_LINK};
    struct { struct nlmsghdr h; struct ifinfomsg i; } r = {{sizeof r, RTM_GETLINK, NLM_F_REQUEST | NLM_F_DUMP, 1, 0}, {.ifi_family = AF_UNSPEC}};
    rt_fd = socket(AF_NETLINK, SOCK_RAW | SOCK_CLOEXEC, NETLINK_ROUTE);
    bind(rt_fd, (struct sockaddr *)&a, sizeof a);
    send(rt_fd, &r, sizeof r, 0);
}
/* -- clock: SNTP, then the hardware clock */
static int ntp_query(struct sockaddr_in *sa, double *off) {
    uint8_t p[48] = {0x23}; struct timespec t1, t4; int s = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0), r = -1; struct pollfd pf;
    if (s < 0) return -1;
    clock_gettime(CLOCK_REALTIME, &t1);
    if (sendto(s, p, 48, 0, (struct sockaddr *)sa, sizeof *sa) == 48) {
        pf.fd = s; pf.events = POLLIN;
        if (poll(&pf, 1, 2000) == 1 && recv(s, p, 48, 0) == 48 && (p[0] & 7) == 4 && p[1] >= 1 && p[1] <= 15) {
            clock_gettime(CLOCK_REALTIME, &t4);
            double a1 = t1.tv_sec + t1.tv_nsec / 1e9, a4 = t4.tv_sec + t4.tv_nsec / 1e9;
            double a2 = (double)ntohl(*(uint32_t *)(p + 32)) - 2208988800.0 + ntohl(*(uint32_t *)(p + 36)) / 4294967296.0;
            double a3 = (double)ntohl(*(uint32_t *)(p + 40)) - 2208988800.0 + ntohl(*(uint32_t *)(p + 44)) / 4294967296.0;
            *off = ((a2 - a1) + (a3 - a4)) / 2; r = 0;
        }
    }
    close(s); return r;
}
static void ntp_sync(void) {
    const char *names[] = {"time.google.com", "pool.ntp.org", "time.cloudflare.com"}; struct sockaddr_in sa = {.sin_family = AF_INET, .sin_port = htons(123)};
    double off = 0; char used[64] = ""; int ok = 0;
    for (int i = 0; i < nntp && !ok; i++) { sa.sin_addr.s_addr = ntp_srv[i]; if (ntp_query(&sa, &off) == 0) { ok = 1; snprintf(used, sizeof used, "%s", ipstr(ntp_srv[i])); } }
    for (int i = 0; i < 3 && !ok; i++) {
        struct addrinfo h = {.ai_family = AF_INET, .ai_socktype = SOCK_DGRAM}, *res = NULL;
        if (getaddrinfo(names[i], "123", &h, &res) == 0 && res) {
            memcpy(&sa, res->ai_addr, sizeof sa); freeaddrinfo(res);
            if (ntp_query(&sa, &off) == 0) { ok = 1; snprintf(used, sizeof used, "%s", names[i]); }
        }
    }
    if (!ok) { ntp_next = now_ms() + (ntp_ok ? 3600000LL : 60000LL); return; }
    if (off > 0.25 || off < -0.25) {
        struct timespec t; clock_gettime(CLOCK_REALTIME, &t);
        double n = t.tv_sec + t.tv_nsec / 1e9 + off; t.tv_sec = (time_t)n; t.tv_nsec = (long)((n - t.tv_sec) * 1e9);
        clock_settime(CLOCK_REALTIME, &t);
        int rfd = open("/dev/rtc0", O_WRONLY | O_CLOEXEC);
        if (rfd >= 0) { time_t s = time(NULL); struct tm g; gmtime_r(&s, &g); struct rtc_time r = {g.tm_sec, g.tm_min, g.tm_hour, g.tm_mday, g.tm_mon, g.tm_year, 0, 0, 0}; ioctl(rfd, RTC_SET_TIME, &r); close(rfd); }
        nlog("clock set from %s (it was %+.2f s off)", used, -off);
    }
    { char b[160]; snprintf(b, sizeof b, "synced=1\nserver=%s\noffset=%.3f\nat=%ld\n", used, off, (long)time(NULL)); write_file("/run/bongo/ntp", b); }
    ntp_ok = 1; ntp_next = now_ms() + 12 * 3600000LL;
}
static volatile sig_atomic_t netd_quit;
static void netd_term(int s) { (void)s; netd_quit = 1; }
static int netd_main(void) {
    struct pollfd pf[1 + 16]; int np;
    signal(SIGTERM, netd_term); signal(SIGCHLD, SIG_DFL);
    srandom((unsigned)(time(NULL) ^ getpid()));
    rt_open();
    if (access(RESOLV, F_OK) != 0) resolv_write("1.1.1.1");
    while (!netd_quit) {
        long long t = now_ms(), next = t + 5000; nif_t *who[16];
        for (int i = 0; i < 8; i++) if (nif[i].used) { dhcp_timer(&nif[i]); if (nif[i].carrier && nif[i].t_next && nif[i].t_next < next) next = nif[i].t_next; }
        if (ntp_next && t >= ntp_next) { if (sw_get("timesync") && getenv("BONGO_NO_NTP") == NULL) ntp_sync(); else ntp_next = t + 600000; }
        np = 0; pf[np].fd = rt_fd; pf[np++].events = POLLIN;
        for (int i = 0; i < 8; i++) {
            if (!nif[i].used) continue;
            if (nif[i].pfd >= 0 && np < 17) { who[np - 1] = &nif[i]; pf[np].fd = nif[i].pfd; pf[np++].events = POLLIN; }
            if (nif[i].ufd >= 0 && np < 17) { who[np - 1] = &nif[i]; pf[np].fd = nif[i].ufd; pf[np++].events = POLLIN; }
        }
        int to = (int)(next - now_ms()); if (to < 50) to = 50;
        if (poll(pf, np, to) <= 0) continue;
        if (pf[0].revents & POLLIN) rt_read();
        for (int k = 1; k < np; k++) if (pf[k].revents & POLLIN) {
            uint8_t b[1600]; int n = recv(pf[k].fd, b, sizeof b, 0);
            if (n > 0) dhcp_recv(who[k - 1], b, n, pf[k].fd == who[k - 1]->pfd);
        }
    }
    return 0;
}
static void netd_start(void) {
    pid_t p = fork();
    if (p == 0) {
        child_reset();
        int nul = open("/dev/null", O_RDWR); dup2(nul, 0); dup2(nul, 1); dup2(nul, 2);
        for (int fd = 3; fd < 256; fd++) if (fd != rlog_fd && fd != kmsg_fd && fd != dlog_fd) close(fd);
        prctl(PR_SET_NAME, "bongo-netd", 0, 0, 0);
        _exit(netd_main());
    }
    netd_pid = p;
    if (p > 0) logm("started netd (pid %d)", p);
}

/* ================================================================== PID 1 */
static int is_mounted(const char *mp) {
    char b[16384], pat[200]; snprintf(pat, sizeof pat, " %s ", mp);
    return read_file("/proc/self/mounts", b, sizeof b) > 0 && strstr(b, pat) != NULL;
}
static void mnt(const char *src, const char *dst, const char *type, unsigned long fl, const char *data) {
    mkdir(dst, 0755);
    if (!strcmp(dst, "/proc") ? access("/proc/self/mounts", F_OK) == 0 : is_mounted(dst)) return;
    if (mount(src, dst, type, fl, data) < 0) logm("mount %s (%s): %s", dst, type, strerror(errno));
}
static void fallback_systemd(char **argv, const char *why) {
    char l[256];
    if (kmsg_fd >= 0) { snprintf(l, sizeof l, "<5>bongo-init: starting systemd (%s)\n", why); (void)!write(kmsg_fd, l, strlen(l)); }
    if (readlink("/etc/resolv.conf", l, sizeof l - 1) > 0 && strstr(l, "/run/bongo/")) { unlink("/etc/resolv.conf"); symlink("../run/systemd/resolve/stub-resolv.conf", "/etc/resolv.conf"); }
    argv[0] = (char *)SYSTEMD;
    execv(SYSTEMD, argv);
    execv("/sbin/init.systemd", argv);
}
static void early_mounts(void) {
    mnt("proc", "/proc", "proc", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL);
    mnt("sys", "/sys", "sysfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL);
    mnt("dev", "/dev", "devtmpfs", MS_NOSUID, "mode=0755");
    mnt("run", "/run", "tmpfs", MS_NOSUID | MS_NODEV, "mode=0755");
}
static void mounts_rest(void) {
    mnt("devpts", "/dev/pts", "devpts", MS_NOSUID | MS_NOEXEC, "gid=5,mode=620,ptmxmode=000");
    mnt("shm", "/dev/shm", "tmpfs", MS_NOSUID | MS_NODEV, "mode=1777");
    mnt("tmp", "/tmp", "tmpfs", MS_NOSUID | MS_NODEV, "mode=1777,size=50%");
    mnt("cgroup2", "/sys/fs/cgroup", "cgroup2", MS_NOSUID | MS_NODEV | MS_NOEXEC, "nsdelegate");
    mnt("debugfs", "/sys/kernel/debug", "debugfs", MS_NOSUID | MS_NODEV | MS_NOEXEC, NULL);
    symlink("/proc/self/fd", "/dev/fd"); symlink("/proc/self/fd/0", "/dev/stdin"); symlink("/proc/self/fd/1", "/dev/stdout");
    symlink("/proc/self/fd/2", "/dev/stderr"); symlink("/proc/kcore", "/dev/core");
    mkdir("/run/bongo", 0755); mkdir(LOGDIR, 0755); mkdir("/run/lock", 01777); chmod("/run/lock", 01777);
    mkdir("/run/user", 0755); mkdir("/run/user/0", 0700);
    { int fd = open("/run/utmp", O_WRONLY | O_CREAT | O_CLOEXEC, 0664); if (fd >= 0) close(fd); }
}
static int has_global_ipv4(void) {
    struct ifaddrs *ia, *p; int ok = 0;
    if (getifaddrs(&ia) < 0) return 0;
    for (p = ia; p; p = p->ifa_next) {
        if (!p->ifa_addr || p->ifa_addr->sa_family != AF_INET) continue;
        uint32_t a = ntohl(((struct sockaddr_in *)p->ifa_addr)->sin_addr.s_addr);
        if ((a >> 24) != 127 && (a >> 16) != 0xA9FE) ok = 1;
    }
    freeifaddrs(ia); return ok;
}

static int pid1_main(int argc, char **argv) {
    char mode[32] = ""; int sfd, ctl_fd; int phase = 0; long long t_cold = 0, t_status = 0, t_cap = 0, t_slab = 0;
    (void)argc;
    t_boot = now_ms();
    kmsg_fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
    early_mounts();
    if (kmsg_fd < 0) kmsg_fd = open("/dev/kmsg", O_WRONLY | O_CLOEXEC);
    read_file("/proc/cmdline", cmdline, sizeof cmdline); chomp(cmdline);

    /* ---- which start-up? */
    read_file(MODEF, mode, sizeof mode); chomp(mode);
    if (cmdline_has("bongo.init=systemd") || cmdline_has("bongo.safe=1")) fallback_systemd(argv, "asked on the kernel command line");
    if (!cmdline_has("bongo.init=bongo")) {
        if (!strcmp(mode, "trial")) { write_file(MODEF, "systemd\n"); sync(); mode_trial = 1; }
        else if (strcmp(mode, "bongo")) fallback_systemd(argv, mode[0] ? mode : "no " MODEF);
    }

    /* ---- logs */
    mounts_rest();
    rlog_fd = open("/run/bongo/init.log", O_WRONLY | O_CREAT | O_APPEND | O_CLOEXEC, 0644);
    rename("/var/log/bongo-init.log", "/var/log/bongo-init.log.old");
    /* O_APPEND: helpers append to this file too (trial-failed); without it our next line overwrote what they wrote */
    dlog_fd = open("/var/log/bongo-init.log", O_WRONLY | O_CREAT | O_TRUNC | O_APPEND | O_CLOEXEC, 0644); dlog_sync = mode_trial;
    logm("bongo-init: %s start-up (kernel: %s)", mode_trial ? "TRIAL" : "Bongo", cmdline);
    env_init();
    sigfillset(&all_sigs); sigprocmask(SIG_BLOCK, &all_sigs, NULL);
    sfd = signalfd(-1, &all_sigs, SFD_CLOEXEC | SFD_NONBLOCK);
    reboot(RB_DISABLE_CAD);                                         /* Ctrl+Alt+Del -> SIGINT -> a clean reboot */
    setsid(); umask(022); chdir("/");
    splash_start(NULL); gpu_first();

    /* ---- trial: not healthy after 150 s -> details saved + a clean restart (below); the watchdogs cover a stuck bongo-init */
    if (mode_trial) {
        run_wait("/usr/bin/modprobe -a i2c_i801 iTCO_wdt softdog", 10, NULL);   /* newer Intel chipsets: the SMBus driver creates the TCO watchdog */
        for (int i = 0; i < 300 && access("/dev/watchdog", F_OK) != 0; i++) usleep(10000);
        wd_arm_all();
    }

    /* ---- basics */
    { char h[64]; if (read_file("/etc/hostname", h, sizeof h) > 0) { chomp(h); sethostname(h, strlen(h)); } }
    { int s = socket(AF_INET, SOCK_DGRAM | SOCK_CLOEXEC, 0); struct ifreq r = {0}; strcpy(r.ifr_name, "lo");
      if (s >= 0) { ioctl(s, SIOCGIFFLAGS, &r); r.ifr_flags |= IFF_UP; ioctl(s, SIOCSIFFLAGS, &r); close(s); } }
    write_file("/sys/kernel/mm/transparent_hugepage/enabled", "madvise");
    write_file("/sys/kernel/rcu_expedited", "1");                   /* closing an input device waits 33 ms otherwise: 0.2 s at the start of every program with windows (measured 2026-12-28) */
    { char l[200]; ssize_t n = readlink("/etc/resolv.conf", l, sizeof l - 1); if (n <= 0 || (l[n] = 0, strcmp(l, RESOLV))) { unlink("/etc/resolv.conf"); symlink(RESOLV, "/etc/resolv.conf"); } }
    run_wait("/usr/bin/mount -o remount /", 20, "mount");
    run_wait("/usr/bin/mount -a", 20, "mount");
    run_wait("/usr/bin/sysctl -q --system", 10, NULL);
    run_wait("/usr/bin/systemd-tmpfiles --create --boot -E", 20, "tmpfiles");
    sw_write_blacklist();

    /* ---- listen for hardware before anything loads drivers */
    { struct sockaddr_nl a = {.nl_family = AF_NETLINK, .nl_groups = 1}; int sz = 4 << 20;
      ue_fd = socket(AF_NETLINK, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK, NETLINK_KOBJECT_UEVENT);
      setsockopt(ue_fd, SOL_SOCKET, SO_RCVBUFFORCE, &sz, sizeof sz); bind(ue_fd, (struct sockaddr *)&a, sizeof a); }
    syslog_open();
    unlink(CTLF); mkfifo(CTLF, 0600); ctl_fd = open(CTLF, O_RDWR | O_NONBLOCK | O_CLOEXEC);

    /* ---- the Bongo start-up steps (were bongo-layers / bongo-pair / bongo-wifi .service) */
    run_wait(LIBEXEC "/bongo-update boot", 120, "bongo-update");
    run_wait(LIBEXEC "/bongo-update layers", 180, "bongo-update");
    run_wait(LIBEXEC "/bongo-pair", 30, "bongo-pair");
    run_wait(LIBEXEC "/bongo-wifi render", 20, "bongo-wifi");

    /* ---- drivers + the always-on services */
    coldplug_start(); t_cold = now_ms();
    trigger("/sys/class/net"); trigger("/sys/class/block");
    netd_start();
    { svc_t *s = svc_add("dns", SELF " dns", S_DAEMON); if (s) s->want = 1; }
    { svc_t *s = svc_add("beacon", "/usr/bin/bongo-beacon -f", S_DAEMON); if (s) s->want = sw_get("beacon"); }
    { svc_t *s = svc_add("home", "", S_HOME); if (s) s->want = 0; }
    { svc_t *s = svc_add("far", LIBEXEC "/bongo-key far run", S_DAEMON); if (s) { snprintf(s->cond, sizeof s->cond, "/var/lib/bongo/mods/remote"); s->want = 1; } }      /* the owner's AI on the internet: only while it is switched on */
    ssh_listen(sw_get("ssh"));
    power_scan();
    for (int i = 0; i < nsvc; i++) if (svcs[i].want && svcs[i].kind == S_DAEMON) svc_start(&svcs[i]);

    /* ---- main loop */
    for (;;) {
        struct pollfd pf[16]; int np = 0, ix_s, ix_u = -1, ix_c = -1, ix_h = -1, ix_l = -1, ix_p0;
        long long t = now_ms(), next = t + 10000;

        if (phase == 0 && (coldplug_pid == 0 || t - t_cold > 45000)) {         /* drivers are in: the screen can start */
            phase = 1;
            if (coldplug_pid > 0) logm("drivers still loading after 45 s - going on");
            run_wait("/usr/lib/systemd/systemd-vconsole-setup", 10, NULL);
            run_wait(LIBEXEC "/bongo-display apply", 20, "bongo-display");
            run_wait(LIBEXEC "/bongo-hwd detect", 20, "bongo-hwd");
            if (splash_pid > 0) { kill(splash_pid, gui_ok() ? SIGUSR1 : SIGTERM); splash_dead = now_ms() + 6000; }   /* ready: finish + fade out */
            svc_t *h = svc_find("home"); if (h) { h->want = 1; svc_start(h); }
            if (npwr == 0) power_scan();
            ready_pid = spawn_cmd(LIBEXEC "/bongo-ready", NULL, 0);
            status_write();
        }
        if (mode_trial && !healthy && phase == 1 && ssh_fd >= 0 && has_global_ipv4()) {
            healthy = 1; logm("TRIAL healthy after %.1f s: network + SSH are up", (t - t_boot) / 1000.0); wd_disarm(); dlog_sync = 0;
        }
        if (mode_trial && !healthy && !trial_failed && t - t_boot > 150000) {
            trial_failed = 1;
            logm("TRIAL failed: not healthy after 150 s - saving the details, then a clean restart (next start-up: systemd)");
            status_write();
            run_wait(LIBEXEC "/trial-failed", 60, NULL);    /* details -> this log; on the Bongo kernel the Arch kernel is made the boot default */
            shutdown_now(RB_AUTOBOOT);                       /* we restart ourselves: the hardware watchdog alone did not (2026-12-15) */
        } else if (wd_on()) wd_pet();
        if (netd_pid == -2 || (netd_pid == -1 && !going_down && t - netd_t > 3000)) { netd_t = t; netd_start(); }
        for (int i = 0; i < nsvc; i++) {
            svc_t *s = &svcs[i];
            if (s->pid <= 0 && s->want && s->t_next && t >= s->t_next) svc_start(s);
            if (s->pid <= 0 && s->want && !s->t_next && s->starts == 0 && s->kind == S_DAEMON && (!s->cond[0] || access(s->cond, F_OK) == 0)) svc_start(s);
            if (s->pid > 0 && s->t_post && t >= s->t_post) { s->t_post = 0; spawn_cmd(s->post, NULL, 0); }
            if (s->t_next && s->t_next < next) next = s->t_next;
            if (s->t_post && s->t_post < next) next = s->t_post;
        }
        mp_flush(); if (mp_cnt && next > t + 100) next = t + 100;
        if (t - t_status > 30000) { t_status = t; status_write(); }
        if (phase == 1 && t - t_boot > 60000 && t - t_slab > 600000) { t_slab = t; slab_trim(); }   /* 60 s after boot, then every 10 min */
        if (t - t_cap > 300000) {                       /* service logs stay small */
            t_cap = t; DIR *d = opendir(LOGDIR); struct dirent *e; char p[300];
            if (d) { while ((e = readdir(d))) { struct stat st; snprintf(p, sizeof p, LOGDIR "/%s", e->d_name); if (stat(p, &st) == 0 && S_ISREG(st.st_mode) && st.st_size > 512 * 1024) truncate(p, 0); } closedir(d); }
        }

        ix_s = np; pf[np].fd = sfd; pf[np++].events = POLLIN;
        if (ue_fd >= 0) { ix_u = np; pf[np].fd = ue_fd; pf[np++].events = POLLIN; }
        if (ctl_fd >= 0) { ix_c = np; pf[np].fd = ctl_fd; pf[np++].events = POLLIN; }
        if (ssh_fd >= 0) { ix_h = np; pf[np].fd = ssh_fd; pf[np++].events = POLLIN; }
        if (sl_fd >= 0) { ix_l = np; pf[np].fd = sl_fd; pf[np++].events = POLLIN; }
        ix_p0 = np; for (int i = 0; i < npwr && np < 16; i++) { pf[np].fd = pwr_fd[i]; pf[np++].events = POLLIN; }
        int to = (int)(next - now_ms()); if (to < 20) to = 20; if (wd_on() && to > 5000) to = 5000; if (phase == 0 && to > 200) to = 200;
        if (mode_trial && !healthy && to > 1000) to = 1000;
        if (poll(pf, np, to) < 0) continue;

        if (pf[ix_s].revents & POLLIN) {
            struct signalfd_siginfo si;
            while (read(sfd, &si, sizeof si) == sizeof si) {
                switch (si.ssi_signo) {
                case SIGCHLD: reap(); break;
                case SIGINT: case SIGTERM: logm("signal %d: reboot", si.ssi_signo); shutdown_now(RB_AUTOBOOT); break;
                case SIGUSR2: case SIGPWR: logm("signal %d: power off", si.ssi_signo); shutdown_now(RB_POWER_OFF); break;
                case SIGUSR1: status_write(); break;
                default: break;
                }
            }
            reap();
        }
        if (ix_u >= 0 && (pf[ix_u].revents & POLLIN)) {
            char b[8192]; int n;
            while ((n = recv(ue_fd, b, sizeof b - 1, 0)) > 0) { b[n] = 0; char *z = memchr(b, 0, n); if (z && z + 1 < b + n) uevent_handle(z + 1, (int)(b + n - z - 1)); }
        }
        if (ix_c >= 0 && (pf[ix_c].revents & POLLIN)) {
            static char cb[1024]; static int cn; int n = read(ctl_fd, cb + cn, sizeof cb - 1 - cn);
            if (n > 0) { cn += n; cb[cn] = 0; char *nl; while ((nl = strchr(cb, '\n'))) { *nl = 0; ctl_line(cb); memmove(cb, nl + 1, cn - (nl + 1 - cb) + 1); cn -= nl + 1 - cb; } if (cn > 900) cn = 0; }
        }
        if (ix_h >= 0 && ssh_fd >= 0 && (pf[ix_h].revents & POLLIN)) ssh_accept();
        if (ix_l >= 0 && (pf[ix_l].revents & POLLIN)) syslog_read();
        for (int i = ix_p0; i < np; i++) if (pf[i].revents & POLLIN) {
            struct input_event ev[16]; int n = read(pf[i].fd, ev, sizeof ev);
            for (int k = 0; k < n / (int)sizeof ev[0]; k++)
                if (ev[k].type == EV_KEY && ev[k].code == KEY_POWER && ev[k].value == 1) { logm("power button pressed"); shutdown_now(RB_POWER_OFF); }
        } else if (pf[i].revents & (POLLERR | POLLHUP | POLLNVAL)) { power_scan(); break; }
    }
}

/* ------------------------------------------------------------------ the small commands */
static int cmd_ctl(int argc, char **argv) {
    char l[256] = ""; int fd;
    for (int i = 2; i < argc; i++) { if (i > 2) strcat(l, " "); strncat(l, argv[i], sizeof l - strlen(l) - 2); }
    if (!l[0]) { fprintf(stderr, "usage: bongo-init ctl poweroff|reboot|status|start|stop|restart <svc>|switch <name> on|off\n"); return 2; }
    strcat(l, "\n");
    if (!strncmp(l, "status", 6)) unlink(STATUSF);
    if ((fd = open(CTLF, O_WRONLY | O_NONBLOCK | O_CLOEXEC)) < 0) { char c[32] = ""; read_file("/proc/1/comm", c, sizeof c); chomp(c); fprintf(stderr, "bongo-init is not running (PID 1 is %s)\n", c); return 1; }
    (void)!write(fd, l, strlen(l)); close(fd);
    if (!strncmp(l, "status", 6)) {
        char b[4096];
        for (int i = 0; i < 100 && access(STATUSF, F_OK) != 0; i++) usleep(20000);
        if (read_file(STATUSF, b, sizeof b) > 0) fputs(b, stdout);
    }
    return 0;
}
static volatile sig_atomic_t hold_stop;
static void hold_sig(int s) { (void)s; hold_stop = 1; }
static int cmd_hold(int argc, char **argv) {          /* the laptop end of a PC's file connection: tiny instead of bash + cat */
    char b[512], want[80]; struct sigaction sa = {0};
    if (argc < 4) return 2;
    sa.sa_handler = hold_sig; sigaction(SIGHUP, &sa, NULL); sigaction(SIGTERM, &sa, NULL); sigaction(SIGINT, &sa, NULL); signal(SIGPIPE, SIG_IGN);
    while (!hold_stop) { ssize_t n = read(0, b, sizeof b); if (n == 0 || (n < 0 && errno != EINTR)) break; }
    snprintf(want, sizeof want, "token=%s\n", argv[3]);
    if (read_file(argv[2], b, sizeof b) > 0 && strstr(b, want)) unlink(argv[2]);
    if (argc > 4) { char m[300]; int fd = open("/run/bongo/boot.log", O_WRONLY | O_APPEND | O_CLOEXEC); snprintf(m, sizeof m, "[%.1fs] %s\n", up_s(), argv[4]); if (fd >= 0) { (void)!write(fd, m, strlen(m)); close(fd); } }
    return 0;
}

int main(int argc, char **argv) {
    if (getpid() == 1) return pid1_main(argc, argv);
    if (argc > 1 && !strcmp(argv[1], "ctl")) return cmd_ctl(argc, argv);
    if (argc > 1 && !strcmp(argv[1], "hold")) return cmd_hold(argc, argv);
    if (argc > 1 && !strcmp(argv[1], "modaliases")) {     /* what the coldplug would hand to modprobe */
        static char *av[4096]; static char pool[256 * 1024]; size_t used = 0; int n = 4;
        walk_modalias("/sys/devices", 0, av, &n, pool, &used, sizeof pool);
        for (int i = 4; i < n; i++) puts(av[i]);
        return 0;
    }
    if (argc > 1 && !strcmp(argv[1], "dns")) return dns_main(argc > 2 ? atoi(argv[2]) : 53);
    if (argc > 1 && !strcmp(argv[1], "netd-test")) {      /* run the network part alone (testing; does not touch the clock) */
        setenv("BONGO_NO_NTP", "1", 1); env_init(); rlog_fd = 2; return netd_main();
    }
    fprintf(stderr, "bongo-init: Bongo OS's PID 1.  Use: bongo-init ctl <command> | hold <file> <token> [message]\n");
    return 2;
}
