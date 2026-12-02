# Plan 009: Camera Home stops tracking first, like a preset recall does

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat adc42fe -- ptztracker/app.py tests/test_presets.py`
> Written against `adc42fe` plus an uncommitted UI overhaul (app.py changed a
> lot). Compare the excerpts below; STOP on a mismatch in those exact lines.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none (if plan 006 is also being executed, do them one after the other: both edit `app.py`)
- **Category**: bug
- **Planned at**: commit `adc42fe` + uncommitted UI overhaul, 2026-12-02

## Why this matters

**Home** (the house button, the `H` key, and the phone remote's Home) sends the camera to its home position. While tracking is on, the worker thread sends a pan/tilt command on **every video frame**, even a zero one. The backends reset their de-duplication on `home()`, so the very next frame's command cancels the home move. Home then appears to do nothing, or jerks and swings back to the speaker. Preset recall already avoids this by turning tracking off first. After this plan Home does the same, so it always completes.

## Current state

- `ptztracker/app.py`, `camera_home` (around line 1031):
  ```python
      def camera_home(self):
          self._manual_reset()
          self.cam.home()
  ```
- The pattern to match, `preset()` in the same file (recall branch, around lines 920-925):
  ```python
          else:
              self.set_tracking(False)
              self._manual_reset()
              sp = self.preset_speed(n)
  ```
- Callers of `camera_home` (all go through the one method, so one fix covers them):
  - `app.py` (around line 968, the Manual card's house button): `home.clicked.connect(self.camera_home)`. A different `home.clicked` around line 636 goes to `go_stage_home`; leave it alone.
  - `app.py` key action map: `"home": self.camera_home,`
  - `ptztracker/remote_ui.py`: `elif a == "home": w.camera_home()`
- The worker sends every frame while tracking: `ptztracker/worker.py` (around line 312) `cam.pan_tilt(pan, tilt)` inside the tracking branch.
- Test pattern: `tests/test_presets.py` `main()` builds `w = appmod.MainWindow()`, swaps in a fake `Cam` that logs calls (`self.log.append(("home",))` in `home()`), sets `w.isActiveWindow = lambda: True`, and drives keys through `w.eventFilter(None, QKeyEvent(...))` with a local `key(k, press=True, shift=False)` helper.

## Commands you will need

| Purpose | Command (Windows, repo root) | Expected |
|---|---|---|
| Preset/key tests | `.venv-win\Scripts\python.exe -m tests.test_presets` | last line `all passed` |
| Remote tests | `.venv-win\Scripts\python.exe -m tests.test_remote` | last line `all passed` |
| All tests | `.venv-win\Scripts\python.exe -m tests.run_all` | exit 0 (needs plan 005) |

(Without plan 005, prefix with `$env:QT_QPA_PLATFORM="offscreen"; $env:PYTHONIOENCODING="utf-8";`.)

## Scope

**In scope**: `ptztracker/app.py` (`camera_home` only), `tests/test_presets.py` (new checks).

**Out of scope**:
- `remote_ui.py`: it already calls `camera_home`.
- `go_stage_home`: it goes through the stage `Homing` machine, which handles tracking itself.
- The worker, the backends (`ptz.py`, `canon_http.py`).

## Git workflow

Branch `advisor/009-home-stops-tracking`; one commit, e.g. `Home stops tracking first so the next frame doesn't cancel the move`. Don't push unless told to.

## Steps

### Step 1: Stop tracking in `camera_home`

```python
    def camera_home(self):
        """Camera home position. Tracking stops first, as with a preset: its next command would cancel the move."""
        self.set_tracking(False)
        self._manual_reset()
        self.cam.home()
```

**Verify**: `.venv-win\Scripts\python.exe -c "import ptztracker.app"` → no error.

### Step 2: Tests

In `tests/test_presets.py` `main()`, insert right after the line `check("H still acts", ("home",) in w.cam.log)` (around line 110). At that point `H` is known to reach the window. Later in the test, Settings has been opened and a combo box may hold focus, and the key filter ignores keys while a `QLineEdit`/`QSpinBox`/`QComboBox` has focus. Add:
```python
    # Home must stop tracking, or the next tracking command cancels the move
    w.set_tracking(True)
    key(Qt.Key_H)
    check("H sends the camera home", w.cam.log[-1] == ("home",), w.cam.log[-2:])
    check("Home turns tracking off first", not w.worker.tracking_enabled and not w.track_btn.isChecked())
```
`H` is the default key for `home` (`ptztracker/keys.py`: `("home", "Camera home", PRESS, ["H"])`). Use `key(...)` exactly as the file's existing checks do.

**Verify**: `.venv-win\Scripts\python.exe -m tests.test_presets` → 2 new `PASS` lines, last line `all passed`. Also `.venv-win\Scripts\python.exe -m tests.test_remote` → `all passed` (the remote's Home goes through the same method).

## Test plan

The two checks above. Regression guard: every existing check in `test_presets` and `test_remote` still passes.

## Done criteria

- [ ] `camera_home` calls `self.set_tracking(False)` before `self.cam.home()` (PowerShell: `Select-String -Path ptztracker/app.py -Pattern "def camera_home" -Context 0,4`)
- [ ] `test_presets` and `test_remote` end `all passed`
- [ ] Run `git status --short` before step 1 and save the output (the working tree may already hold the uncommitted UI overhaul). At the end, the only new or changed entries compared with that snapshot are `ptztracker/app.py`, `tests/test_presets.py` and `plans/README.md`.
- [ ] Commit only if `ptztracker/app.py` had no uncommitted changes before you started (`git diff --stat -- ptztracker/app.py` was empty). Otherwise leave your change uncommitted and say so in your report, so you don't sweep someone else's work into your commit. Never `git add -A` or `git add .`.

## STOP conditions

- `camera_home` already stops tracking, or now does something else (drift).
- The `key()` helper or the fake `Cam.home` logging in `tests/test_presets.py` isn't as described.
- `test_remote` fails afterwards: a remote test may expect tracking to survive Home. Report the failing check; don't change remote behaviour.

## Maintenance notes

- Rule of thumb in this codebase: any action that sends the camera somewhere on its own (preset, home, aim from a click) must turn tracking off first. The worker's every-frame command would otherwise fight it. New "go to" actions should follow `preset()` / `camera_home()`.
