import logging
import sys
from io import BytesIO
from threading import Condition, Event, Thread
from time import monotonic

from PIL import Image, ImageDraw, ImageFont, ImageOps


def encode_preview(frame: Image.Image) -> bytes:
    output = BytesIO()
    frame.save(output, "JPEG", quality=76)
    return output.getvalue()


class Webcam:
    """One reader owns the webcam. Preview and capture share its frames."""

    def __init__(self, device: int | str, *, rotate_180: bool = False) -> None:
        import cv2

        self._cv = cv2
        self._device = device
        self._rotate = rotate_180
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
                capture = cv.VideoCapture(self._device, backend)
                if not capture.isOpened():
                    raise OSError(f"Cannot open camera {self._device}")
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
                        next_preview = timestamp + 0.16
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


class DemoCamera:
    """Synthetic views are marked so they cannot be confused with camera photos."""

    def __init__(self) -> None:
        self._index = 0
        self._preview = encode_preview(self._render(0))

    @staticmethod
    def _render(index: int) -> Image.Image:
        colors = ("#d68b75", "#9bb188", "#909bc5", "#d3aa6e")
        frame = Image.new("RGB", (640, 480), colors[index % len(colors)])
        draw = ImageDraw.Draw(frame)
        draw.rounded_rectangle((80, 62, 560, 414), radius=24, outline="#fff7e7", width=3)
        draw.ellipse((247, 110, 393, 256), fill="#fff7e7")
        draw.rounded_rectangle((194, 260, 446, 410), radius=56, fill="#4f3a57")
        draw.text((320, 352), f"DEMO  /  {index % 4 + 1:02d}", anchor="mm",
                  fill="#fff7e7", font=ImageFont.load_default(size=27))
        return frame

    def preview(self) -> bytes:
        return self._preview

    def take_photo(self) -> Image.Image:
        frame = self._render(self._index)
        self._index += 1
        return frame

    def close(self) -> None:
        pass
