import asyncio
import os
from pathlib import Path
from contextlib import suppress

class OSD:
    def __init__(self, cfg):
        self.cfg = cfg
        self.path = Path(os.environ['XDG_RUNTIME_DIR']) / 'obs-control' / 'state'
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        self.proc = None
        self.last = None

    async def update(self, state):
        value = state.encode()
        if value is None:
            self.path.unlink(missing_ok=True)
            self.last = None
            return
        if value != self.last:
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(value, encoding='ascii')
            tmp.replace(self.path)
            self.last = value
        if self.proc is None or self.proc.returncode is not None:
            self.proc = await asyncio.create_subprocess_exec(os.path.expanduser(self.cfg['binary']), str(self.path), *map(str, self.cfg.get('args', [])))

    async def stop(self):
        self.path.unlink(missing_ok=True)
        self.last = None
        if self.proc is not None and self.proc.returncode is None:
            with suppress(ProcessLookupError):
                self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), 2)
            except TimeoutError:
                with suppress(ProcessLookupError):
                    self.proc.kill()
                await self.proc.wait()
        self.proc = None

