#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ "$(uname -s)" != Linux ]]; then
    printf 'Run setup.sh on the Raspberry Pi.\n' >&2
    exit 1
fi

sudo apt-get update
packages=(python3-venv python3-opencv v4l-utils)
if apt-cache show python3-lgpio >/dev/null 2>&1; then
    packages+=(python3-lgpio)
fi
sudo apt-get install -y "${packages[@]}"

/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt 'gpiozero>=2,<3'
if ! .venv/bin/python -c 'from lgpio import gpiochip_open' 2>/dev/null; then
    if /usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3, 13))'; then
        .venv/bin/python -m pip install --only-binary=:all: 'adafruit-lgpio>=0.2.2,<0.3'
    else
        .venv/bin/python -m pip install --only-binary=:all: 'lgpio>=0.2.2,<0.3'
    fi
fi
.venv/bin/python -c 'import cv2, gpiozero; from lgpio import gpiochip_open'
printf 'Setup complete. Start the booth with ./run.sh\n'
