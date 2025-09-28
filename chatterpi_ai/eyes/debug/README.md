# ChatterPi Eyes Debug Tools

A comprehensive debugging suite for the ChatterPi eyes system, providing real-time monitoring, performance profiling, and system inspection capabilities.

## Features

### 🚀 Performance Profiler (`profiler.py`)
- **Frame Time Analysis**: Track FPS and frame rendering times
- **Memory Usage Tracking**: Monitor RSS, VMS, and memory percentage
- **Event Bus Metrics**: Events per second, queue size, processing time
- **SPI Transfer Timing**: Transfers per second, bandwidth, latency
- **CPU/GPU Utilization**: Per-core CPU usage tracking
- **Export Capabilities**: JSON and CSV export formats

### 🔍 Live System Inspector (`inspector.py`)
- **Animation State Tracking**: Current animation, frame number, playback status
- **Eye Position Monitoring**: Real-time X/Y coordinates, pupil size, blink amount
- **Network Connection Status**: UDP, MQTT, WebSocket connection monitoring
- **Configuration Dump**: Export current system configuration
- **Event History Viewer**: Filterable event log with timestamps
- **State Snapshots**: Capture and export complete system state

### 📝 Advanced Logging (`logger.py`)
- **Rotating File Handler**: Automatic log rotation with size limits
- **Structured Logging**: JSON formatted logs for parsing
- **Remote Log Streaming**: UDP/TCP log forwarding
- **Circular Buffer**: In-memory recent log storage
- **Performance Optimized**: Async file writes, minimal blocking
- **Log Level Filtering**: Dynamic level adjustment at runtime

### 🎮 Debug CLI Tool (`cli.py`)
- **Interactive Shell**: Command-based debugging interface
- **Command History**: Persistent command history with readline
- **Tab Completion**: Auto-complete for commands and parameters
- **Live Metrics Display**: Real-time dashboard in terminal
- **Scriptable Commands**: Run debug scripts from files
- **Monitor Mode**: Auto-refreshing metrics display

### 🌐 Web Dashboard (`dashboard.html`)
- **Real-time Visualization**: Live performance graphs and metrics
- **Eye Position Display**: Visual representation of eye positions
- **Animation Control**: Play, pause, stop animations remotely
- **Log Viewer**: Color-coded, scrollable log display
- **Network Status**: Connection monitoring with status badges
- **Export Controls**: One-click metric and log exports

## Installation

### Dependencies

```bash
pip install psutil websockets pyyaml pydantic
```

## Usage

### Quick Start

#### 1. Import Debug Tools

```python
from chatterpi_ai.eyes.debug import (
    init_profiler,
    init_inspector,
    init_logger,
    ChatterPiDebugCLI
)

# Initialize debug tools
profiler = init_profiler(enable=True)
inspector = init_inspector(event_bus=event_bus)
logger = init_logger(enable_console=True, enable_json=True)
```

#### 2. Run the CLI

```bash
python -m chatterpi_ai.eyes.debug.cli

# Or with options
python -m chatterpi_ai.eyes.debug.cli --profiler --monitor
```

#### 3. Start Web Dashboard

```bash
# Start WebSocket server
python -m chatterpi_ai.eyes.debug.websocket_debug_server

# Open dashboard.html in browser
# Dashboard connects to ws://localhost:8765
```

### Performance Profiling

```python
from chatterpi_ai.eyes.debug import init_profiler, profile_function

# Initialize profiler
profiler = init_profiler(
    enable=True,
    sample_interval=1.0,  # Sample every second
    history_size=3600      # Keep 1 hour of data
)

# Use context manager for frame timing
with profiler.measure_frame():
    # Your rendering code here
    pass

# Decorator for function profiling
@profile_function(profiler)
def my_function():
    # Function code here
    pass

# Record custom events
profiler.record_event('animation_start', processing_time=15.5)
profiler.record_spi_transfer(bytes_transferred=4096, latency=0.5)

# Get metrics
current = profiler.get_current_metrics()
print(f"FPS: {current.fps:.1f}")
print(f"CPU: {current.cpu_percent:.1f}%")

# Export data
profiler.export_metrics(format='json')  # or 'csv'
```

### System Inspection

```python
from chatterpi_ai.eyes.debug import init_inspector

# Initialize inspector
inspector = init_inspector(
    event_bus=event_bus,
    config_manager=config_manager,
    history_size=10000
)

# Update states
inspector.update_animation_state(
    animation_name='blink',
    is_playing=True,
    frame=5
)

inspector.update_eye_state(
    eye_id='left',
    x=0.7,
    y=0.3,
    pupil_size=0.5
)

# Record events
inspector.record_event({
    'type': 'animation_complete',
    'message': 'Blink animation finished'
})

# Get current state
state = inspector.get_current_state()
print(f"Animation: {state.animation.animation_name}")
print(f"Left Eye: ({state.left_eye.x}, {state.left_eye.y})")

# Export state
inspector.export_state()
```

### Advanced Logging

```python
from chatterpi_ai.eyes.debug import init_logger

# Initialize logger
logger = init_logger(
    name='chatterpi_eyes',
    level='INFO',
    enable_file=True,
    enable_json=True,
    enable_remote=True,
    remote_host='logserver.local',
    remote_port=9999
)

# Create child logger
animation_logger = logger.create_child_logger('animation')

# Context logging
with logger.context_logger(user_id='123', session='abc'):
    # All logs in this context will have user_id and session fields
    pass

# Get recent logs
recent = logger.get_recent_logs(count=50, level=logging.WARNING)

# Export logs
logger.export_logs()
```

### CLI Commands

```bash
# Profiler commands
chatterpi> profiler start
chatterpi> profiler metrics
chatterpi> profiler summary
chatterpi> profiler export json

# Inspector commands
chatterpi> inspect state
chatterpi> inspect animation
chatterpi> inspect eyes
chatterpi> inspect events error
chatterpi> inspect export

# Logging commands
chatterpi> log level DEBUG
chatterpi> log show 50 ERROR
chatterpi> log stats
chatterpi> log export

# Monitoring
chatterpi> monitor          # Start live display
chatterpi> monitor stop     # Stop monitoring

# Scripting
chatterpi> script debug_script.txt
```

### Web Dashboard Features

1. **Real-time Metrics**:
   - FPS and frame time graphs
   - CPU and memory usage
   - Event bus throughput
   - SPI transfer rates

2. **Visual Eye Tracking**:
   - Live position indicators
   - Pupil size display
   - Blink amount tracking

3. **Animation Control**:
   - Play/pause/stop controls
   - Progress bar
   - Frame counter

4. **Log Viewer**:
   - Color-coded by level
   - Auto-scroll option
   - Export functionality

5. **Debug Controls**:
   - Start/stop profiler
   - Capture snapshots
   - Export metrics
   - System reset

## Configuration

### Environment Variables

```bash
# Profiler settings
PROFILER_SAMPLE_INTERVAL=1.0
PROFILER_HISTORY_SIZE=3600
PROFILER_EXPORT_DIR=/tmp/chatterpi_profiler

# Logger settings
LOGGER_DIR=/tmp/chatterpi_logs
LOGGER_MAX_SIZE=10485760  # 10MB
LOGGER_BACKUP_COUNT=5

# WebSocket server
DEBUG_WS_HOST=0.0.0.0
DEBUG_WS_PORT=8765
```

### Custom Profiling Hooks

```python
# Add custom metrics
def gpu_metrics():
    return {
        'gpu_usage': get_gpu_usage(),
        'gpu_memory': get_gpu_memory(),
        'gpu_temp': get_gpu_temperature()
    }

profiler.add_profiling_hook('gpu', gpu_metrics)
```

## Performance Considerations

- **Minimal Overhead**: Debug tools designed for production use
- **Async Operations**: Non-blocking file writes and network operations
- **Circular Buffers**: Memory-efficient log and metric storage
- **Configurable Sampling**: Adjust rates based on performance needs
- **Enable/Disable Runtime**: Turn on/off without restart

## Troubleshooting

### Common Issues

1. **WebSocket Connection Failed**:
   - Check firewall settings
   - Verify port 8765 is available
   - Ensure websockets package is installed

2. **High CPU Usage**:
   - Reduce profiler sample rate
   - Disable unnecessary debug features
   - Use minimal JSON formatter for logs

3. **Memory Growth**:
   - Reduce history sizes
   - Export and clear buffers regularly
   - Check for memory leaks in hooks

## API Reference

See individual module docstrings for detailed API documentation:
- `profiler.py`: Performance profiling API
- `inspector.py`: System inspection API
- `logger.py`: Advanced logging API
- `cli.py`: CLI command reference

## License

Part of the ChatterPi project. See main project license for details.