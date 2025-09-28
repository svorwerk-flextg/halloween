# Setup Guide

This comprehensive guide walks you through setting up ChatterPi AI on supported hardware platforms.

## Table of Contents
- [Hardware Requirements](#hardware-requirements)
- [Platform-Specific Setup](#platform-specific-setup)
- [Software Installation](#software-installation)
- [Hardware Configuration](#hardware-configuration)
- [Initial Configuration](#initial-configuration)
- [Testing & Validation](#testing--validation)

## Hardware Requirements

### Minimum Requirements
- **Processor**: ARM Cortex-A53 quad-core @ 1.4GHz
- **RAM**: 2GB (4GB recommended)
- **Storage**: 16GB microSD card (32GB recommended)
- **Power**: 5V 3A USB-C power supply
- **OS**: Ubuntu 20.04+ or Raspberry Pi OS (64-bit)

### Recommended Hardware Setup

#### Computing Platform (choose one)
- **NVIDIA Jetson Orin Nano** (Best performance)
- **NVIDIA Jetson Xavier NX** (Good performance)
- **Raspberry Pi 5 8GB** (Good value)
- **Raspberry Pi 4 Model B 4GB** (Budget option)

#### Essential Components
| Component | Model | Purpose | Connection |
|-----------|-------|---------|------------|
| Servo Controller | PCA9685 | 16-channel PWM | I2C (SDA/SCL) |
| Servos | SG90/MG90S | Jaw, pan, tilt | PWM channels 0-2 |
| PIR Sensor | HC-SR501 | Motion detection | GPIO 23 |
| Audio | USB Sound Card | Input/Output | USB |
| Microphone | USB or 3.5mm | Voice input | Audio interface |
| Speaker | Powered 3.5mm | Voice output | Audio interface |

#### Optional Components
| Component | Model | Purpose | Connection |
|-----------|-------|---------|------------|
| Camera | Intel RealSense D435 | 3D vision | USB 3.0 |
| Display | SSD1306 OLED 128x64 | Eye animations | I2C |
| LEDs | WS2812B Strip | Effects | GPIO 18 |
| Emergency Stop | Push button | Safety | GPIO 24 |

### Wiring Diagram

```
Raspberry Pi / Jetson GPIO Layout:

    3.3V  (1) (2)  5V     ← Power for PCA9685
     SDA  (3) (4)  5V     ← I2C Data
     SCL  (5) (6)  GND    ← I2C Clock
  GPIO4  (7) (8)  GPIO14
     GND  (9) (10) GPIO15
 GPIO17 (11) (12) GPIO18  ← LED Strip (optional)
 GPIO27 (13) (14) GND
 GPIO22 (15) (16) GPIO23  ← PIR Sensor
    3.3V (17) (18) GPIO24  ← Emergency Stop
 GPIO10 (19) (20) GND
  GPIO9 (21) (22) GPIO25
 GPIO11 (23) (24) GPIO8
     GND (25) (26) GPIO7
```

#### PCA9685 Connections
```
PCA9685 → Raspberry Pi/Jetson:
- VCC → 5V (pin 2 or 4)
- GND → GND (pin 6, 9, 14, 20, or 25)
- SDA → SDA (pin 3)
- SCL → SCL (pin 5)
- V+ → External 5-6V power supply (+)
- GND → External power supply (-)

Servos → PCA9685:
- Jaw Servo → Channel 0
- Pan Servo → Channel 1
- Tilt Servo → Channel 2
- Additional → Channels 3-15
```

## Platform-Specific Setup

### NVIDIA Jetson Setup

#### 1. Flash JetPack OS
Download and install the latest JetPack:
```bash
# Download NVIDIA SDK Manager
# https://developer.nvidia.com/nvidia-sdk-manager

# Flash JetPack 5.1+ to your Jetson
# Follow NVIDIA's official flashing guide
```

#### 2. Initial System Setup
```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install dependencies
sudo apt install -y \
    python3.11 python3.11-venv python3-pip \
    git curl wget vim \
    build-essential cmake \
    libopenblas-dev liblapack-dev \
    libhdf5-dev libhdf5-serial-dev \
    libatlas-base-dev gfortran \
    libjpeg-dev libpng-dev \
    libavcodec-dev libavformat-dev \
    libswscale-dev libv4l-dev \
    libxvidcore-dev libx264-dev \
    libgtk-3-dev libcanberra-gtk-module \
    python3-dev python3-numpy \
    libportaudio2 portaudio19-dev \
    i2c-tools libi2c-dev

# Enable I2C
sudo usermod -aG i2c $USER
sudo sh -c 'echo "i2c-dev" >> /etc/modules'

# Enable SPI (if needed)
sudo modprobe spidev
sudo sh -c 'echo "spidev" >> /etc/modules'

# Configure CUDA (Jetson only)
echo 'export PATH=/usr/local/cuda/bin:$PATH' >> ~/.bashrc
echo 'export LD_LIBRARY_PATH=/usr/local/cuda/lib64:$LD_LIBRARY_PATH' >> ~/.bashrc
source ~/.bashrc
```

#### 3. Install PyTorch for Jetson
```bash
# PyTorch for JetPack 5.1
wget https://nvidia.box.com/shared/static/pytorch_jp51.whl
pip3 install pytorch_jp51.whl
```

### Raspberry Pi Setup

#### 1. Install Raspberry Pi OS
```bash
# Download Raspberry Pi Imager
# https://www.raspberrypi.com/software/

# Flash 64-bit Raspberry Pi OS to SD card
# Enable SSH and configure WiFi during setup
```

#### 2. Initial System Setup
```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install dependencies
sudo apt install -y \
    python3.11 python3.11-venv python3-pip \
    git curl wget vim \
    build-essential cmake \
    libatlas-base-dev gfortran \
    libjpeg-dev libpng-dev \
    libavcodec-dev libavformat-dev \
    libswscale-dev libv4l-dev \
    libxvidcore-dev libx264-dev \
    libgtk-3-dev \
    python3-dev python3-numpy \
    libportaudio2 portaudio19-dev \
    i2c-tools libi2c-dev \
    pigpio python3-pigpio

# Enable I2C and SPI
sudo raspi-config
# Navigate to: Interfacing Options → I2C → Enable
# Navigate to: Interfacing Options → SPI → Enable
# Navigate to: Interfacing Options → Camera → Enable (if using)

# Add user to groups
sudo usermod -aG i2c,spi,gpio,audio $USER

# Increase GPU memory split (for camera)
echo "gpu_mem=128" | sudo tee -a /boot/config.txt

# Reboot to apply changes
sudo reboot
```

## Software Installation

### 1. Clone Repository
```bash
cd ~
git clone https://github.com/yourusername/ChatterPi.git
cd ChatterPi
```

### 2. Run Automated Setup
```bash
# For Jetson:
sudo ./setup_jetson.sh

# For Raspberry Pi:
sudo ./setup_raspberry.sh
```

### 3. Manual Installation (if needed)
```bash
# Create virtual environment
python3.11 -m venv venv
source venv/bin/activate

# Upgrade pip
pip install --upgrade pip wheel setuptools

# Install dependencies
pip install -r requirements.txt

# Platform-specific packages
# For Jetson:
pip install jetson-stats

# For Raspberry Pi:
pip install RPi.GPIO pigpio
```

### 4. Install RealSense SDK (Optional)
```bash
# For Ubuntu/Jetson
sudo apt-key adv --keyserver keyserver.ubuntu.com --recv-key F6E65AC044F831AC80A06380C8B3A55A6F3EFCDE
sudo add-apt-repository "deb https://librealsense.intel.com/Debian/apt-repo $(lsb_release -cs) main"
sudo apt update
sudo apt install -y librealsense2-dkms librealsense2-utils librealsense2-dev
pip install pyrealsense2
```

## Hardware Configuration

### 1. Test I2C Connection
```bash
# Scan I2C bus
sudo i2cdetect -y 1

# Should show PCA9685 at address 0x40:
#      0  1  2  3  4  5  6  7  8  9  a  b  c  d  e  f
# 00:          -- -- -- -- -- -- -- -- -- -- -- -- --
# 10: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
# 20: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
# 30: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
# 40: 40 -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
```

### 2. Servo Calibration
```bash
# Run servo calibration tool
python scripts/calibrate_servos.py

# Follow prompts to set:
# - Servo min/max angles
# - Center positions
# - Movement speed
```

### 3. Audio Setup
```bash
# List audio devices
python scripts/list_audio_devices.py

# Test microphone
arecord -l  # List recording devices
arecord -D plughw:1,0 -d 5 test.wav  # Record 5 seconds
aplay test.wav  # Playback test

# Configure default audio
sudo nano /etc/asound.conf
```

Add to `/etc/asound.conf`:
```
pcm.!default {
    type hw
    card 1
}
ctl.!default {
    type hw
    card 1
}
```

### 4. Camera Setup
```bash
# Test USB camera
ls /dev/video*  # Should show /dev/video0

# Test with OpenCV
python scripts/test_camera.py

# For RealSense
realsense-viewer  # GUI tool to verify camera
```

## Initial Configuration

### 1. Environment Setup
```bash
# Copy example environment file
cp .env.example .env

# Edit configuration
nano .env
```

### 2. Essential Configuration
```bash
# Required settings in .env:

# OpenAI API Key (required for AI features)
OPENAI__API_KEY=sk-your-api-key-here

# Platform (auto-detected, but can override)
HARDWARE__PLATFORM=jetson  # or 'raspberry' or 'mock'

# GPIO pins
HARDWARE__PIR_SENSOR_PIN=23
HARDWARE__EMERGENCY_STOP_PIN=24

# Servo channels
SERVO__JAW_SERVO__CHANNEL=0
SERVO__PAN_SERVO__CHANNEL=1
SERVO__TILT_SERVO__CHANNEL=2

# Audio settings
AUDIO__INPUT_DEVICE=plughw:1,0
AUDIO__OUTPUT_DEVICE=plughw:1,0

# Vision settings
VISION__CAMERA_INDEX=0
VISION__USE_REALSENSE=false  # Set true if using RealSense
```

### 3. Test Configuration
```bash
# Validate configuration
python scripts/validate_config.py

# Test individual components
python scripts/test_servos.py
python scripts/test_audio.py
python scripts/test_vision.py
python scripts/test_openai.py
```

## Testing & Validation

### 1. Component Tests
```bash
# Activate virtual environment
source venv/bin/activate

# Run component tests
python -m pytest tests/test_hardware.py -v
python -m pytest tests/test_vision.py -v
python -m pytest tests/test_audio.py -v
```

### 2. Integration Test
```bash
# Run system integration test
python scripts/integration_test.py

# This will:
# - Initialize all subsystems
# - Verify hardware connections
# - Test basic interactions
# - Report any issues
```

### 3. Start the System
```bash
# Start in debug mode first
python -m chatterpi_ai.main --debug

# Once working, start normally
python -m chatterpi_ai.main

# Or use systemd service (after setup)
sudo systemctl start chatterpi
```

### 4. Access Web Interface
Open a browser and navigate to:
```
http://your-device-ip:8000
```

Features available:
- System status dashboard
- Servo calibration interface
- Vision feed with detections
- Configuration editor
- Log viewer

## Troubleshooting Setup Issues

### Common Issues

#### I2C Device Not Found
```bash
# Enable I2C
sudo raspi-config  # or jetson-io for Jetson
# Select Interface Options → I2C → Enable

# Check I2C is loaded
lsmod | grep i2c

# Add user to i2c group
sudo usermod -aG i2c $USER
# Logout and login again
```

#### Audio Device Issues
```bash
# List all audio devices
aplay -l
arecord -l

# Test specific device
speaker-test -c 2 -D plughw:1,0

# Check USB audio device
lsusb | grep -i audio
```

#### Permission Errors
```bash
# Add user to required groups
sudo usermod -aG dialout,i2c,spi,gpio,audio $USER

# For USB devices
sudo usermod -aG plugdev $USER

# Logout and login for changes to take effect
```

#### Python Module Import Errors
```bash
# Ensure virtual environment is activated
source venv/bin/activate

# Reinstall requirements
pip install --upgrade -r requirements.txt

# For platform-specific issues
pip install --no-cache-dir package_name
```

## Next Steps

1. **Configure AI Settings**: Customize personality and responses in `.env`
2. **Calibrate Hardware**: Fine-tune servo movements and audio levels
3. **Set Up Triggers**: Configure PIR sensor or timer-based activation
4. **Test Interactions**: Run through typical use cases
5. **Deploy**: Set up as a system service for automatic startup

For more details, see:
- [API Reference](API_REFERENCE.md) for programming
- [Troubleshooting](TROUBLESHOOTING.md) for problem solving
- [Performance Tuning](PERFORMANCE.md) for optimization

---

Need help? Check our [FAQ](FAQ.md) or open an issue on [GitHub](https://github.com/yourusername/ChatterPi/issues).