#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/time.h>
#include <unistd.h>

static int fail(const char *msg) { fprintf(stderr, "obsctl: %s\n", msg); return 1; }
static int syserr(const char *msg) { perror(msg); return 1; }

int main(int argc, char **argv) {
    char command[4096]; size_t len = 0;
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    if (argc < 2) return fail("usage: obsctl COMMAND [ARG ...]");
    if (!runtime || !*runtime) return fail("XDG_RUNTIME_DIR not set");
    int n = snprintf(addr.sun_path, sizeof addr.sun_path, "%s/obs-control/control.sock", runtime);
    if (n < 0 || (size_t)n >= sizeof addr.sun_path) return fail("socket path too long");
    for (int i = 1; i < argc; ++i) {
        size_t k = strlen(argv[i]);
        if (strpbrk(argv[i], "\r\n")) return fail("expected one command line");
        if (len + 1 + (i > 1) > sizeof command || k > sizeof command - len - 1 - (i > 1)) return fail("command too long");
        if (i > 1) command[len++] = ' ';
        memcpy(command + len, argv[i], k); len += k;
    }
    command[len++] = '\n';
    int fd = socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0);
    if (fd < 0) return syserr("obsctl socket");
    struct timeval timeout = {.tv_sec = 30};
    if (setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout) < 0 ||
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout) < 0 ||
        connect(fd, (struct sockaddr *)&addr, sizeof addr) < 0) {
        close(fd); return syserr("obsctl connect/options");
    }
    for (size_t off = 0; off < len;) {
        ssize_t sent = send(fd, command + off, len - off, MSG_NOSIGNAL);
        if (sent < 0 && errno == EINTR) continue;
        if (sent <= 0) { close(fd); return syserr("obsctl send"); }
        off += (size_t)sent;
    }
    FILE *reply = fdopen(fd, "r");
    if (!reply) { close(fd); return syserr("obsctl fdopen"); }
    char status[8];
    if (!fgets(status, sizeof status, reply) || (strcmp(status, "OK\n") && strcmp(status, "ERR\n"))) {
        fclose(reply); return fail("invalid or missing response");
    }
    int ok = !strcmp(status, "OK\n");
    char *line = NULL; size_t cap = 0; ssize_t got;
    /* Suppress the ordinary successful OK body, preserve discovery output. */
    got = getline(&line, &cap, reply);
    if (got >= 0) {
        if (!ok || (strcmp(line, "OK\n") && strcmp(line, "\n"))) fputs(line, ok ? stdout : stderr);
        while ((got = getline(&line, &cap, reply)) >= 0) fputs(line, ok ? stdout : stderr);
    }
    int err = ferror(reply);
    free(line); fclose(reply);
    if (err) return fail("response read failed or timed out; command may have executed");
    return ok ? 0 : 1;
}
