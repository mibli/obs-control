#define _POSIX_C_SOURCE 200809L
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/shapeconst.h>
#if __has_include(<X11/extensions/shape.h>)
#include <X11/extensions/shape.h>
#else
/* Allows building in minimal environments with the runtime library only. */
extern Bool XShapeQueryExtension(Display *, int *, int *);
extern Status XShapeQueryVersion(Display *, int *, int *);
extern void XShapeCombineRectangles(Display *, Window, int, int, int,
                                    XRectangle *, int, int, int);
#endif
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/inotify.h>
#include <unistd.h>

static Display *d;
static Window root, win;
static GC gc;
static Pixmap pix;
static XFontStruct *font;
static Colormap cmap;
static unsigned long bg, tile, green, pale, gray, red, white;
static char state[4];
static int visible, valid;
static volatile sig_atomic_t running = 1;

/* Layout configuration — all values in pixels. */
#define PAD_X           4
#define PAD_Y           4

/* Scene boxes */
#define BOX_W          35
#define BOX_H          12
#define BOX_GAP         2

/* Space between scene and diode rows */
#define ROW_GAP         2

/* Diode indicators */
#define DIODE_SIZE      5
#define DIODE_TEXT_GAP  3
#define DIODE_CELL_W   40
#define DIODE_GAP      10
#define DIODE_ROW_H    12

#define FONT_FAMILY "fixed"
#define FONT_SIZE   10

/* Calculated dimensions */
#define MAX(a, b) ((a) > (b) ? (a) : (b))

#define SCENES_W (4 * BOX_W + 3 * BOX_GAP)
#define DIODES_W (3 * DIODE_CELL_W + 2 * DIODE_GAP)

#define W (2 * PAD_X + MAX(SCENES_W, DIODES_W))
#define H (2 * PAD_Y + BOX_H + ROW_GAP + DIODE_ROW_H)

static void stop(int s) {
  (void)s;
  running = 0;
}

static unsigned long color(const char *s) {
  XColor c, e;
  return XAllocNamedColor(d, cmap, s, &c, &e) ? c.pixel
                                              : BlackPixel(d, DefaultScreen(d));
}

static void rect(int x, int y, int w, int h, unsigned long c) {
  XSetForeground(d, gc, c);
  XFillRectangle(d, pix, gc, x, y, w, h);
}

static void label(int x, int y, const char *s, unsigned long c) {
  XSetForeground(d, gc, c);
  XDrawString(d, pix, gc, x, y, s, (int)strlen(s));
}

static void dot(int x, int y, unsigned long c)
{
    XSetForeground(d, gc, c);
    XFillArc(d, pix, gc, x, y,
             DIODE_SIZE, DIODE_SIZE, 0, 360 * 64);
}

static void draw(void)
{
    const char *names[] = {"INTRO", "GAME", "BRB", "END"};
    const char scenes[] = "IGBO";
    const char *diodes[] = {"MIC", "CAM", "LIVE"};

    const int font_h = font->ascent + font->descent;

    /* Background */
    rect(0, 0, W, H, bg);

    /* Scene row */
    const int scene_x = (W - SCENES_W) / 2;
    const int scene_y = PAD_Y;

    for (int i = 0; i < 4; i++) {
        const int x = scene_x + i * (BOX_W + BOX_GAP);
        const int active = state[0] == scenes[i];

        const int tw = XTextWidth(
            font, names[i], (int)strlen(names[i])
        );

        const int tx = x + (BOX_W - tw) / 2;
        const int ty = scene_y
                     + (BOX_H - font_h) / 2
                     + font->ascent;

        rect(x, scene_y, BOX_W, BOX_H,
             active ? green : tile);

        label(tx, ty, names[i],
              active ? pale : gray);
    }

    /* Diode row */
    const int row_x = (W - DIODES_W) / 2;
    const int row_y = PAD_Y + BOX_H + ROW_GAP;

    const unsigned long dot_colors[] = {
        state[1] == '1' ? green : red,
        state[2] == '1' ? green : gray,
        state[3] == '1' ? red   : gray
    };

    const unsigned long text_colors[] = {
        state[1] == '1' ? white : red,
        state[2] == '1' ? white : gray,
        state[3] == '1' ? red   : gray
    };

    for (int i = 0; i < 3; i++) {
        const int cell_x =
            row_x + i * (DIODE_CELL_W + DIODE_GAP);

        const int tw = XTextWidth(
            font, diodes[i], (int)strlen(diodes[i])
        );

        const int content_w =
            DIODE_SIZE + DIODE_TEXT_GAP + tw;

        const int dx =
            cell_x + (DIODE_CELL_W - content_w) / 2;

        const int dy =
            row_y + (DIODE_ROW_H - DIODE_SIZE) / 2;

        const int tx =
            dx + DIODE_SIZE + DIODE_TEXT_GAP;

        const int ty =
            row_y + (DIODE_ROW_H - font_h) / 2
            + font->ascent;

        dot(dx, dy, dot_colors[i]);
        label(tx, ty, diodes[i], text_colors[i]);
    }

    /* Present the backing pixmap */
    XCopyArea(d, pix, win, gc, 0, 0, W, H, 0, 0);
    XFlush(d);
}

static int read_state(const char *path) {
  char b[16];
  int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
  ssize_t n = -1;
  if (fd >= 0) {
    n = read(fd, b, sizeof b);
    close(fd);
  }
  if (n < 4 || !memchr("IGBO", b[0], 4) || (b[1] != '0' && b[1] != '1') ||
      (b[2] != '0' && b[2] != '1') || (b[3] != '0' && b[3] != '1') ||
      (n != 4 && !(n == 5 && b[4] == '\n'))) {
    /* An empty/truncated file during an in-place write is not a new state.
       A missing file or explicit '-' hides the overlay. */
    if (fd < 0 || (n > 0 && b[0] == '-')) {
      valid = 0;
      if (visible) {
        XUnmapWindow(d, win);
        XFlush(d);
        visible = 0;
      }
    }
    return 0;
  }
  int changed = !valid || memcmp(state, b, 4);
  memcpy(state, b, 4);
  valid = 1;
  if (!visible) {
    XMapRaised(d, win);
    visible = 1;
    changed = 1;
  }
  if (changed)
    draw();
  return changed;
}

static void position(int x, int y) {
  XMoveWindow(d, win, x, y);
}

int main(int argc, char **argv) {
  char path[PATH_MAX];
  const char *runtime = getenv("XDG_RUNTIME_DIR");
  int x = -1, y = 12;
  double opacity = .90;
  if (!runtime && argc < 2) {
    fprintf(stderr, "XDG_RUNTIME_DIR missing: specify state file\n");
    return 1;
  }
  if (argc > 5 || (argc > 1 && !strcmp(argv[1], "--help"))) {
    fprintf(stderr, "Usage: %s [state-file [x [y [opacity]]]]\n", argv[0]);
    return argc > 5 ? 1 : 0;
  }
  int len = argc > 1 ? snprintf(path, sizeof path, "%s", argv[1])
                     : snprintf(path, sizeof path, "%s/obsosd.state", runtime);
  if (len < 0 || len >= (int)sizeof path)
    return 1;
  if (argc > 2)
    x = atoi(argv[2]);
  if (argc > 3)
    y = atoi(argv[3]);
  if (argc > 4)
    opacity = strtod(argv[4], NULL);
  if (!(opacity >= 0.0 && opacity <= 1.0)) {
    fprintf(stderr, "opacity must be 0..1\n");
    return 1;
  }
  char dir[PATH_MAX];
  strcpy(dir, path);
  char *slash = strrchr(dir, '/');
  const char *name = strrchr(path, '/');
  name = name ? name + 1 : path;
  if (!slash)
    strcpy(dir, ".");
  else if (slash == dir)
    slash[1] = 0;
  else
    *slash = 0;
  int notify = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
  if (notify < 0 || inotify_add_watch(notify, dir,
                                      IN_CLOSE_WRITE | IN_MOVED_TO | IN_DELETE |
                                          IN_MOVED_FROM | IN_DELETE_SELF |
                                          IN_MOVE_SELF) < 0) {
    perror("inotify");
    return 1;
  }
  d = XOpenDisplay(NULL);
  if (!d) {
    fprintf(stderr, "Cannot open X display\n");
    return 1;
  }
  int screen = DefaultScreen(d);
  root = RootWindow(d, screen);
  cmap = DefaultColormap(d, screen);
  int a, b, major, minor;
  if (!XShapeQueryExtension(d, &a, &b) ||
      !XShapeQueryVersion(d, &major, &minor) || major < 1 ||
      (major == 1 && minor < 1)) {
    fprintf(stderr, "X Shape 1.1 required for input passthrough\n");
    return 1;
  }

  bg = color("#111318");
  tile = color("#202329");
  green = color("#245c3e");
  pale = color("#a5efba");
  gray = color("#858b94");
  red = color("#ee6666");
  white = color("#e2e5e9");
  char font_name[256];

  // Load font specifying size
  snprintf(font_name, sizeof(font_name),
           "-*-%s-medium-r-normal-*-%d-*-*-*-*-*-*-*",
           FONT_FAMILY, FONT_SIZE);

  font = XLoadQueryFont(d, font_name);

  if (!font) {
      fprintf(stderr, "Cannot load font: %s\n", font_name);
      font = XLoadQueryFont(d, "fixed");
  }

  if (!font) {
      fprintf(stderr, "Failed to load font\n");
      exit(EXIT_FAILURE);
  }

  XSetWindowAttributes at = {.override_redirect = True,
                             .background_pixel = bg,
                             .event_mask = ExposureMask};
  win = XCreateWindow(d, root, 0, 0, W, H, 0, CopyFromParent, InputOutput,
                      CopyFromParent,
                      CWOverrideRedirect | CWBackPixel | CWEventMask, &at);
  XStoreName(d, win, "obsosd");
  XWMHints hints = {.flags = InputHint, .input = False};
  XSetWMHints(d, win, &hints);
  XShapeCombineRectangles(d, win, ShapeInput, 0, 0, NULL, 0, ShapeSet,
                          Unsorted);
  Atom op = XInternAtom(d, "_NET_WM_WINDOW_OPACITY", False);
  unsigned long value = (unsigned long)(opacity * 4294967295.0);
  XChangeProperty(d, win, op, XA_CARDINAL, 32, PropModeReplace,
                  (unsigned char *)&value, 1);
  XSelectInput(d, root, StructureNotifyMask | SubstructureNotifyMask);
  position(x < 0 ? DisplayWidth(d, screen) - W - 12 : x, y);
  pix = XCreatePixmap(d, win, W, H, DefaultDepth(d, screen));
  gc = XCreateGC(d, pix, 0, NULL);

  XSetFont(d, gc, font->fid);
  XSync(d, False);

  // Handle signals
  signal(SIGINT, stop);
  signal(SIGTERM, stop);

  // Read initial state
  read_state(path);

  // Use poll to update output only on change
  struct pollfd fds[] = {{ConnectionNumber(d), POLLIN, 0}, {notify, POLLIN, 0}};
  while (running) {
    while (XPending(d)) {
      XEvent e;
      XNextEvent(d, &e);
      if (e.type == Expose && e.xexpose.window == win && visible &&
          e.xexpose.count == 0)
        draw();
      if (e.type == ConfigureNotify && e.xconfigure.window == root) {
        position(x < 0 ? e.xconfigure.width - W - 12 : x, y);
        XFlush(d);
      }
      /* Re-raise after another root child maps or changes stacking.
         Ignore our own events to avoid an event feedback loop. */
      if (visible &&
          ((e.type == MapNotify && e.xmap.window != win &&
            e.xmap.event == root) ||
           (e.type == ConfigureNotify && e.xconfigure.window != win &&
            e.xconfigure.event == root))) {
        XRaiseWindow(d, win);
        XFlush(d);
      }
    }
    int rc = poll(fds, 2, -1);
    if (rc < 0) {
      if (errno == EINTR)
        continue;
      perror("poll");
      break;
    }
    if (fds[0].revents & (POLLERR | POLLHUP | POLLNVAL))
      break;
    if (fds[1].revents & POLLIN) {
      char buf[8192]
          __attribute__((aligned(__alignof__(struct inotify_event))));
      ssize_t n;
      int refresh = 0;
      while ((n = read(notify, buf, sizeof buf)) > 0) {
        for (char *p = buf; p < buf + n;) {
          struct inotify_event *e = (void *)p;
          if (e->mask & (IN_IGNORED | IN_DELETE_SELF | IN_MOVE_SELF)) {
            running = 0;
            break;
          }
          if ((e->mask & IN_Q_OVERFLOW) || (e->len && !strcmp(e->name, name)))
            refresh = 1;
          p += sizeof *e + e->len;
        }
        if (!running)
          break;
      }
      if (refresh)
        read_state(path);
    }
  }

  // Cleanup
  XFreeGC(d, gc);
  XFreePixmap(d, pix);
  XFreeFont(d, font);
  XDestroyWindow(d, win);
  XCloseDisplay(d);
  close(notify);
  return 0;
}
