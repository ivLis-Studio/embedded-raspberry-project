import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from math import ceil
from threading import Event, Lock, Thread
from time import monotonic
from uuid import uuid4

from PIL import Image

from .photos import (
    COLORS, FILTERS, FRAME_ORIENTATIONS, PICK_COUNT, SHOT_COUNT, PhotoStore, crop, jpeg_bytes,
)

class Phase(StrEnum):
    IDLE = "idle"
    READY = "ready"
    FRAME = "frame"
    COLOR = "color"
    INTRO = "intro"
    COUNTDOWN = "countdown"
    CAPTURING = "capturing"
    SELECT = "select"
    EDIT = "edit"
    COMPOSING = "composing"
    RESULT = "result"
    ERROR = "error"


@dataclass
class Status:
    phase: Phase = Phase.IDLE
    session: str | None = None
    frame: str = "2x2"
    focus: str = ""
    person_present: bool | None = None
    countdown: int | None = None
    shot: int = 0
    selected: list[int] = field(default_factory=list)
    filter: str = FILTERS[0]
    color: str = COLORS[0]
    photo_id: str | None = None
    error: str | None = None
    notice: str = ""


@dataclass(frozen=True)
class Timing:
    second: float = 1.0
    intro: int = 5
    shutter: float = .35
    frame: float = 20
    select: float = 60
    edit: float = 120
    result: float = 15


class Booth:
    def __init__(
        self,
        take_photo: Callable[[], Image.Image],
        store: PhotoStore,
        *,
        feedback: Callable[[str], None] | None = None,
        timing: Timing = Timing(),
        wake_on_person: bool = False,
    ) -> None:
        self._take_photo = take_photo
        self._store = store
        self._feedback = feedback
        self.wake_on_person = wake_on_person
        self.timing = timing
        self._status = Status()
        self._photos: list[Image.Image] = []
        self._thumbnails: list[bytes] = []
        self._lock = Lock()
        self._stop = Event()
        self._deadline = 0.0
        self._duration = 0
        self._worker: Thread | None = None
        self._timer = Thread(target=self._expire, name="booth-timer", daemon=True)
        self._timer.start()

    def status(self) -> dict:
        with self._lock:
            return {
                **asdict(self._status),
                "orientation": FRAME_ORIENTATIONS[self._status.frame],
                "captured": len(self._thumbnails),
                "remaining": max(0, ceil(self._deadline - monotonic())) if self._deadline else None,
                "duration": self._duration,
            }

    def thumbnail(self, session: str, index: int) -> bytes | None:
        with self._lock:
            if session == self._status.session and 0 <= index < len(self._thumbnails):
                return self._thumbnails[index]
            return None

    def _signal(self, cue: str) -> None:
        if self._feedback is not None:
            try:
                self._feedback(cue)
            except Exception:
                logging.exception("GPIO feedback failed for %s", cue)

    def _enter(self, phase: Phase, focus: str = "", duration: float = 0) -> None:
        self._status.phase = phase
        self._status.focus = focus
        self._status.notice = ""
        self._deadline = monotonic() + duration if duration else 0
        self._duration = ceil(duration)

    def _idle(self) -> None:
        present = None if self.wake_on_person else self._status.person_present
        self._status = Status(phase=Phase.READY if present else Phase.IDLE, person_present=present)
        self._photos.clear()
        self._thumbnails.clear()
        self._enter(self._status.phase)
        self._signal("ready" if present else "idle")

    def observe_presence(self, present: bool | None) -> None:
        with self._lock:
            if self._stop.is_set():
                return
            state = self._status
            state.person_present = present
            if present is not None and state.phase in (Phase.IDLE, Phase.READY):
                phase = Phase.READY if present else Phase.IDLE
                if state.phase != phase:
                    state.phase = phase
                    self._signal("ready" if present else "idle")

    def _options(self) -> list[str]:
        phase = self._status.phase
        if phase == Phase.FRAME:
            return list(FRAME_ORIENTATIONS)
        if phase == Phase.COLOR:
            return [f"color-{i}" for i in range(len(COLORS))]
        if phase == Phase.SELECT:
            return [f"shot-{i}" for i in range(SHOT_COUNT)]
        if phase == Phase.EDIT:
            return [f"filter-{key}" for key in FILTERS]
        return []

    def navigate(self, direction: int) -> bool:
        with self._lock:
            options = self._options()
            if self._stop.is_set() or not options:
                return False
            state = self._status
            position = options.index(state.focus) if state.focus in options else 0
            state.focus = options[(position + direction) % len(options)]
            state.notice = ""
            if state.phase == Phase.FRAME:
                state.frame = state.focus
            elif state.phase == Phase.COLOR:
                state.color = COLORS[int(state.focus.removeprefix("color-"))]
            elif state.phase == Phase.EDIT:
                state.filter = state.focus.removeprefix("filter-")
            return True

    def confirm(self) -> bool:
        with self._lock:
            return not self._stop.is_set() and self._confirm()

    def _confirm(self) -> bool:
        state = self._status
        match state.phase:
            case Phase.IDLE if self.wake_on_person:
                return False
            case Phase.IDLE | Phase.READY:
                state.session = uuid4().hex
                self._enter(Phase.FRAME, state.frame, self.timing.frame)
            case Phase.FRAME:
                self._enter(Phase.COLOR, "color-0", self.timing.frame)
            case Phase.COLOR:
                self._enter(Phase.INTRO)
                state.countdown = self.timing.intro
                self._worker = Thread(target=self._shoot, name="photo-capture", daemon=True)
                self._worker.start()
            case Phase.SELECT:
                self._choose_photo()
            case Phase.EDIT:
                self._start_composition()
            case Phase.ERROR:
                self._idle()
            case _:
                return False
        return True

    def _choose_photo(self) -> None:
        state = self._status
        state.notice = ""
        index = int(state.focus.removeprefix("shot-"))
        if index in state.selected:
            state.selected.remove(index)
        else:
            state.selected.append(index)
            if len(state.selected) == PICK_COUNT:
                self._start_edit()

    def _start_edit(self) -> None:
        self._enter(Phase.EDIT, f"filter-{self._status.filter}", self.timing.edit)

    def _start_composition(self) -> None:
        self._enter(Phase.COMPOSING)
        self._worker = Thread(target=self._finish, name="compose-photo", daemon=True)
        self._worker.start()

    def _expire(self) -> None:
        while not self._stop.wait(.1):
            with self._lock:
                if not self._deadline or monotonic() < self._deadline:
                    continue
                state = self._status
                match state.phase:
                    case Phase.FRAME | Phase.COLOR:
                        self._idle()
                    case Phase.SELECT:
                        remaining = [i for i in range(SHOT_COUNT) if i not in state.selected]
                        state.selected.extend(remaining[:PICK_COUNT - len(state.selected)])
                        self._start_edit()
                        state.notice = "시간이 지나 남은 자리를 앞쪽 사진으로 채웠어요."
                    case Phase.EDIT:
                        self._start_composition()
                    case Phase.RESULT | Phase.ERROR:
                        self._idle()

    def _shoot(self) -> None:
        state = self._status
        orientation = FRAME_ORIENTATIONS[state.frame]
        try:
            for count in range(self.timing.intro, 0, -1):
                with self._lock:
                    state.countdown = count
                if self._stop.wait(self.timing.second):
                    return
            for shot in range(1, SHOT_COUNT + 1):
                for count in (3, 2, 1):
                    with self._lock:
                        state.phase, state.shot, state.countdown = Phase.COUNTDOWN, shot, count
                        self._signal("countdown")
                    if self._stop.wait(self.timing.second):
                        return
                with self._lock:
                    state.phase, state.countdown = Phase.CAPTURING, None
                    self._signal("shutter")
                photo = crop(self._take_photo(), orientation)
                thumb = photo.copy()
                thumb.thumbnail((320, 320))
                data = jpeg_bytes(thumb, 86)
                with self._lock:
                    self._photos.append(photo)
                    self._thumbnails.append(data)
                if self._stop.wait(self.timing.shutter):
                    return
            with self._lock:
                self._enter(Phase.SELECT, "shot-0", self.timing.select)
        except Exception:
            self._fail()

    def _finish(self) -> None:
        state = self._status
        try:
            photo_id = self._store.save(
                [self._photos[i] for i in state.selected],
                state.filter,
                state.frame, state.color,
            )
            with self._lock:
                state.photo_id = photo_id
                self._enter(Phase.RESULT, duration=self.timing.result)
                self._signal("result")
        except Exception:
            self._fail()

    def _fail(self) -> None:
        logging.exception("Photo session failed")
        with self._lock:
            self._status.countdown = None
            self._status.error = "촬영 또는 저장에 실패했어요. 두 버튼을 눌러 처음으로 돌아가세요."
            self._enter(Phase.ERROR, duration=self.timing.result)
            self._signal("error")

    def close(self) -> None:
        self._stop.set()
        self._timer.join()
        with self._lock:
            worker = self._worker
        if worker is not None:
            worker.join()
