Gate opener for Raspberry Pi

Needs a Raspberry Pi 3 or newer with Raspberry Pi OS (64-bit), based on Debian 13.

    sudo ./install.sh

It downloads the recognition models from their authors, installs the program and the
system packages it needs, then asks for the
Home Assistant address, the gate entity, the access token and the allowed plates.
It starts in test mode: the gate does not move until "sudo gate-opener enable".
