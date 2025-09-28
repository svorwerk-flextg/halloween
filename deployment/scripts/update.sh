#!/bin/bash

# ChatterPi System Update Script
# Handles updates for application, Docker images, and system packages

set -e

# Configuration
CHATTERPI_HOME="/opt/chatterpi"
REPO_URL="https://github.com/ViennaMike/ChatterPi.git"
BACKUP_BEFORE_UPDATE="${BACKUP_BEFORE_UPDATE:-true}"
LOG_FILE="/var/log/chatterpi_update.log"

# Color codes
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

# Logging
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

# Create backup before update
create_backup() {
    if [ "$BACKUP_BEFORE_UPDATE" = "true" ]; then
        log "Creating backup before update..."
        "$CHATTERPI_HOME/scripts/backup.sh"
    fi
}

# Check for updates
check_updates() {
    log "Checking for updates..."

    cd "$CHATTERPI_HOME/app"

    # Fetch latest changes
    git fetch origin

    # Check if updates are available
    LOCAL=$(git rev-parse HEAD)
    REMOTE=$(git rev-parse origin/master)

    if [ "$LOCAL" = "$REMOTE" ]; then
        info "System is up to date (commit: ${LOCAL:0:7})"
        return 1
    else
        info "Updates available: ${LOCAL:0:7} -> ${REMOTE:0:7}"
        return 0
    fi
}

# Update application code
update_application() {
    log "Updating application code..."

    cd "$CHATTERPI_HOME/app"

    # Store current version
    PREVIOUS_VERSION=$(git rev-parse HEAD)

    # Pull latest changes
    if ! git pull origin master; then
        error "Failed to pull updates from repository"
    fi

    # Get new version
    NEW_VERSION=$(git rev-parse HEAD)

    log "Updated from ${PREVIOUS_VERSION:0:7} to ${NEW_VERSION:0:7}"

    # Check for breaking changes
    if git diff "$PREVIOUS_VERSION" "$NEW_VERSION" --name-only | grep -q "requirements\|pyproject\|docker\|compose"; then
        warn "Dependencies or Docker configuration changed - rebuild required"
        echo "REBUILD_REQUIRED=true" >> "$LOG_FILE"
    fi
}

# Update Docker images
update_docker_images() {
    log "Updating Docker images..."

    cd "$CHATTERPI_HOME/app"

    # Detect platform
    PLATFORM=$(detect_platform)

    # Build new images
    log "Building updated Docker images..."
    docker build \
        --build-arg PLATFORM="$PLATFORM" \
        --build-arg PYTHON_VERSION=3.11 \
        --build-arg POETRY_VERSION=1.7.1 \
        --target production \
        -t "chatterpi:latest" \
        -t "chatterpi:$(date +%Y%m%d)" \
        .

    # Update support images
    log "Pulling latest support images..."
    docker compose pull redis mosquitto prometheus grafana node-exporter loki promtail

    log "Docker images updated"
}

# Update system packages
update_system() {
    log "Updating system packages..."

    # Update package lists
    apt-get update

    # Upgrade packages
    apt-get upgrade -y

    # Platform-specific updates
    PLATFORM=$(detect_platform)

    if [ "$PLATFORM" = "jetson" ]; then
        # Update Jetson-specific packages
        if command -v jetson-stats &>/dev/null; then
            pip3 install --upgrade jetson-stats
        fi
    elif [ "$PLATFORM" = "raspberry" ]; then
        # Update Raspberry Pi firmware
        if command -v rpi-update &>/dev/null; then
            SKIP_WARNING=1 rpi-update
        fi
    fi

    log "System packages updated"
}

# Update configuration
update_configuration() {
    log "Updating configuration files..."

    # Copy new configuration templates
    if [ -d "$CHATTERPI_HOME/app/deployment/config" ]; then
        # Backup existing config
        cp -r "$CHATTERPI_HOME/config" "$CHATTERPI_HOME/config.backup.$(date +%Y%m%d)"

        # Merge new configuration
        for config_file in "$CHATTERPI_HOME/app/deployment/config"/*.yml; do
            filename=$(basename "$config_file")
            if [ -f "$CHATTERPI_HOME/config/$filename" ]; then
                info "Merging configuration: $filename"
                # Keep existing file, add new template with .new extension
                cp "$config_file" "$CHATTERPI_HOME/config/$filename.new"
            else
                info "Adding new configuration: $filename"
                cp "$config_file" "$CHATTERPI_HOME/config/"
            fi
        done
    fi

    log "Configuration updated"
}

# Run database migrations
run_migrations() {
    log "Running database migrations..."

    # Check if migrations are needed
    if [ -d "$CHATTERPI_HOME/app/migrations" ]; then
        docker run --rm \
            -v "$CHATTERPI_HOME/app:/app" \
            -v "$CHATTERPI_HOME/data:/data" \
            --network chatterpi-network \
            chatterpi:latest \
            python -m chatterpi_ai.migrations.run
    fi

    log "Migrations completed"
}

# Restart services
restart_services() {
    log "Restarting services..."

    # Stop current services
    systemctl stop chatterpi

    # Wait for clean shutdown
    sleep 10

    # Start services with new version
    systemctl start chatterpi

    # Wait for services to start
    sleep 30

    # Check health
    if ! "$CHATTERPI_HOME/scripts/health_check.sh"; then
        error "Services failed health check after update"
    fi

    log "Services restarted successfully"
}

# Rollback update
rollback() {
    error "Update failed - initiating rollback..."

    cd "$CHATTERPI_HOME/app"

    # Get previous version from log
    PREVIOUS_VERSION=$(grep "Updated from" "$LOG_FILE" | tail -1 | awk '{print $3}')

    if [ -n "$PREVIOUS_VERSION" ]; then
        log "Rolling back to version $PREVIOUS_VERSION"
        git checkout "$PREVIOUS_VERSION"

        # Restore backup configuration
        if [ -d "$CHATTERPI_HOME/config.backup."* ]; then
            latest_backup=$(ls -t "$CHATTERPI_HOME"/config.backup.* | head -1)
            rm -rf "$CHATTERPI_HOME/config"
            mv "$latest_backup" "$CHATTERPI_HOME/config"
        fi

        # Rebuild images with previous version
        update_docker_images

        # Restart services
        restart_services

        log "Rollback completed"
    else
        error "Cannot determine previous version for rollback"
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

# Cleanup old images
cleanup_old_images() {
    log "Cleaning up old Docker images..."

    # Keep only last 3 versions
    docker images chatterpi --format "{{.Tag}}" | \
        grep -E "^[0-9]{8}$" | \
        sort -r | \
        tail -n +4 | \
        xargs -I {} docker rmi "chatterpi:{}" 2>/dev/null || true

    # Clean up dangling images
    docker image prune -f

    log "Cleanup completed"
}

# Main update process
main() {
    log "========================================="
    log "ChatterPi System Update"
    log "========================================="

    # Check prerequisites
    check_root

    # Parse arguments
    case "${1:-}" in
        --check)
            if check_updates; then
                info "Updates are available"
                exit 0
            else
                info "System is up to date"
                exit 1
            fi
            ;;
        --force)
            warn "Force update requested"
            ;;
        --system-only)
            update_system
            exit 0
            ;;
        --rollback)
            rollback
            exit 0
            ;;
    esac

    # Check for updates
    if ! check_updates && [ "$1" != "--force" ]; then
        info "No updates available"
        exit 0
    fi

    # Confirm update
    if [ "$1" != "--force" ] && [ "$1" != "--auto" ]; then
        read -p "Do you want to proceed with the update? (y/n): " -n 1 -r
        echo
        if [[ ! $REPLY =~ ^[Yy]$ ]]; then
            info "Update cancelled"
            exit 0
        fi
    fi

    # Create backup
    create_backup

    # Perform update with error handling
    {
        update_application
        update_configuration
        update_docker_images
        run_migrations
        update_system
        restart_services
        cleanup_old_images
    } || {
        error "Update failed!"
        rollback
        exit 1
    }

    log "========================================="
    log "Update completed successfully!"
    log "========================================="

    # Show update summary
    info "Update Summary:"
    info "- Application updated to latest version"
    info "- Docker images rebuilt"
    info "- Configuration files updated"
    info "- Services restarted"
    info ""
    info "Access web UI: http://$(hostname -I | awk '{print $1}'):8000"
    info "View logs: journalctl -u chatterpi -f"
}

# Run update
main "$@"