"""Micro-animations that never cost the video anything.

Rules (the video repaints on the GUI thread and the worker drops frames while it is busy):
- Never use QGraphicsEffect: it renders the widget offscreen every paint.
- Never give VideoView its own animation timer while frames arrive; overlays read time.monotonic() in paintEvent.
- Animate only small custom-painted widgets, and call update(), never repaint().
- Everything snaps when `reduced` is on (Settings > About > Reduce motion, or the app sees the video struggling).
"""
from PySide6.QtCore import QEasingCurve, QObject, QVariantAnimation

FAST, BASE, SLOW = 120, 200, 300
reduced = False  # user setting
struggling = False  # set by MainWindow while the video runs slow


def off():
    return reduced or struggling


def ease(t):
    """OutCubic for progress t in 0..1: quick start, soft landing (Apple's non-bouncy spring feel)."""
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 3


class Fader(QObject):
    """A 0..1 value that eases toward a target and repaints its widget; `t` is what paintEvent reads."""

    def __init__(self, widget, start=0.0, ms=BASE):
        super().__init__(widget)
        self.t = start
        self._w = widget
        self._a = QVariantAnimation(self, duration=ms, easingCurve=QEasingCurve.OutCubic)
        self._a.valueChanged.connect(self._set)

    def _set(self, v):
        self.t = float(v)
        self._w.update()

    def to(self, target, ms=None):
        target = float(target)
        self._a.stop()
        if off() or abs(target - self.t) < 1e-3:
            self._set(target)
            return
        self._a.setDuration(ms or self._a.duration())
        self._a.setStartValue(self.t)
        self._a.setEndValue(target)
        self._a.start()

    def running(self):
        return self._a.state() == QVariantAnimation.Running
