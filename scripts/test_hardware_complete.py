#!/usr/bin/env python3
"""
Complete Hardware Testing Script for ChatterPi
Run this after assembly to verify all connections are correct.
"""

import sys
import time
import asyncio
import argparse
from typing import Dict, List, Tuple
from dataclasses import dataclass
from enum import Enum

# Add parent directory to path
sys.path.append('/Users/StephenVorwerk/ChatterPi')

from chatterpi_ai.config.hardware_config import (
    PLATFORM, I2C_CONFIG, SPI_CONFIG, GPIO_PINS, SERVO_CHANNELS,
    SERVO_SPECS, DISPLAY_CONFIG, initialize_gpio, cleanup_gpio,
    HardwarePlatform
)


class TestStatus(Enum):
    """Test result status."""
    PASS = "✅ PASS"
    FAIL = "❌ FAIL"
    WARN = "⚠️  WARN"
    SKIP = "⏭️  SKIP"
    INFO = "ℹ️  INFO"


@dataclass
class TestResult:
    """Result of a hardware test."""
    name: str
    status: TestStatus
    message: str
    details: str = ""


class HardwareTester:
    """Complete hardware testing suite."""

    def __init__(self, verbose: bool = False):
        """Initialize the hardware tester."""
        self.verbose = verbose
        self.results: List[TestResult] = []
        self.gpio = None
        self.pca9685 = None

    def log(self, message: str):
        """Log a message if verbose mode is enabled."""
        if self.verbose:
            print(f"  → {message}")

    def add_result(self, result: TestResult):
        """Add a test result and print it."""
        self.results.append(result)
        print(f"{result.status.value} {result.name}")
        if result.message:
            print(f"    {result.message}")
        if result.details and self.verbose:
            print(f"    {result.details}")

    # ==================== Platform Tests ====================

    def test_platform_detection(self):
        """Test platform detection."""
        self.add_result(TestResult(
            name="Platform Detection",
            status=TestStatus.INFO,
            message=f"Detected: {PLATFORM.value}",
            details=f"I2C Bus: {I2C_CONFIG.bus_number}, Display: {DISPLAY_CONFIG.type}"
        ))

    # ==================== I2C Tests ====================

    def test_i2c_bus(self):
        """Test I2C bus availability."""
        try:
            import smbus2
            bus = smbus2.SMBus(I2C_CONFIG.bus_number)
            bus.close()
            self.add_result(TestResult(
                name="I2C Bus",
                status=TestStatus.PASS,
                message=f"Bus {I2C_CONFIG.bus_number} accessible"
            ))
            return True
        except Exception as e:
            self.add_result(TestResult(
                name="I2C Bus",
                status=TestStatus.FAIL,
                message=f"Bus {I2C_CONFIG.bus_number} error: {e}"
            ))
            return False

    def test_i2c_devices(self):
        """Scan for I2C devices."""
        try:
            import subprocess
            result = subprocess.run(
                ['i2cdetect', '-y', str(I2C_CONFIG.bus_number)],
                capture_output=True,
                text=True
            )

            devices = []
            if f"{I2C_CONFIG.pca9685_address:02x}" in result.stdout:
                devices.append(f"PCA9685 at 0x{I2C_CONFIG.pca9685_address:02X}")

            if devices:
                self.add_result(TestResult(
                    name="I2C Device Scan",
                    status=TestStatus.PASS,
                    message=f"Found: {', '.join(devices)}",
                    details=result.stdout
                ))
            else:
                self.add_result(TestResult(
                    name="I2C Device Scan",
                    status=TestStatus.WARN,
                    message="No I2C devices found",
                    details=result.stdout
                ))

        except FileNotFoundError:
            self.add_result(TestResult(
                name="I2C Device Scan",
                status=TestStatus.SKIP,
                message="i2cdetect not installed"
            ))

    def test_pca9685(self):
        """Test PCA9685 servo controller."""
        try:
            from adafruit_pca9685 import PCA9685
            import busio

            if PLATFORM == HardwarePlatform.JETSON:
                from board import SCL, SDA
            else:
                from board import SCL, SDA

            i2c = busio.I2C(SCL, SDA)
            self.pca9685 = PCA9685(i2c, address=I2C_CONFIG.pca9685_address)
            self.pca9685.frequency = 50  # 50Hz for servos

            self.add_result(TestResult(
                name="PCA9685 Servo Controller",
                status=TestStatus.PASS,
                message=f"Initialized at 0x{I2C_CONFIG.pca9685_address:02X}, 50Hz"
            ))
            return True

        except Exception as e:
            self.add_result(TestResult(
                name="PCA9685 Servo Controller",
                status=TestStatus.FAIL,
                message=f"Failed to initialize: {e}"
            ))
            return False

    # ==================== SPI Tests ====================

    def test_spi_devices(self):
        """Test SPI device availability."""
        left_spi = f"/dev/spidev{SPI_CONFIG.left_eye_bus[0]}.{SPI_CONFIG.left_eye_bus[1]}"
        right_spi = f"/dev/spidev{SPI_CONFIG.right_eye_bus[0]}.{SPI_CONFIG.right_eye_bus[1]}"

        spi_ok = True
        for name, path in [("Left Eye", left_spi), ("Right Eye", right_spi)]:
            import os
            if os.path.exists(path):
                self.add_result(TestResult(
                    name=f"SPI {name}",
                    status=TestStatus.PASS,
                    message=f"{path} exists"
                ))
            else:
                self.add_result(TestResult(
                    name=f"SPI {name}",
                    status=TestStatus.FAIL,
                    message=f"{path} not found"
                ))
                spi_ok = False

        return spi_ok

    # ==================== GPIO Tests ====================

    def test_gpio_setup(self):
        """Test GPIO initialization."""
        try:
            self.gpio = initialize_gpio()
            if self.gpio is None and PLATFORM == HardwarePlatform.MOCK:
                self.add_result(TestResult(
                    name="GPIO Setup",
                    status=TestStatus.SKIP,
                    message="Mock platform - GPIO skipped"
                ))
                return True

            self.add_result(TestResult(
                name="GPIO Setup",
                status=TestStatus.PASS,
                message="GPIO initialized successfully"
            ))
            return True

        except Exception as e:
            self.add_result(TestResult(
                name="GPIO Setup",
                status=TestStatus.FAIL,
                message=f"GPIO initialization failed: {e}"
            ))
            return False

    def test_leds(self):
        """Test LED outputs."""
        if self.gpio is None:
            self.add_result(TestResult(
                name="LED Test",
                status=TestStatus.SKIP,
                message="GPIO not available"
            ))
            return

        try:
            if PLATFORM == HardwarePlatform.RASPBERRY_PI:
                import RPi.GPIO as GPIO
            else:
                import Jetson.GPIO as GPIO

            # Blink each LED
            for led_name, pin in [("Power", GPIO_PINS.power_led),
                                   ("Activity", GPIO_PINS.activity_led)]:
                self.log(f"Testing {led_name} LED on pin {pin}")
                GPIO.output(pin, GPIO.HIGH)
                time.sleep(0.5)
                GPIO.output(pin, GPIO.LOW)
                time.sleep(0.2)

            self.add_result(TestResult(
                name="LED Test",
                status=TestStatus.PASS,
                message="LEDs tested (watch for blinks)"
            ))

        except Exception as e:
            self.add_result(TestResult(
                name="LED Test",
                status=TestStatus.FAIL,
                message=f"LED test failed: {e}"
            ))

    def test_buttons(self):
        """Test button inputs."""
        if self.gpio is None:
            self.add_result(TestResult(
                name="Button Test",
                status=TestStatus.SKIP,
                message="GPIO not available"
            ))
            return

        try:
            if PLATFORM == HardwarePlatform.RASPBERRY_PI:
                import RPi.GPIO as GPIO
            else:
                import Jetson.GPIO as GPIO

            # Read button states
            start_state = GPIO.input(GPIO_PINS.start_button)
            stop_state = GPIO.input(GPIO_PINS.stop_button)

            self.add_result(TestResult(
                name="Button Test",
                status=TestStatus.INFO,
                message=f"Start: {'Pressed' if start_state == 0 else 'Released'}, "
                        f"Stop: {'Pressed' if stop_state == 0 else 'Released'}",
                details="Buttons use pull-up resistors (0=pressed, 1=released)"
            ))

        except Exception as e:
            self.add_result(TestResult(
                name="Button Test",
                status=TestStatus.FAIL,
                message=f"Button test failed: {e}"
            ))

    # ==================== Servo Tests ====================

    def test_servo_movement(self, channel: int = None):
        """Test servo movement."""
        if self.pca9685 is None:
            self.add_result(TestResult(
                name="Servo Test",
                status=TestStatus.SKIP,
                message="PCA9685 not initialized"
            ))
            return

        try:
            if channel is not None:
                # Test specific channel
                channels_to_test = [channel]
            else:
                # Test jaw servo as safe default
                channels_to_test = [SERVO_CHANNELS['jaw']]

            for ch in channels_to_test:
                servo_name = [k for k, v in SERVO_CHANNELS.items() if v == ch][0]
                self.log(f"Testing servo '{servo_name}' on channel {ch}")

                # Move to center
                self.pca9685.channels[ch].duty_cycle = 0x1FFF  # ~50%
                time.sleep(0.5)

                # Move to min
                self.pca9685.channels[ch].duty_cycle = 0x0FFF  # ~25%
                time.sleep(0.5)

                # Move to max
                self.pca9685.channels[ch].duty_cycle = 0x2FFF  # ~75%
                time.sleep(0.5)

                # Return to center
                self.pca9685.channels[ch].duty_cycle = 0x1FFF
                time.sleep(0.5)

                # Turn off
                self.pca9685.channels[ch].duty_cycle = 0

            self.add_result(TestResult(
                name="Servo Movement Test",
                status=TestStatus.PASS,
                message="Servo test completed (watch for movement)"
            ))

        except Exception as e:
            self.add_result(TestResult(
                name="Servo Movement Test",
                status=TestStatus.FAIL,
                message=f"Servo test failed: {e}"
            ))

    # ==================== Camera Tests ====================

    def test_realsense_camera(self):
        """Test RealSense camera connection."""
        try:
            import pyrealsense2 as rs
            ctx = rs.context()
            devices = ctx.devices

            if len(devices) > 0:
                device = devices[0]
                serial = device.get_info(rs.camera_info.serial_number)
                name = device.get_info(rs.camera_info.name)

                self.add_result(TestResult(
                    name="RealSense Camera",
                    status=TestStatus.PASS,
                    message=f"Found {name} (S/N: {serial})"
                ))
                return True
            else:
                self.add_result(TestResult(
                    name="RealSense Camera",
                    status=TestStatus.WARN,
                    message="No RealSense camera detected"
                ))
                return False

        except ImportError:
            self.add_result(TestResult(
                name="RealSense Camera",
                status=TestStatus.SKIP,
                message="pyrealsense2 not installed"
            ))
            return False

        except Exception as e:
            self.add_result(TestResult(
                name="RealSense Camera",
                status=TestStatus.FAIL,
                message=f"RealSense error: {e}"
            ))
            return False

    def test_esp32_cam(self):
        """Test ESP32-CAM connection."""
        try:
            import requests
            from chatterpi_ai.config.hardware_config import ESP32_CAM_CONFIG

            url = f"http://{ESP32_CAM_CONFIG['ip_address']}/status"
            response = requests.get(url, timeout=2)

            if response.status_code == 200:
                self.add_result(TestResult(
                    name="ESP32-CAM",
                    status=TestStatus.PASS,
                    message=f"Connected to {ESP32_CAM_CONFIG['ip_address']}"
                ))
            else:
                self.add_result(TestResult(
                    name="ESP32-CAM",
                    status=TestStatus.WARN,
                    message=f"ESP32-CAM responded with status {response.status_code}"
                ))

        except requests.exceptions.Timeout:
            self.add_result(TestResult(
                name="ESP32-CAM",
                status=TestStatus.WARN,
                message="ESP32-CAM not responding (timeout)"
            ))

        except Exception as e:
            self.add_result(TestResult(
                name="ESP32-CAM",
                status=TestStatus.SKIP,
                message="ESP32-CAM not configured or accessible"
            ))

    # ==================== Display Tests ====================

    def test_display_connection(self):
        """Test display SPI connections."""
        try:
            # This would need actual display library to fully test
            # For now, just check GPIO pins are accessible
            if PLATFORM == HardwarePlatform.RASPBERRY_PI:
                import RPi.GPIO as GPIO
            elif PLATFORM == HardwarePlatform.JETSON:
                import Jetson.GPIO as GPIO
            else:
                self.add_result(TestResult(
                    name="Display Connection",
                    status=TestStatus.SKIP,
                    message="Mock platform"
                ))
                return

            # Toggle reset pin
            GPIO.setup(GPIO_PINS.display_reset, GPIO.OUT)
            GPIO.output(GPIO_PINS.display_reset, GPIO.LOW)
            time.sleep(0.01)
            GPIO.output(GPIO_PINS.display_reset, GPIO.HIGH)

            self.add_result(TestResult(
                name="Display Connection",
                status=TestStatus.INFO,
                message=f"{DISPLAY_CONFIG.type} display pins configured",
                details=f"DC: GPIO{GPIO_PINS.display_dc}, RST: GPIO{GPIO_PINS.display_reset}"
            ))

        except Exception as e:
            self.add_result(TestResult(
                name="Display Connection",
                status=TestStatus.FAIL,
                message=f"Display pin test failed: {e}"
            ))

    # ==================== System Tests ====================

    def test_power_voltages(self):
        """Check power supply voltages (requires multimeter)."""
        self.add_result(TestResult(
            name="Power Voltages",
            status=TestStatus.INFO,
            message="Manual check required with multimeter",
            details="""
Expected voltages:
  • Main PSU: 12V ±0.5V
  • Servo rail (PCA9685 V+): 5V ±0.25V
  • Logic rail: 5V ±0.25V
  • Display VCC: 3.3V ±0.1V
  • Jetson barrel jack: 19V ±0.5V (if using Jetson)
            """
        ))

    def test_thermal_status(self):
        """Check thermal status."""
        try:
            if PLATFORM == HardwarePlatform.JETSON:
                # Read Jetson thermal zones
                with open('/sys/class/thermal/thermal_zone0/temp', 'r') as f:
                    temp = int(f.read()) / 1000
                    status = TestStatus.PASS if temp < 70 else TestStatus.WARN
                    self.add_result(TestResult(
                        name="CPU Temperature",
                        status=status,
                        message=f"{temp:.1f}°C"
                    ))

            elif PLATFORM == HardwarePlatform.RASPBERRY_PI:
                # Read Pi CPU temperature
                with open('/sys/class/thermal/thermal_zone0/temp', 'r') as f:
                    temp = int(f.read()) / 1000
                    status = TestStatus.PASS if temp < 60 else TestStatus.WARN
                    self.add_result(TestResult(
                        name="CPU Temperature",
                        status=status,
                        message=f"{temp:.1f}°C"
                    ))

        except Exception as e:
            self.add_result(TestResult(
                name="CPU Temperature",
                status=TestStatus.SKIP,
                message="Unable to read temperature"
            ))

    # ==================== Main Test Sequence ====================

    async def run_all_tests(self, skip_servos: bool = False):
        """Run all hardware tests in sequence."""
        print("\n" + "="*60)
        print("ChatterPi Hardware Test Suite")
        print("="*60 + "\n")

        # Platform tests
        print("\n--- Platform Detection ---")
        self.test_platform_detection()

        # I2C tests
        print("\n--- I2C Bus Tests ---")
        if self.test_i2c_bus():
            self.test_i2c_devices()
            self.test_pca9685()

        # SPI tests
        print("\n--- SPI Bus Tests ---")
        self.test_spi_devices()

        # GPIO tests
        print("\n--- GPIO Tests ---")
        if self.test_gpio_setup():
            self.test_leds()
            self.test_buttons()

        # Display tests
        print("\n--- Display Tests ---")
        self.test_display_connection()

        # Servo tests
        if not skip_servos:
            print("\n--- Servo Tests ---")
            self.test_servo_movement()

        # Camera tests
        print("\n--- Camera Tests ---")
        self.test_realsense_camera()
        self.test_esp32_cam()

        # System tests
        print("\n--- System Tests ---")
        self.test_thermal_status()
        self.test_power_voltages()

        # Summary
        self.print_summary()

        # Cleanup
        if self.pca9685:
            for ch in range(16):
                self.pca9685.channels[ch].duty_cycle = 0
        cleanup_gpio()

    def print_summary(self):
        """Print test summary."""
        print("\n" + "="*60)
        print("Test Summary")
        print("="*60)

        passed = sum(1 for r in self.results if r.status == TestStatus.PASS)
        failed = sum(1 for r in self.results if r.status == TestStatus.FAIL)
        warned = sum(1 for r in self.results if r.status == TestStatus.WARN)
        skipped = sum(1 for r in self.results if r.status == TestStatus.SKIP)

        print(f"\n✅ Passed: {passed}")
        print(f"❌ Failed: {failed}")
        print(f"⚠️  Warnings: {warned}")
        print(f"⏭️  Skipped: {skipped}")

        if failed > 0:
            print("\n⚠️  HARDWARE ISSUES DETECTED - Review failed tests above")
        elif warned > 0:
            print("\n✅ Hardware mostly functional - Review warnings")
        else:
            print("\n✅ All hardware tests passed!")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description='ChatterPi Hardware Test Suite')
    parser.add_argument('-v', '--verbose', action='store_true',
                        help='Enable verbose output')
    parser.add_argument('--skip-servos', action='store_true',
                        help='Skip servo movement tests')
    parser.add_argument('--test-servo', type=int, metavar='CHANNEL',
                        help='Test specific servo channel (0-15)')

    args = parser.parse_args()

    tester = HardwareTester(verbose=args.verbose)

    if args.test_servo is not None:
        # Test specific servo
        print(f"\nTesting servo on channel {args.test_servo}")
        tester.test_gpio_setup()
        tester.test_i2c_bus()
        tester.test_pca9685()
        tester.test_servo_movement(args.test_servo)
        cleanup_gpio()
    else:
        # Run all tests
        asyncio.run(tester.run_all_tests(skip_servos=args.skip_servos))


if __name__ == "__main__":
    main()