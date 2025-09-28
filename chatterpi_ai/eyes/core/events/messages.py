"""
Event message definitions for ChatterPi eyes event bus system.

This module defines the core message types, priorities, and categories
for the event-driven architecture.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum, Enum
from typing import Any, Dict, Optional, Union, List
import uuid


class EventPriority(IntEnum):
    """Event priority levels for queue ordering."""
    CRITICAL = 0  # Highest priority - system critical events
    HIGH = 1      # High priority - time-sensitive operations
    NORMAL = 2    # Default priority - standard operations
    LOW = 3       # Low priority - background tasks


class EventCategory(Enum):
    """Event categories for filtering and routing."""
    DISPLAY = "display"        # Display-related events (frames, vsync, errors)
    ANIMATION = "animation"    # Animation state changes and transitions
    SENSOR = "sensor"          # Sensor data (temperature, light, etc.)
    CONTROL = "control"        # Control messages (UDP, MQTT, WebSocket)
    SYSTEM = "system"          # System events (performance, errors, lifecycle)
    EMOTION = "emotion"        # Emotion state changes
    TRACKING = "tracking"      # Eye tracking and gaze events
    AUDIO = "audio"            # Audio-related events
    DEBUG = "debug"            # Debug and diagnostic events


@dataclass
class EventMessage:
    """Base event message class."""

    # Core fields
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    category: EventCategory = EventCategory.SYSTEM
    priority: EventPriority = EventPriority.NORMAL
    timestamp: datetime = field(default_factory=datetime.now)

    # Message content
    event_type: str = ""
    data: Dict[str, Any] = field(default_factory=dict)

    # Optional metadata
    source: Optional[str] = None
    target: Optional[str] = None
    correlation_id: Optional[str] = None
    ttl: Optional[float] = None  # Time to live in seconds

    def __lt__(self, other: EventMessage) -> bool:
        """Compare events by priority for heap queue ordering."""
        if self.priority != other.priority:
            return self.priority < other.priority
        return self.timestamp < other.timestamp

    def is_expired(self) -> bool:
        """Check if message has exceeded its TTL."""
        if self.ttl is None:
            return False
        age = (datetime.now() - self.timestamp).total_seconds()
        return age > self.ttl

    def to_dict(self) -> Dict[str, Any]:
        """Convert message to dictionary for serialization."""
        return {
            "id": self.id,
            "category": self.category.value,
            "priority": self.priority.value,
            "timestamp": self.timestamp.isoformat(),
            "event_type": self.event_type,
            "data": self.data,
            "source": self.source,
            "target": self.target,
            "correlation_id": self.correlation_id,
            "ttl": self.ttl
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> EventMessage:
        """Create message from dictionary."""
        return cls(
            id=data.get("id", str(uuid.uuid4())),
            category=EventCategory(data.get("category", "system")),
            priority=EventPriority(data.get("priority", 2)),
            timestamp=datetime.fromisoformat(data.get("timestamp", datetime.now().isoformat())),
            event_type=data.get("event_type", ""),
            data=data.get("data", {}),
            source=data.get("source"),
            target=data.get("target"),
            correlation_id=data.get("correlation_id"),
            ttl=data.get("ttl")
        )


# Display Events
@dataclass
class DisplayEvent(EventMessage):
    """Display-related event."""
    category: EventCategory = field(default=EventCategory.DISPLAY, init=False)


@dataclass
class FrameReadyEvent(DisplayEvent):
    """Frame ready for display."""
    event_type: str = field(default="frame_ready", init=False)
    priority: EventPriority = EventPriority.HIGH

    def __post_init__(self):
        if "frame_number" not in self.data:
            self.data["frame_number"] = 0
        if "timestamp_ns" not in self.data:
            import time
            self.data["timestamp_ns"] = time.perf_counter_ns()


@dataclass
class VSyncEvent(DisplayEvent):
    """Vertical sync event."""
    event_type: str = field(default="vsync", init=False)
    priority: EventPriority = EventPriority.HIGH


@dataclass
class DisplayErrorEvent(DisplayEvent):
    """Display error event."""
    event_type: str = field(default="display_error", init=False)
    priority: EventPriority = EventPriority.CRITICAL


# Animation Events
@dataclass
class AnimationEvent(EventMessage):
    """Animation-related event."""
    category: EventCategory = field(default=EventCategory.ANIMATION, init=False)


@dataclass
class AnimationStateChangeEvent(AnimationEvent):
    """Animation state change event."""
    event_type: str = field(default="state_change", init=False)

    def __post_init__(self):
        required = ["from_state", "to_state", "animation_name"]
        for key in required:
            if key not in self.data:
                self.data[key] = None


@dataclass
class BlendStartEvent(AnimationEvent):
    """Animation blend start event."""
    event_type: str = field(default="blend_start", init=False)
    priority: EventPriority = EventPriority.HIGH


@dataclass
class BlendCompleteEvent(AnimationEvent):
    """Animation blend complete event."""
    event_type: str = field(default="blend_complete", init=False)


# Control Events
@dataclass
class ControlEvent(EventMessage):
    """Control message event."""
    category: EventCategory = field(default=EventCategory.CONTROL, init=False)


@dataclass
class UDPCommandEvent(ControlEvent):
    """UDP command received."""
    event_type: str = field(default="udp_command", init=False)
    priority: EventPriority = EventPriority.HIGH


@dataclass
class MQTTMessageEvent(ControlEvent):
    """MQTT message received."""
    event_type: str = field(default="mqtt_message", init=False)


@dataclass
class WebSocketDataEvent(ControlEvent):
    """WebSocket data received."""
    event_type: str = field(default="websocket_data", init=False)


# System Events
@dataclass
class SystemEvent(EventMessage):
    """System-related event."""
    category: EventCategory = field(default=EventCategory.SYSTEM, init=False)


@dataclass
class TemperatureEvent(SystemEvent):
    """Temperature reading event."""
    event_type: str = field(default="temperature", init=False)

    def __post_init__(self):
        if "temperature_c" not in self.data:
            self.data["temperature_c"] = 0.0
        if "sensor_id" not in self.data:
            self.data["sensor_id"] = "unknown"


@dataclass
class PerformanceMetricsEvent(SystemEvent):
    """Performance metrics event."""
    event_type: str = field(default="performance_metrics", init=False)
    priority: EventPriority = EventPriority.LOW

    def __post_init__(self):
        defaults = {
            "fps": 0.0,
            "frame_time_ms": 0.0,
            "cpu_percent": 0.0,
            "memory_mb": 0.0,
            "event_queue_size": 0,
            "event_latency_ms": 0.0
        }
        for key, value in defaults.items():
            if key not in self.data:
                self.data[key] = value


@dataclass
class ErrorEvent(SystemEvent):
    """System error event."""
    event_type: str = field(default="error", init=False)
    priority: EventPriority = EventPriority.CRITICAL

    def __post_init__(self):
        if "error_message" not in self.data:
            self.data["error_message"] = "Unknown error"
        if "error_code" not in self.data:
            self.data["error_code"] = -1


# Emotion Events
@dataclass
class EmotionEvent(EventMessage):
    """Emotion-related event."""
    category: EventCategory = field(default=EventCategory.EMOTION, init=False)


@dataclass
class EmotionChangeEvent(EmotionEvent):
    """Emotion state change event."""
    event_type: str = field(default="emotion_change", init=False)
    priority: EventPriority = EventPriority.HIGH

    def __post_init__(self):
        required = ["from_emotion", "to_emotion", "intensity"]
        for key in required:
            if key not in self.data:
                self.data[key] = None


# Tracking Events
@dataclass
class TrackingEvent(EventMessage):
    """Tracking-related event."""
    category: EventCategory = field(default=EventCategory.TRACKING, init=False)


@dataclass
class GazeUpdateEvent(TrackingEvent):
    """Eye gaze update event."""
    event_type: str = field(default="gaze_update", init=False)
    priority: EventPriority = EventPriority.HIGH

    def __post_init__(self):
        defaults = {
            "left_eye_x": 0.0,
            "left_eye_y": 0.0,
            "right_eye_x": 0.0,
            "right_eye_y": 0.0,
            "convergence": 0.0
        }
        for key, value in defaults.items():
            if key not in self.data:
                self.data[key] = value


@dataclass
class BlinkEvent(TrackingEvent):
    """Eye blink event."""
    event_type: str = field(default="blink", init=False)

    def __post_init__(self):
        if "eye" not in self.data:
            self.data["eye"] = "both"  # "left", "right", or "both"
        if "duration_ms" not in self.data:
            self.data["duration_ms"] = 100


# Event Factory
class EventFactory:
    """Factory for creating event messages."""

    _event_types: Dict[str, type] = {
        # Display events
        "frame_ready": FrameReadyEvent,
        "vsync": VSyncEvent,
        "display_error": DisplayErrorEvent,

        # Animation events
        "animation_state_change": AnimationStateChangeEvent,
        "blend_start": BlendStartEvent,
        "blend_complete": BlendCompleteEvent,

        # Control events
        "udp_command": UDPCommandEvent,
        "mqtt_message": MQTTMessageEvent,
        "websocket_data": WebSocketDataEvent,

        # System events
        "temperature": TemperatureEvent,
        "performance_metrics": PerformanceMetricsEvent,
        "error": ErrorEvent,

        # Emotion events
        "emotion_change": EmotionChangeEvent,

        # Tracking events
        "gaze_update": GazeUpdateEvent,
        "blink": BlinkEvent
    }

    @classmethod
    def create(cls, event_type: str, data: Optional[Dict[str, Any]] = None,
               **kwargs) -> EventMessage:
        """Create an event message of the specified type."""
        event_class = cls._event_types.get(event_type, EventMessage)

        # Merge data dict with kwargs
        if data is None:
            data = {}
        data.update(kwargs)

        # Create event with data
        if event_class == EventMessage:
            return EventMessage(event_type=event_type, data=data)
        else:
            return event_class(data=data)

    @classmethod
    def register(cls, event_type: str, event_class: type):
        """Register a custom event type."""
        cls._event_types[event_type] = event_class