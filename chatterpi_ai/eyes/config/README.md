# ChatterPi Eyes Configuration System

A comprehensive YAML-based configuration management system for the ChatterPi animatronic eyes with runtime adjustment, platform-specific defaults, and hot-reload capabilities.

## Features

- **YAML Configuration**: Human-readable configuration files with full schema validation
- **Platform Detection**: Automatic detection of Jetson/Raspberry Pi with optimized defaults
- **Runtime Adjustment**: Change parameters on-the-fly without restart
- **Environment Variables**: Override any setting via environment variables
- **Hot Reload**: Automatic configuration reloading when files change
- **REST API**: Optional API endpoints for remote configuration
- **Type Safety**: Full Pydantic validation with detailed error messages

## Quick Start

### Basic Usage

```python
from chatterpi_ai.eyes.config import get_config, update_config

# Get current configuration
config = get_config()

# Access configuration values
print(f"Target FPS: {config.animation.target_fps}")
print(f"Left eye display: {config.left_eye.display.type}")

# Update configuration at runtime
update_config({
    "animation.target_fps": 45,
    "left_eye.display.brightness": 0.8
})
```

### Environment Variable Overrides

Set environment variables with `CHATTERPI_EYES_` prefix:

```bash
# Override animation FPS
export CHATTERPI_EYES__ANIMATION__TARGET_FPS=30

# Override UDP port
export CHATTERPI_EYES__NETWORK__UDP_PORT=6006

# Override left eye brightness
export CHATTERPI_EYES__LEFT_EYE__DISPLAY__BRIGHTNESS=0.8
```

## Configuration Structure

### Main Sections

- **`platform`**: Hardware platform (auto, jetson, raspberry, mock)
- **`left_eye`/`right_eye`**: Individual eye configurations
- **`animation`**: Animation and movement parameters
- **`network`**: UDP/MQTT/WebSocket settings
- **`performance`**: Threading, buffering, and optimization

### Display Types

| Type | Resolution | Description | Recommended SPI Speed |
|------|------------|-------------|----------------------|
| `oled_128` | 128x128 | SSD1351 OLED | 10 MHz |
| `tft_128` | 128x128 | ST7735 TFT | 12 MHz |
| `ips_240` | 240x240 | ST7789 IPS | 80 MHz (Jetson), 32 MHz (Pi) |
| `oled_96` | 96x96 | Small OLED | 8 MHz |
| `tft_160` | 160x128 | TFT Display | 16 MHz |
| `virtual` | Any | Virtual display for testing | N/A |

### SPI Bus Configuration

| Bus | Description | Typical Use |
|-----|-------------|-------------|
| `0.0` | SPI0, CS0 | Right eye (primary) |
| `0.1` | SPI0, CS1 | Right eye (alt) |
| `1.0` | SPI1, CS0 | Left eye (primary) |
| `1.1` | SPI1, CS1 | Left eye (alt) |
| `1.2` | SPI1, CS2 | Left eye (Pi Snake Eyes) |

## Configuration Files

The system searches for configuration in this order:

1. `~/.config/chatterpi/eyes.yaml` (user config)
2. `/etc/chatterpi/eyes.yaml` (system config)
3. `chatterpi_ai/config/eyes.yaml` (project default)
4. `eyes.yaml` (current directory)

## Platform-Specific Defaults

### Jetson Defaults
- 80 MHz SPI speed for IPS displays
- DMA channel 0
- 20 MB memory pool
- Denver CPU cores for rendering

### Raspberry Pi Defaults
- 32 MHz SPI speed
- DMA channel 5
- 10 MB memory pool
- Optimized thread priorities

## API Integration

### Starting the Configuration API

```bash
python chatterpi_ai/eyes/config/api_example.py
```

Access the API at `http://localhost:8000/docs`

### API Endpoints

- `GET /config` - Get current configuration
- `POST /config` - Update configuration
- `POST /config/reload` - Reload from file
- `GET /status` - System status
- `POST /animation/mode/{mode}` - Set animation mode
- `POST /display/brightness/{value}` - Set brightness
- `WebSocket /ws/config` - Real-time updates

### Example API Usage

```bash
# Get current configuration
curl http://localhost:8000/config

# Update animation FPS
curl -X POST http://localhost:8000/config \
  -H "Content-Type: application/json" \
  -d '{"updates": {"animation.target_fps": 45}}'

# Set animation mode
curl -X POST http://localhost:8000/animation/mode/cartoon

# Apply preset
curl -X POST http://localhost:8000/presets/halloween
```

## Animation Modes

| Mode | Description | Performance |
|------|-------------|-------------|
| `realistic` | Natural eye movements with saccades | High CPU |
| `cartoon` | Exaggerated movements | Medium CPU |
| `minimal` | Basic movements, optimized | Low CPU |
| `custom` | User-defined parameters | Variable |

## Performance Tuning

### Frame Skip Settings
```yaml
performance:
  enable_frame_skip: true      # Skip frames if behind
  max_frame_skip: 3            # Max consecutive skips
  enable_adaptive_quality: true # Reduce quality for FPS
```

### DMA Configuration
```yaml
performance:
  enable_dma: true
  dma_channel: 5       # Pi: 5, Jetson: 0
  dma_threshold: 256   # Min bytes for DMA
```

### Thread Priorities
```yaml
performance:
  render_thread_priority: 10    # High priority
  animation_thread_priority: 5  # Medium
  network_thread_priority: 0    # Normal
```

## Hot Reload

Enable automatic configuration reloading:

```python
import asyncio
from chatterpi_ai.eyes.config import get_config_manager

async def main():
    manager = get_config_manager()

    # Start auto-reload
    await manager.start_auto_reload()

    # Your application code here
    await asyncio.sleep(60)

    # Stop auto-reload
    await manager.stop_auto_reload()

asyncio.run(main())
```

## Callbacks for Configuration Changes

Register callbacks to respond to configuration changes:

```python
def on_config_change(new_config):
    print(f"FPS changed to: {new_config.animation.target_fps}")

manager = get_config_manager()
manager.register_callback(on_config_change)

# Later...
manager.unregister_callback(on_config_change)
```

## Testing

Run the test suite to verify configuration:

```bash
python chatterpi_ai/eyes/test_config.py
```

## Troubleshooting

### Environment Variables Not Working

Ensure you're using double underscores for nested values:
- ✅ `CHATTERPI_EYES__ANIMATION__TARGET_FPS`
- ❌ `CHATTERPI_EYES_ANIMATION_TARGET_FPS`

### Configuration Not Loading

Check file permissions and YAML syntax:
```bash
# Validate YAML syntax
python -c "import yaml; yaml.safe_load(open('eyes.yaml'))"
```

### Platform Detection Issues

Override platform manually:
```yaml
platform: raspberry  # Force Raspberry Pi settings
```

Or via environment:
```bash
export CHATTERPI_PLATFORM=jetson
```

## Integration with Existing ChatterPi

The configuration system integrates seamlessly with the existing ChatterPi architecture:

1. **Event Bus Integration**: Configuration changes can trigger events
2. **HAL Compatibility**: Works with existing hardware abstraction layer
3. **Settings.py Integration**: Can import from main ChatterPi settings

Example integration:

```python
from chatterpi_ai.config.settings import Settings as MainSettings
from chatterpi_ai.eyes.config import get_config

# Get both configurations
main_config = MainSettings()
eyes_config = get_config()

# Coordinate settings
if main_config.platform.type == "jetson":
    eyes_config.performance.enable_dma = True
```

## License

Part of the ChatterPi project. See main project LICENSE for details.