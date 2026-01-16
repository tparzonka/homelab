#!/bin/bash

# --- RASPBERRY PI HEALTH WATCHDOG ---
# Monitors critical system thresholds (Temperature and RAM) 
# and sends real-time alerts via Telegram API.

# --- CONFIGURATION ---
TOKEN="[YOUR_TELEGRAM_BOT_TOKEN]"
CHAT_ID="[YOUR_TELEGRAM_CHAT_ID]"
HOSTNAME="[YOUR_DEVICE_HOSTNAME]"

# --- ALERT THRESHOLDS ---
# Max temperature before alert (Celsius)
MAX_TEMP=80
# Minimum available memory before alert (MB)
MIN_RAM_MB=50

# 1. Fetch System Metrics
# Using vcgencmd for accurate SoC temperature reading on RPi
CURRENT_TEMP=$(vcgencmd measure_temp | grep -oE '[0-9.]+' | cut -d. -f1)
# Get available RAM using the 'free' command
AVAILABLE_RAM=$(free -m | awk '/Mem:/ {print $7}')

# 2. Alert Logic
# Temperature Alert
if [ "$CURRENT_TEMP" -gt "$MAX_TEMP" ]; then
    MESSAGE="🔥 HIGH TEMP ALERT ($HOSTNAME): ${CURRENT_TEMP}°C! Please check cooling/ventilation."
    curl -s -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
        -d chat_id="$CHAT_ID" \
        -d text="$MESSAGE"
fi

# RAM Alert
if [ "$AVAILABLE_RAM" -lt "$MIN_RAM_MB" ]; then
    MESSAGE="⚠️ LOW MEMORY ALERT ($HOSTNAME): Critically low RAM available (${AVAILABLE_RAM} MB)!"
    curl -s -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
        -d chat_id="$CHAT_ID" \
        -d text="$MESSAGE"
fi