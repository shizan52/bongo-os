//go:build !windows

package main

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync/atomic"
	"syscall"
)

const edgeCan = false

type edgeShare struct{}

func newEdge(a *App) *edgeShare          { return nil }
func (e *edgeShare) settings(s Settings) {}
func (e *edgeShare) status(Status)       {}

func hideWindow(*exec.Cmd) {}

func osName() string {
	if runtime.GOOS == "darwin" {
		if b, err := exec.Command("sw_vers", "-productVersion").Output(); err == nil {
			return "macOS " + strings.TrimSpace(string(b))
		}
		return "macOS"
	}
	if b, err := os.ReadFile("/etc/os-release"); err == nil {
		for _, l := range strings.Split(string(b), "\n") {
			if v, ok := strings.CutPrefix(l, "PRETTY_NAME="); ok {
				return strings.Trim(v, `"'`)
			}
		}
	}
	return "Linux"
}

func xdg(name, fallback string) string {
	h, _ := os.UserHomeDir()
	if runtime.GOOS == "linux" {
		if b, err := exec.Command("xdg-user-dir", name).Output(); err == nil {
			if p := strings.TrimSpace(string(b)); p != "" && p != h {
				return p
			}
		}
	}
	return filepath.Join(h, fallback)
}
func downloads() string {
	if d := os.Getenv("BONGO_LINK_DOWNLOADS"); d != "" {
		return d
	}
	return xdg("DOWNLOAD", "Downloads")
}
func userFolders() [][2]string {
	v := "Videos"
	if runtime.GOOS == "darwin" {
		v = "Movies"
	}
	return [][2]string{{"Desktop", xdg("DESKTOP", "Desktop")}, {"Downloads", xdg("DOWNLOAD", "Downloads")}, {"Documents", xdg("DOCUMENTS", "Documents")}, {"Pictures", xdg("PICTURES", "Pictures")}, {"Music", xdg("MUSIC", "Music")}, {"Videos", xdg("VIDEOS", v)}}
}
func drives() []drive {
	var s syscall.Statfs_t
	if syscall.Statfs("/", &s) != nil {
		return nil
	}
	b := uint64(s.Bsize)
	return []drive{{"F", "This computer", "disk", s.Blocks * b, s.Bavail * b}}
}
func hiddenFile(dir string, e os.DirEntry) bool { return strings.HasPrefix(e.Name(), ".") }

func opener() string {
	if runtime.GOOS == "darwin" {
		return "open"
	}
	return "xdg-open"
}
func openURL(u string) error { return exec.Command(opener(), u).Start() }
func showFile(p string, open bool) error {
	if open {
		return exec.Command(opener(), p).Start()
	}
	if runtime.GOOS == "darwin" {
		return exec.Command("open", "-R", p).Start()
	}
	return exec.Command("xdg-open", filepath.Dir(p)).Start()
}

// ---------------------------------------------------------------- starts with the computer
func startFile() string {
	h, _ := os.UserHomeDir()
	if runtime.GOOS == "darwin" {
		return filepath.Join(h, "Library", "LaunchAgents", "me.shizanvps.bongo.link.plist")
	}
	return filepath.Join(h, ".config", "autostart", "bongo-link.desktop")
}
func startupState() (bool, bool) { _, err := os.Stat(startFile()); return true, err == nil }
func setStartup(on bool) error {
	p := startFile()
	if !on {
		_ = os.Remove(p)
		return nil
	}
	me, err := os.Executable()
	if err != nil {
		return err
	}
	_ = os.MkdirAll(filepath.Dir(p), 0o755)
	t := "[Desktop Entry]\nType=Application\nName=Bongo Link\nExec=\"" + me + "\" --agent\nX-GNOME-Autostart-enabled=true\n"
	if runtime.GOOS == "darwin" {
		x := strings.NewReplacer("&", "&amp;", "<", "&lt;", ">", "&gt;").Replace(me)
		t = `<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>me.shizanvps.bongo.link</string><key>ProgramArguments</key><array><string>` + x + `</string><string>--agent</string></array><key>RunAtLoad</key><true/></dict></plist>
`
	}
	return os.WriteFile(p, []byte(t), 0o644)
}

// install: on Linux the program gets its place among the user's programs and in the menu
func install() (string, bool) {
	me, err := os.Executable()
	if err != nil || runtime.GOOS != "linux" || os.Getenv("BONGO_LINK_HOME") != "" {
		return me, false
	}
	h, _ := os.UserHomeDir()
	to := filepath.Join(h, ".local", "bin", "bongo-link")
	if me != to {
		b, err := os.ReadFile(me)
		if err != nil || os.MkdirAll(filepath.Dir(to), 0o755) != nil || os.WriteFile(to+".new", b, 0o755) != nil || os.Rename(to+".new", to) != nil {
			return me, false
		}
	}
	d := filepath.Join(h, ".local", "share")
	_ = os.MkdirAll(filepath.Join(d, "applications"), 0o755)
	_ = os.MkdirAll(filepath.Join(d, "icons", "hicolor", "256x256", "apps"), 0o755)
	_ = os.WriteFile(filepath.Join(d, "icons", "hicolor", "256x256", "apps", "bongo-link.png"), iconPNG, 0o644)
	_ = os.WriteFile(filepath.Join(d, "applications", "bongo-link.desktop"), []byte("[Desktop Entry]\nType=Application\nName=Bongo Link\nComment=Use your Bongo OS laptop from this computer\nExec=\""+to+"\"\nIcon=bongo-link\nCategories=Network;RemoteAccess;\n"), 0o644)
	return to, false
}

// ---------------------------------------------------------------- the window: a browser that can show a page as a program, else the usual browser
func showWindow(url string) bool {
	l := []string{"google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser", "brave", "vivaldi"}
	if runtime.GOOS == "darwin" {
		l = nil
		for _, n := range []string{"Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"} {
			l = append(l, "/Applications/"+n+".app/Contents/MacOS/"+n)
		}
	}
	for _, n := range l {
		if p, err := exec.LookPath(n); err == nil {
			c := exec.Command(p, "--app="+url, "--user-data-dir="+filepath.Join(dataDir(), "window"), "--no-first-run", "--no-default-browser-check", "--window-size=1180,760", "--class=bongo-link")
			if c.Start() == nil {
				go func() { _ = c.Wait() }()
				return true
			}
		}
	}
	return openURL(url) == nil
}
func windowMain(url string)      {}
func message(title, text string) { _, _ = os.Stderr.WriteString(title + ": " + text + "\n") }
func tray(a *App, stop func())   { <-a.ctx.Done(); stop() }

// ---------------------------------------------------------------- the clipboard
var clipN atomic.Uint32
var clipLast atomic.Value

func clipTool(write bool) *exec.Cmd {
	if runtime.GOOS == "darwin" {
		if write {
			return exec.Command("pbcopy")
		}
		return exec.Command("pbpaste")
	}
	t := [][]string{{"wl-paste", "-n", "-t", "text"}, {"xclip", "-selection", "clipboard", "-o"}, {"xsel", "-b", "-o"}}
	if write {
		t = [][]string{{"wl-copy"}, {"xclip", "-selection", "clipboard", "-i"}, {"xsel", "-b", "-i"}}
	}
	for i, x := range t {
		if (i == 0) != (os.Getenv("WAYLAND_DISPLAY") != "") {
			continue
		}
		if p, err := exec.LookPath(x[0]); err == nil {
			return exec.Command(p, x[1:]...)
		}
	}
	return nil
}
func clipRead() string { s, _ := clipLast.Load().(string); return s }
func clipSeq() uint32 {
	c := clipTool(false)
	if c == nil {
		return 0
	}
	b, err := c.Output()
	if err == nil && len(b) < 900_000 && string(b) != clipRead() {
		clipLast.Store(string(b))
		clipN.Add(1)
	}
	return clipN.Load()
}
func clipWrite(s string) {
	if c := clipTool(true); c != nil {
		c.Stdin = strings.NewReader(s)
		clipLast.Store(s)
		_ = c.Run()
	}
}

var errNo = errors.New("not on this system")
