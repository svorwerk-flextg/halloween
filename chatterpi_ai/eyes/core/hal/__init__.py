"""
Hardware Abstraction Layer for ChatterPi Eyes System.

Provides platform-agnostic interfaces for SPI and GPIO hardware access with
support for Jetson Orin Nano, Raspberry Pi 5, and mock/virtual platforms.
"""

from .platform import (
    Platform,
    PlatformDetector,
    PlatformCapabilities,
    HardwareError,
    UnsupportedPlatformError,
)
from .spi import (
    SPIInterface,
    SPIDevice,
    SPIConfig,
    SPITransfer,
    DMACapability,
)
from .gpio import (
    GPIOInterface,
    GPIOPin,
    GPIODirection,
    GPIOEdge,
    GPIOValue,
    GPIOEvent,
)

__all__ = [
    # Platform
    "Platform",
    "PlatformDetector",
    "PlatformCapabilities",
    "HardwareError",
    "UnsupportedPlatformError",
    # SPI
    "SPIInterface",
    "SPIDevice",
    "SPIConfig",
    "SPITransfer",
    "DMACapability",
    # GPIO
    "GPIOInterface",
    "GPIOPin",
    "GPIODirection",
    "GPIOEdge",
    "GPIOValue",
    "GPIOEvent",
]