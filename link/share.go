package main

// share.go - "this computer on the laptop": the laptop's Files > Network shows this computer's folders and may read files (never write).
// A small server on 127.0.0.1 with a new secret at every start; the laptop reaches it only through our own encrypted connection.
// GET /info | /list?p=&h= | /file?p= | /walk?p=&h=      header X-Bongo-Token      (paths: C:/Users/me; on Linux and Mac the whole tree is the drive F:)

import (
	"bufio"
	"context"
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/user"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"time"

	"golang.org/x/crypto/ssh"
)

type FileShare struct {
	token string
	h     http.Handler
}

func newShare() *FileShare {
	b := make([]byte, 16)
	_, _ = rand.Read(b)
	f := &FileShare{token: hex.EncodeToString(b)}
	m := http.NewServeMux()
	m.HandleFunc("GET /info", f.info)
	m.HandleFunc("GET /list", f.list)
	m.HandleFunc("GET /file", f.file)
	m.HandleFunc("GET /walk", f.walk)
	f.h = http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if subtle.ConstantTimeCompare([]byte(r.Header.Get("X-Bongo-Token")), []byte(f.token)) != 1 || r.Header.Get("Origin") != "" {
			http.Error(w, "not allowed", 403)
			return
		}
		w.Header().Set("Cache-Control", "no-store")
		m.ServeHTTP(w, r)
	})
	return f
}

// offer: the laptop's own 127.0.0.1:2481x leads here while the connection lives
func (f *FileShare) offer(ctx context.Context, c *ssh.Client, st *Store) {
	if !st.settings().ShareFile {
		return
	}
	var l net.Listener
	var err error
	port := 0
	for p := 24811; p < 24819; p++ {
		if l, err = c.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", p)); err == nil {
			port = p
			break
		}
	}
	if port == 0 {
		return
	}
	defer l.Close()
	s := &http.Server{Handler: f.h, ReadHeaderTimeout: 10 * time.Second}
	go func() { _ = s.Serve(l) }()
	defer s.Close()
	ses, err := c.NewSession()
	if err != nil {
		return
	}
	defer ses.Close()
	in, _ := ses.StdinPipe()
	defer in.Close()
	who := "user"
	if u, e := user.Current(); e == nil {
		who = u.Username[strings.LastIndexByte(u.Username, '\\')+1:]
	}
	if ses.Start(fmt.Sprintf("/usr/libexec/bongo/bongo-mother hello %d %s %s %s %s", port, f.token, quote(pcName()), quote(who), Version)) != nil {
		return
	}
	gone := make(chan struct{})
	go func() { _ = ses.Wait(); close(gone) }()
	for {
		select {
		case <-ctx.Done():
			return
		case <-gone:
			return
		case <-time.After(time.Second):
			if !st.settings().ShareFile {
				return
			}
		}
	}
}

func clean(s string) string { return strings.NewReplacer("\t", " ", "\r", " ", "\n", " ").Replace(s) }

var winDrive = regexp.MustCompile(`^[A-Za-z]:(/|$)`)

// here: a path as the laptop writes it -> one of this computer ("" = not allowed: no \\server\share, nothing relative)
func here(p string) string {
	p = strings.ReplaceAll(p, "\\", "/")
	if !winDrive.MatchString(p) || strings.ContainsRune(p, 0) {
		return ""
	}
	if runtime.GOOS == "windows" {
		if len(p) == 2 {
			p += "/"
		}
		return filepath.Clean(filepath.FromSlash(p))
	}
	if p[0] != 'F' && p[0] != 'f' {
		return ""
	}
	return filepath.Clean("/" + p[2:])
}
func there(p string) string {
	if runtime.GOOS == "windows" {
		return filepath.ToSlash(p)
	}
	return "F:" + p
}

func (f *FileShare) info(w http.ResponseWriter, r *http.Request) {
	home, _ := os.UserHomeDir()
	who := filepath.Base(home)
	b := &strings.Builder{}
	fmt.Fprintf(b, "name=%s\nuser=%s\nos=%s\nlink=%s\n", clean(pcName()), clean(who), clean(osName()), Version)
	for _, x := range userFolders() {
		if s, e := os.Stat(x[1]); e == nil && s.IsDir() && filepath.Clean(x[1]) != filepath.Clean(home) {
			fmt.Fprintf(b, "F\t%s\t%s\n", x[0], there(x[1]))
		}
	}
	fmt.Fprintf(b, "F\t%s\t%s\n", clean(who), there(home))
	for _, d := range drives() {
		fmt.Fprintf(b, "D\t%s\t%s\t%s\t%d\t%d\n", d.letter, clean(d.label), d.kind, d.size, d.free)
	}
	_, _ = io.WriteString(w, b.String())
}

func (f *FileShare) list(w http.ResponseWriter, r *http.Request) {
	p, all := here(r.FormValue("p")), r.FormValue("h") == "1"
	if p == "" {
		http.Error(w, "Not a path on this computer.", 400)
		return
	}
	es, err := os.ReadDir(p)
	if err != nil {
		if os.IsPermission(err) {
			http.Error(w, "This folder may not be opened.", 403)
		} else {
			http.Error(w, "This folder is not there any more.", 404)
		}
		return
	}
	o := bufio.NewWriter(w)
	defer o.Flush()
	fmt.Fprint(o, "ok\n")
	for _, e := range es {
		s, err := os.Stat(filepath.Join(p, e.Name()))
		if err != nil {
			continue
		}
		hid := hiddenFile(p, e)
		if hid && !all {
			continue
		}
		k, z, fl := "F", s.Size(), ""
		if s.IsDir() {
			k, z = "D", 0
		} else if !s.Mode().IsRegular() {
			continue
		}
		if hid {
			fl = "h"
		}
		if e.Type()&os.ModeSymlink != 0 {
			fl += "l"
		}
		fmt.Fprintf(o, "%s\t%d\t%d\t%s\t%s\n", k, s.ModTime().Unix(), z, fl, clean(e.Name()))
	}
}

func (f *FileShare) file(w http.ResponseWriter, r *http.Request) {
	p := here(r.FormValue("p"))
	if p == "" {
		http.Error(w, "Not a path on this computer.", 400)
		return
	}
	h, err := os.Open(p)
	if err != nil {
		if os.IsNotExist(err) {
			http.Error(w, "This file is not there any more.", 404)
		} else {
			http.Error(w, "This file may not be read, or it is in use.", 403)
		}
		return
	}
	defer h.Close()
	s, err := h.Stat()
	if err != nil || s.IsDir() {
		http.Error(w, "That is a folder.", 400)
		return
	}
	w.Header().Set("Content-Type", "application/octet-stream")
	w.Header().Set("Content-Length", fmt.Sprint(s.Size()))
	_, _ = io.Copy(w, h)
}

func (f *FileShare) walk(w http.ResponseWriter, r *http.Request) {
	p, all := here(r.FormValue("p")), r.FormValue("h") == "1"
	if s, err := os.Stat(p); p == "" || err != nil || !s.IsDir() {
		http.Error(w, "This folder is not there any more.", 404)
		return
	}
	o := bufio.NewWriterSize(w, 1<<16)
	defer o.Flush()
	_ = filepath.WalkDir(p, func(q string, e os.DirEntry, err error) error {
		if q == p {
			return nil
		}
		rel, _ := filepath.Rel(p, q)
		rel = clean(filepath.ToSlash(rel))
		if err != nil {
			fmt.Fprintf(o, "E\t%s\n", rel)
			return nil
		}
		if hiddenFile(filepath.Dir(q), e) && !all {
			if e.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		if e.IsDir() {
			fmt.Fprintf(o, "D\t%s\n", rel)
		} else if i, err := e.Info(); err == nil && i.Mode().IsRegular() {
			fmt.Fprintf(o, "F\t%d\t%d\t%s\n", i.Size(), i.ModTime().Unix(), rel)
		}
		return r.Context().Err()
	})
	fmt.Fprint(o, "end\n")
}

type drive struct {
	letter, label, kind string
	size, free          uint64
}
