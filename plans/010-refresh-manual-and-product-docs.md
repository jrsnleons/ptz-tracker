# Plan 010: The README manual, PRODUCT.md and CLAUDE.md match the app as it is now

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md` — unless a reviewer dispatched you and told you they
> maintain the index.
>
> **Drift check (run first)**: `git diff --stat adc42fe -- README.md PRODUCT.md CLAUDE.md docs/DESIGN-1.2.md`
> Written against `adc42fe` plus an uncommitted UI overhaul (these docs were
> not edited by it). If plan 005 has landed, CLAUDE.md's test bullet will
> differ: that's expected; leave that bullet alone. Otherwise, if a quoted
> passage below no longer exists verbatim, STOP.

## Status

- **Priority**: P2
- **Effort**: S
- **Risk**: LOW (docs only)
- **Depends on**: none. Run it **after** the UI overhaul is committed, so the docs describe what ships. If plans 006 or 009 land first, nothing here changes.
- **Category**: docs
- **Planned at**: commit `adc42fe` + uncommitted UI overhaul, 2026-12-02

## Why this matters

`README.md` is the user manual that church volunteers and the developer use. CLAUDE.md says: "README.md is the user manual and is detailed; read it before changing behaviour". It has drifted from the app in ways that cause wrong actions during a live service. The worst: it says `B` switches the preset bank, but `B` is now *Pan / tilt faster*, so a volunteer following the manual speeds the camera up instead. It also describes:
- a Settings *Save* button that no longer exists;
- "dot meters" that are now speed dials;
- a lime frame and lime preset highlight (the look is now cream);
- button names that changed (*Program monitor…*, *Draw stage…*, *Edit stage*, the Planner's snapshot buttons);
- version 1.2 and an old branch rule.

PRODUCT.md (read by design and audit tools) still claims "five manual speed levels" and leaves out the Canon API. After this plan the docs describe the current app.

## Current state

Facts about the app today (verified in code). Use them; don't invent others:

- **Version**: `ptztracker/version.py` → `1.5.3`.
- **Keys** (`ptztracker/keys.py` defaults): `V` / `B` = pan/tilt slower / faster; `F` / `G` = zoom slower / faster; `H` = camera home; `X` = stop; `Space` = track; `Esc` = release; *Next preset bank* has **no default key**; `F1` = GoStream AUTO; `F2` = auto director on/off; `1`–`0` recall presets 1–10 (or 11–20 in bank 2); `Shift`+number stores.
- **Top bar**: clock at the left, then the connection chip; at the right an *Auto director* switch, then a rounded group of three buttons: **Monitor**, **Planner**, **Settings**.
- **Right-hand column (rail)**: the status card shows *Target* plus two **speed dials**, *Pan / tilt* (1–16) and *Zoom* (1–100 %). Drag a dial up/down or scroll on it; zoom scrolls in 5 % steps. Below that: Presets, Manual (arrow pad with a house button for Home, zoom and focus buttons), then *Picture* and *Stage*, which fold open.
- **Presets**: named presets are filled, empty slots are outlined with a grey number, the last recalled preset is drawn **cream**, and the stage slot is outlined **amber**. Under the grid: a **Store** button (then press a slot) and a **Bank** button. Over the Canon API: a switch *Recall at the camera's saved speed* and, when it's off, a speed slider used for every recall. In a short window, presets show on one line (`1 Pulpit`).
- **Video**: no frame while tracking. Corner brackets plus a *Following* tag on the person, and *● TRACKING* with a clock. A red ring and an *ON AIR* badge while the auto director has this camera on program.
- **Stage card**: buttons **Draw…** and **Edit edges** (it reads *Done editing* while editing).
- **Settings**: one **Done** button. Settings also saves when closed with Esc or the window's close button. If saving fails it says why and stays open.
- **Planner**: *Load songs* (main button), *Open live song*, and a **Files** menu with *Save snapshot…*, *Open snapshot…*, *Export plans…*, *Import plans…*.
- **Branches**: the current branch is `auto-director`; `master` and `windows-port` also exist on the remote. **Do not state which branch is the source of truth.** The maintainer hasn't said (see step 4).

Stale passages to fix (line numbers as of planning; find them by text if they moved):

| File:line | Says now | Fix to |
|---|---|---|
| `README.md:3` | "PTZ Tracker 1.2: head tracking…" | "PTZ Tracker: head tracking…" (no version number; `version.py` is the source) |
| `README.md:24` | "`windows-port` is the cross-platform source of truth … fast-forwarded … once 1.2 ships." | see step 4 |
| `README.md:50` | heading `### Program monitor` | `### Monitor` |
| `README.md:52` | "*Program monitor…* (top bar) opens…" and, at the end of the same line, "…pick that source in Program monitor." | "*Monitor* (top bar) opens…" and "…pick that source in *Monitor*." |
| `README.md:87` | heading `### Key layouts and Save` | `### Key layouts and saving` |
| `README.md:56` | "…the video shows a lime frame, corner brackets…" and "The last recalled preset lights up lime…" | no frame; brackets + *Following* + *● TRACKING*; recalled preset is cream; mention the speed dials in the status card |
| `README.md:85` | "The Manual card has two dot meters (click or drag a dot)…" | "The status card has two speed dials…: drag up/down or scroll (zoom in 5 % steps)…". Keep the rest of the paragraph (V/B, F/G, Canon numbers, zoom-linked speed). |
| `README.md:88` | "*Save* at the bottom of Settings writes everything to disk without closing the window; *Done* saves and closes." | "Settings saves when you close it (*Done*, Esc or the window's close button); if the save fails it stays open and says why." |
| `README.md:91` | "`B` switches them to 11–20 (the grid dims the other bank)." | "The **Bank 1 / Bank 2** button under the grid switches them to 11–20 (*Next preset bank* has no key by default; set one in Settings → Shortcuts). Both banks stay clickable." Also add: the **Store** button; named vs empty slots; *Recall at the camera's saved speed* switch + slider (Canon API). |
| `README.md:104` | "**Director planner** (top bar)" | "**Planner** (top bar)" |
| `README.md:105` | "presses *Save snapshot…* … *Open snapshot…* … *Export plans…* … *Import plans…*" | same actions, said to be in the Planner's **Files** menu |
| `README.md:111` | "press **Draw stage…**" | "press **Draw…** on the Stage card" |
| `README.md:127` | "…switches, dot meters and folding cards keep their Qt behaviour…" | "…switches, speed dials, folding cards, drawn icons, toasts and empty-state hints keep their behaviour…" |
| `README.md:135` | "**Edit stage** shows handles…" | "**Edit edges** shows handles…" |
| `PRODUCT.md:29` | "control goes over NDI PTZ or VISCA over IP." | "control goes over Canon's HTTP API (as Canon's Remote Camera Control Application uses it), NDI PTZ or VISCA over IP." |
| `PRODUCT.md:36` | "Five manual speed levels, ease in/out, zoom-scaled pan speed." | "Manual speeds as in Canon's app: pan/tilt in 16 steps and zoom 1–100 %, ease in/out, zoom-scaled pan speed." |
| `CLAUDE.md:5` | "…camera speed commands over NDI PTZ or VISCA over IP." | add "the Canon HTTP API," first |
| `CLAUDE.md:21` | "`ptztracker/app.py` (~1700 lines)" | "(~2000 lines)" |
| `CLAUDE.md:50` | "`windows-port` is the cross-platform source of truth; `master` gets fast-forwarded to it after 1.2 ships." | see step 4 |
| `CLAUDE.md:51` | "`docs/DESIGN-1.2.md` is the design spec for the 1.2 features." | "`docs/DESIGN-1.2.md` is the original 1.2 spec (historical; its five speed levels were replaced by Canon-style 1–16 / 1–100 % speeds in 1.5)." |

Writing style to match (from the README): short plain sentences, *italics* for on-screen labels, **bold** for the main buttons, backticks for keys and config keys. Don't add marketing language.

## Commands you will need

| Purpose | Command | Expected |
|---|---|---|
| Stale-phrase check | `Select-String -Path README.md -Pattern "dot meter","Draw stage","Edit stage","lime","PTZ Tracker 1.2","Program monitor","Director planner"` | no matches |
| Bank-key check | `Select-String -Path README.md -Pattern "``B`` switches"` | no matches |
| Product check | `Select-String -Path PRODUCT.md -Pattern "Five manual speed"` | no matches |
| Screenshots to compare against (optional) | `$env:QT_QPA_FONTDIR="C:/Windows/Fonts"; $env:QT_QPA_PLATFORM="offscreen"; .venv-win\Scripts\python.exe -m tools.ui_shots $env:TEMP\ptz-shots` | PNGs written; open them to confirm labels |

## Scope

**In scope**: `README.md`, `PRODUCT.md`, `CLAUDE.md` (lines 5, 21, 50, 51 only), `docs/DESIGN-1.2.md` (add a top banner only).

**Out of scope**:
- Any code, and `packaging/RELEASE_NOTES.md` (the release notes are written at release time).
- `CLAUDE.md`'s test-command bullet (owned by plan 005).
- Rewriting README sections that are still correct. In particular, keep README:14 and README:20, which mention 1.2.0 on purpose (the updater's history), and the `git tag` example around README:28.
- Code comments that still say "lime" (e.g. `ptztracker/video_view.py` near line 47): code is out of scope; list them in your report as a follow-up.

All commands in this plan are PowerShell (`Select-String`); they don't work in Bash as written.

## Git workflow

Branch `advisor/010-refresh-manual-and-product-docs`; one commit, e.g. `Bring the manual, PRODUCT.md and CLAUDE.md up to date with 1.5`. Don't push unless told to.

## Steps

### Step 1: README — fix every row of the table above for `README.md`
Edit each passage in place. Keep surrounding sentences. For line 91, write 2–4 sentences covering Bank, Store, named/empty slots and the recall-speed switch.
**Verify**: the stale-phrase check and the bank-key check (Commands table) → no matches.

### Step 2: PRODUCT.md — lines 29 and 36
**Verify**: `Select-String -Path PRODUCT.md -Pattern "Five manual speed"` → no match; `Select-String -Path PRODUCT.md -Pattern "Canon's HTTP API"` → 1 match.

### Step 3: CLAUDE.md lines 5, 21, 51, and the DESIGN-1.2 banner
Insert at the top of `docs/DESIGN-1.2.md`, under the title:
```markdown
> **Historical.** This is the 1.2 spec. Speed levels (below) were replaced in 1.5 by Canon-style speeds: pan/tilt 1–16 and zoom 1–100 %. The branch plan below is out of date.
```
**Verify**: `Select-String -Path CLAUDE.md -Pattern "1700 lines"` → no match; `Select-String -Path CLAUDE.md -Pattern "design spec for the 1.2"` → no match; `Select-String -Path CLAUDE.md -Pattern "Canon HTTP API"` → at least 1 match; `Select-String -Path docs/DESIGN-1.2.md -Pattern "Historical"` → 1 match.

### Step 4: Branch paragraphs (README:24, CLAUDE.md:50) — neutral wording only
Replace the **whole** README:24 paragraph (it already contains the "version lives in…" sentence; don't append a second copy). In CLAUDE.md, replace the line-50 bullet with the same text as a bullet (`- ` prefix), keeping it inside the existing "Releases and branches" list. Use this text, which states only verifiable facts:
> The version lives in `ptztracker/version.py`; the specs, `build_win.ps1`, the installer and the release workflow all read it. Releases are tagged from the branch being released (`vX.Y.Z` must match `version.py`); check `git branch` before release work.

Then add a line to your final report: "Maintainer: README/CLAUDE.md no longer name a source-of-truth branch. Add the current rule (auto-director? master?) yourself."
**Verify**: `Select-String -Path README.md,CLAUDE.md -Pattern "once 1.2 ships","after 1.2 ships"` → no matches.

## Test plan

Docs only. The checks in each step are the tests. Optionally run `tools.ui_shots` and compare the labels you wrote against the PNGs.

## Done criteria

- [ ] All `Select-String` checks above return no matches (or exactly the stated match count)
- [ ] `git diff --stat` shows only `README.md`, `PRODUCT.md`, `CLAUDE.md`, `docs/DESIGN-1.2.md` (+ `plans/README.md`)
- [ ] No code files changed
- [ ] `plans/README.md` row for 010 updated

## STOP conditions

- A fact in "Current state" doesn't match the running app or the code. Example: `B` is no longer *Pan / tilt faster* in `ptztracker/keys.py`, or Settings has a Save button again. Report it; don't document what you didn't verify.
- The UI overhaul isn't committed and `git stash list` / `git status` suggests it was abandoned. Then the docs would describe UI that won't ship. Ask first.

## Maintenance notes

- Every UI label change should touch README in the same commit; reviewers can grep README for the old label.
- Run `python -m tools.ui_shots` before a release and skim README against the PNGs.
