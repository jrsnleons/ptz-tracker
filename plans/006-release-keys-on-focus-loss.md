# Plan 006: A held camera key always stops when its key is let go, even if the window lost focus

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat adc42fe -- ptztracker/app.py tests/test_speed.py`
> Written against `adc42fe` **plus an uncommitted UI overhaul** (app.py is
> heavily changed), so a diff is expected. Compare the excerpts below with the
> live code; a mismatch in those exact lines is a STOP condition.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: plans/005-test-baseline-and-ci.md (for `python -m tests.run_all`; if 005 isn't done, run the single test commands below instead)
- **Category**: bug
- **Planned at**: commit `adc42fe` + uncommitted UI overhaul, 2026-12-02

## Why this matters

The operator drives the camera by holding keys (WASD/arrows pan and tilt, Q/E zoom, [ ] focus). A held key keeps the camera moving until its release event arrives. The app only listens to key events while the main window is active. So if the window loses focus while a key is held, the release is never seen and the camera keeps moving at speed until someone presses STOP. Ways to lose focus: Alt-Tab to OBS, Ctrl+, opening Settings, a message box popping up, or clicking into a text field. That's the "camera runs off while live" failure PRODUCT.md forbids ("Nothing the app does should jerk the camera or move it somewhere unexpected while on air"). After this plan, losing focus releases every key-driven move, and a key release is never ignored for a key that is still held.

## Current state

- `ptztracker/app.py` — `MainWindow`. The app-wide event filter handles keys:

  `app.py` `def eventFilter(self, obj, e):` (around line 1724) contains:
  ```python
          if e.type() not in (QEvent.KeyPress, QEvent.KeyRelease) or not self.isActiveWindow():
              return False
          if isinstance(QApplication.focusWidget(), (QLineEdit, QSpinBox, QComboBox)):
              return False
          press = e.type() == QEvent.KeyPress
          if e.isAutoRepeat():
              return True
          k = e.key()
          ...
          action, store = self.binds.resolve(k, bool(e.modifiers() & Qt.ShiftModifier))
          if action is None:
              return False
          if action in keys.HELD_DIRS:
              if press:
                  self.manual_press(f"key{k}", *keys.HELD_DIRS[action])
              else:
                  self.manual_release(f"key{k}")
          elif action in ("zoom_in", "zoom_out"):
              self.zoom_press(1 if action == "zoom_in" else -1) if press else self.zoom_release()
          elif action in ("focus_near", "focus_far"):
              self.cam.focus((-0.5 if action == "focus_near" else 0.5) if press else 0)
  ```
  Both early `return False` lines also drop **KeyRelease** events. Nothing in app.py reacts to `QEvent.WindowDeactivate` (check: `Select-String -Path ptztracker/app.py -Pattern "WindowDeactivate"` → no output).

- Held state (`app.py` around lines 1131-1156):
  ```python
      def manual_press(self, key, pan, tilt):
          self._light_preset(None)
          self.held[key] = (pan, tilt)
          self._start_manual()

      def manual_release(self, key):
          self.held.pop(key, None)
          self._start_manual()

      def zoom_press(self, direction):
          self.zoom_held = direction
          self.worker.manual_active = True
          self.cam.zoom(direction * self.zoom_speed)

      def zoom_release(self):
          self.zoom_held = 0
          self.cam.zoom(0)
          self.worker.manual_active = bool(self.held) or self.ramp.active
  ```
  `self.held` keys and their sources: `"key<qt key code>"` (keyboard), `"btn<r><c>"` (the on-screen arrow pad, which gets mouse releases normally), `"mouse"` (drag on the video), `"remote:<id>"` (phone remote; it has its own watchdog in `remote_ui.py`). **Only the `key…` entries, key zoom and key focus belong to this plan.**
  `self.zoom_held` is shared by keyboard and phone remote (`remote_ui.py` sets it too), so you must remember whether *keys* started the zoom.

- Exemplar for the fix style: `emergency_stop` (same file) clears state and sends one stop. Match its plain style, with a docstring.

## Commands you will need

| Purpose | Command (Windows, repo root) | Expected |
|---|---|---|
| This plan's test | `.venv-win\Scripts\python.exe -m tests.test_speed` | last line `all passed` |
| All tests | `.venv-win\Scripts\python.exe -m tests.run_all` | `ALL … PASSED`, exit 0 |

(If plan 005 isn't done, prefix commands with `$env:QT_QPA_PLATFORM="offscreen"; $env:PYTHONIOENCODING="utf-8";`.)

## Scope

**In scope**:
- `ptztracker/app.py`: `eventFilter`, one new method `_release_keys`, two small attributes in `__init__`, and one line in `emergency_stop`.
- `tests/test_speed.py` — new checks appended before its final `w.worker.stop()`.

**Out of scope**:
- `remote_ui.py` and the remote's `remote:` holds: the phone remote has its own hold watchdog.
- `btn…` (on-screen pad) and `"mouse"` holds: Qt delivers their mouse releases through its mouse grab.
- `canon_http.py` retry of lost stops: a separate finding.
- Any change to key bindings or `keys.py`.

## Git workflow

- Branch `advisor/006-release-keys-on-focus-loss`; plain-sentence commit message, e.g. `Stop key-driven camera moves when the window loses focus`.
- Do NOT push unless told to.

## Steps

### Step 1: Track key-started zoom and focus

In `MainWindow.__init__`, next to `self.zoom_held = 0` (around line 105), add:
```python
        self._key_zoom = False  # zoom_held was started by a key (not the remote), see _release_keys
        self._key_focus = False  # a focus key is down
```
In `eventFilter`, replace these two branches:
```python
        elif action in ("zoom_in", "zoom_out"):
            self.zoom_press(1 if action == "zoom_in" else -1) if press else self.zoom_release()
        elif action in ("focus_near", "focus_far"):
            self.cam.focus((-0.5 if action == "focus_near" else 0.5) if press else 0)
```
with exactly:
```python
        elif action in ("zoom_in", "zoom_out"):
            self._key_zoom = press
            if press:
                self.zoom_press(1 if action == "zoom_in" else -1)
            else:
                self.zoom_release()
        elif action in ("focus_near", "focus_far"):
            self._key_focus = press
            self.cam.focus((-0.5 if action == "focus_near" else 0.5) if press else 0)
```
In `emergency_stop`, next to its `self.zoom_held = 0`, add `self._key_zoom = self._key_focus = False`. Otherwise a key zoom stopped by STOP leaves a stale flag, and a later focus loss would stop a *phone remote's* zoom.

**Verify**: `.venv-win\Scripts\python.exe -m tests.test_presets` → `all passed` (it drives keys through `eventFilter`).

### Step 2: Add `_release_keys`

Add this method next to `emergency_stop`:
```python
    def _release_keys(self):
        """Lets go of every move a keyboard key is holding (pan/tilt, zoom, focus). Called when the window loses
        focus, because the key's release then never reaches us and the camera would keep moving."""
        held = [k for k in self.held if k.startswith("key")]
        for k in held:
            self.held.pop(k, None)
        if held:
            self._start_manual()  # the next ramp tick sends the stop (release has no ease-out)
        if self._key_zoom:
            self._key_zoom = False
            self.zoom_release()
        if self._key_focus:
            self._key_focus = False
            self.cam.focus(0)
```

**Verify**: `.venv-win\Scripts\python.exe -c "import ptztracker.app"` → no error.

### Step 3: Call it on deactivation, and never drop a release for a held key

At the **top** of `eventFilter` (before the wheel check), add:
```python
        if obj is self and e.type() == QEvent.WindowDeactivate:
            self._release_keys()  # Alt-Tab, a dialog, Settings: the key-ups won't reach us
```
Do not `return` there; fall through so other handling is unchanged.

Then change the two early returns so a **KeyRelease** for a key we're holding is still handled, even if focus moved into a text field in the same window, which sends no WindowDeactivate. Just before `if e.type() not in (QEvent.KeyPress, QEvent.KeyRelease) or not self.isActiveWindow():`, add:
```python
        if e.type() == QEvent.KeyRelease and not e.isAutoRepeat():
            # a key-up for something a key is holding is never dropped, even if focus moved into a text field meanwhile
            if f"key{e.key()}" in self.held:
                self.manual_release(f"key{e.key()}")
                return False
            if self._key_zoom or self._key_focus:
                act, _ = self.binds.resolve(e.key(), False)
                if self._key_zoom and act in ("zoom_in", "zoom_out"):
                    self._key_zoom = False
                    self.zoom_release()
                    return False
                if self._key_focus and act in ("focus_near", "focus_far"):
                    self._key_focus = False
                    self.cam.focus(0)
                    return False
```
Returning False lets the event carry on to the focused widget. The app filter may see it again on the way, but `held` and the flags are already cleared by then, so nothing happens twice.

**Verify**: `.venv-win\Scripts\python.exe -m tests.test_presets` and `.venv-win\Scripts\python.exe -m tests.test_speed` → both `all passed`.

### Step 4: Tests

Append to `tests/test_speed.py`, before its last `w.worker.stop()`, using the existing `w`, `w.cam` (the fake `Cam` defined in that file, which records `pt` and `z`), `pump()` and `check()`:

```python
    # a held key must not keep the camera moving after the window loses focus
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    if QApplication.focusWidget():
        QApplication.focusWidget().clearFocus()  # earlier checks leave a combo box focused, and keys are ignored then
    w.isActiveWindow = lambda: True
    w.eventFilter(None, QKeyEvent(QEvent.KeyPress, int(Qt.Key_D), Qt.NoModifier))
    pump(0.3)
    check("holding D pans right", w.cam.pt[0] > 0 and "key%d" % int(Qt.Key_D) in w.held, (w.cam.pt, w.held))
    w.eventFilter(w, QEvent(QEvent.WindowDeactivate))
    pump(0.6)
    check("losing focus lets go of held keys and stops the pan", not any(k.startswith("key") for k in w.held) and w.cam.pt == (0.0, 0.0), (w.held, w.cam.pt))
    w.eventFilter(None, QKeyEvent(QEvent.KeyPress, int(Qt.Key_E), Qt.NoModifier))
    check("holding E zooms in", w.zoom_held == 1 and w.cam.z > 0, (w.zoom_held, w.cam.z))
    w.eventFilter(w, QEvent(QEvent.WindowDeactivate))
    check("losing focus stops a key zoom", w.zoom_held == 0 and w.cam.z == 0, (w.zoom_held, w.cam.z))
    w.manual_press("remote:abc", 1, 0)
    w.eventFilter(w, QEvent(QEvent.WindowDeactivate))
    check("a phone-remote hold is left to the remote's own watchdog", "remote:abc" in w.held, w.held)
    w.manual_release("remote:abc")
    w.isActiveWindow = lambda: False
    w.manual_press("key%d" % int(Qt.Key_A), -1, 0)
    w.eventFilter(None, QKeyEvent(QEvent.KeyRelease, int(Qt.Key_A), Qt.NoModifier))
    check("a key-up for a held key is handled even when the window isn't active", "key%d" % int(Qt.Key_A) not in w.held, w.held)
```

Before relying on these names, open `tests/test_speed.py` and confirm three things:
- The fake camera class records pan/tilt in `self.pt` and zoom in `self.z` (current file: `self.pt = (pan, tilt)`, `self.z = s`, and `stop()` sets `self.pt = (0.0, 0.0)`).
- `pump` and `check` exist.
- `Qt` is imported.

Adapt names only if they differ, and say so in your report.

**Verify**: `.venv-win\Scripts\python.exe -m tests.test_speed` → the 6 new `PASS` lines, last line `all passed`.

## Test plan

The five checks in step 4 cover:
- the D key pans;
- deactivation stops the pan;
- deactivation stops a key zoom;
- a remote hold is untouched;
- a release while inactive still releases.

Pattern: the existing checks in `tests/test_speed.py`.

## Done criteria

- [ ] `Select-String -Path ptztracker/app.py -Pattern "WindowDeactivate"` → at least one match, inside `eventFilter`
- [ ] `Select-String -Path ptztracker/app.py -Pattern "def _release_keys"` → one match
- [ ] `.venv-win\Scripts\python.exe -m tests.run_all` exits 0 (or each of `test_speed`, `test_presets`, `test_remote`, `test_keys` ends `all passed`)
- [ ] Run `git status --short` before step 1 and save it. At the end, the only new or changed entries compared with that snapshot are `ptztracker/app.py`, `tests/test_speed.py` and `plans/README.md`.
- [ ] Both in-scope files may already hold an uncommitted UI overhaul (`git diff --stat -- ptztracker/app.py tests/test_speed.py` non-empty before you start). If so, **do not commit**: leave your change uncommitted and say so in your report. Never `git add -A` or `git add .`.
- [ ] `plans/README.md` row for 006 updated

## STOP conditions

- `eventFilter` no longer has the `isActiveWindow()` early return or the `held`/`zoom_held` names quoted above.
- `tests/test_remote.py` fails after step 3: the remote shares `zoom_held`, which means the key/remote split is wrong. Report; don't patch remote_ui.
- The stop isn't sent after deactivation (pan stays non-zero after `pump(0.6)`): `_start_manual`'s ramp may not send a final 0 when `held` empties. Report what `w.cam.pt` shows.

## Maintenance notes

- Any new "held" keyboard action (e.g. a future iris key) must also be released in `_release_keys`.
- Reviewer: make sure the deactivation hook only fires for `obj is self` (the main window). Child dialogs also get deactivate events.
