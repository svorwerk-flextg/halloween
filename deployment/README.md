# ChatterPi Production Deployment Guide

## Halloween 2024 Release v2.0.0

Complete deployment configuration for the ChatterPi AI Animatronic System supporting both NVIDIA Jetson Orin Nano and Raspberry Pi 5 platforms.

## Quick Start

### One-Command Installation

```bash
# Download and run installer
curl -sSL https://raw.githubusercontent.com/ViennaMike/ChatterPi/master/deployment/install.sh | sudo bash
```

### Manual Installation

```bash
# Clone repository
git clone https://github.com/ViennaMike/ChatterPi.git
cd ChatterPi/deployment

# Run installer
sudo ./install.sh
```

## System Requirements

### Hardware Requirements

#### Jetson Orin Nano
- JetPack SDK 5.1+
- 8GB RAM minimum
- 32GB storage minimum
- CUDA-capable GPU
- USB 3.0 ports

#### Raspberry Pi 5
- Raspberry Pi OS (64-bit)
- 8GB RAM model recommended
- 32GB SD card minimum
- Active cooling recommended

### Common Hardware Components
- PCA9685 16-channel servo controller (I2C address 0x40)
- Intel RealSense D435 camera OR ESP32-CAM
- SSD1306 OLED displays (optional, I2C addresses 0x3C, 0x3D)
- USB audio device
- 5V power supply (minimum 4A for servos)

## Configuration

### 1. OpenAI API Key

Edit `/opt/chatterpi/config/production.env`:

```bash
OPENAI_API_KEY=your_actual_api_key_here
```

### 2. Platform Selection

The installer auto-detects your platform, but you can override:

```bash
PLATFORM=jetson  # or 'raspberry'
```

### 3. Camera Configuration

```bash
# For RealSense
CAMERA_TYPE=realsense

# For ESP32-CAM
CAMERA_TYPE=esp32
```

## Service Management

### Starting Services

```bash
# Start all services
sudo systemctl start chatterpi

# Check status
sudo systemctl status chatterpi

# View logs
journalctl -u chatterpi -f
```

### Stopping Services

```bash
# Stop all services
sudo systemctl stop chatterpi

# Restart services
sudo systemctl restart chatterpi
```

### Enable Auto-Start

```bash
# Enable on boot
sudo systemctl enable chatterpi

# Disable auto-start
sudo systemctl disable chatterpi
```

## Network Services

### Web Interface
- URL: `http://<device-ip>:8000`
- Real-time control panel
- Conversation history
- System diagnostics

### WebSocket API
- Port: 8080
- Real-time bidirectional communication
- Event streaming

### UDP Audio Stream
- Port: 5005
- Low-latency audio streaming
- Compatible with Animatronics Studio

### MQTT Control
- Broker: Port 1883
- Topics:
  - `chatterpi/command` - Send commands
  - `chatterpi/status` - Receive status
  - `chatterpi/telemetry` - System metrics

## Monitoring

### Grafana Dashboard
- URL: `http://<device-ip>:3000`
- Default login: admin/chatterpi
- Pre-configured dashboards:
  - System Health
  - Resource Usage
  - Servo Positions
  - API Metrics

### Prometheus Metrics
- URL: `http://<device-ip>:9091`
- Metrics endpoint: `http://<device-ip>:9090/metrics`

### Health Checks

```bash
# Run manual health check
/opt/chatterpi/scripts/health_check.sh

# Check specific components
docker ps
i2cdetect -y 1
```

## Maintenance

### Updates

```bash
# Check for updates
sudo /opt/chatterpi/scripts/update.sh --check

# Apply updates
sudo /opt/chatterpi/scripts/update.sh

# Force update
sudo /opt/chatterpi/scripts/update.sh --force
```

### Backups

```bash
# Manual backup
sudo /opt/chatterpi/scripts/backup.sh

# Automated backups run daily at 3 AM
# Backups stored in /opt/chatterpi/backups/
```

### Log Management

```bash
# View application logs
tail -f /opt/chatterpi/logs/chatterpi.log

# View Docker logs
docker logs chatterpi-main -f

# Clear old logs
find /opt/chatterpi/logs -name "*.log" -mtime +7 -delete
```

## Hardware Setup

### I2C Configuration

```bash
# Enable I2C
sudo raspi-config nonint do_i2c 0  # Raspberry Pi
# I2C is enabled by default on Jetson

# Test I2C
i2cdetect -y 1

# Expected output:
#      0  1  2  3  4  5  6  7  8  9  a  b  c  d  e  f
# 00:          -- -- -- -- -- -- -- -- -- -- -- -- --
# 10: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
# 20: -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
# 30: -- -- -- -- -- -- -- -- -- -- -- -- 3c 3d -- --
# 40: 40 -- -- -- -- -- -- -- -- -- -- -- -- -- -- --
```

### Servo Calibration

```bash
# Enter calibration mode
docker exec -it chatterpi-main python3 -m chatterpi_ai.calibrate

# Test individual servos
docker exec -it chatterpi-main python3 -c "
from chatterpi_ai.hardware import ServoController
servo = ServoController()
servo.set_angle(0, 90)  # Jaw to 90 degrees
"
```

### Camera Setup

#### RealSense
```bash
# List RealSense devices
rs-enumerate-devices

# Test camera
realsense-viewer
```

#### ESP32-CAM
```bash
# Configure WiFi on ESP32
# Update camera URL in production.env
# Test stream: http://<esp32-ip>/stream
```

## Troubleshooting

### Common Issues

#### Services Won't Start
```bash
# Check logs
journalctl -u chatterpi -n 100

# Verify Docker
docker ps
systemctl status docker

# Check configuration
cat /opt/chatterpi/config/production.env
```

#### I2C Devices Not Found
```bash
# Load I2C modules
sudo modprobe i2c-dev
sudo modprobe i2c-bcm2835  # RPi
sudo modprobe i2c-tegra    # Jetson

# Check permissions
ls -la /dev/i2c*
sudo chmod 666 /dev/i2c-1
```

#### High Temperature
```bash
# Check temperature
vcgencmd measure_temp  # RPi
cat /sys/class/thermal/thermal_zone*/temp  # Jetson

# Reduce performance
sudo /opt/chatterpi/scripts/throttle.sh
```

#### Network Issues
```bash
# Check connectivity
ping 8.8.8.8
curl https://api.openai.com/v1/models

# Restart network
sudo systemctl restart NetworkManager
```

### Recovery Mode

```bash
# Rollback to previous version
sudo /opt/chatterpi/scripts/update.sh --rollback

# Reset to factory defaults
sudo /opt/chatterpi/scripts/factory_reset.sh

# Safe mode (minimal services)
sudo systemctl start chatterpi-safe
```

## Performance Tuning

### Jetson Optimization
```bash
# Maximum performance mode
sudo nvpmodel -m 0
sudo jetson_clocks

# Monitor GPU usage
nvidia-smi dmon
```

### Raspberry Pi Optimization
```bash
# Overclock (edit /boot/config.txt)
over_voltage=6
arm_freq=2400
gpu_freq=800

# Increase GPU memory
gpu_mem=256
```

### Docker Optimization
```bash
# Resource limits in docker-compose.yml
deploy:
  resources:
    limits:
      memory: 6G
      cpus: '4'
```

## Security

### Firewall Configuration
```bash
# Allow only required ports
sudo ufw allow 8000/tcp  # Web UI
sudo ufw allow 8080/tcp  # WebSocket
sudo ufw allow 5005/udp  # Audio stream
sudo ufw allow 1883/tcp  # MQTT
sudo ufw enable
```

### API Key Management
```bash
# Store keys securely
chmod 600 /opt/chatterpi/config/production.env

# Rotate keys periodically
openssl rand -base64 32
```

## Support

### Logs Collection
```bash
# Generate support bundle
/opt/chatterpi/scripts/support_bundle.sh

# Output: /tmp/chatterpi_support_<timestamp>.tar.gz
```

### Community
- GitHub Issues: https://github.com/ViennaMike/ChatterPi/issues
- Discord: [Join ChatterPi Community]
- Documentation: https://chatterpi.readthedocs.io

## License

MIT License - See LICENSE file for details

---

**Halloween 2024 Release Notes**

- Full OpenAI Realtime API integration
- Multi-platform support (Jetson + RPi5)
- Production-grade monitoring stack
- Automated backup and recovery
- Enhanced servo control
- WebSocket and MQTT control
- Docker containerization
- System health monitoring
- Auto-update mechanism