# System Architecture

## Overview

ChatterPi AI is built on a modern event-driven architecture that coordinates multiple subsystems to create lifelike animatronic behaviors. The system uses asynchronous processing, real-time sensor fusion, and AI-driven decision making to provide natural, responsive interactions.

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────┐
│                          ChatterPi AI System                         │
├─────────────────────────────────────────────────────────────────────┤
│                                                                       │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐              │
│  │   Web UI     │  │  REST API    │  │  WebSocket   │              │
│  │  (FastAPI)   │  │  (Control)   │  │  (Realtime)  │              │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘              │
│         │                  │                  │                      │
│  ┌──────┴──────────────────┴──────────────────┴──────┐              │
│  │            Orchestrator V2 (Main Controller)       │              │
│  │  - Event Bus Coordination                          │              │
│  │  - State Management                                │              │
│  │  - Behavior Generation                             │              │
│  └──────┬──────────────────────────────────┬──────────┘             │
│         │                                  │                         │
│  ┌──────┴──────┐                    ┌──────┴──────┐                │
│  │   System    │                    │   Event     │                │
│  │ Integrator  │◄───────────────────┤    Bus      │                │
│  └──────┬──────┘                    └──────┬──────┘                │
│         │                                  │                         │
│  ┌──────┼──────────────────────────────────┼──────┐                │
│  │      │         Subsystem Layer          │      │                │
│  │  ┌───┴───┐  ┌─────────┐  ┌──────────┐ ┌┴────┐ │                │
│  │  │Vision │  │  Audio  │  │  OpenAI  │ │Servo│ │                │
│  │  │System │  │ Manager │  │ Realtime │ │Ctrl │ │                │
│  │  └───┬───┘  └────┬────┘  └────┬─────┘ └──┬──┘ │                │
│  └──────┼───────────┼─────────────┼──────────┼────┘                │
│         │           │             │          │                      │
│  ┌──────┼───────────┼─────────────┼──────────┼────┐                │
│  │      │      Hardware Layer     │          │    │                │
│  │  ┌───┴───┐  ┌────┴────┐  ┌────┴────┐ ┌───┴──┐ │                │
│  │  │Camera │  │  Mic &   │  │Network │ │Servos│ │                │
│  │  │ (USB) │  │ Speaker  │  │  (API)  │ │(I2C) │ │                │
│  │  └───────┘  └─────────┘  └─────────┘ └──────┘ │                │
│  └──────────────────────────────────────────────────┘               │
│                                                                      │
└──────────────────────────────────────────────────────────────────────┘
```

## Core Components

### 1. Orchestrator V2
The main controller that coordinates all subsystems:
- **Event-driven architecture** - Pub/sub messaging between components
- **State management** - Tracks system, conversation, and interaction states
- **Behavior generation** - Creates natural movements and responses
- **Priority management** - Handles attention and resource allocation

**Key Files:**
- `chatterpi_ai/core/orchestrator_v2.py`
- `chatterpi_ai/core/orchestrator.py` (legacy)

### 2. System Integrator
Manages subsystem coordination and behavior:
- **Attention system** - Prioritizes targets based on proximity and engagement
- **Behavior modes** - Idle, tracking, engaging, performing
- **Multi-sensor fusion** - Combines vision, audio, and sensor inputs
- **Health monitoring** - Tracks system performance and issues

**Key Files:**
- `chatterpi_ai/core/system_integration.py`

### 3. Event Bus
Central communication system for all components:
- **Asynchronous messaging** - Non-blocking event distribution
- **Priority queuing** - Ensures critical events are processed first
- **Event categories** - System, interaction, sensor, animation, audio
- **Message routing** - Intelligent dispatch to subscribers

**Key Files:**
- `chatterpi_ai/eyes/core/events/bus.py`
- `chatterpi_ai/eyes/core/events/messages.py`

### 4. Vision System
Computer vision pipeline for detection and tracking:
- **Face detection** - YuNet, MediaPipe, or DLIB models
- **Multi-face tracking** - Maintains identity across frames
- **Age estimation** - For appropriate interactions
- **Costume recognition** - Contextual response generation
- **Depth sensing** - Intel RealSense 3D positioning

**Key Files:**
- `chatterpi_ai/vision/detector.py`
- `chatterpi_ai/vision/tracker.py`

### 5. Audio Manager
Handles all audio input/output:
- **Voice Activity Detection** (VAD) - Efficient listening
- **Noise reduction** - Environmental noise filtering
- **Echo cancellation** - Prevents feedback loops
- **Audio streaming** - Real-time processing
- **Response caching** - Stores common phrases

**Key Files:**
- `chatterpi_ai/audio/manager.py`
- `chatterpi_ai/audio/processor.py`

### 6. OpenAI Integration
Manages AI-powered interactions:
- **Realtime API** - WebSocket connection for <100ms latency
- **Context management** - Maintains conversation history
- **Vision integration** - Describes what the system sees
- **Personality modes** - Adaptive response generation
- **Cost optimization** - Caching and wake word detection

**Key Files:**
- `chatterpi_ai/api/openai_client.py`
- `chatterpi_ai/api/realtime_handler.py`

### 7. Servo Controller
Physical animation control:
- **PCA9685 driver** - 16-channel PWM control
- **Smooth movements** - Interpolation and easing
- **Speech sync** - Audio amplitude to jaw mapping
- **Head tracking** - Pan/tilt servo coordination
- **Safety limits** - Prevents over-rotation

**Key Files:**
- `chatterpi_ai/hardware/servo_controller.py`
- `chatterpi_ai/hardware/servo_manager.py`

### 8. Eyes Integration
OLED display animations:
- **Expression system** - Happy, sad, angry, surprised
- **Gaze tracking** - Follows detected faces
- **Blink patterns** - Natural eye movements
- **Emotional mapping** - Syncs with AI emotions

**Key Files:**
- `chatterpi_ai/eyes/integration.py`
- `chatterpi_ai/eyes/animations.py`

## Data Flow

### Interaction Flow
1. **Detection**: PIR sensor or timer triggers activation
2. **Vision**: Camera captures and analyzes scene
3. **Context**: System builds scene understanding
4. **AI Processing**: OpenAI generates contextual response
5. **Animation**: Servos and displays execute movements
6. **Audio Output**: Text-to-speech plays response
7. **Feedback**: System monitors visitor reactions

### Event Flow
```
Sensor Input → Event Bus → Orchestrator → Subsystems → Hardware
     ↑                           ↓
     └───── Feedback Loop ←──────┘
```

## Communication Protocols

### Internal Communication
- **Event Bus**: Async pub/sub for component messaging
- **Shared Memory**: High-speed data exchange
- **Queues**: Task distribution and buffering

### External Protocols

#### UDP (Port 5005)
Animatronics Studio integration:
```
Command: POS:<track>:<position>:<speed>
Example: POS:1:500:100
```

#### MQTT
IoT device coordination:
```
Topics:
- chatterpi/status
- chatterpi/command
- chatterpi/telemetry
```

#### WebSocket
Real-time web updates:
```
Events:
- connection
- state_update
- vision_frame
- audio_level
```

#### REST API
System control and monitoring:
```
Endpoints:
- GET /api/status
- POST /api/trigger
- GET /api/config
- PUT /api/servo/calibrate
```

## State Management

### System States
```python
class OrchestratorState(Enum):
    INITIALIZING = "initializing"
    READY = "ready"
    ACTIVE = "active"
    INTERACTING = "interacting"
    ERROR = "error"
    SHUTTING_DOWN = "shutting_down"
```

### Conversation States
```python
class ConversationState(Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    WAITING = "waiting"
```

### Behavior Modes
```python
class BehaviorMode(Enum):
    IDLE = "idle"
    SCANNING = "scanning"
    TRACKING = "tracking"
    ENGAGING = "engaging"
    PERFORMING = "performing"
```

## Performance Considerations

### Optimization Strategies
1. **Async Processing**: Non-blocking I/O for all operations
2. **Resource Pooling**: Reuse connections and buffers
3. **Lazy Loading**: Load models only when needed
4. **Caching**: Store frequently used responses
5. **Batching**: Group similar operations

### Resource Management
- **CPU**: Thread pool for parallel processing
- **GPU**: CUDA acceleration for vision (Jetson)
- **Memory**: Circular buffers for streaming data
- **Network**: Connection pooling for API calls

### Bottlenecks & Solutions
| Bottleneck | Solution |
|------------|----------|
| Vision processing | GPU acceleration, frame skipping |
| API latency | Response caching, local wake words |
| Servo jitter | Movement smoothing, interpolation |
| Memory usage | Garbage collection, buffer limits |

## Security

### Safety Features
- **Emergency Stop**: Hardware and software kill switches
- **Movement Limits**: Prevents servo damage
- **Temperature Monitoring**: Thermal throttling
- **Watchdog Timer**: Auto-restart on hang

### Privacy
- **No Storage Mode**: Disables all recording
- **Data Anonymization**: Removes PII from logs
- **Secure Communication**: TLS for API calls
- **Access Control**: Authentication for web UI

## Deployment Architectures

### Standalone Mode
Single device running all components:
```
Raspberry Pi/Jetson → All Components → Direct Hardware Control
```

### Distributed Mode
Multiple devices for scalability:
```
Edge Device (Pi) → Network → Compute Server (Jetson/Cloud)
     ↓                              ↓
Hardware Control              AI Processing
```

### Cloud Hybrid
Local control with cloud AI:
```
Local Device → WebSocket → Cloud Services (OpenAI)
     ↓                           ↓
Hardware                   AI Processing
```

## Extension Points

### Plugin System
Add custom functionality:
- **Behavior plugins**: Custom animation patterns
- **Sensor plugins**: Additional input devices
- **Effect plugins**: LED, smoke, sound effects
- **Integration plugins**: Home automation

### API Webhooks
External system notifications:
- `on_interaction_start`
- `on_visitor_detected`
- `on_error`
- `on_shutdown`

## Development Guidelines

### Code Organization
```
chatterpi_ai/
├── core/          # Core system components
├── hardware/      # Hardware interfaces
├── vision/        # Computer vision
├── audio/         # Audio processing
├── api/           # External APIs
├── web/           # Web interface
└── config/        # Configuration
```

### Design Patterns
- **Observer Pattern**: Event bus subscriptions
- **Strategy Pattern**: Swappable behavior modes
- **Factory Pattern**: Component creation
- **Singleton Pattern**: System integrator

### Testing Strategy
- **Unit Tests**: Component isolation
- **Integration Tests**: Subsystem interaction
- **System Tests**: End-to-end scenarios
- **Hardware-in-Loop**: Real device testing

---

For implementation details, see the [API Reference](API_REFERENCE.md) and source code documentation.