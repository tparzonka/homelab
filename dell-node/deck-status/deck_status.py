#!/usr/bin/env python3
"""Status Della dla widżetu na Note 3: JSON tylko do odczytu, w sieci domowej, z tokenem.

Korzysta z funkcji odczytu statusbota (sam bot się nie uruchamia: main() jest pod __name__).
Konfiguracja w deck-status.env: DECK_TOKEN=..., opcjonalnie PORT=8766.
Zapytanie: GET /status z nagłówkiem X-Token: <DECK_TOKEN>.
"""
import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "..", "statusbot"))
import statusbot as sb  # noqa: E402

CACHE_S = 20  # pomiar CPU trwa chwilę; częstsze zapytania dostają ostatni wynik


def load_env():
    env = {}
    with open(os.path.join(BASE, "deck-status.env")) as f:
        for line in f:
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                env[k] = v
    return env


ENV = load_env()
TOKEN = ENV["DECK_TOKEN"].encode()
PORT = int(ENV.get("PORT", "8766"))

_lock = threading.Lock()
_cache = {"czas": 0, "dane": None}


def tryb_gry():
    try:
        with open("/var/lib/game-mode/state.json") as f:
            return bool(json.load(f).get("gaming"))
    except (OSError, ValueError):
        return None


def zbierz():
    temp, _ = sb.cpu_temps()
    m = sb.meminfo()
    uzyte = m["MemTotal"] - m["MemAvailable"]
    kontenery, _ = sb.containers()
    return {
        "czas": int(time.time()),
        "uptime": sb.uptime(),
        "cpu": round(sb.cpu_usage(0.5), 1),
        "temp": temp,
        "wentylator": sb.fan_rpm(),
        "ram": [round(uzyte / 1024**3, 1), round(m["MemTotal"] / 1024**3, 1)],
        # Niezamontowany /mnt/data (znany gotcha po restarcie) raportujemy jako None, a nie zajętość systemu
        "dyski": {nazwa: (round(sb.disk(sciezka)[0], 1) if sciezka == "/" or os.path.ismount(sciezka) else None)
                  for sciezka, nazwa in sb.DISKS.items()},
        "kontenery": {n: (kontenery or {}).get(n, ("brak", ""))[0] for n in sb.CONTAINERS},
        "gra": tryb_gry(),
    }


def dane():
    with _lock:
        if time.time() - _cache["czas"] > CACHE_S or _cache["dane"] is None:
            _cache["dane"] = zbierz()
            _cache["czas"] = time.time()
        return _cache["dane"]


class Obsluga(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/status":
            self.send_error(404)
            return
        if not hmac.compare_digest(self.headers.get("X-Token", "").encode(), TOKEN):
            self.send_error(403)
            return
        body = json.dumps(dane(), ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass  # bez logowania każdego zapytania co minutę


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Obsluga).serve_forever()
