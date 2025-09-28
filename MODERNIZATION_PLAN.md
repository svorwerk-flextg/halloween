# ChatterPi AI Modernization Plan
## Advanced AI-Driven Animatronic System

### Executive Summary
Transform the legacy ChatterPi animatronic skull from a simple audio-reactive system to a fully AI-driven interactive experience using OpenAI's Realtime API, Intel RealSense depth sensing, and coordinated multi-axis servo control. This plan provides parallel solutions for both Jetson Orin Nano 8GB and Raspberry Pi 5B platforms.

---

## Platform-Specific Solutions

### Option 1: Jetson Orin Nano 8GB Solution

#### Core Components
- **Controller**: NVIDIA Jetson Orin Nano 8GB Super Dev Kit (64 TOPS)
- **Vision**: Intel RealSense D435i (already owned)
- **Servo Control**: PCA9685 16-channel I2C PWM driver (already owned)
- **Audio**: USB audio interface (Behringer U-Phoria UM2 or similar)
- **Power**: 12V 10A power supply with distribution board

#### Additional Components Required
- **Servos**:
  - 2x High-torque digital servos (25-35 kg-cm) for pan/tilt
  - 1x Standard servo (15 kg-cm) for jaw
  - Optional: 2x Micro servos for eye movement
- **Mechanical**:
  - Pan/tilt bracket kit (SPT200 or similar)
  - 50-80lb braided fishing line (replace steel wire)
  - Servo horns and linkage hardware
  - 3D printed mounting adapters (STL files provided)
- **Electrical**:
  - Logic level converter (3.3V ↔ 5V) for I2C
  - JST connectors for servo wiring
  - 5V 5A buck converter for servo power
  - Capacitor bank (1000-4700µF) for servo surge protection
- **Connectivity**:
  - Ethernet cable for stable network connection
  - Optional: WiFi 6 USB adapter for wireless

#### Software Architecture
```
Jetson Orin Nano
├── Docker Container (CUDA-enabled)
│   ├── ChatterPi AI Core
│   │   ├── OpenAI Realtime WebSocket Client
│   │   ├── RealSense Depth Processing (pyrealsense2)
│   │   ├── YOLO Costume Detection (YOLOv8n, TensorRT optimized)
│   │   └── Orchestrator with State Management
│   ├── Hardware Layer
│   │   ├── PCA9685 I2C Control (Adafruit CircuitPython)
│   │   ├── Audio I/O (pyaudio + USB interface)
│   │   └── GPIO for triggers/sensors
│   └── Communication
│       ├── MQTT Client (existing infrastructure)
│       └── UDP Server (existing eye control)
└── System Services
    ├── systemd service for auto-start
    ├── Docker compose for container management
    └── Prometheus metrics (optional)
```

#### Servo Channel Allocation (PCA9685)
```
Channel 0: Jaw servo (15 kg-cm)
Channel 1: Pan servo (25-35 kg-cm)
Channel 2: Tilt servo (25-35 kg-cm)
Channel 3: Left eye X (optional micro)
Channel 4: Left eye Y (optional micro)
Channel 5: Right eye X (optional micro)
Channel 6: Right eye Y (optional micro)
Channel 7-15: Reserved for future expansion
```

---

### Option 2: Raspberry Pi 5B 16GB Solution

#### Core Components
- **Controller**: Raspberry Pi 5B 16GB
- **Vision**: Intel RealSense D435i (already owned)
- **Servo Control**: Keyestudio 16-channel PWM Servo Shield (already owned)
- **Display**: Adafruit Snake Eyes Bonnet with dual 240x240 TFT (already owned)
- **Audio**: USB audio interface or Pi HAT

#### Additional Components Required
- **Servos**: (Same as Jetson solution)
  - 2x High-torque digital servos for pan/tilt
  - 1x Standard servo for jaw
- **Mechanical**: (Same as Jetson solution)
  - Pan/tilt bracket kit
  - Fishing line replacement
  - Mounting hardware
- **Electrical**:
  - 5V 10A power supply for Pi + servos
  - Capacitor bank for servo protection
  - GPIO breakout cable (if using both Bonnet and Shield)
- **Cooling**:
  - Active cooling kit for Pi 5 (required for sustained load)
  - Heatsinks for critical components

#### Software Architecture
```
Raspberry Pi 5B
├── Native Python Environment
│   ├── ChatterPi AI Core
│   │   ├── OpenAI Realtime WebSocket Client
│   │   ├── RealSense Processing
│   │   ├── Edge TPU Acceleration (optional Coral USB)
│   │   └── Orchestrator
│   ├── Hardware Layer
│   │   ├── Keyestudio Shield Control (RPi.GPIO)
│   │   ├── Snake Eyes Bonnet (existing fbx2)
│   │   └── Audio I/O
│   └── Integration
│       ├── Existing eyes.py (modified)
│       ├── Existing mouth.py (enhanced)
│       └── MQTT/UDP servers
└── System Services
    ├── systemd services
    └── rc.local integration (existing)
```

#### GPIO Pin Allocation
```
Keyestudio Shield (uses hardware PWM):
- GPIO 18: PWM0 (jaw primary)
- GPIO 19: PWM1 (pan servo)
- Additional channels via shield multiplexing

Snake Eyes Bonnet (SPI):
- GPIO 9-11: SPI for TFT displays
- GPIO 25: Backlight control

Available for triggers:
- GPIO 23: PIR sensor
- GPIO 24: Emergency stop
- GPIO 16: Trigger output
```

---

## Coordinated Tracking System

### Hierarchical Control Architecture
```
1. Eye Tracking (Fastest - 30Hz)
   ├── Inner Zone (±15°): Eyes only move
   ├── Outer Zone (±45°): Trigger head movement
   └── Smooth pursuit with prediction

2. Head Following (Moderate - 10Hz)
   ├── Pan: -90° to +90° range
   ├── Tilt: -30° to +45° range
   └── Exponential smoothing (α=0.3)

3. Animation Layer (Speech-driven)
   ├── Jaw: Phoneme-based movement
   ├── Head bobble: Emotion-based
   └── Eye expressions: Context-aware
```

### Tracking Zones
```
     [Screen/Eye View]

    -45° -------- +45°
     |              |
     |   ┌------┐   |  ← Outer Zone
     |   | ±15° |   |    (head moves)
     |   |      |   |
     |   └------┘   |  ← Inner Zone
     |              |    (eyes only)
    -45° -------- +45°
```

### Movement Algorithms

#### Eye Movement (Smooth Pursuit)
```python
class EyeTracker:
    def update(self, target_x, target_y):
        # Predict target position (Kalman filter)
        predicted = self.kalman.predict(target_x, target_y)

        # Smooth pursuit with saccade detection
        if distance > SACCADE_THRESHOLD:
            # Fast saccade movement
            self.move_fast(predicted)
        else:
            # Smooth tracking
            self.move_smooth(predicted, alpha=0.8)
```

#### Head Following
```python
class HeadController:
    def update(self, eye_position):
        # Check if eyes exceeded comfort zone
        if abs(eye_position.x) > 15 or abs(eye_position.y) > 10:
            # Calculate head adjustment
            head_target = self.calculate_centering(eye_position)

            # Apply exponential smoothing
            self.position = (self.position * 0.7 +
                           head_target * 0.3)

            # Send to servos with easing
            self.move_servos_bezier(self.position)
```

---

## Procedural Animation System

### Speech-Driven Animation
```python
class ProceduralAnimator:
    def __init__(self):
        self.phoneme_map = {
            'AA': 0.8,  # Open wide
            'EH': 0.4,  # Medium open
            'IY': 0.2,  # Slightly open
            'OW': 0.6,  # Round open
            'UW': 0.3,  # Pursed
            'M':  0.0,  # Closed
            'P':  0.0,  # Closed burst
            'F':  0.1,  # Teeth on lip
        }

    def process_audio(self, audio_chunk):
        # Extract phonemes from audio
        phonemes = self.phoneme_detector(audio_chunk)

        # Generate jaw positions
        positions = [self.phoneme_map.get(p, 0.3) for p in phonemes]

        # Add emotional modulation
        if self.emotion == 'excited':
            positions = [p * 1.2 for p in positions]
        elif self.emotion == 'spooky':
            positions = self.add_tremor(positions)

        return self.smooth_trajectory(positions)
```

### Emotion-Based Modulation
```python
emotions = {
    'friendly': {
        'head_bobble': 0.1,
        'eye_movement': 0.3,
        'speech_rate': 1.0
    },
    'spooky': {
        'head_bobble': 0.05,
        'eye_movement': 0.1,
        'speech_rate': 0.8,
        'tremor': 0.1
    },
    'excited': {
        'head_bobble': 0.2,
        'eye_movement': 0.5,
        'speech_rate': 1.2
    }
}
```

---

## Mechanical Setup

### Pan/Tilt Mount Assembly
1. **Base Plate**: Mount to skull interior roof
2. **Pan Servo**: Vertical axis, supports tilt assembly
3. **Tilt Bracket**: U-shaped bracket on pan output
4. **Tilt Servo**: Horizontal axis for nod motion
5. **Head Attachment**: Quick-release mounting plate

### Jaw Mechanism Upgrade
1. **Remove**: Rigid steel wire (too stiff)
2. **Install**: 50-80lb braided fishing line
3. **Routing**: Through existing guide tubes
4. **Tensioning**: Spring-loaded return
5. **Adjustment**: Turnbuckle for fine-tuning

### Cable Management
```
Power Distribution:
├── 12V Input → Jetson/Pi
├── 5V Buck → Servos
├── 3.3V → Logic/Sensors
└── USB → Audio/RealSense

Signal Routing:
├── I2C → Shielded cable
├── Audio → Balanced cables
├── USB 3.0 → RealSense
└── Network → Ethernet
```

---

## Integration with Existing Systems

### UDP Eye Control (Port 5005)
```python
# Existing packet format
eye_packet = {
    'x': float,  # -1.0 to 1.0
    'y': float,  # -1.0 to 1.0
    'lid_upper': float,
    'lid_lower': float,
    'pupil_size': float
}

# Enhanced with tracking
eye_packet['tracking_confidence'] = float
eye_packet['target_id'] = int
```

### MQTT Animation Bundles
```python
# Existing MQTT topics
'chatterpi/play' → trigger animation
'chatterpi/status' → system state
'chatterpi/mouth' → jaw control

# New topics
'chatterpi/head/position' → pan/tilt state
'chatterpi/vision/detected' → person detection
'chatterpi/ai/emotion' → current emotion
```

---

## Weekend Project Timeline

### Weekend 1: Core Setup (8 hours)
**Saturday (4 hours)**
- [ ] Install OS and updates
- [ ] Setup Docker/Python environment
- [ ] Install RealSense SDK
- [ ] Test I2C communication
- [ ] Verify servo control

**Sunday (4 hours)**
- [ ] Integrate existing eyes.py
- [ ] Test UDP communication
- [ ] Setup MQTT broker
- [ ] Basic servo movement test
- [ ] Create systemd services

### Weekend 2: Vision & Tracking (8 hours)
**Saturday (4 hours)**
- [ ] RealSense skeleton tracking
- [ ] Person detection pipeline
- [ ] Coordinate transformation
- [ ] Basic following behavior

**Sunday (4 hours)**
- [ ] Eye-head coordination
- [ ] Smoothing algorithms
- [ ] Zone-based triggers
- [ ] Testing and tuning

### Weekend 3: AI Integration (8 hours)
**Saturday (4 hours)**
- [ ] OpenAI Realtime setup
- [ ] WebSocket client
- [ ] Audio streaming
- [ ] Phoneme extraction

**Sunday (4 hours)**
- [ ] Procedural animation
- [ ] Emotion system
- [ ] Full integration test
- [ ] Performance tuning

---

## Configuration Files

### `.env` Configuration
```bash
# Platform Selection
PLATFORM=jetson  # or 'raspberry'

# OpenAI Configuration
OPENAI_API_KEY=your-key-here
OPENAI_REALTIME_MODEL=gpt-4-realtime
OPENAI_SYSTEM_PROMPT="You are a spooky but friendly animatronic skull..."

# Hardware Configuration
SERVO_I2C_ADDRESS=0x40  # PCA9685 default
SERVO_FREQUENCY=50
REALSENSE_SERIAL=  # Auto-detect if empty

# Network Configuration
MQTT_BROKER=localhost
MQTT_PORT=1883
UDP_PORT=5005

# Performance Tuning
TRACKING_FPS=30
HEAD_UPDATE_HZ=10
AUDIO_CHUNK_SIZE=1024
```

### Docker Compose
```yaml
version: '3.8'
services:
  chatterpi:
    image: chatterpi-ai:latest
    runtime: nvidia  # For Jetson
    privileged: true
    devices:
      - /dev/i2c-1
      - /dev/video0
      - /dev/snd
    volumes:
      - ./config:/app/config
      - ./logs:/app/logs
    network_mode: host
    restart: unless-stopped
```

---

## Testing & Validation

### Component Tests
1. **Servo Test**: Range of motion, speed, smoothness
2. **RealSense Test**: Person detection, depth accuracy
3. **Audio Test**: Latency, quality, echo cancellation
4. **Network Test**: MQTT reliability, UDP latency

### Integration Tests
1. **Tracking Test**: Follow person smoothly
2. **Animation Test**: Natural jaw movement
3. **AI Test**: Appropriate responses
4. **Performance Test**: CPU/GPU utilization

### Safety Checks
- [ ] Emergency stop button functional
- [ ] Servo limits configured
- [ ] Thermal monitoring active
- [ ] Network isolation verified

---

## Troubleshooting Guide

### Common Issues

#### I2C Communication Fails
```bash
# Check I2C devices
i2cdetect -y 1

# Verify permissions
sudo usermod -aG i2c $USER

# Check wiring
# SDA → Pin 3, SCL → Pin 5
```

#### RealSense Not Detected
```bash
# Check USB connection
lsusb | grep Intel

# Reset USB
sudo uhubctl -a cycle -p 2

# Verify permissions
sudo chmod 666 /dev/bus/usb/*
```

#### Servo Jitter
- Add capacitor bank (1000-4700µF)
- Separate servo power from logic
- Reduce PWM frequency if needed
- Check for ground loops

#### Audio Latency
- Use JACK audio server
- Reduce chunk size
- Enable hardware acceleration
- Check USB audio settings

---

## Future Enhancements

### Phase 2 Additions
- Google Coral TPU for edge AI acceleration
- ESP32 wireless sensor network
- Animatronic hands/arms
- Fog machine integration
- Programmable LED effects

### Phase 3 Evolution
- Multi-skull coordination
- Cloud-based learning
- Visitor recognition/memory
- Advanced emotional modeling
- Voice cloning capabilities

---

## Resource Links

### Documentation
- [Intel RealSense SDK](https://github.com/IntelRealSense/librealsense)
- [OpenAI Realtime API](https://platform.openai.com/docs/guides/realtime)
- [Adafruit PCA9685](https://learn.adafruit.com/16-channel-pwm-servo-driver)
- [NVIDIA Jetson](https://developer.nvidia.com/embedded/jetson-orin)

### Community
- ChatterPi Discord: [Join Server]
- Skull Animatronics Forum: [Link]
- Halloween Makers Reddit: r/halloweenmakers

### STL Files
- Pan/tilt servo mount: `models/servo_mount.stl`
- Skull adapter plate: `models/skull_adapter.stl`
- Cable management: `models/cable_guides.stl`

---

## Safety & Legal

### Safety Requirements
- Adult supervision required for setup
- Servo torque limits must be configured
- Emergency stop must be accessible
- No sharp edges or pinch points
- Secure all wiring

### Privacy Considerations
- No image/video recording
- Audio processed in real-time only
- No visitor data retention
- Clear signage about AI interaction

### Open Source License
This project is released under MIT License
Contributions welcome via GitHub PR

---

*Last Updated: December 2024*
*Version: 2.0.0*
*Platform: Jetson Orin Nano 8GB / Raspberry Pi 5B 16GB*