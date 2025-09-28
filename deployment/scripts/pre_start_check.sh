#!/bin/bash

# ChatterPi Pre-Start Checks
# Ensures system is ready before starting services

set -e

# Configuration
CHATTERPI_HOME="/opt/chatterpi"
LOG_FILE="/var/log/chatterpi_prestart.log"

# Logging
log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

error_exit() {
    echo "[ERROR] $1" | tee -a "$LOG_FILE"
    exit 1
}

# Check Docker
check_docker() {
    log "Checking Docker service..."

    if ! systemctl is-active --quiet docker; then
        log "Starting Docker service..."
        systemctl start docker
        sleep 5
    fi

    if ! docker info &>/dev/null; then
        error_exit "Docker is not running or accessible"
    fi

    log "Docker service is ready"
}

# Check hardware interfaces
check_hardware() {
    log "Checking hardware interfaces..."

    # Enable I2C if not already enabled
    if [ ! -e /dev/i2c-1 ]; then
        log "Enabling I2C interface..."
        modprobe i2c-bcm2835 2>/dev/null || true
        modprobe i2c-dev 2>/dev/null || true
        sleep 2
    fi

    # Check for I2C device
    if [ -e /dev/i2c-1 ]; then
        log "I2C interface available"
    else
        log "WARNING: I2C interface not available - servo control disabled"
    fi

    # Check for camera
    if lsusb | grep -q "RealSense" || [ -e /dev/video0 ]; then
        log "Camera device detected"
    else
        log "WARNING: No camera device detected - vision features disabled"
    fi

    # Check audio
    if [ -d /dev/snd ]; then
        log "Audio devices available"
    else
        log "WARNING: No audio devices found"
    fi
}

# Check network
check_network() {
    log "Checking network connectivity..."

    # Wait for network
    local max_attempts=30
    local attempt=0

    while [ $attempt -lt $max_attempts ]; do
        if ping -c 1 8.8.8.8 &>/dev/null; then
            log "Network connectivity confirmed"
            return 0
        fi
        attempt=$((attempt + 1))
        sleep 2
    done

    log "WARNING: No internet connectivity - some features may be limited"
}

# Check configuration
check_configuration() {
    log "Checking configuration files..."

    # Check for production.env
    if [ ! -f "$CHATTERPI_HOME/config/production.env" ]; then
        error_exit "Production configuration not found: $CHATTERPI_HOME/config/production.env"
    fi

    # Load and validate environment
    source "$CHATTERPI_HOME/config/production.env"

    # Check OpenAI API key
    if [ -z "$OPENAI_API_KEY" ] || [ "$OPENAI_API_KEY" = "your_api_key_here" ]; then
        log "WARNING: OpenAI API key not configured - AI features will not work"
    else
        log "OpenAI API key configured"
    fi

    # Check platform configuration
    if [ -z "$PLATFORM" ]; then
        PLATFORM=$(detect_platform)
        echo "PLATFORM=$PLATFORM" >> "$CHATTERPI_HOME/config/production.env"
        log "Platform detected and configured: $PLATFORM"
    fi
}

# Detect platform
detect_platform() {
    if [ -f /etc/nv_tegra_release ]; then
        echo "jetson"
    elif [ -f /proc/device-tree/model ] && grep -q "Raspberry Pi 5" /proc/device-tree/model; then
        echo "raspberry"
    else
        echo "unknown"
    fi
}

# Clean up old containers
cleanup_containers() {
    log "Cleaning up old containers..."

    # Stop any running ChatterPi containers
    docker compose -f "$CHATTERPI_HOME/docker-compose.yml" down 2>/dev/null || true

    # Remove stopped containers
    docker container prune -f

    # Clean up unused images (optional)
    if [ "${CLEANUP_IMAGES:-false}" = "true" ]; then
        docker image prune -f
    fi

    log "Container cleanup complete"
}

# Initialize directories
init_directories() {
    log "Initializing directories..."

    # Create required directories
    mkdir -p "$CHATTERPI_HOME"/{data,logs,models,backups}
    mkdir -p "$CHATTERPI_HOME"/data/{redis,prometheus,grafana}

    # Set permissions
    chown -R chatterpi:chatterpi "$CHATTERPI_HOME"

    log "Directories initialized"
}

# Platform-specific initialization
platform_init() {
    local platform=$1

    if [ "$platform" = "jetson" ]; then
        log "Initializing Jetson-specific settings..."

        # Set power mode
        if command -v nvpmodel &>/dev/null; then
            nvpmodel -m 0 2>/dev/null || log "WARNING: Could not set power mode"
        fi

        # Enable GPU
        if [ ! -c /dev/nvidia0 ]; then
            log "WARNING: NVIDIA GPU device not found"
        fi

    elif [ "$platform" = "raspberry" ]; then
        log "Initializing Raspberry Pi-specific settings..."

        # Enable GPIO
        if [ ! -e /dev/gpiomem ]; then
            log "WARNING: GPIO memory device not found"
        fi

        # Set GPU memory split
        vcgencmd get_mem gpu &>/dev/null || log "WARNING: Could not check GPU memory"
    fi
}

# Main pre-start checks
main() {
    log "========================================="
    log "ChatterPi Pre-Start Checks"
    log "========================================="

    # Detect platform
    PLATFORM=$(detect_platform)
    log "Platform: $PLATFORM"

    # Run checks
    check_docker
    check_configuration
    init_directories
    cleanup_containers
    check_hardware
    check_network
    platform_init "$PLATFORM"

    log "========================================="
    log "Pre-start checks completed successfully"
    log "========================================="

    exit 0
}

# Run pre-start checks
main "$@"