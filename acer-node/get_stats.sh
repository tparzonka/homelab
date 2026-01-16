#!/bin/bash

# --- SYSTEM MONITORING SCRIPT ---
# This script gathers key system metrics for health reporting.
# Ideal for integration with notification bots (e.g., Telegram).

# 1. Gather Metrics
# CPU Usage (User + System)
CPU_USAGE=$(top -bn1 | grep "Cpu(s)" | awk '{print $2 + $4"%"}')

# RAM Usage: Used/Total (Percentage)
RAM_USAGE=$(free -m | awk '/Mem:/ { printf("%d/%dMB (%.2f%%)", $3, $2, $3/$2*100) }')

# Disk Usage for a specific mount point
# Replace [MOUNT_POINT] with your actual path (e.g., / or /mnt/data)
STORAGE_PATH="[MOUNT_POINT]"
DISK_USAGE=$(df -h "$STORAGE_PATH" | awk 'NR==2 {print $3 "/" $2 " (" $5 ")"}' )

# CPU Temperature (scaled to Celsius)
CPU_TEMP=$(cat /sys/class/thermal/thermal_zone0/temp | cut -c1-2)

# 2. Format and Output
# [SERVER_NAME] placeholder for professional anonymity
echo "💻 *System Status - [SERVER_NAME]:*"
echo "🔥 Temp: $CPU_TEMP°C"
echo "🧠 RAM:  $RAM_USAGE"
echo "⚡ CPU:  $CPU_USAGE"
echo "💾 Disk ($STORAGE_PATH): $DISK_USAGE"