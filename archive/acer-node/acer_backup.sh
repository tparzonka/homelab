#!/bin/bash

# --- CONFIGURATION ---
# Remote destination (rclone remote name and path)
REMOTE_DEST="[REMOTE_STORAGE_NAME]:[BACKUP_DESTINATION_PATH]"
# Local source directory
SOURCE_DIR="[PATH_TO_HOMELAB_ROOT]"
# Base directory for relative tar paths
HOME_BASE="[YOUR_USER_HOME_PATH]"

DATE=$(date +%Y-%m-%d_%H%M)
BACKUP_NAME="homelab_config_$DATE.tar"
TEMP_FILE="/tmp/$BACKUP_NAME"

echo "--- MONITORING CHANGES: $(date) ---"

# 1. Change Detection Logic
# Checks if any .yml, .sh, or .conf files were modified in the last 24h (1440 min)
# This ensures we only run backups when the "recipes" (configuration) change.
CHANGES=$(find "$SOURCE_DIR" -maxdepth 3 -mmin -1440 \( -name "*.yml" -o -name "*.sh" -o -name "*.conf" \) | wc -l)

if [ "$CHANGES" -gt 0 ]; then
    echo "Detected $CHANGES configuration changes. Starting backup process..."
    
    # 2. Archive Configuration
    # We exclude heavy data, caches, and logs to keep the backup lightweight and fast.
    sudo tar -cf "$TEMP_FILE" -C "$HOME_BASE" \
        --ignore-failed-read \
        --exclude='homelab/media/downloads' \
        --exclude='homelab/media/config/jellyfin/cache' \
        --exclude='homelab/n8n/data/logs' \
        homelab

    # Ensure the temporary file is accessible for the move operation
    sudo chown [YOUR_USER]:[YOUR_GROUP] "$TEMP_FILE"

    # 3. Remote Upload
    # Using rclone to move the archive to cloud storage
    if rclone move "$TEMP_FILE" "$REMOTE_DEST" --progress --buffer-size 16M; then
        echo "--- BACKUP COMPLETED SUCCESSFULLY ---"
    fi
else
    echo "No configuration changes detected in the last 24 hours. Skipping backup."
fi