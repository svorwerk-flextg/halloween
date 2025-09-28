#!/bin/bash

# ChatterPi AI Setup Script for Raspberry Pi 5
# This script automates the setup process for the ChatterPi AI system
# Version: 2.0.0
# Platform: Raspberry Pi 5B (8GB/16GB)
# Compatible with Raspberry Pi OS (64-bit) Bookworm

set -e  # Exit on error
set -o pipefail  # Pipe failure detection

echo "========================================="
echo "ChatterPi AI Setup for Raspberry Pi 5"
echo "========================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Function to print colored output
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

# Progress bar function
show_progress() {
    local current=$1
    local total=$2
    local width=50
    local percentage=$((current * 100 / total))
    local completed=$((width * current / total))

    printf "\rProgress: ["
    printf "%${completed}s" | tr " " "="
    printf "%$((width - completed))s" | tr " " "-"
    printf "] %d%%" $percentage

    if [ $current -eq $total ]; then
        echo ""
    fi
}

# Detect platform
detect_platform() {
    echo "Detecting platform..."

    # Check if running on Raspberry Pi
    if [ -f /proc/device-tree/model ]; then
        local model=$(cat /proc/device-tree/model)
        echo "Device: $model"

        if [[ "$model" == *"Raspberry Pi 5"* ]]; then
            print_status "Raspberry Pi 5 detected"

            # Check memory
            local mem_total=$(grep MemTotal /proc/meminfo | awk '{print $2}')
            local mem_gb=$((mem_total / 1024 / 1024))
            print_status "Available memory: ${mem_gb}GB"

            # Check CPU info
            local cpu_cores=$(nproc)
            print_status "CPU cores: $cpu_cores"

            # Check OS version
            if [ -f /etc/os-release ]; then
                source /etc/os-release
                print_status "OS: $PRETTY_NAME"
            fi
        else
            print_warning "This appears to be a different Raspberry Pi model: $model"
            read -p "Continue anyway? (y/n) " -n 1 -r
            echo
            if [[ ! $REPLY =~ ^[Yy]$ ]]; then
                exit 1
            fi
        fi
    else
        print_error "This doesn't appear to be a Raspberry Pi device"
        read -p "Continue anyway? (y/n) " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            exit 1
        fi
    fi
}

# Update system
update_system() {
    echo "Updating system packages..."
    sudo apt-get update
    sudo apt-get upgrade -y
    sudo apt-get dist-upgrade -y
    sudo apt-get autoremove -y
    print_status "System updated"
}

# Install system dependencies
install_dependencies() {
    echo "Installing system dependencies..."

    # Essential packages
    local packages=(
        # Python
        python3.11
        python3.11-dev
        python3.11-venv
        python3-pip
        # Build tools
        git
        cmake
        build-essential
        pkg-config
        # Image processing
        libopencv-dev
        python3-opencv
        libcamera-dev
        libcamera-apps
        v4l-utils
        # Audio libraries
        portaudio19-dev
        libportaudio2
        libportaudiocpp0
        libsndfile1-dev
        libasound2-dev
        alsa-utils
        pulseaudio
        ffmpeg
        sox
        espeak
        # GPIO and hardware
        python3-rpi.gpio
        python3-gpiozero
        python3-pigpio
        pigpio
        i2c-tools
        python3-smbus
        libi2c-dev
        # Utilities
        curl
        wget
        nano
        htop
        screen
        tmux
        # Network
        avahi-daemon
        openssh-server
        # Performance monitoring
        raspi-config
        rpi-update
    )

    local total=${#packages[@]}
    local current=0

    for package in "${packages[@]}"; do
        ((current++))
        show_progress $current $total
        sudo apt-get install -y $package &> /dev/null || print_warning "Failed to install $package"
    done

    print_status "System dependencies installed"
}

# Enable hardware interfaces
enable_interfaces() {
    echo "Enabling hardware interfaces..."

    # Enable I2C
    if ! grep -q "^dtparam=i2c_arm=on" /boot/firmware/config.txt; then
        echo "dtparam=i2c_arm=on" | sudo tee -a /boot/firmware/config.txt > /dev/null
        print_status "I2C enabled"
    else
        print_status "I2C already enabled"
    fi

    # Set I2C speed for PCA9685 (400kHz)
    if ! grep -q "^dtparam=i2c_arm_baudrate=400000" /boot/firmware/config.txt; then
        echo "dtparam=i2c_arm_baudrate=400000" | sudo tee -a /boot/firmware/config.txt > /dev/null
        print_status "I2C speed set to 400kHz for PCA9685"
    fi

    # Enable SPI
    if ! grep -q "^dtparam=spi=on" /boot/firmware/config.txt; then
        echo "dtparam=spi=on" | sudo tee -a /boot/firmware/config.txt > /dev/null
        print_status "SPI enabled"
    else
        print_status "SPI already enabled"
    fi

    # Enable camera
    if ! grep -q "^camera_auto_detect=1" /boot/firmware/config.txt; then
        echo "camera_auto_detect=1" | sudo tee -a /boot/firmware/config.txt > /dev/null
        print_status "Camera auto-detect enabled"
    fi

    # Enable audio
    if ! grep -q "^dtparam=audio=on" /boot/firmware/config.txt; then
        echo "dtparam=audio=on" | sudo tee -a /boot/firmware/config.txt > /dev/null
        print_status "Audio enabled"
    fi

    # Configure GPU memory split (recommended for camera operations)
    if ! grep -q "^gpu_mem=" /boot/firmware/config.txt; then
        echo "gpu_mem=256" | sudo tee -a /boot/firmware/config.txt > /dev/null
        print_status "GPU memory set to 256MB"
    fi

    print_warning "Reboot required for interface changes to take effect"
}

# Setup I2C for PCA9685
setup_i2c() {
    echo "Setting up I2C for PCA9685 servo controller..."

    # Load I2C kernel modules
    sudo modprobe i2c-dev
    sudo modprobe i2c-bcm2835

    # Add to modules
    if ! grep -q "^i2c-dev" /etc/modules; then
        echo "i2c-dev" | sudo tee -a /etc/modules > /dev/null
    fi
    if ! grep -q "^i2c-bcm2835" /etc/modules; then
        echo "i2c-bcm2835" | sudo tee -a /etc/modules > /dev/null
    fi

    # Create I2C group and add user
    sudo groupadd -f i2c
    sudo usermod -aG i2c $USER

    # Set permissions
    sudo chmod 666 /dev/i2c-* 2>/dev/null || true

    # Create udev rule for persistent permissions
    echo 'KERNEL=="i2c-[0-9]*", GROUP="i2c", MODE="0666"' | sudo tee /etc/udev/rules.d/99-i2c.rules > /dev/null
    sudo udevadm control --reload-rules
    sudo udevadm trigger

    # Detect I2C devices
    echo "Scanning I2C buses..."
    for bus in 0 1 2; do
        if [ -e "/dev/i2c-$bus" ]; then
            echo "I2C Bus $bus:"
            sudo i2cdetect -y $bus 2>/dev/null || true
        fi
    done

    print_status "I2C configured for PCA9685"
    print_warning "Log out and back in for I2C permissions to take effect"
}

# Setup GPIO permissions
setup_gpio() {
    echo "Setting up GPIO permissions..."

    # Create gpio group
    sudo groupadd -f gpio
    sudo usermod -aG gpio $USER

    # Set up udev rules for GPIO
    cat << 'EOF' | sudo tee /etc/udev/rules.d/99-gpio.rules > /dev/null
SUBSYSTEM=="gpio", GROUP="gpio", MODE="0666"
SUBSYSTEM=="bcm2835-gpiomem", GROUP="gpio", MODE="0666"
EOF

    sudo udevadm control --reload-rules
    sudo udevadm trigger

    # Start pigpio daemon for better GPIO timing
    sudo systemctl enable pigpiod
    sudo systemctl start pigpiod

    print_status "GPIO permissions configured"
}

# Setup camera
setup_camera() {
    echo "Setting up camera..."

    # Add user to video group
    sudo usermod -aG video $USER

    # Test for camera
    if command -v libcamera-hello &> /dev/null; then
        print_info "Testing camera with libcamera..."
        timeout 2 libcamera-hello --list-cameras 2>/dev/null || true
    fi

    # Check for USB cameras
    if ls /dev/video* 1> /dev/null 2>&1; then
        print_status "USB camera devices found:"
        ls /dev/video*

        # Install additional USB camera support
        sudo apt-get install -y fswebcam uvcdynctrl

        # Test USB camera
        for device in /dev/video*; do
            if [ -e "$device" ]; then
                echo "Camera $device capabilities:"
                v4l2-ctl --device=$device --list-formats-ext 2>/dev/null | head -5 || true
            fi
        done
    fi

    print_status "Camera setup complete"
    print_warning "Log out and back in for video group permissions to take effect"
}

# Setup audio
setup_audio() {
    echo "Setting up audio system..."

    # Add user to audio group
    sudo usermod -aG audio $USER

    # Configure ALSA
    if [ ! -f ~/.asoundrc ]; then
        cat > ~/.asoundrc << 'EOF'
pcm.!default {
    type asym
    playback.pcm {
        type plug
        slave.pcm "hw:0,0"
    }
    capture.pcm {
        type plug
        slave.pcm "hw:0,0"
    }
}
EOF
        print_status "ALSA configuration created"
    fi

    # List audio devices
    echo "Available audio devices:"
    aplay -l 2>/dev/null || print_warning "No playback devices found"
    echo ""
    arecord -l 2>/dev/null || print_warning "No recording devices found"

    # Test audio
    read -p "Test audio output? (y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        speaker-test -t sine -f 1000 -l 1 &> /dev/null
        print_status "Audio test complete"
    fi

    print_status "Audio system configured"
}

# Install Docker
install_docker() {
    echo "Checking Docker installation..."

    if ! command -v docker &> /dev/null; then
        print_warning "Docker not found. Installing..."
        curl -fsSL https://get.docker.com -o get-docker.sh
        sudo sh get-docker.sh
        sudo usermod -aG docker $USER
        rm get-docker.sh

        # Enable Docker service
        sudo systemctl enable docker
        sudo systemctl start docker

        print_status "Docker installed"
    else
        print_status "Docker already installed: $(docker --version)"
    fi

    # Install docker-compose
    if ! command -v docker-compose &> /dev/null; then
        sudo apt-get install -y docker-compose
        print_status "Docker Compose installed"
    else
        print_status "Docker Compose already installed"
    fi

    print_warning "Log out and back in for Docker permissions to take effect"
}

# Install Poetry
install_poetry() {
    echo "Installing Poetry..."

    if ! command -v poetry &> /dev/null; then
        curl -sSL https://install.python-poetry.org | python3 -

        # Add Poetry to PATH
        export PATH="$HOME/.local/bin:$PATH"

        # Add to bashrc
        if ! grep -q 'export PATH="$HOME/.local/bin:$PATH"' ~/.bashrc; then
            echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
        fi

        print_status "Poetry installed"
    else
        print_status "Poetry already installed: $(poetry --version)"
    fi
}

# Clone repository
clone_repo() {
    echo "Setting up ChatterPi AI repository..."

    if [ ! -d "ChatterPi" ]; then
        git clone https://github.com/ViennaMike/ChatterPi.git
        cd ChatterPi
        print_status "Repository cloned"
    else
        cd ChatterPi
        git pull
        print_status "Repository updated"
    fi
}

# Install Python dependencies
install_python_deps() {
    echo "Installing Python dependencies..."

    # Ensure Poetry uses correct Python version
    poetry env use python3.11

    # Install dependencies
    poetry install

    # Install Raspberry Pi specific packages
    poetry run pip install RPi.GPIO gpiozero adafruit-circuitpython-pca9685 adafruit-circuitpython-servokit

    print_status "Python dependencies installed"
}

# Download AI models
download_models() {
    echo "Downloading AI models..."

    poetry run python -c "from ultralytics import YOLO; YOLO('yolov8n.pt')"

    print_status "AI models downloaded"
}

# Create environment file
create_env_file() {
    echo "Creating environment configuration..."

    if [ ! -f .env ]; then
        cp .env.example .env
        print_warning "Created .env file from template"
        print_warning "Please edit .env and add your OpenAI API key"
        nano .env
    else
        print_status ".env file already exists"
    fi
}

# Create systemd service
create_service() {
    echo "Creating systemd service..."

    cat > /tmp/chatterpi.service << EOF
[Unit]
Description=ChatterPi AI Service
After=network.target pigpiod.service

[Service]
Type=simple
User=$USER
WorkingDirectory=$PWD
ExecStart=$HOME/.local/bin/poetry run python -m chatterpi_ai
Restart=always
RestartSec=10
Environment="PATH=$HOME/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

[Install]
WantedBy=multi-user.target
EOF

    sudo mv /tmp/chatterpi.service /etc/systemd/system/
    sudo systemctl daemon-reload

    print_status "Systemd service created"
    print_info "To start the service: sudo systemctl start chatterpi"
    print_info "To enable on boot: sudo systemctl enable chatterpi"
}

# Optimize Raspberry Pi settings
optimize_pi() {
    echo "Optimizing Raspberry Pi settings..."

    # Disable unnecessary services
    sudo systemctl disable bluetooth
    sudo systemctl disable hciuart

    # Set CPU governor to performance
    echo "performance" | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor > /dev/null

    # Increase swap size
    if [ -f /etc/dphys-swapfile ]; then
        sudo sed -i 's/CONF_SWAPSIZE=.*/CONF_SWAPSIZE=2048/' /etc/dphys-swapfile
        sudo dphys-swapfile setup
        sudo dphys-swapfile swapon
        print_status "Swap size increased to 2GB"
    fi

    print_status "Raspberry Pi optimized for ChatterPi"
}

# Test installation
test_installation() {
    echo "Testing installation..."

    # Test Python import
    poetry run python -c "import chatterpi_ai; print('✓ ChatterPi AI module imports successfully')" || print_error "ChatterPi module import failed"

    # Test GPIO
    poetry run python -c "import RPi.GPIO; print('✓ RPi.GPIO available')" || print_warning "RPi.GPIO not available"

    # Test camera
    poetry run python -c "import cv2; print('✓ OpenCV available')" || print_warning "OpenCV not available"

    # Test I2C
    if [ -e "/dev/i2c-1" ]; then
        print_status "I2C bus available"
    else
        print_warning "I2C bus not detected"
    fi

    print_status "Installation tests completed"
}

# Main setup flow
main() {
    echo "========================================="
    echo "ChatterPi AI Setup for Raspberry Pi 5"
    echo "========================================="
    echo "Version: 2.0.0"
    echo "Platform: Raspberry Pi 5B"
    echo "========================================="
    echo ""

    # Setup steps with progress tracking
    local steps=(
        "detect_platform"
        "update_system"
        "install_dependencies"
        "enable_interfaces"
        "setup_i2c"
        "setup_gpio"
        "setup_camera"
        "setup_audio"
        "install_docker"
        "install_poetry"
        "clone_repo"
        "install_python_deps"
        "download_models"
        "create_env_file"
        "optimize_pi"
    )

    local total=${#steps[@]}
    local current=0

    for step in "${steps[@]}"; do
        ((current++))
        echo ""
        echo "[$current/$total] Running: $step"
        echo "----------------------------------------"
        $step
    done

    read -p "Create systemd service for auto-start? (y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        create_service
    fi

    # Run hardware test
    read -p "Run hardware test? (y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        if [ -f "scripts/test_hardware.py" ]; then
            print_status "Running hardware test..."
            poetry run python scripts/test_hardware.py
        else
            print_warning "Hardware test script not found"
        fi
    fi

    test_installation

    echo ""
    echo "========================================="
    echo -e "${GREEN}Setup Complete!${NC}"
    echo "========================================="
    echo ""
    echo "System Information:"
    echo "  Platform: $(uname -m)"
    echo "  OS: $(lsb_release -d | cut -f2)"
    echo "  Python: $(python3.11 --version 2>&1)"
    echo "  Docker: $(docker --version 2>&1 || echo 'Not installed')"
    echo ""
    echo "Next steps:"
    echo "1. REBOOT to enable hardware interfaces: sudo reboot"
    echo "2. Edit .env file with your OpenAI API key"
    echo "3. Connect PCA9685 servo controller to I2C pins:"
    echo "   - SDA: GPIO 2 (Pin 3)"
    echo "   - SCL: GPIO 3 (Pin 5)"
    echo "   - VCC: 5V (Pin 2 or 4)"
    echo "   - GND: Ground (Pin 6, 9, 14, 20, 25, 30, 34, or 39)"
    echo "4. Connect camera (Pi Camera or USB)"
    echo "5. Connect audio devices (USB mic and speaker)"
    echo "6. After reboot, run: ./scripts/start_chatterpi.sh"
    echo ""
    echo "For web interface, visit: http://$(hostname -I | cut -d' ' -f1):8000"
    echo ""
    echo "To test hardware: poetry run python scripts/test_hardware.py"
    echo ""
    echo "Happy Halloween! 🎃"
}

# Run main function
main