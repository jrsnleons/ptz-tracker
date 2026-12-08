"""The look (colours, fonts, stylesheet) and the small widget helpers shared by every window.

Visual direction: "warm booth" (plans/004): warm graphite surfaces, cream ink, the active thing drawn inverted
(cream fill, dark text). Red means on air and nothing else; green is only the small connected dot.
Animated widgets here are custom-painted and use anim.Fader, so they stay cheap (see anim.py)."""
import logging
import os
import re
import time

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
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


INK, INK2, INK3 = "#F2EDE4", "#B8B0A5", "#999084"
GROUND, PANEL, RAISED, LINE = "#121110", "#181614", "#2A2724", "#33302C"
TILE = "#1C1A18"  # the rounded cards the rail is made of
HOVER, PRESS = "#34312D", "#3D3935"  # RAISED under the pointer / pressed
ACTIVE, ON_ACTIVE = "#EDE6DA", "#1A1714"  # the selected / running thing, drawn inverted, and the text on it
ACTIVE_HOVER = "#FFFFFF"
OK = "#5BD08A"  # connected dot only
RED, AMBER = "#FF5A5F", "#FFB020"
ACCENT = ACTIVE  # text selection and focus ring: same cream, no second accent
OFF = "#726A60"  # switch track / unlit dot when off (3:1 on a tile)
DIM = "#5E5850"  # disabled text
VIDEO = "#0A0908"  # behind the picture (letterbox)
WARN_FILL = "#A86400"  # amber deep enough for white text on it (stage banners)
ON_AMBER, ON_RED = "#2A1A00", "#2A0002"  # text on an amber / red fill
STOP_FILL, STOP_HOVER = "#3A1E1C", "#4E2724"  # the Stop pill at rest / under the pointer


def tint(color, alpha):
    """A token colour with an alpha (0-255), for overlays drawn on the video."""
    c = QColor(color)
    c.setAlpha(int(alpha))
    return c


def rgba(color, alpha):
    """The same, as a stylesheet rgba() string."""
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {int(alpha)})"

if platform_paths.IS_WIN:
    # Segoe UI Variable ships with Windows 11 only; Windows 10 falls back to Segoe UI
    UI_FONT, MONO_FONT, MOD = "Segoe UI Variable Text", "Cascadia Mono", "Ctrl"
    QFont.insertSubstitution(UI_FONT, "Segoe UI")
elif platform_paths.IS_MAC:
    UI_FONT, MONO_FONT, MOD = ".AppleSystemUIFont", "Menlo", "⌘"
else:  # Linux: Noto Sans is the KDE / Fedora default; fontconfig picks a sans if it's missing
    UI_FONT, MONO_FONT, MOD = "Noto Sans", "Noto Sans Mono", "Ctrl"
    QFont.insertSubstitutions(UI_FONT, ["Cantarell", "DejaVu Sans"])
    QFont.insertSubstitutions(MONO_FONT, ["Hack", "DejaVu Sans Mono"])

STYLE = f"""
QWidget {{ color: {INK}; font-size: 13px; font-family: "{UI_FONT}", "Segoe UI", sans-serif; }}
QMainWindow, #central {{ background: {GROUND}; }}
#topbar, #rail {{ background: {GROUND}; }}
#railScroll {{ background: {GROUND}; border: 0; }}
QFrame#tile {{ background: {TILE}; border-radius: 22px; }}
QLabel#statLabel {{ color: {INK3}; font-size: 12px; }}
QLabel#statValue {{ font-size: 22px; font-weight: 300; }}
QLabel#statValue[live="true"] {{ color: {INK}; font-weight: 600; }}
QLabel#statValue[warn="true"] {{ color: {AMBER}; }}
QLabel#tileTitle {{ font-size: 13px; font-weight: 600; }}
QLabel#clock {{ font-size: 20px; font-weight: 300; }}
QFrame#nav {{ background: {TILE}; border-radius: 18px; }}
QFrame#pillbar {{ background: {rgba(GROUND, 215)}; border-radius: 24px; }}
QFrame#nav QPushButton#seg {{ padding: 6px 14px; border-radius: 14px; min-height: 16px; }}
QFrame#nav QPushButton#seg:hover {{ background: {RAISED}; color: {INK}; }}
QStatusBar {{ background: {GROUND}; border-top: 1px solid {LINE}; color: {INK2}; font-size: 12px; }}
QStatusBar QLabel {{ color: {INK2}; font-size: 12px; padding-right: 12px; }}
/* every button keeps a 1 px transparent border so the keyboard focus ring never changes its size */
QPushButton {{ background: {RAISED}; border: 1px solid transparent; border-radius: 10px; padding: 5px 11px; min-height: 18px; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: {PRESS}; }}
QPushButton:disabled {{ color: {DIM}; background: {TILE}; }}
QPushButton:focus {{ border: 1px solid {ACCENT}; }}
QCheckBox:disabled, QLabel:disabled {{ color: {DIM}; }}
QPushButton#pillbtn {{ background: {RAISED}; border-radius: 18px; min-height: 28px; padding: 6px 16px; font-weight: 600; }}
QPushButton#pillbtn:hover {{ background: {HOVER}; }}
QPushButton#stop {{ background: {STOP_FILL}; color: {RED}; border-radius: 18px; min-height: 28px; padding: 6px 16px; font-weight: 700; }}
QPushButton#stop:hover {{ background: {STOP_HOVER}; }}
QPushButton#stop:pressed {{ background: {RED}; color: {ON_RED}; }}
QPushButton#primary {{ background: {ACTIVE}; color: {ON_ACTIVE}; border: 2px solid transparent; border-radius: 12px; font-size: 15px; font-weight: 700; padding: 8px; }}
QPushButton#primary:focus {{ border: 2px solid {INK3}; }}
QPushButton#primary:hover {{ background: {ACTIVE_HOVER}; }}
QPushButton#store {{ background: transparent; border: 1px dashed {OFF}; color: {INK2}; }}
QPushButton#store:checked {{ background: {AMBER}; border: 1px solid {AMBER}; color: {ON_AMBER}; font-weight: 700; }}
QPushButton#preset {{ background: {RAISED}; border: 0; border-radius: 12px; font-size: 13px; font-weight: 600; padding: 6px 6px; min-height: 52px; max-height: 52px; color: {INK}; }}
QPushButton#preset:hover {{ background: {HOVER}; }}
QPushButton#preset[named="false"] {{ background: transparent; border: 1px solid {LINE}; color: {INK3}; font-weight: 400; }}
QPushButton#preset[named="false"]:hover {{ background: {RAISED}; color: {INK}; }}
QPushButton#preset[on="true"] {{ background: {ACTIVE}; color: {ON_ACTIVE}; }}
QPushButton#seg {{ padding: 4px 0; border-radius: 8px; font-weight: 600; background: transparent; color: {INK2}; }}
QPushButton#seg:checked {{ background: {RAISED}; color: {INK}; }}
QPushButton#keybtn {{ min-width: 84px; padding: 4px 8px; }}
QPushButton#keybtn:checked {{ border: 1px solid {AMBER}; color: {AMBER}; }}
QPushButton#round {{ background: {RAISED}; border-radius: 19px; color: {INK2}; font-weight: 700; padding: 0; }}
QPushButton#round:hover {{ background: {HOVER}; color: {INK}; }}
QPushButton#round:disabled {{ background: {TILE}; color: {DIM}; }}
QFrame#updatebar {{ background: {RAISED}; }}
QProgressBar {{ background: {RAISED}; border: 0; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ background: {ACTIVE}; border-radius: 4px; }}
QPushButton#link {{ background: transparent; border: 0; color: {INK2}; padding: 2px 4px; font-size: 12px; }}
QPushButton#link:hover {{ color: {INK}; }}
QPushButton#link:checked {{ color: {AMBER}; font-weight: 600; }}
QPushButton#link:disabled, QPushButton#store:disabled, QLabel#muted:disabled {{ color: {DIM}; background: transparent; }}
QPushButton#chip {{ font-size: 12px; padding: 4px 12px; border-radius: 12px; background: {TILE}; }}
QPushButton#chip:hover {{ background: {RAISED}; }}
QPushButton#chip::menu-indicator {{ width: 0; }}
QLabel#section {{ color: {INK2}; font-size: 12px; font-weight: 600; }}
QLabel#hint {{ color: {INK3}; font-size: 12px; }}
QLabel#muted {{ color: {INK2}; }}
QLabel#perf {{ color: {INK3}; font-family: "{MONO_FONT}", Consolas, monospace; font-size: 12px; }}
QLabel#cardTitle {{ font-size: 18px; font-weight: 700; }}
QLabel#monitor {{ background: #000; color: {INK3}; border-radius: 12px; }}
QLabel#pin {{ font-size: 18px; font-weight: 700; color: {AMBER}; letter-spacing: 4px; }}
QLabel#keynote {{ color: {AMBER}; font-size: 12px; }}
QFrame#card {{ background: {TILE}; border: 1px solid {LINE}; border-radius: 22px; }}
QFrame#group {{ background: transparent; border: 0; border-bottom: 1px solid {LINE}; border-radius: 0; }}
QCheckBox {{ spacing: 8px; }}
QDialog {{ background: {PANEL}; }}
QLineEdit, QSpinBox, QComboBox {{ background: {RAISED}; border: 1px solid transparent; border-radius: 8px; padding: 4px 8px; min-height: 22px; selection-background-color: {ACCENT}; selection-color: {ON_ACTIVE}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit[bad="true"] {{ border: 1px solid {AMBER}; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE}; selection-background-color: {ACCENT}; outline: 0; }}
QSlider::groove:horizontal {{ height: 4px; background: {RAISED}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACTIVE}; border-radius: 2px; }}
QSlider::sub-page:horizontal:disabled {{ background: {DIM}; }}
QSlider::handle:horizontal {{ background: {INK}; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {OFF}; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 3px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ width: 0; height: 0; background: none; }}
QSplitter::handle {{ background: {GROUND}; }}
QSplitter::handle:hover {{ background: {LINE}; }}
QListWidget, QTreeWidget {{ background: {TILE}; border: 0; border-radius: 12px; padding: 4px; outline: 0; }}
QListWidget::item, QTreeWidget::item {{ padding: 4px 6px; border-radius: 6px; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {ACCENT}; color: {ON_ACTIVE}; }}
QHeaderView::section {{ background: {TILE}; color: {INK3}; border: 0; padding: 4px; }}
QToolTip {{ background: {RAISED}; color: {INK}; border: 1px solid {LINE}; padding: 4px 8px; }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE}; padding: 4px; }}
QMenu::item {{ padding: 6px 16px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; color: {ON_ACTIVE}; }}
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
        (QPalette.ToolTipText, INK), (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, ON_ACTIVE),
        (QPalette.PlaceholderText, INK3), (QPalette.Mid, LINE), (QPalette.Dark, GROUND), (QPalette.Light, LINE),
    ):  # fmt: skip
        pal.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        pal.setColor(QPalette.Disabled, role, QColor(DIM))
    return pal


def mix(a, b, t):
    """Colour between a (t=0) and b (t=1)."""
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in zip(a.getRgb(), b.getRgb())))


_HOST = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")


def valid_address(text):
    """True for '', an IPv4 address or a host name, each with an optional :port (1-65535)."""
    text = text.strip()
    if not text:
        return True
    host, _, port = text.partition(":")
    if _ and not (port.isdigit() and 1 <= int(port) <= 65535):
        return False
    if host.replace(".", "").isdigit():
        parts = host.split(".")
        return len(parts) == 4 and all(x.isdigit() and int(x) <= 255 for x in parts)
    return bool(_HOST.match(host))


def check_address(edit):
    """Amber border on a QLineEdit while what is typed can't be an address; nothing while it can (or is empty)."""
    def check(text):
        set_flag(edit, "bad", not valid_address(text))
        edit.setToolTip("" if valid_address(text) else "That isn't an address. Type an IP like 192.168.1.20, or a name, with :port if needed")
    edit.textChanged.connect(check)
    check(edit.text())
    return edit


class EmptyHint(QLabel):
    """Centred grey text over an item view while it has no rows; it hides itself as soon as a row is added."""

    def __init__(self, view, text):
        super().__init__(text, view.viewport())
        self.view = view
        self.setObjectName("hint")
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignCenter)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        m = view.model()
        for sig in (m.rowsInserted, m.rowsRemoved, m.modelReset):
            sig.connect(self._sync)
        view.viewport().installEventFilter(self)
        self._sync()

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize:
            self._sync()
        return False

    def _sync(self, *_):
        vp = self.view.viewport()
        self.setGeometry(24, 0, max(0, vp.width() - 48), vp.height())
        self.setVisible(self.view.model().rowCount() == 0)


ARROWS = {"up": 0, "up-right": 45, "right": 90, "down-right": 135, "down": 180, "down-left": 225, "left": 270, "up-left": 315}


def line_icon(name, color=INK, size=18):
    """A drawn icon in one 1.8 px round stroke: an arrow (ARROWS), "x", "home" or "stop" (a filled square).
    Painted at 2x for sharp HiDPI, with a DIM copy for the disabled state."""
    icon = QIcon()
    for mode, col in ((QIcon.Normal, color), (QIcon.Disabled, DIM)):
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(size / 2, size / 2)
        p.setPen(QPen(QColor(col), 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        if name in ARROWS:
            p.rotate(ARROWS[name])
            p.drawLine(QPointF(0, 6), QPointF(0, -6))
            p.drawPolyline([QPointF(-4.5, -1.5), QPointF(0, -6), QPointF(4.5, -1.5)])
        elif name == "x":
            p.drawLine(QPointF(-5, -5), QPointF(5, 5))
            p.drawLine(QPointF(5, -5), QPointF(-5, 5))
        elif name == "home":
            p.drawPolyline([QPointF(-7, -0.5), QPointF(0, -7), QPointF(7, -0.5)])
            p.drawPolyline([QPointF(-5, -2), QPointF(-5, 6), QPointF(5, 6), QPointF(5, -2)])
        elif name == "stop":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(col))
            p.drawRoundedRect(QRectF(-4.5, -4.5, 9, 9), 1.5, 1.5)
        p.end()
        icon.addPixmap(pm, mode)
    return icon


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


def slider(minv, maxv, value, on_change, scale=100.0, fmt=None):
    """Slider with its value at the right; the row exposes .slider for resets and .set(value) to move it silently.
    fmt turns the value into the text shown at the right."""
    row = QWidget()
    lay = QHBoxLayout(row)
    lay.setContentsMargins(0, 0, 0, 0)
    s = QSlider(Qt.Horizontal)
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
    """One settings list row: title, the control, then a one-line explanation, with a divider under it."""
    box = QFrame()
    box.setObjectName("group")
    v = QVBoxLayout(box)
    v.setContentsMargins(4, 4, 4, 14)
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
    if widget.property(name) is None or bool(widget.property(name)) != bool(on):
        widget.setProperty(name, bool(on))
        widget.style().unpolish(widget)
        widget.style().polish(widget)


# --------------------------------------------------------------------------- animated widgets


class Switch(QCheckBox):
    """iOS-style switch: text on the left, the switch on the right; the knob slides and the track fills cream.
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
        return QSize(tw + self.W + 3, max(self.H, fm.height()) + 6)

    def minimumSizeHint(self):
        return QSize(self.W + 3, self.H + 6)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self._f.t
        on = self.isEnabled()
        r = QRectF(self.width() - self.W - 3, (self.height() - self.H) / 2, self.W, self.H)  # 3 px for the focus ring
        if self.text():
            p.setPen(QColor(INK if on else DIM))
            p.drawText(QRectF(0, 0, r.left() - 10, self.height()), Qt.AlignVCenter | Qt.AlignLeft | Qt.TextWordWrap, self.text())
        track = mix(OFF, ACTIVE, t) if on else QColor(RAISED)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, self.H / 2, self.H / 2)
        k = self.H - 4
        x = r.left() + 2 + (self.W - k - 4) * t
        p.setBrush(mix(INK, ON_ACTIVE, t) if on else QColor(DIM))
        p.drawEllipse(QRectF(x, r.top() + 2, k, k))
        if self.hasFocus():  # keyboard focus (Tab) in Settings: a cream ring round the track
            p.setPen(QPen(QColor(ACCENT), 1.5))
            p.setBrush(Qt.NoBrush)
            fr = r.adjusted(-2.5, -2.5, 2.5, 2.5)
            p.drawRoundedRect(fr, fr.height() / 2, fr.height() / 2)

    def heightForWidth(self, w):
        return self.sizeHint().height()


class Dial(QSlider):
    """A speed knob: a 270° arc filled cream up to the value, the value large in the middle, its name under it.
    Drag up / down or scroll to change it. Keeps QSlider's API, and like slider() rows it has .slider and .set()."""

    SWEEP, START = 270.0, 225.0  # degrees; Qt counts counter-clockwise from 3 o'clock
    DRAG_PX = 160  # a drag this long covers the whole range

    def __init__(self, title, fmt, size=92):
        super().__init__(Qt.Horizontal)
        self.title, self.fmt = title, fmt
        self.setAccessibleName(f"{title} speed")
        self.setFixedSize(size, size)
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.SizeVerCursor)
        self.slider, self.scale = self, 1.0
        self._press = None
        self._f = anim.Fader(self, 0.0, anim.FAST)
        self.valueChanged.connect(lambda _v: self._f.to(self._frac()))

    def set(self, x):
        """Moves it without emitting valueChanged (x in the caller's units, see .scale)."""
        self.blockSignals(True)
        self.setValue(round(x * self.scale))
        self.blockSignals(False)
        self._f.to(self._frac())

    def _frac(self):
        span = self.maximum() - self.minimum()
        return (self.value() - self.minimum()) / span if span else 1.0

    def mousePressEvent(self, e):
        if self.isEnabled():
            self._press = (e.position().y(), self.value())

    def mouseMoveEvent(self, e):
        if self._press is not None:
            y0, v0 = self._press
            span = self.maximum() - self.minimum()
            self.setValue(round(v0 + (y0 - e.position().y()) * span / self.DRAG_PX))

    def mouseReleaseEvent(self, _e):
        self._press = None

    def wheelEvent(self, e):
        if self.isEnabled() and e.angleDelta().y():
            self.setValue(self.value() + (self.singleStep() if e.angleDelta().y() > 0 else -self.singleStep()))
        e.accept()

    def paintEvent(self, _):
        if not self._f.running():
            self._f.t = self._frac()  # follows setValue on a hidden dial too
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isEnabled()
        side = min(self.width(), self.height()) - 10
        r = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        p.setPen(QPen(QColor(LINE), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, int(self.START * 16), int(-self.SWEEP * 16))
        t = self._f.t
        if t > 0:
            p.setPen(QPen(QColor(ACTIVE if on else DIM), 5, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r, int(self.START * 16), int(-self.SWEEP * t * 16))
        vf = QFont(UI_FONT)
        vf.setPixelSize(22)
        vf.setWeight(QFont.Weight.Light)
        p.setFont(vf)
        p.setPen(QColor(INK if on else DIM))
        x = self.value() / self.scale
        p.drawText(QRectF(0, r.top(), self.width(), r.height() * 0.62), Qt.AlignHCenter | Qt.AlignBottom, self.fmt(x))
        lf = QFont(UI_FONT)
        lf.setPixelSize(11)
        p.setFont(lf)
        p.setPen(QColor(INK3 if on else DIM))
        p.drawText(QRectF(0, r.top() + r.height() * 0.64, self.width(), 16), Qt.AlignHCenter | Qt.AlignTop, self.title)


def dial(title, minv, maxv, value, on_change, scale, fmt, step=1):
    """A Dial set up like slider(): value in the caller's units, on_change gets them back, .set() moves it silently."""
    d = Dial(title, fmt)
    d.scale = scale
    d.setRange(round(minv * scale), round(maxv * scale))
    d.setSingleStep(step)
    d.setValue(round(value * scale))
    d._f.t = d._frac()
    d.valueChanged.connect(lambda v: on_change(v / scale))
    return d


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
    """The big start/stop pill: grey when off, fills cream when tracking (eased), with the key hint on the right.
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
        self.looking = False  # tracking is on but no head is picked yet: the dot becomes a turning ring
        self._on = anim.Fader(self, 0.0, anim.BASE)
        self._hover = anim.Fader(self, 0.0, anim.FAST)
        self.toggled.connect(lambda on: self._on.to(1.0 if on else 0.0))

    def set_text(self, title, sub):
        self.title, self.sub = title, sub
        self.setAccessibleName(title)
        self.setToolTip(sub)
        self.update()

    def set_key(self, text):
        self.key_text = text
        self.update()

    def set_looking(self, on):
        """Called every frame from the target readout; the ring turns on those repaints, so it costs no timer."""
        if on or self.looking:
            self.looking = on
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
            bg, fg = QColor(TILE), QColor(DIM)
        else:
            bg = mix(mix(RAISED, HOVER, h), mix(ACTIVE, ACTIVE_HOVER, h), t)
            fg = mix(INK, ON_ACTIVE, t)
        if self.isDown():
            bg = bg.darker(115)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        # status dot: hollow when off, solid when tracking, a turning ring while it looks for a head
        cx, cy = 22.0, r.center().y()
        if self.looking and t > 0.5:
            p.setPen(QPen(fg, 2, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            start = 90 if anim.off() else -int(time.monotonic() * 360) % 360
            p.drawArc(QRectF(cx - 6, cy - 6, 12, 12), start * 16, 270 * 16)
        else:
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


class PresetButton(QPushButton):
    """A preset tile. With a picture it paints the shot filling the tile and the number / name on a dark band,
    otherwise it is a plain styled QPushButton (STYLE #preset)."""

    def __init__(self, text=""):
        super().__init__(text)
        self._pix = None
        self._label = text
        self._border = None

    def set_picture(self, path):
        pix = QPixmap(path) if path and os.path.isfile(path) else None
        self._pix = pix if pix is not None and not pix.isNull() else None
        self.update()

    def has_picture(self):
        return self._pix is not None

    def set_label(self, text, border=None):
        """The tile text, and an outline colour (stage slot) used while a picture shows."""
        self._label, self._border = text, border
        self.setText(text)

    def paintEvent(self, e):
        if self._pix is None:
            return super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 12, 12)
        p.setClipPath(clip)
        # fill the tile, cropping the 16:9 shot to the tile's shape
        scaled = self._pix.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        p.drawPixmap(int((self.width() - scaled.width()) / 2), int((self.height() - scaled.height()) / 2), scaled)
        on = bool(self.property("on"))
        if self.underMouse() and not on:
            p.fillRect(r, tint("#FFFFFF", 28))
        lines = self._label.split("\n") if "\n" in self._label else [self._label]
        band_h = min(self.height(), 20)
        band = QRectF(r.left(), r.bottom() - band_h, r.width(), band_h)
        p.fillRect(band, tint(ACTIVE if on else "#000000", 235 if on else 170))
        if not self.isEnabled():
            p.fillRect(r, tint(PANEL, 170))
        p.setClipping(False)
        p.setPen(QColor(ON_ACTIVE if on else INK) if self.isEnabled() else QColor(DIM))
        f = self.font()
        f.setPixelSize(12)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.drawText(band.adjusted(6, 0, -6, 0), Qt.AlignCenter, " ".join(lines))
        edge = ACTIVE if on else self._border
        if edge:
            p.setPen(QPen(QColor(edge), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 11, 11)
        p.end()

