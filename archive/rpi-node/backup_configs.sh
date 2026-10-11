#!/bin/bash

# --- CONFIGURATION ---
# Local path to your homelab configuration files
SOURCE_DIR="[PATH_TO_HOMELAB_ROOT]"
# Remote destination (rclone remote name and specific folder)
REMOTE_TARGET="[REMOTE_STORAGE_NAME]:[BACKUP_PATH_RPI]"

echo "--- Checking for configuration changes on Raspberry Pi: $(date) ---"

# 1. Selective Synchronization Logic
# We only sync small configuration files (Infrastructure as Code approach)
# while ignoring heavy container data or sensitive databases.
rclone sync "$SOURCE_DIR" "$REMOTE_TARGET" \
    --include "*.yml" \
    --include "*.yaml" \
    --include "*.sh" \
    --include "*.conf" \
    --include "*.json" \
    --exclude "**/etc-pihole/**" \
    --progress \
    --buffer-size 8M

echo "--- Synchronization completed successfully ---"