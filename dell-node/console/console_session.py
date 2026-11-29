#!/usr/bin/env python3
"""Konsola na TV: lockscreen / ekran główny / gra (Luna, Steam Link).

Maszyna stanów sterowana padem (evdev, USB i Bluetooth):
  idle --dowolny przycisk / podłączenie pada--> home
  home --/api/launch/<usługa>--> playing
  playing --PS przytrzymane 2 s--> home (usługa zamknięta)
  home|playing --15 min bez inputu--> idle (usługa zamknięta)
Stan trafia do STATE_FILE; game-mode wstrzymuje torrenty, gdy stan != idle.
Serwer HTTP tylko na 127.0.0.1: UI (Chrome w kiosku) + API. Tylko biblioteka standardowa.
"""
import glob
import json
import os
import select
import struct
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# --- KONFIGURACJA ---
BASE = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(BASE, "ui")
SERVICES_FILE = os.path.join(BASE, "services.json")
STATE_FILE = "/run/console/state.json"
PORT = 8765
HOME_URL = f"http://127.0.0.1:{PORT}/"
IDLE_TIMEOUT = int(os.environ.get("CONSOLE_IDLE_TIMEOUT", 900))   # 15 min bez inputu
PS_HOLD = 2.0                  # s przytrzymania PS = wyjście do ekranu głównego
LAUNCH_GRACE = 90              # s na start aplikacji, zanim uznamy, że się zamknęła
WAKE_COOLDOWN = 1.5            # s po ręcznym wyłączeniu trybu gry, w których pad nie budzi konsoli
WEATHER = {"name": "Toruń", "lat": 53.0138, "lon": 18.5984}
WEATHER_TTL = 1800
PAD_VENDOR = "054c"            # Sony (DS4 / DualSense)
ETH = "enp0s31f6"
RUNTIME = "/run/user/1001"

EV_KEY, EV_ABS = 0x01, 0x03
BTN_MODE = 316                 # przycisk PS
STICKS = {0, 1, 3, 4}          # ABS_X, ABS_Y, ABS_RX, ABS_RY (0..255, środek 128)
HATS = {16, 17}                # krzyżak
EVENT = struct.Struct("llHHi")  # struct input_event (64-bit)


def log(msg):
    print(msg, flush=True)


# --- PAD (evdev) ---
def pad_event_nodes():
    """Węzły /dev/input/eventN głównych urządzeń pada Sony (bez touchpada i żyroskopu)."""
    nodes = []
    try:
        blocks = open("/proc/bus/input/devices").read().split("\n\n")
    except OSError:
        return nodes
    for b in blocks:
        if f"Vendor={PAD_VENDOR}" not in b:
            continue
        name = next((l for l in b.splitlines() if l.startswith("N:")), "")
        if "Motion Sensors" in name or "Touchpad" in name:
            continue
        for l in b.splitlines():
            if l.startswith("H:"):
                nodes += ["/dev/input/" + h for h in l.split("=", 1)[1].split() if h.startswith("event")]
    return sorted(set(nodes))


def pad_battery():
    for d in glob.glob("/sys/class/power_supply/ps-controller-battery-*"):
        try:
            cap = int(open(d + "/capacity").read())
            status = open(d + "/status").read().strip()
            return {"level": cap, "charging": status in ("Charging", "Full")}
        except (OSError, ValueError):
            pass
    return None


class PadWatcher(threading.Thread):
    """Czyta evdev padów: zapisuje czas ostatniej aktywności i wykrywa przytrzymanie PS."""

    def __init__(self, session):
        super().__init__(daemon=True)
        self.session = session
        self.fds = {}            # ścieżka -> fd
        self.ps_down_at = None
        self.first_refresh = True   # pad podłączony już przy starcie usługi nie budzi konsoli

    def refresh(self):
        wanted = set(pad_event_nodes())
        for path in list(self.fds):
            if path not in wanted:
                os.close(self.fds.pop(path))
        for path in wanted - set(self.fds):
            try:
                self.fds[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                log(f"pad: otwarto {path}")
                if not self.first_refresh:
                    self.session.on_pad_connected()
            except OSError as e:
                log(f"pad: nie mogę otworzyć {path}: {e}")
        self.first_refresh = False

    def run(self):
        last_refresh = 0
        while True:
            if time.monotonic() - last_refresh > 2:
                self.refresh()
                last_refresh = time.monotonic()
            if self.ps_down_at and time.monotonic() - self.ps_down_at >= PS_HOLD:
                self.ps_down_at = None
                self.session.on_ps_hold()
            if not self.fds:
                time.sleep(0.5)
                continue
            ready, _, _ = select.select(list(self.fds.values()), [], [], 0.2)
            for fd in ready:
                try:
                    data = os.read(fd, EVENT.size * 64)
                except OSError:          # pad odłączony — refresh go usunie
                    last_refresh = 0
                    continue
                for off in range(0, len(data) - EVENT.size + 1, EVENT.size):
                    self.handle(*EVENT.unpack_from(data, off)[2:])

    def handle(self, etype, code, value):
        if etype == EV_KEY:
            if code == BTN_MODE:
                self.ps_down_at = time.monotonic() if value == 1 else None
            if value == 1:
                self.session.on_activity()
        elif etype == EV_ABS:
            if (code in STICKS and abs(value - 128) > 50) or (code in HATS and value != 0):
                self.session.on_activity()


# --- SWAY / APLIKACJE ---
def sway_env():
    socks = sorted(glob.glob(f"{RUNTIME}/sway-ipc.*.sock"), key=os.path.getmtime)
    env = dict(os.environ, XDG_RUNTIME_DIR=RUNTIME, WAYLAND_DISPLAY="wayland-1",
               DBUS_SESSION_BUS_ADDRESS=f"unix:path={RUNTIME}/bus")
    if socks:
        env["SWAYSOCK"] = socks[-1]
    return env


def run(cmd, timeout=20):
    try:
        return subprocess.run(cmd, env=sway_env(), timeout=timeout,
                              capture_output=True, text=True).returncode == 0
    except (OSError, subprocess.TimeoutExpired) as e:
        log(f"run {cmd[0]}: {e}")
        return False


def chrome_nav(url):
    return run(["/usr/local/bin/kiosk-cdp", "nav", url])


def chrome_fullscreen():
    """Przywróć Chrome'owi pełny ekran i fokus. Pełny ekran ma tylko jedno okno na pulpicie,
    więc Steam Link go zabiera — bez tego po powrocie widać pasek kart i adresu."""
    return run(["swaymsg", '[app_id="google-chrome"] fullscreen enable, focus'])


def flatpak_running(app_id):
    try:
        out = subprocess.run(["flatpak", "ps", "--columns=application"], env=sway_env(),
                             capture_output=True, text=True, timeout=10).stdout
        return app_id in out.split()
    except (OSError, subprocess.TimeoutExpired):
        return True   # w razie wątpliwości nie zamykamy sesji


def load_services():
    with open(SERVICES_FILE) as f:
        return {s["id"]: s for s in json.load(f)}


def start_service(svc):
    if svc["type"] == "web":
        return chrome_nav(svc["url"])
    if svc["type"] == "flatpak":
        # setpriv: sesja kiosku dziedziczy cap_wake_alarm, a bwrap (flatpak) odmawia startu z capami
        cmd = f"setpriv --inh-caps=-all --ambient-caps=-all flatpak run {svc['app_id']}"
        return run(["swaymsg", "exec", cmd])
    return False


def stop_service(svc):
    if svc["type"] == "web":
        chrome_nav(HOME_URL)
    elif svc["type"] == "flatpak":
        run(["flatpak", "kill", svc["app_id"]])
        time.sleep(1)
        chrome_fullscreen()


def service_alive(svc):
    if svc["type"] == "flatpak":
        return flatpak_running(svc["app_id"])
    return True


# --- SESJA ---
class Session:
    def __init__(self):
        self.lock = threading.RLock()
        self.services = load_services()
        self.state = "idle"
        self.service = None
        self.started_at = 0.0
        self.last_activity = 0.0
        self.last_fs_check = 0.0
        self.wake_blocked_until = 0.0
        self.write_state()

    def write_state(self):
        data = {"state": self.state, "service": self.service, "since": int(time.time())}
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, STATE_FILE)

    def set_state(self, state, service=None):
        if (state, service) != (self.state, self.service):
            log(f"stan: {self.state}/{self.service} -> {state}/{service}")
            self.state, self.service = state, service
            self.write_state()

    def on_activity(self):
        with self.lock:
            now = time.monotonic()
            if now < self.wake_blocked_until:
                return   # przycisk, który właśnie wyłączył tryb gry, nie może go od razu włączyć
            self.last_activity = now
            if self.state == "idle":
                self.set_state("home")

    def standby(self):
        """Ręczne wyłączenie trybu gry: zamknij usługę i przejdź w spoczynek (torrenty wracają)."""
        with self.lock:
            if self.state == "idle":
                return False
            log("tryb gry wyłączony ręcznie")
            self.stop_current()
            self.set_state("idle")
            self.wake_blocked_until = time.monotonic() + WAKE_COOLDOWN
            return True

    def on_pad_connected(self):
        self.on_activity()

    def on_ps_hold(self):
        with self.lock:
            if self.state == "playing":
                self.stop_current()
                self.set_state("home")

    def launch(self, sid):
        with self.lock:
            svc = self.services.get(sid)
            if not svc or self.state != "home":
                return False
            self.last_activity = time.monotonic()
            if not start_service(svc):
                return False
            self.started_at = time.monotonic()
            self.set_state("playing", sid)
            return True

    def stop_current(self):
        if self.service:
            stop_service(self.services[self.service])

    def tick(self):
        with self.lock:
            now = time.monotonic()
            if self.state != "idle" and now - self.last_activity > IDLE_TIMEOUT:
                log("bezczynność — koniec sesji")
                self.stop_current()
                chrome_nav(HOME_URL)
                self.set_state("idle")
            elif (self.state == "playing" and now - self.started_at > LAUNCH_GRACE
                  and not service_alive(self.services[self.service])):
                log(f"{self.service} zamknięty przez użytkownika")
                chrome_fullscreen()
                self.set_state("home")
            # poza grą w aplikacji natywnej Chrome zawsze ma być na pełnym ekranie (bez pasków)
            native = self.state == "playing" and self.services[self.service]["type"] != "web"
            if not native and now - self.last_fs_check > 10:
                self.last_fs_check = now
                chrome_fullscreen()

    def snapshot(self):
        with self.lock:
            left = max(0, int(IDLE_TIMEOUT - (time.monotonic() - self.last_activity)))
            return {
                "state": self.state, "service": self.service, "idle_left": left,
                "pad": {"present": bool(pad_event_nodes()), "battery": pad_battery()},
                "net": {"ethernet": open(f"/sys/class/net/{ETH}/operstate").read().strip() == "up"},
                "services": [{k: s.get(k) for k in ("id", "name", "subtitle", "accent", "logo", "bg", "launch_note")}
                             for s in self.services.values()],
            }


# --- POGODA (Open-Meteo, bez klucza API) ---
_weather = {"at": 0, "data": None}


def weather():
    if time.time() - _weather["at"] > WEATHER_TTL or _weather["data"] is None:
        url = (f"https://api.open-meteo.com/v1/forecast?latitude={WEATHER['lat']}&longitude={WEATHER['lon']}"
               "&current=temperature_2m,apparent_temperature,weather_code,is_day,wind_speed_10m"
               "&daily=temperature_2m_max,temperature_2m_min&timezone=Europe%2FWarsaw&forecast_days=1")
        try:
            with urllib.request.urlopen(url, timeout=10) as r:
                d = json.load(r)
            _weather["data"] = {
                "city": WEATHER["name"],
                "temp": round(d["current"]["temperature_2m"]),
                "feels": round(d["current"]["apparent_temperature"]),
                "code": d["current"]["weather_code"],
                "is_day": d["current"]["is_day"],
                "wind": round(d["current"]["wind_speed_10m"]),
                "max": round(d["daily"]["temperature_2m_max"][0]),
                "min": round(d["daily"]["temperature_2m_min"][0]),
            }
            _weather["at"] = time.time()
        except Exception as e:
            log(f"pogoda: {e}")
    return _weather["data"]


# --- HTTP ---
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json",
         ".woff2": "font/woff2"}


def make_handler(session):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/api/state":
                return self.send(200, session.snapshot())
            if self.path == "/api/weather":
                return self.send(200, weather() or {})
            rel = "index.html" if self.path in ("/", "") else self.path.lstrip("/").split("?")[0]
            path = os.path.realpath(os.path.join(UI_DIR, rel))
            if not path.startswith(os.path.realpath(UI_DIR) + os.sep) or not os.path.isfile(path):
                return self.send(404, {"error": "not found"})
            with open(path, "rb") as f:
                self.send(200, f.read(), TYPES.get(os.path.splitext(path)[1], "application/octet-stream"))

        def do_POST(self):
            if self.path.startswith("/api/launch/"):
                ok = session.launch(self.path.rsplit("/", 1)[1])
                return self.send(200 if ok else 409, {"ok": ok})
            if self.path == "/api/wake":
                session.on_activity()
                return self.send(200, {"ok": True})
            if self.path == "/api/standby":
                ok = session.standby()
                return self.send(200 if ok else 409, {"ok": ok})
            self.send(404, {"error": "not found"})

    return Handler


def main():
    session = Session()
    PadWatcher(session).start()
    threading.Thread(target=weather, daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), make_handler(session))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log(f"console-session na {HOME_URL}, bezczynność {IDLE_TIMEOUT}s")
    while True:
        session.tick()
        time.sleep(1)


if __name__ == "__main__":
    main()
