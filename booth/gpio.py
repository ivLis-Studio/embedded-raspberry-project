import os
from contextlib import ExitStack
from threading import Lock, Timer
from time import monotonic

from .controller import Booth


LEFT_BUTTON, RIGHT_BUTTON = 17, 27
LED_PIN, BUZZER_PIN = 22, 18
CHORD_SECONDS = .3


class ButtonChord:
    def __init__(self, booth: Booth) -> None:
        self._booth = booth
        self._lock = Lock()
        self._pending: tuple[int, float, Timer] | None = None
        self._pressed: set[int] = set()
        self._paired = False
        self._closed = False

    def press(self, direction: int) -> None:
        with self._lock:
            if self._closed or direction in self._pressed:
                return
            now = monotonic()
            self._pressed.add(direction)
            if self._paired:
                return
            if self._pending is not None:
                other, started, timer = self._pending
                timer.cancel()
                self._pending = None
                if direction != other and now - started <= CHORD_SECONDS:
                    self._paired = True
                    self._booth.confirm()
                    return
                self._booth.navigate(other)
            timer = Timer(CHORD_SECONDS, self._single, (now,))
            timer.daemon = True
            self._pending = (direction, now, timer)
            timer.start()

    def _single(self, started: float) -> None:
        with self._lock:
            if self._pending is not None and self._pending[1] == started:
                direction = self._pending[0]
                self._pending = None
                self._booth.navigate(direction)

    def release(self, direction: int) -> None:
        with self._lock:
            self._pressed.discard(direction)
            if not self._pressed:
                self._paired = False

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._pending is not None:
                self._pending[2].cancel()
                self._pending = None


def _container_pin_factory(stack: ExitStack):
    revision = os.environ.get("BOOTH_PI_REVISION")
    if revision is None:
        return None

    from gpiozero.pins.lgpio import LGPIOFactory

    class ContainerPiFactory(LGPIOFactory):
        def _get_revision(self):
            return int(revision, 16)

    return stack.enter_context(ContainerPiFactory(chip=0))


class GpioRig:
    def __init__(self, *, buzzer: str = "active", pin_factory=None) -> None:
        from gpiozero import LED, Button, Buzzer

        self._stack = ExitStack()
        with self._stack as stack:
            if pin_factory is None:
                pin_factory = _container_pin_factory(stack)
            self._led = stack.enter_context(LED(LED_PIN, pin_factory=pin_factory))
            self._buzzer = None
            if buzzer != "off":
                self._buzzer = stack.enter_context(Buzzer(
                    BUZZER_PIN, active_high=buzzer == "active", pin_factory=pin_factory,
                ))
            self._left = stack.enter_context(Button(
                LEFT_BUTTON, pull_up=True, bounce_time=0.04, pin_factory=pin_factory,
            ))
            self._right = stack.enter_context(Button(
                RIGHT_BUTTON, pull_up=True, bounce_time=0.04, pin_factory=pin_factory,
            ))
            self._stack = stack.pop_all()

    def attach(self, booth: Booth) -> None:
        buttons = ButtonChord(booth)
        self._stack.callback(buttons.close)
        self._left.when_pressed = lambda: buttons.press(-1)
        self._right.when_pressed = lambda: buttons.press(1)
        self._left.when_released = lambda: buttons.release(-1)
        self._right.when_released = lambda: buttons.release(1)
        self.feedback("idle")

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
        self._stack.close()
