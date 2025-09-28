#!/bin/bash
set -e

# ChatterPi Eyes Docker Entrypoint Script

# Environment defaults
export PYTHONUNBUFFERED=${PYTHONUNBUFFERED:-1}
export CONFIG_FILE=${CONFIG_FILE:-/etc/chatterpi/eyes/production.yaml}
export LOG_LEVEL=${LOG_LEVEL:-INFO}
export PLATFORM=${PLATFORM:-auto}

# Function to wait for a service
wait_for_service() {
    local host="$1"
    local port="$2"
    local service="$3"
    local max_retries=30
    local retry=0

    echo "Waiting for $service at $host:$port..."

    while ! nc -z "$host" "$port" > /dev/null 2>&1; do
        retry=$((retry + 1))
        if [ $retry -gt $max_retries ]; then
            echo "Error: $service did not become available in time"
            exit 1
        fi
        echo "Waiting for $service... ($retry/$max_retries)"
        sleep 2
    done

    echo "$service is available!"
}

# Platform detection
detect_platform() {
    if [ -f /sys/firmware/devicetree/base/model ]; then
        MODEL=$(cat /sys/firmware/devicetree/base/model)
        if [[ $MODEL == *"Jetson"* ]]; then
            echo "Detected Jetson platform"
            export PLATFORM=jetson
            # Enable CUDA if available
            export CUDA_VISIBLE_DEVICES=0
        elif [[ $MODEL == *"Raspberry Pi"* ]]; then
            echo "Detected Raspberry Pi platform"
            export PLATFORM=rpi
        fi
    fi
}

# Initialize hardware interfaces
init_hardware() {
    echo "Initializing hardware interfaces..."

    # Enable I2C
    if [ -e /dev/i2c-1 ]; then
        echo "I2C interface available"
        # Set permissions
        chmod 666 /dev/i2c-* 2>/dev/null || true
    fi

    # Enable SPI
    if [ -e /dev/spidev0.0 ]; then
        echo "SPI interface available"
        chmod 666 /dev/spidev* 2>/dev/null || true
    fi

    # Enable GPIO
    if [ -d /sys/class/gpio ]; then
        echo "GPIO interface available"
    fi

    # Check for camera
    if [ -e /dev/video0 ]; then
        echo "Camera device available"
        chmod 666 /dev/video* 2>/dev/null || true
    fi

    # Check for audio
    if [ -d /dev/snd ]; then
        echo "Audio devices available"
    fi
}

# Database initialization
init_database() {
    if [ "${POSTGRES_HOST:-}" ]; then
        wait_for_service "${POSTGRES_HOST}" "${POSTGRES_PORT:-5432}" "PostgreSQL"

        # Run database migrations if needed
        if [ -f "/opt/chatterpi/eyes/migrations/alembic.ini" ]; then
            echo "Running database migrations..."
            cd /opt/chatterpi/eyes
            alembic upgrade head
        fi
    fi
}

# Redis initialization
init_redis() {
    if [ "${REDIS_HOST:-}" ]; then
        wait_for_service "${REDIS_HOST}" "${REDIS_PORT:-6379}" "Redis"
    fi
}

# Create required directories
create_directories() {
    mkdir -p /var/log/chatterpi/eyes
    mkdir -p /var/run/chatterpi
    mkdir -p /tmp/chatterpi
}

# Health check function
health_check() {
    # Simple health check - can be expanded
    python -c "
import sys
import requests
import time

max_retries = 10
retry = 0

while retry < max_retries:
    try:
        response = requests.get('http://localhost:8081/health', timeout=5)
        if response.status_code == 200:
            print('Health check passed')
            sys.exit(0)
    except:
        pass

    retry += 1
    time.sleep(3)

print('Health check failed')
sys.exit(1)
"
}

# Signal handling
handle_sigterm() {
    echo "Received SIGTERM, initiating graceful shutdown..."

    # Send shutdown signal to the application
    if [ -n "$APP_PID" ]; then
        kill -TERM "$APP_PID" 2>/dev/null || true

        # Wait for graceful shutdown
        timeout=30
        while kill -0 "$APP_PID" 2>/dev/null && [ $timeout -gt 0 ]; do
            sleep 1
            timeout=$((timeout - 1))
        done

        # Force kill if still running
        if kill -0 "$APP_PID" 2>/dev/null; then
            echo "Force killing application..."
            kill -KILL "$APP_PID" 2>/dev/null || true
        fi
    fi

    exit 0
}

# Set up signal handlers
trap handle_sigterm SIGTERM SIGINT

# Main execution
echo "============================================"
echo "ChatterPi Eyes Docker Container Starting"
echo "============================================"

# Detect platform
detect_platform

# Create directories
create_directories

# Initialize hardware
init_hardware

# Wait for dependent services
init_database
init_redis

# Configuration validation
if [ ! -f "$CONFIG_FILE" ]; then
    echo "Error: Configuration file not found at $CONFIG_FILE"
    echo "Creating default configuration..."
    cp /opt/chatterpi/eyes/config/default.yaml "$CONFIG_FILE"
fi

echo "Using configuration: $CONFIG_FILE"
echo "Log level: $LOG_LEVEL"
echo "Platform: $PLATFORM"

# Start the application
echo "Starting ChatterPi Eyes application..."
exec python -m chatterpi_ai.eyes.main &
APP_PID=$!

# Wait for the application to start
sleep 5

# Run health check in background
(
    sleep 10
    health_check
) &

# Wait for the application
wait "$APP_PID"