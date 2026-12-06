import argparse
import asyncio
import fcntl
import logging
import os
import signal
from pathlib import Path
from .config import load_config
from .controller import Controller
from .modules.osd import OSD
from .modules.terminal import terminal
from .ipc import socket_client

async def main(args):
    cfg = load_config(args.config)
    osd = OSD(cfg['osd']) if cfg.get('osd', {}).get('enabled', False) and not args.no_osd else None
    controller = Controller(cfg, osd)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    runtime = Path(os.environ['XDG_RUNTIME_DIR']) / 'obs-control'
    runtime.mkdir(mode=0o700, exist_ok=True)
    runtime.chmod(0o700)
    lockfile = (runtime / 'controller.lock').open('a')
    try:
        fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lockfile.close()
        raise SystemExit('Another obs-control instance is already running')
    sock = runtime / 'control.sock'
    sock.unlink(missing_ok=True)
    server = await asyncio.start_unix_server(
        lambda r, w: socket_client(controller, r, w), path=str(sock), limit=4096)
    sock.chmod(0o600)
    tasks = [asyncio.create_task(controller.run()), asyncio.create_task(stop.wait())]
    if args.interactive:
        tasks.append(asyncio.create_task(terminal(controller)))
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        server.close()
        await server.wait_closed()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        sock.unlink(missing_ok=True)
        lockfile.close()

def cli():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default=str(Path.home()/'.config/obs-control/config.toml'))
    parser.add_argument('--interactive', action='store_true')
    parser.add_argument('--no-osd', action='store_true')
    asyncio.run(main(parser.parse_args()))
