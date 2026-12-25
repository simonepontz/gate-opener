#!/bin/bash
# Copy the newest archive to a Raspberry Pi and install it there.
#   scripts/deploy.sh pi@gatepi.local
set -euo pipefail
cd "$(dirname "$0")/.."

target=${1:?usage: deploy.sh user@host}
version=$(sed -n 's/^version = "\(.*\)"$/\1/p' pyproject.toml)
name=gate-opener-$version-pi
archive=dist/$name.tar.gz
[ -f "$archive" ] || { echo "error: $archive is missing. Run: just package" >&2; exit 1; }

echo "Copying $archive to $target"
scp "$archive" "$target:/tmp/"
# -t gives a terminal, so that sudo and the setup questions work.
ssh -t "$target" "cd /tmp && rm -rf '$name' && tar -xzf '$name.tar.gz' && sudo './$name/install.sh'; \
result=\$?; rm -rf '$name' '$name.tar.gz'; exit \$result"
