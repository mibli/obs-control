import asyncio, json, unittest, tempfile, os
from pathlib import Path
from unittest.mock import patch
import websockets
from obs_control.obs import OBS
from obs_control.controller import Controller
from obs_control.state import State
from obs_control.modules.osd import OSD
from obs_control.ipc import socket_client

class Tests(unittest.IsolatedAsyncioTestCase):
    async def test_socket(self):
        class Fake:
            async def command(self, line):
                if line == 'g': return 'OK'
                raise ValueError('bad command')
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / 'sock')
            server = await asyncio.start_unix_server(lambda r,w: socket_client(Fake(),r,w), path=path)
            async with server:
                for command, expected in [('g', b'OK\nOK\n'), ('bad', b'ERR\nbad command\n')]:
                    r,w = await asyncio.open_unix_connection(path)
                    w.write(command.encode()+b'\n'); await w.drain()
                    self.assertEqual(await r.read(), expected)
                    w.close(); await w.wait_closed()

    async def test_protocol(self):
        async def server(ws):
            await ws.send(json.dumps({'op':0,'d':{'rpcVersion':1}}))
            self.assertEqual(json.loads(await ws.recv())['op'],1)
            await ws.send(json.dumps({'op':2,'d':{'negotiatedRpcVersion':1}}))
            async for raw in ws:
                d=json.loads(raw)['d']; kind=d['requestType']
                values={'GetCurrentProgramScene':{'currentProgramSceneName':'Game'},'GetInputMute':{'inputMuted':True},'GetSpecialInputs':{'mic1':'Mic'},'GetSceneItemList':{'sceneItems':[{'sourceName':'Camera','sceneItemId':7,'sceneItemEnabled':True}]},'GetStreamStatus':{'outputActive':True}}
                if kind=='SetCurrentProgramScene':
                    self.assertEqual(d['requestData']['sceneName'],'BRB')
                    await ws.send(json.dumps({'op':5,'d':{'eventType':'CurrentProgramSceneChanged','eventData':{'sceneName':'BRB'}}}))
                await ws.send(json.dumps({'op':7,'d':{'requestId':d['requestId'],'requestStatus':{'result':True,'code':100},'responseData':values.get(kind,{})}}))
        async with websockets.serve(server,'127.0.0.1',0) as srv:
            obs=OBS({'url':f'ws://127.0.0.1:{srv.sockets[0].getsockname()[1]}'})
            await obs.connect()
            try:
                c=Controller({'scenes':{'G':'Game','B':'BRB'},'microphone':{'name':'Mic'},'camera':{'scene':'Game','source':'Camera'}},None)
                self.assertEqual((await c.snapshot(obs)).encode(),'G011')
                c.obs=obs
                await c.command('b')
                self.assertTrue(obs.changed.is_set())
            finally:
                await obs.close()
    async def test_scene_membership_and_persistent_camera(self):
        class Fake:
            scene = 'Game'
            scenes = {'Game': [{'sourceName':'Camera','sceneItemId':7,'sceneItemEnabled':True}], 'BRB': [], 'Intro': [{'sourceName':'Camera','sceneItemId':8,'sceneItemEnabled':False}]}
            writes = []
            async def call(self, kind, **data):
                if kind == 'GetCurrentProgramScene': return {'currentProgramSceneName':self.scene}
                if kind == 'GetInputMute': return {'inputMuted':False}
                if kind == 'GetSpecialInputs': return {'mic1':'Mic'}
                if kind == 'GetSceneItemList': return {'sceneItems':self.scenes[data['sceneName']]}
                if kind == 'GetStreamStatus': return {'outputActive':True}
                if kind == 'SetSceneItemEnabled':
                    self.writes.append(data)
                    for item in self.scenes[data['sceneName']]:
                        if item['sceneItemId']==data['sceneItemId']: item['sceneItemEnabled']=data['sceneItemEnabled']
                    return {}
                raise AssertionError(kind)
        obs = Fake()
        c = Controller({'scenes':{'G':'Game','B':'BRB','I':'Intro'},'microphone':{'name':'Mic'},'camera':{'source':'Camera','persistent':True}},None)
        self.assertEqual((await c.snapshot(obs)).encode(),'G111')
        self.assertEqual(obs.writes, [])
        await c.set_camera(obs,'Game',True)
        self.assertEqual(obs.writes,[{'sceneName':'Intro','sceneItemId':8,'sceneItemEnabled':True}])
        obs.scene='BRB'
        self.assertEqual((await c.snapshot(obs)).encode(),'B101')
        self.assertFalse((await c.snapshot(obs)).camera_present)
        await c.set_camera(obs,'BRB',False)
        self.assertFalse(obs.scenes['Game'][0]['sceneItemEnabled'])
        self.assertFalse(obs.scenes['Intro'][0]['sceneItemEnabled'])
        c.cfg['camera']['persistent']=False
        obs.scene='Game'
        await c.set_camera(obs,'Game',True)
        self.assertFalse(obs.scenes['Intro'][0]['sceneItemEnabled'])

    async def test_osd_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{'XDG_RUNTIME_DIR':tmp}):
            # Python dummy process accepts the state file as its script; use shell wrapper instead.
            binary=Path(tmp)/'fake-osd'; binary.write_text('#!/bin/sh\nexec sleep 60\n'); binary.chmod(0o700)
            osd=OSD({'binary':str(binary)})
            await osd.update(State('Game','G',True,False,True))
            self.assertEqual(osd.path.read_text(),'G101')
            proc=osd.proc
            await osd.update(State('BRB','B',False,False,True))
            self.assertIs(osd.proc,proc)
            self.assertEqual(osd.path.read_text(),'B001')
            await osd.stop()
            self.assertFalse(osd.path.exists())
            self.assertIsNotNone(proc.returncode)

if __name__=='__main__': unittest.main()
