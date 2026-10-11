#!/bin/sh
# --- WARTOWNIK FINLANDIA ---
# TOKEN i CHAT_ID w telegram.env obok skryptu (poza repo, chmod 600)
. "$(dirname "$0")/telegram.env"
FILE="/home/frog/watchdog/last_puk.txt"

# Oblicz czas od ostatniego pukania
LAST_PUK=$(stat -c %Y "$FILE")
NOW=$(date +%s)
DIFF=$((NOW - LAST_PUK))

# Jeśli brak sygnału > 10 min (600 sek)
if [ $DIFF -gt 600 ]; then
    curl -s -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
        -d chat_id="$CHAT_ID" \
        -d text="🚨 ALARM: Dell Master w Polsce jest OFFLINE! Brak sygnału od 10 minut. Sprawdź prąd i router."
    
    # Przesuń datę pliku o godzinę w przód, żeby nie spamować co 5 minut
    # (napisze ponownie za godzinę, jeśli nadal będzie offline)
    touch -d "+1 hour" "$FILE"
fi
