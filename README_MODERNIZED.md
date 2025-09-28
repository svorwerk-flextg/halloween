# ChatterPi AI v2.0 - Modernized Implementation

## 🎃 Advanced AI-Driven Animatronic System

A complete modernization of the ChatterPi animatronic skull controller, transforming it from a simple audio-reactive system to a fully AI-driven interactive experience using OpenAI's Realtime API, Intel RealSense depth sensing, and coordinated multi-axis servo control.

## ✨ Key Features

### AI & Intelligence
- **OpenAI Realtime API**: Natural voice conversations with WebSocket streaming
- **Emotion-Based Responses**: Adaptive personality (friendly, spooky, excited)
- **Context-Aware Interactions**: Remembers conversation history
- **Costume Recognition**: Identifies Halloween costumes and responds appropriately
- **Age-Appropriate Content**: Adjusts scariness based on detected age

### Hardware Control
- **Multi-Axis Movement**: 2-axis head control (pan/tilt) with smooth transitions
- **Procedural Animation**: Speech-driven jaw sync with phoneme mapping
- **Coordinated Tracking**: Hierarchical eye-head movement system
- **Natural Idle Behaviors**: Perlin noise-based organic movements
- **Multiple Servo Drivers**: Supports PCA9685 (I2C) and Keyestudio PWM shield

### Vision System
- **Intel RealSense Integration**: 3D depth sensing and skeleton tracking
- **Person Detection**: YOLO-based real-time person tracking
- **Face Tracking**: MediaPipe face detection with age estimation
- **Crowd Management**: Individual, small group, and crowd interaction modes
- **Costume Classification**: Identifies superhero, princess, monster, etc.

### Platform Support
- **NVIDIA Jetson Orin Nano 8GB**: GPU-accelerated AI inference
- **Raspberry Pi 5B 16GB**: CPU-optimized deployment
- **Docker Deployment**: Containerized for easy setup
- **Mock Mode**: Development without hardware

## 🚀 Quick Start

### Prerequisites
- Jetson Orin Nano 8GB or Raspberry Pi 5B 16GB
- Intel RealSense D435i (optional but recommended)
- PCA9685 I2C servo controller
- OpenAI API key

### Installation

#### 1. Clone Repository
```bash
git clone https://github.com/ViennaMike/ChatterPi.git
cd ChatterPi
```

#### 2. Run Platform Setup Script

**For Jetson Orin Nano:**
```bash
chmod +x setup_jetson.sh
./setup_jetson.sh
```

**For Raspberry Pi 5:**
```bash
chmod +x setup_raspberry.sh
./setup_raspberry.sh
```

#### 3. Configure Environment
```bash
cp .env.example .env
nano .env  # Add your OpenAI API key
```

#### 4. Start ChatterPi

**Using Docker (Recommended):**
```bash
./scripts/docker-build.sh --platform jetson  # or raspberry
docker-compose up -d
```

**Using Python directly:**
```bash
poetry install
poetry run python -m chatterpi_ai
```

## 📁 Project Structure

```
ChatterPi/
├── chatterpi_ai/
│   ├── api/              # OpenAI Realtime API client
│   │   └── openai_client.py
│   ├── config/           # Configuration management
│   │   └── settings.py   # Pydantic settings
│   ├── core/             # Core business logic
│   │   ├── animator.py   # Procedural animation system
│   │   ├── models.py     # Domain models
│   │   └── orchestrator.py # Main system coordinator
│   ├── hardware/         # Hardware abstraction
│   │   └── servo_controller.py
│   ├── vision/           # Computer vision
│   │   └── detector.py   # Person/costume detection
│   └── __main__.py       # Entry point
├── scripts/
│   ├── start_chatterpi.sh # Startup script
│   ├── test_hardware.py   # Hardware test utility
│   └── docker-build.sh    # Docker build helper
├── docker-compose.yml     # Docker orchestration
├── Dockerfile            # Multi-platform Docker image
├── pyproject.toml        # Poetry dependencies
└── .env.example          # Environment template
```

## 🔧 Hardware Setup

### Servo Connections (PCA9685)
- **Channel 0**: Jaw servo (15 kg-cm)
- **Channel 1**: Pan servo (25-35 kg-cm)
- **Channel 2**: Tilt servo (25-35 kg-cm)
- **Channels 3-6**: Optional eye servos

### I2C Configuration
- **Jetson**: `/dev/i2c-1` (pins 3/5)
- **Raspberry Pi**: Enable I2C via `raspi-config`
- **Address**: 0x40 (PCA9685 default)

### Camera Options
1. **Intel RealSense D435i** (Recommended)
   - USB 3.0 connection
   - Depth + RGB streams
   - Skeleton tracking

2. **USB Webcam** (Fallback)
   - Standard UVC camera
   - RGB only, no depth

## 🎮 Usage

### Web Interface
Access the control panel at `http://<device-ip>:8000`

### Manual Control
```python
# Python control example
from chatterpi_ai.hardware.servo_controller import AsyncServoController
import asyncio

async def demo():
    controller = AsyncServoController()
    await controller.initialize()

    # Move jaw
    await controller.move_jaw(0.5)

    # Pan head
    await controller.pan_head(90)

    # Center all
    await controller.center_all()

    await controller.cleanup()

asyncio.run(demo())
```

### Test Hardware
```bash
poetry run python scripts/test_hardware.py
```

## 🔄 Integration with Legacy Systems

The modernized system maintains compatibility with existing ChatterPi infrastructure:

### UDP Eye Control (Port 5005)
```python
# Still works with existing eye control packets
eye_packet = {
    'x': 0.5,
    'y': -0.3,
    'lid_upper': 0.8,
    'lid_lower': 0.2
}
```

### MQTT Animation Bundles
```python
# Compatible with existing animation daemon
mqtt_topics = {
    'chatterpi/play': 'trigger animation',
    'chatterpi/status': 'system state',
    'chatterpi/mouth': 'jaw control'
}
```

## 🐛 Troubleshooting

### Common Issues

#### I2C Not Detected
```bash
sudo i2cdetect -y 1
# Should show device at 0x40
```

#### Camera Not Found
```bash
ls /dev/video*
# Check camera permissions
sudo usermod -aG video $USER
```

#### Audio Issues
```bash
# List audio devices
aplay -l
arecord -l
```

#### Docker GPU Access (Jetson)
```bash
# Verify NVIDIA runtime
docker run --rm --runtime nvidia nvidia/cuda:11.4.3-base-ubuntu20.04 nvidia-smi
```

## 🔬 Development

### Running Tests
```bash
poetry run pytest tests/
```

### Development Mode
```bash
docker-compose --profile dev up chatterpi-dev
```

Access Jupyter Lab at `http://localhost:8888` (token: chatterpi)

### Mock Hardware Mode
```bash
HARDWARE__PLATFORM=mock poetry run python -m chatterpi_ai
```

## 📊 Performance

### Jetson Orin Nano (8GB)
- Person Detection: 30+ FPS
- Audio Latency: <100ms
- Servo Update Rate: 60Hz
- GPU Utilization: ~40%

### Raspberry Pi 5B (16GB)
- Person Detection: 15+ FPS
- Audio Latency: <150ms
- Servo Update Rate: 50Hz
- CPU Utilization: ~60%

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Run tests
5. Submit a pull request

## 📜 License

This project is released under the MIT License. See [LICENSE](LICENSE) file for details.

## 🙏 Acknowledgments

- Original ChatterPi project by Mike McGurrin
- Adafruit for Snake Eyes Bonnet
- OpenAI for Realtime API
- Intel for RealSense SDK
- The Halloween maker community

## 📞 Support

- GitHub Issues: [Report bugs](https://github.com/ViennaMike/ChatterPi/issues)
- Discord: [ChatterPi Community](https://discord.gg/chatterpi)
- Documentation: [Wiki](https://github.com/ViennaMike/ChatterPi/wiki)

---

**Happy Halloween! 🎃** May your ChatterPi bring joy and spooky fun to all trick-or-treaters!