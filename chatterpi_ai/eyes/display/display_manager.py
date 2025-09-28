"""
Display Manager - Abstraction layer bridging configuration, rendering, and hardware.

This module provides the high-level display management interface that coordinates
between the configuration system, GPU renderer, and hardware outputs.
"""

import asyncio
import logging
from typing import Optional, Dict, Any, Tuple
from pathlib import Path
import numpy as np
from threading import Lock

from ..config.eyes_config import (
    get_config,
    get_config_manager,
    EyesConfig,
    DisplayConfig,
    AnimationConfig,
    EyeConfig
)
from ..core.events.bus import get_event_bus, EventBus
from ..core.events.messages import EventCategory, EventPriority
from ..core.hal.spi import SPIDevice
from ..core.hal.gpio import GPIOManager
from .renderer import EyeRenderer, RenderConfig

logger = logging.getLogger(__name__)


class DisplayOutput:
    """Hardware display output for a single eye."""

    def __init__(self, eye_config: EyeConfig):
        """Initialize display output.

        Args:
            eye_config: Configuration for this eye/display
        """
        self.eye_config = eye_config
        self.name = eye_config.name
        self.enabled = eye_config.enabled

        # Hardware interfaces
        self.spi_device: Optional[SPIDevice] = None
        self.gpio_manager: Optional[GPIOManager] = None

        # Display properties from config
        self.display_config = eye_config.display
        self.width = self.display_config.width
        self.height = self.display_config.height
        self.color_bits = self.display_config.color_bits

        # Buffer for pixel data
        self.frame_buffer: Optional[np.ndarray] = None
        self._buffer_lock = Lock()

        # Performance tracking
        self.frames_sent = 0
        self.last_frame_time = 0.0

        logger.info(f"Display output '{self.name}' initialized: "
                   f"{self.width}x{self.height} @ {self.color_bits} bits")

    async def initialize(self):
        """Initialize hardware interfaces."""
        if not self.enabled:
            logger.info(f"Display '{self.name}' is disabled, skipping initialization")
            return

        try:
            # Initialize SPI interface
            spi_config = self.eye_config.spi
            bus_parts = spi_config.bus.value.split('.')
            bus_num = int(bus_parts[0])
            device_num = int(bus_parts[1])

            self.spi_device = SPIDevice(
                bus=bus_num,
                device=device_num,
                speed_hz=spi_config.speed_hz,
                mode=spi_config.mode
            )
            await self.spi_device.open()

            # Initialize GPIO
            gpio_config = self.eye_config.gpio
            self.gpio_manager = GPIOManager()

            # Set up control pins
            await self.gpio_manager.setup_pin(gpio_config.dc_pin, "output")
            await self.gpio_manager.setup_pin(gpio_config.reset_pin, "output")

            if gpio_config.backlight_pin is not None:
                await self.gpio_manager.setup_pin(gpio_config.backlight_pin, "output")
                await self.gpio_manager.write_pin(gpio_config.backlight_pin, True)

            # Initialize display
            await self._init_display()

            logger.info(f"Display '{self.name}' hardware initialized successfully")

        except Exception as e:
            logger.error(f"Failed to initialize display '{self.name}': {e}")
            self.enabled = False

    async def _init_display(self):
        """Send initialization commands to display."""
        # Reset display
        gpio_config = self.eye_config.gpio
        await self.gpio_manager.write_pin(gpio_config.reset_pin, False)
        await asyncio.sleep(0.01)
        await self.gpio_manager.write_pin(gpio_config.reset_pin, True)
        await asyncio.sleep(0.1)

        # Display-specific initialization would go here
        # This depends on the display type (SSD1351, ST7789, etc.)
        # For now, just log
        logger.debug(f"Display '{self.name}' reset complete")

    async def write_frame(self, pixel_data: bytes):
        """Write frame data to display.

        Args:
            pixel_data: Raw pixel data in display format
        """
        if not self.enabled or not self.spi_device:
            return

        with self._buffer_lock:
            try:
                # Set data mode (DC pin high)
                await self.gpio_manager.write_pin(
                    self.eye_config.gpio.dc_pin, True
                )

                # Write pixel data via SPI
                await self.spi_device.write(pixel_data)

                self.frames_sent += 1

            except Exception as e:
                logger.error(f"Failed to write frame to '{self.name}': {e}")

    def convert_pixels(self, rgba_data: bytes) -> bytes:
        """Convert RGBA pixel data to display format.

        Args:
            rgba_data: RGBA pixel data from renderer

        Returns:
            Pixel data in display format (RGB565, etc.)
        """
        # Convert based on display color format
        if self.display_config.color_format == "RGB565":
            return self._rgba_to_rgb565(rgba_data)
        elif self.display_config.color_format == "RGB888":
            # Strip alpha channel
            pixels = np.frombuffer(rgba_data, dtype=np.uint8).reshape(-1, 4)
            return pixels[:, :3].tobytes()
        else:
            # Default passthrough
            return rgba_data

    def _rgba_to_rgb565(self, rgba_data: bytes) -> bytes:
        """Convert RGBA to RGB565 format.

        Args:
            rgba_data: RGBA pixel data

        Returns:
            RGB565 pixel data
        """
        pixels = np.frombuffer(rgba_data, dtype=np.uint8).reshape(-1, 4)

        # Extract channels
        r = pixels[:, 0] >> 3  # 5 bits
        g = pixels[:, 1] >> 2  # 6 bits
        b = pixels[:, 2] >> 3  # 5 bits

        # Pack into RGB565
        rgb565 = ((r.astype(np.uint16) << 11) |
                  (g.astype(np.uint16) << 5) |
                  b.astype(np.uint16))

        return rgb565.tobytes()

    async def set_brightness(self, brightness: float):
        """Set display brightness.

        Args:
            brightness: Brightness level (0.0 to 1.0)
        """
        self.display_config.brightness = max(0.0, min(1.0, brightness))

        # Hardware-specific brightness control would go here
        logger.debug(f"Display '{self.name}' brightness set to {brightness}")

    async def cleanup(self):
        """Clean up hardware resources."""
        if self.spi_device:
            await self.spi_device.close()

        if self.gpio_manager:
            # Reset display
            if self.eye_config.gpio.reset_pin:
                await self.gpio_manager.write_pin(
                    self.eye_config.gpio.reset_pin, False
                )

            await self.gpio_manager.cleanup()

        logger.info(f"Display '{self.name}' cleaned up")


class DisplayManager:
    """High-level display manager coordinating rendering and output."""

    def __init__(self):
        """Initialize display manager."""
        self.config = get_config()
        self.config_manager = get_config_manager()
        self.event_bus = get_event_bus()

        # Display outputs
        self.left_display: Optional[DisplayOutput] = None
        self.right_display: Optional[DisplayOutput] = None

        # Renderers
        self.left_renderer: Optional[EyeRenderer] = None
        self.right_renderer: Optional[EyeRenderer] = None

        # State
        self.is_running = False
        self.render_task: Optional[asyncio.Task] = None

        # Register for configuration changes
        self.config_manager.register_callback(self._on_config_change)

        logger.info("Display manager initialized")

    async def initialize(self):
        """Initialize display system."""
        logger.info("Initializing display system...")

        # Create display outputs
        self.left_display = DisplayOutput(self.config.left_eye)
        self.right_display = DisplayOutput(self.config.right_eye)

        # Initialize hardware
        await self.left_display.initialize()
        await self.right_display.initialize()

        # Create renderers
        self.left_renderer = EyeRenderer(
            config=RenderConfig.from_config(
                display_cfg=self.config.left_eye.display,
                animation_cfg=self.config.animation,
                performance_cfg=self.config.performance
            ),
            eye_side="left"
        )

        self.right_renderer = EyeRenderer(
            config=RenderConfig.from_config(
                display_cfg=self.config.right_eye.display,
                animation_cfg=self.config.animation,
                performance_cfg=self.config.performance
            ),
            eye_side="right"
        )

        # Subscribe to renderer events
        await self.event_bus.subscribe(
            "renderer.frame_ready",
            self._on_frame_ready,
            EventCategory.DISPLAY
        )

        logger.info("Display system initialized successfully")

    async def start(self):
        """Start display system."""
        if self.is_running:
            return

        self.is_running = True

        # Start renderers
        if self.left_renderer:
            await self.left_renderer.start()
        if self.right_renderer:
            await self.right_renderer.start()

        # Publish system ready event
        await self.event_bus.publish(
            "display.system_ready",
            category=EventCategory.DISPLAY,
            priority=EventPriority.HIGH
        )

        logger.info("Display system started")

    async def stop(self):
        """Stop display system."""
        if not self.is_running:
            return

        self.is_running = False

        # Stop renderers
        if self.left_renderer:
            await self.left_renderer.stop()
        if self.right_renderer:
            await self.right_renderer.stop()

        # Publish system stopped event
        await self.event_bus.publish(
            "display.system_stopped",
            category=EventCategory.DISPLAY,
            priority=EventPriority.HIGH
        )

        logger.info("Display system stopped")

    async def _on_frame_ready(self, message: Dict[str, Any]):
        """Handle frame ready event from renderer.

        Args:
            message: Event message containing frame data
        """
        if not self.is_running:
            return

        try:
            # Get frame data
            pixels = message["data"]["pixels"]
            width = message["data"]["width"]
            height = message["data"]["height"]

            # Determine which eye based on width
            # (composite frame has both eyes side by side)
            if width == self.config.left_eye.display.width * 2:
                # Split composite frame
                pixel_array = np.frombuffer(pixels, dtype=np.uint8)
                pixel_array = pixel_array.reshape(height, width, 4)

                # Extract left and right halves
                left_pixels = pixel_array[:, :width//2, :].tobytes()
                right_pixels = pixel_array[:, width//2:, :].tobytes()

                # Convert and send to displays
                if self.left_display and self.left_display.enabled:
                    converted = self.left_display.convert_pixels(left_pixels)
                    await self.left_display.write_frame(converted)

                if self.right_display and self.right_display.enabled:
                    converted = self.right_display.convert_pixels(right_pixels)
                    await self.right_display.write_frame(converted)

        except Exception as e:
            logger.error(f"Error handling frame: {e}")

    def _on_config_change(self, new_config: EyesConfig):
        """Handle configuration change.

        Args:
            new_config: Updated configuration
        """
        self.config = new_config

        # Update renderer configs
        if self.left_renderer:
            self.left_renderer.update_config(
                display_config=new_config.left_eye.display,
                animation_config=new_config.animation,
                performance_config=new_config.performance
            )

        if self.right_renderer:
            self.right_renderer.update_config(
                display_config=new_config.right_eye.display,
                animation_config=new_config.animation,
                performance_config=new_config.performance
            )

        logger.info("Display configuration updated")

    async def set_eye_state(self, eye: str, state: Dict[str, Any]):
        """Set the state of an eye.

        Args:
            eye: "left", "right", or "both"
            state: Eye state parameters (lid_position, pupil_size, etc.)
        """
        if eye in ["left", "both"] and self.left_renderer:
            # This would normally update the animation system
            # For now, just log
            logger.debug(f"Setting left eye state: {state}")

        if eye in ["right", "both"] and self.right_renderer:
            logger.debug(f"Setting right eye state: {state}")

    async def play_animation(self, animation_name: str, **kwargs):
        """Play a named animation.

        Args:
            animation_name: Name of animation to play
            **kwargs: Animation parameters
        """
        # Publish animation request
        await self.event_bus.publish(
            "animation.play",
            data={
                "name": animation_name,
                "parameters": kwargs
            },
            category=EventCategory.ANIMATION,
            priority=EventPriority.MEDIUM
        )

    async def cleanup(self):
        """Clean up all resources."""
        # Unregister config callback
        self.config_manager.unregister_callback(self._on_config_change)

        # Stop system
        await self.stop()

        # Clean up renderers
        if self.left_renderer:
            self.left_renderer.cleanup()
        if self.right_renderer:
            self.right_renderer.cleanup()

        # Clean up displays
        if self.left_display:
            await self.left_display.cleanup()
        if self.right_display:
            await self.right_display.cleanup()

        logger.info("Display manager cleaned up")


# Global display manager instance
_display_manager: Optional[DisplayManager] = None


async def get_display_manager() -> DisplayManager:
    """Get the global display manager instance.

    Returns:
        DisplayManager instance
    """
    global _display_manager
    if _display_manager is None:
        _display_manager = DisplayManager()
        await _display_manager.initialize()
    return _display_manager