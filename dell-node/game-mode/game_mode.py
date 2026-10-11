#!/usr/bin/env python3
"""Tryb gry: gdy pad PS4 jest połączony przez Bluetooth, qBittorrent stoi.

Wejście w tryb gry: zapamiętuje aktywne torrenty (pobierane i seedowane)
w STATE_FILE i zatrzymuje je. Wyjście: wznawia tylko zapamiętane.
Stan jest na dysku, więc restart serwera w trakcie gry niczego nie gubi.
Tylko biblioteka standardowa. Telegram: TOKEN/CHAT_ID ze statusbot.env.
"""
import json
import os
import time
import urllib.parse
import urllib.request

# --- KONFIGURACJA ---
QBIT = "http://[DELL_LAN_IP]:8085/api/v2/"   # adres LAN (whitelista qBita); 127.0.0.1 dostaje 403
STATE_FILE = "/var/lib/game-mode/state.json"
ENV_FILE = "/home/tomek/master-lab/statusbot/statusbot.env"
INTERVAL = 5               # co ile sekund sprawdzać pada
PAD_VENDOR = "054c"        # Sony (DualShock 4 / DualSense)
BT_BUS = "0005"

ACTIVE_STATES = {
    "downloading", "stalledDL", "metaDL", "forcedMetaDL", "forcedDL", "queuedDL",
    "uploading", "stalledUP", "forcedUP", "queuedUP",
    "checkingDL", "checkingUP", "checkingResumeData", "moving",
}
FORCED_STATES = {"forcedDL", "forcedUP", "forcedMetaDL"}


def log(msg):
    print(msg, flush=True)


def load_env():
    env = {}
    try:
        with open(ENV_FILE) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError as e:
        log(f"brak {ENV_FILE}: {e} — powiadomienia wyłączone")
    return env


ENV = load_env()


def telegram(text):
    if "TOKEN" not in ENV:
        return
    data = urllib.parse.urlencode({"chat_id": ENV["CHAT_ID"], "text": text, "parse_mode": "HTML"}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{ENV['TOKEN']}/sendMessage", data=data, timeout=15)
    except Exception as e:
        log(f"telegram failed: {e}")


# --- PAD ---
def pad_connected():
    """Czy w systemie jest pad Sony podłączony przez Bluetooth."""
    try:
        with open("/proc/bus/input/devices") as f:
            blocks = f.read().split("\n\n")
    except OSError:
        return False
    for b in blocks:
        first = b.splitlines()[0] if b else ""
        if f"Bus={BT_BUS}" in first and f"Vendor={PAD_VENDOR}" in first and "js" in b:
            return True
    return False


# --- QBITTORRENT ---
def qbit(path, params=None):
    data = urllib.parse.urlencode(params).encode() if params is not None else None
    with urllib.request.urlopen(QBIT + path, data=data, timeout=10) as r:
        body = r.read()
    return json.loads(body) if body[:1] in (b"[", b"{") else body


def stop_active():
    torrents = qbit("torrents/info")
    active = [t for t in torrents if t["state"] in ACTIVE_STATES]
    hashes = [t["hash"] for t in active]
    forced = [t["hash"] for t in active if t["state"] in FORCED_STATES]
    if hashes:
        qbit("torrents/stop", {"hashes": "|".join(hashes)})
    return hashes, forced


def start_saved(hashes, forced):
    if hashes:
        qbit("torrents/start", {"hashes": "|".join(hashes)})
    if forced:
        qbit("torrents/setForceStart", {"hashes": "|".join(forced), "value": "true"})


# --- STAN ---
def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"gaming": False, "hashes": [], "forced": [], "since": None}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


def main():
    state = load_state()
    save_state(state)
    log(f"start, tryb gry={'tak' if state['gaming'] else 'nie'}")
    while True:
        pad = pad_connected()
        try:
            if pad and not state["gaming"]:
                hashes, forced = stop_active()
                state = {"gaming": True, "hashes": hashes, "forced": forced, "since": int(time.time())}
                save_state(state)
                log(f"tryb gry ON, zatrzymano {len(hashes)} torrentów")
                telegram(f"🎮 <b>Tryb gry</b>: pad połączony, wstrzymano torrenty: {len(hashes)}")
            elif pad and state["gaming"]:
                # torrenty dodane/wznowione w trakcie gry (np. przez n8n) też stają
                hashes, forced = stop_active()
                if hashes:
                    state["hashes"] = sorted(set(state["hashes"]) | set(hashes))
                    state["forced"] = sorted(set(state["forced"]) | set(forced))
                    save_state(state)
                    log(f"w trakcie gry zatrzymano kolejne {len(hashes)}")
            elif not pad and state["gaming"]:
                start_saved(state["hashes"], state["forced"])
                n = len(state["hashes"])
                mins = (int(time.time()) - (state["since"] or int(time.time()))) // 60
                state = {"gaming": False, "hashes": [], "forced": [], "since": None}
                save_state(state)
                log(f"tryb gry OFF po {mins} min, wznowiono {n} torrentów")
                telegram(f"⬇️ <b>Koniec gry</b> ({mins} min): wznowiono torrenty: {n}")
        except Exception as e:
            # qBit niedostępny itp. — stan się nie zmienia, ponowna próba w następnej pętli
            log(f"błąd: {e}")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
