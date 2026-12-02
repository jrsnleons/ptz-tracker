# Plan 005: One command runs every test, and CI runs it on every push

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat adc42fe -- tests/ .github/workflows/ CLAUDE.md ptztracker/updater.py`
> This plan was written against commit `adc42fe` **plus an uncommitted UI
> overhaul** in the working tree, so a diff here is expected. Compare the
> "Current state" excerpts below against the live files instead; on a
> mismatch in those exact lines, treat it as a STOP condition.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none (do this first; plans 006–009 use its runner)
- **Category**: tests
- **Planned at**: commit `adc42fe` + uncommitted UI overhaul, 2026-12-02

## Why this matters

PTZ Tracker moves a live camera during church services. It has 14 test scripts, but nothing runs them all: each is run by hand, one at a time. CI (`.github/workflows/release.yml`) only runs on release tags and only smoke-tests the built app. So a regression in the Canon writer, the director or key handling ships, and then auto-updates onto the church PC. On Windows, the main dev OS, one script also crashes printing `→` under the cp1252 console, and one check always fails. That teaches people to ignore red. After this plan, one command runs everything, Windows output is safe, the suite is green on Windows, and GitHub runs it on every push and pull request.

## Current state

- `tests/` holds 14 scripts: `test_canon_http.py test_config.py test_director.py test_gostream.py test_homing.py test_keys.py test_picture.py test_presets.py test_remote.py test_sim.py test_speed.py test_ui_anim.py test_updater.py test_worker.py`. Also in `tests/`, and **not** unit tests: `camera_stage_test.py` (drives the real church camera, must never run in CI) and `canon_probe.py` (talks to a real camera).
- `tests/__init__.py` exists and is empty.
- Each script prints `PASS  <name>` / `FAIL  <name>` lines. Its last line is `all passed` or `SOME FAILED`, except `test_homing.py`, which ends with `all passed` or `<n> FAILED`. Each script exits non-zero when a check fails. Still, an uncaught crash after the summary, or a check that never ran, could leave a misleading exit code. **So the runner judges each script by both: exit code 0, and its last non-empty *stdout* line being exactly `all passed`.** Several scripts log warnings to *stderr* (e.g. `test_sim` and `test_director` log ProPresenter timeouts and 404s on purpose). Keep stdout and stderr separate and never judge by stderr.
- Harness pattern (copied in most files), `tests/test_updater.py:16-19`:
  ```python
  def check(name, cond, detail=""):
      global ok
      ok &= bool(cond)
      print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))
  ```
- cp1252 crash: `tests/test_sim.py:107` prints a check name starting with `→`:
  ```python
  check("→ goes to the next slide", w.slides.currentRow() == 2 and any("slide 3" in l for l in w.engine.lines), w.engine.lines)
  ```
  On Windows, when stdout is **piped or redirected** (CI, agents, `> file`) and `PYTHONIOENCODING` isn't set, Python writes cp1252, and this raises `UnicodeEncodeError` mid-run. An interactive console window uses UTF-8 and doesn't show the bug, so always test with a pipe.
- Always-failing check on Windows: `tests/test_updater.py:71`
  ```python
  check("mac bundle from the executable path", updater.mac_bundle("/Applications/PTZ Tracker.app/Contents/MacOS/PTZ Tracker") == "/Applications/PTZ Tracker.app")
  ```
  `ptztracker/updater.py:130-137`:
  ```python
  def mac_bundle(executable=None):
      """.../PTZ Tracker.app from .../PTZ Tracker.app/Contents/MacOS/PTZ Tracker, or None."""
      p = os.path.abspath(executable or sys.executable)
      while p and p != os.path.dirname(p):
          if p.endswith(".app"):
              return p
          p = os.path.dirname(p)
      return None
  ```
  On Windows `os.path.abspath` turns the input into `C:\Applications\PTZ Tracker.app\...`, so the result never equals the POSIX literal. The function is right; the **test** is OS-naive.
- CI: `.github/workflows/release.yml` triggers only on `workflow_dispatch` and `push: tags: ["v*"]`. Its Windows job uses `actions/checkout@v4` and `actions/setup-python@v5` with `python-version: "3.12"`, and installs deps through `packaging/build_win.ps1`. Leave that file alone.
- Windows deps: `requirements-windows.txt` (use it in the new workflow). Mac deps: `requirements.txt`.
- `CLAUDE.md` "Commands" section currently says:
  > Tests are plain scripts, not pytest. Run one from the repo root: `python -m tests.test_keys` (likewise `test_speed`, `test_presets`, `test_picture`, `test_updater`, `test_homing`, `test_worker`, `test_remote`). … Known: `test_updater`'s "mac bundle from the executable path" check fails on Windows.

Repo style: plain-English docstrings, small functions, no pytest, no new dependencies. Match `tests/test_updater.py`.

## Commands you will need

| Purpose | Command (Windows, from repo root) | Expected on success |
|---|---|---|
| One test | `.venv-win\Scripts\python.exe -m tests.test_keys` | last line `all passed` |
| All tests (after step 2) | `.venv-win\Scripts\python.exe -m tests.run_all` | last line `ALL 14 PASSED`, exit 0 |
| Mac equivalent | `.venv/bin/python -m tests.run_all` | same |

On a machine without a display, set `QT_QPA_PLATFORM=offscreen` (the runner sets it for its child processes itself).

## Scope

**In scope** (the only files you should modify or create):
- `tests/__init__.py` (edit)
- `tests/run_all.py` (create)
- `tests/test_updater.py` (edit line 71 only)
- `.github/workflows/tests.yml` (create)
- `CLAUDE.md` (edit the "Commands" test bullet only)

**Out of scope** (do NOT touch):
- `.github/workflows/release.yml`: the release pipeline, hardened in a separate plan.
- `ptztracker/updater.py`: `mac_bundle` is correct; only the test is wrong.
- `tests/camera_stage_test.py`, `tests/canon_probe.py`: they need real hardware. The runner must skip them.
- Converting tests to pytest, or rewriting the copied `check()` helpers.

## Git workflow

- Branch: `advisor/005-test-baseline-and-ci`
- One commit per step is fine. Repo style is a plain sentence, e.g. `Show an on-air tally ring and badge on the video while the auto director runs`.
- Do NOT push or open a PR unless the operator instructed it.

## Steps

### Step 1: Make test output safe on Windows consoles

In `tests/__init__.py` (runs before any `python -m tests.x`), add:

```python
"""Test package. Printing check names with → or – must not crash a Windows (cp1252) console."""
import sys

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")
```

**Verify** (PowerShell; the pipe matters): `Remove-Item Env:PYTHONIOENCODING -ErrorAction SilentlyContinue; $env:QT_QPA_PLATFORM="offscreen"; .venv-win\Scripts\python.exe -m tests.test_sim 2>$null | Select-Object -Last 1` → `all passed`. Before this step the same command shows a traceback or another line, not `all passed`. You may confirm that first.

### Step 2: Fix the OS-naive updater check

In `tests/test_updater.py`, replace line 71 (the `check("mac bundle from the executable path", ...)` line) with a check that builds the path for the current OS:

```python
    exe = os.path.join(os.path.abspath(os.sep), "Applications", "PTZ Tracker.app", "Contents", "MacOS", "PTZ Tracker")
    want = os.path.join(os.path.abspath(os.sep), "Applications", "PTZ Tracker.app")
    check("mac bundle from the executable path", updater.mac_bundle(exe) == want, updater.mac_bundle(exe))
```

**Verify**: `.venv-win\Scripts\python.exe -m tests.test_updater` → no `FAIL` lines, last line `all passed`.

### Step 3: Add the runner

Create `tests/run_all.py`:

- Finds `tests/test_*.py` next to itself (`pathlib.Path(__file__).parent.glob("test_*.py")`), sorted. This automatically excludes `camera_stage_test.py` and `canon_probe.py`.
- Runs each with `subprocess.run([sys.executable, "-m", f"tests.{stem}"], cwd=<repo root>, env=<copy of os.environ plus QT_QPA_PLATFORM=offscreen, PYTHONIOENCODING=utf-8, PTZ_NO_UPDATE_CHECK=1>, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", timeout=300)`. Keep stdout and stderr **separate**: do not use `stderr=subprocess.STDOUT`.
- A script passes only if `returncode == 0` **and** the last non-empty line of its **stdout** is exactly `all passed`.
- For each script, print one line: `PASS  test_x  (3.2 s)` or `FAIL  test_x  (…)`. For a failed script, also print its `FAIL` lines, plus the last 20 lines of stdout and of stderr, indented.
- At the end, print `ALL <n> PASSED` or `<k> OF <n> FAILED: name, name`, and `sys.exit(0 if all passed else 1)`.
- A timeout counts as a failure (`FAIL  test_x  (timed out)`); the runner continues with the next script.
- Optional `sys.argv[1:]` names (e.g. `test_keys test_speed`) restrict the run to those scripts.
- Keep it under ~70 lines, stdlib only, with a module docstring showing usage like the other tests: `python -m tests.run_all [test_name ...]`.

**Verify**: `.venv-win\Scripts\python.exe -m tests.run_all` → 14 `PASS` lines, final line `ALL 14 PASSED`, `echo $LASTEXITCODE` → `0`.
**Verify the failure path**: temporarily break one assertion locally, e.g. edit `tests/test_config.py` so one `check(` gets `False`, then run `.venv-win\Scripts\python.exe -m tests.run_all test_config` → `FAIL  test_config`, exit code 1. **Revert that edit** (`git checkout -- tests/test_config.py`) and confirm `git status` doesn't list it.

### Step 4: Run it in CI on every push and pull request

Create `.github/workflows/tests.yml`:

```yaml
name: Tests
# Every test script in tests/ (not the real-camera ones), on the OS the church PC runs.
on:
  push:
  pull_request:
permissions:
  contents: read
jobs:
  windows:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: python -m pip install -r requirements-windows.txt
      - run: python -m tests.run_all
```

Do not add a macOS job in this plan. The Mac build is already exercised by `release.yml`. Adding one is a maintainer decision (it costs 10× the runner minutes).

**Verify locally**: PyYAML isn't installed in `.venv-win`, so check the file by eye: 2-space indentation, matching the block above exactly. Do not install anything to check it.
**Verify in CI** (only if the operator allows pushing): the "Tests" workflow run on the branch is green.

### Step 5: Point CLAUDE.md at the runner

In `CLAUDE.md`, replace the bullet that begins `- Tests are plain scripts, not pytest.` with:

```markdown
- Tests are plain scripts, not pytest. Run all of them: `python -m tests.run_all` (or name some: `python -m tests.run_all test_keys test_speed`); run one directly with `python -m tests.test_keys`. Each script prints PASS/FAIL lines and ends with `all passed`. The runner sets `QT_QPA_PLATFORM=offscreen` and UTF-8 output. CI runs it on every push (`.github/workflows/tests.yml`). `camera_stage_test.py` and `canon_probe.py` need the real camera and are not part of the run.
```

Remove the sentence "Known: `test_updater`'s … fails on Windows." (step 2 fixed it).

**Verify**: `Select-String -Path CLAUDE.md -Pattern "run_all"` → one match; `Select-String -Path CLAUDE.md -Pattern "fails on Windows"` → no match.

## Test plan

- No new unit tests. The runner is the deliverable, and step 3 checks both its pass and its fail paths.
- Regression covered: `test_sim` under cp1252 (step 1), and `test_updater` on Windows (step 2).

## Done criteria

- [ ] `.venv-win\Scripts\python.exe -m tests.run_all` exits 0 and prints `ALL 14 PASSED` (the count may be higher if tests were added since).
- [ ] With `PYTHONIOENCODING` unset, `.venv-win\Scripts\python.exe -m tests.test_sim 2>$null | Select-Object -Last 1` prints `all passed`.
- [ ] `.github/workflows/tests.yml` exists, triggers on `push` and `pull_request`, and runs `python -m tests.run_all`.
- [ ] Run `git status --short` before step 1 and save it: the tree may already hold an uncommitted UI overhaul and plan files. At the end, the only new or changed entries compared with that snapshot are the five in-scope paths and `plans/README.md`. Stage with `git add <path>` for those paths only; never `git add -A` or `git add .`.
- [ ] `plans/README.md` status row for 005 updated.

## STOP conditions

- Any test fails on a clean checkout **before** your changes, for a reason other than the two known ones (cp1252 crash, mac bundle check). Report which test and its output. Don't fix app code here.
- A test hangs past the 300 s timeout locally.
- In CI, `pip install -r requirements-windows.txt` fails (e.g. `cyndilib` or `onnxruntime-directml` won't install on the runner), or a test fails only in CI because there is no NDI runtime or no GPU. Report the log; don't skip tests to go green.
- The runner would need a third-party package.

## Maintenance notes

- New test scripts are picked up automatically if named `tests/test_*.py` and they end by printing `all passed`. Scripts that need hardware must not use the `test_` prefix.
- `tests/test_worker.py` and `tests/test_canon_http.py` use real-time sleeps. If CI flakes, the fix is deterministic waits in those tests (a known follow-up), not retries in the runner.
- Reviewer: check that the runner judges by the final `all passed` line, not only the exit code (several scripts exit 0 even when checks fail).
