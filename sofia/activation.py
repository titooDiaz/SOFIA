from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable


class SpaceActivation:
    """Activate on a sustained hold and toggle off on the next Space press."""

    def __init__(
        self,
        seconds: float,
        on_activate: Callable[[], None],
        on_progress: Callable[[float], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_deactivate: Callable[[], None] | None = None,
        on_manual_finalize: Callable[[], None] | None = None,
    ):
        self.seconds = seconds
        self.on_activate = on_activate
        self.on_progress = on_progress
        self.on_error = on_error
        self.on_deactivate = on_deactivate
        self.on_manual_finalize = on_manual_finalize
        self._running = False
        self._thread: threading.Thread | None = None
        self._state_lock = threading.Lock()
        self._key_held = False
        self._activated = False
        self._hold_state: tuple[dict[str, bool], dict[str, bool]] | None = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        with self._state_lock:
            if self._hold_state:
                self._hold_state[0]["value"] = False
            self._activated = False

    def set_seconds(self, seconds: float) -> None:
        self.seconds = seconds

    def deactivate(self) -> bool:
        with self._state_lock:
            if not self._activated:
                return False
            self._activated = False
            self._hold_state = None
        self._report_progress(0.0)
        if self.on_deactivate:
            self.on_deactivate()
        return True

    def reset(self) -> None:
        """Clear activation after a capture finishes without firing stop callbacks."""
        with self._state_lock:
            self._activated = False
            self._hold_state = None
        self._report_progress(0.0)

    def _run(self) -> None:
        try:
            from pynput import keyboard

            def press(key):
                if key == keyboard.Key.space:
                    self._handle_space_press()

            def release(key):
                if key == keyboard.Key.space:
                    self._handle_space_release()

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
        duration = self.seconds
        while self._running and held["value"]:
            elapsed = time.monotonic() - started
            self._report_progress(min(elapsed / duration, 1.0))
            if elapsed >= duration:
                with self._state_lock:
                    if not self._running or not held["value"]:
                        return
                    activated["value"] = True
                    self._activated = True
                self.on_activate()
                return
            time.sleep(0.016)

    def _handle_space_press(self) -> None:
        deactivate = False
        with self._state_lock:
            if self._key_held:
                return
            self._key_held = True
            if self._activated:
                self._activated = False
                self._hold_state = None
                deactivate = True
            else:
                held = {"value": True}
                activated = {"value": False}
                self._hold_state = (held, activated)

        if deactivate:
            self._report_progress(0.0)
            if self.on_manual_finalize:
                self.on_manual_finalize()
            elif self.on_deactivate:
                self.on_deactivate()
            return

        self._report_progress(0.0)
        threading.Thread(
            target=self._hold,
            args=(held, activated),
            daemon=True,
        ).start()

    def _handle_space_release(self) -> None:
        with self._state_lock:
            self._key_held = False
            if self._hold_state:
                self._hold_state[0]["value"] = False
            should_reset_progress = not self._activated
        if should_reset_progress:
            self._report_progress(0.0)

    def _report_progress(self, progress: float) -> None:
        if self.on_progress:
            self.on_progress(progress)
