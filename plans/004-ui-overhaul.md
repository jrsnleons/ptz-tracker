# 004 — UI overhaul: from "AI slop" to a booth instrument

Status: phases 1-6, the re-audit P2s and the P3 polish are done, uncommitted. Re-audit was 15/20 before the P2/P3 fixes. Skipped in phase 4: store-preset Undo (the camera can't hand back the old preset), odometer digits, connection-lost pulse, fixed chip widths.
References: Dribbble "AI Smart Home App" (Ronald Olsen / Awsmd), Instagram "19 Principles of UX & Animation pt.2" (bendoescareer).

## 1. Audit — why it reads as slop

Score (Impeccable audit, re-run): **11/20 Acceptable** (A11y 2, Perf 3, Theming 2, Responsive 2, Integrity 2).

| # | Sev | Finding | Evidence |
|---|---|---|---|
| 1 | P1 | **Lime means everything, so it means nothing.** Same `GREEN` paints: tracking state, video border, selected preset, every toggle "on", speed dots, slider fill, "Following" tag, Done button. The one state that matters (live / on air) can't out-shout the rest. | 19 uses: `widgets.py` ×10, `video_view.py` ×7, `app.py` ×2 |
| 2 | P1 | **Font has no fallback.** `UI_FONT = "Segoe UI Variable Text"` only. That family ships on Windows 11 only; PRODUCT.md promises Win 10. Offscreen render fell back to a condensed face — Win 10 will do similar. | `widgets.py:36`, `widgets.py:39` |
| 3 | P1 | **Borrowed look.** Docstring says it: "Ember camera-app look (near-black rounded tiles, one lime accent)". Every block is the same 16 px tile; no hierarchy between "live status" and "rarely touched". | `widgets.py:3`, shot `main.png` |
| 4 | P1 | **Thick lime frame round the video** whenever tracking. Competes with the picture the operator is judging. | `video_view.py:132` |
| 5 | P2 | **Preset grid is 20 equal buttons, 17 of them bare numbers.** Named shots (Pulpit, Wide, Choir, Stage) look the same as empty slots. | shot `main.png` right rail |
| 6 | P2 | **Status lives in 4 places:** top chip, perf text, video overlay chips, bottom status bar + hint line. Eye has no home. | `main.png` |
| 7 | P2 | **Rail scrolls at 1440×900**; Picture and Stage fall below the fold. Manual tile repeats what the keys do and labels every key in 11 px grey. Speed = 16 dots ×2. | `app.py:197` fixed 392 px |
| 8 | P2 | **Planner has no empty states.** Three big empty panels, eight equal dropdowns, four equal toolbar buttons, blue focus ring (second accent). | `planner.png` |
| 9 | P2 | **Settings: one card per toggle**, hint under each, and both "Save" and lime "Done" — which one keeps changes? | `settings_camera.png`, `app.py:1180-1184` |
| 10 | P2 | Still open from audit 1: no focus ring on custom-painted widgets; LED-off / switch-off track < 3:1; icon buttons (✕, arrows) have no accessible name. | `widgets.py:310,319,380,541` |
| 11 | P3 | 32 raw hex values in `widgets.py` outside the token block (hover/pressed shades). | `widgets.py:52-119` |

What works, keep it: keyboard-first binds, overlays ride frame repaint (cheap), one STYLE string = one place to retheme, `anim.Fader`, on-air tally from plan 001.

Note: `design-taste-frontend` targets marketing websites; only its anti-slop rules carry over here (one button pair, one card style, the real subject — the video — leads, no decoration).

## 2. Direction — "Warm booth"

Take the Dribbble shot's **component language**, not its light theme. The booth is dim (PRODUCT.md, Operating Context), so translate it to warm dark:

| Token | Now | New | Why |
|---|---|---|---|
| ground | `#0E0F10` cold black | `#121110` warm graphite | Dribbble's stone, at night |
| tile | `#1C1D20` | `#1C1A18` | warm, low chroma |
| raised | `#26282C` | `#2A2724` | |
| ink | `#F2F3F5` | `#F2EDE4` cream | Dribbble's off-white |
| ink2 / ink3 | grey | `#B5ADA2` / `#8F877C` (check ≥4.5:1 on tile) | |
| active | lime | **inverted card: cream fill, graphite text** | Dribbble's black "Night Scene" card, flipped for dark |
| live / on air | lime + red | **red only** (`#FF4D4D`) | one meaning per colour |
| ok / connected | lime | small green dot only (`#5BD08A`) | status, not decoration |
| warn | amber | amber (keep) | |
| focus / selection | blue `#2F6FDB` | cream 2 px ring | kills the second accent |

Type: `"Segoe UI Variable Text", "Segoe UI", sans-serif` (Win) / system (Mac). Big stat numerals light weight (300) at 28–32 px with small grey unit — Dribbble's `26°` / `68%`. Labels 12 px min, hints 12 px.

Radius: containers 22 px, rows inside 14 px, pills full. Same scale everywhere.

## 3. Component map (Dribbble → app)

| Dribbble component | Becomes | Where |
|---|---|---|
| Segmented pill nav (Room / Video / Device / Assistant), active = filled | Top nav: **Live · Planner · Monitor · Settings** | replace link buttons in top bar (`app.py` top bar) |
| Time + weather in header | Clock + service timer + connection dot | top-left, replaces "PTZ TRACKER" label |
| Dial gauge (AC 26°, tick ring, needle) | **Zoom dial**: live zoom % from Canon poll, needle = zoom speed | replaces zoom dot row; new `Dial(QWidget)` in `widgets.py`, painted, `anim.Fader` for needle |
| Scene cards, active one inverted | **Preset cards** for *named* presets (Pulpit / Wide / Choir / Stage), big, 2×2 | presets tile top |
| "You created 8 scenes · See All" row | "16 more presets · Show" disclosure row → number grid | presets tile footer, reuse `Disclosure` |
| List rows: icon, title, grey subtitle, chevron | Settings sections and Planner song list | Settings tabs → row list; planner left list |
| Black pill CTA + outline twin | One button pair: cream fill primary, ghost secondary | STYLE `#primary`, default `QPushButton` |
| Gradient "Smart Light" card | **No.** Gradients = slop here; video is the only picture. | — |

## 4. Motion principles (Instagram video) that fit

Only the ones that solve a real problem here:

| Principle | Apply to |
|---|---|
| 1 Visual stability | Video overlay chips ("2 heads", "Tilt locked") get fixed widths; toast never shifts layout |
| 5 Undo instead of "are you sure?" | Store preset: store, then toast "Preset 4 stored · Undo" (undo = re-store old CamPos). Stage slot stays protected. Needs check that `CamPos` is fresh at store time |
| 6 Odometer | Zoom %, fps, service timer roll digits (cheap: paint offset in Dial/stat) |
| 8 Skeleton | Planner "Load songs" shows row shapes; video area shows frame shape while NDI connects |
| 11 Shape morph | Tracking button morphs to a ring while acquiring a head, then to "Tracking" |
| 13 Inline validation | ProPresenter address, Camera IP: tick / cross as typed |
| 15 Change blindness | Connection lost → status pill pulses red once, toast flies from it |
| 16 Progressive disclosure | Manual tile: arrows + zoom visible; focus, diagonals, speed keys behind "More" |
| 18 System status | Homing trip ("Back to stage · 60 %"), update download % |
| 19 Toast stacking | Toasts stack, newest on top, max 3 |

Skip: shared-element, menu aim, inertia, common fate, "illusion of completeness" — no surface for them. Every motion honours reduced motion (already in `anim.py`? check) and stays < 200 ms.

## 5. Phases (smallest diff first)

Each phase ships alone and keeps `tests/test_ui_anim.py` + contrast tests green. Re-shoot `tools/ui_shots.py` with `QT_QPA_FONTDIR=C:/Windows/Fonts` after each.

1. **Tokens only** (`widgets.py` STYLE + constants, `video_view.py` colour imports). Palette swap, font fallback chain, lime → inverted-active / red-live / green-dot, hover shades into tokens, cream focus ring, drop lime video border (tally ring from 001 stays for on air). ~60 lines. Biggest visible change for least code. Update contrast tests to new hexes.
2. **Top bar + rail layout** (`app.py`). Segmented nav, clock/status cluster, remove brand label, one status home (top pill; drop status-bar duplicate text), rail order: Target stat hero → Presets → Speed → Manual (collapsed extras) → Picture → Stage. Goal: no rail scroll at 1440×900.
3. **New widgets** (`widgets.py`): `Dial`, `PresetCard` (named presets), `Row` (icon/title/sub/chevron). Each with a small offscreen test like `test_ui_anim.py`.
4. **Motion** (`anim.py`, `video_view.py`): toast stack, store-preset undo, morphing track button, odometer digits, inline validation, homing progress.
5. **Planner + Settings** (`planner_ui.py`, `app.py` Settings): empty states with one line + one action, toolbar → one primary ("Load songs") + overflow menu, settings tabs → row lists, single "Done" that saves (drop separate Save, or keep Save and make Done = close; decide).
6. Re-run `/impeccable audit`; aim ≥ 16/20.

## 6. Open questions

- Warm dark (recommended) vs a real light mode like the Dribbble shot? Light needs a second token set and fails the dim booth.
- Settings: merge Save into Done?
- Preset cards: add a thumbnail grabbed from the frame at store time? Nice, but new storage; skip unless asked.
