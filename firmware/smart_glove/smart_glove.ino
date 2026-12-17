// Smart glove, Arduino Uno side: reads the back-hand board (revision 7) over I2C and streams it on the USB serial port.
//
// Wiring: the Grove cable of the board on an I2C port of a Grove base shield (switch on 5 V),
// or straight on the Uno: SCL -> A5, SDA -> A4, 5V, GND.
//
// On the bus:
//   0x48  ADS1115 (U1): A0..A3 = index, middle, ring, little finger
//   0x49  ADS1115 (U2): A0 = thumb
//   0x6A  LSM6DSOX (U3): accelerometer and gyroscope
// No library to install: only Wire, which comes with the Arduino core.
//
// Serial output, 115200 baud, text lines:
//   # smart_glove 1 rate=25 flex_uV_per_lsb=125 accel_ug_per_lsb=122 gyro_udps_per_lsb=70000
//   S,<ads48>,<ads49>,<imu>                          which devices answer (1 or 0), at start, every 2 s and on change
//   D,<ms>,<index>,<middle>,<ring>,<little>,<thumb>,<ax>,<ay>,<az>,<gx>,<gy>,<gz>     25 times a second
// All values of a D line are raw signed 16-bit readings; the # line gives their scale.
// A device that does not answer reads 0 and is tried again every second, so the cable can be plugged in afterwards.

#include <Wire.h>

const uint8_t ADS_FINGERS = 0x48;
const uint8_t ADS_THUMB = 0x49;
const uint8_t IMU = 0x6A;

const unsigned long BAUD = 115200;
const unsigned long PERIOD_US = 40000;        // 25 Hz: four conversions of about 7 ms each fit (see ADS_TIMEOUT_US)
const unsigned long RETRY_MS = 1000;
const unsigned long STATUS_MS = 2000;

// ADS1115 registers and configuration
const uint8_t ADS_REG_CONVERSION = 0x00;
const uint8_t ADS_REG_CONFIG = 0x01;
// start one conversion | input AINn against GND | +/-4.096 V (125 uV per LSB) | single shot | 860 SPS | comparator off
const uint16_t ADS_CONFIG = 0x8000 | 0x4000 | 0x0200 | 0x0100 | 0x00E0 | 0x0003;
// The end of a conversion is read from the chip (OS bit of the configuration register), never assumed: the KY053
// modules of the first board convert about 4.5 times slower than the datasheet says (7 ms at the 860 SPS setting,
// measured 2026-12-08), and a fixed 1.4 ms wait read the previous value on every channel.
const unsigned long ADS_TIMEOUT_US = 15000;

// LSM6DSOX registers
const uint8_t IMU_WHO_AM_I = 0x0F;            // reads 0x6C
const uint8_t IMU_CTRL1_XL = 0x10;
const uint8_t IMU_CTRL2_G = 0x11;
const uint8_t IMU_CTRL3_C = 0x12;
const uint8_t IMU_OUTX_L_G = 0x22;            // 6 bytes of gyroscope, then 6 bytes of accelerometer

bool hasFingers = false, hasThumb = false, hasImu = false;
unsigned long nextSample = 0, lastRetry = 0, lastStatus = 0;

bool present(uint8_t addr) {
  Wire.beginTransmission(addr);
  return Wire.endTransmission() == 0;
}

bool writeReg8(uint8_t addr, uint8_t reg, uint8_t value) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool readBytes(uint8_t addr, uint8_t reg, uint8_t *buf, uint8_t n) {
  Wire.beginTransmission(addr);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(addr, n) != n) return false;
  for (uint8_t i = 0; i < n; i++) buf[i] = Wire.read();
  return true;
}

bool adsStart(uint8_t addr, uint8_t channel) {
  uint16_t config = ADS_CONFIG | ((uint16_t)channel << 12);
  Wire.beginTransmission(addr);
  Wire.write(ADS_REG_CONFIG);
  Wire.write((uint8_t)(config >> 8));
  Wire.write((uint8_t)(config & 0xFF));
  return Wire.endTransmission() == 0;
}

// Waits until the conversion started on that chip is finished; false if it never ends or the chip stops answering.
bool adsWait(uint8_t addr, unsigned long t0) {
  uint8_t c[2];
  while (micros() - t0 < ADS_TIMEOUT_US) {
    if (!readBytes(addr, ADS_REG_CONFIG, c, 2)) return false;
    if (c[0] & 0x80) return true;               // OS = 1: no conversion in progress
  }
  return false;
}

bool adsRead(uint8_t addr, int16_t *value) {
  uint8_t b[2];
  if (!readBytes(addr, ADS_REG_CONVERSION, b, 2)) return false;
  *value = (int16_t)(((uint16_t)b[0] << 8) | b[1]);
  return true;
}

bool imuBegin() {
  uint8_t id;
  if (!readBytes(IMU, IMU_WHO_AM_I, &id, 1) || id != 0x6C) return false;
  return writeReg8(IMU, IMU_CTRL3_C, 0x44)       // block data update, register address auto-increment
      && writeReg8(IMU, IMU_CTRL1_XL, 0x48)      // accelerometer 104 Hz, +/-4 g (122 ug per LSB)
      && writeReg8(IMU, IMU_CTRL2_G, 0x4C);      // gyroscope 104 Hz, +/-2000 dps (70 mdps per LSB)
}

void printStatus() {
  Serial.print(F("S,"));
  Serial.print(hasFingers);
  Serial.print(',');
  Serial.print(hasThumb);
  Serial.print(',');
  Serial.println(hasImu);
  lastStatus = millis();
}

void printInfo() {
  Serial.println(F("# smart_glove 1 rate=25 flex_uV_per_lsb=125 accel_ug_per_lsb=122 gyro_udps_per_lsb=70000"));
  printStatus();
}

// Looks for the devices that do not answer yet.
void probe() {
  bool f = hasFingers, t = hasThumb, i = hasImu;
  if (!hasFingers) hasFingers = present(ADS_FINGERS);
  if (!hasThumb) hasThumb = present(ADS_THUMB);
  if (!hasImu) hasImu = imuBegin();
  if (f != hasFingers || t != hasThumb || i != hasImu) printStatus();
  lastRetry = millis();
}

void setup() {
  Serial.begin(BAUD);
  Wire.begin();
  Wire.setClock(100000);                         // 1 m of cable: stay at 100 kHz
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(3000, true);               // an unplugged cable must not hang the loop
#endif
  delay(20);                                     // LSM6DSOX boot time
  probe();
  printInfo();
  nextSample = micros();
}

void loop() {
  if (Serial.available()) {                      // any byte from the host: say again who we are
    while (Serial.available()) Serial.read();
    printInfo();
  }
  if ((long)(micros() - nextSample) < 0) return;
  nextSample += PERIOD_US;
  if ((long)(micros() - nextSample) > (long)PERIOD_US) nextSample = micros();     // late: do not try to catch up

  unsigned long now = millis();
  if (!(hasFingers && hasThumb && hasImu) && now - lastRetry >= RETRY_MS) probe();
  if (now - lastStatus >= STATUS_MS) printStatus();

  // Flex sensors: one conversion per finger; the thumb converts on its own chip while the index does.
  int16_t flex[5] = {0, 0, 0, 0, 0};
  bool okFingers = hasFingers, okThumb = hasThumb;
  for (uint8_t ch = 0; ch < 4; ch++) {
    if (okFingers) okFingers = adsStart(ADS_FINGERS, ch);
    if (ch == 0 && okThumb) okThumb = adsStart(ADS_THUMB, 0);
    if (!okFingers && !(ch == 0 && okThumb)) continue;
    unsigned long t0 = micros();
    if (okFingers) okFingers = adsWait(ADS_FINGERS, t0) && adsRead(ADS_FINGERS, &flex[ch]);
    if (ch == 0 && okThumb) okThumb = adsWait(ADS_THUMB, t0) && adsRead(ADS_THUMB, &flex[4]);
  }

  // IMU: gyroscope then accelerometer, little endian
  int16_t gyro[3] = {0, 0, 0}, accel[3] = {0, 0, 0};
  bool okImu = hasImu;
  if (okImu) {
    uint8_t b[12];
    okImu = readBytes(IMU, IMU_OUTX_L_G, b, 12);
    if (okImu) {
      for (uint8_t k = 0; k < 3; k++) {
        gyro[k] = (int16_t)(((uint16_t)b[2 * k + 1] << 8) | b[2 * k]);
        accel[k] = (int16_t)(((uint16_t)b[2 * k + 7] << 8) | b[2 * k + 6]);
      }
    }
  }

  if (okFingers != hasFingers || okThumb != hasThumb || okImu != hasImu) {       // a device stopped answering
    if (!okFingers) for (uint8_t ch = 0; ch < 4; ch++) flex[ch] = 0;
    if (!okThumb) flex[4] = 0;
    hasFingers = okFingers; hasThumb = okThumb; hasImu = okImu;
    printStatus();
  }

  Serial.print(F("D,"));
  Serial.print(now);
  for (uint8_t k = 0; k < 5; k++) { Serial.print(','); Serial.print(flex[k]); }
  for (uint8_t k = 0; k < 3; k++) { Serial.print(','); Serial.print(accel[k]); }
  for (uint8_t k = 0; k < 3; k++) { Serial.print(','); Serial.print(gyro[k]); }
  Serial.println();
}
