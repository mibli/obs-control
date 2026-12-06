import asyncio
import json
import logging
from .obs import OBS, RPCError
from .state import State

LOG = logging.getLogger("obs-control")

class Controller:
    def __init__(self, cfg, osd):
        self.cfg, self.osd = cfg, osd
        self.obs = None
        self.state = None
        self.lock = asyncio.Lock()
        self.mic_preferences = {}

    async def find_items(self, obs, scene, source, ancestors=(), group=False):
        """Return existing leaf references and effective ancestor visibility."""
        if scene in ancestors:
            return []
        request = 'GetGroupSceneItemList' if group else 'GetSceneItemList'
        items = (await obs.call(request, sceneName=scene))['sceneItems']
        found = []
        for item in items:
            name = item['sourceName']
            enabled = item['sceneItemEnabled']
            if name == source:
                found.append((scene, item['sceneItemId'], enabled, True))
            elif item.get('isGroup') or item.get('sourceType') == 'OBS_SOURCE_TYPE_SCENE':
                children = await self.find_items(obs, name, source, (*ancestors, scene), bool(item.get('isGroup')))
                found.extend((owner, ident, on, parent and enabled) for owner, ident, on, parent in children)
        return found

    async def camera_items(self, obs, scene):
        camera = self.cfg['camera']
        return await self.find_items(obs, scene, camera['source'])

    async def set_camera(self, obs, scene, enabled):
        # Persistent commands affect existing references in configured scenes only.
        targets = list(self.cfg['scenes'].values()) if self.cfg['camera'].get('persistent', False) else [scene]
        if scene not in targets:
            targets.append(scene)
        unique = {}
        for target in targets:
            for owner, ident, on, parent in await self.camera_items(obs, target):
                unique[owner, ident] = on
        if not unique:
            raise RPCError('Camera source not found in target scenes')
        for (owner, ident), on in unique.items():
            if on != enabled:
                await obs.call('SetSceneItemEnabled', sceneName=owner, sceneItemId=ident, sceneItemEnabled=enabled)

    async def snapshot(self, obs):
        scene = (await obs.call('GetCurrentProgramScene'))['currentProgramSceneName']
        code = next((k for k,v in self.cfg['scenes'].items() if v == scene), None)
        mic_present = False
        mic_unmuted = None
        try:
            name = self.cfg['microphone']['name']
            mic_unmuted = not (await obs.call('GetInputMute', inputName=name))['inputMuted']
            # Global audio inputs need not occur in the scene item tree.
            special = await obs.call('GetSpecialInputs')
            refs = [] if name in special.values() else await self.find_items(obs, scene, name)
            mic_present = name in special.values() or any(on and parent for _, _, on, parent in refs)
            if not self.cfg['microphone'].get('persistent', True):
                if self.state and self.state.scene != scene and scene in self.mic_preferences:
                    desired = self.mic_preferences[scene]
                    if desired != mic_unmuted:
                        await obs.call('SetInputMute', inputName=name, inputMuted=not desired)
                        mic_unmuted = desired
                self.mic_preferences[scene] = mic_unmuted
            mic = mic_unmuted and mic_present
        except RPCError as e:
            LOG.warning('%s', e); mic = None
        camera_present = False
        try:
            items = await self.camera_items(obs, scene)
            camera_present = bool(items)
            camera = any(on and parent for _, _, on, parent in items)
        except RPCError as e:
            LOG.warning('%s', e); camera = None
        live = (await obs.call('GetStreamStatus'))['outputActive']
        return State(scene, code, mic, camera, live, camera_present, mic_present, mic_unmuted)

    async def run(self):
        while True:
            obs = OBS(self.cfg['obs'])
            try:
                await obs.connect()
                LOG.info('OBS connected')
                while not obs.reader.done():
                    obs.changed.clear()
                    async with self.lock:
                        state = await self.snapshot(obs)
                        self.obs = obs
                        if state != self.state:
                            self.state = state
                            LOG.info('scene=%r mic=%s camera=%s live=%s osd=%s', state.scene, state.mic, state.camera, state.live, state.encode())
                        if self.osd:
                            try:
                                await self.osd.update(state)
                            except OSError as e:
                                LOG.error('OSD: %s', e)
                    try:
                        await asyncio.wait_for(obs.changed.wait(), 3)
                    except TimeoutError:
                        pass
            except asyncio.CancelledError:
                raise
            except Exception as e:
                LOG.warning('OBS unavailable: %s', e)
            finally:
                self.obs = None
                self.state = None
                self.mic_preferences.clear()
                if self.osd:
                    await self.osd.stop()
                await obs.close()
                LOG.info('OBS offline')
            await asyncio.sleep(2)

    async def command(self, line):
        parts = line.strip().split(maxsplit=1)
        if not parts:
            return
        cmd, arg = parts[0].lower(), parts[1] if len(parts) == 2 else ''
        if cmd == 'help':
            return 'state | scenes | inputs | items SCENE | i/g/b/o | scene NAME | mic on/off/toggle | cam on/off/toggle | stream start/stop CONFIRM | quit (terminal only)'
        if cmd == 'state':
            return str(self.state or 'offline')
        async with self.lock:
            obs = self.obs
            if obs is None:
                raise RPCError('OBS offline')
            if cmd in ('i','g','b','o') and not arg:
                await obs.call('SetCurrentProgramScene', sceneName=self.cfg['scenes'][cmd.upper()])
            elif cmd == 'scene' and arg:
                await obs.call('SetCurrentProgramScene', sceneName=arg)
            elif cmd == 'mic' and arg in ('on','off','toggle'):
                name = self.cfg['microphone']['name']
                if arg == 'toggle':
                    await obs.call('ToggleInputMute', inputName=name)
                else:
                    await obs.call('SetInputMute', inputName=name, inputMuted=arg=='off')
            elif cmd == 'cam' and arg in ('on','off','toggle'):
                scene = (await obs.call('GetCurrentProgramScene'))['currentProgramSceneName']
                items = await self.camera_items(obs, scene)
                if arg == 'toggle' and not items:
                    raise RPCError('Camera absent in current scene; use cam on/off for explicit persistent control')
                enabled = arg == 'on' if arg != 'toggle' else not any(on for _, _, on, _ in items)
                await self.set_camera(obs, scene, enabled)
            elif cmd == 'stream' and arg in ('start CONFIRM','stop CONFIRM'):
                await obs.call('StartStream' if arg.startswith('start') else 'StopStream')
            elif cmd == 'scenes':
                return json.dumps(await obs.call('GetSceneList'), indent=2)
            elif cmd == 'inputs':
                return json.dumps(await obs.call('GetInputList'), indent=2)
            elif cmd == 'items' and arg:
                return json.dumps(await obs.call('GetSceneItemList', sceneName=arg), indent=2)
            else:
                raise RPCError('Unknown command; type help (stream commands require CONFIRM)')
            obs.changed.set()
            return "OK"

