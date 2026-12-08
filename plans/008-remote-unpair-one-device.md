# Plan 008: Removing one phone or tablet from the PC actually removes it

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat adc42fe -- ptztracker/remote.py ptztracker/remote_ui.py ptztracker/web/remote.html tests/test_remote.py`
> Written against `adc42fe` plus an uncommitted UI overhaul. `remote.html`
> and `remote.py` changed colours only in that overhaul (CSS variables,
> manifest colours, pinch-zoom blocking). Compare the excerpts below with the
> live code; STOP on a mismatch in those lines.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none (plan 005's runner is handy)
- **Category**: security / bug
- **Planned at**: commit `adc42fe` + uncommitted UI overhaul, 2026-12-02

## Why this matters

Phones and tablets pair with the PC once (PIN), get a permanent token, and can then move the camera. In *Settings → Remote*, each connected device has a **Disconnect** button. It only closes the socket with code 4001, and the phone page treats 4001 as "reconnect", so the device is back within seconds with the same token. The only way to really remove a device is **Forget all paired devices**, which also cuts off the operator's own tablet mid-service. If an unknown or misbehaving device is moving the camera, the obvious button does nothing. After this plan the button is **Unpair**: it deletes that device's token on the server and in the saved config, and closes it with code 4003. The page already handles 4003 by forgetting its token and showing the PIN screen.

## Current state

- `ptztracker/remote.py` — aiohttp server on its own thread. Key parts:
  - `RemoteServer.__init__`: `self._tokens = dict(tokens or {})  # token -> device name`, guarded by `self._lock`. `self.clients = {}  # id -> Client (touched only on the server loop)`.
  - Each `Client` gets `client.token = request.query.get("token")` in `_ws` (around line 354).
  - Methods called from the Qt thread (around lines 189-203):
    ```python
        def set_tokens(self, tokens):
            with self._lock:
                self._tokens = dict(tokens)
            self._call(self._kick_unknown)
        ...
        def kick(self, cid):
            self._call(lambda: self._close(cid))

        def client_list(self):
            """[(id, name, controlling recently)] — read from the Qt thread; a stale view is fine."""
            now = time.monotonic()
            return [(c.id, c.name, now - c.last_cmd < 3.0) for c in list(self.clients.values())]
    ```
  - On the loop (around lines 398-406):
    ```python
        def _close(self, cid):
            c = self.clients.get(cid)
            if c:
                asyncio.ensure_future(c.ws.close(code=4001, message=b"Disconnected from the PC"))

        def _kick_unknown(self):
            for c in list(self.clients.values()):
                if self._token_name(getattr(c, "token", None)) is None:
                    asyncio.ensure_future(c.ws.close(code=4003, message=b"Unpaired"))
    ```
- `ptztracker/remote_ui.py` — the Qt side (`RemoteControl`). The device list (around lines 375-392):
  ```python
        for cid, name, active in clients:
            row = QWidget()
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 0, 0, 0)
            h.addWidget(label(f"{'●' if active else '○'}  {name}"), 1)
            kick = QPushButton("Disconnect")
            kick.setObjectName("link")
            kick.clicked.connect(lambda _=False, c=cid: self.server and self.server.kick(c))
            h.addWidget(kick)
            self.clients_box.addWidget(row)
  ```
  Tokens are saved in `self.cfg["tokens"]` (`_paired` adds them, `forget_all` clears them and calls `self.win._save()` and `self.server.set_tokens({})`). Match `forget_all`'s style for the new method.
- `ptztracker/web/remote.html` (around line 343), already correct and **not changed** by this plan:
  ```js
        if (e.code === 4003) { store.del("ptz_token"); token = null; return showPair("This device was unpaired on the PC."); }
        if (e.code === 4001) setBanner("Disconnected from the PC · reconnecting…");
  ```
- Tests: `tests/test_remote.py`, function `test_server(app)` (around lines 97-156). It starts a real `rm.RemoteServer` on a free port, pairs with `aiohttp`, and checks "Forget all invalidates old tokens" via `/api/check` returning 401. Copy that structure.

## Commands you will need

| Purpose | Command (Windows, repo root) | Expected |
|---|---|---|
| Remote tests | `.venv-win\Scripts\python.exe -m tests.test_remote` | last line `all passed` |
| All tests | `.venv-win\Scripts\python.exe -m tests.run_all` | exit 0 (needs plan 005) |

(Without plan 005, prefix single-test commands with `$env:QT_QPA_PLATFORM="offscreen"; $env:PYTHONIOENCODING="utf-8";`. Commands below are PowerShell; `grep` is not available there.)

## Scope

**In scope**: `ptztracker/remote.py` (add `unpair`), `ptztracker/remote_ui.py` (button + one method), `tests/test_remote.py` (new checks).

**Out of scope**:
- `ptztracker/web/remote.html`: its 4003 handling already does the right thing.
- Listing paired-but-not-connected devices, expiring tokens, LAN-only enforcement and PIN lockout changes: separate findings.
- `forget_all`: keep it as is.

## Git workflow

Branch `advisor/008-remote-unpair-one-device`; one commit, e.g. `Unpair removes that device's token so it can't reconnect without the PIN`. Don't push unless told to.

## Steps

### Step 1: `RemoteServer.unpair(cid)`

In `remote.py`, next to `kick`, add a Qt-thread method:
```python
    def unpair(self, cid):
        """Forgets the token of connected device cid and closes it with 4003, so the page drops its token and asks
        for the PIN again. Returns the token removed (for the saved config), or None if that device is gone."""
        c = self.clients.get(cid)  # read from the Qt thread like client_list(); a stale view is fine
        token = getattr(c, "token", None)
        if not token:
            return None
        with self._lock:
            self._tokens.pop(token, None)
        self._call(self._kick_unknown)  # closes every socket whose token is no longer known, with 4003
        return token
```
Leave `kick` in place (only `remote_ui.py` calls it today: `Select-String -Path ptztracker/*.py,tests/*.py -SimpleMatch -Pattern ".kick("`).

**Verify**: `.venv-win\Scripts\python.exe -c "from ptztracker import remote; print(hasattr(remote.RemoteServer, 'unpair'))"` → `True`.

### Step 2: The Settings button becomes "Unpair"

In `remote_ui.py`:
- Add a method next to `forget_all`:
  ```python
    def unpair(self, cid):
        """Removes one device: its token goes from the server and the saved config; it needs the PIN to come back."""
        token = self.server.unpair(cid) if self.server else None
        if token:
            name = self.cfg["tokens"].pop(token, "the device")
            self.win._save()
            self.win.statusBar().showMessage(f"Unpaired {name}. It needs the PIN to control the camera again")
        self._refresh_clients()
  ```
- In `_refresh_clients`, change the button to:
  ```python
            kick = QPushButton("Unpair")
            kick.setObjectName("link")
            kick.setToolTip("Disconnects this device and forgets it: it needs the PIN to control the camera again")
            kick.clicked.connect(lambda _=False, c=cid: self.unpair(c))
  ```

**Verify**: `Select-String -Path ptztracker/remote_ui.py -Pattern '"Disconnect"'` → no output; `.venv-win\Scripts\python.exe -c "import ptztracker.remote_ui"` → no error.

### Step 3: Tests

In `tests/test_remote.py`, `test_server(app)`: put the new code **outside** `run()`, between the line `check("pairing is reported with the device name", paired == ["Test iPad"])` and the line `srv.set_tokens({})`. Do not put it inside `run()`: the existing check `len(left) == 1` ("leaving is reported") would then see the second device leave too and fail.

1. First call `srv.set_pin("4817")`. **This is required**: the lockout test inside `run()` leaves pairing locked for 30 s, and `set_pin` clears that lock while keeping the same PIN.
2. Write a new coroutine `async def unpair_one(first_token):` and run it on the existing loop: `phone_token = loop.run_until_complete(unpair_one(token))`, where `token` is the value `run()` returned. Inside it, with an `aiohttp.ClientSession() as s`:
   - Pair a second device: `POST base + "/api/pair"` with `{"pin": "4817", "name": "Phone"}`. Read `phone_token` from the JSON.
   - `async with s.ws_connect(base + f"/ws?token={phone_token}") as ws:`
     - Poll until **exactly one** client is connected: `for _ in range(20): if len(srv.clients) == 1: break; await asyncio.sleep(0.1)`. Use `asyncio.sleep`, not `pump()`: only the server thread fills `srv.clients`. The first device closed earlier, so the one entry is the phone.
     - `tok = srv.unpair(next(iter(srv.clients)))`; `check("unpair returns that device's token", tok == phone_token)`.
     - `await ws.receive(timeout=2)`, then `check("the device is closed with 4003 (forget your token)", ws.close_code == 4003, ws.close_code)`.
   - `GET base + "/api/check"` with `params={"token": phone_token}` → `check("its token no longer works", r.status == 401)`.
   - Same with `params={"token": first_token}` → `check("the other paired device is untouched", r.status == 200)`.
   - `return phone_token`.
3. After it: `check("unpair of a device that has gone is a no-op", srv.unpair("nope") is None)`.

For the UI side, in `test_window(app)`, insert right after the check `turning it on starts the server` (the line after `r.enable_check.setChecked(True)`) and before `r.enable_check.setChecked(False)`. `r.server` is running only between those two lines. Add this direct check of the config bookkeeping:
```python
    r.cfg["tokens"]["t1"] = "Old phone"
    r.server.unpair = lambda cid: "t1"   # stand-in: no device is connected in this test
    r.unpair("x")
    check("Unpair drops the device from the saved tokens", "t1" not in r.cfg["tokens"])
```

**Verify**: `.venv-win\Scripts\python.exe -m tests.test_remote` → new `PASS` lines, last line `all passed`.

## Test plan

Server: unpair returns the right token, closes with 4003, invalidates only that token, and is a no-op for an unknown id. UI: the token is removed from `cfg["tokens"]`. Pattern: the existing `test_server` / `test_window` in `tests/test_remote.py`.

## Done criteria

- [ ] `(Select-String -Path ptztracker/remote.py,ptztracker/remote_ui.py -Pattern "def unpair").Count` → `2`
- [ ] `Select-String -Path ptztracker/remote_ui.py -Pattern '"Disconnect"'` → no output
- [ ] `.venv-win\Scripts\python.exe -m tests.test_remote` → `all passed`, including the new checks
- [ ] Run `git status --short` before step 1 and save it (the tree may hold the uncommitted UI overhaul, which also touched `remote.py` and `remote.html`). At the end, the only new or changed entries compared with that snapshot are the three in-scope files and `plans/README.md`.
- [ ] Commit only if `remote.py`, `remote_ui.py` and `tests/test_remote.py` had no uncommitted changes before you started. Otherwise leave your change uncommitted and say so. Never `git add -A` or `git add .`.

## STOP conditions

- `Client` objects don't carry `.token` (the `_ws` handler changed).
- The websocket in the test closes with a code other than 4003, or doesn't close within 2 s. Report the observed code; don't change `remote.html`.
- Making the test pass seems to need changes to `_check_pin` / lockout timing.

## Maintenance notes

- Code 4003 is the contract between `remote.py` and `remote.html` for "forget your token". Code 4001 is "reconnect". Don't reuse either for anything else.
- Follow-ups not done here: show paired devices that aren't connected right now (from `cfg["tokens"]`) with their own Unpair; record pairing / last-seen times; make "LAN-only" an enforced rule (source address and Host checks) with a per-source, growing PIN lockout.
