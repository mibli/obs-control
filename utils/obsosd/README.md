# obsosd
Tiny X11-only, event-driven status overlay. No OBS connection, GUI toolkit, Cairo or broker. Uses Xlib, X Shape 1.1 and Linux inotify. Core X11 bitmap font `fixed`.

## Build and run
Arch: `sudo pacman -S --needed base-devel libx11 libxext xorg-fonts-misc`
Debian/Ubuntu: `sudo apt install build-essential libx11-dev libxext-dev xfonts-base`

```
make
./obsosd
# in another terminal:
printf G011 > "$XDG_RUNTIME_DIR/obsosd.state"
printf B101 > "$XDG_RUNTIME_DIR/obsosd.state"
rm "$XDG_RUNTIME_DIR/obsosd.state"
```

`./obsosd [state-file [x [y [opacity]]]]` defaults to `$XDG_RUNTIME_DIR/obsosd.state`, x=-1 (right edge of entire X screen minus 12 px), y=12, opacity=.9. Set opacity to 1 for opaque. A compositor that honors `_NET_WM_WINDOW_OPACITY` on override-redirect windows is needed for translucency. No per-pixel alpha. Coordinates are absolute X screen coordinates; no per-monitor detection.

State is exactly four ASCII bytes (optional trailing newline): scene I/G/B/O, mic enabled, camera enabled, stream active (0 or 1 each). Missing file or `-` hides; other malformed contents preserve the last valid state. Close the file after writing; inotify observes close-write and rename. For atomic writes:
```
f="$XDG_RUNTIME_DIR/obsosd.state"
t=$(mktemp "$f.XXXXXX")
printf G011 > "$t" && mv -f -- "$t" "$f"
```
No memory mapping or persistent open writer protocol. State is not automatically invalidated if producer crashes; the producer should remove it on disconnect. Overlay starts hidden when file is missing.

## Optional user service
`make install`, then copy `obsosd.service` into `~/.config/systemd/user/` and run `systemctl --user daemon-reload`. From the X11 session: `systemctl --user import-environment DISPLAY XAUTHORITY` (omit XAUTHORITY if unset), then `systemctl --user start obsosd.service`. Start from i3 after importing the session environment rather than enabling before X starts.

## Limitations
Override-redirect and empty ShapeInput avoid WM management and pointer interception; no keyboard grabs or focus requests. Stacking is best-effort, not a guarantee above every fullscreen application. Display capture can include the overlay; test your capture method separately. Native X11 only, not Wayland. No OBS integration yet. Tested under Xvfb, not real i3/Picom or game capture.
