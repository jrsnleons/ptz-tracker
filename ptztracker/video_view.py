"""VideoView: paints the video with its overlays and turns mouse input into clicks, drags, zoom and stage edits."""
import logging
import math
import re
import time
from dataclasses import asdict

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QWidget,
)

from .stage import angle_to_pixel, pixel_to_angle
from .tracking import TrackSettings
from . import anim, motion
from .widgets import ACTIVE, AMBER, GROUND, INK, INK3, MONO_FONT, OFF, OK, ON_ACTIVE, ON_AMBER, RAISED, RED, TILE, UI_FONT, VIDEO, WARN_FILL, tint

log = logging.getLogger("ptztracker")


class VideoView(QWidget):
    clicked = Signal(float, float)  # frame coordinates
    rect_drawn = Signal(float, float, float, float)  # frame coordinates (stage drawing)
    drag_move = Signal(float, float)  # joystick drag on the video: pan, tilt in -1..1
    drag_end = Signal()
    wheel_zoom = Signal(int)  # +1 zoom in, -1 zoom out, 0 stop
    bounds_edited = Signal(dict)  # stage bounds changed by dragging their edges (live)
    bounds_edit_done = Signal()

    def __init__(self, settings: TrackSettings):
        super().__init__()
        self.settings = settings
        self.data = None
        self.image = None
        self.draw_mode = False
        self._drag = None  # (start, current) in frame coordinates
        self.edit_mode = False  # drag the stage edges (or the whole box) instead of picking heads
        self._edit = None  # (grab, start bounds, start angle) while an edge is being dragged
        self.setMouseTracking(True)
        self._press = None  # widget position of a press that may become a camera drag
        self._joy = False  # True once the press has turned into a camera drag
        self._joy_at = None  # widget position the drag has reached (for the arrow)
        self.drive = True  # dragging on the video moves the camera
        self._wheel_timer = QTimer(self, singleShot=True, interval=250, timeout=lambda: self.wheel_zoom.emit(0))
        self.tracking = False  # lime frame round the video while tracking
        self.tally = None  # "live" / "maybe" / None, set by MainWindow from the auto director
        self._track_at = 0.0  # when tracking last turned on or off (tracking clock)
        self.placeholder = ""  # text shown when there is no video
        self._toasts = []  # [(text, time shown)], oldest first; at most TOAST_MAX
        self._toast_floor = None  # top of a banner painted this frame: toasts stay above it
        self._box = None  # target box eased toward the detector's, so the bracket glides
        self._ripples = []  # (widget point, time) of clicks on the video
        self._frame_at = 0.0
        # Overlay animations read the clock in paintEvent and ride on the frame repaints. This timer only paints while
        # something animates and no frames arrive (no video, paused), so it never adds paints to live video.
        self._anim_timer = QTimer(self, interval=33, timeout=self._anim_tick)
        self.setMinimumSize(640, 360)
        self.setCursor(Qt.CrossCursor)

    TOAST_SECONDS, TOAST_FADE, TOAST_MAX = 1.6, 0.3, 3

    RIPPLE = 0.45  # seconds

    def toast(self, text):
        """A short pill over the video that rises and fades in, then fades out (e.g. 'Speed 2 · Slow').
        Pills stack, newest at the bottom; a new one of the same kind (same text bar the numbers) replaces the old."""
        kind = re.sub(r"[\d%]+", "", text)
        now = time.monotonic()
        self._toasts = [t for t in self._toasts if re.sub(r"[\d%]+", "", t[0]) != kind and now - t[1] < self.TOAST_SECONDS]
        self._toasts = (self._toasts + [(text, now)])[-self.TOAST_MAX:]
        self._kick()

    @property
    def _toast(self):
        """The newest toast as (text, time), or ("", 0.0)."""
        return self._toasts[-1] if self._toasts else ("", 0.0)

    def set_tracking(self, on):
        if on != self.tracking:
            self.tracking = on
            self._track_at = time.monotonic()
            self._kick()

    def _kick(self):
        self.update()
        if not self._anim_timer.isActive():
            self._anim_timer.start()

    def _animating(self, now):
        return bool(
            any(now - t0 < self.TOAST_SECONDS for _, t0 in self._toasts)
            or now - self._track_at < anim.BASE / 1000
            or any(now - t < self.RIPPLE for _, t in self._ripples)
        )

    def _anim_tick(self):
        now = time.monotonic()
        if not self._animating(now):
            self._anim_timer.stop()
            self._ripples = []
            self._toasts = []
            self.update()  # final state
        elif now - self._frame_at > 0.1:  # no live frames to ride on
            self.update()

    def _toast_alpha(self, t0):
        age = time.monotonic() - t0
        if age >= self.TOAST_SECONDS:
            return 0.0
        fade_in = 1.0 if anim.off() else min(1.0, age / 0.15)
        return min(fade_in, (self.TOAST_SECONDS - age) / self.TOAST_FADE)

    def _paint_toast(self, p):
        if not self._toasts:
            return
        f = QFont(UI_FONT)
        f.setPixelSize(15)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        now = time.monotonic()
        newest = now - self._toasts[-1][1]
        push = 1.0 if anim.off() else anim.ease(newest / 0.2)  # older pills slide up as the new one comes in
        y = self.height() - 110.0
        if self._toast_floor is not None:
            y = min(y, self._toast_floor - 24.0)
        for i, (text, t0) in enumerate(reversed(self._toasts)):
            a = self._toast_alpha(t0)
            tr = p.fontMetrics().boundingRect(text).adjusted(-18, -10, 18, 10)
            if i == 0:
                cy = y + (0.0 if anim.off() else 10 * (1 - push))
            else:
                cy = y - i * (tr.height() + 8) * push - (1 - push) * (i - 1) * (tr.height() + 8)
                a *= 0.75  # older ones step back
            if a <= 0:
                continue
            tr.moveCenter(QPointF(self.width() / 2, cy).toPoint())
            p.setPen(Qt.NoPen)
            p.setBrush(tint(TILE, 225 * a))
            p.drawRoundedRect(QRectF(tr), tr.height() / 2, tr.height() / 2)
            p.setPen(tint(INK, 255 * a))
            p.drawText(tr, Qt.AlignCenter, text)
        p.setBrush(Qt.NoBrush)

    def _paint_ripples(self, p):
        now = time.monotonic()
        for pt, t0 in self._ripples:
            k = (now - t0) / self.RIPPLE
            if 0 <= k < 1:
                c = QColor(ACTIVE)
                c.setAlpha(int(230 * (1 - k)))
                p.setPen(QPen(c, 2))
                p.setBrush(Qt.NoBrush)
                rad = 6 + 28 * anim.ease(k)
                p.drawEllipse(pt, rad, rad)

    def _paint_bracket(self, p, br, color):
        """Camera-style corner brackets round the followed head, with a small centre cross."""
        n = max(8.0, min(br.width(), br.height()) * 0.28)
        p.setPen(QPen(color, 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        corners = ((br.left(), br.top(), 1, 1), (br.right(), br.top(), -1, 1), (br.left(), br.bottom(), 1, -1), (br.right(), br.bottom(), -1, -1))
        for x, y, dx, dy in corners:
            p.drawPolyline([QPointF(x, y + dy * n), QPointF(x, y), QPointF(x + dx * n, y)])
        c = br.center()
        p.setPen(QPen(color, 1.5))
        p.drawLine(QPointF(c.x() - 5, c.y()), QPointF(c.x() + 5, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - 5), QPointF(c.x(), c.y() + 5))

    def _paint_status(self, p, r):
        """Top left: the tally badge (ON AIR / PROGRAM ?) when the director runs, then while tracking
        '● TRACKING 00:12:48' (green dot, cream text); the dot breathes, timed off the frame repaints."""
        y = r.y() + 12
        if self.tally:
            live = self.tally == "live"
            tf = QFont(UI_FONT)
            tf.setPixelSize(13)
            tf.setWeight(QFont.Weight.Bold)
            p.setFont(tf)
            text = "ON AIR" if live else "PROGRAM ?"
            bg = QRectF(r.x() + 14, y, p.fontMetrics().horizontalAdvance(text) + 24, 24)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(RED) if live else tint(GROUND, 200))
            p.drawRoundedRect(bg, 11, 11)
            p.setPen(QColor(INK) if live else QColor(AMBER))
            p.drawText(bg, Qt.AlignCenter, text)
            y += 30
        if not self.tracking:
            return
        now = time.monotonic()
        secs = int(now - self._track_at)
        f = QFont(UI_FONT)
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.Bold)
        mf = QFont(MONO_FONT)
        mf.setPixelSize(12)
        clock = f"{secs // 3600:02d}:{secs // 60 % 60:02d}:{secs % 60:02d}"
        p.setFont(mf)
        cw = p.fontMetrics().horizontalAdvance(clock)
        p.setFont(f)
        tw = p.fontMetrics().horizontalAdvance("TRACKING")
        x = r.x() + 14
        bg = QRectF(x, y, 30 + tw + 10 + cw + 12, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(tint(GROUND, 200))
        p.drawRoundedRect(bg, 12, 12)
        dot = QColor(OK)
        dot.setAlpha(255 if anim.off() else int(150 + 105 * (0.5 + 0.5 * math.cos(now * math.pi))))
        p.setBrush(dot)
        p.drawEllipse(QPointF(x + 14, y + 12), 4, 4)
        p.setPen(QColor(INK))
        p.drawText(QRectF(x + 24, y, tw + 4, 24), Qt.AlignVCenter | Qt.AlignLeft, "TRACKING")
        p.setFont(mf)
        p.setPen(QColor(INK))
        p.drawText(QRectF(x + 24 + tw + 10, y, cw + 4, 24), Qt.AlignVCenter | Qt.AlignLeft, clock)

    def show_data(self, data):
        self.data = data
        f = data["frame"]
        h, w = f.shape[:2]
        self.image = QImage(f.data, w, h, f.strides[0], QImage.Format_BGR888).copy()
        self._frame_at = time.monotonic()
        box = data.get("box")
        if box is None or self._box is None or anim.off():
            self._box = None if box is None else list(box)
        else:  # glide: close half the gap each frame
            self._box = [a + (b - a) * 0.5 for a, b in zip(self._box, box)]
        self.update()

    def _rect(self):
        if self.image is None:
            return QRectF(self.rect())
        iw, ih = self.image.width(), self.image.height()
        scale = min(self.width() / iw, self.height() / ih)
        dw, dh = iw * scale, ih * scale
        return QRectF((self.width() - dw) / 2, (self.height() - dh) / 2, dw, dh)

    def _to_frame(self, e):
        r = self._rect()
        x = (e.position().x() - r.x()) / r.width() * self.image.width()
        y = (e.position().y() - r.y()) / r.height() * self.image.height()
        return min(max(x, 0), self.image.width()), min(max(y, 0), self.image.height())

    def _stage_geometry(self):
        d = self.data or {}
        pos, bounds = d.get("pos"), d.get("bounds")
        return (pos, bounds) if (pos is not None and bounds is not None) else (None, None)

    def _hit(self, e):
        """Which part of the stage box is under the mouse: a set of 'l','r','t','b' edges, 'move', or None."""
        pos, b = self._stage_geometry()
        if pos is None or self.image is None:
            return None
        iw, ih = self.image.width(), self.image.height()
        r = self._rect()
        tol = 12 * iw / r.width()  # 12 screen pixels, in frame pixels
        x, y = self._to_frame(e)
        mid_p, mid_t = (b.pan_min + b.pan_max) / 2, (b.tilt_min + b.tilt_max) / 2
        left = angle_to_pixel(b.pan_min, mid_t, pos, iw, ih)
        right = angle_to_pixel(b.pan_max, mid_t, pos, iw, ih)
        top = angle_to_pixel(mid_p, b.tilt_max, pos, iw, ih)
        bottom = angle_to_pixel(mid_p, b.tilt_min, pos, iw, ih)
        if None in (left, right, top, bottom):
            return None
        edges = set()
        within_y = top[1] - tol <= y <= bottom[1] + tol
        within_x = left[0] - tol <= x <= right[0] + tol
        if within_y and abs(x - left[0]) <= tol:
            edges.add("l")
        if within_y and abs(x - right[0]) <= tol:
            edges.add("r")
        if within_x and abs(y - top[1]) <= tol:
            edges.add("t")
        if within_x and abs(y - bottom[1]) <= tol:
            edges.add("b")
        if edges:
            return edges
        if left[0] < x < right[0] and top[1] < y < bottom[1]:
            return "move"
        return None

    def _edit_cursor(self, grab):
        if grab == "move":
            return Qt.SizeAllCursor
        if not grab:
            return Qt.CrossCursor
        if len(grab) == 2:
            return Qt.SizeFDiagCursor if grab in ({"l", "t"}, {"r", "b"}) else Qt.SizeBDiagCursor
        return Qt.SizeHorCursor if grab & {"l", "r"} else Qt.SizeVerCursor

    def _edit_drag(self, e):
        pos, _ = self._stage_geometry()
        if pos is None:
            return
        grab, start, (sp, st) = self._edit
        iw, ih = self.image.width(), self.image.height()
        pan, tilt = pixel_to_angle(*self._to_frame(e), pos, iw, ih)
        new = dict(start)
        gap = 1.0  # keep the box at least this many degrees across
        if grab == "move":
            dp, dt = pan - sp, tilt - st
            new = {"pan_min": start["pan_min"] + dp, "pan_max": start["pan_max"] + dp,
                   "tilt_min": start["tilt_min"] + dt, "tilt_max": start["tilt_max"] + dt}  # fmt: skip
        else:
            if "l" in grab:
                new["pan_min"] = min(pan, start["pan_max"] - gap)
            if "r" in grab:
                new["pan_max"] = max(pan, start["pan_min"] + gap)
            if "t" in grab:
                new["tilt_max"] = max(tilt, start["tilt_min"] + gap)
            if "b" in grab:
                new["tilt_min"] = min(tilt, start["tilt_max"] - gap)
        self.bounds_edited.emit(new)

    def mousePressEvent(self, e):
        if self.image is None:
            return
        pt = self._to_frame(e)
        if self.draw_mode:
            self._drag = (pt, pt)
        elif self.edit_mode and self._hit(e):
            pos, b = self._stage_geometry()
            iw, ih = self.image.width(), self.image.height()
            self._edit = (self._hit(e), asdict(b), pixel_to_angle(*pt, pos, iw, ih))
        else:
            self._press, self._joy = e.position(), False

    def _joystick(self, e):
        """Drag toward where the camera should look; farther from the press point = faster. Squared, like the phone
        remote's joystick, so short drags give fine control. A near-level drag pans only (motion.axis_lock)."""
        reach = max(self.width(), self.height()) * 0.3
        d = e.position() - self._press
        dx, dy = motion.axis_lock(d.x(), -d.y())
        x, y = float(np.clip(dx / reach, -1, 1)), float(np.clip(dy / reach, -1, 1))
        return x * abs(x), y * abs(y)

    def _paint_arrow(self, p, a, b):
        """Arrow from where the drag started to where it is now; a ring at the start marks the stop point."""
        reach = max(self.width(), self.height()) * 0.3
        d = b - a
        length = math.hypot(d.x(), d.y())
        if length < 1:
            return
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(tint(INK, 90), 1, Qt.DashLine))
        p.drawEllipse(a, reach, reach)  # full speed at the dashed ring
        p.setPen(QPen(tint(INK, 230), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawEllipse(a, 5, 5)
        p.drawLine(a, b)
        ux, uy = d.x() / length, d.y() / length
        head = min(16.0, length)
        left = QPointF(b.x() - head * (ux - uy * 0.5), b.y() - head * (uy + ux * 0.5))
        right = QPointF(b.x() - head * (ux + uy * 0.5), b.y() - head * (uy - ux * 0.5))
        p.setBrush(tint(INK, 230))
        p.drawPolygon(QPolygonF([b, left, right]))
        p.setBrush(Qt.NoBrush)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self._drag = (self._drag[0], self._to_frame(e))
            self.update()
        elif self._edit is not None:
            self._edit_drag(e)
        elif self.edit_mode:
            self.setCursor(self._edit_cursor(self._hit(e)))
        elif self._press is not None:
            d = e.position() - self._press
            if self.drive and not self._joy and abs(d.x()) + abs(d.y()) > 8:
                self._joy = True
                self.setCursor(Qt.ClosedHandCursor)
            if self._joy:
                self._joy_at = e.position()
                self.drag_move.emit(*self._joystick(e))
                self.update()

    def wheelEvent(self, e):
        step = e.angleDelta().y()
        if step and self.drive:
            self.wheel_zoom.emit(1 if step > 0 else -1)
            self._wheel_timer.start()

    def mouseReleaseEvent(self, e):
        if self._edit is not None:
            self._edit = None
            self.bounds_edit_done.emit()
            return
        if self._press is not None:
            joy, self._press, self._joy, self._joy_at = self._joy, None, False, None
            self.setCursor(Qt.CrossCursor)
            if joy:
                self.drag_end.emit()
                self.update()
            else:
                now = time.monotonic()
                self._ripples = [r for r in self._ripples if now - r[1] < self.RIPPLE] + [(e.position(), now)]
                self._kick()
                self.clicked.emit(*self._to_frame(e))
            return
        if self._drag is None:
            return
        (x1, y1), (x2, y2) = self._drag[0], self._to_frame(e)
        self._drag = None
        if abs(x2 - x1) > 20 and abs(y2 - y1) > 20:
            self.draw_mode = False
            self.setCursor(Qt.CrossCursor)
            self.rect_drawn.emit(x1, y1, x2, y2)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(VIDEO))
        p.drawRoundedRect(QRectF(self.rect()), 16, 16)
        p.setBrush(Qt.NoBrush)
        if self.image is None:
            p.setPen(QColor(INK3))
            p.setFont(QFont(UI_FONT, 14))
            p.drawText(self.rect().adjusted(48, 0, -48, 0), Qt.AlignCenter | Qt.TextWordWrap, self.placeholder)
            self._paint_toast(p)
            return
        r = self._rect()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(r, self.image)
        sx = r.width() / self.image.width()
        sy = r.height() / self.image.height()

        def box_rect(b):
            return QRectF(r.x() + b[0] * sx, r.y() + b[1] * sy, (b[2] - b[0]) * sx, (b[3] - b[1]) * sy)

        d = self.data
        s = self.settings
        if s.ignore_below < 1.0:
            iy = r.y() + s.ignore_below * r.height()
            p.fillRect(QRectF(r.x(), iy, r.width(), r.bottom() - iy), tint("#000000", 110))
            p.setPen(QPen(tint(RED, 160), 1, Qt.DashLine))
            p.drawLine(QPointF(r.x(), iy), QPointF(r.right(), iy))
        # stage boundary, re-projected for wherever the camera is pointing now
        pos, bounds = d.get("pos"), d.get("bounds")
        iw, ih = self.image.width(), self.image.height()
        if pos is not None and bounds is not None:
            pts = [QPointF(r.x() + x * sx, r.y() + y * sy) for x, y in bounds.outline(pos, iw, ih)]
            if pts:
                p.setPen(QPen(tint(AMBER, 220), 2, Qt.SolidLine if self.edit_mode else Qt.DashLine))
                p.drawPolygon(QPolygonF(pts))
            if self.edit_mode:
                mp, mt = (bounds.pan_min + bounds.pan_max) / 2, (bounds.tilt_min + bounds.tilt_max) / 2
                handles = [(bounds.pan_min, bounds.tilt_max), (mp, bounds.tilt_max), (bounds.pan_max, bounds.tilt_max),
                           (bounds.pan_min, mt), (bounds.pan_max, mt),
                           (bounds.pan_min, bounds.tilt_min), (mp, bounds.tilt_min), (bounds.pan_max, bounds.tilt_min)]  # fmt: skip
                p.setBrush(QColor(AMBER))
                p.setPen(QPen(QColor(ON_ACTIVE), 1))
                for hp, ht in handles:
                    pt = angle_to_pixel(hp, ht, pos, iw, ih)
                    if pt is not None:
                        p.drawRect(QRectF(r.x() + pt[0] * sx - 5, r.y() + pt[1] * sy - 5, 10, 10))
                p.setBrush(Qt.NoBrush)

        for det in d["dets"]:
            off = False
            if pos is not None and bounds is not None:
                a = pixel_to_angle((det[0] + det[2]) / 2, (det[1] + det[3]) / 2, pos, iw, ih)
                off = not bounds.contains(*a)
            p.setPen(QPen(QColor(OFF) if off else tint(INK, 170), 2))
            p.drawRect(box_rect(det))

        # target point + deadzone
        tx, ty = r.x() + s.target_x * r.width(), r.y() + s.target_y * r.height()
        dzx, dzy = s.deadzone_x * r.width(), s.deadzone_y * r.height()
        p.setPen(QPen(tint(INK, 110), 1, Qt.DashLine))
        p.drawRect(QRectF(tx - dzx, ty - dzy, 2 * dzx, 2 * dzy))
        p.setPen(QPen(tint(INK, 180), 1))
        p.drawLine(QPointF(tx - 10, ty), QPointF(tx + 10, ty))
        p.drawLine(QPointF(tx, ty - 10), QPointF(tx, ty + 10))

        if d["box"] is not None:
            color = QColor(AMBER) if d["lost"] else QColor(ACTIVE)
            br = box_rect(self._box or d["box"])
            line = QColor(color)
            line.setAlpha(110)
            p.setPen(QPen(line, 1, Qt.DotLine))
            p.drawLine(br.center(), QPointF(tx, ty))
            self._paint_bracket(p, br, color)
            p.setFont(QFont(UI_FONT, 10, QFont.Bold))
            tag = "Lost" if d["lost"] else "Following"
            tr = p.fontMetrics().boundingRect(tag).adjusted(-7, -3, 7, 3)
            tr.moveBottomLeft(QPointF(br.left(), br.top() - 5).toPoint())
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(tr), tr.height() / 2, tr.height() / 2)
            p.setBrush(Qt.NoBrush)
            p.setPen(QColor(ON_ACTIVE) if not d["lost"] else QColor(ON_AMBER))
            p.drawText(tr, Qt.AlignCenter, tag)

        self._paint_status(p, r)

        # small chips, top right: what the detector sees and what is held still
        chips = [f"{len(d['dets'])} head{'s' if len(d['dets']) != 1 else ''}"]
        if d["ignored"]:
            chips.append(f"{d['ignored']} in audience")
        chips += [name for name, attr in (("Pan locked", "lock_horizontal"), ("Tilt locked", "lock_vertical"), ("Zoom locked", "lock_zoom")) if getattr(s, attr)]
        p.setFont(QFont(UI_FONT, 11))
        x = r.right() - 10
        for text in reversed(chips):
            cr = p.fontMetrics().boundingRect(text).adjusted(-8, -4, 8, 4)
            cr.moveTopRight(QPointF(x, r.y() + 12).toPoint())
            p.setPen(Qt.NoPen)
            p.setBrush(tint(GROUND, 200))
            p.drawRoundedRect(QRectF(cr), cr.height() / 2, cr.height() / 2)
            p.setPen(QColor(INK))
            p.drawText(cr, Qt.AlignCenter, text)
            x = cr.left() - 6
        p.setBrush(Qt.NoBrush)

        state = d.get("stage_state")
        banner = None
        self._toast_floor = None
        if self.draw_mode:
            banner = ("Drag a box around the stage", tint(RAISED, 235))
        elif self.edit_mode:
            banner = ("Editing stage: drag an edge or corner, or the middle to move it", tint(RAISED, 235))
        elif state == "homing":
            prog = d.get("home_progress")
            banner = ("Going back to the stage shot…" + (f"  {round(prog * 100)} %" if prog is not None else ""), tint(WARN_FILL, 235))
        elif state == "waiting":
            banner = ("At the stage shot, waiting for someone on stage", tint(WARN_FILL, 235))
        if banner:
            p.setFont(QFont(UI_FONT, 14, QFont.Bold))
            br = p.fontMetrics().boundingRect(banner[0]).adjusted(-16, -9, 16, 9)
            br.moveCenter(QPointF(r.center().x(), r.bottom() - 32).toPoint())
            self._toast_floor = br.top()
            p.setPen(Qt.NoPen)
            p.setBrush(banner[1])
            p.drawRoundedRect(QRectF(br), 8, 8)
            prog = d.get("home_progress") if state == "homing" else None
            if prog is not None:  # how much of the way back is done, as a thin bar along the banner's foot
                p.setBrush(tint(INK, 200))
                p.drawRoundedRect(QRectF(br.left() + 8, br.bottom() - 4, (br.width() - 16) * max(0.0, min(1.0, prog)), 2), 1, 1)
            p.setBrush(Qt.NoBrush)
            p.setPen(QColor(INK))
            p.drawText(br, Qt.AlignCenter, banner[0])

        if self._drag is not None:
            (x1, y1), (x2, y2) = self._drag
            p.setPen(QPen(QColor(AMBER), 2))
            p.fillRect(box_rect((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))), tint(AMBER, 40))
            p.drawRect(box_rect((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))))

        if self._joy and self._joy_at is not None:
            self._paint_arrow(p, self._press, self._joy_at)
        self._paint_ripples(p)
        self._paint_toast(p)
        if self.tally:  # no frame for plain tracking: the picture stays clean, a ring means on air
            c = QColor(RED) if self.tally == "live" else QColor(AMBER)
            p.setPen(QPen(c, 6 if self.tally == "live" else 3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(3, 3, -3, -3), 16, 16)
