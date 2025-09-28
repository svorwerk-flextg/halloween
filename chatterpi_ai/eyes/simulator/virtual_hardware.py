"""
Virtual Hardware Simulator for ChatterPi Eyes.

This module provides a complete simulation of the ChatterPi eye hardware including:
- Virtual SPI displays with realistic rendering
- GPIO pin simulation with state tracking
- I2C device simulation
- Performance metrics and debugging tools
- Pygame visualization with optional bezel rendering
"""

import asyncio
import logging
import time
import struct
import threading
from collections import deque
from dataclasses import dataclass, field
from enum import IntEnum, Enum, auto
from pathlib import Path
from typing import Optional, Dict, List, Tuple, Any, Callable, Union
import numpy as np

try:
    import pygame
    import pygame.gfxdraw
except ImportError:
    raise ImportError("pygame is required. Install with: pip install pygame")

logger = logging.getLogger(__name__)


# Display command constants for common display controllers
class ST7735Commands(IntEnum):
    """ST7735/ST7789 display commands."""
    NOP = 0x00
    SWRESET = 0x01
    RDDID = 0x04
    RDDST = 0x09
    SLPIN = 0x10
    SLPOUT = 0x11
    PTLON = 0x12
    NORON = 0x13
    INVOFF = 0x20
    INVON = 0x21
    DISPOFF = 0x28
    DISPON = 0x29
    CASET = 0x2A
    RASET = 0x2B
    RAMWR = 0x2C
    RAMRD = 0x2E
    MADCTL = 0x36
    COLMOD = 0x3A
    FRMCTR1 = 0xB1
    FRMCTR2 = 0xB2
    FRMCTR3 = 0xB3
    INVCTR = 0xB4
    PWCTR1 = 0xC0
    PWCTR2 = 0xC1
    PWCTR3 = 0xC2
    PWCTR4 = 0xC3
    PWCTR5 = 0xC4
    VMCTR1 = 0xC5


class SSD1351Commands(IntEnum):
    """SSD1351 OLED display commands."""
    SETCOLUMN = 0x15
    SETROW = 0x75
    WRITERAM = 0x5C
    READRAM = 0x5D
    SETREMAP = 0xA0
    STARTLINE = 0xA1
    DISPLAYOFFSET = 0xA2
    DISPLAYALLOFF = 0xA4
    DISPLAYALLON = 0xA5
    NORMALDISPLAY = 0xA6
    INVERTDISPLAY = 0xA7
    FUNCTIONSELECT = 0xAB
    DISPLAYOFF = 0xAE
    DISPLAYON = 0xAF
    PRECHARGE = 0xB1
    DISPLAYENHANCE = 0xB2
    CLOCKDIV = 0xB3
    SETVSL = 0xB4
    SETGPIO = 0xB5
    PRECHARGE2 = 0xB6
    SETGRAY = 0xB8
    USELUT = 0xB9
    PRECHARGELEVEL = 0xBB
    VCOMH = 0xBE
    CONTRASTABC = 0xC1
    CONTRASTMASTER = 0xC7
    MUXRATIO = 0xCA
    COMMANDLOCK = 0xFD


@dataclass
class VirtualGPIOPin:
    """Virtual GPIO pin state."""
    number: int
    direction: str = "input"  # "input" or "output"
    value: int = 0
    pull: Optional[str] = None  # "up", "down", or None
    edge: Optional[str] = None  # "rising", "falling", "both", or None
    callbacks: List[Callable] = field(default_factory=list)
    last_change: float = field(default_factory=time.time)
    interrupt_count: int = 0


@dataclass
class VirtualI2CDevice:
    """Virtual I2C device simulation."""
    address: int
    name: str
    registers: Dict[int, int] = field(default_factory=dict)
    read_count: int = 0
    write_count: int = 0


@dataclass
class SPITransferLog:
    """Log entry for SPI transfer."""
    timestamp: float
    bus: int
    device: int
    tx_data: bytes
    rx_data: bytes
    speed_hz: int
    mode: int


@dataclass
class DisplayState:
    """State of a virtual display."""
    width: int
    height: int
    color_depth: int = 16  # RGB565 by default
    framebuffer: np.ndarray = field(init=False)
    backlight: float = 1.0
    inverted: bool = False
    sleep_mode: bool = False
    rotation: int = 0
    x_start: int = 0
    y_start: int = 0
    x_end: int = 0
    y_end: int = 0
    write_mode: bool = False
    current_command: Optional[int] = None
    command_data: bytearray = field(default_factory=bytearray)
    pixel_buffer: bytearray = field(default_factory=bytearray)

    def __post_init__(self):
        """Initialize framebuffer after dataclass creation."""
        self.framebuffer = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        self.x_end = self.width - 1
        self.y_end = self.height - 1


class VirtualHardware:
    """
    Complete hardware simulator for ChatterPi eyes.

    Provides virtual implementations of:
    - SPI displays with command processing
    - GPIO pins with interrupt simulation
    - I2C devices with register access
    - Performance metrics and debugging
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        """
        Initialize virtual hardware.

        Args:
            config: Configuration dictionary with options:
                - display_width: Width of each eye display (default: 128)
                - display_height: Height of each eye display (default: 128)
                - display_type: "OLED" or "TFT" (default: "TFT")
                - spi_speed_hz: Simulated SPI speed (default: 32000000)
                - enable_visualization: Enable pygame window (default: True)
                - enable_bezel: Show display bezels (default: True)
                - window_scale: Scale factor for window (default: 3)
                - fps_limit: FPS limit for visualization (default: 60)
        """
        self.config = config or {}

        # Display configuration
        self.display_width = self.config.get('display_width', 128)
        self.display_height = self.config.get('display_height', 128)
        self.display_type = self.config.get('display_type', 'TFT')
        self.window_scale = self.config.get('window_scale', 3)
        self.fps_limit = self.config.get('fps_limit', 60)

        # Virtual displays (left and right eye)
        self.displays: Dict[Tuple[int, int], DisplayState] = {
            (0, 0): DisplayState(self.display_width, self.display_height),  # SPI0.0 - Left eye
            (0, 1): DisplayState(self.display_width, self.display_height),  # SPI0.1 - Right eye
        }

        # GPIO pins
        self.gpio_pins: Dict[int, VirtualGPIOPin] = {}
        self._gpio_lock = threading.Lock()

        # I2C devices
        self.i2c_devices: Dict[int, VirtualI2CDevice] = {}

        # SPI state
        self.spi_transfers: deque = deque(maxlen=1000)
        self.spi_speed_hz = self.config.get('spi_speed_hz', 32_000_000)
        self.spi_mode = 0
        self._spi_lock = threading.Lock()

        # Performance metrics
        self.metrics = {
            'spi_transfers': 0,
            'spi_bytes': 0,
            'gpio_writes': 0,
            'gpio_reads': 0,
            'gpio_interrupts': 0,
            'i2c_transactions': 0,
            'frame_renders': 0,
            'last_fps': 0.0,
            'avg_latency_ms': 0.0,
            'power_mw': 0.0,
            'temperature_c': 25.0,
        }
        self._metrics_lock = threading.Lock()

        # Visualization
        self.enable_visualization = self.config.get('enable_visualization', True)
        self.enable_bezel = self.config.get('enable_bezel', True)
        self.pygame_initialized = False
        self.screen: Optional[pygame.Surface] = None
        self.clock: Optional[pygame.time.Clock] = None
        self.running = False
        self.render_thread: Optional[threading.Thread] = None

        # Debug overlay
        self.show_debug = self.config.get('show_debug', False)
        self.command_log: deque = deque(maxlen=20)

        # Recording/replay
        self.recording = False
        self.replaying = False
        self.record_buffer: List[Dict[str, Any]] = []

        # Hardware failure simulation
        self.failure_modes: Dict[str, bool] = {
            'spi_timeout': False,
            'gpio_stuck': False,
            'i2c_nack': False,
            'display_dead_pixel': False,
            'backlight_flicker': False,
        }

        # Initialize pygame if visualization enabled
        if self.enable_visualization:
            self._init_pygame()

    def _init_pygame(self):
        """Initialize pygame for visualization."""
        try:
            pygame.init()

            # Calculate window size
            bezel_padding = 20 if self.enable_bezel else 0
            eye_spacing = 30

            window_width = (
                (self.display_width * 2 + eye_spacing) * self.window_scale +
                bezel_padding * 4
            )
            window_height = (
                self.display_height * self.window_scale +
                bezel_padding * 2 + 100  # Extra space for debug info
            )

            # Create window
            self.screen = pygame.display.set_mode((window_width, window_height))
            pygame.display.set_caption("ChatterPi Eyes - Hardware Simulator")

            # Load or create fonts
            try:
                self.font_small = pygame.font.Font(None, 16)
                self.font_medium = pygame.font.Font(None, 20)
                self.font_large = pygame.font.Font(None, 24)
            except:
                self.font_small = pygame.font.SysFont('monospace', 12)
                self.font_medium = pygame.font.SysFont('monospace', 16)
                self.font_large = pygame.font.SysFont('monospace', 20)

            self.clock = pygame.time.Clock()
            self.pygame_initialized = True

            logger.info(f"Pygame initialized: {window_width}x{window_height} window")

        except Exception as e:
            logger.error(f"Failed to initialize pygame: {e}")
            self.enable_visualization = False
            self.pygame_initialized = False

    # SPI Interface Methods

    async def spi_open(self, bus: int, device: int) -> None:
        """Open SPI device."""
        logger.debug(f"Opening SPI{bus}.{device}")

    async def spi_transfer(self, bus: int, device: int, data: bytes,
                          speed_hz: Optional[int] = None) -> bytes:
        """
        Perform SPI transfer to virtual display.

        Args:
            bus: SPI bus number
            device: SPI device number
            data: Data to transfer
            speed_hz: Transfer speed (for simulation delay)

        Returns:
            Received data (simulated)
        """
        with self._spi_lock:
            # Log transfer
            transfer_log = SPITransferLog(
                timestamp=time.time(),
                bus=bus,
                device=device,
                tx_data=data,
                rx_data=bytes(len(data)),  # Mock response
                speed_hz=speed_hz or self.spi_speed_hz,
                mode=self.spi_mode
            )
            self.spi_transfers.append(transfer_log)

            # Update metrics
            with self._metrics_lock:
                self.metrics['spi_transfers'] += 1
                self.metrics['spi_bytes'] += len(data)

            # Process display commands
            display_key = (bus, device)
            if display_key in self.displays:
                self._process_display_data(self.displays[display_key], data)

            # Simulate transfer time
            if speed_hz:
                transfer_time = len(data) * 8 / speed_hz
                await asyncio.sleep(transfer_time)

            # Record if enabled
            if self.recording:
                self.record_buffer.append({
                    'type': 'spi_transfer',
                    'timestamp': time.time(),
                    'bus': bus,
                    'device': device,
                    'data': data.hex()
                })

            return bytes(len(data))

    def _process_display_data(self, display: DisplayState, data: bytes):
        """Process SPI data as display commands/data."""
        for byte in data:
            if not display.write_mode:
                # Command mode
                if display.current_command is None:
                    display.current_command = byte
                    display.command_data.clear()

                    # Log command
                    self.command_log.append({
                        'time': time.time(),
                        'cmd': f"0x{byte:02X}",
                        'name': self._get_command_name(byte)
                    })

                    # Process immediate commands
                    if self.display_type == 'TFT':
                        self._process_tft_command(display, byte)
                    else:
                        self._process_oled_command(display, byte)
                else:
                    # Command parameter
                    display.command_data.append(byte)
            else:
                # Data mode (pixel data)
                display.pixel_buffer.append(byte)

                # Process pixel data when we have enough
                if len(display.pixel_buffer) >= 2:  # RGB565 = 2 bytes
                    self._write_pixel(display)

    def _process_tft_command(self, display: DisplayState, cmd: int):
        """Process TFT display command."""
        if cmd == ST7735Commands.CASET:
            # Column address set - expect 4 bytes
            display.write_mode = False
        elif cmd == ST7735Commands.RASET:
            # Row address set - expect 4 bytes
            display.write_mode = False
        elif cmd == ST7735Commands.RAMWR:
            # Memory write - switch to data mode
            display.write_mode = True
            display.pixel_buffer.clear()
        elif cmd == ST7735Commands.DISPON:
            display.sleep_mode = False
        elif cmd == ST7735Commands.DISPOFF:
            display.sleep_mode = True
        elif cmd == ST7735Commands.INVON:
            display.inverted = True
        elif cmd == ST7735Commands.INVOFF:
            display.inverted = False
        elif cmd == ST7735Commands.MADCTL:
            # Memory access control (rotation)
            display.write_mode = False

    def _process_oled_command(self, display: DisplayState, cmd: int):
        """Process OLED display command."""
        if cmd == SSD1351Commands.SETCOLUMN:
            display.write_mode = False
        elif cmd == SSD1351Commands.SETROW:
            display.write_mode = False
        elif cmd == SSD1351Commands.WRITERAM:
            display.write_mode = True
            display.pixel_buffer.clear()
        elif cmd == SSD1351Commands.DISPLAYON:
            display.sleep_mode = False
        elif cmd == SSD1351Commands.DISPLAYOFF:
            display.sleep_mode = True
        elif cmd == SSD1351Commands.INVERTDISPLAY:
            display.inverted = not display.inverted

    def _write_pixel(self, display: DisplayState):
        """Write pixel from buffer to framebuffer."""
        if len(display.pixel_buffer) < 2:
            return

        # Extract RGB565 pixel
        pixel_data = (display.pixel_buffer[0] << 8) | display.pixel_buffer[1]
        display.pixel_buffer = display.pixel_buffer[2:]

        # Convert RGB565 to RGB888
        r = ((pixel_data >> 11) & 0x1F) << 3
        g = ((pixel_data >> 5) & 0x3F) << 2
        b = (pixel_data & 0x1F) << 3

        # Apply inversion if needed
        if display.inverted:
            r = 255 - r
            g = 255 - g
            b = 255 - b

        # Write to framebuffer at current position
        if display.x_start <= display.x_end and display.y_start <= display.y_end:
            x = display.x_start
            y = display.y_start

            if 0 <= x < display.width and 0 <= y < display.height:
                display.framebuffer[y, x] = [r, g, b]

            # Advance position
            display.x_start += 1
            if display.x_start > display.x_end:
                display.x_start = 0
                display.y_start += 1

    def _get_command_name(self, cmd: int) -> str:
        """Get human-readable command name."""
        if self.display_type == 'TFT':
            for name, value in ST7735Commands.__members__.items():
                if value == cmd:
                    return name
        else:
            for name, value in SSD1351Commands.__members__.items():
                if value == cmd:
                    return name
        return f"UNKNOWN(0x{cmd:02X})"

    # GPIO Interface Methods

    async def gpio_setup_pin(self, pin: int, direction: str,
                            pull: Optional[str] = None,
                            edge: Optional[str] = None) -> None:
        """Setup virtual GPIO pin."""
        with self._gpio_lock:
            self.gpio_pins[pin] = VirtualGPIOPin(
                number=pin,
                direction=direction,
                pull=pull,
                edge=edge
            )
            logger.debug(f"Setup GPIO{pin} as {direction}")

    async def gpio_set_value(self, pin: int, value: int) -> None:
        """Set GPIO pin value."""
        with self._gpio_lock:
            if pin not in self.gpio_pins:
                raise ValueError(f"GPIO{pin} not configured")

            gpio_pin = self.gpio_pins[pin]
            if gpio_pin.direction != "output":
                raise ValueError(f"GPIO{pin} is not an output")

            old_value = gpio_pin.value
            gpio_pin.value = value
            gpio_pin.last_change = time.time()

            # Update metrics
            with self._metrics_lock:
                self.metrics['gpio_writes'] += 1

            # Simulate edge detection
            if old_value != value:
                self._trigger_gpio_interrupt(pin, value)

            logger.debug(f"GPIO{pin} = {value}")

    async def gpio_get_value(self, pin: int) -> int:
        """Get GPIO pin value."""
        with self._gpio_lock:
            if pin not in self.gpio_pins:
                raise ValueError(f"GPIO{pin} not configured")

            with self._metrics_lock:
                self.metrics['gpio_reads'] += 1

            return self.gpio_pins[pin].value

    def _trigger_gpio_interrupt(self, pin: int, value: int):
        """Simulate GPIO interrupt."""
        gpio_pin = self.gpio_pins[pin]

        # Check edge detection
        trigger = False
        if gpio_pin.edge == "rising" and value == 1:
            trigger = True
        elif gpio_pin.edge == "falling" and value == 0:
            trigger = True
        elif gpio_pin.edge == "both":
            trigger = True

        if trigger:
            gpio_pin.interrupt_count += 1
            with self._metrics_lock:
                self.metrics['gpio_interrupts'] += 1

            # Call registered callbacks
            for callback in gpio_pin.callbacks:
                try:
                    callback(pin, value)
                except Exception as e:
                    logger.error(f"GPIO callback error: {e}")

    def gpio_add_callback(self, pin: int, callback: Callable) -> None:
        """Add interrupt callback for GPIO pin."""
        with self._gpio_lock:
            if pin in self.gpio_pins:
                self.gpio_pins[pin].callbacks.append(callback)

    # I2C Interface Methods

    def i2c_add_device(self, address: int, name: str) -> None:
        """Add virtual I2C device."""
        self.i2c_devices[address] = VirtualI2CDevice(
            address=address,
            name=name
        )
        logger.debug(f"Added I2C device: {name} @ 0x{address:02X}")

    async def i2c_write(self, address: int, register: int, value: int) -> None:
        """Write to I2C device register."""
        if address not in self.i2c_devices:
            if self.failure_modes['i2c_nack']:
                raise IOError(f"I2C NACK at address 0x{address:02X}")
            return

        device = self.i2c_devices[address]
        device.registers[register] = value
        device.write_count += 1

        with self._metrics_lock:
            self.metrics['i2c_transactions'] += 1

        logger.debug(f"I2C write: {device.name}[0x{register:02X}] = 0x{value:02X}")

    async def i2c_read(self, address: int, register: int) -> int:
        """Read from I2C device register."""
        if address not in self.i2c_devices:
            if self.failure_modes['i2c_nack']:
                raise IOError(f"I2C NACK at address 0x{address:02X}")
            return 0

        device = self.i2c_devices[address]
        device.read_count += 1

        with self._metrics_lock:
            self.metrics['i2c_transactions'] += 1

        return device.registers.get(register, 0)

    # Visualization Methods

    def start_visualization(self):
        """Start pygame visualization thread."""
        if not self.pygame_initialized:
            return

        if not self.running:
            self.running = True
            self.render_thread = threading.Thread(target=self._render_loop)
            self.render_thread.daemon = True
            self.render_thread.start()
            logger.info("Visualization started")

    def stop_visualization(self):
        """Stop pygame visualization."""
        self.running = False
        if self.render_thread:
            self.render_thread.join(timeout=2.0)
        logger.info("Visualization stopped")

    def _render_loop(self):
        """Main rendering loop for pygame visualization."""
        frame_count = 0
        fps_timer = time.time()

        while self.running:
            try:
                # Handle pygame events
                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key == pygame.K_d:
                            self.show_debug = not self.show_debug
                        elif event.key == pygame.K_r:
                            self.reset_displays()
                        elif event.key == pygame.K_SPACE:
                            self.capture_screenshot()

                # Clear screen
                self.screen.fill((20, 20, 20))

                # Render displays
                self._render_displays()

                # Render debug overlay
                if self.show_debug:
                    self._render_debug_overlay()

                # Update display
                pygame.display.flip()

                # Frame rate limiting
                self.clock.tick(self.fps_limit)

                # Update FPS counter
                frame_count += 1
                current_time = time.time()
                if current_time - fps_timer >= 1.0:
                    with self._metrics_lock:
                        self.metrics['last_fps'] = frame_count / (current_time - fps_timer)
                        self.metrics['frame_renders'] += frame_count
                    frame_count = 0
                    fps_timer = current_time

            except Exception as e:
                logger.error(f"Render error: {e}")
                time.sleep(0.1)

        pygame.quit()

    def _render_displays(self):
        """Render both eye displays."""
        bezel_padding = 20 if self.enable_bezel else 0
        eye_spacing = 30

        # Calculate positions
        left_x = bezel_padding
        right_x = bezel_padding + self.display_width * self.window_scale + eye_spacing
        y_pos = bezel_padding

        # Render each display
        for (bus, device), display in self.displays.items():
            x_pos = left_x if device == 0 else right_x

            # Draw bezel if enabled
            if self.enable_bezel:
                self._draw_bezel(x_pos - 10, y_pos - 10,
                               self.display_width * self.window_scale + 20,
                               self.display_height * self.window_scale + 20,
                               self.display_type)

            # Convert framebuffer to pygame surface
            if not display.sleep_mode:
                # Apply backlight
                frame = display.framebuffer * display.backlight

                # Simulate dead pixels if enabled
                if self.failure_modes['display_dead_pixel']:
                    self._simulate_dead_pixels(frame)

                # Scale up for display
                frame_scaled = np.repeat(np.repeat(frame, self.window_scale, axis=0),
                                        self.window_scale, axis=1)

                # Convert to pygame surface
                surf = pygame.surfarray.make_surface(frame_scaled.swapaxes(0, 1))
                self.screen.blit(surf, (x_pos, y_pos))
            else:
                # Display is off - show black screen
                pygame.draw.rect(self.screen, (0, 0, 0),
                               (x_pos, y_pos,
                                self.display_width * self.window_scale,
                                self.display_height * self.window_scale))

            # Draw display label
            label = "LEFT EYE" if device == 0 else "RIGHT EYE"
            text = self.font_medium.render(label, True, (150, 150, 150))
            text_rect = text.get_rect(centerx=x_pos + self.display_width * self.window_scale // 2,
                                     top=y_pos + self.display_height * self.window_scale + 5)
            self.screen.blit(text, text_rect)

    def _draw_bezel(self, x: int, y: int, width: int, height: int, display_type: str):
        """Draw realistic display bezel."""
        if display_type == 'OLED':
            # OLED - thin black bezel with slight curve
            pygame.draw.rect(self.screen, (10, 10, 10), (x, y, width, height))
            pygame.draw.rect(self.screen, (30, 30, 30), (x+2, y+2, width-4, height-4))
            pygame.draw.rect(self.screen, (0, 0, 0), (x+5, y+5, width-10, height-10))
        else:
            # TFT - thicker bezel with metallic look
            pygame.draw.rect(self.screen, (60, 60, 60), (x, y, width, height))
            pygame.draw.rect(self.screen, (80, 80, 80), (x+2, y+2, width-4, height-4))
            pygame.draw.rect(self.screen, (40, 40, 40), (x+5, y+5, width-10, height-10))
            pygame.draw.rect(self.screen, (0, 0, 0), (x+8, y+8, width-16, height-16))

    def _simulate_dead_pixels(self, frame: np.ndarray):
        """Simulate dead pixels on display."""
        # Add a few random dead pixels
        num_dead = np.random.randint(1, 5)
        for _ in range(num_dead):
            x = np.random.randint(0, frame.shape[1])
            y = np.random.randint(0, frame.shape[0])
            frame[y, x] = [0, 0, 0]

    def _render_debug_overlay(self):
        """Render debug information overlay."""
        y_offset = self.display_height * self.window_scale + 60
        x_offset = 10
        line_height = 20

        # Performance metrics
        debug_lines = [
            f"FPS: {self.metrics['last_fps']:.1f}",
            f"SPI Transfers: {self.metrics['spi_transfers']}",
            f"SPI Bytes: {self.metrics['spi_bytes']}",
            f"GPIO R/W: {self.metrics['gpio_reads']}/{self.metrics['gpio_writes']}",
            f"GPIO Interrupts: {self.metrics['gpio_interrupts']}",
            f"I2C Transactions: {self.metrics['i2c_transactions']}",
            f"Power: {self.metrics['power_mw']:.1f} mW",
            f"Temp: {self.metrics['temperature_c']:.1f} °C",
        ]

        for i, line in enumerate(debug_lines):
            text = self.font_small.render(line, True, (200, 200, 200))
            self.screen.blit(text, (x_offset, y_offset + i * line_height))

        # Command log
        x_offset = 250
        text = self.font_medium.render("Recent Commands:", True, (200, 200, 200))
        self.screen.blit(text, (x_offset, y_offset))

        for i, cmd_entry in enumerate(list(self.command_log)[-8:]):
            time_str = f"{cmd_entry['time']:.2f}"[-6:]
            cmd_text = f"{time_str}: {cmd_entry['name']} ({cmd_entry['cmd']})"
            text = self.font_small.render(cmd_text, True, (150, 150, 150))
            self.screen.blit(text, (x_offset, y_offset + 25 + i * 15))

        # GPIO states
        x_offset = 500
        text = self.font_medium.render("GPIO States:", True, (200, 200, 200))
        self.screen.blit(text, (x_offset, y_offset))

        gpio_y = y_offset + 25
        for pin_num, pin in sorted(self.gpio_pins.items())[:8]:
            state_char = "↑" if pin.value else "↓"
            dir_char = "O" if pin.direction == "output" else "I"
            gpio_text = f"GPIO{pin_num:02d} {dir_char} {state_char}"
            color = (100, 255, 100) if pin.value else (100, 100, 100)
            text = self.font_small.render(gpio_text, True, color)
            self.screen.blit(text, (x_offset, gpio_y))
            gpio_y += 15

        # Failure modes indicator
        if any(self.failure_modes.values()):
            x_offset = 650
            text = self.font_medium.render("FAILURES:", True, (255, 100, 100))
            self.screen.blit(text, (x_offset, y_offset))

            fail_y = y_offset + 25
            for mode, active in self.failure_modes.items():
                if active:
                    text = self.font_small.render(mode.replace('_', ' ').upper(),
                                                 True, (255, 150, 150))
                    self.screen.blit(text, (x_offset, fail_y))
                    fail_y += 15

    # Utility Methods

    def reset_displays(self):
        """Reset all displays to initial state."""
        for display in self.displays.values():
            display.framebuffer.fill(0)
            display.backlight = 1.0
            display.inverted = False
            display.sleep_mode = False
            display.x_start = 0
            display.y_start = 0
            display.write_mode = False
            display.current_command = None
            display.command_data.clear()
            display.pixel_buffer.clear()

        logger.info("Displays reset")

    def capture_screenshot(self):
        """Capture screenshot of current display state."""
        timestamp = time.strftime("%Y%m%d_%H%M%S")
        filename = f"chatterpi_eyes_sim_{timestamp}.png"
        pygame.image.save(self.screen, filename)
        logger.info(f"Screenshot saved: {filename}")

    def set_failure_mode(self, mode: str, enabled: bool):
        """Enable/disable hardware failure simulation."""
        if mode in self.failure_modes:
            self.failure_modes[mode] = enabled
            logger.info(f"Failure mode '{mode}' {'enabled' if enabled else 'disabled'}")

    def update_power_metrics(self):
        """Simulate power consumption."""
        base_power = 50.0  # Base system power in mW

        # Add display power
        for display in self.displays.values():
            if not display.sleep_mode:
                display_power = 30.0 * display.backlight
                base_power += display_power

        # Add GPIO power
        gpio_power = sum(1.0 for pin in self.gpio_pins.values()
                        if pin.direction == "output" and pin.value == 1)
        base_power += gpio_power * 5.0

        with self._metrics_lock:
            self.metrics['power_mw'] = base_power

            # Simulate temperature based on power
            ambient_temp = 25.0
            thermal_resistance = 0.5  # °C/W
            self.metrics['temperature_c'] = ambient_temp + (base_power / 1000) * thermal_resistance

    def start_recording(self):
        """Start recording hardware operations."""
        self.recording = True
        self.record_buffer.clear()
        logger.info("Recording started")

    def stop_recording(self) -> List[Dict[str, Any]]:
        """Stop recording and return recorded data."""
        self.recording = False
        logger.info(f"Recording stopped: {len(self.record_buffer)} operations")
        return self.record_buffer.copy()

    async def replay_recording(self, recording: List[Dict[str, Any]]):
        """Replay recorded hardware operations."""
        self.replaying = True
        logger.info(f"Replaying {len(recording)} operations")

        start_time = recording[0]['timestamp'] if recording else time.time()

        for operation in recording:
            # Wait for correct timing
            delay = operation['timestamp'] - start_time
            await asyncio.sleep(delay)

            # Execute operation
            if operation['type'] == 'spi_transfer':
                data = bytes.fromhex(operation['data'])
                await self.spi_transfer(operation['bus'], operation['device'], data)
            elif operation['type'] == 'gpio_write':
                await self.gpio_set_value(operation['pin'], operation['value'])
            # Add more operation types as needed

        self.replaying = False
        logger.info("Replay completed")

    def get_stats(self) -> Dict[str, Any]:
        """Get comprehensive hardware statistics."""
        with self._metrics_lock:
            stats = self.metrics.copy()

        # Add display info
        stats['displays'] = {}
        for (bus, device), display in self.displays.items():
            stats['displays'][f"spi{bus}.{device}"] = {
                'sleep_mode': display.sleep_mode,
                'inverted': display.inverted,
                'backlight': display.backlight,
            }

        # Add GPIO info
        stats['gpio_pins_configured'] = len(self.gpio_pins)
        stats['i2c_devices'] = len(self.i2c_devices)

        return stats

    def cleanup(self):
        """Clean up resources."""
        self.stop_visualization()
        if self.pygame_initialized:
            pygame.quit()
        logger.info("Virtual hardware cleaned up")


# Example usage and testing
if __name__ == "__main__":
    import asyncio

    async def test_virtual_hardware():
        """Test the virtual hardware simulator."""

        # Create virtual hardware with custom config
        config = {
            'display_width': 128,
            'display_height': 128,
            'display_type': 'TFT',
            'enable_visualization': True,
            'enable_bezel': True,
            'show_debug': True,
            'window_scale': 3,
        }

        hw = VirtualHardware(config)

        # Start visualization
        hw.start_visualization()

        # Setup some GPIO pins
        await hw.gpio_setup_pin(17, "output")
        await hw.gpio_setup_pin(27, "input", pull="up", edge="rising")

        # Add I2C devices
        hw.i2c_add_device(0x3C, "OLED Controller")
        hw.i2c_add_device(0x68, "IMU")

        # Simulate some display commands
        print("Simulating display initialization...")

        # Initialize left display (simplified)
        await hw.spi_transfer(0, 0, bytes([ST7735Commands.SLPOUT]))  # Wake up
        await asyncio.sleep(0.1)
        await hw.spi_transfer(0, 0, bytes([ST7735Commands.DISPON]))  # Display on

        # Draw test pattern
        print("Drawing test pattern...")
        for y in range(0, 128, 16):
            for x in range(0, 128, 16):
                # Set column address
                await hw.spi_transfer(0, 0, bytes([ST7735Commands.CASET, 0, x, 0, x+15]))
                # Set row address
                await hw.spi_transfer(0, 0, bytes([ST7735Commands.RASET, 0, y, 0, y+15]))
                # Write pixels (checkered pattern)
                await hw.spi_transfer(0, 0, bytes([ST7735Commands.RAMWR]))

                color = 0xF800 if (x//16 + y//16) % 2 else 0x07E0  # Red/Green
                pixel_data = bytes([color >> 8, color & 0xFF]) * (16 * 16)
                await hw.spi_transfer(0, 0, pixel_data)

        # Blink GPIO
        print("Blinking GPIO...")
        for i in range(10):
            await hw.gpio_set_value(17, i % 2)
            await asyncio.sleep(0.5)

        # Update power metrics
        hw.update_power_metrics()

        # Print statistics
        print("\nHardware Statistics:")
        stats = hw.get_stats()
        for key, value in stats.items():
            if not isinstance(value, dict):
                print(f"  {key}: {value}")

        # Keep running for visualization
        print("\nPress Ctrl+C to exit...")
        print("Keys: D=toggle debug, R=reset displays, SPACE=screenshot")

        try:
            while True:
                await asyncio.sleep(1)
                hw.update_power_metrics()
        except KeyboardInterrupt:
            print("\nShutting down...")

        # Cleanup
        hw.cleanup()

    # Run test
    asyncio.run(test_virtual_hardware())