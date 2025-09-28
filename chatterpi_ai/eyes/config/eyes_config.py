"""
Eyes configuration management system with YAML support and runtime adjustment.

Provides comprehensive configuration for ChatterPi eyes including:
- Display settings (OLED, TFT, IPS)
- Animation parameters
- Network configuration (UDP, MQTT)
- Performance tuning
- Platform-specific defaults
- Runtime parameter adjustment
- Configuration hot-reload
"""

import os
import asyncio
from enum import Enum
from pathlib import Path
from typing import Optional, Dict, Any, List, Union, Tuple
from datetime import datetime
import yaml
import logging
from functools import lru_cache
from threading import RLock

from pydantic import (
    BaseModel,
    Field,
    field_validator,
    model_validator,
    ConfigDict
)

# Try to import pydantic_settings (separate package in v2)
# If not available, use BaseModel with environment variable handling
try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
except ImportError:
    # Fallback for when pydantic-settings is not installed
    BaseSettings = BaseModel
    SettingsConfigDict = ConfigDict

logger = logging.getLogger(__name__)


# ==================== Enums ====================

class DisplayType(str, Enum):
    """Display hardware types."""
    OLED_128 = "oled_128"      # 128x128 OLED, SSD1351
    TFT_128 = "tft_128"         # 128x128 TFT, ST7735
    IPS_240 = "ips_240"         # 240x240 IPS, ST7789
    OLED_96 = "oled_96"         # 96x96 OLED (small)
    TFT_160 = "tft_160"         # 160x128 TFT
    VIRTUAL = "virtual"         # Virtual display for testing


class SPIBus(str, Enum):
    """SPI bus identifiers."""
    SPI0_0 = "0.0"  # Bus 0, Device 0
    SPI0_1 = "0.1"  # Bus 0, Device 1
    SPI1_0 = "1.0"  # Bus 1, Device 0
    SPI1_1 = "1.1"  # Bus 1, Device 1
    SPI1_2 = "1.2"  # Bus 1, Device 2


class AnimationMode(str, Enum):
    """Animation modes."""
    REALISTIC = "realistic"      # Realistic eye movements
    CARTOON = "cartoon"          # Exaggerated cartoon style
    MINIMAL = "minimal"          # Minimal CPU usage
    CUSTOM = "custom"           # User-defined animation


class NetworkProtocol(str, Enum):
    """Network protocol types."""
    UDP = "udp"
    MQTT = "mqtt"
    WEBSOCKET = "websocket"
    DISABLED = "disabled"


# ==================== Configuration Models ====================

class GPIOConfig(BaseModel):
    """GPIO pin configuration."""

    dc_pin: int = Field(
        default=5,
        ge=0,
        le=40,
        description="Data/Command pin for display"
    )
    reset_pin: int = Field(
        default=6,
        ge=0,
        le=40,
        description="Reset pin for display"
    )
    backlight_pin: Optional[int] = Field(
        default=None,
        ge=0,
        le=40,
        description="Backlight control pin (optional)"
    )
    cs_pin: Optional[int] = Field(
        default=None,
        ge=0,
        le=40,
        description="Chip select pin (if not using hardware CS)"
    )

    model_config = ConfigDict(validate_assignment=True)


class SPIConfig(BaseModel):
    """SPI interface configuration."""

    bus: SPIBus = Field(
        default=SPIBus.SPI0_0,
        description="SPI bus identifier"
    )
    speed_hz: int = Field(
        default=10_000_000,  # 10 MHz default
        ge=1_000_000,
        le=125_000_000,
        description="SPI clock speed in Hz"
    )
    mode: int = Field(
        default=0,
        ge=0,
        le=3,
        description="SPI mode (0-3)"
    )
    bits_per_word: int = Field(
        default=8,
        description="Bits per word"
    )
    lsb_first: bool = Field(
        default=False,
        description="Send LSB first"
    )

    model_config = ConfigDict(validate_assignment=True)

    @field_validator('bus', mode='before')
    @classmethod
    def parse_bus(cls, v):
        if isinstance(v, str) and '.' in v:
            return SPIBus(v)
        return v


class DisplayConfig(BaseModel):
    """Display hardware configuration."""

    type: DisplayType = Field(
        default=DisplayType.OLED_128,
        description="Display hardware type"
    )
    width: int = Field(
        default=128,
        ge=32,
        le=480,
        description="Display width in pixels"
    )
    height: int = Field(
        default=128,
        ge=32,
        le=480,
        description="Display height in pixels"
    )
    rotation: int = Field(
        default=0,
        ge=0,
        le=270,
        description="Display rotation in degrees (0, 90, 180, 270)"
    )
    flip_horizontal: bool = Field(
        default=False,
        description="Flip display horizontally"
    )
    flip_vertical: bool = Field(
        default=False,
        description="Flip display vertically"
    )
    brightness: float = Field(
        default=1.0,
        ge=0.0,
        le=1.0,
        description="Display brightness (0.0-1.0)"
    )
    contrast: float = Field(
        default=1.0,
        ge=0.0,
        le=2.0,
        description="Display contrast (0.0-2.0)"
    )
    gamma: float = Field(
        default=2.2,
        ge=1.0,
        le=3.0,
        description="Gamma correction value"
    )

    # Color depth and format
    color_bits: int = Field(
        default=16,
        description="Color depth in bits (16 for RGB565, 24 for RGB888)"
    )
    color_format: str = Field(
        default="RGB565",
        description="Color format (RGB565, RGB888, BGR565, etc.)"
    )

    # Display-specific settings
    offset_x: int = Field(
        default=0,
        description="X offset for display window"
    )
    offset_y: int = Field(
        default=0,
        description="Y offset for display window"
    )
    invert: bool = Field(
        default=False,
        description="Invert display colors"
    )

    model_config = ConfigDict(validate_assignment=True)

    @field_validator('rotation')
    @classmethod
    def validate_rotation(cls, v):
        if v not in [0, 90, 180, 270]:
            raise ValueError("Rotation must be 0, 90, 180, or 270 degrees")
        return v


class AnimationConfig(BaseModel):
    """Animation and rendering configuration."""

    mode: AnimationMode = Field(
        default=AnimationMode.REALISTIC,
        description="Animation mode"
    )
    target_fps: int = Field(
        default=60,
        ge=10,
        le=120,
        description="Target frames per second"
    )
    smoothing_factor: float = Field(
        default=0.3,
        ge=0.0,
        le=1.0,
        description="Movement smoothing factor"
    )

    # Eye movement parameters
    blink_duration: float = Field(
        default=0.15,
        ge=0.05,
        le=1.0,
        description="Blink animation duration in seconds"
    )
    blink_interval_min: float = Field(
        default=2.0,
        ge=0.5,
        le=10.0,
        description="Minimum time between blinks"
    )
    blink_interval_max: float = Field(
        default=6.0,
        ge=1.0,
        le=20.0,
        description="Maximum time between blinks"
    )

    saccade_speed: float = Field(
        default=400.0,
        ge=100.0,
        le=1000.0,
        description="Saccade movement speed in degrees/second"
    )
    saccade_threshold: float = Field(
        default=5.0,
        ge=1.0,
        le=20.0,
        description="Minimum angle for saccade movement"
    )

    # Pupil parameters
    pupil_size_min: float = Field(
        default=0.2,
        ge=0.1,
        le=0.5,
        description="Minimum pupil size ratio"
    )
    pupil_size_max: float = Field(
        default=0.8,
        ge=0.5,
        le=0.95,
        description="Maximum pupil size ratio"
    )
    pupil_response_time: float = Field(
        default=0.3,
        ge=0.1,
        le=2.0,
        description="Pupil dilation/contraction time"
    )

    # Blend and transition times
    expression_blend_time: float = Field(
        default=0.5,
        ge=0.1,
        le=2.0,
        description="Time to blend between expressions"
    )
    idle_movement_scale: float = Field(
        default=0.1,
        ge=0.0,
        le=1.0,
        description="Scale of idle eye movements"
    )

    # Performance settings
    enable_motion_blur: bool = Field(
        default=False,
        description="Enable motion blur effect"
    )
    enable_shadows: bool = Field(
        default=True,
        description="Enable shadow rendering"
    )
    enable_reflections: bool = Field(
        default=True,
        description="Enable reflection effects"
    )

    model_config = ConfigDict(validate_assignment=True)

    @model_validator(mode='after')
    def validate_blink_intervals(self):
        if self.blink_interval_max < self.blink_interval_min:
            raise ValueError("blink_interval_max must be >= blink_interval_min")
        return self


class NetworkConfig(BaseModel):
    """Network communication configuration."""

    protocol: NetworkProtocol = Field(
        default=NetworkProtocol.UDP,
        description="Primary network protocol"
    )

    # UDP settings
    udp_port: int = Field(
        default=5005,
        ge=1024,
        le=65535,
        description="UDP listening port"
    )
    udp_bind_address: str = Field(
        default="0.0.0.0",
        description="UDP bind address"
    )
    udp_buffer_size: int = Field(
        default=4096,
        ge=1024,
        le=65536,
        description="UDP receive buffer size"
    )

    # MQTT settings
    mqtt_broker: str = Field(
        default="localhost",
        description="MQTT broker address"
    )
    mqtt_port: int = Field(
        default=1883,
        ge=1,
        le=65535,
        description="MQTT broker port"
    )
    mqtt_topic_prefix: str = Field(
        default="chatterpi/eyes",
        description="MQTT topic prefix"
    )
    mqtt_username: Optional[str] = Field(
        default=None,
        description="MQTT username"
    )
    mqtt_password: Optional[str] = Field(
        default=None,
        description="MQTT password"
    )
    mqtt_qos: int = Field(
        default=1,
        ge=0,
        le=2,
        description="MQTT QoS level"
    )

    # WebSocket settings
    websocket_port: int = Field(
        default=8765,
        ge=1024,
        le=65535,
        description="WebSocket server port"
    )
    websocket_host: str = Field(
        default="0.0.0.0",
        description="WebSocket bind address"
    )

    # General network settings
    reconnect_interval: float = Field(
        default=5.0,
        ge=1.0,
        le=60.0,
        description="Reconnection interval in seconds"
    )
    connection_timeout: float = Field(
        default=10.0,
        ge=1.0,
        le=30.0,
        description="Connection timeout in seconds"
    )

    model_config = ConfigDict(validate_assignment=True)


class PerformanceConfig(BaseModel):
    """Performance tuning configuration."""

    # Buffer settings
    frame_buffer_count: int = Field(
        default=3,
        ge=2,
        le=10,
        description="Number of frame buffers"
    )
    command_buffer_size: int = Field(
        default=1024,
        ge=256,
        le=8192,
        description="Command buffer size in bytes"
    )

    # Thread settings
    render_thread_priority: int = Field(
        default=10,
        ge=-20,
        le=19,
        description="Render thread priority (Linux nice value)"
    )
    network_thread_priority: int = Field(
        default=0,
        ge=-20,
        le=19,
        description="Network thread priority"
    )
    animation_thread_priority: int = Field(
        default=5,
        ge=-20,
        le=19,
        description="Animation thread priority"
    )

    # CPU affinity (for multi-core systems)
    render_cpu_affinity: Optional[List[int]] = Field(
        default=None,
        description="CPU cores for render thread"
    )
    network_cpu_affinity: Optional[List[int]] = Field(
        default=None,
        description="CPU cores for network thread"
    )

    # Memory settings
    enable_memory_pool: bool = Field(
        default=True,
        description="Use memory pooling for allocations"
    )
    memory_pool_size: int = Field(
        default=10_485_760,  # 10 MB
        ge=1_048_576,       # 1 MB min
        le=104_857_600,     # 100 MB max
        description="Memory pool size in bytes"
    )

    # DMA settings
    enable_dma: bool = Field(
        default=True,
        description="Enable DMA for SPI transfers"
    )
    dma_channel: Optional[int] = Field(
        default=None,
        ge=0,
        le=15,
        description="DMA channel to use"
    )
    dma_threshold: int = Field(
        default=256,
        ge=64,
        le=4096,
        description="Minimum bytes for DMA transfer"
    )

    # Optimization settings
    enable_frame_skip: bool = Field(
        default=True,
        description="Skip frames if running behind"
    )
    max_frame_skip: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum consecutive frames to skip"
    )
    enable_adaptive_quality: bool = Field(
        default=False,
        description="Reduce quality to maintain framerate"
    )

    # Profiling
    enable_profiling: bool = Field(
        default=False,
        description="Enable performance profiling"
    )
    profile_interval: float = Field(
        default=1.0,
        ge=0.1,
        le=10.0,
        description="Profiling report interval in seconds"
    )

    model_config = ConfigDict(validate_assignment=True)


class EyeConfig(BaseModel):
    """Configuration for a single eye."""

    name: str = Field(
        default="eye",
        description="Eye identifier"
    )
    enabled: bool = Field(
        default=True,
        description="Whether this eye is enabled"
    )

    # Hardware connections
    display: DisplayConfig = Field(
        default_factory=DisplayConfig,
        description="Display configuration"
    )
    spi: SPIConfig = Field(
        default_factory=SPIConfig,
        description="SPI configuration"
    )
    gpio: GPIOConfig = Field(
        default_factory=GPIOConfig,
        description="GPIO configuration"
    )

    # Eye-specific adjustments
    iris_color: Tuple[int, int, int] = Field(
        default=(100, 150, 200),
        description="Iris RGB color"
    )
    sclera_color: Tuple[int, int, int] = Field(
        default=(240, 240, 240),
        description="Sclera RGB color"
    )

    # Position offsets
    offset_x: float = Field(
        default=0.0,
        ge=-1.0,
        le=1.0,
        description="Horizontal position offset"
    )
    offset_y: float = Field(
        default=0.0,
        ge=-1.0,
        le=1.0,
        description="Vertical position offset"
    )

    model_config = ConfigDict(validate_assignment=True)


class PlatformDefaults(BaseModel):
    """Platform-specific default configurations."""

    jetson: Dict[str, Any] = Field(
        default_factory=lambda: {
            "performance": {
                "enable_dma": True,
                "dma_channel": 0,
                "render_thread_priority": 10,
                "render_cpu_affinity": [2, 3],  # Use Denver cores
                "memory_pool_size": 20_971_520  # 20 MB
            },
            "left_eye": {
                "spi": {"bus": "0.0", "speed_hz": 80_000_000},  # 80 MHz on Jetson
                "display": {"type": "ips_240"}
            },
            "right_eye": {
                "spi": {"bus": "1.0", "speed_hz": 80_000_000},
                "display": {"type": "ips_240"}
            }
        }
    )

    raspberry: Dict[str, Any] = Field(
        default_factory=lambda: {
            "performance": {
                "enable_dma": True,
                "dma_channel": 5,
                "render_thread_priority": 5,
                "memory_pool_size": 10_485_760  # 10 MB
            },
            "left_eye": {
                "spi": {"bus": "0.0", "speed_hz": 32_000_000},  # 32 MHz on Pi
                "display": {"type": "oled_128"}
            },
            "right_eye": {
                "spi": {"bus": "1.2", "speed_hz": 32_000_000},
                "display": {"type": "oled_128"}
            }
        }
    )


class EyesConfig(BaseSettings):
    """Main eyes configuration with all subsystems."""

    # Platform detection
    platform: str = Field(
        default="auto",
        description="Platform type (auto, jetson, raspberry, mock)"
    )

    # Individual eye configurations
    left_eye: EyeConfig = Field(
        default_factory=lambda: EyeConfig(
            name="left",
            spi=SPIConfig(bus=SPIBus.SPI0_0)
        )
    )
    right_eye: EyeConfig = Field(
        default_factory=lambda: EyeConfig(
            name="right",
            spi=SPIConfig(bus=SPIBus.SPI1_2)
        )
    )

    # Shared configurations
    animation: AnimationConfig = Field(
        default_factory=AnimationConfig
    )
    network: NetworkConfig = Field(
        default_factory=NetworkConfig
    )
    performance: PerformanceConfig = Field(
        default_factory=PerformanceConfig
    )

    # Platform defaults
    platform_defaults: PlatformDefaults = Field(
        default_factory=PlatformDefaults
    )

    # Configuration management
    auto_reload: bool = Field(
        default=False,
        description="Auto-reload configuration on file changes"
    )
    reload_interval: float = Field(
        default=1.0,
        description="Config file check interval in seconds"
    )

    # Use appropriate config based on what's available
    if BaseSettings != BaseModel:
        model_config = SettingsConfigDict(
            env_prefix="CHATTERPI_EYES_",
            env_nested_delimiter="__",
            case_sensitive=False,
            validate_assignment=True,
            extra="ignore"
        )
    else:
        model_config = ConfigDict(
            validate_assignment=True,
            extra="ignore"
        )

    def apply_platform_defaults(self, platform: Optional[str] = None) -> None:
        """Apply platform-specific defaults."""
        if platform == "auto" or platform is None:
            platform = self._detect_platform()

        if platform in ["jetson", "raspberry"]:
            defaults = getattr(self.platform_defaults, platform, {})
            self._merge_defaults(defaults)

    def _detect_platform(self) -> str:
        """Detect the current hardware platform."""
        # Check for NVIDIA Jetson
        if Path("/etc/nv_tegra_release").exists():
            return "jetson"

        # Check for Raspberry Pi
        try:
            with open("/proc/cpuinfo", "r") as f:
                if "BCM" in f.read():
                    return "raspberry"
        except FileNotFoundError:
            pass

        return "mock"

    def _merge_defaults(self, defaults: Dict[str, Any]) -> None:
        """Merge platform defaults into configuration."""
        for key, value in defaults.items():
            if hasattr(self, key):
                attr = getattr(self, key)
                if isinstance(attr, BaseModel) and isinstance(value, dict):
                    for sub_key, sub_value in value.items():
                        if hasattr(attr, sub_key):
                            setattr(attr, sub_key, sub_value)
                else:
                    setattr(self, key, value)


class EyesConfigManager:
    """Configuration manager with hot-reload and runtime adjustment."""

    def __init__(self, config_path: Optional[Path] = None):
        """Initialize configuration manager.

        Args:
            config_path: Path to configuration file. If None, uses default.
        """
        self._lock = RLock()
        self._config_path = config_path or self._get_default_config_path()
        self._config: Optional[EyesConfig] = None
        self._last_modified: Optional[float] = None
        self._reload_task: Optional[asyncio.Task] = None
        self._callbacks: List[callable] = []

        # Load initial configuration
        self.reload()

    def _get_default_config_path(self) -> Path:
        """Get the default configuration file path."""
        # Check multiple locations in order
        paths = [
            Path.home() / ".config" / "chatterpi" / "eyes.yaml",
            Path("/etc/chatterpi/eyes.yaml"),
            Path(__file__).parent.parent.parent / "config" / "eyes.yaml",
            Path("eyes.yaml")
        ]

        for path in paths:
            if path.exists():
                logger.info(f"Using configuration file: {path}")
                return path

        # Use the project config directory
        default_path = Path(__file__).parent.parent.parent / "config" / "eyes.yaml"
        logger.info(f"Using default configuration path: {default_path}")
        return default_path

    @property
    def config(self) -> EyesConfig:
        """Get current configuration."""
        with self._lock:
            if self._config is None:
                self.reload()
            return self._config

    def reload(self) -> bool:
        """Reload configuration from file.

        Returns:
            True if configuration was reloaded, False otherwise.
        """
        with self._lock:
            try:
                # Check if file exists
                if not self._config_path.exists():
                    logger.warning(f"Configuration file not found: {self._config_path}")
                    # Create default configuration
                    self._config = EyesConfig()
                    self._config.apply_platform_defaults()
                    # Save default configuration
                    self.save()
                    return True

                # Check if file has been modified
                stat = self._config_path.stat()
                if self._last_modified and stat.st_mtime <= self._last_modified:
                    return False

                # Load YAML configuration
                with open(self._config_path, 'r') as f:
                    data = yaml.safe_load(f) or {}

                # Create configuration from data
                self._config = EyesConfig(**data)

                # Apply platform defaults if needed
                if self._config.platform == "auto":
                    self._config.apply_platform_defaults()

                self._last_modified = stat.st_mtime
                logger.info(f"Configuration reloaded from {self._config_path}")

                # Notify callbacks
                for callback in self._callbacks:
                    try:
                        callback(self._config)
                    except Exception as e:
                        logger.error(f"Error in config reload callback: {e}")

                return True

            except Exception as e:
                logger.error(f"Failed to reload configuration: {e}")
                if self._config is None:
                    # Create default configuration as fallback
                    self._config = EyesConfig()
                    self._config.apply_platform_defaults()
                return False

    def save(self, path: Optional[Path] = None) -> bool:
        """Save current configuration to file.

        Args:
            path: Optional path to save to. Uses default if None.

        Returns:
            True if saved successfully, False otherwise.
        """
        save_path = path or self._config_path

        try:
            # Ensure parent directory exists
            save_path.parent.mkdir(parents=True, exist_ok=True)

            # Convert configuration to dict
            data = self._config.model_dump(exclude_defaults=False)

            # Save to YAML
            with open(save_path, 'w') as f:
                yaml.safe_dump(data, f, default_flow_style=False, sort_keys=False)

            logger.info(f"Configuration saved to {save_path}")
            return True

        except Exception as e:
            logger.error(f"Failed to save configuration: {e}")
            return False

    def update(self, updates: Dict[str, Any]) -> bool:
        """Update configuration with new values.

        Args:
            updates: Dictionary of configuration updates.
                    Supports nested keys with dots, e.g., "animation.target_fps"

        Returns:
            True if update was successful, False otherwise.
        """
        with self._lock:
            try:
                # Apply updates to configuration
                for key, value in updates.items():
                    self._set_nested(self._config, key, value)

                # Validate updated configuration
                self._config = EyesConfig(**self._config.model_dump())

                # Notify callbacks
                for callback in self._callbacks:
                    try:
                        callback(self._config)
                    except Exception as e:
                        logger.error(f"Error in config update callback: {e}")

                logger.info(f"Configuration updated: {updates}")
                return True

            except Exception as e:
                logger.error(f"Failed to update configuration: {e}")
                # Reload from file to restore valid state
                self.reload()
                return False

    def _set_nested(self, obj: Any, key: str, value: Any) -> None:
        """Set a nested attribute using dot notation."""
        parts = key.split('.')
        for part in parts[:-1]:
            if hasattr(obj, part):
                obj = getattr(obj, part)
            else:
                raise AttributeError(f"Invalid configuration key: {key}")

        if hasattr(obj, parts[-1]):
            setattr(obj, parts[-1], value)
        else:
            raise AttributeError(f"Invalid configuration key: {key}")

    def register_callback(self, callback: callable) -> None:
        """Register a callback for configuration changes.

        Args:
            callback: Function to call with new configuration.
        """
        self._callbacks.append(callback)

    def unregister_callback(self, callback: callable) -> None:
        """Unregister a configuration change callback.

        Args:
            callback: Callback to remove.
        """
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    async def start_auto_reload(self) -> None:
        """Start automatic configuration reloading."""
        if self._reload_task is not None:
            return

        async def reload_loop():
            while True:
                try:
                    await asyncio.sleep(self.config.reload_interval)
                    self.reload()
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    logger.error(f"Error in auto-reload: {e}")

        self._reload_task = asyncio.create_task(reload_loop())

    async def stop_auto_reload(self) -> None:
        """Stop automatic configuration reloading."""
        if self._reload_task is not None:
            self._reload_task.cancel()
            try:
                await self._reload_task
            except asyncio.CancelledError:
                pass
            self._reload_task = None


# Global configuration instance
_config_manager: Optional[EyesConfigManager] = None


def get_config() -> EyesConfig:
    """Get the global eyes configuration.

    Returns:
        Current eyes configuration.
    """
    global _config_manager
    if _config_manager is None:
        _config_manager = EyesConfigManager()
    return _config_manager.config


def reload_config() -> bool:
    """Reload the global configuration.

    Returns:
        True if configuration was reloaded, False otherwise.
    """
    global _config_manager
    if _config_manager is None:
        _config_manager = EyesConfigManager()
    return _config_manager.reload()


def get_config_manager() -> EyesConfigManager:
    """Get the global configuration manager.

    Returns:
        Configuration manager instance.
    """
    global _config_manager
    if _config_manager is None:
        _config_manager = EyesConfigManager()
    return _config_manager


# Export convenience function for updating config
def update_config(updates: Dict[str, Any]) -> bool:
    """Update the global configuration.

    Args:
        updates: Dictionary of configuration updates.

    Returns:
        True if update was successful, False otherwise.
    """
    manager = get_config_manager()
    return manager.update(updates)