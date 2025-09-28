"""
Async servo controller with hardware abstraction for Jetson and Raspberry Pi.

This module provides a production-ready servo control system with:
- Hardware abstraction for PCA9685 (I2C) and Keyestudio (GPIO PWM)
- Exponential smoothing and bezier curve interpolation
- Concurrent servo movements with asyncio
- Safety limits and emergency stop
- Calibration and offset adjustments
"""

import asyncio
import time
import math
import platform
import warnings
from abc import ABC, abstractmethod
from typing import Optional, Dict, Any, List, Tuple, Callable
from enum import Enum
from dataclasses import dataclass, field
import logging
import numpy as np
from pathlib import Path
from contextlib import asynccontextmanager
import json

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ==================== Enums and Data Classes ====================

class ServoType(str, Enum):
    """Servo types in the system."""
    JAW = "jaw"
    PAN = "pan"
    TILT = "tilt"
    CUSTOM = "custom"


class InterpolationType(str, Enum):
    """Movement interpolation types."""
    LINEAR = "linear"
    EXPONENTIAL = "exponential"
    BEZIER_CUBIC = "bezier_cubic"
    BEZIER_QUAD = "bezier_quad"
    SINE_WAVE = "sine_wave"
    EASE_IN_OUT = "ease_in_out"


class PlatformType(str, Enum):
    """Hardware platform types."""
    JETSON = "jetson"
    RASPBERRY_PI = "raspberry_pi"
    MOCK = "mock"


@dataclass
class ServoConfig:
    """Configuration for a single servo."""
    channel: int
    min_angle: float = 0.0
    max_angle: float = 180.0
    min_pulse_us: int = 500  # microseconds
    max_pulse_us: int = 2500  # microseconds
    initial_angle: float = 90.0
    inverted: bool = False
    offset: float = 0.0  # Calibration offset
    speed_limit: float = 360.0  # degrees per second
    acceleration_limit: float = 720.0  # degrees per second squared


@dataclass
class ServoState:
    """Current state of a servo."""
    current_angle: float
    target_angle: float
    velocity: float = 0.0
    acceleration: float = 0.0
    last_update: float = field(default_factory=time.time)
    is_moving: bool = False
    interpolation_progress: float = 0.0
    interpolation_type: InterpolationType = InterpolationType.EXPONENTIAL
    movement_start_time: float = 0.0
    movement_duration: float = 0.0
    start_angle: float = 0.0


@dataclass
class MovementCommand:
    """Command for servo movement."""
    servo_type: ServoType
    target_angle: float
    duration: Optional[float] = None  # If set, overrides speed
    speed: float = 1.0  # Multiplier for default speed
    interpolation: InterpolationType = InterpolationType.EXPONENTIAL
    callback: Optional[Callable] = None


# ==================== Abstract Base Class ====================

class ServoDriver(ABC):
    """Abstract base class for servo drivers."""

    def __init__(self, name: str = "ServoDriver"):
        self.name = name
        self._initialized = False
        self._angles: Dict[int, float] = {}

    @abstractmethod
    async def initialize(self) -> None:
        """Initialize the servo driver."""
        pass

    @abstractmethod
    async def set_angle(self, channel: int, angle: float) -> None:
        """Set servo angle."""
        pass

    @abstractmethod
    async def get_angle(self, channel: int) -> Optional[float]:
        """Get current servo angle."""
        pass

    @abstractmethod
    async def set_pwm(self, channel: int, pulse_us: int) -> None:
        """Set PWM pulse width in microseconds."""
        pass

    @abstractmethod
    async def cleanup(self) -> None:
        """Cleanup resources."""
        pass

    @abstractmethod
    async def emergency_stop(self) -> None:
        """Emergency stop all servos."""
        pass

    def angle_to_pulse(self, angle: float, config: ServoConfig) -> int:
        """Convert angle to pulse width in microseconds."""
        if config.inverted:
            angle = config.max_angle - (angle - config.min_angle)

        angle = angle + config.offset
        angle = max(config.min_angle, min(angle, config.max_angle))

        ratio = (angle - config.min_angle) / (config.max_angle - config.min_angle)
        pulse_us = int(config.min_pulse_us + ratio * (config.max_pulse_us - config.min_pulse_us))

        return pulse_us


# ==================== PCA9685 Driver for Jetson ====================

class PCA9685Driver(ServoDriver):
    """Servo driver for Jetson using PCA9685 I2C PWM controller."""

    def __init__(self, address: int = 0x40, frequency: int = 50, i2c_bus: int = 1):
        super().__init__("PCA9685Driver")
        self.address = address
        self.frequency = frequency
        self.i2c_bus = i2c_bus
        self.pca = None

    async def initialize(self) -> None:
        """Initialize the PCA9685."""
        try:
            from adafruit_pca9685 import PCA9685
            import board
            import busio

            # Create I2C bus
            if self.i2c_bus == 1:
                i2c = busio.I2C(board.SCL, board.SDA)
            else:
                # For other I2C buses, might need custom pin mapping
                i2c = busio.I2C(board.SCL, board.SDA)

            # Initialize PCA9685
            self.pca = PCA9685(i2c, address=self.address)
            self.pca.frequency = self.frequency

            self._initialized = True
            logger.info(f"PCA9685 initialized at address 0x{self.address:02x}, frequency {self.frequency}Hz")

        except ImportError:
            logger.error("adafruit-circuitpython-pca9685 not installed")
            raise
        except Exception as e:
            logger.error(f"Failed to initialize PCA9685: {e}")
            raise

    async def set_angle(self, channel: int, angle: float) -> None:
        """Set servo angle using PCA9685."""
        if not self._initialized or self.pca is None:
            logger.warning("PCA9685 not initialized")
            return

        if channel < 0 or channel > 15:
            logger.error(f"Invalid channel {channel} for PCA9685")
            return

        self._angles[channel] = angle

    async def get_angle(self, channel: int) -> Optional[float]:
        """Get current servo angle."""
        return self._angles.get(channel)

    async def set_pwm(self, channel: int, pulse_us: int) -> None:
        """Set PWM pulse width in microseconds."""
        if not self._initialized or self.pca is None:
            return

        try:
            # Convert microseconds to PCA9685 duty cycle
            # PCA9685 has 12-bit resolution (0-4095)
            period_us = 1000000 / self.frequency
            duty_cycle = int((pulse_us / period_us) * 4095)

            # Set PWM
            self.pca.channels[channel].duty_cycle = duty_cycle

        except Exception as e:
            logger.error(f"Failed to set PWM on channel {channel}: {e}")

    async def emergency_stop(self) -> None:
        """Stop all servos."""
        if self.pca:
            for i in range(16):
                try:
                    self.pca.channels[i].duty_cycle = 0
                except:
                    pass

    async def cleanup(self) -> None:
        """Cleanup PCA9685 resources."""
        if self.pca:
            await self.emergency_stop()
            self.pca.deinit()
            self._initialized = False


# ==================== Keyestudio Driver for Raspberry Pi ====================

class KeyestudioDriver(ServoDriver):
    """Servo driver for Raspberry Pi using Keyestudio PWM shield (GPIO PWM)."""

    def __init__(self, servo_pins: Dict[int, int], frequency: int = 50):
        super().__init__("KeyestudioDriver")
        self.servo_pins = servo_pins  # Maps channel to GPIO pin
        self.frequency = frequency
        self.servos: Dict[int, Any] = {}

    async def initialize(self) -> None:
        """Initialize GPIO PWM for Keyestudio shield."""
        try:
            import RPi.GPIO as GPIO
            self.GPIO = GPIO

            # Set GPIO mode
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)

            # Initialize PWM on each pin
            for channel, pin in self.servo_pins.items():
                GPIO.setup(pin, GPIO.OUT)
                pwm = GPIO.PWM(pin, self.frequency)
                pwm.start(0)
                self.servos[channel] = pwm

            self._initialized = True
            logger.info(f"Keyestudio driver initialized with {len(self.servo_pins)} servos")

        except ImportError:
            # Try gpiozero as alternative
            try:
                from gpiozero import Servo
                from gpiozero.pins.pigpio import PiGPIOFactory

                # Use pigpio for better PWM accuracy
                factory = PiGPIOFactory()

                for channel, pin in self.servo_pins.items():
                    servo = Servo(pin, pin_factory=factory)
                    self.servos[channel] = servo

                self._initialized = True
                logger.info(f"Keyestudio driver initialized using gpiozero with {len(self.servo_pins)} servos")

            except ImportError:
                logger.error("Neither RPi.GPIO nor gpiozero installed")
                raise
        except Exception as e:
            logger.error(f"Failed to initialize Keyestudio driver: {e}")
            raise

    async def set_angle(self, channel: int, angle: float) -> None:
        """Set servo angle using GPIO PWM."""
        if not self._initialized or channel not in self.servos:
            return

        self._angles[channel] = angle

    async def get_angle(self, channel: int) -> Optional[float]:
        """Get current servo angle."""
        return self._angles.get(channel)

    async def set_pwm(self, channel: int, pulse_us: int) -> None:
        """Set PWM pulse width in microseconds."""
        if not self._initialized or channel not in self.servos:
            return

        try:
            servo = self.servos[channel]

            if hasattr(servo, 'ChangeDutyCycle'):
                # RPi.GPIO PWM
                duty_cycle = (pulse_us / 1000.0) * self.frequency / 10.0
                servo.ChangeDutyCycle(duty_cycle)
            else:
                # gpiozero Servo
                # Convert pulse width to -1 to 1 range
                # Assuming standard 1ms-2ms pulse range
                value = (pulse_us - 1500) / 500.0
                value = max(-1, min(1, value))
                servo.value = value

        except Exception as e:
            logger.error(f"Failed to set PWM on channel {channel}: {e}")

    async def emergency_stop(self) -> None:
        """Stop all servos."""
        for servo in self.servos.values():
            try:
                if hasattr(servo, 'ChangeDutyCycle'):
                    servo.ChangeDutyCycle(0)
                else:
                    servo.value = None
            except:
                pass

    async def cleanup(self) -> None:
        """Cleanup GPIO resources."""
        await self.emergency_stop()

        if hasattr(self, 'GPIO'):
            for servo in self.servos.values():
                if hasattr(servo, 'stop'):
                    servo.stop()
            self.GPIO.cleanup()
        else:
            for servo in self.servos.values():
                if hasattr(servo, 'close'):
                    servo.close()

        self._initialized = False


# ==================== Mock Driver for Testing ====================

class MockDriver(ServoDriver):
    """Mock servo driver for testing without hardware."""

    def __init__(self):
        super().__init__("MockDriver")
        self._pulses: Dict[int, int] = {}

    async def initialize(self) -> None:
        """Initialize mock driver."""
        self._initialized = True
        logger.info("Mock servo driver initialized")

    async def set_angle(self, channel: int, angle: float) -> None:
        """Set mock servo angle."""
        self._angles[channel] = angle
        logger.debug(f"Mock: Set channel {channel} to {angle:.2f}°")

    async def get_angle(self, channel: int) -> Optional[float]:
        """Get mock servo angle."""
        return self._angles.get(channel, 0.0)

    async def set_pwm(self, channel: int, pulse_us: int) -> None:
        """Set mock PWM pulse width."""
        self._pulses[channel] = pulse_us
        logger.debug(f"Mock: Set channel {channel} to {pulse_us}us pulse")

    async def emergency_stop(self) -> None:
        """Mock emergency stop."""
        logger.info("Mock: Emergency stop triggered")
        self._angles.clear()
        self._pulses.clear()

    async def cleanup(self) -> None:
        """Cleanup mock resources."""
        self._initialized = False
        logger.info("Mock servo driver cleaned up")


# ==================== Smoothing and Interpolation ====================

class SmoothingAlgorithm:
    """Advanced smoothing algorithms for natural servo movements."""

    @staticmethod
    def exponential_smoothing(current: float, target: float, alpha: float = 0.3) -> float:
        """
        Apply exponential smoothing.

        Args:
            current: Current value
            target: Target value
            alpha: Smoothing factor (0=no change, 1=instant)
        """
        return current + (target - current) * alpha

    @staticmethod
    def bezier_cubic(t: float, p0: float, p1: float, p2: float, p3: float) -> float:
        """
        Cubic Bezier interpolation.

        Args:
            t: Progress (0 to 1)
            p0: Start point
            p1: Control point 1
            p2: Control point 2
            p3: End point
        """
        t2 = t * t
        t3 = t2 * t
        mt = 1 - t
        mt2 = mt * mt
        mt3 = mt2 * mt

        return mt3 * p0 + 3 * mt2 * t * p1 + 3 * mt * t2 * p2 + t3 * p3

    @staticmethod
    def bezier_quad(t: float, p0: float, p1: float, p2: float) -> float:
        """
        Quadratic Bezier interpolation.

        Args:
            t: Progress (0 to 1)
            p0: Start point
            p1: Control point
            p2: End point
        """
        mt = 1 - t
        return mt * mt * p0 + 2 * mt * t * p1 + t * t * p2

    @staticmethod
    def ease_in_out_cubic(t: float) -> float:
        """
        Cubic ease-in-out interpolation.

        Args:
            t: Progress (0 to 1)
        """
        if t < 0.5:
            return 4 * t * t * t
        else:
            p = 2 * t - 2
            return 1 + p * p * p / 2

    @staticmethod
    def sine_wave_interpolation(t: float) -> float:
        """
        Sine wave interpolation for smooth acceleration/deceleration.

        Args:
            t: Progress (0 to 1)
        """
        return (1 - math.cos(t * math.pi)) / 2

    @staticmethod
    def apply_interpolation(
        start: float,
        end: float,
        progress: float,
        interpolation_type: InterpolationType
    ) -> float:
        """
        Apply specified interpolation between values.

        Args:
            start: Start value
            end: End value
            progress: Progress (0 to 1)
            interpolation_type: Type of interpolation
        """
        if interpolation_type == InterpolationType.LINEAR:
            return start + (end - start) * progress

        elif interpolation_type == InterpolationType.EXPONENTIAL:
            # Use exponential smoothing with dynamic alpha based on progress
            alpha = progress * 0.5  # Max alpha of 0.5
            return start + (end - start) * alpha

        elif interpolation_type == InterpolationType.BEZIER_CUBIC:
            # Create smooth S-curve with control points
            p1 = start + (end - start) * 0.25
            p2 = start + (end - start) * 0.75
            return SmoothingAlgorithm.bezier_cubic(progress, start, p1, p2, end)

        elif interpolation_type == InterpolationType.BEZIER_QUAD:
            # Simple curve with one control point
            control = (start + end) / 2
            return SmoothingAlgorithm.bezier_quad(progress, start, control, end)

        elif interpolation_type == InterpolationType.SINE_WAVE:
            t = SmoothingAlgorithm.sine_wave_interpolation(progress)
            return start + (end - start) * t

        elif interpolation_type == InterpolationType.EASE_IN_OUT:
            t = SmoothingAlgorithm.ease_in_out_cubic(progress)
            return start + (end - start) * t

        else:
            # Default to linear
            return start + (end - start) * progress


# ==================== Main Async Servo Controller ====================

class AsyncServoController:
    """
    Production-ready async servo controller with advanced features.

    Features:
    - Auto-detects platform and selects appropriate driver
    - Implements multiple smoothing algorithms
    - Handles concurrent servo updates
    - Provides safety limits and emergency stop
    - Supports calibration and offset adjustments
    """

    def __init__(
        self,
        servo_configs: Optional[Dict[ServoType, ServoConfig]] = None,
        driver: Optional[ServoDriver] = None,
        update_frequency: float = 60.0,
        default_interpolation: InterpolationType = InterpolationType.BEZIER_CUBIC,
        enable_safety_limits: bool = True
    ):
        """
        Initialize the async servo controller.

        Args:
            servo_configs: Configuration for each servo
            driver: Servo driver to use (auto-detected if None)
            update_frequency: Update loop frequency in Hz
            default_interpolation: Default movement interpolation type
            enable_safety_limits: Enable safety speed/acceleration limits
        """
        self.servo_configs = servo_configs or self._get_default_configs()
        self.driver = driver
        self.update_frequency = update_frequency
        self.update_interval = 1.0 / update_frequency
        self.default_interpolation = default_interpolation
        self.enable_safety_limits = enable_safety_limits

        self.states: Dict[ServoType, ServoState] = {}
        self.smoothing = SmoothingAlgorithm()

        self._running = False
        self._update_task: Optional[asyncio.Task] = None
        self._movement_queue: asyncio.Queue = asyncio.Queue()
        self._emergency_stop_event = asyncio.Event()
        self._calibration_mode = False

        # Statistics
        self.stats = {
            'total_movements': 0,
            'emergency_stops': 0,
            'errors': 0,
            'uptime': 0.0
        }
        self._start_time = 0.0

    def _get_default_configs(self) -> Dict[ServoType, ServoConfig]:
        """Get default servo configurations."""
        return {
            ServoType.JAW: ServoConfig(
                channel=0,
                min_angle=0,
                max_angle=45,
                initial_angle=0,
                speed_limit=180
            ),
            ServoType.PAN: ServoConfig(
                channel=1,
                min_angle=45,
                max_angle=135,
                initial_angle=90,
                speed_limit=90
            ),
            ServoType.TILT: ServoConfig(
                channel=2,
                min_angle=60,
                max_angle=120,
                initial_angle=90,
                speed_limit=90
            )
        }

    def _detect_platform(self) -> PlatformType:
        """Auto-detect the hardware platform."""
        # Check for Jetson
        if Path("/etc/nv_tegra_release").exists():
            return PlatformType.JETSON

        # Check for Raspberry Pi
        try:
            with open("/proc/cpuinfo", "r") as f:
                if "BCM" in f.read():
                    return PlatformType.RASPBERRY_PI
        except:
            pass

        # Check platform module
        system = platform.system().lower()
        machine = platform.machine().lower()

        if "aarch64" in machine and "tegra" in platform.release().lower():
            return PlatformType.JETSON
        elif "arm" in machine or "raspberry" in platform.node().lower():
            return PlatformType.RASPBERRY_PI

        # Default to mock
        return PlatformType.MOCK

    async def initialize(self) -> None:
        """Initialize the servo controller and driver."""
        # Create driver if not provided
        if not self.driver:
            platform_type = self._detect_platform()
            logger.info(f"Detected platform: {platform_type}")

            if platform_type == PlatformType.JETSON:
                self.driver = PCA9685Driver()
            elif platform_type == PlatformType.RASPBERRY_PI:
                # Map servo channels to GPIO pins for Keyestudio shield
                servo_pins = {
                    config.channel: 18 + config.channel
                    for config in self.servo_configs.values()
                }
                self.driver = KeyestudioDriver(servo_pins)
            else:
                logger.warning("Using mock driver for testing")
                self.driver = MockDriver()

        # Initialize driver
        await self.driver.initialize()

        # Initialize servo states
        for servo_type, config in self.servo_configs.items():
            self.states[servo_type] = ServoState(
                current_angle=config.initial_angle,
                target_angle=config.initial_angle,
                interpolation_type=self.default_interpolation
            )

            # Set initial position
            await self.driver.set_pwm(
                config.channel,
                self.driver.angle_to_pulse(config.initial_angle, config)
            )

        # Start update loop
        self._running = True
        self._start_time = time.time()
        self._update_task = asyncio.create_task(self._update_loop())

        logger.info(f"Servo controller initialized with {len(self.states)} servos")

    async def cleanup(self) -> None:
        """Cleanup servo controller and driver."""
        self._running = False

        if self._update_task:
            self._update_task.cancel()
            try:
                await self._update_task
            except asyncio.CancelledError:
                pass

        if self.driver:
            await self.driver.cleanup()

        # Update statistics
        if self._start_time > 0:
            self.stats['uptime'] = time.time() - self._start_time

        logger.info(f"Servo controller cleaned up. Stats: {self.stats}")

    async def move_to(
        self,
        servo_type: ServoType,
        angle: float,
        duration: Optional[float] = None,
        speed: float = 1.0,
        interpolation: Optional[InterpolationType] = None,
        wait: bool = False
    ) -> None:
        """
        Move servo to target angle.

        Args:
            servo_type: Which servo to move
            angle: Target angle in degrees
            duration: Movement duration in seconds (overrides speed)
            speed: Speed multiplier (0.1 to 10.0)
            interpolation: Interpolation type (uses default if None)
            wait: If True, wait for movement to complete
        """
        if servo_type not in self.states:
            logger.error(f"Unknown servo type: {servo_type}")
            return

        # Create movement command
        command = MovementCommand(
            servo_type=servo_type,
            target_angle=angle,
            duration=duration,
            speed=max(0.1, min(10.0, speed)),
            interpolation=interpolation or self.default_interpolation
        )

        # Add to queue
        await self._movement_queue.put(command)
        self.stats['total_movements'] += 1

        # Wait for completion if requested
        if wait:
            await self._wait_for_servo(servo_type)

    async def move_jaw(self, position: float, speed: float = 2.0) -> None:
        """
        Move jaw servo.

        Args:
            position: Jaw position (0=closed, 1=fully open)
            speed: Movement speed multiplier
        """
        if ServoType.JAW not in self.servo_configs:
            return

        config = self.servo_configs[ServoType.JAW]
        angle = config.min_angle + position * (config.max_angle - config.min_angle)
        await self.move_to(ServoType.JAW, angle, speed=speed)

    async def pan_head(self, angle: float, speed: float = 1.0) -> None:
        """
        Pan head horizontally.

        Args:
            angle: Pan angle in degrees
            speed: Movement speed multiplier
        """
        if ServoType.PAN in self.servo_configs:
            await self.move_to(ServoType.PAN, angle, speed=speed)

    async def tilt_head(self, angle: float, speed: float = 1.0) -> None:
        """
        Tilt head vertically.

        Args:
            angle: Tilt angle in degrees
            speed: Movement speed multiplier
        """
        if ServoType.TILT in self.servo_configs:
            await self.move_to(ServoType.TILT, angle, speed=speed)

    async def center_all(self, speed: float = 0.5) -> None:
        """
        Center all servos to their initial positions.

        Args:
            speed: Movement speed multiplier
        """
        tasks = []
        for servo_type, config in self.servo_configs.items():
            tasks.append(
                self.move_to(servo_type, config.initial_angle, speed=speed, wait=False)
            )
        await asyncio.gather(*tasks)

    async def emergency_stop(self) -> None:
        """Emergency stop all servos."""
        logger.warning("Emergency stop triggered!")
        self._emergency_stop_event.set()

        # Clear movement queue
        while not self._movement_queue.empty():
            try:
                self._movement_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        # Stop all servos at current position
        for servo_type, state in self.states.items():
            state.target_angle = state.current_angle
            state.velocity = 0.0
            state.acceleration = 0.0
            state.is_moving = False

        # Stop driver
        if self.driver:
            await self.driver.emergency_stop()

        self.stats['emergency_stops'] += 1

        # Clear emergency flag after a short delay
        await asyncio.sleep(0.1)
        self._emergency_stop_event.clear()

    async def calibrate_servo(
        self,
        servo_type: ServoType,
        offset: float
    ) -> None:
        """
        Calibrate servo with offset adjustment.

        Args:
            servo_type: Which servo to calibrate
            offset: Offset in degrees to add to all movements
        """
        if servo_type in self.servo_configs:
            self.servo_configs[servo_type].offset = offset
            logger.info(f"Calibrated {servo_type} with offset {offset}°")

    async def set_limits(
        self,
        servo_type: ServoType,
        min_angle: Optional[float] = None,
        max_angle: Optional[float] = None
    ) -> None:
        """
        Update servo angle limits.

        Args:
            servo_type: Which servo to update
            min_angle: New minimum angle
            max_angle: New maximum angle
        """
        if servo_type not in self.servo_configs:
            return

        config = self.servo_configs[servo_type]
        if min_angle is not None:
            config.min_angle = min_angle
        if max_angle is not None:
            config.max_angle = max_angle

        logger.info(f"Updated {servo_type} limits: [{config.min_angle}, {config.max_angle}]")

    def get_state(self, servo_type: ServoType) -> Optional[ServoState]:
        """Get current state of a servo."""
        return self.states.get(servo_type)

    def get_position(self, servo_type: ServoType) -> Optional[float]:
        """Get current position of a servo."""
        state = self.states.get(servo_type)
        return state.current_angle if state else None

    def is_moving(self, servo_type: Optional[ServoType] = None) -> bool:
        """Check if servo(s) are moving."""
        if servo_type:
            state = self.states.get(servo_type)
            return state.is_moving if state else False
        else:
            return any(state.is_moving for state in self.states.values())

    async def _wait_for_servo(self, servo_type: ServoType) -> None:
        """Wait for servo to stop moving."""
        while self.is_moving(servo_type):
            await asyncio.sleep(0.01)

    async def _update_loop(self) -> None:
        """Main update loop for servo movements."""
        while self._running:
            try:
                loop_start = time.time()

                # Check for emergency stop
                if self._emergency_stop_event.is_set():
                    await asyncio.sleep(0.1)
                    continue

                # Process movement commands
                while not self._movement_queue.empty():
                    try:
                        command = self._movement_queue.get_nowait()
                        await self._process_command(command)
                    except asyncio.QueueEmpty:
                        break

                # Update servo positions
                for servo_type, state in self.states.items():
                    if state.is_moving:
                        await self._update_servo(servo_type)

                # Maintain update rate
                elapsed = time.time() - loop_start
                if elapsed < self.update_interval:
                    await asyncio.sleep(self.update_interval - elapsed)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in update loop: {e}")
                self.stats['errors'] += 1
                await asyncio.sleep(0.1)

    async def _process_command(self, command: MovementCommand) -> None:
        """Process a movement command."""
        if command.servo_type not in self.states:
            return

        state = self.states[command.servo_type]
        config = self.servo_configs[command.servo_type]

        # Apply angle limits
        target_angle = max(config.min_angle, min(command.target_angle, config.max_angle))

        # Calculate movement parameters
        distance = abs(target_angle - state.current_angle)

        if distance < 0.1:  # Already at target
            return

        state.target_angle = target_angle
        state.start_angle = state.current_angle
        state.interpolation_type = command.interpolation
        state.movement_start_time = time.time()

        # Calculate duration
        if command.duration:
            state.movement_duration = command.duration
        else:
            # Calculate based on speed and limits
            max_speed = config.speed_limit * command.speed
            if self.enable_safety_limits:
                max_speed = min(max_speed, config.speed_limit)
            state.movement_duration = distance / max_speed

        state.is_moving = True
        state.interpolation_progress = 0.0

        # Execute callback if provided
        if command.callback:
            asyncio.create_task(command.callback())

    async def _update_servo(self, servo_type: ServoType) -> None:
        """Update single servo position."""
        state = self.states[servo_type]
        config = self.servo_configs[servo_type]

        # Calculate progress
        elapsed = time.time() - state.movement_start_time
        progress = min(1.0, elapsed / state.movement_duration if state.movement_duration > 0 else 1.0)

        # Apply interpolation
        new_angle = self.smoothing.apply_interpolation(
            state.start_angle,
            state.target_angle,
            progress,
            state.interpolation_type
        )

        # Apply safety limits if enabled
        if self.enable_safety_limits:
            # Limit velocity
            max_change = config.speed_limit * self.update_interval
            angle_change = new_angle - state.current_angle
            if abs(angle_change) > max_change:
                angle_change = max_change if angle_change > 0 else -max_change
                new_angle = state.current_angle + angle_change

        # Update state
        state.velocity = (new_angle - state.current_angle) / self.update_interval
        state.current_angle = new_angle
        state.interpolation_progress = progress

        # Send to hardware
        pulse_us = self.driver.angle_to_pulse(new_angle, config)
        await self.driver.set_pwm(config.channel, pulse_us)

        # Check if movement complete
        if progress >= 1.0 or abs(state.current_angle - state.target_angle) < 0.1:
            state.current_angle = state.target_angle
            state.is_moving = False
            state.velocity = 0.0
            state.interpolation_progress = 1.0


# ==================== Context Manager Support ====================

@asynccontextmanager
async def create_servo_controller(**kwargs):
    """
    Context manager for servo controller.

    Example:
        async with create_servo_controller() as controller:
            await controller.move_jaw(0.5)
    """
    controller = AsyncServoController(**kwargs)
    await controller.initialize()
    try:
        yield controller
    finally:
        await controller.cleanup()


# ==================== Main Entry Point (for testing) ====================

async def main():
    """Test the servo controller."""
    # Configure logging
    logging.basicConfig(
        level=logging.DEBUG,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # Create controller
    controller = AsyncServoController()

    try:
        await controller.initialize()

        # Test movements
        logger.info("Testing jaw movement...")
        await controller.move_jaw(1.0, speed=2.0)
        await asyncio.sleep(1)
        await controller.move_jaw(0.0, speed=2.0)
        await asyncio.sleep(1)

        logger.info("Testing pan movement...")
        await controller.pan_head(45, speed=1.0)
        await asyncio.sleep(1)
        await controller.pan_head(135, speed=1.0)
        await asyncio.sleep(1)

        logger.info("Testing concurrent movements...")
        await asyncio.gather(
            controller.move_jaw(0.5),
            controller.pan_head(90),
            controller.tilt_head(90)
        )
        await asyncio.sleep(2)

        logger.info("Centering all servos...")
        await controller.center_all()
        await asyncio.sleep(2)

    finally:
        await controller.cleanup()


if __name__ == "__main__":
    asyncio.run(main())