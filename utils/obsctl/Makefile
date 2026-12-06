CC ?= cc
CFLAGS ?= -O2 -Wall -Wextra -Wpedantic
PREFIX ?= $(HOME)/.local
.PHONY: all install clean test
all: obsctl
obsctl: obsctl.c
	$(CC) $(CPPFLAGS) $(CFLAGS) $(LDFLAGS) -o $@ $< $(LDLIBS)
install: obsctl
	install -Dm755 obsctl $(DESTDIR)$(PREFIX)/bin/obsctl
clean:
	rm -f obsctl
test: obsctl
	python3 -m unittest -v
