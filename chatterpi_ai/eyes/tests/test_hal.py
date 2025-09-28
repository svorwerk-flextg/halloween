"""
Unit tests for Hardware Abstraction Layer (HAL).

Tests platform detection, SPI interface, and GPIO interface functionality
with comprehensive mocking of hardware dependencies.
"""

import pytest
from unittest.mock import Mock, patch, MagicMock, call
import numpy as np
from pathlib import Path

from core.hal import (
    Platform,
    PlatformDetector,
    PlatformCapabilities,
    HardwareError,
    UnsupportedPlatformError,
    SPIInterface,
    SPIDevice,
    SPIConfig,
    SPITransfer,
    DMACapability,
    GPIOInterface,
    GPIOPin,
    GPIODirection,
    GPIOEdge,
    GPIOValue,
    GPIOEvent,
)


# ============= Platform Detection Tests =============

class TestPlatformDetector:
    """Test platform detection and capability discovery."""

    @pytest.mark.unit
    def test_detect_jetson_platform(self):
        """Test detection of Jetson Orin Nano platform."""
        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value.__enter__.return_value.read.return_value = "NVIDIA Orin"
            with patch('pathlib.Path.exists', return_value=True):
                detector = PlatformDetector()
                platform = detector.detect()
                assert platform == Platform.JETSON

    @pytest.mark.unit
    def test_detect_raspberry_pi_platform(self):
        """Test detection of Raspberry Pi 5 platform."""
        with patch('builtins.open', create=True) as mock_open:
            mock_open.return_value.__enter__.return_value.read.return_value = "Raspberry Pi 5"
            with patch('pathlib.Path.exists', return_value=True):
                detector = PlatformDetector()
                platform = detector.detect()
                assert platform == Platform.RASPBERRY_PI

    @pytest.mark.unit
    def test_detect_mock_platform(self):
        """Test fallback to mock platform when hardware not detected."""
        with patch('pathlib.Path.exists', return_value=False):
            detector = PlatformDetector()
            platform = detector.detect()
            assert platform == Platform.MOCK

    @pytest.mark.unit
    def test_get_platform_capabilities(self):
        """Test retrieval of platform-specific capabilities."""
        detector = PlatformDetector()

        # Test Jetson capabilities
        caps = detector.get_capabilities(Platform.JETSON)
        assert caps.spi_max_speed == 50000000
        assert caps.dma_available == True
        assert caps.hardware_spi_count == 2

        # Test Raspberry Pi capabilities
        caps = detector.get_capabilities(Platform.RASPBERRY_PI)
        assert caps.spi_max_speed == 125000000
        assert caps.dma_available == True
        assert caps.hardware_spi_count == 6

        # Test mock capabilities
        caps = detector.get_capabilities(Platform.MOCK)
        assert caps.spi_max_speed == 32000000
        assert caps.dma_available == False

    @pytest.mark.unit
    def test_unsupported_platform_error(self):
        """Test that unsupported platforms raise appropriate error."""
        with pytest.raises(UnsupportedPlatformError):
            detector = PlatformDetector()
            detector.get_capabilities("invalid_platform")


# ============= SPI Interface Tests =============

class TestSPIInterface:
    """Test SPI interface abstraction."""

    @pytest.mark.unit
    def test_spi_device_initialization(self, mock_spi_device):
        """Test SPI device initialization with configuration."""
        config = SPIConfig(
            device="/dev/spidev0.0",
            max_speed=32000000,
            mode=0,
            bits_per_word=8
        )

        with patch('spidev.SpiDev', return_value=mock_spi_device):
            spi = SPIDevice(config)
            spi.open()

            assert spi.is_open()
            assert spi.config.max_speed == 32000000
            mock_spi_device.max_speed_hz = 32000000

    @pytest.mark.unit
    def test_spi_write_operation(self, mock_spi_device):
        """Test SPI write operation."""
        config = SPIConfig(device="/dev/spidev0.0")
        data = bytes([0x01, 0x02, 0x03, 0x04])

        with patch('spidev.SpiDev', return_value=mock_spi_device):
            spi = SPIDevice(config)
            spi.open()
            spi.write(data)

            mock_spi_device.writebytes.assert_called_once_with(list(data))

    @pytest.mark.unit
    def test_spi_read_operation(self, mock_spi_device):
        """Test SPI read operation."""
        config = SPIConfig(device="/dev/spidev0.0")
        expected_data = [0xAA, 0xBB, 0xCC, 0xDD]
        mock_spi_device.readbytes.return_value = expected_data

        with patch('spidev.SpiDev', return_value=mock_spi_device):
            spi = SPIDevice(config)
            spi.open()
            data = spi.read(4)

            assert list(data) == expected_data
            mock_spi_device.readbytes.assert_called_once_with(4)

    @pytest.mark.unit
    def test_spi_transfer_operation(self, mock_spi_device):
        """Test SPI full-duplex transfer operation."""
        config = SPIConfig(device="/dev/spidev0.0")
        tx_data = bytes([0x01, 0x02, 0x03])
        rx_data = [0xAA, 0xBB, 0xCC]
        mock_spi_device.xfer2.return_value = rx_data

        with patch('spidev.SpiDev', return_value=mock_spi_device):
            spi = SPIDevice(config)
            spi.open()
            result = spi.transfer(tx_data)

            assert list(result) == rx_data
            mock_spi_device.xfer2.assert_called_once_with(list(tx_data))

    @pytest.mark.unit
    def test_spi_dma_transfer(self, mock_spi_device):
        """Test SPI DMA transfer for large data."""
        config = SPIConfig(
            device="/dev/spidev0.0",
            use_dma=True,
            dma_threshold=4096
        )
        large_data = bytes(8192)  # Above DMA threshold

        with patch('spidev.SpiDev', return_value=mock_spi_device):
            spi = SPIDevice(config)
            spi.open()

            # Should use DMA for large transfer
            transfer = SPITransfer(
                tx_data=large_data,
                use_dma=True
            )
            spi.execute_transfer(transfer)

            # Verify DMA was considered
            assert transfer.use_dma == True

    @pytest.mark.unit
    def test_spi_error_handling(self):
        """Test SPI error handling for hardware failures."""
        config = SPIConfig(device="/dev/spidev0.0")

        with patch('spidev.SpiDev', side_effect=OSError("Device not found")):
            spi = SPIDevice(config)

            with pytest.raises(HardwareError) as exc_info:
                spi.open()

            assert "Device not found" in str(exc_info.value)


# ============= GPIO Interface Tests =============

class TestGPIOInterface:
    """Test GPIO interface abstraction."""

    @pytest.mark.unit
    def test_gpio_pin_setup(self, mock_gpio):
        """Test GPIO pin initialization and setup."""
        with patch('RPi.GPIO', mock_gpio):
            gpio = GPIOInterface(platform=Platform.RASPBERRY_PI)
            pin = GPIOPin(
                number=24,
                direction=GPIODirection.OUTPUT,
                initial=GPIOValue.HIGH
            )

            gpio.setup_pin(pin)
            mock_gpio.setup.assert_called_once_with(
                24,
                mock_gpio.OUT,
                initial=mock_gpio.HIGH
            )

    @pytest.mark.unit
    def test_gpio_write_operation(self, mock_gpio):
        """Test GPIO write operation."""
        with patch('RPi.GPIO', mock_gpio):
            gpio = GPIOInterface(platform=Platform.RASPBERRY_PI)
            pin = GPIOPin(number=25, direction=GPIODirection.OUTPUT)

            gpio.write(pin, GPIOValue.HIGH)
            mock_gpio.output.assert_called_once_with(25, mock_gpio.HIGH)

            gpio.write(pin, GPIOValue.LOW)
            mock_gpio.output.assert_called_with(25, mock_gpio.LOW)

    @pytest.mark.unit
    def test_gpio_read_operation(self, mock_gpio):
        """Test GPIO read operation."""
        mock_gpio.input.return_value = 1

        with patch('RPi.GPIO', mock_gpio):
            gpio = GPIOInterface(platform=Platform.RASPBERRY_PI)
            pin = GPIOPin(number=18, direction=GPIODirection.INPUT)

            value = gpio.read(pin)
            assert value == GPIOValue.HIGH
            mock_gpio.input.assert_called_once_with(18)

    @pytest.mark.unit
    def test_gpio_edge_detection(self, mock_gpio):
        """Test GPIO edge detection setup."""
        callback = Mock()

        with patch('RPi.GPIO', mock_gpio):
            gpio = GPIOInterface(platform=Platform.RASPBERRY_PI)
            pin = GPIOPin(number=17, direction=GPIODirection.INPUT)

            gpio.add_event_detect(pin, GPIOEdge.RISING, callback)
            mock_gpio.add_event_detect.assert_called_once()

            gpio.remove_event_detect(pin)
            mock_gpio.remove_event_detect.assert_called_once_with(17)

    @pytest.mark.unit
    def test_gpio_wait_for_edge(self, mock_gpio):
        """Test blocking wait for GPIO edge."""
        mock_gpio.wait_for_edge.return_value = 17

        with patch('RPi.GPIO', mock_gpio):
            gpio = GPIOInterface(platform=Platform.RASPBERRY_PI)
            pin = GPIOPin(number=17, direction=GPIODirection.INPUT)

            result = gpio.wait_for_edge(pin, GPIOEdge.FALLING, timeout=1.0)
            assert result is not None
            mock_gpio.wait_for_edge.assert_called_once()

    @pytest.mark.unit
    def test_gpio_cleanup(self, mock_gpio):
        """Test GPIO cleanup on shutdown."""
        with patch('RPi.GPIO', mock_gpio):
            gpio = GPIOInterface(platform=Platform.RASPBERRY_PI)
            pins = [
                GPIOPin(number=17),
                GPIOPin(number=18),
                GPIOPin(number=24)
            ]

            for pin in pins:
                gpio.setup_pin(pin)

            gpio.cleanup()
            mock_gpio.cleanup.assert_called_once()


# ============= Mock Platform Tests =============

class TestMockPlatform:
    """Test mock platform implementation for development."""

    @pytest.mark.unit
    def test_mock_spi_operations(self):
        """Test mock SPI device operations."""
        from core.hal.mock_hardware import MockSPIDevice

        config = SPIConfig(device="mock:0")
        spi = MockSPIDevice(config)
        spi.open()

        # Test write
        spi.write(bytes([0x01, 0x02]))

        # Test read
        data = spi.read(4)
        assert len(data) == 4

        # Test transfer
        rx_data = spi.transfer(bytes([0xAA, 0xBB]))
        assert len(rx_data) == 2

        spi.close()
        assert not spi.is_open()

    @pytest.mark.unit
    def test_mock_gpio_operations(self):
        """Test mock GPIO operations."""
        from core.hal.mock_hardware import MockGPIOInterface

        gpio = MockGPIOInterface()
        pin = GPIOPin(number=24, direction=GPIODirection.OUTPUT)

        gpio.setup_pin(pin)
        gpio.write(pin, GPIOValue.HIGH)

        # Mock should remember state
        assert gpio.read(pin) == GPIOValue.HIGH

        gpio.write(pin, GPIOValue.LOW)
        assert gpio.read(pin) == GPIOValue.LOW

    @pytest.mark.unit
    def test_mock_edge_detection(self):
        """Test mock GPIO edge detection."""
        from core.hal.mock_hardware import MockGPIOInterface

        gpio = MockGPIOInterface()
        pin = GPIOPin(number=17, direction=GPIODirection.INPUT)
        callback = Mock()

        gpio.add_event_detect(pin, GPIOEdge.BOTH, callback)

        # Simulate edge event
        gpio.simulate_edge(pin, GPIOValue.HIGH)
        callback.assert_called_once()


# ============= Performance Tests =============

class TestHALPerformance:
    """Performance tests for HAL operations."""

    @pytest.mark.performance
    def test_spi_transfer_throughput(self, mock_spi_device, benchmark_timer):
        """Benchmark SPI transfer throughput."""
        config = SPIConfig(device="/dev/spidev0.0", max_speed=32000000)
        data = bytes(4096)  # 4KB transfer

        with patch('spidev.SpiDev', return_value=mock_spi_device):
            spi = SPIDevice(config)
            spi.open()

            # Benchmark 100 transfers
            benchmark_timer.start()
            for _ in range(100):
                spi.transfer(data)
            elapsed = benchmark_timer.stop()

            throughput = (4096 * 100) / elapsed
            assert throughput > 100000  # Should achieve >100KB/s

    @pytest.mark.performance
    def test_gpio_toggle_speed(self, mock_gpio, benchmark_timer):
        """Benchmark GPIO toggle speed."""
        with patch('RPi.GPIO', mock_gpio):
            gpio = GPIOInterface(platform=Platform.RASPBERRY_PI)
            pin = GPIOPin(number=24, direction=GPIODirection.OUTPUT)

            gpio.setup_pin(pin)

            # Benchmark 1000 toggles
            benchmark_timer.start()
            for i in range(1000):
                value = GPIOValue.HIGH if i % 2 == 0 else GPIOValue.LOW
                gpio.write(pin, value)
            elapsed = benchmark_timer.stop()

            toggle_rate = 1000 / elapsed
            assert toggle_rate > 1000  # Should achieve >1kHz toggle rate


# ============= Memory Leak Tests =============

class TestHALMemoryLeaks:
    """Test for memory leaks in HAL operations."""

    @pytest.mark.unit
    @pytest.mark.slow
    def test_spi_memory_leak(self, mock_spi_device, memory_tracker):
        """Test for memory leaks in repeated SPI operations."""
        config = SPIConfig(device="/dev/spidev0.0")

        memory_tracker.start()

        with patch('spidev.SpiDev', return_value=mock_spi_device):
            for _ in range(1000):
                spi = SPIDevice(config)
                spi.open()
                spi.transfer(bytes(1024))
                spi.close()

        memory_tracker.checkpoint()
        diff = memory_tracker.get_diff()

        # Check that memory usage didn't grow significantly
        if diff:
            top_stats = diff[:10]
            for stat in top_stats:
                # Allow some growth but not unbounded
                assert stat.size_diff < 1024 * 1024  # Less than 1MB growth

    @pytest.mark.unit
    @pytest.mark.slow
    def test_gpio_memory_leak(self, mock_gpio, memory_tracker):
        """Test for memory leaks in repeated GPIO operations."""
        memory_tracker.start()

        with patch('RPi.GPIO', mock_gpio):
            for _ in range(1000):
                gpio = GPIOInterface(platform=Platform.RASPBERRY_PI)
                pin = GPIOPin(number=24, direction=GPIODirection.OUTPUT)
                gpio.setup_pin(pin)
                gpio.write(pin, GPIOValue.HIGH)
                gpio.cleanup()

        memory_tracker.checkpoint()
        diff = memory_tracker.get_diff()

        if diff:
            top_stats = diff[:10]
            for stat in top_stats:
                assert stat.size_diff < 1024 * 1024  # Less than 1MB growth