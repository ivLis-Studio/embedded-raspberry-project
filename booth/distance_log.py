import csv
from collections import deque
from datetime import datetime
from pathlib import Path
from threading import Lock
from time import monotonic


class DistanceLog:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = Lock()
        self._recent: deque[tuple[str, float | None]] = deque(maxlen=60)
        self._next_sample = 0.0

    def record(self, distance: float | None) -> None:
        with self._lock:
            now = monotonic()
            if now < self._next_sample:
                return
            self._next_sample = now + 1
            when = datetime.now().astimezone().isoformat(timespec="seconds")
            value = round(distance, 1) if distance is not None else None
            with self._path.open("a", newline="", encoding="utf-8") as file:
                writer = csv.writer(file)
                if file.tell() == 0:
                    writer.writerow(("time", "distance_cm"))
                writer.writerow((when, value))
            self._recent.append((when, value))

    def recent(self) -> list[tuple[str, float | None]]:
        with self._lock:
            return list(self._recent)
