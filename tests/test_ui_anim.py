"""Micro-animation widgets: Reduce motion snaps, Switch/LED slider keep their Qt APIs, Disclosure folds, old configs load.

    QT_QPA_PLATFORM=offscreen .venv/bin/python -m tests.test_ui_anim
"""
import json
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from ptztracker import anim, config, widgets

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


def contrast(a, b):
    def lum(h):
        c = [int(h.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def main():
    app = QApplication.instance() or QApplication(sys.argv)

    sw = widgets.Switch("Test")
    seen = []
    sw.toggled.connect(seen.append)
    sw.setChecked(True)
    check("Switch.setChecked while hidden snaps the knob", sw.isChecked() and sw._f.t == 1.0, sw._f.t)
    sw.show()
    anim.reduced = False
    sw.setChecked(False)
    check("Switch emits toggled like a QCheckBox", seen == [True, False], seen)
    check("visible Switch animates the knob", sw._f.running())
    anim.reduced = True
    sw.setChecked(True)
    check("Reduce motion: the knob jumps", not sw._f.running() and sw._f.t == 1.0, sw._f.t)

    row = widgets.slider(1, 16, 8, lambda _v: None, 1, lambda x: str(round(x)), leds=True)
    s = row.slider
    s.resize(160, 22)
    check("LED slider keeps the QSlider value API", s.value() == 8 and s.maximum() == 16)
    check("LED slider: left edge is the minimum, right edge the maximum", s._from_x(0) == 1 and s._from_x(159) == 16, (s._from_x(0), s._from_x(159)))
    row.set(12)
    check("row.set moves it silently", s.value() == 12)
    zoom = widgets.LedSlider()
    zoom.setRange(1, 100)
    zoom.resize(160, 22)
    check("100 steps draw as 16 dots, the last dot is 100", zoom._n() == 16 and zoom._from_x(159) == 100)

    anim.reduced = True
    body = QLabel("body")
    d = widgets.Disclosure("Picture", body, False)
    d.show()
    states = []
    d.toggled.connect(states.append)
    d.set_open(True)
    check("Disclosure opens and reports it", d.open and body.isVisible() and states == [True], states)
    d.set_open(False)
    check("Disclosure folds away", not d.open and not body.isVisible())
    anim.reduced = False

    check("ease starts at 0 and lands on 1", anim.ease(0) == 0 and anim.ease(1) == 1 and anim.ease(0.5) > 0.5)

    old = {"auto_pick": False}  # a config from before the UI overhaul
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "config.json")
        with open(path, "w") as f:
            json.dump(old, f)
        saved = config.CONFIG_PATH
        config.CONFIG_PATH = path
        try:
            cfg = config.load_config()
        finally:
            config.CONFIG_PATH = saved
    check("old config gets the new keys", cfg["reduce_motion"] is False and cfg["picture_open"] is False and cfg["auto_pick"] is False)

    worst = min(contrast(widgets.INK3, bg) for bg in (widgets.TILE, widgets.RAISED, widgets.PANEL, widgets.GROUND))
    check("hint text (INK3) is at least 4.5:1 on every surface", worst >= 4.5, round(worst, 2))
    check("white text on the selection colour is at least 4.5:1", contrast("#FFFFFF", widgets.ACCENT) >= 4.5, round(contrast("#FFFFFF", widgets.ACCENT), 2))
    check("focus border (ACCENT) is at least 3:1 on a field", contrast(widgets.ACCENT, widgets.RAISED) >= 3, round(contrast(widgets.ACCENT, widgets.RAISED), 2))

    print("all passed" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
