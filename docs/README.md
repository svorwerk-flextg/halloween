# ChatterPi AI Documentation

Welcome to the ChatterPi AI documentation! This guide covers everything you need to know about setting up, configuring, and operating the ChatterPi animatronic control system.

## 📚 Documentation Overview

### Getting Started
- **[Setup Guide](SETUP_GUIDE.md)** - Complete hardware and software setup instructions
- **[Quick Start](../README.md#-quick-start)** - Get up and running quickly

### Technical Documentation
- **[System Architecture](ARCHITECTURE.md)** - Detailed system design and components
- **[API Reference](API_REFERENCE.md)** - REST API, WebSocket, and protocol documentation
- **[Configuration Guide](CONFIGURATION.md)** - All configuration options explained

### Operation & Maintenance
- **[Troubleshooting](TROUBLESHOOTING.md)** - Common issues and solutions
- **[Performance Tuning](PERFORMANCE.md)** - Optimization tips and benchmarks
- **[Safety Guidelines](SAFETY.md)** - Important safety information

### Development
- **[Contributing](../CONTRIBUTING.md)** - How to contribute to the project
- **[Testing](TESTING.md)** - Running and writing tests
- **[Plugin Development](PLUGINS.md)** - Creating custom plugins and extensions

## 🎯 Quick Navigation

| Need to... | Go to... |
|------------|----------|
| Install on Jetson | [Jetson Setup](SETUP_GUIDE.md#nvidia-jetson-setup) |
| Install on Raspberry Pi | [RPi Setup](SETUP_GUIDE.md#raspberry-pi-setup) |
| Configure OpenAI | [AI Configuration](CONFIGURATION.md#openai-configuration) |
| Set up servos | [Hardware Setup](SETUP_GUIDE.md#servo-configuration) |
| Use the API | [API Reference](API_REFERENCE.md) |
| Fix an issue | [Troubleshooting](TROUBLESHOOTING.md) |
| Optimize performance | [Performance Tuning](PERFORMANCE.md) |

## 📋 System Requirements

### Minimum Requirements
- **Processor**: ARM Cortex-A53 or better
- **RAM**: 2GB minimum, 4GB recommended
- **Storage**: 16GB SD card minimum
- **OS**: Ubuntu 20.04+ or Raspberry Pi OS
- **Python**: 3.11 or higher

### Recommended Hardware
- **Platform**: NVIDIA Jetson Orin Nano or Raspberry Pi 5
- **Camera**: Intel RealSense D435/D455
- **Servo Controller**: PCA9685 16-channel PWM
- **Display**: SSD1306 OLED (128x64)
- **Audio**: USB audio interface with microphone

## 🔗 External Resources

- **[OpenAI Realtime API Docs](https://platform.openai.com/docs/guides/realtime)**
- **[Intel RealSense SDK](https://github.com/IntelRealSense/librealsense)**
- **[Adafruit PCA9685 Guide](https://learn.adafruit.com/16-channel-pwm-servo-driver)**
- **[NVIDIA Jetson Documentation](https://developer.nvidia.com/embedded/learn/tutorials)**

## 💡 Tips for New Users

1. **Start with Mock Mode**: Test the system without hardware using `HARDWARE__PLATFORM=mock`
2. **Use the Web UI**: Access `http://your-ip:8000` for easy configuration
3. **Monitor Logs**: Check `/logs/chatterpi.log` for detailed system information
4. **Test Components**: Use the built-in test scripts in `/scripts/test_*.py`
5. **Join the Community**: Share your builds and get help in our forums

## 🚨 Important Notes

- Always configure the **emergency stop** for safety
- Set appropriate **volume limits** for your environment
- Enable **privacy mode** when recording is not desired
- Use **child-safe mode** for family-friendly events
- Monitor **temperature** on intensive workloads

## 📝 Version History

- **v2.0.0** - Current version with OpenAI Realtime API
- **v1.5.0** - Added RealSense depth camera support
- **v1.0.0** - Initial release with basic servo control

---

For the latest updates and community support, visit our [GitHub repository](https://github.com/yourusername/ChatterPi).