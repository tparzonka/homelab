#!/bin/bash
# Paruje pada PS4 (DualShock 4) przez Bluetooth.
# Uzycie: pair_pad.sh [sekundy]  — potem SHARE+PS az pasek mruga podwojnie.
WINDOW=${1:-240}
LOG=/tmp/pair_pad.log; : > $LOG
FIFO=$(mktemp -u); mkfifo $FIFO
bluetoothctl < $FIFO >> $LOG 2>&1 &
BTPID=$!
exec 3> $FIFO
cmd() { echo "$1" >&3; }
cmd "power on"; cmd "agent NoInputNoOutput"; cmd "default-agent"; cmd "pairable on"; cmd "scan on"
MAC=""; end=$((SECONDS+WINDOW))
while [ $SECONDS -lt $end ] && [ -z "$MAC" ]; do
  sleep 1
  MAC=$(grep -a -i "Wireless Controller" $LOG | grep -o -E "([0-9A-F]{2}:){5}[0-9A-F]{2}" | head -1)
done
if [ -z "$MAC" ]; then echo "Nie znaleziono pada w ${WINDOW}s"; cmd "quit"; exec 3>&-; rm -f $FIFO; exit 1; fi
echo "Znaleziono pada: $MAC"
for i in 1 2 3; do
  cmd "pair $MAC"; sleep 12
  bluetoothctl info $MAC | grep -q "Paired: yes" && break
  echo "Proba $i nieudana, ponawiam..."
done
cmd "trust $MAC"; sleep 1; cmd "connect $MAC"; sleep 6
cmd "scan off"; cmd "quit"; exec 3>&-; wait $BTPID 2>/dev/null; rm -f $FIFO
bluetoothctl info $MAC | grep -E "Name|Paired|Bonded|Trusted|Connected"
grep -a -E "Failed|Error" $LOG | tail -5
ls /dev/input/js* 2>/dev/null && echo "PAD GOTOWY"
