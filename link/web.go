package main

// web.go - the window is a page that this program serves to itself on 127.0.0.1.  Nobody else gets in: every request needs the secret of this start,
// the right host name and, for sockets, the right origin.

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"runtime/debug"
	"runtime/pprof"
	"strings"
	"sync"
	"time"

	"github.com/coder/websocket"
)

//go:embed ui
var uiFS embed.FS

type App struct {
	st    *Store
	c     *Conn
	port  int
	key   string
	mu    sync.Mutex
	subs  map[chan []byte]bool
	open  func() // shows the window
	quit  func()
	jobs  *jobs
	clip  *clipShare
	edge  *edgeShare
	pmu   sync.Mutex
	pstop context.CancelFunc
	match chan bool
	ctx   context.Context
}

func (a *App) emit(ev string, v any) {
	b, err := json.Marshal(map[string]any{"ev": ev, "v": v})
	if err != nil {
		return
	}
	a.mu.Lock()
	for ch := range a.subs {
		select {
		case ch <- b:
		default: // a page that does not read: it asks for the state when it comes back
		}
	}
	a.mu.Unlock()
	if ev == "status" && a.edge != nil {
		a.edge.status(v.(Status))
	}
	if ev == "laptop.clip" && a.clip != nil {
		if t, ok := v.(string); ok {
			a.clip.fromLaptop(t)
		}
	}
}

func (a *App) listen() (net.Listener, error) {
	b := make([]byte, 24)
	if _, err := rand.Read(b); err != nil {
		return nil, err
	}
	a.key = hex.EncodeToString(b)
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return nil, err
	}
	a.port = l.Addr().(*net.TCPAddr).Port
	return l, nil
}
func (a *App) url() string { return fmt.Sprintf("http://127.0.0.1:%d/?k=%s", a.port, a.key) }

func (a *App) ok(s string) bool { return subtle.ConstantTimeCompare([]byte(s), []byte(a.key)) == 1 }

func (a *App) handler() http.Handler {
	ui, _ := fs.Sub(uiFS, "ui")
	if d := os.Getenv("BONGO_LINK_UI"); d != "" && os.Getenv("BONGO_LINK_PRINT") != "" { // working on the page: straight from the folder
		ui = os.DirFS(d)
	}
	files := http.FileServerFS(ui)
	m := http.NewServeMux()
	m.HandleFunc("GET /ws", a.ws)
	m.HandleFunc("GET /cast", a.cast)
	m.HandleFunc("GET /term", a.term)
	m.HandleFunc("GET /get", a.get)
	m.HandleFunc("POST /put", a.put)
	m.HandleFunc("POST /show", func(w http.ResponseWriter, r *http.Request) { a.open(); w.WriteHeader(204) })
	m.HandleFunc("POST /quit", func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(204); go a.quit() })
	m.HandleFunc("GET /", files.ServeHTTP)
	if os.Getenv("BONGO_LINK_DEBUG") != "" { // what every part of the program waits for
		m.HandleFunc("GET /stacks", func(w http.ResponseWriter, r *http.Request) { _ = pprof.Lookup("goroutine").WriteTo(w, 1) })
	}
	host := fmt.Sprintf("127.0.0.1:%d", a.port)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		h := w.Header()
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("X-Frame-Options", "DENY")
		h.Set("Referrer-Policy", "no-referrer")
		h.Set("Cache-Control", "no-store")
		h.Set("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self' ws://"+host)
		if r.Host != host {
			http.Error(w, "wrong address", 403)
			return
		}
		if o := r.Header.Get("Origin"); o != "" && o != "http://"+host {
			http.Error(w, "not from here", 403)
			return
		}
		if k := r.URL.Query().Get("k"); r.URL.Path == "/" && k != "" && a.ok(k) {
			http.SetCookie(w, &http.Cookie{Name: "bl", Value: a.key, Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode})
			http.Redirect(w, r, "/", 302)
			return
		}
		c, err := r.Cookie("bl")
		if !(err == nil && a.ok(c.Value)) && !a.ok(r.Header.Get("X-Bongo-Key")) {
			http.Error(w, "Open Bongo Link again.", 403)
			return
		}
		m.ServeHTTP(w, r)
	})
}

type req struct {
	ID    int             `json:"id"`
	M     string          `json:"m"`
	Addr  string          `json:"addr"`
	Lap   string          `json:"laptop"`
	Yes   bool            `json:"yes"`
	Path  string          `json:"path"`
	Name  string          `json:"name"`
	Job   int             `json:"job"`
	Q     map[string]any  `json:"q"`
	S     json.RawMessage `json:"s"`
	Files []string        `json:"files"`
}

func (a *App) state() map[string]any {
	_, startup := startupState()
	return map[string]any{"version": Version, "os": osName(), "pc": pcName(), "laptops": a.st.laptops(), "settings": a.st.settings(), "status": a.c.status(), "startup": startup, "edgeCan": edgeCan, "jobs": a.jobs.list(), "mcp": mcpSetup(), "key": strings.Fields(a.st.pub)[1]}
}

func (a *App) ws(w http.ResponseWriter, r *http.Request) {
	c, err := websocket.Accept(w, r, nil)
	if err != nil {
		return
	}
	defer c.CloseNow()
	c.SetReadLimit(4 << 20)
	ctx, stop := context.WithCancel(r.Context())
	defer stop()
	out := make(chan []byte, 256)
	a.mu.Lock()
	a.subs[out] = true
	a.mu.Unlock()
	a.c.needHelper(true)
	defer func() {
		a.mu.Lock()
		delete(a.subs, out)
		n := len(a.subs)
		a.mu.Unlock()
		a.c.needHelper(false)
		if n == 0 { // the window is closed: give its memory back
			time.AfterFunc(8*time.Second, debug.FreeOSMemory)
		}
	}()
	go func() {
		for {
			select {
			case b := <-out:
				t, end := context.WithTimeout(ctx, 20*time.Second)
				err := c.Write(t, websocket.MessageText, b)
				end()
				if err != nil {
					stop()
					return
				}
			case <-ctx.Done():
				return
			}
		}
	}()
	for {
		_, b, err := c.Read(ctx)
		if err != nil {
			return
		}
		var q req
		if json.Unmarshal(b, &q) != nil {
			continue
		}
		go func() {
			v, err := a.do(ctx, q)
			o := map[string]any{"id": q.ID, "r": v}
			if err != nil {
				o = map[string]any{"id": q.ID, "e": err.Error()}
			}
			b, _ := json.Marshal(o)
			select {
			case out <- b:
			case <-ctx.Done():
			}
		}()
	}
}

func (a *App) do(ctx context.Context, q req) (any, error) {
	switch q.M {
	case "state":
		return a.state(), nil
	case "find":
		return find(ctx, 1600*time.Millisecond, "", q.Addr), nil
	case "pair":
		return nil, a.pair(q.Addr)
	case "pair.answer":
		a.pmu.Lock()
		ch := a.match
		a.pmu.Unlock()
		if ch != nil {
			select {
			case ch <- q.Yes:
			default:
			}
		}
		return nil, nil
	case "pair.stop":
		a.pmu.Lock()
		if a.pstop != nil {
			a.pstop()
		}
		a.pmu.Unlock()
		return nil, nil
	case "use":
		a.st.edit(func() { a.st.S.Current = q.Lap })
		a.c.again(true)
		return nil, nil
	case "forget":
		cur := a.st.settings().Current == q.Lap
		if cur { // the laptop forgets this computer, too, when it can be asked
			t, end := context.WithTimeout(ctx, 4*time.Second)
			_, _ = a.c.call(t, map[string]any{"m": "forget", "key": strings.Fields(a.st.pub)[1]})
			end()
		}
		a.st.drop(q.Lap)
		if cur {
			a.c.again(true)
		}
		return a.state(), nil
	case "again":
		a.c.again(false)
		return nil, nil
	case "laptop":
		t, end := context.WithTimeout(ctx, 70*time.Second)
		defer end()
		return a.c.call(t, q.Q)
	case "set":
		old := a.st.settings()
		var bad error
		a.st.edit(func() { bad = json.Unmarshal(q.S, &a.st.S); a.st.S.Current = old.Current; a.st.S.fix() })
		if bad != nil {
			return nil, bad
		}
		n := a.st.settings()
		if n.ShareFile && !old.ShareFile {
			if c := a.c.client(); c != nil {
				go a.c.share.offer(a.c.online, c, a.st)
			}
		}
		if a.edge != nil {
			a.edge.settings(n)
		}
		a.emit("settings", n)
		return n, nil
	case "startup":
		return q.Yes, setStartup(q.Yes)
	case "ai": // the user's own AIs on this computer
		me, _ := os.Executable()
		return aiApps(me), nil
	case "ai.set":
		return nil, aiSet(q.Path, q.Yes)
	case "save":
		return a.jobs.save(q.Path)
	case "job.stop":
		a.jobs.stop(q.Job)
		return nil, nil
	case "job.show":
		return nil, a.jobs.show(q.Job, q.Yes)
	case "update":
		return a.update(ctx, q.Path)
	}
	return nil, errors.New("unknown order")
}

func (s *Settings) fix() {
	s.Fps = min(max(s.Fps, 5), 60)
	s.Quality = min(max(s.Quality, 16), 40)
	if s.Height != 0 {
		s.Height = min(max(s.Height, 360), 2160)
	}
	switch s.Edge {
	case "right", "left", "top", "bottom":
	default:
		s.Edge = "right"
	}
}

func (a *App) pair(addr string) error {
	if net.ParseIP(addr) == nil {
		ip, err := net.DefaultResolver.LookupIP(a.ctx, "ip4", addr)
		if err != nil || len(ip) == 0 {
			return errors.New("There is no computer with this name in your network.")
		}
		addr = ip[0].String()
	}
	a.pmu.Lock()
	if a.pstop != nil {
		a.pstop()
	}
	ctx, stop := context.WithTimeout(a.ctx, 150*time.Second)
	a.pstop, a.match = stop, make(chan bool, 1)
	match := a.match
	a.pmu.Unlock()
	go func() {
		defer stop()
		l, err := pair(ctx, addr, a.st.pub, pcName(), osName(), func(code, name string) { a.emit("pair.code", map[string]string{"code": code, "name": name}) }, match)
		if err != nil {
			a.emit("pair.end", map[string]any{"ok": false, "why": err.Error()})
			return
		}
		a.st.put(*l)
		a.st.edit(func() { a.st.S.Current = l.ID })
		a.c.again(true)
		a.emit("pair.end", map[string]any{"ok": true, "laptop": l})
	}()
	return nil
}

// ---------------------------------------------------------------- the live screen: bongo-cast on the laptop <-> the page
func (a *App) cast(w http.ResponseWriter, r *http.Request) {
	c, err := websocket.Accept(w, r, &websocket.AcceptOptions{CompressionMode: websocket.CompressionDisabled})
	if err != nil {
		return
	}
	defer c.CloseNow()
	c.SetReadLimit(1 << 16)
	ctx, stop := context.WithCancel(r.Context())
	defer stop()
	var mu sync.Mutex
	var in io.WriteCloser
	go func() {
		defer stop()
		for {
			_, b, err := c.Read(ctx)
			if err != nil {
				return
			}
			mu.Lock()
			if in != nil {
				_, _ = in.Write(b)
			}
			mu.Unlock()
		}
	}()
	put := func(b []byte) error {
		t, end := context.WithTimeout(ctx, 20*time.Second)
		defer end()
		return c.Write(t, websocket.MessageBinary, b)
	}
	args := " --name " + quote(pcName())
	if r.URL.Query().Get("view") == "1" {
		args += " --view"
	}
	for ctx.Err() == nil {
		cl := a.c.client()
		if cl == nil {
			if put([]byte("S{\"wait\":\"offline\"}")) != nil {
				return
			}
			for ctx.Err() == nil && a.c.client() == nil {
				time.Sleep(150 * time.Millisecond)
			}
			continue
		}
		s, err := cl.NewSession()
		if err != nil {
			time.Sleep(300 * time.Millisecond)
			continue
		}
		wr, _ := s.StdinPipe()
		out, _ := s.StdoutPipe()
		n := a.st.settings()
		fps, height := n.Fps, n.Height
		if r.URL.Query().Get("small") == "1" { // the little picture in the overview
			fps, height = 6, 540
		}
		if put([]byte("N")) != nil || s.Start(fmt.Sprintf("/usr/libexec/bongo/bongo-cast --fps %d --height %d --qp %d%s", fps, height, n.Quality, args)) != nil {
			s.Close()
			return
		}
		mu.Lock()
		in = wr
		mu.Unlock()
		off := context.AfterFunc(ctx, func() { wr.Close(); time.AfterFunc(time.Second, func() { s.Close() }) })
		h := make([]byte, 5)
		var b []byte
		for {
			if _, err = io.ReadFull(out, h); err != nil {
				break
			}
			l := int(h[1])<<24 | int(h[2])<<16 | int(h[3])<<8 | int(h[4])
			if l > 32<<20 {
				break
			}
			if cap(b) < l+1 {
				b = make([]byte, l+1, l+l/2+4096)
			}
			b = b[:l+1]
			b[0] = h[0]
			if _, err = io.ReadFull(out, b[1:]); err != nil {
				break
			}
			if err = put(b); err != nil {
				break
			}
			if h[0] == 'S' && strings.Contains(string(b), `"stopped"`) {
				stop()
				break
			}
		}
		off()
		mu.Lock()
		in = nil
		mu.Unlock()
		s.Close()
		if ctx.Err() == nil {
			time.Sleep(200 * time.Millisecond)
		}
	}
}

// ---------------------------------------------------------------- the terminal
func (a *App) term(w http.ResponseWriter, r *http.Request) {
	c, err := websocket.Accept(w, r, nil)
	if err != nil {
		return
	}
	defer c.CloseNow()
	c.SetReadLimit(1 << 20)
	ctx, stop := context.WithCancel(r.Context())
	defer stop()
	cl := a.c.client()
	if cl == nil {
		_ = c.Close(websocket.StatusInternalError, "offline")
		return
	}
	s, err := cl.NewSession()
	if err != nil {
		return
	}
	defer s.Close()
	cols, rows := 100, 30
	_, _ = fmt.Sscan(r.URL.Query().Get("cols"), &cols)
	_, _ = fmt.Sscan(r.URL.Query().Get("rows"), &rows)
	if err = s.RequestPty("xterm-256color", rows, cols, nil); err != nil {
		return
	}
	in, _ := s.StdinPipe()
	out, _ := s.StdoutPipe()
	if err = s.Shell(); err != nil {
		return
	}
	go func() {
		defer stop()
		b := make([]byte, 32<<10)
		for {
			n, err := out.Read(b)
			if n > 0 {
				if c.Write(ctx, websocket.MessageBinary, b[:n]) != nil {
					return
				}
			}
			if err != nil {
				_ = c.Close(websocket.StatusNormalClosure, "ended")
				return
			}
		}
	}()
	for {
		t, b, err := c.Read(ctx)
		if err != nil {
			return
		}
		if t == websocket.MessageText {
			var z struct{ Cols, Rows int }
			if json.Unmarshal(b, &z) == nil && z.Cols > 1 && z.Rows > 1 {
				_ = s.WindowChange(z.Rows, z.Cols)
			}
			continue
		}
		if _, err = in.Write(b); err != nil {
			return
		}
	}
}

// ---------------------------------------------------------------- files: from the page to the laptop (dropped files), from the laptop to the page (previews)
func (a *App) put(w http.ResponseWriter, r *http.Request) {
	p := r.URL.Query().Get("path")
	if p == "" || r.ContentLength < 0 {
		http.Error(w, "no name", 400)
		return
	}
	cl := a.c.client()
	if cl == nil {
		http.Error(w, errOff.Error(), 503)
		return
	}
	t, err := a.c.exec(r.Context(), fmt.Sprintf("/usr/libexec/bongo/bongo-remote put %s %d", quote(p), r.ContentLength), io.LimitReader(r.Body, r.ContentLength))
	if err != nil {
		http.Error(w, err.Error(), 502)
		return
	}
	_, _ = io.WriteString(w, t)
}

func (a *App) get(w http.ResponseWriter, r *http.Request) {
	p := r.URL.Query().Get("path")
	cl := a.c.client()
	if cl == nil {
		http.Error(w, errOff.Error(), 503)
		return
	}
	s, err := cl.NewSession()
	if err != nil {
		http.Error(w, errOff.Error(), 503)
		return
	}
	defer s.Close()
	out, _ := s.StdoutPipe()
	if err = s.Start("/usr/libexec/bongo/bongo-remote get " + quote(p)); err != nil {
		http.Error(w, "The laptop did not send it.", 502)
		return
	}
	if r.URL.Query().Get("save") == "1" {
		w.Header().Set("Content-Disposition", fmt.Sprintf("attachment; filename=%q", filepath.Base(p)))
	}
	w.Header().Set("Content-Type", "application/octet-stream")
	w.Header().Set("Content-Security-Policy", "sandbox")
	_, _ = io.Copy(w, out)
}

// an update file (.bup) from this computer: the laptop checks its signature itself
func (a *App) update(ctx context.Context, name string) (any, error) {
	if !strings.HasSuffix(name, ".bup") || strings.ContainsAny(name, "\n\x00") {
		return nil, errors.New("That is not an update file (.bup).")
	}
	return a.c.exec(ctx, "f="+quote(name)+`; p="/data/Downloads/${f##*/}"; bongo update apply "$p"; r=$?; rm -f "$p"; exit $r`, nil)
}
