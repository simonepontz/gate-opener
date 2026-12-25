# Deploy to a Raspberry Pi

## What you need

| Item | Requirement |
|---|---|
| Raspberry Pi | 3B, 3B+, 4 or 5. The 3A+ has only 512 MB of memory and may be too small. |
| System | Raspberry Pi OS Lite (64-bit), based on Debian 13 (trixie). The installer refuses others. |
| Camera | Raspberry Pi Camera Module 3 (standard version), or a USB camera with MJPG at 1280x720. |
| Camera cable | 15-pin on the Pi 3 and 4, 22-pin on the Pi 5. |
| Light | A lamp on the plate at night. |
| Home Assistant | 2026.12.2 or later, on another computer. That version has a [critical security fix](https://www.home-assistant.io/blog/2026/12/11/critical-security-update-in-home-assistant-2026-12-2/). |

The front plate of an Italian car is 36 cm wide. With Camera Module 3 at 1280x720 it is
about 118 px wide at 3 m, 89 px at 4 m and 71 px at 5 m. Aim for 80 px or more.

## First installation

1. In Raspberry Pi Imager choose "Raspberry Pi OS Lite (64-bit)". Set the host name
   (for example `gatepi`), a user, Wi-Fi and SSH there.
2. In Home Assistant create a separate user without administrator rights. Log in as that
   user and create a long-lived access token on the profile page.
3. Install. There are two ways.

   From your computer, in this repository:

       just deploy pi@gatepi.local

   Or on the Pi, with an archive from the GitHub release page:

       tar -xzf gate-opener-0.1.0-pi.tar.gz
       sudo ./gate-opener-0.1.0-pi/install.sh

4. Answer the questions. The token is not shown while you type.
5. Check:

       sudo gate-opener doctor

6. Aim the camera. In `/etc/gate-opener/config.yaml` set `web.enabled: true`, and in
   `/etc/gate-opener/secrets.yaml` set `web_password`. Then
   `sudo systemctl restart gate-opener` and open `http://gatepi.local:8080`. Set
   `camera.roi` to the place where the car stops.
7. Watch the log for some days and nights with `sudo gate-opener logs`. Look for
   "dry run: would open".
8. Stand near the gate and run `sudo gate-opener enable`.

The live view is not encrypted. Do not forward its port on the router.

## Commands

| Command | What it does |
|---|---|
| `sudo gate-opener setup` | Asks the questions again. Empty answers keep the present values. |
| `sudo gate-opener doctor` | Checks each part. Never moves the gate. |
| `sudo gate-opener logs` | Follows the log. |
| `sudo gate-opener enable` / `disable` | Leaves test mode / goes back to test mode. |
| `sudo gate-opener rollback` | Installs the previous version again. |
| `gate-opener image photo.jpg` | Reads a photo. |
| `gate-opener bench` | Measures speed and memory. |

## Gate types

| Entity | Command sent |
|---|---|
| `cover.` | `open_cover`. The state is checked first, and an open gate gets no command. |
| `button.`, `input_button.` | `press` |
| `switch.`, `script.` | `turn_on` |
| `lock.` | `unlock` |

If a button or switch toggles the gate, a command can close a gate that is already open.
Give `setup` an entity that knows the gate state, for example a door sensor. For a door
sensor also set `skip_when_state: ["on"]`.

## Upgrade, rollback, removal

- Upgrade: run `just deploy` or `install.sh` of the new version. The settings stay. A
  running service restarts.
- Rollback: `sudo gate-opener rollback`. The Pi keeps the three newest packages in
  `/var/lib/gate-opener/packages`.
- Remove: `sudo apt remove gate-opener` keeps the settings, `sudo apt purge gate-opener`
  deletes them with the token.
- A new Debian version has another Python version. Then a new package is needed, and apt
  refuses the old one.

## Files on the Pi

| Place | Content |
|---|---|
| `/usr/lib/gate-opener` | Program, Python libraries, models |
| `/etc/gate-opener/config.yaml` | Settings and allowed plates |
| `/etc/gate-opener/secrets.yaml` | Token, readable only by root |
| `/usr/lib/systemd/system/gate-opener.service` | Service |

The service runs as its own user. systemd gives it a private copy of the token, and
blocks every address outside your home network. If Home Assistant has a public address,
add it with `sudo systemctl edit gate-opener`:

    [Service]
    IPAddressAllow=203.0.113.5

## Problems

| Sign | Try |
|---|---|
| Camera: "picamera2 not found" or "no camera detected" | `rpicam-hello --list-cameras`. Check the cable. |
| Plate not in the log | Live view: is the plate inside the area, and 80 px wide or more? |
| Works by day, not at night | More light. Move the camera away from the headlights. Then try a fixed `shutter_us` and `gain`. |
| Too slow | `gate-opener bench`. `detector_size: 256` is faster but misses many small plates. A Pi 4 or 5 is better. |
| Home Assistant: "token not accepted" | Create a new token and run `sudo gate-opener setup`. |
