# Develop

## Start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and
[just](https://just.systems/man/en/packages.html). `just lint` also needs `shellcheck`.

    just setup
    just check

uv installs Python 3.13 if your computer does not have it.

## Run without a Pi

    cp src/gate_opener/assets/config.example.yaml config.yaml
    cp src/gate_opener/assets/secrets.example.yaml secrets.yaml
    just run image photo.jpg
    just run run

Set `camera.type: usb` for a webcam, or `file` with a video. git ignores both files. Leave
`dry_run: true`.

## Code

| File in `src/gate_opener` | Job |
|---|---|
| `main.py` | Main loop: picture, motion, recognition, decision, command |
| `camera.py` | Raspberry Pi camera, USB camera, video file, motion check |
| `recognizer.py` | Runs the models |
| `search.py` | Search mode `scan`: which areas to look at in each picture |
| `plates.py` | Plate text |
| `decision.py` | When to open. Has no camera, network or clock, so it is easy to test |
| `hass.py` | Home Assistant |
| `web.py` | Live view |
| `config.py`, `settings.py` | Read the settings, change single values |
| `update.py` | Adds new settings to an old `config.yaml`, removes them for a rollback |
| `cli.py`, `setup.py`, `doctor.py` | Commands |

## Rules to keep

- Never correct a reading. A 0 read as the letter O is refused, and the next picture gets
  another chance. Guessing could turn a stranger's plate into yours.
- Never repeat a command that may have arrived. On a toggle button the second one closes
  the gate.
- Nothing may contact the internet. `__init__.py` switches off the usage data of ONNX
  Runtime, and the service blocks outside addresses.
- A plate that is cut off never counts. The recognizer looks at it a second time in a wider
  part of the picture. That is a new reading, not a correction, and must pass the same
  limits.

## Add or change a setting

A new setting goes into `config.py` and `assets/config.example.yaml`, with a comment. Its
standard value must keep the program working as before. Nothing else is needed: an upgrade
compares `config.yaml` with the example file and adds what is missing, from any older version.
It writes nothing if the settings would then mean something else.

This does not cover a setting that gets another name or is deleted. The program refuses names
that it does not know, so the first such change also needs a step in `update.py`, before
`load()`. `tests/unit/configs` has the example file of each release, and the tests upgrade and
roll back all of them.

## Tests

| Command | What it checks | Time |
|---|---|---|
| `just test` | Plate text, decision rules, search, settings, setup, doctor, Home Assistant (fake server), live view | 25 s |
| `just data-test` | Reading quality on real photos | 3 min |
| `just install-test` | The package, in a container | 3 min with emulation |

### Data test

It uses 61 public photos of the
[OpenALPR benchmark](https://github.com/openalpr/benchmarks) whose plates also fit the
Italian format. They are Slovak plates by day. The test makes the plate smaller, and
darkens the photo to imitate a lamp at night. Each photo goes through the recognizer and
the decision rules as three noisy frames. The photos are downloaded, not stored here,
because of their licence and because they show real plates.

It fails if

- the number of plates read, or of gates opened, falls more than the margin (3 percent, at
  least 1 photo) below `tests/data/baseline.json`
- wrong readings rise by more than that margin
- any car opens the gate while only the other cars are allowed. This has no margin.

| Photos | Read | Gate opens | Wrong plate read |
|---|---|---|---|
| Day, plate 120 px | 61 of 61 | 61 | 0 |
| Day, plate 80 px | 59 of 61 | 58 | 0 |
| Day, plate 60 px | 52 of 61 | 50 | 0 |
| Day, plate 700 px, wider than the search area | 59 of 61 | 58 | 0 |
| Day, plate 120 px, cut by the search area | 61 of 61 | 61 | 0 |
| Night filter, plate 100 px | 57 of 61 | 53 | 0 |
| Scan of the full picture, day, plate 80 px | 60 of 61 | 60 | 0 |
| Scan of the full picture, day, plate 60 px | 52 of 61 | 51 | 0 |

In the two scan groups the plate is on the right of the picture. One look at the full picture
instead of a scan reads 21 of 61 plates of 80 px, and none of 60 px.

These numbers are for comparison only. The model may have been trained on these photos,
and the night filter has no headlights. Expect less at your gate.

If a change is meant to alter the result, run `just data-baseline` and commit the new
`baseline.json` with it. The pull request then shows the difference.

### Your own photos

Photos of your gate are the better test. See
[tests/data/photos/README.md](../tests/data/photos/README.md). They use Git LFS and belong
only in a private repository.

## Update a library

    uv lock --upgrade-package fast-alpr
    just check

Exact versions are in `pyproject.toml`. Change them there first. The data test shows
whether the new version reads worse.
