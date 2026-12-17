"""Turns vision results into servo commands, decides LOCK, handles a lost target.

Pure logic (no Qt) so it is easy to reason about and test.

Angles: "azimuth" (az) is degrees right of the mount's pan center, "elevation"
(el) degrees up from the tilt center.

How following works
  1. The camera frame is old by the time we see it, and the servos take time to
     reach a command. ServoModel replays the firmware's rate limit to estimate
     where the mount *actually* pointed when the frame was taken.
  2. That pointing + the on-screen error gives the target's world bearing, which
     an alpha-beta filter smooths into a position + angular velocity.
  3. The mount is commanded toward the filtered bearing plus a little lead from
     its velocity. Because the measurement is latency-corrected, the loop does
     not over-correct and oscillate.
  4. LOCK uses the smoothed error with hysteresis (enter at lock_radius, release
     at lock_radius * lock_release) and a short grace period for dropped frames.
"""

import math
from collections import deque
from dataclasses import dataclass

LOST_ACTIONS = ["Last seen", "Hold", "Center"]
SERVO_RATE = 200.0  # deg/s, firmware: STEP_DEG 2 every TICK_MS 10


@dataclass
class ControlOutput:
    pan: float
    tilt: float
    locked: bool
    status: str            # STANDBY | SEARCHING | TRACKING | LOCKED | LOST | PATROL
    lock_progress: float   # 0..1, how far into the lock timer we are
    error_deg: tuple | None = None
    target_az: float | None = None
    last_seen_az: float | None = None
    last_seen_age: float | None = None
    patrol_index: int | None = None


class ServoModel:
    """Estimated real servo angles over time (the firmware slews at SERVO_RATE)."""

    def __init__(self):
        self.pos = None        # (pan, tilt) estimated actual
        self.target = None
        self.t = None
        self.hist = deque(maxlen=200)

    def _advance(self, now):
        if self.pos is None:
            return
        dt = max(0.0, now - self.t)
        step = SERVO_RATE * dt
        self.pos = tuple(p + max(-step, min(step, g - p)) for p, g in zip(self.pos, self.target))
        self.t = now
        self.hist.append((now, self.pos))

    def command(self, now, pan, tilt):
        if self.pos is None:
            self.pos = self.target = (pan, tilt)
            self.t = now
            self.hist.append((now, self.pos))
            return
        self._advance(now)
        self.target = (pan, tilt)

    def at(self, t):
        """Estimated (pan, tilt) at time t."""
        if not self.hist:
            return None
        self._advance(max(t, self.t))
        for ht, pos in reversed(self.hist):
            if ht <= t:
                return pos
        return self.hist[0][1]


class AlphaBeta:
    """1-D alpha-beta filter: smoothed position + velocity of a target bearing."""

    def __init__(self, alpha=0.55, beta=0.12):
        self.alpha, self.beta = alpha, beta
        self.x = self.v = None
        self.t = None

    def reset(self):
        self.x = self.v = self.t = None

    def update(self, t, z):
        if self.x is None:
            self.x, self.v, self.t = z, 0.0, t
            return self.x
        dt = max(1e-3, t - self.t)
        pred = self.x + self.v * dt
        r = z - pred
        self.x = pred + self.alpha * r
        self.v = max(-120.0, min(120.0, self.v + self.beta * r / dt))
        self.t = t
        return self.x

    def predict(self, t):
        return None if self.x is None else self.x + self.v * (t - self.t)


class TrackController:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.servo = ServoModel()
        self.f_az, self.f_el = AlphaBeta(), AlphaBeta()
        self.reset()
        self.paused_until = 0.0           # operator nudged the mount: stop correcting briefly

    def reset(self, keep_memory=False):
        self.locked = False
        self._in_zone_since = None
        self._last_seen = None
        self._lost_handled = False
        self._patrol_i = -1
        self._patrol_next = 0.0
        self._sweep_dir = 1
        self._err = None                  # smoothed on-screen error (deg)
        self._target_id = None
        self.f_az.reset()
        self.f_el.reset()
        if not keep_memory:
            self.last_seen_az = None

    # ---- helpers ----
    def _signs(self):
        m = self.cfg["mount"]
        return (-1 if m["invert_pan"] else 1), (-1 if m["invert_tilt"] else 1)

    def cam_az(self, pan):
        sp, _ = self._signs()
        return -(pan - self.cfg["mount"]["pan_center"]) * sp

    def cam_el(self, tilt):
        _, st = self._signs()
        return -(tilt - self.cfg["mount"]["tilt_center"]) * st

    def pan_for_az(self, az):
        sp, _ = self._signs()
        m = self.cfg["mount"]
        return max(m["pan_min"], min(m["pan_max"], m["pan_center"] - sp * az))

    def tilt_for_el(self, el):
        _, st = self._signs()
        m = self.cfg["mount"]
        return max(m["tilt_min"], min(m["tilt_max"], m["tilt_center"] - st * el))

    def command(self, now, pan, tilt):
        """Tell the model a new servo command was sent (manual or automatic)."""
        self.servo.command(now, pan, tilt)

    # ---- main ----
    def update(self, result, now: float, pan: float, tilt: float, follow: bool) -> ControlOutput:
        t = self.cfg["track"]
        m = self.cfg["mount"]
        c = self.cfg["calib"]
        tilt_on = m.get("tilt_enabled", True)
        if self.servo.pos is None:
            self.servo.command(now, pan, tilt)
        age = None if self._last_seen is None else now - self._last_seen

        def out(status, locked=False, progress=0.0, err=None, taz=None, pidx=None):
            return ControlOutput(pan, tilt, locked, status, progress, err, taz,
                                 self.last_seen_az, age, pidx)

        if result is None or result.mode == "OFF":
            self.locked = False
            self._in_zone_since = None
            return out("STANDBY")

        center = result.center if result.state == "TRACKING" else None

        if center is None:
            # ---------------- no target ----------------
            self._in_zone_since = None
            gone = 1e9 if self._last_seen is None else now - self._last_seen
            # Short dropouts (one bad frame) keep the lock so the laser does not flicker.
            if self.locked and gone <= t["lock_grace"]:
                return out("LOCKED", True, 1.0)
            self.locked = False
            self._err = None
            status = "SEARCHING" if result.state in ("SEARCHING", "NEED_INPUT") else "LOST"
            if not follow:
                return out(status)

            if gone >= t["lost_timeout"] and not self._lost_handled and self._last_seen is not None:
                action = t["lost_action"]
                if action == "Center":
                    pan, tilt = m["pan_center"], m["tilt_center"]
                elif action == "Last seen" and self.f_az.x is not None:
                    lead = max(-20.0, min(20.0, self.f_az.v * 0.6))
                    pan = self.pan_for_az(self.f_az.x + lead)
                    if tilt_on and self.f_el.x is not None:
                        tilt = self.tilt_for_el(self.f_el.x)
                self._lost_handled = True

            if t["patrol_enabled"] and gone >= t["lost_timeout"] + t["patrol_after"]:
                status = "PATROL"
                if now >= self._patrol_next:
                    pts = [p for p in t["patrol_points"] if m["pan_min"] <= p <= m["pan_max"]]
                    if pts:
                        self._patrol_i = (self._patrol_i + 1) % len(pts)
                        pan = pts[self._patrol_i]
                    else:  # no points: sweep the whole range in steps
                        nxt = pan + self._sweep_dir * t["scan_step"]
                        if nxt > m["pan_max"] or nxt < m["pan_min"]:
                            self._sweep_dir *= -1
                            nxt = pan + self._sweep_dir * t["scan_step"]
                        pan = max(m["pan_min"], min(m["pan_max"], nxt))
                    if tilt_on:
                        tilt = m["tilt_center"]
                    self._patrol_next = now + t["patrol_dwell"]
                return out(status, pidx=self._patrol_i if t["patrol_points"] else None)
            return out(status)

        # ---------------- target visible ----------------
        if result.box_id != self._target_id:   # a different target: start fresh
            self._target_id = result.box_id
            self.f_az.reset()
            self.f_el.reset()
            self._err = None
            self.locked = False
            self._in_zone_since = None

        ex_deg = (center[0] - c["aim_x"]) * m["fov_h"]   # + = target right of aim point
        ey_deg = (center[1] - c["aim_y"]) * m["fov_v"]   # + = target below aim point
        ey_deg_ctrl = ey_deg if tilt_on else 0.0

        # Where was the mount really pointing when this frame was taken?
        t_frame = now - t["latency"]
        seen = self.servo.at(t_frame) or (pan, tilt)
        meas_az = self.cam_az(seen[0]) + ex_deg
        meas_el = self.cam_el(seen[1]) - ey_deg_ctrl
        est_az = self.f_az.update(t_frame, meas_az)
        est_el = self.f_el.update(t_frame, meas_el)

        self.last_seen_az = est_az
        self._last_seen = now
        age = 0.0
        self._lost_handled = False
        self._patrol_next = now + t["patrol_dwell"]

        if follow and now >= self.paused_until:
            lead = t["lead"]
            want_az = self.f_az.predict(now + lead)
            want_el = self.f_el.predict(now + lead)
            lim, gain, db = t["max_step"], t["gain"], t["deadband"]
            daz = want_az - self.cam_az(pan)
            if abs(daz) > db:
                daz = max(-lim, min(lim, daz * gain))
                pan = self.pan_for_az(self.cam_az(pan) + daz)
            if tilt_on:
                delv = want_el - self.cam_el(tilt)
                if abs(delv) > db:
                    delv = max(-lim, min(lim, delv * gain))
                    tilt = self.tilt_for_el(self.cam_el(tilt) + delv)

        # Lock zone: smoothed on-screen error, with hysteresis. With tilt disabled
        # only the horizontal error can be corrected, so only it counts.
        raw = (ex_deg, ey_deg if tilt_on else 0.0)
        if self._err is None:
            self._err = raw
        else:
            self._err = tuple(0.5 * r + 0.5 * e for r, e in zip(raw, self._err))
        dist = math.hypot(*self._err)
        radius = t["lock_radius"]
        progress = 0.0
        if self.locked and dist > radius * t["lock_release"]:
            self.locked = False
            self._in_zone_since = None
        if not self.locked:
            if dist <= radius:
                if self._in_zone_since is None:
                    self._in_zone_since = now
                progress = min(1.0, (now - self._in_zone_since) / max(0.01, t["lock_time"]))
                if progress >= 1.0:
                    self.locked = True
            else:
                self._in_zone_since = None
        if self.locked:
            progress = 1.0
        return out("LOCKED" if self.locked else "TRACKING", self.locked, progress,
                   (ex_deg, ey_deg), est_az)
