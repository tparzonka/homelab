#!/usr/bin/env python3
"""Tryb gry: gdy konsola jest w użyciu (ekran główny lub gra), qBittorrent stoi.

Wejście w tryb gry: torrenty, które działają (filtr qBittorrenta „running”), dostają tag
TAG (i TAG_FORCED, jeśli były wymuszone) i dopiero potem są zatrzymywane. Wyjście: wznawiane
są tylko otagowane, tagi są zdejmowane. Znacznik żyje w samym qBittorrencie, więc awaria,
timeout czy uszkodzony plik nie gubią informacji, co wznowić; ręcznie zatrzymane torrenty
nigdy nie dostają tagu.

STATE_FILE służy tylko do raportowania (/gra w statusbocie). Tylko biblioteka standardowa.
Telegram: TOKEN/CHAT_ID ze statusbot.env.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# --- KONFIGURACJA ---
QBIT = "http://[DELL_LAN_IP]:8085/api/v2/"   # adres LAN jest na whiteliście qBita (127.0.0.1 -> 403)
STATE_FILE = "/var/lib/game-mode/state.json"
ENV_FILE = "/home/tomek/master-lab/statusbot/statusbot.env"
CONSOLE_STATE = "/run/console/state.json"     # pisany przez console-session (idle/home/playing)
INTERVAL = 5               # co ile sekund sprawdzać stan konsoli
UNKNOWN_GRACE = 60         # tyle sekund brak/nieczytelny stan konsoli nie zmienia trybu gry
TAG = "game-mode"
TAG_FORCED = "game-mode-forced"


def log(msg):
    print(msg, flush=True)


def default_state():
    return {"gaming": False, "count": 0, "since": None}


# --- TELEGRAM (w tle: awaria DNS/Telegrama nie może blokować pętli) ---
_env = {}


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
        log(f"brak {ENV_FILE}: {e} — powiadomienie pominięte")
    return env


def _send(text):
    global _env
    if not ("TOKEN" in _env and "CHAT_ID" in _env):
        _env = load_env()   # ponów odczyt: plik mógł być chwilowo nieczytelny (błąd właściciela z Samby)
    if not ("TOKEN" in _env and "CHAT_ID" in _env):
        return
    data = urllib.parse.urlencode({"chat_id": _env["CHAT_ID"], "text": text, "parse_mode": "HTML"}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{_env['TOKEN']}/sendMessage", data=data, timeout=15)
    except Exception as e:
        log(f"telegram failed: {e}")


def telegram(text):
    threading.Thread(target=_send, args=(text,), daemon=True).start()


# --- KONSOLA ---
def console_active():
    """True/False wg console-session; None, gdy stanu nie da się odczytać (np. restart demona)."""
    try:
        with open(CONSOLE_STATE) as f:
            data = json.load(f)
        return data.get("state", "idle") != "idle"
    except (OSError, ValueError, AttributeError) as e:
        log(f"stan konsoli nieczytelny: {e}")
        return None


# --- QBITTORRENT ---
def qbit(path, params=None):
    data = urllib.parse.urlencode(params).encode() if params is not None else None
    with urllib.request.urlopen(QBIT + path, data=data, timeout=10) as r:
        body = r.read()
    return json.loads(body) if body[:1] in (b"[", b"{") else body


def qbit_switch(action, hashes):
    """torrents/stop|start (API v5) z powrotem do pause|resume dla qBittorrenta 4.x."""
    legacy = {"stop": "pause", "start": "resume"}[action]
    try:
        qbit(f"torrents/{action}", {"hashes": hashes})
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        qbit(f"torrents/{legacy}", {"hashes": hashes})


def stop_running():
    """Otaguj działające torrenty, potem je zatrzymaj. Zwraca liczbę zatrzymanych."""
    running = qbit("torrents/info?filter=running")
    hashes = [t["hash"] for t in running]
    if not hashes:
        return 0
    forced = [t["hash"] for t in running if t.get("force_start")]
    qbit("torrents/addTags", {"hashes": "|".join(hashes), "tags": TAG})   # najpierw znacznik…
    if forced:
        qbit("torrents/addTags", {"hashes": "|".join(forced), "tags": TAG_FORCED})
    qbit_switch("stop", "|".join(hashes))                                # …potem zatrzymanie
    return len(hashes)


def start_tagged():
    """Wznów otagowane torrenty (wymuszone znów jako wymuszone) i zdejmij tagi. Zwraca liczbę."""
    tagged = qbit(f"torrents/info?tag={urllib.parse.quote(TAG)}")
    hashes = [t["hash"] for t in tagged]
    if not hashes:
        return 0
    joined = "|".join(hashes)
    qbit_switch("start", joined)
    forced = [t["hash"] for t in tagged if TAG_FORCED in (t.get("tags") or "").split(", ")]
    if forced:
        qbit("torrents/setForceStart", {"hashes": "|".join(forced), "value": "true"})
    qbit("torrents/removeTags", {"hashes": joined, "tags": f"{TAG},{TAG_FORCED}"})
    return len(hashes)


# --- STAN (raport dla /gra) ---
def load_state():
    state = default_state()
    try:
        with open(STATE_FILE) as f:
            data = json.load(f)
        if isinstance(data, dict):
            state.update({k: data[k] for k in state if k in data})
    except (OSError, ValueError) as e:
        log(f"stan trybu gry nieczytelny ({e}) — start od domyślnego")
    return state


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, STATE_FILE)


def minutes_since(ts):
    return max(0, (int(time.time()) - (ts or int(time.time()))) // 60)


def main():
    state = load_state()
    unknown_since = None
    log(f"start, tryb gry={'tak' if state['gaming'] else 'nie'}")
    while True:
        try:
            console_on = console_active()
            if console_on is None:
                unknown_since = unknown_since or time.monotonic()
                if time.monotonic() - unknown_since < UNKNOWN_GRACE:
                    console_on = state["gaming"]           # chwilowy brak stanu: nic nie zmieniaj
                else:
                    console_on = False
                    log(f"stan konsoli nieznany od {UNKNOWN_GRACE}s — traktuję jako wyłączoną")
            else:
                unknown_since = None

            if console_on:
                n = stop_running()   # przy wejściu i co obieg (torrenty dodane w trakcie gry, np. przez n8n)
                if not state["gaming"]:
                    state = {"gaming": True, "count": n, "since": int(time.time())}
                    save_state(state)
                    log(f"tryb gry ON, zatrzymano {n} torrentów")
                    telegram(f"🎮 <b>Tryb gry</b>: konsola włączona, wstrzymano torrenty: {n}")
                elif n:
                    state["count"] += n
                    save_state(state)
                    log(f"w trakcie gry zatrzymano kolejne {n}")
            else:
                n = start_tagged()   # także sprzątanie po awarii: otagowane torrenty przy wyłączonej konsoli
                if state["gaming"] or n:
                    mins = minutes_since(state["since"])
                    was_gaming = state["gaming"]
                    state = default_state()
                    save_state(state)
                    log(f"tryb gry OFF po {mins} min, wznowiono {n} torrentów")
                    if was_gaming:
                        telegram(f"⬇️ <b>Koniec gry</b> ({mins} min): wznowiono torrenty: {n}")
        except Exception as e:
            # qBit niedostępny itp. — stan się nie zmienia, ponowna próba w następnej pętli
            log(f"błąd: {e}")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
