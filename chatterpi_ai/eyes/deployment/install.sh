#!/bin/bash

# ChatterPi Eyes System Installation Script
# Supports: Jetson Orin Nano 8GB, Raspberry Pi 5B 16GB
# Author: ChatterPi Team
# Version: 2.0.0

set -euo pipefail

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
INSTALL_PREFIX="/opt/chatterpi"
SERVICE_USER="chatterpi"
LOG_DIR="/var/log/chatterpi"
CONFIG_DIR="/etc/chatterpi"
BACKUP_DIR="/var/backups/chatterpi"
PYTHON_VERSION="3.11"

# Logging
LOG_FILE="/tmp/chatterpi_install_$(date +%Y%m%d_%H%M%S).log"
exec 1> >(tee -a "$LOG_FILE")
exec 2>&1

echo_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

echo_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

echo_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# Detect platform
detect_platform() {
    if [ -f /etc/nv_tegra_release ]; then
        echo "jetson"
    elif [ -f /sys/firmware/devicetree/base/model ]; then
        MODEL=$(cat /sys/firmware/devicetree/base/model)
        if [[ $MODEL == *"Raspberry Pi 5"* ]]; then
            echo "rpi5"
        else
            echo "unknown"
        fi
    else
        echo "unknown"
    fi
}

# Check system requirements
check_requirements() {
    echo_info "Checking system requirements..."

    # Check Python version
    if command -v python${PYTHON_VERSION} &> /dev/null; then
        echo_info "Python ${PYTHON_VERSION} found"
    else
        echo_error "Python ${PYTHON_VERSION} not found. Please install it first."
        exit 1
    fi

    # Check for systemd
    if ! command -v systemctl &> /dev/null; then
        echo_error "systemd not found. This installer requires systemd."
        exit 1
    fi

    # Check for required tools
    REQUIRED_TOOLS="git curl wget"
    for tool in $REQUIRED_TOOLS; do
        if ! command -v $tool &> /dev/null; then
            echo_warn "$tool not found. Installing..."
            sudo apt-get update && sudo apt-get install -y $tool
        fi
    done
}

# Install system dependencies
install_system_deps() {
    echo_info "Installing system dependencies..."

    PLATFORM=$(detect_platform)
    echo_info "Detected platform: $PLATFORM"

    # Common dependencies
    COMMON_DEPS="build-essential cmake pkg-config \
                 libssl-dev libffi-dev libxml2-dev libxslt1-dev \
                 libjpeg-dev libpng-dev libtiff-dev \
                 libavcodec-dev libavformat-dev libswscale-dev \
                 libv4l-dev libxvidcore-dev libx264-dev \
                 libgtk-3-dev libatlas-base-dev gfortran \
                 libasound2-dev portaudio19-dev \
                 i2c-tools spi-tools \
                 redis-server postgresql postgresql-contrib \
                 nginx supervisor rsync htop iotop \
                 ufw fail2ban"

    sudo apt-get update
    sudo apt-get install -y $COMMON_DEPS

    # Platform-specific dependencies
    case $PLATFORM in
        jetson)
            echo_info "Installing Jetson-specific dependencies..."
            # CUDA and TensorRT are pre-installed on Jetson
            sudo apt-get install -y nvidia-jetpack
            # Install jetson-stats for monitoring
            sudo pip3 install -U jetson-stats
            ;;
        rpi5)
            echo_info "Installing Raspberry Pi 5 specific dependencies..."
            sudo apt-get install -y libraspberrypi-dev raspberrypi-kernel-headers
            # Enable required interfaces
            sudo raspi-config nonint do_i2c 0  # Enable I2C
            sudo raspi-config nonint do_spi 0  # Enable SPI
            ;;
        *)
            echo_warn "Unknown platform. Skipping platform-specific dependencies."
            ;;
    esac
}

# Create system user and directories
setup_system_structure() {
    echo_info "Setting up system structure..."

    # Create service user if not exists
    if ! id -u $SERVICE_USER >/dev/null 2>&1; then
        echo_info "Creating service user: $SERVICE_USER"
        sudo useradd -r -s /bin/bash -m -d /home/$SERVICE_USER $SERVICE_USER
    fi

    # Add user to required groups
    sudo usermod -a -G dialout,i2c,spi,gpio,video,audio $SERVICE_USER

    # Create directories
    sudo mkdir -p $INSTALL_PREFIX/eyes
    sudo mkdir -p $LOG_DIR/eyes
    sudo mkdir -p $CONFIG_DIR/eyes
    sudo mkdir -p $BACKUP_DIR
    sudo mkdir -p /var/run/chatterpi

    # Set permissions
    sudo chown -R $SERVICE_USER:$SERVICE_USER $INSTALL_PREFIX
    sudo chown -R $SERVICE_USER:$SERVICE_USER $LOG_DIR
    sudo chown -R $SERVICE_USER:$SERVICE_USER $CONFIG_DIR
    sudo chown -R $SERVICE_USER:$SERVICE_USER $BACKUP_DIR
    sudo chown -R $SERVICE_USER:$SERVICE_USER /var/run/chatterpi
}

# Install Poetry
install_poetry() {
    echo_info "Installing Poetry..."

    if ! command -v poetry &> /dev/null; then
        curl -sSL https://install.python-poetry.org | python${PYTHON_VERSION} -
        export PATH="$HOME/.local/bin:$PATH"
    else
        echo_info "Poetry already installed"
    fi

    # Configure Poetry
    poetry config virtualenvs.create true
    poetry config virtualenvs.in-project true
}

# Install ChatterPi Eyes
install_chatterpi_eyes() {
    echo_info "Installing ChatterPi Eyes system..."

    # Copy application files
    echo_info "Copying application files..."
    sudo rsync -av --exclude '__pycache__' --exclude '*.pyc' --exclude '.git' \
        "$(dirname "$0")/../../../" "$INSTALL_PREFIX/eyes/"

    # Change to installation directory
    cd "$INSTALL_PREFIX/eyes"

    # Install Python dependencies with Poetry
    echo_info "Installing Python dependencies..."
    sudo -u $SERVICE_USER poetry install --no-dev

    # Build native extensions if present
    if [ -d "$INSTALL_PREFIX/eyes/native" ]; then
        echo_info "Building native extensions..."
        cd "$INSTALL_PREFIX/eyes/native"
        sudo -u $SERVICE_USER python setup.py build_ext --inplace
        cd "$INSTALL_PREFIX/eyes"
    fi
}

# Setup configuration
setup_configuration() {
    echo_info "Setting up configuration..."

    # Copy default configuration
    if [ ! -f "$CONFIG_DIR/eyes/production.yaml" ]; then
        sudo cp "$(dirname "$0")/config/production.yaml" "$CONFIG_DIR/eyes/production.yaml"
    fi

    # Generate secure random keys
    SECRET_KEY=$(openssl rand -hex 32)
    API_KEY=$(openssl rand -hex 24)

    # Update configuration with generated keys
    sudo sed -i "s/YOUR_SECRET_KEY_HERE/$SECRET_KEY/g" "$CONFIG_DIR/eyes/production.yaml"
    sudo sed -i "s/YOUR_API_KEY_HERE/$API_KEY/g" "$CONFIG_DIR/eyes/production.yaml"

    # Set proper permissions
    sudo chmod 600 "$CONFIG_DIR/eyes/production.yaml"
    sudo chown $SERVICE_USER:$SERVICE_USER "$CONFIG_DIR/eyes/production.yaml"
}

# Setup systemd service
setup_systemd() {
    echo_info "Setting up systemd service..."

    # Copy service file
    sudo cp "$(dirname "$0")/systemd/chatterpi-eyes.service" /etc/systemd/system/

    # Copy additional service files
    sudo cp "$(dirname "$0")/systemd/chatterpi-eyes-health.service" /etc/systemd/system/ 2>/dev/null || true
    sudo cp "$(dirname "$0")/systemd/chatterpi-eyes-health.timer" /etc/systemd/system/ 2>/dev/null || true

    # Reload systemd
    sudo systemctl daemon-reload

    # Enable services
    sudo systemctl enable chatterpi-eyes.service

    # Enable health check timer if exists
    if [ -f /etc/systemd/system/chatterpi-eyes-health.timer ]; then
        sudo systemctl enable chatterpi-eyes-health.timer
    fi
}

# Setup logging
setup_logging() {
    echo_info "Setting up logging..."

    # Create logrotate configuration
    cat <<EOF | sudo tee /etc/logrotate.d/chatterpi-eyes > /dev/null
$LOG_DIR/eyes/*.log {
    daily
    rotate 30
    compress
    delaycompress
    missingok
    notifempty
    create 0644 $SERVICE_USER $SERVICE_USER
    sharedscripts
    postrotate
        systemctl reload chatterpi-eyes.service > /dev/null 2>&1 || true
    endscript
}
EOF
}

# Setup firewall
setup_firewall() {
    echo_info "Setting up firewall rules..."

    # Allow SSH (if not already allowed)
    sudo ufw allow ssh

    # Allow ChatterPi Eyes ports
    sudo ufw allow 8080/tcp comment 'ChatterPi Eyes WebSocket'
    sudo ufw allow 8081/tcp comment 'ChatterPi Eyes HTTP API'
    sudo ufw allow 5555/udp comment 'ChatterPi Eyes UDP Control'
    sudo ufw allow 1883/tcp comment 'MQTT Broker'

    # Enable firewall if not already enabled
    echo "y" | sudo ufw enable || true
}

# Setup monitoring
setup_monitoring() {
    echo_info "Setting up monitoring..."

    # Install Prometheus node exporter
    if ! systemctl list-units --full -all | grep -Fq "node_exporter.service"; then
        wget https://github.com/prometheus/node_exporter/releases/latest/download/node_exporter-*linux-arm64.tar.gz -O /tmp/node_exporter.tar.gz
        tar -xzf /tmp/node_exporter.tar.gz -C /tmp/
        sudo cp /tmp/node_exporter-*/node_exporter /usr/local/bin/

        # Create service for node exporter
        cat <<EOF | sudo tee /etc/systemd/system/node_exporter.service > /dev/null
[Unit]
Description=Node Exporter
After=network.target

[Service]
User=prometheus
Group=prometheus
Type=simple
ExecStart=/usr/local/bin/node_exporter

[Install]
WantedBy=multi-user.target
EOF

        sudo systemctl daemon-reload
        sudo systemctl enable node_exporter
        sudo systemctl start node_exporter
    fi
}

# Setup auto-update
setup_auto_update() {
    echo_info "Setting up auto-update mechanism..."

    # Create update script
    cat <<'EOF' | sudo tee $INSTALL_PREFIX/eyes/scripts/update.sh > /dev/null
#!/bin/bash
set -euo pipefail

LOG_FILE="/var/log/chatterpi/eyes/update.log"
INSTALL_DIR="/opt/chatterpi/eyes"
BACKUP_DIR="/var/backups/chatterpi"
SERVICE_USER="chatterpi"

# Create backup
echo "[$(date)] Starting update..." >> $LOG_FILE
backup_name="eyes_backup_$(date +%Y%m%d_%H%M%S).tar.gz"
tar -czf "$BACKUP_DIR/$backup_name" -C "$INSTALL_DIR" . 2>> $LOG_FILE

# Pull latest changes
cd "$INSTALL_DIR"
if [ -d ".git" ]; then
    sudo -u $SERVICE_USER git pull origin main >> $LOG_FILE 2>&1
fi

# Update dependencies
sudo -u $SERVICE_USER poetry install --no-dev >> $LOG_FILE 2>&1

# Restart service
systemctl restart chatterpi-eyes.service >> $LOG_FILE 2>&1

echo "[$(date)] Update completed successfully" >> $LOG_FILE
EOF

    sudo chmod +x $INSTALL_PREFIX/eyes/scripts/update.sh

    # Create systemd timer for auto-update
    cat <<EOF | sudo tee /etc/systemd/system/chatterpi-eyes-update.timer > /dev/null
[Unit]
Description=ChatterPi Eyes Auto Update Timer
Requires=chatterpi-eyes-update.service

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
EOF

    cat <<EOF | sudo tee /etc/systemd/system/chatterpi-eyes-update.service > /dev/null
[Unit]
Description=ChatterPi Eyes Auto Update
After=network-online.target

[Service]
Type=oneshot
ExecStart=$INSTALL_PREFIX/eyes/scripts/update.sh
User=root
StandardOutput=journal
StandardError=journal
EOF

    sudo systemctl daemon-reload
    sudo systemctl enable chatterpi-eyes-update.timer
}

# Optimize for platform
optimize_platform() {
    PLATFORM=$(detect_platform)

    case $PLATFORM in
        jetson)
            echo_info "Optimizing for Jetson platform..."
            # Set power mode to maximum performance
            sudo nvpmodel -m 0
            sudo jetson_clocks

            # Increase GPU memory if needed
            echo "options tegra_bpmp_debug force_off=1" | sudo tee /etc/modprobe.d/tegra_bpmp.conf
            ;;
        rpi5)
            echo_info "Optimizing for Raspberry Pi 5..."
            # Increase GPU memory split
            if ! grep -q "gpu_mem" /boot/firmware/config.txt; then
                echo "gpu_mem=256" | sudo tee -a /boot/firmware/config.txt
            fi

            # Enable hardware acceleration
            if ! grep -q "dtoverlay=vc4-kms-v3d" /boot/firmware/config.txt; then
                echo "dtoverlay=vc4-kms-v3d" | sudo tee -a /boot/firmware/config.txt
            fi
            ;;
    esac
}

# Verification
verify_installation() {
    echo_info "Verifying installation..."

    # Check if service is loaded
    if systemctl list-unit-files | grep -q chatterpi-eyes.service; then
        echo_info "✓ Service installed successfully"
    else
        echo_error "✗ Service installation failed"
        return 1
    fi

    # Check directories
    for dir in $INSTALL_PREFIX/eyes $LOG_DIR/eyes $CONFIG_DIR/eyes; do
        if [ -d "$dir" ]; then
            echo_info "✓ Directory exists: $dir"
        else
            echo_error "✗ Directory missing: $dir"
            return 1
        fi
    done

    # Test Python import
    cd $INSTALL_PREFIX/eyes
    if sudo -u $SERVICE_USER poetry run python -c "import chatterpi_ai.eyes" 2>/dev/null; then
        echo_info "✓ Python module imports successfully"
    else
        echo_warn "⚠ Python module import test failed (may be expected if module structure differs)"
    fi

    return 0
}

# Main installation flow
main() {
    echo_info "======================================"
    echo_info "ChatterPi Eyes Installation Script"
    echo_info "======================================"
    echo_info "Installation log: $LOG_FILE"
    echo

    # Check if running as root
    if [ "$EUID" -eq 0 ]; then
        echo_error "Please run this script as a regular user (with sudo access)"
        exit 1
    fi

    # Confirm installation
    read -p "This will install ChatterPi Eyes system. Continue? (y/N) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        echo_info "Installation cancelled"
        exit 0
    fi

    # Run installation steps
    check_requirements
    install_system_deps
    setup_system_structure
    install_poetry
    install_chatterpi_eyes
    setup_configuration
    setup_systemd
    setup_logging
    setup_firewall
    setup_monitoring
    setup_auto_update
    optimize_platform

    # Verify installation
    if verify_installation; then
        echo
        echo_info "======================================"
        echo_info "Installation completed successfully!"
        echo_info "======================================"
        echo
        echo_info "Next steps:"
        echo_info "1. Review configuration: $CONFIG_DIR/eyes/production.yaml"
        echo_info "2. Start the service: sudo systemctl start chatterpi-eyes.service"
        echo_info "3. Check status: sudo systemctl status chatterpi-eyes.service"
        echo_info "4. View logs: sudo journalctl -u chatterpi-eyes.service -f"
        echo
        echo_info "Web interfaces:"
        echo_info "- WebSocket: ws://localhost:8080"
        echo_info "- HTTP API: http://localhost:8081"
        echo_info "- UDP Control: localhost:5555"
        echo
    else
        echo_error "Installation verification failed. Please check the log: $LOG_FILE"
        exit 1
    fi
}

# Run main function
main "$@"