#!/bin/bash

# ChatterPi AI Startup Script
# Intelligent startup with hardware validation and platform detection
# Version: 2.0.0

set -e  # Exit on error

# Script directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
MAGENTA='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# Print functions
print_status() {
    echo -e "${GREEN}[✓]${NC} $1"
}

print_error() {
    echo -e "${RED}[✗]${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}[!]${NC} $1"
}

print_info() {
    echo -e "${BLUE}[i]${NC} $1"
}

print_header() {
    echo -e "${MAGENTA}===================================${NC}"
    echo -e "${MAGENTA}$1${NC}"
    echo -e "${MAGENTA}===================================${NC}"
}

# Logging setup
LOG_DIR="$PROJECT_DIR/logs"
LOG_FILE="$LOG_DIR/chatterpi_$(date +%Y%m%d_%H%M%S).log"
mkdir -p "$LOG_DIR"

# Log function
log_message() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" >> "$LOG_FILE"
}

# Platform detection
detect_platform() {
    PLATFORM="unknown"

    if [ -f /etc/nv_tegra_release ]; then
        PLATFORM="jetson"
        print_status "Platform detected: NVIDIA Jetson"
    elif [ -f /proc/device-tree/model ]; then
        MODEL=$(cat /proc/device-tree/model)
        if [[ "$MODEL" == *"Raspberry Pi"* ]]; then
            PLATFORM="raspberry"
            print_status "Platform detected: Raspberry Pi"
        fi
    fi

    if [ "$PLATFORM" == "unknown" ]; then
        print_warning "Unknown platform, using generic configuration"
    fi

    log_message "Platform: $PLATFORM"
}

# Check system resources
check_resources() {
    print_header "System Resources Check"

    # Memory check
    MEM_TOTAL=$(grep MemTotal /proc/meminfo | awk '{print $2}')
    MEM_GB=$((MEM_TOTAL / 1024 / 1024))
    MEM_AVAILABLE=$(grep MemAvailable /proc/meminfo | awk '{print $2}')
    MEM_AVAILABLE_GB=$((MEM_AVAILABLE / 1024 / 1024))

    if [ $MEM_AVAILABLE -lt 1048576 ]; then  # Less than 1GB available
        print_warning "Low memory available: ${MEM_AVAILABLE_GB}GB"
        log_message "WARNING: Low memory: ${MEM_AVAILABLE_GB}GB available"
    else
        print_status "Memory: ${MEM_AVAILABLE_GB}GB available of ${MEM_GB}GB total"
    fi

    # CPU check
    CPU_COUNT=$(nproc)
    CPU_LOAD=$(uptime | awk -F'load average:' '{print $2}')
    print_status "CPU: $CPU_COUNT cores, Load:$CPU_LOAD"

    # Disk space check
    DISK_USAGE=$(df -h "$PROJECT_DIR" | tail -1 | awk '{print $5}' | sed 's/%//')
    if [ $DISK_USAGE -gt 90 ]; then
        print_error "Disk usage critical: ${DISK_USAGE}%"
        log_message "ERROR: Disk usage: ${DISK_USAGE}%"
        exit 1
    else
        print_status "Disk usage: ${DISK_USAGE}%"
    fi

    # Temperature check (if available)
    if [ "$PLATFORM" == "raspberry" ]; then
        if [ -f /sys/class/thermal/thermal_zone0/temp ]; then
            TEMP=$(cat /sys/class/thermal/thermal_zone0/temp)
            TEMP_C=$((TEMP / 1000))
            if [ $TEMP_C -gt 80 ]; then
                print_warning "High temperature: ${TEMP_C}°C"
            else
                print_status "Temperature: ${TEMP_C}°C"
            fi
        fi
    elif [ "$PLATFORM" == "jetson" ]; then
        if command -v tegrastats &> /dev/null; then
            # Run tegrastats for 1 second and parse
            timeout 1 tegrastats --interval 1000 | head -1 || true
        fi
    fi
}

# Check Python environment
check_python() {
    print_header "Python Environment Check"

    # Check Python version
    if command -v python3.11 &> /dev/null; then
        PYTHON_VERSION=$(python3.11 --version 2>&1)
        print_status "Python: $PYTHON_VERSION"
    else
        print_error "Python 3.11 not found"
        exit 1
    fi

    # Check Poetry
    if command -v poetry &> /dev/null; then
        POETRY_VERSION=$(poetry --version)
        print_status "Poetry: $POETRY_VERSION"
    else
        print_error "Poetry not found. Please run setup script first."
        exit 1
    fi

    # Check virtual environment
    cd "$PROJECT_DIR"
    if poetry env info &> /dev/null; then
        print_status "Poetry virtual environment is configured"
    else
        print_warning "Setting up Poetry virtual environment..."
        poetry install
    fi
}

# Check hardware interfaces
check_hardware() {
    print_header "Hardware Interface Check"

    # Check I2C
    I2C_AVAILABLE=false
    if [ -e /dev/i2c-1 ] || [ -e /dev/i2c-0 ]; then
        print_status "I2C interface available"
        I2C_AVAILABLE=true

        # Scan for PCA9685 (typically at address 0x40)
        for bus in 0 1; do
            if [ -e "/dev/i2c-$bus" ]; then
                if i2cdetect -y $bus 2>/dev/null | grep -q " 40"; then
                    print_status "PCA9685 servo controller detected on I2C bus $bus"
                    log_message "PCA9685 found on bus $bus"
                    break
                fi
            fi
        done
    else
        print_warning "I2C interface not available"
        log_message "WARNING: I2C not available"
    fi

    # Check camera
    CAMERA_AVAILABLE=false
    if [ "$PLATFORM" == "raspberry" ]; then
        if command -v libcamera-hello &> /dev/null; then
            if timeout 2 libcamera-hello --list-cameras 2>&1 | grep -q "Available cameras"; then
                print_status "Pi Camera detected"
                CAMERA_AVAILABLE=true
            fi
        fi
    fi

    # Check USB cameras
    if ls /dev/video* 1> /dev/null 2>&1; then
        VIDEO_DEVICES=$(ls /dev/video* | wc -l)
        print_status "USB camera devices found: $VIDEO_DEVICES"
        CAMERA_AVAILABLE=true
    fi

    if [ "$CAMERA_AVAILABLE" == false ]; then
        print_warning "No camera detected"
        log_message "WARNING: No camera available"
    fi

    # Check audio
    AUDIO_AVAILABLE=false
    if command -v aplay &> /dev/null; then
        if aplay -l 2>/dev/null | grep -q "card"; then
            print_status "Audio output device available"
            AUDIO_AVAILABLE=true
        fi
    fi

    if command -v arecord &> /dev/null; then
        if arecord -l 2>/dev/null | grep -q "card"; then
            print_status "Audio input device available"
        else
            print_warning "No audio input device found"
        fi
    fi

    # Check GPIO (Raspberry Pi)
    if [ "$PLATFORM" == "raspberry" ]; then
        if [ -e /dev/gpiomem ]; then
            print_status "GPIO interface available"
        else
            print_warning "GPIO interface not accessible"
        fi

        # Check pigpio daemon
        if systemctl is-active --quiet pigpiod; then
            print_status "pigpio daemon is running"
        else
            print_warning "Starting pigpio daemon..."
            sudo systemctl start pigpiod
        fi
    fi
}

# Check network
check_network() {
    print_header "Network Configuration"

    # Get IP address
    IP_ADDRESS=$(hostname -I | cut -d' ' -f1)
    if [ -n "$IP_ADDRESS" ]; then
        print_status "IP Address: $IP_ADDRESS"
        print_info "Web interface will be available at: http://$IP_ADDRESS:8000"
    else
        print_warning "No network connection detected"
    fi

    # Check internet connectivity
    if ping -c 1 8.8.8.8 &> /dev/null; then
        print_status "Internet connection available"
    else
        print_warning "No internet connection - AI features may be limited"
    fi
}

# Check configuration
check_config() {
    print_header "Configuration Check"

    cd "$PROJECT_DIR"

    # Check .env file
    if [ -f .env ]; then
        print_status "Environment configuration found"

        # Check for OpenAI API key
        if grep -q "^OPENAI_API_KEY=sk-" .env; then
            print_status "OpenAI API key configured"
        else
            print_warning "OpenAI API key not configured - AI features will be limited"
        fi
    else
        print_error ".env file not found"
        if [ -f .env.example ]; then
            print_info "Creating .env from template..."
            cp .env.example .env
            print_warning "Please edit .env and add your API keys"
        fi
    fi
}

# Start services
start_services() {
    print_header "Starting Services"

    # Start Docker if available and needed
    if command -v docker &> /dev/null; then
        if ! systemctl is-active --quiet docker; then
            print_info "Starting Docker..."
            sudo systemctl start docker
        fi
        print_status "Docker is running"
    fi

    # Platform-specific services
    if [ "$PLATFORM" == "raspberry" ]; then
        # Ensure pigpio is running for servo control
        if ! systemctl is-active --quiet pigpiod; then
            sudo systemctl start pigpiod
            print_status "Started pigpio daemon"
        fi
    elif [ "$PLATFORM" == "jetson" ]; then
        # Jetson-specific services
        if command -v nvargus-daemon &> /dev/null; then
            if ! pgrep nvargus-daemon > /dev/null; then
                sudo systemctl start nvargus-daemon 2>/dev/null || true
            fi
        fi
    fi
}

# Start ChatterPi
start_chatterpi() {
    print_header "Starting ChatterPi AI"

    cd "$PROJECT_DIR"

    # Check if already running
    if pgrep -f "python.*chatterpi_ai" > /dev/null; then
        print_warning "ChatterPi is already running"
        read -p "Kill existing process and restart? (y/n) " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            pkill -f "python.*chatterpi_ai"
            sleep 2
        else
            exit 0
        fi
    fi

    # Set environment variables based on platform
    if [ "$PLATFORM" == "jetson" ]; then
        export CUDA_VISIBLE_DEVICES=0
        export TF_FORCE_GPU_ALLOW_GROWTH=true
    fi

    # Start based on mode
    print_info "Starting ChatterPi in production mode..."
    print_info "Logs: $LOG_FILE"
    print_info "Press Ctrl+C to stop"
    echo ""

    # Run with proper error handling
    poetry run python -m chatterpi_ai 2>&1 | tee -a "$LOG_FILE"
}

# Shutdown handler
shutdown_handler() {
    echo ""
    print_header "Shutting Down ChatterPi"

    # Kill ChatterPi process
    pkill -f "python.*chatterpi_ai" || true

    # Platform-specific cleanup
    if [ "$PLATFORM" == "raspberry" ]; then
        # Reset servos to neutral position if possible
        poetry run python -c "
try:
    from chatterpi_ai.hardware.servo_controller import ServoController
    controller = ServoController()
    controller.reset_all()
    controller.cleanup()
except:
    pass
" 2>/dev/null || true
    fi

    print_status "ChatterPi stopped"
    log_message "ChatterPi shutdown completed"
    exit 0
}

# Set up signal handlers
trap shutdown_handler SIGINT SIGTERM

# Main execution
main() {
    clear
    echo -e "${CYAN}"
    echo "   _____ _           _   _            ____  _    _    ___  "
    echo "  / ____| |         | | | |          |  _ \(_)  | |  |__ \ "
    echo " | |    | |__   __ _| |_| |_ ___ _ __| |_) |_   | |     ) |"
    echo " | |    | '_ \ / _\` | __| __/ _ \ '__|  _ <| |  | |    / / "
    echo " | |____| | | | (_| | |_| ||  __/ |  | |_) | |  |_|   / /_ "
    echo "  \_____|_| |_|\__,_|\__|\__\___|_|  |____/|_|  (_)  |____|"
    echo -e "${NC}"
    echo ""

    print_header "ChatterPi AI System Startup"
    echo "Version: 2.0.0"
    echo "Time: $(date)"
    echo ""

    # Run checks
    detect_platform
    check_resources
    check_python
    check_hardware
    check_network
    check_config
    start_services

    # Ask for startup mode
    echo ""
    print_header "Startup Options"
    echo "1) Normal Mode - Start ChatterPi with all features"
    echo "2) Test Mode - Run hardware tests only"
    echo "3) Web Only - Start web interface only"
    echo "4) Exit"
    echo ""
    read -p "Select option (1-4): " -n 1 -r
    echo ""

    case $REPLY in
        1)
            start_chatterpi
            ;;
        2)
            print_info "Running hardware tests..."
            if [ -f "$PROJECT_DIR/scripts/test_hardware.py" ]; then
                cd "$PROJECT_DIR"
                poetry run python scripts/test_hardware.py
            else
                print_error "Hardware test script not found"
            fi
            ;;
        3)
            print_info "Starting web interface only..."
            cd "$PROJECT_DIR"
            poetry run python -m chatterpi_ai.web.app
            ;;
        4)
            print_info "Exiting..."
            exit 0
            ;;
        *)
            print_error "Invalid option"
            exit 1
            ;;
    esac
}

# Run main function
main