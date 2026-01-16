#!/bin/sh

# Telegram API Configuration
# Replace with your actual Bot Token and Chat ID
TOKEN="[YOUR_TELEGRAM_BOT_TOKEN]"
CHAT_ID="[YOUR_TELEGRAM_CHAT_ID]"

# 1. Notification Logic
# Triggers a Telegram alert when qBit finishes a download
DOWNLOAD_NAME="$1"
MESSAGE="🎬 qBit: Download complete -> $DOWNLOAD_NAME. Initiating automation for subtitles."

curl -s -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
    -d chat_id="$CHAT_ID" \
    -d text="$MESSAGE"

# 2. ARR Services Automation Logic
# Starts Radarr/Bazarr services and automatically stops them after 1 hour of inactivity
# to optimize system resources.

docker start radarr bazarr
touch /tmp/arr_active.lock

# Check if the watcher background process is already running
if [ ! -f /tmp/arr_watcher.lock ]; then
    touch /tmp/arr_watcher.lock
    (
        # Keep services running as long as the last activity (lock file update) 
        # was less than 3600 seconds (1 hour) ago.
        while [ $(($(date +%s) - $(stat -c %Y /tmp/arr_active.lock))) -lt 3600 ]; do 
            sleep 300 
        done
        
        # Shutdown services and cleanup lock files
        docker stop radarr bazarr
        rm -f /tmp/arr_*.lock
    ) &
fi