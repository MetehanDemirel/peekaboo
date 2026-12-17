"""Main window: video plus a control panel. The panel sits on the right in a wide window
and below the video in a tall (portrait) one."""

import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout, QKeySequenceEdit, QLabel,
    QMainWindow, QPlainTextEdit, QPushButton, QScrollArea, QSlider, QSpinBox, QSplitter,
    QTabWidget, QVBoxLayout, QWidget,
)

from . import config
from .calibration import AutoCalibration, LaserCalibration
from .camera import CameraThread, available_cameras
from .control import LOST_ACTIONS, TrackController
from .hud import HudView
from .i18n import LANGUAGES, language, set_language, tr, translate_tree
from .serial_link import SerialLink, available_ports
from .theme import ACCENT, LOCK, MUTED, STYLE, WARN
from .vision import MODES, VisionEngine

ROOT = Path(__file__).resolve().parent.parent
SNAP_DIR = ROOT / "snapshots"
RESOLUTIONS = [(640, 480), (800, 600), (1280, 720), (1920, 1080)]
SERVO_SPEED = 150.0  # deg/s used to estimate how long a move takes (firmware max is 200)
PORTRAIT_RATIO = 1.1  # window height / width above which the panel moves below the video


def _scroll(w: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidget(w)
    sa.setWidgetResizable(True)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return sa


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.cfg = config.load()
        set_language(self.cfg["ui"].get("language", "en"))
        m = self.cfg["mount"]
        self.pan, self.tilt = m["pan_center"], m["tilt_center"]
        self.manual_led = False
        self.led = False
        self.follow = False
        self.laser_armed = bool(self.cfg["track"].get("laser_armed_on_start", True))
        self.laser_test = False
        self.advanced_widgets: list[QWidget] = []
        self.laser_out = False
        self.cam: CameraThread | None = None
        self.calib = None
        self.shortcuts: list[QShortcut] = []

        self.engine = VisionEngine()
        self._push_engine_params()
        self.controller = TrackController(self.cfg)

        self.setWindowTitle("Peekaboo")
        self.resize(1400, 860)

        self.save_timer = QTimer(self, singleShot=True, interval=600)
        self.save_timer.timeout.connect(lambda: config.save(self.cfg))

        self.link = SerialLink(self)
        self.link.log.connect(self.log)
        self.link.state_changed.connect(self._on_link_state)

        self.view = HudView(self.cfg)
        self.view.aim_requested.connect(self.aim_offset)
        self.view.target_changed.connect(self._on_target_drawn)
        self.view.color_clicked.connect(self._on_color_click)
        self.view.aimpoint_clicked.connect(self._on_aimpoint_click)

        self._build_ui()
        translate_tree(self)
        self._set_advanced(self.cfg["ui"]["advanced"])
        self._bind_shortcuts()
        self.set_mode(self.cfg["track"]["mode"], quiet=True)
        self._push_state()
        self._set_state_pill("STANDBY")

        self.log("Started")
        self.refresh_cameras()
        self.refresh_ports()
        self.start_camera()
        ports = available_ports()
        if ports and not any(d == self.cfg["serial"]["port"] for d, _ in ports):
            # Windows renumbers USB-serial ports; fall back to the board if it moved.
            board = [d for d, desc in ports if "CH340" in desc or "Arduino" in desc]
            if board:
                self.log(f"Port {self.cfg['serial']['port']} not found, using {board[0]}")
                self._set("serial", "port", board[0])
                self.refresh_ports()
        if self.cfg["serial"]["auto_connect"] and any(
                d == self.cfg["serial"]["port"] for d, _ in ports):
            self.toggle_connect()
        self.view.setFocus()

    # ================= UI =================
    def _build_ui(self):
        header = QFrame(objectName="HeaderBar")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(0, 0, 8, 0)
        hl.addWidget(QLabel("Peekaboo", objectName="Title"))
        self.hdr_state = QLabel("")
        hl.addWidget(self.hdr_state)
        hl.addStretch()
        self.hdr_link = QLabel("")
        hl.addWidget(self.hdr_link)
        self.lang_box = QComboBox()
        self.lang_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        for code, name in LANGUAGES.items():
            self.lang_box.addItem(name, code)
        self.lang_box.setCurrentIndex(self.lang_box.findData(language()))
        self.lang_box.currentIndexChanged.connect(self._on_language)
        hl.addWidget(self.lang_box)
        self.adv_check = QCheckBox("Advanced")
        self.adv_check.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.adv_check.setChecked(self.cfg["ui"]["advanced"])
        self.adv_check.toggled.connect(self._set_advanced)
        hl.addWidget(self.adv_check)
        header.setFixedHeight(40)
        self.header = header

        self.mount_spins = {}
        self.tabs = QTabWidget()
        self.tabs.addTab(_scroll(self._tab_ops()), "Control")
        self.tabs.addTab(_scroll(self._tab_track()), "Tracking")
        self.tabs.addTab(_scroll(self._tab_calib()), "Calibrate")
        self.tabs.addTab(_scroll(self._tab_camera()), "Camera")
        self.tabs.addTab(_scroll(self._tab_keys()), "Keys")

        self.log_box = QPlainTextEdit(objectName="Log", readOnly=True)
        self.log_box.setMaximumBlockCount(500)
        self.log_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.side = QSplitter(Qt.Orientation.Vertical)
        self.side.addWidget(self.tabs)
        self.side.addWidget(self.log_box)
        self.side.setStretchFactor(0, 1)
        self.side.setSizes([700, 140])

        self.main_split = QSplitter(Qt.Orientation.Horizontal)
        self.main_split.addWidget(self.view)
        self.main_split.addWidget(self.side)
        self.main_split.setStretchFactor(0, 1)
        self.main_split.setChildrenCollapsible(False)
        self._portrait = None
        self._apply_orientation()

        central = QWidget()
        v = QVBoxLayout(central)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(header)
        v.addWidget(self.main_split)
        self.setCentralWidget(central)

    def _apply_orientation(self):
        """Wide window: panel right of the video. Tall window: panel below it."""
        portrait = self.height() > self.width() * PORTRAIT_RATIO
        if portrait == self._portrait:
            return
        self._portrait = portrait
        if portrait:
            self.main_split.setOrientation(Qt.Orientation.Vertical)
            self.side.setMinimumWidth(0)
            h = max(400, self.height())
            self.main_split.setSizes([int(h * 0.45), int(h * 0.55)])
        else:
            self.main_split.setOrientation(Qt.Orientation.Horizontal)
            self.side.setMinimumWidth(360)
            self.main_split.setSizes([max(600, self.width() - 430), 430])

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "main_split"):
            self._apply_orientation()

    def _btn(self, text, slot, name=None, repeat=False, checkable=False):
        b = QPushButton(text)
        if name:
            b.setObjectName(name)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        b.setAutoRepeat(repeat)
        if repeat:
            b.setAutoRepeatDelay(250)
            b.setAutoRepeatInterval(50)
        b.setCheckable(checkable)
        b.clicked.connect(slot)
        return b

    def _tab_ops(self):
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox("Connection")
        f = QGridLayout(g)
        self.port_box = QComboBox()
        self.port_box.currentIndexChanged.connect(self._on_port_pick)
        self.baud_box = QComboBox()
        for b in (9600, 57600, 115200):
            self.baud_box.addItem(str(b), b)
        self.baud_box.setCurrentText(str(self.cfg["serial"]["baud"]))
        self.baud_box.currentIndexChanged.connect(
            lambda: self._set("serial", "baud", self.baud_box.currentData()))
        self.connect_btn = self._btn("Connect", self.toggle_connect, "Connect")
        auto = QCheckBox("Auto-connect on start")
        auto.setChecked(self.cfg["serial"]["auto_connect"])
        auto.toggled.connect(lambda on: self._set("serial", "auto_connect", on))
        f.addWidget(QLabel("Port"), 0, 0)
        f.addWidget(self.port_box, 0, 1)
        f.addWidget(self._btn("⟳", self.refresh_ports), 0, 2)
        f.addWidget(QLabel("Baud"), 1, 0)
        f.addWidget(self.baud_box, 1, 1, 1, 2)
        f.addWidget(self.connect_btn, 2, 0, 1, 3)
        f.addWidget(auto, 3, 0, 1, 3)
        v.addWidget(g)

        g = QGroupBox("Manual")
        gl = QVBoxLayout(g)
        pad = QGridLayout()
        self.up_btn = self._btn("▲", lambda: self.nudge(0, 1), "Pad", True)
        self.down_btn = self._btn("▼", lambda: self.nudge(0, -1), "Pad", True)
        pad.addWidget(self.up_btn, 0, 1)
        pad.addWidget(self._btn("◀", lambda: self.nudge(-1, 0), "Pad", True), 1, 0)
        pad.addWidget(self._btn("◉", self.center, "Pad"), 1, 1)
        pad.addWidget(self._btn("▶", lambda: self.nudge(1, 0), "Pad", True), 1, 2)
        pad.addWidget(self.down_btn, 2, 1)
        padw = QHBoxLayout()
        padw.addStretch()
        padw.addLayout(pad)
        padw.addStretch()
        gl.addLayout(padw)

        m = self.cfg["mount"]
        form = QGridLayout()
        self.pan_slider = QSlider(Qt.Orientation.Horizontal)
        self.pan_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.pan_slider.valueChanged.connect(lambda val: self.set_angles(pan=val, manual=True))
        self.pan_val = QLabel(objectName="Value")
        self.tilt_slider = QSlider(Qt.Orientation.Horizontal)
        self.tilt_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.tilt_slider.valueChanged.connect(lambda val: self.set_angles(tilt=val, manual=True))
        self.tilt_val = QLabel(objectName="Value")
        self.step_spin = QSpinBox(minimum=1, maximum=20, value=m["step"], suffix="°")
        self.step_spin.valueChanged.connect(self._on_step)
        form.addWidget(QLabel("Pan"), 0, 0)
        form.addWidget(self.pan_slider, 0, 1)
        form.addWidget(self.pan_val, 0, 2)
        form.addWidget(QLabel("Tilt"), 1, 0)
        form.addWidget(self.tilt_slider, 1, 1)
        form.addWidget(self.tilt_val, 1, 2)
        form.addWidget(QLabel("Step"), 2, 0)
        form.addWidget(self.step_spin, 2, 1, 1, 2)
        gl.addLayout(form)
        self._apply_slider_ranges()
        v.addWidget(g)

        g = QGroupBox("Target")
        tl = QGridLayout(g)
        self.follow_btn_ops = self._btn("Follow", self.toggle_follow, "Big", checkable=True)
        tl.addWidget(self.follow_btn_ops, 0, 0, 1, 2)
        self.led_btn = self._btn("Lock LED", self.toggle_led, checkable=True)
        tl.addWidget(self.led_btn, 1, 0)
        tl.addWidget(self._btn("Safe (Esc)", self.safe), 1, 1)
        tl.addWidget(self._btn("Aim at target", self.aim_target), 2, 0)
        tl.addWidget(self._btn("Clear target", self.clear_target), 2, 1)
        tl.addWidget(self._btn("Snapshot", self.snapshot), 3, 0)
        tl.addWidget(self._btn("Overlay on/off", self.toggle_hud), 3, 1)
        tl.addWidget(QLabel("Video: click to aim, drag to pick a target, right-click to clear.",
                            objectName="Dim", wordWrap=True), 4, 0, 1, 2)
        v.addWidget(g)
        v.addStretch()
        return w

    # ---------- TRACK tab ----------
    def _track_spin(self, key, lo, hi, step, decimals=2, suffix=""):
        s = QDoubleSpinBox(decimals=decimals)
        s.setRange(lo, hi)
        s.setSingleStep(step)
        s.setValue(self.cfg["track"][key])
        s.setSuffix(suffix)
        s.valueChanged.connect(lambda val: self._set_track(key, val))
        return s

    def _tab_track(self):
        w = QWidget()
        v = QVBoxLayout(w)
        t = self.cfg["track"]

        g = QGroupBox("Mode")
        gl = QGridLayout(g)
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons = {}
        for i, mode in enumerate(MODES):
            b = QPushButton(mode.title())
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            b.clicked.connect(lambda _=False, md=mode: self.set_mode(md))
            self.mode_group.addButton(b)
            self.mode_buttons[mode] = b
            gl.addWidget(b, i // 3, i % 3)
        self.mode_help = QLabel("", objectName="Dim", wordWrap=True)
        gl.addWidget(self.mode_help, 2, 0, 1, 3)
        self.follow_btn = self._btn("Follow", self.toggle_follow, "Big", checkable=True)
        gl.addWidget(self.follow_btn, 3, 0, 1, 3)
        trk = QComboBox()
        trk.addItems(["CSRT", "KCF", "MIL"])
        trk.setCurrentText(t["tracker"])
        trk.currentTextChanged.connect(lambda val: (self._set_track("tracker", val)))
        trk_lbl = QLabel("Object tracker")
        gl.addWidget(trk_lbl, 4, 0)
        gl.addWidget(trk, 4, 1, 1, 2)
        self.advanced_widgets += [trk_lbl, trk]
        tip = QLabel("T next target · G patrol · Esc safe", objectName="Dim")
        gl.addWidget(tip, 5, 0, 1, 3)
        v.addWidget(g)

        g = QGroupBox("When the target is lost")
        f = QGridLayout(g)
        la = QComboBox()
        for a in LOST_ACTIONS:
            la.addItem(tr(a), a)
        la.setCurrentIndex(max(0, la.findData(t["lost_action"])))
        la.currentIndexChanged.connect(lambda _: self._set_track("lost_action", la.currentData()))
        f.addWidget(QLabel("Go to"), 0, 0)
        f.addWidget(la, 0, 1, 1, 2)
        self.patrol_check = QCheckBox("Patrol when no target")
        self.patrol_check.setChecked(t["patrol_enabled"])
        self.patrol_check.toggled.connect(self._on_patrol_toggle)
        f.addWidget(self.patrol_check, 1, 0, 1, 3)
        f.addWidget(self._btn("Add patrol point here", self._add_patrol_point), 2, 0, 1, 2)
        f.addWidget(self._btn("Clear", self._clear_patrol_points), 2, 2)
        self.patrol_label = QLabel("", objectName="Dim", wordWrap=True)
        f.addWidget(self.patrol_label, 3, 0, 1, 3)
        self._update_patrol_label()
        v.addWidget(g)

        g = QGroupBox("Response")
        self.advanced_widgets.append(g)
        f = QFormLayout(g)
        f.addRow("Gain", self._track_spin("gain", 0.05, 1.0, 0.05))
        f.addRow("Deadband", self._track_spin("deadband", 0.0, 5.0, 0.1, 1, "°"))
        f.addRow("Max step", self._track_spin("max_step", 0.5, 20.0, 0.5, 1, "°"))
        f.addRow("Lead", self._track_spin("lead", 0.0, 0.5, 0.02, 2, " s"))
        f.addRow("Camera latency", self._track_spin("latency", 0.0, 0.4, 0.01, 2, " s"))
        v.addWidget(g)

        g = QGroupBox("Lock")
        self.advanced_widgets.append(g)
        f = QFormLayout(g)
        f.addRow("Radius", self._track_spin("lock_radius", 0.5, 15.0, 0.5, 1, "°"))
        f.addRow("Release at radius ×", self._track_spin("lock_release", 1.0, 4.0, 0.1, 1))
        f.addRow("Hold time", self._track_spin("lock_time", 0.0, 5.0, 0.1, 1, " s"))
        f.addRow("Dropout grace", self._track_spin("lock_grace", 0.0, 2.0, 0.05, 2, " s"))
        v.addWidget(g)

        g = QGroupBox("Timing")
        self.advanced_widgets.append(g)
        f = QFormLayout(g)
        f.addRow("Lost after", self._track_spin("lost_timeout", 0.2, 10.0, 0.1, 1, " s"))
        f.addRow("Patrol after", self._track_spin("patrol_after", 0.0, 60.0, 0.5, 1, " s"))
        f.addRow("Patrol dwell", self._track_spin("patrol_dwell", 0.5, 10.0, 0.1, 1, " s"))
        f.addRow("Sweep step", self._track_spin("scan_step", 5, 60, 5, 0, "°"))
        v.addWidget(g)

        g = QGroupBox("Detection")
        self.advanced_widgets.append(g)
        f = QFormLayout(g)
        f.addRow("Motion threshold", self._track_spin("motion_threshold", 8, 200, 4, 0))
        f.addRow("Min area", self._track_spin("min_area", 0.0005, 0.2, 0.001, 4))
        v.addWidget(g)

        g = QGroupBox("Laser")
        gl = QGridLayout(g)
        self.arm_btn = self._btn("Arm laser", self.toggle_laser_arm, "Danger", checkable=True)
        gl.addWidget(self.arm_btn, 0, 0, 1, 2)
        fol = QCheckBox("Fire automatically on lock")
        fol.setChecked(t["laser_on_lock"])
        fol.toggled.connect(lambda on: self._set_track("laser_on_lock", on))
        gl.addWidget(fol, 1, 0, 1, 2)
        self.test_btn = self._btn("Test fire", self.toggle_laser_test, "Danger", checkable=True)
        gl.addWidget(self.test_btn, 2, 0, 1, 2)
        gl.addWidget(QLabel("The laser is on only while locked. Face mode blocks it. "
                            "Esc makes it safe. The board cuts it if the app goes silent.",
                            objectName="Dim", wordWrap=True), 3, 0, 1, 2)
        v.addWidget(g)
        v.addStretch()
        return w

    # ---------- CALIB tab ----------
    def _tab_calib(self):
        w = QWidget()
        v = QVBoxLayout(w)

        g = QGroupBox("Servos")
        gl = QVBoxLayout(g)
        self.tilt_check = QCheckBox("Tilt servo (top) installed")
        self.tilt_check.setChecked(self.cfg["mount"]["tilt_enabled"])
        self.tilt_check.toggled.connect(self._on_tilt_toggle)
        gl.addWidget(self.tilt_check)
        gl.addWidget(QLabel("Off = pan only: the top servo is switched off and tracking only "
                            "turns left and right.", objectName="Dim", wordWrap=True))
        v.addWidget(g)

        g = QGroupBox("Auto calibration")
        gl = QVBoxLayout(g)
        gl.addWidget(QLabel("Aim at a detailed, still scene (shelf, poster, room corner). "
                            "The mount moves pan and tilt 10° and measures the image shift. "
                            "This sets the field of view and flips directions if needed.",
                            objectName="Dim", wordWrap=True))
        row = QHBoxLayout()
        self.auto_cal_btn = self._btn("Run", self.run_auto_calibration, "Big")
        row.addWidget(self.auto_cal_btn)
        row.addWidget(self._btn("Cancel", self.cancel_calibration))
        gl.addLayout(row)
        self.cal_result = QLabel("", objectName="Value", wordWrap=True)
        gl.addWidget(self.cal_result)
        v.addWidget(g)

        g = QGroupBox("Limits from current position")
        gl = QGridLayout(g)
        gl.addWidget(QLabel("Jog the mount with the arrows to each end/center, then press:",
                            objectName="Dim", wordWrap=True), 0, 0, 1, 3)
        for r, (axis, label) in enumerate((("pan", "Pan"), ("tilt", "Tilt")), start=1):
            gl.addWidget(self._btn(f"{label} min", lambda _=False, a=axis: self._limit_from_current(a, "min")), r, 0)
            gl.addWidget(self._btn(f"{label} center", lambda _=False, a=axis: self._limit_from_current(a, "center")), r, 1)
            gl.addWidget(self._btn(f"{label} max", lambda _=False, a=axis: self._limit_from_current(a, "max")), r, 2)
        gl.addWidget(self._btn("Reset to defaults", self._reset_limits), 3, 0, 1, 3)
        v.addWidget(g)

        g = QGroupBox("Laser aim point")
        gl = QGridLayout(g)
        gl.addWidget(QLabel("The laser sits beside the lens, so its dot is not at the image "
                            "center. Tracking centers the target on the dot instead. Calibrate "
                            "at the distance your targets will usually be.",
                            objectName="Dim", wordWrap=True), 0, 0, 1, 2)
        gl.addWidget(self._btn("Find dot", self.run_laser_calibration), 1, 0)
        self.aimpoint_btn = self._btn("Click to set", self._arm_aimpoint_click, checkable=True)
        gl.addWidget(self.aimpoint_btn, 1, 1)
        gl.addWidget(self._btn("Reset to center", self._reset_aimpoint), 2, 0, 1, 2)
        self.aim_label = QLabel("", objectName="Value")
        gl.addWidget(self.aim_label, 3, 0, 1, 2)
        self._update_aim_label()
        v.addWidget(g)
        for grp in self._mount_groups():
            self.advanced_widgets.append(grp)
            v.addWidget(grp)
        v.addStretch()
        return w

    def _tab_camera(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Source")
        f = QGridLayout(g)
        self.cam_box = QComboBox()
        self.res_box = QComboBox()
        for rw, rh in RESOLUTIONS:
            self.res_box.addItem(f"{rw} x {rh}", (rw, rh))
        c = self.cfg["camera"]
        idx = self.res_box.findData((c["width"], c["height"]))
        self.res_box.setCurrentIndex(idx if idx >= 0 else 2)
        mirror = QCheckBox("Mirror image")
        mirror.setChecked(c["mirror"])
        mirror.toggled.connect(lambda on: (self._set("camera", "mirror", on), self.start_camera()))
        f.addWidget(QLabel("Device"), 0, 0)
        f.addWidget(self.cam_box, 0, 1)
        f.addWidget(self._btn("⟳", self.refresh_cameras), 0, 2)
        f.addWidget(QLabel("Resolution"), 1, 0)
        f.addWidget(self.res_box, 1, 1, 1, 2)
        f.addWidget(mirror, 2, 0, 1, 3)
        f.addWidget(self._btn("Apply", self._apply_camera), 3, 0, 1, 3)
        f.addWidget(self._btn("Stop", self.stop_camera), 4, 0, 1, 3)
        v.addWidget(g)
        v.addWidget(QLabel("Device names come from Windows. If the picture is from the wrong "
                           "camera, pick the other entry and press Apply. 640x480 gives the "
                           "highest frame rate for tracking. Leave Mirror off on the mount.",
                           objectName="Dim", wordWrap=True))
        g = QGroupBox("Overlay")
        gl = QVBoxLayout(g)
        for key, text in (("enabled", "Show overlay"), ("show_candidates", "Show other detections"),
                          ("show_grid", "Grid (thirds)")):
            gl.addWidget(self._hud_check(key, text))
        v.addWidget(g)
        v.addStretch()
        return w

    def _hud_check(self, key, text):
        cb = QCheckBox(text)
        cb.setChecked(self.cfg["hud"][key])
        cb.toggled.connect(lambda on: self._set("hud", key, on))
        return cb

    def _mount_spin(self, key, lo, hi, double=False):
        m = self.cfg["mount"]
        s = QDoubleSpinBox(decimals=1) if double else QSpinBox()
        s.setRange(lo, hi)
        s.setValue(m[key])
        s.setSuffix("°")

        def changed(val):
            self._set("mount", key, val)
            self._apply_slider_ranges()
            self.set_angles()

        s.valueChanged.connect(changed)
        self.mount_spins[key] = s
        return s

    def _mount_groups(self):
        groups = []
        g = QGroupBox("Limits")
        f = QFormLayout(g)
        f.addRow("Pan min", self._mount_spin("pan_min", 0, 180))
        f.addRow("Pan max", self._mount_spin("pan_max", 0, 180))
        f.addRow("Pan center", self._mount_spin("pan_center", 0, 180))
        f.addRow("Tilt min", self._mount_spin("tilt_min", 0, 180))
        f.addRow("Tilt max", self._mount_spin("tilt_max", 0, 180))
        f.addRow("Tilt center", self._mount_spin("tilt_center", 0, 180))
        groups.append(g)

        g = QGroupBox("Direction")
        gl = QVBoxLayout(g)
        self.invert_checks = {}
        for key, text in (("invert_pan", "Invert pan"), ("invert_tilt", "Invert tilt")):
            cb = QCheckBox(text)
            cb.setChecked(self.cfg["mount"][key])
            cb.toggled.connect(lambda on, k=key: self._set("mount", k, on))
            self.invert_checks[key] = cb
            gl.addWidget(cb)
        groups.append(g)

        g = QGroupBox("Field of view")
        f = QFormLayout(g)
        f.addRow("Horizontal", self._mount_spin("fov_h", 10, 150, True))
        f.addRow("Vertical", self._mount_spin("fov_v", 10, 150, True))
        groups.append(g)
        return groups

    def _tab_keys(self):
        w = QWidget()
        v = QVBoxLayout(w)
        g = QGroupBox("Key bindings")
        f = QFormLayout(g)
        self.key_edits = {}
        for action, label in config.ACTIONS.items():
            e = QKeySequenceEdit(QKeySequence(self.cfg["keys"].get(action, "")))
            e.setMaximumSequenceLength(1)
            e.editingFinished.connect(lambda a=action, ed=e: self._on_key_edit(a, ed))
            self.key_edits[action] = e
            f.addRow(label, e)
        f.addRow("Safe (fixed)", QLabel("Esc", objectName="Value"))
        v.addWidget(g)
        row = QHBoxLayout()
        row.addWidget(self._btn("Reset defaults", self._reset_keys))
        row.addWidget(self._btn("Done", lambda: self.view.setFocus()))
        v.addLayout(row)
        v.addWidget(QLabel("Click a field and press the new key. Shortcuts work while the "
                           "video has focus (click it). Esc = safe: stops following, laser off.",
                           objectName="Dim", wordWrap=True))
        v.addStretch()
        return w

    # ================= config helpers =================
    def _set(self, section, key, value):
        self.cfg[section][key] = value
        self.save_timer.start()
        self.view.update()

    def _set_track(self, key, value):
        self._set("track", key, value)
        self._push_engine_params()

    def _push_engine_params(self):
        t = self.cfg["track"]
        self.engine.set_params(tracker=t["tracker"], motion_threshold=int(t["motion_threshold"]),
                               min_area=float(t["min_area"]))

    def _apply_slider_ranges(self):
        m = self.cfg["mount"]
        for s, lo, hi, val in ((self.pan_slider, m["pan_min"], m["pan_max"], self.pan),
                               (self.tilt_slider, m["tilt_min"], m["tilt_max"], self.tilt)):
            s.blockSignals(True)
            s.setRange(lo, hi)
            s.setValue(round(val))
            s.blockSignals(False)

    # ================= shortcuts =================
    def _bind_shortcuts(self):
        for sc in self.shortcuts:
            sc.setEnabled(False)
            sc.deleteLater()
        self.shortcuts = []
        handlers = {
            "pan_left": lambda: self.nudge(-1, 0),
            "pan_right": lambda: self.nudge(1, 0),
            "tilt_up": lambda: self.nudge(0, 1),
            "tilt_down": lambda: self.nudge(0, -1),
            "center": self.center,
            "toggle_led": self.toggle_led,
            "step_up": lambda: self.step_spin.setValue(self.step_spin.value() + 1),
            "step_down": lambda: self.step_spin.setValue(self.step_spin.value() - 1),
            "aim_target": self.aim_target,
            "clear_target": self.clear_target,
            "snapshot": self.snapshot,
            "toggle_hud": self.toggle_hud,
            "fullscreen": self.toggle_fullscreen,
            "connect": self.toggle_connect,
            "follow": self.toggle_follow,
            "mode_off": lambda: self.set_mode("OFF"),
            "mode_motion": lambda: self.set_mode("MOTION"),
            "mode_target": lambda: self.set_mode("TARGET"),
            "mode_color": lambda: self.set_mode("COLOR"),
            "mode_face": lambda: self.set_mode("FACE"),
            "laser_arm": self.toggle_laser_arm,
            "next_target": self.next_target,
            "patrol": lambda: self.patrol_check.toggle(),
        }
        for action, fn in handlers.items():
            seq = self.cfg["keys"].get(action, "")
            if not seq:
                continue
            sc = QShortcut(QKeySequence(seq), self)
            sc.setAutoRepeat(action in ("pan_left", "pan_right", "tilt_up", "tilt_down"))
            sc.activated.connect(fn)
            self.shortcuts.append(sc)
        esc = QShortcut(QKeySequence("Esc"), self)
        esc.activated.connect(self.safe)
        self.shortcuts.append(esc)

    def _on_key_edit(self, action, edit):
        seq = edit.keySequence().toString()
        if seq == "Esc":
            self.log("Esc is reserved for SAFE")
            edit.setKeySequence(QKeySequence(self.cfg["keys"].get(action, "")))
            return
        for other, s in self.cfg["keys"].items():
            if other != action and s and s == seq:
                self.log(f"KEY {seq} was bound to {other.upper()} - unbound it")
                self.cfg["keys"][other] = ""
                self.key_edits[other].setKeySequence(QKeySequence())
        self._set("keys", action, seq)
        self._bind_shortcuts()
        self.log(f"KEY {action.upper()} = {seq or '(none)'}")
        self.view.setFocus()

    def _reset_keys(self):
        self.cfg["keys"] = config.defaults()["keys"]
        for a, e in self.key_edits.items():
            e.setKeySequence(QKeySequence(self.cfg["keys"][a]))
        self.save_timer.start()
        self._bind_shortcuts()
        self.log("KEYS RESET TO DEFAULTS")

    # ================= mount control =================
    def set_angles(self, pan=None, tilt=None, manual=False):
        m = self.cfg["mount"]
        old = (self.pan, self.tilt)
        if pan is not None:
            self.pan = float(pan)
        if tilt is not None:
            self.tilt = float(tilt)
        self.pan = max(m["pan_min"], min(m["pan_max"], self.pan))
        self.tilt = max(m["tilt_min"], min(m["tilt_max"], self.tilt))
        if not m["tilt_enabled"]:
            self.tilt = m["tilt_center"]
        moved = max(abs(self.pan - old[0]), abs(self.tilt - old[1]))
        if moved:
            # tell the motion detector the picture is moving for a moment
            self.engine.moving_until = max(self.engine.moving_until,
                                           time.time() + 0.3 + moved / SERVO_SPEED)
        if manual:
            self.controller.paused_until = time.time() + 1.0
        self.controller.command(time.time(), round(self.pan), round(self.tilt))
        self._push_state()

    def nudge(self, right: int, up: int):
        """right/up are in screen terms; inversion is applied here."""
        m = self.cfg["mount"]
        sp = -1 if m["invert_pan"] else 1
        st = -1 if m["invert_tilt"] else 1
        step = self.step_spin.value()
        if up and not m["tilt_enabled"]:
            self.view.flash("Tilt is off (Calibrate tab)")
            return
        self.set_angles(pan=self.pan - right * sp * step, tilt=self.tilt - up * st * step, manual=True)

    def aim_offset(self, nx: float, ny: float):
        m = self.cfg["mount"]
        sp = -1 if m["invert_pan"] else 1
        st = -1 if m["invert_tilt"] else 1
        self.set_angles(pan=self.pan - sp * nx * m["fov_h"], tilt=self.tilt + st * ny * m["fov_v"],
                        manual=True)

    def center(self):
        m = self.cfg["mount"]
        self.set_angles(m["pan_center"], m["tilt_center"], manual=True)
        self.log("MOUNT CENTERED")

    def toggle_led(self):
        self.manual_led = not self.manual_led
        self._push_state()
        self.log(f"LOCK LED (manual) {'ON' if self.manual_led else 'OFF'}")

    def _on_step(self, val):
        self._set("mount", "step", val)
        self._push_state()

    def _push_state(self):
        for s, val in ((self.pan_slider, self.pan), (self.tilt_slider, self.tilt)):
            s.blockSignals(True)
            s.setValue(round(val))
            s.blockSignals(False)
        self.pan_val.setText(f"{self.pan:3.0f}°")
        self.tilt_val.setText(f"{self.tilt:3.0f}°")

        locked = self.controller.locked and self.follow_capable()
        self.led = self.manual_led or locked
        self.laser_out = self._laser_allowed() and (
            self.laser_test or (self.laser_armed and self.cfg["track"]["laser_on_lock"] and locked))

        self.led_btn.blockSignals(True)
        self.led_btn.setChecked(self.manual_led)
        self.led_btn.blockSignals(False)
        for b in (self.follow_btn, self.follow_btn_ops):
            b.blockSignals(True)
            b.setChecked(self.follow)
            b.setText(tr("Following" if self.follow else "Follow"))
            b.blockSignals(False)
        self.arm_btn.blockSignals(True)
        self.arm_btn.setChecked(self.laser_armed)
        self.arm_btn.setText(tr("Laser armed" if self.laser_armed else "Arm laser"))
        self.arm_btn.blockSignals(False)
        self.test_btn.blockSignals(True)
        self.test_btn.setChecked(self.laser_test)
        self.test_btn.blockSignals(False)

        v = self.view
        v.pan, v.tilt, v.led, v.step = self.pan, self.tilt, self.led, self.step_spin.value()
        v.follow, v.laser_armed, v.laser_on = self.follow, self.laser_armed, self.laser_out
        v.update()
        tilt_on = self.cfg["mount"]["tilt_enabled"]
        for wdg in (self.tilt_slider, self.up_btn, self.down_btn):
            wdg.setEnabled(tilt_on)
        self.link.send_state(round(self.pan), round(self.tilt), self.led, self.laser_out, tilt_on)

    def follow_capable(self):
        return self.engine.mode != "OFF"

    # ================= tracking =================
    MODE_HELP = {
        "OFF": "Manual control only.",
        "MOTION": "Keep the mount still: the first thing that moves is acquired, then followed "
                  "with the object tracker.",
        "TARGET": "Drag a box around anything on the video to follow it.",
        "COLOR": "Click an object on the video to sample its color; the biggest blob of that "
                 "color is followed. Best with bright, solid colors.",
        "FACE": "Follows the nearest face. The laser is blocked in this mode.",
    }

    def set_mode(self, mode, quiet=False):
        if mode not in MODES:
            mode = "OFF"
        self.engine.set_mode(mode)
        self._set("track", "mode", mode)
        self.controller.reset()
        self.mode_buttons[mode].setChecked(True)
        self.mode_help.setText(tr(self.MODE_HELP[mode]))
        if self.view.click_mode != "aimpoint":
            self.view.click_mode = "color" if mode == "COLOR" else "aim"
        if mode == "FACE" and (self.laser_armed or self.laser_test):
            self.laser_armed = self.laser_test = False
            self.log("FACE MODE: laser disarmed")
        if mode == "OFF" and self.follow:
            self.follow = False
        if not quiet:
            self.log(f"MODE {mode}")
        self._push_state()

    def toggle_follow(self):
        if not self.follow and self.engine.mode == "OFF" and self.cfg["track"]["mode"] == "OFF":
            self.view.flash("SELECT A TRACK MODE FIRST")
            self.log("Pick a mode (1-4) before enabling auto-follow")
            self._push_state()
            return
        self.follow = not self.follow
        self.controller.reset()
        self.log(f"AUTO-FOLLOW {'ON' if self.follow else 'OFF'}")
        self._push_state()

    def safe(self):
        """Esc: stop following, laser off, leave fullscreen, cancel calibration/click modes."""
        self.follow = False
        self.laser_armed = False
        self.laser_test = False
        if self.calib is not None:
            self.cancel_calibration()
        if self.view.click_mode == "aimpoint":
            self._disarm_aimpoint_click()
        if self.isFullScreen():
            self.toggle_fullscreen()
        self.view.flash("SAFE")
        self.log("SAFE: follow off, laser off")
        self._push_state()

    def _laser_allowed(self):
        if isinstance(self.calib, LaserCalibration):
            return True
        return self.cfg["track"]["mode"] != "FACE" and self.calib is None

    def toggle_laser_arm(self):
        if not self.laser_armed and self.cfg["track"]["mode"] == "FACE":
            self.view.flash("LASER BLOCKED IN FACE MODE")
            self._push_state()
            return
        self.laser_armed = not self.laser_armed
        self.log(f"LASER {'ARMED' if self.laser_armed else 'SAFE'}")
        self._push_state()

    def toggle_laser_test(self):
        if not self.laser_test and self.cfg["track"]["mode"] == "FACE":
            self.view.flash("LASER BLOCKED IN FACE MODE")
            self._push_state()
            return
        self.laser_test = not self.laser_test
        self.log(f"LASER TEST {'ON' if self.laser_test else 'OFF'}")
        self._push_state()

    def _on_frame(self, img, fps, result):
        self.view.set_frame(img, fps)
        self.view.track = result
        if result is None or self.calib is not None:
            self.view.ctrl = None
            self._set_state_pill("STANDBY")
            return
        # Only drive the mount when it can actually move, otherwise the loop runs open
        # and the angles run away to the limits.
        drive = self.follow and self.link.state == "ONLINE"
        out = self.controller.update(result, time.time(), self.pan, self.tilt, drive)
        self.view.ctrl = out
        self._set_state_pill(out.status)
        was = self.led
        if drive and (abs(out.pan - self.pan) > 1e-3 or abs(out.tilt - self.tilt) > 1e-3):
            self.set_angles(out.pan, out.tilt)
        else:
            self._push_state()
        if self.led != was and not self.manual_led:
            self.log("TARGET LOCKED" if self.led else "LOCK RELEASED")

    def _on_target_drawn(self, rect):
        if rect is None:
            self.clear_target()
            return
        if self.cfg["track"]["mode"] != "TARGET":
            self.set_mode("TARGET", quiet=True)
        self.engine.designate((rect.x(), rect.y(), rect.width(), rect.height()))
        self.controller.reset()
        self.log(f"TARGET DESIGNATED @ {rect.center().x():.2f},{rect.center().y():.2f}")

    def _on_color_click(self, x, y):
        self.engine.sample_color(x, y)
        self.controller.reset()
        self.log(f"COLOR SAMPLED @ {x:.2f},{y:.2f}")

    def aim_target(self):
        t = self.view.target
        if t is None:
            self.view.flash("NO TARGET")
            return
        c = t.center()
        cal = self.cfg["calib"]
        self.aim_offset(c.x() - cal["aim_x"], c.y() - cal["aim_y"])
        self.log("SLEWING TO TARGET")

    def clear_target(self):
        self.engine.reset()
        self.controller.reset()
        self.log("TARGET CLEARED")

    # ================= status =================
    PILL = {
        "LOCKED": ("Locked", LOCK),
        "TRACKING": ("Tracking", ACCENT),
        "SEARCHING": ("Searching", WARN),
        "LOST": ("Lost", WARN),
        "PATROL": ("Patrol", WARN),
        "STANDBY": ("Idle", MUTED),
    }

    def _set_state_pill(self, status):
        txt, col = self.PILL.get(status, self.PILL["STANDBY"])
        if status == "LOCKED" and self.laser_out:
            txt = "Locked · firing"
        txt = f"● {tr(txt)}"
        if self.hdr_state.text() != txt:
            self.hdr_state.setText(txt)
            self.hdr_state.setStyleSheet(f"color:{col};")

    # ================= patrol / targets / tilt / advanced =================
    def next_target(self):
        mode = self.cfg["track"]["mode"]
        if mode in ("OFF", "TARGET"):
            self.view.flash("SWITCH: USE MOTION / COLOR / FACE")
            return
        self.engine.next_target()
        self.controller.reset(keep_memory=True)
        self.log("SWITCHING TARGET")

    def _on_patrol_toggle(self, on):
        self._set_track("patrol_enabled", on)
        self.log(f"PATROL {'ON' if on else 'OFF'}")
        if on and not self.follow:
            self.log("Patrol runs while AUTO-FOLLOW is on")

    def _add_patrol_point(self):
        pts = list(self.cfg["track"]["patrol_points"])
        pan = round(self.pan)
        if pan in pts:
            return
        pts.append(pan)
        self._set_track("patrol_points", pts)
        self._update_patrol_label()
        self.log(f"Patrol point {len(pts)}: pan {pan}°")

    def _clear_patrol_points(self):
        self._set_track("patrol_points", [])
        self._update_patrol_label()
        self.log("PATROL POINTS CLEARED (sweeps full range)")

    def _update_patrol_label(self):
        pts = self.cfg["track"]["patrol_points"]
        self.patrol_label.setText(tr("Points: " + ", ".join(f"{p}°" for p in pts)) if pts else tr(
            "No points: sweeps the whole pan range. Jog and add points to set stops."))

    def _on_tilt_toggle(self, on):
        self._set("mount", "tilt_enabled", on)
        if not on:
            self.tilt = self.cfg["mount"]["tilt_center"]
        self.log(f"TILT SERVO {'ENABLED' if on else 'DISABLED (pan-only)'}")
        self._push_state()

    def _set_advanced(self, on):
        self._set("ui", "advanced", on)
        for wdg in self.advanced_widgets:
            wdg.setVisible(on)

    # ================= calibration =================
    def _frame(self):
        return None if self.cam is None else self.cam.latest_frame

    def run_auto_calibration(self):
        if self.link.state != "ONLINE":
            self.view.flash("CONNECT THE BOARD FIRST")
            self.log("Auto calibration needs the board connected")
            return
        if self._frame() is None:
            self.view.flash("NO CAMERA FEED")
            return
        if self.calib is not None:
            return
        self.follow = False
        self.controller.reset()
        self._push_state()
        self.calib = AutoCalibration(self._frame, lambda p, t: self.set_angles(p, t), self.cfg,
                                     parent=self)
        self.calib.progress.connect(self._cal_progress)
        self.calib.finished.connect(self._auto_cal_done)
        self.view.ctrl = None
        self.calib.start()

    def _cal_progress(self, text):
        self.view.calibrating = text[:40]
        self.log(f"CAL: {text}")

    def cancel_calibration(self):
        if self.calib is not None:
            c = self.calib
            if isinstance(c, AutoCalibration):
                c.cancel()
            else:
                self.calib = None
                self.view.calibrating = ""
                self.log("CAL: cancelled")
                self._push_state()

    def _auto_cal_done(self, res):
        self.calib = None
        self.view.calibrating = ""
        if not res:
            self.cal_result.setText(tr("FAILED - see log"))
            self.log("CAL: no changes applied")
            self._push_state()
            return
        for key in ("fov_h", "fov_v"):
            if key in res:
                self.mount_spins[key].setValue(res[key])
        for key in ("invert_pan", "invert_tilt"):
            if key in res:
                self.invert_checks[key].setChecked(res[key])
        parts = []
        if "fov_h" in res:
            parts.append(f"FOV H {res['fov_h']}°  pan {'INVERTED' if res['invert_pan'] else 'normal'}")
        if "fov_v" in res:
            parts.append(f"FOV V {res['fov_v']}°  tilt {'INVERTED' if res['invert_tilt'] else 'normal'}")
        self.cal_result.setText("\n".join(parts))
        self.log("CAL: applied - " + " | ".join(parts))
        self.view.flash("CALIBRATION APPLIED")
        self._push_state()

    def _limit_from_current(self, axis, which):
        val = round(self.pan if axis == "pan" else self.tilt)
        key = f"{axis}_{which}"
        m = self.cfg["mount"]
        if which == "min" and val > m[f"{axis}_center"]:
            self.log(f"{key.upper()} must be below center")
            return
        if which == "max" and val < m[f"{axis}_center"]:
            self.log(f"{key.upper()} must be above center")
            return
        self.mount_spins[key].setValue(val)
        self.log(f"{key.upper()} = {val}°")

    def _reset_limits(self):
        d = config.defaults()["mount"]
        for key in ("pan_min", "pan_max", "pan_center", "tilt_min", "tilt_max", "tilt_center"):
            self.mount_spins[key].setValue(d[key])
        self.log("LIMITS RESET")

    def run_laser_calibration(self):
        if self.link.state != "ONLINE" or self._frame() is None:
            self.view.flash("NEED BOARD + CAMERA")
            return
        if self.calib is not None:
            return
        if self.cfg["track"]["mode"] == "FACE":
            self.set_mode("OFF")
        self.follow = False
        self.calib = LaserCalibration(self._frame, self._cal_set_laser, parent=self)
        self.calib.progress.connect(self._cal_progress)
        self.calib.finished.connect(self._laser_cal_done)
        self.calib.start()

    def _cal_set_laser(self, on):
        self.laser_test = on
        self._push_state()

    def _laser_cal_done(self, res):
        self.calib = None
        self.view.calibrating = ""
        self.laser_test = False
        if res:
            self._set("calib", "aim_x", res["aim_x"])
            self._set("calib", "aim_y", res["aim_y"])
            self._update_aim_label()
            self.view.flash("AIM POINT SET")
            self.log(f"CAL: aim point {res['aim_x']:.3f},{res['aim_y']:.3f}")
        self._push_state()

    def _arm_aimpoint_click(self):
        if self.view.click_mode == "aimpoint":
            self._disarm_aimpoint_click()
            return
        self.view.click_mode = "aimpoint"
        self.aimpoint_btn.setChecked(True)
        self.log("Click the laser dot on the video (TEST FIRE turns the laser on)")

    def _disarm_aimpoint_click(self):
        self.view.click_mode = "color" if self.cfg["track"]["mode"] == "COLOR" else "aim"
        self.aimpoint_btn.setChecked(False)
        self.view.update()

    def _on_aimpoint_click(self, x, y):
        self._set("calib", "aim_x", round(x, 4))
        self._set("calib", "aim_y", round(y, 4))
        self._disarm_aimpoint_click()
        self._update_aim_label()
        self.log(f"AIM POINT set by click {x:.3f},{y:.3f}")

    def _reset_aimpoint(self):
        self._set("calib", "aim_x", 0.5)
        self._set("calib", "aim_y", 0.5)
        self._update_aim_label()
        self.log("AIM POINT reset to center")

    def _update_aim_label(self):
        c = self.cfg["calib"]
        self.aim_label.setText(f"x {c['aim_x']:.3f}   y {c['aim_y']:.3f}")

    # ================= misc actions =================
    def snapshot(self):
        SNAP_DIR.mkdir(exist_ok=True)
        path = SNAP_DIR / f"snap_{datetime.now():%Y%m%d_%H%M%S}.png"
        self.view.grab().save(str(path))
        self.view.flash("SNAPSHOT SAVED")
        self.log(f"SNAPSHOT {path.name}")

    def toggle_hud(self):
        self.view.hud_visible = not self.view.hud_visible
        self.view.update()

    def toggle_fullscreen(self):
        full = not self.isFullScreen()
        self.side.setVisible(not full)
        self.header.setVisible(not full)
        self.showFullScreen() if full else self.showMaximized()
        self.view.setFocus()

    def log(self, text):
        self.log_box.appendPlainText(f"[{datetime.now():%H:%M:%S}] {tr(text)}")

    def _on_language(self):
        code = self.lang_box.currentData()
        if code == language():
            return
        self._set("ui", "language", code)
        config.save(self.cfg)
        # Labels are set once when the window is built, so restart in the new language.
        self.close()
        subprocess.Popen([sys.executable, *sys.argv], cwd=str(ROOT))

    # ================= serial =================
    def refresh_ports(self):
        cur = self.cfg["serial"]["port"]
        self.port_box.blockSignals(True)
        self.port_box.clear()
        for dev, desc in available_ports():
            self.port_box.addItem(f"{dev}  {desc.replace(f'({dev})', '').strip()}", dev)
        i = self.port_box.findData(cur)
        if i < 0 and cur:
            self.port_box.addItem(f"{cur}  (not found)", cur)
            i = self.port_box.count() - 1
        self.port_box.setCurrentIndex(i)
        self.port_box.blockSignals(False)

    def _on_port_pick(self):
        if self.port_box.currentData():
            self._set("serial", "port", self.port_box.currentData())

    def toggle_connect(self):
        if self.link.state in ("ONLINE", "CONNECTING"):
            self.link.disconnect_port()
        else:
            self.link.connect_port(self.cfg["serial"]["port"], self.cfg["serial"]["baud"])

    def _on_link_state(self, state):
        self.view.link = state
        online = state in ("ONLINE", "CONNECTING")
        self.connect_btn.setText(tr("Disconnect" if online else "Connect"))
        self.connect_btn.setProperty("online", state == "ONLINE")
        self.connect_btn.style().unpolish(self.connect_btn)
        self.connect_btn.style().polish(self.connect_btn)
        col = {"ONLINE": MUTED, "CONNECTING": WARN}.get(state, LOCK)
        self.hdr_link.setText(tr(f"Board {state.lower()}"))
        self.hdr_link.setStyleSheet(f"color:{col}; padding-right:12px;")
        if state == "ONLINE":
            self._push_state()
        self.view.update()

    # ================= camera =================
    def refresh_cameras(self):
        self.cam_box.clear()
        cams = available_cameras()
        for i, name in cams:
            self.cam_box.addItem(f"[{i}] {name}", i)
        if not cams:
            self.cam_box.addItem("[0] (no devices listed)", 0)
        i = self.cam_box.findData(self.cfg["camera"]["index"])
        self.cam_box.setCurrentIndex(max(i, 0))

    def _apply_camera(self):
        rw, rh = self.res_box.currentData()
        self._set("camera", "index", self.cam_box.currentData())
        self._set("camera", "width", rw)
        self._set("camera", "height", rh)
        self.start_camera()

    def start_camera(self):
        self.stop_camera()
        c = self.cfg["camera"]
        self.engine.reset()
        self.cam = CameraThread(c["index"], c["width"], c["height"], c["mirror"], self.engine, self)
        self.cam.frame_ready.connect(self._on_frame)
        self.cam.error.connect(self._on_cam_error)
        self.cam.opened.connect(lambda w, h: self.log(f"CAMERA {c['index']} ONLINE {w}x{h}"))
        name = self.cam_box.currentText().split("] ", 1)[-1] if self.cam_box.count() else "CAM"
        self.view.cam_name = name
        self.cam.start()

    def stop_camera(self):
        if self.cam is not None:
            self.cam.stop()
            self.cam = None
            self.view.image = None
            self.view.track = None
            self.view.ctrl = None
            self.view.fps = 0.0
            self.view.update()

    def _on_cam_error(self, msg):
        self.log(msg)
        if "VISION" not in msg:
            self.view.image = None
            self.view.update()

    # ================= shutdown =================
    def closeEvent(self, e):
        m = self.cfg["mount"]
        self.follow = False
        if self.link.state == "ONLINE":
            self.link.send_raw(f"P{m['pan_center']} T{m['tilt_center']} L0 Z0")
            if self.link.ser is not None:
                self.link.ser.flush()
        self.stop_camera()
        self.link.disconnect_port()
        config.save(self.cfg)
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    win = MainWindow()
    win.showMaximized()
    sys.exit(app.exec())
