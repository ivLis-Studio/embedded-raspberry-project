import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from enum import StrEnum
from threading import Event, Lock, Thread
from time import monotonic

from PIL import Image

from .photos import SHOT_COUNT, THEMES, PhotoStore


class Phase(StrEnum):
    IDLE = "idle"
    READY = "ready"
    COUNTDOWN = "countdown"
    CAPTURING = "capturing"
    COMPOSING = "composing"
    RESULT = "result"
    ERROR = "error"


@dataclass
class Status:
    phase: Phase = Phase.IDLE
    theme: str = "cream"
    distance_cm: float | None = None
    countdown: int | None = None
    shot: int = 0
    photo_id: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class Timing:
    second: float = 1.0
    shutter: float = 0.35
    result: float = 45.0
    ready: float = 30.0


class Booth:
    def __init__(
        self,
        take_photo: Callable[[], Image.Image],
        store: PhotoStore,
        *,
        feedback: Callable[[str], None] | None = None,
        near_cm: float = 95.0,
        timing: Timing = Timing(),
    ) -> None:
        self._take_photo = take_photo
        self._store = store
        self._feedback = feedback
        self.near_cm = near_cm
        self.timing = timing
        self._status = Status()
        self._lock = Lock()
        self._stop = Event()
        self._deadline = 0.0
        self._present = False
        self._armed = True
        self._capture: Thread | None = None
        self._timer = Thread(target=self._expire, name="booth-timer", daemon=True)
        self._timer.start()

    def status(self) -> dict:
        with self._lock:
            return asdict(self._status)

    def _signal(self, cue: str) -> None:
        if self._feedback is not None:
            try:
                self._feedback(cue)
            except Exception:
                logging.exception("GPIO feedback failed for %s", cue)

    def _idle(self) -> None:
        self._status = Status(distance_cm=self._status.distance_cm)
        self._deadline = 0.0
        self._armed = not self._present
        self._signal("idle")

    def _ready(self) -> None:
        self._status.phase = Phase.READY
        self._deadline = monotonic() + self.timing.ready
        self._armed = False
        self._signal("ready")

    def observe(self, cm: float | None) -> None:
        """Accept a filtered distance sample. An unavailable sample cannot wake the booth."""
        with self._lock:
            self._status.distance_cm = None if cm is None else round(cm, 1)
            if self._stop.is_set():
                return
            if cm is None:
                self._present = False
            else:
                limit = self.near_cm + (15 if self._present else 0)
                self._present = cm <= limit
            if self._status.phase == Phase.IDLE:
                if not self._present:
                    self._armed = True
                elif self._armed:
                    self._ready()

    def wake(self) -> bool:
        """Manual entry for the hardware button and the demo controls."""
        with self._lock:
            if self._stop.is_set() or self._status.phase != Phase.IDLE:
                return False
            self._ready()
            return True

    def cycle_theme(self) -> bool:
        with self._lock:
            if self._stop.is_set() or self._status.phase != Phase.READY:
                return False
            keys = tuple(THEMES)
            self._status.theme = keys[(keys.index(self._status.theme) + 1) % len(keys)]
            self._deadline = monotonic() + self.timing.ready
            return True

    def start(self) -> bool:
        with self._lock:
            if self._stop.is_set() or self._status.phase not in (
                Phase.READY, Phase.RESULT, Phase.ERROR
            ):
                return False
            theme = self._status.theme
            self._status = Status(phase=Phase.COUNTDOWN, theme=theme,
                                  distance_cm=self._status.distance_cm, countdown=3, shot=1)
            self._deadline = 0.0
            self._capture = Thread(target=self._shoot, args=(theme,), name="four-shots",
                                   daemon=True)
            self._capture.start()
            return True

    def finish(self) -> bool:
        with self._lock:
            if self._status.phase not in (Phase.READY, Phase.RESULT, Phase.ERROR):
                return False
            self._idle()
            return True

    def _expire(self) -> None:
        while not self._stop.wait(0.2):
            with self._lock:
                if self._deadline and monotonic() >= self._deadline:
                    self._idle()

    def _shoot(self, theme: str) -> None:
        frames = []
        try:
            for shot in range(1, SHOT_COUNT + 1):
                for count in (3, 2, 1):
                    with self._lock:
                        self._status.phase = Phase.COUNTDOWN
                        self._status.shot = shot
                        self._status.countdown = count
                        self._signal("countdown")
                    if self._stop.wait(self.timing.second):
                        return
                with self._lock:
                    self._status.phase = Phase.CAPTURING
                    self._status.countdown = None
                    self._signal("shutter")
                if self._stop.wait(self.timing.shutter):
                    return
                frames.append(self._take_photo())
            with self._lock:
                self._status.phase = Phase.COMPOSING
            photo_id = self._store.save(frames, theme)
            with self._lock:
                self._status.phase = Phase.RESULT
                self._status.photo_id = photo_id
                self._deadline = monotonic() + self.timing.result
                self._signal("result")
        except Exception:
            logging.exception("Photo session failed")
            with self._lock:
                self._status.phase = Phase.ERROR
                self._status.countdown = None
                self._status.error = "촬영 또는 저장에 실패했어요. 연결을 확인하고 다시 시도해 주세요."
                self._deadline = monotonic() + self.timing.result
                self._signal("error")

    def close(self) -> None:
        self._stop.set()
        self._timer.join()
        with self._lock:
            capture = self._capture
        if capture is not None:
            capture.join()
