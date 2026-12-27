"""Canon WV-HTTP: the camera's own web API, the same one Canon's Remote Camera Control Application (RCCA) uses.

One CanonClient per camera owns everything that goes over it:
- a session (GET /-wvhttp-01-/open, then s=<id> on every request), logging in when a user name is set. It opens on
  the first command, so reading the position alone (which works without one) never takes control from RCCA;
- one poll thread: the position (c.1.pan / tilt / zoom, 1/100 degree) every `interval`, and the whole info list
  (presets, picture values and their .min / .max / .list ranges) every FULL_EVERY seconds. The whole list is read
  without the session, so it is what the camera really has: with one, the camera leaves out what our own commands
  changed (a preset's stored gain) and what it didn't take (a gain it answered OK to but ignored);
- one writer thread: commands queue by group, and only the newest command per group is sent, so a burst of slider
  moves can't arrive out of order and a held key never builds a backlog.

CanonAPI is the PTZBase backend on top of it. Speeds follow RCCA (see pt_wire / zoom_wire).
Untested on the real CR-N300: the session flow, auth type and preset/picture keys come from reading RCCA 1.7.1.
"""
import base64
import collections
import http.client
import logging
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from .motion import PT_STEP1
from .ptz import PTZBase
from .stage import CamPos

log = logging.getLogger(__name__)

PT_MAX = 5000  # RCCA caps manual pan/tilt at this wire speed


def parse(text):
    """key=value lines -> dict. Canon writes `key:=value`; RCCA also accepts `==` and `=`."""
    out = {}
    for line in text.splitlines():
        for sep in (":=", "==", "="):
            if sep in line:
                k, v = line.split(sep, 1)
                out[k.strip()] = v.strip()
                break
    return out


def num(d, key, default):
    try:
        return int(float(d[key]))
    except (KeyError, TypeError, ValueError):
        return default


def pt_wire(v, lo=10):
    """Pan/tilt speed float (0..1 = 0..PT_MAX) -> camera speed. RCCA's 16 steps are (step - 1) / 15 here, so step L
    sends floor(5000 * (L - 1) / 15) exactly as RCCA does, and step 1 sends the camera's minimum."""
    v = abs(v)
    return lo if v <= PT_STEP1 else max(lo, math.floor(PT_MAX * min(v, 1.0) + 1e-9))


def zoom_wire(v, zmax=15, zmin=0):
    """Zoom speed float (0..1, the 0-100 % slider) -> camera zoom speed, as RCCA: floor(round(max * pct, 1))."""
    return max(zmin, math.floor(round(zmax * min(abs(v), 1.0), 1)))


class CanonClient:
    BASE = "-wvhttp-01-"
    FULL_EVERY = 2.0  # seconds between full info reads (presets, picture values)
    SETTLE = 1.0  # shortcut: a guess at how long the camera may still report the old value after a picture change

    def __init__(self, host, user="", password="", interval=0.08, on_state=None, on_kept=None):
        """on_state(info): the whole info list. on_kept(key, value): the camera didn't take our picture change; what it
        has instead. Both come from the poll thread."""
        self.host, self.interval, self.on_state, self.on_kept = host, interval, on_state, on_kept
        handlers = []
        if user:
            mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
            mgr.add_password(None, f"http://{host}/", user, password)
            handlers = [urllib.request.HTTPDigestAuthHandler(mgr), urllib.request.HTTPBasicAuthHandler(mgr)]
        self._opener = urllib.request.build_opener(*handlers)
        self._user = user
        # sent only after the camera asks for Basic: never put the password on the wire unasked (it may want Digest)
        self._basic = {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()} if user else {}
        self._headers = {}
        self._digest = False  # set when the camera asks for Digest instead of Basic
        self._open_after = 0.0  # no new session attempt before this (monotonic); a refused open isn't retried per command
        self.session_error = None  # why control isn't possible, for the status line
        self._local = threading.local()  # one kept-open connection per thread (poll, writer)
        self.sid = None
        self.state = {}  # the camera's whole info list, as text
        self.history = collections.deque(maxlen=60)
        self.error = None
        self._lock = threading.Lock()
        self._pending = {}  # group -> (path, params); newest wins
        self._sets = {}  # info key -> (value, when it was answered or lost, inf until then): our picture changes, not confirmed yet
        self.failed = set()  # groups whose last command did not get through
        self._wake = threading.Event()
        self._run = True
        self._threads = [threading.Thread(target=f, daemon=True) for f in (self._poll_loop, self._write_loop)]
        for t in self._threads:
            t.start()

    # ---------------- HTTP
    def _get(self, path, params=None, timeout=2.0, session=True):
        q = dict(params or {})
        if self.sid and session and path != "open":
            q["s"] = self.sid
        target = f"/{self.BASE}/{path}" + (f"?{urllib.parse.urlencode(q)}" if q else "")
        if self._digest:  # urllib answers the Digest challenge, but opens a new connection every time
            with self._opener.open(f"http://{self.host}{target}", timeout=timeout) as r:
                return r.read().decode(errors="replace")
        return self._keepalive(target, timeout).decode(errors="replace")

    def _keepalive(self, target, timeout, retry=True):
        """GET over this thread's own kept-open connection: no TCP handshake per command, which is most of a
        command's delay on a LAN (RCCA keeps its connection open too)."""
        conn = getattr(self._local, "conn", None)
        reused = conn is not None and conn.sock is not None
        if conn is None:
            conn = self._local.conn = http.client.HTTPConnection(self.host, timeout=timeout)
        if conn.sock is not None:
            conn.sock.settimeout(timeout)
        conn.timeout = timeout
        try:
            conn.request("GET", target, headers=self._headers)
            r = conn.getresponse()
            body = r.read()
        except (http.client.RemoteDisconnected, http.client.BadStatusLine, ConnectionError):
            conn.close()
            if reused and retry:  # the camera closed an idle connection: open a new one once
                return self._keepalive(target, timeout, retry=False)
            raise
        except Exception:
            conn.close()
            raise
        challenge = r.getheader("WWW-Authenticate", "").lower()
        if r.status == 401 and self._user and "digest" in challenge:
            self._digest = True
            with self._opener.open(f"http://{self.host}{target}", timeout=timeout) as rr:
                return rr.read()
        if r.status == 401 and self._user and "basic" in challenge and not self._headers:
            self._headers = self._basic
            return self._keepalive(target, timeout, retry)
        if r.status >= 400:
            raise urllib.error.HTTPError(f"http://{self.host}{target}", r.status, r.reason, r.headers, None)
        return body

    OPEN_RETRY = 10.0  # seconds before trying a refused session again
    COMMAND_TIMEOUT = 1.0  # a move/stop later than this is useless; fail fast so a stop can be retried

    def _open(self):
        """Opens a control session, at most once per OPEN_RETRY after a refusal."""
        if time.monotonic() < self._open_after:
            return
        try:
            try:
                d = parse(self._get("open", {"s.priority": 40}))
            except urllib.error.HTTPError as e:
                if e.code != 401:
                    raise
                d = parse(self._get("open"))  # the CR-N300 lets only a login ask for priority > 0; a guest still controls
            self.sid = d.get("s") or None
            log.info("Canon session %s (control: %s)", "open" if self.sid else "refused", d.get("s.authority.control", "?"))
            self.session_error = None if self.sid else "the camera refused control"
        except Exception as e:
            self.sid = None
            login = isinstance(e, urllib.error.HTTPError) and e.code == 401
            self.session_error = "needs the camera login (Camera user / password)" if login else f"no control session ({e})"
            log.info("Canon session open failed, reading without one: %s", e)
        if not self.sid:
            self._open_after = time.monotonic() + self.OPEN_RETRY

    def _info(self, items=None, session=True):
        try:
            return parse(self._get("info", {"item": items} if items else None, session=session))
        except urllib.error.HTTPError as e:
            if e.code == 404:  # older firmware: only the .cgi name (what 1.4 used)
                return parse(self._get("info.cgi", {"item": items} if items else None, session=session))
            raise

    def _confirm(self, new, asked):
        """Our own picture changes against a whole info list asked for at `asked` (lock held). A change too fresh to show
        there yet is left out of `new`; otherwise the camera's value stands. Returns the changes it didn't take."""
        kept = []
        for k, (value, when) in list(self._sets.items()):
            if asked - when < self.SETTLE:
                new.pop(k, None)
                continue
            del self._sets[k]
            if new.get(k, value) != value:
                kept.append((k.removeprefix("c.1."), new[k]))
        return kept

    # ---------------- threads
    def _poll_loop(self):
        next_full = 0.0
        while self._run:
            try:
                now = time.monotonic()
                if now >= next_full:
                    # without the session: with one, the CR-N300 answers info with only the items that changed since the
                    # session's last read, and never says what our own commands changed. Merged, not replaced, so an
                    # item one reply leaves out (a .list / .min / .max range) doesn't take its control off the panel
                    new = self._info(session=False)
                    with self._lock:
                        have_names = any(k.startswith("p.") and k.endswith(".name.utf8") for k in {**self.state, **new})
                    if not have_names:
                        # shortcut: the plain list may leave the preset names (p.N.name.utf8, as RCCA reads them) out; ask for the
                        # preset items too. Drop once canon_probe shows the real list.
                        try:
                            new.update(self._info("p", session=False))
                        except Exception:
                            pass
                    with self._lock:  # update in place: the writer thread may have recorded a set meanwhile
                        kept = self._confirm(new, now)
                        self.state.update(new)
                        # a change still on its way shows as asked, or the slider would jump back under the user's hand
                        full = {**self.state, **{k: v for k, (v, _) in self._sets.items()}}
                    next_full = now + self.FULL_EVERY
                    if self.on_state:
                        self.on_state(full)
                    for key, value in kept:
                        log.info("the camera kept %s at %s", key, value)
                        if self.on_kept:
                            self.on_kept(key, value)
                # merge this reply too: with a session open the camera reports each change once, to whichever info
                # call comes next (nearly always this one, whatever items it asked for), and a still camera's
                # pan/tilt/zoom are left out
                new = self._info("c.1.pan,c.1.tilt,c.1.zoom")
                with self._lock:
                    self.state.update(new)
                    d = dict(self.state)
                p = CamPos(int(d["c.1.pan"]) / 100, int(d["c.1.tilt"]) / 100, int(d["c.1.zoom"]) / 100, time.monotonic())
                with self._lock:
                    self.history.append(p)
                self.error = None
            except Exception as e:
                self.error = str(e) or type(e).__name__
                time.sleep(0.5)
            time.sleep(self.interval)

    def _write_loop(self):
        while self._run:
            self._wake.wait(0.5)
            with self._lock:
                self._wake.clear()
                batch, self._pending = list(self._pending.items()), {}
            if batch and not self.sid:
                self._open()
            for group, (path, params) in batch:
                for attempt in (1, 2):
                    try:
                        self._get(path, params, timeout=self.COMMAND_TIMEOUT)
                        self.failed.discard(group)
                        if group.startswith("set:"):  # the camera doesn't report our own changes back to our session
                            with self._lock:
                                self.state.update({f"c.1.{k}": str(v) for k, v in params.items()})
                        break
                    except Exception as e:
                        log.info("Canon %s %s failed: %s", path, params, e)
                        self.failed.add(group)  # CanonAPI then re-sends the next command even if it repeats this one
                        if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 409, 410):
                            self._open()
                        with self._lock:
                            newer = group in self._pending
                        if newer or "stop" not in params.values():  # only a lost stop is worth a retry
                            break
                if group.startswith("set:"):  # answered or lost: once it has settled, the camera's own list decides
                    with self._lock:
                        for k, v in params.items():
                            if self._sets.get(f"c.1.{k}", ("",))[0] == str(v):  # not when a newer value waits
                                self._sets[f"c.1.{k}"] = (str(v), time.monotonic())

    def send(self, group, params, path="control"):
        """Queues a command; a newer one in the same group replaces it if it hasn't gone out yet."""
        with self._lock:
            self._pending[group] = (path, params)
            if group.startswith("set:"):
                self._sets.update({f"c.1.{k}": (str(v), math.inf) for k, v in params.items()})
        self._wake.set()

    def close(self):
        self._run = False
        self._wake.set()
        sid, self.sid = self.sid, None
        if sid:
            threading.Thread(target=lambda: self._quiet_get("close", {"s": sid}), daemon=True).start()

    def _quiet_get(self, path, params):
        try:
            self._get(path, params, timeout=1.0)
        except Exception:
            pass

    # ---------------- reading
    def snapshot(self):
        with self._lock:
            return dict(self.state)

    def value(self, key, default=None):
        with self._lock:
            return self.state.get(key, default)

    # position history, used by the worker, Homing and the stage code
    def latest(self, max_age=1.0):
        with self._lock:
            p = self.history[-1] if self.history else None
        return p if p and time.monotonic() - p.t <= max_age else None

    def at(self, t):
        """Reading closest to time t (for latency compensation)."""
        with self._lock:
            if not self.history:
                return None
            p = min(self.history, key=lambda h: abs(h.t - t))
        return p if abs(p.t - t) < 1.0 else None

    def settled(self, seconds=0.5, tol=0.05):
        """True when the camera hasn't moved for `seconds`."""
        now = time.monotonic()
        with self._lock:
            recent = [h for h in self.history if now - h.t <= seconds]
        if len(recent) < 3 or recent[0].t > now - seconds * 0.7:
            return False
        return all(max(getattr(h, a) for h in recent) - min(getattr(h, a) for h in recent) < tol for a in ("pan", "tilt", "hfov"))

    def status(self):
        p = self.latest()
        if p is None:
            return f"position: unavailable ({self.error or 'waiting'})"
        return f"position: pan {p.pan:+.2f}°  tilt {p.tilt:+.2f}°  view {p.hfov:.1f}°"


class CanonAPI(PTZBase):
    """Camera control over the Canon web API: what RCCA sends, plus preset speeds and every picture setting."""

    name = "Canon API"
    caps = frozenset({"exposure", "wb", "aperture", "preset_speed", "zoom_linked", "aim"})

    def __init__(self, client: CanonClient, zoom_linked=lambda: True):
        self.c = client
        self.zoom_linked = zoom_linked  # () -> bool. RCCA's "Control by zoom position": the camera slows pan/tilt when zoomed in
        self._pt = self._zoom = None  # last continuous commands sent; cleared whenever the camera moves another way

    def _lo(self, axis):
        return num(self.c.snapshot(), f"c.1.{axis}.speed.min", 10)

    def pan_tilt(self, pan, tilt):
        q = {}
        mode = "auto2" if self.zoom_linked() else "manual"
        for axis, v, pos, neg in (("pan", pan, "right", "left"), ("tilt", tilt, "up", "down")):
            if v == 0:
                q[axis] = "stop"
            else:
                q.update({axis: pos if v > 0 else neg, f"{axis}.speed.dir": pt_wire(v, self._lo(axis)), f"{axis}.speed.mode.dir": mode})
        if q != self._pt or "pt" in self.c.failed:  # held keys and tracking repeat the same command many times a second
            self._pt = q
            self.c.send("pt", q)

    def zoom(self, speed):
        if speed == 0:
            q = {"zoom": "stop"}
        else:
            d = self.c.snapshot()
            w = zoom_wire(speed, num(d, "c.1.zoom.speed.max", 15), num(d, "c.1.zoom.speed.min", 0))
            q = {"zoom": "tele" if speed > 0 else "wide", "zoom.speed": w}
        if q != self._zoom or "zoom" in self.c.failed:  # tracking calls this every frame; a repeat would only delay the next pan command
            self._zoom = q
            self.c.send("zoom", q)

    # focus / autofocus words are unconfirmed on the CR-N300 (RCCA's code only showed focus.action=one_shot)
    def focus(self, speed):
        self.c.send("focus", {"focus": "stop" if speed == 0 else ("far" if speed > 0 else "near")})

    def autofocus(self, on=True):
        self.c.send("focus", {"focus": "auto" if on else "manual"})

    def one_push_af(self):
        self.c.send("focus", {"focus.action": "one_shot"})

    def aim(self, pan, tilt):
        """Absolute move: c.1.pan / c.1.tilt are 1/100 degree, the same units the position is read in."""
        d = self.c.snapshot()
        q = {"pan": int(round(pan * 100)), "tilt": int(round(tilt * 100))}
        for axis in ("pan", "tilt"):  # stay inside the camera's range when it reports one
            q[axis] = max(num(d, f"c.1.{axis}.min", q[axis]), min(num(d, f"c.1.{axis}.max", q[axis]), q[axis]))
        self._pt = self._zoom = None  # the next continuous move must go out even if it equals the last one
        self.c.send("pt", q)

    def home(self):
        self.recall_preset(1)  # RCCA's Home is preset 1

    def stop(self):
        self._pt = self._zoom = None
        self.c.send("pt", {"pan": "stop", "tilt": "stop"})
        self.c.send("zoom", {"zoom": "stop"})

    def recall_preset(self, n, speed=None, secs=None):
        """speed: camera units (p.ptzspeed.min..max). secs: arrive in this time instead. Neither: the saved speed."""
        self._pt = self._zoom = None  # the preset move replaces any continuous move; the next one must go out
        q = {"p": n}
        if secs is not None:
            lo, hi = int(float(self.c.value("p.ptztime.min", 2000))), int(float(self.c.value("p.ptztime.max", 99000)))
            q["p.ptztime"] = int(min(max(secs * 1000, lo), hi))
        elif speed is not None:
            q["p.ptzspeed"] = int(speed)
        elif "on" in self.c.value("p.ptzspeed.saved.list", ""):
            q["p.ptzspeed.saved"] = "on"
        self.c.send("preset", q)

    def store_preset(self, n, name=None, speed=None):
        # shortcut: the camera stored exp/wb as disabled with the short names and has cp/is too, so send both spellings
        # (short and content.<x>); verify on the camera (store spare preset 90, read back p.90.content.*), then drop the unused one.
        q = {"p": n, "thumbnail": "enabled"}
        for k in ("ptz", "focus", "exp", "wb", "cp", "is"):
            q[k] = q[f"content.{k}"] = "enabled"
        q["name"] = name if name is not None else self.c.value(f"p.{n}.name.utf8", f"Preset {n}")
        if speed is not None:
            q["ptz.speed"] = int(speed)
        self.c.send(f"store{n}", q, path="preset/set")

    def set(self, key, value):
        """Any picture or camera setting by its control name (e.g. "me.brightness", "wb", "ac")."""
        self.c.send(f"set:{key}", {key: value})

    def close(self):
        self.stop()
        time.sleep(0.15)  # let the stop go out before the session closes
        self.c.close()

    def status(self):
        if self.c.error or self.c.session_error:
            return f"Canon API {self.c.host}: {self.c.error or self.c.session_error}"
        return f"Canon API {self.c.host}: {'session open' if self.c.sid else 'connecting…'}"
