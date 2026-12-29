package main

import (
	"os"
	"path/filepath"
	"testing"
)

// the laptop that an earlier Bongo Link knew is taken over: the right line of known_hosts, not the first one
func TestFromOld(t *testing.T) {
	d := t.TempDir()
	_ = os.WriteFile(filepath.Join(d, "config.ini"), []byte("host=10.0.0.7\r\nport=22\r\nside=Right\r\n"), 0o600)
	_ = os.WriteFile(filepath.Join(d, "known_hosts"), []byte("[127.0.0.1]:2222 ssh-ed25519 AAAAold\n10.0.0.70 ssh-ed25519 AAAAother\n10.0.0.7 ssh-ed25519 AAAAright\n"), 0o600)
	s := &Store{dir: d}
	s.fromOld()
	if len(s.L) != 1 || s.L[0].Host != "ssh-ed25519 AAAAright" || s.L[0].Addr != "10.0.0.7" || s.S.Current != keyID(s.L[0].Host) {
		t.Fatalf("%+v %+v", s.L, s.S)
	}
}

func TestSafeName(t *testing.T) {
	for in, out := range map[string]string{"a.txt": "a.txt", "..": "file", "a/b": "a_b", "con.txt": "_con.txt", "x. ": "x", "\u09ac\u09be\u0982\u09b2\u09be?.pdf": "\u09ac\u09be\u0982\u09b2\u09be_.pdf"} {
		if g := safeName(in); g != out {
			t.Errorf("%q -> %q, not %q", in, g, out)
		}
	}
}
