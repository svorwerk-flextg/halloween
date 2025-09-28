# API Reference

This document provides comprehensive documentation for all APIs, protocols, and interfaces used in ChatterPi AI.

## Table of Contents
- [REST API](#rest-api)
- [WebSocket API](#websocket-api)
- [UDP Protocol](#udp-protocol)
- [MQTT Interface](#mqtt-interface)
- [Python API](#python-api)
- [Event Bus](#event-bus)

## REST API

Base URL: `http://your-device-ip:8000/api`

### Authentication
```http
Authorization: Bearer <token>
```

### Endpoints

#### System Status
```http
GET /api/status
```

**Response:**
```json
{
  "state": "ready",
  "uptime": 3600,
  "version": "2.0.0",
  "platform": "jetson",
  "health": {
    "cpu_percent": 45.2,
    "memory_percent": 62.1,
    "temperature_celsius": 42.5,
    "fps": 28.5
  },
  "subsystems": {
    "vision": "active",
    "audio": "active",
    "servos": "active",
    "openai": "connected"
  }
}
```

#### Trigger Interaction
```http
POST /api/trigger
```

**Request:**
```json
{
  "type": "manual",
  "source": "api",
  "metadata": {
    "user_id": "operator1",
    "reason": "demonstration"
  }
}
```

**Response:**
```json
{
  "success": true,
  "interaction_id": "int_123456",
  "state": "interacting"
}
```

#### Configuration

##### Get Configuration
```http
GET /api/config
```

**Response:**
```json
{
  "openai": {
    "model": "gpt-4-turbo-preview",
    "temperature": 0.8,
    "max_tokens": 150
  },
  "hardware": {
    "platform": "jetson",
    "gpio_mode": "BCM"
  },
  "vision": {
    "resolution_width": 1280,
    "resolution_height": 720,
    "fps": 30
  }
}
```

##### Update Configuration
```http
PUT /api/config
```

**Request:**
```json
{
  "openai": {
    "temperature": 0.9
  },
  "vision": {
    "fps": 25
  }
}
```

#### Servo Control

##### Get Servo Positions
```http
GET /api/servos
```

**Response:**
```json
{
  "jaw": {
    "channel": 0,
    "position": 45.0,
    "min_angle": 0,
    "max_angle": 90
  },
  "pan": {
    "channel": 1,
    "position": 90.0,
    "min_angle": 45,
    "max_angle": 135
  },
  "tilt": {
    "channel": 2,
    "position": 90.0,
    "min_angle": 60,
    "max_angle": 120
  }
}
```

##### Set Servo Position
```http
POST /api/servos/move
```

**Request:**
```json
{
  "servo": "pan",
  "position": 100.0,
  "speed": 0.5,
  "smooth": true
}
```

##### Calibrate Servo
```http
POST /api/servos/calibrate
```

**Request:**
```json
{
  "servo": "jaw",
  "min_angle": 0,
  "max_angle": 45,
  "min_pulse": 150,
  "max_pulse": 600
}
```

#### Vision System

##### Get Current Frame
```http
GET /api/vision/frame
```

**Response:** JPEG image with detection overlays

##### Get Detections
```http
GET /api/vision/detections
```

**Response:**
```json
{
  "timestamp": "2024-01-15T10:30:45Z",
  "faces": [
    {
      "id": "face_001",
      "bbox": [100, 150, 200, 250],
      "confidence": 0.92,
      "age_estimate": "child",
      "emotion": "happy",
      "distance_meters": 1.5
    }
  ],
  "people_count": 3,
  "interaction_mode": "small_group"
}
```

#### Audio System

##### Get Audio Levels
```http
GET /api/audio/levels
```

**Response:**
```json
{
  "input_level": 0.45,
  "output_level": 0.75,
  "vad_active": false,
  "noise_level": 0.12
}
```

##### Play Sound
```http
POST /api/audio/play
```

**Request:**
```json
{
  "file": "welcome.wav",
  "volume": 0.8,
  "wait": true
}
```

#### Conversation

##### Send Message
```http
POST /api/conversation/message
```

**Request:**
```json
{
  "text": "Hello, nice costume!",
  "context": {
    "costume_detected": "vampire",
    "age_group": "child"
  }
}
```

**Response:**
```json
{
  "response": "Oh my! A vampire! Are you here to trick-or-treat?",
  "emotion": "surprised",
  "animation": "excited_greeting"
}
```

##### Get History
```http
GET /api/conversation/history?limit=10
```

**Response:**
```json
{
  "conversations": [
    {
      "id": "conv_123",
      "timestamp": "2024-01-15T10:30:00Z",
      "turns": [
        {
          "role": "visitor",
          "text": "Trick or treat!",
          "timestamp": "2024-01-15T10:30:00Z"
        },
        {
          "role": "assistant",
          "text": "Happy Halloween! What a great costume!",
          "timestamp": "2024-01-15T10:30:02Z"
        }
      ]
    }
  ]
}
```

## WebSocket API

Endpoint: `ws://your-device-ip:8000/ws`

### Connection
```javascript
const ws = new WebSocket('ws://192.168.1.100:8000/ws');

ws.onopen = () => {
  console.log('Connected to ChatterPi');

  // Subscribe to events
  ws.send(JSON.stringify({
    type: 'subscribe',
    events: ['state_change', 'detection', 'audio_level']
  }));
};
```

### Message Types

#### State Change
```json
{
  "type": "state_change",
  "data": {
    "previous": "ready",
    "current": "interacting",
    "timestamp": "2024-01-15T10:30:45Z"
  }
}
```

#### Detection Event
```json
{
  "type": "detection",
  "data": {
    "faces_detected": 2,
    "closest_distance": 1.2,
    "attention_target": {
      "id": "face_001",
      "position": [0.3, 0.5]
    }
  }
}
```

#### Audio Level
```json
{
  "type": "audio_level",
  "data": {
    "input": 0.65,
    "output": 0.80,
    "speaking": true
  }
}
```

#### Error Event
```json
{
  "type": "error",
  "data": {
    "code": "SERVO_ERROR",
    "message": "Servo communication failed",
    "severity": "warning"
  }
}
```

### Commands

#### Emergency Stop
```json
{
  "type": "command",
  "action": "emergency_stop"
}
```

#### Set Mode
```json
{
  "type": "command",
  "action": "set_mode",
  "data": {
    "personality": "scary",
    "interaction": "crowd"
  }
}
```

## UDP Protocol

Port: 5005

### Animatronics Studio Integration

#### Position Command
```
POS:<track>:<position>:<speed>
```

**Parameters:**
- `track`: Track number (1-16)
- `position`: Position value (0-1000)
- `speed`: Movement speed (0-255)

**Example:**
```
POS:1:500:100    # Move track 1 to center at medium speed
```

#### Multi-Track Command
```
MULTI:<track1>:<pos1>:<track2>:<pos2>:...:<speed>
```

**Example:**
```
MULTI:1:300:2:700:3:500:150    # Move 3 tracks simultaneously
```

#### Status Query
```
STATUS
```

**Response:**
```
OK:TRACK1=300:TRACK2=700:TRACK3=500
```

### Custom UDP Commands

#### Eye Expression
```
EYES:<expression>:<duration_ms>
```

**Expressions:** happy, sad, angry, surprised, wink, blink

**Example:**
```
EYES:happy:2000    # Happy eyes for 2 seconds
```

#### LED Control
```
LED:<pattern>:<color>:<speed>
```

**Patterns:** solid, pulse, rainbow, chase

**Example:**
```
LED:pulse:FF0000:50    # Pulse red at medium speed
```

## MQTT Interface

Broker: `mqtt://your-device-ip:1883`

### Topics

#### Status Publishing
```
Topic: chatterpi/status
Payload: {
  "online": true,
  "state": "ready",
  "timestamp": "2024-01-15T10:30:45Z"
}
```

#### Command Subscription
```
Topic: chatterpi/command
Payload: {
  "action": "trigger",
  "params": {
    "delay": 5000
  }
}
```

#### Telemetry Stream
```
Topic: chatterpi/telemetry
Payload: {
  "cpu": 45.2,
  "memory": 512,
  "temperature": 42.5,
  "fps": 28.5,
  "detections": 2,
  "timestamp": "2024-01-15T10:30:45Z"
}
```

#### Event Notifications
```
Topic: chatterpi/events
Payload: {
  "event": "visitor_detected",
  "data": {
    "count": 3,
    "age_group": "mixed",
    "closest_distance": 1.5
  }
}
```

### Home Assistant Integration
```yaml
# configuration.yaml
mqtt:
  sensor:
    - name: "ChatterPi Status"
      state_topic: "chatterpi/status"
      value_template: "{{ value_json.state }}"

    - name: "ChatterPi CPU"
      state_topic: "chatterpi/telemetry"
      value_template: "{{ value_json.cpu }}"
      unit_of_measurement: "%"

  switch:
    - name: "ChatterPi Trigger"
      command_topic: "chatterpi/command"
      payload_on: '{"action":"trigger"}'
      payload_off: '{"action":"stop"}'
```

## Python API

### Basic Usage

```python
from chatterpi_ai import ChatterPi
from chatterpi_ai.config import Settings

# Initialize with custom settings
settings = Settings(
    openai_api_key="your-key",
    hardware_platform="jetson"
)

chatter = ChatterPi(settings)

# Start the system
await chatter.start()

# Trigger interaction
await chatter.trigger_interaction()

# Get status
status = chatter.get_status()
print(f"State: {status.state}")

# Move servo
await chatter.servos.move("pan", 90, speed=0.5)

# Stop the system
await chatter.stop()
```

### Event Handling

```python
from chatterpi_ai.events import EventBus, EventHandler

# Create event handler
class MyHandler(EventHandler):
    async def on_visitor_detected(self, event):
        print(f"Visitors detected: {event.data['count']}")

    async def on_conversation_started(self, event):
        print("Starting conversation!")

# Register handler
bus = EventBus()
handler = MyHandler()
bus.subscribe("visitor_detected", handler.on_visitor_detected)
bus.subscribe("conversation_started", handler.on_conversation_started)
```

### Custom Behaviors

```python
from chatterpi_ai.behaviors import Behavior, BehaviorManager

class SpookyBehavior(Behavior):
    """Custom spooky behavior for Halloween."""

    async def execute(self, context):
        # Dim lights
        await self.leds.set_brightness(0.3)

        # Creepy voice
        await self.audio.set_pitch_shift(-2)

        # Slow movements
        await self.servos.set_speed_multiplier(0.5)

        # Spooky greeting
        await self.speak("Welcome to my haunted lair...")

# Register behavior
manager = BehaviorManager()
manager.register("spooky", SpookyBehavior())
```

### Vision Processing

```python
from chatterpi_ai.vision import VisionSystem

vision = VisionSystem()

# Start processing
await vision.start()

# Get current detections
detections = vision.get_detections()
for face in detections.faces:
    print(f"Face at {face.position}, age: {face.age_estimate}")

# Add custom processor
def costume_detector(frame):
    # Custom costume detection logic
    return detected_costumes

vision.add_processor(costume_detector)
```

## Event Bus

### Event Categories

```python
class EventCategory(Enum):
    SYSTEM = "system"
    INTERACTION = "interaction"
    SENSOR = "sensor"
    ANIMATION = "animation"
    AUDIO = "audio"
    ERROR = "error"
```

### Event Priority

```python
class EventPriority(Enum):
    CRITICAL = 0
    HIGH = 1
    MEDIUM = 2
    LOW = 3
```

### Publishing Events

```python
from chatterpi_ai.events import EventBus, EventMessage

bus = EventBus()

# Publish event
event = EventMessage(
    category=EventCategory.INTERACTION,
    type="visitor_detected",
    priority=EventPriority.HIGH,
    data={
        "count": 3,
        "ages": ["child", "child", "adult"],
        "timestamp": datetime.now()
    }
)

await bus.publish(event)
```

### Subscribing to Events

```python
# Function subscription
async def on_visitor(event):
    print(f"Visitors: {event.data['count']}")

bus.subscribe("visitor_detected", on_visitor)

# Pattern subscription
bus.subscribe_pattern("audio.*", on_audio_event)

# Category subscription
bus.subscribe_category(EventCategory.ERROR, on_error)
```

## Error Codes

| Code | Description | Severity |
|------|-------------|----------|
| SYS_001 | System initialization failed | Critical |
| SYS_002 | Configuration error | High |
| HW_001 | Servo communication failed | Medium |
| HW_002 | I2C bus error | High |
| HW_003 | GPIO access denied | High |
| VIS_001 | Camera not found | Medium |
| VIS_002 | Face detection failed | Low |
| AUD_001 | Microphone not found | High |
| AUD_002 | Speaker not found | High |
| API_001 | OpenAI connection failed | Medium |
| API_002 | Rate limit exceeded | Low |
| API_003 | Invalid API key | Critical |

## Rate Limits

| Endpoint | Rate Limit | Window |
|----------|------------|--------|
| /api/trigger | 10 requests | 1 minute |
| /api/servos/move | 100 requests | 1 minute |
| /api/vision/frame | 30 requests | 1 second |
| /api/conversation/message | 20 requests | 1 minute |
| WebSocket messages | 100 messages | 1 second |

## SDK Examples

### JavaScript/Node.js
```javascript
const ChatterPi = require('chatterpi-client');

const client = new ChatterPi({
  host: '192.168.1.100',
  port: 8000
});

// Connect
await client.connect();

// Subscribe to events
client.on('visitor_detected', (data) => {
  console.log(`Visitors: ${data.count}`);
});

// Trigger interaction
await client.trigger();

// Move servo
await client.servos.move('pan', 90);
```

### Python Client
```python
from chatterpi_client import ChatterPiClient

client = ChatterPiClient(
    host='192.168.1.100',
    port=8000
)

# Connect
await client.connect()

# Get status
status = await client.get_status()

# Send message
response = await client.send_message("Hello!")
```

### cURL Examples
```bash
# Get status
curl http://192.168.1.100:8000/api/status

# Trigger interaction
curl -X POST http://192.168.1.100:8000/api/trigger \
  -H "Content-Type: application/json" \
  -d '{"type":"manual"}'

# Move servo
curl -X POST http://192.168.1.100:8000/api/servos/move \
  -H "Content-Type: application/json" \
  -d '{"servo":"pan","position":90}'
```

---

For more examples and detailed implementation, see the [examples/](../examples/) directory in the repository.