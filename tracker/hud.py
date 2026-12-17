"""Video view with a minimal overlay drawn on top of the camera feed.

Mouse:
  left click        aim the mount at that point (or sample color / set aim point,
                    depending on click_mode)
  left drag         designate a target box (starts TARGET tracking)
  right click       clear target
"""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from .i18n import tr
from .theme import ACCENT, LOCK, WARN

DRAG_THRESHOLD = 6  # px before a press counts as a drag


class HudView(QWidget):
    aim_requested = Signal(float, float)   # offset from center, -0.5..0.5 of frame
    target_changed = Signal(object)        # QRectF in normalized coords, or None
    color_clicked = Signal(float, float)   # normalized point (COLOR mode)
    aimpoint_clicked = Signal(float, float)  # normalized point (aim point calibration)

    def __init__(self, cfg: dict, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)

        self.image: QImage | None = None
        self.fps = 0.0
        self.cam_name = "No camera"
        self.pan = self.tilt = 90
        self.step = 2
        self.led = False
        self.link = "OFFLINE"
        self.track = None                    # vision.TrackResult
        self.ctrl = None                     # control.ControlOutput
        self.follow = False
        self.laser_armed = False
        self.laser_on = False
        self.click_mode = "aim"              # aim | color | aimpoint
        self.calibrating = ""                # text while a calibration runs
        self.hud_visible = True
        self.message = ""                    # short flash message
        self._msg_ticks = 0

        self._press = None
        self._drag = None
        self._mouse = None

        t = QTimer(self)
        t.timeout.connect(self._on_tick)
        t.start(400)

    # ---- state setters ----
    def set_frame(self, img: QImage, fps: float):
        self.image, self.fps = img, fps
        self.update()

    @property
    def target(self):
        """Current followed box as normalized QRectF (or None)."""
        if self.track is None or self.track.box is None:
            return None
        return QRectF(*self.track.box)

    def aim_point(self) -> QPointF:
        r = self.video_rect()
        c = self.cfg["calib"]
        return QPointF(r.x() + c["aim_x"] * r.width(), r.y() + c["aim_y"] * r.height())

    def flash(self, text: str):
        self.message, self._msg_ticks = text, 6
        self.update()

    def _on_tick(self):
        if self._msg_ticks:
            self._msg_ticks -= 1
            if not self._msg_ticks:
                self.message = ""
                self.update()

    # ---- geometry ----
    def video_rect(self) -> QRectF:
        w, h = self.width(), self.height()
        iw, ih = (self.image.width(), self.image.height()) if self.image else (16, 9)
        s = min(w / iw, h / ih)
        vw, vh = iw * s, ih * s
        return QRectF((w - vw) / 2, (h - vh) / 2, vw, vh)

    def _to_norm(self, p) -> QPointF:
        r = self.video_rect()
        return QPointF(min(max((p.x() - r.x()) / r.width(), 0), 1),
                       min(max((p.y() - r.y()) / r.height(), 0), 1))

    def _norm_rect_to_widget(self, n: QRectF) -> QRectF:
        r = self.video_rect()
        return QRectF(r.x() + n.x() * r.width(), r.y() + n.y() * r.height(),
                      n.width() * r.width(), n.height() * r.height())

    # ---- mouse ----
    def mousePressEvent(self, e):
        self.setFocus()
        if e.button() == Qt.MouseButton.LeftButton:
            self._press = e.position()
            self._drag = None
        elif e.button() == Qt.MouseButton.RightButton:
            self.target_changed.emit(None)
            self.update()

    def mouseMoveEvent(self, e):
        self._mouse = e.position()
        if self._press is not None:
            d = e.position() - self._press
            if self._drag is not None or math.hypot(d.x(), d.y()) > DRAG_THRESHOLD:
                self._drag = QRectF(self._press, e.position()).normalized()
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        if self._drag is not None and self._drag.width() > 8 and self._drag.height() > 8:
            a, b = self._to_norm(self._drag.topLeft()), self._to_norm(self._drag.bottomRight())
            self.target_changed.emit(QRectF(a, b).normalized())
        elif self._drag is None:
            n = self._to_norm(self._press)
            if self.click_mode == "color":
                self.color_clicked.emit(n.x(), n.y())
            elif self.click_mode == "aimpoint":
                self.aimpoint_clicked.emit(n.x(), n.y())
            else:
                c = self.cfg["calib"]
                self.aim_requested.emit(n.x() - c["aim_x"], n.y() - c["aim_y"])
        self._press = self._drag = None
        self.update()

    def leaveEvent(self, e):
        self._mouse = None
        self.update()

    # ---- painting ----
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#0d0d0d"))
        r = self.video_rect()
        hud = self.cfg["hud"]
        accent, lock, warn = QColor(ACCENT), QColor(LOCK), QColor(WARN)

        font = QFont("Segoe UI")
        font.setPixelSize(int(max(11, min(r.width(), r.height() * 1.5) / 55)))
        p.setFont(font)

        if self.image is not None:
            p.drawImage(r, self.image)
        else:
            self._text(p, r.center().x(), r.center().y(), tr("No camera"), QColor("#777"),
                       Qt.AlignmentFlag.AlignHCenter)

        if not (self.hud_visible and hud["enabled"]):
            p.end()
            return

        locked = self.ctrl is not None and self.ctrl.locked
        if hud["show_grid"]:
            self._draw_grid(p, r)
        if hud.get("show_candidates", True) and self.track is not None:
            self._draw_candidates(p)
        if self.target is not None:
            lost = self.track.state != "TRACKING"
            self._draw_target(p, warn if lost else (lock if locked else accent), lost)
        self._draw_reticle(p, r, lock if (self.led or locked) else QColor(255, 255, 255, 220), accent)
        if self._drag is not None:
            p.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self._drag)
        self._draw_info(p, r)
        self._draw_status(p, r, warn, lock)
        if self._mouse is not None and r.contains(self._mouse) and self._drag is None:
            self._draw_cursor_readout(p)
        p.end()

    def _text(self, p, x, y, s, color, align=Qt.AlignmentFlag.AlignLeft):
        w = p.fontMetrics().horizontalAdvance(s)
        if align == Qt.AlignmentFlag.AlignRight:
            x -= w
        elif align == Qt.AlignmentFlag.AlignHCenter:
            x -= w / 2
        p.setPen(QColor(0, 0, 0, 160))
        p.drawText(QPointF(x + 1, y + 1), s)
        p.setPen(color)
        p.drawText(QPointF(x, y), s)

    def _chip(self, p, x, y, s, color, align=Qt.AlignmentFlag.AlignLeft):
        """Text on a small dark rounded background. (x, y) is the top-left / top-right corner."""
        fm = p.fontMetrics()
        pad = fm.height() * 0.4
        w, h = fm.horizontalAdvance(s) + 2 * pad, fm.height() + pad
        if align == Qt.AlignmentFlag.AlignRight:
            x -= w
        elif align == Qt.AlignmentFlag.AlignHCenter:
            x -= w / 2
        box = QRectF(x, y, w, h)
        path = QPainterPath()
        path.addRoundedRect(box, h / 2.5, h / 2.5)
        p.fillPath(path, QColor(0, 0, 0, 150))
        p.setPen(color)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, s)

    def _draw_grid(self, p, r):
        p.setPen(QPen(QColor(255, 255, 255, 40), 1))
        for i in (1, 2):
            x = r.left() + r.width() * i / 3
            y = r.top() + r.height() * i / 3
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))

    def _draw_reticle(self, p, r, c, accent):
        ap = self.aim_point()
        s = max(10.0, min(r.width(), r.height()) / 30)
        p.setPen(QPen(c, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            p.drawLine(QPointF(ap.x() + dx * s * 0.4, ap.y() + dy * s * 0.4),
                       QPointF(ap.x() + dx * s, ap.y() + dy * s))
        if self.laser_on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(LOCK))
            p.drawEllipse(ap, 3, 3)
            p.setBrush(Qt.BrushStyle.NoBrush)
        if self.ctrl is not None and self.ctrl.lock_progress > 0:
            rad = s * 1.6
            rect = QRectF(ap.x() - rad, ap.y() - rad, 2 * rad, 2 * rad)
            p.setPen(QPen(QColor(LOCK) if self.ctrl.locked else accent, 2))
            p.drawArc(rect, 90 * 16, -int(360 * 16 * self.ctrl.lock_progress))

    def _draw_candidates(self, p):
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for b in self.track.candidates:
            p.drawRect(self._norm_rect_to_widget(QRectF(*b)))

    def _draw_target(self, p, c, lost=False):
        t = self._norm_rect_to_widget(self.target)
        p.setPen(QPen(c, 2, Qt.PenStyle.DashLine if lost else Qt.PenStyle.SolidLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(t, 4, 4)
        tid = getattr(self.track, "box_id", None)
        if tid:
            self._text(p, t.left(), t.top() - 5, f"#{tid}", c)

    def _draw_info(self, p, r):
        """Small chips: mode/follow top-left, fps/link/laser top-right, angles bottom-left."""
        lh = p.fontMetrics().height() * 1.6
        x, y = r.left() + 10, r.top() + 10
        mode = self.track.mode if self.track is not None else "OFF"
        self._chip(p, x, y, tr(f"{mode.title()} · {'following' if self.follow else 'not following'}"),
                   QColor("#ddd"))
        if self.track is not None and self.track.info and mode != "OFF":
            self._chip(p, x, y + lh, tr(self.track.info).capitalize(), QColor("#aaa"))

        xr = r.right() - 10
        right = f"{self.fps:.0f} fps"
        if self.link != "ONLINE":
            right += f" · {tr(self.link.lower())}"
        self._chip(p, xr, y, right, QColor("#ddd"), Qt.AlignmentFlag.AlignRight)
        if self.laser_on or self.laser_armed:
            self._chip(p, xr, y + lh, tr("laser on" if self.laser_on else "laser armed"),
                       QColor(LOCK if self.laser_on else WARN), Qt.AlignmentFlag.AlignRight)

        yb = r.bottom() - 10 - p.fontMetrics().height() * 1.4
        self._chip(p, x, yb, f"{tr('pan')} {self.pan:.0f}°  {tr('tilt')} {self.tilt:.0f}°", QColor("#ddd"))

    def _draw_status(self, p, r, warn, lock):
        status = self.ctrl.status if self.ctrl is not None else "STANDBY"
        if self.calibrating:
            text, col = tr(f"Calibrating: {self.calibrating}"), warn
        elif self.message:
            text, col = tr(self.message).capitalize(), QColor("#ddd")
        elif self.click_mode == "aimpoint":
            text, col = tr("Click the laser dot"), warn
        elif status == "LOCKED":
            text, col = tr("Locked"), lock
        elif status in ("LOST", "PATROL", "SEARCHING"):
            text, col = tr(status.title()), warn
        else:
            return
        yb = r.bottom() - 10 - p.fontMetrics().height() * 1.4
        self._chip(p, r.center().x(), yb, text, col, Qt.AlignmentFlag.AlignHCenter)

    def _draw_cursor_readout(self, p):
        n = self._to_norm(self._mouse)
        m = self.cfg["mount"]
        c = self.cfg["calib"]
        dx = (n.x() - c["aim_x"]) * m["fov_h"]
        dy = (c["aim_y"] - n.y()) * m["fov_v"]
        self._text(p, self._mouse.x() + 14, self._mouse.y() - 10,
                   f"{dx:+.1f}° {dy:+.1f}°", QColor(255, 255, 255, 180))
