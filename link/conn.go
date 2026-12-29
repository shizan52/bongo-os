package main

// conn.go - the connection to the laptop, and everything that keeps it: a sign of life every few seconds, a new try at once when the network changes or the
// computer wakes up, the laptop is found again when its address has changed.  It is SSH: encrypted, the laptop proves who it is with its key, this computer too.

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"golang.org/x/crypto/ssh"
)

type Status struct {
	State  string `json:"state"` // none, looking, online, lost, refused
	Why    string `json:"why,omitempty"`
	Addr   string `json:"addr,omitempty"`
	Ms     int    `json:"ms,omitempty"` // how long an answer takes
	Next   int64  `json:"next,omitempty"`
	Laptop string `json:"laptop,omitempty"`
	Name   string `json:"name,omitempty"`
}

type Conn struct {
	st     *Store
	emit   func(ev string, v any)
	mu     sync.Mutex
	c      *ssh.Client
	now    Status
	kick   chan struct{}
	rpc    *rpc
	want   atomic.Int32 // how many need the laptop's helper (the window, the shared mouse)
	share  *FileShare
	ups    []func(*ssh.Client, context.Context)
	online context.Context
}

func newConn(st *Store, emit func(string, any)) *Conn {
	return &Conn{st: st, emit: emit, kick: make(chan struct{}, 1), now: Status{State: "none"}}
}

func (k *Conn) set(s Status) {
	k.mu.Lock()
	if l := k.st.laptop(k.st.settings().Current); l != nil {
		s.Laptop, s.Name = l.ID, l.Name
	}
	same := s == k.now
	k.now = s
	k.mu.Unlock()
	if !same {
		k.emit("status", s)
	}
}
func (k *Conn) status() Status { k.mu.Lock(); defer k.mu.Unlock(); return k.now }
func (k *Conn) client() *ssh.Client {
	k.mu.Lock()
	defer k.mu.Unlock()
	return k.c
}

// again: try now, whatever the plan was (another laptop was chosen, the user pressed "Try now")
func (k *Conn) again(drop bool) {
	if drop {
		if c := k.client(); c != nil {
			c.Close()
		}
	}
	select {
	case k.kick <- struct{}{}:
	default:
	}
}

func netSign() string { // changes when a cable is plugged in, the Wi-Fi changes ...
	s := ""
	if as, err := net.InterfaceAddrs(); err == nil {
		for _, a := range as {
			s += a.String() + " "
		}
	}
	return s
}

func (k *Conn) dial(ctx context.Context, l *Laptop, addr string, t time.Duration) (*ssh.Client, error) {
	hk, _, _, _, err := ssh.ParseAuthorizedKey([]byte(l.Host))
	if err != nil {
		return nil, err
	}
	cfg := &ssh.ClientConfig{User: "root", Auth: []ssh.AuthMethod{ssh.PublicKeys(k.st.sign)}, HostKeyCallback: ssh.FixedHostKey(hk), HostKeyAlgorithms: []string{ssh.KeyAlgoED25519}, ClientVersion: "SSH-2.0-BongoLink_" + Version, Timeout: t}
	d := net.Dialer{Timeout: t, KeepAlive: 10 * time.Second}
	n, err := d.DialContext(ctx, "tcp", net.JoinHostPort(addr, "22"))
	if err != nil {
		return nil, err
	}
	if tc, ok := n.(*net.TCPConn); ok {
		_ = tc.SetNoDelay(true)
	}
	_ = n.SetDeadline(time.Now().Add(t + 6*time.Second))
	c, ch, rq, err := ssh.NewClientConn(n, addr, cfg)
	if err != nil {
		n.Close()
		return nil, err
	}
	_ = n.SetDeadline(time.Time{})
	return ssh.NewClient(c, ch, rq), nil
}

func (k *Conn) connect(ctx context.Context, l *Laptop) (*ssh.Client, string, error) {
	var last error
	if l.Addr != "" {
		c, err := k.dial(ctx, l, l.Addr, 2500*time.Millisecond)
		if err == nil {
			return c, l.Addr, nil
		}
		last = err
	}
	for _, f := range find(ctx, 2*time.Second, l.ID, l.Addr) {
		if f.Addr == l.Addr && last != nil && !isNet(last) {
			break
		}
		c, err := k.dial(ctx, l, f.Addr, 5*time.Second)
		if err == nil {
			l.Ver = f.Ver
			return c, f.Addr, nil
		}
		last = err
	}
	return nil, "", last
}
func isNet(e error) bool { var n net.Error; return errors.As(e, &n) }

func explain(e error) (state, why string) {
	s := e.Error()
	switch {
	case strings.Contains(s, "unable to authenticate"):
		return "refused", "The laptop does not know this computer any more. Connect it again."
	case strings.Contains(s, "host key mismatch"):
		return "refused", "Another computer answered at the laptop's address, or Bongo OS was installed anew. Remove the laptop here and connect it again."
	case strings.Contains(s, "refused"):
		return "lost", "The laptop is on, but remote access is switched off: Settings, Bongo Link."
	}
	return "lost", "The laptop is off, asleep or in another network."
}

func (k *Conn) run(ctx context.Context) {
	fails := 0
	waits := []time.Duration{300 * time.Millisecond, time.Second, 2 * time.Second, 4 * time.Second, 8 * time.Second, 15 * time.Second, 30 * time.Second}
	for ctx.Err() == nil {
		l := k.st.laptop(k.st.settings().Current)
		if l == nil {
			k.set(Status{State: "none"})
			select {
			case <-ctx.Done():
				return
			case <-k.kick:
			}
			continue
		}
		if fails == 0 {
			k.set(Status{State: "looking"})
		}
		c, addr, err := k.connect(ctx, l)
		if err == nil {
			fails = 0
			if addr != l.Addr {
				l.Addr = addr
				k.st.put(*l)
			}
			k.hold(ctx, c, addr)
			continue
		}
		state, why := explain(err)
		w := waits[min(fails, len(waits)-1)]
		if state == "refused" {
			w = time.Minute
		}
		fails++
		k.set(Status{State: state, Why: why, Next: time.Now().Add(w).UnixMilli()})
		k.pause(ctx, w)
	}
}

// pause waits, but ends early when the network has changed or this computer has just woken up
func (k *Conn) pause(ctx context.Context, w time.Duration) {
	n, end, t0 := netSign(), time.Now().Add(w), time.Now().Round(0)
	for time.Now().Before(end) {
		select {
		case <-ctx.Done():
			return
		case <-k.kick:
			return
		case <-time.After(min(time.Second, max(time.Until(end), 10*time.Millisecond))):
		}
		if now := time.Now().Round(0); now.Sub(t0) > 8*time.Second || netSign() != n {
			return
		} else {
			t0 = now
		}
	}
}

func (k *Conn) hold(ctx context.Context, c *ssh.Client, addr string) {
	on, off := context.WithCancel(ctx)
	defer off()
	k.mu.Lock()
	k.c, k.online = c, on
	k.mu.Unlock()
	k.set(Status{State: "online", Addr: addr})
	if k.want.Load() > 0 {
		go k.helper()
	}
	if k.share != nil {
		go k.share.offer(on, c, k.st)
	}
	for _, f := range k.ups {
		go f(c, on)
	}
	dead := make(chan struct{})
	go func() { _ = c.Wait(); close(dead) }()
	n, t0 := netSign(), time.Now().Round(0)
	every := time.NewTicker(4 * time.Second)
	defer every.Stop()
loop:
	for {
		select {
		case <-ctx.Done():
			break loop
		case <-dead:
			break loop
		case <-k.kick:
			if l := k.st.laptop(k.st.settings().Current); l == nil || l.ID != k.status().Laptop {
				break loop
			}
		case <-every.C:
		}
		limit := 9 * time.Second // the laptop may be busy
		if now := time.Now().Round(0); now.Sub(t0) > 15*time.Second || netSign() != n {
			limit = 2 * time.Second // it slept, or the network is another one: find out quickly
		}
		n, t0 = netSign(), time.Now().Round(0)
		q := make(chan error, 1)
		at := time.Now()
		go func() { _, _, e := c.SendRequest("keepalive@openssh.com", true, nil); q <- e }()
		select {
		case e := <-q:
			if e != nil {
				break loop
			}
			s := k.status()
			if ms := int(time.Since(at).Milliseconds()); s.State == "online" && (ms > s.Ms+15 || ms < s.Ms-15 || s.Ms == 0) {
				s.Ms = max(1, ms)
				k.set(s)
			}
		case <-dead:
			break loop
		case <-time.After(limit):
			break loop
		}
	}
	c.Close()
	k.mu.Lock()
	k.c, k.rpc = nil, nil
	k.mu.Unlock()
}

// ---------------------------------------------------------------- the laptop's helper (bongo-remote serve): questions and answers, a line of JSON each
type rpc struct {
	in   io.WriteCloser
	mu   sync.Mutex
	n    int
	wait map[int]chan json.RawMessage
	dead chan struct{}
}

var errOff = errors.New("The laptop is not connected.")

func (k *Conn) needHelper(on bool) {
	if on {
		if k.want.Add(1) == 1 {
			go k.helper()
		}
		return
	}
	if k.want.Add(-1) == 0 {
		time.AfterFunc(5*time.Second, func() {
			if k.want.Load() == 0 {
				k.mu.Lock()
				r := k.rpc
				k.rpc = nil
				k.mu.Unlock()
				if r != nil {
					r.in.Close()
				}
			}
		})
	}
}

func (k *Conn) helper() *rpc {
	k.mu.Lock()
	defer k.mu.Unlock()
	if k.rpc != nil {
		return k.rpc
	}
	if k.c == nil {
		return nil
	}
	s, err := k.c.NewSession()
	if err != nil {
		return nil
	}
	in, _ := s.StdinPipe()
	out, _ := s.StdoutPipe()
	if err = s.Start("/usr/libexec/bongo/bongo-remote serve"); err != nil {
		s.Close()
		return nil
	}
	r := &rpc{in: in, wait: map[int]chan json.RawMessage{}, dead: make(chan struct{})}
	k.rpc = r
	go func() {
		defer s.Close()
		sc := bufio.NewScanner(out)
		sc.Buffer(make([]byte, 1<<16), 16<<20)
		for sc.Scan() {
			var m struct {
				ID   int    `json:"id"`
				Ev   string `json:"ev"`
				Text string `json:"text"`
			}
			b := append([]byte(nil), sc.Bytes()...)
			if json.Unmarshal(b, &m) != nil {
				continue
			}
			if m.Ev != "" {
				k.emit("laptop."+m.Ev, m.Text)
				continue
			}
			r.mu.Lock()
			ch := r.wait[m.ID]
			delete(r.wait, m.ID)
			r.mu.Unlock()
			if ch != nil {
				ch <- b
			}
		}
		close(r.dead)
		k.mu.Lock()
		if k.rpc == r {
			k.rpc = nil
		}
		k.mu.Unlock()
	}()
	return r
}

// call asks the laptop's helper; q holds "m" and what belongs to it
func (k *Conn) call(ctx context.Context, q map[string]any) (json.RawMessage, error) {
	r := k.helper()
	if r == nil {
		return nil, errOff
	}
	ch := make(chan json.RawMessage, 1)
	r.mu.Lock()
	r.n++
	id := r.n
	r.wait[id] = ch
	q["id"] = id
	b, _ := json.Marshal(q)
	_, err := r.in.Write(append(b, '\n'))
	r.mu.Unlock()
	if err != nil {
		return nil, errOff
	}
	select {
	case a := <-ch:
		var m struct {
			R json.RawMessage `json:"r"`
			E *string         `json:"e"`
		}
		if err = json.Unmarshal(a, &m); err != nil {
			return nil, err
		}
		if m.E != nil {
			return nil, errors.New(*m.E)
		}
		return m.R, nil
	case <-r.dead:
		return nil, errOff
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

func quote(s string) string { return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'" }

// exec runs a command on the laptop and returns what it says
func (k *Conn) exec(ctx context.Context, cmd string, in io.Reader) (string, error) {
	c := k.client()
	if c == nil {
		return "", errOff
	}
	s, err := c.NewSession()
	if err != nil {
		return "", errOff
	}
	defer s.Close()
	stop := context.AfterFunc(ctx, func() { s.Close() })
	defer stop()
	s.Stdin = in
	b, err := s.CombinedOutput(cmd)
	t := strings.TrimSpace(string(b))
	var x *ssh.ExitError
	if errors.As(err, &x) {
		if t == "" {
			t = fmt.Sprintf("It ended with the number %d.", x.ExitStatus())
		}
		return t, errors.New(t)
	}
	return t, err
}
