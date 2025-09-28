#!/bin/bash

# ChatterPi Eyes Backup Script
# Creates backups of configuration, data, and logs

set -euo pipefail

# Configuration
BACKUP_DIR="/var/backups/chatterpi"
CONFIG_DIR="/etc/chatterpi/eyes"
LOG_DIR="/var/log/chatterpi/eyes"
DATA_DIR="/opt/chatterpi/eyes/data"
RETENTION_DAYS=${BACKUP_RETENTION:-30}
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_NAME="chatterpi_eyes_backup_${TIMESTAMP}"

# Remote backup settings (optional)
REMOTE_BACKUP=${REMOTE_BACKUP:-false}
REMOTE_HOST=${REMOTE_HOST:-""}
REMOTE_USER=${REMOTE_USER:-""}
REMOTE_PATH=${REMOTE_PATH:-""}

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Logging
log_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
    logger -t "chatterpi-backup" "$1"
}

log_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
    logger -t "chatterpi-backup" -p warning "$1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
    logger -t "chatterpi-backup" -p err "$1"
}

# Create backup directory if it doesn't exist
create_backup_dir() {
    if [ ! -d "$BACKUP_DIR" ]; then
        log_info "Creating backup directory: $BACKUP_DIR"
        mkdir -p "$BACKUP_DIR"
    fi
}

# Stop services gracefully
stop_services() {
    log_info "Stopping ChatterPi Eyes service for backup..."

    # Send USR1 signal for graceful pause
    systemctl kill -s USR1 chatterpi-eyes.service || true
    sleep 2
}

# Start services
start_services() {
    log_info "Resuming ChatterPi Eyes service..."

    # Send USR2 signal to resume
    systemctl kill -s USR2 chatterpi-eyes.service || true
}

# Backup configuration files
backup_config() {
    log_info "Backing up configuration files..."

    if [ -d "$CONFIG_DIR" ]; then
        tar -czf "${BACKUP_DIR}/${BACKUP_NAME}_config.tar.gz" \
            -C "$(dirname "$CONFIG_DIR")" \
            "$(basename "$CONFIG_DIR")" 2>/dev/null || {
            log_error "Failed to backup configuration files"
            return 1
        }
    else
        log_warn "Configuration directory not found: $CONFIG_DIR"
    fi
}

# Backup log files
backup_logs() {
    log_info "Backing up log files..."

    if [ -d "$LOG_DIR" ]; then
        # Compress and backup only recent logs (last 7 days)
        find "$LOG_DIR" -name "*.log" -mtime -7 -print0 | \
            tar -czf "${BACKUP_DIR}/${BACKUP_NAME}_logs.tar.gz" \
            --null -T - 2>/dev/null || {
            log_warn "Failed to backup some log files"
        }
    else
        log_warn "Log directory not found: $LOG_DIR"
    fi
}

# Backup data files
backup_data() {
    log_info "Backing up data files..."

    if [ -d "$DATA_DIR" ]; then
        tar -czf "${BACKUP_DIR}/${BACKUP_NAME}_data.tar.gz" \
            -C "$(dirname "$DATA_DIR")" \
            "$(basename "$DATA_DIR")" \
            --exclude="*.tmp" \
            --exclude="*.cache" \
            --exclude="__pycache__" 2>/dev/null || {
            log_error "Failed to backup data files"
            return 1
        }
    else
        log_warn "Data directory not found: $DATA_DIR"
    fi
}

# Backup database (if PostgreSQL is used)
backup_database() {
    if command -v pg_dump > /dev/null 2>&1; then
        log_info "Backing up PostgreSQL database..."

        # Read database credentials from config or environment
        DB_NAME=${POSTGRES_DB:-chatterpi}
        DB_USER=${POSTGRES_USER:-chatterpi}
        DB_HOST=${POSTGRES_HOST:-localhost}

        PGPASSWORD=${POSTGRES_PASSWORD:-} pg_dump \
            -h "$DB_HOST" \
            -U "$DB_USER" \
            -d "$DB_NAME" \
            -f "${BACKUP_DIR}/${BACKUP_NAME}_database.sql" 2>/dev/null || {
            log_warn "Database backup failed (database might not be in use)"
        }

        # Compress the SQL dump
        if [ -f "${BACKUP_DIR}/${BACKUP_NAME}_database.sql" ]; then
            gzip "${BACKUP_DIR}/${BACKUP_NAME}_database.sql"
        fi
    fi
}

# Backup Redis data (if Redis is used)
backup_redis() {
    if command -v redis-cli > /dev/null 2>&1; then
        log_info "Backing up Redis data..."

        redis-cli --rdb "${BACKUP_DIR}/${BACKUP_NAME}_redis.rdb" 2>/dev/null || {
            log_warn "Redis backup failed (Redis might not be in use)"
        }
    fi
}

# Create metadata file
create_metadata() {
    log_info "Creating backup metadata..."

    cat > "${BACKUP_DIR}/${BACKUP_NAME}_metadata.json" <<EOF
{
    "timestamp": "${TIMESTAMP}",
    "hostname": "$(hostname)",
    "platform": "$(uname -m)",
    "kernel": "$(uname -r)",
    "chatterpi_version": "2.0.0",
    "backup_components": {
        "config": $([ -f "${BACKUP_DIR}/${BACKUP_NAME}_config.tar.gz" ] && echo "true" || echo "false"),
        "logs": $([ -f "${BACKUP_DIR}/${BACKUP_NAME}_logs.tar.gz" ] && echo "true" || echo "false"),
        "data": $([ -f "${BACKUP_DIR}/${BACKUP_NAME}_data.tar.gz" ] && echo "true" || echo "false"),
        "database": $([ -f "${BACKUP_DIR}/${BACKUP_NAME}_database.sql.gz" ] && echo "true" || echo "false"),
        "redis": $([ -f "${BACKUP_DIR}/${BACKUP_NAME}_redis.rdb" ] && echo "true" || echo "false")
    },
    "disk_usage": "$(df -h / | tail -1 | awk '{print $5}')",
    "memory_usage": "$(free -h | grep Mem | awk '{print $3 "/" $2}')"
}
EOF
}

# Create consolidated backup archive
create_archive() {
    log_info "Creating consolidated backup archive..."

    cd "$BACKUP_DIR"
    tar -czf "${BACKUP_NAME}.tar.gz" \
        ${BACKUP_NAME}_*.* 2>/dev/null || {
        log_error "Failed to create backup archive"
        return 1
    }

    # Remove individual backup files after archiving
    rm -f ${BACKUP_NAME}_*.*[!z]

    log_info "Backup archive created: ${BACKUP_DIR}/${BACKUP_NAME}.tar.gz"

    # Calculate and log backup size
    BACKUP_SIZE=$(du -h "${BACKUP_NAME}.tar.gz" | cut -f1)
    log_info "Backup size: $BACKUP_SIZE"
}

# Upload backup to remote location
upload_remote() {
    if [ "$REMOTE_BACKUP" = "true" ] && [ -n "$REMOTE_HOST" ]; then
        log_info "Uploading backup to remote server..."

        if command -v rsync > /dev/null 2>&1; then
            rsync -avz --progress \
                "${BACKUP_DIR}/${BACKUP_NAME}.tar.gz" \
                "${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_PATH}/" || {
                log_error "Failed to upload backup to remote server"
                return 1
            }
        elif command -v scp > /dev/null 2>&1; then
            scp "${BACKUP_DIR}/${BACKUP_NAME}.tar.gz" \
                "${REMOTE_USER}@${REMOTE_HOST}:${REMOTE_PATH}/" || {
                log_error "Failed to upload backup to remote server"
                return 1
            }
        else
            log_warn "No remote copy tool available (rsync or scp)"
        fi
    fi
}

# Clean up old backups
cleanup_old_backups() {
    log_info "Cleaning up backups older than $RETENTION_DAYS days..."

    find "$BACKUP_DIR" -name "chatterpi_eyes_backup_*.tar.gz" \
        -mtime +$RETENTION_DAYS -delete 2>/dev/null || {
        log_warn "Failed to clean some old backups"
    }

    # List remaining backups
    BACKUP_COUNT=$(find "$BACKUP_DIR" -name "chatterpi_eyes_backup_*.tar.gz" | wc -l)
    log_info "Remaining backups: $BACKUP_COUNT"
}

# Verify backup integrity
verify_backup() {
    log_info "Verifying backup integrity..."

    if tar -tzf "${BACKUP_DIR}/${BACKUP_NAME}.tar.gz" > /dev/null 2>&1; then
        log_info "Backup verification successful"
        return 0
    else
        log_error "Backup verification failed!"
        return 1
    fi
}

# Send notification
send_notification() {
    local status=$1
    local message=$2

    # Log to system journal
    if [ "$status" = "success" ]; then
        logger -t "chatterpi-backup" -p info "$message"
    else
        logger -t "chatterpi-backup" -p err "$message"
    fi

    # Send webhook notification if configured
    if [ -n "${BACKUP_WEBHOOK_URL:-}" ]; then
        curl -X POST "$BACKUP_WEBHOOK_URL" \
            -H "Content-Type: application/json" \
            -d "{\"service\":\"chatterpi-backup\",\"status\":\"$status\",\"message\":\"$message\",\"timestamp\":\"$(date -Iseconds)\"}" \
            > /dev/null 2>&1 || true
    fi
}

# Main backup process
main() {
    log_info "======================================"
    log_info "Starting ChatterPi Eyes Backup"
    log_info "======================================"

    # Check if running as root or with sudo
    if [ "$EUID" -ne 0 ]; then
        log_error "This script must be run as root"
        exit 1
    fi

    # Create backup directory
    create_backup_dir

    # Stop services for consistent backup
    stop_services

    # Perform backups
    backup_config
    backup_logs
    backup_data
    backup_database
    backup_redis

    # Resume services
    start_services

    # Create metadata and archive
    create_metadata
    create_archive

    # Verify backup
    if verify_backup; then
        # Upload to remote if configured
        upload_remote

        # Clean up old backups
        cleanup_old_backups

        log_info "======================================"
        log_info "Backup completed successfully!"
        log_info "======================================"

        send_notification "success" "ChatterPi Eyes backup completed successfully. Size: $BACKUP_SIZE"
        exit 0
    else
        log_error "======================================"
        log_error "Backup failed!"
        log_error "======================================"

        send_notification "failure" "ChatterPi Eyes backup failed. Check logs for details."
        exit 1
    fi
}

# Run main function
main "$@"