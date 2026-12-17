"""Calibration routines that run as small timed state machines on the UI thread.

AutoCalibration: nudges pan then tilt by a known angle, measures how far the
image shifted (phase correlation) and from that derives:
  - degrees per pixel  -> field of view (fov_h / fov_v)
  - which way each servo turns the camera -> invert_pan / invert_tilt

LaserCalibration: photographs the scene with the laser off and on, and finds
the dot in the difference image -> aim point (where the laser hits on screen).
"""

import cv2
import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

SETTLE_MS = 1200


def _gray(frame):
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    win = cv2.createHanningWindow((g.shape[1], g.shape[0]), cv2.CV_32F)
    return g, win


class AutoCalibration(QObject):
    """get_frame() -> BGR ndarray or None; move(pan, tilt); log(str); done(dict|None)."""
    progress = Signal(str)
    finished = Signal(object)

    def __init__(self, get_frame, move, cfg, step_deg=10, parent=None):
        super().__init__(parent)
        self.get_frame, self.move, self.cfg, self.step = get_frame, move, cfg, step_deg
        self.result = {}
        self._frames = {}
        self.tilt_on = cfg["mount"].get("tilt_enabled", True)
        self._steps = [("move", "center"), ("grab", "c0"), ("move", "pan"), ("grab", "p1")]
        if self.tilt_on:
            self._steps += [("move", "center"), ("grab", "c1"), ("move", "tilt"), ("grab", "t1")]
        self._steps += [("move", "center"), ("solve", None)]
        self._i = 0
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._run)
        self.cancelled = False

    def start(self):
        self.progress.emit("CALIBRATION START - keep the scene still")
        self._run()

    def cancel(self):
        self.cancelled = True
        self._timer.stop()
        m = self.cfg["mount"]
        self.move(m["pan_center"], m["tilt_center"])
        self.finished.emit(None)

    def _run(self):
        if self.cancelled:
            return
        kind, arg = self._steps[self._i]
        self._i += 1
        m = self.cfg["mount"]
        pc, tc = m["pan_center"], m["tilt_center"]
        if kind == "move":
            if arg == "center":
                self.move(pc, tc)
            elif arg == "pan":
                self.progress.emit(f"PAN +{self.step}°")
                self.move(min(m["pan_max"], pc + self.step), tc)
            elif arg == "tilt":
                self.progress.emit(f"TILT +{self.step}°")
                self.move(pc, min(m["tilt_max"], tc + self.step))
            self._timer.start(SETTLE_MS)
            return
        if kind == "grab":
            f = self.get_frame()
            if f is None:
                self.progress.emit("NO CAMERA FRAME - aborted")
                self.finished.emit(None)
                return
            self._frames[arg] = f.copy()
            self._timer.start(50)
            return
        if kind == "solve":
            self.finished.emit(self._solve())

    def _shift(self, a, b):
        ga, win = _gray(a)
        gb, _ = _gray(b)
        (dx, dy), resp = cv2.phaseCorrelate(ga, gb, win)
        return dx, dy, resp

    def _solve(self):
        m = self.cfg["mount"]
        f = self._frames
        h, w = f["c0"].shape[:2]
        pdx, pdy, presp = self._shift(f["c0"], f["p1"])
        if "t1" in f:
            tdx, tdy, tresp = self._shift(f["c1"], f["t1"])
        else:
            tdx = tdy = tresp = 0.0
        actual_pan = min(m["pan_max"], m["pan_center"] + self.step) - m["pan_center"]
        actual_tilt = min(m["tilt_max"], m["tilt_center"] + self.step) - m["tilt_center"]
        self.progress.emit(f"PAN shift {pdx:+.1f}px (q={presp:.2f})  TILT shift {tdy:+.1f}px (q={tresp:.2f})")
        problems = []
        if presp < 0.05 or abs(pdx) < 3 or actual_pan <= 0:
            problems.append("pan")
        if "t1" in f and (tresp < 0.05 or abs(tdy) < 3 or actual_tilt <= 0):
            problems.append("tilt")
        if problems:
            self.progress.emit("NOT ENOUGH IMAGE SHIFT for " + "/".join(problems).upper() +
                               " - aim at a detailed, still scene (not a blank wall) and retry")
            if "pan" in problems and ("tilt" in problems or "t1" not in f):
                return None
        out = {}
        if "pan" not in problems:
            px_per_deg = abs(pdx) / actual_pan
            out["fov_h"] = round(w / px_per_deg, 1)
            # pan+ should turn the camera LEFT (non-inverted) -> scene moves RIGHT (dx > 0)
            out["invert_pan"] = pdx < 0
        if "t1" in f and "tilt" not in problems:
            px_per_deg = abs(tdy) / actual_tilt
            out["fov_v"] = round(h / px_per_deg, 1)
            # tilt+ should turn the camera DOWN (non-inverted) -> scene moves UP (dy < 0)
            out["invert_tilt"] = tdy > 0
        return out


class LaserCalibration(QObject):
    """set_laser(bool); get_frame(); finished(dict|None) with aim_x, aim_y normalized."""
    progress = Signal(str)
    finished = Signal(object)

    def __init__(self, get_frame, set_laser, parent=None):
        super().__init__(parent)
        self.get_frame, self.set_laser = get_frame, set_laser
        self._timer = QTimer(self, singleShot=True)
        self._off = None
        self._stage = 0

    def start(self):
        self.progress.emit("LASER CAL - point at a matte surface 1-3 m away")
        self.set_laser(False)
        self._stage = 0
        self._timer.timeout.connect(self._run)
        self._timer.start(700)

    def _run(self):
        f = self.get_frame()
        if f is None:
            self.set_laser(False)
            self.progress.emit("NO CAMERA FRAME - aborted")
            self.finished.emit(None)
            return
        if self._stage == 0:
            self._off = f.copy()
            self.set_laser(True)
            self._stage = 1
            self._timer.start(700)
            return
        on = f.copy()
        self.set_laser(False)
        self.finished.emit(self._solve(self._off, on))

    def _solve(self, off, on):
        diff = cv2.absdiff(on, off).astype(np.int16)
        b, g, r = diff[..., 0], diff[..., 1], diff[..., 2]
        # red lasers raise red (and overall brightness) the most
        score = np.clip(r + (r - (b + g) // 2) + (b + g + r) // 3, 0, 1000).astype(np.float32)
        score = cv2.GaussianBlur(score, (9, 9), 0)
        _, mx, _, loc = cv2.minMaxLoc(score)
        mean = float(score.mean())
        h, w = score.shape
        self.progress.emit(f"LASER peak {mx:.0f} vs background {mean:.1f}")
        if mx < 40 or mx < mean * 8:
            self.progress.emit("LASER DOT NOT FOUND - check wiring/room light, or set aim point by clicking")
            return None
        return {"aim_x": round(loc[0] / w, 4), "aim_y": round(loc[1] / h, 4)}
