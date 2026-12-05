from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable


class SpaceActivation:
    """Activate after a continuous hold; report unsupported global hooks clearly."""

    def __init__(
        self,
        seconds: float,
        on_activate: Callable[[], None],
        on_progress: Callable[[float], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ):
        self.seconds = seconds
        self.on_activate = on_activate
        self.on_progress = on_progress
        self.on_error = on_error
        self._running = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _run(self) -> None:
        try:
            from pynput import keyboard

            held = {"value": False}
            activated = {"value": False}

            def press(key):
                if key == keyboard.Key.space and not held["value"]:
                    held["value"] = True
                    activated["value"] = False
                    self._report_progress(0.0)
                    threading.Thread(
                        target=self._hold,
                        args=(held, activated),
                        daemon=True,
                    ).start()

            def release(key):
                if key == keyboard.Key.space:
                    held["value"] = False
                    if not activated["value"]:
                        self._report_progress(0.0)

            with keyboard.Listener(on_press=press, on_release=release) as listener:
                while self._running and listener.is_alive():
                    time.sleep(0.1)
        except Exception as exc:
            session = os.getenv("XDG_SESSION_TYPE", "unknown").lower()
            if session == "wayland":
                message = (
                    "La captura global de Espacio no está disponible con pynput en Wayland. "
                    "Inicia sesión en Ubuntu con Xorg para usar esta activación."
                )
            else:
                message = f"No se pudo iniciar el atajo global de Espacio: {exc}"
            if self.on_error:
                self.on_error(message)

    def _hold(self, held: dict[str, bool], activated: dict[str, bool]) -> None:
        started = time.monotonic()
        while self._running and held["value"]:
            elapsed = time.monotonic() - started
            self._report_progress(min(elapsed / self.seconds, 1.0))
            if elapsed >= self.seconds:
                activated["value"] = True
                self.on_activate()
                return
            time.sleep(0.016)

    def _report_progress(self, progress: float) -> None:
        if self.on_progress:
            self.on_progress(progress)
