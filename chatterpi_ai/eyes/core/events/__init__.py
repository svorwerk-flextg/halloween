"""
ChatterPi Eyes Event Bus System.

A high-performance, async event-driven architecture for coordinating
display, animation, sensor, and control events in the ChatterPi eyes system.
"""

from .bus import (
    EventBus,
    EventBusConfig,
    EventBusMetrics,
    EventHistory,
    get_event_bus,
    publish,
    subscribe
)

from .messages import (
    # Core classes
    EventMessage,
    EventPriority,
    EventCategory,
    EventFactory,

    # Display events
    DisplayEvent,
    FrameReadyEvent,
    VSyncEvent,
    DisplayErrorEvent,

    # Animation events
    AnimationEvent,
    AnimationStateChangeEvent,
    BlendStartEvent,
    BlendCompleteEvent,

    # Control events
    ControlEvent,
    UDPCommandEvent,
    MQTTMessageEvent,
    WebSocketDataEvent,

    # System events
    SystemEvent,
    TemperatureEvent,
    PerformanceMetricsEvent,
    ErrorEvent,

    # Emotion events
    EmotionEvent,
    EmotionChangeEvent,

    # Tracking events
    TrackingEvent,
    GazeUpdateEvent,
    BlinkEvent
)

from .handlers import (
    # Base classes
    EventHandler,
    FilteredEventHandler,
    TypedEventHandler,
    FunctionEventHandler,

    # Advanced handlers
    ChainedEventHandler,
    BatchEventHandler,
    ThrottledEventHandler,
    RetryEventHandler,

    # Utilities
    HandlerMetrics,
    event_handler
)

__all__ = [
    # Bus
    'EventBus',
    'EventBusConfig',
    'EventBusMetrics',
    'EventHistory',
    'get_event_bus',
    'publish',
    'subscribe',

    # Messages
    'EventMessage',
    'EventPriority',
    'EventCategory',
    'EventFactory',

    # Display events
    'DisplayEvent',
    'FrameReadyEvent',
    'VSyncEvent',
    'DisplayErrorEvent',

    # Animation events
    'AnimationEvent',
    'AnimationStateChangeEvent',
    'BlendStartEvent',
    'BlendCompleteEvent',

    # Control events
    'ControlEvent',
    'UDPCommandEvent',
    'MQTTMessageEvent',
    'WebSocketDataEvent',

    # System events
    'SystemEvent',
    'TemperatureEvent',
    'PerformanceMetricsEvent',
    'ErrorEvent',

    # Emotion events
    'EmotionEvent',
    'EmotionChangeEvent',

    # Tracking events
    'TrackingEvent',
    'GazeUpdateEvent',
    'BlinkEvent',

    # Handlers
    'EventHandler',
    'FilteredEventHandler',
    'TypedEventHandler',
    'FunctionEventHandler',
    'ChainedEventHandler',
    'BatchEventHandler',
    'ThrottledEventHandler',
    'RetryEventHandler',
    'HandlerMetrics',
    'event_handler'
]

__version__ = '1.0.0'