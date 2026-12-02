# Plan 007: An update that fails its checksum is deleted, never opened

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat adc42fe -- ptztracker/updater.py ptztracker/update_ui.py tests/test_updater.py`
> Written against `adc42fe` plus an uncommitted UI overhaul (these three files
> were not part of it). If any of them changed, compare the excerpts below and
> STOP on a mismatch.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none (plan 005 makes `test_updater` green on Windows; without it, expect its known "mac bundle" FAIL line only)
- **Category**: security / bug
- **Planned at**: commit `adc42fe` + uncommitted UI overhaul, 2026-12-02

## Why this matters

The in-app updater downloads the new installer, checks its SHA-256 against `latest.json`, and only then installs it. That check is the app's only defence against a corrupted or tampered download. But when the checksum fails, the error path passes the downloaded file to a fallback that **opens it**. On Windows that launches the unverified `.exe`, with only a warning dialog in front of it. After this plan, a file that didn't verify (or didn't finish downloading) is deleted, and the fallback opens the release web page instead. The downloaded file is still opened by hand only when it *did* verify and the automatic install step failed.

## Current state

- `ptztracker/updater.py` — pure updater logic, no Qt. Relevant parts (around lines 100-127):
  ```python
  def verify_sha256(path, expected):
      """True only when a hash was given and the file matches it. A release without one is not trusted."""
      return bool(expected) and sha256_file(path) == expected.lower()
  ...
  def download(url, dest, progress=None, timeout=20):
      """Downloads to dest, calling progress(fraction 0..1) as it goes."""
      req = urllib.request.Request(url, headers={"User-Agent": "PTZ-Tracker-updater"})
      with urllib.request.urlopen(req, timeout=timeout) as r, open(dest, "wb") as f:
          ...
      return dest
  ```
- `ptztracker/update_ui.py` — `UpdateMixin` (Qt). In `update_now()` (around lines 158-166):
  ```python
          def go():
              try:
                  updater.download(rel.url(name), dest, lambda f: self.update_progress.emit(int(f * 100)))
                  if not updater.verify_sha256(dest, sha):
                      raise RuntimeError("the download did not match its checksum")
                  self.update_ready.emit(dest, "")
              except Exception as e:
                  self.update_ready.emit(dest if os.path.exists(dest) else "", str(e) or type(e).__name__)
  ```
  and the receiver (around lines 173-200):
  ```python
      def _update_ready(self, path, err):
          try:
              if err:
                  raise RuntimeError(err)
              ...apply_windows(path) / apply_mac(path)...
          except Exception as e:
              ...
              self._update_fallback(path or self.release.page, f"The update couldn't be installed automatically ({e}).")

      def _update_fallback(self, target, message):
          """Open the downloaded file (or the release page) so the update can be done by hand."""
          if message:
              QMessageBox.warning(self, "Update", message + "\n\nIt will open now so you can finish by hand.")
          if target and os.path.exists(target):
              QDesktopServices.openUrl(QUrl.fromLocalFile(target))
          else:
              QDesktopServices.openUrl(QUrl(target or updater.RELEASES_PAGE))
  ```
  The bug: `go()`'s `except` passes `dest` even when the exception was the checksum failure or a broken download.
- Test conventions: `tests/test_updater.py` (plain script, `check(name, cond, detail)`, ends with `print("all passed" if ok else "SOME FAILED")` and `sys.exit`). A local HTTP server pattern to copy is in `tests/test_canon_http.py:103-105`:
  ```python
      srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Camera)
      threading.Thread(target=srv.serve_forever, daemon=True).start()
      host = f"127.0.0.1:{srv.server_address[1]}"
  ```

## Commands you will need

| Purpose | Command (Windows, repo root) | Expected |
|---|---|---|
| Updater test | `.venv-win\Scripts\python.exe -m tests.test_updater` | last line `all passed` (if plan 005 isn't done: only the known "mac bundle" FAIL) |
| All tests | `.venv-win\Scripts\python.exe -m tests.run_all` | exit 0 (needs plan 005) |

## Scope

**In scope**: `ptztracker/updater.py` (add one function), `ptztracker/update_ui.py` (`go()` inside `update_now` only), `tests/test_updater.py` (new checks).

**Out of scope**:
- `_update_fallback` and `_update_ready`: their behaviour is correct once `go()` stops passing unverified files.
- Signing releases, or any change to `latest.json`, `packaging/` or `release.yml`: separate, larger work.
- `apply_windows` / `apply_mac`.

## Git workflow

Branch `advisor/007-never-open-unverified-update`. One commit, e.g. `Delete an update that fails its checksum instead of opening it`. Don't push unless told to.

## Steps

### Step 1: Add `download_verified` to updater.py

Below `download(...)`, add:
```python
def download_verified(url, dest, expected_sha256, progress=None, timeout=20):
    """Downloads to dest and checks its SHA-256. On any failure (network, partial file, wrong or missing hash) the
    file is deleted and the error raised, so nothing unverified is ever left behind to be opened."""
    try:
        download(url, dest, progress, timeout)
        if not verify_sha256(dest, expected_sha256):
            raise RuntimeError("the download did not match its checksum")
    except Exception:
        try:
            os.remove(dest)
        except OSError:
            pass
        raise
    return dest
```
`os` is already imported in updater.py (line 8, `import os`).

**Verify**: `.venv-win\Scripts\python.exe -c "from ptztracker import updater; print(updater.download_verified.__name__)"` → `download_verified`.

### Step 2: Use it in update_ui and never hand on an unverified path

Replace the body of `go()` in `update_now()` with:
```python
        def go():
            try:
                updater.download_verified(rel.url(name), dest, sha, lambda f: self.update_progress.emit(int(f * 100)))
                self.update_ready.emit(dest, "")
            except Exception as e:
                self.update_ready.emit("", str(e) or type(e).__name__)  # "" → the fallback opens the release page
```

**Verify**: `Select-String -Path ptztracker/update_ui.py -SimpleMatch -Pattern "dest if os.path.exists(dest)"` → no output. `.venv-win\Scripts\python.exe -c "import ptztracker.update_ui"` → no error.

### Step 3: Tests

In `tests/test_updater.py`, add a function `download_checks()` and call it from `main()` just before `release_files()`. Set it up like this:
```python
def download_checks():
    served = tempfile.mkdtemp()
    with open(os.path.join(served, "x.bin"), "wb") as fh:
        fh.write(b"hello")
    good = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"  # sha256 of b"hello"

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):  # no request lines on stderr
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=served))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    dest = os.path.join(tempfile.mkdtemp(), "x.bin")  # a different folder from the served one
    ...
    srv.shutdown()
```
Use `base + "/x.bin"` for the real file and `base + "/missing.bin"` for the 404. Then check:
1. `download_verified(url, dest, <right hash>)` returns `dest`, and the file exists with the right bytes.
2. A wrong hash raises, and **`dest` no longer exists**.
3. An empty hash (`""`) raises, and `dest` no longer exists.
4. A URL that 404s raises, and `dest` doesn't exist.

For checks 2–4, wrap the call in `try: ... except Exception: raised = True`. Before each check, delete `dest` if it is left over from the previous one. Add `import functools`, `import http.server` and `import threading` as separate lines, in alphabetical order among the existing stdlib imports (`json`, `os`, `sys`, `tempfile`), above `from ptztracker import updater`.

**Verify**: `.venv-win\Scripts\python.exe -m tests.test_updater` → 4 new `PASS` lines, last line `all passed` (or only the known mac-bundle FAIL if plan 005 isn't done).

## Test plan

The four checks in step 3 (happy path, wrong hash, missing hash, broken download), modelled on `tests/test_canon_http.py`'s local server. The Qt path in `update_ui.go()` is covered by inspection: it now has one call and an `except` that always emits `""`.

## Done criteria

- [ ] `Select-String -Path ptztracker/updater.py -Pattern "def download_verified"` → 1 match
- [ ] `Select-String -Path ptztracker/update_ui.py -Pattern "download_verified"` → 1 match
- [ ] `Select-String -Path ptztracker/update_ui.py -SimpleMatch -Pattern "dest if os.path.exists(dest)"` → no output
- [ ] `.venv-win\Scripts\python.exe -m tests.test_updater` → `all passed` (with plan 005) and the 4 new checks present
- [ ] Run `git status --short` before step 1 and save it (the tree may hold an uncommitted UI overhaul). At the end, the only new or changed entries compared with it are the three in-scope files and `plans/README.md`. They are untouched by the overhaul, so committing them by name (`git add <path>`) is safe. Never `git add -A` or `git add .`.

## STOP conditions

- `update_now()` no longer contains the `go()` excerpt above (someone reworked the updater).
- The local HTTP server can't bind on the test machine (firewall). Report it; don't switch to a mocked `urlopen` without saying so.
- You find another caller that opens a *downloaded* file and passes an unverified path. Report it rather than widening scope. Check with `Select-String -Path ptztracker\*.py -Pattern "fromLocalFile"`. Expected, harmless matches:
  - `update_ui.py` (`_update_fallback`)
  - `app.py` (opens the log folder)
  - `sim.py` (opens a local media file)

  Only a match outside these counts.

## Maintenance notes

- `_update_fallback` still opens a local file when `_update_ready`'s *apply* step fails. That path only ever receives a verified file now; keep it that way if the code is refactored.
- Deferred: proving *who* published a release (signing `latest.json` or the installers). The checksum only proves the file wasn't damaged in transit. It's a separate, larger decision (signing keys, CI secrets, certificate cost).
