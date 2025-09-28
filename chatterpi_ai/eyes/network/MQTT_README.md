# MQTT Controller for ChatterPi Eyes

Production-ready MQTT client implementation for the ChatterPi Eyes system, providing pub/sub messaging with automatic reconnection, compression, and event bus integration.

## Features

### Core Functionality
- **Auto-Reconnection**: Exponential backoff with configurable retry limits
- **QoS Support**: Full support for QoS levels 0, 1, and 2
- **Topic Management**: Pattern matching with wildcards (+, #)
- **Message Compression**: Automatic compression for large payloads
- **Last Will & Testament**: Automatic offline status on disconnect
- **TLS/SSL Support**: Secure connections with certificate authentication

### Integration
- **Event Bus Bridge**: Bidirectional message routing between MQTT and event bus
- **Legacy Compatibility**: Support for existing ChatterPi topics
- **Configuration Integration**: Works with existing eyes_config.py
- **Telemetry**: Built-in performance metrics and monitoring

## Installation

### Requirements
```bash
pip install asyncio-mqtt
```

### Optional Dependencies
```bash
pip install paho-mqtt  # Alternative client
pip install msgpack     # Binary serialization
```

## Usage

### Basic Example
```python
from chatterpi_ai.eyes.network import create_mqtt_controller, MQTTConfig

# Create configuration
config = MQTTConfig(
    broker_host="localhost",
    broker_port=1883,
    username="user",
    password="pass",
    topic_prefix="chatterpi/eyes"
)

# Create and start controller
mqtt = await create_mqtt_controller(config)
await mqtt.connect()

# Publish message
await mqtt.publish(
    "chatterpi/eyes/control",
    {"command": "move", "x": 50, "y": 50}
)

# Subscribe to topics
async def handler(message):
    print(f"Received: {message.payload}")

await mqtt.subscribe("chatterpi/eyes/+", handler)
```

### With Event Bus Integration
```python
from chatterpi_ai.eyes.core.events import EventBus, EventBusConfig
from chatterpi_ai.eyes.network import create_mqtt_controller

# Create event bus
event_bus = EventBus(EventBusConfig())

# Create MQTT controller with event bus
mqtt = await create_mqtt_controller(config, event_bus)

# Messages automatically bridge between MQTT and event bus
```

### TLS/SSL Connection
```python
config = MQTTConfig(
    broker_host="mqtt.example.com",
    broker_port=8883,
    use_tls=True,
    tls_ca_certs="/path/to/ca.crt",
    tls_certfile="/path/to/client.crt",
    tls_keyfile="/path/to/client.key"
)
```

## Topic Structure

### Eyes-Specific Topics
| Topic | Purpose | Message Format |
|-------|---------|----------------|
| `chatterpi/eyes/control` | Eye position/movement | `{"command": "move", "position": {"x": 0, "y": 0}}` |
| `chatterpi/eyes/emotion` | Emotional expressions | `{"emotion": "happy", "intensity": 0.8}` |
| `chatterpi/eyes/animation` | Animation triggers | `{"animation": "blink", "duration": 0.15}` |
| `chatterpi/eyes/status` | System status | `{"status": "online", "timestamp": "..."}` |
| `chatterpi/eyes/telemetry` | Performance metrics | `{"fps": 60, "latency_ms": 5}` |
| `chatterpi/eyes/config` | Configuration updates | `{"config": {...}}` |

### Legacy Compatibility Topics
| Topic | Purpose | Adaptation |
|-------|---------|------------|
| `chatterpi/play` | Trigger animations | Converted to animation commands |
| `chatterpi/mouth` | Jaw control | Adapted for speaking expressions |
| `chatterpi/status` | System status | Bridged to eyes status |

## Message Formats

### Control Commands
```json
{
    "command": "move",
    "position": {"x": 50, "y": 50},
    "speed": 2.0,
    "smooth": true,
    "timestamp": "2024-01-01T12:00:00Z"
}
```

### Emotion Changes
```json
{
    "emotion": "happy",
    "intensity": 0.8,
    "transition_time": 0.5,
    "timestamp": "2024-01-01T12:00:00Z"
}
```

### Animation Triggers
```json
{
    "animation": "wink",
    "params": {
        "eye": "left",
        "duration": 0.3,
        "repeat": 1
    },
    "timestamp": "2024-01-01T12:00:00Z"
}
```

### Telemetry Data
```json
{
    "timestamp": "2024-01-01T12:00:00Z",
    "performance": {
        "fps": 60,
        "frame_time_ms": 16.67,
        "latency_ms": 5
    },
    "resources": {
        "cpu_percent": 25,
        "memory_mb": 128
    },
    "connection": {
        "state": "connected",
        "uptime": 3600,
        "messages_per_second": 10
    }
}
```

## Configuration

### MQTTConfig Parameters

#### Connection Settings
- `broker_host`: MQTT broker hostname (default: "localhost")
- `broker_port`: MQTT broker port (default: 1883)
- `client_id`: Unique client identifier (auto-generated if None)
- `clean_session`: Clean session on connect (default: True)

#### Authentication
- `username`: MQTT username (optional)
- `password`: MQTT password (optional)

#### TLS/SSL Settings
- `use_tls`: Enable TLS/SSL (default: False)
- `tls_ca_certs`: CA certificate file path
- `tls_certfile`: Client certificate file path
- `tls_keyfile`: Client private key file path
- `tls_insecure`: Skip hostname verification (default: False)

#### QoS and Reliability
- `default_qos`: Default QoS level (0, 1, 2) (default: 1)
- `max_inflight_messages`: Max concurrent messages (default: 20)
- `message_retry_set`: Enable message retry (default: True)

#### Performance
- `enable_compression`: Auto-compress large messages (default: True)
- `compression_level`: zlib compression level 1-9 (default: 6)
- `keepalive`: Keepalive interval in seconds (default: 60)
- `reconnect_on_failure`: Auto-reconnect on failure (default: True)

### Environment Variables
```bash
export MQTT_BROKER=mqtt.example.com
export MQTT_PORT=1883
export MQTT_USERNAME=user
export MQTT_PASSWORD=pass
export MQTT_USE_TLS=true
```

## Advanced Features

### Message Compression
Messages larger than 1024 bytes are automatically compressed:
```python
# Force compression
await mqtt.publish(topic, data, compress=True)

# Disable compression
await mqtt.publish(topic, data, compress=False)

# Auto-compress based on size (default)
await mqtt.publish(topic, data)
```

### Topic Pattern Matching
```python
# Single-level wildcard
await mqtt.subscribe("chatterpi/eyes/+", handler)

# Multi-level wildcard
await mqtt.subscribe("chatterpi/#", handler)

# Combined wildcards
await mqtt.subscribe("chatterpi/+/status", handler)
```

### Custom Message Handlers
```python
class CustomHandler:
    async def handle_control(self, message: MQTTMessage):
        data = message.to_json()
        # Process control command

    async def handle_telemetry(self, message: MQTTMessage):
        data = message.to_json()
        # Process telemetry

handler = CustomHandler()
await mqtt.subscribe("chatterpi/eyes/control", handler.handle_control)
await mqtt.subscribe("chatterpi/eyes/telemetry", handler.handle_telemetry)
```

### Statistics and Monitoring
```python
# Get current statistics
stats = mqtt.get_statistics()
print(f"Messages sent: {stats['messages']['sent']}")
print(f"Messages received: {stats['messages']['received']}")
print(f"Connection state: {stats['state']}")
print(f"Compression ratio: {stats['data']['compression_ratio']}")

# Enable automatic telemetry publishing
config = MQTTConfig(
    enable_metrics=True,
    metrics_interval=60.0  # Publish every 60 seconds
)
```

## Testing

### Unit Tests
```bash
# Run all tests
pytest test_mqtt_controller.py

# Run with coverage
pytest test_mqtt_controller.py --cov=mqtt_controller

# Run specific test
pytest test_mqtt_controller.py::TestMQTTController::test_connect_success
```

### Integration Tests
Requires a running MQTT broker:
```bash
# Start local broker (mosquitto)
mosquitto -c /etc/mosquitto/mosquitto.conf

# Run integration tests
pytest test_mqtt_controller.py -m integration
```

### Manual Testing
```bash
# Run example client
python mqtt_client_example.py localhost

# Monitor with mosquitto_sub
mosquitto_sub -h localhost -t "chatterpi/#" -v

# Send test messages
mosquitto_pub -h localhost -t "chatterpi/eyes/control" -m '{"command":"move","x":50,"y":50}'
```

## Troubleshooting

### Connection Issues
```python
# Enable debug logging
config = MQTTConfig(debug_mode=True)

# Check connection state
if mqtt._state == ConnectionState.ERROR:
    print(f"Connection errors: {mqtt.stats.connection_errors}")
```

### Message Not Received
```python
# Verify subscription
print(f"Active subscriptions: {mqtt._subscriptions}")

# Check topic matching
mqtt._topic_matches("chatterpi/eyes/control", "chatterpi/eyes/+")  # True
```

### High Latency
```python
# Monitor performance
stats = mqtt.get_statistics()
if stats['performance']['latency']['avg_ms'] > 100:
    # Reduce message frequency or size
    # Enable compression
    # Check network conditions
```

## Performance Optimization

### Batch Operations
```python
# Publish multiple messages efficiently
messages = [
    ("chatterpi/eyes/control", {"x": 10, "y": 10}),
    ("chatterpi/eyes/emotion", {"emotion": "happy"}),
    ("chatterpi/eyes/animation", {"animation": "blink"})
]

for topic, payload in messages:
    await mqtt.publish(topic, payload, qos=0)  # Use QoS 0 for speed
```

### Resource Management
```python
# Limit concurrent operations
config = MQTTConfig(
    max_inflight_messages=10,  # Reduce memory usage
    enable_compression=True,    # Reduce bandwidth
    enable_metrics=False       # Reduce overhead
)
```

### Connection Pooling
```python
# Share controller across application
_mqtt_controller = None

async def get_mqtt_controller():
    global _mqtt_controller
    if not _mqtt_controller:
        _mqtt_controller = await create_mqtt_controller()
        await _mqtt_controller.connect()
    return _mqtt_controller
```

## Security Best Practices

1. **Always use TLS in production**
2. **Use strong authentication** (username/password or certificates)
3. **Implement ACLs** on the broker for topic permissions
4. **Validate message payloads** before processing
5. **Use unique client IDs** to prevent session hijacking
6. **Monitor for anomalies** in message patterns
7. **Implement rate limiting** for command topics

## Architecture

### Component Diagram
```
┌─────────────────┐
│   Application   │
└────────┬────────┘
         │
┌────────▼────────┐
│ MQTT Controller │
├─────────────────┤
│ - Connection    │
│ - Subscriptions │
│ - Publishing    │
│ - Compression   │
│ - Statistics    │
└────────┬────────┘
         │
    ┌────▼────┐
    │  Broker │
    └─────────┘
```

### Message Flow
```
Application → MQTT Controller → Compress → Publish → Broker
                                                        ↓
Application ← Event Bus ← Bridge ← Decompress ← Subscribe
```

## License

Part of the ChatterPi project. See main project LICENSE for details.