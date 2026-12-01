import argparse
import logging
import signal
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

from waitress import serve

from .camera import Webcam
from .controller import Booth, Timing
from .distance_log import DistanceLog
from .photos import PhotoStore
from .web import create_app


def parse_args():
    parser = argparse.ArgumentParser(description="FOUR FRAME Raspberry Pi photo booth")
    parser.add_argument("--no-gpio", action="store_true", help="Use a real camera and web buttons")
    parser.add_argument("--camera", help="Camera index or /dev/video device; default: USB auto-detect")
    parser.add_argument("--rotate-180", action="store_true", help="Rotate an upside-down webcam")
    parser.add_argument("--buzzer", choices=("active", "active-low", "off"), default="active")
    parser.add_argument("--near-cm", default=95, type=float, help="Approach distance in centimetres")
    parser.add_argument("--result-seconds", type=float, default=45, help="Time to display result")
    parser.add_argument("--data-dir", type=Path, help="Local storage directory")
    parser.add_argument("--log-distance", action="store_true", help="Record distances and show the chart")
    parser.add_argument("--gallery", action="store_true", help="Show recent photos on the local network")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8080, type=int)
    parser.add_argument("--public-url", help="Origin reachable by the phone, for example http://pi:8080")
    args = parser.parse_args()
    if not 5 <= args.near_cm <= 300 or not 1 <= args.result_seconds <= 3600:
        parser.error("Use a distance of 5–300 cm and a result time of 1–3600 seconds")
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535")
    if args.no_gpio and args.log_distance:
        parser.error("--log-distance requires GPIO")
    if args.public_url:
        url = urlsplit(args.public_url)
        if (url.scheme not in ("http", "https") or not url.hostname
                or url.username or url.password or url.path not in ("", "/")
                or url.query or url.fragment):
            parser.error("--public-url must be an http(s) origin without a path")
        args.public_url = args.public_url.rstrip("/")
    return args


def main() -> None:
    args = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    data_dir = (args.data_dir or Path("data")).resolve()
    store = PhotoStore(data_dir / "photos")
    with ExitStack() as stack:
        try:
            rig = None
            if not args.no_gpio:
                from .gpio import GpioRig

                rig = GpioRig(buzzer=args.buzzer)
                stack.callback(rig.close)
            device = int(args.camera) if args.camera and args.camera.isdecimal() else args.camera
            camera = Webcam(device, rotate_180=args.rotate_180)
            stack.callback(camera.close)
        except (ImportError, OSError) as error:
            raise SystemExit(f"Cannot initialize hardware: {error}. See README for setup.") from error
        booth = Booth(camera.take_photo, store, near_cm=args.near_cm,
                      timing=Timing(result=args.result_seconds),
                      feedback=rig.feedback if rig else None)
        stack.callback(booth.close)
        distance_log = DistanceLog(data_dir / "distance.csv") if args.log_distance else None
        if rig:
            rig.attach(booth, on_distance=distance_log.record if distance_log else None)
        app = create_app(booth, camera, store.directory,
                         web_controls=args.no_gpio, public_url=args.public_url,
                         distance_log=distance_log, gallery=args.gallery)
        logging.info("Camera %s · GPIO %s", "auto" if device is None else device,
                     "off" if args.no_gpio else "on")
        signal.signal(signal.SIGTERM, lambda _signum, _frame: signal.raise_signal(signal.SIGINT))
        serve(app, host=args.host, port=args.port, threads=4, clear_untrusted_proxy_headers=True)


if __name__ == "__main__":
    main()
