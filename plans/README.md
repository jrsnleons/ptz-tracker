# Implementation Plans

Plans 001–003 came from an Impeccable audit of the PTZ Tracker UI (2026-12-02, score 12/20). Plan 004 is the UI overhaul plan. Plans 005–010 came from a full-codebase audit by the improve skill (2026-12-02). Execute in the order below unless the dependencies say otherwise. Each executor: read the plan fully before starting, honor its STOP conditions, and update your row when done.

Plans 005–010 were reviewed cold by fresh-context agents on 2026-12-02 and tightened: excerpts checked against the live code, PowerShell commands, safe-commit rules for the dirty tree, and a fixed focus blocker in 006's test.

**Precondition for 005–010:** they were written against commit `adc42fe` plus the **uncommitted** UI overhaul from plan 004 (changes in `app.py`, `widgets.py`, `video_view.py`, `planner_ui.py`, `stage.py`, `worker.py`, `remote.py`, `web/remote.html` and tests). Commit that overhaul first, or run the plans in the same working tree. Each plan's drift check compares quoted excerpts against the live file, not just a git diff.

## Execution order & status

| Plan | Title | Priority | Effort | Depends on | Status |
|------|-------|----------|--------|------------|--------|
| 001  | On-air tally on the video | P1 | S | — | DONE (merged into auto-director) |
| 002  | Hint text passes AA contrast | P1 | S | — | DONE (merged into auto-director) |
| 003  | Selection colour passes AA contrast | P1 | S | 002 | DONE (merged; colours since replaced by plan 004's warm tokens) |
| 004  | UI overhaul: from "AI slop" to a booth instrument | P1 | L | — | DONE: committed as 01c9f57 (phases 1–6 + re-audit P2/P3) |
| 005  | One command runs every test, and CI runs it | P1 | S | — | DONE: approved and merged into auto-director 2026-12-02 (commits bf85747..7f8c403). `run_all` → ALL 14 PASSED. CI workflow not run on GitHub yet. |
| 006  | Held camera keys stop when the window loses focus | P1 | S | 005 (runner; optional) | DONE: approved and merged into auto-director 2026-12-02 (commit 894d56f). `run_all` → ALL 14 PASSED. |
| 007  | An update that fails its checksum is never opened | P1 | S | — | DONE: approved and merged into auto-director 2026-12-02 (commit e54e7ca). `run_all` → ALL 14 PASSED. |
| 008  | Removing one phone/tablet actually unpairs it | P1 | S | — | DONE: approved and merged into auto-director 2026-12-02 (commit 539e7f9). `run_all` → ALL 14 PASSED. |
| 009  | Camera Home stops tracking first | P2 | S | — | DONE: approved 2026-12-02. Branch `exec/009-home-stops-tracking` (commit 010f887 on d1ec7d3), not merged. `run_all` → ALL 14 PASSED. |
| 010  | README manual, PRODUCT.md and CLAUDE.md match the app | P2 | S | 004 committed | TODO |

Status values: TODO | IN PROGRESS | DONE | BLOCKED (with one-line reason) | REJECTED (with one-line rationale)

## Dependency notes

- 005 first: it gives every later plan `python -m tests.run_all` and a green Windows baseline. Without it, run single test scripts with `QT_QPA_PLATFORM=offscreen` and `PYTHONIOENCODING=utf-8` set.
- 006 and 009 both edit `ptztracker/app.py` (different methods). Run them one after the other, not in parallel worktrees, or expect a trivial merge.
- 010 describes the UI from 004, so commit 004 before 010 lands.
- 007 and 008 are independent of everything else.

## Not yet planned (from the 2026-12-02 codebase audit, vetted)

Camera keeps moving / stops badly:
- A Canon stop lost to a ~2 s network blip is never re-sent (`canon_http.py:210-223`; two tries, then dropped). S.
- A failed config save in `closeEvent` skips stopping the camera and the worker (`app.py` closeEvent: `_save()` runs before `disconnect_camera()`). S.
- Disconnect can race the worker: a late `pan_tilt` overwrites the stop (`app.py` disconnect_camera: 50 ms sleep, no handshake). M.

Director:
- The director doesn't know the PTZ moved by other means (`director.py` `ptz_at` only set in `_recall`), so it can cut to a mid-move shot. S.
- A failed GoStream cut still counts as on air (`gostream.py` fire-and-forget; `director.py` `_cut`). M.
- Unexpected ProPresenter JSON ends the slide-watch thread silently (`director.py` watcher `run()`). S.

Security:
- Snapshot paths are built from unvalidated ProPresenter UUIDs (`pp_snapshot.py:62,70`). S.
- `release.yml` grants `contents: write` to every job, and actions are pinned by tag (`release.yml:8-9`). S.
- "LAN-only" isn't enforced (binds `0.0.0.0`, no Host/Origin check), and the PIN lockout is fixed and global (`remote.py:252,300-312`). S–M.
- Releases aren't signed: the updater trusts whoever can publish a GitHub release (`updater.py`, `MAC_HELPER` strips quarantine). L, with signing costs.

Tests / debt / tooling:
- No direct tests for `tracking.py` (`CamController`, `PID`, `TargetTracker`) or the VISCA motion bytes. S.
- No tests for the updater's apply step (`apply_windows`, `apply_mac`). M.
- Fixed sleeps in `test_worker` / `test_canon_http` / `test_homing` (flake risk in CI). M.
- Split `app.py` (~2000 lines, highest churn): director block → `director_ui.py` like `remote_ui.RemoteControl`. M each, after 005.

Perf / deps:
- Detection runs at full rate while tracking is off (99.9 % of logged time; `worker.py:221`). S, MED risk.
- Mac (`onnxruntime==1.31.0`) and Windows (`onnxruntime-directml==1.24.4`) run different ONNX Runtime versions, from two hand-synced requirements files. S.

Direction (options for the maintainer, not ranked against bugs):
- Read the GoStream's program bus, so the on-air tally is real and the director pauses after a manual cut (`gostream.py` only sends; `README.md:99`). Spike first. M–L.
- A read-only "Check the gear" button (Canon info, ProPresenter version, GoStream port) that writes a report to the Logs folder, for the items the README marks unconfirmed (`README.md:48,94,107`). M.

## Findings considered and rejected

- Rounded backgrounds behind the video labels: kept; they keep text readable over any picture.
- Impeccable's automatic web scanner: not applicable to a Qt app.
- Rotating `perf.log`: grows ~115 bytes/s, not worth the code.
- Dropping the per-frame `QImage.copy()` in `video_view.py`: small gain, adds a frame-immutability invariant; perf.log shows the live loop healthy (≈30 fps, frame age ≈0–2 ms).
- Size caps on snapshot zips / imported plans: local, low impact; revisit with the UUID validation fix.
- Rendering remote device names as plain text: low impact, and moot once plan 008's Unpair exists; fold into a future `label()` hardening if wanted.
