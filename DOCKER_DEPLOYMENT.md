# ChatterPi AI Docker Deployment Guide

This guide covers deploying the ChatterPi AI animatronic system using Docker on both NVIDIA Jetson and Raspberry Pi platforms.

## Prerequisites

### Hardware Requirements

#### Jetson Orin Nano / Jetson Nano
- JetPack SDK 5.0+ installed
- NVIDIA Container Runtime configured
- 8GB+ RAM recommended
- 32GB+ storage

#### Raspberry Pi 5
- Raspberry Pi OS (64-bit) Bookworm or later
- Docker and Docker Compose installed
- 8GB RAM model recommended
- 32GB+ SD card

### Software Requirements
- Docker Engine 24.0+
- Docker Compose 2.20+
- Git
- Python 3.11 (for local development)

## Quick Start

### 1. Clone the Repository
```bash
git clone https://github.com/ViennaMike/ChatterPi.git
cd ChatterPi
```

### 2. Configure Environment
```bash
# Copy example environment file
cp .env.example .env

# Edit configuration (required: set OPENAI_API_KEY)
nano .env
```

### 3. Build the Docker Image

#### For Jetson (with CUDA):
```bash
./scripts/docker-build.sh --platform jetson --target production
```

#### For Raspberry Pi:
```bash
./scripts/docker-build.sh --platform raspberry --target production
```

### 4. Start the Services
```bash
# Production mode
docker-compose up -d

# View logs
docker-compose logs -f chatterpi
```

### 5. Access the Application
- Web Interface: http://localhost:8000
- API Documentation: http://localhost:8000/docs
- Metrics: http://localhost:9090/metrics

## Detailed Configuration

### Platform-Specific Settings

#### Jetson Configuration
```bash
# .env settings for Jetson
PLATFORM=jetson
DOCKER_RUNTIME=nvidia
HARDWARE_PLATFORM=jetson_orin_nano
ENABLE_CUDA=true
INFERENCE_DEVICE=cuda
```

#### Raspberry Pi Configuration
```bash
# .env settings for Raspberry Pi
PLATFORM=raspberry
DOCKER_RUNTIME=runc
HARDWARE_PLATFORM=raspberry_pi5
ENABLE_CUDA=false
INFERENCE_DEVICE=cpu
```

### Hardware Access

The Docker configuration provides access to:
- **I2C Bus**: For servo control via PCA9685
- **Camera**: USB or CSI camera at `/dev/video0`
- **Audio**: ALSA devices for input/output
- **GPIO**: For additional hardware control

### Volume Mounts

| Host Path | Container Path | Purpose |
|-----------|---------------|---------|
| `./logs` | `/app/logs` | Application logs |
| `./data` | `/app/data` | Persistent data |
| `./models` | `/app/models` | ML models |
| `./config` | `/app/config` | Configuration files |

## Development Workflow

### 1. Build Development Image
```bash
./scripts/docker-build.sh --platform jetson --target development
```

### 2. Start Development Services
```bash
# Start with hot reload and debugging tools
docker-compose --profile dev up chatterpi-dev

# Access Jupyter Lab
# http://localhost:8888 (token: chatterpi)

# Remote debugging port
# localhost:5678
```

### 3. Run Tests
```bash
# Run test suite
docker-compose --profile test up test

# View coverage report
open coverage/index.html
```

## Multi-Stage Build Process

The Dockerfile implements a multi-stage build:

1. **Base Stage**: Common dependencies for all platforms
2. **Platform Stages**: Jetson or Raspberry Pi specific packages
3. **Builder Stage**: Python dependencies installation
4. **Development Stage**: Additional development tools
5. **Production Stage**: Optimized runtime image

### Build Arguments

| Argument | Default | Options |
|----------|---------|---------|
| `PLATFORM` | jetson | jetson, raspberry |
| `PYTHON_VERSION` | 3.11 | 3.10, 3.11 |
| `POETRY_VERSION` | 1.7.1 | Any Poetry version |

## Container Management

### Basic Commands
```bash
# Start services
docker-compose up -d

# Stop services
docker-compose down

# Restart a service
docker-compose restart chatterpi

# View logs
docker-compose logs -f chatterpi

# Execute command in container
docker-compose exec chatterpi bash

# Update and rebuild
docker-compose pull
docker-compose build --no-cache
docker-compose up -d
```

### Health Monitoring
```bash
# Check container health
docker inspect chatterpi-ai | jq '.[0].State.Health'

# Monitor resource usage
docker stats chatterpi-ai

# View container processes
docker-compose top
```

## Networking

### Host Network Mode (Default)
- Required for UDP audio streaming
- Enables MQTT communication
- Direct hardware access
- No port mapping needed

### Bridge Network Mode (Alternative)
```yaml
# In docker-compose.yml, comment out:
# network_mode: host

# Uncomment:
networks:
  - chatterpi-network
```

## Resource Management

### Memory Limits
```bash
# Configure in .env
MEMORY_LIMIT=8G      # Maximum memory
MEMORY_RESERVATION=2G # Reserved memory
```

### CPU Limits
```bash
CPU_LIMIT=4  # Number of CPUs
```

### GPU Access (Jetson Only)
```bash
GPU_COUNT=1  # Number of GPUs
```

## Troubleshooting

### Common Issues

#### 1. I2C Access Denied
```bash
# Add user to i2c group
sudo usermod -aG i2c $USER

# Verify I2C devices
ls -la /dev/i2c*
```

#### 2. Camera Not Found
```bash
# Check camera device
ls -la /dev/video*

# Test camera
docker-compose exec chatterpi v4l2-ctl --list-devices
```

#### 3. Audio Issues
```bash
# List audio devices
docker-compose exec chatterpi aplay -l
docker-compose exec chatterpi arecord -l

# Test audio
docker-compose exec chatterpi speaker-test
```

#### 4. CUDA Not Available (Jetson)
```bash
# Verify NVIDIA runtime
docker info | grep nvidia

# Check CUDA in container
docker-compose exec chatterpi python -c "import torch; print(torch.cuda.is_available())"
```

### Debug Mode
```bash
# Enable debug logging
echo "DEBUG=true" >> .env
echo "LOG_LEVEL=DEBUG" >> .env

# Restart with debug mode
docker-compose down
docker-compose up
```

### Performance Optimization

#### 1. Build Cache
```bash
# Use BuildKit for better caching
DOCKER_BUILDKIT=1 docker-compose build
```

#### 2. Layer Optimization
```bash
# Analyze image layers
docker history chatterpi-ai:latest
```

#### 3. Multi-Platform Builds
```bash
# Build for multiple platforms
docker buildx build \
  --platform linux/arm64 \
  --build-arg PLATFORM=jetson \
  -t chatterpi-ai:jetson .
```

## Production Deployment

### Security Hardening
1. Run as non-root user (already configured)
2. Use secrets for sensitive data
3. Enable TLS/HTTPS
4. Implement rate limiting
5. Regular security updates

### Monitoring Setup
```bash
# Prometheus metrics available at
http://localhost:9090/metrics

# Configure Grafana dashboard
docker-compose -f docker-compose.monitoring.yml up -d
```

### Backup Strategy
```bash
# Backup volumes
docker run --rm \
  -v chatterpi_data:/data \
  -v $(pwd)/backups:/backup \
  alpine tar czf /backup/data-$(date +%Y%m%d).tar.gz -C /data .
```

### Rolling Updates
```bash
# Build new image
./scripts/docker-build.sh --platform jetson --tag v2.1.0

# Update compose file
sed -i 's/:latest/:v2.1.0/g' docker-compose.yml

# Deploy with zero downtime
docker-compose up -d --no-deps --build chatterpi
```

## Advanced Configuration

### Custom Dockerfile
```dockerfile
# Create Dockerfile.custom
FROM chatterpi-ai:latest

# Add custom packages
RUN pip install custom-package

# Override entrypoint
CMD ["python", "-m", "custom_module"]
```

### Docker Compose Override
```yaml
# docker-compose.override.yml
services:
  chatterpi:
    environment:
      - CUSTOM_VAR=value
    volumes:
      - ./custom:/app/custom
```

## Support

For issues and questions:
1. Check the [GitHub Issues](https://github.com/ViennaMike/ChatterPi/issues)
2. Review container logs: `docker-compose logs chatterpi`
3. Enable debug mode for detailed logging
4. Join the community Discord server

## License

This Docker configuration is part of the ChatterPi project and follows the same license terms.