// Bongo Link - use a Bongo OS laptop from Windows, Linux or Mac: its screen live, one mouse and keyboard, files, clipboard, terminal, and a door for the
// user's own AI.  (c) 2026 Tayb Hassan Shizan.
//
//	BongoLink                   opens the window (the program itself stays beside the clock and keeps the connection)
//	BongoLink --agent           only the program beside the clock (that is how it starts with the computer)
//	BongoLink find              lists the laptops in this network
//	BongoLink run "COMMAND"     runs a command on the laptop
//	BongoLink mcp               for the user's own AI: an MCP server on stdin/stdout
package main

import (
	"context"
	_ "embed"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"runtime/debug"
	"sync"
	"time"
)

//go:embed icon.ico
var iconICO []byte

//go:embed icon.png
var iconPNG []byte

func fmtSscanf(s string, w, h *int32) (int, error) { return fmt.Sscanf(s, "%dx%d", w, h) }

type running struct {
	Port int    `json:"port"`
	Key  string `json:"key"`
	Ver  string `json:"ver"`
}

func agentFile(st *Store) string { return filepath.Join(st.dir, "agent.json") }

// already: Bongo Link runs -> ask it for something ("show", "quit")
func already(st *Store, what string) bool {
	b, err := os.ReadFile(agentFile(st))
	var r running
	if err != nil || json.Unmarshal(b, &r) != nil || r.Port == 0 {
		return false
	}
	if what == "show" && r.Ver != Version { // an older one: the new one takes its place
		what = "quit"
	}
	q, _ := http.NewRequest("POST", fmt.Sprintf("http://127.0.0.1:%d/%s", r.Port, what), nil)
	q.Header.Set("X-Bongo-Key", r.Key)
	c := http.Client{Timeout: 2 * time.Second}
	a, err := c.Do(q)
	if err != nil {
		return false
	}
	a.Body.Close()
	if what == "quit" {
		time.Sleep(700 * time.Millisecond)
		return false
	}
	return a.StatusCode == 204
}

func die(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}

func main() {
	args := os.Args[1:]
	if len(args) == 2 && args[0] == "--window" {
		windowMain(args[1])
		return
	}
	st, err := openStore()
	if err != nil {
		message("Bongo Link", "Bongo Link cannot write to its folder:\n"+err.Error())
		os.Exit(1)
	}
	quiet := false
	if len(args) > 0 {
		switch args[0] {
		case "mcp":
			if err = mcpMain(st); err != nil {
				die(err)
			}
			return
		case "find":
			for _, f := range find(context.Background(), 2*time.Second, "") {
				fmt.Printf("%-16s %-20s Bongo OS %s\n", f.Addr, f.Name, f.Ver)
			}
			return
		case "run":
			l := st.laptop(st.settings().Current)
			if l == nil || len(args) < 2 {
				die(fmt.Errorf("Bongo Link run \"COMMAND\" (a laptop must be connected first)"))
			}
			k := newConn(st, func(string, any) {})
			c, _, err := k.connect(context.Background(), l)
			if err != nil {
				_, why := explain(err)
				die(fmt.Errorf("%s", why))
			}
			s, err := c.NewSession()
			if err != nil {
				die(err)
			}
			s.Stdin, s.Stdout, s.Stderr = os.Stdin, os.Stdout, os.Stderr
			if s.Run(args[1]) != nil {
				os.Exit(1)
			}
			return
		case "--agent", "agent": // ("agent": how the earlier Bongo Link was started with Windows)
			quiet = true
		case "--quit":
			already(st, "quit")
			return
		}
	}
	if already(st, "show") {
		return
	}
	if to, _ := install(); to != "" {
		if me, _ := os.Executable(); filepath.Clean(to) != filepath.Clean(me) { // it has put itself in its place: go on from there
			c, err := os.StartProcess(to, append([]string{to}, args...), &os.ProcAttr{Files: []*os.File{nil, nil, nil}})
			if err == nil {
				_ = c.Release()
				return
			}
		}
	}
	debug.SetGCPercent(40) // it stays all day beside the clock
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	a := &App{st: st, subs: map[chan []byte]bool{}, ctx: ctx}
	a.c = newConn(st, a.emit)
	a.c.share = newShare()
	a.jobs = &jobs{a: a}
	a.clip = &clipShare{a: a}
	a.edge = newEdge(a)
	l, err := a.listen()
	if err != nil {
		message("Bongo Link", "Bongo Link could not start:\n"+err.Error())
		os.Exit(1)
	}
	var once sync.Mutex
	a.open = func() {
		go func() {
			if once.TryLock() {
				defer once.Unlock()
				showWindow(a.url())
				time.Sleep(400 * time.Millisecond)
			}
		}()
	}
	a.quit = stop
	b, _ := json.Marshal(running{a.port, a.key, Version})
	_ = os.WriteFile(agentFile(st), b, 0o600)
	defer os.Remove(agentFile(st))
	s := &http.Server{Handler: a.handler(), ReadHeaderTimeout: 10 * time.Second}
	go func() { _ = s.Serve(l) }()
	go a.c.run(ctx)
	go a.clip.run(ctx)
	if os.Getenv("BONGO_LINK_PRINT") != "" { // tests: the page's address, no window, nothing beside the clock
		fmt.Println(a.url())
		<-ctx.Done()
		return
	}
	if !quiet {
		a.open()
	}
	tray(a, stop)
}
