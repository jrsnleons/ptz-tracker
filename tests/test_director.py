"""Auto director: part names, plans, the switching state machine, audio cues, ProPresenter parsing, GoStream cut.

No camera, switcher or ProPresenter needed: fakes run on 127.0.0.1.
    .venv/bin/python -m tests.test_director
"""
import json
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np

from ptztracker import director, gostream
from ptztracker.director import Director, part_type

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


SONG = [
    {"name": "Verse 1", "slides": ["line a", "line b"]},
    {"name": "Chorus", "slides": ["chorus a", "chorus b"]},
    {"name": "Guitar Solo", "slides": [""]},
    {"name": "Verse 2", "slides": ["line c", "", "line d"]},
]
DEFAULTS = dict(director.DEFAULT_SHOTS, verse=1, chorus="wide", solo=2, instrumental=3)


def parts_and_plans():
    check("Pre-Chorus is not Chorus", part_type("Pre-Chorus 2") == "prechorus")
    check("Chorus 2", part_type("Chorus 2") == "chorus")
    check("Guitar Solo", part_type("Guitar Solo") == "solo")
    check("Interlude", part_type("Interlude") == "instrumental")
    check("unknown name", part_type("Ending Vamp") == "tag" and part_type("Announcements") == "other")

    flat = director.flatten(SONG)
    check("flatten keeps ProPresenter order", [f[2] for f in flat][:3] == ["line a", "line b", "chorus a"])
    check("first slide cues its part", director.cue_at(flat, {}, DEFAULTS, 0, None) == 1)
    check("same part, next line: no switch", director.cue_at(flat, {}, DEFAULTS, 1, 0) is None)
    check("new part cues", director.cue_at(flat, {}, DEFAULTS, 2, 1) == "wide")
    check("jump into the middle of a part still cues it", director.cue_at(flat, {}, DEFAULTS, 3, 0) == "wide")
    check("solo group -> solo shot", director.cue_at(flat, {}, DEFAULTS, 4, 3) == 2)
    check("blank slide mid-part -> instrumental", director.cue_at(flat, {}, DEFAULTS, 6, 5) == 3)
    check("same slide twice: no switch from blank->blank", director.cue_at(flat, {}, DEFAULTS, 6, 6) is None)
    plan = {"parts": {"Chorus": 4}, "slides": {"1": 2, "5": "hold"}}
    check("plan part beats default", director.cue_at(flat, plan, DEFAULTS, 2, 1) == 4)
    check("slide override inside a part", director.cue_at(flat, plan, DEFAULTS, 1, 0) == 2)
    check("hold = no switch", director.cue_at(flat, plan, DEFAULTS, 5, 4) is None)
    check("out of range index", director.cue_at(flat, {}, DEFAULTS, 99, 0) is None)

    seq, warn = director.plan_sequence(SONG, {}, DEFAULTS, lambda n: {1: "Leader", 2: "Guitar", 3: "Keys"}.get(n, ""))
    shots = [s for _, _, s in seq]
    check("sequence", shots == [1, "wide", 2, 1, 3], shots)
    check("PTZ->PTZ not warned (it glides)", not any("→" in w for w in warn), warn)
    _, warn = director.plan_sequence(SONG, {"parts": {"Chorus": 7}}, DEFAULTS, lambda n: "x" if n != 7 else "")
    check("unnamed preset warned", any("preset 7 has no name" in w for w in warn), warn)


def state_machine():
    d = Director(2, 3, DEFAULTS)
    d.cue(1, 0.0)
    a = d.tick(0.0)
    check("unknown program: wide first, PTZ not moved", a == [("cut", 2)], a)
    check("no recall during the dissolve", d.tick(1.0) == [])
    a = d.tick(1.6)
    check("recall once wide is fully on", a == [("preset", 1)], a)
    check("wait while the camera moves", d.tick(2.0, settled=False) == [])
    check("min gap holds the cut", d.tick(3.0, settled=True) == [])
    a = d.tick(4.1, settled=True)
    check("cut to PTZ once settled and gap passed", a == [("cut", 3)], a)
    check("on air is PTZ 1", d.on_air == 1 and d.want is None)

    d.cue(2, 10.0)  # solo while PTZ is on air
    a = d.tick(10.0)
    check("PTZ on air + new preset: slow glide on air, no cut", a == [("glide", 2)], a)
    moves = [x for t in np.arange(10.1, 20, 0.1) for x in d.tick(t, settled=True)]
    check("nothing more after the glide", moves == [] and d.on_air == 2, moves)

    d.cue("wide", 30.0)
    d.cue(1, 30.5)
    a = d.tick(30.5)
    check("newest cue wins", a == [("glide", 1)], a)
    d.cue(2, 31.0)
    check("glide waits for the min gap", d.tick(31.0) == [] and d.tick(34.6) == [("glide", 2)])
    d.cue(1, 40.0, secs=12)
    check("glide keeps the cue's move time", d.tick(40.0) == [("glide", 1)] and d.glide_secs == 12, d.glide_secs)

    flat = director.flatten(SONG)
    plan = {"secs": 8, "part_secs": {flat[1][1]: 6}, "slide_secs": {"2": 3}}
    got = [director.move_secs(flat, plan, i, 5) for i in (0, 1, 2)] + [director.move_secs(flat, {}, 0, 5)]
    want = [6 if flat[0][1] == flat[1][1] else 8, 6, 3, 5]
    check("move time: slide > part > song > setup", got == want, (got, want, flat[:3]))

    plans = {"S1": {"parts": {"Verse": 1}, "slides": {"3": 2}}, "S1/A2": {"parts": {"Verse": 4}}}
    check("old song plan feeds an arrangement: parts kept, slides dropped",
          director.plan_for(plans, "S1/A1") == {"parts": {"Verse": 1}})
    check("arrangement's own plan wins", director.plan_for(plans, "S1/A2") == {"parts": {"Verse": 4}})
    check("no plan -> empty", director.plan_for(plans, "S9/A1") == {})

    d = Director(2, 3, DEFAULTS)
    d.cue(1, 0.0)
    d.tick(0.0)
    d.tick(2.0)
    check("no position readings: wait by time", d.tick(4.5) == [] and d.tick(5.1) == [("cut", 3)])

    check("move parsed", director.parse_move(director.move(14, 15, 20)) == (14, 15, 20))
    check("not a move", director.parse_move("wide") is None and director.parse_move(3) is None and director.parse_move("a>b/c") is None)
    check("move name", director.shot_name("14>15/20", lambda n: {14: "Left"}.get(n, "")) == "PTZ 14 Left → 15 (20 s)",
          director.shot_name("14>15/20", lambda n: {14: "Left"}.get(n, "")))
    d = Director(2, 3, DEFAULTS)
    d.on_air, d.last_switch = "wide", -10.0
    d.cue("14>15/20", 0.0)
    check("move: start preset off air", d.tick(0.0) == [("preset", 14)])
    a = d.tick(1.5, settled=True)
    check("move: cut, then glide to the end", a == [("cut", 3), ("glide", 15)] and d.glide_secs == 20, a)
    check("move: on air is the move, tally live", d.on_air == "14>15/20" and director.tally(d) == "live")
    check("move: nothing more", [x for t in np.arange(1.6, 30, 0.5) for x in d.tick(t, settled=True)] == [])
    d.cue("6>7/15", 40.0)
    check("move while PTZ on air: wide first", d.tick(40.0) == [("cut", 2)])
    check("then start preset", d.tick(41.6) == [("preset", 6)])
    check("then cut + glide", d.tick(44.1, settled=True) == [("cut", 3), ("glide", 7)])
    d.cue(1, 60.0, secs=5)
    check("preset after a move glides", d.tick(60.0) == [("glide", 1)] and d.glide_secs == 5)
    _, warn = director.plan_sequence(SONG, {"parts": {"Chorus": "14>15/20"}}, DEFAULTS, lambda n: "" if n == 15 else "x")
    check("move end preset with no name warned", any("preset 15 has no name" in w for w in warn), warn)

    d = Director(2, 3, DEFAULTS)
    d.cue(None, 0.0)  # ProPresenter slide change with no switch
    d.audio_cue("change", 5.0)
    check("audio ignored while ProPresenter is driving", d.want is None)
    d.audio_cue("quiet", 40.0)
    check("audio quiet -> instrumental shot", d.want == 3)
    d.on_air = "wide"
    d.audio_cue("change", 80.0)
    check("audio change from wide -> verse shot", d.want == 1)
    d.cue("hold", 90.0)
    check("hold cue keeps the wanted shot", d.want == 1)


def audio():
    rate = 16000
    rng = np.random.default_rng(1)

    def tone(sec, f, amp):
        t = np.arange(int(rate * sec)) / rate
        return (amp * np.sin(2 * np.pi * f * t) + amp * 0.05 * rng.standard_normal(len(t))).astype(np.float32)

    cues = director.AudioCues(rate)
    cues.feed(tone(20, 220, 0.3))
    check("steady music: no cue", cues.poll() is None)
    cues.feed(tone(10, 3000, 0.3))
    check("new sound -> change", cues.poll() == "change")
    cues = director.AudioCues(rate)
    cues.feed(tone(25, 220, 0.3))
    cues.feed(tone(8, 220, 0.02))
    check("drops quiet -> quiet", "quiet" in [cues.poll(), cues.poll()])
    cues = director.AudioCues(rate)
    cues.feed((np.zeros(rate * 20)).astype(np.int16))
    cues.feed(tone(10, 3000, 0.0001))
    check("silence between songs: no cues", cues.poll() is None)


class FakePP(BaseHTTPRequestHandler):
    routes = {
        "/v1/libraries": [{"id": {"uuid": "L1", "name": "Default", "index": 0}}],
        "/v1/library/L1": {"updateType": "all", "items": [{"uuid": "S2", "name": "Way Maker", "index": 1}, {"uuid": "S1", "name": "Amazing Grace", "index": 0}]},
        "/v1/presentation/S1": {"presentation": {"id": {"uuid": "S1", "name": "Amazing Grace", "index": 0},
                                                 "groups": [{"name": "Verse 1", "uuid": "G1", "color": {}, "slides": [{"text": "a"}, {"text": "b"}]},
                                                            {"name": "Chorus", "uuid": "G2", "slides": [{"text": "c"}]}],
                                                 "arrangements": [{"id": {"uuid": "A1", "name": "Sunday"}, "groups": ["G2", "G1", "G2"]}]}},
        "/v1/presentation/slide_index": {"presentation_index": {"index": 1, "presentation_id": {"uuid": "S1", "name": "Amazing Grace", "index": 0}}},
        "/v1/playlist/active": {"presentation": {"playlist": {"uuid": "P1", "name": "English Service", "index": 0},
                                                 "playlist_item": {"presentation_info": {"presentation_uuid": "S1", "arrangement_uuid": "A1"}}}},
        "/v1/playlist/P1": {"items": [{"id": {"uuid": "H", "name": "WORSHIP"}, "type": "header"},
                                      {"id": {"uuid": "I2", "name": "Way Maker"}, "type": "presentation", "presentation_info": {"presentation_uuid": "S2", "arrangement_uuid": ""}},
                                      {"id": {"uuid": "I1", "name": "Amazing Grace"}, "type": "presentation", "presentation_info": {"presentation_uuid": "S1", "arrangement_uuid": "A1"}}]},
    }  # fmt: skip

    def do_GET(self):
        body = self.routes.get(self.path)
        self.send_response(200 if body is not None else 404)
        self.end_headers()
        if body is not None:
            self.wfile.write(json.dumps(body).encode())

    def log_message(self, *a):
        pass


def propresenter():
    srv = HTTPServer(("127.0.0.1", 0), FakePP)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    pp = director.ProPresenter(f"127.0.0.1:{srv.server_port}")
    check("library across libraries, sorted", pp.library() == [("S1", "Amazing Grace", ""), ("S2", "Way Maker", "")])
    check("presentation parts", pp.presentation("S1") == ("Amazing Grace", [{"name": "Verse 1", "slides": ["a", "b"]}, {"name": "Chorus", "slides": ["c"]}]))
    got = [g["name"] for g in pp.presentation("S1", "A1")[1]]
    check("arrangement order, repeats included", got == ["Chorus", "Verse 1", "Chorus"], got)
    check("arrangement by name too", [g["name"] for g in pp.presentation("S1", "Sunday")[1]] == got)
    check("live arrangement from the playlist item", pp.live_arrangement("S1") == "A1" and pp.live_arrangement("S2") is None)
    check("missing presentation -> None", pp.presentation("nope") is None)
    check("slide index", pp.slide_index() == ("S1", "Amazing Grace", 1))
    check("active playlist in order, headers skipped",
          pp.playlist() == ("English Service", [("S2", "Way Maker", ""), ("S1", "Amazing Grace", "A1")]))
    got = []
    w = director.ProPresenterWatch(f"127.0.0.1:{srv.server_port}", lambda *a: got.append(a), interval=0.05)
    w.start()
    threading.Event().wait(0.5)
    check("watch reports a change once, keyed and ordered by the live arrangement",
          len(got) == 1 and got[0][:4] == ("S1/A1", "Amazing Grace", 1, None) and got[0][4][0]["name"] == "Chorus", got)
    # the operator adds a slide during the service and goes to it: the song is read again, not served from the cache
    FakePP.routes["/v1/presentation/S1"]["presentation"]["groups"][0]["slides"].append({"text": "c"})
    FakePP.routes["/v1/presentation/slide_index"]["presentation_index"]["index"] = 4
    threading.Event().wait(0.4)
    w.stop()
    check("an edited song is read again", len(got) == 2 and got[1][4][1]["slides"] == ["a", "b", "c"], got[1:] if len(got) > 1 else got)
    srv.shutdown()
    check("no ProPresenter -> None, no exception", director.ProPresenter("127.0.0.1:1").slide_index() is None)


def gostream_cut():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    gostream.PORT = srv.getsockname()[1]
    got = []

    def accept():
        c, _ = srv.accept()
        with c:
            while d := c.recv(4096):
                got.append(d)

    t = threading.Thread(target=accept)
    t.start()
    gostream.cut_to("127.0.0.1", 3)
    t.join(3)
    want = gostream.packet("pvwIndex", [2]) + gostream.packet("autoTransition")
    check("cut_to: input 3 -> preview index 2, then AUTO", b"".join(got) == want)


def tally_states():
    check("no director: no tally", director.tally(None) is None)
    d = Director()
    check("before the first switch the PTZ may be on air", director.tally(d) == "maybe")
    d.on_air = "wide"
    check("wide camera on program: no tally", director.tally(d) is None)
    d.on_air = 3
    check("PTZ preset on program: live", director.tally(d) == "live")


def planner_notes():
    song = [{"name": "Verse", "slides": ["v"]}, {"name": "Interlude", "slides": [""]},
            {"name": "Chorus", "slides": ["c"]}, {"name": "Interlude", "slides": ["", ""]}]  # fmt: skip
    flat = director.flatten(song)
    check("each occurrence has its own key", [f[3] for f in flat] == ["Verse#1", "Interlude#1", "Chorus#1", "Interlude#2", "Interlude#2"])
    old = {"parts": {"Interlude": 5, "Gone": 9}, "part_secs": {"Interlude": 7}}
    check("old per-name plan still applies to every occurrence",
          director.cue_at(flat, old, DEFAULTS, 1, 0) == 5 and director.cue_at(flat, old, DEFAULTS, 3, 2) == 5)
    director.split_parts(old, song)
    check("split keeps every value, per occurrence",
          old == {"parts": {"Interlude#1": 5, "Interlude#2": 5, "Gone": 9}, "part_secs": {"Interlude#1": 7, "Interlude#2": 7}}, old)
    old["parts"]["Interlude#2"] = 6
    check("one occurrence changes alone",
          director.cue_at(flat, old, DEFAULTS, 1, 0) == 5 and director.cue_at(flat, old, DEFAULTS, 3, 2) == 6)

    plan = {"part_gain": {"Interlude#2": 12}, "slide_gain": {"0": 9}}
    check("gain: slide, then part, else camera's",
          [director.gain_at(flat, plan, i) for i in range(5)] == [9, None, None, 12, 12])

    seq, _ = director.plan_sequence(song, {"parts": {"Verse#1": "4>5/10", "Interlude#1": 5, "Chorus#1": 5}}, DEFAULTS)
    check("PTZ -> same preset: not a switch", [s for _, _, s in seq] == ["4>5/10", 3], seq)

    d = Director(2, 3, DEFAULTS)
    d.on_air, d.ptz_at, d.last_switch = 5, 5, 0.0
    d.cue(5, 10.0)
    check("same preset already on air: nothing sent", d.tick(10.0) == [] and d.want is None)
    d.on_air = "14>5/10"
    d.cue(5, 20.0)
    check("move ended on that preset: nothing sent", d.tick(20.0) == [] and d.on_air == 5)

    check("zoom out parsed", director.parse_zoom(director.zoom_out(5, 20)) == (5, 20) and director.parse_zoom("5>6/2") is None)
    check("zoom out name", director.shot_name("5~20") == "PTZ 5, zoom out (20 s)", director.shot_name("5~20"))
    d.cue("5~20", 30.0)
    check("zoom out from the preset on air: no recall", d.tick(30.0) == [("zoomout", 20)] and d.ptz_at is None)
    d.cue(5, 40.0, secs=8)
    check("back to the preset after a zoom out glides in", d.tick(40.0) == [("glide", 5)])
    d = Director(2, 3, DEFAULTS)
    d.on_air, d.last_switch = "wide", -10.0
    d.cue("7~15", 0.0)
    check("zoom out from wide: preset off air", d.tick(0.0) == [("preset", 7)])
    check("then cut and zoom out", d.tick(1.5, settled=True) == [("cut", 3), ("zoomout", 15)])

    # live service notes
    d = Director(2, 3, DEFAULTS)
    d.on_air, d.last_switch = "wide", -10.0
    d.cue(4, 0.0)
    check("recall", d.tick(0.0) == [("preset", 4)])
    check("cut once the readout is still, without waiting for the whole move", d.tick(1.2, settled=True) == [("cut", 3)])

    d = Director(2, 3, DEFAULTS)
    d.on_air, d.last_switch = "wide", -10.0
    d.cue("wide", 0.0, next_shot="9>10/20")
    check("pre-roll: next slide's start preset, while wide is on", d.tick(0.0) == [("preset", 9)])
    check("pre-roll once", d.tick(0.5, settled=False) == [] and d.tick(2.0, settled=True) == [])
    d.cue("9>10/20", 5.0)
    check("cue slide: cut at once, then glide", d.tick(5.0, settled=True) == [("cut", 3), ("glide", 10)])
    d.cue("wide", 20.0, next_shot=6)
    check("no pre-roll while the PTZ is on program", d.tick(20.0) == [("cut", 2)] and d.tick(20.5) == [])
    check("pre-roll after the dissolve", d.tick(21.6) == [("preset", 6)])
    seen = []
    d2 = Director(2, 3, DEFAULTS)
    d2.cue = lambda shot, now, secs=None, next_shot=None, new_song=False: seen.append((shot, next_shot))
    director.slide_cue(d2, {}, "K", SONG, 1, 0, 0.0)
    check("slide cue tells the next slide's shot", seen == [(None, "wide")], seen)

    w = director.ProPresenterWatch("127.0.0.1:1", lambda *a: None)
    answers = [None, None, "A1"]
    w.pp.live_arrangement = lambda uuid: answers.pop(0)
    check("song change: asks again until the playlist item catches up", w._arrangement("S1") == "A1" and not answers)
    w.pp.live_arrangement = lambda uuid: None
    check("never catches up: no arrangement", w._arrangement("S1") == "")
    w.plans = lambda: {"S1/A2": {}, "S2/A9": {}}
    check("never catches up: the arrangement the song's plan was saved with", w._arrangement("S1") == "A2")

    d = Director(2, 3, DEFAULTS)
    d.on_air, d.ptz_at, d.last_switch = 4, 4, -10.0
    d.cue(6, 0.0, new_song=True)
    check("new song, PTZ on air: wide first, no on-air glide", d.tick(0.0) == [("cut", 2)])
    check("then the preset off air", d.tick(2.0) == [("preset", 6)])
    check("then cut to it", d.tick(4.0, settled=True) == [("cut", 3)])
    d.cue(7, 10.0)
    check("same song after that: glides on air again", d.tick(10.0) == [("glide", 7)])
    d.cue(None, 20.0, new_song=True)
    check("new song with no first shot, PTZ on air: goes wide", d.tick(20.0) == [("cut", 2)])

    from ptztracker.planner_ui import stored_presets
    check("shot lists: only stored presets", stored_presets({3: "Leader", 42: "WL"}.get) == [3, 42])
    check("camera list unknown: 1-20", stored_presets(lambda n: "") == list(range(1, 21)))

    plans = {"S1/A1": {"parts": {"Title#1": 15}, "slides": {"0": 5}}}
    check("arrangement unknown: the song's arrangement plan still applies (parts)",
          director.plan_for(plans, "S1") == {"parts": {"Title#1": 15}})

    rows = director.training_rows("Song", song, {"parts": {"Interlude#2": 6}, "part_gain": {"Interlude#2": 12}}, DEFAULTS)
    check("training rows: one per slide, shot on program",
          [(r["part_key"], r["cue"], r["shot"], r["gain_db"]) for r in rows]
          == [("Verse#1", 1, 1, None), ("Interlude#1", 3, 3, None), ("Chorus#1", "wide", "wide", None),
              ("Interlude#2", 6, 6, 12), ("Interlude#2", None, 6, 12)], rows)  # fmt: skip


def main():
    parts_and_plans()
    planner_notes()
    state_machine()
    audio()
    propresenter()
    gostream_cut()
    tally_states()
    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
