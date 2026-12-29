package main

// pair.go - the first meeting with a laptop.  Both screens show the same six digits; see bongo-door for why nobody can stand in between.

import (
	"bufio"
	"context"
	"crypto/rand"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"regexp"
	"strings"
	"time"
)

type pairMsg struct {
	T      string `json:"t"`
	V      int    `json:"v,omitempty"`
	Name   string `json:"name,omitempty"`
	OS     string `json:"os,omitempty"`
	Key    string `json:"key,omitempty"`
	Commit string `json:"commit,omitempty"`
	Nonce  string `json:"nonce,omitempty"`
	Host   string `json:"host,omitempty"`
	ID     string `json:"id,omitempty"`
	Why    string `json:"why,omitempty"`
}

func pairDigits(pc, host, a, b string) string {
	h := sha256.Sum256([]byte("bongo-link pairing 1\x00" + strings.Join([]string{pc, host, a, b}, "\x00")))
	return fmt.Sprintf("%06d", binary.BigEndian.Uint64(h[:8])%1000000)
}

var hex32 = regexp.MustCompile(`^[0-9a-f]{32}$`)

// pair: show(digits, name) is called when the number is known; match must deliver true when the user has compared it
func pair(ctx context.Context, addr, pub, name, osName string, show func(code, laptop string), match <-chan bool) (*Laptop, error) {
	d := net.Dialer{Timeout: 6 * time.Second}
	c, err := d.DialContext(ctx, "tcp4", net.JoinHostPort(addr, fmt.Sprint(doorPort)))
	if err != nil {
		return nil, errors.New("The laptop does not answer. It must be switched on and in the same network.")
	}
	defer c.Close()
	stop := context.AfterFunc(ctx, func() { c.Close() })
	defer stop()
	r := bufio.NewReaderSize(c, 8192)
	tell := func(m pairMsg) error { b, _ := json.Marshal(m); _, e := c.Write(append(b, '\n')); return e }
	hear := func(t time.Duration) (m pairMsg, err error) {
		_ = c.SetReadDeadline(time.Now().Add(t))
		ln, err := r.ReadString('\n')
		if err == nil {
			err = json.Unmarshal([]byte(ln), &m)
		}
		if err != nil {
			return m, errors.New("The laptop ended the connection. Try again.")
		}
		if m.T == "error" {
			return m, errors.New(m.Why)
		}
		return
	}
	f := strings.Fields(pub)
	key := f[0] + " " + f[1]
	n := make([]byte, 16)
	if _, err = rand.Read(n); err != nil {
		return nil, err
	}
	a := hex.EncodeToString(n)
	co := sha256.Sum256([]byte(a + key))
	if err = tell(pairMsg{T: "hello", V: 1, Name: name, OS: osName, Key: key, Commit: hex.EncodeToString(co[:])}); err != nil {
		return nil, err
	}
	h, err := hear(15 * time.Second)
	if err != nil {
		return nil, err
	}
	if h.T != "hello" || !goodKey(h.Host) || !hex32.MatchString(h.Nonce) {
		return nil, errors.New("This is not a Bongo OS laptop, or it needs an update.")
	}
	if err = tell(pairMsg{T: "open", Nonce: a}); err != nil {
		return nil, err
	}
	show(pairDigits(key, h.Host, a, h.Nonce), h.Name)
	type ans struct {
		m   pairMsg
		err error
	}
	got := make(chan ans, 1)
	go func() { m, e := hear(140 * time.Second); got <- ans{m, e} }()
	yes, allowed := false, false
	for !yes || !allowed { // both have to say yes: the laptop, that this computer may come in; this side, that it is the right laptop
		select {
		case <-ctx.Done():
			return nil, errors.New("Stopped.")
		case ok := <-match:
			if !ok {
				return nil, errors.New("The numbers were different, so nothing was connected. Try again; if it happens twice, somebody may be interfering with your network.")
			}
			yes = true
		case x := <-got:
			if x.err != nil {
				return nil, x.err
			}
			if x.m.T != "allowed" {
				return nil, errors.New("The laptop said no.")
			}
			allowed = true
			got = nil
		}
	}
	return &Laptop{ID: keyID(h.Host), Name: h.Name, Host: h.Host, Addr: addr}, nil
}
