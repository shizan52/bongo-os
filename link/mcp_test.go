package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// a small bongo-mcp: answers everything with the method's name, and dies on "die"
func fake(n *atomic.Int32, off *atomic.Bool, seen chan string) func(context.Context) (*far, error) {
	return func(context.Context) (*far, error) {
		if off.Load() {
			return nil, errors.New("The laptop is off.")
		}
		n.Add(1)
		ir, iw := io.Pipe()
		or, ow := io.Pipe()
		end := func() { ow.Close(); ir.Close() }
		go func() {
			r := bufio.NewReader(ir)
			for {
				l, err := r.ReadBytes('\n')
				if err != nil {
					end()
					return
				}
				var m msg
				_ = json.Unmarshal(l, &m)
				seen <- m.Method + " " + string(m.ID)
				if m.Method == "die" {
					end()
					return
				}
				if m.ID != nil {
					j, _ := json.Marshal(map[string]any{"jsonrpc": "2.0", "id": m.ID, "result": map[string]string{"was": m.Method}})
					_, _ = ow.Write(append(j, '\n'))
				}
			}
		}()
		return &far{in: iw, out: or, end: end}, nil
	}
}

func TestBridge(t *testing.T) {
	var n atomic.Int32
	var off atomic.Bool
	seen := make(chan string, 100)
	keep := filepath.Join(t.TempDir(), "mcp.json")
	b := &bridge{dial: fake(&n, &off, seen), keep: keep}
	ir, iw := io.Pipe()
	or, ow := io.Pipe()
	done := make(chan bool)
	go func() { b.serve(ir, ow); close(done) }()
	r := bufio.NewReader(or)
	ask := func(l string) string {
		_, _ = io.WriteString(iw, l+"\n")
		s := make(chan string, 1)
		go func() { x, _ := r.ReadString('\n'); s <- x }()
		select {
		case x := <-s:
			return x
		case <-time.After(5 * time.Second):
			t.Fatal("no answer to " + l)
			return ""
		}
	}
	want := func(got string, words ...string) {
		t.Helper()
		for _, w := range words {
			if !strings.Contains(got, w) {
				t.Fatalf("%q is not in %q", w, got)
			}
		}
	}
	want(ask(`{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"clientInfo":{"name":"claude-ai"}}}`), `"id":1`, `"was":"initialize"`)
	want(ask(`{"jsonrpc":"2.0","id":"a","method":"tools/list"}`), `"id":"a"`, `"was":"tools/list"`)
	want(ask(`{"jsonrpc":"2.0","id":3,"method":"die"}`), `"id":3`, "was lost") // the laptop goes while it works
	want(ask(`{"jsonrpc":"2.0","id":4,"method":"tools/call"}`), `"id":4`, `"was":"tools/call"`)
	if n.Load() != 2 {
		t.Fatal("connections:", n.Load())
	}
	var all []string
	for len(seen) > 0 {
		all = append(all, <-seen)
	}
	want(strings.Join(all, ","), `die 3,initialize "bongo-link",tools/call 4`) // after a new connection it knows again who asks
	off.Store(true)
	want(ask(`{"jsonrpc":"2.0","id":5,"method":"die"}`), "was lost")
	want(ask(`{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28"}}}`), `"isError":true`, "The laptop is off.", `"resultType":"complete"`)
	want(ask(`{"jsonrpc":"2.0","id":7,"method":"tools/list"}`), `"id":7`, `"was":"tools/list"`) // from memory
	want(ask(`{"jsonrpc":"2.0","id":8,"method":"else"}`), `"code":-32000`)
	want(ask(`nonsense`), "-32700")
	iw.Close()
	select {
	case <-done:
	case <-time.After(3 * time.Second):
		t.Fatal("it does not end")
	}
	// the next start, with the laptop off: the AI's program still gets its tools
	b = &bridge{dial: fake(&n, &off, seen), keep: keep}
	ir, iw = io.Pipe()
	or, ow = io.Pipe()
	r = bufio.NewReader(or)
	go b.serve(ir, ow)
	want(ask(`{"jsonrpc":"2.0","id":1,"method":"initialize"}`), `"was":"initialize"`)
	iw.Close()
}

func TestAIFile(t *testing.T) {
	h := t.TempDir()
	for _, k := range []string{"APPDATA", "XDG_CONFIG_HOME"} {
		t.Setenv(k, filepath.Join(h, "conf"))
	}
	t.Setenv("USERPROFILE", h)
	t.Setenv("HOME", h)
	t.Setenv("PATH", h)
	cf, _ := os.UserConfigDir()
	_ = os.MkdirAll(filepath.Join(cf, "Claude"), 0o700)
	p := filepath.Join(cf, "Claude", "claude_desktop_config.json")
	_ = os.WriteFile(p, []byte(`{"big": 12345678901234567890, "mcpServers": {"other": {"command": "x<y"}}}`), 0o600)
	if err := aiSet("claude", true); err != nil {
		t.Fatal(err)
	}
	b, _ := os.ReadFile(p)
	for _, w := range []string{"12345678901234567890", `"x<y"`, `"bongo"`, `"mcp"`} {
		if !strings.Contains(string(b), w) {
			t.Fatal(w, string(b))
		}
	}
	me, _ := os.Executable()
	if l := aiApps(me); len(l) != 1 || !l[0].On {
		t.Fatal(l)
	}
	if err := aiSet("claude", false); err != nil {
		t.Fatal(err)
	}
	if b, _ = os.ReadFile(p); strings.Contains(string(b), "bongo") || !strings.Contains(string(b), "other") {
		t.Fatal(string(b))
	}
	_ = os.WriteFile(p, []byte("{broken"), 0o600)
	if aiSet("claude", true) == nil {
		t.Fatal("a broken file was written over")
	}
	if b, _ = os.ReadFile(p); string(b) != "{broken" {
		t.Fatal(string(b))
	}
}
