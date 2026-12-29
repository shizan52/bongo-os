package main

// clip.go - one clipboard for both computers (plain text).  What a password manager marks as secret is never sent.

import (
	"context"
	"sync"
	"time"
)

type clipShare struct {
	a    *App
	mu   sync.Mutex
	last string // the text both have
}

func (s *clipShare) fromLaptop(t string) {
	if t == "" || !s.a.st.settings().Clip {
		return
	}
	s.mu.Lock()
	same := t == s.last
	s.last = t
	s.mu.Unlock()
	if !same {
		clipWrite(t)
		s.a.emit("clip", map[string]any{"from": "laptop", "n": len([]rune(t))})
	}
}

func (s *clipShare) run(ctx context.Context) {
	seq := clipSeq()
	for ctx.Err() == nil {
		time.Sleep(400 * time.Millisecond)
		if s.a.c.want.Load() == 0 || s.a.c.client() == nil || !s.a.st.settings().Clip {
			seq = clipSeq()
			continue
		}
		n := clipSeq()
		if n == seq {
			continue
		}
		seq = n
		t := clipRead()
		if t == "" || len(t) > 900_000 {
			continue
		}
		s.mu.Lock()
		same := t == s.last
		s.last = t
		s.mu.Unlock()
		if same {
			continue
		}
		q, end := context.WithTimeout(ctx, 5*time.Second)
		if _, err := s.a.c.call(q, map[string]any{"m": "setclip", "text": t}); err == nil {
			s.a.emit("clip", map[string]any{"from": "here", "n": len([]rune(t))})
		}
		end()
	}
}
