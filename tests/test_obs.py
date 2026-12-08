"""OBS tally against a fake obs-websocket 5 server (no OBS needed).

    .venv/bin/python -m tests.test_obs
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

from ptztracker import obs_link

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
        self.scenes = {
            "Sermon": [{"sourceName": "Lyrics", "sceneItemEnabled": True}, {"sourceName": "Cams", "sceneItemEnabled": True, "sourceType": "OBS_SOURCE_TYPE_SCENE"}],
            "Cams": [{"sourceName": "PTZ NDI", "sceneItemEnabled": True}],
            "Wide": [{"sourceName": "Wide NDI", "sceneItemEnabled": True}, {"sourceName": "PTZ NDI", "sceneItemEnabled": False}],
        }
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

    def set_program(self, name):
        async def go():
            self.program = name
            for ws in list(self.sockets):
                await ws.send_json({"op": 5, "d": {"eventType": "CurrentProgramSceneChanged", "eventIntent": 4, "eventData": {"sceneName": name}}})
        asyncio.run_coroutine_threadsafe(go(), self.loop).result(2)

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
        await ws.send_json({"op": 2, "d": {"negotiatedRpcVersion": 1}})
        self.sockets.append(ws)
        async for m in ws:
            if m.type != WSMsgType.TEXT:
                continue
            d = m.json()["d"]
            kind, data = d["requestType"], d.get("requestData", {})
            if kind == "GetInputList":
                out = {"inputs": [{"inputName": "PTZ NDI"}, {"inputName": "Wide NDI"}, {"inputName": "Lyrics"}]}
            elif kind == "GetCurrentProgramScene":
                out = {"sceneName": self.program, "currentProgramSceneName": self.program}
            elif kind in ("GetSceneItemList", "GetGroupSceneItemList"):
                out = {"sceneItems": self.scenes.get(data["sceneName"], [])}
            else:
                out = {}
            await ws.send_json({"op": 7, "d": {"requestType": kind, "requestId": d["requestId"], "requestStatus": {"result": True, "code": 100}, "responseData": out}})
        self.sockets.remove(ws)
        return ws


def wait_for(cond, secs=4.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def main():
    check("auth string matches the documented recipe",
          obs_link.auth_string("supersecretpassword", "lM1GncleQOaCu9lT1yeUZhFYnqhsLLP1G5lAGo3ixaI=", "+IxH4CnCiqpX1rM9scsNynZzbOe4KhDeYcTNS3PDaeY=")
          == "1Ct943GAT+6YQUUX47Ia/ncufilbe6+oD6lY+5kaCu4=")
    check("address becomes a ws URL with the default port", obs_link.ws_url("10.0.0.5") == "ws://10.0.0.5:4455" and obs_link.ws_url("ws://h:1/") == "ws://h:1")

    port = free_port()
    fake = FakeOBS(port)
    fake.start()

    st, tl, inputs = [], [], []
    bad = obs_link.OBSLink(f"127.0.0.1:{port}", "nope", "PTZ NDI", lambda c, d: st.append((c, d)), lambda o, s: tl.append(o))
    bad.start()
    check("a wrong password is reported as such", wait_for(lambda: any("password" in d.lower() for _, d in st)), st)
    bad.stop()

    st, tl = [], []
    link = obs_link.OBSLink(f"127.0.0.1:{port}", "secret", "PTZ NDI", lambda c, d: st.append((c, d)), lambda o, s: tl.append((o, s)), inputs.append)
    link.start()
    check("connects and lists OBS's inputs", wait_for(lambda: link.connected and inputs) and "PTZ NDI" in inputs[0], (st, inputs))
    check("PTZ inside a nested scene on program is on air", wait_for(lambda: tl and tl[-1] == (True, "Sermon")), tl)
    fake.set_program("Wide")
    check("a scene change to one with the PTZ hidden is off air", wait_for(lambda: tl[-1] == (False, "Wide")), tl)
    fake.set_program("Cams")
    check("and back on air", wait_for(lambda: tl[-1] == (True, "Cams")), tl)
    link.set_source("")
    check("no source picked: tally unknown", wait_for(lambda: tl[-1][0] is None), tl)
    link.stop()

    # the window: OBS's answer beats the director's guess on the tally ring
    from PySide6.QtWidgets import QApplication
    from ptztracker import app as appmod

    app = QApplication.instance() or QApplication([])
    w = appmod.MainWindow()
    w.obs._on_tally(True, "Sermon")
    check("OBS on program lights the ON AIR ring", w.view.tally == "live")
    w.obs._on_tally(False, "Wide")
    check("OBS off program clears it", w.view.tally is None)
    w.obs._on_tally(None, "")
    check("unknown falls back to the director (off)", w.view.tally is None)
    check("preflight sees the OBS state", w._preflight_snapshot()["obs"]["enabled"] is False)
    w.obs.shutdown()
    w.worker.stop()

    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
