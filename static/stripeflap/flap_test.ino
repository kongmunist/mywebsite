#include <Wire.h>

const uint8_t DIGIT_ADDR[5] = {0x14, 0x13, 0x12, 0x11, 0x10};

uint8_t sendFlap(uint8_t address, uint8_t target, bool force) {
  Wire.beginTransmission(address);
  Wire.write(0x02);
  Wire.write(target);
  Wire.write(force ? 0x01 : 0x00);
  Wire.write(0x00);
  Wire.write(0x01);
  Wire.write(0x94);
  Wire.write(0x00);
  uint8_t error = Wire.endTransmission();
  delay(50);
  return error;
}

void setup() {
  Serial.begin(115200);
  Wire.begin(6, 7);       // SDA = D4, SCL = D5
  Wire.setClock(50000);  // 50 kHz
  Wire.setTimeOut(25);

  const uint8_t targets[5] = {0x0A, 0x0A, 2, 7, 0};
  for (int i = 0; i < 5; ++i) {
    uint8_t error = sendFlap(DIGIT_ADDR[i], targets[i], true);
    if (error) Serial.printf("Digit %d: I2C error %u\n", i, error);
  }
}

void loop() {}
