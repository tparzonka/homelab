#!/usr/bin/env python3
"""Telegram bot: odpytywanie stanu serwera Dell + automatyczne alerty.

Tylko biblioteka standardowa. Konfiguracja w statusbot.env (TOKEN, CHAT_ID).
Long polling (getUpdates) - nie wymaga otwartych portów.
"""
import glob
import html
import json
import os
import shutil
import subprocess
import threading
import time
import urllib.parse
import urllib.request

# --- KONFIGURACJA ---
BASE = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE, "statusbot.env")

DISKS = {"/": "System", "/mnt/data": "Magazyn"}
CONTAINERS = ["jellyfin", "qbittorrent", "n8n_master"]
# usługi systemowe (nie kontenery): Samba działa natywnie od 2026-10-23, media-organizer od 2026-10-23
SERVICES = {"smbd": "Samba (dyski Y:/Z: w Windowsie)", "media-organizer": "media-organizer (biblioteka Jellyfin)",
            "tailscaled": "Tailscale"}

ALERT_INTERVAL = 60        # co ile sekund sprawdzać
TEMP_ALERT = 80            # °C - alarm (CPU package)
TEMP_CLEAR = 72            # °C - odwołanie alarmu
TEMP_STRIKES = 3           # ile kolejnych pomiarów ponad progiem
DISK_ALERT = 90            # % zajętości
DISK_CLEAR = 87
RAM_ALERT = 10             # % dostępnej pamięci - alarm poniżej
RAM_CLEAR = 15
CONTAINER_STRIKES = 2      # kontener musi leżeć przez 2 sprawdzenia


def load_env():
    env = {}
    with open(ENV_FILE) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


ENV = load_env()
TOKEN = ENV["TOKEN"]
CHAT_ID = str(ENV["CHAT_ID"])
API = f"https://api.telegram.org/bot{TOKEN}/"


# --- TELEGRAM ---
def tg(method, params=None, timeout=15):
    data = urllib.parse.urlencode(params or {}).encode()
    with urllib.request.urlopen(API + method, data=data, timeout=timeout) as r:
        return json.load(r)


def send(text, chat_id=CHAT_ID):
    try:
        tg("sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "HTML"})
    except Exception as e:
        print(f"send failed: {e}", flush=True)


# --- ODCZYTY ---
def read(path, default=None):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def hwmon(name):
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        if read(f"{d}/name") == name:
            return d
    return None


def cpu_temps():
    """Zwraca (package, {rdzeń: temp})."""
    d = hwmon("coretemp")
    pkg, cores = None, {}
    if not d:
        return pkg, cores
    for inp in sorted(glob.glob(f"{d}/temp*_input")):
        label = read(inp.replace("_input", "_label"), "")
        val = int(read(inp, "0")) / 1000
        if label.startswith("Package"):
            pkg = val
        else:
            cores[label.replace("Core ", "Rdzeń ")] = val
    return pkg, cores


def other_temps():
    out = {}
    d = hwmon("pch_skylake")
    if d:
        out["Chipset (PCH)"] = int(read(f"{d}/temp1_input", "0")) / 1000
    d = hwmon("dell_smm")
    if d:
        out["Płyta (Dell)"] = int(read(f"{d}/temp1_input", "0")) / 1000
    return out


def fan_rpm():
    d = hwmon("dell_smm")
    return int(read(f"{d}/fan1_input", "0")) if d else None


def cpu_usage(interval=1.0):
    def snap():
        vals = list(map(int, read("/proc/stat").splitlines()[0].split()[1:]))
        idle = vals[3] + vals[4]
        return idle, sum(vals)
    i1, t1 = snap()
    time.sleep(interval)
    i2, t2 = snap()
    return 100 * (1 - (i2 - i1) / max(t2 - t1, 1))


def meminfo():
    m = {}
    for line in read("/proc/meminfo").splitlines():
        k, v = line.split(":")
        m[k] = int(v.split()[0]) * 1024
    return m


def gib(b):
    return f"{b / 1024**3:.1f} GB"


def disk(path):
    # Jak df: zarezerwowane bloki roota nie liczą się jako dostępne
    u = shutil.disk_usage(path)
    usable = u.used + u.free
    return u.used / usable * 100, u.used, usable


def uptime():
    s = int(float(read("/proc/uptime").split()[0]))
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    return f"{d}d {h}h {s // 60}m"


def containers():
    try:
        out = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.State}}\t{{.Status}}"],
            capture_output=True, text=True, timeout=15).stdout
    except Exception as e:
        return None, str(e)
    res = {}
    for line in out.splitlines():
        name, state, status = line.split("\t")
        res[name] = (state, status)
    return res, None


def gpu():
    """Próbka intel_gpu_top ~1.5 s. Zwraca dict albo None."""
    try:
        p = subprocess.run(["intel_gpu_top", "-J", "-s", "1500"],
                           capture_output=True, text=True, timeout=4)
        raw = p.stdout
    except subprocess.TimeoutExpired as e:
        raw = e.stdout.decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
    except FileNotFoundError:
        return None
    # Strumień JSON bez zamkniętej tablicy - bierzemy ostatni pełny obiekt
    dec, idx, last = json.JSONDecoder(), raw.find("{"), None
    while idx != -1:
        try:
            obj, end = dec.raw_decode(raw, idx)
            last = obj
            idx = raw.find("{", end)
        except json.JSONDecodeError:
            break
    return last


# --- FORMATOWANIE ---
def temp_icon(t):
    return "🔥" if t >= TEMP_ALERT else "🟠" if t >= 65 else "🟢"


def pct_icon(p, warn=75, crit=DISK_ALERT):
    return "🔴" if p >= crit else "🟠" if p >= warn else "🟢"


def fmt_temp():
    pkg, cores = cpu_temps()
    lines = ["<b>🌡 Temperatury</b>"]
    if pkg is not None:
        lines.append(f"{temp_icon(pkg)} CPU (package): <b>{pkg:.0f}°C</b>")
    lines += [f"   {k}: {v:.0f}°C" for k, v in cores.items()]
    lines += [f"{temp_icon(v)} {k}: {v:.0f}°C" for k, v in other_temps().items()]
    rpm = fan_rpm()
    if rpm is not None:
        lines.append(f"🌀 Wentylator: {rpm} RPM")
    lines.append("<i>iGPU dzieli temperaturę z CPU</i>")
    return "\n".join(lines)


def fmt_cpu():
    use = cpu_usage()
    load = read("/proc/loadavg").split()[:3]
    return (f"<b>🧠 CPU</b>\n{pct_icon(use, 70, 90)} Użycie: <b>{use:.0f}%</b> "
            f"({os.cpu_count()} rdzenie)\nLoad: {' / '.join(load)} (1/5/15 min)")


def fmt_ram():
    m = meminfo()
    total, avail = m["MemTotal"], m["MemAvailable"]
    used_pct = (total - avail) / total * 100
    swap_used = m["SwapTotal"] - m["SwapFree"]
    return (f"<b>💾 RAM</b>\n{pct_icon(used_pct, 75, 100 - RAM_ALERT)} "
            f"Użyte: <b>{gib(total - avail)}</b> / {gib(total)} ({used_pct:.0f}%)\n"
            f"Swap: {gib(swap_used)} / {gib(m['SwapTotal'])}")


def fmt_disks():
    lines = ["<b>🗄 Dyski</b>"]
    for path, name in DISKS.items():
        if path != "/" and not os.path.ismount(path):
            lines.append(f"🔴 {name} ({path}): <b>NIE ZAMONTOWANY!</b>")
            continue
        pct, used, total = disk(path)
        lines.append(f"{pct_icon(pct)} {name} ({path}): <b>{pct:.0f}%</b> "
                     f"— {gib(used)} / {gib(total)}, wolne {gib(total - used)}")
    return "\n".join(lines)


def fmt_gpu():
    g = gpu()
    if not g:
        return "<b>🎮 GPU</b>\nBrak odczytu (intel_gpu_top)"
    eng = g.get("engines", {})
    names = {"Render/3D": "Render/3D", "Video": "Video (transkodowanie)",
             "VideoEnhance": "VideoEnhance", "Blitter": "Blitter"}
    lines = ["<b>🎮 GPU (Intel HD 530)</b>"]
    for k, label in names.items():
        busy = eng.get(k, {}).get("busy")
        if busy is not None:
            lines.append(f"{pct_icon(busy, 50, 90)} {label}: {busy:.0f}%")
    freq = g.get("frequency", {}).get("actual")
    if freq is not None:
        lines.append(f"Taktowanie: {freq:.0f} MHz")
    pw = g.get("power", {})
    if "Package" in pw:
        lines.append(f"Pobór CPU+GPU: {pw['Package']:.1f} W")
    return "\n".join(lines)


def fmt_docker():
    res, err = containers()
    if res is None:
        return f"<b>🐳 Docker</b>\nBłąd: {html.escape(err)}"
    lines = ["<b>🐳 Docker</b>"]
    for name in CONTAINERS:
        state, status = res.get(name, ("brak", "nie istnieje"))
        icon = "🟢" if state == "running" else "🔴"
        lines.append(f"{icon} {name}: {html.escape(status)}")
    return "\n".join(lines)


def fmt_status():
    return "\n\n".join([
        f"<b>🖥 Dell — stan serwera</b>\n⏱ Uptime: {uptime()}",
        fmt_cpu(), fmt_temp(), fmt_ram(), fmt_disks(), fmt_gpu(), fmt_docker(),
    ])


def fmt_game():
    try:
        with open("/var/lib/game-mode/state.json") as f:
            st = json.load(f)
    except (OSError, ValueError):
        return "<b>🎮 Tryb gry</b>\nBrak danych (game-mode.service nie działa?)"
    if not st.get("gaming"):
        return "<b>🎮 Tryb gry</b>\n⚪ Wyłączony — torrenty działają normalnie"
    mins = max(0, (int(time.time()) - (st.get("since") or int(time.time()))) // 60)
    return (f"<b>🎮 Tryb gry</b>\n🟢 Włączony od {mins} min\n"
            f"Wstrzymane torrenty: {st.get('count', 0)} (wrócą, gdy konsola przejdzie w spoczynek: "
            f"15 min bez pada albo „Wyłącz tryb gry” na ekranie głównym)")


def fmt_alerts():
    active = [k for k, v in alert_state.items() if v]
    head = ("🚨 Aktywne alerty: " + ", ".join(active)) if active else "✅ Brak aktywnych alertów"
    return (f"<b>🔔 Alerty</b>\n{head}\n\nProgi:\n"
            f"• CPU ≥ {TEMP_ALERT}°C przez {TEMP_STRIKES} min (odwołanie &lt; {TEMP_CLEAR}°C)\n"
            f"• Dysk ≥ {DISK_ALERT}% (odwołanie &lt; {DISK_CLEAR}%)\n"
            f"• Wolny RAM &lt; {RAM_ALERT}% (odwołanie ≥ {RAM_CLEAR}%)\n"
            f"• /mnt/data odmontowany\n"
            f"• Kontener nie działa przez {CONTAINER_STRIKES} min\n"
            f"Sprawdzanie co {ALERT_INTERVAL} s.")


HELP = ("<b>🤖 Komendy</b>\n"
        "/status — wszystko naraz\n/temp — temperatury i wentylator\n"
        "/cpu — obciążenie procesora\n/ram — pamięć\n/dyski — zajętość dysków\n"
        "/gpu — obciążenie iGPU\n/docker — kontenery\n/alerty — stan alertów i progi\n"
        "/gra — tryb gry (konsola w użyciu = torrenty wstrzymane)")

COMMANDS = {
    "/status": fmt_status, "/temp": fmt_temp, "/cpu": fmt_cpu, "/ram": fmt_ram,
    "/dyski": fmt_disks, "/gpu": fmt_gpu, "/docker": fmt_docker,
    "/alerty": fmt_alerts, "/gra": fmt_game, "/help": lambda: HELP, "/start": lambda: HELP,
}


# --- ALERTY ---
alert_state = {}   # klucz -> czy aktywny
strikes = {}


def set_alert(key, active, msg_on, msg_off):
    was = alert_state.get(key, False)
    if active and not was:
        send(f"🚨 <b>ALERT</b>\n{msg_on}")
    elif not active and was:
        send(f"✅ <b>OK</b>\n{msg_off}")
    alert_state[key] = active


def counted(key, condition, needed):
    strikes[key] = strikes.get(key, 0) + 1 if condition else 0
    return strikes[key] >= needed


def check_alerts():
    # Temperatura CPU (z histerezą)
    pkg, _ = cpu_temps()
    if pkg is not None:
        hot = counted("temp", pkg >= TEMP_ALERT, TEMP_STRIKES)
        if alert_state.get("CPU temp") and pkg >= TEMP_CLEAR:
            hot = True
        set_alert("CPU temp", hot,
                  f"🔥 CPU ma {pkg:.0f}°C (próg {TEMP_ALERT}°C)",
                  f"CPU ostygł do {pkg:.0f}°C")

    # Dyski
    for path, name in DISKS.items():
        if path != "/":
            mounted = os.path.ismount(path)
            set_alert(f"{path} mount", not mounted,
                      f"🔴 {path} ({name}) NIE jest zamontowany!\n"
                      f"Napraw: <code>sudo mount -a</code> + restart jellyfin/qbittorrent i <code>sudo systemctl restart smbd</code>",
                      f"{path} ponownie zamontowany")
            if not mounted:
                continue
        pct, used, total = disk(path)
        full = pct >= DISK_ALERT or (alert_state.get(f"{path} full") and pct >= DISK_CLEAR)
        set_alert(f"{path} full", full,
                  f"🗄 {name} ({path}) zapełniony w {pct:.0f}% — wolne {gib(total - used)}",
                  f"{name} ({path}) zajętość spadła do {pct:.0f}%")

    # RAM
    m = meminfo()
    free_pct = m["MemAvailable"] / m["MemTotal"] * 100
    low = free_pct < RAM_ALERT or (alert_state.get("RAM") and free_pct < RAM_CLEAR)
    set_alert("RAM", low,
              f"💾 Mało RAM: dostępne tylko {gib(m['MemAvailable'])} ({free_pct:.0f}%)",
              f"RAM w normie: dostępne {gib(m['MemAvailable'])} ({free_pct:.0f}%)")

    # Kontenery
    res, _ = containers()
    if res is not None:
        for name in CONTAINERS:
            state, status = res.get(name, ("brak", "nie istnieje"))
            down = counted(f"c:{name}", state != "running", CONTAINER_STRIKES)
            set_alert(f"kontener {name}", down,
                      f"🐳 Kontener <b>{name}</b> nie działa: {html.escape(status)}",
                      f"Kontener {name} znowu działa")

    # Usługi systemowe
    for unit, label in SERVICES.items():
        try:
            state = subprocess.run(["systemctl", "is-active", unit], capture_output=True,
                                   text=True, timeout=10).stdout.strip() or "?"
        except Exception as e:
            state = f"błąd: {e}"
        down = counted(f"s:{unit}", state != "active", CONTAINER_STRIKES)
        set_alert(f"usługa {unit}", down,
                  f"⚙️ Usługa <b>{html.escape(label)}</b> nie działa ({html.escape(state)})\n"
                  f"Napraw: <code>sudo systemctl restart {unit}</code>",
                  f"Usługa {label} znowu działa")


def alert_loop():
    while True:
        try:
            check_alerts()
        except Exception as e:
            print(f"alert check failed: {e}", flush=True)
        time.sleep(ALERT_INTERVAL)


# --- GŁÓWNA PĘTLA ---
def main():
    try:
        tg("setMyCommands", {"commands": json.dumps([
            {"command": c.lstrip("/"), "description": d} for c, d in [
                ("/status", "Pełny stan serwera"), ("/temp", "Temperatury"),
                ("/cpu", "Obciążenie CPU"), ("/ram", "Pamięć RAM"),
                ("/dyski", "Zajętość dysków"), ("/gpu", "Obciążenie iGPU"),
                ("/docker", "Kontenery"), ("/alerty", "Alerty i progi")]])})
    except Exception as e:
        print(f"setMyCommands failed: {e}", flush=True)

    threading.Thread(target=alert_loop, daemon=True).start()
    send("🟢 Bot statusu uruchomiony. /help — lista komend")

    offset = None
    while True:
        try:
            params = {"timeout": 50, "allowed_updates": json.dumps(["message"])}
            if offset:
                params["offset"] = offset
            updates = tg("getUpdates", params, timeout=60).get("result", [])
        except Exception as e:
            print(f"getUpdates failed: {e}", flush=True)
            time.sleep(10)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            msg = u.get("message") or {}
            chat = str(msg.get("chat", {}).get("id", ""))
            text = (msg.get("text") or "").strip()
            if chat != CHAT_ID:
                print(f"ignored message from chat {chat}", flush=True)
                continue
            cmd = text.split()[0].split("@")[0].lower() if text else ""
            fn = COMMANDS.get(cmd)
            if not fn:
                send("Nie znam tej komendy.\n\n" + HELP)
                continue
            try:
                send(fn())
            except Exception as e:
                send(f"⚠️ Błąd: {html.escape(str(e))}")


if __name__ == "__main__":
    main()
