"""Non-blocking link to the Uno firmware. Driven by a QTimer, never blocks the UI."""

import time

import serial
from serial.tools import list_ports
from PySide6.QtCore import QObject, QTimer, Signal


def available_ports() -> list[tuple[str, str]]:
    """[(device, description)], e.g. ("COM4", "USB-SERIAL CH340 (COM4)")."""
    return [(p.device, p.description) for p in sorted(list_ports.comports())]


class SerialLink(QObject):
    state_changed = Signal(str)   # "OFFLINE" | "CONNECTING" | "ONLINE" | "ERROR"
    log = Signal(str)
    position = Signal(int, int, bool, bool)  # pan, tilt, led, laser echoed by the board

    SEND_INTERVAL = 0.02  # max ~50 commands/s
    KEEPALIVE = 0.4      # resend state this often so the firmware laser watchdog stays happy

    def __init__(self, parent=None):
        super().__init__(parent)
        self.ser = None
        self.state = "OFFLINE"
        self._rx = b""
        self._connect_deadline = 0.0
        self._wanted = None
        self._sent = None
        self._last_send = 0.0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(10)

    # ---- public ----
    def connect_port(self, port: str, baud: int):
        self.disconnect_port()
        try:
            self.ser = serial.Serial(port, baud, timeout=0, write_timeout=0.2)
        except serial.SerialException as e:
            self._set_state("ERROR")
            self.log.emit(f"LINK FAIL {port}: {e}")
            return
        self._rx = b""
        self._sent = None
        self._connect_deadline = time.time() + 4.0
        self._set_state("CONNECTING")
        self.log.emit(f"OPEN {port} @ {baud} - waiting for board reset")

    def disconnect_port(self):
        if self.ser is not None:
            try:
                self.ser.close()
            except serial.SerialException:
                pass
            self.ser = None
            self.log.emit("LINK CLOSED")
        self._set_state("OFFLINE")

    def send_state(self, pan: int, tilt: int, led: bool, laser: bool = False, tilt_on: bool = True):
        """Remember the desired state; it is sent on the next tick if it changed."""
        self._wanted = (int(pan), int(tilt), bool(led), bool(laser), bool(tilt_on))

    def send_raw(self, line: str):
        if self.ser is not None and self.state == "ONLINE":
            self._write(line)

    # ---- internals ----
    def _set_state(self, s):
        if s != self.state:
            self.state = s
            self.state_changed.emit(s)

    def _write(self, line):
        try:
            self.ser.write((line + "\n").encode())
        except serial.SerialException as e:
            self.log.emit(f"WRITE FAIL: {e}")
            self.disconnect_port()
            self._set_state("ERROR")

    def _tick(self):
        if self.ser is None:
            return
        try:
            self._rx += self.ser.read(1024)
        except serial.SerialException as e:
            self.log.emit(f"LINK LOST: {e}")
            self.disconnect_port()
            self._set_state("ERROR")
            return

        while b"\n" in self._rx:
            raw, self._rx = self._rx.split(b"\n", 1)
            line = raw.decode(errors="replace").strip()
            if line == "READY":
                self._set_state("ONLINE")
                self._sent = None
                self.log.emit("BOARD READY - LINK ONLINE")
            elif line.startswith("POS "):
                parts = line.split()
                if len(parts) >= 5:
                    self.position.emit(int(parts[1]), int(parts[2]), parts[3] == "1", parts[4] == "1")

        if self.state == "CONNECTING" and time.time() > self._connect_deadline:
            self.log.emit("NO READY FROM BOARD - is the firmware uploaded?")
            self.disconnect_port()
            self._set_state("ERROR")
            return

        if self.state == "ONLINE" and self._wanted is not None:
            now = time.time()
            changed = self._wanted != self._sent
            if (changed and now - self._last_send >= self.SEND_INTERVAL) or                     now - self._last_send >= self.KEEPALIVE:
                pan, tilt, led, laser, tilt_on = self._wanted
                self._write(f"P{pan} T{tilt} L{int(led)} Z{int(laser)} E{int(tilt_on)}")
                if self.ser is None:
                    return
                self._sent = self._wanted
                self._last_send = now
