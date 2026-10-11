#!/bin/bash

# --- CONFIGURATION ---
# Telegram API Credentials
TOKEN="[YOUR_TELEGRAM_BOT_TOKEN]"
CHAT_ID="[YOUR_TELEGRAM_CHAT_ID]"
SERVER_NAME=$(hostname)

# --- ALARM THRESHOLDS ---
# Max temperature in Celsius
MAX_TEMP=75
# Minimum available RAM in Megabytes
MIN_RAM_MB=150

# 1. Fetch System Metrics
# Get CPU temperature (standard Linux thermal zone interface)
CURRENT_TEMP=$(cat /sys/class/thermal/thermal_zone0/temp | cut -c1-2)

# Get available RAM in MB using the 'free' command
AVAILABLE_RAM=$(free -m | awk '/Mem:/ {print $7}')

# 2. Alert Logic
# Check for High Temperature
if [ "$CURRENT_TEMP" -gt "$MAX_TEMP" ]; then
    MESSAGE="🔥 HIGH TEMPERATURE ALERT ($SERVER_NAME): $CURRENT_TEMP°C! Immediate cooling check required."
    curl -s -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
        -d chat_id="$CHAT_ID" \
        -d text="$MESSAGE"
fi

# Check for Low Memory
if [ "$AVAILABLE_RAM" -lt "$MIN_RAM_MB" ]; then
    MESSAGE="⚠️ LOW MEMORY ALERT ($SERVER_NAME): Only $AVAILABLE_RAM MB remaining! System performance may be impacted."
    curl -s -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
        -d chat_id="$CHAT_ID" \
        -d text="$MESSAGE"
fi