# ChatterPi Custom Dual-Eyes Display PCB Guide

## 📋 Overview

The custom dual-eyes PCB is a specialized interface board designed for the ChatterPi Pi Eyes project. It simplifies the connection of dual OLED/TFT displays to a Raspberry Pi or (with modifications) a Jetson Nano.

---

## 🎯 PCB Features

### Hardware Design
- **Dual SPI Interface**: Manages two independent displays via single PCB
- **Shared Control Lines**: DC and RST pins shared between displays
- **Individual Chip Select**: Separate CS pins for each eye
- **Power Management**: Onboard filtering capacitors and voltage regulation
- **Protection Circuits**: Pull-up resistors and ESD protection
- **40-Pin Header**: Direct mount to Raspberry Pi GPIO header
- **Compact Design**: Fits within skull enclosure constraints

### Electrical Specifications
```
Operating Voltage: 3.3V logic, 5V tolerant inputs
Current Draw: <20mA (logic only, displays powered separately)
SPI Speed: Up to 80MHz (OLED), 32MHz (TFT)
Signal Integrity: Controlled impedance traces for high-speed SPI
```

---

## 🔌 Raspberry Pi Integration

### Direct Header Mount Installation

The PCB is designed to plug directly onto the Raspberry Pi's 40-pin GPIO header:

```
Installation Steps:
1. Power off Raspberry Pi completely
2. Align PCB with GPIO header (pins 1-26 used)
3. Gently press down until fully seated
4. Secure with standoffs if provided
5. Connect OLED displays to J1 and J2 connectors
```

### Pin Mapping (Raspberry Pi)

| PCB Function | Pi GPIO | Pi Pin | Signal Type |
|--------------|---------|--------|-------------|
| 3.3V Power | - | 1 | Power |
| Ground | - | 6, 9, 14, 20, 25 | Ground |
| SPI MOSI | GPIO10 | 19 | SPI Data |
| SPI SCLK | GPIO11 | 23 | SPI Clock |
| CS0 (Left) | GPIO8 | 24 | Chip Select |
| CS1 (Right) | GPIO7 | 26 | Chip Select |
| DC (Both) | GPIO5 | 29 | Data/Command |
| RST (Both) | GPIO6 | 31 | Reset |

### Software Configuration (Raspberry Pi)

```python
# In hardware_config.py
SPI_CONFIG = {
    HardwarePlatform.RASPBERRY_PI: SPIConfig(
        left_eye_bus=(0, 0),   # /dev/spidev0.0
        right_eye_bus=(0, 1),  # /dev/spidev0.1
        speed_hz=32_000_000,   # 32MHz for OLED
    )
}

GPIO_PINS = {
    HardwarePlatform.RASPBERRY_PI: GPIOPins(
        display_dc=5,        # GPIO5 (Pin 29)
        display_reset=6,     # GPIO6 (Pin 31)
        # ... other pins
    )
}
```

### Enable SPI in Raspberry Pi OS

```bash
# Edit /boot/config.txt
sudo nano /boot/config.txt

# Add or uncomment:
dtparam=spi=on
dtoverlay=spi0-2cs  # Enable both CS pins

# Increase SPI buffer size in /boot/cmdline.txt:
spidev.bufsiz=8192

# Reboot
sudo reboot
```

---

## 🚀 Jetson Integration

### ⚠️ Important Compatibility Notes

The custom PCB was designed primarily for Raspberry Pi. Using it with Jetson requires modifications:

**Challenges:**
1. **Different GPIO Numbering**: Jetson uses Tegra GPIO, not BCM
2. **Dual SPI Requirement**: Jetson needs SPI0 and SPI1 for dual displays
3. **Pin Conflicts**: Some PCB pins don't align with Jetson functions
4. **Voltage Levels**: Ensure 3.3V compatibility

### Option 1: Modified PCB Usage (Partial Compatibility)

You can use the PCB for ONE display on Jetson with rewiring:

```
Modified Connection for Jetson (Single Display Only):
PCB Pin → Jetson Pin (via jumper wires)
────────────────────────────────────
Pin 19 → Jetson Pin 19 (SPI0 MOSI)
Pin 23 → Jetson Pin 23 (SPI0 SCLK)
Pin 24 → Jetson Pin 24 (SPI0 CS0)
Pin 29 → Jetson Pin 12 (GPIO18 for DC)
Pin 31 → Jetson Pin 16 (GPIO23 for RST)
Pin 1  → Jetson Pin 1 (3.3V)
Pin 6  → Jetson Pin 6 (GND)

Second display must be wired separately to SPI1
```

### Option 2: Custom Adapter Cable

Create an adapter cable to remap PCB pins to Jetson layout:

```
Adapter Cable Mapping:
PCB Side (Female) → Jetson Side (Male)
───────────────────────────────────────
PCB Pin 19 → Split → Jetson 19 (SPI0 MOSI)
                  └→ Jetson 38 (SPI1 MOSI)
PCB Pin 23 → Split → Jetson 23 (SPI0 SCLK)
                  └→ Jetson 40 (SPI1 SCLK)
PCB Pin 24 → Jetson 24 (SPI0 CS0)
PCB Pin 26 → Jetson 26 (SPI1 CS1)
PCB Pin 29 → Jetson 12 (GPIO18)
PCB Pin 31 → Jetson 16 (GPIO23)
```

### Option 3: Direct Wiring (Recommended for Jetson)

For Jetson, it's recommended to wire displays directly without the PCB:

```
Jetson Direct Display Wiring:
Left Eye (240x240 IPS) on SPI0:
- Jetson Pin 19 → Display MOSI
- Jetson Pin 23 → Display SCLK
- Jetson Pin 24 → Display CS
- Jetson Pin 12 → Display DC
- Jetson Pin 16 → Display RST

Right Eye (240x240 IPS) on SPI1:
- Jetson Pin 38 → Display MOSI
- Jetson Pin 40 → Display SCLK
- Jetson Pin 26 → Display CS
- Jetson Pin 12 → Display DC (shared)
- Jetson Pin 16 → Display RST (shared)
```

### Software Configuration (Jetson)

```python
# In hardware_config.py
SPI_CONFIG = {
    HardwarePlatform.JETSON: SPIConfig(
        left_eye_bus=(0, 0),   # /dev/spidev0.0
        right_eye_bus=(1, 0),  # /dev/spidev1.0 (different bus!)
        speed_hz=80_000_000,   # 80MHz for IPS
    )
}

GPIO_PINS = {
    HardwarePlatform.JETSON: GPIOPins(
        display_dc=18,       # GPIO18 (Pin 12)
        display_reset=23,    # GPIO23 (Pin 16)
        # ... other pins
    )
}
```

---

## 🔧 PCB Assembly & Testing

### Display Connection

Both J1 and J2 connectors use standard 7-pin SSD1351 OLED pinout:

```
Connector Pinout (J1 & J2):
Pin 1: GND (Ground)
Pin 2: VCC (3.3V Power)
Pin 3: SCL (SPI Clock)
Pin 4: SDA (SPI Data/MOSI)
Pin 5: RST (Reset)
Pin 6: DC (Data/Command)
Pin 7: CS (Chip Select)
```

### Testing Procedure

```bash
# 1. Test SPI detection
ls /dev/spi*
# Should show: /dev/spidev0.0 /dev/spidev0.1

# 2. Test with simple Python script
python3 << 'EOF'
import spidev
import time

# Test left eye
spi0 = spidev.SpiDev()
spi0.open(0, 0)
spi0.max_speed_hz = 1000000
print("Left eye SPI: OK")

# Test right eye
spi1 = spidev.SpiDev()
spi1.open(0, 1)
spi1.max_speed_hz = 1000000
print("Right eye SPI: OK")

spi0.close()
spi1.close()
EOF

# 3. Run display test
python3 scripts/test_displays.py
```

---

## 🛠️ Troubleshooting

### Common Issues

| Issue | Cause | Solution |
|-------|-------|----------|
| No display output | SPI not enabled | Enable SPI in /boot/config.txt |
| Only one eye works | CS pin issue | Check solder joints on CS pins |
| Flickering display | Power issue | Add capacitor near display power |
| Garbled output | SPI speed too high | Reduce speed_hz in config |
| PCB doesn't fit | Wrong orientation | Pin 1 marker should align with Pi Pin 1 |

### Diagnostic Commands

```bash
# Check GPIO pin states
gpio readall  # On Raspberry Pi
sudo cat /sys/kernel/debug/gpio  # On Jetson

# Monitor SPI traffic
sudo apt install spi-tools
spidev_test -D /dev/spidev0.0 -v

# Test GPIO control
python3 -c "import RPi.GPIO as GPIO; GPIO.setmode(GPIO.BCM); GPIO.setup(5, GPIO.OUT); GPIO.output(5, 1)"
```

---

## 📐 PCB Specifications

### Physical Dimensions
```
Board Size: 65mm x 30mm
Thickness: 1.6mm
Mounting Holes: 2x M2.5
Connector Height: 8.5mm (with header)
```

### Electrical Characteristics
```
Layer Count: 2-layer PCB
Trace Width: 0.2mm (signal), 0.5mm (power)
Via Size: 0.3mm drill, 0.6mm pad
Copper Weight: 1oz
Surface Finish: HASL or ENIG
```

### Component List
```
- 1x 2x20 Female Header (GPIO connection)
- 2x 7-pin JST-PH Connectors (displays)
- 4x 10kΩ Pull-up Resistors (0603)
- 2x 100nF Bypass Capacitors (0603)
- 1x 10µF Bulk Capacitor (0805)
- Optional: ESD Protection Diodes
```

---

## 🔄 Future Improvements

### Planned PCB Revision 2.0
- [ ] Universal compatibility (Pi + Jetson)
- [ ] Level shifters for 5V displays
- [ ] Onboard 3.3V regulator
- [ ] Activity LEDs for each SPI channel
- [ ] Breakout pins for unused GPIOs
- [ ] Support for larger displays (240x240)

### Alternative Solutions
- **I2C OLED Option**: Simpler wiring but slower refresh
- **HDMI Displays**: Higher quality but more expensive
- **Custom Flex Cable**: Professional solution for production

---

## 📚 References

- Original fbx2.c source: Notes CE2 routing optimization
- Pi Eyes Project: https://github.com/adafruit/Pi_Eyes
- SSD1351 Datasheet: OLED controller specifications
- ST7789 Datasheet: IPS controller specifications
- Raspberry Pi SPI: https://www.raspberrypi.org/documentation/hardware/raspberrypi/spi/
- Jetson GPIO: https://developer.nvidia.com/embedded/learn/jetson-nano-devkit-40-pin-header

---

## ⚠️ Important Notes

1. **Power Consumption**: Each OLED draws ~150mA max. Ensure adequate 3.3V supply.
2. **Static Protection**: Use ESD strap when handling PCB and displays.
3. **Heat Dissipation**: Displays can get warm during operation; ensure ventilation.
4. **Software Compatibility**: PCB assumes fbx2 or Python SPI libraries.
5. **Mechanical Stress**: Secure PCB to prevent flexing during operation.

---

**For PCB design files, schematics, and Gerbers, contact the ChatterPi project maintainers.**