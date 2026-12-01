#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

mkdir -p output
docker buildx build --platform linux/arm64 --load --tag four-frame:pi4 .

# Use the final filename only after both docker save and gzip complete.
pending=$(mktemp output/.four-frame-pi4.XXXXXX)
trap 'rm -f -- "$pending"' EXIT
docker save four-frame:pi4 | gzip -1 > "$pending"
mv -- "$pending" output/four-frame-pi4.tar.gz
printf '이미지: %s/output/four-frame-pi4.tar.gz\n' "$PWD"
