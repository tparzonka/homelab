# Homelab: Home Server, TV Game Console and Remote Watchdog

One small Dell PC runs my media, automation and file sharing, turns into a cloud-gaming console when someone picks up the controller, and reports everything to Telegram. A VPS in Finland raises the alarm if the server goes dark.

![Status](https://img.shields.io/badge/status-production-success)
![OS](https://img.shields.io/badge/OS-Ubuntu_Server_|_Alpine-orange)
![Nodes](https://img.shields.io/badge/nodes-2-blue)
![Managed with](https://img.shields.io/badge/operated_with-Claude_Code-8A2BE2)

> [!NOTE]
> Secrets, hostnames and internal IPs in this repository are replaced with environment variables or placeholders such as `[DELL_LAN_IP]`. See [Security and privacy](#security-and-privacy).

## What it does

- **Media and files:** Jellyfin with hardware transcoding, qBittorrent, Samba shares for Windows machines, and n8n for automation.
- **Self-organizing library:** finished downloads are recognized (Sonarr/Radarr, with Claude for the hard cases) and hard-linked into a clean Jellyfin library while the torrents keep seeding.
- **TV console:** a controller-only launcher for Amazon Luna and Steam Link on the living-room TV, with a clock and weather screen when idle.
- **Game mode:** torrents pause automatically while the console is in use and resume when it goes back to standby.
- **Monitoring:** a Telegram bot answers status commands and sends alerts for temperature, disk, RAM, mounts, containers and key systemd services.
- **Outage detection:** an external watchdog notices when the whole server or the home internet connection is down.
- **A private web game:** a Claude-powered detective game, reachable only from my Tailscale network.

The setup grew out of three weak machines (an Acer tablet, a Raspberry Pi and the Dell) and was consolidated onto the Dell. The old configs are in [`archive/`](archive/).

## Architecture

```mermaid
graph LR
    subgraph Home["dell-node (Poland)"]
        Docker[Docker: Jellyfin, qBittorrent,<br/>n8n, Sonarr, Radarr]
        Org[media-organizer]
        Smb[Samba smbd]
        Console[TV console<br/>console-session + kiosk]
        GameMode[game-mode]
        Bot[statusbot]
        Game[Detective game]
    end
    VPS["vps-finland<br/>watchdog"]
    TG[Telegram]
    Phone[Phones]
    TV[4K TV]

    Console --> TV
    GameMode -->|pause / resume| Docker
    Console -->|state| GameMode
    Bot --> TG
    Org -->|hard links| Docker
    Org --> TG
    GameMode --> TG
    Home -->|SSH check-in every 5 min| VPS
    VPS -->|alarm if silent > 10 min| TG
    Phone <-->|Tailscale| Home
```

### `dell-node`: main server, Poland

**Hardware:** Dell OptiPlex, Intel i5-6500T (HD Graphics 530), 8 GB RAM, 128 GB SSD + 458 GB HDD, HDMI to a 4K TV
**OS:** Ubuntu Server 24.04 LTS

| Layer | Service | Purpose |
|---|---|---|
| Docker | Jellyfin | Media server with Intel Quick Sync hardware transcoding (`/dev/dri`) |
| Docker | qBittorrent | Downloads to the HDD, Telegram message when a download finishes |
| Docker | n8n | Workflow automation on an isolated `backend` network |
| Docker | Sonarr, Radarr | Recognition and naming only for the media organizer (no indexers, they never download) |
| systemd | statusbot | Telegram bot: `/status /temp /cpu /ram /dyski /gpu /docker /alerty /gra` plus threshold alerts |
| systemd | media-organizer | Imports finished torrents into the Jellyfin library as hard links (Sonarr/Radarr + Claude) |
| systemd | smbd | Native Samba: read-write data share and a read-only view of the whole filesystem, LAN and tailnet only |
| systemd | deck-status | Read-only JSON status endpoint (LAN, token) for a home-screen widget on an old phone |
| systemd | console-session | TV console: standby clock, home screen, session lifecycle for Luna and Steam Link |
| systemd | luna-kiosk | sway + Chrome kiosk on HDMI that renders the console UI |
| systemd | game-mode | Pauses all torrents while the console is in use |
| systemd | panny | *Panny młode w wannie*, a browser detective game with Claude-powered characters (Node.js, SQLite) |
| system | Tailscale | WireGuard mesh VPN for remote access and HTTPS for the game |
| system | fail2ban | Brute-force protection for SSH |

### `vps-finland`: external watchdog, Helsinki

A Mikr.us VPS running Alpine Linux with very little RAM. It works as a dead man's switch: the Dell checks in over SSH every 5 minutes. If check-ins stop for more than 10 minutes (power cut or internet outage at home), the VPS sends a Telegram alarm and repeats it once an hour until the Dell is back.

## Notifications and remote control

There is no dashboard to watch. Information comes to my phone, and changes go through Claude Code.

### Telegram as the single channel

| Event | Source | Example |
|---|---|---|
| On-demand status | `statusbot` | `/status`, `/temp`, `/ram`, `/dyski`, `/docker`, `/gra` |
| Hardware and service alerts | `statusbot` | CPU ≥ 80 °C, disk ≥ 90 %, low RAM, `/mnt/data` unmounted, container or systemd service (Samba, media-organizer, Tailscale) down, then a message when it clears |
| Library import | `media-organizer` | *3 imported → Silent Night (2026)*, or a list of files to review |
| Server down | watchdog on the VPS | *Dell is OFFLINE*: no check-in for 10 minutes |
| Download finished | qBittorrent → `notify.sh` | *Download finished → name* |
| Game mode | `game-mode` | Torrents paused, then resumed after N minutes |

Everything uses outbound HTTPS with long polling, so no ports are open and no webhooks are needed. The bot answers only my chat ID.

### Tailscale for devices and the game

- A WireGuard mesh connects the Dell with our phones (iOS and Android), so I can reach it from anywhere without port forwarding on the router.
- Tailscale Serve publishes the detective game at `https://<host>.<tailnet>.ts.net` (proxied to `127.0.0.1:8090`) for tailnet members only. Players get automatic HTTPS, so the PWA installs, and the game is never exposed to the public internet.
- The game's systemd unit is sandboxed (`ProtectSystem=strict`, `ProtectHome=read-only`, `NoNewPrivileges`, `MemoryMax=300M`). The Anthropic API key is in an `EnvironmentFile` with `chmod 600`, and spending is capped with a daily question limit per player.

### Claude Code as the operator

- I administer the server through Claude Code over key-only SSH (password login disabled, fail2ban on). Deployments, diagnostics and fixes follow the same loop: Claude reads the logs and proposes a design, I approve or change it, Claude implements and verifies.
- Known pitfalls (the Samba UID bug, the mount race, the 4K@24 Hz HDMI limit, the DS4 SDP record) are written down as operating notes, so later sessions don't repeat old mistakes.
- Other Claude Code projects, such as the game, get an onboarding document with connection details and rules: don't touch Samba bind mounts, `~/.ssh`, Bluetooth or the kiosk; back up before changing compose files; ask before anything destructive.
- Every change Claude makes shows up on Telegram (alerts, game mode), so I always see its effect.

## Engineering problems and how they were solved

### 1. A game console from a headless server

**Goal:** use the TV-connected server for cloud gaming (Amazon Luna) and for streaming games from the main PC (Steam Link), operated only with a controller, without a desktop environment and without disturbing the server workloads.

**State machine.** `console-session.service` (Python, standard library only) reacts to controller events from evdev:

```
STANDBY (clock + weather) --any button--> HOME (Luna | Steam Link) --✕--> PLAYING
PLAYING --hold PS for 2 s--> HOME          HOME/PLAYING --15 min without input--> STANDBY (app closed)
```

The PS button and idle time are read directly from `/dev/input`, so they keep working while Steam Link has the controller.

**Interface.** A local web app (Gamepad API) on `127.0.0.1`, rendered by the kiosk Chrome.

- Home screen: two full-height panels in each service's colors; the selected one widens.
- Standby screen: a large clock with weather from Open-Meteo (no API key). It moves to a new spot every 4 minutes to prevent burn-in.
- Adding a service is one entry in `services.json`.

**Launching services.**

- Luna: the daemon navigates Chrome through the DevTools protocol. Luna doesn't officially support Linux, so Chrome sends a ChromeOS user agent.
- Steam Link: a flatpak started inside the sway session. The kiosk session inherits the `cap_wake_alarm` capability and `bwrap` refuses to start with capabilities, so it is launched through `setpriv --inh-caps=-all --ambient-caps=-all`.
- Back to Chrome: sway allows one fullscreen window per workspace, so the daemon puts Chrome back into fullscreen when Steam Link closes. Otherwise the tab bar would show on the TV.

**Session and display.**

- An unprivileged `kiosk` user runs a PAM/logind session on tty1: sway as a bare compositor, then Google Chrome in `--kiosk` mode. The session is always on, so switching the TV input shows the console immediately. The iGPU has no HDMI-CEC, so the server can't detect input switching.
- The HD 530 drives 4K over HDMI only at 24 Hz. `cage` crashed on mode changes and ignored the kernel `video=` parameter, so the kiosk moved to sway with `output HDMI-A-1 mode 1920x1080@60Hz`.
- HDMI audio needed two WirePlumber rules: one pins the card to the HDMI profile (the analog profile has higher priority and no jack detection), the other disables the controller's own USB sound card, which otherwise took over as the default output.
- Chrome's memory cap is set on `user-1001.slice` (2.5 GB). PAM moves Chrome into the login session, so a `MemoryMax` on the service unit had no effect.
- `kiosk-cdp`, a small DevTools client with no dependencies, takes screenshots and runs JavaScript in the kiosk over SSH for remote debugging.

### 2. Automatic game mode

**Problem:** torrent traffic, including seeding uploads, adds latency to game streaming.

**Solution:** `game-mode.service` checks the console state (`/run/console/state.json`) every 5 seconds.

- When the console wakes up, every active torrent (downloading and seeding) is stopped through the qBittorrent Web API before a game even starts. Their hashes are saved to `/var/lib/game-mode/state.json`.
- Torrents started in the meantime, for example by n8n, are stopped and added to the list.
- When the console returns to standby, only the torrents game mode stopped are resumed, with forced-start flags restored. Torrents I paused by hand stay paused.
- The state survives reboots, and every transition is reported on Telegram.

Stopping torrents completely, rather than throttling them, was a deliberate choice.

### 3. Pairing a DualShock 4 when Bluetooth pairing fails

**Problem:** normal Bluetooth pairing failed. The controller was bound to another host, the Dell's internal antenna is weak, and BlueZ's `sixaxis` cable-pairing plugin didn't trigger for the DS4 v2.

**Solution:** `ds4_cable_pair.py` pairs over USB the way a PS4 does.

- It writes the host's Bluetooth address and a link key to the controller through HID feature report `0x13`.
- It writes the same key into BlueZ storage together with the HID SDP record extracted from `sixaxis.so`. Without that record BlueZ rejects the connection with `Could not parse HID SDP record`.
- It edits the files only while `bluetoothd` is stopped, because the daemon overwrites its cache on shutdown.

**Outcome:** pairing works, but the Dell's built-in Intel 8265 radio still can't carry the controller's data.

- `btmon` traces showed multi-slot packets that were never acknowledged, `Connection Timeout` drops, and 0 bytes on hidraw while the controller was reported as connected.
- Ruled out: BlueZ settings, a driver reset, Wi-Fi interference (tested with Wi-Fi off) and encryption.
- The same controller works perfectly over USB, so the console uses a cable for now. An external USB Bluetooth adapter is the planned fix.

### 4. Monitoring and alerts

- The Telegram bot (Python standard library, long polling, no open ports) uses hysteresis, so an alert fires once when a threshold is crossed and once when it clears, instead of repeating on every check.
- The external watchdog covers what local monitoring can't: a dead server or a dead internet connection.

### 5. Storage reliability

- **Mount race:** the HDD is mounted with `nofail`, which sometimes left an empty `/mnt/data` if the disk was slow at boot. A systemd drop-in (`RequiresMountsFor=/mnt/data`) makes `docker.service` wait for the disk.
- **Ownership changes (solved):** the `dperson/samba` image mapped its internal user to a host UID/GID that changed ownership on the share and once locked me out of SSH. Samba now runs natively on the host as the real user, so the remapping can't happen; the old `chown` cron job stays as a safety net. `smbd` restarts itself on failure and waits for the data disk.
- **Windows drives dropping after sleep:** the mapped drives were saved without a user name, so on reconnect Windows tried the Microsoft account (PIN sign-in, no password to offer) and failed locally — a packet capture on the server showed nothing ever arrived. The drives are now mapped with an explicit user and a stored credential, and a Task Scheduler job ([`windows-client/dell-dyski.ps1`](windows-client/dell-dyski.ps1)) reconnects them on logon, wake and network change. Verified by killing the client's Samba session on the server.

### 6. A media library without touching the torrents

Torrents must keep seeding from their original folders and names, but Jellyfin needs a clean `Series/Season 1/` layout.

- `media-organizer` (Python, standard library) watches qBittorrent for finished downloads and asks Sonarr/Radarr to import them with hard links: one copy on disk, two names.
- When Sonarr/Radarr can't parse a name (Polish release titles, collections), Claude Haiku identifies it. A wrong guess once sent three episodes of a brand-new show into three unrelated series; the fix was to search the TVDB catalog with the title taken from the file name first (it knows local titles) and let Claude only *choose* from those results, sending anything uncertain to manual review instead.
- Sonarr reports an import as successful even when it couldn't write the file, so the organizer verifies `hasFile` after every import and retries or alerts otherwise.

## Current status

All services listed above run on the Dell, and every alert and status message arrives on Telegram. One problem remains open and is documented above: Bluetooth for the controller.

## Who did what

I don't write the code myself. I decide what the system should do, direct Claude Code, and test and accept every change.

- **Me:** set the goals, hardware limits and priorities for each service; did the physical setup (nodes, disks, TV and HDMI link, controller); made the design calls, such as stopping torrents completely during gaming instead of throttling them; tested and accepted every deployment.
- **Claude Code:** wrote the Docker Compose files, the Telegram bot, the game-mode service, the console and kiosk, the media organizer and the DS4 pairing tool; found the root causes of issues such as the 4K@24 Hz HDMI limit, the missing HID SDP record, the Samba UID mapping and the Windows drive reconnect failure.

## Repository structure

```text
├── dell-node/
│   ├── docker-compose.yml        # Jellyfin, qBittorrent, n8n, Sonarr, Radarr (secrets via ${VARS})
│   ├── .env.example              # Template for .env (never committed)
│   ├── notify.sh                 # qBittorrent "download finished" → Telegram
│   ├── scripts/
│   │   ├── puk_puk.sh            # Check-in to the external watchdog (cron, every 5 min)
│   │   └── crontab.txt           # Cron jobs (check-in + Samba ownership fix)
│   ├── systemd/
│   │   ├── docker-wait-for-data-disk.conf  # docker.service waits for /mnt/data
│   │   └── smbd-restart.conf     # smbd: restart on failure, wait for /mnt/data
│   ├── samba/
│   │   └── smb.conf              # Native Samba: data share (rw) + whole filesystem (ro)
│   ├── media-organizer/
│   │   ├── media_organizer.py    # Finished torrents → hard-linked Jellyfin library (Sonarr/Radarr + Claude)
│   │   └── media-organizer.service
│   ├── deck-status/
│   │   ├── deck_status.py        # Read-only JSON status for a phone widget (LAN, token)
│   │   ├── deck-status.service
│   │   └── deck-status.env.example
│   ├── statusbot/
│   │   ├── statusbot.py          # Telegram status bot + alerts
│   │   ├── statusbot.service
│   │   └── statusbot.env.example
│   ├── console/
│   │   ├── console_session.py    # State machine: standby / home / playing, evdev input, app lifecycle
│   │   ├── console-session.service
│   │   ├── services.json         # Launcher entries (Luna = web, Steam Link = flatpak)
│   │   └── ui/                   # Standby and home screens (HTML/CSS/JS, Gamepad API), fonts, logos
│   ├── game-mode/
│   │   ├── game_mode.py          # Console in use => qBittorrent paused
│   │   ├── game-mode.service
│   │   ├── ds4_cable_pair.py     # DualShock 4 USB cable pairing (link key + SDP record)
│   │   └── pair_pad.sh           # Standard bluetoothctl pairing (fallback)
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
│       └── panny.service         # Sandboxed unit for the game (code lives in its own project)
│
├── windows-client/
│   └── dell-dyski.ps1            # Reconnects the mapped Samba drives (Task Scheduler: logon, wake, network)
│
├── vps-finland/
│   └── watchdog/
│       ├── check_home.sh         # Dead man's switch (cron, every 5 min)
│       └── telegram.env.example
│
└── archive/                      # Retired nodes, replaced by dell-node
    ├── acer-node/                # Acer Switch 10 (Atom, 2 GB): n8n + media stack
    └── rpi-node/                 # Raspberry Pi 3: Pi-hole, Uptime Kuma, Homer
```

## History

The first version ran on an Acer Switch 10 (Intel Atom, 2 GB RAM) and a Raspberry Pi 3 (1 GB RAM). With that little memory it needed ZRAM, aggressive swappiness tuning and a manager that started services only on demand. Both machines were replaced by the Dell; their configs stay in [`archive/`](archive/).

## Technology

| Area | Tools |
|---|---|
| Containers | Docker, Docker Compose |
| Media | Jellyfin, qBittorrent, Sonarr, Radarr (hard-link imports) |
| File sharing | Samba (native), PowerShell + Task Scheduler on Windows clients |
| Operating systems | Ubuntu Server 24.04 (x86), Alpine Linux (VPS) |
| Scripts and services | Python (standard library only), Bash, systemd, udev, n8n |
| Graphics without a desktop | sway (wlroots), Google Chrome (Ozone/Wayland, VAAPI), PipeWire/WirePlumber |
| Gaming | Amazon Luna (web), Steam Link (flatpak), Gamepad API, evdev |
| Bluetooth | BlueZ, `hid-playstation` kernel driver |
| Monitoring and messaging | Telegram Bot API, external dead man's switch (Mikr.us VPS) |
| Networking and security | Tailscale (WireGuard, Tailscale Serve), fail2ban, key-only SSH |
| AI | Claude Code (server operations), Anthropic API (game characters) |

## Security and privacy

- Secrets come from environment variables (`${N8N_ENCRYPTION_KEY}`, `${TELEGRAM_BOT_TOKEN}` …) or local `*.env` files. Only `*.env.example` templates are committed, and `.gitignore` blocks real `.env` files.
- Private but non-secret values (hostnames, ports, internal IPs) are replaced with placeholders like `[FROG_HOST]` or `[DELL_LAN_IP]`.
- On the server, `.env` files have `chmod 600` and never leave the host.
- The kiosk runs as an unprivileged user without Docker access. Chrome's DevTools port listens only on `127.0.0.1` and is reached through an SSH tunnel.
