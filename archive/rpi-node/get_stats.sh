#!/bin/bash

# --- RASPBERRY PI SYSTEM MONITORING ---
# This script extracts hardware-specific metrics using RPi-native tools.
# Useful for health checks and real-time dashboard updates.

# 1. Collect Metrics
# CPU Load (User + System)
CPU_LOAD=$(top -bn1 | grep "Cpu(s)" | awk '{print $2 + $4"%"}')

# Memory Usage: Used/Total (Percentage)
RAM_USAGE=$(free -m | awk '/Mem:/ { printf("%d/%dMB (%.2f%%)", $3, $2, $3/$2*100) }')

# Disk Usage for the Root partition (SD Card)
DISK_USAGE=$(df -h / | awk 'NR==2 {print $3 "/" $2 " (" $5 ")"}' )

# Hardware-specific: SoC Temperature using vcgencmd
# This is the most accurate way to measure thermal state on Raspberry Pi
CPU_TEMP=$(vcgencmd measure_temp | grep -oE '[0-9.]+' | cut -d. -f1)

# 2. Format and Output
# [DEVICE_NAME] placeholder for anonymity
echo "🍓 *System Status - [DEVICE_NAME]:*"
echo "🔥 Temp: $CPU_TEMP°C"
echo "🧠 RAM:  $RAM_USAGE"
echo "⚡ CPU:  $CPU_LOAD"
echo "💾 SD (Root): $DISK_USAGE"