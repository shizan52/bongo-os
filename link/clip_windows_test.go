package main

import (
	"runtime"
	"testing"

	"golang.org/x/sys/windows"
)

// the clipboard of a window station of its own: the user's clipboard is not touched
func TestClipboard(t *testing.T) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	old, _, _ := user32.NewProc("GetProcessWindowStation").Call()
	ws, _, err := user32.NewProc("CreateWindowStationW").Call(0, 0, 0x37F, 0)
	if ws == 0 {
		t.Skip("no window station: ", err)
	}
	if r, _, err := user32.NewProc("SetProcessWindowStation").Call(ws); r == 0 {
		t.Skip("cannot enter it: ", err)
	}
	defer user32.NewProc("SetProcessWindowStation").Call(old)
	defer windows.CloseHandle(windows.Handle(0))
	for _, s := range []string{"hello", "two\nlines", "\u09ac\u09be\u0982\u09b2\u09be \U0001F600 end", ""} {
		n := winClipSeq()
		winClipWrite(s)
		if g := winClipRead(); g != s {
			t.Errorf("wrote %q, read %q", s, g)
		}
		if winClipSeq() == n {
			t.Errorf("%q: no new number", s)
		}
	}
}
