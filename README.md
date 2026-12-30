# Gate opener

A Raspberry Pi camera reads the number plate of a car at your gate. If the plate is on
your list, the program asks Home Assistant to open the gate. The recognition runs on the
Pi. After the installation no external server is used, and pictures are not stored.

Status: it runs on a Raspberry Pi 3 with a camera, and has read a plate from a picture of a
car. It has not yet been tested with a real car at a gate. It is made for Italian plates (`AB123CD`).

## Install on a Raspberry Pi

You need a Pi 3 or newer with Raspberry Pi OS Lite (64-bit), based on Debian 13, a
Raspberry Pi camera or a USB camera, and a gate that is already in Home Assistant.

Download one file and copy it to the Pi. [docs/deploy.md](docs/deploy.md#download-and-copy-to-the-pi)
has the commands for Mac, Windows and Linux. Then, on the Pi:

    tar -xzf gate-opener-0.2.0-pi.tar.gz
    sudo ./gate-opener-0.2.0-pi/install.sh

The script installs everything, then asks for the Home Assistant address, the gate
entity, an access token and the allowed plates. It starts in test mode. Then:

    sudo gate-opener doctor     check camera, recognition and Home Assistant
    sudo gate-opener logs       see what it reads
    sudo gate-opener enable     leave test mode: allowed plates open the gate

If you change the camera later, run `sudo gate-opener setup` again. See
[USB camera](docs/deploy.md#usb-camera).

[docs/setup.md](docs/setup.md) lists the parts to get: Raspberry Pi, camera, Home Assistant and
gate relay. [docs/how-it-works.md](docs/how-it-works.md) explains with pictures how a plate is found
and read.

[docs/deploy.md](docs/deploy.md) has the full steps, the camera position, upgrades and
rollback.

## Develop

You need [uv](https://docs.astral.sh/uv/) and [just](https://just.systems/).

    just setup        install tools, libraries and models
    just check        lint, unit tests and data test
    just package      build dist/gate-opener-<version>-pi.tar.gz
    just deploy pi@gatepi.local

- [docs/develop.md](docs/develop.md): code layout, tests, the quality baseline
- [docs/build.md](docs/build.md): the package and the release
- [docs/deploy.md](docs/deploy.md): the Raspberry Pi

## Limits

- A printed photo of an allowed plate can open the gate. Do not let this be the only
  barrier to your house. A second condition in Home Assistant helps, for example that
  your phone is near home.
- The program does not check that the gate area is free. The motor needs its own safety
  sensors.
- It does not work in total darkness. A lamp must light the plate.
- Plates of other people are personal data. The log hides unknown plates. Point the
  camera at your own entrance, not at the public road.

## Software used

| Part | Licence |
|---|---|
| [fast-alpr](https://github.com/ankandrew/fast-alpr), finds and reads plates | MIT |
| Reading model `cct_xs_v2_global`, from [fast-plate-ocr](https://github.com/ankandrew/fast-plate-ocr) | MIT, [stated by the author](https://github.com/ankandrew/fast-plate-ocr/issues/99) |
| Detection models `yolo-v9-t-*`, from [open-image-models](https://github.com/ankandrew/open-image-models) | Not clear, see below |
| [ONNX Runtime](https://pypi.org/project/onnxruntime/), runs the models | MIT |
| [OpenCV](https://pypi.org/project/opencv-python-headless/), pictures and USB camera | Apache 2.0 |
| [picamera2](https://pypi.org/project/picamera2/), Raspberry Pi camera, from apt | BSD 2-Clause |

The code in this repository has the [MIT licence](LICENSE). The models are not stored
here, and the package for the Raspberry Pi does not contain them. The installer and
`just models` download them from their authors.

The authors of the detection models do not state a licence for the model files. The code
of their repository is MIT, but the models were
[trained with a changed copy of YOLOv9](https://github.com/ankandrew/open-image-models/issues/22),
which is GPL-3.0. Settle this before you give these files to other people.
