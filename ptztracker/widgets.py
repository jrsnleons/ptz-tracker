"""The look (colours, fonts, stylesheet) and the small widget helpers shared by every window.

Visual direction: Apple HIG hierarchy with the Ember camera-app look (near-black rounded tiles, one lime accent).
Animated widgets here are custom-painted and use anim.Fader, so they stay cheap (see anim.py)."""
import logging
import os

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import anim, keys, platform_paths

log = logging.getLogger("ptztracker")


INK, INK2, INK3 = "#F2F3F5", "#A9ADB3", "#8E9298"
GROUND, PANEL, RAISED, LINE = "#0E0F10", "#161719", "#26282C", "#2E3034"
TILE = "#1C1D20"  # the rounded cards the rail is made of
GREEN, ON_GREEN = "#C6F432", "#1E2A00"  # the one live accent (lime) and the text on it
RED, AMBER, ACCENT = "#FF5A5F", "#FFB020", "#4C9AFF"
DIM = "#55585E"  # disabled text
if platform_paths.IS_WIN:
    UI_FONT, MONO_FONT, MOD = "Segoe UI Variable Text", "Cascadia Mono", "Ctrl"
else:
    UI_FONT, MONO_FONT, MOD = ".AppleSystemUIFont", "Menlo", "⌘"

STYLE = f"""
QWidget {{ color: {INK}; font-size: 13px; font-family: "{UI_FONT}"; }}
QMainWindow, #central {{ background: {GROUND}; }}
#topbar, #rail {{ background: {GROUND}; }}
#railScroll {{ background: {GROUND}; border: 0; }}
QFrame#tile {{ background: {TILE}; border-radius: 16px; }}
QLabel#statLabel {{ color: {INK3}; font-size: 11px; }}
QLabel#statValue {{ font-size: 18px; font-weight: 600; }}
QLabel#statValue[live="true"] {{ color: {GREEN}; }}
QLabel#statValue[warn="true"] {{ color: {AMBER}; }}
QLabel#tileTitle {{ font-size: 13px; font-weight: 600; }}
QLabel#brand {{ color: {INK3}; font-size: 11px; font-weight: 700; letter-spacing: 2px; }}
QStatusBar {{ background: {GROUND}; border-top: 1px solid {LINE}; color: {INK2}; font-size: 11px; }}
QStatusBar QLabel {{ color: {INK2}; font-size: 11px; padding-right: 12px; }}
QPushButton {{ background: {RAISED}; border: 0; border-radius: 10px; padding: 6px 12px; min-height: 18px; }}
QPushButton:hover {{ background: #303237; }}
QPushButton:pressed {{ background: #393C42; }}
QPushButton:disabled {{ color: {DIM}; background: #1F2023; }}
QCheckBox:disabled, QLabel:disabled {{ color: {DIM}; }}
QPushButton#pillbtn {{ background: #2A2C30; border-radius: 18px; min-height: 28px; padding: 6px 16px; font-weight: 600; }}
QPushButton#pillbtn:hover {{ background: #35373C; }}
QPushButton#stop {{ background: #3A1D1F; color: {RED}; border-radius: 18px; min-height: 28px; padding: 6px 16px; font-weight: 700; }}
QPushButton#stop:hover {{ background: #4D2427; }}
QPushButton#stop:pressed {{ background: {RED}; color: #2A0002; }}
QPushButton#primary {{ background: {GREEN}; color: {ON_GREEN}; border: 0; border-radius: 12px; font-size: 15px; font-weight: 700; padding: 10px; }}
QPushButton#primary:hover {{ background: #D4FA5C; }}
QPushButton#store {{ background: transparent; border: 1px dashed #4A4D53; color: {INK2}; }}
QPushButton#store:checked {{ background: {AMBER}; border: 1px solid {AMBER}; color: #2A1A00; font-weight: 700; }}
QPushButton#preset {{ background: {RAISED}; border-radius: 12px; font-size: 13px; font-weight: 600; padding: 4px 2px; min-height: 44px; max-height: 44px; color: #D6D8DB; }}
QPushButton#preset:hover {{ background: #33353A; }}
QPushButton#preset[on="true"] {{ background: {GREEN}; color: {ON_GREEN}; }}
QPushButton#seg {{ padding: 4px 0; border-radius: 8px; font-weight: 600; background: transparent; color: {INK2}; }}
QPushButton#seg:checked {{ background: {RAISED}; color: {INK}; }}
QPushButton#keybtn {{ min-width: 84px; padding: 4px 8px; }}
QPushButton#keybtn:checked {{ border: 1px solid {AMBER}; color: {AMBER}; }}
QPushButton#round {{ background: {RAISED}; border-radius: 19px; color: {INK2}; font-weight: 700; padding: 0; }}
QPushButton#round:hover {{ background: #35373C; color: {INK}; }}
QFrame#updatebar {{ background: #18243A; }}
QProgressBar {{ background: {RAISED}; border: 0; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ background: {GREEN}; border-radius: 4px; }}
QPushButton#link {{ background: transparent; border: 0; color: {INK2}; padding: 2px 4px; font-size: 12px; }}
QPushButton#link:hover {{ color: {INK}; }}
QPushButton#link:checked {{ color: {AMBER}; font-weight: 600; }}
QPushButton#link:disabled, QPushButton#store:disabled, QLabel#muted:disabled {{ color: {DIM}; background: transparent; }}
QPushButton#chip {{ font-size: 12px; padding: 4px 12px; border-radius: 12px; background: {TILE}; }}
QPushButton#chip:hover {{ background: {RAISED}; }}
QPushButton#chip::menu-indicator {{ width: 0; }}
QLabel#section {{ color: {INK2}; font-size: 12px; font-weight: 600; }}
QLabel#hint {{ color: {INK3}; font-size: 11px; }}
QLabel#muted {{ color: {INK2}; }}
QLabel#perf {{ color: {INK3}; font-family: "{MONO_FONT}", Consolas, monospace; font-size: 12px; }}
QLabel#cardTitle {{ font-size: 18px; font-weight: 700; }}
QLabel#monitor {{ background: #000; color: {INK3}; border-radius: 12px; }}
QLabel#pin {{ font-size: 18px; font-weight: 700; color: {AMBER}; letter-spacing: 4px; }}
QLabel#keynote {{ color: {AMBER}; font-size: 11px; }}
QFrame#card {{ background: {TILE}; border: 1px solid {LINE}; border-radius: 16px; }}
QFrame#group {{ background: {TILE}; border-radius: 12px; }}
QCheckBox {{ spacing: 8px; }}
QDialog {{ background: {PANEL}; }}
QLineEdit, QSpinBox, QComboBox {{ background: {RAISED}; border: 1px solid transparent; border-radius: 8px; padding: 4px 8px; min-height: 22px; selection-background-color: {ACCENT}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE}; selection-background-color: {ACCENT}; outline: 0; }}
QSlider::groove:horizontal {{ height: 4px; background: {RAISED}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {GREEN}; border-radius: 2px; }}
QSlider::sub-page:horizontal:disabled {{ background: {DIM}; }}
QSlider::handle:horizontal {{ background: {INK}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3A3D42; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4A4D53; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #3A3D42; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ width: 0; height: 0; background: none; }}
QSplitter::handle {{ background: {GROUND}; }}
QSplitter::handle:hover {{ background: {LINE}; }}
QListWidget, QTreeWidget {{ background: {TILE}; border: 0; border-radius: 12px; padding: 4px; outline: 0; }}
QListWidget::item, QTreeWidget::item {{ padding: 4px 6px; border-radius: 6px; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {ACCENT}; color: #FFFFFF; }}
QHeaderView::section {{ background: {TILE}; color: {INK3}; border: 0; padding: 4px; }}
QToolTip {{ background: {RAISED}; color: {INK}; border: 1px solid {LINE}; padding: 4px 8px; }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE}; padding: 4px; }}
QMenu::item {{ padding: 6px 16px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; }}
QTabWidget::pane {{ border: 0; }}
QTabBar::tab {{ background: transparent; color: {INK2}; padding: 6px 16px; border-radius: 8px; margin-right: 4px; }}
QTabBar::tab:hover {{ color: {INK}; }}
QTabBar::tab:selected {{ background: {RAISED}; color: {INK}; font-weight: 600; }}
"""


def dark_palette():
    pal = QPalette()
    for role, color in (
        (QPalette.Window, PANEL), (QPalette.WindowText, INK), (QPalette.Base, RAISED), (QPalette.AlternateBase, PANEL),
        (QPalette.Text, INK), (QPalette.Button, RAISED), (QPalette.ButtonText, INK), (QPalette.ToolTipBase, RAISED),
        (QPalette.ToolTipText, INK), (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, "#FFFFFF"),
        (QPalette.PlaceholderText, INK3), (QPalette.Mid, LINE), (QPalette.Dark, GROUND), (QPalette.Light, "#3A3D42"),
    ):  # fmt: skip
        pal.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(DIM))
    return pal


def mix(a, b, t):
    """Colour between a (t=0) and b (t=1)."""
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in zip(a.getRgb(), b.getRgb())))


def resource_path(*parts):
    """Files shipped with the app: repo root from source, Contents/Resources in the .app, _internal on Windows."""
    return os.path.join(platform_paths.resource_dir(), *parts)


def dot_icon(color):
    pm = QPixmap(16, 16)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.NoPen)
    p.drawEllipse(4, 4, 8, 8)
    p.end()
    return QIcon(pm)


# --------------------------------------------------------------------------- helpers


def label(text, name=None, wrap=False):
    lbl = QLabel(text)
    if name:
        lbl.setObjectName(name)
    lbl.setWordWrap(wrap)
    return lbl


def nofocus(b):
    b.setFocusPolicy(Qt.NoFocus)
    return b


def hold_button(text, on_press, on_release, w=40, h=40, tip=None):
    b = nofocus(QPushButton(text))
    b.setFixedSize(w, h)
    b.pressed.connect(on_press)
    b.released.connect(on_release)
    if tip:
        b.setToolTip(tip)
    return b


def slider(minv, maxv, value, on_change, scale=100.0, fmt=None, leds=False):
    """Slider with its value at the right; the row exposes .slider for resets and .set(value) to move it silently.
    fmt turns the value into the text shown at the right. leds=True draws it as an Ember-style dot meter."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    s = LedSlider() if leds else QSlider(Qt.Horizontal)
    s.setRange(round(minv * scale), round(maxv * scale))
    s.setValue(round(value * scale))
    s.setFocusPolicy(Qt.NoFocus)
    s.setMinimumWidth(120)
    text = fmt or (lambda x: f"{x:.2f}")
    lbl = label(text(value), "muted")
    lbl.setFixedWidth(36 if fmt is None else 54)
    lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

    def changed(v):
        lbl.setText(text(v / scale))
        on_change(v / scale)

    def set_value(x):
        s.blockSignals(True)
        s.setValue(round(x * scale))
        s.blockSignals(False)
        lbl.setText(text(x))
        s.update()

    s.valueChanged.connect(changed)
    lay.addWidget(s)
    lay.addWidget(lbl)
    row.slider, row.scale, row.set = s, scale, set_value
    return row


def setting(title, help_text, control):
    """A labelled setting on its own rounded group card: title, the control, then a one-line explanation."""
    box = QFrame()
    box.setObjectName("group")
    v = QVBoxLayout(box)
    v.setContentsMargins(14, 10, 14, 10)
    v.setSpacing(4)
    v.addWidget(label(title, "tileTitle"))
    v.addWidget(control)
    v.addWidget(label(help_text, "hint", wrap=True))
    return box


def section(title, *right):
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(label(title, "tileTitle"))
    row.addStretch(1)
    for w in right:
        row.addWidget(w)
    return row


def tile(spacing=10):
    """A rounded rail card; returns (frame, its vertical layout)."""
    f = QFrame()
    f.setObjectName("tile")
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 12, 14, 14)
    v.setSpacing(spacing)
    return f, v


def stat(title):
    """Ember-style readout: small muted label over a big value. Returns (widget, value label)."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(0)
    v.addWidget(label(title, "statLabel"))
    value = label("–", "statValue")
    v.addWidget(value)
    return w, value


def set_flag(widget, name, on):
    """Toggles a QSS dynamic property (e.g. live/warn) and re-polishes only when it changes."""
    if bool(widget.property(name)) != bool(on):
        widget.setProperty(name, bool(on))
        widget.style().unpolish(widget)
        widget.style().polish(widget)


# --------------------------------------------------------------------------- animated widgets


class Switch(QCheckBox):
    """iOS-style switch: text on the left, the switch on the right; the knob slides and the track fills lime.
    Same API as QCheckBox (toggled / isChecked / setChecked), so it drops in for one."""

    W, H = 36, 22

    def __init__(self, text=""):
        super().__init__(text)
        self.setCursor(Qt.PointingHandCursor)
        self._f = anim.Fader(self, 0.0, 160)
        self.toggled.connect(lambda on: self._f.to(1.0 if on else 0.0))

    def setChecked(self, on):
        super().setChecked(on)
        if not self.isVisible():  # set while building or hidden: no slide
            self._f._a.stop()
            self._f.t = 1.0 if on else 0.0

    def sizeHint(self):
        fm = self.fontMetrics()
        tw = fm.horizontalAdvance(self.text()) + 12 if self.text() else 0
        return QSize(tw + self.W, max(self.H, fm.height()) + 4)

    def minimumSizeHint(self):
        return QSize(self.W, self.H)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._f.t
        on = self.isEnabled()
        r = QRectF(self.width() - self.W, (self.height() - self.H) / 2, self.W, self.H)
        if self.text():
            p.setPen(QColor(INK if on else DIM))
            p.drawText(QRectF(0, 0, r.left() - 10, self.height()), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, self.text())
        track = mix("#3A3C41", GREEN, t) if on else QColor("#2A2C30")
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, self.H / 2, self.H / 2)
        k = self.H - 4
        x = r.left() + 2 + (self.W - k - 4) * t
        p.setBrush(QColor("#FFFFFF") if on else QColor("#5A5D63"))
        p.drawEllipse(QRectF(x, r.top() + 2, k, k))

    def heightForWidth(self, w):
        return self.sizeHint().height()


class LedSlider(QSlider):
    """A QSlider drawn as a row of dots (Ember's audio meter). Up to 16 dots; click or drag to set; lit dots ease."""

    DOTS = 16

    def __init__(self):
        super().__init__(Qt.Horizontal)
        self.setFixedHeight(22)
        self.setCursor(Qt.PointingHandCursor)
        self._f = anim.Fader(self, 0.0, anim.FAST)
        self.valueChanged.connect(lambda _v: self._f.to(self._frac()))

    def _n(self):
        return min(self.DOTS, self.maximum() - self.minimum() + 1)

    def _frac(self):
        span = self.maximum() - self.minimum()
        return (self.value() - self.minimum()) / span if span else 1.0

    def _from_x(self, x):
        n = self._n()
        i = min(n - 1, max(0, int(x / max(1, self.width()) * n)))
        return round(self.minimum() + (self.maximum() - self.minimum()) * i / max(1, n - 1))

    def mousePressEvent(self, e):
        if self.isEnabled():
            self.setValue(self._from_x(e.position().x()))

    def mouseMoveEvent(self, e):
        if self.isEnabled() and e.buttons() & Qt.LeftButton:
            self.setValue(self._from_x(e.position().x()))

    def mouseReleaseEvent(self, _e):
        pass

    def paintEvent(self, _):
        if not self._f.running():
            self._f.t = self._frac()  # follows silent .set() moves too
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        n = self._n()
        gap = self.width() / n
        d = min(8.0, gap * 0.6)
        lit = self._f.t * (n - 1) + 1  # dots up to here are lit; the edge dot fades in part way
        cy = self.height() / 2
        for i in range(n):
            a = min(1.0, max(0.0, lit - i))
            col = mix("#33363A", GREEN if self.isEnabled() else "#6A6D72", a)
            p.setBrush(col)
            p.drawEllipse(QPointF(gap * (i + 0.5), cy), d / 2, d / 2)


class Disclosure(QWidget):
    """A rail tile whose body folds away under its title (chevron rotates, height eases). `toggled(open)`."""

    toggled = Signal(bool)

    def __init__(self, title, body, open_=True, *right):
        super().__init__()
        self.frame, v = tile(0)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.frame)
        head = QHBoxLayout()
        head.setSpacing(6)
        self.head_btn = nofocus(QPushButton(title))
        self.head_btn.setObjectName("link")
        self.head_btn.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {INK}; padding: 2px 0; text-align: left;")
        self.head_btn.setCursor(Qt.PointingHandCursor)
        self.head_btn.clicked.connect(lambda: self.set_open(not self.open))
        head.addWidget(self.head_btn, 1)
        for w in right:
            head.addWidget(w)
        self.chev = _Chevron(self)
        head.addWidget(self.chev)
        v.addLayout(head)
        self.body = body
        self.body.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self._gap = QWidget()
        self._gap.setFixedHeight(10)
        v.addWidget(self._gap)
        v.addWidget(body)
        self._a = QVariantAnimation(self, duration=anim.BASE, easingCurve=QEasingCurve.OutCubic)
        self._a.valueChanged.connect(lambda h: self.body.setMaximumHeight(int(h)))
        self._a.finished.connect(self._settled)
        self.open = open_
        self.chev.f.t = 1.0 if open_ else 0.0
        self.body.setVisible(open_)
        self._gap.setVisible(open_)

    def set_open(self, on):
        if on == self.open:
            return
        self.open = on
        self.chev.f.to(1.0 if on else 0.0)
        self.toggled.emit(on)
        full = self.body.sizeHint().height()
        if anim.off():
            self.body.setMaximumHeight(16777215)
            self.body.setVisible(on)
            self._gap.setVisible(on)
            return
        self.body.setVisible(True)
        self._gap.setVisible(True)
        self._a.stop()
        self._a.setStartValue(0 if on else self.body.height())
        self._a.setEndValue(full if on else 0)
        self._a.start()

    def _settled(self):
        self.body.setMaximumHeight(16777215)
        self.body.setVisible(self.open)
        self._gap.setVisible(self.open)


class _Chevron(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self.f = anim.Fader(self, 0.0, anim.BASE)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(9, 9)
        p.rotate(90 * self.f.t)
        p.setPen(QPen(QColor(INK3), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(-2, -4.5), QPointF(2.5, 0), QPointF(-2, 4.5)])


class KeyButton(QPushButton):
    """Shows a key; click it, then press the new key. Esc cancels, Backspace/Delete clears."""

    captured = Signal(int)
    cleared = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("keybtn")
        self.setCheckable(True)
        self.shown = ""
        self.toggled.connect(self._toggled)

    def set_key(self, text):
        self.shown = text
        if not self.isChecked():
            self.setText(text or "—")

    def _toggled(self, on):
        if on:
            self.setText("Press a key…")
            self.setFocus()
        else:
            self.setText(self.shown or "—")

    def event(self, e):
        if self.isChecked() and e.type() == QEvent.KeyPress:  # also takes Tab and Space while listening
            k = int(e.key())
            if k in keys.MODIFIER_KEYS:
                return True
            self.setChecked(False)
            if k in (int(Qt.Key_Backspace), int(Qt.Key_Delete)):
                self.cleared.emit()
            elif k != int(Qt.Key_Escape):
                self.captured.emit(k)
            return True
        return super().event(e)

    def focusOutEvent(self, e):
        self.setChecked(False)
        super().focusOutEvent(e)


class TrackButton(QPushButton):
    """The big start/stop pill: grey when off, fills lime when tracking (eased), with the key hint on the right.
    set_text(title, sub): sub becomes the tooltip; set_key(text) sets the hint."""

    def __init__(self):
        super().__init__()
        self.setObjectName("track")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(44)
        self.setMinimumWidth(210)
        self.setCursor(Qt.PointingHandCursor)
        self.title, self.sub, self.key_text = "", "", "Space"
        self._on = anim.Fader(self, 0.0, anim.BASE)
        self._hover = anim.Fader(self, 0.0, anim.FAST)
        self.toggled.connect(lambda on: self._on.to(1.0 if on else 0.0))

    def set_text(self, title, sub):
        self.title, self.sub = title, sub
        self.setToolTip(sub)
        self.update()

    def set_key(self, text):
        self.key_text = text
        self.update()

    def enterEvent(self, e):
        self._hover.to(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._hover.to(0.0)
        super().leaveEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        t, h = self._on.t, self._hover.t
        if not self.isEnabled():
            bg, fg = QColor("#202124"), QColor(DIM)
        else:
            bg = mix(mix("#2A2C30", "#35373C", h), mix(GREEN, "#D4FA5C", h), t)
            fg = mix(INK, ON_GREEN, t)
        if self.isDown():
            bg = bg.darker(115)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        # status dot: hollow when off, solid when tracking
        cx, cy = 22.0, r.center().y()
        p.setPen(QPen(fg, 2))
        p.setBrush(fg if t > 0.5 else Qt.NoBrush)
        p.drawEllipse(QPointF(cx, cy), 5, 5)
        f = QFont(UI_FONT)
        f.setPixelSize(15)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(fg)
        kf = QFont(UI_FONT)
        kf.setPixelSize(11)
        kf.setWeight(QFont.Weight.DemiBold)
        kw = 0
        if self.key_text:
            p.setFont(kf)
            kw = p.fontMetrics().horizontalAdvance(self.key_text) + 12
            kr = QRectF(r.right() - 14 - kw, cy - 10, kw, 20)
            p.setPen(QPen(fg, 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(kr, 5, 5)
            p.drawText(kr, Qt.AlignCenter, self.key_text)
        p.setFont(f)
        p.setPen(fg)
        p.drawText(QRectF(38, 0, r.width() - 38 - kw - 20, r.height()), Qt.AlignVCenter | Qt.AlignLeft, self.title)
