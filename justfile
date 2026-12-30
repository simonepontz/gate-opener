# Commands for development and release. "just" alone shows this list.

[private]
default:
    @just --list --unsorted

# Install the tools and libraries for development
setup:
    uv sync --locked
    just models

# Download the recognition models and check them
models:
    uv run --locked python scripts/fetch_models.py models.toml models

# Correct the format of the code
format:
    uv run --locked ruff format .
    uv run --locked ruff check --fix .

# Check format, common mistakes, types and shell scripts
lint:
    uv run --locked ruff format --check .
    uv run --locked ruff check .
    uv run --locked mypy
    shellcheck packaging/install.sh scripts/*.sh tests/install/*.sh packaging/debian/postinst packaging/debian/prerm packaging/debian/postrm

# Unit tests, about 10 seconds
test *args:
    uv run --locked pytest --cov=gate_opener --cov-report=term {{ args }}

# Does the program still read plates as well as before? About 1 minute
data-test: models
    uv run --locked python scripts/fetch_photos.py
    uv run --locked pytest tests/data -m data -s

# Store the present reading quality as the new baseline
data-baseline: models
    uv run --locked python scripts/fetch_photos.py
    uv run --locked python -m tests.data.quality

# Everything a pull request must pass, except the install test
check: lint test data-test

# Build dist/gate-opener-<version>-pi.tar.gz for the Raspberry Pi
package:
    uv run --locked python scripts/build_package.py

# Install, upgrade and remove the package in an ARM64 container (needs Docker)
install-test:
    bash scripts/test_install.sh

# Build the package and install it on a Raspberry Pi: just deploy pi@gatepi.local
deploy target: package
    bash scripts/deploy.sh {{ quote(target) }}

# Run on this computer with config.yaml in this folder
run *args:
    uv run --locked gate-opener --config config.yaml {{ args }}
