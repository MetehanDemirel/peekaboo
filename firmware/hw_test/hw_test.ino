// Standalone hardware test for the Peekaboo mount. Does NOT need the PC app.
// Upload, then open Serial Monitor at 115200 baud (line ending: Newline).
//
// On boot it runs a self-test once:
//   1. Onboard L LED (D13) blinks 3x
//   2. Laser (D7) pulses 3x
//   3. Pan servo (D9) sweeps 60 -> 120 -> 90
//   4. Tilt servo (D10) sweeps 70 -> 110 -> 90   (only if TEST_TILT is true)
// Then type commands:
//   p<deg>   move pan     e.g. p45
//   t<deg>   move tilt    e.g. t100   (only if TEST_TILT is true)
//   l        toggle LED
//   z        toggle laser
//   s        sweep pan full range slowly (0 -> 180 -> 90)
//   r        run the self-test again

#include <Servo.h>

const uint8_t PAN_PIN = 9, TILT_PIN = 10, LASER_PIN = 7, LED_PIN = 13;
const bool TEST_TILT = true;  // set false if the top servo is not installed

Servo pan, tilt;
int panPos = 90, tiltPos = 90;
bool led = false, laser = false;

void setLed(bool on)   { led = on;   digitalWrite(LED_PIN, on); }
void setLaser(bool on) { laser = on; digitalWrite(LASER_PIN, on); }

void slew(Servo &s, int &pos, int target, int msPerDeg) {
  target = constrain(target, 0, 180);
  while (pos != target) {
    pos += (target > pos) ? 1 : -1;
    s.write(pos);
    delay(msPerDeg);
  }
}

void selfTest() {
  Serial.println(F("--- SELF TEST ---"));
  Serial.println(F("[1] LED x3"));
  for (int i = 0; i < 3; i++) { setLed(true); delay(250); setLed(false); delay(250); }
  Serial.println(F("[2] LASER x3"));
  for (int i = 0; i < 3; i++) { setLaser(true); delay(250); setLaser(false); delay(250); }
  Serial.println(F("[3] PAN 60 -> 120 -> 90"));
  slew(pan, panPos, 60, 8);
  slew(pan, panPos, 120, 8);
  slew(pan, panPos, 90, 8);
  if (TEST_TILT) {
    Serial.println(F("[4] TILT 70 -> 110 -> 90"));
    slew(tilt, tiltPos, 70, 8);
    slew(tilt, tiltPos, 110, 8);
    slew(tilt, tiltPos, 90, 8);
  } else {
    Serial.println(F("[4] TILT skipped (TEST_TILT = false)"));
  }
  Serial.println(F("--- DONE. Commands: p<deg> t<deg> l z s r ---"));
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  pinMode(LASER_PIN, OUTPUT);
  setLed(false);
  setLaser(false);
  Serial.begin(115200);
  pan.attach(PAN_PIN);
  pan.write(panPos);
  if (TEST_TILT) { tilt.attach(TILT_PIN); tilt.write(tiltPos); }
  delay(500);
  selfTest();
}

void loop() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.length() == 0) return;
  char c = tolower(line[0]);
  int val = line.substring(1).toInt();
  switch (c) {
    case 'p': slew(pan, panPos, val, 5); Serial.print(F("PAN ")); Serial.println(panPos); break;
    case 't':
      if (TEST_TILT) { slew(tilt, tiltPos, val, 5); Serial.print(F("TILT ")); Serial.println(tiltPos); }
      else Serial.println(F("TILT disabled (TEST_TILT = false)"));
      break;
    case 'l': setLed(!led);     Serial.println(led ? F("LED ON") : F("LED OFF")); break;
    case 'z': setLaser(!laser); Serial.println(laser ? F("LASER ON") : F("LASER OFF")); break;
    case 's':
      Serial.println(F("PAN SWEEP 0 -> 180 -> 90"));
      slew(pan, panPos, 0, 10); slew(pan, panPos, 180, 10); slew(pan, panPos, 90, 10);
      Serial.println(F("DONE"));
      break;
    case 'r': selfTest(); break;
    default: Serial.println(F("? commands: p<deg> t<deg> l z s r"));
  }
}
