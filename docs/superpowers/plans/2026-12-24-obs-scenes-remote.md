# OBS Scenes on the Phone Remote: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A *Scenes* tab on the phone remote that shows OBS's scenes and switches to the one you tap.

**Architecture:** `obs_link.OBSLink` (already connected to OBS for chapter times) also keeps the scene list and sends the
switch. `SwitcherLinks` owns the *allow* setting and relays to the Qt thread. `remote.py` / `remote_ui.py` carry a new
`scene` action and an `obs` block in the state; `web/remote.html` draws the tab.

**Tech Stack:** Python 3.12, aiohttp, PySide6, obs-websocket 5, plain HTML/JS.

**Spec:** docs/superpowers/specs/2026-12-24-obs-scenes-remote-design.md

## Global Constraints
- `cfg["obs"]["phone_scenes"]` defaults to `False`; the PC enforces it. Old configs keep loading.
- Scenes in OBS's own order: `GetSceneList` has `sceneIndex` 0 at the bottom of OBS's list, so sort by it, highest first.
- The live mark only ever comes from OBS. Scene switching does not need *Take control*.
- GoStream, ON AIR ring and chapter times unchanged. Tests are plain scripts ending in `all passed`.

## Review Focus
1. Several quick switches in a row: the phone must end on the real live scene, not one step behind (Task 1).
2. A scene renamed or deleted just before the tap: a clear message, no change (Task 1).
3. OBS closed while the tab is open: names stay, greyed, no live mark, reason shown (Tasks 1 and 3).
4. Odd scene names (emoji, `<b>`, very long): shown as text, never as HTML, and still switchable (Task 3).
5. The setting turned off while a phone is on the tab: the tab goes away and a late tap is refused (Tasks 2 and 3).

---

### Task 1: The OBS link reads and switches scenes
**Files:** Modify `ptztracker/obs_link.py`. Test: `tests/test_switcher.py` (extend `FakeOBS` with `GetSceneList`,
`SetCurrentProgramScene` (error code 600 for an unknown name), rename and scene events).

**Produces:** `OBSLink(address, password, on_status, on_scenes=None)`; `on_scenes()` is called from the link's thread after
`link.scenes: list[str]` or `link.scene: str | None` changed. `link.switch_scene(name: str, done)`; `done(ok: bool, error: str)`
is called exactly once, from any thread.

- [ ] Failing tests: scenes in OBS's order; live scene known; a switch in OBS arrives in under 1.5 s; ten quick switches end
  on the last one; rename shows up; `switch_scene` changes OBS and reports ok; unknown scene reports `no scene called`;
  after OBS goes away `scene is None`, `scenes` kept, and `switch_scene` reports not connected.
- [ ] Run `python -m tests.test_switcher`: fails on `on_scenes`.
- [ ] Implement. `CurrentProgramSceneChanged` updates `scene` straight from the event; every scene event also re-reads the
  list. Clear `_kick` *before* refreshing, not after, or an event that lands during a refresh is lost.
- [ ] Run: passes. Commit.

### Task 2: The setting, and the phone's `scene` action on the PC
**Files:** Modify `ptztracker/obs_link.py` (`DEFAULTS["phone_scenes"] = False`), `switcher_ui.py`, `remote.py`, `remote_ui.py`.
Tests: `tests/test_remote.py`, `tests/test_switcher.py`.

**Consumes:** Task 1. **Produces:** message `{"t": "act", "a": "scene", "name": str}`; state key `obs`:
`{"allowed": False}` or `{"allowed": True, "connected": bool, "detail": str, "scenes": [str], "scene": str | None}`.
`SwitcherLinks.obs_state() -> dict`, `SwitcherLinks.switch_scene(name, cid)`, signal `scene_failed(cid, text)`.

- [ ] Failing tests: `clean_command` keeps the name, refuses empty / non-text / over 256 characters; a phone that is not driving
  can switch; refused with a toast while the setting is off; a failure reaches that phone as a toast; state has the scenes
  only when allowed; turning the setting on also turns the OBS connection on; an old config without the key loads as off.
- [ ] Implement. Settings → Switcher: section *OBS*, switch *Connect to OBS*, new switch *Let phones switch OBS scenes*.
- [ ] Run both scripts: pass. Commit.

### Task 3: The Scenes tab on the page
**Files:** Modify `ptztracker/web/remote.html`. Checked in a real browser at phone and tablet size (scratch script, not committed).

- [ ] Third tab *Scenes* (phone portrait); a *Scenes* box under the presets (tablet). Hidden while not allowed.
- [ ] Buttons built with `textContent`; rebuilt only when the list changes, so a state update never swallows a tap.
- [ ] Greyed with the reason when OBS or the PC is not connected; live scene has a red border and `● LIVE`.
- [ ] Browser check of every Review Focus line. Commit.

### Task 4: Real OBS, manual, full suite
- [ ] Run the whole chain (page → server → link) against OBS 30 on a virtual screen: list order, switch, studio mode, rename, OBS quitting.
- [ ] Update README (remote and OBS sections), CLAUDE.md, the `config.py` comment.
- [ ] All test scripts pass. Commit and push `claude/stoic-edison-lgnoe1`.
