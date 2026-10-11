#!/bin/sh
# --- KONFIGURACJA TELEGRAM (zmienne z docker-compose / .env) ---
TOKEN="${TELEGRAM_BOT_TOKEN:?brak TELEGRAM_BOT_TOKEN}"
CHAT_ID="${TELEGRAM_CHAT_ID:?brak TELEGRAM_CHAT_ID}"

# Wiadomość ( $1 to nazwa torrenta przekazana z qBit)
MESSAGE="✅ Serwer: Pobieranie zakończone! -> $1"

# Wysyłka
curl -s -X POST "https://api.telegram.org/bot$TOKEN/sendMessage" \
     -d chat_id="$CHAT_ID" \
     -d text="$MESSAGE"
