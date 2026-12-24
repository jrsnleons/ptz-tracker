"""The switcher links: GoStream tally against a fake switcher, OBS stream start and scene switching against a fake
obs-websocket 5 server (no hardware needed).

    .venv/bin/python -m tests.test_switcher
"""
import asyncio
import base64
import hashlib
import os
import socket
import sys
import tempfile
import threading
import time

os.environ["HOME"] = os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real config
for _k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):
    os.environ.pop(_k, None)
os.environ["PTZ_NO_UPDATE_CHECK"] = "1"

from PySide6.QtCore import QObject

from ptztracker import gostream, obs_link, switcher_ui

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class FakeOBS:
    """Enough of obs-websocket 5: Hello with auth, Identify, a few requests, and events."""

    def __init__(self, port, password="secret"):
        self.port, self.password = port, password
        self.salt, self.challenge = "c2FsdA==", "Y2hhbGxlbmdl"
        self.program = "Sermon"
        self.streaming = True
        self.scenes = {
            "Sermon": [{"sourceName": "Lyrics", "sceneItemEnabled": True}, {"sourceName": "Cams", "sceneItemEnabled": True, "sourceType": "OBS_SOURCE_TYPE_SCENE"}],
            "Cams": [{"sourceName": "PTZ NDI", "sceneItemEnabled": True}],
            "Wide": [{"sourceName": "Wide NDI", "sceneItemEnabled": True}, {"sourceName": "PTZ NDI", "sceneItemEnabled": False}],
        }
        self.order = ["Sermon", "Cams", "Wide"]  # top to bottom, as in OBS's scene list
        self.too_early = 0  # connections that talked before the login was confirmed
        self.sockets = []
        self.loop = None

    def start(self):
        ready = threading.Event()

        def run():
            from aiohttp import web

            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
            app = web.Application()
            app.router.add_get("/", self.ws)
            runner = web.AppRunner(app)
            self.loop.run_until_complete(runner.setup())
            self.loop.run_until_complete(web.TCPSite(runner, "127.0.0.1", self.port).start())
            ready.set()
            self.loop.run_forever()

        threading.Thread(target=run, daemon=True).start()
        ready.wait(5)

    async def event(self, kind, data):
        for ws in list(self.sockets):
            await ws.send_json({"op": 5, "d": {"eventType": kind, "eventIntent": 4, "eventData": data}})

    def run(self, coro):
        asyncio.run_coroutine_threadsafe(coro, self.loop).result(2)

    def set_program(self, *names):
        async def go():
            for name in names:
                self.program = name
                await self.event("CurrentProgramSceneChanged", {"sceneName": name})
        self.run(go())

    def rename(self, old, new):
        async def go():
            self.order = [new if n == old else n for n in self.order]
            self.program = new if self.program == old else self.program
            await self.event("SceneNameChanged", {"oldSceneName": old, "sceneName": new})
        self.run(go())

    def close(self):
        async def go():
            for ws in list(self.sockets):
                await ws.close(code=1001)
        self.run(go())

    async def ws(self, request):
        from aiohttp import WSMsgType, web

        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"op": 0, "d": {"obsWebSocketVersion": "5.5.0", "rpcVersion": 1, "authentication": {"salt": self.salt, "challenge": self.challenge}}})
        msg = await ws.receive_json()
        secret = base64.b64encode(hashlib.sha256((self.password + self.salt).encode()).digest())
        want = base64.b64encode(hashlib.sha256(secret + self.challenge.encode()).digest()).decode()
        if msg.get("op") != 1 or msg["d"].get("authentication") != want:
            await ws.close(code=4009, message=b"Authentication failed.")
            return ws
        try:  # like OBS: anything sent before it has confirmed the login ends the connection
            await ws.receive(timeout=0.1)
            self.too_early += 1
            await ws.close(code=4007, message=b"You attempted to send a non-Identify message while not identified.")
            return ws
        except asyncio.TimeoutError:
            pass
        await ws.send_json({"op": 2, "d": {"negotiatedRpcVersion": 1}})
        self.sockets.append(ws)
        async for m in ws:
            if m.type != WSMsgType.TEXT:
                continue
            d = m.json()["d"]
            kind, data = d["requestType"], d.get("requestData", {})
            status = {"result": True, "code": 100}
            if kind == "GetInputList":
                out = {"inputs": [{"inputName": "PTZ NDI"}, {"inputName": "Wide NDI"}, {"inputName": "Lyrics"}]}
            elif kind == "GetStreamStatus":
                out = {"outputActive": self.streaming, "outputDuration": 90_000}
            elif kind == "GetCurrentProgramScene":
                out = {"sceneName": self.program, "currentProgramSceneName": self.program}
            elif kind == "GetSceneList":  # sceneIndex 0 is the bottom of OBS's list
                n = len(self.order)
                out = {"currentProgramSceneName": self.program, "currentPreviewSceneName": None,
                       "scenes": [{"sceneIndex": i, "sceneName": self.order[n - 1 - i]} for i in range(n)]}
            elif kind == "SetCurrentProgramScene":
                out = {}
                if data["sceneName"] in self.order:
                    self.program = data["sceneName"]
                    await self.event("CurrentProgramSceneChanged", {"sceneName": self.program})
                else:
                    status = {"result": False, "code": 600, "comment": f"No source was found by the name of `{data['sceneName']}`."}
            elif kind in ("GetSceneItemList", "GetGroupSceneItemList"):
                out = {"sceneItems": self.scenes.get(data["sceneName"], [])}
            else:
                out = {}
            await ws.send_json({"op": 7, "d": {"requestType": kind, "requestId": d["requestId"], "requestStatus": status, "responseData": out}})
        self.sockets.remove(ws)
        return ws


def wait_for(cond, secs=4.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class FakeGoStream:
    """Answers {"id": "pgmIndex", "type": "get"} with the program input, and pushes changes like the switcher."""

    def __init__(self, port, answers=True):
        self.port, self.answers = port, answers
        self.program = 2
        self.conns = []
        self.got = []
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", port))
        self.srv.listen(4)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            self.conns.append(c)
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _serve(self, c):
        buf = b""
        while True:
            try:
                data = c.recv(4096)
            except OSError:
                return
            if not data:
                return
            msgs, buf = gostream.parse_frames(buf + data)
            for m in msgs:
                self.got.append(m)
                if m.get("type") == "get" and m.get("id") == "pgmIndex" and self.answers:
                    try:
                        c.sendall(self.frame())
                    except OSError:
                        return

    def frame(self):
        return gostream.packet("pgmIndex", [self.program])

    def push(self, n):
        self.program = n
        for c in self.conns:
            try:
                c.sendall(b"junk" + self.frame()[:4])  # junk, then a frame split over two sends
                c.sendall(self.frame()[4:])
            except OSError:
                pass

    def close(self):
        self.srv.close()
        for c in self.conns:
            c.close()


def main():
    # frames
    f = gostream.packet("pgmIndex", [2])
    msgs, rest = gostream.parse_frames(b"xx" + f + f[:3])
    check("frames parse, junk skipped, a split frame kept for later", msgs == [{"id": "pgmIndex", "type": "set", "value": [2]}] and rest == f[:3], (msgs, rest))
    bad = bytearray(f)
    bad[-1] ^= 1
    check("a bad CRC is dropped", gostream.parse_frames(bytes(bad))[0] == [])
    check("program index read from a message", gostream.program_of({"id": "pgmIndex", "value": [2]}) == 2 and gostream.program_of({"id": "pvwIndex", "value": [1]}) is None)
    check("the get request uses the switcher's framing", gostream.parse_frames(gostream.get_packet("pgmIndex"))[0] == [{"id": "pgmIndex", "type": "get", "value": []}])

    # listener against a fake switcher
    port = free_port()
    gs = FakeGoStream(port)
    prog, st = [], []
    t = gostream.TallyListener("127.0.0.1", prog.append, lambda c, d: st.append((c, d)), port=port)
    t.start()
    check("asks the switcher and reads its program", wait_for(lambda: prog and prog[-1] == 2), (prog, st))
    gs.push(1)
    check("a change pushed by the switcher arrives at once (split frame, junk before it)", wait_for(lambda: prog[-1] == 1, 1.5), prog)
    gs.close()
    check("switcher gone: program unknown, not stale", wait_for(lambda: prog[-1] is None and not t.connected, 5), (prog, st))
    t.stop()

    port2 = free_port()
    quiet = FakeGoStream(port2, answers=False)
    st2 = []
    t2 = gostream.TallyListener("127.0.0.1", lambda p: None, lambda c, d: st2.append(d), port=port2)
    t2.start()
    check("a switcher that never reports its program says so", wait_for(lambda: any("no program" in d for d in st2), 9), st2)
    t2.stop()
    quiet.close()

    # OBS: stream start for chapters
    check("auth string matches the documented recipe",
          obs_link.auth_string("supersecretpassword", "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI=", "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY=")
          == "1Ct943GAT+6YQUUX47Ia/ncufilbe6+oD6lY+5kaCu4=")
    check("address becomes a ws URL with the default port", obs_link.ws_url("10.0.0.5") == "ws://10.0.0.5:4455" and obs_link.ws_url("ws://h:1/") == "ws://h:1")
    oport = free_port()
    fake = FakeOBS(oport)
    fake.start()
    st = []
    bad = obs_link.OBSLink(f"127.0.0.1:{oport}", "nope", lambda c, d: st.append((c, d)))
    bad.start()
    check("a wrong OBS password is reported as such", wait_for(lambda: any("password" in d.lower() for _, d in st)), st)
    bad.stop()
    link = obs_link.OBSLink(f"127.0.0.1:{oport}", "secret", lambda c, d: None)
    link.start()
    check("waits for OBS to confirm the login before asking anything", wait_for(lambda: link.connected, 1.5) and fake.too_early == 0, (fake.too_early, link.detail))
    check("reads when OBS went live", wait_for(lambda: link.stream_start is not None) and abs(time.time() - 90 - link.stream_start) < 3, link.stream_start)
    link.stop()

    # OBS: scenes for the phone remote
    fake.program = "Sermon"
    told = []
    link = obs_link.OBSLink(f"127.0.0.1:{oport}", "secret", lambda c, d: None, lambda: told.append((list(link.scenes), link.scene)))
    answers = []
    link.switch_scene("Wide", lambda ok_, err: answers.append((ok_, err)))
    check("switching before OBS is connected says so, at once", len(answers) == 1 and not answers[0][0] and "not connected" in answers[0][1], answers)
    link.start()
    check("scenes come in OBS's own order, with the live one", wait_for(lambda: told and told[-1] == (["Sermon", "Cams", "Wide"], "Sermon")), told)
    n = len(told)
    fake.set_program("Wide")
    check("a switch made in OBS arrives at once", wait_for(lambda: link.scene == "Wide" and len(told) > n, 1.5), told)
    for _ in range(5):
        fake.set_program("Cams", "Sermon", "Wide", "Cams", "Sermon", "Cams", "Wide", "Sermon", "Wide", "Cams")
    time.sleep(0.5)
    check("quick switches in a row end on the scene that is really live", link.scene == fake.program == "Cams" and told[-1][1] == "Cams", told[-3:])
    fake.rename("Wide", "Wide shot")
    check("a renamed scene shows up by itself", wait_for(lambda: link.scenes == ["Sermon", "Cams", "Wide shot"], 1.5), link.scenes)
    answers.clear()
    link.switch_scene("Wide shot", lambda ok_, err: answers.append((ok_, err)))
    check("switching a scene changes OBS and reports back", wait_for(lambda: answers == [(True, "")] and fake.program == "Wide shot" and link.scene == "Wide shot"), (answers, fake.program))
    answers.clear()
    link.switch_scene("Wide", lambda ok_, err: answers.append((ok_, err)))
    check("a scene that is gone: a clear message, nothing changes", wait_for(lambda: answers) and not answers[0][0] and 'no scene called "Wide"' in answers[0][1] and fake.program == "Wide shot", answers)
    fake.close()
    check("OBS gone: no live scene, the names stay", wait_for(lambda: link.scene is None and told[-1] == (["Sermon", "Cams", "Wide shot"], None), 3), told[-1])
    check("...with a reason in plain words, no error number", not link.connected and "OBS closed the connection" in link.detail and "1001" not in link.detail, link.detail)
    answers.clear()
    link.switch_scene("Sermon", lambda ok_, err: answers.append((ok_, err)))
    check("...and switching says OBS is not connected", wait_for(lambda: answers) and not answers[0][0] and "not connected" in answers[0][1], answers)
    link.stop()
    answers.clear()
    link.switch_scene("Sermon", lambda ok_, err: answers.append((ok_, err)))
    check("a stopped link still answers", len(answers) == 1 and not answers[0][0], answers)

    # the settings: an OBS setup from 1.6 keeps working, with scene switching off
    class Win(QObject):
        cfg = {"director": {"ptz_input": 3}, "obs": {"enabled": True, "address": "10.0.0.5", "password": "x"}}

    lk = switcher_ui.SwitcherLinks(Win())
    check("an old OBS setup loads, scene switching starts off", lk.obs_cfg == {"enabled": True, "address": "10.0.0.5", "password": "x", "phone_scenes": False}, lk.obs_cfg)

    # the window: the switcher's answer beats the director's guess on the tally ring
    from PySide6.QtWidgets import QApplication
    from ptztracker import app as appmod

    app = QApplication.instance() or QApplication([])
    w = appmod.MainWindow()
    w.links.shutdown()
    w.cfg["director"]["ptz_input"] = 3
    w.links._on_program(2)  # input 3, 0-based
    check("PTZ input on program lights the ON AIR ring", w.view.tally == "live")
    w.links._on_program(1)
    check("the wide camera on program clears it", w.view.tally is None)
    w.links._on_program(None)
    check("unknown falls back to the director (off)", w.view.tally is None)
    w.links.ptz_in.setValue(2)
    w.links._on_program(1)
    check("the PTZ input setting is used", w.view.tally == "live")
    check("preflight sees the tally state", "gs_tally" in w._preflight_snapshot())
    w.worker.stop()

    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
