// Pan/tilt camera mount firmware for Arduino Uno + 2x SG90 + laser.
// The PC sends one command per line over serial (115200 baud):
//   P<deg>     set pan  target (bottom servo), e.g. P90
//   T<deg>     set tilt target (top servo),    e.g. T45
//   L1 / L0    lock LED (onboard L, D13) on / off
//   Z1 / Z0    laser on / off
//   E1 / E0    tilt servo enabled / disabled (detached, for a broken/missing servo)
//   C          center both servos
//   ?          report current state
// Several commands may share a line: "P100 T60 L1 Z0"
// Replies: "READY" on boot, "POS <pan> <tilt> <led> <laser> <tiltEnabled>" after each line.
// The tilt servo starts DETACHED; the app sends E1 when tilt is enabled in its settings.
//
// FAILSAFE: if no command arrives for WATCHDOG_MS, the laser is switched off
// (the PC app sends a keep-alive several times per second while connected).

#include <Servo.h>

// ---- Wiring ----
const uint8_t PAN_PIN   = 9;   // bottom servo signal
const uint8_t TILT_PIN  = 10;  // top servo signal
const uint8_t LASER_PIN = 7;   // laser module signal (S) pin
const uint8_t LED_PIN   = 13;  // onboard "L" LED = lock indicator

// ---- Safe limits (degrees) ----
const int PAN_MIN = 0,   PAN_MAX = 180, PAN_CENTER = 90;
const int TILT_MIN = 20, TILT_MAX = 160, TILT_CENTER = 90;

const int STEP_DEG = 2;               // max degrees per tick
const unsigned long TICK_MS = 10;     // -> up to 200 deg/s
const unsigned long WATCHDOG_MS = 1500;

Servo panServo, tiltServo;
int panPos = PAN_CENTER, tiltPos = TILT_CENTER;
int panTarget = PAN_CENTER, tiltTarget = TILT_CENTER;
bool ledOn = false, laserOn = false, tiltOn = false;

char lineBuf[48];
uint8_t lineLen = 0;
unsigned long lastTick = 0, lastCmd = 0;

void setLed(bool on) {
  ledOn = on;
  digitalWrite(LED_PIN, on ? HIGH : LOW);
}

void setLaser(bool on) {
  laserOn = on;
  digitalWrite(LASER_PIN, on ? HIGH : LOW);
}

void setTilt(bool on) {
  if (on == tiltOn) return;
  tiltOn = on;
  if (on) {
    tiltServo.attach(TILT_PIN);
    tiltServo.write(tiltPos);
  } else {
    tiltServo.detach();  // no pulses -> servo goes limp, draws ~no current
  }
}

void report() {
  Serial.print(F("POS "));
  Serial.print(panTarget);
  Serial.print(' ');
  Serial.print(tiltTarget);
  Serial.print(' ');
  Serial.print(ledOn ? 1 : 0);
  Serial.print(' ');
  Serial.print(laserOn ? 1 : 0);
  Serial.print(' ');
  Serial.println(tiltOn ? 1 : 0);
}

void handleLine(char *s) {
  lastCmd = millis();
  while (*s) {
    char c = *s++;
    if (c >= 'a' && c <= 'z') c -= 32;
    // NOTE: constrain() is a macro that evaluates its argument several times,
    // so the number must be parsed into a variable first (parsing advances s).
    long v;
    switch (c) {
      case 'P': v = strtol(s, &s, 10); panTarget  = constrain(v, PAN_MIN,  PAN_MAX);  break;
      case 'T': v = strtol(s, &s, 10); tiltTarget = constrain(v, TILT_MIN, TILT_MAX); break;
      case 'L': v = strtol(s, &s, 10); setLed(v != 0); break;
      case 'Z': v = strtol(s, &s, 10); setLaser(v != 0); break;
      case 'E': v = strtol(s, &s, 10); setTilt(v != 0); break;
      case 'C': panTarget = PAN_CENTER; tiltTarget = TILT_CENTER; break;
      default: break;
    }
  }
  report();
}

int stepToward(int pos, int target) {
  if (pos < target) return min(pos + STEP_DEG, target);
  if (pos > target) return max(pos - STEP_DEG, target);
  return pos;
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  pinMode(LASER_PIN, OUTPUT);
  setLed(false);
  setLaser(false);

  panServo.attach(PAN_PIN);
  panServo.write(panPos);

  Serial.begin(115200);
  Serial.println(F("READY"));
  lastCmd = millis();
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (lineLen > 0) {
        lineBuf[lineLen] = '\0';
        handleLine(lineBuf);
        lineLen = 0;
      }
    } else if (lineLen < sizeof(lineBuf) - 1) {
      lineBuf[lineLen++] = c;
    }
  }

  if (laserOn && millis() - lastCmd > WATCHDOG_MS) {
    setLaser(false);  // PC went silent: never leave the laser on unattended
  }

  if (millis() - lastTick >= TICK_MS) {
    lastTick = millis();
    int newPan = stepToward(panPos, panTarget);
    int newTilt = stepToward(tiltPos, tiltTarget);
    if (newPan != panPos)   { panPos = newPan;   panServo.write(panPos); }
    if (newTilt != tiltPos) { tiltPos = newTilt; if (tiltOn) tiltServo.write(tiltPos); }
  }
}
