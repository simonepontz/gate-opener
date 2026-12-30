# Deploy to a Raspberry Pi

No parts yet? Start with [What you need and how to set it up](setup.md). It also covers the gate
relay.

## What you need

| Item | Requirement |
|---|---|
| Raspberry Pi | 3B, 3B+, 4 or 5. The 3A+ has only 512 MB of memory and may be too small. |
| System | Raspberry Pi OS Lite (64-bit), based on Debian 13 (trixie). The installer refuses others. |
| Camera | Raspberry Pi Camera Module 3 (standard version), or a USB camera with MJPG at 1280x720. See [USB camera](#usb-camera). |
| Camera cable | For the Raspberry Pi camera: 15-pin on the Pi 3 and 4, 22-pin on the Pi 5. |
| Light | A lamp on the plate at night. |
| Home Assistant | 2026.12.2 or later, on another computer. That version has a [critical security fix](https://www.home-assistant.io/blog/2026/12/11/critical-security-update-in-home-assistant-2026-12-2/). |

The front plate of an Italian car is 36 cm wide. With Camera Module 3 at 1280x720 it is
about 118 px wide at 3 m, 89 px at 4 m and 71 px at 5 m. The rear plate is 52 cm wide, so
about 170 px at 3 m. Aim for 80 px or more, and for less than the width of the search area
(640 px with the standard settings).

## First installation

### Prepare

1. In Raspberry Pi Imager choose "Raspberry Pi OS Lite (64-bit)". Set the host name `gatepi`,
   the user `pi`, a password, Wi-Fi and SSH there. Put the card in the Pi and turn it on.
2. In Home Assistant create a user without administrator rights. Log in as that user and create
   a long-lived access token on the profile page.

### Download and copy to the Pi

You download one file on your computer and copy it to the Pi. The file is also on the
[Releases page](https://github.com/simonepontz/gate-opener/releases/latest). Use your own names
if you did not choose `pi` and `gatepi`. If `gatepi.local` is not found, use the IP address of
the Pi. Your router shows it.

#### Mac

Open Terminal and run these commands:

    cd ~/Downloads
    curl -LO https://github.com/simonepontz/gate-opener/releases/download/v0.3.0/gate-opener-0.3.0-pi.tar.gz
    scp gate-opener-0.3.0-pi.tar.gz pi@gatepi.local:
    ssh pi@gatepi.local

#### Windows

Open PowerShell (Windows 10 or 11) and run these commands:

    cd ~\Downloads
    curl.exe -LO https://github.com/simonepontz/gate-opener/releases/download/v0.3.0/gate-opener-0.3.0-pi.tar.gz
    scp gate-opener-0.3.0-pi.tar.gz pi@gatepi.local:
    ssh pi@gatepi.local

#### Linux

Open a terminal and run these commands:

    cd /tmp
    curl -LO https://github.com/simonepontz/gate-opener/releases/download/v0.3.0/gate-opener-0.3.0-pi.tar.gz
    scp gate-opener-0.3.0-pi.tar.gz pi@gatepi.local:
    ssh pi@gatepi.local

### Install

After `ssh` you are on the Pi. The next steps are the same for all computers.

1. Install. The Pi needs internet for this.

       tar -xzf gate-opener-0.3.0-pi.tar.gz
       sudo ./gate-opener-0.3.0-pi/install.sh

2. Answer the questions. The token is not shown while you type.
3. Check:

       sudo gate-opener doctor

4. Aim the camera. In `/etc/gate-opener/config.yaml` set `web.enabled: true`, and in
   `/etc/gate-opener/secrets.yaml` set `web_password`. Then
   `sudo systemctl restart gate-opener` and open `http://gatepi.local:8080`. The
   white frame is the search area. The whole plate must be inside it where the car stops.
   Change `camera.roi` if it is not. A plate that is cut gets an orange box. If cars stop in
   different places, use [the scan](#search-for-the-plate-in-a-large-area).
5. Watch the log for some days and nights with `sudo gate-opener logs`. Look for
   "dry run: would open".
6. Stand near the gate and run `sudo gate-opener enable`.

The live view is not encrypted. Do not forward its port on the router.

## USB camera

Use a USB camera that supports MJPG at 1280x720. No specific model has been tested. For a
gate, Camera Module 3 is the better choice: the program sets it to a short exposure, which
reduces blur on a moving car. A webcam chooses its own exposure and focus, so plates can be
harder to read at night. A normal webcam also needs protection from rain.

### Set up or change to a USB camera

For a first installation, plug in the USB camera before you run `install.sh`. To change from
the ribbon camera on a Pi that already works:

1. Turn off the Pi with `sudo poweroff`, and disconnect its power and the ribbon camera. If
   both cameras are connected, setup chooses the ribbon camera.
2. Plug in the USB camera and turn on the Pi.
3. Run `sudo gate-opener setup`. It must say "Camera: found /dev/v4l/by-id/...". Press Enter
   at each question to keep your answers.
4. Wait 30 seconds and run `sudo gate-opener doctor`. The Camera line must say OK and show
   the picture size. If the size is smaller than 1280x720, the webcam does not give the size
   that the program asks for, and plates are harder to read.
5. Aim the camera again, as in step 4 of [Install](#install). The plate widths above are
   for Camera Module 3. With a webcam, read the width in `sudo gate-opener logs`.

### Choose the USB camera by hand

Do this if both cameras stay connected, or if you have more than one USB camera. Setup takes
the first USB camera in alphabetical order. List them:

    ls /dev/v4l/by-id/

One webcam can have two entries. Use the one that ends in `video-index0`. Open the settings
with `sudo nano /etc/gate-opener/config.yaml` and change these two lines under `camera:`

    type: usb
    device: /dev/v4l/by-id/usb-YOUR_CAMERA-video-index0

Then run `sudo systemctl restart gate-opener`. If you run setup later, it chooses the camera
again and replaces these two lines.

`device` can also be a number: 0 means `/dev/video0`. The number can change after a restart,
so the path is safer.

`exposure_mode`, `shutter_us`, `gain` and `lens_position` have no effect on a USB camera.

### Check what the webcam supports

    sudo apt install v4l-utils
    v4l2-ctl -d /dev/video0 --list-formats-ext

Look for 1280x720 under `MJPG`. Change `/dev/video0` if your camera has another number.

## Commands

| Command | What it does |
|---|---|
| `sudo gate-opener setup` | Asks the questions again. Empty answers keep the present values. |
| `sudo gate-opener doctor` | Checks each part. Never moves the gate. |
| `sudo gate-opener logs` | Follows the log. |
| `sudo gate-opener enable` / `disable` | Leaves test mode / goes back to test mode. |
| `sudo gate-opener rollback` | Installs the previous version again. |
| `gate-opener image photo.jpg` | Reads a photo. |
| `gate-opener bench` | Measures speed and memory. In `scan` mode also the time to search all areas. |

## Search for the plate in a large area

The program finds narrow plates only in a small area. With `mode: fixed`, the standard, it
searches `camera.roi` as one area, so `roi` must be small and the car must always stop in the
same place.

With `mode: scan` it searches many small areas inside `roi`, and then only around the plate it
found. The car can stop in different places, and `roi` can be large. In
`/etc/gate-opener/config.yaml`, change `roi` under `camera:`, and `mode` under `search:`:

    camera:
      roi: [0.0, 0.3, 1.0, 0.7]    # everything except the top 30%

    search:
      mode: scan
      tile: [0.5, 0.5]             # size of each area, as fractions of the whole picture
      overlap: 0.5                 # part that two neighbours share
      follow_margin: 1.5           # space around the found plate, in plate widths
      lost_after: 3                # looks without the plate before a new search
      rescan_s: 5                  # also search all areas this often

Then run `sudo systemctl restart gate-opener`.

Leave the street out of `roi`. An allowed plate that passes there could open the gate.

What happens:

1. Something moves inside `roi`. All areas are searched in the same picture: 6 in this
   example, 9 with `roi: [0.0, 0.0, 1.0, 1.0]`. The search starts where a plate was seen last,
   and stops early if it reads an allowed plate.
2. In the next pictures only the space around the plate is searched. The gate opens by the
   same rules as in `fixed`, by default after 3 reads within 10 seconds.
3. After 3 looks without the plate, all areas are searched again. This also happens every
   5 seconds while a plate is followed, in case there is a second car.
4. When nothing has moved for `motion.hold_s`, the program looks every `motion.idle_scan_s`
   at the last known plates and at one more area. This keeps a parked car known.

Searching all areas takes 6 or 9 times as long as one look. `sudo gate-opener bench` shows the
time on your Pi. If it is more than 5 seconds, make `roi` smaller or `tile` larger. The log
also says when a search is that slow. The program refuses settings that give more than 16
areas.

`sudo gate-opener image --roi photo.jpg` tries these settings on a photo.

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

- Upgrade: download, copy and install the new version in the same way. Your settings
  stay. New settings are added to `config.yaml` with the value that changes nothing, and the
  installer shows their names. A running service restarts.
- Rollback: `sudo gate-opener rollback`. The Pi keeps the three newest packages in
  `/var/lib/gate-opener/packages`. Settings that the older version does not know are removed
  from `config.yaml`. The complete file is saved next to it, for example as
  `config.yaml.0.3.0`.
- Remove: `sudo apt remove gate-opener` keeps the settings, `sudo apt purge gate-opener`
  deletes them with the token.
- A new Debian version has another Python version. Then a new package is needed, and apt
  refuses the old one.

## Files on the Pi

| Place | Content |
|---|---|
| `/usr/lib/gate-opener` | Program and Python libraries |
| `/var/lib/gate-opener` | Recognition models, and older packages for the rollback |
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
| Live view: orange box, "plate cut off" | Part of the plate is outside the picture. Move the camera back or turn it. |
| Wrong text in the live view | Is the whole plate inside the white frame? If you test with a photo of a car, hold it far enough away. |
| Plate not in the log | Live view: is the plate inside the area, and 80 px wide or more? |
| Works by day, not at night | More light. Move the camera away from the headlights. With the ribbon camera, then try a fixed `shutter_us` and `gain`. |
| Too slow | `gate-opener bench`. `detector_size: 256` is faster but misses many small plates. A Pi 4 or 5 is better. |
| Home Assistant: "token not accepted" | Create a new token and run `sudo gate-opener setup`. |
| Camera: "the settings say Raspberry Pi camera, but only a USB camera is connected" | Run `sudo gate-opener setup`. Older versions, such as 0.1.0, do not show this message. There the log says "Control FrameDurationLimits is not advertised by libcamera", and doctor can show only "the service has not reported a picture yet". |
| Camera: "cannot open USB camera" | Is it plugged in? Compare `ls /dev/v4l/by-id/` with `sudo grep -A 2 '^camera:' /etc/gate-opener/config.yaml`. Then run `sudo gate-opener setup`. |
| `config.yaml`: "Permission denied" | Only root and the service can read it. Put `sudo` before the command. |

## Advanced: build from source

You can build the package yourself from the code. See [Build and release](build.md).
