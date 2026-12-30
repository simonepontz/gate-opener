# Build and release

## Build

    just package

needs uv, just and `dpkg-deb` (part of Debian and Ubuntu, `brew install dpkg` on macOS,
WSL on Windows). No Raspberry Pi and no emulation is needed, because nothing is compiled.
The result is `dist/gate-opener-<version>-pi.tar.gz`, about 48 MB:

| File | Content |
|---|---|
| `gate-opener_<version>_arm64.deb` | Program, ready-made ARM64 Python libraries, service, list of needed apt packages |
| `models.toml`, `fetch_models.py` | List of the recognition models with their SHA-256, and the script that downloads them |
| `install.sh` | Checks the system and the files, downloads the models, runs apt, keeps a copy for rollback, starts the setup |
| `config.example.yaml` | All settings with explanations |
| `SHA256SUMS` | Checked by `install.sh` |

Build it and install it on a Pi with one command:

    just deploy pi@gatepi.local

## Why it is made this way

- The needed system packages are in `packaging/debian/control`, not in a script. apt
  installs them and knows that the program needs them.
- The Python libraries are unpacked at build time. The Pi does not run pip and does not
  build a virtual environment. dpkg knows each file, so upgrade, rollback, removal and
  `dpkg --verify gate-opener` work as for other packages. The cost: the package works
  only with Python 3.13, the version of Debian 13. Compiled wheels have that limit anyway.
- numpy, PyYAML and picamera2 come from apt. picamera2 is tied to the camera libraries
  of the system and to its numpy.
- The system packages are not in the archive, so the first installation needs internet.
  Bundling them would freeze their security updates.
- The models are not in the package, because the authors of the detection models do not state
  a licence for the files. The Pi downloads all models from their authors. This happens before
  apt runs, so a failed download does not break a version that is already installed.
- The versions and hashes come from `uv.lock` and `models.toml`. The same commit gives
  the same package.

## Test the package

    just install-test

starts an empty ARM64 Debian 13 container with the Raspberry Pi package archive. It
installs, configures and runs the package against a fake Home Assistant, then upgrades,
rolls back and removes it. It needs Docker, and on a PC also ARM emulation (see
`scripts/test_install.sh`). It cannot test the camera or systemd.

## Release

1. Change `version` in `pyproject.toml`, run `uv lock`, change the version in the commands of
   `README.md` and `docs/deploy.md`. If the settings changed, copy `config.example.yaml` to
   `tests/unit/configs/<version>.yaml`. Merge to `main`.
2. On GitHub open [Actions, Release](https://github.com/simonepontz/gate-opener/actions/workflows/release.yml),
   press "Run workflow" and keep the branch `main`. Pushing a tag such as `v0.3.0` does the same.

GitHub Actions takes the version from `pyproject.toml`, runs all tests including the install
test, creates the tag and publishes the same archive that passed.

The archive does not contain the models. If the authors remove or change a model file, new
installations of that release stop with a message.

## GitHub Actions

| Workflow | When | Jobs |
|---|---|---|
| `ci.yml` | Pull request, push to `main` | lint and unit tests, data test, package, install test on an ARM64 computer |
| `release.yml` | "Run workflow", or tag `v*` | version check, all of `ci.yml`, publish |

In a private repository these jobs use the minutes of your GitHub plan.
