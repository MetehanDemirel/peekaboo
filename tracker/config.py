"""Settings: defaults, load/save to config.json next to the app."""

import copy
import json
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"

# Human-readable names for every rebindable action (order = order in the KEYS tab).
ACTIONS = {
    "pan_left": "Pan left",
    "pan_right": "Pan right",
    "tilt_up": "Tilt up",
    "tilt_down": "Tilt down",
    "center": "Center mount",
    "toggle_led": "Toggle lock LED",
    "step_up": "Step size +",
    "step_down": "Step size -",
    "aim_target": "Aim at target",
    "clear_target": "Clear target",
    "snapshot": "Snapshot",
    "toggle_hud": "Show / hide overlay",
    "fullscreen": "Fullscreen video",
    "connect": "Connect / disconnect",
    "follow": "Auto-follow on / off",
    "mode_off": "Mode: OFF",
    "mode_motion": "Mode: MOTION",
    "mode_target": "Mode: TARGET",
    "mode_color": "Mode: COLOR",
    "mode_face": "Mode: FACE",
    "laser_arm": "Arm / disarm laser",
    "next_target": "Switch to next target",
    "patrol": "Patrol on / off",
}

DEFAULTS = {
    "version": 3,
    "serial": {"port": "COM4", "baud": 115200, "auto_connect": True},
    "camera": {"index": 0, "width": 1280, "height": 720, "mirror": False},
    "mount": {
        # Must stay inside the limits in firmware/pan_tilt/pan_tilt.ino
        "pan_min": 0, "pan_max": 180, "pan_center": 90,
        "tilt_min": 20, "tilt_max": 160, "tilt_center": 90,
        "invert_pan": False, "invert_tilt": False,
        "tilt_enabled": True,    # top servo installed and working
        "step": 2,
        "fov_h": 60.0, "fov_v": 40.0,
    },
    "hud": {
        "enabled": True,
        "show_candidates": True,
        "show_grid": False,
    },
    "track": {
        "mode": "OFF",
        "follow": False,
        "tracker": "CSRT",
        "gain": 0.5,             # fraction of the error corrected per frame
        "deadband": 0.5,         # degrees: ignore smaller errors (stops jitter)
        "max_step": 8.0,         # degrees per frame max correction
        "lead": 0.1,             # seconds of target motion to aim ahead
        "latency": 0.08,         # seconds from camera exposure to the frame reaching the app
        "lock_radius": 2.5,      # degrees from aim point that count as "on target"
        "lock_release": 1.8,     # lock breaks only beyond lock_radius x this (no flicker)
        "lock_time": 0.4,        # seconds inside the radius before LOCK
        "lock_grace": 0.3,       # seconds a lock survives the target dropping out
        "lost_timeout": 1.5,     # seconds without target before the lost action
        "lost_action": "Last seen",  # Hold | Center | Last seen
        "patrol_enabled": False, # patrol when there is no target
        "patrol_after": 4.0,     # seconds without target before patrol starts
        "patrol_points": [],     # pan angles; empty = sweep the full range
        "patrol_dwell": 2.0,     # seconds to look at each patrol point
        "scan_step": 25,         # degrees between sweep points when no patrol points are set
        "motion_threshold": 40,
        "min_area": 0.004,
        "laser_on_lock": True,   # laser fires automatically while LOCKED (when armed)
        "laser_armed_on_start": True,
    },
    "ui": {"advanced": False, "language": "en"},
    "calib": {"aim_x": 0.5, "aim_y": 0.5},
    "keys": {
        "pan_left": "Left",
        "pan_right": "Right",
        "tilt_up": "Up",
        "tilt_down": "Down",
        "center": "C",
        "toggle_led": "L",
        "step_up": "+",
        "step_down": "-",
        "aim_target": "Space",
        "clear_target": "X",
        "snapshot": "P",
        "toggle_hud": "H",
        "fullscreen": "F11",
        "connect": "Ctrl+K",
        "follow": "F",
        "mode_off": "0",
        "mode_motion": "1",
        "mode_target": "2",
        "mode_color": "3",
        "mode_face": "4",
        "laser_arm": "Ctrl+L",
        "next_target": "T",
        "patrol": "G",
    },
}

def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _merge(out[k], v)
        elif k in out:
            out[k] = v
    return out


CONFIG_VERSION = 3


def _migrate(raw: dict) -> dict:
    """Bring settings saved by older versions up to date."""
    if raw.get("version", 1) < 2:
        t = raw.setdefault("track", {})
        t["laser_on_lock"] = True          # laser now fires on lock by default
        t["lost_action"] = "Last seen"     # new default: go to where it was last seen
    if raw.get("version", 1) < 3:
        raw.setdefault("mount", {})["tilt_enabled"] = True   # top servo is back
        t = raw.setdefault("track", {})
        t["gain"] = max(t.get("gain", 0.5), 0.5)   # latency-corrected loop can take more gain
        t["deadband"] = min(t.get("deadband", 0.5), 0.5)
        t["lock_time"] = min(t.get("lock_time", 0.4), 0.4)
    raw["version"] = CONFIG_VERSION
    return raw


def load() -> dict:
    try:
        raw = _migrate(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        cfg = _merge(DEFAULTS, raw)
    except (OSError, ValueError):
        cfg = copy.deepcopy(DEFAULTS)
    cfg["version"] = CONFIG_VERSION
    return cfg


def save(cfg: dict) -> None:
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def defaults() -> dict:
    return copy.deepcopy(DEFAULTS)
