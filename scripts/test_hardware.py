#!/usr/bin/env python3
"""
ChatterPi Hardware Test Suite
Comprehensive hardware testing for ChatterPi animatronic system
Version: 2.0.0
"""

import sys
import os
import time
import platform
import subprocess
import json
from typing import Dict, List, Optional, Tuple
from pathlib import Path
from dataclasses import dataclass
from enum import Enum

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Platform-specific imports
try:
    import RPi.GPIO as GPIO
    RASPBERRY_PI = True
except ImportError:
    RASPBERRY_PI = False
    GPIO = None

# Hardware imports
try:
    import cv2
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False
    print("⚠️  OpenCV not available - camera tests will be limited")

try:
    import pyaudio
    AUDIO_AVAILABLE = True
except ImportError:
    AUDIO_AVAILABLE = False
    print("⚠️  PyAudio not available - audio tests will be limited")

try:
    from adafruit_servokit import ServoKit
    import board
    import busio
    SERVO_AVAILABLE = True
except ImportError:
    SERVO_AVAILABLE = False
    print("⚠️  Servo libraries not available - servo tests will be limited")

try:
    import pyrealsense2 as rs
    REALSENSE_AVAILABLE = True
except ImportError:
    REALSENSE_AVAILABLE = False

# Console colors
class Colors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'

class TestStatus(Enum):
    PASSED = "✓"
    FAILED = "✗"
    SKIPPED = "⊘"
    WARNING = "⚠"

@dataclass
class TestResult:
    name: str
    status: TestStatus
    message: str
    details: Optional[Dict] = None

class HardwareTest:
    """Main hardware testing class"""

    def __init__(self):
        self.results: List[TestResult] = []
        self.platform = self._detect_platform()
        print(f"{Colors.HEADER}{'='*60}{Colors.ENDC}")
        print(f"{Colors.BOLD}ChatterPi Hardware Test Suite{Colors.ENDC}")
        print(f"Platform: {self.platform}")
        print(f"{Colors.HEADER}{'='*60}{Colors.ENDC}\n")

    def _detect_platform(self) -> str:
        """Detect the hardware platform"""
        if os.path.exists('/etc/nv_tegra_release'):
            return "NVIDIA Jetson"
        elif os.path.exists('/proc/device-tree/model'):
            try:
                with open('/proc/device-tree/model', 'r') as f:
                    model = f.read()
                    if 'Raspberry Pi' in model:
                        return f"Raspberry Pi ({model.strip()})"
            except:
                pass
        return f"Generic Linux ({platform.machine()})"

    def add_result(self, result: TestResult):
        """Add a test result"""
        self.results.append(result)
        status_color = {
            TestStatus.PASSED: Colors.OKGREEN,
            TestStatus.FAILED: Colors.FAIL,
            TestStatus.SKIPPED: Colors.WARNING,
            TestStatus.WARNING: Colors.WARNING
        }.get(result.status, Colors.ENDC)

        print(f"{status_color}[{result.status.value}]{Colors.ENDC} {result.name}")
        if result.message:
            print(f"    {result.message}")
        if result.details:
            for key, value in result.details.items():
                print(f"    - {key}: {value}")

    def test_i2c(self) -> TestResult:
        """Test I2C communication and detect devices"""
        print(f"\n{Colors.BOLD}Testing I2C Communication...{Colors.ENDC}")

        i2c_buses = []
        detected_devices = {}

        # Find available I2C buses
        for i in range(10):
            if os.path.exists(f'/dev/i2c-{i}'):
                i2c_buses.append(i)

        if not i2c_buses:
            return TestResult(
                name="I2C Communication",
                status=TestStatus.FAILED,
                message="No I2C buses found",
                details={"advice": "Enable I2C in raspi-config or system settings"}
            )

        # Scan each bus for devices
        for bus in i2c_buses:
            try:
                result = subprocess.run(
                    ['i2cdetect', '-y', str(bus)],
                    capture_output=True,
                    text=True,
                    timeout=5
                )

                if result.returncode == 0:
                    lines = result.stdout.strip().split('\n')[1:]
                    devices = []

                    for line in lines:
                        parts = line.split()
                        if len(parts) > 1:
                            for part in parts[1:]:
                                if part != '--' and part != 'UU':
                                    try:
                                        addr = int(part, 16)
                                        devices.append(f"0x{addr:02x}")
                                    except ValueError:
                                        pass

                    if devices:
                        detected_devices[f"Bus {bus}"] = devices

                        # Check for PCA9685 (servo controller)
                        if "0x40" in devices or "0x70" in devices:
                            print(f"    Found PCA9685 servo controller on bus {bus}")
            except subprocess.TimeoutExpired:
                print(f"    Bus {bus}: Timeout during scan")
            except Exception as e:
                print(f"    Bus {bus}: Error - {e}")

        if detected_devices:
            return TestResult(
                name="I2C Communication",
                status=TestStatus.PASSED,
                message=f"Found {len(i2c_buses)} I2C buses",
                details=detected_devices
            )
        else:
            return TestResult(
                name="I2C Communication",
                status=TestStatus.WARNING,
                message=f"I2C buses available but no devices detected",
                details={"buses": i2c_buses}
            )

    def test_servo_controller(self) -> TestResult:
        """Test PCA9685 servo controller"""
        print(f"\n{Colors.BOLD}Testing Servo Controller...{Colors.ENDC}")

        if not SERVO_AVAILABLE:
            return TestResult(
                name="Servo Controller",
                status=TestStatus.SKIPPED,
                message="Servo libraries not installed"
            )

        try:
            # Try to initialize servo controller
            from adafruit_pca9685 import PCA9685

            i2c = busio.I2C(board.SCL, board.SDA)
            pca = PCA9685(i2c)
            pca.frequency = 50  # 50Hz for servos

            # Test servo movement (channel 0)
            print("    Testing servo on channel 0...")
            kit = ServoKit(channels=16)

            # Move servo to different positions
            positions = [90, 45, 135, 90]
            for pos in positions:
                kit.servo[0].angle = pos
                print(f"    Servo position: {pos}°")
                time.sleep(0.5)

            # Reset to center
            kit.servo[0].angle = 90

            return TestResult(
                name="Servo Controller",
                status=TestStatus.PASSED,
                message="PCA9685 controller operational",
                details={"channels": 16, "frequency": "50Hz"}
            )

        except Exception as e:
            return TestResult(
                name="Servo Controller",
                status=TestStatus.FAILED,
                message=f"Controller error: {str(e)}",
                details={"advice": "Check I2C connections and PCA9685 power"}
            )

    def test_camera(self) -> TestResult:
        """Test camera availability and capture"""
        print(f"\n{Colors.BOLD}Testing Camera...{Colors.ENDC}")

        if not CV2_AVAILABLE:
            return TestResult(
                name="Camera",
                status=TestStatus.SKIPPED,
                message="OpenCV not installed"
            )

        camera_info = {}
        working_cameras = []

        # Test USB cameras
        for i in range(4):
            try:
                cap = cv2.VideoCapture(i)
                if cap.isOpened():
                    ret, frame = cap.read()
                    if ret and frame is not None:
                        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                        fps = int(cap.get(cv2.CAP_PROP_FPS))

                        camera_info[f"Camera {i}"] = f"{width}x{height} @ {fps}fps"
                        working_cameras.append(i)
                        print(f"    Camera {i}: {width}x{height} @ {fps}fps")
                    cap.release()
            except Exception as e:
                pass

        # Test Raspberry Pi camera (if on Pi)
        if RASPBERRY_PI and not working_cameras:
            try:
                # Try libcamera
                result = subprocess.run(
                    ['libcamera-hello', '--list-cameras'],
                    capture_output=True,
                    text=True,
                    timeout=5
                )
                if "Available cameras" in result.stdout:
                    camera_info["Pi Camera"] = "Available via libcamera"
                    print("    Pi Camera detected via libcamera")
            except:
                pass

        if working_cameras or camera_info:
            return TestResult(
                name="Camera",
                status=TestStatus.PASSED,
                message=f"Found {len(working_cameras)} camera(s)",
                details=camera_info
            )
        else:
            return TestResult(
                name="Camera",
                status=TestStatus.FAILED,
                message="No cameras detected",
                details={"advice": "Check camera connections and drivers"}
            )

    def test_realsense(self) -> TestResult:
        """Test Intel RealSense camera if available"""
        print(f"\n{Colors.BOLD}Testing RealSense Camera...{Colors.ENDC}")

        if not REALSENSE_AVAILABLE:
            return TestResult(
                name="RealSense Camera",
                status=TestStatus.SKIPPED,
                message="RealSense SDK not installed"
            )

        try:
            ctx = rs.context()
            devices = ctx.query_devices()

            if len(devices) == 0:
                return TestResult(
                    name="RealSense Camera",
                    status=TestStatus.WARNING,
                    message="No RealSense devices connected"
                )

            device_info = {}
            for dev in devices:
                name = dev.get_info(rs.camera_info.name)
                serial = dev.get_info(rs.camera_info.serial_number)
                firmware = dev.get_info(rs.camera_info.firmware_version)
                device_info[name] = f"Serial: {serial}, FW: {firmware}"

                print(f"    {name}")
                print(f"      Serial: {serial}")
                print(f"      Firmware: {firmware}")

            # Try to start pipeline
            pipeline = rs.pipeline()
            config = rs.config()
            config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 30)
            config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)

            pipeline.start(config)

            # Get a few frames
            for _ in range(5):
                frames = pipeline.wait_for_frames()
                depth_frame = frames.get_depth_frame()
                color_frame = frames.get_color_frame()

                if depth_frame and color_frame:
                    print(f"      Depth: {depth_frame.get_width()}x{depth_frame.get_height()}")
                    print(f"      Color: {color_frame.get_width()}x{color_frame.get_height()}")
                    break

            pipeline.stop()

            return TestResult(
                name="RealSense Camera",
                status=TestStatus.PASSED,
                message=f"Found {len(devices)} RealSense device(s)",
                details=device_info
            )

        except Exception as e:
            return TestResult(
                name="RealSense Camera",
                status=TestStatus.FAILED,
                message=f"RealSense error: {str(e)}"
            )

    def test_audio(self) -> TestResult:
        """Test audio input and output devices"""
        print(f"\n{Colors.BOLD}Testing Audio Devices...{Colors.ENDC}")

        audio_info = {}

        # Test with ALSA
        try:
            # Check playback devices
            result = subprocess.run(
                ['aplay', '-l'],
                capture_output=True,
                text=True
            )
            if result.returncode == 0:
                playback_cards = result.stdout.count('card')
                audio_info["Playback devices"] = playback_cards
                print(f"    Found {playback_cards} playback device(s)")

            # Check recording devices
            result = subprocess.run(
                ['arecord', '-l'],
                capture_output=True,
                text=True
            )
            if result.returncode == 0:
                recording_cards = result.stdout.count('card')
                audio_info["Recording devices"] = recording_cards
                print(f"    Found {recording_cards} recording device(s)")

        except Exception as e:
            pass

        # Test with PyAudio if available
        if AUDIO_AVAILABLE:
            try:
                p = pyaudio.PyAudio()

                # List devices
                input_devices = 0
                output_devices = 0

                for i in range(p.get_device_count()):
                    info = p.get_device_info_by_index(i)
                    if info['maxInputChannels'] > 0:
                        input_devices += 1
                        print(f"    Input: {info['name']}")
                    if info['maxOutputChannels'] > 0:
                        output_devices += 1
                        print(f"    Output: {info['name']}")

                audio_info["PyAudio input"] = input_devices
                audio_info["PyAudio output"] = output_devices

                p.terminate()
            except Exception as e:
                print(f"    PyAudio error: {e}")

        # Play test tone
        try:
            print("    Playing test tone...")
            subprocess.run(
                ['speaker-test', '-t', 'sine', '-f', '1000', '-l', '1'],
                capture_output=True,
                timeout=2
            )
            audio_info["Test tone"] = "Success"
        except:
            audio_info["Test tone"] = "Failed"

        if audio_info:
            status = TestStatus.PASSED if audio_info.get("Playback devices", 0) > 0 else TestStatus.WARNING
            return TestResult(
                name="Audio Devices",
                status=status,
                message="Audio system detected",
                details=audio_info
            )
        else:
            return TestResult(
                name="Audio Devices",
                status=TestStatus.FAILED,
                message="No audio devices found"
            )

    def test_gpio(self) -> TestResult:
        """Test GPIO access (Raspberry Pi only)"""
        print(f"\n{Colors.BOLD}Testing GPIO...{Colors.ENDC}")

        if not RASPBERRY_PI:
            return TestResult(
                name="GPIO",
                status=TestStatus.SKIPPED,
                message="Not on Raspberry Pi"
            )

        try:
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)

            # Test a safe GPIO pin (LED indicator)
            test_pin = 17
            GPIO.setup(test_pin, GPIO.OUT)

            # Blink test
            print(f"    Testing GPIO {test_pin}...")
            for _ in range(3):
                GPIO.output(test_pin, GPIO.HIGH)
                time.sleep(0.1)
                GPIO.output(test_pin, GPIO.LOW)
                time.sleep(0.1)

            GPIO.cleanup()

            return TestResult(
                name="GPIO",
                status=TestStatus.PASSED,
                message="GPIO access working",
                details={"test_pin": test_pin}
            )

        except Exception as e:
            return TestResult(
                name="GPIO",
                status=TestStatus.FAILED,
                message=f"GPIO error: {str(e)}",
                details={"advice": "Check GPIO permissions"}
            )

    def test_system_resources(self) -> TestResult:
        """Test system resources"""
        print(f"\n{Colors.BOLD}Testing System Resources...{Colors.ENDC}")

        try:
            # Memory
            with open('/proc/meminfo', 'r') as f:
                lines = f.readlines()
                mem_total = int(lines[0].split()[1]) / 1024 / 1024  # GB
                mem_available = int(lines[2].split()[1]) / 1024 / 1024  # GB

            # CPU
            cpu_count = os.cpu_count()
            load_avg = os.getloadavg()

            # Disk
            statvfs = os.statvfs('/')
            disk_total = statvfs.f_blocks * statvfs.f_frsize / 1024 / 1024 / 1024  # GB
            disk_free = statvfs.f_available * statvfs.f_frsize / 1024 / 1024 / 1024  # GB

            # Temperature (if available)
            temp = None
            if os.path.exists('/sys/class/thermal/thermal_zone0/temp'):
                with open('/sys/class/thermal/thermal_zone0/temp', 'r') as f:
                    temp = int(f.read()) / 1000

            details = {
                "Memory": f"{mem_available:.1f}/{mem_total:.1f} GB available",
                "CPU": f"{cpu_count} cores, load: {load_avg[0]:.2f}",
                "Disk": f"{disk_free:.1f}/{disk_total:.1f} GB free"
            }

            if temp:
                details["Temperature"] = f"{temp:.1f}°C"

            # Check if resources are adequate
            if mem_available < 0.5:
                status = TestStatus.WARNING
                message = "Low memory available"
            elif disk_free < 1:
                status = TestStatus.WARNING
                message = "Low disk space"
            elif temp and temp > 80:
                status = TestStatus.WARNING
                message = "High temperature"
            else:
                status = TestStatus.PASSED
                message = "System resources adequate"

            return TestResult(
                name="System Resources",
                status=status,
                message=message,
                details=details
            )

        except Exception as e:
            return TestResult(
                name="System Resources",
                status=TestStatus.FAILED,
                message=f"Error checking resources: {str(e)}"
            )

    def test_network(self) -> TestResult:
        """Test network connectivity"""
        print(f"\n{Colors.BOLD}Testing Network...{Colors.ENDC}")

        network_info = {}

        try:
            # Get IP addresses
            import socket
            hostname = socket.gethostname()
            local_ip = socket.gethostbyname(hostname)
            network_info["Hostname"] = hostname
            network_info["Local IP"] = local_ip

            # Test internet connectivity
            try:
                socket.create_connection(("8.8.8.8", 53), timeout=3)
                network_info["Internet"] = "Connected"
                internet_ok = True
            except:
                network_info["Internet"] = "Not connected"
                internet_ok = False

            # Test OpenAI API endpoint
            if internet_ok:
                try:
                    import urllib.request
                    response = urllib.request.urlopen('https://api.openai.com', timeout=5)
                    network_info["OpenAI API"] = "Reachable"
                except:
                    network_info["OpenAI API"] = "Not reachable"

            return TestResult(
                name="Network",
                status=TestStatus.PASSED if internet_ok else TestStatus.WARNING,
                message="Network configured",
                details=network_info
            )

        except Exception as e:
            return TestResult(
                name="Network",
                status=TestStatus.FAILED,
                message=f"Network error: {str(e)}"
            )

    def run_all_tests(self):
        """Run all hardware tests"""
        tests = [
            self.test_system_resources,
            self.test_network,
            self.test_i2c,
            self.test_servo_controller,
            self.test_camera,
            self.test_realsense,
            self.test_audio,
            self.test_gpio
        ]

        for test in tests:
            result = test()
            self.add_result(result)
            time.sleep(0.5)  # Brief pause between tests

        self.print_summary()

    def print_summary(self):
        """Print test summary"""
        print(f"\n{Colors.HEADER}{'='*60}{Colors.ENDC}")
        print(f"{Colors.BOLD}Test Summary{Colors.ENDC}")
        print(f"{Colors.HEADER}{'='*60}{Colors.ENDC}")

        passed = sum(1 for r in self.results if r.status == TestStatus.PASSED)
        failed = sum(1 for r in self.results if r.status == TestStatus.FAILED)
        skipped = sum(1 for r in self.results if r.status == TestStatus.SKIPPED)
        warnings = sum(1 for r in self.results if r.status == TestStatus.WARNING)

        print(f"{Colors.OKGREEN}Passed:  {passed}{Colors.ENDC}")
        print(f"{Colors.FAIL}Failed:  {failed}{Colors.ENDC}")
        print(f"{Colors.WARNING}Warning: {warnings}{Colors.ENDC}")
        print(f"{Colors.WARNING}Skipped: {skipped}{Colors.ENDC}")

        if failed == 0:
            print(f"\n{Colors.OKGREEN}{Colors.BOLD}✓ All critical tests passed!{Colors.ENDC}")
            print("Your ChatterPi hardware is ready for operation.")
        else:
            print(f"\n{Colors.FAIL}{Colors.BOLD}✗ Some tests failed.{Colors.ENDC}")
            print("Please check the failed components before running ChatterPi.")

        # Save results to file
        self.save_results()

    def save_results(self):
        """Save test results to JSON file"""
        results_dir = PROJECT_ROOT / "test_results"
        results_dir.mkdir(exist_ok=True)

        timestamp = time.strftime("%Y%m%d_%H%M%S")
        results_file = results_dir / f"hardware_test_{timestamp}.json"

        results_data = {
            "timestamp": timestamp,
            "platform": self.platform,
            "results": [
                {
                    "name": r.name,
                    "status": r.status.name,
                    "message": r.message,
                    "details": r.details
                }
                for r in self.results
            ]
        }

        with open(results_file, 'w') as f:
            json.dump(results_data, f, indent=2)

        print(f"\nResults saved to: {results_file}")


def main():
    """Main entry point"""
    print(f"{Colors.OKCYAN}")
    print(r"   _____ _           _   _            ____  _ ")
    print(r"  / ____| |         | | | |          |  _ \(_)")
    print(r" | |    | |__   __ _| |_| |_ ___ _ __| |_) |_ ")
    print(r" | |    | '_ \ / _` | __| __/ _ \ '__|  _ <| |")
    print(r" | |____| | | | (_| | |_| ||  __/ |  | |_) | |")
    print(r"  \_____|_| |_|\__,_|\__|\__\___|_|  |____/|_|")
    print(f"{Colors.ENDC}")
    print("            Hardware Test Suite v2.0")
    print("")

    tester = HardwareTest()

    # Check for command line arguments
    if len(sys.argv) > 1:
        if sys.argv[1] == "--quick":
            # Quick test - only essential components
            print("Running quick test...\n")
            tester.add_result(tester.test_system_resources())
            tester.add_result(tester.test_i2c())
            tester.add_result(tester.test_camera())
            tester.print_summary()
        elif sys.argv[1] == "--servo":
            # Test servo only
            tester.add_result(tester.test_i2c())
            tester.add_result(tester.test_servo_controller())
            tester.print_summary()
        else:
            print("Usage: test_hardware.py [--quick|--servo]")
    else:
        # Full test suite
        tester.run_all_tests()


if __name__ == "__main__":
    main()