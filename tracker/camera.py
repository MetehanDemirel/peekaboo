"""Webcam capture + vision processing on a background thread."""

import time

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QMediaDevices

from .vision import VisionEngine


def available_cameras() -> list[tuple[int, str]]:
    """[(opencv_index, name)]. Qt lists devices in DirectShow order on Windows."""
    return [(i, d.description()) for i, d in enumerate(QMediaDevices.videoInputs())]


class CameraThread(QThread):
    frame_ready = Signal(QImage, float, object)  # image, fps, TrackResult
    error = Signal(str)
    opened = Signal(int, int)

    def __init__(self, index: int, width: int, height: int, mirror: bool,
                 engine: VisionEngine, parent=None):
        super().__init__(parent)
        self.index, self.width, self.height = index, width, height
        self.mirror = mirror
        self.engine = engine
        self._running = True
        self.latest_frame: np.ndarray | None = None  # BGR, read by calibration

    def stop(self):
        self._running = False
        self.wait(3000)

    def run(self):
        cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            self.error.emit(f"CAMERA {self.index} UNAVAILABLE")
            return
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, 30)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # always use the newest frame (less lag)
        self.opened.emit(int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
                         int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))

        fps, last, fails = 0.0, time.perf_counter(), 0
        while self._running:
            ok, frame = cap.read()
            if not ok:
                fails += 1
                if fails > 50:
                    self.error.emit("CAMERA SIGNAL LOST")
                    break
                self.msleep(20)
                continue
            fails = 0
            if self.mirror:
                frame = cv2.flip(frame, 1)
            self.latest_frame = frame
            try:
                result = self.engine.process(frame)
            except cv2.error as e:
                self.engine.reset()
                result = None
                self.error.emit(f"VISION ERROR: {e.msg if hasattr(e, 'msg') else e}")
            now = time.perf_counter()
            dt = now - last
            last = now
            if dt > 0:
                fps = fps * 0.9 + (1.0 / dt) * 0.1 if fps else 1.0 / dt
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            h, w = rgb.shape[:2]
            img = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
            self.frame_ready.emit(img, fps, result)
        cap.release()
