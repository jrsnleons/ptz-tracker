"""Auto director: switches the GoStream between the wide cam and the PTZ at song-part changes.

Cues come from ProPresenter (slide group changes, per-song plans made in the planner) and, as a backup, from the
worship audio (a big change in the sound = new part, a quiet stretch = instrumental). Pure logic, no Qt: the app
feeds cues and calls tick(); tick returns ("cut", input) / ("preset", n) / ("glide", n: slow on-air recall) actions.

A shot is "wide", "hold" (no switch), a PTZ preset number, a move "14>15/20": PTZ goes to preset 14 off air,
is cut to, then glides on air to preset 15 over 20 s (audience pan), or a zoom out "14~20": PTZ at preset 14, then
zooms out slowly on air for 20 s (no second preset used).
"""
import json
import logging
import threading
import time
import urllib.request
from collections import deque

import numpy as np

log = logging.getLogger("ptztracker")

MIN_GAP = 4.0  # seconds between switches, so a fast slide operator can't make it ping-pong
AUDIO_AFTER_PP = 30.0  # audio cues are ignored while ProPresenter is driving (a slide change this recently)
MOVE_START = 1.0  # after a preset recall, wait this long before trusting "settled" (camera may not have started)
NO_POLLER_SETTLE = 3.0  # without camera position readings, assume a recall is done after this
MIX_TIME = 1.5  # the GoStream AUTO dissolve; the PTZ stays still until it is fully off program
ZOOM_OUT_SPEED = 0.01  # zoom speed of a "14~20" slow zoom out: the camera's slowest

PART_TYPES = ["verse", "prechorus", "chorus", "bridge", "tag", "instrumental", "solo", "other"]
PART_LABELS = {"verse": "Verse", "prechorus": "Pre-chorus", "chorus": "Chorus", "bridge": "Bridge", "tag": "Tag / ending",
               "instrumental": "Instrumental / slow", "solo": "Solo", "other": "Other"}  # fmt: skip
DEFAULT_SHOTS = {"verse": 1, "prechorus": 1, "chorus": "wide", "bridge": 1, "tag": "wide", "instrumental": 3, "solo": 2, "other": "wide"}


def part_type(group_name):
    """ProPresenter group name -> part type ("Pre-Chorus 2" -> "prechorus")."""
    n = group_name.lower().replace("-", "").replace(" ", "")
    for key, words in (
        ("solo", ("solo",)),
        ("instrumental", ("instrumental", "interlude", "intro", "outro", "turnaround", "music", "blank")),
        ("prechorus", ("prechorus", "lift", "channel")),
        ("chorus", ("chorus", "refrain")),
        ("bridge", ("bridge",)),
        ("tag", ("tag", "ending", "vamp")),
        ("verse", ("verse",)),
    ):
        if any(w in n for w in words):
            return key
    return "other"


def move(a, b, secs):
    return f"{a}>{b}/{secs}"


def parse_move(shot):
    """"14>15/20" -> (14, 15, 20); anything else -> None."""
    if not isinstance(shot, str) or ">" not in shot:
        return None
    try:
        a, rest = shot.split(">")
        b, secs = rest.split("/")
        return int(a), int(b), int(secs)
    except ValueError:
        return None


def zoom_out(a, secs):
    return f"{a}~{secs}"


def parse_zoom(shot):
    """"14~20" -> (14, 20): preset 14, then a slow zoom out for 20 s; anything else -> None."""
    if not isinstance(shot, str) or "~" not in shot:
        return None
    try:
        a, secs = shot.split("~")
        return int(a), int(secs)
    except ValueError:
        return None


def is_ptz(shot):
    return isinstance(shot, int) or parse_move(shot) is not None or parse_zoom(shot) is not None


def rests_at(shot):
    """Preset the PTZ sits on once `shot` has played: a move's end preset; None after a zoom out (it left the preset)."""
    mv = parse_move(shot)
    return mv[1] if mv else shot if isinstance(shot, int) else None


def shot_name(shot, preset_name=lambda n: ""):
    if shot == "wide":
        return "Wide"
    if shot in (None, "hold"):
        return "Hold"
    if mv := parse_move(shot):
        return f"{shot_name(mv[0], preset_name)} → {mv[1]}" + (f" {preset_name(mv[1])}" if preset_name(mv[1]) else "") + f" ({mv[2]} s)"
    if z := parse_zoom(shot):
        return f"{shot_name(z[0], preset_name)}, zoom out ({z[1]} s)"
    name = preset_name(shot)
    return f"PTZ {shot}" + (f" {name}" if name else "")


def tally(director):
    """What the video's tally ring shows: "live" (this PTZ is on program), "maybe" (program unknown: the director
    has not switched yet, so the PTZ may be on air), or None (no director, or the wide camera is on program)."""
    if director is None:
        return None
    if is_ptz(director.on_air):
        return "live"
    return "maybe" if director.on_air is None else None


# ---------------------------------------------------------------- plans

def part_keys(parts):
    """Plan key of each group: "Interlude#2" is the song's second Interlude, so each occurrence has its own shot."""
    seen, keys = {}, []
    for g in parts:
        seen[g["name"]] = seen.get(g["name"], 0) + 1
        keys.append(f"{g['name']}#{seen[g['name']]}")
    return keys


def part_get(values, key):
    """A per-part value ("parts", "part_secs", "part_gain") for occurrence `key`. Plans saved before parts were split
    keyed them by group name; that value still applies to every occurrence that has none of its own."""
    return values[key] if key in values else values.get(key.rpartition("#")[0])


def split_parts(plan, parts):
    """Move the plan's per-name part values onto each occurrence of this song, so one can change alone. Nothing set is
    lost: every occurrence gets the old value."""
    keys = part_keys(parts)
    for field in ("parts", "part_secs", "part_gain"):
        values = plan.get(field) or {}
        for g, key in zip(parts, keys):
            if g["name"] in values and key not in values:
                values[key] = values[g["name"]]
        for g in parts:
            values.pop(g["name"], None)


def flatten(parts):
    """[{"name", "slides": [text]}] -> [(group occurrence, group name, slide text, part key)], in ProPresenter
    slide-index order."""
    return [(gi, g["name"], text, key) for gi, (g, key) in enumerate(zip(parts, part_keys(parts))) for text in g["slides"]]


def cue_at(flat, plan, defaults, i, prev):
    """The shot to switch to on arriving at slide i from slide prev (None = first slide seen), or None for no switch."""
    if not 0 <= i < len(flat):
        return None
    gi, gname, text, key = flat[i]
    shot = plan.get("slides", {}).get(str(i))
    if shot is None:
        new_part = prev is None or not 0 <= prev < len(flat) or flat[prev][0] != gi
        if new_part:
            shot = part_get(plan.get("parts", {}), key)
            shot = defaults.get(part_type(gname), "hold") if shot is None else shot
        elif not text.strip() and flat[prev][2].strip():
            shot = defaults.get("instrumental", "hold")  # blank slide mid-part = the music carries on without words
    return None if shot in (None, "hold", "") else shot


def plan_key(uuid, arrangement=""):
    """Plans are per presentation + arrangement: slide numbers differ between arrangements."""
    return f"{uuid}/{arrangement}" if arrangement else uuid


def plan_for(plans, key):
    """The plan for `key`. Failing that, another plan of the same presentation still gives its per-part shots and
    times: the one saved for the bare presentation (before arrangements), or, when the live arrangement is not known,
    one saved for an arrangement. Per-slide picks are dropped, since slide numbers differ between arrangements."""
    if key in plans:
        return plans[key]
    bare = key.split("/")[0]
    base = plans.get(bare) or next((p for k, p in plans.items() if k.startswith(bare + "/")), None)
    return {k: v for k, v in base.items() if k not in ("slides", "slide_secs", "slide_gain")} if base else {}


def move_secs(flat, plan, i, default):
    """PTZ -> PTZ on-air move time for a switch at slide i: slide, then part, then song, then the global setting."""
    key = flat[i][3] if 0 <= i < len(flat) else "#"
    return (plan.get("slide_secs", {}).get(str(i)) or part_get(plan.get("part_secs", {}), key)
            or plan.get("secs") or default)  # fmt: skip


def gain_at(flat, plan, i):
    """Gain in dB the plan asks for at slide i (slide, then part), or None: the camera's own gain."""
    if not 0 <= i < len(flat):
        return None
    g = plan.get("slide_gain", {}).get(str(i))
    return g if g is not None else part_get(plan.get("part_gain", {}), flat[i][3])


def slide_cue(d, plans, key, parts, index, prev, now):
    """ProPresenter went to slide `index` (from `prev`): cue Director d per the plan. Returns the shot or None.
    Even with no shot the cue is made, so the audio backup stands back while slides are changing."""
    plan, flat = plan_for(plans, key), flatten(parts)
    shot = cue_at(flat, plan, d.defaults, index, prev)
    nxt = cue_at(flat, plan, d.defaults, index + 1, index) if isinstance(index, int) else None
    d.cue(shot, now, secs=move_secs(flat, plan, index, None), next_shot=nxt, new_song=prev is None)
    return shot


def slide_gain(plans, key, parts, index):
    return gain_at(flatten(parts), plan_for(plans, key), index)


def plan_sequence(parts, plan, defaults, preset_name=lambda n: ""):
    """Walk the song slide by slide: ([(slide index, group name, shot)], [warning]) as the director will play it."""
    flat = flatten(parts)
    seq, warnings, on_air, prev = [], [], None, None
    for i in range(len(flat)):
        shot = cue_at(flat, plan, defaults, i, prev)
        prev = i
        if shot is None or shot == on_air:
            continue
        if isinstance(shot, int) and is_ptz(on_air) and shot == rests_at(on_air):  # already there: nothing moves
            on_air = shot
            continue
        where = f"{flat[i][1]} (slide {i + 1})"
        mv, z = parse_move(shot), parse_zoom(shot)
        for n in mv[:2] if mv else z[:1] if z else [shot] if isinstance(shot, int) else []:
            if not preset_name(n):
                warnings.append(f"{where}: preset {n} has no name; check it is stored on the camera")
        seq.append((i, flat[i][1], shot))
        on_air = shot
    return seq, warnings


def training_rows(song, parts, plan, defaults, preset_name=lambda n: ""):
    """One dict per slide for the training export: the slide, its part, the switch made there ("cue", None = none)
    and the shot on program while it shows ("shot", None = nothing switched yet in this song)."""
    flat, rows, on_air = flatten(parts), [], None
    for i, (_gi, gname, text, key) in enumerate(flat):
        cue = cue_at(flat, plan, defaults, i, i - 1 if i else None)
        on_air = on_air if cue is None else cue
        rows.append({"song": song, "slide": i, "part": gname, "part_key": key, "part_type": part_type(gname), "text": text,
                     "cue": cue, "shot": on_air, "shot_name": "" if on_air is None else shot_name(on_air, preset_name),
                     "move_secs": move_secs(flat, plan, i, None), "gain_db": gain_at(flat, plan, i)})  # fmt: skip
    return rows


# ---------------------------------------------------------------- live state machine

class Director:
    def __init__(self, wide_input=2, ptz_input=3, defaults=None):
        self.wide_input, self.ptz_input = wide_input, ptz_input
        self.defaults = dict(DEFAULT_SHOTS, **(defaults or {}))
        self.reset()

    def reset(self):
        self.on_air = None  # unknown until we switch: treated as "the PTZ may be on program"
        self.ptz_at = None  # preset the PTZ was last sent to
        self.moved_at = -1e9
        self.last_switch = -1e9
        self.last_pp = -1e9
        self.want = None
        self.want_secs = self.glide_secs = None  # PTZ -> PTZ move time asked for / of the last glide (None = global)
        self.preroll = None  # preset the next slide's PTZ shot starts on: recalled early while the wide is on program
        self.cut_first = False  # new song: no on-air glide, cut to wide first

    def cue(self, shot, now, source="propresenter", secs=None, next_shot=None, new_song=False):
        """A part change asks for `shot`; `next_shot` is what the next slide will ask for, so the PTZ can get there a
        slide early while it is off program. The newest cue wins; tick() carries it out."""
        if source == "audio":
            if now - self.last_pp < AUDIO_AFTER_PP:
                return
        else:
            self.last_pp = now
            mv, z = parse_move(next_shot), parse_zoom(next_shot)
            self.preroll = mv[0] if mv else z[0] if z else next_shot if isinstance(next_shot, int) else None
            # a new song with the PTZ on air: go wide, so the move to the song's first PTZ shot is not seen
            self.cut_first = new_song and is_ptz(self.on_air)
            if self.cut_first and shot in (None, "hold"):
                shot = "wide"
        if shot not in (None, "hold"):
            self.want, self.want_secs = shot, secs

    def audio_cue(self, kind, now):
        """Backup cue from AudioCues: "quiet" -> instrumental shot, "change" -> swap wide <-> the verse shot."""
        if kind == "quiet":
            shot = self.defaults["instrumental"]
        else:
            shot = self.defaults["verse"] if self.on_air == "wide" else "wide"
        self.cue(shot, now, "audio")

    def tick(self, now, settled=None):
        """settled: camera position unchanged lately (None = no readings, go by time). Returns actions to send:
        ("cut", input), ("preset", n) off air, ("glide", n) slow on air, ("zoomout", secs) slow zoom out on air."""
        acts = self._tick(now, settled)
        if not acts and self.want is None and self.preroll is not None and self.preroll != self.ptz_at \
                and self.on_air == "wide" and now - self.last_switch >= MIX_TIME:  # fmt: skip
            acts.append(self._recall(self.preroll, now))  # pre-roll: the next slide's preset, off program
        return acts

    def _tick(self, now, settled):
        want, acts = self.want, []
        if want is None:
            return acts
        if want == self.on_air:
            self.want = None
            return acts
        gap_ok = now - self.last_switch >= MIN_GAP
        if want == "wide":
            return [self._cut("wide", now)] if gap_ok else acts
        mv, z = parse_move(want), parse_zoom(want)
        start = mv[0] if mv else z[0] if z else want
        if is_ptz(self.on_air) and start == self.ptz_at and not mv:  # PTZ on program, already on that preset
            if z:  # zoom out from here, on air
                if not gap_ok:
                    return acts
                self.on_air, self.last_switch, self.want, self.ptz_at = want, now, None, None
                return [("zoomout", z[1])]
            self.on_air, self.want = want, None  # same preset: no recall, nothing moves
            return acts
        if is_ptz(self.on_air) and not mv and not z and not self.cut_first:  # PTZ on program and the next shot is PTZ too: pan there slowly, on air
            if not gap_ok:
                return acts
            self._recall(want, now)
            self.on_air, self.last_switch, self.want, self.glide_secs = want, now, None, self.want_secs
            return [("glide", want)]
        if self.on_air != "wide":  # unknown program, or PTZ on air before a move: go wide first so the move starts clean
            return [self._cut("wide", now)] if gap_ok else acts
        if self.ptz_at != start:
            if now - self.last_switch >= MIX_TIME:  # not while the dissolve to wide still shows the PTZ
                acts.append(self._recall(start, now))
            return acts
        waited = now - self.moved_at
        if gap_ok and waited >= MOVE_START and (settled if settled is not None else waited >= NO_POLLER_SETTLE):
            acts.append(self._cut(want, now))
            if mv:  # on air at the start preset: glide to the end preset
                self._recall(mv[1], now)
                self.glide_secs = mv[2]
                acts.append(("glide", mv[1]))
            elif z:  # on air at the preset: zoom out slowly; the camera leaves the preset
                self.ptz_at = None
                acts.append(("zoomout", z[1]))
        return acts

    def _cut(self, shot, now):
        self.on_air, self.last_switch, self.cut_first = shot, now, False
        if self.want == shot:
            self.want = None
        return ("cut", self.wide_input if shot == "wide" else self.ptz_input)

    def _recall(self, n, now):
        self.ptz_at, self.moved_at = n, now
        return ("preset", n)


# ---------------------------------------------------------------- audio backup

class AudioCues:
    """Feed mono samples (any dtype, full scale 1.0 or int16). poll() returns "change", "quiet" or None.

    Every hop (0.5 s) the block becomes a loudness (dB) and an 8-band log spectrum profile.
    change = the profile of the last WINDOW hops differs a lot from the WINDOW before (new instruments/energy);
    quiet = the last 4 s are far below the loudness of the last 30 s (slow verse, instrumental break).
    """

    HOP = 0.5
    WINDOW = 12  # hops (6 s) per side of the novelty comparison
    # shortcut: thresholds picked on synthetic audio; tune at a rehearsal with the real mix
    CHANGE = 0.35
    QUIET_DB = 9.0
    SILENCE_DB = -55.0  # below this nothing is playing (between songs): no cues
    COOLDOWN = 8.0

    def __init__(self, rate):
        self.rate = rate
        self.hop = int(rate * self.HOP)
        self.buf = np.zeros(0, np.float32)
        self.db = deque(maxlen=60)
        self.prof = deque(maxlen=2 * self.WINDOW)
        self.t = 0.0
        self.last_cue = -1e9
        self.quiet = False
        self.events = []
        edges = np.geomspace(60, min(8000, rate / 2), 9)
        f = np.fft.rfftfreq(self.hop, 1 / rate)
        self.bands = [(f >= lo) & (f < hi) for lo, hi in zip(edges[:-1], edges[1:])]

    def feed(self, samples):
        x = np.asarray(samples)
        x = x.astype(np.float32) / 32768.0 if x.dtype == np.int16 else x.astype(np.float32)
        self.buf = np.concatenate([self.buf, x])
        while len(self.buf) >= self.hop:
            block, self.buf = self.buf[: self.hop], self.buf[self.hop:]
            self._hop(block)

    def _hop(self, block):
        self.t += self.HOP
        db = 20 * np.log10(np.sqrt(np.mean(block**2)) + 1e-9)
        self.db.append(db)
        spec = np.abs(np.fft.rfft(block * np.hanning(len(block)))) ** 2
        p = np.log10(np.array([spec[b].sum() for b in self.bands]) + 1e-9)
        self.prof.append(p - p.mean())  # shape only; loudness is tracked separately
        if db < self.SILENCE_DB or self.t - self.last_cue < self.COOLDOWN:
            return
        recent = float(np.mean(list(self.db)[-8:]))
        if len(self.db) >= 30:
            ref = float(np.median(self.db))
            now_quiet = recent < ref - self.QUIET_DB
            if now_quiet and not self.quiet:
                self._fire("quiet")
            self.quiet = now_quiet
            if now_quiet:
                return
        if len(self.prof) == 2 * self.WINDOW:
            a = np.mean(list(self.prof)[: self.WINDOW], axis=0)
            b = np.mean(list(self.prof)[self.WINDOW:], axis=0)
            if np.sqrt(np.mean((a - b) ** 2)) > self.CHANGE:
                self._fire("change")
                self.prof.clear()  # compare fresh windows after a change

    def _fire(self, kind):
        self.last_cue = self.t
        self.events.append(kind)

    def poll(self):
        return self.events.pop(0) if self.events else None


# ---------------------------------------------------------------- ProPresenter 7 API

class ProPresenter:
    """ProPresenter 7.9+ network API (Preferences > Network > Enable network). address = "host:port". Never raises."""

    def __init__(self, address):
        a = address.strip()
        self.base = (a if a.startswith("http") else f"http://{a}").rstrip("/")
        self._warned = 0.0

    def get(self, path, timeout=2):
        try:
            with urllib.request.urlopen(self.base + path, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            if time.monotonic() - self._warned > 30:
                self._warned = time.monotonic()
                log.warning("ProPresenter %s%s: %s", self.base, path, e)
            return None

    def library(self):
        """[(uuid, name, arrangement "")] of every presentation in every library."""
        out = []
        for lib in self.get("/v1/libraries") or []:
            lid = (lib.get("id") or lib).get("uuid")
            items = (self.get(f"/v1/library/{lid}") or {}).get("items", []) if lid else []
            out += [(it["uuid"], it["name"], "") for it in items if "uuid" in it]
        return sorted(set(out), key=lambda u: u[1].lower())

    def playlist(self):
        """(playlist name, [(uuid, name, arrangement uuid)]) of the active playlist in order, or None."""
        act = ((self.get("/v1/playlist/active") or {}).get("presentation") or {}).get("playlist")
        d = act and self.get(f"/v1/playlist/{act['uuid']}")
        if not d:
            return None
        items = [(pi["presentation_uuid"], it["id"]["name"], pi.get("arrangement_uuid") or "")
                 for it in d.get("items", []) if it.get("type") == "presentation" and (pi := it.get("presentation_info"))]
        return act.get("name", ""), items

    def live_arrangement(self, uuid):
        """Arrangement uuid the live playlist item plays presentation `uuid` with ("" = none), or None when the live
        item is another presentation (not from a playlist, or ProPresenter has not caught up with a song change)."""
        item = ((self.get("/v1/playlist/active") or {}).get("presentation") or {}).get("playlist_item") or {}
        pi = item.get("presentation_info") or {}
        return pi.get("arrangement_uuid") or "" if pi.get("presentation_uuid") == uuid else None

    def presentation(self, uuid, arrangement=""):
        """(name, [{"name": group, "slides": [text]}]) or None.

        With an arrangement the groups come in its order, repeats included: ProPresenter's live slide index counts
        slides that way, so the director must too.
        """
        d = self.get(f"/v1/presentation/{uuid}")
        if not d:
            return None
        d = d.get("presentation", d)  # some versions wrap it
        groups = d.get("groups", [])
        arr = next((a for a in d.get("arrangements", []) if arrangement and arrangement in (a["id"].get("uuid"), a["id"].get("name"))), None)
        if arr:
            by_id = {g.get("uuid"): g for g in groups}
            groups = [by_id[g] for g in arr.get("groups", []) if g in by_id]
        parts = [{"name": g.get("name", ""), "slides": [s.get("text", "") for s in g.get("slides", [])]} for g in groups]
        return (d.get("id") or {}).get("name", ""), parts

    def slide_index(self):
        """(presentation uuid, name, slide index) on the presentation output, or None."""
        d = self.get("/v1/presentation/slide_index", timeout=1)
        p = d and (d.get("presentation_index") or d.get("presentation"))
        if not p or "presentation_id" not in p:
            return None
        pid = p["presentation_id"]
        return pid.get("uuid"), pid.get("name", ""), p.get("index")


class ProPresenterWatch(threading.Thread):
    """Polls the live slide; calls on_slide(plan key, name, index, prev_index, parts) on each change (from this thread)."""

    def __init__(self, address, on_slide, interval=0.3, plans=dict):
        super().__init__(daemon=True)
        self.pp = ProPresenter(address)
        self.on_slide, self.interval = on_slide, interval
        self.plans = plans  # () -> saved plans: their arrangement stands in when the live one is unknown
        self.stopped = threading.Event()
        self.cache = {}

    def run(self):
        last = None
        while not self.stopped.wait(self.interval):
            cur = self.pp.slide_index()
            if cur is None or cur == last:
                continue
            uuid, name, index = cur
            cached = self.cache.get(uuid)
            new_song = last is None or last[0] != uuid
            past_end = cached is not None and isinstance(index, int) and index >= len(flatten(cached[1]))
            if cached is None or new_song or past_end:  # re-read on each song start: it (or its arrangement) may have changed
                arr = self._arrangement(uuid)
                got = self.pp.presentation(uuid, arr)
                if got is not None:
                    self.cache[uuid] = (plan_key(uuid, arr), got[1])
                elif cached is None:
                    continue
            prev = last[2] if last and last[0] == uuid else None
            last = cur
            key, parts = self.cache[uuid]
            try:
                self.on_slide(key, name, index, prev, parts)
            except Exception:
                log.exception("director slide handler")

    def _arrangement(self, uuid):
        """At a song change ProPresenter's active playlist item can still be the previous song for a moment; without
        the arrangement the song's plan is not found and every part gets the suggested shot. So ask again briefly."""
        for _ in range(8):
            arr = self.pp.live_arrangement(uuid)
            if arr is not None or self.stopped.wait(0.15):
                break
        if arr is None:
            # without it slides are counted in group order, not the arrangement's, and land on the wrong parts
            saved = [k.split("/", 1)[1] for k in list(self.plans()) if k.startswith(uuid + "/")]
            log.info("director: live arrangement of %s unknown; using %s", uuid, saved[0] if len(saved) == 1 else "none")
            return saved[0] if len(saved) == 1 else ""
        return arr

    def stop(self):
        self.stopped.set()
