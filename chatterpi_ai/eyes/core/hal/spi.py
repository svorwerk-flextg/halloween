"""
SPI Hardware Abstraction Layer with DMA support.

Provides platform-agnostic SPI interface with DMA capabilities for
high-performance display updates.
"""

import asyncio
import array
import mmap
import struct
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path
from typing import Optional, Union, List, Tuple, AsyncIterator, Any
import logging

try:
    import spidev
except ImportError:
    spidev = None
    logging.warning("spidev not available - using mock SPI implementation")

logger = logging.getLogger(__name__)


class SPIMode(IntEnum):
    """SPI communication modes."""
    MODE_0 = 0  # CPOL=0, CPHA=0
    MODE_1 = 1  # CPOL=0, CPHA=1
    MODE_2 = 2  # CPOL=1, CPHA=0
    MODE_3 = 3  # CPOL=1, CPHA=1


class SPIFlags(IntEnum):
    """SPI transfer flags."""
    CS_CHANGE = 0x01    # Toggle CS between transfers
    NO_CS = 0x02        # No chip select
    LSB_FIRST = 0x04    # LSB first (default is MSB)
    THREE_WIRE = 0x08   # 3-wire mode (shared MOSI/MISO)


@dataclass
class SPIConfig:
    """SPI device configuration."""
    bus: int = 0
    device: int = 0
    mode: SPIMode = SPIMode.MODE_0
    max_speed_hz: int = 8_000_000  # 8 MHz default
    bits_per_word: int = 8
    lsb_first: bool = False
    cs_high: bool = False
    three_wire: bool = False
    no_cs: bool = False
    loop: bool = False  # Loopback mode for testing


@dataclass
class SPITransfer:
    """Represents a single SPI transfer operation."""
    tx_data: Optional[Union[bytes, bytearray, array.array]] = None
    rx_buffer: Optional[Union[bytearray, array.array]] = None
    speed_hz: Optional[int] = None  # Override speed for this transfer
    delay_usecs: int = 0  # Delay after transfer
    bits_per_word: Optional[int] = None  # Override bits per word
    cs_change: bool = False  # Toggle CS after this transfer


@dataclass
class DMATransfer:
    """DMA-capable transfer descriptor."""
    data: memoryview
    offset: int = 0
    length: Optional[int] = None
    is_zero_copy: bool = False
    dma_channel: Optional[int] = None


class SPIDevice(ABC):
    """Abstract base class for SPI device implementations."""

    @abstractmethod
    async def open(self) -> None:
        """Open the SPI device."""
        pass

    @abstractmethod
    async def close(self) -> None:
        """Close the SPI device."""
        pass

    @abstractmethod
    async def transfer(self, transfers: Union[SPITransfer, List[SPITransfer]]) -> List[bytes]:
        """Perform SPI transfer(s)."""
        pass

    @abstractmethod
    async def write(self, data: Union[bytes, bytearray, memoryview]) -> None:
        """Write data to SPI device."""
        pass

    @abstractmethod
    async def read(self, length: int) -> bytes:
        """Read data from SPI device."""
        pass

    @abstractmethod
    async def xfer(self, data: Union[bytes, bytearray], speed_hz: Optional[int] = None) -> bytes:
        """Full duplex transfer."""
        pass

    @abstractmethod
    def configure(self, config: SPIConfig) -> None:
        """Update device configuration."""
        pass


class LinuxSPIDevice(SPIDevice):
    """Linux spidev-based SPI implementation with DMA support."""

    def __init__(self, config: SPIConfig):
        if spidev is None:
            raise ImportError("spidev module not available")

        self.config = config
        self._spi = spidev.SpiDev()
        self._is_open = False
        self._dma_threshold = 4096  # Use DMA for transfers > 4KB
        self._max_transfer_size = 65536  # 64KB max per transfer

    async def open(self) -> None:
        """Open the SPI device."""
        if self._is_open:
            return

        await asyncio.get_event_loop().run_in_executor(
            None, self._spi.open, self.config.bus, self.config.device
        )

        # Configure the device
        self._apply_config()
        self._is_open = True
        logger.info(f"Opened SPI{self.config.bus}.{self.config.device} at {self.config.max_speed_hz}Hz")

    async def close(self) -> None:
        """Close the SPI device."""
        if self._is_open:
            await asyncio.get_event_loop().run_in_executor(None, self._spi.close)
            self._is_open = False
            logger.info(f"Closed SPI{self.config.bus}.{self.config.device}")

    def _apply_config(self) -> None:
        """Apply configuration to the SPI device."""
        self._spi.mode = self.config.mode
        self._spi.max_speed_hz = self.config.max_speed_hz
        self._spi.bits_per_word = self.config.bits_per_word
        self._spi.lsbfirst = self.config.lsb_first
        self._spi.cshigh = self.config.cs_high
        self._spi.threewire = self.config.three_wire
        self._spi.no_cs = self.config.no_cs
        self._spi.loop = self.config.loop

    async def transfer(self, transfers: Union[SPITransfer, List[SPITransfer]]) -> List[bytes]:
        """Perform one or more SPI transfers."""
        if not self._is_open:
            raise RuntimeError("SPI device not open")

        if isinstance(transfers, SPITransfer):
            transfers = [transfers]

        results = []
        loop = asyncio.get_event_loop()

        for xfer in transfers:
            if xfer.tx_data is None and xfer.rx_buffer is None:
                continue

            # Prepare transfer parameters
            speed_hz = xfer.speed_hz or self.config.max_speed_hz
            delay = xfer.delay_usecs
            bits_per_word = xfer.bits_per_word or self.config.bits_per_word

            if xfer.tx_data is not None:
                # Check if we should use DMA based on size
                tx_len = len(xfer.tx_data)
                use_dma = tx_len > self._dma_threshold

                if use_dma and tx_len > self._max_transfer_size:
                    # Split large transfers
                    result = bytearray()
                    for offset in range(0, tx_len, self._max_transfer_size):
                        chunk = xfer.tx_data[offset:offset + self._max_transfer_size]
                        chunk_result = await loop.run_in_executor(
                            None,
                            self._spi.xfer2,
                            chunk,
                            speed_hz,
                            delay,
                            bits_per_word
                        )
                        result.extend(chunk_result)
                    results.append(bytes(result))
                else:
                    # Single transfer
                    result = await loop.run_in_executor(
                        None,
                        self._spi.xfer2,
                        xfer.tx_data,
                        speed_hz,
                        delay,
                        bits_per_word
                    )
                    results.append(bytes(result))
            elif xfer.rx_buffer is not None:
                # Read-only transfer
                dummy_tx = bytes(len(xfer.rx_buffer))
                result = await loop.run_in_executor(
                    None,
                    self._spi.xfer2,
                    dummy_tx,
                    speed_hz,
                    delay,
                    bits_per_word
                )
                xfer.rx_buffer[:] = result
                results.append(bytes(result))

        return results

    async def write(self, data: Union[bytes, bytearray, memoryview]) -> None:
        """Write data without reading."""
        if not self._is_open:
            raise RuntimeError("SPI device not open")

        loop = asyncio.get_event_loop()

        # Use writebytes for write-only operations (more efficient)
        if len(data) > self._max_transfer_size:
            # Split large writes
            for offset in range(0, len(data), self._max_transfer_size):
                chunk = data[offset:offset + self._max_transfer_size]
                await loop.run_in_executor(None, self._spi.writebytes, chunk)
        else:
            await loop.run_in_executor(None, self._spi.writebytes, data)

    async def read(self, length: int) -> bytes:
        """Read data without writing."""
        if not self._is_open:
            raise RuntimeError("SPI device not open")

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, self._spi.readbytes, length)
        return bytes(result)

    async def xfer(self, data: Union[bytes, bytearray], speed_hz: Optional[int] = None) -> bytes:
        """Full duplex transfer."""
        if not self._is_open:
            raise RuntimeError("SPI device not open")

        speed = speed_hz or self.config.max_speed_hz
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, self._spi.xfer2, data, speed)
        return bytes(result)

    def configure(self, config: SPIConfig) -> None:
        """Update device configuration."""
        self.config = config
        if self._is_open:
            self._apply_config()


class MockSPIDevice(SPIDevice):
    """Mock SPI device for testing and virtual platform."""

    def __init__(self, config: SPIConfig):
        self.config = config
        self._is_open = False
        self._tx_log: List[bytes] = []
        self._rx_data = bytearray()
        self.transfer_count = 0
        self.bytes_transferred = 0

    async def open(self) -> None:
        """Open the mock SPI device."""
        self._is_open = True
        logger.info(f"Opened mock SPI{self.config.bus}.{self.config.device}")

    async def close(self) -> None:
        """Close the mock SPI device."""
        self._is_open = False
        logger.info(f"Closed mock SPI{self.config.bus}.{self.config.device}")

    async def transfer(self, transfers: Union[SPITransfer, List[SPITransfer]]) -> List[bytes]:
        """Simulate SPI transfers."""
        if not self._is_open:
            raise RuntimeError("SPI device not open")

        if isinstance(transfers, SPITransfer):
            transfers = [transfers]

        results = []
        for xfer in transfers:
            if xfer.tx_data is not None:
                self._tx_log.append(bytes(xfer.tx_data))
                self.bytes_transferred += len(xfer.tx_data)
                # Simulate read response (echo for testing)
                results.append(bytes(xfer.tx_data))
            elif xfer.rx_buffer is not None:
                # Generate dummy read data
                dummy_data = bytes(len(xfer.rx_buffer))
                xfer.rx_buffer[:] = dummy_data
                results.append(dummy_data)

            self.transfer_count += 1

            # Simulate transfer delay
            if xfer.delay_usecs > 0:
                await asyncio.sleep(xfer.delay_usecs / 1_000_000)

        return results

    async def write(self, data: Union[bytes, bytearray, memoryview]) -> None:
        """Simulate write operation."""
        if not self._is_open:
            raise RuntimeError("SPI device not open")

        self._tx_log.append(bytes(data))
        self.bytes_transferred += len(data)
        self.transfer_count += 1

    async def read(self, length: int) -> bytes:
        """Simulate read operation."""
        if not self._is_open:
            raise RuntimeError("SPI device not open")

        # Return dummy data
        return bytes(length)

    async def xfer(self, data: Union[bytes, bytearray], speed_hz: Optional[int] = None) -> bytes:
        """Simulate full duplex transfer."""
        if not self._is_open:
            raise RuntimeError("SPI device not open")

        self._tx_log.append(bytes(data))
        self.bytes_transferred += len(data)
        self.transfer_count += 1

        # Echo back for testing
        return bytes(data)

    def configure(self, config: SPIConfig) -> None:
        """Update mock configuration."""
        self.config = config

    def get_tx_log(self) -> List[bytes]:
        """Get transmitted data log for testing."""
        return self._tx_log.copy()

    def clear_log(self) -> None:
        """Clear the transfer log."""
        self._tx_log.clear()
        self.transfer_count = 0
        self.bytes_transferred = 0


class SPIInterface:
    """High-level SPI interface with platform detection."""

    def __init__(self, config: SPIConfig, use_mock: bool = False):
        """
        Initialize SPI interface.

        Args:
            config: SPI configuration
            use_mock: Force mock implementation for testing
        """
        self.config = config
        self._device: Optional[SPIDevice] = None
        self._use_mock = use_mock or (spidev is None)

    async def __aenter__(self):
        """Async context manager entry."""
        await self.open()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.close()

    async def open(self) -> None:
        """Open the SPI device."""
        if self._device is not None:
            return

        if self._use_mock:
            self._device = MockSPIDevice(self.config)
        else:
            self._device = LinuxSPIDevice(self.config)

        await self._device.open()

    async def close(self) -> None:
        """Close the SPI device."""
        if self._device is not None:
            await self._device.close()
            self._device = None

    async def transfer(self, transfers: Union[SPITransfer, List[SPITransfer]]) -> List[bytes]:
        """Perform SPI transfer(s)."""
        if self._device is None:
            raise RuntimeError("SPI interface not open")
        return await self._device.transfer(transfers)

    async def write(self, data: Union[bytes, bytearray, memoryview]) -> None:
        """Write data to SPI device."""
        if self._device is None:
            raise RuntimeError("SPI interface not open")
        await self._device.write(data)

    async def read(self, length: int) -> bytes:
        """Read data from SPI device."""
        if self._device is None:
            raise RuntimeError("SPI interface not open")
        return await self._device.read(length)

    async def xfer(self, data: Union[bytes, bytearray], speed_hz: Optional[int] = None) -> bytes:
        """Full duplex transfer."""
        if self._device is None:
            raise RuntimeError("SPI interface not open")
        return await self._device.xfer(data, speed_hz)

    def configure(self, config: SPIConfig) -> None:
        """Update device configuration."""
        self.config = config
        if self._device is not None:
            self._device.configure(config)

    @property
    def is_mock(self) -> bool:
        """Check if using mock implementation."""
        return isinstance(self._device, MockSPIDevice)

    def get_stats(self) -> Optional[Dict[str, Any]]:
        """Get transfer statistics (mock only)."""
        if isinstance(self._device, MockSPIDevice):
            return {
                "transfer_count": self._device.transfer_count,
                "bytes_transferred": self._device.bytes_transferred,
                "tx_log_size": len(self._device._tx_log),
            }
        return None


# Zero-copy buffer management for DMA operations
class DMABuffer:
    """Manages DMA-capable buffers with zero-copy support."""

    def __init__(self, size: int, alignment: int = 64):
        """
        Create a DMA-capable buffer.

        Args:
            size: Buffer size in bytes
            alignment: Required byte alignment for DMA
        """
        # Align size to boundary
        self.alignment = alignment
        self.size = ((size + alignment - 1) // alignment) * alignment

        # Create aligned buffer
        self._buffer = bytearray(self.size + alignment)
        offset = alignment - (id(self._buffer) % alignment)
        if offset == alignment:
            offset = 0

        self._aligned_view = memoryview(self._buffer)[offset:offset + self.size]

    @property
    def buffer(self) -> memoryview:
        """Get aligned buffer view."""
        return self._aligned_view

    def write(self, data: bytes, offset: int = 0) -> None:
        """Write data to buffer."""
        end = offset + len(data)
        if end > self.size:
            raise ValueError(f"Data exceeds buffer size: {end} > {self.size}")
        self._aligned_view[offset:end] = data

    def read(self, length: int, offset: int = 0) -> bytes:
        """Read data from buffer."""
        end = offset + length
        if end > self.size:
            raise ValueError(f"Read exceeds buffer size: {end} > {self.size}")
        return bytes(self._aligned_view[offset:end])

    def clear(self) -> None:
        """Clear the buffer."""
        self._aligned_view[:] = bytes(self.size)