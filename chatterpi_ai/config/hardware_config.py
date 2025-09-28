"""
Hardware Configuration for ChatterPi
This file contains all hardware pin mappings and settings that match
the HARDWARE_ASSEMBLY_GUIDE.md exactly.
"""

import os
import platform
from enum import Enum
from typing import Dict, Optional, Tuple
from dataclasses import dataclass


class HardwarePlatform(Enum):
    """Supported hardware platforms."""
    JETSON = "jetson"
    RASPBERRY_PI = "raspberry_pi"
    MOCK = "mock"


def detect_platform() -> HardwarePlatform:
    """Auto-detect the hardware platform."""
    # Check for NVIDIA Jetson
    if os.path.exists("/etc/nv_tegra_release"):
        return HardwarePlatform.JETSON

    # Check for Raspberry Pi
    try:
        with open("/proc/cpuinfo", "r") as f:
            if "BCM" in f.read():
                return HardwarePlatform.RASPBERRY_PI
    except:
        pass

    return HardwarePlatform.MOCK


# Auto-detect platform
PLATFORM = detect_platform()


# ==================== I2C Configuration ====================

@dataclass
class I2CConfig:
    """I2C bus configuration."""
    bus_number: int
    frequency: int = 100000  # 100kHz standard
    pca9685_address: int = 0x40  # Servo controller
    left_oled_address: int = 0x3C  # Left eye OLED (if using)
    right_oled_address: int = 0x3D  # Right eye OLED (if using)


# Platform-specific I2C configuration
I2C_CONFIG = {
    HardwarePlatform.JETSON: I2CConfig(
        bus_number=0,  # Jetson uses I2C bus 0
        frequency=100000,
        pca9685_address=0x40
    ),
    HardwarePlatform.RASPBERRY_PI: I2CConfig(
        bus_number=1,  # Raspberry Pi uses I2C bus 1
        frequency=100000,
        pca9685_address=0x40
    ),
    HardwarePlatform.MOCK: I2CConfig(
        bus_number=1,
        frequency=100000,
        pca9685_address=0x40
    )
}[PLATFORM]


# ==================== SPI Configuration ====================

@dataclass
class SPIConfig:
    """SPI bus configuration for displays."""
    left_eye_bus: Tuple[int, int]  # (bus, device)
    right_eye_bus: Tuple[int, int]
    speed_hz: int
    mode: int = 0
    bits_per_word: int = 8


# Platform-specific SPI configuration
SPI_CONFIG = {
    HardwarePlatform.JETSON: SPIConfig(
        left_eye_bus=(0, 0),   # /dev/spidev0.0
        right_eye_bus=(1, 0),  # /dev/spidev1.0 (using second SPI bus)
        speed_hz=80_000_000,   # 80MHz for IPS displays on Jetson
    ),
    HardwarePlatform.RASPBERRY_PI: SPIConfig(
        left_eye_bus=(0, 0),   # /dev/spidev0.0
        right_eye_bus=(0, 1),  # /dev/spidev0.1 (same bus, different CS)
        speed_hz=32_000_000,   # 32MHz for OLED displays on Pi
    ),
    HardwarePlatform.MOCK: SPIConfig(
        left_eye_bus=(0, 0),
        right_eye_bus=(0, 1),
        speed_hz=10_000_000,
    )
}[PLATFORM]


# ==================== GPIO Pin Configuration ====================

@dataclass
class GPIOPins:
    """GPIO pin mappings (using BCM numbering on Pi)."""
    # Display control pins
    display_dc: int      # Data/Command pin for displays
    display_reset: int   # Reset pin for displays

    # LED indicators
    power_led: int       # Power status LED
    activity_led: int    # Activity indicator LED

    # Control buttons
    start_button: int    # Start button input
    stop_button: int     # Emergency stop button

    # Sensors
    proximity_sensor: Optional[int] = None  # Optional proximity sensor

    # Additional pins for Jetson's different layout
    status_led: Optional[int] = None


# Platform-specific GPIO configuration
GPIO_PINS = {
    HardwarePlatform.JETSON: GPIOPins(
        display_dc=18,       # GPIO18 (Pin 12)
        display_reset=23,    # GPIO23 (Pin 16)
        power_led=5,         # GPIO5 (Pin 29/30)
        activity_led=25,     # GPIO25 (Pin 22)
        start_button=12,     # GPIO12 (Pin 32)
        stop_button=24,      # GPIO24 (Pin 18)
        proximity_sensor=16, # GPIO16 (Pin 36)
        status_led=17,       # GPIO17 (Pin 11) - extra LED
    ),
    HardwarePlatform.RASPBERRY_PI: GPIOPins(
        display_dc=5,        # GPIO5 (Pin 29)
        display_reset=6,     # GPIO6 (Pin 31)
        power_led=17,        # GPIO17 (Pin 11)
        activity_led=27,     # GPIO27 (Pin 13)
        start_button=22,     # GPIO22 (Pin 15)
        stop_button=24,      # GPIO24 (Pin 18)
        proximity_sensor=16, # GPIO16 (Pin 36)
    ),
    HardwarePlatform.MOCK: GPIOPins(
        display_dc=5,
        display_reset=6,
        power_led=17,
        activity_led=27,
        start_button=22,
        stop_button=24,
    )
}[PLATFORM]


# ==================== Servo Configuration ====================

# PCA9685 servo channel mappings (same for all platforms)
SERVO_CHANNELS = {
    # Primary movement servos
    'jaw': 0,           # Channel 0: MG90S for jaw movement
    'head_pan': 1,      # Channel 1: DS3218 for head left/right
    'head_tilt': 2,     # Channel 2: DS3218 for head up/down

    # Eye movement servos
    'left_eye_x': 3,    # Channel 3: SG90 for left eye horizontal
    'left_eye_y': 4,    # Channel 4: SG90 for left eye vertical
    'right_eye_x': 5,   # Channel 5: SG90 for right eye horizontal
    'right_eye_y': 6,   # Channel 6: SG90 for right eye vertical

    # Eyelid servos
    'left_eyelid': 7,   # Channel 7: SG90 for left eyelid
    'right_eyelid': 8,  # Channel 8: SG90 for right eyelid

    # Optional expression servos
    'left_eyebrow': 9,  # Channel 9: SG90 for left eyebrow (optional)
    'right_eyebrow': 10, # Channel 10: SG90 for right eyebrow (optional)

    # Spare channels: 11-15
}

# Servo specifications
SERVO_SPECS = {
    'jaw': {
        'type': 'MG90S',
        'min_pulse_us': 500,
        'max_pulse_us': 2400,
        'min_angle': 0,
        'max_angle': 45,
        'initial_angle': 0,
        'speed_limit': 180,  # degrees/sec
    },
    'head_pan': {
        'type': 'DS3218',
        'min_pulse_us': 500,
        'max_pulse_us': 2500,
        'min_angle': 45,
        'max_angle': 135,
        'initial_angle': 90,
        'speed_limit': 90,
        'stall_current_ma': 2500,  # Watch power draw!
    },
    'head_tilt': {
        'type': 'DS3218',
        'min_pulse_us': 500,
        'max_pulse_us': 2500,
        'min_angle': 60,
        'max_angle': 120,
        'initial_angle': 90,
        'speed_limit': 90,
        'stall_current_ma': 2500,
    },
    'eye_servo': {  # Generic spec for all eye servos
        'type': 'SG90',
        'min_pulse_us': 500,
        'max_pulse_us': 2400,
        'min_angle': 0,
        'max_angle': 180,
        'initial_angle': 90,
        'speed_limit': 360,
    },
    'eyelid_servo': {
        'type': 'SG90',
        'min_pulse_us': 500,
        'max_pulse_us': 2400,
        'min_angle': 0,
        'max_angle': 90,
        'initial_angle': 90,  # Open
        'speed_limit': 180,
    }
}

# Apply generic specs to specific servos
for servo in ['left_eye_x', 'left_eye_y', 'right_eye_x', 'right_eye_y']:
    SERVO_SPECS[servo] = SERVO_SPECS['eye_servo'].copy()

for servo in ['left_eyelid', 'right_eyelid']:
    SERVO_SPECS[servo] = SERVO_SPECS['eyelid_servo'].copy()

for servo in ['left_eyebrow', 'right_eyebrow']:
    SERVO_SPECS[servo] = SERVO_SPECS['eye_servo'].copy()


# ==================== Display Configuration ====================

@dataclass
class DisplayConfig:
    """Display hardware configuration."""
    type: str
    width: int
    height: int
    spi_speed_hz: int
    color_mode: str
    driver_ic: str


# Platform-specific display configuration
DISPLAY_CONFIG = {
    HardwarePlatform.JETSON: DisplayConfig(
        type="IPS",
        width=240,
        height=240,
        spi_speed_hz=80_000_000,
        color_mode="RGB565",
        driver_ic="ST7789"
    ),
    HardwarePlatform.RASPBERRY_PI: DisplayConfig(
        type="OLED",
        width=128,
        height=128,
        spi_speed_hz=32_000_000,
        color_mode="RGB565",
        driver_ic="SSD1351"
    ),
    HardwarePlatform.MOCK: DisplayConfig(
        type="VIRTUAL",
        width=128,
        height=128,
        spi_speed_hz=10_000_000,
        color_mode="RGB888",
        driver_ic="MOCK"
    )
}[PLATFORM]


# ==================== Camera Configuration ====================

# RealSense D435i configuration
REALSENSE_CONFIG = {
    'width': 640,
    'height': 480,
    'fps': 30,
    'enable_depth': True,
    'enable_color': True,
    'enable_infrared': False,
    'depth_format': 'Z16',
    'color_format': 'BGR8',
    'usb_port': 'USB3.0',  # Must use USB 3.0 for full performance
}

# ESP32-CAM configuration (optional)
ESP32_CAM_CONFIG = {
    'ip_address': '192.168.1.100',  # Update with your ESP32's IP
    'stream_port': 80,
    'stream_path': '/stream',
    'capture_path': '/capture',
    'resolution': 'VGA',  # VGA, SVGA, XGA, SXGA, UXGA
    'quality': 10,  # 10-63, lower is better quality
    'brightness': 0,  # -2 to 2
    'contrast': 0,  # -2 to 2
    'saturation': 0,  # -2 to 2
}


# ==================== Power Configuration ====================

# Power supply specifications
POWER_CONFIG = {
    'main_supply_voltage': 12.0,  # 12V main PSU
    'main_supply_current': 10.0,  # 10A capacity
    'servo_voltage': 5.0,  # 5V for servos
    'servo_max_current': 5.0,  # 5A for servo rail
    'logic_voltage': 5.0,  # 5V for logic
    'logic_max_current': 3.0,  # 3A for logic rail
    'jetson_voltage': 19.0,  # 19V for Jetson (if used)
    'jetson_max_current': 5.0,  # 5A for Jetson
}

# Thermal limits
THERMAL_LIMITS = {
    'cpu_warning': 70,  # °C
    'cpu_critical': 85,  # °C
    'servo_warning': 50,  # °C
    'servo_critical': 60,  # °C
    'power_supply_warning': 50,  # °C
    'power_supply_critical': 65,  # °C
}


# ==================== Audio Configuration ====================

AUDIO_CONFIG = {
    'input_device': 'default',  # Use default audio input
    'output_device': 'default',  # Use default audio output
    'sample_rate': 24000,  # 24kHz for OpenAI compatibility
    'channels': 1,  # Mono
    'chunk_size': 1024,
    'input_gain': 1.5,
    'output_volume': 0.8,
}


# ==================== Network Configuration ====================

NETWORK_CONFIG = {
    'udp_port': 5005,  # Legacy Pi_Eyes UDP port
    'mqtt_broker': 'localhost',
    'mqtt_port': 1883,
    'mqtt_client_id': f'chatterpi_{PLATFORM.value}',
    'websocket_port': 8080,
    'web_ui_port': 8000,
}


# ==================== Safety Configuration ====================

SAFETY_CONFIG = {
    'emergency_stop_enabled': True,
    'servo_power_limit_watts': 25,  # Maximum servo power
    'temperature_shutdown_enabled': True,
    'watchdog_timeout_seconds': 30,
    'max_servo_retry_attempts': 3,
    'enable_current_monitoring': True,
    'max_total_current_amps': 8,  # Below 10A fuse rating
}


# ==================== Helper Functions ====================

def get_i2c_bus():
    """Get the I2C bus object for the current platform."""
    import busio

    if PLATFORM == HardwarePlatform.JETSON:
        from board import SCL, SDA  # Uses I2C0
    elif PLATFORM == HardwarePlatform.RASPBERRY_PI:
        from board import SCL, SDA  # Uses I2C1
    else:
        return None

    return busio.I2C(SCL, SDA)


def get_spi_bus(eye: str = 'left'):
    """Get the SPI bus for the specified eye display."""
    import busio
    import digitalio
    from board import SCK, MOSI, MISO

    if PLATFORM == HardwarePlatform.MOCK:
        return None

    bus_config = SPI_CONFIG.left_eye_bus if eye == 'left' else SPI_CONFIG.right_eye_bus

    # Create SPI bus
    spi = busio.SPI(SCK, MOSI, MISO)

    # Configure chip select pin
    if eye == 'left':
        cs_pin = digitalio.DigitalInOut(board.CE0)
    else:
        cs_pin = digitalio.DigitalInOut(board.CE1)

    return spi, cs_pin


def initialize_gpio():
    """Initialize GPIO pins for the current platform."""
    if PLATFORM == HardwarePlatform.MOCK:
        return None

    if PLATFORM == HardwarePlatform.RASPBERRY_PI:
        import RPi.GPIO as GPIO
        GPIO.setmode(GPIO.BCM)
    else:
        # For Jetson, use Jetson.GPIO
        import Jetson.GPIO as GPIO
        GPIO.setmode(GPIO.BCM)

    # Setup LED outputs
    GPIO.setup(GPIO_PINS.power_led, GPIO.OUT)
    GPIO.setup(GPIO_PINS.activity_led, GPIO.OUT)

    # Setup button inputs with pull-up resistors
    GPIO.setup(GPIO_PINS.start_button, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(GPIO_PINS.stop_button, GPIO.IN, pull_up_down=GPIO.PUD_UP)

    # Setup proximity sensor if available
    if GPIO_PINS.proximity_sensor:
        GPIO.setup(GPIO_PINS.proximity_sensor, GPIO.IN)

    return GPIO


def cleanup_gpio():
    """Clean up GPIO resources."""
    if PLATFORM == HardwarePlatform.RASPBERRY_PI:
        import RPi.GPIO as GPIO
    elif PLATFORM == HardwarePlatform.JETSON:
        import Jetson.GPIO as GPIO
    else:
        return

    GPIO.cleanup()


# ==================== Validation ====================

def validate_hardware_config():
    """Validate that all hardware is properly configured."""
    errors = []
    warnings = []

    # Check platform detection
    if PLATFORM == HardwarePlatform.MOCK:
        warnings.append("Running in MOCK mode - no real hardware will be used")

    # Check I2C
    try:
        import smbus2
        bus = smbus2.SMBus(I2C_CONFIG.bus_number)
        # Try to read from PCA9685
        bus.read_byte(I2C_CONFIG.pca9685_address)
        bus.close()
    except Exception as e:
        errors.append(f"I2C bus {I2C_CONFIG.bus_number} error: {e}")

    # Check SPI
    for spi_dev in [SPI_CONFIG.left_eye_bus, SPI_CONFIG.right_eye_bus]:
        spi_path = f"/dev/spidev{spi_dev[0]}.{spi_dev[1]}"
        if not os.path.exists(spi_path) and PLATFORM != HardwarePlatform.MOCK:
            warnings.append(f"SPI device {spi_path} not found")

    # Check for RealSense
    try:
        import pyrealsense2 as rs
        ctx = rs.context()
        if len(ctx.devices) == 0:
            warnings.append("No RealSense camera detected")
    except ImportError:
        warnings.append("pyrealsense2 not installed")

    return errors, warnings


# Print configuration on import for debugging
if __name__ == "__main__":
    print(f"ChatterPi Hardware Configuration")
    print(f"=" * 40)
    print(f"Platform: {PLATFORM.value}")
    print(f"I2C Bus: {I2C_CONFIG.bus_number}")
    print(f"PCA9685 Address: 0x{I2C_CONFIG.pca9685_address:02X}")
    print(f"Left Eye SPI: /dev/spidev{SPI_CONFIG.left_eye_bus[0]}.{SPI_CONFIG.left_eye_bus[1]}")
    print(f"Right Eye SPI: /dev/spidev{SPI_CONFIG.right_eye_bus[0]}.{SPI_CONFIG.right_eye_bus[1]}")
    print(f"Display Type: {DISPLAY_CONFIG.type} {DISPLAY_CONFIG.width}x{DISPLAY_CONFIG.height}")
    print(f"Display DC Pin: GPIO{GPIO_PINS.display_dc}")
    print(f"Display Reset Pin: GPIO{GPIO_PINS.display_reset}")
    print(f"Emergency Stop Pin: GPIO{GPIO_PINS.stop_button}")
    print(f"")

    errors, warnings = validate_hardware_config()
    if errors:
        print("ERRORS:")
        for error in errors:
            print(f"  ❌ {error}")
    if warnings:
        print("WARNINGS:")
        for warning in warnings:
            print(f"  ⚠️  {warning}")
    if not errors and not warnings:
        print("✅ Hardware configuration validated successfully!")