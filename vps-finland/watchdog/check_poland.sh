#!/bin/sh

# --- DISTRIBUTED CONNECTIVITY WATCHDOG (VPS NODE) ---
# This script runs on a remote VPS (Finland) to monitor the availability
# of the primary HomeLab (Poland) via a "Heartbeat" (Dead Man's Switch) logic.

# --- CONFIGURATION ---
TOKEN="[YOUR_TELEGRAM_BOT_TOKEN]"
CHAT_ID="[YOUR_TELEGRAM_CHAT_ID]"
# Path to the heartbeat file updated by the home server (e.g., via SCP or API)
HEARTBEAT_FILE="[PATH_TO_WATCHDOG]/last_heartbeat.txt"

# 1. Verification
# Ensure the heartbeat file exists to avoid false positives
if [ ! -f "$HEARTBEAT_FILE" ]; then
    touch "$HEARTBEAT_FILE"
    exit 0
fi

# 2. Latency Calculation
# Get the last modification time of the heartbeat file
LAST_HEARTBEAT=$(stat -c %Y "$HEARTBEAT_FILE")
CURRENT_TIME=$(date +%s)
TIME_DIFF=$((CURRENT_TIME - LAST_HEARTBEAT))

# 3. Alert Logic
# Trigger alert if no heartbeat was received for more than 10 minutes (600 seconds)
if [ $TIME_DIFF -gt 600 ]; then
    echo "CRITICAL: No heartbeat detected from HomeLab for $TIME_DIFF seconds!"
    
    ALERT_MESSAGE="🚨 ALARM: HomeLab Connectivity Loss! The primary site (Acer/RPi) has been offline for over 10 minutes. Please investigate power and network status."

    # Dispatch notification to Telegram
    curl -s -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
        -d chat_id="$CHAT_ID" \
        -d text="$ALERT_MESSAGE"
    
    # 4. Anti-Spam Mechanism (Snooze)
    # Update the file timestamp to 1 hour in the future.
    # This prevents alert flooding while the site is down.
    touch -d "+1 hour" "$HEARTBEAT_FILE"
fi