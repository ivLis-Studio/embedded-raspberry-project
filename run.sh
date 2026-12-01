#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

if [[ ! -x .venv/bin/python ]]; then
    printf 'Install the Raspberry Pi dependencies with ./setup.sh first.\n' >&2
    exit 1
fi

export GPIOZERO_PIN_FACTORY="${GPIOZERO_PIN_FACTORY:-lgpio}"
exec .venv/bin/python -m booth "$@"
