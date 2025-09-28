#!/bin/bash

# ChatterPi Backup Script
# Performs automated backups of data and configuration

set -e

# Configuration
CHATTERPI_HOME="/opt/chatterpi"
BACKUP_DIR="$CHATTERPI_HOME/backups"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_NAME="chatterpi_backup_$TIMESTAMP"

# Create backup directory
mkdir -p "$BACKUP_DIR"

# Logging
log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] $1"
}

# Backup function
perform_backup() {
    log "Starting backup: $BACKUP_NAME"

    # Create temporary backup directory
    TMP_BACKUP="/tmp/$BACKUP_NAME"
    mkdir -p "$TMP_BACKUP"

    # Backup configuration
    log "Backing up configuration..."
    cp -r "$CHATTERPI_HOME/config" "$TMP_BACKUP/"

    # Backup data (excluding large files)
    log "Backing up application data..."
    rsync -av \
        --exclude='*.log' \
        --exclude='*.tmp' \
        --exclude='cache/' \
        "$CHATTERPI_HOME/data/" "$TMP_BACKUP/data/"

    # Backup models (list only, not actual files)
    log "Creating model inventory..."
    ls -la "$CHATTERPI_HOME/models/" > "$TMP_BACKUP/models_inventory.txt"

    # Export Docker volumes
    log "Exporting Docker volumes..."
    docker run --rm \
        -v redis-data:/data \
        -v "$TMP_BACKUP:/backup" \
        alpine tar czf /backup/redis-data.tar.gz -C /data .

    # Database dump (if using PostgreSQL/MySQL)
    if docker ps | grep -q postgres; then
        log "Dumping PostgreSQL database..."
        docker exec chatterpi-postgres pg_dumpall -U chatterpi > "$TMP_BACKUP/postgres_dump.sql"
    fi

    # Create compressed archive
    log "Creating compressed archive..."
    tar czf "$BACKUP_DIR/$BACKUP_NAME.tar.gz" -C /tmp "$BACKUP_NAME"

    # Cleanup temporary directory
    rm -rf "$TMP_BACKUP"

    # Calculate backup size
    BACKUP_SIZE=$(du -h "$BACKUP_DIR/$BACKUP_NAME.tar.gz" | cut -f1)
    log "Backup complete: $BACKUP_NAME.tar.gz ($BACKUP_SIZE)"
}

# Cleanup old backups
cleanup_old_backups() {
    log "Cleaning up old backups (retention: $RETENTION_DAYS days)..."

    find "$BACKUP_DIR" -name "chatterpi_backup_*.tar.gz" -type f -mtime +$RETENTION_DAYS -delete

    # List remaining backups
    BACKUP_COUNT=$(ls -1 "$BACKUP_DIR"/chatterpi_backup_*.tar.gz 2>/dev/null | wc -l)
    log "Remaining backups: $BACKUP_COUNT"
}

# Upload to cloud (optional)
upload_to_cloud() {
    if [ -n "$AWS_S3_BUCKET" ]; then
        log "Uploading to S3..."
        aws s3 cp "$BACKUP_DIR/$BACKUP_NAME.tar.gz" "s3://$AWS_S3_BUCKET/chatterpi-backups/"
    fi

    if [ -n "$GDRIVE_FOLDER_ID" ]; then
        log "Uploading to Google Drive..."
        gdrive upload --parent "$GDRIVE_FOLDER_ID" "$BACKUP_DIR/$BACKUP_NAME.tar.gz"
    fi
}

# Verify backup
verify_backup() {
    log "Verifying backup integrity..."

    if tar tzf "$BACKUP_DIR/$BACKUP_NAME.tar.gz" > /dev/null 2>&1; then
        log "Backup verification successful"
        return 0
    else
        log "ERROR: Backup verification failed!"
        return 1
    fi
}

# Main
main() {
    log "========================================="
    log "ChatterPi Backup Starting"
    log "========================================="

    # Perform backup
    perform_backup

    # Verify backup
    if verify_backup; then
        # Upload to cloud if configured
        upload_to_cloud

        # Cleanup old backups
        cleanup_old_backups

        log "Backup process completed successfully"
    else
        log "Backup process failed!"
        exit 1
    fi
}

# Run backup
main "$@"