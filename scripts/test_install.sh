#!/bin/bash
# Test the built package in an empty ARM64 Debian 13 container with the Raspberry Pi
# package archive. Needs Docker. On a PC also ARM emulation, once per boot:
#   docker run --privileged --rm tonistiigi/binfmt --install arm64
set -euo pipefail
cd "$(dirname "$0")/.."

ls dist/gate-opener-*-pi.tar.gz >/dev/null || { echo "error: run 'just package' first" >&2; exit 1; }
# trusted=yes only in this throw-away container: it has no Raspberry Pi signing key.
docker run --rm --platform linux/arm64 -v "$PWD/dist:/dist:ro" -v "$PWD/tests/install:/test:ro" debian:trixie bash -c '
    set -e
    apt-get update -qq && apt-get install -y -qq ca-certificates >/dev/null
    echo "deb [trusted=yes] https://archive.raspberrypi.com/debian/ trixie main" > /etc/apt/sources.list.d/raspi.list
    bash /test/inside.sh'
