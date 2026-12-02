# Plan 001: Show an on-air tally on the video when the PTZ is on program

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md`.
>
> **Drift check (run first)**: this plan was written against commit `10265c8`
> PLUS an uncommitted UI overhaul in the working tree. So `git diff 10265c8`
> will always show changes. Instead, confirm the excerpts below match the live
> files: `grep -n "class Switch" ptztracker/widgets.py` must print a line, and
> `grep -n "def _paint_status" ptztracker/video_view.py` must print a line.
> If either prints nothing, STOP (the overhaul is missing).

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: direction (safety feedback)
- **Planned at**: commit `10265c8` + uncommitted UI overhaul, 2026-12-02

## Why this matters

PTZ Tracker drives a church PTZ camera during live services. Its first product
principle (PRODUCT.md) is: "The live shot comes first. Nothing the app does
should jerk the camera or move it somewhere unexpected while on air." When the
Auto director runs, the app already knows whether this PTZ camera is on the
GoStream switcher's program output, but the UI never shows it: the video looks
the same whether a manual move will be seen by the whole stream or not. A red
tally ring, the convention every broadcast camera operator knows, fixes that
at a glance in a dim booth.

## Current state

- `ptztracker/director.py` — `Director` state machine. Its `on_air` field
  (line ~137, in `reset()`) means:
  ```python
  self.on_air = None  # unknown until we switch: treated as "the PTZ may be on program"
  ```
  After a cut it is `"wide"` (the fixed wide camera is on program, so the PTZ
  is OFF air) or an `int` preset number (the PTZ is ON air). See `_cut()` and
  the glide branch in `tick()` (`self.on_air, ... = want, ...`).
- `ptztracker/app.py` — `MainWindow`.
  - `self.director` is a `Director` while the Auto director is on, else `None`.
  - `_director_tick()` (around line 1851) runs every 100 ms while it is on:
    ```python
    def _director_tick(self):
        d = self.director
        if not d:
            return
        now = time.monotonic()
        ...
        for act, n in d.tick(now, settled):
            if act == "cut":
                gostream.cut_to(self.cfg["gostream_ip"], n)
            else:
                self.preset(n, store=False, slow=act == "glide")
    ```
  - `_director_stop()` (around line 1781) sets `self.director = None`.
- `ptztracker/video_view.py` — `VideoView`, a custom-painted QWidget.
  - `self.tracking` (line ~46) drives a lime frame. The frame is painted at the
    end of `paintEvent` (around line 510):
    ```python
    k = 1.0 if anim.off() else anim.ease((time.monotonic() - self._track_at) / (anim.BASE / 1000))
    a = k if self.tracking else 1 - k
    if a > 0:
        c = QColor(GREEN)
        c.setAlpha(int(255 * a))
        p.setPen(QPen(c, 3))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 16, 16)
    ```
  - `_paint_status(self, p, r)` (around line 151) draws a "● TRACKING 00:00:00"
    pill top-left of the image rect `r`, at `x, y = r.x() + 14, r.y() + 12`,
    24 px tall.
  - Imports colours from `ptztracker/widgets.py`: `from .widgets import AMBER, GREEN, INK, INK3, MONO_FONT, ON_GREEN, UI_FONT`.
    `widgets.py` also defines `RED = "#FF5A5F"`.
  - Rule from `ptztracker/anim.py` docstring: VideoView must not get its own
    animation timer while frames arrive; paint state from attributes in
    `paintEvent`, call `self.update()` (never `repaint()`).
- Conventions: pure logic lives in small Qt-free functions so tests run
  without Qt or hardware (CLAUDE.md). Tests are plain scripts with a
  `check(name, cond, detail="")` helper; see `tests/test_director.py`
  (`main()` calls `parts_and_plans()`, `state_machine()`, `audio()`, ...).

## Commands you will need

| Purpose | Command (repo root `ptz-tracker`, PowerShell) | Expected on success |
|---|---|---|
| Director tests | `$env:QT_QPA_PLATFORM="offscreen"; $env:PYTHONIOENCODING="utf-8"; .\.venv-win\Scripts\python.exe -m tests.test_director` | last line `all passed` |
| Window tests | same env, `-m tests.test_presets`, `-m tests.test_remote` | `all passed` each |
| UI widget test | same env, `-m tests.test_ui_anim` | `all passed` |

On macOS use `.venv/bin/python` instead of `.\.venv-win\Scripts\python.exe`.

## Scope

**In scope**:
- `ptztracker/director.py` (add one function)
- `ptztracker/app.py` (`_director_tick`, `_director_stop`)
- `ptztracker/video_view.py` (one attribute, paint)
- `tests/test_director.py` (add a test function)
- `README.md` (one sentence in the "Auto director" section)

**Out of scope**:
- `Director.tick()` / `_cut()` logic — do not change switching behaviour.
- `ptztracker/gostream.py` — the app cannot read program state from the
  switcher; do not add polling.
- The remote web page (`web/remote.html`).

## Git workflow

- Branch: `advisor/001-on-air-tally` from the current branch.
- Commit message style matches `git log` (plain sentence, e.g.
  "test_canon_http: let a closed client's last requests land before the next case").
- Do NOT push.

## Steps

### Step 1: Add a Qt-free tally function to director.py

Add at module level, near `shot_name`:

```python
def tally(director):
    """What the video's tally ring shows: "live" (this PTZ is on program), "maybe" (program unknown: the director
    has not switched yet, so the PTZ may be on air), or None (no director, or the wide camera is on program)."""
    if director is None:
        return None
    if isinstance(director.on_air, int):
        return "live"
    return "maybe" if director.on_air is None else None
```

**Verify**: `.\.venv-win\Scripts\python.exe -c "from ptztracker import director as d; D=d.Director(); print(d.tally(None), d.tally(D)); D.on_air='wide'; print(d.tally(D)); D.on_air=3; print(d.tally(D))"` → prints `None maybe`, then `None`, then `live`.

### Step 2: Paint the tally in VideoView

In `VideoView.__init__`, after `self.tracking = False`, add
`self.tally = None  # "live" / "maybe" / None, set by MainWindow from the auto director`.

In `paintEvent`, AFTER the existing lime-frame block (the last lines of the
method), add:

```python
if self.tally:
    c = QColor(RED) if self.tally == "live" else QColor(AMBER)
    p.setPen(QPen(c, 6 if self.tally == "live" else 3))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(self.rect()).adjusted(3, 3, -3, -3), 16, 16)
```

In `_paint_status`, the badge is drawn only while tracking. Add a second
badge for the tally that draws whether or not tracking is on, placed so the
two never overlap: draw the tally badge first at `y = r.y() + 12`, and when a
tally badge was drawn, move the TRACKING badge down by 30 px. The tally badge
text is `ON AIR` (live, red fill `RED`, white text) or `PROGRAM ?` (maybe,
fill `QColor(14, 15, 16, 200)`, amber text). Use a 13 px bold `UI_FONT`, a
24 px tall rounded rect with radius 11 (radius must stay BELOW half the height,
or Qt draws square corners). Restructure `_paint_status` so its early
`if not self.tracking: return` no longer skips the tally badge.

Add `RED` to the `from .widgets import ...` line.

**Verify**: `.\.venv-win\Scripts\python.exe -c "import ptztracker.video_view"` → no output, exit 0.

### Step 3: Feed the tally from MainWindow

In `ptztracker/app.py`:
- `from . import ... director ...` is already imported. At the end of
  `_director_tick` (after the `for act, n in ...` loop) add:
  ```python
  t = director.tally(d)
  if t != self.view.tally:
      self.view.tally = t
      self.view.update()
  ```
- In `_director_stop`, after `self.director = None`, add
  `self.view.tally = None` and `self.view.update()`.
  NOTE: `_director_stop` is called from `set_director` and `closeEvent`; check
  `self.view` exists there (it is created in `__init__` before any of these run,
  so no guard is needed — if you find a caller that runs earlier, STOP).

**Verify**: `$env:QT_QPA_PLATFORM="offscreen"; .\.venv-win\Scripts\python.exe -m tests.test_presets` → `all passed`.

### Step 4: Test

In `tests/test_director.py` add:

```python
def tally_states():
    check("no director: no tally", director.tally(None) is None)
    d = Director()
    check("before the first switch the PTZ may be on air", director.tally(d) == "maybe")
    d.on_air = "wide"
    check("wide camera on program: no tally", director.tally(d) is None)
    d.on_air = 3
    check("PTZ preset on program: live", director.tally(d) == "live")
```

and call `tally_states()` in `main()` before the `print("all passed" ...)` line.

**Verify**: director test command → includes 4 new `PASS` lines and ends `all passed`.

### Step 5: README

In the "Auto director" section of `README.md`, add one sentence: "While it runs, a red ring and *ON AIR* on the video mean this camera is on program (moves are seen live); an amber ring and *PROGRAM ?* mean the director has not switched yet, so it may be."

**Verify**: `grep -n "ON AIR" README.md` → one line.

## Test plan

- New `tally_states()` in `tests/test_director.py` (4 checks), modelled on
  the existing `state_machine()` there.
- Regression: `test_director`, `test_presets`, `test_remote`, `test_ui_anim`
  all end `all passed`.
- Visual: run `.\.venv-win\Scripts\python.exe -m tools.ui_shots shots` (it uses
  a temporary config, never the real one) after temporarily setting
  `w.view.tally = "live"` in your local copy of the script; do not commit that
  script change. Check the red ring sits inside the lime frame and the two
  badges do not overlap.

## Done criteria

- [ ] `-m tests.test_director` ends `all passed` and prints `PASS  PTZ preset on program: live`
- [ ] `-m tests.test_presets`, `-m tests.test_remote`, `-m tests.test_ui_anim` end `all passed`
- [ ] `grep -n "def tally" ptztracker/director.py` → 1 line
- [ ] `grep -n "view.tally" ptztracker/app.py` → at least 2 lines
- [ ] `git status` shows changes only in the in-scope files
- [ ] `plans/README.md` row 001 updated

## STOP conditions

- `Director` no longer has an `on_air` attribute, or its values are not
  `None` / `"wide"` / `int`.
- `VideoView.paintEvent` has no lime-frame block or `_paint_status` is gone.
- Any test that passed before your change fails after it.
- You feel the need to poll the GoStream switcher or change `Director.tick()`.

## Maintenance notes

- The tally is only as good as `Director.on_air`: if someone cuts on the
  GoStream by hand while the Auto director runs, the app does not know and
  the tally will be wrong until the director's next cut. Reading program
  state from the switcher would fix that, but the protocol for reading is
  unknown (only sending is reverse-engineered in `gostream.py`). Deferred.
- Reviewer: check the ring is painted after the lime frame (it must win), and
  that the tally update only calls `update()` when the value changes.
