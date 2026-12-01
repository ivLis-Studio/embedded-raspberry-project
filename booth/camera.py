import logging
import sys
from io import BytesIO
from pathlib import Path
from threading import Condition, Event, Thread
from time import monotonic

from PIL import Image, ImageOps


def encode_preview(frame: Image.Image) -> bytes:
    output = BytesIO()
    frame.save(output, "JPEG", quality=76)
    return output.getvalue()


def select_camera(configured: int | str | None) -> int | str:
    if configured is not None:
        return configured
    usb_cameras = sorted(Path("/dev/v4l/by-id").glob("*-video-index0"))
    return str(usb_cameras[0]) if usb_cameras else 0


class Webcam:
    """One reader owns the webcam. Preview and capture share its frames."""

    def __init__(
        self, device: int | str | None, *, rotate_180: bool = False, full_rate_preview: bool = False,
    ) -> None:
        import cv2

        self._cv = cv2
        self._device = device
        self._rotate = rotate_180
        self._preview_interval = 0.0 if full_rate_preview else 0.16
        self._stop = Event()
        self._updated = Condition()
        self._frame: Image.Image | None = None
        self._timestamp = 0.0
        self._preview: bytes | None = None
        self._reader = Thread(target=self._read, name="webcam", daemon=True)
        self._reader.start()

    def _read(self) -> None:
        cv = self._cv
        backend = cv.CAP_V4L2 if sys.platform.startswith("linux") else cv.CAP_ANY
        while not self._stop.is_set():
            capture = None
            try:
                device = select_camera(self._device)
                capture = cv.VideoCapture(device, backend)
                if not capture.isOpened():
                    raise OSError(f"Cannot open camera {device}")
                if backend == cv.CAP_V4L2:
                    capture.set(cv.CAP_PROP_FOURCC, cv.VideoWriter_fourcc(*"MJPG"))
                capture.set(cv.CAP_PROP_FRAME_WIDTH, 640)
                capture.set(cv.CAP_PROP_FRAME_HEIGHT, 480)
                capture.set(cv.CAP_PROP_FPS, 15)
                next_preview = 0.0
                while not self._stop.is_set():
                    ok, pixels = capture.read()
                    if not ok:
                        raise OSError("Camera frame unavailable")
                    timestamp = monotonic()
                    frame = Image.fromarray(cv.cvtColor(pixels, cv.COLOR_BGR2RGB))
                    if self._rotate:
                        frame = frame.transpose(Image.Transpose.ROTATE_180)
                    frame = ImageOps.mirror(frame)
                    preview = None
                    if timestamp >= next_preview:
                        preview = encode_preview(frame)
                        next_preview = timestamp + self._preview_interval
                    with self._updated:
                        self._frame = frame
                        self._timestamp = timestamp
                        if preview is not None:
                            self._preview = preview
                        self._updated.notify_all()
            except (OSError, cv.error) as error:
                logging.warning("%s; retrying", error)
            finally:
                if capture is not None:
                    capture.release()
                with self._updated:
                    self._frame = None
                    self._preview = None
                    self._updated.notify_all()
            self._stop.wait(2)

    def preview(self) -> bytes | None:
        with self._updated:
            return self._preview if monotonic() - self._timestamp < 1.5 else None

    def latest_frame(self) -> tuple[float, Image.Image] | None:
        with self._updated:
            if self._frame is None or monotonic() - self._timestamp >= 1.5:
                return None
            return self._timestamp, self._frame.copy()

    def take_photo(self) -> Image.Image:
        requested_at = monotonic()
        with self._updated:
            fresh = self._updated.wait_for(
                lambda: self._stop.is_set() or (
                    self._frame is not None and self._timestamp > requested_at
                ),
                timeout=3,
            )
            if not fresh or self._stop.is_set() or self._frame is None:
                raise OSError("No fresh webcam frame")
            return self._frame.copy()

    def close(self) -> None:
        self._stop.set()
        with self._updated:
            self._updated.notify_all()
        self._reader.join(timeout=2)
