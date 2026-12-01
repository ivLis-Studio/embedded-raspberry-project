import ctypes as ct
import logging
from base64 import b64encode
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from PIL import Image, ImageDraw, ImageFont

from .camera import Webcam, encode_preview
from .controller import Booth, Phase


class _Config(ct.Structure):
    _fields_ = [("model_path", ct.c_char_p), ("confidence", ct.c_float), ("iou", ct.c_float)]


class _Box(ct.Structure):
    _fields_ = [
        ("x", ct.c_float), ("y", ct.c_float), ("width", ct.c_float),
        ("height", ct.c_float), ("score", ct.c_float), ("class_id", ct.c_int),
    ]


class _Detections(ct.Structure):
    _fields_ = [("boxes", ct.POINTER(_Box)), ("count", ct.c_int)]


# COCO class order used by the YOLOv8n export in the CCTV lab.
_LABELS = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier",
    "toothbrush",
)


@dataclass(frozen=True)
class Detection:
    class_id: int
    score: float
    bounds: tuple[float, float, float, float]

    @property
    def label(self) -> str:
        return _LABELS[self.class_id] if 0 <= self.class_id < len(_LABELS) else "unknown"


class PersonModel:
    """Use the Pi 4 native YOLOv8n engine built for the CCTV lab."""

    def __init__(self, library: Path, confidence: float = 0.55) -> None:
        self._lib = ct.CDLL(str(library.resolve()))
        self._lib.cctv_backend.argtypes = []
        self._lib.cctv_backend.restype = ct.c_char_p
        if self._lib.cctv_backend() != b"native":
            raise ValueError("Use the pi4-native CCTV library for person detection")

        self._lib.cctv_engine_create.argtypes = [ct.POINTER(_Config)]
        self._lib.cctv_engine_create.restype = ct.c_void_p
        self._lib.cctv_engine_destroy.argtypes = [ct.c_void_p]
        self._lib.cctv_engine_destroy.restype = ct.c_int
        self._lib.cctv_detect_objects.argtypes = [
            ct.c_void_p, ct.c_char_p, ct.c_int, ct.c_int, ct.POINTER(_Detections),
        ]
        self._lib.cctv_detect_objects.restype = ct.c_int
        self._lib.cctv_free_detections.argtypes = [ct.POINTER(_Detections)]
        self._lib.cctv_free_detections.restype = ct.c_int

        config = _Config(None, confidence, 0.45)
        self._engine = self._lib.cctv_engine_create(ct.byref(config))
        if not self._engine:
            raise RuntimeError("The CCTV model could not be initialized")

    def detect(self, frame: Image.Image) -> list[Detection]:
        detections = _Detections()
        width, height = frame.size
        pixels = frame.convert("RGB").tobytes()
        try:
            code = self._lib.cctv_detect_objects(
                self._engine, pixels, width, height, ct.byref(detections),
            )
            if code != 0:
                raise RuntimeError(f"CCTV inference failed with status {code}")
            results = []
            for index in range(detections.count):
                box = detections.boxes[index]
                results.append(Detection(
                    box.class_id, box.score,
                    (box.x, box.y, box.x + box.width, box.y + box.height),
                ))
            return results
        finally:
            self._lib.cctv_free_detections(ct.byref(detections))

    def close(self) -> None:
        self._lib.cctv_engine_destroy(self._engine)
        self._engine = None


class PersonMonitor:
    def __init__(
        self, model: PersonModel, camera: Webcam, booth: Booth, *, diagnostics: bool = False,
    ) -> None:
        self._model = model
        self._camera = camera
        self._booth = booth
        self._diagnostics = diagnostics
        self._snapshot = None
        self._stop = Event()
        self._worker = Thread(target=self._sample, name="person-detection", daemon=True)
        self._worker.start()

    def _sample(self) -> None:
        previous = None
        timestamp = None
        consecutive = 0
        failed = False
        while not self._stop.wait(0.45):
            watching_for_person = self._booth.status()["phase"] in (Phase.IDLE, Phase.READY)
            if not watching_for_person and not self._diagnostics:
                previous, consecutive = None, 0
                continue
            sample = self._camera.latest_frame()
            if sample is None:
                self._snapshot = None
                previous, consecutive = None, 0
                if watching_for_person:
                    self._booth.observe_presence(None)
                continue
            received_at, frame = sample
            if received_at == timestamp:
                continue
            timestamp = received_at
            started = monotonic()
            try:
                detections = self._model.detect(frame)
            except RuntimeError:
                if not failed:
                    logging.exception("Person detection failed")
                failed = True
                self._snapshot = None
                previous, consecutive = None, 0
                if watching_for_person:
                    self._booth.observe_presence(None)
                continue
            failed = False
            if self._diagnostics:
                latency = round((monotonic() - started) * 1000)
                self._snapshot = (received_at, self._annotated(frame, detections, latency))
            if not watching_for_person:
                previous, consecutive = None, 0
                continue
            present = any(detection.class_id == 0 for detection in detections)
            consecutive = consecutive + 1 if present == previous else 1
            previous = present
            if consecutive >= (2 if present else 3):
                self._booth.observe_presence(present)

    @staticmethod
    def _annotated(frame: Image.Image, detections: list[Detection], latency: int) -> dict:
        draw = ImageDraw.Draw(frame)
        font = ImageFont.load_default(size=13)
        records = []
        for detection in sorted(detections, key=lambda item: item.score, reverse=True):
            x0, y0, x1, y1 = detection.bounds
            color = "#74e4a6" if detection.class_id == 0 else "#fbe078"
            label = f"{detection.label} {detection.score:.0%}"
            draw.rectangle((x0, y0, x1, y1), outline=color, width=2)
            text_y = max(0, y0 - 20)
            text_width = draw.textlength(label, font=font) + 10
            text_x = max(0, min(x0, frame.width - text_width))
            draw.rectangle((text_x, text_y, text_x + text_width, text_y + 19), fill=color)
            draw.text((text_x + 5, text_y + 3), label, fill="#171918", font=font)
            records.append({"label": detection.label, "score": detection.score})
        return {
            "jpeg": b64encode(encode_preview(frame)).decode("ascii"),
            "detections": records,
            "latency_ms": latency,
        }

    def snapshot(self, after: float | None = None) -> dict | None:
        latest = self._snapshot
        if latest is None or monotonic() - latest[0] > 2:
            return None
        timestamp, payload = latest
        return {"id": timestamp} if timestamp == after else {"id": timestamp, **payload}

    def close(self) -> None:
        self._stop.set()
        self._worker.join()
