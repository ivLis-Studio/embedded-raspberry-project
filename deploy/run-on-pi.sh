#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

fail() { printf '%s\n' "$*" >&2; exit 1; }

command -v tailscale >/dev/null || fail '파이에서 Tailscale을 먼저 연결하세요.'
tail_ip=$(tailscale ip -4 2>/dev/null) || fail '파이에서 Tailscale을 먼저 연결하세요.'
[[ "$tail_ip" =~ ^100\.(6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.([0-9]{1,3})\.([0-9]{1,3})$ ]] ||
    fail '파이의 Tailscale IPv4 주소를 찾지 못했습니다.'

camera=${CAMERA_DEVICE:-}
if [[ -z "$camera" ]]; then
    for candidate in /dev/v4l/by-id/*-video-index0; do
        if [[ -c "$candidate" ]]; then
            camera=$candidate
            break
        fi
    done
    camera=${camera:-/dev/video0}
fi
[[ -c "$camera" ]] || fail "USB 웹캠 장치를 찾지 못했습니다: $camera"
camera=$(readlink -f "$camera")
gpio=${GPIO_DEVICE:-/dev/gpiochip0}
[[ -c "$gpio" ]] || fail "GPIO 장치를 찾지 못했습니다: $gpio"

# Pass the Pi revision to GPIO Zero so the container needs just the two devices.
revision_file=/proc/device-tree/system/linux,revision
[[ -r "$revision_file" ]] || fail '라즈베리파이 보드 정보를 읽지 못했습니다.'
revision=$(od -An -tx1 "$revision_file" | tr -d '[:space:]')
[[ "$revision" =~ ^[[:xdigit:]]{8}$ ]] || fail '라즈베리파이 보드 정보가 올바르지 않습니다.'

command -v docker >/dev/null || fail '파이에 Docker가 필요합니다.'
docker_cmd=(docker)
if ! docker info >/dev/null 2>&1; then
    docker_cmd=(sudo docker)
fi
mkdir -p data
printf '접속 주소: http://%s:8080\n' "$tail_ip"

exec "${docker_cmd[@]}" run --rm --init --name four-frame --network host \
    --user "$(id -u):$(id -g)" \
    --group-add "$(stat -c %g "$camera")" --group-add "$(stat -c %g "$gpio")" \
    --device "$camera:/dev/video0" --device "$gpio:/dev/gpiochip0" \
    --volume "$PWD/data:/data" --env "BOOTH_PI_REVISION=$revision" \
    four-frame:pi4 "$@" --camera /dev/video0 --host "$tail_ip" --port 8080 \
    --public-url "http://$tail_ip:8080"
