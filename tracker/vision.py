"""Vision engine: finds and follows a target in camera frames.

Runs on the camera thread. The UI talks to it only through the thread-safe
command methods (set_mode, designate, sample_color, set_params, reset).

Modes
  OFF      no processing
  MOTION   detect moving objects while the mount is still, then lock an
           object tracker (CSRT) onto the biggest one and follow it
  TARGET   follow the box the operator drew on the video (CSRT)
  COLOR    follow the biggest blob of a sampled color (click to sample)
  FACE     follow the face closest to the last one (Haar cascade)
"""

import math
import threading
import time
from dataclasses import dataclass, field

import cv2
import numpy as np

MODES = ["OFF", "MOTION", "TARGET", "COLOR", "FACE"]
WORK_WIDTH = 640  # frames are downscaled to this width for processing


@dataclass
class TrackResult:
    mode: str = "OFF"
    state: str = "IDLE"            # IDLE | SEARCHING | TRACKING | LOST | NEED_INPUT
    box: tuple | None = None       # normalized (x, y, w, h) of the followed target
    candidates: list = field(default_factory=list)  # other detections, normalized boxes
    info: str = ""
    ms: float = 0.0                # processing time
    box_id: int | None = None      # ID of the followed target
    candidate_ids: list = field(default_factory=list)
    select: bool = False           # internal: engine picks the primary from candidates

    @property
    def center(self):
        if self.box is None:
            return None
        x, y, w, h = self.box
        return (x + w / 2, y + h / 2)


DEFAULT_PARAMS = {
    "tracker": "CSRT",          # CSRT (accurate) | KCF (fast) | MIL
    "motion_threshold": 40,     # MOG2 varThreshold, lower = more sensitive
    "min_area": 0.004,          # min blob area, fraction of frame
    "settle_frames": 8,         # frames to learn the background after the mount stops
    "color_h_tol": 12,
    "color_s_tol": 70,
    "color_v_tol": 80,
    "lost_frames": 20,          # tracker failures in a row before giving up
    "redetect_score": 0.6,      # template match needed to re-acquire a lost target
}


class IdAssigner:
    """Gives detections stable IDs across frames by nearest-center matching."""

    def __init__(self, max_dist=0.12, max_missing=15):
        self.max_dist, self.max_missing = max_dist, max_missing
        self.objs = {}   # id -> [cx, cy, missing]
        self.next_id = 1

    def reset(self):
        self.objs.clear()
        self.next_id = 1

    def assign(self, boxes):
        """boxes: normalized (x, y, w, h). Returns a list of ids, same order."""
        centers = [(b[0] + b[2] / 2, b[1] + b[3] / 2) for b in boxes]
        pairs = sorted(
            ((math.hypot(cx - o[0], cy - o[1]), i, oid)
             for i, (cx, cy) in enumerate(centers) for oid, o in self.objs.items()),
            key=lambda p: p[0])
        ids = [None] * len(boxes)
        used = set()
        for d, i, oid in pairs:
            if d > self.max_dist:
                break
            if ids[i] is None and oid not in used:
                ids[i] = oid
                used.add(oid)
        for i in range(len(boxes)):
            if ids[i] is None:
                ids[i] = self.next_id
                self.next_id += 1
                self.objs[ids[i]] = [0, 0, 0]
            self.objs[ids[i]][:] = [centers[i][0], centers[i][1], 0]
        for oid in list(self.objs):
            if oid not in ids:
                self.objs[oid][2] += 1
                if self.objs[oid][2] > self.max_missing:
                    del self.objs[oid]
        return ids


def _make_tracker(kind: str):
    if kind == "KCF":
        return cv2.TrackerKCF_create()
    if kind == "MIL":
        return cv2.TrackerMIL_create()
    return cv2.TrackerCSRT_create()


class VisionEngine:
    def __init__(self):
        self._lock = threading.Lock()
        self._cmds: list = []
        self.params = dict(DEFAULT_PARAMS)
        self.mode = "OFF"
        self.moving_until = 0.0   # set by the UI: mount is slewing until this time

        self._tracker = None
        self._tracker_fails = 0
        self._last_box = None     # work-coords (x, y, w, h)
        self._template = None     # gray patch of the target when tracking started
        self._recent = None       # gray patch from a few frames ago
        self._ok_frames = 0
        self._bg = None
        self._settle = 0
        self._color = None        # (h, s, v) center
        self._face = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        self._smooth = None
        self._prev_img = None     # last processed frame = what the operator saw/clicked
        self._ids = IdAssigner()
        self._primary_id = None
        self._next_req = False
        self._exclude = None      # (box, until) area to skip on the next MOTION acquisition

    # ---------- thread-safe commands (UI thread) ----------
    def _push(self, *cmd):
        with self._lock:
            self._cmds.append(cmd)

    def set_mode(self, mode: str):
        self._push("mode", mode)

    def designate(self, box_norm):
        """Start following this normalized (x, y, w, h) box with the object tracker."""
        self._push("designate", box_norm)

    def sample_color(self, x_norm: float, y_norm: float):
        self._push("color", (x_norm, y_norm))

    def set_params(self, **kw):
        self._push("params", kw)

    def reset(self):
        self._push("reset", None)

    def next_target(self):
        """Switch to another detected target (COLOR/FACE: next ID, MOTION: re-acquire elsewhere)."""
        self._push("next", None)

    @property
    def has_color(self):
        return self._color is not None

    # ---------- processing (camera thread) ----------
    def process(self, frame: np.ndarray) -> TrackResult:
        t0 = time.perf_counter()
        h0, w0 = frame.shape[:2]
        scale = WORK_WIDTH / w0 if w0 > WORK_WIDTH else 1.0
        img = cv2.resize(frame, (int(w0 * scale), int(h0 * scale))) if scale != 1.0 else frame
        self._prev_shape = img.shape[:2]
        self._apply_cmds(img)

        moving = time.time() < self.moving_until
        mode = self.mode
        if mode == "MOTION":
            res = self._motion(img, moving)
        elif mode == "TARGET":
            res = self._target(img)
        elif mode == "COLOR":
            res = self._colormode(img)
        elif mode == "FACE":
            res = self._facemode(img)
        else:
            res = TrackResult()
        res.mode = mode

        H, W = img.shape[:2]
        if res.select:
            self._select_primary(res)
        res.box = self._norm(res.box, W, H)
        res.candidates = [self._norm(b, W, H) for b in res.candidates]
        if not res.select:
            boxes = ([res.box] if res.box is not None and res.state == "TRACKING" else []) + res.candidates
            ids = self._ids.assign(boxes) if boxes else []
            if res.box is not None and res.state == "TRACKING":
                res.box_id, res.candidate_ids = ids[0], ids[1:]
                self._primary_id = res.box_id
            else:
                res.box_id, res.candidate_ids = self._primary_id, ids
        res.ms = (time.perf_counter() - t0) * 1000
        self._prev_img = img
        return res

    def _select_primary(self, res):
        """COLOR/FACE: candidates hold all detections (work coords, biggest first)."""
        dets = res.candidates
        H, W = self._prev_shape
        ids = self._ids.assign([self._norm(b, W, H) for b in dets])
        idx = 0
        if self._next_req and len(dets) > 1:
            order = sorted(ids)
            cur = self._primary_id if self._primary_id in order else order[0]
            want = order[(order.index(cur) + 1) % len(order)]
            idx = ids.index(want)
        elif self._primary_id in ids:
            idx = ids.index(self._primary_id)
        self._next_req = False
        if ids[idx] != self._primary_id:
            self._smooth = None
        self._primary_id = ids[idx]
        res.box = self._smooth_box(dets[idx])
        res.box_id = ids[idx]
        res.candidates = [d for i, d in enumerate(dets) if i != idx]
        res.candidate_ids = [d for i, d in enumerate(ids) if i != idx]

    @staticmethod
    def _norm(b, W, H):
        if b is None:
            return None
        x, y, w, h = b
        return (x / W, y / H, w / W, h / H)

    def _apply_cmds(self, img):
        with self._lock:
            cmds, self._cmds = self._cmds, []
        H, W = img.shape[:2]
        for name, arg in cmds:
            if name == "mode":
                if arg != self.mode:
                    self.mode = arg
                    self._drop_tracker()
                    self._bg = None
                    self._smooth = None
                    self._ids.reset()
                    self._primary_id = None
            elif name == "designate":
                x, y, w, h = arg
                box = (int(x * W), int(y * H), max(8, int(w * W)), max(8, int(h * H)))
                self.mode = "TARGET"
                self._start_tracker(img, box)
            elif name == "color":
                px, py = int(arg[0] * W), int(arg[1] * H)
                src = self._prev_img if self._prev_img is not None and                     self._prev_img.shape == img.shape else img
                hsv = cv2.cvtColor(src, cv2.COLOR_BGR2HSV)
                patch = hsv[max(0, py - 4):py + 5, max(0, px - 4):px + 5].reshape(-1, 3)
                self._color = tuple(int(v) for v in np.median(patch, axis=0))
                self._smooth = None
            elif name == "params":
                self.params.update(arg)
                if "motion_threshold" in arg:
                    self._bg = None
            elif name == "reset":
                self._drop_tracker()
                self._bg = None
                self._smooth = None
                self._primary_id = None
            elif name == "next":
                if self.mode == "MOTION" and self._last_box is not None:
                    self._exclude = (self._last_box, time.time() + 4.0)
                    self._drop_tracker()
                    self._bg = None
                else:
                    self._next_req = True

    def _drop_tracker(self):
        self._tracker = None
        self._tracker_fails = 0
        self._last_box = None

    def _start_tracker(self, img, box):
        self._tracker = _make_tracker(self.params["tracker"])
        self._tracker.init(img, tuple(int(v) for v in box))
        self._tracker_fails = 0
        self._last_box = tuple(int(v) for v in box)
        self._template = self._patch(img, self._last_box)
        self._recent = None
        self._ok_frames = 0

    @staticmethod
    def _patch(img, box):
        x, y, w, h = box
        H, W = img.shape[:2]
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(W, x + w), min(H, y + h)
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        return cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)

    def _redetect(self, img):
        """Find the target again by template matching near where it was, then the whole frame.

        Matches both the patch from when tracking started (does not drift) and a recent
        patch (follows slow changes in look). Returns a box or None.
        """
        if self._last_box is None:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        H, W = gray.shape
        lx, ly, lw, lh = self._last_box
        far = self._tracker_fails > 4
        best = (0.0, None)
        for tpl in (self._template, self._recent):
            if tpl is None:
                continue
            th, tw = tpl.shape
            if far:
                x0, y0, x1, y1 = 0, 0, W, H
            else:
                cx, cy = lx + lw // 2, ly + lh // 2
                x0, y0 = max(0, cx - 2 * tw), max(0, cy - 2 * th)
                x1, y1 = min(W, cx + 2 * tw), min(H, cy + 2 * th)
            if x1 - x0 <= tw or y1 - y0 <= th:
                continue
            res = cv2.matchTemplate(gray[y0:y1, x0:x1], tpl, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if score > best[0]:
                best = (score, (x0 + loc[0], y0 + loc[1], tw, th))
        if best[0] < self.params["redetect_score"]:
            return None
        return best[1]

    def _update_tracker(self, img):
        """Returns box or None. Tries re-detection when the tracker fails, gives up after
        `lost_frames` failures in a row."""
        ok, box = self._tracker.update(img)
        H, W = img.shape[:2]
        if ok:
            x, y, w, h = box
            # sanity: inside frame, not exploded, did not teleport
            if w < 4 or h < 4 or w > W * 0.95 or h > H * 0.95 or x + w < 0 or y + h < 0 or x > W or y > H:
                ok = False
            elif self._last_box is not None:
                lx, ly, lw, lh = self._last_box
                jump = math.hypot(x + w / 2 - lx - lw / 2, y + h / 2 - ly - lh / 2)
                if jump > max(lw, lh) * 2.5 + 20:
                    ok = False
        if ok:
            self._tracker_fails = 0
            self._last_box = tuple(int(v) for v in box)
            self._ok_frames += 1
            if self._ok_frames % 15 == 0:
                self._recent = self._patch(img, self._last_box)
            return self._last_box
        self._tracker_fails += 1
        found = self._redetect(img)
        if found is not None:
            tpl, recent = self._template, self._recent
            self._start_tracker(img, found)
            self._template, self._recent = tpl, recent   # keep the original look
            return self._last_box
        if self._tracker_fails >= self.params["lost_frames"]:
            self._drop_tracker()
        return None

    # ---- MOTION ----
    def _motion(self, img, moving):
        if self._tracker is not None:
            box = self._update_tracker(img)
            if box is not None:
                return TrackResult(state="TRACKING", box=box, info="LOCKED ON MOVER")
            if self._tracker is not None:
                return TrackResult(state="LOST", box=self._last_box, info="REACQUIRING")
            self._bg = None  # tracker gave up -> search again

        if moving:
            self._bg = None
            return TrackResult(state="SEARCHING", info="MOUNT SLEWING")
        if self._bg is None:
            self._bg = cv2.createBackgroundSubtractorMOG2(
                history=120, varThreshold=self.params["motion_threshold"], detectShadows=False)
            self._settle = 0
        blur = cv2.GaussianBlur(img, (5, 5), 0)
        mask = self._bg.apply(blur)
        self._settle += 1
        if self._settle < self.params["settle_frames"]:
            return TrackResult(state="SEARCHING", info="LEARNING BACKGROUND")

        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        mask = cv2.dilate(mask, np.ones((9, 9), np.uint8), iterations=2)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        H, W = img.shape[:2]
        min_a = self.params["min_area"] * W * H
        blobs = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= min_a]
        if not blobs:
            return TrackResult(state="SEARCHING", info="SCANNING FOR MOTION")
        # Ignore "whole frame changed" (lighting flicker / bump)
        blobs = [b for b in blobs if b[2] * b[3] < 0.6 * W * H]
        if not blobs:
            self._bg = None
            return TrackResult(state="SEARCHING", info="GLOBAL CHANGE - RELEARN")
        if self._exclude is not None:
            ebox, until = self._exclude
            if time.time() > until:
                self._exclude = None
            else:
                ex, ey, ew, eh = ebox
                rest = [b for b in blobs if not (ex <= b[0] + b[2] / 2 <= ex + ew and
                                                 ey <= b[1] + b[3] / 2 <= ey + eh)]
                if not rest:
                    return TrackResult(state="SEARCHING", candidates=blobs[:6], info="LOOKING FOR ANOTHER MOVER")
                blobs = rest
        blobs.sort(key=lambda b: b[2] * b[3], reverse=True)
        best = blobs[0]
        self._exclude = None
        self._start_tracker(img, best)
        return TrackResult(state="TRACKING", box=best, candidates=blobs[1:6], info="MOVER ACQUIRED")

    # ---- TARGET ----
    def _target(self, img):
        if self._tracker is None:
            if self._last_box is None:
                return TrackResult(state="NEED_INPUT", info="DRAG A BOX AROUND THE TARGET")
            return TrackResult(state="LOST", info="TARGET LOST - REDESIGNATE")
        box = self._update_tracker(img)
        if box is not None:
            return TrackResult(state="TRACKING", box=box, info="OPTICAL TRACK")
        if self._tracker is None:
            self._last_box = (0, 0, 0, 0)  # remember that we had one
            return TrackResult(state="LOST", info="TARGET LOST - REDESIGNATE")
        return TrackResult(state="LOST", box=self._last_box, info="COASTING")

    # ---- COLOR ----
    def _colormode(self, img):
        if self._color is None:
            return TrackResult(state="NEED_INPUT", info="CLICK THE OBJECT TO SAMPLE ITS COLOR")
        hsv = cv2.cvtColor(cv2.GaussianBlur(img, (5, 5), 0), cv2.COLOR_BGR2HSV)
        h, s, v = self._color
        ht, st, vt = self.params["color_h_tol"], self.params["color_s_tol"], self.params["color_v_tol"]
        lo_s, hi_s = max(0, s - st), min(255, s + st)
        lo_v, hi_v = max(0, v - vt), min(255, v + vt)
        lo_h, hi_h = h - ht, h + ht
        if lo_h < 0:      # hue wraps around below 0 (reds)
            mask = cv2.inRange(hsv, (lo_h + 180, lo_s, lo_v), (179, hi_s, hi_v)) | \
                   cv2.inRange(hsv, (0, lo_s, lo_v), (hi_h, hi_s, hi_v))
        elif hi_h > 179:  # wraps above 179
            mask = cv2.inRange(hsv, (lo_h, lo_s, lo_v), (179, hi_s, hi_v)) | \
                   cv2.inRange(hsv, (0, lo_s, lo_v), (hi_h - 180, hi_s, hi_v))
        else:
            mask = cv2.inRange(hsv, (lo_h, lo_s, lo_v), (hi_h, hi_s, hi_v))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        H, W = img.shape[:2]
        min_a = self.params["min_area"] * W * H * 0.5
        blobs = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= min_a]
        if not blobs:
            self._smooth = None
            return TrackResult(state="SEARCHING", info="COLOR NOT IN VIEW")
        blobs.sort(key=lambda b: b[2] * b[3], reverse=True)
        return TrackResult(state="TRACKING", candidates=blobs[:5], info="COLOR TRACK", select=True)

    # ---- FACE ----
    def _facemode(self, img):
        gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
        faces = self._face.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=(30, 30))
        faces = [tuple(int(v) for v in f) for f in faces]
        if not faces:
            self._smooth = None
            return TrackResult(state="SEARCHING", info="NO FACE IN VIEW")
        faces.sort(key=lambda f: f[2] * f[3], reverse=True)
        return TrackResult(state="TRACKING", candidates=faces[:6], info="FACE TRACK", select=True)

    def _smooth_box(self, b, a=0.5):
        if self._smooth is None:
            self._smooth = tuple(float(v) for v in b)
        else:
            self._smooth = tuple(a * n + (1 - a) * o for n, o in zip(b, self._smooth))
        return self._smooth
