# 🌐 Hybrid Homelab: Media, Automation, Cloud Gaming & External Watchdog

> **Reference Architecture:** A consolidated home server that runs media, automation and storage, doubles as a cloud-gaming console on the living-room TV, and is supervised by an external watchdog in another country. It evolved from a 3-node legacy setup (see [`archive/`](archive/)).

![Status](https://img.shields.io/badge/Status-Production-success)
![OS](https://img.shields.io/badge/OS-Ubuntu%20|%20Alpine-orange)
![Nodes](https://img.shields.io/badge/Nodes-2_Distributed-blue)
![Arch](https://img.shields.io/badge/Arch-x86-red)

---

## 🏗️ Architecture Overview

### 1. `dell-node` (Main server, Poland)
**Hardware:** Dell OptiPlex, Intel i5-6500T (HD Graphics 530), 8 GB RAM, 128 GB SSD + 458 GB HDD, HDMI → 4K TV
**OS:** Ubuntu Server 24.04 LTS

| Layer | Service | Notes |
|---|---|---|
| Docker | **Jellyfin** | media server, Intel Quick Sync (`/dev/dri`) hardware transcoding |
| Docker | **qBittorrent** | downloads to the HDD, Telegram notification on completion |
| Docker | **n8n** | workflow automation (isolated `backend` network) |
| Docker | **Samba** | `/mnt/data` share for Windows clients |
| systemd | **statusbot** | Telegram bot: `/status /temp /cpu /ram /dyski /gpu /docker /alerty /gra` + threshold alerts |
| systemd | **console-session** | TV console: standby clock, home screen and session lifecycle for Amazon Luna and Steam Link |
| systemd | **luna-kiosk** | sway + Chrome kiosk on HDMI that renders the console UI |
| systemd | **game-mode** | console in use ⇒ all torrents paused |
| systemd | **panny** | *„Panny młode w wannie”*: browser detective game with Claude-powered characters (Node.js, SQLite), published to the tailnet via Tailscale Serve |
| system | **Tailscale** | WireGuard mesh VPN: remote access from phones and HTTPS for the game |
| system | **fail2ban** | brute-force protection for SSH |

### 2. `vps-finland` (External watchdog, Helsinki)
**Hardware:** Mikr.us VPS (Alpine Linux, ultra-low RAM)
A **Dead Man's Switch**: the Dell checks in over SSH every 5 minutes; if the check-ins stop for more than 10 minutes (power or internet outage at home), the VPS sends a Telegram alarm, then repeats it once an hour instead of every 5 minutes.

---

## 📡 Communication & Control Plane

The homelab has no dashboard to babysit. Information arrives on your phone, and changes go through AI-assisted automation.

### Telegram: the single notification channel
One bot is the message bus for the whole infrastructure:

| Event | Source | Example |
|---|---|---|
| **On-demand status** | `statusbot` (Dell) | `/status`, `/temp`, `/ram`, `/dyski`, `/docker`, `/gra` |
| **Hardware/service alerts** | `statusbot` (Dell) | 🚨 CPU ≥ 80 °C, disk ≥ 90 %, low RAM, `/mnt/data` unmounted, container down → ✅ when cleared |
| **Server down** | watchdog (Finland VPS) | 🚨 *Dell is OFFLINE*: no check-in for 10 min (power/internet outage) |
| **Download finished** | qBittorrent → `notify.sh` | ✅ *Download finished → <torrent name>* |
| **Game mode** | `game-mode` (Dell) | 🎮 torrents paused / ⬇️ resumed after N min |

Everything uses outbound HTTPS only: long polling, no webhooks, no open ports. The bot answers only the owner's chat ID.

### Tailscale: private network for devices and the game
* **WireGuard mesh** between the Dell and the owner's phones (iOS/Android) for remote access from anywhere, with no port forwarding on the router.
* **Tailscale Serve** publishes the *„Panny młode w wannie”* game at `https://<host>.<tailnet>.ts.net` → `127.0.0.1:8090`, **tailnet-only**. Players on the tailnet get automatic HTTPS (so the PWA installs), and the game is never exposed to the public internet.
* The game service is sandboxed by systemd (`ProtectSystem=strict`, `ProtectHome=read-only`, `NoNewPrivileges`, `MemoryMax=300M`). Its Anthropic API key lives in an `EnvironmentFile` (`chmod 600`), and API spend is capped with daily per-player question limits.

### Claude Code: AI-operated infrastructure
* The server is administered from **Claude Code** over key-only SSH (password login disabled, fail2ban on). Deployments, diagnostics and incident fixes run as agentic sessions: Claude reads the logs, proposes a design, gets approval, then implements and verifies.
* **Persistent operational memory:** known gotchas (the Samba UID bug, the mount race, the 4K@24 Hz HDMI limit, the DS4 SDP record) are recorded so later sessions don't repeat past mistakes.
* **Multi-project access:** an onboarding document gives other Claude Code projects (e.g. the game) the connection details plus **guardrails**: don't touch Samba bind mounts, `~/.ssh`, Bluetooth or the kiosk; take a backup before compose changes; ask before destructive operations.
* **Closed loop:** changes made by Claude are visible on Telegram (alerts, game mode), so a person always sees the effect.

---

## 🧠 Engineering Challenges & Solutions

### 1. A game console out of a headless server
**Problem:** Turn the TV-connected server into a console for cloud gaming (Amazon Luna) and streaming games from the main PC (Steam Link). It has to work with only a controller, have no desktop environment, and leave the server workloads alone.
**Solution:**
* `console-session.service` (stdlib Python) is a small state machine driven by the controller's evdev events:
  ```
  STANDBY (clock + weather) --any button--> HOME (Luna | Steam Link) --✕--> PLAYING
  PLAYING --hold PS for 2 s--> HOME          HOME/PLAYING --15 min without input--> STANDBY (app closed)
  ```
  The PS button and idle time are read straight from `/dev/input`, so they keep working while Steam Link owns the controller.
* The UI is a local web app (Gamepad API) served on `127.0.0.1` and rendered by the kiosk Chrome.
  * **Home screen:** two full-height panels in each brand's colors; the selected one widens.
  * **Standby screen:** a big clock with plain-text weather (Open-Meteo, no API key). It jumps to a new spot every 4 minutes to prevent TV burn-in.
  * **New services:** adding one is a single entry in `services.json`.
* **Launching services:**
  * **Luna:** the daemon navigates Chrome over DevTools.
  * **Steam Link:** a flatpak started inside the sway session. The kiosk session inherits ambient `cap_wake_alarm` and `bwrap` refuses to start with capabilities, so it is launched through `setpriv --inh-caps=-all --ambient-caps=-all`.
  * **Returning to Chrome:** sway allows a single fullscreen window per workspace, so the daemon re-fullscreens Chrome when Steam Link closes. Otherwise the browser's tab bar would show on the TV.
* A dedicated unprivileged `kiosk` user runs a PAM/logind session on tty1 → **sway** (as a bare compositor) → **Google Chrome `--kiosk`**. The session is always on, so switching the TV input shows the console immediately (the iGPU has no HDMI-CEC, so input switching can't be detected).
* **HDMI audio:** two WirePlumber rules handle it. One pins the card to the HDMI profile, because the analog profile has a higher priority and no jack detection. The other disables the controller's own USB sound card, which otherwise grabbed the default output.
* Luna does not officially support Linux: Chrome presents a **ChromeOS user agent**.
* The HD 530 can only drive 4K over HDMI at **24 Hz**. `cage` crashed on runtime mode changes and ignored the kernel `video=` parameter, so the kiosk moved to **sway** with `output HDMI-A-1 mode 1920x1080@60Hz`.
* The Chrome memory cap is set on `user-1001.slice` (2.5 GB): PAM moves Chrome into the login session, so a `MemoryMax` on the unit itself didn't apply.
* A small stdlib-only DevTools client (`kiosk-cdp`) takes screenshots and runs JS in the kiosk over SSH for remote debugging.

### 2. Zero-latency gaming: automatic "game mode"
**Problem:** Torrent traffic (including seeding uploads) adds latency to game streaming.
**Solution:** `game-mode.service` follows the console state (`/run/console/state.json`) every 5 s:
* **Console wakes up** → every active torrent (downloading **and** seeding) is stopped through the qBittorrent Web API, before a game even starts. Their hashes are persisted to `/var/lib/game-mode/state.json`.
* **While in use** → torrents started in the meantime (e.g. by n8n) are stopped and added to the list.
* **Console returns to standby** → only the torrents it stopped are resumed, with forced-start flags restored. Manually paused torrents stay paused.
* The state survives reboots, and every transition is reported on Telegram.

### 3. Pairing a DualShock 4 when Bluetooth pairing fails
**Problem:** Inquiry-based pairing failed: the controller was bound to another host, and the Dell's internal BT antenna is weak. BlueZ's `sixaxis` cable-pairing plugin didn't fire for the DS4 v2.
**Solution:** `ds4_cable_pair.py` pairs over USB the way a PS4 does:
* It writes the host BD_ADDR and a link key to the controller via HID feature report `0x13`.
* It writes the same key into BlueZ storage, together with the **HID SDP record** extracted from `sixaxis.so`. Without that record BlueZ rejects the connection with `Could not parse HID SDP record`.
* It edits the files only while `bluetoothd` is stopped, because the daemon overwrites its cache on shutdown.

**Outcome (honest):** pairing works, but the Dell's built-in Intel 8265 Bluetooth radio still can't carry the controller's data.
* `btmon` traces showed multi-slot packets that were never acknowledged, `Connection Timeout` drops, and 0 bytes on hidraw while the controller was "connected".
* Ruled out: BlueZ settings, a driver reset, Wi-Fi coexistence (tested with Wi-Fi off) and encryption.
* Over USB the same controller works perfectly, so the console runs on a cable for now. An external USB Bluetooth adapter is the planned fix.

### 4. Proactive observability & alerting
* **Telegram status bot** (stdlib Python, long polling, no open ports) with hysteresis-based alerts: CPU temperature, disk usage, low RAM, `/mnt/data` unmounted, containers down.
* **External watchdog** in Finland catches what local monitoring can't: a dead server or a dead internet link.

### 5. Storage reliability
* **Mount race:** the HDD entry uses `nofail`, which used to leave an empty `/mnt/data` if mounting lagged at boot. A systemd drop-in (`RequiresMountsFor=/mnt/data`) makes `docker.service` wait for the disk.
* **Ownership corruption:** the `dperson/samba` image maps its internal user to a host UID/GID that flips ownership on the share. It is mitigated by a 5-minute `chown` cron job, and Samba shares never expose home or config directories.

---

## 📂 Project Structure

```text
├── dell-node/
│   ├── docker-compose.yml        # Jellyfin, qBittorrent, n8n, Samba (secrets via ${VARS})
│   ├── .env.example              # Template for .env (never committed)
│   ├── notify.sh                 # qBittorrent "download finished" → Telegram
│   ├── scripts/
│   │   ├── puk_puk.sh            # Check-in to the external watchdog (cron, every 5 min)
│   │   └── crontab.txt           # Cron jobs (check-in + Samba ownership fix)
│   ├── systemd/
│   │   └── docker-wait-for-data-disk.conf  # docker.service waits for /mnt/data
│   ├── statusbot/
│   │   ├── statusbot.py          # Telegram status bot + alerts
│   │   ├── statusbot.service
│   │   └── statusbot.env.example
│   ├── console/
│   │   ├── console_session.py    # State machine: standby / home / playing, evdev input, app lifecycle, API
│   │   ├── console-session.service
│   │   ├── services.json         # Launcher entries (Luna = web, Steam Link = flatpak)
│   │   └── ui/                   # Standby + home screen (HTML/CSS/JS, Gamepad API), fonts, brand marks
│   ├── game-mode/
│   │   ├── game_mode.py          # Console in use => qBittorrent paused
│   │   ├── game-mode.service
│   │   ├── ds4_cable_pair.py     # DualShock 4 USB cable pairing (link key + SDP record)
│   │   └── pair_pad.sh           # Classic bluetoothctl pairing (fallback)
│   ├── luna-kiosk/
│   │   ├── luna-kiosk            # Chrome kiosk (ChromeOS UA, VAAPI) opening the console UI
│   │   ├── sway.conf             # Compositor config: 1080p60, fullscreen, hidden cursor
│   │   ├── luna-kiosk.service    # tty1 session for the `kiosk` user
│   │   ├── pam.d-cage            # PAM stack for the kiosk session
│   │   ├── kiosk-cdp             # Minimal Chrome DevTools client (screenshots / JS)
│   │   ├── 70-ds4-hidraw.rules   # hidraw access for the Gamepad API
│   │   ├── 51-hdmi-default.lua   # WirePlumber: always use the HDMI audio profile
│   │   ├── 52-ds4-audio-off.lua  # WirePlumber: ignore the controller's USB sound card
│   │   └── user-1001.slice-memory.conf  # 2.5 GB RAM cap for the kiosk session
│   └── panny/
│       └── panny.service         # Sandboxed unit for the Claude-powered game (code lives in its own project)
│
├── vps-finland/
│   └── watchdog/
│       ├── check_home.sh         # Dead Man's Switch (cron, every 5 min)
│       └── telegram.env.example
│
└── archive/                      # Retired legacy nodes (replaced by dell-node)
    ├── acer-node/                # Acer Switch 10 (Atom, 2 GB): n8n + media stack
    └── rpi-node/                 # Raspberry Pi 3: Pi-hole, Uptime Kuma, Homer
```

---

## 🗄️ History

The first version ran on legacy hardware: an **Acer Switch 10** (Intel Atom, 2 GB RAM) and a **Raspberry Pi 3** (1 GB RAM). That required ZRAM, aggressive swappiness tuning and an on-demand service lifecycle manager. Both nodes were consolidated into the Dell. Their configs are kept in [`archive/`](archive/) for reference.

---

## 🤝 Transparency: Human vs. AI Role

This project was built using an **AI-Augmented Systems Engineering** methodology.

* **Lead Implementation Engineer (Me):**
  * **Strategic Vision:** Defined infrastructure goals, hardware constraints and service priorities.
  * **Hardware Orchestration:** Physical setup of the nodes, storage, the TV/HDMI link and the controller.
  * **Hands-on Execution & Decisions:** Deployment, testing and acceptance of every change (e.g. fully stopping torrents during gaming rather than throttling them).

* **Technical Architect & Advisor (AI, Claude Code):**
  * **Design & Implementation:** Docker Compose layouts, the Telegram status bot, the game-mode service, the Luna kiosk and the DS4 cable-pairing tool.
  * **Troubleshooting:** Root-causing issues such as the 4K@24 Hz HDMI limit, the missing HID SDP record and the Samba UID mapping.

---

## 🚀 Technology Stack

* **Containerization:** Docker, Docker Compose
* **Operating Systems:** Ubuntu Server 24.04 (x86), Alpine Linux (cloud)
* **Scripting & Automation:** Python (stdlib only), Bash, systemd, udev, n8n
* **Desktop-less graphics:** sway (wlroots), Google Chrome (Ozone/Wayland, VAAPI), PipeWire/WirePlumber
* **Gaming:** Amazon Luna (web), Steam Link (flatpak), Gamepad API + evdev
* **Bluetooth:** BlueZ, `hid-playstation` kernel driver
* **Monitoring & Messaging:** Telegram Bot API, external Dead Man's Switch (Mikr.us VPS)
* **Networking & Security:** Tailscale (WireGuard mesh, Tailscale Serve), fail2ban, key-only SSH
* **AI:** Claude Code (infrastructure operations), Anthropic API (game characters)

---

## 🔒 Security & Privacy Note

This repository is a **Sanitized Reference Implementation**:
* Secrets follow the **12-factor "config in environment"** pattern: code reads them from environment variables (`${SAMBA_PASSWORD}`, `${TELEGRAM_BOT_TOKEN}` …) or from a local `*.env` file. Only `*.env.example` templates are committed, and `.gitignore` blocks real `.env` files.
* Non-secret but private values (hostnames, ports, internal IPs) are replaced with placeholders like `[FROG_HOST]` or `[DELL_LAN_IP]`.
* In production, `.env` files are `chmod 600` and never leave the host.
* The kiosk runs as an unprivileged user without Docker access. Chrome's DevTools port is bound to `127.0.0.1` only and reachable through an SSH tunnel.
