# ChatterPi Hardware Quick Reference Card

## 🔌 Critical Connections

### Power Distribution
```
12V PSU (10A) → [Fuse] → [Switch] → Terminal Block
  ├─ 19V Boost → Jetson (Jetson only)
  ├─ 5V/5A Buck → PCA9685 V+ (Servos)
  ├─ 5V/3A Buck → Electronics
  └─ 12V Direct → Fans
```

### I2C Bus (PCA9685 @ 0x40)
| Wire | Jetson | RPi 5 | Connect To |
|------|--------|-------|------------|
| SDA | Pin 3 | Pin 3 | PCA9685 SDA |
| SCL | Pin 5 | Pin 5 | PCA9685 SCL |
| 3.3V | Pin 1 | Pin 1 | PCA9685 VCC |
| GND | Pin 6 | Pin 6 | PCA9685 GND |

### Servo Channels (PCA9685)
| Ch | Servo | Type | Angle Range |
|----|-------|------|-------------|
| 0 | Jaw | MG90S | 0-45° |
| 1 | Pan | DS3218 | 45-135° |
| 2 | Tilt | DS3218 | 60-120° |
| 3 | L Eye X | SG90 | 0-180° |
| 4 | L Eye Y | SG90 | 0-180° |
| 5 | R Eye X | SG90 | 0-180° |
| 6 | R Eye Y | SG90 | 0-180° |
| 7 | L Eyelid | SG90 | 0-90° |
| 8 | R Eyelid | SG90 | 0-90° |

### Display Connections

#### Jetson (240x240 IPS) - Direct Wiring Required
| Signal | GPIO | Pin | Display |
|--------|------|-----|---------|
| MOSI | - | 19 | Left SDA |
| SCLK | - | 23 | Left SCL |
| CS0 | - | 24 | Left CS |
| MOSI | 20 | 38 | Right SDA |
| SCLK | 21 | 40 | Right SCL |
| CS1 | - | 26 | Right CS |
| DC | 18 | 12 | Both DC |
| RST | 23 | 16 | Both RST |
*Note: Custom PCB not directly compatible with Jetson dual SPI*

#### RPi 5 (128x128 OLED) - Custom PCB or Direct
| Signal | GPIO | Pin | Display | PCB Support |
|--------|------|-----|---------|-------------|
| MOSI | 10 | 19 | Both DIN | ✅ PCB J1/J2 |
| SCLK | 11 | 23 | Both CLK | ✅ PCB J1/J2 |
| CE0 | 8 | 24 | Left CS | ✅ PCB→J1 |
| CE1 | 7 | 26 | Right CS | ✅ PCB→J2 |
| DC | 5 | 29 | Both DC | ✅ Shared |
| RST | 6 | 31 | Both RST | ✅ Shared |
*Custom Dual-Eyes PCB: Direct header mount, see DUAL_EYES_PCB_GUIDE.md*

### Control GPIOs
| Function | Jetson GPIO/Pin | RPi GPIO/Pin |
|----------|-----------------|--------------|
| Power LED | 5 / Pin 30 | 17 / Pin 11 |
| Activity LED | 25 / Pin 22 | 27 / Pin 13 |
| Start Button | 12 / Pin 32 | 22 / Pin 15 |
| Stop Button | 24 / Pin 18 | 24 / Pin 18 |
| Proximity | 16 / Pin 36 | 16 / Pin 36 |

## 🔧 Pre-Power Checklist
- [ ] Fuse installed (10A)
- [ ] Power switch OFF
- [ ] All grounds connected
- [ ] No shorts (test with multimeter)
- [ ] Servos centered
- [ ] USB devices connected
- [ ] Fans connected
- [ ] SD card inserted

## ⚡ Voltage Check Points
| Point | Expected | Tolerance |
|-------|----------|-----------|
| PSU Output | 12V | ±0.5V |
| PCA9685 V+ | 5V | ±0.25V |
| Display VCC | 3.3V | ±0.1V |
| Jetson Jack | 19V | ±0.5V |
| USB Power | 5V | ±0.25V |

## 🛠️ Test Commands
```bash
# Check I2C devices
sudo i2cdetect -y 1  # RPi
sudo i2cdetect -y 0  # Jetson

# Check SPI
ls /dev/spi*

# Check USB (RealSense)
lsusb | grep Intel

# Test hardware
cd /Users/StephenVorwerk/ChatterPi
python3 scripts/test_hardware_complete.py

# Emergency stop test
python3 -c "import RPi.GPIO as GPIO; GPIO.setmode(GPIO.BCM); GPIO.setup(24, GPIO.IN, pull_up_down=GPIO.PUD_UP); print('Stop:', GPIO.input(24))"
```

## 🚨 Emergency Procedures
1. **Overheating**: Check fans, reduce load
2. **Servo Jitter**: Check power supply, add capacitors
3. **No I2C**: Check pull-ups, bus speed
4. **Display Blank**: Check SPI speed, reset sequence
5. **System Crash**: Check power draw (<10A)

## 📞 Quick Debug
- **Multimeter**: Check all voltages first
- **Oscilloscope**: SPI/I2C signals
- **Logic Analyzer**: Protocol debugging
- **Thermal Camera**: Find hot spots
- **Current Clamp**: Measure power draw

## 🎯 Servo Centering
```python
# Center all servos before mounting
from adafruit_pca9685 import PCA9685
import busio
from board import SCL, SDA

i2c = busio.I2C(SCL, SDA)
pca = PCA9685(i2c)
pca.frequency = 50

# Center position (1.5ms pulse)
for ch in range(9):
    pca.channels[ch].duty_cycle = 0x1FFF
```

---
**Keep this card handy during assembly and testing!**