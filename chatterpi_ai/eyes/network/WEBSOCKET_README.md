# ChatterPi Eyes WebSocket API

Real-time bidirectional communication system for controlling ChatterPi animatronic eyes through WebSocket connections.

## Features

### Core Capabilities
- **FastAPI/Starlette Integration**: Modern async Python web framework
- **Multiple Client Support**: Handle up to 100 concurrent connections
- **Room/Channel System**: Group clients for targeted messaging
- **Binary & Text Messages**: Support for both JSON and binary protocols
- **Heartbeat/Ping-Pong**: Automatic connection health monitoring

### Security & Performance
- **JWT Authentication**: Secure token-based authentication
- **Rate Limiting**: Token bucket algorithm (10 msg/s default)
- **Message Compression**: Gzip compression for messages >1KB
- **CORS Support**: Cross-origin resource sharing enabled

### Real-time Features
- **Live Eye Position Streaming**: 10-60Hz telemetry updates
- **Telemetry Dashboard**: Real-time metrics and status
- **Debug Console**: Live debug output streaming
- **Hot Configuration Reload**: Update settings without restart

## Quick Start

### Installation

```bash
# Install required packages
pip install fastapi uvicorn websockets pyjwt

# Optional: For compression support
pip install gzip
```

### Basic Usage

```python
# Run the example server
python websocket_example.py

# With authentication enabled
python websocket_example.py --auth

# Custom port
python websocket_example.py --port 8080
```

### Web Client

Open the provided web client in your browser:
```
http://localhost:8000/web_client.html
```

## API Reference

### WebSocket Endpoint

**URL**: `ws://localhost:8000/ws`

### Message Protocol (JSON-RPC 2.0)

#### Request Format
```json
{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "method_name",
    "params": {
        "param1": "value1"
    },
    "type": "request"
}
```

#### Response Format
```json
{
    "jsonrpc": "2.0",
    "id": 1,
    "result": {
        "success": true,
        "data": "response_data"
    },
    "type": "response"
}
```

#### Error Format
```json
{
    "jsonrpc": "2.0",
    "id": 1,
    "error": {
        "code": -32601,
        "message": "Method not found"
    },
    "type": "error"
}
```

### Available Methods

#### Emotion Control

**set_emotion**
```json
{
    "method": "set_emotion",
    "params": {
        "emotion": "HAPPY",
        "intensity": 0.8
    }
}
```

Available emotions:
- NEUTRAL
- HAPPY
- SAD
- ANGRY
- SURPRISED
- SLEEPY
- CURIOUS
- CONFUSED
- LOVE
- FEAR

#### Animation Control

**trigger_animation**
```json
{
    "method": "trigger_animation",
    "params": {
        "animation": "blink"
    }
}
```

Available animations:
- `blink`: Blink both eyes
- `wink`: Wink one eye (`side`: "left" or "right")
- `look`: Look at position (`x`, `y`: -1.0 to 1.0)
- `scan`: Scan the environment
- `track`: Track a target (`target_id`)

#### System Status

**get_status**
```json
{
    "method": "get_status",
    "params": {}
}
```

Response:
```json
{
    "connected_clients": 5,
    "rooms": {
        "global": 5,
        "debug": 2
    },
    "animator_running": true,
    "event_bus_metrics": {
        "events_published": 1234,
        "events_processed": 1230,
        "events_per_second": 15.5
    }
}
```

#### Telemetry Streaming

**set_telemetry_rate**
```json
{
    "method": "set_telemetry_rate",
    "params": {
        "rate": 30
    }
}
```

Telemetry updates (automatic):
```json
{
    "type": "telemetry",
    "method": "telemetry_update",
    "params": {
        "timestamp": "2024-01-01T12:00:00",
        "left_eye": {
            "position": {"x": 0.1, "y": -0.2},
            "pupil_dilation": 0.5,
            "lid_position": {
                "upper": 1.0,
                "lower": 1.0
            }
        },
        "right_eye": {
            "position": {"x": 0.1, "y": -0.2},
            "pupil_dilation": 0.5,
            "lid_position": {
                "upper": 1.0,
                "lower": 1.0
            }
        },
        "emotion": {
            "state": "HAPPY",
            "intensity": 0.8
        }
    }
}
```

#### Room Management

**join_room**
```json
{
    "method": "join_room",
    "params": {
        "room": "debug"
    }
}
```

**leave_room**
```json
{
    "method": "leave_room",
    "params": {
        "room": "debug"
    }
}
```

**send_to_room**
```json
{
    "method": "send_to_room",
    "params": {
        "room": "global",
        "message": "Hello everyone!"
    }
}
```

### Batch Operations

Send multiple requests in a single message:
```json
{
    "type": "batch",
    "params": [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "set_emotion",
            "params": {"emotion": "HAPPY", "intensity": 0.9}
        },
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "trigger_animation",
            "params": {"animation": "blink"}
        }
    ]
}
```

### Authentication

#### Get Token (REST)
```bash
curl -X POST http://localhost:8000/api/auth/token \
  -H "Content-Type: application/json" \
  -d '{"user": "username"}'
```

#### Authenticate WebSocket
```json
{
    "method": "auth",
    "params": {
        "token": "eyJ0eXAiOiJKV1..."
    }
}
```

## REST API Endpoints

### Status Endpoint
```
GET /api/status
```

### Emotions List
```
GET /api/emotions
```

### Animations List
```
GET /api/animations
```

### Server-Sent Events
```
GET /stream
```

Fallback for browsers that don't support WebSocket. Provides one-way telemetry streaming.

## Binary Protocol

For video streaming or high-frequency telemetry, use the binary protocol:

1. **Message Header** (8 bytes)
   - Magic number: 0x4348 (2 bytes)
   - Version: 0x01 (1 byte)
   - Message type (1 byte)
   - Payload length (4 bytes, little-endian)

2. **Message Types**
   - 0x01: Telemetry data
   - 0x02: Video frame
   - 0x03: Audio sample
   - 0x10: Control command

3. **Compression**
   - Messages >1KB are automatically gzipped
   - Check first two bytes for gzip magic (0x1f8b)

## JavaScript Client Example

```javascript
// Connect to WebSocket
const ws = new WebSocket('ws://localhost:8000/ws');
let requestId = 0;

// Send request
function sendRequest(method, params = {}) {
    const message = {
        jsonrpc: '2.0',
        id: ++requestId,
        method: method,
        params: params,
        type: 'request'
    };
    ws.send(JSON.stringify(message));
}

// Handle messages
ws.onmessage = (event) => {
    const message = JSON.parse(event.data);

    if (message.type === 'notification' && message.method === 'welcome') {
        console.log('Connected as:', message.params.client_id);

        // Set emotion
        sendRequest('set_emotion', {
            emotion: 'HAPPY',
            intensity: 0.8
        });

        // Start telemetry
        sendRequest('set_telemetry_rate', {
            rate: 30
        });
    } else if (message.type === 'telemetry') {
        // Handle telemetry update
        updateEyePosition(message.params);
    }
};
```

## Python Client Example

```python
import asyncio
import json
import websockets

async def client():
    async with websockets.connect('ws://localhost:8000/ws') as websocket:
        # Wait for welcome
        welcome = await websocket.recv()
        data = json.loads(welcome)
        print(f"Connected as: {data['params']['client_id']}")

        # Set emotion
        await websocket.send(json.dumps({
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'set_emotion',
            'params': {
                'emotion': 'HAPPY',
                'intensity': 0.8
            }
        }))

        # Listen for messages
        async for message in websocket:
            data = json.loads(message)
            if data.get('type') == 'telemetry':
                print(f"Eye position: {data['params']}")

asyncio.run(client())
```

## Configuration

### Server Configuration

```python
from websocket_server import WebSocketServer

server = WebSocketServer(
    event_bus=event_bus,
    animator=animator,
    enable_auth=True,
    enable_compression=True,
    max_clients=100,
    rate_limit=10.0,  # messages per second
    rate_burst=20.0   # burst capacity
)
```

### Environment Variables

```bash
# JWT Configuration
JWT_SECRET=your-secret-key-change-this
JWT_ALGORITHM=HS256
JWT_EXPIRATION_HOURS=24

# Server Settings
WS_MAX_CLIENTS=100
WS_RATE_LIMIT=10
WS_COMPRESSION=true
```

## Performance Optimization

### Connection Pooling
- Reuse WebSocket connections
- Implement reconnection with exponential backoff
- Use connection heartbeat to detect stale connections

### Message Batching
- Group multiple operations in batch requests
- Use binary protocol for high-frequency data
- Enable compression for large payloads

### Rate Limiting
- Default: 10 messages/second sustained
- Burst: 20 messages capacity
- Per-client token bucket algorithm

### Telemetry Optimization
- Adjust rate based on network conditions
- Use delta encoding for position updates
- Implement client-side interpolation

## Troubleshooting

### Connection Issues
- Check firewall settings for port 8000
- Verify CORS headers for cross-origin requests
- Enable debug logging: `--log-level DEBUG`

### Authentication Errors
- Verify JWT secret matches between server and client
- Check token expiration time
- Ensure auth is enabled: `--auth` flag

### Performance Problems
- Reduce telemetry rate for slower connections
- Enable compression for large messages
- Monitor rate limit violations in console

### Debug Mode
```bash
# Enable debug logging
python websocket_example.py --log-level DEBUG

# Join debug room for extra telemetry
{
    "method": "join_room",
    "params": {"room": "debug"}
}
```

## Security Considerations

1. **Production Deployment**
   - Use proper JWT secret (not default)
   - Enable HTTPS/WSS with SSL certificates
   - Configure CORS for specific origins
   - Implement user access control

2. **Rate Limiting**
   - Adjust limits based on use case
   - Implement IP-based rate limiting
   - Add DDoS protection at network level

3. **Input Validation**
   - Validate all incoming parameters
   - Sanitize room names and messages
   - Limit message size (default 1MB)

## Integration with ChatterPi

The WebSocket server integrates with:
- **Event Bus**: Publishes and subscribes to eye events
- **Procedural Animator**: Controls eye animations and emotions
- **MQTT/UDP Controllers**: Can bridge to other protocols

Example integration:
```python
from core.events.bus import EventBus
from animation.procedural import ProceduralAnimator

# Create components
event_bus = EventBus()
animator = ProceduralAnimator()

# Create WebSocket server
app = create_app(
    event_bus=event_bus,
    animator=animator
)
```

## License

Part of the ChatterPi project. See main project LICENSE for details.