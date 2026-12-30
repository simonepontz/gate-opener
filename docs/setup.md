# What you need and how to set it up

![The camera sends pictures to the Raspberry Pi. If the plate is on the list, the Pi tells Home Assistant, which switches the relay. The relay is wired to the "open" input of the gate motor.](images/setup.svg)

The Pi reads the plate. Home Assistant receives the command and closes the relay for a moment,
like a push button. The Pi has no wire to the gate. [How it works](how-it-works.md) explains how the
plate is found and read.

The relay products below were chosen from their data sheets. None has been tested with this
program. The data was checked on 30 December 2026.

## Example: Pi camera and Shelly 1 Gen4

This example uses the ribbon camera and one relay. The relay runs on 12 V, so there is no 230 V
next to the gate's control board.

| Place | Parts |
|---|---|
| At the camera | Raspberry Pi 3B+ or 4 with its power supply, Camera Module 3 (standard version), microSD card, rainproof box with a clear window, lamp for the night. The camera cable is 20 cm long, so the camera and the Pi share one box. |
| At the gate motor | Shelly 1 Gen4, stabilized 12 V DC power supply (the relay needs less than 1.2 W), two thin wires to the control board |
| In the house | Home Assistant on another computer, Wi-Fi at 2.4 GHz that reaches the gate |

![Wiring: plus of the 12 V supply to +12V, minus to ground, I and O to OPEN and COM of the control board. The other terminals stay empty.](images/shelly-wiring.svg)

The terminal names are from [Shelly's page](https://www.shelly.com/blogs/documentation/shelly-1-gen4).
The ground terminal can have another mark on the relay, so check the wiring for 12 V in the leaflet
in the box. OPEN and COM are typical names. Look for yours in the manual of the motor. The input must
be made for a push button without voltage, and carry 30 V DC or less.

In the Shelly app, set automatic OFF to 1 second, and set the relay to stay off after a power cut.

The Shelly appears as a switch in Home Assistant. Turn it into a cover with the helper
[Change device type of a switch](https://www.home-assistant.io/integrations/switch_as_x). Home
Assistant explains [how a cover works](https://www.home-assistant.io/integrations/cover). The cover
shows the state of the relay, not of the gate. So keep automatic OFF on, and use the "open" input of
the motor.

## Order of work

1. Install Home Assistant.
2. Connect the relay to the gate motor and open the gate from Home Assistant.
3. Mount the Pi and the camera.
4. Install the gate opener. It starts in test mode, and the gate does not move.
5. Read the log for some days, then enable it.

Step 2 comes first because the installer of the gate opener asks for the gate entity.

## Raspberry Pi

| Part | What to get |
|---|---|
| Computer | Pi 3B, 3B+, 4 or 5. A Pi 4 or 5 is better if you use the [scan](deploy.md#search-for-the-plate-in-a-large-area). |
| Power supply | Pi 3: 5 V, 2.5 A, micro USB. Pi 4: 5 V, 3 A, USB-C. Pi 5: 5 V, 5 A, USB-C. ([Raspberry Pi](https://www.raspberrypi.com/documentation/computers/getting-started.html)) |
| microSD card | 8 GB or more |
| System | Raspberry Pi OS Lite (64-bit), based on Debian 13. The installer refuses others. |
| Network | Cable or Wi-Fi, in the same home network as Home Assistant |
| Outside | A closed box that keeps out rain, and a lamp that lights the plate at night |

You do not install the recognition software by hand. The installer does it, and needs internet
for that.

## Camera

Choose one.

| | Ribbon camera | USB camera |
|---|---|---|
| Product | Raspberry Pi Camera Module 3, standard version | Any webcam that gives MJPG at 1280x720. No model has been tested. |
| Cable | 15-pin on the Pi 3 and 4, 22-pin on the Pi 5. Check that you have the right one. | USB |
| Moving car | The program asks for a short exposure, which reduces blur | The webcam chooses its own exposure |
| Setup | Found by `sudo gate-opener setup` | Found by `sudo gate-opener setup` |

I recommend the ribbon camera, because of the exposure. A USB camera is easier if the Pi and the
camera cannot be in the same box.

Turn off the Pi before you connect a ribbon camera. If both cameras are connected, setup takes
the ribbon camera. For a webcam, see [USB camera](deploy.md#usb-camera).

Point the camera at the place where the car stops. The plate should be 80 px wide or more. With
Camera Module 3 this means 4 m or less for the front plate of an Italian car. Leave the street
out of the search area.

## Home Assistant

Use version 2026.12.2 or later, on another computer than the gate opener. Home Assistant
describes [three ways to install it](https://www.home-assistant.io/installation/): Home Assistant
Green, a dedicated device such as another Raspberry Pi, or a virtual machine or container.

Then:

1. Add the integration of your relay under Settings, Devices & services.
2. Press the relay entity in Home Assistant and check that the gate opens.
3. Create a separate user without administrator rights for the gate opener.
4. Log in as that user. On the profile page, under Security, create a long-lived access token.
   Keep it for the installer.

## Gate relay

### Look at the gate motor first

Find the push button inputs in the manual of the motor's control board. Two types are common:

- An "open only" input opens the gate and never closes it. Use this one if the board has it. A
  second command does no harm.
- A "step" input (also "start" or "step-by-step") changes between open, stop and close. A command
  can close an open gate, so Home Assistant must know the state of the gate. See
  [Step input](#step-input).

The relay must have a potential-free contact, also called a dry contact: it joins two wires and
puts no voltage on them. A normal smart switch puts 230 V on its output and would destroy the
control board.

### Options

| Option | Power | Contact | In Home Assistant | Choose it if |
|---|---|---|---|---|
| Your gate is already in Home Assistant | | | Use its `cover.` entity | The motor's own module has an integration. No relay is needed. |
| [Shelly 1 Gen4](https://www.shelly.com/blogs/documentation/shelly-1-gen4) | 110-240 V AC, 24-48 V DC or 12 V DC | 1, up to 30 V DC | [Shelly integration](https://www.home-assistant.io/integrations/shelly/), local, no cloud | You want one relay for most gates |
| [Shelly Plus Uni](https://www.shelly.com/blogs/documentation/shelly-plus-uni) | 9-28 V DC, 8-24 V AC or 5 V DC | 2, up to 30 V and 0.3 A | Check that your version of the Shelly integration finds it | The control board gives low voltage, and you want an input for a gate sensor on the same module |
| [SONOFF MINI-D](https://sonoff.tech/product-document/diy-smart-switches-doc/mini-d-doc/) | 110-240 V AC or 12-48 V DC, never both | 1, up to 24 V DC and 2 A, no AC | Matter | You already use Matter |
| [ismartgate](https://www.home-assistant.io/integrations/gogogate2/) | See its manual | See its manual | Gogogate2 and ismartgate integration, local | You want a finished gate product with its own app |
| ESP32 board with a relay and [ESPHome](https://esphome.io/cookbook/garage-door/) | Depends on the board | Depends on the board | ESPHome, local | You like to build it yourself |

I would take the Shelly 1 Gen4, powered with 12 V or 24 V DC. It works without a cloud, and low
voltage keeps 230 V out of the gate box. Check in the motor manual if the accessory output of the
board gives a DC voltage in the range of the relay, and enough current. If not, use a separate
power supply.

The Shelly modules are rated from -20 °C to 40 °C. A closed box in the summer sun can be hotter.

### Connect the relay

Turn off the power of the gate first. Work on 230 V is for a qualified electrician.

1. Connect the two contact terminals of the relay (I and O on the Shelly 1) to the open input and
   the common terminal of the control board, in parallel with an existing button. The input must
   be one that expects a normally open button.
2. Connect the power of the relay.
3. Set the relay to switch itself off after 1 second. On a Shelly this is the automatic OFF
   setting (`auto_off`). Without it the contact stays closed, like a button that is held down.
   With other relays, use a script in Home Assistant if they have no such timer:

       script:
         open_gate:
           sequence:
             - action: switch.turn_on
               target:
                 entity_id: switch.gate_relay
             - delay: "00:00:01"
             - action: switch.turn_off
               target:
                 entity_id: switch.gate_relay

   The gate entity is then `script.open_gate`. If Home Assistant stops during that second, the
   contact stays closed, so a timer in the relay is better.
4. Set the relay to stay off when its power comes back (`initial_state: off` on a Shelly).
   Otherwise a power cut could open the gate.

Keep the photocells and the other safety devices connected to the control board. The gate opener
does not check that the gate area is free.

### Step input

Add a contact sensor that knows when the gate is fully closed. In Home Assistant it must be `on`
when the gate is not closed, and `off` when it is closed.

The gate opener reads this sensor before each command, and sends nothing while the gate is not
closed. One limit: if your car arrives while the gate is closing, the command is skipped too. The
plate must then be out of view for 30 seconds before it can open the gate. An "open only" input
does not have this problem.

## Gate opener

Install it as described in [deploy.md](deploy.md#first-installation). The installer asks for the
gate entity. Give these answers:

| Gate | Gate entity | Entity with the gate state |
|---|---|---|
| Relay on an "open only" input, as a cover | `cover.gate` | Not asked. |
| Relay on an "open only" input, as a switch | `switch.gate_relay` | Leave empty. `doctor` shows a warning, which is correct for this case. |
| Relay on a step input | `switch.gate_relay` | `binary_sensor.gate`. Also set `skip_when_state: ["on"]` in `/etc/gate-opener/config.yaml`. |
| Gate with its own integration | `cover.gate` | Not asked. The cover knows its state. |

Use the names of your own entities. After a change in `config.yaml`, run
`sudo systemctl restart gate-opener`.

## Check before you enable it

- `sudo gate-opener doctor` shows no FAIL.
- `sudo gate-opener logs` shows "dry run: would open" when your car arrives, by day and by night.
- The relay opens the gate from Home Assistant, and its contact opens again after 1 second.
- With a step input: open the gate and check that the sensor in Home Assistant is `on`.
- The photocells stop the gate.

Then stand near the gate and run `sudo gate-opener enable`.
