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

    got = []
    pan = widgets.dial("Pan / tilt", 1, 16, 8, got.append, 1, lambda x: str(round(x)))
    check("Dial keeps the slider row API (.slider, value)", pan.slider is pan and pan.value() == 8 and pan.maximum() == 16)
    pan.set(12)
    check("dial.set moves it silently", pan.value() == 12 and got == [], got)
    pan.setValue(20)
    check("Dial clamps to its range and reports in caller units", pan.value() == 16 and got == [16.0], got)
    zoom = widgets.dial("Zoom", 0.01, 1.0, 0.5, got.append, 100, lambda x: f"{round(x * 100)}%", step=5)
    zoom.set(0.77)
    check("zoom dial works in 0-1 like the old slider", zoom.value() == 77 and abs(zoom._frac() - 76 / 99) < 1e-9)
    zoom._press = (100.0, 50)  # a drag 80 px up from 50 % on a 160 px range adds half the span
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import Qt as _Qt
    zoom.mouseMoveEvent(QMouseEvent(QMouseEvent.MouseMove, QPointF(40, 20), QPointF(40, 20), _Qt.LeftButton, _Qt.LeftButton, _Qt.NoModifier))
    check("dragging up turns the dial up", zoom.value() == 100, zoom.value())
    zoom.grab()  # paints without error, enabled and disabled
    zoom.setEnabled(False)
    zoom.grab()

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
    check("text on the selection / active colour is at least 4.5:1", contrast(widgets.ON_ACTIVE, widgets.ACCENT) >= 4.5, round(contrast(widgets.ON_ACTIVE, widgets.ACCENT), 2))
    check("off switch track is at least 3:1 on a tile", contrast(widgets.OFF, widgets.TILE) >= 3, round(contrast(widgets.OFF, widgets.TILE), 2))
    check("no lime left in the look", "C6F432" not in widgets.STYLE.upper())
    check("focus border (ACCENT) is at least 3:1 on a field", contrast(widgets.ACCENT, widgets.RAISED) >= 3, round(contrast(widgets.ACCENT, widgets.RAISED), 2))

    va = widgets.valid_address
    good = ["", "192.168.254.122", "192.168.254.50:50001", "propresenter.local", "camera-1:80"]
    bad = ["192.168.254", "192.168.1.300", "10.0.0.1:", "10.0.0.1:99999", "my camera", "http://10.0.0.1"]
    check("valid_address takes IPs, names and :port", all(va(x) for x in good), [x for x in good if not va(x)])
    check("valid_address refuses half addresses and junk", not any(va(x) for x in bad), [x for x in bad if va(x)])
    from PySide6.QtWidgets import QLineEdit
    e = widgets.check_address(QLineEdit())
    e.setText("192.168.1.")
    bad_flag = e.property("bad")
    e.setText("192.168.1.5")
    check("check_address flags while typing, clears once valid", bad_flag is True and e.property("bad") is False, (bad_flag, e.property("bad")))

    from ptztracker.video_view import VideoView
    from ptztracker.tracking import TrackSettings
    v = VideoView(TrackSettings())
    v.toast("Preset 2 recalled")
    v.toast("Pan / tilt speed 9")
    v.toast("Pan / tilt speed 10")
    check("toasts stack; same kind replaces the old one", [t for t, _ in v._toasts] == ["Preset 2 recalled", "Pan / tilt speed 10"], v._toasts)
    for i in range(5):
        v.toast(f"Note {chr(65 + i)}")
    check("at most three toasts at once, newest last", len(v._toasts) == 3 and v._toast[0] == "Note E", v._toasts)
    v.resize(800, 450)
    v.grab()  # paints the stack without error

    from PySide6.QtWidgets import QListWidget
    lst = QListWidget()
    hint = widgets.EmptyHint(lst, "No songs yet")
    lst.show()
    shown_empty = hint.isVisible()
    lst.addItem("Amazing Grace")
    hidden_full = not hint.isVisible()
    lst.clear()
    check("empty-state hint shows on an empty list, hides with rows, returns when cleared", shown_empty and hidden_full and hint.isVisible())

    from PySide6.QtCore import QSize
    from PySide6.QtGui import QIcon
    names = list(widgets.ARROWS) + ["x", "home", "stop"]
    drawn = [n for n in names if not widgets.line_icon(n).pixmap(QSize(18, 18)).isNull()]
    check("every drawn icon paints, normal and disabled", drawn == names and not widgets.line_icon("up").pixmap(QSize(18, 18), QIcon.Disabled).isNull(), drawn)
    check("dials have a screen-reader name", pan.accessibleName() == "Pan / tilt speed", pan.accessibleName())
    check("tokens: tint keeps the colour and sets alpha", widgets.tint(widgets.INK, 90).alpha() == 90 and widgets.tint(widgets.INK, 90).name().upper() == widgets.INK)

    print("all passed" if ok else "SOME FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
