"""
Comprehensive Pydantic settings configuration for ChatterPi AI animatronic controller.

This module provides a complete configuration system using Pydantic v2 with:
- Environment variable support with nested variable names
- Platform-specific defaults for Jetson and Raspberry Pi
- Validation for critical settings
- Helper methods for platform detection
- Production-ready defaults with comprehensive coverage
"""

import os
import platform
import subprocess
from enum import Enum
from pathlib import Path
from typing import Optional, List, Dict, Any, Union
from datetime import time
from functools import cached_property

from pydantic import (
    BaseModel,
    Field,
    SecretStr,
    validator,
    field_validator,
    model_validator,
    ConfigDict
)
from pydantic_settings import BaseSettings, SettingsConfigDict


# ==================== Enums ====================

class PlatformType(str, Enum):
    """Hardware platform types."""
    JETSON = "jetson"
    RASPBERRY = "raspberry"
    MOCK = "mock"

    @classmethod
    def detect(cls) -> 'PlatformType':
        """Detect the current platform."""
        # Check for NVIDIA Jetson
        if Path("/etc/nv_tegra_release").exists():
            return cls.JETSON

        # Check for Raspberry Pi
        try:
            with open("/proc/cpuinfo", "r") as f:
                if "BCM" in f.read():
                    return cls.RASPBERRY
        except FileNotFoundError:
            pass

        # Check for environment variable override
        env_platform = os.getenv("CHATTERPI_PLATFORM", "").lower()
        if env_platform in ["jetson", "raspberry", "mock"]:
            return cls(env_platform)

        # Default to mock for development
        return cls.MOCK


class InteractionMode(str, Enum):
    """Interaction mode based on crowd size."""
    INDIVIDUAL = "individual"
    SMALL_GROUP = "small_group"
    CROWD = "crowd"


class PersonalityMode(str, Enum):
    """AI personality modes."""
    SCARY = "scary"
    FUNNY = "funny"
    EDUCATIONAL = "educational"
    ADAPTIVE = "adaptive"  # Adjusts based on age detection


class GPIOMode(str, Enum):
    """GPIO numbering modes."""
    BCM = "BCM"
    BOARD = "BOARD"


class LogLevel(str, Enum):
    """Logging levels."""
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


# ==================== Configuration Models ====================

class OpenAIConfig(BaseModel):
    """OpenAI API configuration with Realtime support."""

    api_key: SecretStr = Field(
        ...,
        description="OpenAI API key (required)",
        min_length=10
    )

    # Model settings
    model: str = Field(
        default="gpt-4-turbo-preview",
        description="Model for chat completions"
    )
    realtime_model: str = Field(
        default="gpt-4o-realtime-preview-2024-12-17",
        description="Realtime API model"
    )

    # Conversation settings
    temperature: float = Field(
        default=0.8,
        ge=0.0,
        le=2.0,
        description="Response creativity (0-2)"
    )
    max_tokens: Optional[int] = Field(
        default=150,
        gt=0,
        le=4096,
        description="Max response length in tokens"
    )
    system_prompt: str = Field(
        default=(
            "You are a spooky but friendly animatronic skull for Halloween. "
            "You can see trick-or-treaters' costumes and make relevant comments. "
            "Be entertaining, adjust your scariness based on the age of visitors, "
            "and keep interactions brief and memorable."
        ),
        description="System prompt for the AI"
    )

    # Cost optimization
    enable_local_wakeword: bool = Field(
        default=True,
        description="Use local wake word detection to reduce API calls"
    )
    wake_words: List[str] = Field(
        default=["hey skull", "hello", "trick or treat"],
        description="Wake words for activation"
    )
    max_conversation_duration: float = Field(
        default=30.0,
        gt=0.0,
        le=300.0,
        description="Max conversation duration in seconds"
    )
    enable_response_caching: bool = Field(
        default=True,
        description="Cache common responses for efficiency"
    )

    # Realtime API specific
    realtime_ws_url: str = Field(
        default="wss://api.openai.com/v1/realtime",
        description="WebSocket URL for Realtime API"
    )
    realtime_voice: str = Field(
        default="alloy",
        description="Voice for Realtime API responses"
    )
    realtime_audio_format: str = Field(
        default="pcm16",
        description="Audio format for Realtime API"
    )

    model_config = ConfigDict(validate_assignment=True)


class HardwareConfig(BaseModel):
    """Hardware platform configuration."""

    platform: PlatformType = Field(
        default_factory=PlatformType.detect,
        description="Hardware platform (auto-detected)"
    )
    enable_cuda: bool = Field(
        default=True,
        description="Enable CUDA acceleration if available"
    )
    gpio_mode: GPIOMode = Field(
        default=GPIOMode.BCM,
        description="GPIO numbering mode"
    )

    # Sensor pins
    pir_sensor_pin: int = Field(
        default=23,
        ge=0,
        le=40,
        description="PIR motion sensor GPIO pin"
    )
    trigger_out_pin: int = Field(
        default=16,
        ge=0,
        le=40,
        description="Trigger output GPIO pin"
    )
    emergency_stop_pin: Optional[int] = Field(
        default=24,
        ge=0,
        le=40,
        description="Emergency stop button pin"
    )

    # I2C configuration
    i2c_bus: int = Field(
        default=1,
        ge=0,
        le=10,
        description="I2C bus number"
    )
    i2c_frequency: int = Field(
        default=100000,
        gt=0,
        description="I2C frequency in Hz"
    )

    # SPI configuration
    spi_bus: int = Field(
        default=0,
        ge=0,
        le=2,
        description="SPI bus number"
    )
    spi_device: int = Field(
        default=0,
        ge=0,
        le=2,
        description="SPI device number"
    )

    model_config = ConfigDict(validate_assignment=True)

    @model_validator(mode='after')
    def validate_platform_settings(self) -> 'HardwareConfig':
        """Validate and adjust settings based on platform."""
        if self.platform == PlatformType.JETSON and not self.enable_cuda:
            # Jetson should typically use CUDA
            import warnings
            warnings.warn("CUDA disabled on Jetson platform - performance may be reduced")

        if self.platform == PlatformType.MOCK:
            # Mock platform doesn't use real GPIO
            self.gpio_mode = GPIOMode.BCM  # Default for consistency

        return self


class ServoChannel(BaseModel):
    """Configuration for a single servo channel."""

    channel: int = Field(
        ge=0,
        le=15,
        description="PWM channel number (0-15 for PCA9685)"
    )
    min_angle: float = Field(
        default=0.0,
        ge=0.0,
        le=180.0,
        description="Minimum angle in degrees"
    )
    max_angle: float = Field(
        default=90.0,
        ge=0.0,
        le=180.0,
        description="Maximum angle in degrees"
    )
    min_pulse: int = Field(
        default=150,
        ge=100,
        le=700,
        description="Minimum pulse width in microseconds"
    )
    max_pulse: int = Field(
        default=600,
        ge=200,
        le=800,
        description="Maximum pulse width in microseconds"
    )
    inverted: bool = Field(
        default=False,
        description="Invert servo direction"
    )
    offset: float = Field(
        default=0.0,
        ge=-90.0,
        le=90.0,
        description="Angle offset for calibration"
    )

    @field_validator('max_angle')
    @classmethod
    def validate_angle_range(cls, v: float, info) -> float:
        """Ensure max_angle is greater than min_angle."""
        if 'min_angle' in info.data and v <= info.data['min_angle']:
            raise ValueError("max_angle must be greater than min_angle")
        return v


class ServoConfig(BaseModel):
    """Servo motor configuration with channel mappings."""

    # Channel mappings
    jaw_servo: ServoChannel = Field(
        default=ServoChannel(channel=0, min_angle=0, max_angle=45),
        description="Jaw servo configuration"
    )
    pan_servo: Optional[ServoChannel] = Field(
        default=ServoChannel(channel=1, min_angle=45, max_angle=135),
        description="Pan (horizontal) servo configuration"
    )
    tilt_servo: Optional[ServoChannel] = Field(
        default=ServoChannel(channel=2, min_angle=60, max_angle=120),
        description="Tilt (vertical) servo configuration"
    )

    # PWM controller settings
    pwm_frequency: int = Field(
        default=50,
        ge=40,
        le=1000,
        description="PWM frequency in Hz"
    )
    use_pca9685: bool = Field(
        default=True,
        description="Use PCA9685 PWM controller"
    )
    pca9685_address: int = Field(
        default=0x40,
        description="I2C address of PCA9685"
    )

    # Movement settings
    smoothing_factor: float = Field(
        default=0.3,
        ge=0.0,
        le=1.0,
        description="Servo movement smoothing (0=none, 1=max)"
    )
    movement_speed: float = Field(
        default=0.05,
        gt=0.0,
        le=1.0,
        description="Max degrees per update cycle"
    )
    update_frequency: float = Field(
        default=60.0,
        ge=10.0,
        le=120.0,
        description="Servo update frequency in Hz"
    )

    # Jaw sync settings
    jaw_sync_multiplier: float = Field(
        default=1.5,
        ge=0.1,
        le=5.0,
        description="Audio amplitude to jaw angle multiplier"
    )
    jaw_smoothing: float = Field(
        default=0.2,
        ge=0.0,
        le=1.0,
        description="Jaw movement smoothing for audio sync"
    )

    model_config = ConfigDict(validate_assignment=True)


class VisionConfig(BaseModel):
    """Computer vision configuration with RealSense support."""

    # Camera settings
    camera_index: int = Field(
        default=0,
        ge=0,
        description="Camera device index"
    )
    resolution_width: int = Field(
        default=1280,
        gt=0,
        description="Camera resolution width"
    )
    resolution_height: int = Field(
        default=720,
        gt=0,
        description="Camera resolution height"
    )
    fps: int = Field(
        default=30,
        ge=1,
        le=120,
        description="Frames per second"
    )

    # Detection settings
    detection_confidence: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Object detection confidence threshold"
    )
    face_detection_model: str = Field(
        default="yunet",
        description="Face detection model (yunet, mediapipe, dlib)"
    )
    enable_age_detection: bool = Field(
        default=True,
        description="Enable age estimation for adaptive responses"
    )
    enable_emotion_detection: bool = Field(
        default=False,
        description="Enable emotion detection"
    )

    # RealSense settings
    use_realsense: bool = Field(
        default=False,
        description="Use Intel RealSense depth camera"
    )
    realsense_serial: Optional[str] = Field(
        default=None,
        description="RealSense camera serial number"
    )
    enable_depth: bool = Field(
        default=True,
        description="Enable depth stream from RealSense"
    )
    depth_resolution_width: int = Field(
        default=640,
        gt=0,
        description="Depth stream resolution width"
    )
    depth_resolution_height: int = Field(
        default=480,
        gt=0,
        description="Depth stream resolution height"
    )

    # Performance settings
    enable_gpu_inference: bool = Field(
        default=True,
        description="Use GPU for vision inference"
    )
    max_tracked_faces: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Maximum faces to track simultaneously"
    )
    snapshot_interval: float = Field(
        default=2.0,
        gt=0.0,
        description="Seconds between vision snapshots"
    )

    # Crowd detection
    individual_threshold: int = Field(
        default=2,
        ge=1,
        description="Max people for individual interaction mode"
    )
    small_group_threshold: int = Field(
        default=5,
        ge=2,
        description="Max people for small group mode"
    )

    # Night vision
    enable_night_vision: bool = Field(
        default=True,
        description="Enable IR/low-light mode"
    )
    auto_exposure: bool = Field(
        default=True,
        description="Enable automatic exposure adjustment"
    )

    model_config = ConfigDict(validate_assignment=True)


class AudioConfig(BaseModel):
    """Audio configuration with VAD and processing settings."""

    # Device configuration
    input_device: Optional[str] = Field(
        default=None,
        description="Audio input device name (None for default)"
    )
    output_device: Optional[str] = Field(
        default=None,
        description="Audio output device name (None for default)"
    )

    # Audio format
    sample_rate: int = Field(
        default=16000,
        ge=8000,
        le=48000,
        description="Audio sample rate in Hz"
    )
    channels: int = Field(
        default=1,
        ge=1,
        le=2,
        description="Number of audio channels"
    )
    chunk_size: int = Field(
        default=1024,
        ge=128,
        le=8192,
        description="Audio buffer chunk size"
    )
    bits_per_sample: int = Field(
        default=16,
        description="Audio bit depth"
    )

    # Voice Activity Detection (VAD)
    vad_enabled: bool = Field(
        default=True,
        description="Enable voice activity detection"
    )
    vad_threshold: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="VAD sensitivity threshold"
    )
    vad_model: str = Field(
        default="webrtcvad",
        description="VAD model (webrtcvad, silero, pyannote)"
    )
    silence_duration: float = Field(
        default=1.0,
        gt=0.0,
        description="Seconds of silence before stopping recording"
    )
    min_speech_duration: float = Field(
        default=0.3,
        gt=0.0,
        description="Minimum speech duration to process"
    )

    # Audio processing
    enable_noise_reduction: bool = Field(
        default=True,
        description="Enable noise reduction"
    )
    noise_reduction_level: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Noise reduction strength"
    )
    enable_echo_cancellation: bool = Field(
        default=True,
        description="Enable echo cancellation"
    )
    enable_auto_gain: bool = Field(
        default=True,
        description="Enable automatic gain control"
    )

    # Volume settings
    input_gain: float = Field(
        default=1.0,
        ge=0.0,
        le=10.0,
        description="Input gain multiplier"
    )
    output_gain: float = Field(
        default=1.0,
        ge=0.0,
        le=2.0,
        description="Output gain multiplier"
    )

    # Audio caching
    cache_audio_responses: bool = Field(
        default=True,
        description="Cache generated audio responses"
    )
    audio_cache_size_mb: int = Field(
        default=100,
        ge=10,
        description="Maximum audio cache size in MB"
    )

    model_config = ConfigDict(validate_assignment=True)


class PerformanceConfig(BaseModel):
    """Performance and optimization settings."""

    # Async settings
    enable_async: bool = Field(
        default=True,
        description="Enable asynchronous operations"
    )
    async_event_loop: str = Field(
        default="asyncio",
        description="Event loop implementation (asyncio, uvloop)"
    )

    # Threading
    worker_threads: int = Field(
        default=4,
        ge=1,
        le=32,
        description="Number of worker threads"
    )
    max_concurrent_tasks: int = Field(
        default=10,
        ge=1,
        description="Maximum concurrent async tasks"
    )

    # Caching
    enable_caching: bool = Field(
        default=True,
        description="Enable response caching"
    )
    cache_ttl: int = Field(
        default=300,
        ge=0,
        description="Cache TTL in seconds (0=infinite)"
    )
    max_cache_size: int = Field(
        default=100,
        ge=1,
        description="Maximum cached responses"
    )
    redis_cache: bool = Field(
        default=False,
        description="Use Redis for distributed caching"
    )

    # Resource limits
    max_gpu_memory_mb: Optional[int] = Field(
        default=None,
        gt=0,
        description="Max GPU memory usage in MB (None=unlimited)"
    )
    max_cpu_percent: float = Field(
        default=80.0,
        ge=10.0,
        le=100.0,
        description="Max CPU usage percentage"
    )
    max_memory_mb: Optional[int] = Field(
        default=None,
        gt=0,
        description="Max RAM usage in MB (None=unlimited)"
    )

    # Monitoring
    enable_profiling: bool = Field(
        default=False,
        description="Enable performance profiling"
    )
    enable_metrics: bool = Field(
        default=True,
        description="Enable metrics collection"
    )
    metrics_port: int = Field(
        default=9090,
        ge=1024,
        le=65535,
        description="Prometheus metrics port"
    )
    enable_tracing: bool = Field(
        default=False,
        description="Enable distributed tracing"
    )

    # Optimization
    enable_jit: bool = Field(
        default=True,
        description="Enable JIT compilation where supported"
    )
    enable_model_quantization: bool = Field(
        default=False,
        description="Enable model quantization for inference"
    )
    batch_inference: bool = Field(
        default=True,
        description="Batch inference requests when possible"
    )

    model_config = ConfigDict(validate_assignment=True)


class SafetyConfig(BaseModel):
    """Safety and privacy configuration."""

    # Privacy settings
    enable_privacy_mode: bool = Field(
        default=True,
        description="Enable privacy protections"
    )
    store_images: bool = Field(
        default=False,
        description="Store captured images"
    )
    store_audio: bool = Field(
        default=False,
        description="Store audio recordings"
    )
    data_retention_hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Hours to retain data (0=no storage)"
    )
    anonymize_logs: bool = Field(
        default=True,
        description="Anonymize personal data in logs"
    )

    # Content filtering
    filter_inappropriate: bool = Field(
        default=True,
        description="Filter inappropriate content"
    )
    child_safe_mode: bool = Field(
        default=True,
        description="Enforce child-safe interactions"
    )
    profanity_filter: bool = Field(
        default=True,
        description="Filter profanity in responses"
    )
    content_moderation_model: str = Field(
        default="openai",
        description="Content moderation model"
    )

    # Volume and time limits
    max_volume_day: float = Field(
        default=0.8,
        ge=0.0,
        le=1.0,
        description="Max volume during day (0-1)"
    )
    max_volume_night: float = Field(
        default=0.6,
        ge=0.0,
        le=1.0,
        description="Max volume at night (0-1)"
    )
    quiet_hours_start: int = Field(
        default=21,
        ge=0,
        le=23,
        description="Quiet hours start (24hr format)"
    )
    quiet_hours_end: int = Field(
        default=7,
        ge=0,
        le=23,
        description="Quiet hours end (24hr format)"
    )

    # Emergency settings
    enable_emergency_stop: bool = Field(
        default=True,
        description="Enable emergency stop functionality"
    )
    emergency_stop_keyword: str = Field(
        default="EMERGENCY STOP",
        description="Voice command for emergency stop"
    )
    auto_shutdown_on_error: bool = Field(
        default=False,
        description="Auto shutdown on critical errors"
    )
    max_consecutive_errors: int = Field(
        default=5,
        ge=1,
        description="Max errors before safety shutdown"
    )

    # Temperature monitoring
    monitor_temperature: bool = Field(
        default=True,
        description="Monitor system temperature"
    )
    max_cpu_temp_celsius: float = Field(
        default=80.0,
        gt=0.0,
        description="Max CPU temperature before throttling"
    )
    max_gpu_temp_celsius: float = Field(
        default=85.0,
        gt=0.0,
        description="Max GPU temperature before throttling"
    )

    model_config = ConfigDict(validate_assignment=True)

    @field_validator('quiet_hours_end')
    @classmethod
    def validate_quiet_hours(cls, v: int, info) -> int:
        """Validate quiet hours configuration."""
        if 'quiet_hours_start' in info.data:
            start = info.data['quiet_hours_start']
            if start == v:
                raise ValueError("Quiet hours start and end cannot be the same")
        return v


# ==================== Main Settings Class ====================

class Settings(BaseSettings):
    """Main application settings with comprehensive configuration."""

    # Application info
    app_name: str = Field(
        default="ChatterPi AI",
        description="Application name"
    )
    version: str = Field(
        default="2.0.0",
        description="Application version"
    )
    environment: str = Field(
        default="development",
        description="Environment (development, staging, production)"
    )

    # Debug settings
    debug: bool = Field(
        default=False,
        description="Debug mode"
    )
    log_level: LogLevel = Field(
        default=LogLevel.INFO,
        description="Logging level"
    )
    log_format: str = Field(
        default="json",
        description="Log format (json, text)"
    )
    log_file: Optional[Path] = Field(
        default=None,
        description="Log file path"
    )

    # Component configurations
    openai: OpenAIConfig
    hardware: HardwareConfig = Field(default_factory=HardwareConfig)
    servo: ServoConfig = Field(default_factory=ServoConfig)
    vision: VisionConfig = Field(default_factory=VisionConfig)
    audio: AudioConfig = Field(default_factory=AudioConfig)
    performance: PerformanceConfig = Field(default_factory=PerformanceConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)

    # Web interface
    web_enabled: bool = Field(
        default=True,
        description="Enable web control panel"
    )
    web_host: str = Field(
        default="0.0.0.0",
        description="Web server host"
    )
    web_port: int = Field(
        default=8000,
        ge=1024,
        le=65535,
        description="Web server port"
    )
    web_cors_origins: List[str] = Field(
        default=["*"],
        description="CORS allowed origins"
    )

    # Database configuration
    database_url: str = Field(
        default="sqlite:///./chatterpi.db",
        description="Database connection URL"
    )
    redis_url: Optional[str] = Field(
        default=None,
        description="Redis connection URL for caching"
    )

    # Personality settings
    default_personality: PersonalityMode = Field(
        default=PersonalityMode.ADAPTIVE,
        description="Default personality mode"
    )
    personality_switch_threshold: float = Field(
        default=0.7,
        ge=0.0,
        le=1.0,
        description="Confidence threshold for personality switching"
    )

    # Feature flags
    enable_vision: bool = Field(
        default=True,
        description="Enable computer vision features"
    )
    enable_voice: bool = Field(
        default=True,
        description="Enable voice interaction"
    )
    enable_servos: bool = Field(
        default=True,
        description="Enable servo control"
    )
    enable_leds: bool = Field(
        default=True,
        description="Enable LED effects"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        case_sensitive=False,
        extra="ignore"
    )

    # ==================== Helper Methods ====================

    @cached_property
    def is_jetson(self) -> bool:
        """Check if running on Jetson platform."""
        return self.hardware.platform == PlatformType.JETSON

    @cached_property
    def is_raspberry_pi(self) -> bool:
        """Check if running on Raspberry Pi."""
        return self.hardware.platform == PlatformType.RASPBERRY

    @cached_property
    def is_mock(self) -> bool:
        """Check if running in mock/development mode."""
        return self.hardware.platform == PlatformType.MOCK

    @cached_property
    def cuda_available(self) -> bool:
        """Check if CUDA is available and enabled."""
        if not self.hardware.enable_cuda:
            return False

        try:
            import torch
            return torch.cuda.is_available()
        except ImportError:
            return False

    def get_platform_defaults(self) -> Dict[str, Any]:
        """Get platform-specific default configurations."""
        if self.is_jetson:
            return {
                "enable_cuda": True,
                "worker_threads": 8,
                "max_gpu_memory_mb": 4096,
                "vision__enable_gpu_inference": True,
                "performance__enable_jit": True,
            }
        elif self.is_raspberry_pi:
            return {
                "enable_cuda": False,
                "worker_threads": 4,
                "vision__enable_gpu_inference": False,
                "vision__resolution_width": 640,
                "vision__resolution_height": 480,
                "vision__fps": 15,
                "performance__enable_model_quantization": True,
            }
        else:  # Mock/development
            return {
                "enable_cuda": False,
                "worker_threads": 2,
                "debug": True,
                "log_level": "DEBUG",
            }

    def get_current_volume_limit(self) -> float:
        """Get current volume limit based on time of day."""
        from datetime import datetime
        current_hour = datetime.now().hour

        # Check if in quiet hours
        start = self.safety.quiet_hours_start
        end = self.safety.quiet_hours_end

        if start > end:  # Quiet hours span midnight
            if current_hour >= start or current_hour < end:
                return self.safety.max_volume_night
        else:  # Quiet hours within same day
            if start <= current_hour < end:
                return self.safety.max_volume_night

        return self.safety.max_volume_day

    def validate_configuration(self) -> List[str]:
        """Validate the configuration and return any warnings."""
        warnings = []

        # Check OpenAI API key
        if not self.openai.api_key.get_secret_value():
            warnings.append("OpenAI API key not configured")

        # Check platform-specific settings
        if self.is_raspberry_pi and self.hardware.enable_cuda:
            warnings.append("CUDA enabled but not available on Raspberry Pi")

        if self.vision.use_realsense and self.is_raspberry_pi:
            warnings.append("RealSense may have limited support on Raspberry Pi")

        # Check resource limits
        if self.performance.max_cpu_percent > 90:
            warnings.append("High CPU limit may affect system stability")

        # Check safety settings
        if not self.safety.enable_privacy_mode and self.safety.store_images:
            warnings.append("Privacy mode disabled but storing images")

        return warnings

    def export_config(self, include_secrets: bool = False) -> Dict[str, Any]:
        """Export configuration as dictionary."""
        config_dict = self.model_dump()

        if not include_secrets:
            # Remove sensitive information
            if "openai" in config_dict and "api_key" in config_dict["openai"]:
                config_dict["openai"]["api_key"] = "***REDACTED***"

        return config_dict

    @classmethod
    def generate_env_template(cls) -> str:
        """Generate a template .env file with all available settings."""
        template = """# ChatterPi AI Configuration
# Generated template - copy to .env and fill in your values

# ==================== Required Settings ====================
# OpenAI API key (required)
OPENAI__API_KEY=your_api_key_here

# ==================== Application Settings ====================
APP_NAME=ChatterPi AI
VERSION=2.0.0
ENVIRONMENT=development
DEBUG=false
LOG_LEVEL=INFO

# ==================== Hardware Configuration ====================
# Platform: jetson, raspberry, mock
HARDWARE__PLATFORM=auto
HARDWARE__ENABLE_CUDA=true
HARDWARE__GPIO_MODE=BCM

# Sensor pins
HARDWARE__PIR_SENSOR_PIN=23
HARDWARE__TRIGGER_OUT_PIN=16
HARDWARE__EMERGENCY_STOP_PIN=24

# ==================== OpenAI Configuration ====================
OPENAI__MODEL=gpt-4-turbo-preview
OPENAI__REALTIME_MODEL=gpt-4o-realtime-preview-2024-12-17
OPENAI__TEMPERATURE=0.8
OPENAI__MAX_TOKENS=150
OPENAI__SYSTEM_PROMPT=You are a spooky but friendly animatronic skull...

# Cost optimization
OPENAI__ENABLE_LOCAL_WAKEWORD=true
OPENAI__WAKE_WORDS=["hey skull", "hello", "trick or treat"]
OPENAI__MAX_CONVERSATION_DURATION=30.0

# ==================== Servo Configuration ====================
# Jaw servo
SERVO__JAW_SERVO__CHANNEL=0
SERVO__JAW_SERVO__MIN_ANGLE=0
SERVO__JAW_SERVO__MAX_ANGLE=45

# Pan servo
SERVO__PAN_SERVO__CHANNEL=1
SERVO__PAN_SERVO__MIN_ANGLE=45
SERVO__PAN_SERVO__MAX_ANGLE=135

# Movement settings
SERVO__SMOOTHING_FACTOR=0.3
SERVO__MOVEMENT_SPEED=0.05

# ==================== Vision Configuration ====================
VISION__CAMERA_INDEX=0
VISION__RESOLUTION_WIDTH=1280
VISION__RESOLUTION_HEIGHT=720
VISION__FPS=30
VISION__DETECTION_CONFIDENCE=0.5

# RealSense settings
VISION__USE_REALSENSE=false
VISION__ENABLE_DEPTH=true

# ==================== Audio Configuration ====================
AUDIO__SAMPLE_RATE=16000
AUDIO__CHANNELS=1
AUDIO__CHUNK_SIZE=1024

# VAD settings
AUDIO__VAD_ENABLED=true
AUDIO__VAD_THRESHOLD=0.5
AUDIO__SILENCE_DURATION=1.0

# ==================== Performance Configuration ====================
PERFORMANCE__ENABLE_ASYNC=true
PERFORMANCE__WORKER_THREADS=4
PERFORMANCE__MAX_CONCURRENT_TASKS=10

# Resource limits
PERFORMANCE__MAX_CPU_PERCENT=80.0
PERFORMANCE__MAX_GPU_MEMORY_MB=4096

# ==================== Safety Configuration ====================
SAFETY__ENABLE_PRIVACY_MODE=true
SAFETY__STORE_IMAGES=false
SAFETY__FILTER_INAPPROPRIATE=true
SAFETY__CHILD_SAFE_MODE=true

# Volume limits
SAFETY__MAX_VOLUME_DAY=0.8
SAFETY__MAX_VOLUME_NIGHT=0.6
SAFETY__QUIET_HOURS_START=21
SAFETY__QUIET_HOURS_END=7

# ==================== Web Interface ====================
WEB_ENABLED=true
WEB_HOST=0.0.0.0
WEB_PORT=8000

# ==================== Database ====================
DATABASE_URL=sqlite:///./chatterpi.db
REDIS_URL=redis://localhost:6379/0
"""
        return template


# ==================== Create Settings Instance ====================

def get_settings() -> Settings:
    """Get or create the settings instance."""
    return Settings()


# For backwards compatibility
settings = get_settings()