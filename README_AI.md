# ChatterPi AI 2.0
## AI-Driven Interactive Halloween Animatronic System

Transform your 3D-printed skull into an intelligent, interactive Halloween companion using OpenAI's Realtime API, computer vision, and advanced servo control.

## 🎃 Features

### Core Capabilities
- **AI-Driven Conversations**: Real-time natural language interactions using OpenAI's Realtime API
- **Computer Vision**: YOLO-based costume detection and crowd counting
- **Dynamic Interaction Modes**:
  - **Individual** (1-2 people): Personalized costume commentary
  - **Small Group** (3-5 people): Inclusive group interactions
  - **Crowd** (6+ people): General entertainment mode
- **Adaptive Personality**: Automatically adjusts scariness based on age detection
- **Phoneme-Based Jaw Sync**: Natural mouth movements synchronized with speech
- **Smooth Servo Control**: Advanced interpolation algorithms for realistic animations

### Technical Features
- Modern async Python architecture (3.11+)
- Optimized for Jetson Orin Nano with CUDA support
- WebSocket-based real-time communication
- Type-safe configuration with Pydantic
- Web-based control panel (FastAPI)
- Comprehensive logging and monitoring

## 🛠️ Hardware Requirements

### Recommended Setup
- **Jetson Orin Nano 16GB** (strongly recommended for local AI processing)
- **Camera Module**: Raspberry Pi Camera Module 3 or USB webcam
- **Servo Controller**: Adafruit 16-Channel PWM/Servo Driver
- **Servos**:
  - Jaw servo (required)
  - Head servo (optional)
  - Eye LEDs (optional)
- **Audio**: USB microphone and speakers
- **Sensors**: PIR motion sensor (optional)

### Alternative Setup
- **Raspberry Pi 5** (will rely more on cloud processing)
- Reduced local AI capabilities
- Higher API costs due to cloud dependency

## 📦 Installation

### 1. System Setup (Jetson Orin Nano)

```bash
# Update system
sudo apt update && sudo apt upgrade -y

# Install system dependencies
sudo apt install -y \
    python3.11 \
    python3.11-dev \
    python3-pip \
    git \
    cmake \
    libopencv-dev \
    portaudio19-dev

# Install CUDA toolkit (if not already installed)
sudo apt install nvidia-jetpack
```

### 2. Clone Repository

```bash
git clone https://github.com/yourusername/ChatterPi.git
cd ChatterPi
```

### 3. Install Python Dependencies

```bash
# Install Poetry (dependency manager)
curl -sSL https://install.python-poetry.org | python3 -

# Install dependencies
poetry install

# Activate virtual environment
poetry shell
```

### 4. Configuration

Create a `.env` file in the project root:

```env
# OpenAI Configuration
OPENAI__API_KEY=your_openai_api_key_here
OPENAI__REALTIME_MODEL=gpt-4-realtime

# Hardware Configuration
HARDWARE__PLATFORM=jetson_orin_nano
HARDWARE__ENABLE_CUDA=true

# Servo Configuration
SERVO__JAW_PIN=18
SERVO__MIN_ANGLE=0
SERVO__MAX_ANGLE=90

# Vision Configuration
VISION__CAMERA_INDEX=0
VISION__ENABLE_NIGHT_VISION=true

# Audio Configuration
AUDIO__SAMPLE_RATE=16000

# Web Interface
WEB_HOST=0.0.0.0
WEB_PORT=8000
```

### 5. Download YOLO Model

```bash
# Download YOLOv8 nano model for speed
python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"
```

## 🚀 Usage

### Running the System

```bash
# Standard mode
python -m chatterpi_ai

# Debug mode
python -m chatterpi_ai --debug

# Testing without hardware
python -m chatterpi_ai --mock-hardware
```

### Web Control Panel

Access the control panel at `http://<device-ip>:8000`

Features:
- Real-time system monitoring
- Configuration management
- Interaction statistics
- Manual control overrides

### CLI Commands

```bash
# Check system status
curl http://localhost:8000/api/status

# Trigger test interaction
curl -X POST http://localhost:8000/api/test-interaction

# Emergency stop
curl -X POST http://localhost:8000/api/emergency-stop
```

## 🎭 Interaction Modes

### Individual Mode (1-2 people)
- Personalized costume recognition
- Direct eye contact (if head servo available)
- Specific comments about costume details
- Age-appropriate responses

### Small Group Mode (3-5 people)
- Inclusive group commentary
- Rotating attention between visitors
- Group costume themes recognition
- Interactive jokes and stories

### Crowd Mode (6+ people)
- General entertainment focus
- Theatrical performances
- Crowd-pleasing jokes
- High-energy interactions

## 🔧 Advanced Configuration

### Personality Modes

Edit `settings.py` or use the web interface:

```python
class PersonalityMode(str, Enum):
    SCARY = "scary"        # Maximum spookiness
    FUNNY = "funny"        # Comedy focus
    EDUCATIONAL = "educational"  # Fun facts about Halloween
    ADAPTIVE = "adaptive"  # Auto-adjust based on audience
```

### Cost Optimization

Minimize API costs with these settings:

```python
# Enable local wake word detection
OPENAI__ENABLE_LOCAL_WAKEWORD=true
OPENAI__WAKE_WORDS=["hey skull", "hello", "trick or treat"]

# Set conversation limits
OPENAI__MAX_CONVERSATION_DURATION=30.0  # seconds
OPENAI__ENABLE_RESPONSE_CACHING=true

# Use efficient models
VISION__DETECTION_CONFIDENCE=0.5  # Lower = faster but less accurate
```

### Halloween Night Optimization

For high-traffic Halloween night:

```python
# Performance settings
PERFORMANCE__ENABLE_ASYNC=true
PERFORMANCE__WORKER_THREADS=8
PERFORMANCE__MAX_CACHE_SIZE=200

# Safety settings
SAFETY__MAX_VOLUME_NIGHT=0.6
SAFETY__QUIET_HOURS_START=21  # 9 PM
SAFETY__CHILD_SAFE_MODE=true

# Interaction settings
INTERACTION_COOLDOWN=1.0  # Faster interactions
HIGH_THROUGHPUT_MODE=true
```

## 📊 Monitoring & Metrics

### Real-time Metrics
- Visitors per hour
- Costume type distribution
- Age group statistics
- API usage and costs
- System performance (FPS, latency)

### Logging

Logs are stored in `logs/` directory:
- `app.log`: Application events
- `interactions.log`: Conversation history
- `metrics.log`: Performance metrics
- `errors.log`: Error tracking

## 🐛 Troubleshooting

### Common Issues

1. **Camera not detected**
   ```bash
   # Check camera connection
   ls /dev/video*

   # Test with OpenCV
   python -c "import cv2; print(cv2.VideoCapture(0).isOpened())"
   ```

2. **Servo not moving**
   ```bash
   # Check I2C connection
   sudo i2cdetect -y 1

   # Test servo directly
   python -m chatterpi_ai.hardware.servo_test
   ```

3. **High API costs**
   - Enable local wake word detection
   - Reduce max conversation duration
   - Implement response caching
   - Use conversation cooldowns

4. **Low FPS**
   - Reduce camera resolution
   - Use YOLOv8n (nano) model
   - Enable CUDA acceleration
   - Disable night vision if not needed

## 🔒 Safety & Privacy

### Privacy Features
- No image storage by default
- Anonymous interaction logging
- Local processing priority
- Configurable data retention

### Safety Features
- Volume limiting for young children
- Emergency stop button support
- Content filtering
- Automatic quiet hours

## 🚧 Roadmap

### Phase 1 (Complete)
- ✅ Core architecture
- ✅ OpenAI Realtime API integration
- ✅ Basic computer vision
- ✅ Servo control system

### Phase 2 (In Progress)
- ⏳ Phoneme-based jaw sync
- ⏳ Web control panel
- ⏳ Docker deployment

### Phase 3 (Planned)
- Advanced costume recognition
- Multi-language support
- Voice cloning options
- Mobile app control

## 📄 License

This project is licensed under the MIT License - see the LICENSE file for details.

## 🙏 Acknowledgments

- Original ChatterPi by Mike McGurrin
- OpenAI for the Realtime API
- Ultralytics for YOLO
- The Halloween maker community

## 💬 Support

- GitHub Issues: [Report bugs or request features](https://github.com/yourusername/ChatterPi/issues)
- Discord: Join our community server
- Email: support@chatterpi.ai

---

**Happy Halloween! 🎃👻💀**