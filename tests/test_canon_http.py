"""Canon web API client against a fake camera (stdlib HTTP server, no hardware): session, parsing, newest-write-wins,
RCCA speed maths, preset recall and store queries, picture writes, and close.

    .venv/bin/python -m tests.test_canon_http
"""
import http.server
import sys
import threading
import time
import urllib.parse

from ptztracker import canon_http as ch
from ptztracker import motion

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


INFO = {
    "c.1.pan": "1250", "c.1.tilt": "-300", "c.1.zoom": "6000",
    "c.1.pan.speed.min": "12", "c.1.tilt.speed.min": "12", "c.1.zoom.speed.max": "15", "c.1.zoom.speed.min": "0",
    "p.1.name.utf8": "Pulpit", "p.2.name.utf8": "Choir", "p.ptzspeed.min": "1", "p.ptzspeed.max": "100",
    "p.ptzspeed.saved.list": "on,off", "c.1.me.brightness": "0", "c.1.me.brightness.min": "-12", "c.1.me.brightness.max": "12",
    "c.1.me.gain": "40", "c.1.me.gain.min": "0", "c.1.me.gain.max": "360",
}  # fmt: skip


class Camera(http.server.BaseHTTPRequestHandler):
    requests = []  # (path, params)
    slow_control = 0.0
    fail_stops = 0
    protocol_version = "HTTP/1.1"  # keeps connections open, as the camera does
    ports = set()  # client ports seen: one per TCP connection
    auth = None  # "basic" / "digest": open and control need a login, as on the real camera (info doesn't)
    auth_seen = []  # Authorization headers received on open / control
    guest = False  # like the CR-N300: open without a priority works without a login
    diffs = False  # like the CR-N300: with a session, info after the first read sends only what changed
    full_sent = set()  # sessions that have had their full info list
    once = {}  # like the CR-N300: a change goes once to whichever info read comes next, whatever it asked for
    ignores = set()  # picture keys the camera answers OK for but doesn't change
    fail_sets = False  # picture changes get an error instead of an answer
    lag = 0.0  # seconds before a picture change shows in the info list
    preset = {}  # picture values a preset recall brings back; like our own changes, never reported to our session

    def do_GET(self):
        Camera.ports.add(self.client_address[1])
        u = urllib.parse.urlparse(self.path)
        path = u.path.split("/-wvhttp-01-/", 1)[-1]
        q = dict(urllib.parse.parse_qsl(u.query))
        Camera.requests.append((path, q))
        guest = Camera.guest and (path == "control" or q.get("s.priority", "0") == "0")
        if Camera.auth and path in ("open", "control") and not guest:
            got = self.headers.get("Authorization", "")
            Camera.auth_seen.append(got)
            if not got.lower().startswith(Camera.auth):
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="cam"' if Camera.auth == "basic" else 'Digest realm="cam", nonce="n1", qop="auth"')
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
        if path == "open":
            body = "s=abc123\ns.authority.control:=enabled\n"
        elif path == "info":
            items = q["item"].split(",") if "item" in q else INFO
            if Camera.diffs and "s" in q and "item" not in q:
                items = ["c.1.pan"] if q["s"] in Camera.full_sent else INFO
                Camera.full_sent.add(q["s"])
            if Camera.diffs and "s" in q:
                items = [k for k in items if k not in ("c.1.pan", "c.1.tilt", "c.1.zoom")]  # a still camera leaves them out
            body = "".join(f"{k}:={INFO[k]}\n" for k in items if k in INFO)
            if "s" in q and Camera.once:
                body += "".join(f"{k}:={v}\n" for k, v in Camera.once.items())
                Camera.once = {}
        elif path == "control" and q.get("pan") == "stop" and Camera.fail_stops > 0:
            Camera.fail_stops -= 1  # a stop that doesn't get through
            self.send_error(500)
            return
        elif path == "control" and Camera.fail_sets and "me.gain" in q:
            self.send_error(500)
            return
        elif path in ("control", "preset/set", "close"):
            time.sleep(Camera.slow_control)
            new = Camera.preset if "p" in q else {f"c.1.{k}": v for k, v in q.items() if k not in Camera.ignores}
            new = {k: v for k, v in new.items() if path == "control" and k in INFO and k not in ("c.1.pan", "c.1.tilt", "c.1.zoom")}
            threading.Timer(Camera.lag, INFO.update, [new]).start() if Camera.lag else INFO.update(new)
            body = "OK\n"
        else:
            self.send_error(404)
            return
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def wait(cond, secs=3.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def sent(path="control"):
    return [q for p, q in Camera.requests if p == path]


def main():
    check("parse takes :=, == and =", ch.parse("a:=1\nb==2\nc=3\nnoise\n") == {"a": "1", "b": "2", "c": "3"})
    check("pan/tilt step 1 sends the camera minimum", ch.pt_wire(motion.PT_STEP1, 12) == 12)
    check("pan/tilt steps 2..16 match RCCA floor(5000*(L-1)/15)",
          all(ch.pt_wire((L - 1) / 15, 12) == max(12, (5000 * (L - 1)) // 15) for L in range(2, 17)))  # fmt: skip
    check("pan/tilt never goes past 5000", ch.pt_wire(1.7, 12) == 5000)
    check("zoom 50 % of max 15 is 7 (floor of 7.5)", ch.zoom_wire(0.5, 15) == 7)
    check("zoom 100 % is the max", ch.zoom_wire(1.0, 15) == 15)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Camera)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    host = f"127.0.0.1:{srv.server_address[1]}"
    states = []
    c = ch.CanonClient(host, interval=0.02, on_state=states.append)
    cam = ch.CanonAPI(c)

    check("reads the position", wait(lambda: c.latest() is not None) and c.latest().pan == 12.5 and c.latest().hfov == 60.0)
    check("reads the whole info list and reports it", wait(lambda: states) and states[0]["p.1.name.utf8"] == "Pulpit")
    check("no session is opened just to read", not sent("open"))

    cam.pan_tilt(-(8 - 1) / 15, 0)
    check("a command opens the session first", wait(lambda: sent()) and sent("open"))
    q = sent()[-1]
    check("pan left at RCCA step 8 with zoom-linked speed",
          q.get("pan") == "left" and q.get("pan.speed.dir") == str(5000 * 7 // 15) and q.get("pan.speed.mode.dir") == "auto2"
          and q.get("tilt") == "stop" and q.get("s") == "abc123", q)  # fmt: skip

    Camera.requests.clear()
    Camera.slow_control = 0.2  # the camera is busy, so commands pile up
    for v in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6):
        cam.zoom(v)
        time.sleep(0.03)
    Camera.slow_control = 0.0
    check("a burst of zoom changes ends on the newest", wait(lambda: sent() and sent()[-1].get("zoom.speed") == "9"), sent())
    check("and skips the stale ones in between", len(sent()) < 6, len(sent()))

    Camera.requests.clear()
    cam.recall_preset(3, speed=40)
    check("recall at a set speed", wait(lambda: sent()) and sent()[-1] == {"p": "3", "p.ptzspeed": "40", "s": "abc123"}, sent())
    Camera.requests.clear()
    cam.recall_preset(2)
    check("recall at the preset's saved speed", wait(lambda: sent()) and sent()[-1].get("p.ptzspeed.saved") == "on", sent())
    Camera.requests.clear()
    cam.recall_preset(4, secs=1)
    check("timed recall, clamped to the 2 s minimum", wait(lambda: sent()) and sent()[-1].get("p.ptztime") == "2000", sent())
    Camera.requests.clear()
    cam.store_preset(2, speed=25)
    q = wait(lambda: sent("preset/set")) and sent("preset/set")[-1]
    check("store keeps the camera's name and sends the speed", q and q["name"] == "Choir" and q["ptz.speed"] == "25", q)
    check("store enables every content part", q and all(q[k] == q["content." + k] == "enabled" for k in ("ptz", "focus", "exp", "wb", "cp", "is")), q)
    Camera.requests.clear()
    cam.set("me.brightness", 4)
    check("picture write by control name", wait(lambda: sent()) and sent()[-1].get("me.brightness") == "4", sent())
    Camera.requests.clear()
    cam.aim(-12.345, 5.5)
    check("aim sends absolute pan / tilt in 1/100 degree", wait(lambda: sent()) and sent()[-1].get("pan") == "-1234" and sent()[-1].get("tilt") == "550", sent())
    check("polls and commands reuse kept-open connections", len(Camera.ports) <= 3, len(Camera.ports))
    Camera.requests.clear()
    for _ in range(5):  # tracking: one call per video frame
        cam.zoom(0)
        time.sleep(0.03)
    time.sleep(0.2)
    check("a repeated zoom command goes out once", sum(q.get("zoom") == "stop" for q in sent()) == 1, sent())

    cam.pan_tilt(0.5, 0)
    wait(lambda: any(q.get("pan") == "right" for q in sent()))
    Camera.requests.clear()
    Camera.fail_stops = 1
    cam.pan_tilt(0, 0)
    check("a stop that fails is sent again at once", wait(lambda: len([q for q in sent() if q.get("pan") == "stop"]) == 2), sent())
    cam.pan_tilt(0.5, 0)
    wait(lambda: any(q.get("pan") == "right" for q in sent()))
    Camera.requests.clear()
    Camera.fail_stops = 2
    cam.pan_tilt(0, 0)
    wait(lambda: len(sent()) == 2)
    cam.pan_tilt(0, 0)  # e.g. the next tracking frame: not skipped as a repeat, since the last stop never arrived
    check("after a lost stop the next stop is not deduped", wait(lambda: len([q for q in sent() if q.get("pan") == "stop"]) == 3), sent())
    Camera.fail_stops = 0

    Camera.requests.clear()
    cam.close()
    check("close stops the camera and ends the session",
          wait(lambda: sent("close")) and any(q.get("pan") == "stop" for q in sent()) and sent("close")[0].get("s") == "abc123")  # fmt: skip
    n = len(Camera.requests)
    time.sleep(0.2)
    check("and the poll thread stops", len(Camera.requests) <= n + 1, len(Camera.requests) - n)

    # logins: the password goes out only when the camera asks, and only the way it asks
    import base64

    for kind in ("digest", "basic"):
        Camera.auth, Camera.auth_seen = kind, []
        Camera.requests.clear()
        c2 = ch.CanonClient(host, "admin", "secret", interval=0.05)
        ch.CanonAPI(c2).pan_tilt(0.5, 0)
        check(f"{kind} login: the command gets through", wait(lambda: any(q.get("pan") == "right" for q in sent())), sent())
        clear = "Basic " + base64.b64encode(b"admin:secret").decode()
        check(f"{kind} login: first request carries no password", Camera.auth_seen[:1] == [""], Camera.auth_seen[:2])
        if kind == "digest":
            check("digest login: the password is never sent in clear", clear not in Camera.auth_seen, Camera.auth_seen)
        c2.close()
        time.sleep(0.4)  # its closing stop / close must land before the next case resets the counters

    Camera.auth, Camera.auth_seen = "basic", []
    Camera.requests.clear()
    c3 = ch.CanonClient(host, interval=0.05)  # no login set, camera wants one
    cam3 = ch.CanonAPI(c3)
    for v in (0.2, 0.4, 0.6, 0.8):
        cam3.pan_tilt(v, 0)
        time.sleep(0.15)
    check("a refused session isn't retried before every command", len(sent("open")) == 2, sent("open"))  # priority 40, then guest
    check("and the status says the login is missing", "login" in cam3.status(), cam3.status())
    c3.close()
    time.sleep(0.4)

    Camera.guest = True  # the real CR-N300: priority needs a login, a guest session doesn't
    Camera.requests.clear()
    c4 = ch.CanonClient(host, interval=0.05)
    ch.CanonAPI(c4).pan_tilt(0.5, 0)
    check("no login: falls back to a guest session and the command gets through", wait(lambda: any(q.get("pan") == "right" for q in sent())), sent())
    check("the guest open asks for no priority", sent("open")[-1:] == [{}], sent("open"))
    check("and the session is open, with no login error", wait(lambda: c4.sid == "abc123" and not c4.session_error), (c4.sid, c4.session_error))
    c4.close()
    time.sleep(0.4)
    Camera.auth, Camera.guest = None, False

    Camera.diffs = True
    states5 = []
    c5 = ch.CanonClient(host, interval=0.02, on_state=states5.append)
    c5.FULL_EVERY = 0.05
    ch.CanonAPI(c5).pan_tilt(0.5, 0)  # opens the session; later info reads are diffs
    wait(lambda: c5.sid)
    n = len(states5)
    check("with a session the camera sends only changes, and the picture ranges stay",
          wait(lambda: len(states5) > n + 3) and states5[-1].get("c.1.me.brightness.max") == "12"
          and states5[-1].get("p.2.name.utf8") == "Choir", states5[-1] if states5 else None)  # fmt: skip

    # the camera moves, and the full poll (not the position poll) is the read that gets the change
    c5.interval = 1.0  # the position poll waits; the full poll comes first
    c5.FULL_EVERY = 0.0
    time.sleep(1.1)
    INFO.update({"c.1.pan": "-2000", "c.1.zoom": "3000"})
    Camera.once = {"c.1.pan": "-2000", "c.1.zoom": "3000"}
    check("a move reported to the full poll still updates the position",
          wait(lambda: c5.latest(5.0) is not None and c5.latest(5.0).pan == -20.0 and c5.latest(5.0).hfov == 30.0),
          c5.latest(5.0))  # fmt: skip
    c5.close()
    time.sleep(0.4)

    # picture values: what the app shows is what the camera has, not what the app asked for
    gain = "c.1.me.gain"
    states6 = []
    kept = []
    c6 = ch.CanonClient(host, interval=0.02, on_state=states6.append, on_kept=lambda k, v: kept.append((k, v)))
    c6.FULL_EVERY = 0.1
    cam6 = ch.CanonAPI(c6)
    cam6.pan_tilt(0.5, 0)  # opens the session
    wait(lambda: c6.sid and c6.value(gain) == "40")
    Camera.lag = 0.3  # the camera takes a moment to show the change
    n = len(states6)
    cam6.set("me.gain", 80)
    wait(lambda: any(d[gain] == "80" for d in states6[n:]))
    time.sleep(1.5)
    seen = [d[gain] for d in states6[n:]]
    check("a gain change shows at once and doesn't jump back meanwhile", "80" in seen and "40" not in seen[seen.index("80"):] and seen[-1] == "80", seen)
    Camera.lag = 0.0
    Camera.slow_control = 0.4  # a slow camera, the + key pressed again while the last change is still on its way
    n = len(states6)
    cam6.set("me.gain", 90)
    time.sleep(0.1)
    cam6.set("me.gain", 100)
    time.sleep(1.5)
    seen = [d[gain] for d in states6[n + 1:]]
    check("changes still on their way are not undone on screen", "80" not in seen and seen[-1] == "100", seen)
    Camera.slow_control = 0.0
    c6.COMMAND_TIMEOUT = 3.0
    Camera.slow_control = 1.6  # longer than SETTLE: not judged before it has got through
    n = len(states6)
    cam6.set("me.gain", 120)
    time.sleep(0.1)
    Camera.slow_control = 0.0
    wait(lambda: INFO[gain] == "120")
    time.sleep(1.2)
    seen = [d[gain] for d in states6[n + 1:]]
    check("a very slow answer: the change stays on screen", set(seen) == {"120"}, seen)
    check("changes the camera took are not reported as refused", not kept, kept)
    INFO[gain] = "100"
    wait(lambda: states6[-1][gain] == "100")
    Camera.ignores = {"me.gain"}
    cam6.set("me.gain", 150)
    check("a change the camera answers OK to but ignores: the app goes back to the camera's value",
          wait(lambda: states6[-1][gain] == "150") and wait(lambda: states6[-1][gain] == "100"), states6[-1][gain])  # fmt: skip
    check("and it is reported once, with the camera's value", kept == [("me.gain", "100")], kept)
    Camera.ignores = set()
    kept.clear()
    Camera.fail_sets = True
    cam6.set("me.gain", 150)
    check("a change that gets lost: back to the camera's value and reported", wait(lambda: kept == [("me.gain", "100")]) and states6[-1][gain] == "100", (kept, states6[-1][gain]))
    Camera.fail_sets = False
    cam6.set("me.gain", 150)
    wait(lambda: INFO[gain] == "150")
    time.sleep(1.2)
    Camera.preset = {gain: "40"}
    cam6.recall_preset(2)
    check("a preset that brings its own gain back: the app follows", wait(lambda: states6[-1][gain] == "40"), states6[-1][gain])
    c6.close()
    Camera.diffs = False
    time.sleep(0.2)
    srv.shutdown()

    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
