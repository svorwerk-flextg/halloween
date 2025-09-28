#!/bin/bash

# ChatterPi AI Setup Script for Jetson Orin Nano
# This script automates the setup process for the ChatterPi AI system
# Version: 2.0.0
# Platform: NVIDIA Jetson Orin Nano 8GB
# Compatible with JetPack 5.x and 6.x

set -e  # Exit on error
set -o pipefail  # Pipe failure detection

echo "========================================="
echo "ChatterPi AI Setup for Jetson Orin Nano"
echo "========================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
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

# Check if running on Jetson
check_jetson() {
    if [ ! -f /etc/nv_tegra_release ]; then
        print_warning "This doesn't appear to be a Jetson device."
        read -p "Continue anyway? (y/n) " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            exit 1
        fi
    else
        print_status "Jetson device detected"
        cat /etc/nv_tegra_release

        # Get JetPack version
        if command -v jetson_release &> /dev/null; then
            jetson_release -v
        fi

        # Check available memory
        local mem_total=$(grep MemTotal /proc/meminfo | awk '{print $2}')
        local mem_gb=$((mem_total / 1024 / 1024))
        print_status "Available memory: ${mem_gb}GB"
    fi
}

# Update system
update_system() {
    echo "Updating system packages..."
    sudo apt-get update
    sudo apt-get upgrade -y
    print_status "System updated"
}

# Install system dependencies
install_dependencies() {
    echo "Installing system dependencies..."

    # Essential packages
    local packages=(
        python3.11
        python3.11-dev
        python3-pip
        git
        cmake
        build-essential
        pkg-config
        # OpenCV and image processing
        libopencv-dev
        python3-opencv
        v4l-utils
        # Audio libraries
        portaudio19-dev
        libportaudio2
        libportaudiocpp0
        libsndfile1
        libasound2-dev
        ffmpeg
        sox
        # Hardware interfaces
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
        # Network tools
        avahi-daemon
        openssh-server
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

# Install CUDA and Jetson packages
install_cuda() {
    echo "Checking CUDA installation..."

    if ! command -v nvcc &> /dev/null; then
        print_warning "CUDA not found. Installing NVIDIA Jetpack..."
        sudo apt-get install -y nvidia-jetpack

        # Install additional CUDA libraries
        sudo apt-get install -y \
            cuda-toolkit-11-8 \
            libcudnn8 \
            libcudnn8-dev \
            tensorrt \
            python3-libnvinfer-dev

        # Add CUDA to PATH
        echo 'export PATH=/usr/local/cuda/bin${PATH:+:${PATH}}' >> ~/.bashrc
        echo 'export LD_LIBRARY_PATH=/usr/local/cuda/lib64${LD_LIBRARY_PATH:+:${LD_LIBRARY_PATH}}' >> ~/.bashrc
        source ~/.bashrc
    else
        print_status "CUDA already installed: $(nvcc --version | head -n1)"
    fi

    # Verify GPU access
    if command -v nvidia-smi &> /dev/null; then
        print_status "GPU detected: $(nvidia-smi --query-gpu=name --format=csv,noheader)"
    fi
}

# Install Docker with NVIDIA runtime
install_docker() {
    echo "Checking Docker installation..."

    if ! command -v docker &> /dev/null; then
        print_warning "Docker not found. Installing..."
        curl -fsSL https://get.docker.com -o get-docker.sh
        sudo sh get-docker.sh
        sudo usermod -aG docker $USER
        rm get-docker.sh
        print_status "Docker installed"
    else
        print_status "Docker already installed: $(docker --version)"
    fi

    # Install NVIDIA Container Toolkit
    if ! dpkg -l | grep -q nvidia-container-toolkit; then
        print_warning "Installing NVIDIA Container Toolkit..."
        distribution=$(. /etc/os-release;echo $ID$VERSION_ID) \
           && curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg \
           && curl -s -L https://nvidia.github.io/libnvidia-container/$distribution/libnvidia-container.list | \
              sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' | \
              sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list

        sudo apt-get update
        sudo apt-get install -y nvidia-container-toolkit
        sudo nvidia-ctk runtime configure --runtime=docker
        sudo systemctl restart docker
        print_status "NVIDIA Container Toolkit installed"
    else
        print_status "NVIDIA Container Toolkit already installed"
    fi

    print_warning "Please log out and back in for Docker permissions to take effect"
}

# Install Poetry
install_poetry() {
    echo "Installing Poetry..."

    if ! command -v poetry &> /dev/null; then
        curl -sSL https://install.python-poetry.org | python3 -
        export PATH="$HOME/.local/bin:$PATH"
        print_status "Poetry installed"
    else
        print_status "Poetry already installed: $(poetry --version)"
    fi
}

# Setup I2C for PCA9685 servo controller
setup_i2c() {
    echo "Setting up I2C for PCA9685 servo controller..."

    # Create I2C group if not exists
    sudo groupadd -f i2c
    sudo usermod -aG i2c $USER

    # Enable I2C modules
    sudo modprobe i2c-dev
    sudo modprobe i2c-bcm2708  # For compatibility
    echo "i2c-dev" | sudo tee -a /etc/modules > /dev/null

    # Configure I2C bus speed (400kHz for PCA9685)
    if [ -f /boot/firmware/config.txt ]; then
        if ! grep -q "dtparam=i2c_baudrate=400000" /boot/firmware/config.txt; then
            echo "dtparam=i2c_baudrate=400000" | sudo tee -a /boot/firmware/config.txt > /dev/null
            print_warning "I2C bus speed set to 400kHz for PCA9685"
        fi
    fi

    # Set permissions
    sudo chmod 666 /dev/i2c-* 2>/dev/null || true

    # Create udev rule for persistent permissions
    echo 'KERNEL=="i2c-[0-9]*", GROUP="i2c", MODE="0666"' | sudo tee /etc/udev/rules.d/99-i2c.rules > /dev/null
    sudo udevadm control --reload-rules
    sudo udevadm trigger

    # Detect I2C devices
    echo "Scanning I2C buses..."
    for bus in /dev/i2c-*; do
        bus_num=$(echo $bus | grep -o '[0-9]\+')
        echo "Bus $bus_num:"
        sudo i2cdetect -y $bus_num 2>/dev/null || true
    done

    print_status "I2C permissions configured for PCA9685"
    print_warning "You may need to log out and back in for I2C permissions to take effect"
}

# Setup camera and RealSense SDK
setup_camera() {
    echo "Setting up camera..."

    # Test for regular camera
    if ls /dev/video* 1> /dev/null 2>&1; then
        print_status "Camera device found: $(ls /dev/video*)"

        # Set camera permissions
        sudo usermod -aG video $USER

        # Install video codecs
        sudo apt-get install -y gstreamer1.0-tools gstreamer1.0-plugins-good gstreamer1.0-plugins-bad gstreamer1.0-plugins-ugly

        # Test camera with v4l2
        if command -v v4l2-ctl &> /dev/null; then
            for device in /dev/video*; do
                echo "Camera $device capabilities:"
                v4l2-ctl --device=$device --list-formats-ext 2>/dev/null | head -5 || true
            done
        fi
    else
        print_warning "No standard camera device found."
    fi

    # Install Intel RealSense SDK
    echo "Checking for Intel RealSense camera support..."
    if ! command -v realsense-viewer &> /dev/null; then
        read -p "Install Intel RealSense SDK? (y/n) " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            # Add Intel RealSense repository
            sudo apt-key adv --keyserver keyserver.ubuntu.com --recv-key F6E65AC044F831AC80A06380C8B3A55A6F3EFCDE || \
            sudo apt-key adv --keyserver hkp://keyserver.ubuntu.com:80 --recv-key F6E65AC044F831AC80A06380C8B3A55A6F3EFCDE

            sudo add-apt-repository "deb https://librealsense.intel.com/Debian/apt-repo $(lsb_release -cs) main" -u

            # Install RealSense packages
            sudo apt-get install -y librealsense2-dkms librealsense2-utils librealsense2-dev librealsense2-dbg

            print_status "Intel RealSense SDK installed"

            # Test RealSense
            if command -v rs-enumerate-devices &> /dev/null; then
                echo "Detecting RealSense devices..."
                rs-enumerate-devices --compact
            fi
        fi
    else
        print_status "Intel RealSense SDK already installed"
    fi

    print_warning "Added user to video group - log out and back in for changes to take effect"
}

# Setup audio system
setup_audio() {
    echo "Setting up audio system..."

    # Install PulseAudio if not present
    if ! command -v pulseaudio &> /dev/null; then
        sudo apt-get install -y pulseaudio pulseaudio-utils
    fi

    # Configure audio for ChatterPi
    # Set default sample rate for better quality
    if [ -f ~/.config/pulse/daemon.conf ]; then
        sed -i 's/; default-sample-rate = .*/default-sample-rate = 48000/' ~/.config/pulse/daemon.conf
    else
        mkdir -p ~/.config/pulse
        echo "default-sample-rate = 48000" > ~/.config/pulse/daemon.conf
    fi

    # List audio devices
    echo "Available audio devices:"
    aplay -l 2>/dev/null || print_warning "No ALSA devices found"

    # Test audio
    if command -v speaker-test &> /dev/null; then
        read -p "Test audio output? (y/n) " -n 1 -r
        echo
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            speaker-test -t sine -f 1000 -l 1 &> /dev/null
            print_status "Audio test complete"
        fi
    fi

    print_status "Audio system configured"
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
After=network.target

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
    print_warning "To start the service: sudo systemctl start chatterpi"
    print_warning "To enable on boot: sudo systemctl enable chatterpi"
}

# Test installation
test_installation() {
    echo "Testing installation..."

    # Test Python import
    poetry run python -c "import chatterpi_ai; print('✓ ChatterPi AI module imports successfully')"

    # Test CUDA
    poetry run python -c "import torch; print(f'✓ PyTorch CUDA available: {torch.cuda.is_available()}')"

    # Test camera
    poetry run python -c "import cv2; cap = cv2.VideoCapture(0); print(f'✓ Camera accessible: {cap.isOpened()}'); cap.release()"

    print_status "Installation tests passed"
}

# Main setup flow
main() {
    echo "========================================="
    echo "ChatterPi AI Setup for Jetson Orin Nano"
    echo "========================================="
    echo "Version: 2.0.0"
    echo "Platform: NVIDIA Jetson Orin Nano 8GB"
    echo "========================================="
    echo ""

    # Setup steps with progress tracking
    local steps=(
        "check_jetson"
        "update_system"
        "install_dependencies"
        "install_cuda"
        "install_docker"
        "install_poetry"
        "setup_i2c"
        "setup_camera"
        "setup_audio"
        "clone_repo"
        "install_python_deps"
        "download_models"
        "create_env_file"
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
    echo "  CUDA: $(nvcc --version 2>&1 | head -n1)"
    echo "  Docker: $(docker --version 2>&1)"
    echo ""
    echo "Next steps:"
    echo "1. Edit .env file with your OpenAI API key"
    echo "2. Connect PCA9685 servo controller to I2C bus"
    echo "3. Connect camera (USB or RealSense)"
    echo "4. Connect audio devices (mic and speaker)"
    echo "5. Run: ./scripts/start_chatterpi.sh"
    echo ""
    echo "For web interface, visit: http://$(hostname -I | cut -d' ' -f1):8000"
    echo ""
    echo "To test hardware: poetry run python scripts/test_hardware.py"
    echo ""
    echo "Happy Halloween! 🎃"
}

# Run main function
main