"""
Platform detection and initialization for ChatterPi Eyes HAL.

Detects the current hardware platform and provides platform-specific
capabilities and configuration.
"""

import os
import platform
import subprocess
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
import logging

logger = logging.getLogger(__name__)


class Platform(Enum):
    """Supported hardware platforms."""
    JETSON_ORIN_NANO = auto()
    RASPBERRY_PI_5 = auto()
    RASPBERRY_PI_4 = auto()
    RASPBERRY_PI_LEGACY = auto()  # Pi 3 and earlier
    VIRTUAL = auto()  # Mock/simulation platform


class DisplayType(Enum):
    """Supported display types."""
    SSD1351_OLED = "ssd1351"  # 128x128 OLED
    ST7789_IPS = "st7789"      # 240x240 IPS
    ST7735_TFT = "st7735"      # 128x128 TFT (green tab)
    VIRTUAL = "virtual"        # Virtual/simulated display


@dataclass
class DMACapability:
    """DMA transfer capabilities."""
    supported: bool
    max_transfer_size: int  # Maximum bytes per DMA transfer
    alignment: int  # Required byte alignment
    channels_available: int
    zero_copy: bool  # Supports zero-copy transfers


@dataclass
class SPICapabilities:
    """Platform-specific SPI capabilities."""
    max_speed_hz: int
    num_buses: int
    num_devices_per_bus: int
    dma: DMACapability
    hardware_cs: bool  # Hardware chip select support
    bits_per_word: List[int]  # Supported bits per word
    modes: List[int]  # Supported SPI modes (0-3)


@dataclass
class GPIOCapabilities:
    """Platform-specific GPIO capabilities."""
    num_pins: int
    pwm_capable_pins: List[int]
    interrupt_capable: bool
    edge_detection: bool
    pull_resistors: bool
    gpiod_version: Optional[int]  # libgpiod version (1 or 2)


@dataclass
class PlatformCapabilities:
    """Complete platform hardware capabilities."""
    platform: Platform
    display_types: List[DisplayType]
    spi: SPICapabilities
    gpio: GPIOCapabilities
    cpu_cores: int
    gpu_available: bool
    camera_interfaces: List[str]  # CSI, USB, etc.



class HardwareError(Exception):
    """Base exception for hardware-related errors."""
    pass


class UnsupportedPlatformError(HardwareError):
    """Raised when running on an unsupported platform."""
    pass


class PlatformStrategy(ABC):
    """Abstract base class for platform-specific implementations."""

    @abstractmethod
    def detect(self) -> bool:
        """Check if this platform strategy matches the current hardware."""
        pass

    @abstractmethod
    def get_capabilities(self) -> PlatformCapabilities:
        """Get platform-specific hardware capabilities."""
        pass

    @abstractmethod
    def initialize(self) -> None:
        """Perform platform-specific initialization."""
        pass

    @abstractmethod
    def cleanup(self) -> None:
        """Perform platform-specific cleanup."""
        pass


class JetsonOrinNanoStrategy(PlatformStrategy):
    """Jetson Orin Nano platform implementation."""

    def detect(self) -> bool:
        """Detect if running on Jetson Orin Nano."""
        # Check for NVIDIA Tegra release file
        if not Path("/etc/nv_tegra_release").exists():
            return False

        # Check for Orin-specific identifiers
        try:
            with open("/proc/device-tree/model", "r") as f:
                model = f.read().strip()
                return "Orin" in model and "Nano" in model
        except Exception:
            return False

    def get_capabilities(self) -> PlatformCapabilities:
        """Get Jetson Orin Nano hardware capabilities."""
        return PlatformCapabilities(
            platform=Platform.JETSON_ORIN_NANO,
            display_types=[
                DisplayType.SSD1351_OLED,
                DisplayType.ST7789_IPS,
                DisplayType.ST7735_TFT,
            ],
            spi=SPICapabilities(
                max_speed_hz=50_000_000,  # 50 MHz max
                num_buses=2,
                num_devices_per_bus=2,
                dma=DMACapability(
                    supported=True,
                    max_transfer_size=65536,
                    alignment=64,
                    channels_available=8,
                    zero_copy=True,
                ),
                hardware_cs=True,
                bits_per_word=[8, 16, 32],
                modes=[0, 1, 2, 3],
            ),
            gpio=GPIOCapabilities(
                num_pins=40,  # Standard 40-pin header
                pwm_capable_pins=[32, 33],  # PWM0, PWM1
                interrupt_capable=True,
                edge_detection=True,
                pull_resistors=True,
                gpiod_version=2,  # Jetson uses newer libgpiod
            ),
            cpu_cores=6,  # 6-core ARM Cortex-A78AE
            gpu_available=True,  # NVIDIA Ampere GPU
            camera_interfaces=["CSI", "USB3"],
        )

    def initialize(self) -> None:
        """Initialize Jetson-specific hardware settings."""
        # Set performance mode if available
        try:
            subprocess.run(
                ["sudo", "nvpmodel", "-m", "0"],  # Max performance mode
                check=False,
                capture_output=True,
            )
            subprocess.run(
                ["sudo", "jetson_clocks"],  # Lock clocks to max
                check=False,
                capture_output=True,
            )
        except FileNotFoundError:
            logger.warning("Jetson power management tools not found")

    def cleanup(self) -> None:
        """Clean up Jetson-specific settings."""
        # Could restore default power mode here if desired
        pass


class RaspberryPi5Strategy(PlatformStrategy):
    """Raspberry Pi 5 platform implementation."""

    def detect(self) -> bool:
        """Detect if running on Raspberry Pi 5."""
        try:
            with open("/proc/cpuinfo", "r") as f:
                cpuinfo = f.read()
                # Check for BCM2712 (Pi 5 SoC)
                if "BCM2712" in cpuinfo:
                    return True
                # Check model string
                if "Raspberry Pi 5" in cpuinfo:
                    return True
        except Exception:
            pass
        return False

    def get_capabilities(self) -> PlatformCapabilities:
        """Get Raspberry Pi 5 hardware capabilities."""
        return PlatformCapabilities(
            platform=Platform.RASPBERRY_PI_5,
            display_types=[
                DisplayType.SSD1351_OLED,
                DisplayType.ST7789_IPS,
                DisplayType.ST7735_TFT,
            ],
            spi=SPICapabilities(
                max_speed_hz=125_000_000,  # Pi 5 supports higher speeds
                num_buses=2,  # SPI0 and SPI1
                num_devices_per_bus=3,  # CE0, CE1, CE2
                dma=DMACapability(
                    supported=True,
                    max_transfer_size=65536,
                    alignment=32,
                    channels_available=16,
                    zero_copy=True,
                ),
                hardware_cs=True,
                bits_per_word=[8],
                modes=[0, 1, 2, 3],
            ),
            gpio=GPIOCapabilities(
                num_pins=40,
                pwm_capable_pins=[12, 13, 18, 19],  # Hardware PWM pins
                interrupt_capable=True,
                edge_detection=True,
                pull_resistors=True,
                gpiod_version=2,  # Pi 5 uses libgpiod v2
            ),
            cpu_cores=4,  # Quad-core Cortex-A76
            gpu_available=True,  # VideoCore VII
            camera_interfaces=["CSI", "USB3"],
        )

    def initialize(self) -> None:
        """Initialize Pi 5-specific hardware settings."""
        # Enable SPI if not already enabled
        try:
            # Check if SPI is enabled in config
            config_path = Path("/boot/config.txt")
            if not config_path.exists():
                config_path = Path("/boot/firmware/config.txt")  # Ubuntu path

            if config_path.exists():
                with open(config_path, "r") as f:
                    config = f.read()
                    if "dtparam=spi=on" not in config:
                        logger.warning("SPI may not be enabled in boot config")
        except Exception as e:
            logger.warning(f"Could not check SPI configuration: {e}")

    def cleanup(self) -> None:
        """Clean up Pi 5-specific settings."""
        pass


class RaspberryPi4Strategy(PlatformStrategy):
    """Raspberry Pi 4 platform implementation."""

    def detect(self) -> bool:
        """Detect if running on Raspberry Pi 4."""
        try:
            with open("/proc/cpuinfo", "r") as f:
                cpuinfo = f.read()
                # Check for BCM2711 (Pi 4 SoC)
                if "BCM2711" in cpuinfo:
                    return True
                # Check model string
                if "Raspberry Pi 4" in cpuinfo:
                    return True
        except Exception:
            pass
        return False

    def get_capabilities(self) -> PlatformCapabilities:
        """Get Raspberry Pi 4 hardware capabilities."""
        return PlatformCapabilities(
            platform=Platform.RASPBERRY_PI_4,
            display_types=[
                DisplayType.SSD1351_OLED,
                DisplayType.ST7789_IPS,
                DisplayType.ST7735_TFT,
            ],
            spi=SPICapabilities(
                max_speed_hz=50_000_000,  # Pi 4 practical limit
                num_buses=2,
                num_devices_per_bus=3,
                dma=DMACapability(
                    supported=True,
                    max_transfer_size=65536,
                    alignment=32,
                    channels_available=16,
                    zero_copy=False,  # Limited zero-copy on Pi 4
                ),
                hardware_cs=True,
                bits_per_word=[8],
                modes=[0, 1, 2, 3],
            ),
            gpio=GPIOCapabilities(
                num_pins=40,
                pwm_capable_pins=[12, 13, 18, 19],
                interrupt_capable=True,
                edge_detection=True,
                pull_resistors=True,
                gpiod_version=1,  # Pi 4 typically uses libgpiod v1
            ),
            cpu_cores=4,  # Quad-core Cortex-A72
            gpu_available=True,  # VideoCore VI
            camera_interfaces=["CSI", "USB3"],
        )

    def initialize(self) -> None:
        """Initialize Pi 4-specific hardware settings."""
        # Similar to Pi 5 but with different performance characteristics
        pass

    def cleanup(self) -> None:
        """Clean up Pi 4-specific settings."""
        pass


class VirtualPlatformStrategy(PlatformStrategy):
    """Virtual/mock platform for development and testing."""

    def detect(self) -> bool:
        """Always available as fallback."""
        return True

    def get_capabilities(self) -> PlatformCapabilities:
        """Get virtual platform capabilities."""
        return PlatformCapabilities(
            platform=Platform.VIRTUAL,
            display_types=[DisplayType.VIRTUAL],
            spi=SPICapabilities(
                max_speed_hz=100_000_000,  # Virtual - no real limit
                num_buses=2,
                num_devices_per_bus=4,
                dma=DMACapability(
                    supported=True,
                    max_transfer_size=1048576,
                    alignment=1,
                    channels_available=32,
                    zero_copy=True,
                ),
                hardware_cs=True,
                bits_per_word=[8, 16, 32],
                modes=[0, 1, 2, 3],
            ),
            gpio=GPIOCapabilities(
                num_pins=100,  # Virtual pins
                pwm_capable_pins=list(range(100)),  # All virtual pins can do PWM
                interrupt_capable=True,
                edge_detection=True,
                pull_resistors=True,
                gpiod_version=None,  # Not applicable
            ),
            cpu_cores=os.cpu_count() or 4,
            gpu_available=False,
            camera_interfaces=["VIRTUAL"],
        )

    def initialize(self) -> None:
        """Initialize virtual platform."""
        logger.info("Virtual platform initialized for testing/development")

    def cleanup(self) -> None:
        """Clean up virtual platform."""
        pass


class PlatformDetector:
    """Detects and initializes the current hardware platform."""

    def __init__(self):
        self._strategies = [
            JetsonOrinNanoStrategy(),
            RaspberryPi5Strategy(),
            RaspberryPi4Strategy(),
            VirtualPlatformStrategy(),  # Fallback
        ]
        self._current_strategy: Optional[PlatformStrategy] = None
        self._capabilities: Optional[PlatformCapabilities] = None

    def detect(self) -> Platform:
        """Detect the current platform."""
        # Check for environment override
        env_platform = os.getenv("CHATTERPI_PLATFORM", "").upper()
        if env_platform == "VIRTUAL":
            self._current_strategy = VirtualPlatformStrategy()
            self._capabilities = self._current_strategy.get_capabilities()
            return Platform.VIRTUAL

        # Try each strategy in order
        for strategy in self._strategies:
            if strategy.detect():
                self._current_strategy = strategy
                self._capabilities = strategy.get_capabilities()
                logger.info(f"Detected platform: {self._capabilities.platform.name}")
                return self._capabilities.platform

        raise UnsupportedPlatformError(
            f"Unable to detect supported platform on {platform.machine()}"
        )

    def get_capabilities(self) -> PlatformCapabilities:
        """Get current platform capabilities."""
        if self._capabilities is None:
            self.detect()
        return self._capabilities

    def initialize(self) -> None:
        """Initialize the detected platform."""
        if self._current_strategy is None:
            self.detect()
        self._current_strategy.initialize()

    def cleanup(self) -> None:
        """Clean up platform resources."""
        if self._current_strategy:
            self._current_strategy.cleanup()

    @property
    def platform(self) -> Platform:
        """Get the detected platform type."""
        if self._capabilities is None:
            self.detect()
        return self._capabilities.platform

    @property
    def is_raspberry_pi(self) -> bool:
        """Check if running on any Raspberry Pi variant."""
        return self.platform in [
            Platform.RASPBERRY_PI_5,
            Platform.RASPBERRY_PI_4,
            Platform.RASPBERRY_PI_LEGACY,
        ]

    @property
    def is_jetson(self) -> bool:
        """Check if running on any NVIDIA Jetson platform."""
        return self.platform == Platform.JETSON_ORIN_NANO

    @property
    def is_virtual(self) -> bool:
        """Check if running on virtual/mock platform."""
        return self.platform == Platform.VIRTUAL