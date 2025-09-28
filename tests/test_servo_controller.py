"""
Comprehensive tests for the async servo controller with hardware abstraction.
"""

import asyncio
import pytest
import time
from unittest.mock import Mock, AsyncMock, patch, MagicMock
from typing import Dict

import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent.parent))

from chatterpi_ai.hardware.servo_controller import (
    AsyncServoController,
    ServoDriver,
    MockDriver,
    PCA9685Driver,
    KeyestudioDriver,
    ServoType,
    ServoConfig,
    ServoState,
    InterpolationType,
    PlatformType,
    MovementCommand,
    SmoothingAlgorithm,
    create_servo_controller
)


class TestSmoothingAlgorithm:
    """Test smoothing and interpolation algorithms."""

    def test_exponential_smoothing(self):
        """Test exponential smoothing."""
        algo = SmoothingAlgorithm()

        # Test with different alpha values
        result = algo.exponential_smoothing(0, 100, 0.5)
        assert result == 50

        result = algo.exponential_smoothing(50, 100, 0.3)
        assert result == 65

        result = algo.exponential_smoothing(100, 0, 1.0)
        assert result == 0

    def test_bezier_cubic(self):
        """Test cubic bezier interpolation."""
        algo = SmoothingAlgorithm()

        # Test at key points
        result = algo.bezier_cubic(0, 0, 25, 75, 100)
        assert result == 0

        result = algo.bezier_cubic(1, 0, 25, 75, 100)
        assert result == 100

        result = algo.bezier_cubic(0.5, 0, 25, 75, 100)
        assert 45 <= result <= 55  # Should be near middle

    def test_bezier_quad(self):
        """Test quadratic bezier interpolation."""
        algo = SmoothingAlgorithm()

        # Test at key points
        result = algo.bezier_quad(0, 0, 50, 100)
        assert result == 0

        result = algo.bezier_quad(1, 0, 50, 100)
        assert result == 100

        result = algo.bezier_quad(0.5, 0, 50, 100)
        assert result == 50

    def test_ease_in_out_cubic(self):
        """Test cubic ease-in-out."""
        algo = SmoothingAlgorithm()

        # Test at key points
        assert algo.ease_in_out_cubic(0) == 0
        assert algo.ease_in_out_cubic(1) == 1

        # Should ease in slowly
        assert algo.ease_in_out_cubic(0.1) < 0.01

        # Should ease out slowly
        assert algo.ease_in_out_cubic(0.9) > 0.99

    def test_sine_wave_interpolation(self):
        """Test sine wave interpolation."""
        algo = SmoothingAlgorithm()

        assert algo.sine_wave_interpolation(0) == 0
        assert algo.sine_wave_interpolation(1) == 1
        assert abs(algo.sine_wave_interpolation(0.5) - 0.5) < 0.01

    def test_apply_interpolation(self):
        """Test applying different interpolation types."""
        algo = SmoothingAlgorithm()

        # Test linear
        result = algo.apply_interpolation(0, 100, 0.5, InterpolationType.LINEAR)
        assert result == 50

        # Test exponential
        result = algo.apply_interpolation(0, 100, 0.5, InterpolationType.EXPONENTIAL)
        assert result == 25  # 0.5 * 0.5 = 0.25

        # Test bezier cubic
        result = algo.apply_interpolation(0, 100, 0.5, InterpolationType.BEZIER_CUBIC)
        assert 45 <= result <= 55

        # Test bezier quad
        result = algo.apply_interpolation(0, 100, 0.5, InterpolationType.BEZIER_QUAD)
        assert result == 50

        # Test sine wave
        result = algo.apply_interpolation(0, 100, 0.5, InterpolationType.SINE_WAVE)
        assert abs(result - 50) < 1

        # Test ease in out
        result = algo.apply_interpolation(0, 100, 0.5, InterpolationType.EASE_IN_OUT)
        assert abs(result - 50) < 1


class TestMockDriver:
    """Test the mock servo driver."""

    @pytest.mark.asyncio
    async def test_initialize(self):
        """Test mock driver initialization."""
        driver = MockDriver()
        await driver.initialize()
        assert driver._initialized

    @pytest.mark.asyncio
    async def test_set_get_angle(self):
        """Test setting and getting angles."""
        driver = MockDriver()
        await driver.initialize()

        await driver.set_angle(0, 45.5)
        angle = await driver.get_angle(0)
        assert angle == 45.5

        # Test nonexistent channel
        angle = await driver.get_angle(99)
        assert angle == 0.0

    @pytest.mark.asyncio
    async def test_set_pwm(self):
        """Test setting PWM values."""
        driver = MockDriver()
        await driver.initialize()

        await driver.set_pwm(0, 1500)
        assert driver._pulses[0] == 1500

    @pytest.mark.asyncio
    async def test_emergency_stop(self):
        """Test emergency stop."""
        driver = MockDriver()
        await driver.initialize()

        await driver.set_angle(0, 45)
        await driver.set_pwm(0, 1500)

        await driver.emergency_stop()

        assert len(driver._angles) == 0
        assert len(driver._pulses) == 0

    @pytest.mark.asyncio
    async def test_cleanup(self):
        """Test cleanup."""
        driver = MockDriver()
        await driver.initialize()
        assert driver._initialized

        await driver.cleanup()
        assert not driver._initialized

    def test_angle_to_pulse(self):
        """Test angle to pulse conversion."""
        driver = MockDriver()
        config = ServoConfig(
            channel=0,
            min_angle=0,
            max_angle=180,
            min_pulse_us=500,
            max_pulse_us=2500
        )

        # Test min angle
        pulse = driver.angle_to_pulse(0, config)
        assert pulse == 500

        # Test max angle
        pulse = driver.angle_to_pulse(180, config)
        assert pulse == 2500

        # Test middle angle
        pulse = driver.angle_to_pulse(90, config)
        assert pulse == 1500

        # Test with offset
        config.offset = 10
        pulse = driver.angle_to_pulse(80, config)
        assert pulse == 1500

        # Test inverted
        config.inverted = True
        config.offset = 0
        pulse = driver.angle_to_pulse(0, config)
        assert pulse == 2500


@pytest.mark.asyncio
class TestAsyncServoController:
    """Test the main async servo controller."""

    async def test_initialize_with_mock(self):
        """Test initialization with mock driver."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        assert controller._running
        assert controller._update_task is not None
        assert len(controller.states) == 3

        await controller.cleanup()

    async def test_platform_detection(self):
        """Test platform auto-detection."""
        controller = AsyncServoController()

        # Should default to mock on most systems
        platform = controller._detect_platform()
        assert platform in [PlatformType.JETSON, PlatformType.RASPBERRY_PI, PlatformType.MOCK]

    async def test_move_to(self):
        """Test basic servo movement."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Move jaw servo
        await controller.move_to(ServoType.JAW, 30, wait=True)
        state = controller.get_state(ServoType.JAW)
        assert abs(state.current_angle - 30) < 0.1

        await controller.cleanup()

    async def test_move_jaw(self):
        """Test jaw movement."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Open jaw fully
        await controller.move_jaw(1.0, speed=2.0)
        await asyncio.sleep(0.5)

        state = controller.get_state(ServoType.JAW)
        assert state.target_angle == 45  # Max angle for jaw

        # Close jaw
        await controller.move_jaw(0.0, speed=2.0)
        await asyncio.sleep(0.5)

        state = controller.get_state(ServoType.JAW)
        assert state.target_angle == 0

        await controller.cleanup()

    async def test_pan_tilt_head(self):
        """Test pan and tilt movements."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Pan head
        await controller.pan_head(100, speed=1.0)
        await asyncio.sleep(0.5)

        state = controller.get_state(ServoType.PAN)
        assert state.target_angle == 100

        # Tilt head
        await controller.tilt_head(80, speed=1.0)
        await asyncio.sleep(0.5)

        state = controller.get_state(ServoType.TILT)
        assert state.target_angle == 80

        await controller.cleanup()

    async def test_center_all(self):
        """Test centering all servos."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Move servos to various positions
        await controller.move_jaw(0.5)
        await controller.pan_head(100)
        await controller.tilt_head(100)
        await asyncio.sleep(0.5)

        # Center all
        await controller.center_all(speed=2.0)
        await asyncio.sleep(0.5)

        # Check all servos are at initial positions
        jaw_state = controller.get_state(ServoType.JAW)
        pan_state = controller.get_state(ServoType.PAN)
        tilt_state = controller.get_state(ServoType.TILT)

        assert jaw_state.target_angle == 0  # Initial for jaw
        assert pan_state.target_angle == 90  # Initial for pan
        assert tilt_state.target_angle == 90  # Initial for tilt

        await controller.cleanup()

    async def test_emergency_stop(self):
        """Test emergency stop functionality."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Start a movement
        await controller.move_jaw(1.0, speed=0.1)  # Slow movement

        # Trigger emergency stop
        await controller.emergency_stop()

        # Check servo stopped
        state = controller.get_state(ServoType.JAW)
        assert not state.is_moving
        assert controller.stats['emergency_stops'] == 1

        await controller.cleanup()

    async def test_calibrate_servo(self):
        """Test servo calibration."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Calibrate jaw with offset
        await controller.calibrate_servo(ServoType.JAW, 5.0)

        config = controller.servo_configs[ServoType.JAW]
        assert config.offset == 5.0

        await controller.cleanup()

    async def test_set_limits(self):
        """Test updating servo limits."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Update jaw limits
        await controller.set_limits(ServoType.JAW, min_angle=10, max_angle=40)

        config = controller.servo_configs[ServoType.JAW]
        assert config.min_angle == 10
        assert config.max_angle == 40

        # Test that movement respects new limits
        await controller.move_to(ServoType.JAW, 50, wait=True)
        state = controller.get_state(ServoType.JAW)
        assert state.target_angle == 40  # Clamped to max

        await controller.cleanup()

    async def test_concurrent_movements(self):
        """Test concurrent servo movements."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Start concurrent movements
        tasks = [
            controller.move_jaw(0.5, speed=1.0),
            controller.pan_head(100, speed=1.0),
            controller.tilt_head(100, speed=1.0)
        ]
        await asyncio.gather(*tasks)

        # All servos should be moving
        assert controller.is_moving()

        # Wait for movements to complete
        await asyncio.sleep(1.0)

        # Check final positions
        assert not controller.is_moving()

        await controller.cleanup()

    async def test_get_position(self):
        """Test getting servo positions."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Get initial position
        pos = controller.get_position(ServoType.JAW)
        assert pos == 0  # Initial jaw position

        # Move and check position
        await controller.move_to(ServoType.JAW, 25, wait=True)
        pos = controller.get_position(ServoType.JAW)
        assert abs(pos - 25) < 0.1

        await controller.cleanup()

    async def test_is_moving(self):
        """Test movement detection."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Initially not moving
        assert not controller.is_moving()
        assert not controller.is_moving(ServoType.JAW)

        # Start movement
        await controller.move_to(ServoType.JAW, 45, speed=0.1)
        await asyncio.sleep(0.1)

        # Should be moving
        assert controller.is_moving()
        assert controller.is_moving(ServoType.JAW)
        assert not controller.is_moving(ServoType.PAN)

        await controller.cleanup()

    async def test_interpolation_types(self):
        """Test different interpolation types."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Test linear interpolation
        await controller.move_to(
            ServoType.JAW, 30,
            interpolation=InterpolationType.LINEAR,
            wait=True
        )

        # Test bezier interpolation
        await controller.move_to(
            ServoType.JAW, 0,
            interpolation=InterpolationType.BEZIER_CUBIC,
            wait=True
        )

        # Test sine wave interpolation
        await controller.move_to(
            ServoType.JAW, 30,
            interpolation=InterpolationType.SINE_WAVE,
            wait=True
        )

        await controller.cleanup()

    async def test_duration_based_movement(self):
        """Test movement with specific duration."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        start_time = time.time()

        # Move with specific duration
        await controller.move_to(
            ServoType.JAW, 45,
            duration=0.5,  # 0.5 seconds
            wait=True
        )

        elapsed = time.time() - start_time
        assert 0.4 < elapsed < 0.7  # Allow some tolerance

        await controller.cleanup()

    async def test_statistics(self):
        """Test statistics tracking."""
        controller = AsyncServoController(driver=MockDriver())
        await controller.initialize()

        # Perform some operations
        await controller.move_jaw(0.5)
        await controller.pan_head(100)
        await controller.emergency_stop()

        # Check statistics
        assert controller.stats['total_movements'] == 2
        assert controller.stats['emergency_stops'] == 1
        assert controller.stats['errors'] == 0

        await controller.cleanup()

        # Check uptime is recorded
        assert controller.stats['uptime'] > 0

    async def test_context_manager(self):
        """Test context manager support."""
        async with create_servo_controller(driver=MockDriver()) as controller:
            await controller.move_jaw(0.5)
            assert controller._running

        # Should be cleaned up after context exit
        assert not controller._running

    async def test_safety_limits(self):
        """Test safety speed limits."""
        controller = AsyncServoController(
            driver=MockDriver(),
            enable_safety_limits=True
        )
        await controller.initialize()

        # Configure very high speed limit for testing
        controller.servo_configs[ServoType.JAW].speed_limit = 10  # deg/sec

        # Try to move with very high speed
        await controller.move_to(ServoType.JAW, 45, speed=100)
        await asyncio.sleep(0.1)

        # Should be limited by safety
        state = controller.get_state(ServoType.JAW)
        assert state.is_moving

        await controller.cleanup()


@pytest.mark.asyncio
class TestPCA9685Driver:
    """Test PCA9685 driver (requires hardware or mocking)."""

    @patch('chatterpi_ai.hardware.servo_controller.busio')
    @patch('chatterpi_ai.hardware.servo_controller.board')
    async def test_initialize_mocked(self, mock_board, mock_busio):
        """Test PCA9685 initialization with mocked hardware."""
        with patch('chatterpi_ai.hardware.servo_controller.PCA9685') as mock_pca:
            mock_pca_instance = MagicMock()
            mock_pca.return_value = mock_pca_instance

            driver = PCA9685Driver()
            await driver.initialize()

            assert driver._initialized
            assert driver.pca == mock_pca_instance
            mock_pca_instance.frequency = 50

    async def test_angle_to_pulse_pca9685(self):
        """Test angle to pulse conversion for PCA9685."""
        driver = PCA9685Driver()
        config = ServoConfig(
            channel=0,
            min_angle=0,
            max_angle=180,
            min_pulse_us=500,
            max_pulse_us=2500
        )

        # Test standard conversions
        assert driver.angle_to_pulse(0, config) == 500
        assert driver.angle_to_pulse(90, config) == 1500
        assert driver.angle_to_pulse(180, config) == 2500


@pytest.mark.asyncio
class TestKeystudioDriver:
    """Test Keyestudio driver (requires hardware or mocking)."""

    @patch('RPi.GPIO')
    async def test_initialize_with_rpi_gpio(self, mock_gpio):
        """Test initialization with RPi.GPIO."""
        mock_pwm = MagicMock()
        mock_gpio.PWM.return_value = mock_pwm

        servo_pins = {0: 18, 1: 19, 2: 20}
        driver = KeyestudioDriver(servo_pins)

        await driver.initialize()

        assert driver._initialized
        assert len(driver.servos) == 3
        mock_gpio.setmode.assert_called_with(mock_gpio.BCM)

    async def test_angle_to_pulse_keyestudio(self):
        """Test angle to pulse conversion for Keyestudio."""
        driver = KeyestudioDriver({0: 18})
        config = ServoConfig(
            channel=0,
            min_angle=0,
            max_angle=180,
            min_pulse_us=500,
            max_pulse_us=2500
        )

        # Test standard conversions
        assert driver.angle_to_pulse(0, config) == 500
        assert driver.angle_to_pulse(90, config) == 1500
        assert driver.angle_to_pulse(180, config) == 2500


# Run tests
if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])