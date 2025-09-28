"""
ChatterPi Eyes Debug Tools.

A comprehensive debugging suite for the ChatterPi eyes system.
"""

from .profiler import (
    PerformanceProfiler,
    PerformanceMetrics,
    get_profiler,
    set_profiler,
    init_profiler,
    profile_function
)

from .inspector import (
    SystemInspector,
    SystemSnapshot,
    AnimationState,
    EyeState,
    NetworkConnection,
    get_inspector,
    set_inspector,
    init_inspector
)

from .logger import (
    AdvancedLogger,
    StructuredLogRecord,
    JSONFormatter,
    MinimalJSONFormatter,
    AsyncRotatingFileHandler,
    RemoteLogHandler,
    CircularLogBuffer,
    BufferLogHandler,
    get_logger,
    set_logger,
    init_logger
)

from .cli import ChatterPiDebugCLI

__all__ = [
    # Profiler
    'PerformanceProfiler',
    'PerformanceMetrics',
    'get_profiler',
    'set_profiler',
    'init_profiler',
    'profile_function',

    # Inspector
    'SystemInspector',
    'SystemSnapshot',
    'AnimationState',
    'EyeState',
    'NetworkConnection',
    'get_inspector',
    'set_inspector',
    'init_inspector',

    # Logger
    'AdvancedLogger',
    'StructuredLogRecord',
    'JSONFormatter',
    'MinimalJSONFormatter',
    'AsyncRotatingFileHandler',
    'RemoteLogHandler',
    'CircularLogBuffer',
    'BufferLogHandler',
    'get_logger',
    'set_logger',
    'init_logger',

    # CLI
    'ChatterPiDebugCLI'
]

# Version info
__version__ = '1.0.0'
__author__ = 'ChatterPi Development Team'