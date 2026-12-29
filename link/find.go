package main

// find.go - which Bongo laptops are in this network?  "BONGO?" by UDP to everybody, "BONGO! name version port id" comes back.

import (
	"context"
	"net"
	"sort"
	"strings"
	"time"
)

type Found struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	Addr string `json:"addr"`
	Ver  string `json:"ver"`
}

const doorPort = 24801

func ask(c net.PacketConn, extra []string) {
	to := map[string]bool{"255.255.255.255": true}
	if ifs, err := net.Interfaces(); err == nil {
		for _, i := range ifs {
			if i.Flags&net.FlagUp == 0 || i.Flags&net.FlagLoopback != 0 {
				continue
			}
			as, _ := i.Addrs()
			for _, a := range as {
				n, ok := a.(*net.IPNet)
				if !ok || n.IP.To4() == nil {
					continue
				}
				ip, m := n.IP.To4(), n.Mask
				if len(m) == 16 {
					m = m[12:]
				}
				b := make(net.IP, 4)
				for k := range b {
					b[k] = ip[k] | ^m[k]
				}
				to[b.String()] = true
			}
		}
	}
	for _, x := range extra {
		if x != "" {
			to[x] = true
		}
	}
	for a := range to {
		if ip := net.ParseIP(a); ip != nil {
			_, _ = c.WriteTo([]byte("BONGO?"), &net.UDPAddr{IP: ip, Port: doorPort})
		}
	}
}

// find asks up to `wait` long; with want != "" it returns as soon as this laptop has answered
func find(ctx context.Context, wait time.Duration, want string, extra ...string) []Found {
	c, err := net.ListenPacket("udp4", ":0")
	if err != nil {
		return []Found{}
	}
	defer c.Close()
	seen, out := map[string]bool{}, []Found{}
	end := time.Now().Add(wait)
	next := time.Now()
	b := make([]byte, 400)
	for time.Now().Before(end) && ctx.Err() == nil {
		if !time.Now().Before(next) {
			ask(c, extra)
			next = time.Now().Add(700 * time.Millisecond)
		}
		_ = c.SetReadDeadline(time.Now().Add(150 * time.Millisecond))
		n, from, err := c.ReadFrom(b)
		if err != nil {
			continue
		}
		f := strings.Fields(string(b[:n]))
		if len(f) < 3 || f[0] != "BONGO!" {
			continue
		}
		r := Found{Name: f[1], Ver: f[2], Addr: from.(*net.UDPAddr).IP.String()}
		if len(f) > 4 {
			r.ID = f[4]
		}
		if seen[r.Addr] {
			continue
		}
		seen[r.Addr] = true
		out = append(out, r)
		if want != "" && r.ID == want {
			return []Found{r}
		}
	}
	if want != "" {
		return nil
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Name+out[i].Addr < out[j].Name+out[j].Addr })
	return out
}
