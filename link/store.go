package main

// store.go - what Bongo Link remembers: its key, the laptops, the settings.  One folder, readable only by this user.

import (
	"crypto/ed25519"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"

	"golang.org/x/crypto/ssh"
)

const Version = "1.0.5"

type Laptop struct {
	ID   string `json:"id"`   // made from its key, the same after every start
	Name string `json:"name"` // what the user sees
	Host string `json:"host"` // its public key: "ssh-ed25519 AAAA..."
	Addr string `json:"addr"` // where it was the last time
	Ver  string `json:"ver"`
}

type Settings struct {
	Current   string `json:"current"`    // the laptop in use
	ShareFile bool   `json:"shareFiles"` // the laptop may open this computer's files (read only)
	Clip      bool   `json:"clip"`       // one clipboard for both
	Edge      string `json:"edge"`       // where the laptop stands: right, left, top, bottom
	EdgeOn    bool   `json:"edgeOn"`     // one mouse and keyboard for both
	Fps       int    `json:"fps"`
	Height    int    `json:"height"` // 0 = as it is
	Quality   int    `json:"quality"`
	Tray      bool   `json:"tray"` // stays beside the clock when the window is closed
}

type Store struct {
	mu   sync.Mutex
	dir  string
	L    []Laptop `json:"laptops"`
	S    Settings `json:"settings"`
	sign ssh.Signer
	pub  string
}

func dataDir() string {
	if d := os.Getenv("BONGO_LINK_HOME"); d != "" { // tests
		return d
	}
	h, _ := os.UserHomeDir()
	switch runtime.GOOS {
	case "windows":
		if d := os.Getenv("LOCALAPPDATA"); d != "" {
			return filepath.Join(d, "Bongo")
		}
		return filepath.Join(h, "AppData", "Local", "Bongo")
	case "darwin":
		return filepath.Join(h, "Library", "Application Support", "Bongo Link")
	}
	if d := os.Getenv("XDG_CONFIG_HOME"); d != "" {
		return filepath.Join(d, "bongo-link")
	}
	return filepath.Join(h, ".config", "bongo-link")
}

func openStore() (*Store, error) {
	s := &Store{dir: dataDir(), S: Settings{ShareFile: true, Clip: true, Edge: "right", Fps: 30, Quality: 24, Tray: true}}
	if err := os.MkdirAll(filepath.Join(s.dir, "keys"), 0o700); err != nil {
		return nil, err
	}
	if b, err := os.ReadFile(filepath.Join(s.dir, "link.json")); err == nil {
		_ = json.Unmarshal(b, s)
	}
	if err := s.key(); err != nil {
		return nil, err
	}
	if len(s.L) == 0 {
		s.fromOld()
	}
	return s, nil
}

// the key with which the laptop knows this computer; made at the first start (an older Bongo Link's key is taken over)
func (s *Store) key() error {
	p := filepath.Join(s.dir, "keys", "bongo_ed25519")
	b, err := os.ReadFile(p)
	if err != nil {
		_, priv, e := ed25519.GenerateKey(rand.Reader)
		if e != nil {
			return e
		}
		blk, e := ssh.MarshalPrivateKey(priv, "bongo-link")
		if e != nil {
			return e
		}
		b = pem.EncodeToMemory(blk)
		if e = os.WriteFile(p, b, 0o600); e != nil {
			return e
		}
	}
	k, err := ssh.ParsePrivateKey(b)
	if err != nil {
		return err
	}
	s.sign = k
	s.pub = strings.TrimSpace(string(ssh.MarshalAuthorizedKey(k.PublicKey())))
	return nil
}

// an earlier Bongo Link (config.ini + known_hosts) already knows a laptop
func (s *Store) fromOld() {
	c, err := os.ReadFile(filepath.Join(s.dir, "config.ini"))
	if err != nil {
		return
	}
	host := ""
	for _, l := range strings.Split(string(c), "\n") {
		if k, v, ok := strings.Cut(strings.TrimSpace(l), "="); ok && k == "host" {
			host = strings.TrimSpace(v)
		}
	}
	kh, err := os.ReadFile(filepath.Join(s.dir, "known_hosts"))
	if err != nil || host == "" {
		return
	}
	for _, l := range strings.Split(string(kh), "\n") {
		if f := strings.Fields(l); len(f) >= 3 && f[1] == "ssh-ed25519" && (f[0] == host || strings.HasPrefix(f[0], "["+host+"]:")) { // (the file may know others, too)
			hk := f[1] + " " + f[2]
			s.L = append(s.L, Laptop{ID: keyID(hk), Name: "bongo", Host: hk, Addr: host})
			s.S.Current = s.L[0].ID
			s.save()
			return
		}
	}
}

func (s *Store) save() {
	b, _ := json.MarshalIndent(struct {
		L []Laptop `json:"laptops"`
		S Settings `json:"settings"`
	}{s.L, s.S}, "", " ")
	p := filepath.Join(s.dir, "link.json")
	if os.WriteFile(p+".new", b, 0o600) == nil {
		_ = os.Rename(p+".new", p)
	}
}

func (s *Store) edit(f func()) { s.mu.Lock(); f(); s.save(); s.mu.Unlock() }
func (s *Store) settings() Settings {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.S
}
func (s *Store) laptops() []Laptop {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]Laptop{}, s.L...)
}
func (s *Store) laptop(id string) *Laptop {
	for _, l := range s.laptops() {
		if l.ID == id {
			return &l
		}
	}
	return nil
}
func (s *Store) put(n Laptop) {
	s.edit(func() {
		for i := range s.L {
			if s.L[i].ID == n.ID {
				s.L[i] = n
				return
			}
		}
		s.L = append(s.L, n)
	})
}
func (s *Store) drop(id string) {
	s.edit(func() {
		for i := range s.L {
			if s.L[i].ID == id {
				s.L = append(s.L[:i], s.L[i+1:]...)
				break
			}
		}
		if s.S.Current == id {
			s.S.Current = ""
			if len(s.L) > 0 {
				s.S.Current = s.L[0].ID
			}
		}
	})
}

// keyID: FNV-1a over the base64 text of the laptop's public key, as bongo-beacon answers
func keyID(host string) string {
	f := strings.Fields(host)
	if len(f) < 2 {
		return ""
	}
	h := uint64(1469598103934665603)
	for _, c := range []byte(f[1]) {
		h = (h ^ uint64(c)) * 1099511628211
	}
	const x = "0123456789abcdef"
	o := make([]byte, 16)
	for i := 15; i >= 0; i-- {
		o[i] = x[h&15]
		h >>= 4
	}
	return string(o)
}

func goodKey(s string) bool {
	f := strings.Fields(s)
	if len(f) != 2 || f[0] != "ssh-ed25519" {
		return false
	}
	b, err := base64.StdEncoding.DecodeString(f[1])
	if err != nil {
		return false
	}
	_, err = ssh.ParsePublicKey(b)
	return err == nil
}

func pcName() string {
	n, _ := os.Hostname()
	n = strings.TrimSuffix(n, ".local")
	if n == "" {
		n = "Computer"
	}
	return n
}
