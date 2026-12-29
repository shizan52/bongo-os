# The C programs of this folder, each a small file without dependencies.  Needs Zig 0.15 or newer (pip install ziglang), builds on Linux, Windows and macOS.
#   make            everything into out/        make test        the tests that need no Bongo OS        make link        Bongo Link for this computer
ZIG    ?= zig
CC      = $(ZIG) cc -Os -s -Wall
STATIC  = -target x86_64-linux-musl -static
SHARED  = -target x86_64-linux-gnu.2.38 -shared -fPIC

PROGRAMS = out/bongo-init out/bongo-vt out/bongo-portal out/bongo-beacon out/bongo-cast out/freedom-bus out/freedom-pipe out/freedom-tornet out/freedom-warm
LIBS     = out/gui-socket.so out/ai-map.so

all: $(PROGRAMS) $(LIBS)

out/bongo-init: init/bongo-init.c init/dns.inc | out
	$(CC) $(STATIC) -Wextra -Wno-unused-parameter -Wno-sign-compare -Wno-missing-field-initializers -fno-sanitize=undefined -ffunction-sections -fdata-sections -Wl,--gc-sections $< -o $@
out/%: connect/%.c | out
	$(CC) $(STATIC) $< -o $@
out/%: browser/%.c | out
	$(CC) $(STATIC) $< -o $@
out/%.so: connect/%.c | out
	$(CC) $(SHARED) $< -o $@
out/%.so: assistant/%.c | out
	$(CC) $(SHARED) $< -o $@
out:
	mkdir -p out

test:
	python3 assistant/tests/do_test.py
	cd link && go vet . && go test .

link:
	cd link && CGO_ENABLED=0 go build -trimpath -ldflags "-s -w" -o ../out/ .

clean:
	rm -rf out
.PHONY: all test link clean
