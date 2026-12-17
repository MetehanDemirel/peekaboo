"""Render docs/demo.gif and the screenshots from the real app window, fed by a simulated
camera (no hardware needed):  python tools/make_demo.py      (python tools/make_demo.py tr
renders only the Turkish screenshot)

A wide panorama stands in for the room. The "camera" crops it at the current pan/tilt,
a red ball moves around in it, and the real TrackController follows the ball.
"""

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np
from PIL import Image
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from tracker import app as A, config
from tracker.control import ServoModel
from tracker.vision import TrackResult

OUT = ROOT / "docs"
FOV_H, FOV_V = 52.0, 40.0
VW, VH = 640, 480
PX_PER_DEG = VW / FOV_H


def panorama():
    """A plain room: graded wall, a shelf with boxes, a window, a floor."""
    W, H = int(PX_PER_DEG * 150), int(PX_PER_DEG * 80)
    rng = np.random.default_rng(3)
    img = np.zeros((H, W, 3), np.uint8)
    grad = np.linspace(170, 120, H)[:, None]
    img[:] = np.dstack([grad * 0.9, grad * 0.95, grad])
    floor = int(H * 0.72)
    img[floor:] = (60, 75, 95)
    for x in range(0, W, 140):          # floor boards
        cv2.line(img, (x, floor), (x - 60, H), (50, 62, 80), 2)
    cv2.rectangle(img, (int(W * 0.12), int(H * 0.18)), (int(W * 0.26), int(H * 0.46)), (225, 205, 175), -1)
    cv2.rectangle(img, (int(W * 0.12), int(H * 0.18)), (int(W * 0.26), int(H * 0.46)), (90, 90, 90), 6)
    sy = int(H * 0.42)
    cv2.rectangle(img, (int(W * 0.5), sy), (int(W * 0.8), sy + 14), (40, 70, 110), -1)
    x = int(W * 0.51)
    while x < W * 0.78:
        w, h = int(rng.integers(30, 70)), int(rng.integers(40, 110))
        col = tuple(int(c) for c in rng.integers(60, 200, 3))
        cv2.rectangle(img, (x, sy - h), (x + w, sy), col, -1)
        x += w + 6
    cv2.rectangle(img, (int(W * 0.34), int(H * 0.55)), (int(W * 0.44), floor), (70, 90, 120), -1)
    img = cv2.GaussianBlur(img, (3, 3), 0)
    return img, W, H


def main():
    lang = sys.argv[1] if len(sys.argv) > 1 else "en"
    load = config.load

    def load_lang():
        cfg = load()
        cfg["ui"]["language"] = lang
        return cfg

    config.load = A.config.load = load_lang
    config.save = lambda cfg: None
    A.config.save = config.save
    A.available_ports = lambda: [("COM5", "USB-SERIAL CH340 (COM5)")]
    A.SerialLink.connect_port = lambda self, *a: None
    A.CameraThread.start = lambda self: None

    app = QApplication(sys.argv)
    app.setStyleSheet(A.STYLE)
    win = A.MainWindow()
    cfg = win.cfg
    cfg["mount"].update(fov_h=FOV_H, fov_v=FOV_V, tilt_enabled=True, invert_pan=False,
                        invert_tilt=False, pan_center=90, tilt_center=90)
    cfg["calib"].update(aim_x=0.5, aim_y=0.5)
    win.link.state = "ONLINE"
    win._on_link_state("ONLINE")
    win.link.send_state = lambda *a, **k: None
    win.set_mode("TARGET", quiet=True)
    win.engine.mode = "TARGET"   # normally applied by the camera thread
    cfg["serial"]["port"] = "COM5"
    win.refresh_ports()
    win.follow = True
    win.laser_armed = True
    win._push_state()

    pano, PW, PH = panorama()
    real = ServoModel()
    win.resize(1280, 760)
    win.show()
    app.processEvents()

    def frame_at(pan, tilt):
        # pan > center turns the camera left (non-inverted mount)
        cx = PW / 2 - (pan - 90) * PX_PER_DEG
        cy = PH / 2 + (tilt - 90) * PX_PER_DEG
        x0, y0 = int(cx - VW / 2), int(cy - VH / 2)
        return pano[max(0, y0):y0 + VH, max(0, x0):x0 + VW].copy(), x0, y0

    def ball_world(t):
        t -= 1000.0
        if t < 1.0:
            return PW * 0.62, PH * 0.38
        k = t - 1.0
        return PW * 0.62 - 260 * math.sin(k * 0.9), PH * 0.38 + 90 * math.sin(k * 1.7)

    fps, secs, lat = 15, 9.0, 0.08
    frames = []
    clock = [0.0]
    A.time.time = lambda: clock[0]   # rendering is slower than real time: run the app on sim time
    for i in range(int(fps * secs)):
        now = clock[0] = 1000.0 + i / fps
        seen = real.at(now - lat) if real.pos else (win.pan, win.tilt)
        img, x0, y0 = frame_at(*seen)
        bx, by = ball_world(now)
        r = 26
        cv2.circle(img, (int(bx - x0), int(by - y0)), r, (40, 40, 210), -1)
        cv2.circle(img, (int(bx - x0 - 8), int(by - y0 - 8)), 8, (120, 120, 255), -1)
        box = ((bx - x0 - r) / VW, (by - y0 - r) / VH, 2 * r / VW, 2 * r / VH)
        res = TrackResult(mode="TARGET", state="TRACKING", box=box, box_id=1, info="OPTICAL TRACK",
                          ms=6.0)
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        q = QImage(rgb.data, VW, VH, 3 * VW, QImage.Format.Format_RGB888).copy()
        win._on_frame(q, 30.0, res)
        real.command(now, round(win.pan), round(win.tilt))
        app.processEvents()
        frames.append(win.grab().toImage())
        if i == int(fps * 3.2):
            win.grab().save(str(OUT / ("screenshot.png" if lang == "en" else f"screenshot-{lang}.png")))
            if lang != "en":
                win.close()
                return

    def to_pil(qimg):
        qimg = qimg.convertToFormat(QImage.Format.Format_RGB888)
        arr = np.array(qimg.constBits(), np.uint8).reshape(qimg.height(), qimg.bytesPerLine())
        arr = arr[:, :qimg.width() * 3].reshape(qimg.height(), qimg.width(), 3)
        return Image.fromarray(arr).resize((800, int(800 * qimg.height() / qimg.width())),
                                           Image.LANCZOS)

    pil = [to_pil(f).quantize(colors=64, method=Image.Quantize.MEDIANCUT) for f in frames]
    pil[0].save(OUT / "demo.gif", save_all=True, append_images=pil[1:],
                duration=int(1000 / fps), loop=0, optimize=True)

    win.resize(620, 1100)
    app.processEvents()
    win._on_frame(q, 30.0, res)
    app.processEvents()
    win.grab().save(str(OUT / "screenshot-portrait.png"))
    win.close()
    print("wrote", *(p.name for p in OUT.iterdir()))


if __name__ == "__main__":
    main()
