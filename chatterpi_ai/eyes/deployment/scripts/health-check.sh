#!/bin/bash

# ChatterPi Eyes Health Check Script
set -euo pipefail

# Configuration
SERVICE_NAME="chatterpi-eyes"
API_URL="http://localhost:8081/health"
LOG_FILE="/var/log/chatterpi/eyes/health-check.log"
ALERT_THRESHOLD=3  # Number of failures before alert
FAILURE_COUNT_FILE="/var/run/chatterpi/health-check-failures"

# Colors for output (when running interactively)
if [ -t 1 ]; then
    RED='\033[0;31m'
    GREEN='\033[0;32m'
    YELLOW='\033[1;33m'
    NC='\033[0m'
else
    RED=''
    GREEN=''
    YELLOW=''
    NC=''
fi

# Logging function
log_message() {
    local level=$1
    shift
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] [$level] $*" >> "$LOG_FILE"

    if [ "$level" = "ERROR" ]; then
        echo -e "${RED}[ERROR]${NC} $*" >&2
    elif [ "$level" = "WARNING" ]; then
        echo -e "${YELLOW}[WARNING]${NC} $*"
    elif [ "$level" = "INFO" ]; then
        echo -e "${GREEN}[INFO]${NC} $*"
    fi
}

# Check service status
check_service_status() {
    if systemctl is-active "$SERVICE_NAME" > /dev/null 2>&1; then
        return 0
    else
        return 1
    fi
}

# Check API health endpoint
check_api_health() {
    local response
    local http_code

    # Make health check request
    response=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "$API_URL" 2>/dev/null) || return 1

    if [ "$response" = "200" ]; then
        return 0
    else
        log_message "WARNING" "API health check returned HTTP $response"
        return 1
    fi
}

# Check system resources
check_system_resources() {
    local cpu_usage
    local mem_usage
    local disk_usage
    local temp

    # CPU usage
    cpu_usage=$(top -bn1 | grep "Cpu(s)" | awk '{print int($2)}')
    if [ "$cpu_usage" -gt 90 ]; then
        log_message "WARNING" "High CPU usage: ${cpu_usage}%"
        return 1
    fi

    # Memory usage
    mem_usage=$(free | grep Mem | awk '{print int($3/$2 * 100)}')
    if [ "$mem_usage" -gt 90 ]; then
        log_message "WARNING" "High memory usage: ${mem_usage}%"
        return 1
    fi

    # Disk usage
    disk_usage=$(df / | tail -1 | awk '{print int($5)}')
    if [ "$disk_usage" -gt 90 ]; then
        log_message "WARNING" "High disk usage: ${disk_usage}%"
        return 1
    fi

    # Temperature (if available)
    if command -v vcgencmd > /dev/null 2>&1; then
        # Raspberry Pi
        temp=$(vcgencmd measure_temp | cut -d= -f2 | cut -d\' -f1)
        if (( $(echo "$temp > 70" | bc -l) )); then
            log_message "WARNING" "High temperature: ${temp}°C"
            return 1
        fi
    elif [ -f /sys/class/thermal/thermal_zone0/temp ]; then
        # Generic Linux
        temp=$(($(cat /sys/class/thermal/thermal_zone0/temp) / 1000))
        if [ "$temp" -gt 70 ]; then
            log_message "WARNING" "High temperature: ${temp}°C"
            return 1
        fi
    fi

    return 0
}

# Check hardware interfaces
check_hardware() {
    local errors=0

    # Check I2C
    if [ -e /dev/i2c-1 ]; then
        if ! i2cdetect -y 1 > /dev/null 2>&1; then
            log_message "WARNING" "I2C bus check failed"
            ((errors++))
        fi
    fi

    # Check camera
    if [ -e /dev/video0 ]; then
        if ! v4l2-ctl --device=/dev/video0 --list-formats > /dev/null 2>&1; then
            log_message "WARNING" "Camera check failed"
            ((errors++))
        fi
    fi

    # Check GPIO permissions
    if [ -d /sys/class/gpio ]; then
        if [ ! -w /sys/class/gpio/export ]; then
            log_message "WARNING" "GPIO permissions check failed"
            ((errors++))
        fi
    fi

    if [ "$errors" -gt 0 ]; then
        return 1
    fi

    return 0
}

# Check network connectivity
check_network() {
    # Check if we can resolve DNS
    if ! nslookup google.com > /dev/null 2>&1; then
        log_message "WARNING" "DNS resolution check failed"
        return 1
    fi

    # Check if configured MQTT broker is reachable (if configured)
    if [ -n "${MQTT_BROKER:-}" ]; then
        if ! nc -z "$MQTT_BROKER" 1883 > /dev/null 2>&1; then
            log_message "WARNING" "MQTT broker not reachable"
            return 1
        fi
    fi

    return 0
}

# Update failure count
update_failure_count() {
    local increment=$1
    local current_count=0

    if [ -f "$FAILURE_COUNT_FILE" ]; then
        current_count=$(cat "$FAILURE_COUNT_FILE")
    fi

    if [ "$increment" -eq 1 ]; then
        current_count=$((current_count + 1))
        echo "$current_count" > "$FAILURE_COUNT_FILE"

        if [ "$current_count" -ge "$ALERT_THRESHOLD" ]; then
            trigger_alert "Health check failed $current_count consecutive times"
        fi
    else
        # Reset failure count on success
        echo "0" > "$FAILURE_COUNT_FILE"
    fi
}

# Trigger alert
trigger_alert() {
    local message=$1

    log_message "ERROR" "ALERT: $message"

    # Send systemd notification
    systemd-notify --status="Health check failed: $message" 2>/dev/null || true

    # Write to system journal
    logger -t "$SERVICE_NAME-health" -p user.err "ALERT: $message"

    # Trigger webhook if configured
    if [ -n "${ALERT_WEBHOOK_URL:-}" ]; then
        curl -X POST "$ALERT_WEBHOOK_URL" \
            -H "Content-Type: application/json" \
            -d "{\"service\":\"$SERVICE_NAME\",\"message\":\"$message\",\"timestamp\":\"$(date -Iseconds)\"}" \
            > /dev/null 2>&1 || true
    fi
}

# Attempt recovery actions
attempt_recovery() {
    log_message "INFO" "Attempting automatic recovery..."

    # Clear cache if Redis is used
    if command -v redis-cli > /dev/null 2>&1; then
        redis-cli FLUSHDB > /dev/null 2>&1 || true
    fi

    # Restart the service
    systemctl restart "$SERVICE_NAME" || {
        log_message "ERROR" "Failed to restart service"
        return 1
    }

    # Wait for service to come up
    sleep 10

    # Check if recovery was successful
    if check_service_status && check_api_health; then
        log_message "INFO" "Recovery successful"
        return 0
    else
        log_message "ERROR" "Recovery failed"
        return 1
    fi
}

# Main health check logic
main() {
    local overall_status=0
    local checks_failed=""

    log_message "INFO" "Starting health check"

    # Run all checks
    if ! check_service_status; then
        checks_failed="$checks_failed service"
        overall_status=1
    fi

    if ! check_api_health; then
        checks_failed="$checks_failed api"
        overall_status=1
    fi

    if ! check_system_resources; then
        checks_failed="$checks_failed resources"
        # Don't fail overall status for resource warnings
    fi

    if ! check_hardware; then
        checks_failed="$checks_failed hardware"
        # Don't fail overall status for hardware warnings
    fi

    if ! check_network; then
        checks_failed="$checks_failed network"
        # Don't fail overall status for network issues
    fi

    # Process results
    if [ "$overall_status" -eq 0 ]; then
        log_message "INFO" "Health check passed"
        update_failure_count 0
    else
        log_message "ERROR" "Health check failed: $checks_failed"
        update_failure_count 1

        # Attempt recovery if critical checks failed
        if [[ "$checks_failed" == *"service"* ]] || [[ "$checks_failed" == *"api"* ]]; then
            if ! attempt_recovery; then
                trigger_alert "Automatic recovery failed after health check failures: $checks_failed"
            fi
        fi
    fi

    exit "$overall_status"
}

# Run main function
main "$@"