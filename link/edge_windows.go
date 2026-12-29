package main

// edge_windows.go - one mouse and keyboard for both: push the pointer over the edge behind which the laptop stands (or press Scroll Lock) and it goes on there.

import (
	"encoding/binary"
	"io"
	"os"
	"runtime"
	"sync"
	"time"
	"unsafe"

	"context"

	"golang.org/x/crypto/ssh"
	"golang.org/x/sys/windows"
)

type point struct{ X, Y int32 }
type edgeShare struct {
	a      *App
	mu     sync.Mutex
	on     bool
	side   string
	th     uint32
	out    chan []byte
	remote bool
	rx, ry int32
	rw, rh int32
	anchor point
	scr    windows.Rect
	push   int32
	pushAt time.Time
	down   map[int]bool
	btn    int
	helper bool
}

func newEdge(a *App) *edgeShare {
	return &edgeShare{a: a, side: "right", rw: 1920, rh: 1080, down: map[int]bool{}}
}

func (e *edgeShare) settings(s Settings) {
	e.mu.Lock()
	e.side = s.Edge
	e.mu.Unlock()
	e.sync()
}
func (e *edgeShare) status(Status) { go e.sync() }

func (e *edgeShare) sync() {
	s := e.a.st.settings()
	c := e.a.c.client()
	want := s.EdgeOn && c != nil
	e.mu.Lock()
	defer e.mu.Unlock()
	e.side = s.Edge
	if want == e.on {
		return
	}
	e.on = want
	if !want {
		if e.th != 0 {
			user32.NewProc("PostThreadMessageW").Call(uintptr(e.th), 0x12, 0, 0)
			e.th = 0
		}
		return
	}
	go e.run(c)
}

func (e *edgeShare) run(c *ssh.Client) {
	fail := func() {
		e.mu.Lock()
		e.on = false
		e.mu.Unlock()
		e.a.emit("edge", map[string]any{"on": false})
	}
	t, end := context.WithTimeout(e.a.ctx, 10*time.Second)
	if o, err := e.a.c.exec(t, "/usr/libexec/bongo/bongo-display info", nil); err == nil {
		var w, h int32
		if n, _ := fmtSscanf(o, &w, &h); n == 2 && w > 300 && h > 200 {
			e.rw, e.rh = w, h
		}
	}
	end()
	s, err := c.NewSession()
	if err != nil {
		fail()
		return
	}
	in, _ := s.StdinPipe()
	if s.Start("bongo-input") != nil {
		s.Close()
		fail()
		return
	}
	out := make(chan []byte, 4096)
	e.out = out
	gone := make(chan struct{})
	go func() { _ = s.Wait(); close(gone) }()
	go func() {
		w := io.Writer(in)
		for b := range out {
			for len(out) > 0 && len(b) < 4096 { // what has piled up goes in one packet
				b = append(b, <-out...)
			}
			if _, err := w.Write(b); err != nil {
				break
			}
		}
		in.Close()
	}()
	e.a.c.needHelper(true) // the clipboard goes along
	defer e.a.c.needHelper(false)
	e.a.emit("edge", map[string]any{"on": true})
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	id := windows.GetCurrentThreadId()
	e.mu.Lock()
	e.th = id
	off := !e.on // turned off again while this was starting
	e.mu.Unlock()
	go func() {
		<-gone
		user32.NewProc("PostThreadMessageW").Call(uintptr(id), 0x12, 0, 0)
	}()
	if off {
		close(out)
		s.Close()
		fail()
		return
	}
	hook := user32.NewProc("SetWindowsHookExW")
	hm, _, _ := hook.Call(14, windows.NewCallback(e.mouse), 0, 0)
	hk, _, _ := hook.Call(13, windows.NewCallback(e.key), 0, 0)
	var m struct {
		h       uintptr
		msg     uint32
		w, l    uintptr
		t       uint32
		p       point
		private uint32
	}
	for {
		r, _, _ := user32.NewProc("GetMessageW").Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			break
		}
	}
	un := user32.NewProc("UnhookWindowsHookEx")
	un.Call(hm)
	un.Call(hk)
	if e.remote {
		e.leave()
	}
	close(out)
	s.Close()
	fail()
}

func (e *edgeShare) send(typ byte, code, val int, sync bool) {
	b := make([]byte, 8)
	b[0] = typ
	if sync {
		b[1] = 1
	}
	binary.LittleEndian.PutUint16(b[2:], uint16(int16(code)))
	binary.LittleEndian.PutUint32(b[4:], uint32(int32(val)))
	select {
	case e.out <- b:
	default:
	}
}
func (e *edgeShare) abs() {
	e.send(3, 0, int(e.rx)*65535/int(e.rw-1), false)
	e.send(3, 1, int(e.ry)*65535/int(e.rh-1), true)
}
func (e *edgeShare) screen() {
	g := user32.NewProc("GetSystemMetrics")
	v := func(i uintptr) int32 { r, _, _ := g.Call(i); return int32(r) }
	x, y, w, h := v(76), v(77), v(78), v(79)
	e.scr = windows.Rect{Left: x, Top: y, Right: x + w, Bottom: y + h}
}
func setPos(x, y int32) { user32.NewProc("SetCursorPos").Call(uintptr(x), uintptr(y)) }

func (e *edgeShare) enter(p point, centre bool) {
	w, h := max(1, e.scr.Right-e.scr.Left), max(1, e.scr.Bottom-e.scr.Top)
	fx, fy := (p.X-e.scr.Left)*e.rw/w, (p.Y-e.scr.Top)*e.rh/h
	switch {
	case centre:
		e.rx, e.ry = e.rw/2, e.rh/2
	case e.side == "right":
		e.rx, e.ry = 0, fy
	case e.side == "left":
		e.rx, e.ry = e.rw-1, fy
	case e.side == "bottom":
		e.rx, e.ry = fx, 0
	default:
		e.rx, e.ry = fx, e.rh-1
	}
	e.limit()
	e.anchor = point{e.scr.Left + w/2, e.scr.Top + h/2}
	e.remote = true
	setPos(e.anchor.X, e.anchor.Y)
	e.abs()
	e.a.emit("edge", map[string]any{"on": true, "there": true})
}
func (e *edgeShare) limit() { e.rx, e.ry = min(max(e.rx, 0), e.rw-1), min(max(e.ry, 0), e.rh-1) }
func (e *edgeShare) leave() {
	e.remote = false
	for k := range e.down {
		e.send(1, k, 0, true)
	}
	e.down = map[int]bool{}
	e.push = 0
	w, h := e.scr.Right-e.scr.Left, e.scr.Bottom-e.scr.Top
	fx, fy := e.scr.Left+e.rx*w/e.rw, e.scr.Top+e.ry*h/e.rh
	switch e.side {
	case "right":
		setPos(e.scr.Right-3, fy)
	case "left":
		setPos(e.scr.Left+2, fy)
	case "bottom":
		setPos(fx, e.scr.Bottom-3)
	default:
		setPos(fx, e.scr.Top+2)
	}
	e.a.emit("edge", map[string]any{"on": true, "there": false})
}

var inTest = os.Getenv("BONGO_LINK_HOME") != ""
var callNext = user32.NewProc("CallNextHookEx")

func (e *edgeShare) mouse(code int32, w, l uintptr) uintptr {
	if code < 0 {
		r, _, _ := callNext.Call(0, uintptr(code), w, l)
		return r
	}
	m := (*struct {
		P           point
		Data, Flags uint32
	})(ptr(l))
	if !e.remote {
		switch w {
		case 0x201, 0x204, 0x207:
			e.btn++
		case 0x202, 0x205, 0x208:
			e.btn = max(0, e.btn-1)
		case 0x200:
			if e.scr.Right == 0 || time.Since(e.pushAt) > 3*time.Second {
				e.screen()
			}
			over := int32(0) // how far the hand wants to go beyond the edge
			switch e.side {
			case "right":
				over = m.P.X - (e.scr.Right - 1)
			case "left":
				over = e.scr.Left - m.P.X
			case "top":
				over = e.scr.Top - m.P.Y
			default:
				over = m.P.Y - (e.scr.Bottom - 1)
			}
			if over < 0 {
				e.push = 0
			} else if e.btn == 0 { // a real push, not just touching the edge (scroll bars are there)
				if time.Since(e.pushAt) > 350*time.Millisecond {
					e.push = 0
				}
				e.push += over
				e.pushAt = time.Now()
				if e.push > 45 {
					e.enter(m.P, false)
					return 1
				}
			}
		}
		r, _, _ := callNext.Call(0, uintptr(code), w, l)
		return r
	}
	d := int(int16(m.Data >> 16))
	side := 0x113
	if m.Data>>16 == 2 {
		side = 0x114
	}
	switch w {
	case 0x200:
		if m.P == e.anchor {
			return 1
		}
		dx, dy := m.P.X-e.anchor.X, m.P.Y-e.anchor.Y
		setPos(e.anchor.X, e.anchor.Y)
		e.rx += dx
		e.ry += dy
		back := len(e.down) == 0 && (e.side == "right" && e.rx < 0 || e.side == "left" && e.rx > e.rw-1 || e.side == "bottom" && e.ry < 0 || e.side == "top" && e.ry > e.rh-1)
		e.limit()
		if back {
			e.leave()
			return 1
		}
		e.abs()
	case 0x201:
		e.press(0x110, true)
	case 0x202:
		e.press(0x110, false)
	case 0x204:
		e.press(0x111, true)
	case 0x205:
		e.press(0x111, false)
	case 0x207:
		e.press(0x112, true)
	case 0x208:
		e.press(0x112, false)
	case 0x20B:
		e.press(side, true)
	case 0x20C:
		e.press(side, false)
	case 0x20A:
		e.send(2, 8, d/120, false)
		e.send(2, 11, d, true)
	case 0x20E:
		e.send(2, 6, d/120, false)
		e.send(2, 12, d, true)
	}
	return 1
}
func (e *edgeShare) press(k int, dn bool) {
	if dn {
		if !e.down[k] {
			e.down[k] = true
			e.send(1, k, 1, true)
		}
	} else if e.down[k] {
		delete(e.down, k)
		e.send(1, k, 0, true)
	}
}

var extKeys = map[uint32]int{0x48: 103, 0x50: 108, 0x4B: 105, 0x4D: 106, 0x47: 102, 0x4F: 107, 0x49: 104, 0x51: 109, 0x52: 110, 0x53: 111, 0x1D: 97, 0x38: 100, 0x1C: 96, 0x35: 98, 0x5B: 125, 0x5C: 126, 0x5D: 127, 0x37: 99,
	0x20: 113, 0x2E: 114, 0x30: 115, 0x22: 164, 0x19: 163, 0x10: 165, 0x24: 166}

func (e *edgeShare) key(code int32, w, l uintptr) uintptr {
	next := func() uintptr { r, _, _ := callNext.Call(0, uintptr(code), w, l); return r }
	if code < 0 {
		return next()
	}
	k := (*struct{ VK, Scan, Flags uint32 })(ptr(l))
	if k.Flags&0x10 != 0 && !inTest { // typed by a program, not by a hand
		return next()
	}
	up := k.Flags&0x80 != 0
	if k.VK == 0x91 { // Scroll Lock: there and back
		if !up {
			if e.remote {
				e.leave()
			} else {
				e.screen()
				e.enter(point{}, true)
			}
		}
		return 1
	}
	if !e.remote {
		return next()
	}
	n := 0
	if k.Flags&1 != 0 {
		n = extKeys[k.Scan&0xff]
	} else if k.Scan > 0 && k.Scan <= 0x58 {
		n = int(k.Scan)
	}
	if n > 0 {
		e.press(n, !up)
	}
	return 1
}
