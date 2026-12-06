import asyncio
import base64
import hashlib
import json
import os
import uuid
import websockets

class RPCError(Exception):
    pass

class OBS:
    def __init__(self, config):
        self.config = config
        self.ws = None
        self.pending = {}
        self.changed = asyncio.Event()
        self.reader = None

    async def connect(self):
        self.ws = await websockets.connect(self.config['url'], open_timeout=5)
        hello = json.loads(await asyncio.wait_for(self.ws.recv(), 5))
        if hello['op'] != 0:
            raise RPCError('Expected OBS Hello')
        d = {'rpcVersion': 1, 'eventSubscriptions': 1 | 2 | 4 | 8 | 64 | 128}
        auth = hello['d'].get('authentication')
        if auth:
            def digest(s):
                return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()
            d['authentication'] = digest(digest(os.environ.get('OBS_PASSWORD', '') + auth['salt']) + auth['challenge'])
        await self.ws.send(json.dumps({'op': 1, 'd': d}))
        if json.loads(await asyncio.wait_for(self.ws.recv(), 5))['op'] != 2:
            raise RPCError('OBS identification failed')
        self.reader = asyncio.create_task(self.receive())

    async def receive(self):
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                d = msg['d']
                if msg['op'] == 7:
                    f = self.pending.get(d['requestId'])
                    if f is not None and not f.done():
                        f.set_result(d)
                elif msg['op'] == 5 and d.get('eventType') in {
                    'CurrentProgramSceneChanged', 'InputMuteStateChanged',
                    'SceneItemEnableStateChanged', 'StreamStateChanged',
                    'CurrentSceneCollectionChanged', 'SceneItemCreated',
                    'SceneItemRemoved', 'SceneNameChanged', 'InputNameChanged',
                    'InputCreated', 'InputRemoved', 'SceneRemoved', 'ExitStarted',
                }:
                    self.changed.set()
        finally:
            for f in self.pending.values():
                if not f.done():
                    f.set_exception(ConnectionError('OBS disconnected'))
            self.changed.set()

    async def call(self, kind, **data):
        if self.reader is None or self.reader.done():
            raise ConnectionError('OBS disconnected')
        rid = uuid.uuid4().hex
        f = asyncio.get_running_loop().create_future()
        self.pending[rid] = f
        try:
            await self.ws.send(json.dumps({'op': 6, 'd': {'requestType': kind, 'requestId': rid, 'requestData': data}}))
            reply = await asyncio.wait_for(f, 5)
            status = reply['requestStatus']
            if not status['result']:
                raise RPCError(f"{kind}: {status['code']} {status.get('comment', '')}")
            return reply.get('responseData', {})
        finally:
            self.pending.pop(rid, None)
            if f.done() and not f.cancelled():
                f.exception()

    async def close(self):
        if self.ws is not None:
            await self.ws.close()
        if self.reader is not None:
            await asyncio.gather(self.reader, return_exceptions=True)

