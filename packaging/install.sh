#!/bin/bash
# Installs or upgrades the gate opener on a Raspberry Pi. Safe to run again.
#
#   sudo ./install.sh              install, then ask for the settings if they are missing
#   sudo ./install.sh --no-setup   install only
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

stop() { echo "error: $*" >&2; exit 1; }

setup=yes
case "${1:-}" in
    "") ;;
    --no-setup) setup=no ;;
    *) stop "unknown option $1" ;;
esac

[ "$(id -u)" = 0 ] || stop "run it with sudo: sudo ./install.sh"

# These checks come first, because apt gives unclear messages for them.
arch=$(dpkg --print-architecture)
[ "$arch" = arm64 ] || stop "this needs the 64-bit Raspberry Pi OS (this system is $arch). \
The recognition engine has no 32-bit ARM version. Write 'Raspberry Pi OS Lite (64-bit)' to the card."
# shellcheck disable=SC1091
. /etc/os-release
[ "${VERSION_ID:-}" = 13 ] || stop "this needs Raspberry Pi OS based on Debian 13 (trixie). \
Found: ${PRETTY_NAME:-unknown}."

sha256sum --check --quiet SHA256SUMS || stop "a file is damaged. Copy the archive again."
debs=(gate-opener_*_arm64.deb)
if [ ! -f "${debs[0]}" ] || [ ${#debs[@]} != 1 ]; then stop "expected one gate-opener .deb file in this folder"; fi
deb=${debs[0]}

# The models come from their authors, not from this archive. This step is before the
# installation, so that a failed download leaves a working older version alone.
command -v python3 >/dev/null || apt-get install -y -qq python3 ca-certificates >/dev/null
python3 -I "$PWD/fetch_models.py" models.toml /var/lib/gate-opener/models \
    || stop "the recognition models are missing. Check the internet connection and run this again."

# apt reads the list of needed system packages from the .deb and installs them.
echo "Updating the package lists"
apt-get update -qq || echo "warning: could not update the package lists, trying with the present ones"
echo "Installing $deb"
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "./$deb"

# Keep this package for "gate-opener rollback". The three newest stay.
saved=/var/lib/gate-opener/packages
install -m 644 "$deb" "$saved/"
# shellcheck disable=SC2012  # the names are ours and have no special characters
ls -1 "$saved" | sort -rV | tail -n +4 | while read -r old; do rm -f "${saved:?}/$old"; done

if grep -q '^  entity_id: null' /etc/gate-opener/config.yaml; then
    if [ "$setup" = yes ] && [ -t 0 ]; then
        echo
        gate-opener setup
    else
        echo "Installed. Next: sudo gate-opener setup"
    fi
else
    echo "Installed. Your settings were kept. Next: sudo gate-opener doctor"
fi
