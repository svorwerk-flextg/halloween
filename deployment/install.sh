#!/bin/bash

# ChatterPi Complete System Installation Script
# Supports Jetson Orin Nano and Raspberry Pi 5
# Halloween 2024 Production Release

set -e

# Color codes for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Configuration
CHATTERPI_HOME="/opt/chatterpi"
CHATTERPI_USER="chatterpi"
BACKUP_DIR="/var/backups/chatterpi"
LOG_FILE="/var/log/chatterpi_install.log"

# Platform detection
detect_platform() {
    if [ -f /etc/nv_tegra_release ]; then
        echo "jetson"
    elif [ -f /proc/device-tree/model ] && grep -q "Raspberry Pi 5" /proc/device-tree/model; then
        echo "raspberry"
    else
        echo "unknown"
    fi
}

# Logging functions
log() {
    echo -e "${GREEN}[$(date +'%Y-%m-%d %H:%M:%S')]${NC} $1" | tee -a "$LOG_FILE"
}

error() {
    echo -e "${RED}[ERROR]${NC} $1" | tee -a "$LOG_FILE"
    exit 1
}

warn() {
    echo -e "${YELLOW}[WARNING]${NC} $1" | tee -a "$LOG_FILE"
}

info() {
    echo -e "${BLUE}[INFO]${NC} $1" | tee -a "$LOG_FILE"
}

# Check if running as root
check_root() {
    if [ "$EUID" -ne 0 ]; then
        error "This script must be run as root"
    fi
}

# Create system user
create_user() {
    log "Creating ChatterPi system user..."

    if id "$CHATTERPI_USER" &>/dev/null; then
        warn "User $CHATTERPI_USER already exists"
    else
        useradd -r -s /bin/bash -d "$CHATTERPI_HOME" -m "$CHATTERPI_USER"
        usermod -aG docker,audio,video,i2c,gpio,dialout "$CHATTERPI_USER" 2>/dev/null || true
        log "User $CHATTERPI_USER created"
    fi
}

# Install system dependencies
install_dependencies() {
    local platform=$1

    log "Installing system dependencies for $platform..."

    # Update package list
    apt-get update

    # Common dependencies
    apt-get install -y \
        curl \
        wget \
        git \
        build-essential \
        python3-pip \
        python3-venv \
        i2c-tools \
        alsa-utils \
        v4l-utils \
        usbutils \
        htop \
        nano \
        jq \
        rsync \
        cron

    # Platform-specific dependencies
    if [ "$platform" = "jetson" ]; then
        install_jetson_deps
    elif [ "$platform" = "raspberry" ]; then
        install_raspberry_deps
    fi

    log "Dependencies installed"
}

# Jetson-specific installation
install_jetson_deps() {
    log "Installing Jetson-specific dependencies..."

    # Check CUDA installation
    if ! command -v nvcc &> /dev/null; then
        warn "CUDA not found. Please install JetPack SDK"
    fi

    # Install Jetson stats
    pip3 install jetson-stats

    # Configure power mode
    if [ -f /usr/bin/nvpmodel ]; then
        nvpmodel -m 0  # Max performance mode
        log "Jetson power mode set to maximum performance"
    fi

    # Install PyTorch for Jetson
    wget -q -O torch-2.0.0-cp310-cp310-linux_aarch64.whl \
        https://developer.download.nvidia.com/compute/redist/jp/v50/pytorch/torch-2.0.0+nv23.05-cp310-cp310-linux_aarch64.whl
    pip3 install torch-2.0.0-cp310-cp310-linux_aarch64.whl
    rm torch-2.0.0-cp310-cp310-linux_aarch64.whl
}

# Raspberry Pi-specific installation
install_raspberry_deps() {
    log "Installing Raspberry Pi-specific dependencies..."

    # Enable I2C
    if ! grep -q "^i2c-dev" /etc/modules; then
        echo "i2c-dev" >> /etc/modules
    fi

    # Enable hardware interfaces
    raspi-config nonint do_i2c 0      # Enable I2C
    raspi-config nonint do_camera 0    # Enable camera
    raspi-config nonint do_spi 0       # Enable SPI

    # Install RPi.GPIO
    apt-get install -y python3-rpi.gpio

    # Configure GPU memory split
    if ! grep -q "gpu_mem" /boot/config.txt; then
        echo "gpu_mem=128" >> /boot/config.txt
    fi

    # Install CircuitPython libraries
    pip3 install adafruit-circuitpython-servokit
    pip3 install adafruit-circuitpython-ssd1306

    log "Raspberry Pi configuration complete"
}

# Install Docker
install_docker() {
    log "Installing Docker..."

    if command -v docker &> /dev/null; then
        warn "Docker already installed"
        return
    fi

    # Install Docker
    curl -fsSL https://get.docker.com -o get-docker.sh
    sh get-docker.sh
    rm get-docker.sh

    # Install Docker Compose
    apt-get install -y docker-compose-plugin

    # Configure Docker for GPU support (Jetson)
    if [ "$PLATFORM" = "jetson" ]; then
        apt-get install -y nvidia-container-toolkit
        nvidia-ctk runtime configure --runtime=docker
        systemctl restart docker
    fi

    log "Docker installed"
}

# Setup ChatterPi application
setup_application() {
    log "Setting up ChatterPi application..."

    # Create directory structure
    mkdir -p "$CHATTERPI_HOME"/{data,logs,models,config,backups,scripts}

    # Clone or update repository
    if [ -d "$CHATTERPI_HOME/app" ]; then
        cd "$CHATTERPI_HOME/app"
        git pull
    else
        git clone https://github.com/ViennaMike/ChatterPi.git "$CHATTERPI_HOME/app"
    fi

    # Copy deployment files
    cp -r "$CHATTERPI_HOME/app/deployment/"* "$CHATTERPI_HOME/"

    # Set permissions
    chown -R "$CHATTERPI_USER:$CHATTERPI_USER" "$CHATTERPI_HOME"
    chmod 755 "$CHATTERPI_HOME/scripts/"*.sh

    log "Application setup complete"
}

# Configure hardware
configure_hardware() {
    local platform=$1

    log "Configuring hardware for $platform..."

    # Test I2C
    if i2cdetect -y 1 | grep -q "40"; then
        log "Servo controller detected at 0x40"
    else
        warn "Servo controller not detected on I2C bus"
    fi

    # Test camera
    if [ "$platform" = "jetson" ]; then
        if lsusb | grep -q "RealSense"; then
            log "RealSense camera detected"
        else
            warn "RealSense camera not detected"
        fi
    fi

    # Configure audio
    if aplay -l | grep -q "USB Audio"; then
        log "USB audio device detected"
    else
        warn "No USB audio device detected"
    fi

    # Test GPIO (platform-specific)
    if [ "$platform" = "raspberry" ]; then
        python3 -c "import RPi.GPIO as GPIO; GPIO.setmode(GPIO.BCM)" 2>/dev/null && \
            log "GPIO access confirmed" || warn "GPIO access failed"
    fi
}

# Setup environment configuration
setup_environment() {
    log "Setting up environment configuration..."

    # Create production environment file
    cat > "$CHATTERPI_HOME/config/production.env" << EOF
# ChatterPi Production Configuration
# Generated on $(date)

# Platform
PLATFORM=$PLATFORM
DEVICE_NAME=$(hostname)

# OpenAI Configuration
OPENAI_API_KEY=${OPENAI_API_KEY:-your_api_key_here}
OPENAI_MODEL=gpt-4o-realtime-preview-2024-10-01

# Hardware Configuration
I2C_BUS=1
CAMERA_TYPE=${CAMERA_TYPE:-realsense}
OLED_ENABLED=true
GPIO_MODE=BCM

# Performance
ENABLE_CUDA=$([ "$PLATFORM" = "jetson" ] && echo "true" || echo "false")
GPU_MEMORY_FRACTION=0.8
THREAD_POOL_SIZE=4

# Monitoring
GRAFANA_PASSWORD=chatterpi
BACKUP_RETENTION_DAYS=7

# Docker
DOCKER_RUNTIME=$([ "$PLATFORM" = "jetson" ] && echo "nvidia" || echo "runc")
MEMORY_LIMIT=$([ "$PLATFORM" = "jetson" ] && echo "6G" || echo "4G")
CPU_LIMIT=4
EOF

    # Create other configuration files
    create_config_files

    log "Environment configuration complete"
}

# Create configuration files
create_config_files() {
    # Redis configuration
    cat > "$CHATTERPI_HOME/config/redis.conf" << 'EOF'
bind 127.0.0.1
protected-mode yes
port 6379
timeout 300
tcp-keepalive 300
databases 16
save 900 1
save 300 10
save 60 10000
stop-writes-on-bgsave-error yes
rdbcompression yes
rdbchecksum yes
dir /data
maxmemory 512mb
maxmemory-policy allkeys-lru
EOF

    # Mosquitto configuration
    cat > "$CHATTERPI_HOME/config/mosquitto.conf" << 'EOF'
listener 1883
protocol mqtt
listener 9001
protocol websockets
allow_anonymous true
persistence true
persistence_location /mosquitto/data
log_dest stdout
log_type error
log_type warning
log_type notice
log_type information
EOF

    # Prometheus configuration
    cat > "$CHATTERPI_HOME/config/prometheus.yml" << 'EOF'
global:
  scrape_interval: 15s
  evaluation_interval: 15s

alerting:
  alertmanagers:
    - static_configs:
        - targets: []

rule_files:
  - /etc/prometheus/alerts.yml

scrape_configs:
  - job_name: 'chatterpi'
    static_configs:
      - targets: ['localhost:9090']
        labels:
          instance: 'main'

  - job_name: 'node'
    static_configs:
      - targets: ['localhost:9100']

  - job_name: 'redis'
    static_configs:
      - targets: ['localhost:6379']
EOF

    # Alerts configuration
    cat > "$CHATTERPI_HOME/config/alerts.yml" << 'EOF'
groups:
- name: chatterpi_alerts
  interval: 30s
  rules:
  - alert: ServiceDown
    expr: up == 0
    for: 1m
    annotations:
      summary: "Service {{ $labels.job }} is down"

  - alert: HighMemoryUsage
    expr: (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) > 0.9
    for: 5m
    annotations:
      summary: "Memory usage is above 90%"

  - alert: HighCPUUsage
    expr: (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m]))) > 0.9
    for: 5m
    annotations:
      summary: "CPU usage is above 90%"
EOF
}

# Setup systemd service
setup_systemd() {
    log "Setting up systemd service..."

    # Copy service file
    cp "$CHATTERPI_HOME/systemd/chatterpi.service" /etc/systemd/system/

    # Reload systemd
    systemctl daemon-reload

    # Enable service
    systemctl enable chatterpi.service

    log "Systemd service configured"
}

# Setup cron jobs
setup_cron() {
    log "Setting up cron jobs..."

    # Add backup cron job
    (crontab -u "$CHATTERPI_USER" -l 2>/dev/null; echo "0 3 * * * $CHATTERPI_HOME/scripts/backup.sh") | \
        crontab -u "$CHATTERPI_USER" -

    # Add health check cron job
    (crontab -u "$CHATTERPI_USER" -l 2>/dev/null; echo "*/5 * * * * $CHATTERPI_HOME/scripts/health_check.sh") | \
        crontab -u "$CHATTERPI_USER" -

    log "Cron jobs configured"
}

# Build Docker images
build_docker_images() {
    log "Building Docker images..."

    cd "$CHATTERPI_HOME/app"

    # Build production image
    docker build \
        --build-arg PLATFORM="$PLATFORM" \
        --build-arg PYTHON_VERSION=3.11 \
        --build-arg POETRY_VERSION=1.7.1 \
        --target production \
        -t "chatterpi:2.0.0" \
        -t "chatterpi:latest" \
        .

    log "Docker images built"
}

# Initial system test
test_installation() {
    log "Running installation tests..."

    # Test Docker
    if docker ps &>/dev/null; then
        log "✓ Docker is running"
    else
        error "Docker is not running"
    fi

    # Test hardware access
    if [ -e /dev/i2c-1 ]; then
        log "✓ I2C interface available"
    else
        warn "I2C interface not available"
    fi

    # Test network
    if ping -c 1 8.8.8.8 &>/dev/null; then
        log "✓ Network connectivity confirmed"
    else
        error "No network connectivity"
    fi

    # Test OpenAI API key
    if [ -n "$OPENAI_API_KEY" ]; then
        log "✓ OpenAI API key configured"
    else
        warn "OpenAI API key not configured - please update production.env"
    fi

    log "Installation tests complete"
}

# Main installation
main() {
    log "========================================="
    log "ChatterPi Installation Starting"
    log "========================================="

    # Check prerequisites
    check_root

    # Detect platform
    PLATFORM=$(detect_platform)
    if [ "$PLATFORM" = "unknown" ]; then
        error "Unsupported platform. This script requires Jetson Orin Nano or Raspberry Pi 5"
    fi

    log "Detected platform: $PLATFORM"

    # Installation steps
    create_user
    install_dependencies "$PLATFORM"
    install_docker
    setup_application
    configure_hardware "$PLATFORM"
    setup_environment
    setup_systemd
    setup_cron
    build_docker_images
    test_installation

    log "========================================="
    log "ChatterPi Installation Complete!"
    log "========================================="

    info "Next steps:"
    info "1. Edit $CHATTERPI_HOME/config/production.env with your OpenAI API key"
    info "2. Start the system: systemctl start chatterpi"
    info "3. Check status: systemctl status chatterpi"
    info "4. View logs: journalctl -u chatterpi -f"
    info "5. Access web UI: http://$(hostname -I | awk '{print $1}'):8000"
    info "6. Access Grafana: http://$(hostname -I | awk '{print $1}'):3000"

    # Prompt for reboot
    read -p "Installation complete. Reboot now? (y/n): " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        log "Rebooting system..."
        reboot
    fi
}

# Run main function
main "$@"