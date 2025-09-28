# Troubleshooting Guide

This guide helps you diagnose and resolve common issues with ChatterPi AI.

## Table of Contents
- [Quick Diagnostics](#quick-diagnostics)
- [Common Issues](#common-issues)
- [Hardware Problems](#hardware-problems)
- [Software Issues](#software-issues)
- [Performance Problems](#performance-problems)
- [Network & API Issues](#network--api-issues)
- [Debug Tools](#debug-tools)
- [Getting Help](#getting-help)

## Quick Diagnostics

### System Health Check
```bash
# Run comprehensive diagnostic
python scripts/diagnostics.py

# Check specific subsystem
python scripts/diagnostics.py --subsystem vision
python scripts/diagnostics.py --subsystem audio
python scripts/diagnostics.py --subsystem servos
```

### View Logs
```bash
# View recent logs
tail -f logs/chatterpi.log

# Filter by severity
grep ERROR logs/chatterpi.log
grep WARNING logs/chatterpi.log

# View specific component logs
grep vision logs/chatterpi.log
grep openai logs/chatterpi.log
```

### Check System Status
```bash
# Via API
curl http://localhost:8000/api/status

# Via command line
python -c "from chatterpi_ai import ChatterPi; print(ChatterPi().get_status())"

# System resources
htop  # CPU and memory usage
nvidia-smi  # GPU usage (Jetson)
vcgencmd measure_temp  # Temperature (RPi)
```

## Common Issues

### System Won't Start

#### Symptoms
- Application crashes on startup
- Import errors
- Configuration errors

#### Solutions

1. **Check Python version**
```bash
python --version  # Should be 3.11+
```

2. **Verify virtual environment**
```bash
# Activate venv
source venv/bin/activate

# Check it's activated
which python  # Should point to venv/bin/python
```

3. **Reinstall dependencies**
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

4. **Check configuration**
```bash
# Validate .env file
python scripts/validate_config.py

# Check for required API key
grep OPENAI__API_KEY .env
```

5. **Check permissions**
```bash
# Add user to required groups
sudo usermod -aG i2c,spi,gpio,audio,dialout $USER
# Logout and login again
```

### No Response to Triggers

#### Symptoms
- PIR sensor doesn't trigger
- Manual trigger not working
- System stays in "ready" state

#### Solutions

1. **Check PIR sensor**
```bash
# Monitor GPIO pin
python scripts/test_pir.py

# Check wiring
# PIR OUT → GPIO 23
# PIR VCC → 5V
# PIR GND → GND
```

2. **Test manual trigger**
```bash
# Via API
curl -X POST http://localhost:8000/api/trigger

# Check response
# Should return {"success": true, "state": "interacting"}
```

3. **Check interaction cooldown**
```bash
# In .env, reduce cooldown for testing
INTERACTION_COOLDOWN=0.5
```

### Poor Audio Quality

#### Symptoms
- Choppy playback
- No audio input detected
- Echo or feedback

#### Solutions

1. **Check audio devices**
```bash
# List devices
aplay -l  # Playback devices
arecord -l  # Recording devices

# Test recording
arecord -D plughw:1,0 -d 5 -f S16_LE -r 16000 test.wav
aplay test.wav
```

2. **Adjust audio settings**
```bash
# Edit .env
AUDIO__INPUT_GAIN=1.5  # Increase input sensitivity
AUDIO__OUTPUT_GAIN=0.8  # Reduce output to prevent feedback
AUDIO__ENABLE_ECHO_CANCELLATION=true
AUDIO__ENABLE_NOISE_REDUCTION=true
```

3. **Set default audio device**
```bash
# Create/edit ~/.asoundrc or /etc/asound.conf
pcm.!default {
    type hw
    card 1  # Your USB audio device
}
```

## Hardware Problems

### I2C Communication Errors

#### Error Messages
```
[ERROR] Failed to communicate with PCA9685
[ERROR] I2C bus error: [Errno 121] Remote I/O error
```

#### Solutions

1. **Check I2C is enabled**
```bash
# Raspberry Pi
sudo raspi-config
# Navigate: Interface Options → I2C → Enable

# Jetson
sudo /opt/nvidia/jetson-io/jetson-io.py
# Configure 40-pin expansion header
```

2. **Scan I2C bus**
```bash
sudo i2cdetect -y 1
# Should show 0x40 for PCA9685
# If not visible, check wiring
```

3. **Check wiring**
```
PCA9685 → Pi/Jetson:
- VCC → 5V (pin 2)
- GND → GND (pin 6)
- SDA → SDA (pin 3)
- SCL → SCL (pin 5)
```

4. **Test with different I2C speed**
```python
# In settings.py or .env
HARDWARE__I2C_FREQUENCY=50000  # Reduce from 100000
```

### Servo Jitter or Not Moving

#### Symptoms
- Servos vibrate but don't move smoothly
- Servos don't respond
- Incorrect positions

#### Solutions

1. **Check power supply**
```
- Servos need separate 5-6V power supply
- Connect servo power to PCA9685 V+ terminal
- Share ground between Pi/Jetson and servo power
```

2. **Calibrate servos**
```bash
python scripts/calibrate_servos.py

# Set proper pulse widths (typical values):
# SG90: 500-2400 microseconds
# MG90S: 500-2400 microseconds
# MG995: 1000-2000 microseconds
```

3. **Adjust smoothing**
```bash
# In .env
SERVO__SMOOTHING_FACTOR=0.5  # Increase for smoother movement
SERVO__MOVEMENT_SPEED=0.03  # Reduce for slower movement
```

4. **Test individual servos**
```python
from chatterpi_ai.hardware import test_servo

# Test each channel
test_servo(channel=0, min_angle=0, max_angle=90)
```

### Camera Not Detected

#### Error Messages
```
[ERROR] No camera found at index 0
[ERROR] Failed to open video capture device
```

#### Solutions

1. **Check USB camera**
```bash
# List video devices
ls /dev/video*

# Test with v4l2
v4l2-ctl --list-devices

# Check USB connection
lsusb | grep -i camera
```

2. **Test with OpenCV**
```python
import cv2
cap = cv2.VideoCapture(0)
ret, frame = cap.read()
print(f"Camera working: {ret}")
cap.release()
```

3. **For RealSense cameras**
```bash
# Check RealSense is detected
rs-enumerate-devices

# Test with viewer
realsense-viewer

# Check permissions
sudo chmod 666 /dev/video*
```

4. **Try different camera index**
```bash
# In .env
VISION__CAMERA_INDEX=1  # Try 1, 2, etc.
```

## Software Issues

### OpenAI API Errors

#### Error Messages
```
[ERROR] OpenAI API key invalid
[ERROR] Rate limit exceeded
[ERROR] Connection timeout
```

#### Solutions

1. **Verify API key**
```bash
# Test API key
python scripts/test_openai.py

# Check format
echo $OPENAI__API_KEY  # Should start with sk-
```

2. **Handle rate limits**
```bash
# Enable caching to reduce API calls
OPENAI__ENABLE_RESPONSE_CACHING=true
OPENAI__ENABLE_LOCAL_WAKEWORD=true
```

3. **Check network connectivity**
```bash
# Test OpenAI API endpoint
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI__API_KEY"
```

4. **Use fallback mode**
```bash
# In .env, enable offline mode
OPENAI__OFFLINE_MODE=true  # Use pre-recorded responses
```

### Import Errors

#### Common Errors
```python
ModuleNotFoundError: No module named 'cv2'
ImportError: cannot import name 'VideoCapture'
```

#### Solutions

1. **Ensure virtual environment is activated**
```bash
source venv/bin/activate
which python  # Should show venv path
```

2. **Reinstall problematic packages**
```bash
# OpenCV
pip uninstall opencv-python opencv-python-headless
pip install opencv-python==4.9.0.80

# PyAudio
sudo apt-get install portaudio19-dev
pip install --upgrade pyaudio
```

3. **Platform-specific packages**
```bash
# Jetson
pip install jetson-stats

# Raspberry Pi
pip install RPi.GPIO gpiozero
```

### Memory Errors

#### Symptoms
- Out of memory errors
- System becomes unresponsive
- Killed processes

#### Solutions

1. **Reduce memory usage**
```bash
# In .env
VISION__RESOLUTION_WIDTH=640  # Reduce from 1280
VISION__RESOLUTION_HEIGHT=480  # Reduce from 720
VISION__MAX_TRACKED_FACES=5  # Reduce from 10
PERFORMANCE__MAX_MEMORY_MB=1024  # Set limit
```

2. **Enable swap (Raspberry Pi)**
```bash
# Increase swap size
sudo dphys-swapfile swapoff
sudo nano /etc/dphys-swapfile
# Set CONF_SWAPSIZE=2048
sudo dphys-swapfile setup
sudo dphys-swapfile swapon
```

3. **Optimize models**
```bash
# Enable quantization
PERFORMANCE__ENABLE_MODEL_QUANTIZATION=true
VISION__FACE_DETECTION_MODEL=yunet  # Lighter than mediapipe
```

## Performance Problems

### Low FPS / Slow Response

#### Symptoms
- Vision FPS below 10
- High latency in responses
- Jerky movements

#### Solutions

1. **Check CPU/GPU usage**
```bash
# Monitor resources
htop  # CPU usage
jtop  # Jetson GPU (install with: pip install jetson-stats)
vcgencmd get_throttled  # RPi throttling
```

2. **Optimize vision pipeline**
```bash
# Reduce resolution
VISION__RESOLUTION_WIDTH=640
VISION__RESOLUTION_HEIGHT=480
VISION__FPS=15

# Skip frames
VISION__FRAME_SKIP=2  # Process every 2nd frame

# Use lighter models
VISION__FACE_DETECTION_MODEL=yunet
VISION__ENABLE_EMOTION_DETECTION=false
```

3. **Enable GPU acceleration (Jetson)**
```bash
# Check CUDA is available
python -c "import torch; print(torch.cuda.is_available())"

# Enable in config
HARDWARE__ENABLE_CUDA=true
VISION__ENABLE_GPU_INFERENCE=true
```

4. **Reduce concurrent operations**
```bash
PERFORMANCE__WORKER_THREADS=2  # Reduce from 4
PERFORMANCE__MAX_CONCURRENT_TASKS=5  # Reduce from 10
```

### High CPU Temperature

#### Symptoms
- Temperature above 80°C
- Thermal throttling
- System shutdowns

#### Solutions

1. **Monitor temperature**
```bash
# Raspberry Pi
vcgencmd measure_temp

# Jetson
cat /sys/devices/virtual/thermal/thermal_zone*/temp

# Continuous monitoring
watch -n 1 vcgencmd measure_temp
```

2. **Improve cooling**
- Add heatsinks to CPU/GPU
- Install active cooling (fan)
- Improve case ventilation

3. **Reduce load**
```bash
# Enable thermal management
SAFETY__MONITOR_TEMPERATURE=true
SAFETY__MAX_CPU_TEMP_CELSIUS=75
SAFETY__MAX_GPU_TEMP_CELSIUS=80

# Reduce performance
PERFORMANCE__MAX_CPU_PERCENT=60
```

## Network & API Issues

### WebSocket Connection Failed

#### Error Messages
```
WebSocket connection failed: Connection refused
Failed to establish realtime connection
```

#### Solutions

1. **Check service is running**
```bash
# Check if web server is running
curl http://localhost:8000/api/status

# Check port is open
sudo netstat -tlnp | grep 8000
```

2. **Firewall settings**
```bash
# Allow port 8000
sudo ufw allow 8000

# Check firewall status
sudo ufw status
```

3. **CORS configuration**
```bash
# In .env
WEB_CORS_ORIGINS=["*"]  # Or specify your domain
```

### MQTT Connection Issues

#### Solutions

1. **Check MQTT broker**
```bash
# Install mosquitto
sudo apt install mosquitto mosquitto-clients

# Test connection
mosquitto_sub -t "chatterpi/status" -v
```

2. **Test publishing**
```bash
mosquitto_pub -t "chatterpi/command" -m '{"action":"trigger"}'
```

## Debug Tools

### Enable Debug Mode
```bash
# In .env
DEBUG=true
LOG_LEVEL=DEBUG

# Or via command line
python -m chatterpi_ai.main --debug
```

### Component Test Scripts
```bash
# Test individual components
python scripts/test_servos.py
python scripts/test_vision.py
python scripts/test_audio.py
python scripts/test_openai.py
python scripts/test_i2c.py
```

### Interactive Testing
```python
# Python REPL testing
python
>>> from chatterpi_ai import ChatterPi
>>> c = ChatterPi()
>>> c.servos.test_movement()
>>> c.vision.show_debug_window()
>>> c.audio.test_recording()
```

### Log Analysis
```bash
# Parse logs for errors
python scripts/analyze_logs.py logs/chatterpi.log

# Generate performance report
python scripts/performance_report.py

# Export metrics
python scripts/export_metrics.py --format csv
```

## Getting Help

### Before Asking for Help

1. **Run diagnostics**
```bash
python scripts/diagnostics.py --full > diagnostics.txt
```

2. **Collect information**
- System info (platform, OS version, Python version)
- Error messages and stack traces
- Configuration file (without API keys)
- Recent logs
- Steps to reproduce

3. **Check existing resources**
- [GitHub Issues](https://github.com/yourusername/ChatterPi/issues)
- [FAQ](FAQ.md)
- [API Documentation](API_REFERENCE.md)

### Reporting Issues

Create a GitHub issue with:
```markdown
**Environment:**
- Platform: [Jetson/RPi]
- OS: [Ubuntu/Raspberry Pi OS]
- Python: [version]
- ChatterPi: [version]

**Description:**
[Clear description of the issue]

**Steps to Reproduce:**
1. [First step]
2. [Second step]

**Expected Behavior:**
[What should happen]

**Actual Behavior:**
[What actually happens]

**Logs:**
```
[Relevant error messages]
```

**Diagnostics:**
[Output from diagnostics.py]
```

### Community Support

- **Discord**: [Join our server](https://discord.gg/chatterpi)
- **Forum**: [Community Forum](https://forum.chatterpi.com)
- **Reddit**: [r/ChatterPi](https://reddit.com/r/chatterpi)

### Emergency Recovery

If system is completely broken:

1. **Backup configuration**
```bash
cp .env .env.backup
cp -r logs logs_backup
```

2. **Reset to defaults**
```bash
git checkout -- .
cp .env.example .env
# Re-add your API key
```

3. **Clean reinstall**
```bash
rm -rf venv
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

4. **Factory reset (last resort)**
```bash
# Re-flash SD card with fresh OS
# Run setup script again
sudo ./setup_jetson.sh  # or setup_raspberry.sh
```

---

Still having issues? Open a [GitHub Issue](https://github.com/yourusername/ChatterPi/issues) or contact support.