"""
GPIO Hardware Abstraction Layer using modern kernel API.

Provides platform-agnostic GPIO interface using libgpiod for modern
kernel compatibility (works with kernel 4.8+ and recommended for 5.x+).
"""

import asyncio
import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum, IntEnum, auto
from typing import Optional, Dict, List, Callable, Any, Set
import logging

try:
    import gpiod
    GPIOD_VERSION = int(gpiod.__version__.split('.')[0]) if hasattr(gpiod, '__version__') else 1
except ImportError:
    gpiod = None
    GPIOD_VERSION = None
    logging.warning("gpiod not available - using mock GPIO implementation")

logger = logging.getLogger(__name__)


class GPIODirection(Enum):
    """GPIO pin direction."""
    INPUT = auto()
    OUTPUT = auto()


class GPIOEdge(Enum):
    """GPIO edge detection types."""
    NONE = auto()
    RISING = auto()
    FALLING = auto()
    BOTH = auto()


class GPIOValue(IntEnum):
    """GPIO pin values."""
    LOW = 0
    HIGH = 1


class GPIOPull(Enum):
    """GPIO pull resistor configuration."""
    NONE = auto()
    UP = auto()
    DOWN = auto()


@dataclass
class GPIOEvent:
    """GPIO event data."""
    pin: int
    timestamp: float  # Unix timestamp
    edge: GPIOEdge
    value: GPIOValue


@dataclass
class GPIOPin:
    """GPIO pin configuration and state."""
    number: int
    direction: GPIODirection = GPIODirection.INPUT
    value: GPIOValue = GPIOValue.LOW
    pull: GPIOPull = GPIOPull.NONE
    edge: GPIOEdge = GPIOEdge.NONE
    active_low: bool = False
    label: Optional[str] = None
    consumer: str = "chatterpi-eyes"


class GPIOController(ABC):
    """Abstract base class for GPIO implementations."""

    @abstractmethod
    async def setup_pin(self, pin: GPIOPin) -> None:
        """Configure a GPIO pin."""
        pass

    @abstractmethod
    async def cleanup_pin(self, pin_number: int) -> None:
        """Release a GPIO pin."""
        pass

    @abstractmethod
    async def set_value(self, pin_number: int, value: GPIOValue) -> None:
        """Set output pin value."""
        pass

    @abstractmethod
    async def get_value(self, pin_number: int) -> GPIOValue:
        """Get pin value."""
        pass

    @abstractmethod
    async def set_values(self, values: Dict[int, GPIOValue]) -> None:
        """Set multiple pin values simultaneously."""
        pass

    @abstractmethod
    async def wait_for_edge(self, pin_number: int, timeout: Optional[float] = None) -> Optional[GPIOEvent]:
        """Wait for edge event on a pin."""
        pass

    @abstractmethod
    def add_event_callback(self, pin_number: int, callback: Callable[[GPIOEvent], None]) -> None:
        """Add edge event callback."""
        pass

    @abstractmethod
    def remove_event_callback(self, pin_number: int, callback: Callable[[GPIOEvent], None]) -> None:
        """Remove edge event callback."""
        pass

    @abstractmethod
    async def cleanup(self) -> None:
        """Clean up all GPIO resources."""
        pass


class LibGPIODController(GPIOController):
    """GPIO controller using libgpiod library."""

    def __init__(self, chip_name: str = "gpiochip0"):
        """
        Initialize GPIO controller.

        Args:
            chip_name: GPIO chip device name (e.g., "gpiochip0")
        """
        if gpiod is None:
            raise ImportError("gpiod library not available")

        self.chip_name = chip_name
        self.chip = None
        self._lines: Dict[int, Any] = {}  # Pin number -> line object
        self._configs: Dict[int, GPIOPin] = {}  # Pin configurations
        self._callbacks: Dict[int, List[Callable]] = {}  # Event callbacks
        self._event_tasks: Dict[int, asyncio.Task] = {}  # Event monitoring tasks

        # Open the GPIO chip
        self._open_chip()

    def _open_chip(self) -> None:
        """Open the GPIO chip device."""
        if GPIOD_VERSION >= 2:
            # gpiod v2.x API
            self.chip = gpiod.Chip(self.chip_name)
        else:
            # gpiod v1.x API
            self.chip = gpiod.Chip(self.chip_name)

        logger.info(f"Opened GPIO chip: {self.chip_name} (gpiod v{GPIOD_VERSION})")

    async def setup_pin(self, pin: GPIOPin) -> None:
        """Configure a GPIO pin."""
        # Clean up existing configuration
        if pin.number in self._lines:
            await self.cleanup_pin(pin.number)

        self._configs[pin.number] = pin

        if GPIOD_VERSION >= 2:
            await self._setup_pin_v2(pin)
        else:
            await self._setup_pin_v1(pin)

        # Start event monitoring if needed
        if pin.edge != GPIOEdge.NONE and pin.direction == GPIODirection.INPUT:
            await self._start_event_monitoring(pin.number)

        logger.debug(f"Configured GPIO{pin.number} as {pin.direction.name}")

    async def _setup_pin_v2(self, pin: GPIOPin) -> None:
        """Setup pin using gpiod v2 API."""
        # Build line configuration
        config = gpiod.LineSettings()

        if pin.direction == GPIODirection.OUTPUT:
            config.direction = gpiod.line.Direction.OUTPUT
            config.output_value = gpiod.line.Value(pin.value)
        else:
            config.direction = gpiod.line.Direction.INPUT

            # Set pull resistor
            if pin.pull == GPIOPull.UP:
                config.bias = gpiod.line.Bias.PULL_UP
            elif pin.pull == GPIOPull.DOWN:
                config.bias = gpiod.line.Bias.PULL_DOWN
            else:
                config.bias = gpiod.line.Bias.DISABLED

            # Set edge detection
            if pin.edge == GPIOEdge.RISING:
                config.edge_detection = gpiod.line.Edge.RISING
            elif pin.edge == GPIOEdge.FALLING:
                config.edge_detection = gpiod.line.Edge.FALLING
            elif pin.edge == GPIOEdge.BOTH:
                config.edge_detection = gpiod.line.Edge.BOTH
            else:
                config.edge_detection = gpiod.line.Edge.NONE

        # Request the line
        req_config = gpiod.LineRequest()
        req_config.consumer = pin.consumer
        req_config.add_line_settings([pin.number], config)

        self._lines[pin.number] = self.chip.request_lines(req_config)

    async def _setup_pin_v1(self, pin: GPIOPin) -> None:
        """Setup pin using gpiod v1 API."""
        line = self.chip.get_line(pin.number)

        if pin.direction == GPIODirection.OUTPUT:
            # Request as output
            line.request(
                consumer=pin.consumer,
                type=gpiod.LINE_REQ_DIR_OUT,
                default_val=pin.value
            )
        else:
            # Build input flags
            flags = gpiod.LINE_REQ_DIR_IN

            if pin.pull == GPIOPull.UP:
                flags |= gpiod.LINE_REQ_FLAG_BIAS_PULL_UP
            elif pin.pull == GPIOPull.DOWN:
                flags |= gpiod.LINE_REQ_FLAG_BIAS_PULL_DOWN

            if pin.edge == GPIOEdge.RISING:
                flags |= gpiod.LINE_REQ_EV_RISING_EDGE
            elif pin.edge == GPIOEdge.FALLING:
                flags |= gpiod.LINE_REQ_EV_FALLING_EDGE
            elif pin.edge == GPIOEdge.BOTH:
                flags |= gpiod.LINE_REQ_EV_BOTH_EDGES

            line.request(consumer=pin.consumer, type=flags)

        self._lines[pin.number] = line

    async def cleanup_pin(self, pin_number: int) -> None:
        """Release a GPIO pin."""
        # Stop event monitoring
        if pin_number in self._event_tasks:
            self._event_tasks[pin_number].cancel()
            try:
                await self._event_tasks[pin_number]
            except asyncio.CancelledError:
                pass
            del self._event_tasks[pin_number]

        # Release the line
        if pin_number in self._lines:
            line = self._lines[pin_number]
            if GPIOD_VERSION >= 2:
                line.release()
            else:
                line.release()
            del self._lines[pin_number]

        # Clean up config and callbacks
        self._configs.pop(pin_number, None)
        self._callbacks.pop(pin_number, None)

        logger.debug(f"Released GPIO{pin_number}")

    async def set_value(self, pin_number: int, value: GPIOValue) -> None:
        """Set output pin value."""
        if pin_number not in self._lines:
            raise ValueError(f"Pin {pin_number} not configured")

        if self._configs[pin_number].direction != GPIODirection.OUTPUT:
            raise ValueError(f"Pin {pin_number} is not configured as output")

        line = self._lines[pin_number]

        if GPIOD_VERSION >= 2:
            line.set_value(pin_number, gpiod.line.Value(value))
        else:
            line.set_value(value)

    async def get_value(self, pin_number: int) -> GPIOValue:
        """Get pin value."""
        if pin_number not in self._lines:
            raise ValueError(f"Pin {pin_number} not configured")

        line = self._lines[pin_number]

        if GPIOD_VERSION >= 2:
            value = line.get_value(pin_number)
            return GPIOValue.HIGH if value == gpiod.line.Value.ACTIVE else GPIOValue.LOW
        else:
            value = line.get_value()
            return GPIOValue(value)

    async def set_values(self, values: Dict[int, GPIOValue]) -> None:
        """Set multiple pin values simultaneously."""
        # Group by line request for v2, or set individually
        if GPIOD_VERSION >= 2:
            # Group pins that share the same line request
            updates = {}
            for pin, value in values.items():
                if pin in self._lines:
                    line = self._lines[pin]
                    if line not in updates:
                        updates[line] = {}
                    updates[line][pin] = gpiod.line.Value(value)

            # Apply updates
            for line, pin_values in updates.items():
                line.set_values(pin_values)
        else:
            # Set values individually
            for pin, value in values.items():
                await self.set_value(pin, value)

    async def wait_for_edge(self, pin_number: int, timeout: Optional[float] = None) -> Optional[GPIOEvent]:
        """Wait for edge event on a pin."""
        if pin_number not in self._lines:
            raise ValueError(f"Pin {pin_number} not configured")

        config = self._configs[pin_number]
        if config.edge == GPIOEdge.NONE:
            raise ValueError(f"Pin {pin_number} has no edge detection configured")

        line = self._lines[pin_number]
        start_time = time.time()

        while True:
            remaining = None if timeout is None else max(0, timeout - (time.time() - start_time))

            if GPIOD_VERSION >= 2:
                # Wait for event using v2 API
                if line.wait_edge_events(timeout=remaining):
                    event = line.read_edge_events(1)[0]
                    edge = GPIOEdge.RISING if event.event_type == gpiod.EdgeEvent.Type.RISING else GPIOEdge.FALLING
                    return GPIOEvent(
                        pin=pin_number,
                        timestamp=event.timestamp_ns / 1e9,
                        edge=edge,
                        value=await self.get_value(pin_number)
                    )
            else:
                # Wait for event using v1 API
                if line.event_wait(timeout=remaining or 0):
                    event = line.event_read()
                    if event.type == gpiod.LineEvent.RISING_EDGE:
                        edge = GPIOEdge.RISING
                    elif event.type == gpiod.LineEvent.FALLING_EDGE:
                        edge = GPIOEdge.FALLING
                    else:
                        edge = GPIOEdge.BOTH

                    return GPIOEvent(
                        pin=pin_number,
                        timestamp=event.timestamp / 1e9,
                        edge=edge,
                        value=await self.get_value(pin_number)
                    )

            if timeout is not None and (time.time() - start_time) >= timeout:
                return None

            # Brief async yield to prevent blocking
            await asyncio.sleep(0.001)

    async def _start_event_monitoring(self, pin_number: int) -> None:
        """Start background task for event monitoring."""
        if pin_number in self._event_tasks:
            return

        async def monitor():
            """Monitor pin for events."""
            while True:
                try:
                    event = await self.wait_for_edge(pin_number, timeout=1.0)
                    if event and pin_number in self._callbacks:
                        for callback in self._callbacks[pin_number]:
                            try:
                                callback(event)
                            except Exception as e:
                                logger.error(f"Error in GPIO callback: {e}")
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.error(f"Error monitoring GPIO{pin_number}: {e}")
                    await asyncio.sleep(0.1)

        self._event_tasks[pin_number] = asyncio.create_task(monitor())

    def add_event_callback(self, pin_number: int, callback: Callable[[GPIOEvent], None]) -> None:
        """Add edge event callback."""
        if pin_number not in self._callbacks:
            self._callbacks[pin_number] = []
        self._callbacks[pin_number].append(callback)

    def remove_event_callback(self, pin_number: int, callback: Callable[[GPIOEvent], None]) -> None:
        """Remove edge event callback."""
        if pin_number in self._callbacks:
            try:
                self._callbacks[pin_number].remove(callback)
            except ValueError:
                pass

    async def cleanup(self) -> None:
        """Clean up all GPIO resources."""
        # Cancel all event tasks
        for task in self._event_tasks.values():
            task.cancel()

        # Wait for tasks to complete
        if self._event_tasks:
            await asyncio.gather(*self._event_tasks.values(), return_exceptions=True)

        # Release all lines
        for pin_number in list(self._lines.keys()):
            await self.cleanup_pin(pin_number)

        # Close the chip
        if self.chip:
            self.chip.close()
            self.chip = None

        logger.info("GPIO controller cleaned up")


class MockGPIOController(GPIOController):
    """Mock GPIO controller for testing."""

    def __init__(self):
        self._pins: Dict[int, GPIOPin] = {}
        self._values: Dict[int, GPIOValue] = {}
        self._callbacks: Dict[int, List[Callable]] = {}
        self._event_queue: asyncio.Queue = asyncio.Queue()
        self.setup_count = 0
        self.write_count = 0
        self.read_count = 0

    async def setup_pin(self, pin: GPIOPin) -> None:
        """Configure a GPIO pin."""
        self._pins[pin.number] = pin
        self._values[pin.number] = pin.value
        self.setup_count += 1
        logger.debug(f"Mock: Configured GPIO{pin.number} as {pin.direction.name}")

    async def cleanup_pin(self, pin_number: int) -> None:
        """Release a GPIO pin."""
        self._pins.pop(pin_number, None)
        self._values.pop(pin_number, None)
        self._callbacks.pop(pin_number, None)
        logger.debug(f"Mock: Released GPIO{pin_number}")

    async def set_value(self, pin_number: int, value: GPIOValue) -> None:
        """Set output pin value."""
        if pin_number not in self._pins:
            raise ValueError(f"Pin {pin_number} not configured")

        if self._pins[pin_number].direction != GPIODirection.OUTPUT:
            raise ValueError(f"Pin {pin_number} is not configured as output")

        old_value = self._values.get(pin_number, GPIOValue.LOW)
        self._values[pin_number] = value
        self.write_count += 1

        # Simulate edge events for testing
        if old_value != value and pin_number in self._callbacks:
            edge = GPIOEdge.RISING if value == GPIOValue.HIGH else GPIOEdge.FALLING
            event = GPIOEvent(
                pin=pin_number,
                timestamp=time.time(),
                edge=edge,
                value=value
            )
            for callback in self._callbacks[pin_number]:
                callback(event)

    async def get_value(self, pin_number: int) -> GPIOValue:
        """Get pin value."""
        if pin_number not in self._pins:
            raise ValueError(f"Pin {pin_number} not configured")

        self.read_count += 1
        return self._values.get(pin_number, GPIOValue.LOW)

    async def set_values(self, values: Dict[int, GPIOValue]) -> None:
        """Set multiple pin values simultaneously."""
        for pin, value in values.items():
            await self.set_value(pin, value)

    async def wait_for_edge(self, pin_number: int, timeout: Optional[float] = None) -> Optional[GPIOEvent]:
        """Wait for edge event on a pin."""
        if pin_number not in self._pins:
            raise ValueError(f"Pin {pin_number} not configured")

        try:
            # Wait for event from queue
            event = await asyncio.wait_for(self._event_queue.get(), timeout=timeout)
            if event.pin == pin_number:
                return event
            # Put it back if not for this pin
            await self._event_queue.put(event)
        except asyncio.TimeoutError:
            pass

        return None

    def add_event_callback(self, pin_number: int, callback: Callable[[GPIOEvent], None]) -> None:
        """Add edge event callback."""
        if pin_number not in self._callbacks:
            self._callbacks[pin_number] = []
        self._callbacks[pin_number].append(callback)

    def remove_event_callback(self, pin_number: int, callback: Callable[[GPIOEvent], None]) -> None:
        """Remove edge event callback."""
        if pin_number in self._callbacks:
            try:
                self._callbacks[pin_number].remove(callback)
            except ValueError:
                pass

    async def cleanup(self) -> None:
        """Clean up all GPIO resources."""
        self._pins.clear()
        self._values.clear()
        self._callbacks.clear()
        logger.info("Mock GPIO controller cleaned up")

    async def simulate_event(self, pin_number: int, edge: GPIOEdge) -> None:
        """Simulate a GPIO event for testing."""
        value = GPIOValue.HIGH if edge == GPIOEdge.RISING else GPIOValue.LOW
        event = GPIOEvent(
            pin=pin_number,
            timestamp=time.time(),
            edge=edge,
            value=value
        )
        await self._event_queue.put(event)

        # Trigger callbacks
        if pin_number in self._callbacks:
            for callback in self._callbacks[pin_number]:
                callback(event)


class GPIOInterface:
    """High-level GPIO interface with platform detection."""

    def __init__(self, chip_name: str = "gpiochip0", use_mock: bool = False):
        """
        Initialize GPIO interface.

        Args:
            chip_name: GPIO chip device name
            use_mock: Force mock implementation for testing
        """
        self._controller: Optional[GPIOController] = None
        self._chip_name = chip_name
        self._use_mock = use_mock or (gpiod is None)
        self._configured_pins: Set[int] = set()

    async def __aenter__(self):
        """Async context manager entry."""
        await self.initialize()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.cleanup()

    async def initialize(self) -> None:
        """Initialize the GPIO controller."""
        if self._controller is not None:
            return

        if self._use_mock:
            self._controller = MockGPIOController()
        else:
            self._controller = LibGPIODController(self._chip_name)

        logger.info(f"Initialized {'mock' if self._use_mock else 'hardware'} GPIO controller")

    async def setup_pin(self, pin: GPIOPin) -> None:
        """Configure a GPIO pin."""
        if self._controller is None:
            await self.initialize()

        await self._controller.setup_pin(pin)
        self._configured_pins.add(pin.number)

    async def setup_output(self, pin_number: int, initial_value: GPIOValue = GPIOValue.LOW,
                          label: Optional[str] = None) -> None:
        """Convenience method to setup an output pin."""
        pin = GPIOPin(
            number=pin_number,
            direction=GPIODirection.OUTPUT,
            value=initial_value,
            label=label
        )
        await self.setup_pin(pin)

    async def setup_input(self, pin_number: int, pull: GPIOPull = GPIOPull.NONE,
                         edge: GPIOEdge = GPIOEdge.NONE, label: Optional[str] = None) -> None:
        """Convenience method to setup an input pin."""
        pin = GPIOPin(
            number=pin_number,
            direction=GPIODirection.INPUT,
            pull=pull,
            edge=edge,
            label=label
        )
        await self.setup_pin(pin)

    async def set_high(self, pin_number: int) -> None:
        """Set pin to high."""
        await self._controller.set_value(pin_number, GPIOValue.HIGH)

    async def set_low(self, pin_number: int) -> None:
        """Set pin to low."""
        await self._controller.set_value(pin_number, GPIOValue.LOW)

    async def toggle(self, pin_number: int) -> None:
        """Toggle pin value."""
        current = await self._controller.get_value(pin_number)
        new_value = GPIOValue.LOW if current == GPIOValue.HIGH else GPIOValue.HIGH
        await self._controller.set_value(pin_number, new_value)

    async def read(self, pin_number: int) -> bool:
        """Read pin value as boolean."""
        value = await self._controller.get_value(pin_number)
        return value == GPIOValue.HIGH

    async def cleanup(self) -> None:
        """Clean up all GPIO resources."""
        if self._controller is not None:
            await self._controller.cleanup()
            self._controller = None
            self._configured_pins.clear()

    @property
    def is_mock(self) -> bool:
        """Check if using mock implementation."""
        return isinstance(self._controller, MockGPIOController)

    def get_stats(self) -> Optional[Dict[str, Any]]:
        """Get controller statistics (mock only)."""
        if isinstance(self._controller, MockGPIOController):
            return {
                "setup_count": self._controller.setup_count,
                "write_count": self._controller.write_count,
                "read_count": self._controller.read_count,
                "configured_pins": len(self._configured_pins),
            }
        return None