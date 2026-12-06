# obs-control
Python 3.11+ and websockets. Native OBS WebSocket v5, no MQTT; built-in local Unix socket. Uses your existing obs-osd executable unchanged. Linux only for interactive stdin and X11 OSD.

## Run locally
Enable OBS Tools > WebSocket Server Settings, port 4455. Keep authentication enabled.

    python -m venv .venv
    .venv/bin/pip install -r requirements.txt
    read -rsp 'OBS WebSocket password: ' OBS_PASSWORD; export OBS_PASSWORD; echo
    .venv/bin/python controller.py --config config.toml --interactive --no-osd

Use `scenes`, `inputs`, `items Game` to discover exact names and edit config.toml. Restart without --no-osd to enable the overlay. Set binary and args to match your local OSD. Commands: help, state, i/g/b/o, scene NAME, mic on/off/toggle, cam on/off/toggle, stream start CONFIRM, stream stop CONFIRM, quit. The last two really control your broadcast. Do not test them against a live stream unless intended. EOF also exits. No actions are issued automatically on connect/reconnect. Optional per-scene microphone mode can issue mute changes on later scene switches.

Camera discovery follows the current program scene, including nested scenes and groups. No camera.scene setting is needed. The OSD indicates enabled camera references whose ancestors are enabled; absent sources display 0. This is not a guarantee of actual on-air pixels. With camera.persistent=true, explicit cam on/off/toggle commands update existing camera references in all four configured scenes plus the current scene; shared references are deduplicated. No items are created and no parent is enabled. Manual OBS visibility edits remain local, and nothing is automatically synchronized on connection or scene changes. Enabling all existing references may enable a camera previously deliberately disabled in another scene; disable persistent mode if that is undesirable. Toggle requires a reference in the current scene. Microphone state combines input mute with scene membership/enabled ancestry or global audio input membership. microphone.persistent=true leaves OBS global mute semantics untouched; false remembers and restores mute preferences for visited scenes during the connection (may automatically unmute on return to a scene). Unmapped scenes or RPC failures hide the OSD rather than publishing a false state. Terminal state remains available. State is refreshed on relevant events and every 3 seconds as a fallback; separate requests are not a transactional snapshot. OSD is started only after valid state, restarted on subsequent refresh if it exits, terminated on disconnect. The runtime file is atomically replaced and removed on disconnect. Run only one instance per session; stop the service before interactive testing.

## Install user service

    mkdir -p ~/.local/share/obs-control ~/.config/obs-control ~/.config/systemd/user
    cp -r controller.py obs_control requirements.txt ~/.local/share/obs-control/
    make install
    cp config.toml ~/.config/obs-control/
    cp obs-control.service ~/.config/systemd/user/
    python -m venv ~/.local/share/obs-control/.venv
    ~/.local/share/obs-control/.venv/bin/pip install -r requirements.txt
    install -m 600 /dev/null ~/.config/obs-control/credentials.env

Edit credentials.env to contain OBS_PASSWORD='your password' (systemd EnvironmentFile syntax). Do not commit it. Edit config.toml. Then:

    systemctl --user daemon-reload
    systemctl --user import-environment DISPLAY
    # If XAUTHORITY is set, also import XAUTHORITY.
    systemctl --user start obs-control.service
    journalctl --user -u obs-control.service -f

For i3 autostart, use a single ordered command in i3 config:

    exec --no-startup-id sh -c 'systemctl --user import-environment DISPLAY; if [ -n "$XAUTHORITY" ]; then systemctl --user import-environment XAUTHORITY; fi; systemctl --user start obs-control.service'

Do not enable a second OSD service. The controller owns its subprocess. Stop controller with systemctl --user stop obs-control.service.

## Tests
    .venv/bin/python -m unittest -v
Mock OBS WebSocket handshake, snapshot, scene command, event notification; dummy OSD subprocess and state-file lifecycle. No live OBS or X11 integration test. Authentication, real OBS requests, reconnection and session environment need local validation.

## i3 shortcuts (v4)
Keep your existing config.toml and credentials. Replace controller.py and install obsctl:

    cp -r controller.py obs_control ~/.local/share/obs-control/
    make install
    systemctl --user restart obs-control.service
    ~/.local/bin/obsctl state

For foreground testing, stop the service and run the updated controller with --interactive. Both input paths work simultaneously. Add the bindings from i3.conf to your existing i3 configuration, avoiding conflicts, and reload i3. Stream shortcuts use Shift and explicit CONFIRM; pressing them really starts/stops streaming. Release bindings reduce repeated actions. The socket accepts one UTF-8 command per connection and returns OK or ERR followed by text until EOF. No queued offline commands or automatic retries. Socket directory mode 0700, socket 0600; a lock prevents two controllers. Client timeout does not cancel an already submitted action. Commands share the existing asyncio lock with snapshots, so scene traversal and OBS response times may affect latency.

## v4 native client and modular daemon
Build with `make` (C compiler and libc headers only). `make install` replaces the old Python obsctl with the native executable. Existing i3 bindings and service entry point are unchanged. Keep your existing config and credentials. No Python interpreter is started by shortcut commands. Client waits for the server response, returns nonzero on errors, and never retries a submitted command. The controller still serializes commands and snapshots.
