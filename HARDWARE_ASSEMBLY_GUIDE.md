# 🎃 ChatterPi Complete Hardware Assembly Guide

## Table of Contents
1. [Complete Parts List](#complete-parts-list)
2. [Platform Selection](#platform-selection)
3. [Jetson Orin Nano Setup](#jetson-orin-nano-setup)
4. [Raspberry Pi 5 Setup](#raspberry-pi-5-setup)
5. [Power Distribution](#power-distribution)
6. [Cooling System](#cooling-system)
7. [Physical Assembly](#physical-assembly)
8. [Testing & Validation](#testing--validation)

---

## Complete Parts List

### Core Computing Platform (Choose One)
#### Option A: NVIDIA Jetson Orin Nano
- **Jetson Orin Nano 8GB Developer Kit** (Part #: 945-13730-0000-000)
- **NVMe M.2 SSD** (256GB minimum, recommended: Samsung 970 EVO Plus)
- **SD Card** (32GB minimum, Class 10, for boot loader)
- **Power Supply** (19V, 5A minimum, barrel jack 5.5mm x 2.1mm)

#### Option B: Raspberry Pi 5
- **Raspberry Pi 5 Model B (8GB RAM)** (SC1112)
- **Official Raspberry Pi 5 Power Supply** (27W USB-C PD)
- **SD Card** (64GB minimum, Class 10 A2)
- **M.2 HAT+** (optional, for NVMe storage)
- **Active Cooler** (Official Pi 5 cooler or Argon NEO 5)

### Servo Control System
- **PCA9685 16-Channel PWM Servo Driver** (Adafruit #815)
- **Servo Motors:**
  - **Jaw Servo** (1x): MG90S Metal Gear Micro Servo
  - **Head Pan Servo** (1x): DS3218 20kg High Torque (180°)
  - **Head Tilt Servo** (1x): DS3218 20kg High Torque (180°)
  - **Eye Movement Servos** (4x): SG90 Micro Servos
  - **Eyelid Servos** (2x): SG90 Micro Servos
  - **Eyebrow Servos** (2x): SG90 Micro Servos (optional)

### Vision System
- **Intel RealSense D435i Depth Camera** (82635D435IDK5P)
  - USB 3.0 Type-C to Type-A Cable (included)
- **ESP32-CAM Module** (optional, for wide-angle coverage)
  - ESP32-CAM-MB Programmer Board
  - OV2640 Camera Module (included)
  - External Antenna (for better WiFi range)

### Display System (Eyes)
#### For Jetson (240x240 IPS):
- **2x Waveshare 1.3" IPS LCD Display** (240x240, ST7789)
- **SPI Cable Set** (7-pin dupont cables)

#### For Raspberry Pi (128x128 OLED):
- **2x Waveshare 1.5" OLED Display** (128x128, SSD1351)
- **SPI Cable Set** (7-pin dupont cables)

### Audio System
- **USB Audio Adapter** (Sabrent AU-MMSA or similar)
- **Electret Microphone** with 3.5mm jack
- **Powered Speaker** (minimum 5W, 3.5mm input)
- **Audio Cables** (3.5mm male-to-male)

### Power Distribution
- **12V 10A Power Supply** (Mean Well LRS-150-12)
- **DC-DC Buck Converters:**
  - **5V 5A Converter** (LM2596S) for servos
  - **5V 3A Converter** (MP1584EN) for electronics
  - **19V Boost Converter** (XL6009) for Jetson only
- **Power Distribution Board** (custom or breadboard)
- **Terminal Blocks** (2-pin and 3-pin)
- **Fuse Holder with 10A Fuse**
- **Power Switch** (DPST, 15A rated)

### Cooling System
- **40mm Fans** (2x): Noctua NF-A4x10 FLX (quiet operation)
- **60mm Fan** (1x): Noctua NF-A6x25 FLX (main exhaust)
- **Heat Sinks:**
  - Jetson: Pre-installed heatsink + additional 40mm fan
  - RPi5: Official Active Cooler or Argon NEO 5
  - PCA9685: Small aluminum heatsinks (14x14x7mm)
- **Fan Speed Controller** (optional): PWM fan controller

### Wiring & Connectors
- **Dupont Jumper Wires:**
  - Female-to-Female (40-pin ribbon)
  - Male-to-Female (40-pin ribbon)
  - Male-to-Male (40-pin ribbon)
- **I2C Cables:** Qwiic/STEMMA QT cables (4-pin JST)
- **SPI Cables:** 7-pin dupont cable sets
- **USB Cables:**
  - USB 3.0 Type-C to Type-A (for RealSense)
  - USB 2.0 Type-A to Micro-B (for audio)
- **Power Wiring:**
  - 18 AWG for main power (red/black)
  - 22 AWG for servo power
  - 24 AWG for logic signals

### Mechanical Components
- **Skull/Head Assembly:**
  - 3D printed or foam skull
  - Servo mounting brackets (3D printed or aluminum)
  - Ball bearings for smooth rotation (608ZZ)
- **Mounting Hardware:**
  - M3 screws and nuts (assorted lengths)
  - M2.5 screws for boards
  - Standoffs (M3, various heights)
  - Cable ties and adhesive mounts
  - Hot glue gun and sticks

### Tools Required
- Soldering iron and solder
- Wire strippers and cutters
- Multimeter
- Screwdriver set (Phillips and flat)
- Allen keys (for servo horns)
- Heat shrink tubing and heat gun
- Label maker or tape for wire labeling

---

## Platform Selection

### Choose Jetson Orin Nano if:
- You want maximum AI performance
- You need CUDA acceleration
- You have 240x240 IPS displays
- Budget allows for premium platform
- You want 8GB RAM and neural processing

### Choose Raspberry Pi 5 if:
- You want lower cost solution
- You're familiar with Raspberry Pi
- You have 128x128 OLED displays
- You want wider community support
- 8GB RAM is sufficient

---

## Jetson Orin Nano Setup

### 1. GPIO Header Pinout (40-pin)
```
                    Jetson Orin Nano 40-Pin Header
    3.3V  (1)  (2)  5V
    SDA.0 (3)  (4)  5V         [I2C Bus 0 - PCA9685]
    SCL.0 (5)  (6)  GND
    GPIO4 (7)  (8)  TXD        [UART TX]
    GND   (9)  (10) RXD        [UART RX]
    GPIO17(11) (12) GPIO18     [Eye Display DC]
    GPIO27(13) (14) GND
    GPIO22(15) (16) GPIO23     [Eye Display Reset]
    3.3V  (17) (18) GPIO24     [Emergency Stop Button]
    MOSI  (19) (20) GND        [SPI0 MOSI - Left Eye]
    MISO  (21) (22) GPIO25     [Activity LED]
    SCLK  (23) (24) CE0        [SPI0 CLK/CS - Left Eye]
    GND   (25) (26) CE1        [SPI0 CS1 - Not Used]
    SDA.1 (27) (28) SCL.1      [I2C Bus 1 - Reserved]
    GPIO5 (29) (30) GND        [Power LED]
    GPIO6 (31) (32) GPIO12     [Start Button]
    GPIO13(33) (34) GND
    GPIO19(35) (36) GPIO16     [Proximity Sensor]
    GPIO26(37) (38) GPIO20     [MOSI - Right Eye]
    GND   (39) (40) GPIO21     [SCLK - Right Eye]
```

### 2. Detailed Wiring Connections

#### I2C Bus (PCA9685 Servo Controller)
```
Jetson Pin 3 (SDA.0) → PCA9685 SDA
Jetson Pin 5 (SCL.0) → PCA9685 SCL
Jetson Pin 1 (3.3V)  → PCA9685 VCC
Jetson Pin 6 (GND)   → PCA9685 GND
```

#### Eye Display Options for Jetson

**Note about Custom Dual-Eyes PCB**: The custom PCB is designed for Raspberry Pi and has limited compatibility with Jetson. See `DUAL_EYES_PCB_GUIDE.md` for adapter options. Direct wiring is recommended for Jetson.

#### SPI Bus 0 (Left Eye Display - 240x240 IPS)
```
Jetson Pin 19 (MOSI)  → Display MOSI/SDA
Jetson Pin 23 (SCLK)  → Display SCLK/SCL
Jetson Pin 24 (CE0)   → Display CS
Jetson Pin 12 (GPIO18)→ Display DC
Jetson Pin 16 (GPIO23)→ Display Reset
Jetson Pin 1 (3.3V)   → Display VCC
Jetson Pin 6 (GND)    → Display GND
```

#### SPI Bus 1 (Right Eye Display - 240x240 IPS)
```
Jetson Pin 38 (GPIO20/MOSI) → Display MOSI/SDA
Jetson Pin 40 (GPIO21/SCLK) → Display SCLK/SCL
Jetson Pin 26 (CE1)         → Display CS
Jetson Pin 12 (GPIO18)      → Display DC (shared)
Jetson Pin 16 (GPIO23)      → Display Reset (shared)
Jetson Pin 1 (3.3V)         → Display VCC
Jetson Pin 6 (GND)          → Display GND

Note: Jetson requires dual SPI buses (SPI0 + SPI1) for two displays.
The custom PCB cannot provide this without modification.
```

#### Control Buttons & LEDs
```
Jetson Pin 18 (GPIO24) → Emergency Stop Button (NO) → GND
Jetson Pin 32 (GPIO12) → Start Button (NO) → GND
Jetson Pin 25 (GPIO25) → Activity LED (+) → 220Ω → GND
Jetson Pin 30 (GPIO5)  → Power LED (+) → 220Ω → GND
Jetson Pin 36 (GPIO16) → Proximity Sensor Signal
```

#### RealSense D435i Connection
```
USB 3.0 Type-C Port → RealSense D435i (via included cable)
Note: Use USB 3.0 for full framerate depth streaming
```

### 3. PCA9685 Servo Connections
```
Channel 0  → Jaw Servo (Orange=Signal, Red=5V, Brown=GND)
Channel 1  → Head Pan Servo (DS3218)
Channel 2  → Head Tilt Servo (DS3218)
Channel 3  → Left Eye Horizontal (SG90)
Channel 4  → Left Eye Vertical (SG90)
Channel 5  → Right Eye Horizontal (SG90)
Channel 6  → Right Eye Vertical (SG90)
Channel 7  → Left Eyelid (SG90)
Channel 8  → Right Eyelid (SG90)
Channel 9  → Left Eyebrow (SG90) - optional
Channel 10 → Right Eyebrow (SG90) - optional
```

### 4. Power Wiring for Jetson
```
12V 10A PSU → Fuse (10A) → Power Switch → Distribution

From Distribution:
├── 19V Boost (XL6009) → Jetson Barrel Jack
├── 5V 5A Buck (LM2596S) → PCA9685 V+ Terminal
├── 5V 3A Buck (MP1584EN) → USB Hub Power
└── 12V Direct → Fans
```

---

## Raspberry Pi 5 Setup

### 1. GPIO Header Pinout (40-pin)
```
                    Raspberry Pi 5 40-Pin Header (BCM Mode)
    3.3V  (1)  (2)  5V
    SDA1  (3)  (4)  5V         [I2C-1 - PCA9685]
    SCL1  (5)  (6)  GND
    GPIO4 (7)  (8)  TXD0       [UART TX]
    GND   (9)  (10) RXD0       [UART RX]
    GPIO17(11) (12) GPIO18     [Power LED | Eye DC]
    GPIO27(13) (14) GND        [Activity LED]
    GPIO22(15) (16) GPIO23     [Start Button | Eye Reset]
    3.3V  (17) (18) GPIO24     [Emergency Stop]
    MOSI0 (19) (20) GND        [SPI0 - Left Eye]
    MISO0 (21) (22) GPIO25     [Status LED]
    SCLK0 (23) (24) CE0        [SPI0 - Left Eye CS]
    GND   (25) (26) CE1        [SPI0 - Right Eye CS]
    ID_SD (27) (28) ID_SC      [Reserved for HAT]
    GPIO5 (29) (30) GND        [Display DC Pin]
    GPIO6 (31) (32) GPIO12     [Display Reset Pin]
    GPIO13(33) (34) GND
    GPIO19(35) (36) GPIO16     [Proximity Sensor]
    GPIO26(37) (38) GPIO20     [MOSI1 - Not on Pi5]
    GND   (39) (40) GPIO21     [SCLK1 - Not on Pi5]
```

### 2. Detailed Wiring Connections

#### I2C Bus 1 (PCA9685 Servo Controller)
```
Pi Pin 3 (GPIO2/SDA1) → PCA9685 SDA
Pi Pin 5 (GPIO3/SCL1) → PCA9685 SCL
Pi Pin 1 (3.3V)       → PCA9685 VCC
Pi Pin 6 (GND)        → PCA9685 GND
```

#### SPI Bus 0 (Both Eye Displays - 128x128 OLED)

**Option 1: Using Custom Dual-Eyes PCB (RECOMMENDED)**

The custom dual-eyes PCB provides a clean, single-board solution for both OLED displays:

```
Custom Dual-Eyes PCB Features:
├── Designed specifically for Pi Eyes project
├── Dual SPI interfaces with shared MOSI/SCLK
├── Individual chip select (CS) for each eye
├── Built-in pull-up resistors on control lines
├── Power filtering capacitors for stable operation
├── Simplified 40-pin header connection
└── CE2 routing optimization (as noted in fbx2.c)

PCB to Raspberry Pi Connection (Direct Header Mount):
┌──────────────────────────────────────────┐
│        Custom Dual-Eyes Display PCB       │
├──────────────────────────────────────────┤
│ Plugs directly onto Pi GPIO header pins:  │
│                                           │
│ Pin 1:  3.3V Power Supply                │
│ Pin 6:  Ground                           │
│ Pin 19: SPI0 MOSI (both displays)        │
│ Pin 23: SPI0 SCLK (both displays)        │
│ Pin 24: CE0 (Left Eye CS)                │
│ Pin 26: CE1 (Right Eye CS)               │
│ Pin 29: GPIO5 (DC for both)              │
│ Pin 31: GPIO6 (RST for both)             │
└──────────────────────────────────────────┘

Display Connection to PCB:
├── J1: Left Eye OLED (7-pin connector)
├── J2: Right Eye OLED (7-pin connector)
└── Both use standard SSD1351 pinout

Software Configuration for PCB:
- DC Pin: GPIO5 (BCM numbering)
- RST Pin: GPIO6 (BCM numbering)
- Left Eye: /dev/spidev0.0
- Right Eye: /dev/spidev0.1
```

**Option 2: Direct Wiring (Without PCB)**
```
Left Eye (SSD1351):
Pi Pin 19 (GPIO10/MOSI) → Display DIN/MOSI
Pi Pin 23 (GPIO11/SCLK) → Display CLK/SCLK
Pi Pin 24 (GPIO8/CE0)   → Display CS
Pi Pin 29 (GPIO5)       → Display DC
Pi Pin 31 (GPIO6)       → Display RST
Pi Pin 1 (3.3V)         → Display VCC
Pi Pin 6 (GND)          → Display GND

Right Eye (SSD1351):
Pi Pin 19 (GPIO10/MOSI) → Display DIN/MOSI (shared)
Pi Pin 23 (GPIO11/SCLK) → Display CLK/SCLK (shared)
Pi Pin 26 (GPIO7/CE1)   → Display CS
Pi Pin 29 (GPIO5)       → Display DC (shared)
Pi Pin 31 (GPIO6)       → Display RST (shared)
Pi Pin 1 (3.3V)         → Display VCC
Pi Pin 6 (GND)          → Display GND
```

#### Control Buttons & LEDs (BCM Pin Numbers)
```
Pi Pin 11 (GPIO17) → Power LED (+) → 220Ω → GND
Pi Pin 13 (GPIO27) → Activity LED (+) → 220Ω → GND
Pi Pin 15 (GPIO22) → Start Button (NO) → GND
Pi Pin 18 (GPIO24) → Emergency Stop Button (NO) → GND
Pi Pin 36 (GPIO16) → Proximity Sensor Signal
```

#### RealSense D435i Connection
```
USB 3.0 Port (Blue) → RealSense D435i
Note: Use USB 3.0 ports for full performance
```

### 3. Power Wiring for Raspberry Pi 5
```
12V 10A PSU → Fuse (10A) → Power Switch → Distribution

From Distribution:
├── USB-C PD (27W Official) → Pi 5 Power
├── 5V 5A Buck (LM2596S) → PCA9685 V+ Terminal
├── 5V 3A Buck (MP1584EN) → USB Hub (if needed)
└── 12V Direct → Fans
```

---

## Power Distribution

### Main Power System Design
```
┌─────────────────┐
│  12V 10A PSU    │
│  (120W Total)   │
└────────┬────────┘
         │
    [10A Fuse]
         │
    [Power Switch]
         │
    ┌────┴────┐
    │Terminal │
    │ Block   │
    └────┬────┘
         │
    ┌────┴─────────────────────────────┐
    │                                   │
    ├──[19V Boost]──→ Jetson (95W)     │
    │   XL6009                         │
    │                                   │
    ├──[5V 5A Buck]──→ Servos (25W)    │
    │   LM2596S                        │
    │   → PCA9685 V+ Terminal          │
    │                                   │
    ├──[5V 3A Buck]──→ Electronics     │
    │   MP1584EN                       │
    │   → Displays, ESP32, USB         │
    │                                   │
    └──[12V Direct]──→ Fans (3W)       │
        → 3x Cooling Fans              │
```

### Power Budget Calculation
```
Component               Current Draw    Power
─────────────────────────────────────────────
Jetson Orin Nano        5A @ 19V       95W
OR Raspberry Pi 5       5A @ 5V        25W

Servos (peak):
- DS3218 (x2)          2A @ 5V ea      20W
- SG90/MG90S (x7)      0.5A @ 5V ea    17.5W

Displays:
- IPS 240x240 (x2)     150mA @ 3.3V ea 1W
OR OLED 128x128 (x2)   100mA @ 3.3V ea 0.7W

RealSense D435i        700mA @ 5V      3.5W
ESP32-CAM              300mA @ 5V      1.5W
Fans (x3)              100mA @ 12V ea  3.6W
LEDs & Misc            200mA @ 5V      1W
─────────────────────────────────────────────
Total (Jetson):        ~120W peak, 80W typical
Total (RPi5):          ~75W peak, 50W typical
```

### Servo Power Distribution
```
PCA9685 V+ Terminal Block
├── RED: +5V from LM2596S (5A max)
├── BLACK: GND (common ground)
└── Connect thick wires (18-20 AWG)

Individual Servo Connections:
├── Orange/Yellow: Signal (from PCA9685 channel)
├── Red: +5V (from V+ terminal)
└── Brown/Black: GND (from GND terminal)

IMPORTANT: DS3218 servos can draw 2.5A stall current
Use separate 5V rail or current limiting
```

---

## Cooling System

### Thermal Zones & Fan Placement

#### Zone 1: Main Processor
```
Jetson Orin Nano:
├── Pre-installed heatsink (keep)
├── Add 40mm fan on top (Noctua NF-A4x10)
├── Direction: Exhaust (blowing up)
└── Target temp: <70°C under load

Raspberry Pi 5:
├── Official Active Cooler OR
├── Argon NEO 5 case with fan
└── Target temp: <60°C under load
```

#### Zone 2: Power Electronics
```
Location: Near buck converters
├── 40mm fan (Noctua NF-A4x10)
├── Direction: Cross-flow
├── Heatsinks on:
│   ├── LM2596S modules
│   ├── XL6009 boost converter
│   └── PCA9685 chip
└── Target: <50°C on heatsinks
```

#### Zone 3: Main Exhaust
```
Location: Top/rear of enclosure
├── 60mm fan (Noctua NF-A6x25)
├── Direction: Exhaust
├── Wire mesh or filter
└── Creates negative pressure
```

### Fan Control Circuit
```
12V → Fan Controller → Fans
      │
      ├── PWM Control (optional)
      ├── Temperature sensor
      └── Manual speed adjust

Simple Setup (always-on):
12V → Fans (parallel connection)
```

### Airflow Design
```
    [EXHAUST 60mm]
          ↑
    ┌─────────────┐
    │   Hot Air   │
    │     ↑       │
    │ ┌─────────┐ │
    │ │Processor│ │← 40mm fan
    │ └─────────┘ │
    │             │
    │ ┌─────────┐ │
    │ │ Servos  │ │← Cross-flow
    │ └─────────┘ │
    │     ↑       │
    │  Cool Air   │
    └─────────────┘
    [INTAKE VENTS]
```

---

## Physical Assembly

### Step 1: Prepare the Skull/Enclosure
```
1. Drill/cut holes for:
   - Display mounting (eyes)
   - Camera mount (forehead/nose)
   - Servo mounting points
   - Cable routing
   - Ventilation

2. Install servo brackets:
   - Pan servo at neck base
   - Tilt servo behind jaw
   - Eye servos in eye sockets

3. Mount displays:
   - Secure with hot glue or brackets
   - Route cables through skull
   - Test fit before final mounting
```

### Step 2: Mount Main Electronics
```
1. Create mounting plate (acrylic/wood)

2. Mount in this order:
   a. Power distribution board
   b. Main processor (Jetson/Pi)
   c. PCA9685 servo controller
   d. Buck/boost converters
   e. Terminal blocks

3. Use standoffs for:
   - 10mm for main boards
   - 5mm for converters
   - Ensure airflow underneath
```

### Step 3: Wire Management
```
1. Label ALL wires before connecting:
   - Use label maker or tape
   - Color code by function

2. Bundle cables by type:
   - Power (red/black)
   - I2C (blue/yellow)
   - SPI (green/white)
   - Servo (orange)

3. Route through cable channels:
   - Keep power separate from signals
   - Avoid sharp bends
   - Leave service loops
```

### Step 4: Connect Components (Order Matters!)
```
1. Power wiring (with switch OFF):
   - Main PSU to distribution
   - Buck/boost converters
   - Fuse installation

2. Logic connections:
   - I2C bus (PCA9685)
   - SPI buses (displays)
   - GPIO (buttons, LEDs)

3. Servos (one at a time):
   - Connect signal wires
   - Connect power wires
   - Test each servo

4. USB devices:
   - RealSense camera
   - Audio adapter

5. Network (if using ESP32):
   - Program ESP32-CAM
   - Connect to WiFi
```

### Step 5: Pre-Power Checklist
```
□ All grounds connected together
□ No shorts between power rails (test with multimeter)
□ Fuse installed correctly
□ Power switch in OFF position
□ Servo positions centered
□ Display cables secure
□ USB devices connected
□ SD card inserted (if applicable)
□ Cooling fans connected
□ Emergency stop button accessible
```

---

## Testing & Validation

### Initial Power-On Sequence
```
1. With everything connected:
   - Set multimeter to voltage mode
   - Power ON
   - Verify voltages:
     * 19V at Jetson barrel (if using)
     * 5V at PCA9685 V+
     * 5V at USB devices
     * 3.3V at displays
     * 12V at fans

2. Check thermals:
   - All fans spinning
   - Air flowing correctly
   - No components hot to touch
```

### Software Configuration Verification
```bash
# 1. Check I2C devices
sudo i2cdetect -y 1
# Should show:
#   0x40 = PCA9685
#   0x3C = Left OLED (if using)
#   0x3D = Right OLED (if using)

# 2. Check SPI devices
ls /dev/spi*
# Should show: /dev/spidev0.0, /dev/spidev0.1

# 3. Check USB devices
lsusb
# Should show Intel RealSense

# 4. Test servo movement
python3 -c "
from board import SCL, SDA
import busio
from adafruit_pca9685 import PCA9685
i2c = busio.I2C(SCL, SDA)
pca = PCA9685(i2c)
pca.frequency = 50
# Move channel 0 (jaw)
pca.channels[0].duty_cycle = 0x1000  # ~25%
"

# 5. Test displays
python3 /Users/StephenVorwerk/ChatterPi/scripts/test_hardware.py
```

### Configuration File Updates
```python
# Update /Users/StephenVorwerk/ChatterPi/chatterpi_ai/config/hardware_config.py

# For Jetson:
PLATFORM = "jetson"
I2C_BUS = 0  # Jetson uses bus 0
SPI_BUS_LEFT = (0, 0)  # /dev/spidev0.0
SPI_BUS_RIGHT = (1, 0)  # /dev/spidev1.0
DISPLAY_DC_PIN = 18
DISPLAY_RESET_PIN = 23

# For Raspberry Pi 5:
PLATFORM = "raspberry"
I2C_BUS = 1  # Pi uses bus 1
SPI_BUS_LEFT = (0, 0)  # /dev/spidev0.0
SPI_BUS_RIGHT = (0, 1)  # /dev/spidev0.1
DISPLAY_DC_PIN = 5
DISPLAY_RESET_PIN = 6

# Servo channel mappings (same for both):
SERVO_CHANNELS = {
    'jaw': 0,
    'pan': 1,
    'tilt': 2,
    'left_eye_x': 3,
    'left_eye_y': 4,
    'right_eye_x': 5,
    'right_eye_y': 6,
    'left_eyelid': 7,
    'right_eyelid': 8,
}

# GPIO pins (BCM numbering):
GPIO_PINS = {
    'power_led': 17,
    'activity_led': 27,
    'start_button': 22,
    'stop_button': 24,
    'proximity': 16,
}
```

### Final System Test
```bash
# Run complete system test
cd /Users/StephenVorwerk/ChatterPi
python3 -m pytest tests/test_system_integration.py -v

# Start the system
python3 -m chatterpi_ai.core.orchestrator_v2

# Monitor logs
tail -f /var/log/chatterpi/system.log
```

---

## Troubleshooting Guide

### Common Issues & Solutions

#### Servos Not Moving
```
1. Check PCA9685 power:
   - V+ terminal has 5V
   - OE pin is pulled LOW (enabled)

2. Verify I2C:
   sudo i2cdetect -y 1
   - Should show 0x40

3. Check servo power:
   - Red wire has 5V
   - Servo not mechanically bound
```

#### Displays Not Working
```
1. Check SPI connections:
   - All 7 wires connected
   - CS pulled LOW when active

2. Verify GPIO pins:
   - DC and Reset pins correct
   - 3.3V power present

3. Test with simple script:
   python3 tests/test_display.py
```

#### RealSense Not Detected
```
1. Check USB 3.0:
   - Blue USB port
   - Cable fully inserted

2. Install firmware:
   sudo apt install librealsense2-dkms
   sudo apt install librealsense2-utils

3. Test with:
   realsense-viewer
```

#### System Overheating
```
1. Check fans:
   - All fans spinning
   - Correct direction
   - No obstructions

2. Verify heatsinks:
   - Properly attached
   - Thermal paste applied

3. Reduce load:
   - Lower servo speed
   - Reduce display FPS
```

#### Power Issues
```
1. Check fuse:
   - Not blown
   - Correct rating (10A)

2. Measure voltages:
   - PSU output: 12V
   - Buck outputs: 5V
   - Boost output: 19V (Jetson)

3. Check current draw:
   - Use clamp meter
   - Should be <10A total
```

---

## Safety Warnings

⚠️ **IMPORTANT SAFETY GUIDELINES** ⚠️

1. **Always disconnect power before making changes**
2. **Use proper gauge wire for current loads**
3. **Include fuse protection on main power**
4. **Ensure proper grounding of all components**
5. **Keep liquids away from electronics**
6. **Don't exceed servo voltage ratings (5V)**
7. **Monitor temperatures during first runs**
8. **Have emergency stop button accessible**
9. **Use insulated tools when working with power**
10. **Test with current-limited supply first**

---

## Final Notes

### Best Practices
- Test each subsystem independently before integration
- Keep detailed notes of any pin changes
- Take photos during assembly for reference
- Use version control for configuration files
- Create backups before major changes

### Performance Tips
- Run displays at 30 FPS to reduce load
- Use hardware PWM for servos when possible
- Enable GPU acceleration on Jetson
- Optimize vision processing resolution
- Use event-driven architecture

### Maintenance
- Clean dust filters monthly
- Check wire connections quarterly
- Reapply thermal paste annually
- Keep firmware updated
- Monitor log files for errors

---

## Support Resources

- **Hardware Issues**: Check connections with multimeter
- **Software Issues**: Review logs in `/var/log/chatterpi/`
- **Community**: Raspberry Pi forums, NVIDIA Developer forums
- **Documentation**: `/Users/StephenVorwerk/ChatterPi/docs/`

---

This completes the comprehensive hardware assembly guide for ChatterPi. Follow each section carefully, test incrementally, and enjoy your AI-powered animatronic creation! 🎃