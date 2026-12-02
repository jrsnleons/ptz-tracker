# Plan 002: Make hint and caption text pass WCAG AA contrast

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md`.
>
> **Drift check (run first)**: written against commit `10265c8` PLUS an
> uncommitted UI overhaul, so a git diff against that SHA is not useful.
> Instead run `grep -n '^INK, INK2, INK3' ptztracker/widgets.py`; it must print
> `INK, INK2, INK3 = "#F2F3F5", "#A9ADB3", "#7D8187"`. If the third value is
> different, STOP.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: none
- **Category**: bug (accessibility)
- **Planned at**: commit `10265c8` + uncommitted UI overhaul, 2026-12-02

## Why this matters

The app runs in a dim church booth, and PRODUCT.md asks for "contrast high and
state readable at a distance". The `INK3` grey used for hints, the small
labels over the status readouts, the fps readout and placeholders is
`#7D8187`. On the card colour `TILE` (`#1C1D20`) that is 4.30:1, under the
WCAG AA minimum of 4.5:1 for 11–12 px text, and on `RAISED` (`#26282C`) it
is lower still. One token change fixes every use.

## Current state

- `ptztracker/widgets.py` — colours, the app stylesheet `STYLE`, and widgets.
  - Line 27: `INK, INK2, INK3 = "#F2F3F5", "#A9ADB3", "#7D8187"`
  - Line 28: `GROUND, PANEL, RAISED, LINE = "#0E0F10", "#161719", "#26282C", "#2E3034"`
  - Line 29: `TILE = "#1C1D20"`
  - `INK3` is used in `STYLE` for `QLabel#statLabel`, `#brand`, `#hint`,
    `#perf`, `#monitor`, `QHeaderView::section`, in `dark_palette()` as
    `PlaceholderText`, and in `_Chevron.paintEvent`.
- `ptztracker/video_view.py` imports `INK3` for the "no video" placeholder text
  drawn on near-black `#050506`.
- Measured contrast of candidates (WCAG relative luminance):

  | INK3 value | on TILE | on RAISED | on PANEL | on GROUND |
  |---|---|---|---|---|
  | `#7D8187` (now) | 4.30 | 3.77 | 4.58 | 4.90 |
  | `#8E9298` (target) | 5.39 | 4.72 | 5.74 | 6.14 |

## Commands you will need

| Purpose | Command (repo root `ptz-tracker`, PowerShell) | Expected |
|---|---|---|
| Widget test | `$env:QT_QPA_PLATFORM="offscreen"; $env:PYTHONIOENCODING="utf-8"; .\.venv-win\Scripts\python.exe -m tests.test_ui_anim` | `all passed` |
| Window tests | same env, `-m tests.test_presets` | `all passed` |
| Contrast check | see Step 2 | every ratio ≥ 4.5 |

## Scope

**In scope**: `ptztracker/widgets.py` (line 27 only), `tests/test_ui_anim.py` (add one check).

**Out of scope**: `INK2`, `DIM` (disabled text is exempt from WCAG contrast),
any layout or font size change, `video_view.py` (it picks up the new value
through its import).

## Git workflow

- Branch `advisor/002-hint-text-contrast`. One commit, plain-sentence message.
  Do NOT push.

## Steps

### Step 1: Change the token

In `ptztracker/widgets.py` line 27 change `"#7D8187"` to `"#8E9298"`.

**Verify**: `grep -n '^INK, INK2, INK3' ptztracker/widgets.py` → `INK, INK2, INK3 = "#F2F3F5", "#A9ADB3", "#8E9298"`

### Step 2: Add a contrast check to the tests

In `tests/test_ui_anim.py`, add at module level:

```python
def contrast(a, b):
    def lum(h):
        c = [int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)
```

and in `main()` before the final print:

```python
worst = min(contrast(widgets.INK3, bg) for bg in (widgets.TILE, widgets.RAISED, widgets.PANEL, widgets.GROUND))
check("hint text (INK3) is at least 4.5:1 on every surface", worst >= 4.5, round(worst, 2))
```

**Verify**: widget test command → a `PASS  hint text (INK3) is at least 4.5:1 on every surface` line and `all passed`.
Also temporarily set line 27 back to `#7D8187`, rerun, and confirm that line
says `FAIL`; then restore `#8E9298`.

## Test plan

One new check in `tests/test_ui_anim.py` (pattern: the existing `check(...)`
calls in its `main()`). Regression: `test_ui_anim`, `test_presets` pass.

## Done criteria

- [ ] `grep -c '#7D8187' ptztracker/*.py` → 0 for every file
- [ ] `-m tests.test_ui_anim` ends `all passed` and includes the INK3 check
- [ ] `-m tests.test_presets` ends `all passed`
- [ ] `git status` shows only `ptztracker/widgets.py` and `tests/test_ui_anim.py` modified
- [ ] `plans/README.md` row 002 updated

## STOP conditions

- Line 27 does not hold `#7D8187` (drift).
- The contrast check fails for `#8E9298` on any surface (a surface token
  changed): report the surface and its ratio, do not pick another colour.

## Maintenance notes

- Any new surface colour added to `widgets.py` should be added to the tuple in
  the contrast check.
- Hints get a little brighter, so they compete a bit more with `INK2`
  (`#A9ADB3`) secondary text; the two still differ clearly. A reviewer should
  look at a screenshot of the right-hand panel (`python -m tools.ui_shots shots`).
