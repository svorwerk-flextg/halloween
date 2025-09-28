# ChatterPi Deployment Validation Checklist

## 🎯 System Readiness Assessment

This checklist ensures your ChatterPi animatronic system is fully configured and ready for deployment.

---

## ⚡ Pre-Deployment Power Verification

### Power Supply Calculations
- **12V/10A PSU Total Budget**: 120W available
- **Component Power Draw**:
  ```
  DS3218 Servos (x2):      30W peak (15W each under load)
  SG90/MG90S Servos (x9):    9W peak (1W each)
  PCA9685 Controller:        0.5W
  Jetson Orin Nano:         25W (19V @ 1.3A via boost)
  RealSense D435i:           3.5W (USB powered)
  ESP32-CAM:                 1.5W
  Display System:            2W
  Cooling Fans (x2):         3W (12V @ 0.25A total)
  Buck Converters:           5W losses (85% efficiency)
  --------------------------------------------------
  Total Peak Draw:          ~80W (67% of capacity) ✅
  ```

### Voltage Test Points
- [ ] 12V at main distribution block (11.5-12.5V)
- [ ] 19V at Jetson barrel jack (18.5-19.5V) - JETSON ONLY
- [ ] 5V at PCA9685 V+ terminals (4.75-5.25V)
- [ ] 3.3V at display VCC pins (3.2-3.4V)
- [ ] 5V at USB hub output (4.75-5.25V)

---

## 🔧 Hardware Assembly Verification

### I2C Bus Connectivity
```bash
# Test I2C devices are detected
sudo i2cdetect -y 1  # RPi
sudo i2cdetect -y 0  # Jetson

# Expected output:
# 0x40 - PCA9685 Servo Controller
```

### SPI Display Test
```bash
# Verify SPI devices exist
ls /dev/spidev*

# RPi Expected: /dev/spidev0.0, /dev/spidev0.1
# Jetson Expected: /dev/spidev0.0, /dev/spidev1.0
```

### GPIO Pin Verification
```bash
# Run complete hardware test
cd /Users/StephenVorwerk/ChatterPi
python3 scripts/test_hardware_complete.py --verbose
```

---

## 🧠 Software System Checks

### Core Integration Tests
```bash
# Test event bus communication
python3 -m pytest tests/test_event_bus.py -v

# Test servo controller
python3 -m pytest tests/test_servo_controller.py -v

# Test vision system
python3 -m pytest tests/test_vision_system.py -v

# Test system integrator
python3 -m pytest tests/test_system_integration.py -v
```

### Subsystem Validation
- [ ] **Eyes Display System**
  ```bash
  python3 -c "from chatterpi_ai.eyes.integration import EyesIntegration; eyes = EyesIntegration(); eyes.test_pattern()"
  ```

- [ ] **Servo Movement**
  ```bash
  python3 scripts/center_all_servos.py  # Center before testing
  python3 scripts/test_servo_movement.py  # Test each servo
  ```

- [ ] **RealSense Camera**
  ```bash
  realsense-viewer  # Verify depth and RGB streams
  ```

- [ ] **ESP32-CAM Connection**
  ```bash
  curl http://192.168.1.100/capture  # Replace with ESP32 IP
  ```

- [ ] **OpenAI API Connection**
  ```bash
  python3 scripts/test_openai_connection.py
  ```

---

## 🔄 System Integration Tests

### Event Flow Validation
1. **Vision → Tracking → Servos**
   ```bash
   python3 scripts/test_tracking_pipeline.py
   ```
   - [ ] Face detected by RealSense
   - [ ] Tracking target published to event bus
   - [ ] Servos respond to tracking commands
   - [ ] Eyes follow servo movements

2. **Audio → Animation → Display**
   ```bash
   python3 scripts/test_speech_animation.py
   ```
   - [ ] Speech triggers jaw movements
   - [ ] Emotions update eye displays
   - [ ] Procedural animations active

3. **Network → Control → Feedback**
   ```bash
   # UDP test (port 5005)
   python3 scripts/test_udp_control.py

   # MQTT test
   python3 scripts/test_mqtt_control.py
   ```
   - [ ] UDP commands received and processed
   - [ ] MQTT subscriptions working
   - [ ] Telemetry published correctly

---

## 📊 Performance Benchmarks

### Latency Requirements
- [ ] Vision to servo response: < 50ms
- [ ] Speech to jaw movement: < 30ms
- [ ] Eye display update: 60 FPS minimum
- [ ] Event bus message delivery: < 5ms

### Resource Usage Limits
- [ ] CPU usage < 70% during operation
- [ ] Memory usage < 4GB (Jetson) / 8GB (RPi)
- [ ] GPU usage < 80% (display rendering)
- [ ] Temperature < 70°C under load

---

## 🚨 Safety Checks

### Emergency Stop System
- [ ] Stop button wired to GPIO 24
- [ ] Interrupts configured correctly
- [ ] Servo power cut on activation
- [ ] System enters safe mode

### Thermal Management
- [ ] Fans activate at 50°C
- [ ] Thermal throttling at 75°C
- [ ] Shutdown at 85°C
- [ ] Heat sinks properly attached

### Mechanical Safety
- [ ] Servo limits configured
- [ ] No binding at extremes
- [ ] Smooth movement throughout range
- [ ] Secure mounting of all components

---

## 🔐 Network Security

### API Configuration
- [ ] OpenAI API key in environment variables
- [ ] MQTT credentials configured
- [ ] Network ports restricted to local only
- [ ] SSL/TLS enabled where applicable

### Access Control
- [ ] SSH keys configured (no password auth)
- [ ] Firewall rules in place
- [ ] Unnecessary services disabled
- [ ] Regular security updates scheduled

---

## 📝 Final Pre-Launch Checklist

### System State
- [ ] All tests passing
- [ ] No error messages in logs
- [ ] Performance within limits
- [ ] Safety systems verified

### Documentation Review
- [ ] Hardware assembly guide followed
- [ ] Pin connections match configuration
- [ ] Software configured for correct platform
- [ ] Emergency procedures documented

### Operational Readiness
- [ ] Operators trained on emergency stop
- [ ] Monitoring dashboard accessible
- [ ] Backup power available (optional)
- [ ] Spare components on hand

---

## 🚀 Launch Sequence

```bash
# 1. Start system monitor
python3 scripts/system_monitor.py &

# 2. Initialize hardware
python3 scripts/initialize_hardware.py

# 3. Start main orchestrator
python3 -m chatterpi_ai.core.orchestrator_v2

# 4. Verify all subsystems online
python3 scripts/verify_subsystems.py

# 5. Enable interactive mode
python3 scripts/enable_interaction.py
```

---

## ⚠️ Troubleshooting Quick Reference

| Symptom | Check | Solution |
|---------|-------|----------|
| No servo movement | PCA9685 power, I2C connection | Verify 5V on V+, run i2cdetect |
| Display blank | SPI connection, GPIO pins | Check wiring, test with simple script |
| Vision not working | RealSense USB, power | Try different USB port, check 5V |
| No audio response | API key, network | Verify credentials, check connection |
| System overheating | Fan operation, load | Clean fans, reduce workload |
| Erratic behavior | Power stability | Check voltages under load |

---

## 📞 Support Resources

- **GitHub Issues**: https://github.com/yourusername/ChatterPi/issues
- **Documentation**: `/docs/` directory
- **Hardware Guide**: `HARDWARE_ASSEMBLY_GUIDE.md`
- **API Reference**: `docs/api_reference.md`
- **Community Discord**: [Join Server]

---

**Remember**: Always test in a safe environment before public deployment!