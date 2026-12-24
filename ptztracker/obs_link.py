"""OBS link (obs-websocket 5, built into OBS 28+): reads when OBS started streaming, so chapter times match the
stream, and lists and switches OBS's scenes for the phone remote. (The on-air tally comes from the GoStream instead:
OBS only sees the GoStream's mixed output.)

The only thing it ever changes in OBS is the live scene, through switch_scene(). Runs its own asyncio loop on a thread
and reconnects by itself, so a missing or restarting OBS never blocks the app. Callbacks run on that thread; the Qt side
relays them with a signal.

OBS: Tools → WebSocket Server Settings → Enable, port 4455, and a password (Show Connect Info)."""
import asyncio
import base64
import hashlib
import itertools
import logging
import threading

log = logging.getLogger("ptztracker.obs")

DEFAULT_PORT = 4455
DEFAULTS = {"enabled": False, "address": "", "password": "", "phone_scenes": False}  # phone_scenes: phones may switch scenes
RETRY = 5.0  # seconds between connection attempts
POLL = 5.0  # re-read the stream status this often
# events after which the stream / recording state changed
REFRESH_EVENTS = {"StreamStateChanged", "RecordStateChanged"}
# events after which the scene list or the live scene changed
SCENE_EVENTS = {"CurrentProgramSceneChanged", "SceneListChanged", "SceneCreated", "SceneRemoved", "SceneNameChanged",
                "CurrentSceneCollectionChanged"}
SWITCH_TIMEOUT = 3.0  # seconds to wait for OBS to confirm a scene switch
NOT_FOUND = 600  # obs-websocket: no scene by that name


def auth_string(password, salt, challenge):
    """obs-websocket 5 authentication: b64(sha256(b64(sha256(password + salt)) + challenge))."""
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest())
    return base64.b64encode(hashlib.sha256(secret + challenge.encode()).digest()).decode()


def ws_url(address):
    a = (address or "").strip()
    for pre in ("ws://", "wss://", "http://", "https://"):
        if a.startswith(pre):
            a = a[len(pre):]
    a = a.rstrip("/")
    if not a:
        return ""
    if ":" not in a:
        a = f"{a}:{DEFAULT_PORT}"
    return f"ws://{a}"


class OBSLink:
    """on_status(connected: bool, detail: str) and on_scenes() (scenes or scene changed), from the link's thread.
    stream_start is read by the chapters, scenes and scene by the phone remote."""

    def __init__(self, address, password, on_status, on_scenes=None):
        self.url = ws_url(address)
        self.password = password or ""
        self.on_status = on_status
        self.on_scenes = on_scenes
        self.connected = False
        self.detail = "Connecting…"
        self.stream_start = None  # wall-clock time OBS started streaming (or recording), while it is
        self.scenes = []  # scene names, top to bottom as OBS shows them; kept when OBS goes away
        self.scene = None  # the live (program) scene, or None while unknown
        self._loop = None
        self._stop = None
        self._thread = None
        self._ids = itertools.count(1)
        self._pending = {}
        self._ws = None
        self._kick = None

    # ---------------- thread lifecycle
    def start(self):
        self._thread = threading.Thread(target=self._run, name="obs-link", daemon=True)
        self._thread.start()

    def stop(self):
        if self._loop and self._stop:
            self._loop.call_soon_threadsafe(self._stop.set)
        if self._thread:
            self._thread.join(2)

    def switch_scene(self, name, done):
        """Makes scene name live in OBS, from any thread. done(ok, error) is called once, on this thread or the link's."""
        try:
            self._loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._switch(name, done)))
        except (AttributeError, RuntimeError):  # not started yet, or stopped
            done(False, "OBS is not connected")

    def _run(self):
        self._loop = asyncio.new_event_loop()
        try:
            self._loop.run_until_complete(self._main())
        except Exception:
            log.exception("OBS link stopped")
        finally:
            self._loop.close()

    def _status(self, connected, detail):
        if (connected, detail) != (self.connected, self.detail):
            self.connected, self.detail = connected, detail
            try:
                self.on_status(connected, detail)
            except Exception:
                log.exception("OBS status callback")

    def _scenes(self, scenes, scene):
        if (scenes, scene) != (self.scenes, self.scene):
            self.scenes, self.scene = scenes, scene
            if self.on_scenes:
                try:
                    self.on_scenes()
                except Exception:
                    log.exception("OBS scenes callback")

    async def _main(self):
        import aiohttp

        self._stop, self._kick = asyncio.Event(), asyncio.Event()
        if not self.url:
            self._status(False, "No OBS address set")
            return
        async with aiohttp.ClientSession() as http:
            while not self._stop.is_set():
                try:
                    await self._session(http)
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # refused, timed out, closed: try again shortly
                    self._status(False, self._why(e))
                self.stream_start = None
                self._ws = None
                self._scenes(self.scenes, None)
                try:
                    await asyncio.wait_for(self._stop.wait(), RETRY)
                except asyncio.TimeoutError:
                    pass

    @staticmethod
    def _why(e):
        text = str(e) or type(e).__name__
        if "4009" in text or "Authentication" in text:
            return "Wrong OBS password"
        if isinstance(e, (ConnectionRefusedError, OSError)) or "Cannot connect" in text:
            return "OBS does not answer: is OBS open, with the WebSocket server on?"
        return text

    async def _session(self, http):
        import aiohttp

        async with http.ws_connect(self.url, timeout=aiohttp.ClientWSTimeout(ws_close=3), heartbeat=10) as ws:
            self._ws = ws
            hello = await asyncio.wait_for(ws.receive_json(), 5)
            if hello.get("op") != 0:
                raise RuntimeError("Not an obs-websocket 5 server (OBS 28 or newer needed)")
            ident = {"rpcVersion": 1}
            auth = hello.get("d", {}).get("authentication")
            if auth:
                if not self.password:
                    raise RuntimeError("OBS wants a password: type it in Settings → Switcher")
                ident["authentication"] = auth_string(self.password, auth["salt"], auth["challenge"])
            await ws.send_json({"op": 1, "d": ident})
            # wait for Identified: OBS hangs up (4007) on a request that gets there first, and on a wrong password (4009)
            if (await asyncio.wait_for(ws.receive(), 5)).type != aiohttp.WSMsgType.TEXT:
                raise self._closed(ws.close_code)
            reader = asyncio.ensure_future(self._read(ws))
            reader.add_done_callback(self._fail_pending)
            try:
                self._status(True, "Connected")
                while not self._stop.is_set() and not ws.closed:
                    self._kick.clear()  # before the refresh: an event that lands during it must bring another one
                    await self._refresh()
                    waits = [asyncio.ensure_future(self._kick.wait()), asyncio.ensure_future(self._stop.wait()), reader]
                    await asyncio.wait(waits, timeout=POLL, return_when=asyncio.FIRST_COMPLETED)
                    for w in waits[:2]:
                        w.cancel()
                    if reader.done():
                        reader.result()  # raises why the socket closed
                        raise RuntimeError("OBS closed the connection")
            finally:
                reader.cancel()
                for f in self._pending.values():
                    f.cancel()
                self._pending.clear()

    def _fail_pending(self, reader):
        """The socket closed: every request still waiting fails with the reason, instead of timing out."""
        err = reader.exception() if not reader.cancelled() else None
        for f in self._pending.values():
            if not f.done():
                f.set_exception(err or RuntimeError("OBS closed the connection"))
        self._pending.clear()

    async def _read(self, ws):
        import aiohttp

        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                continue
            m = msg.json()
            op, d = m.get("op"), m.get("d", {})
            if op == 7:
                f = self._pending.pop(d.get("requestId"), None)
                if f and not f.done():
                    f.set_result(d)
            elif op == 5:
                kind = d.get("eventType")
                if kind == "CurrentProgramSceneChanged":  # shown at once, without waiting for the refresh
                    self._scenes(self.scenes, d.get("eventData", {}).get("sceneName") or self.scene)
                if kind in REFRESH_EVENTS or kind in SCENE_EVENTS:
                    self._kick.set()
        raise self._closed(ws.close_code)

    @staticmethod
    def _closed(code):
        log.info("OBS closed the connection (%s)", code)
        return RuntimeError("Authentication failed (4009)" if code == 4009 else "OBS closed the connection. Trying again…")

    async def _stream_time(self):
        """When OBS's stream (else its recording) began, for chapter times."""
        import time

        for kind in ("GetStreamStatus", "GetRecordStatus"):
            r = await self._request(kind, {}) or {}
            if r.get("outputActive") and isinstance(r.get("outputDuration"), (int, float)):
                start = time.time() - r["outputDuration"] / 1000
                if self.stream_start is None or abs(start - self.stream_start) > 2:
                    self.stream_start = start
                return
        self.stream_start = None

    async def _read_scenes(self):
        r = await self._request("GetSceneList", {})
        if r is None:  # OBS is changing scene collection: its event brings us back here
            return
        rows = sorted(r.get("scenes", []), key=lambda x: x.get("sceneIndex", 0), reverse=True)  # index 0 is the bottom
        self._scenes([x["sceneName"] for x in rows if x.get("sceneName")], r.get("currentProgramSceneName"))

    async def _switch(self, name, done):
        error = ""
        try:
            if self._ws is None or not self.connected:
                error = "OBS is not connected"
            else:
                status = (await self._ask("SetCurrentProgramScene", {"sceneName": name}, SWITCH_TIMEOUT)).get("requestStatus", {})
                if not status.get("result"):
                    error = (f'OBS has no scene called "{name}" any more' if status.get("code") == NOT_FOUND
                             else f"OBS didn't switch: {status.get('comment') or status.get('code')}")
                    self._kick.set()
        except asyncio.TimeoutError:
            error = "OBS did not answer"
        except (asyncio.CancelledError, Exception) as e:  # the connection closed while waiting
            log.info("scene switch failed: %r", e)
            error = "OBS is not connected"
        try:
            done(not error, error)
        except Exception:
            log.exception("scene switch callback")

    async def _request(self, kind, data):
        """The response data, or None when OBS refused."""
        d = await self._ask(kind, data)
        return d.get("responseData", {}) if d.get("requestStatus", {}).get("result") else None

    async def _ask(self, kind, data, timeout=5):
        rid = str(next(self._ids))
        f = self._loop.create_future()
        self._pending[rid] = f
        await self._ws.send_json({"op": 6, "d": {"requestType": kind, "requestId": rid, "requestData": data}})
        return await asyncio.wait_for(f, timeout)

    async def _refresh(self):
        import time

        await self._read_scenes()
        await self._stream_time()
        when = time.strftime("%H:%M:%S", time.localtime(self.stream_start)) if self.stream_start else None
        self._status(True, f"Connected · live since {when}" if when else "Connected · not streaming or recording")
