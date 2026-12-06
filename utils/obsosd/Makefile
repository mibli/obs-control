CC ?= cc
CFLAGS ?= -O2 -Wall -Wextra -Wpedantic
LDLIBS ?= -lX11 -lXext
PREFIX ?= $(HOME)/.local
obsosd: obsosd.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $< $(LDFLAGS) $(LDLIBS) -o $@
install: obsosd
	install -Dm755 obsosd $(DESTDIR)$(PREFIX)/bin/obsosd
clean:
	rm -f obsosd
.PHONY: install clean
