package main

// mcp.go - `BongoLink mcp`: the door for the user's own AI (Claude, ChatGPT, others that speak MCP).  The AI's program starts this and talks to it on
// stdin/stdout; every line goes through the encrypted connection to bongo-mcp on the laptop, which has the tools and asks the owner there.
// The laptop may sleep, restart or change its Wi-Fi: this stays, connects again with the next question, and says plainly when that is not possible.

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sync"
	"time"

	"golang.org/x/crypto/ssh"
)

func mcpSetup() map[string]any {
	me, _ := os.Executable()
	return map[string]any{"command": me, "args": []string{"mcp"}}
}

type far struct { // one connection to bongo-mcp
	in   io.WriteCloser
	out  io.Reader
	end  func()
	wait map[string]string // the questions that are on the way: id -> method
}

type bridge struct {
	dial func(context.Context) (*far, error)
	keep string // the file with the answers that do not change: what this server is, its tools

	mu    sync.Mutex
	now   *far
	hello []byte // the client's "initialize": said again after a new connection
	bad   error
	badAt time.Time
	known map[string]json.RawMessage
	dmu   sync.Mutex
	omu   sync.Mutex
	w     io.Writer
}

type msg struct {
	ID     json.RawMessage `json:"id"`
	Method string          `json:"method"`
	Result json.RawMessage `json:"result"`
	Params struct {
		Meta map[string]json.RawMessage `json:"_meta"`
	} `json:"params"`
}

const ownID = `"bongo-link"`

func (b *bridge) put(line []byte) {
	b.omu.Lock()
	defer b.omu.Unlock()
	_, _ = b.w.Write(append(bytes.TrimRight(line, "\r\n"), '\n'))
}
func (b *bridge) answer(id json.RawMessage, key string, v any) {
	j, _ := json.Marshal(map[string]any{"jsonrpc": "2.0", "id": id, key: v})
	b.put(j)
}

// the connection; made now when there is none
func (b *bridge) live() (*far, error) {
	b.dmu.Lock()
	defer b.dmu.Unlock()
	b.mu.Lock()
	f, bad, at, hello := b.now, b.bad, b.badAt, b.hello
	b.mu.Unlock()
	if f != nil {
		return f, nil
	}
	if bad != nil && time.Since(at) < 3*time.Second {
		return nil, bad
	}
	ctx, end := context.WithTimeout(context.Background(), 20*time.Second)
	defer end()
	f, err := b.dial(ctx)
	b.mu.Lock()
	defer b.mu.Unlock()
	b.bad, b.badAt = err, time.Now()
	if err != nil {
		return nil, err
	}
	f.wait = map[string]string{}
	b.now = f
	if hello != nil {
		_, _ = f.in.Write(hello)
	}
	go b.listen(f)
	return f, nil
}

func (b *bridge) listen(f *far) {
	r := bufio.NewReaderSize(f.out, 1<<16)
	for {
		line, err := r.ReadBytes('\n')
		if len(bytes.TrimSpace(line)) > 0 {
			var m msg
			if json.Unmarshal(line, &m) == nil {
				id := string(m.ID)
				if id == ownID {
					continue
				}
				b.mu.Lock()
				what := f.wait[id]
				delete(f.wait, id)
				if m.Result != nil && (what == "initialize" || what == "tools/list" || what == "server/discover") {
					b.known[what] = m.Result
					if j, e := json.Marshal(b.known); e == nil && b.keep != "" {
						_ = os.WriteFile(b.keep, j, 0o600)
					}
				}
				b.mu.Unlock()
				b.put(line)
			}
		}
		if err != nil {
			break
		}
	}
	b.mu.Lock()
	if b.now == f {
		b.now = nil
	}
	lost := f.wait
	f.wait = nil
	b.mu.Unlock()
	f.end()
	for id, what := range lost {
		b.sorry(json.RawMessage(id), what, false, "The connection to the laptop was lost while it worked on this. Look what is done before you do it again.")
	}
}

// an answer in place of the laptop's
func (b *bridge) sorry(id json.RawMessage, what string, modern bool, why string) {
	b.mu.Lock()
	k := b.known[what]
	b.mu.Unlock()
	switch {
	case what == "tools/call":
		r := map[string]any{"content": []any{map[string]string{"type": "text", "text": why}}, "isError": true}
		if modern {
			r["resultType"] = "complete"
		}
		b.answer(id, "result", r)
	case k != nil: // (the AI's program keeps the tools and can go on when the laptop is back)
		b.answer(id, "result", k)
	default:
		b.answer(id, "error", map[string]any{"code": -32000, "message": why})
	}
}

func (b *bridge) take(line []byte) {
	var m msg
	if json.Unmarshal(line, &m) != nil {
		b.answer(json.RawMessage("null"), "error", map[string]any{"code": -32700, "message": "Parse error"})
		return
	}
	_, modern := m.Params.Meta["io.modelcontextprotocol/protocolVersion"]
	if m.ID == nil || string(m.ID) == "null" { // a notice: only of use where the question went
		b.mu.Lock()
		f := b.now
		b.mu.Unlock()
		if f != nil && m.Method != "" {
			_, _ = f.in.Write(line)
		}
		return
	}
	f, err := b.live()
	if err == nil {
		b.mu.Lock()
		if f.wait == nil {
			err = errors.New("The connection to the laptop was lost. Try again.")
		} else {
			f.wait[string(m.ID)] = m.Method
			if m.Method == "initialize" {
				var o map[string]json.RawMessage
				_ = json.Unmarshal(line, &o)
				o["id"] = json.RawMessage(ownID)
				h, _ := json.Marshal(o)
				b.hello = append(h, '\n')
			}
		}
		b.mu.Unlock()
	}
	if err != nil {
		b.sorry(m.ID, m.Method, modern, err.Error())
		return
	}
	if _, e := f.in.Write(line); e != nil {
		f.end() // listen() answers
	}
}

func (b *bridge) serve(in io.Reader, out io.Writer) {
	b.w, b.known = out, map[string]json.RawMessage{}
	if j, err := os.ReadFile(b.keep); err == nil {
		_ = json.Unmarshal(j, &b.known)
	}
	r := bufio.NewReaderSize(in, 1<<16)
	var first sync.WaitGroup
	for {
		line, err := r.ReadBytes('\n')
		if len(bytes.TrimSpace(line)) > 0 {
			line = append(bytes.TrimRight(line, "\r\n"), '\n')
			b.mu.Lock()
			up := b.now != nil
			b.mu.Unlock()
			if up {
				b.take(line)
			} else { // (connecting takes a moment; the order of the questions is kept, they wait at live())
				first.Add(1)
				go func() { defer first.Done(); b.take(line) }()
			}
		}
		if err != nil {
			break
		}
	}
	first.Wait()
	b.mu.Lock()
	f := b.now
	b.mu.Unlock()
	if f != nil {
		f.in.Close()
		f.end()
	}
}

func mcpDial(ctx context.Context) (*far, error) {
	st, err := openStore() // (anew: the window may have connected another laptop since)
	if err != nil {
		return nil, err
	}
	l := st.laptop(st.settings().Current)
	if l == nil {
		return nil, errors.New("No laptop with Bongo OS is connected to this computer. Ask the user to open Bongo Link and connect it.")
	}
	c, _, err := newConn(st, func(string, any) {}).connect(ctx, l)
	if err != nil {
		_, why := explain(err)
		return nil, errors.New(why)
	}
	if c == nil {
		return nil, errors.New("The laptop is off, asleep or in another network.")
	}
	f, err := mcpStart(c)
	if err != nil {
		c.Close()
	}
	return f, err
}

func mcpStart(c *ssh.Client) (*far, error) {
	t, err := c.NewSession()
	if err != nil {
		return nil, err
	}
	if t.Run("test -x /usr/libexec/bongo/bongo-mcp") != nil {
		return nil, errors.New("This version of Bongo OS cannot be used by an AI yet. Ask the user to install the newest one: Settings, Bongo Update.")
	}
	s, err := c.NewSession()
	if err != nil {
		return nil, err
	}
	in, _ := s.StdinPipe()
	out, _ := s.StdoutPipe()
	if err = s.Start("exec /usr/libexec/bongo/bongo-mcp --from " + quote(pcName())); err != nil {
		return nil, err
	}
	stop := make(chan struct{})
	var once sync.Once
	end := func() { once.Do(func() { close(stop); c.Close() }) }
	go func() { // is it still there?  Without an answer for 20 s the connection is given up, and the next question makes a new one
		for {
			select {
			case <-stop:
				return
			case <-time.After(15 * time.Second):
			}
			ok := make(chan error, 1)
			go func() { _, _, e := c.SendRequest("keepalive@openssh.com", true, nil); ok <- e }()
			select {
			case e := <-ok:
				if e != nil {
					end()
					return
				}
			case <-time.After(20 * time.Second):
				end()
				return
			}
		}
	}()
	return &far{in: in, out: out, end: end}, nil
}

func mcpMain(st *Store) error {
	b := &bridge{dial: mcpDial, keep: filepath.Join(st.dir, "mcp.json")}
	b.serve(os.Stdin, os.Stdout)
	return nil
}

// ------------------------------------------------------------------ "Connect your AI" in the window
type aiApp struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	On   bool   `json:"on"` // it has our entry already
	file string
}

// the programs on this computer into which the entry can be written: only those that are there
func aiApps(me string) []aiApp {
	h, _ := os.UserHomeDir()
	cf, _ := os.UserConfigDir()
	var l []aiApp
	add := func(id, name, file string, there bool) {
		if !there {
			return
		}
		a := aiApp{ID: id, Name: name, file: file}
		if c, _, err := aiFile(file); err == nil {
			if s, ok := c["mcpServers"].(map[string]any); ok {
				if e, ok := s["bongo"].(map[string]any); ok && e["command"] == me {
					a.On = true
				}
			}
		}
		l = append(l, a)
	}
	dir := func(p string) bool { s, err := os.Stat(p); return err == nil && s.IsDir() }
	_, cc := exec.LookPath("claude")
	add("claude", "Claude", filepath.Join(cf, "Claude", "claude_desktop_config.json"), dir(filepath.Join(cf, "Claude")))
	add("claude-code", "Claude Code", filepath.Join(h, ".claude.json"), cc == nil)
	add("cursor", "Cursor", filepath.Join(h, ".cursor", "mcp.json"), dir(filepath.Join(h, ".cursor")))
	return l
}

func aiFile(p string) (map[string]any, []byte, error) {
	b, err := os.ReadFile(p)
	if errors.Is(err, os.ErrNotExist) || err == nil && len(bytes.TrimSpace(b)) == 0 {
		return map[string]any{}, nil, nil
	}
	if err != nil {
		return nil, nil, err
	}
	d := json.NewDecoder(bytes.NewReader(bytes.TrimPrefix(b, []byte("\xef\xbb\xbf"))))
	d.UseNumber() // (numbers stay as they are written)
	var c map[string]any
	if err = d.Decode(&c); err != nil || c == nil {
		return nil, nil, errors.New("Its settings file cannot be read. Add the lines below by hand.")
	}
	return c, b, nil
}

// aiSet writes our entry into the settings of such a program, or takes it out; everything else in the file stays
func aiSet(id string, on bool) error {
	me, _ := os.Executable()
	for _, a := range aiApps(me) {
		if a.ID != id {
			continue
		}
		if a.ID == "claude-code" { // it has a command for this, and may be writing its file just now
			say := func(args ...string) error { c := exec.Command("claude", args...); hideWindow(c); return c.Run() }
			_ = say("mcp", "remove", "--scope", "user", "bongo")
			if on && say("mcp", "add", "--scope", "user", "bongo", "--", me, "mcp") != nil {
				return errors.New("Claude Code did not take it. Use the command below by hand.")
			}
			return nil
		}
		if p, err := filepath.EvalSymlinks(a.file); err == nil {
			a.file = p
		}
		c, was, err := aiFile(a.file)
		if err != nil {
			return err
		}
		s, _ := c["mcpServers"].(map[string]any)
		if s == nil {
			if c["mcpServers"] != nil {
				return errors.New("Its settings file is not as expected. Add the lines below by hand.")
			}
			s = map[string]any{}
		}
		if on {
			s["bongo"] = map[string]any{"command": me, "args": []string{"mcp"}}
		} else {
			delete(s, "bongo")
		}
		c["mcpServers"] = s
		var o bytes.Buffer
		e := json.NewEncoder(&o)
		e.SetEscapeHTML(false)
		e.SetIndent("", "  ")
		if err = e.Encode(c); err != nil {
			return err
		}
		if was != nil {
			_ = os.WriteFile(a.file+".before-bongo", was, 0o600)
		}
		if err = os.WriteFile(a.file+".new", o.Bytes(), 0o600); err != nil {
			return err
		}
		return os.Rename(a.file+".new", a.file)
	}
	return errors.New("This program is not on this computer.")
}
