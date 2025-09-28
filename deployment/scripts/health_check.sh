#!/bin/bash

# ChatterPi System Health Check Script
# Monitors all components and reports status

set -e

# Configuration
CHATTERPI_HOME="/opt/chatterpi"
LOG_FILE="/var/log/chatterpi_health.log"
ALERT_EMAIL="${ALERT_EMAIL:-}"
SLACK_WEBHOOK="${SLACK_WEBHOOK:-}"

# Color codes
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Health status
HEALTH_STATUS="healthy"
HEALTH_MESSAGES=()

# Logging functions
log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] $1" >> "$LOG_FILE"
}

check_pass() {
    echo -e "${GREEN}✓${NC} $1"
    log "PASS: $1"
}

check_fail() {
    echo -e "${RED}✗${NC} $1"
    log "FAIL: $1"
    HEALTH_STATUS="unhealthy"
    HEALTH_MESSAGES+=("$1")
}

check_warn() {
    echo -e "${YELLOW}⚠${NC} $1"
    log "WARN: $1"
    if [ "$HEALTH_STATUS" != "unhealthy" ]; then
        HEALTH_STATUS="degraded"
    fi
    HEALTH_MESSAGES+=("WARNING: $1")
}

# Send alert
send_alert() {
    local message=$1
    local severity=$2

    # Email alert
    if [ -n "$ALERT_EMAIL" ]; then
        echo "$message" | mail -s "ChatterPi Health Alert - $severity" "$ALERT_EMAIL" 2>/dev/null || true
    fi

    # Slack alert
    if [ -n "$SLACK_WEBHOOK" ]; then
        curl -X POST -H 'Content-type: application/json' \
            --data "{\"text\":\"ChatterPi Health Alert - $severity\n\`\`\`$message\`\`\`\"}" \
            "$SLACK_WEBHOOK" 2>/dev/null || true
    fi
}

# Check Docker services
check_docker_services() {
    echo "Checking Docker services..."

    local services=("chatterpi-main" "chatterpi-redis" "chatterpi-mqtt" "chatterpi-prometheus" "chatterpi-grafana")

    for service in "${services[@]}"; do
        if docker ps --format "table {{.Names}}" | grep -q "^$service"; then
            # Check if service is healthy
            health=$(docker inspect --format='{{.State.Health.Status}}' "$service" 2>/dev/null || echo "none")
            if [ "$health" = "healthy" ] || [ "$health" = "none" ]; then
                check_pass "Service $service is running"
            else
                check_warn "Service $service is $health"
            fi
        else
            check_fail "Service $service is not running"
        fi
    done
}

# Check hardware interfaces
check_hardware() {
    echo "Checking hardware interfaces..."

    # Check I2C
    if [ -e /dev/i2c-1 ]; then
        if i2cdetect -y 1 2>/dev/null | grep -q "40"; then
            check_pass "I2C servo controller detected"
        else
            check_warn "I2C bus available but servo controller not detected"
        fi
    else
        check_fail "I2C interface not available"
    fi

    # Check camera
    if lsusb 2>/dev/null | grep -q "RealSense"; then
        check_pass "RealSense camera detected"
    elif [ -e /dev/video0 ]; then
        check_pass "Camera device available (/dev/video0)"
    else
        check_warn "No camera device detected"
    fi

    # Check audio
    if aplay -l 2>/dev/null | grep -q "card"; then
        check_pass "Audio device available"
    else
        check_warn "No audio device detected"
    fi
}

# Check network connectivity
check_network() {
    echo "Checking network connectivity..."

    # Check internet connectivity
    if ping -c 1 8.8.8.8 &>/dev/null; then
        check_pass "Internet connectivity OK"
    else
        check_fail "No internet connectivity"
    fi

    # Check OpenAI API
    if [ -n "$OPENAI_API_KEY" ]; then
        if curl -s -H "Authorization: Bearer $OPENAI_API_KEY" \
            https://api.openai.com/v1/models &>/dev/null; then
            check_pass "OpenAI API accessible"
        else
            check_fail "OpenAI API not accessible"
        fi
    else
        check_warn "OpenAI API key not configured"
    fi

    # Check local services
    if curl -s http://localhost:8000/health &>/dev/null; then
        check_pass "ChatterPi web service responding"
    else
        check_fail "ChatterPi web service not responding"
    fi

    # Check MQTT
    if nc -zv localhost 1883 &>/dev/null; then
        check_pass "MQTT broker accessible"
    else
        check_warn "MQTT broker not accessible"
    fi
}

# Check system resources
check_resources() {
    echo "Checking system resources..."

    # Memory usage
    mem_usage=$(free -m | awk 'NR==2{printf "%.1f", $3*100/$2}')
    if (( $(echo "$mem_usage < 80" | bc -l) )); then
        check_pass "Memory usage: ${mem_usage}%"
    elif (( $(echo "$mem_usage < 90" | bc -l) )); then
        check_warn "High memory usage: ${mem_usage}%"
    else
        check_fail "Critical memory usage: ${mem_usage}%"
    fi

    # CPU usage
    cpu_usage=$(top -bn1 | grep "Cpu(s)" | sed "s/.*, *\([0-9.]*\)%* id.*/\1/" | awk '{print 100 - $1}')
    if (( $(echo "$cpu_usage < 80" | bc -l) )); then
        check_pass "CPU usage: ${cpu_usage}%"
    elif (( $(echo "$cpu_usage < 90" | bc -l) )); then
        check_warn "High CPU usage: ${cpu_usage}%"
    else
        check_fail "Critical CPU usage: ${cpu_usage}%"
    fi

    # Disk usage
    disk_usage=$(df -h /opt/chatterpi | awk 'NR==2{print $5}' | sed 's/%//')
    if [ "$disk_usage" -lt 80 ]; then
        check_pass "Disk usage: ${disk_usage}%"
    elif [ "$disk_usage" -lt 90 ]; then
        check_warn "High disk usage: ${disk_usage}%"
    else
        check_fail "Critical disk usage: ${disk_usage}%"
    fi

    # Temperature (platform-specific)
    if [ -f /sys/class/thermal/thermal_zone0/temp ]; then
        temp=$(cat /sys/class/thermal/thermal_zone0/temp)
        temp_c=$((temp/1000))
        if [ "$temp_c" -lt 70 ]; then
            check_pass "CPU temperature: ${temp_c}°C"
        elif [ "$temp_c" -lt 80 ]; then
            check_warn "High CPU temperature: ${temp_c}°C"
        else
            check_fail "Critical CPU temperature: ${temp_c}°C"
        fi
    fi
}

# Check logs for errors
check_logs() {
    echo "Checking logs for errors..."

    # Check for recent errors in ChatterPi logs
    if [ -f "$CHATTERPI_HOME/logs/chatterpi.log" ]; then
        error_count=$(grep -c "ERROR" "$CHATTERPI_HOME/logs/chatterpi.log" 2>/dev/null || echo "0")
        if [ "$error_count" -eq 0 ]; then
            check_pass "No errors in application logs"
        else
            check_warn "Found $error_count errors in application logs"
        fi
    fi

    # Check Docker logs
    for container in chatterpi-main chatterpi-redis chatterpi-mqtt; do
        if docker ps --format "{{.Names}}" | grep -q "^$container$"; then
            errors=$(docker logs "$container" 2>&1 | grep -c "ERROR" || echo "0")
            if [ "$errors" -eq 0 ]; then
                check_pass "No errors in $container logs"
            else
                check_warn "Found $errors errors in $container logs"
            fi
        fi
    done
}

# Perform recovery actions
attempt_recovery() {
    echo "Attempting recovery actions..."

    # Restart failed services
    for service in "${HEALTH_MESSAGES[@]}"; do
        if [[ "$service" == *"not running"* ]]; then
            container=$(echo "$service" | grep -oP 'Service \K[^ ]+')
            echo "Attempting to restart $container..."
            docker restart "$container" 2>/dev/null || docker compose -f "$CHATTERPI_HOME/docker-compose.yml" up -d "$container"
        fi
    done

    # Clear cache if memory is critical
    if [[ "${HEALTH_MESSAGES[*]}" == *"Critical memory"* ]]; then
        echo "Clearing caches..."
        sync && echo 3 > /proc/sys/vm/drop_caches
        docker system prune -f
    fi

    # Restart I2C if not detected
    if [[ "${HEALTH_MESSAGES[*]}" == *"I2C interface"* ]]; then
        echo "Reloading I2C modules..."
        modprobe -r i2c_bcm2835 i2c_dev 2>/dev/null || true
        modprobe i2c_bcm2835 i2c_dev 2>/dev/null || true
    fi
}

# Generate health report
generate_report() {
    local report="ChatterPi Health Check Report\n"
    report+="========================\n"
    report+="Timestamp: $(date)\n"
    report+="Status: $HEALTH_STATUS\n\n"

    if [ ${#HEALTH_MESSAGES[@]} -gt 0 ]; then
        report+="Issues:\n"
        for msg in "${HEALTH_MESSAGES[@]}"; do
            report+="- $msg\n"
        done
    else
        report+="All systems operational\n"
    fi

    echo -e "$report"

    # Save to file
    echo -e "$report" > "$CHATTERPI_HOME/data/health_status.txt"

    # Update Prometheus metrics
    if [ "$HEALTH_STATUS" = "healthy" ]; then
        echo "chatterpi_health_status 1" > "$CHATTERPI_HOME/data/health_metrics.prom"
    elif [ "$HEALTH_STATUS" = "degraded" ]; then
        echo "chatterpi_health_status 0.5" > "$CHATTERPI_HOME/data/health_metrics.prom"
    else
        echo "chatterpi_health_status 0" > "$CHATTERPI_HOME/data/health_metrics.prom"
    fi
}

# Main health check
main() {
    echo "========================================="
    echo "ChatterPi System Health Check"
    echo "========================================="

    # Load environment
    if [ -f "$CHATTERPI_HOME/config/production.env" ]; then
        export $(grep -v '^#' "$CHATTERPI_HOME/config/production.env" | xargs)
    fi

    # Run checks
    check_docker_services
    check_hardware
    check_network
    check_resources
    check_logs

    echo "========================================="

    # Generate report
    generate_report

    # Handle health status
    case "$HEALTH_STATUS" in
        healthy)
            echo -e "${GREEN}System Status: HEALTHY${NC}"
            exit 0
            ;;
        degraded)
            echo -e "${YELLOW}System Status: DEGRADED${NC}"
            send_alert "ChatterPi system is degraded:\n$(printf '%s\n' "${HEALTH_MESSAGES[@]}")" "WARNING"
            exit 0
            ;;
        unhealthy)
            echo -e "${RED}System Status: UNHEALTHY${NC}"
            send_alert "ChatterPi system is unhealthy:\n$(printf '%s\n' "${HEALTH_MESSAGES[@]}")" "CRITICAL"

            # Attempt recovery if AUTO_RECOVERY is enabled
            if [ "${AUTO_RECOVERY:-false}" = "true" ]; then
                attempt_recovery
            fi

            exit 1
            ;;
    esac
}

# Run health check
main "$@"