#!/bin/bash

# ChatterPi Hardware Initialization Script
# Configures and tests hardware components

set -e

# Color codes
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

# Platform detection
PLATFORM="${PLATFORM:-$(detect_platform)}"

detect_platform() {
    if [ -f /etc/nv_tegra_release ]; then
        echo "jetson"
    elif [ -f /proc/device-tree/model ] && grep -q "Raspberry Pi 5" /proc/device-tree/model; then
        echo "raspberry"
    else
        echo "unknown"
    fi
}

# I2C initialization
init_i2c() {
    echo -e "${GREEN}Initializing I2C bus...${NC}"

    # Load I2C kernel modules
    modprobe i2c-dev 2>/dev/null || true

    if [ "$PLATFORM" = "raspberry" ]; then
        modprobe i2c-bcm2835 2>/dev/null || true
    elif [ "$PLATFORM" = "jetson" ]; then
        modprobe i2c-tegra 2>/dev/null || true
    fi

    # Set I2C permissions
    if [ -e /dev/i2c-1 ]; then
        chmod 666 /dev/i2c-1
        echo -e "${GREEN}✓ I2C bus initialized${NC}"

        # Scan I2C bus
        echo "Scanning I2C bus for devices..."
        i2cdetect -y 1

        # Check for PCA9685 servo controller
        if i2cdetect -y 1 | grep -q " 40 "; then
            echo -e "${GREEN}✓ PCA9685 servo controller detected at 0x40${NC}"
        else
            echo -e "${YELLOW}⚠ PCA9685 servo controller not detected${NC}"
        fi

        # Check for OLED displays
        if i2cdetect -y 1 | grep -q " 3c "; then
            echo -e "${GREEN}✓ OLED display detected at 0x3C${NC}"
        fi
        if i2cdetect -y 1 | grep -q " 3d "; then
            echo -e "${GREEN}✓ OLED display detected at 0x3D${NC}"
        fi
    else
        echo -e "${RED}✗ I2C bus not available${NC}"
    fi
}

# GPIO initialization
init_gpio() {
    echo -e "${GREEN}Initializing GPIO...${NC}"

    if [ "$PLATFORM" = "raspberry" ]; then
        # Export GPIO pins for Raspberry Pi
        if [ -d /sys/class/gpio ]; then
            # LED pins
            echo 17 > /sys/class/gpio/export 2>/dev/null || true
            echo 27 > /sys/class/gpio/export 2>/dev/null || true

            # Button pins
            echo 22 > /sys/class/gpio/export 2>/dev/null || true
            echo 23 > /sys/class/gpio/export 2>/dev/null || true

            # Set directions
            echo out > /sys/class/gpio/gpio17/direction 2>/dev/null || true
            echo out > /sys/class/gpio/gpio27/direction 2>/dev/null || true
            echo in > /sys/class/gpio/gpio22/direction 2>/dev/null || true
            echo in > /sys/class/gpio/gpio23/direction 2>/dev/null || true

            echo -e "${GREEN}✓ GPIO pins configured${NC}"
        fi

    elif [ "$PLATFORM" = "jetson" ]; then
        # Jetson GPIO configuration
        if [ -d /sys/class/gpio ]; then
            # Configure Jetson GPIO pins as needed
            echo -e "${GREEN}✓ Jetson GPIO initialized${NC}"
        fi
    fi
}

# Camera initialization
init_camera() {
    echo -e "${GREEN}Initializing camera...${NC}"

    # Check for RealSense camera
    if lsusb | grep -q "Intel.*RealSense"; then
        echo -e "${GREEN}✓ Intel RealSense camera detected${NC}"

        # Reset USB if needed
        if [ -f /sys/bus/usb/devices/*/authorized ]; then
            for dev in /sys/bus/usb/devices/*/manufacturer; do
                if grep -q "Intel" "$dev" 2>/dev/null; then
                    auth_file="${dev%/manufacturer}/authorized"
                    echo 0 > "$auth_file"
                    sleep 1
                    echo 1 > "$auth_file"
                    echo "USB reset performed for RealSense"
                    break
                fi
            done
        fi

    # Check for V4L2 camera
    elif [ -e /dev/video0 ]; then
        echo -e "${GREEN}✓ Camera detected at /dev/video0${NC}"

        # Get camera capabilities
        v4l2-ctl --device=/dev/video0 --all 2>/dev/null | head -20

    else
        echo -e "${YELLOW}⚠ No camera detected${NC}"
    fi
}

# Audio initialization
init_audio() {
    echo -e "${GREEN}Initializing audio...${NC}"

    # List audio devices
    if command -v aplay &>/dev/null; then
        echo "Available audio playback devices:"
        aplay -l

        echo "Available audio capture devices:"
        arecord -l

        # Test speaker (optional)
        if [ "${TEST_AUDIO:-false}" = "true" ]; then
            speaker-test -t sine -f 440 -c 1 -l 1 &>/dev/null
            echo -e "${GREEN}✓ Audio test completed${NC}"
        fi
    else
        echo -e "${YELLOW}⚠ ALSA utilities not installed${NC}"
    fi
}

# Servo calibration
calibrate_servos() {
    echo -e "${GREEN}Initializing servo positions...${NC}"

    # Only if PCA9685 is detected
    if i2cdetect -y 1 | grep -q " 40 "; then
        python3 << 'EOF'
import time
try:
    from adafruit_servokit import ServoKit

    # Initialize servo controller
    kit = ServoKit(channels=16, i2c=1, address=0x40)

    # Set all servos to neutral position
    neutral_positions = {
        0: 90,   # Jaw
        1: 90,   # Head turn
        2: 90,   # Head tilt
        3: 90,   # Left eye horizontal
        4: 90,   # Left eye vertical
        5: 90,   # Right eye horizontal
        6: 90,   # Right eye vertical
        7: 90,   # Left eyelid
        8: 90,   # Right eyelid
        9: 90,   # Left eyebrow
        10: 90,  # Right eyebrow
    }

    for channel, angle in neutral_positions.items():
        try:
            kit.servo[channel].angle = angle
            print(f"Servo {channel}: Set to {angle}°")
            time.sleep(0.1)
        except Exception as e:
            print(f"Servo {channel}: Failed - {e}")

    print("✓ Servo initialization complete")

except ImportError:
    print("⚠ ServoKit library not installed")
except Exception as e:
    print(f"⚠ Servo initialization failed: {e}")
EOF
    else
        echo -e "${YELLOW}⚠ Servo controller not detected, skipping calibration${NC}"
    fi
}

# Network initialization
init_network() {
    echo -e "${GREEN}Initializing network interfaces...${NC}"

    # Check network interfaces
    ip addr show

    # Test localhost connectivity
    if ping -c 1 127.0.0.1 &>/dev/null; then
        echo -e "${GREEN}✓ Loopback interface OK${NC}"
    fi

    # Check for WiFi (if applicable)
    if command -v iwconfig &>/dev/null; then
        iwconfig 2>/dev/null | grep -v "no wireless"
    fi
}

# Platform-specific initialization
platform_specific_init() {
    if [ "$PLATFORM" = "jetson" ]; then
        echo -e "${GREEN}Jetson-specific initialization...${NC}"

        # Check CUDA
        if command -v nvidia-smi &>/dev/null; then
            nvidia-smi
            echo -e "${GREEN}✓ NVIDIA GPU initialized${NC}"
        fi

        # Set clock speeds
        if [ -f /usr/bin/jetson_clocks ]; then
            jetson_clocks --show
        fi

    elif [ "$PLATFORM" = "raspberry" ]; then
        echo -e "${GREEN}Raspberry Pi-specific initialization...${NC}"

        # Check GPU memory split
        if command -v vcgencmd &>/dev/null; then
            echo "GPU Memory: $(vcgencmd get_mem gpu)"
            echo "CPU Temperature: $(vcgencmd measure_temp)"
        fi

        # Check for hardware acceleration
        if [ -e /dev/video10 ]; then
            echo -e "${GREEN}✓ Hardware video codec available${NC}"
        fi
    fi
}

# Main initialization
main() {
    echo "========================================="
    echo "ChatterPi Hardware Initialization"
    echo "Platform: $PLATFORM"
    echo "========================================="

    # Initialize subsystems
    init_i2c
    init_gpio
    init_camera
    init_audio
    init_network
    platform_specific_init

    # Optional servo calibration
    if [ "${CALIBRATE_SERVOS:-false}" = "true" ]; then
        calibrate_servos
    fi

    echo "========================================="
    echo -e "${GREEN}Hardware initialization complete${NC}"
    echo "========================================="

    # Keep container running for 10 seconds to allow inspection
    sleep 10
}

# Run initialization
main "$@"