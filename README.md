# Peekaboo

🇬🇧 **English** · 🇹🇷 [Türkçe](README.tr.md)

*Peekaboo — I see you.*

**A webcam on two servos that finds a target, follows it, and locks on.**
Built with an Arduino Uno R3, two SG90 servos, a laser module and a breadboard. The PC does the
computer vision; the Arduino moves the servos.

![Peekaboo following a target and locking on](docs/demo.gif)

<sub>The demo is the real app driven by a simulated camera (`python tools/make_demo.py`).</sub>

## Features

- **Four tracking modes:** Motion (first thing that moves), Target (drag a box around anything),
  Color (click an object), Face.
- **Pan and tilt:** follows left/right and up/down.
- **Steady lock:** the controller corrects for camera lag and servo speed, aims slightly ahead of
  moving targets, and uses hysteresis so the lock does not flicker.
- **Re-acquires lost targets** by their appearance instead of giving up.
- **Laser on lock**, with an arm/safe switch, an Esc kill key and a firmware watchdog.
- **Patrol** and "go to last seen" when the target is lost.
- **Wide or tall windows:** the controls move below the video on a portrait screen.
- **English and Turkish:** switch the language from the header.

<p align="center">
  <img src="docs/screenshot.png" width="68%" alt="Main window">
  <img src="docs/screenshot-portrait.png" width="27%" alt="Portrait layout">
</p>

## What you need

| Part | Notes |
|---|---|
| Arduino Uno R3 | Clones with the CH340 USB chip work (see [troubleshooting](#troubleshooting)) |
| 2 × SG90 micro servo + pan/tilt bracket | Bottom = pan, top = tilt |
| USB webcam | Mounted on the bracket. Keep it light; an SG90 is weak |
| KY-008 / HW-493 laser module | Optional |
| Breadboard + male-to-male jumper wires | Shares 5V and GND |
| USB cable | Optional 7–12 V adapter on the DC jack if the servos lack power |
| 470–1000 µF capacitor | Optional, stops the board resetting when both servos move |

## Wiring

![Wiring diagram](docs/wiring.svg)

| From | To |
|---|---|
| Arduino **5V** | breadboard **+** rail |
| Arduino **GND** | breadboard **–** rail |
| Servo 1 (pan, bottom): brown / red / orange | – rail / + rail / **D9** |
| Servo 2 (tilt, top): brown / red / orange | – rail / + rail / **D10** |
| Laser: – / middle / S | – rail / + rail / **D7** |

- Servo wires: **brown = GND, red = +5V, orange = signal.**
- Many breadboards split their power rails in the middle. Keep everything on one half, or bridge
  the halves.
- The onboard **L** LED (D13) lights when the target is locked.

## Setup (about 5 minutes)

**1. Upload the firmware**

1. Install [Arduino IDE 2](https://www.arduino.cc/en/software).
2. Open `firmware/hw_test/hw_test.ino`, choose **Tools → Board → Arduino Uno** and your port, and upload.
3. Open the Serial Monitor (115200 baud). It blinks the L LED, pulses the laser, and sweeps both
   servos. If that works, your wiring is right.
4. Open `firmware/pan_tilt/pan_tilt.ino` and upload it.
5. **Close the Serial Monitor.** Only one program can use the port at a time.

**2. Run the app** (Python 3.10 or newer)

Easiest: download the zip from [Releases](https://github.com/MetehanDemirel/peekaboo/releases/latest), unzip it, and double-click **`start.bat`**. It installs what is missing and starts the app. Or from a terminal:

```
git clone https://github.com/MetehanDemirel/peekaboo.git
cd peekaboo
pip install -r requirements.txt
python run.py
```

The app finds the board's port by itself and connects.

**3. Calibrate once**

1. **Camera tab:** pick your webcam, choose 640×480, and press Apply.
2. **Control tab:** jog with the arrow keys and check that nothing hits the bracket.
3. **Calibrate → Limits:** jog to each end and to the middle, and press min / center / max for pan and tilt.
4. **Calibrate → Auto calibration:** point at a detailed, still scene and press Run.
   This measures the field of view and figures out which way each servo turns.
5. **Calibrate → Laser aim point** (if you have a laser): point at a wall 1–3 m away and press Find dot.

**4. Track**

Pick a mode (keys **1–4**), then press **F** to follow. In Target mode, drag a box around something
on the video.

## Controls

| Key | Action |
|---|---|
| **1 / 2 / 3 / 4** | Motion / Target / Color / Face mode (0 = off) |
| **F** | Follow on/off |
| **Arrows** | Jog the mount |
| **C** | Center |
| **T** | Next target |
| **G** | Patrol on/off |
| **Ctrl+L** | Arm/disarm laser |
| **Esc** | Safe: stop following, laser off |

On the video: click to aim, drag to pick a target, right-click to clear. Every key can be changed in
the **Keys** tab.

## How it works

```
Webcam ─► vision.py ─► control.py ─► serial_link.py ══USB══► Arduino ─► servos + laser
          finds the     decides where    sends lines like
          target        to point         "P97 T84 L1 Z1 E1"
```

- **The PC thinks; the Arduino moves.** Each line sets pan (`P`), tilt (`T`), lock LED (`L`),
  laser (`Z`) and tilt enable (`E`). The board replies with `POS ...`.
- **Smooth motion:** the firmware steps each servo at most 2° every 10 ms toward its target.
- **Lag correction:** the app models that same 200°/s speed, so it knows where the camera
  really pointed when each frame was taken. This stops it from overshooting.
- **Safety:** the laser fires only while locked *and* armed, never in Face mode. The firmware
  turns it off if the PC goes silent for 1.5 s.

| File | What it does |
|---|---|
| `firmware/pan_tilt/pan_tilt.ino` | Arduino firmware |
| `firmware/hw_test/hw_test.ino` | Wiring test, no PC app needed |
| `tracker/vision.py` | Motion / target / color / face detection and tracking |
| `tracker/control.py` | Follow loop, lock logic, lost-target handling |
| `tracker/calibration.py` | Auto field-of-view and laser aim point |
| `tracker/app.py`, `hud.py`, `theme.py` | Window, video overlay, styling |
| `tracker/i18n.py` | English / Turkish UI text |
| `tools/make_demo.py` | Renders the demo GIF and screenshots |

## Troubleshooting

| Problem | Fix |
|---|---|
| **"Cannot configure port… device not functioning"** (any COM number) | Windows installed the 2023 CH340 driver (3.8.2023.x), which refuses many clone chips. In Device Manager → USB-SERIAL CH340 → Driver, roll back to **3.5.2019.1**, or uninstall the 2023 driver package, then re-plug. |
| **Upload fails: "programmer is not responding"** | Close the Serial Monitor and the app. Unplug the servos' 5V wire while uploading. Still failing? Choose **Arduino Nano → ATmega328P (Old Bootloader)**. |
| **Board resets or disconnects when the servos move** | The servos pull too much power. Add a 470–1000 µF capacitor across + and –, use a 7–12 V adapter, or power the servos from a separate 5 V supply with grounds joined. |
| **A servo buzzes but does not move** | It is stalling: the camera is too heavy, the horn is not centered at 90°, or the power is too weak. Test it without the camera first. |
| **The mount swings past the target** | Advanced → Tracking: lower Gain, or raise Camera latency a little. |
| **Wrong direction** | Run Auto calibration, or flip Invert pan / tilt under Advanced → Calibrate. |
| **"No READY from board"** | The firmware is not uploaded, or the wrong port is selected. |

## Laser safety

Never point the laser at eyes, people or animals. Untick **Fire automatically on lock** (Tracking tab)
whenever people are in front of the mount. Face mode always blocks the laser.

## Contributors

Built by two people, with the work split equally:

| | |
|---|---|
| [**Metehan Demirel**](https://github.com/MetehanDemirel) | 50%: hardware build and wiring, firmware, servo/laser testing, tracking app |
| [**Samet Baldan**](https://github.com/Sametbaldan) | 50%: hardware build and wiring, firmware, servo/laser testing, tracking app |

## License

[MIT](LICENSE)
