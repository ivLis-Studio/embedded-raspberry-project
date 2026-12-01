import logging
import os
from collections import deque
from contextlib import ExitStack
from statistics import median
from threading import Event, Thread
from time import sleep

from .controller import Booth


TRIG, ECHO = 23, 24
MODE_BUTTON, SHUTTER_BUTTON = 17, 27
LED_PIN, BUZZER_PIN = 22, 18


def _container_pin_factory(stack: ExitStack):
    revision = os.environ.get("BOOTH_PI_REVISION")
    if revision is None:
        return None

    from gpiozero.pins.lgpio import LGPIOFactory

    class ContainerPiFactory(LGPIOFactory):
        def _get_revision(self):
            return int(revision, 16)

    return stack.enter_context(ContainerPiFactory(chip=0))


class Ultrasonic:
    def __init__(self, stack: ExitStack, pin_factory=None) -> None:
        from gpiozero import DigitalOutputDevice, GPIODevice

        self._trigger = stack.enter_context(DigitalOutputDevice(TRIG, pin_factory=pin_factory))
        self._echo = stack.enter_context(GPIODevice(ECHO, pin_factory=pin_factory))
        self._echo.pin.function = "input"
        self._echo.pin.pull = "down"
        self._echo.pin.bounce = None
        self._echo.pin.edges = "both"
        self._received = Event()
        self._rise = None
        self._distance = None
        self._echo.pin.when_changed = self._edge

    def _edge(self, ticks, high) -> None:
        if high:
            self._rise = ticks
        elif self._rise is not None:
            duration = self._echo.pin_factory.ticks_diff(ticks, self._rise)
            self._rise = None
            distance = duration * 17150
            if 2 <= distance <= 400:
                self._distance = distance
                self._received.set()

    def read(self) -> float | None:
        self._rise = None
        self._distance = None
        self._received.clear()
        if self._echo.pin.state:
            return None
        self._trigger.on()
        try:
            sleep(0.00001)
        finally:
            self._trigger.off()
        return self._distance if self._received.wait(0.04) else None


class GpioRig:
    def __init__(self, *, buzzer: str = "active", pin_factory=None) -> None:
        from gpiozero import LED, Button, Buzzer

        self._stack = ExitStack()
        self._stop = Event()
        self._worker: Thread | None = None
        with self._stack as stack:
            if pin_factory is None:
                pin_factory = _container_pin_factory(stack)
            self._led = stack.enter_context(LED(LED_PIN, pin_factory=pin_factory))
            self._buzzer = None
            if buzzer != "off":
                self._buzzer = stack.enter_context(Buzzer(
                    BUZZER_PIN, active_high=buzzer == "active", pin_factory=pin_factory,
                ))
            self._mode = stack.enter_context(Button(
                MODE_BUTTON, pull_up=True, bounce_time=0.08, pin_factory=pin_factory,
            ))
            self._shutter = stack.enter_context(Button(
                SHUTTER_BUTTON, pull_up=True, bounce_time=0.08, pin_factory=pin_factory,
            ))
            self._distance = Ultrasonic(stack, pin_factory)
            self._stack = stack.pop_all()

    def attach(self, booth: Booth, on_distance=None) -> None:
        self._mode.when_pressed = booth.cycle_theme

        def shutter() -> None:
            if not booth.start():
                booth.wake()

        self._shutter.when_pressed = shutter
        self.feedback("idle")
        self._worker = Thread(target=self._sample, args=(booth, on_distance),
                              name="ultrasonic", daemon=True)
        self._worker.start()

    def _sample(self, booth: Booth, on_distance) -> None:
        recent: deque[float] = deque(maxlen=5)
        misses = 0
        while not self._stop.wait(0.10):
            try:
                distance = self._distance.read()
                if distance is None:
                    misses += 1
                    if misses < 3:
                        continue
                    recent.clear()
                else:
                    misses = 0
                    recent.append(distance)
                    if len(recent) < 3:
                        continue
                filtered = median(recent) if recent else None
                booth.observe(filtered)
                if on_distance is not None:
                    on_distance(filtered)
            except Exception:
                logging.exception("Distance sampling failed")
                booth.observe(None)
                self._stop.wait(1)

    def feedback(self, cue: str) -> None:
        if cue == "idle":
            self._led.blink(0.25, 1.15)
        elif cue == "countdown":
            self._led.blink(0.17, 0.05, n=1)
        elif cue in ("shutter", "result"):
            self._led.on()
        else:
            self._led.off()
        tones = {"ready": (0.12, 1), "countdown": (0.08, 1),
                 "shutter": (0.15, 1), "error": (0.13, 3)}
        if self._buzzer is not None:
            if cue in tones:
                length, repeats = tones[cue]
                self._buzzer.beep(length, 0.09, n=repeats)
            else:
                self._buzzer.off()

    def close(self) -> None:
        self._stop.set()
        if self._worker is not None:
            self._worker.join()
        self._stack.close()
