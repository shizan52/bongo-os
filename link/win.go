//go:build windows

package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
	"unsafe"

	"fyne.io/systray"
	webview2 "github.com/jchv/go-webview2"
	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

var (
	user32   = windows.NewLazySystemDLL("user32.dll")
	kernel32 = windows.NewLazySystemDLL("kernel32.dll")
	dwm      = windows.NewLazySystemDLL("dwmapi.dll")
	shell32  = windows.NewLazySystemDLL("shell32.dll")
)

const edgeCan = true

func osName() string {
	k, err := registry.OpenKey(registry.LOCAL_MACHINE, `SOFTWARE\Microsoft\Windows NT\CurrentVersion`, registry.QUERY_VALUE)
	if err != nil {
		return "Windows"
	}
	defer k.Close()
	n, _, _ := k.GetStringValue("ProductName")
	if b, _, _ := k.GetStringValue("CurrentBuildNumber"); len(b) == 5 && b >= "22000" {
		n = strings.Replace(n, "Windows 10", "Windows 11", 1)
	}
	if n == "" {
		n = "Windows"
	}
	return n
}

func known(id *windows.KNOWNFOLDERID) string { p, _ := windows.KnownFolderPath(id, 0); return p }
func downloads() string {
	if d := os.Getenv("BONGO_LINK_DOWNLOADS"); d != "" {
		return d
	}
	return known(windows.FOLDERID_Downloads)
}
func userFolders() [][2]string {
	return [][2]string{{"Desktop", known(windows.FOLDERID_Desktop)}, {"Downloads", known(windows.FOLDERID_Downloads)}, {"Documents", known(windows.FOLDERID_Documents)},
		{"Pictures", known(windows.FOLDERID_Pictures)}, {"Music", known(windows.FOLDERID_Music)}, {"Videos", known(windows.FOLDERID_Videos)}}
}
func drives() (o []drive) {
	m, _ := windows.GetLogicalDrives()
	for i := 0; i < 26; i++ {
		if m>>i&1 == 0 {
			continue
		}
		l := string(rune('A' + i))
		root, _ := windows.UTF16PtrFromString(l + `:\`)
		kind, label := "disk", "Local Disk"
		switch windows.GetDriveType(root) {
		case windows.DRIVE_REMOVABLE:
			kind, label = "usb", "USB Drive"
		case windows.DRIVE_CDROM:
			kind, label = "cd", "CD Drive"
		case windows.DRIVE_REMOTE, windows.DRIVE_NO_ROOT_DIR, windows.DRIVE_UNKNOWN: // a network drive can hang for minutes
			continue
		}
		var free, size, all uint64
		if windows.GetDiskFreeSpaceEx(root, &free, &size, &all) != nil {
			continue // no disc in it
		}
		b := make([]uint16, 64)
		if windows.GetVolumeInformation(root, &b[0], uint32(len(b)), nil, nil, nil, nil, 0) == nil && b[0] != 0 {
			label = windows.UTF16ToString(b)
		}
		o = append(o, drive{l, label, kind, size, free})
	}
	return
}
func hiddenFile(dir string, e os.DirEntry) bool {
	i, err := e.Info()
	if err != nil {
		return true
	}
	d, ok := i.Sys().(*syscall.Win32FileAttributeData)
	return ok && d.FileAttributes&(syscall.FILE_ATTRIBUTE_HIDDEN|syscall.FILE_ATTRIBUTE_SYSTEM) != 0
}

// what would run as a program is only shown in its folder: a double click on the laptop's list must not start it here
const runs = ".exe .com .scr .pif .bat .cmd .ps1 .vbs .vbe .js .jse .wsf .wsh .hta .msi .msp .reg .lnk .url .jar .cpl .inf .appref-ms .msix .appx "

func showFile(p string, open bool) error {
	if open && !strings.Contains(runs, strings.ToLower(filepath.Ext(p))+" ") {
		return exec.Command("rundll32", "url.dll,FileProtocolHandler", p).Start()
	}
	c := exec.Command("explorer.exe")
	c.SysProcAttr = &syscall.SysProcAttr{CmdLine: `explorer.exe /select,"` + p + `"`}
	return c.Start()
}
func openURL(u string) error {
	return exec.Command("rundll32", "url.dll,FileProtocolHandler", u).Start()
}

// ---------------------------------------------------------------- starts with Windows
const runKey = `Software\Microsoft\Windows\CurrentVersion\Run`

func startupState() (bool, bool) { // can, is
	k, err := registry.OpenKey(registry.CURRENT_USER, runKey, registry.QUERY_VALUE)
	if err != nil {
		return true, false
	}
	defer k.Close()
	v, _, err := k.GetStringValue("Bongo Link")
	return true, err == nil && v != ""
}
func setStartup(on bool) error {
	if os.Getenv("BONGO_LINK_HOME") != "" { // a test does not change this computer
		return errors.New("Not in a test.")
	}
	k, _, err := registry.CreateKey(registry.CURRENT_USER, runKey, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer k.Close()
	if !on {
		_ = k.DeleteValue("Bongo Link")
		return nil
	}
	return k.SetStringValue("Bongo Link", `"`+installed()+`" --agent`)
}
func installed() string { return filepath.Join(dataDir(), "bin", "BongoLink.exe") }

// install: the file that was downloaded puts itself into the user's programs (no administrator needed) and into Start
func install() (string, bool) {
	me, err := os.Executable()
	if err != nil || os.Getenv("BONGO_LINK_HOME") != "" {
		return me, false
	}
	to := installed()
	if strings.EqualFold(filepath.Clean(me), filepath.Clean(to)) {
		return to, false
	}
	_ = os.MkdirAll(filepath.Dir(to), 0o755)
	b, err := os.ReadFile(me)
	if err != nil {
		return me, false
	}
	stopOld(to)
	_, had := os.Stat(to)
	_ = os.Remove(to + ".old")
	_ = os.Rename(to, to+".old")
	if err = os.WriteFile(to, b, 0o755); err != nil {
		_ = os.Rename(to+".old", to)
		return me, false
	}
	_ = os.Remove(to + ".old")
	_, on := startupState()
	first := had != nil
	if first || on { // (who turned it off keeps it off, also after an update)
		_ = setStartup(true)
	}
	shortcut(to)
	return to, first
}
func shortcut(exe string) {
	l := filepath.Join(known(windows.FOLDERID_Programs), "Bongo Link.lnk")
	q := func(s string) string { return "'" + strings.ReplaceAll(s, "'", "''") + "'" }
	c := exec.Command("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", "$s=(New-Object -ComObject WScript.Shell).CreateShortcut("+q(l)+");$s.TargetPath="+q(exe)+";$s.Description='Use your Bongo OS laptop from this computer';$s.Save()")
	hideWindow(c)
	_ = c.Run()
}
func hideWindow(c *exec.Cmd) {
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
}

// stopOld: an older Bongo Link runs from the place where the new one goes
func stopOld(path string) {
	s, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return
	}
	defer windows.CloseHandle(s)
	e := windows.ProcessEntry32{Size: uint32(unsafe.Sizeof(windows.ProcessEntry32{}))}
	for err = windows.Process32First(s, &e); err == nil; err = windows.Process32Next(s, &e) {
		if !strings.EqualFold(windows.UTF16ToString(e.ExeFile[:]), "BongoLink.exe") || e.ProcessID == uint32(os.Getpid()) {
			continue
		}
		h, er := windows.OpenProcess(windows.PROCESS_TERMINATE|windows.PROCESS_QUERY_LIMITED_INFORMATION|windows.SYNCHRONIZE, false, e.ProcessID)
		if er != nil {
			continue
		}
		b, n := make([]uint16, 600), uint32(600)
		if windows.QueryFullProcessImageName(h, 0, &b[0], &n) == nil && strings.EqualFold(windows.UTF16ToString(b[:n]), path) {
			_ = windows.TerminateProcess(h, 0)
			_, _ = windows.WaitForSingleObject(h, 3000)
		}
		_ = windows.CloseHandle(h)
	}
}

// ---------------------------------------------------------------- the window (a process of its own: when it is closed, its memory is free)
func showWindow(url string) bool {
	me, err := os.Executable()
	if err != nil {
		return false
	}
	c := exec.Command(me, "--window", url)
	c.Env = append(os.Environ(), "BONGO_LINK_DIR="+dataDir())
	if c.Start() != nil {
		return false
	}
	go func() { _ = c.Wait() }()
	return true
}

func windowMain(url string) {
	dbg := func(a ...any) {
		if os.Getenv("BONGO_LINK_DEBUG") != "" {
			fmt.Fprintln(os.Stderr, a...)
		}
	}
	dbg("window")
	if h, _, _ := user32.NewProc("FindWindowW").Call(uintptr(unsafe.Pointer(utf16("webview"))), uintptr(unsafe.Pointer(utf16("Bongo Link")))); h != 0 { // one is enough: bring it to the front
		user32.NewProc("ShowWindow").Call(h, 9)
		user32.NewProc("SetForegroundWindow").Call(h)
		dbg("there is one already", h)
		return
	}
	w := webview2.NewWithOptions(webview2.WebViewOptions{Debug: os.Getenv("BONGO_LINK_DEBUG") != "", AutoFocus: true, DataPath: filepath.Join(dataDir(), "window"),
		WindowOptions: webview2.WindowOptions{Title: "Bongo Link", Width: 1180, Height: 760, IconId: 1, Center: true}})
	dbg("webview", w != nil)
	if w == nil { // no WebView2 on an old Windows: the page opens in the browser
		_ = openURL(url)
		return
	}
	defer w.Destroy()
	h := uintptr(w.Window())
	on := int32(1)
	dwm.NewProc("DwmSetWindowAttribute").Call(h, 20, uintptr(unsafe.Pointer(&on)), 4) // dark title bar
	col := uint32(0x0026150C)                                                         // the colour of the page (Windows 11)
	dwm.NewProc("DwmSetWindowAttribute").Call(h, 35, uintptr(unsafe.Pointer(&col)), 4)
	w.SetSize(760, 520, webview2.HintMin)
	for _, v := range []uintptr{0, 1} { // Windows 10 draws the bar anew only when the window gets or loses the focus
		user32.NewProc("SendMessageW").Call(h, 0x86, v, 0)
	}
	style := uintptr(0)
	w.Dispatch(func() {})
	_ = w.Bind("bongoFull", func(full bool) { // the whole screen for the laptop's picture
		w.Dispatch(func() {
			get, set := user32.NewProc("GetWindowLongPtrW"), user32.NewProc("SetWindowLongPtrW")
			const gwl = ^uintptr(15) // GWL_STYLE = -16
			if full && style == 0 {
				style, _, _ = get.Call(h, gwl)
				set.Call(h, gwl, style&^0x00CF0000)
				user32.NewProc("ShowWindow").Call(h, 3)
				m, _, _ := user32.NewProc("MonitorFromWindow").Call(h, 2)
				var mi struct {
					Size      uint32
					Mon, Work windows.Rect
					Flags     uint32
				}
				mi.Size = uint32(unsafe.Sizeof(mi))
				user32.NewProc("GetMonitorInfoW").Call(m, uintptr(unsafe.Pointer(&mi)))
				user32.NewProc("SetWindowPos").Call(h, 0, uintptr(mi.Mon.Left), uintptr(mi.Mon.Top), uintptr(mi.Mon.Right-mi.Mon.Left), uintptr(mi.Mon.Bottom-mi.Mon.Top), 0x20)
			} else if !full && style != 0 {
				set.Call(h, gwl, style)
				style = 0
				user32.NewProc("ShowWindow").Call(h, 9)
				user32.NewProc("SetWindowPos").Call(h, 0, 0, 0, 0, 0, 0x27)
			}
		})
	})
	w.Navigate(url)
	w.Run()
	dbg("end")
}
func utf16(s string) *uint16 { p, _ := windows.UTF16PtrFromString(s); return p }

func message(title, text string) {
	user32.NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(utf16(text))), uintptr(unsafe.Pointer(utf16(title))), 0x40)
}

// ---------------------------------------------------------------- the sign beside the clock
func tray(a *App, stop func()) {
	systray.Run(func() {
		systray.SetIcon(iconICO)
		systray.SetTooltip("Bongo Link")
		op := systray.AddMenuItem("Open Bongo Link", "")
		st := systray.AddMenuItem("", "")
		st.Disable()
		systray.AddSeparator()
		q := systray.AddMenuItem("Quit", "")
		systray.SetOnTapped(func() { a.open() })
		go func() {
			last := ""
			t := time.NewTicker(time.Second)
			for {
				select {
				case <-op.ClickedCh:
					a.open()
				case <-q.ClickedCh:
					systray.Quit()
					return
				case <-a.ctx.Done():
					systray.Quit()
					return
				case <-t.C:
					s := a.c.status()
					n := map[string]string{"online": s.Name + ": connected", "looking": "Looking for " + s.Name, "lost": s.Name + ": not reachable", "refused": s.Name + ": connect it again", "none": "No laptop yet"}[s.State]
					if n != last {
						last = n
						st.SetTitle(n)
						systray.SetTooltip("Bongo Link\n" + n)
					}
				}
			}
		}()
	}, stop)
}

// ---------------------------------------------------------------- the clipboard
func winClipSeq() uint32 {
	n, _, _ := user32.NewProc("GetClipboardSequenceNumber").Call()
	return uint32(n)
}
func clipOpen() bool {
	for i := 0; i < 12; i++ {
		if r, _, _ := user32.NewProc("OpenClipboard").Call(0); r != 0 {
			return true
		}
		time.Sleep(15 * time.Millisecond)
	}
	return false
}
func clipFormat(n string) uintptr {
	r, _, _ := user32.NewProc("RegisterClipboardFormatW").Call(uintptr(unsafe.Pointer(utf16(n))))
	return r
}
func winClipRead() string {
	runtime.LockOSThread() // (the clipboard belongs to the thread that opened it)
	defer runtime.UnlockOSThread()
	has := func(f uintptr) bool { r, _, _ := user32.NewProc("IsClipboardFormatAvailable").Call(f); return r != 0 }
	if !has(13) || has(clipFormat("ExcludeClipboardContentFromMonitorProcessing")) || has(clipFormat("Clipboard Viewer Ignore")) {
		return ""
	}
	if !clipOpen() {
		return ""
	}
	defer user32.NewProc("CloseClipboard").Call()
	h, _, _ := user32.NewProc("GetClipboardData").Call(13)
	if h == 0 {
		return ""
	}
	p, _, _ := kernel32.NewProc("GlobalLock").Call(h)
	if p == 0 {
		return ""
	}
	defer kernel32.NewProc("GlobalUnlock").Call(h)
	z, _, _ := kernel32.NewProc("GlobalSize").Call(h)
	if z > 4<<20 {
		return ""
	}
	return strings.ReplaceAll(windows.UTF16ToString(unsafe.Slice((*uint16)(ptr(p)), z/2)), "\r\n", "\n")
}
func ptr(p uintptr) unsafe.Pointer { return *(*unsafe.Pointer)(unsafe.Pointer(&p)) }
func winClipWrite(s string) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	u, err := windows.UTF16FromString(strings.ReplaceAll(strings.ReplaceAll(strings.ReplaceAll(s, "\x00", ""), "\r\n", "\n"), "\n", "\r\n"))
	if err != nil || !clipOpen() {
		return
	}
	defer user32.NewProc("CloseClipboard").Call()
	user32.NewProc("EmptyClipboard").Call()
	h, _, _ := kernel32.NewProc("GlobalAlloc").Call(2, uintptr(len(u)*2))
	if h == 0 {
		return
	}
	p, _, _ := kernel32.NewProc("GlobalLock").Call(h)
	copy(unsafe.Slice((*uint16)(ptr(p)), len(u)), u)
	kernel32.NewProc("GlobalUnlock").Call(h)
	user32.NewProc("SetClipboardData").Call(13, h)
}

// a test copy never touches the user's clipboard: a file stands for it
func clipSeq() uint32 {
	if h := os.Getenv("BONGO_LINK_HOME"); h != "" {
		if i, err := os.Stat(filepath.Join(h, "clip.txt")); err == nil {
			return uint32(i.ModTime().UnixMilli())
		}
		return 0
	}
	return winClipSeq()
}
func clipRead() string {
	if h := os.Getenv("BONGO_LINK_HOME"); h != "" {
		b, _ := os.ReadFile(filepath.Join(h, "clip.txt"))
		return string(b)
	}
	return winClipRead()
}
func clipWrite(s string) {
	if h := os.Getenv("BONGO_LINK_HOME"); h != "" {
		_ = os.WriteFile(filepath.Join(h, "clip.txt"), []byte(s), 0o600)
		return
	}
	winClipWrite(s)
}
