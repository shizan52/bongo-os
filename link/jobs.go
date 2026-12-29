package main

// jobs.go - files and folders from the laptop into this computer's Downloads.  A break in the connection only pauses a file: it goes on where it stopped.

import (
	"archive/tar"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

type Job struct {
	ID    int    `json:"id"`
	Name  string `json:"name"`
	Done  int64  `json:"done"`
	Size  int64  `json:"size"`
	State string `json:"state"` // run, wait, done, fail, stop
	Why   string `json:"why,omitempty"`
	path  string
	stop  context.CancelFunc
}
type jobs struct {
	mu sync.Mutex
	a  *App
	n  int
	l  []*Job
}

func (j *jobs) list() []Job {
	j.mu.Lock()
	defer j.mu.Unlock()
	o := []Job{}
	for _, x := range j.l {
		o = append(o, *x)
	}
	return o
}
func (j *jobs) set(x *Job, f func()) {
	j.mu.Lock()
	f()
	c := *x
	j.mu.Unlock()
	j.a.emit("job", c)
}
func (j *jobs) find(id int) *Job {
	j.mu.Lock()
	defer j.mu.Unlock()
	for _, x := range j.l {
		if x.ID == id {
			return x
		}
	}
	return nil
}
func (j *jobs) stop(id int) {
	if x := j.find(id); x != nil {
		x.stop()
	}
}
func (j *jobs) show(id int, open bool) error {
	x := j.find(id)
	if x == nil || x.path == "" {
		return errors.New("It is not there any more.")
	}
	return showFile(x.path, open)
}

func safeName(s string) string {
	s = strings.Map(func(r rune) rune {
		if r < 32 || strings.ContainsRune(`<>:"/\|?*`, r) {
			return '_'
		}
		return r
	}, s)
	s = strings.TrimRight(s, ". ")
	if s == "" {
		return "file"
	}
	b := strings.ToUpper(strings.SplitN(s, ".", 2)[0]) // names that Windows keeps for itself
	switch b {
	case "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "LPT1", "LPT2", "LPT3":
		s = "_" + s
	}
	return s
}
func freeName(p string) string {
	if _, e := os.Lstat(p); e != nil {
		return p
	}
	ext := filepath.Ext(p)
	for i := 2; ; i++ {
		q := fmt.Sprintf("%s (%d)%s", strings.TrimSuffix(p, ext), i, ext)
		if _, e := os.Lstat(q); e != nil {
			return q
		}
	}
}

func (j *jobs) save(p string) (any, error) {
	var d struct {
		Dir  bool
		Size int64
	}
	t, end := context.WithTimeout(j.a.ctx, 10*time.Second)
	defer end()
	s, err := j.a.c.exec(t, "f=$(/usr/libexec/bongo/bongo-remote path "+quote(p)+`) && if [ -d "$f" ]; then echo d; else stat -Lc %s "$f"; fi`, nil)
	if err != nil {
		return nil, errors.New("It is not there any more.")
	}
	if s == "d" {
		d.Dir = true
	} else if _, err = fmt.Sscan(s, &d.Size); err != nil {
		return nil, errors.New("It cannot be read.")
	}
	ctx, stop := context.WithCancel(j.a.ctx)
	x := &Job{Name: path.Base(strings.TrimRight(p, "/")), Size: d.Size, State: "run", stop: stop}
	j.mu.Lock()
	j.n++
	x.ID = j.n
	j.l = append(j.l, x)
	if len(j.l) > 40 {
		j.l = j.l[1:]
	}
	j.mu.Unlock()
	go func() {
		defer stop()
		dir := downloads()
		_ = os.MkdirAll(dir, 0o755)
		to := freeName(filepath.Join(dir, safeName(x.Name)))
		var err error
		if d.Dir {
			err = j.folder(ctx, x, p, to)
		} else {
			err = j.file(ctx, x, p, to)
		}
		switch {
		case ctx.Err() != nil:
			j.set(x, func() { x.State = "stop" })
		case err != nil:
			j.set(x, func() { x.State, x.Why = "fail", err.Error() })
		default:
			j.set(x, func() { x.State, x.path = "done", to })
		}
	}()
	return x.ID, nil
}

type counter struct {
	j    *jobs
	x    *Job
	last time.Time
}

func (c *counter) Write(b []byte) (int, error) {
	c.j.mu.Lock()
	c.x.Done += int64(len(b))
	c.j.mu.Unlock()
	if time.Since(c.last) > 200*time.Millisecond {
		c.last = time.Now()
		c.j.set(c.x, func() {})
	}
	return len(b), nil
}

func (j *jobs) stream(ctx context.Context, cmd string, f func(io.Reader) error) error {
	cl := j.a.c.client()
	if cl == nil {
		return errOff
	}
	s, err := cl.NewSession()
	if err != nil {
		return errOff
	}
	defer s.Close()
	off := context.AfterFunc(ctx, func() { s.Close() })
	defer off()
	out, _ := s.StdoutPipe()
	if err = s.Start(cmd); err != nil {
		return err
	}
	if err = f(out); err != nil {
		return err
	}
	return s.Wait()
}

func (j *jobs) file(ctx context.Context, x *Job, p, to string) error {
	part := to + ".part"
	f, err := os.Create(part)
	if err != nil {
		return errors.New("This computer does not allow saving in Downloads.")
	}
	defer os.Remove(part)
	defer f.Close()
	c := &counter{j: j, x: x}
	quiet := time.Now()
	for x.Done < x.Size || x.Size == 0 {
		old := x.Done
		err = j.stream(ctx, fmt.Sprintf("/usr/libexec/bongo/bongo-remote get %s %d", quote(p), x.Done), func(r io.Reader) error {
			_, e := io.Copy(io.MultiWriter(f, c), r)
			return e
		})
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if x.Size == 0 && err == nil || x.Done >= x.Size && x.Size > 0 {
			break
		}
		if x.Done > old {
			quiet = time.Now()
		}
		if j.a.c.client() != nil && time.Since(quiet) > 20*time.Second || time.Since(quiet) > 10*time.Minute {
			return errors.New("The laptop stopped sending it.")
		}
		j.set(x, func() { x.State = "wait" })
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(600 * time.Millisecond):
		}
		if j.a.c.client() != nil {
			j.set(x, func() { x.State = "run" })
		}
	}
	if err = f.Close(); err != nil {
		return errors.New("There is not enough space on this computer.")
	}
	return os.Rename(part, to)
}

func (j *jobs) folder(ctx context.Context, x *Job, p, to string) error {
	c := &counter{j: j, x: x}
	return j.stream(ctx, "/usr/libexec/bongo/bongo-remote get "+quote(p), func(r io.Reader) error {
		t := tar.NewReader(io.TeeReader(r, c))
		for {
			h, err := t.Next()
			if err == io.EOF {
				return nil
			}
			if err != nil {
				return errors.New("The connection ended before the folder was complete.")
			}
			parts := strings.Split(path.Clean("/"+h.Name), "/")[1:]
			q := to
			for _, s := range parts[min(1, len(parts)):] { // (the first part is the folder itself)
				q = filepath.Join(q, safeName(s))
			}
			switch h.Typeflag {
			case tar.TypeDir:
				err = os.MkdirAll(q, 0o755)
			case tar.TypeReg:
				_ = os.MkdirAll(filepath.Dir(q), 0o755)
				var f *os.File
				if f, err = os.Create(q); err == nil {
					_, err = io.Copy(f, t)
					if e := f.Close(); err == nil {
						err = e
					}
					_ = os.Chtimes(q, h.ModTime, h.ModTime)
				}
			}
			if err != nil {
				return errors.New("\"" + h.Name + "\" could not be saved.")
			}
		}
	})
}
