// Angstrom rig firmware for an ESP32 (Arduino core).
//
// Hardware (see docs/HARDWARE.md):
//   GPIO 25 -> logic-level MOSFET gate driving a power resistor clamped to the rod end
//   GPIO 34 -> 10k NTC thermistor divider at sensor 1
//   GPIO 35 -> 10k NTC thermistor divider at sensor 2
//
// Speaks the line protocol documented in src/angstrom_lab/instruments/esp32.py.
// Status: written against the protocol and its tests; not yet run on hardware.

#include <Arduino.h>
#include <math.h>

const int HEATER_PIN = 25;
const int SENSOR1_PIN = 34;
const int SENSOR2_PIN = 35;

// Thermistor divider: 3.3 V -> 10k fixed -> ADC node -> NTC -> GND
const float R_FIXED = 10000.0;
const float R0 = 10000.0;     // NTC resistance at 25 C
const float BETA = 3950.0;    // NTC beta coefficient
const float T0_K = 298.15;
const int OVERSAMPLE = 16;    // averaging per reading to cut ADC noise

float sampleRateHz = 10.0;
float periodS = 120.0;
bool running = false;
unsigned long startMs = 0;
unsigned long lastSampleMs = 0;
String inbox;

float readCelsius(int pin) {
  uint32_t sum = 0;
  for (int i = 0; i < OVERSAMPLE; i++) sum += analogReadMilliVolts(pin);
  float mv = (float)sum / OVERSAMPLE;
  if (mv <= 1.0 || mv >= 3299.0) return NAN;  // open or shorted sensor
  float rNtc = R_FIXED * mv / (3300.0 - mv);
  float invT = 1.0 / T0_K + log(rNtc / R0) / BETA;
  return 1.0 / invT - 273.15;
}

void handle(const String& line) {
  if (line.startsWith("RATE ")) {
    float v = line.substring(5).toFloat();
    if (v <= 0 || v > 100) { Serial.println("ERR rate out of range"); return; }
    sampleRateHz = v;
  } else if (line.startsWith("PERIOD ")) {
    float v = line.substring(7).toFloat();
    if (v < 1 || v > 3600) { Serial.println("ERR period out of range"); return; }
    periodS = v;
  } else if (line == "START") {
    running = true;
    startMs = millis();
    lastSampleMs = startMs;
  } else if (line == "STOP") {
    running = false;
    digitalWrite(HEATER_PIN, LOW);
  } else {
    Serial.print("ERR unknown command ");
    Serial.println(line);
    return;
  }
  Serial.print("OK ");
  Serial.println(line);
}

void setup() {
  Serial.begin(115200);
  pinMode(HEATER_PIN, OUTPUT);
  digitalWrite(HEATER_PIN, LOW);
  analogReadResolution(12);
}

void loop() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') { inbox.trim(); if (inbox.length()) handle(inbox); inbox = ""; }
    else inbox += c;
  }
  if (!running) return;

  unsigned long now = millis();
  unsigned long elapsed = now - startMs;
  // Square wave: heater on for the first half of each period.
  unsigned long periodMs = (unsigned long)(periodS * 1000.0);
  int heater = (elapsed % periodMs) < periodMs / 2 ? 1 : 0;
  digitalWrite(HEATER_PIN, heater ? HIGH : LOW);

  unsigned long stepMs = (unsigned long)(1000.0 / sampleRateHz);
  if (now - lastSampleMs >= stepMs) {
    lastSampleMs += stepMs;
    float t1 = readCelsius(SENSOR1_PIN);
    float t2 = readCelsius(SENSOR2_PIN);
    if (isnan(t1) || isnan(t2)) { Serial.println("ERR sensor fault"); return; }
    Serial.printf("D,%lu,%.4f,%.4f,%d\n", elapsed, t1, t2, heater);
  }
}
