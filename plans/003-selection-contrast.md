# Plan 003: Make selected-item text readable (accent colour contrast)

> **Executor instructions**: Follow this plan step by step. Run every
> verification command and confirm the expected result before moving to the
> next step. If anything in the "STOP conditions" section occurs, stop and
> report — do not improvise. When done, update the status row for this plan
> in `plans/README.md`.
>
> **Drift check (run first)**: written against commit `10265c8` PLUS an
> uncommitted UI overhaul, so a git diff against that SHA is not useful.
> Run `grep -n '^RED, AMBER, ACCENT' ptztracker/widgets.py`; it must print
> `RED, AMBER, ACCENT = "#FF5A5F", "#FFB020", "#4C9AFF"`. If ACCENT differs, STOP.

## Status

- **Priority**: P1
- **Effort**: S
- **Risk**: LOW
- **Depends on**: plans/002-hint-text-contrast.md (only because both add to the
  same test function; 002 adds the `contrast()` helper this plan reuses)
- **Category**: bug (accessibility)
- **Planned at**: commit `10265c8` + uncommitted UI overhaul, 2026-12-02

## Why this matters

Selected rows in the Director planner's song and part lists, highlighted menu
items, combo-box dropdowns and selected text all draw white text on the
`ACCENT` blue `#4C9AFF`. That is 2.85:1, well under the 4.5:1 WCAG AA
minimum, so the item the operator just picked is the hardest one to read. A
darker blue of the same hue fixes every use from one token.

## Current state

- `ptztracker/widgets.py`:
  - Line 31: `RED, AMBER, ACCENT = "#FF5A5F", "#FFB020", "#4C9AFF"`
  - `ACCENT` is used as a selection background with white text in `STYLE`:
    line 97 (`QLineEdit, QSpinBox, QComboBox ... selection-background-color`),
    line 100 (`QComboBox QAbstractItemView`), line 115
    (`QListWidget::item:selected, QTreeWidget::item:selected {{ background: {ACCENT}; color: #FFFFFF; }}`),
    line 120 (`QMenu::item:selected`), and in `dark_palette()` as
    `QPalette.Highlight` with `HighlightedText` white.
  - It is also the focus border of text fields (line 98:
    `QLineEdit:focus, ... {{ border: 1px solid {ACCENT}; }}`), which needs at
    least 3:1 against `RAISED` (`#26282C`, the field fill).
- Measured candidates:

  | ACCENT | white text on it | as border vs RAISED |
  |---|---|---|
  | `#4C9AFF` (now) | 2.85 | > 3 |
  | `#2F6FDB` (target) | 4.75 | 3.11 |

## Commands you will need

| Purpose | Command (repo root `ptz-tracker`, PowerShell) | Expected |
|---|---|---|
| Widget test | `$env:QT_QPA_PLATFORM="offscreen"; $env:PYTHONIOENCODING="utf-8"; .\.venv-win\Scripts\python.exe -m tests.test_ui_anim` | `all passed` |
| Planner/director tests | same env, `-m tests.test_director`, `-m tests.test_sim` | `all passed` |
| Screenshots | same env, `.\.venv-win\Scripts\python.exe -m tools.ui_shots shots` | `shots\planner.png` written |

`tools/ui_shots.py` uses a temporary config; never build `MainWindow` from
another script without setting `APPDATA`/`HOME`/`LOCALAPPDATA` to a temp dir
first, or you overwrite the user's real config.

## Scope

**In scope**: `ptztracker/widgets.py` (line 31 only), `tests/test_ui_anim.py`.

**Out of scope**: the lime `GREEN` accent, `RED`, `AMBER`; any stylesheet rule
other than the token value; `picture_panel.py`, `planner_ui.py` (they inherit
the token).

## Git workflow

- Branch `advisor/003-selection-contrast` (after 002 is merged into the
  working branch). One commit. Do NOT push.

## Steps

### Step 1: Change the token

`ptztracker/widgets.py` line 31: change `"#4C9AFF"` to `"#2F6FDB"`.

**Verify**: `grep -n '^RED, AMBER, ACCENT' ptztracker/widgets.py` → ends with `"#2F6FDB"`.

### Step 2: Test both contrast needs

In `tests/test_ui_anim.py` `main()`, next to the INK3 check from plan 002
(reuse its `contrast()` helper), add:

```python
check("white text on the selection colour is at least 4.5:1", contrast("#FFFFFF", widgets.ACCENT) >= 4.5, round(contrast("#FFFFFF", widgets.ACCENT), 2))
check("focus border (ACCENT) is at least 3:1 on a field", contrast(widgets.ACCENT, widgets.RAISED) >= 3, round(contrast(widgets.ACCENT, widgets.RAISED), 2))
```

**Verify**: widget test → both new lines `PASS`, `all passed`. Temporarily
restore `#4C9AFF`, confirm the first new check prints `FAIL`, then put
`#2F6FDB` back.

### Step 3: Look at it

Run the screenshot command and open `shots\settings_camera.png` and
`shots\planner.png`. The focused field border must still be visible as blue.

**Verify**: both files exist (`Test-Path shots\planner.png` → `True`).
Delete the `shots` folder afterwards; do not commit it.

## Test plan

Two new checks in `tests/test_ui_anim.py`. Regression: `test_ui_anim`,
`test_director`, `test_sim` pass.

## Done criteria

- [ ] `grep -c '4C9AFF' ptztracker/*.py` → 0 for every file
- [ ] `-m tests.test_ui_anim` ends `all passed` with the two new checks
- [ ] `-m tests.test_director` and `-m tests.test_sim` end `all passed`
- [ ] `git status` shows only `ptztracker/widgets.py` and `tests/test_ui_anim.py` modified
- [ ] `plans/README.md` row 003 updated

## STOP conditions

- The `contrast()` helper from plan 002 is not in `tests/test_ui_anim.py`
  (002 not done): do 002 first or STOP.
- `#2F6FDB` fails either check (a surface token changed): report the numbers,
  do not choose another colour.
- `ACCENT` turns out to be used as TEXT colour on a dark surface somewhere
  (`grep -n "ACCENT" ptztracker/*.py`): a darker blue would make that text
  harder to read. STOP and report the line.

## Maintenance notes

- The lime `GREEN` stays the "live/active" colour; `ACCENT` blue is only for
  selection and focus. Keep those roles separate in new widgets.
- Reviewer: check menus and the planner list in a screenshot; the darker blue
  is quieter, which suits a dim booth.
