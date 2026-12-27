"""Picture settings read from the camera itself (Canon web API), for the main window, like Canon's own app.

Every control shown is one the camera reports in its info list: c.1.<key> with either a .list of choices (a drop-down)
or a .min / .max range (a slider). Iris, gain, ND, shutter and colour temperature are always sliders (a list becomes a
slider over its choices); iris / gain / ND get an Auto tick box, and shutter / colour temperature get their mode
drop-down on the same row. Values start from what the camera says and follow it when it changes (from another app, or
a preset), except while you are dragging. Changes go out as control?<key>=<value>; the client keeps only the newest
value per key, so dragging can't flood the camera or arrive out of order.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QPushButton, QSlider, QVBoxLayout, QWidget

from .widgets import label, nofocus


def _scaled(div, unit="", sign=False):
    def text(v):
        x = int(v) / div
        return (f"{x:+g}" if sign else f"{x:g}") + unit

    return text


# control key -> (title, raw value -> text). Order is the order shown. Scales are RCCA's (unconfirmed on the CR-N300).
def _word(v):
    return str(v).replace("_", " ").capitalize()


CONTROLS = {
    "shooting": ("Shooting mode", _word),  # RCCA's key: full auto, program, ..., low light, spotlight
    # center / spotlight / backlight on the CR-N300 (canon_probe). It also reports ae.photometry with the same list;
    # only one is shown, or the panel would have two identical rows.
    "me.photometry": ("Light metering", _word),
    "exp": ("Exposure", str),
    "me.brightness": ("AE level", _scaled(4, sign=True)),
    "me.diaphragm": ("Iris", lambda v: f"F{int(v) / 100:g}"),
    "me.diaphragm.mode": ("Iris mode", str),
    "me.gain": ("Gain", _scaled(10, " dB")),
    "me.gain.mode": ("Gain mode", str),
    "me.shutter.mode": ("Shutter mode", str),
    "me.shutter": ("Shutter", str),
    "nd.filter": ("ND", str),
    "nd.mode": ("ND mode", str),
    "wb": ("White balance", str),
    "wb.kelvin": ("Color temp", lambda v: f"{v} K"),
    "ac": ("Sharpness", str),
    "blacklevel": ("Black level", str),
    "knee": ("Knee", str),
    # image stabilizer: the CR-N300 reports c.1.is.list = off,on1,on2 (its web page: Off / On / Powered IS)
    "is": ("Image stabilizer", lambda v: {"off": "Off", "on1": "On", "on2": "Powered IS"}.get(v, _word(v))),
}

# value key -> its mode key. AUTO: the mode is an Auto tick box (or "auto" is one of the value's own choices).
# TYPE: the mode is a drop-down in front of the slider. The mode keys are the ones RCCA 1.7.1 reads; when the camera
# doesn't report one, an "auto" choice in the value list is used.
AUTO = {"me.diaphragm": "me.diaphragm.mode", "me.gain": "me.gain.mode", "nd.filter": "nd.mode"}
TYPE = {"me.shutter": "me.shutter.mode", "wb.kelvin": "wb"}
PARTNER = {**AUTO, **TYPE}
STEPPED = {"me.gain": 1, "wb.kelvin": 100, "ac": 1}  # sliders that get - / + buttons: key -> step in raw units (a list slider steps by one choice)


def value_text(fmt, v):
    try:
        return fmt(v)
    except (TypeError, ValueError):
        return str(v)


def available(state):
    """key -> ("list", [choices]) or ("range", lo, hi) for each control the camera reports."""
    out = {}
    for key in CONTROLS:
        base = f"c.1.{key}"
        if base not in state:
            continue
        if state.get(base + ".list"):
            out[key] = ("list", [c.strip() for c in state[base + ".list"].split(",") if c.strip()])
        else:
            try:
                out[key] = ("range", int(float(state[base + ".min"])), int(float(state[base + ".max"])))
            except (KeyError, ValueError):
                pass
    return out


class CanonPicturePanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.api = None  # canon_http.CanonAPI
        self._shape = None
        self._rows = {}  # key -> show(value from the camera)
        self._steps = {}  # key -> combo, or (slider, raw, step): what the shortcut keys move
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.note = label("Connect with the Camera IP to change the picture here.", "hint", wrap=True)
        v.addWidget(self.note)
        self.grid_box = QWidget()
        self.grid = QGridLayout(self.grid_box)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(4)
        self.grid.setColumnStretch(2, 1)  # columns: title, Auto / mode, slider, value
        v.addWidget(self.grid_box)

    def set_api(self, api):
        self.api = api
        if api is None:
            self.update_state({})

    def update_state(self, state):
        """New info list from the camera (GUI thread). Rebuilds the controls only when what the camera offers changes."""
        avail = available(state) if self.api else {}
        shape = tuple((k, a[0], tuple(a[1:])) for k, a in avail.items())
        if shape != self._shape:
            self._build(avail)
            self._shape = shape
        for key, show in self._rows.items():
            show(state.get(f"c.1.{key}", ""))
        self.note.setVisible(not avail)
        if self.api and not avail:
            self.note.setText("Waiting for the camera's picture settings…" if not state else "This camera reports no picture settings over its web API.")
        elif not self.api:
            self.note.setText("Connect with the Camera IP to change the picture here.")

    def _build(self, avail):
        for w in self.grid_box.findChildren(QWidget):
            w.deleteLater()
        self._rows, self._steps = {}, {}
        merged = {PARTNER[k] for k in PARTNER if k in avail and PARTNER[k] in avail}  # mode keys shown on their value's row
        r = 0
        for key in (k for k in avail if k not in merged):
            self._row(r, key, avail)
            r += 2 if key in STEPPED else 1  # a stepped slider takes the row below too

    def _row(self, r, key, avail):
        a, (title, fmt) = avail[key], CONTROLS[key]
        self.grid.addWidget(label(title, "muted"), r, 0)
        if key not in PARTNER:
            if a[0] == "list":
                self._combo(key, a[1], fmt, r, 1, 3)
            else:
                self._rows[key] = self._slider(key, a, fmt, r, 1)[1]
            return
        mode = PARTNER[key]
        modes = avail[mode][1] if mode in avail and avail[mode][0] == "list" else []
        own_auto = a[0] == "list" and "auto" in a[1]
        if key in AUTO and ("auto" in modes or own_auto):
            box = QCheckBox("Auto")
            box.setFocusPolicy(Qt.NoFocus)
            self.grid.addWidget(box, r, 1)
            s, show, raw = self._slider(key, a, fmt, r, 2)

            def set_auto(on):
                box.setChecked(on)
                s.setEnabled(not on)

            if own_auto:  # "auto" is one of the value's choices: the slider covers the rest
                box.clicked.connect(lambda on: self._send(key, "auto" if on else raw(s.value())))
                self._rows[key] = lambda v: (set_auto(v == "auto"), show(v))
            else:
                manual = next((m for m in modes if m != "auto"), "manual")
                box.clicked.connect(lambda on: self._send(mode, "auto" if on else manual))
                self._rows[mode] = lambda v: set_auto(v == "auto")
                self._rows[key] = show
        elif modes:
            self._combo(mode, modes, CONTROLS[mode][1], r, 1, 1)
            self._rows[key] = self._slider(key, a, fmt, r, 2)[1]
        else:
            self._rows[key] = self._slider(key, a, fmt, r, 1)[1]

    def _combo(self, key, choices, fmt, r, col, span):
        w = QComboBox()
        w.setFocusPolicy(Qt.NoFocus)
        # don't size to the longest choice: the rail is a fixed 440 px, and a wider panel squeezes everything above it
        # (the preset buttons lost their name line)
        w.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        w.setMinimumContentsLength(4)
        for c in choices:
            w.addItem(value_text(fmt, c), c)
        w.activated.connect(lambda i: self._send(key, w.itemData(i)))
        self.grid.addWidget(w, r, col, 1, span)
        self._steps[key] = w

        def show(v):
            i = w.findData(v)
            if i >= 0 and not w.view().isVisible():
                w.setCurrentIndex(i)

        self._rows[key] = show

    def _slider(self, key, a, fmt, r, col):
        """Slider over a .min/.max range, or over a list's choices (without "auto"). Returns (slider, show, raw)."""
        s = QSlider(Qt.Horizontal)
        s.setFocusPolicy(Qt.NoFocus)
        choices = [c for c in a[1] if c != "auto"] if a[0] == "list" else None
        if choices is not None:
            s.setRange(0, max(0, len(choices) - 1))
            s.setPageStep(1)
        else:
            s.setRange(a[1], a[2])
        val = label("", "muted")
        val.setFixedWidth(58)
        val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if key in STEPPED:
            step = 1 if choices is not None else STEPPED[key]
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(2)
            for sign, text in ((-1, "−"), (1, "+")):
                b = nofocus(QPushButton(text))
                b.setFixedSize(30, 30)
                b.setStyleSheet("padding: 0")  # the app's 11 px button padding clipped the glyph to a dot
                b.setAutoRepeat(True)
                b.clicked.connect(lambda _=False, d=sign * step: s.setValue(s.value() + d))
                h.addWidget(b)
                if sign < 0:
                    h.addWidget(s, 1)
            # own full-width row below: next to Auto / mode and the buttons, the slider was too short to drag
            self.grid.addWidget(box, r + 1, 0, 1, 4)
        else:
            self.grid.addWidget(s, r, col, 1, 3 - col)
        self.grid.addWidget(val, r, 3)

        def raw(i):
            return choices[i] if choices is not None else i

        self._steps[key] = (s, raw, 1 if choices is not None else STEPPED.get(key, 1))
        # connected after setRange, so the range clamping the start value never sends anything
        s.valueChanged.connect(lambda i: (val.setText(value_text(fmt, raw(i))), self._send(key, raw(i))))

        def show(v):
            if s.isSliderDown():
                return
            if choices is not None:
                if v not in choices:
                    return
                i = choices.index(v)
            else:
                try:
                    i = int(float(v))
                except ValueError:
                    return
            s.blockSignals(True)
            s.setValue(i)
            s.blockSignals(False)
            val.setText(value_text(fmt, raw(i)))

        return s, show, raw

    def step(self, key, direction):
        """Shortcut keys: a slider (gain, colour temperature) one step down / up, or a drop-down (light metering) to its
        next choice. Returns the text to show, or None when the camera has no such control."""
        w = self._steps.get(key)
        if w is None:
            return None
        title, fmt = CONTROLS[key]
        if isinstance(w, QComboBox):
            if not w.count():
                return None
            i = (w.currentIndex() + direction) % w.count()
            w.setCurrentIndex(i)
            self._send(key, w.itemData(i))
            return f"{title}: {w.itemText(i)}"
        s, raw, step = w
        if not s.isEnabled():
            return f"{title} is on Auto"
        s.setValue(s.value() + direction * step)  # valueChanged sends it
        return f"{title}: {value_text(fmt, raw(s.value()))}"

    def _send(self, key, value):
        if self.api is not None:
            self.api.set(key, value)
