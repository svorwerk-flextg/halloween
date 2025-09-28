# ChatterPi Eyes Deployment Guide

Production deployment configuration for ChatterPi Eyes AI Vision and Animation System.

## Supported Platforms

- **Jetson Orin Nano 8GB** - NVIDIA ARM platform with CUDA support
- **Raspberry Pi 5B 16GB** - ARM64 platform with GPIO/hardware support

## Quick Start

### Automated Installation (Recommended)

```bash
# Clone the repository
git clone https://github.com/ViennaMike/ChatterPi.git
cd ChatterPi/chatterpi_ai/eyes/deployment

# Run installation script
chmod +x install.sh
./install.sh
```

### Docker Deployment

```bash
# Copy environment configuration
cp .env.example .env
# Edit .env with your settings

# Build and start services
docker-compose -f docker-compose.eyes.yml up -d

# View logs
docker-compose -f docker-compose.eyes.yml logs -f chatterpi-eyes
```

### Manual Systemd Installation

```bash
# Install dependencies
sudo apt-get update
sudo apt-get install -y python3.11 python3-pip poetry redis-server

# Copy service files
sudo cp systemd/chatterpi-eyes.service /etc/systemd/system/
sudo cp config/production.yaml /etc/chatterpi/eyes/

# Enable and start service
sudo systemctl daemon-reload
sudo systemctl enable chatterpi-eyes.service
sudo systemctl start chatterpi-eyes.service
```

## Directory Structure

```
deployment/
├── install.sh                 # Automated installation script
├── .env.example               # Environment variables template
├── README.md                  # This file
│
├── config/
│   └── production.yaml        # Main production configuration
│
├── systemd/
│   ├── chatterpi-eyes.service        # Main systemd service
│   ├── chatterpi-eyes-health.service # Health check service
│   └── chatterpi-eyes-health.timer   # Health check timer
│
├── docker/
│   ├── Dockerfile.eyes        # Multi-stage Docker build
│   └── entrypoint.sh          # Container entrypoint script
│
├── scripts/
│   ├── health-check.sh        # Health monitoring script
│   ├── backup.sh              # Backup automation script
│   └── update.sh              # Auto-update script
│
└── monitoring/
    ├── prometheus.yml         # Prometheus configuration
    ├── grafana/               # Grafana dashboards
    └── alerts/                # Alert rules
```

## Configuration

### Essential Settings

Edit `/etc/chatterpi/eyes/production.yaml`:

```yaml
system:
  platform: "auto"  # auto, jetson, or rpi5

hardware:
  display:
    type: "spi_oled"  # Your display type
  servos:
    i2c_address: 0x40  # PCA9685 address
  camera:
    device: "/dev/video0"

network:
  websocket:
    port: 8080
  http_api:
    port: 8081
```

### Hardware Permissions

The installer automatically configures permissions, but you can manually set:

```bash
# Add user to hardware groups
sudo usermod -a -G i2c,spi,gpio,video,audio chatterpi

# Enable interfaces (Raspberry Pi)
sudo raspi-config nonint do_i2c 0
sudo raspi-config nonint do_spi 0

# Set device permissions
sudo chmod 666 /dev/i2c-*
sudo chmod 666 /dev/spidev*
```

## Service Management

### Systemd Commands

```bash
# Service control
sudo systemctl start chatterpi-eyes    # Start service
sudo systemctl stop chatterpi-eyes     # Stop service
sudo systemctl restart chatterpi-eyes  # Restart service
sudo systemctl status chatterpi-eyes   # Check status

# View logs
sudo journalctl -u chatterpi-eyes -f   # Follow logs
sudo journalctl -u chatterpi-eyes --since "1 hour ago"

# Enable/disable autostart
sudo systemctl enable chatterpi-eyes   # Enable autostart
sudo systemctl disable chatterpi-eyes  # Disable autostart
```

### Docker Commands

```bash
# Container management
docker-compose up -d          # Start all services
docker-compose down           # Stop all services
docker-compose restart        # Restart services
docker-compose ps             # List services

# Logs
docker-compose logs -f chatterpi-eyes
docker-compose logs --tail=100 chatterpi-eyes

# Shell access
docker exec -it chatterpi-eyes /bin/bash
```

## Monitoring

### Health Checks

Health checks run automatically every 5 minutes via systemd timer:

```bash
# Manual health check
/opt/chatterpi/eyes/scripts/health-check.sh

# View health check logs
sudo journalctl -u chatterpi-eyes-health -f
```

### Metrics

Prometheus metrics available at: http://localhost:9090/metrics

### Grafana Dashboards

Access at: http://localhost:3000 (admin/admin)

Pre-configured dashboards:
- System Overview
- Hardware Status
- Application Metrics
- Network Activity

## Backup & Recovery

### Automated Backups

Backups run daily at 2 AM via cron:

```bash
# Manual backup
sudo /opt/chatterpi/eyes/scripts/backup.sh

# Restore from backup
tar -xzf /var/backups/chatterpi/chatterpi_eyes_backup_*.tar.gz
```

### Backup Contents

- Configuration files (`/etc/chatterpi/eyes`)
- Logs (`/var/log/chatterpi/eyes`)
- Application data (`/opt/chatterpi/eyes/data`)
- Database dumps (if PostgreSQL enabled)
- Redis snapshots (if Redis enabled)

## Updates

### Auto-Update

Auto-update runs daily via systemd timer:

```bash
# Manual update
sudo /opt/chatterpi/eyes/scripts/update.sh

# Disable auto-update
sudo systemctl disable chatterpi-eyes-update.timer
```

### Manual Update

```bash
cd /opt/chatterpi/eyes
sudo -u chatterpi git pull origin main
sudo -u chatterpi poetry install --no-dev
sudo systemctl restart chatterpi-eyes
```

## Troubleshooting

### Common Issues

#### Service Won't Start

```bash
# Check service status
sudo systemctl status chatterpi-eyes

# Check for configuration errors
/opt/chatterpi/eyes/.venv/bin/python -m chatterpi_ai.eyes.config.validate

# Check permissions
ls -la /dev/i2c-* /dev/spidev* /dev/video*
```

#### Hardware Not Detected

```bash
# Scan I2C bus
i2cdetect -y 1

# Check SPI
ls -la /dev/spidev*

# Check camera
v4l2-ctl --list-devices
```

#### High Resource Usage

```bash
# Check resource usage
htop

# Check service limits
systemctl show chatterpi-eyes | grep -i limit

# Adjust memory limits in service file
sudo systemctl edit chatterpi-eyes
```

### Debug Mode

Enable debug logging:

```yaml
# /etc/chatterpi/eyes/production.yaml
logging:
  level: "DEBUG"
development:
  debug:
    enabled: true
    verbose_logging: true
```

### Recovery

If the system becomes unresponsive:

```bash
# Emergency stop
sudo systemctl stop chatterpi-eyes

# Clear cache
redis-cli FLUSHALL

# Reset to defaults
sudo cp deployment/config/production.yaml /etc/chatterpi/eyes/

# Restart
sudo systemctl start chatterpi-eyes
```

## Performance Optimization

### Jetson Optimization

```bash
# Set maximum performance mode
sudo nvpmodel -m 0
sudo jetson_clocks

# Monitor GPU usage
tegrastats
```

### Raspberry Pi Optimization

```bash
# Increase GPU memory split
echo "gpu_mem=256" | sudo tee -a /boot/firmware/config.txt

# Enable hardware acceleration
echo "dtoverlay=vc4-kms-v3d" | sudo tee -a /boot/firmware/config.txt

# Reboot to apply
sudo reboot
```

## Security

### Firewall Configuration

```bash
# Allow required ports
sudo ufw allow 8080/tcp comment 'ChatterPi WebSocket'
sudo ufw allow 8081/tcp comment 'ChatterPi API'
sudo ufw allow 5555/udp comment 'ChatterPi UDP'

# Enable firewall
sudo ufw enable
```

### API Authentication

Generate secure keys:

```bash
# Generate secret key
openssl rand -hex 32

# Update configuration
sudo nano /etc/chatterpi/eyes/production.yaml
```

### SSL/TLS Setup

For production deployments with SSL:

```bash
# Generate certificate
sudo certbot certonly --standalone -d your-domain.com

# Update configuration
ssl:
  enabled: true
  cert_file: "/etc/letsencrypt/live/your-domain.com/fullchain.pem"
  key_file: "/etc/letsencrypt/live/your-domain.com/privkey.pem"
```

## Network Interfaces

### WebSocket API

Connect at: `ws://localhost:8080`

```javascript
const ws = new WebSocket('ws://localhost:8080');
ws.on('message', (data) => console.log(data));
ws.send(JSON.stringify({command: 'look_at', x: 0.5, y: 0.5}));
```

### HTTP REST API

Base URL: `http://localhost:8081`

```bash
# Health check
curl http://localhost:8081/health

# Get status
curl http://localhost:8081/api/status

# Send command
curl -X POST http://localhost:8081/api/command \
  -H "Content-Type: application/json" \
  -d '{"action": "set_emotion", "emotion": "happy"}'
```

### UDP Control

Port: `5555`

```python
import socket
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.sendto(b'{"cmd": "blink"}', ('localhost', 5555))
```

### MQTT Topics

- Commands: `chatterpi/eyes/command`
- Status: `chatterpi/eyes/status`
- Telemetry: `chatterpi/eyes/telemetry`

## Support

For issues or questions:

1. Check logs: `sudo journalctl -u chatterpi-eyes -n 100`
2. Run health check: `sudo ./scripts/health-check.sh`
3. Review configuration: `cat /etc/chatterpi/eyes/production.yaml`
4. Open issue: https://github.com/ViennaMike/ChatterPi/issues

## License

See main project LICENSE file.