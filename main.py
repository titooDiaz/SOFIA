import os
import threading

from PyQt5.QtWidgets import QApplication

from sofia.app import create_app
from sofia.activation import SpaceActivation
from sofia.overlay import OverlayController
from sofia.config import SETTINGS
from sofia.audio import MicrophoneListener


app = create_app()


if __name__ == "__main__":
    if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    qt_app = QApplication.instance() or QApplication([])
    overlay = OverlayController()
    components = app.extensions["sofia"]
    runtime = components["runtime"]
    executor = components["executor"]
    memory = components["memory"]
    voice = components["voice"]
    user_settings = components["settings"]
    microphone = MicrophoneListener()
    session_lock = threading.Lock()
    current_session = {"cancel_event": None}
    capture_finalize = {"event": None}

    def update_status(status: str, message: str = "") -> None:
        runtime.update({"status": status, "message": message})

    def activated() -> None:
        cancel_event = threading.Event()
        finalize_event = threading.Event()
        with session_lock:
            previous = current_session["cancel_event"]
            if previous:
                previous.set()
            current_session["cancel_event"] = cancel_event
            capture_finalize["event"] = finalize_event
        overlay.show_active("Escuchando")
        update_status("listening", "Escuchando")
        threading.Thread(
            target=listen_and_execute,
            args=(cancel_event, finalize_event),
            daemon=True,
        ).start()

    def deactivated() -> None:
        with session_lock:
            cancel_event = current_session["cancel_event"]
            current_session["cancel_event"] = None
            finalize_event = capture_finalize["event"]
            capture_finalize["event"] = None
        if cancel_event:
            cancel_event.set()
        executor.stop()
        overlay.hide()
        update_status("ready", "SOFIA está desactivada.")

    def manual_finalize() -> None:
        with session_lock:
            finalize_event = capture_finalize["event"]
        if finalize_event:
            finalize_event.set()
            overlay.show_active("Transcribiendo")
            update_status("transcribing", "Transcribiendo")
        else:
            deactivated()

    def listen_and_execute(cancel_event: threading.Event, finalize_event: threading.Event) -> None:
        try:
            instruction = microphone.listen_and_transcribe(
                silence_seconds=user_settings.get()["silence_seconds"],
                cancel_event=cancel_event,
                finalize_event=finalize_event,
                on_state=lambda state: (
                    overlay.show_active(str(state.value).replace("_", " ").title())
                    if state.value in {"LISTENING", "SPEECH_DETECTED", "SILENCE_DETECTED", "FINALIZING", "PROCESSING"}
                    else None
                ),
                on_partial=lambda text: overlay.set_message(text[:45]),
            )
            if not instruction or cancel_event.is_set():
                activation.reset()
                return
            with session_lock:
                capture_finalize["event"] = None
                if current_session["cancel_event"] is cancel_event:
                    current_session["cancel_event"] = None
            activation.reset()
            update_status("processing", "Analizando solicitud.")
            overlay.set_message("Analizando solicitud")
            memory.add("user", instruction)
            result = executor.run(instruction, cancel_event=cancel_event)
            if cancel_event.is_set() or result.get("status") == "stopped":
                return
            message = str(result.get("message", ""))
            if message:
                memory.add("assistant", message)
                voice.speak(message)
            update_status(str(result.get("status", "completed")), message)
            overlay.set_message(message or "Listo")
            cancel_event.wait(2.5)
        except Exception as exc:
            if cancel_event.is_set():
                return
            activation.reset()
            message = "No pude completar la tarea; ocurrió un error."
            update_status("error", message)
            overlay.set_message(message)
            voice.speak(message)
            cancel_event.wait(2.5)
        finally:
            if not cancel_event.is_set():
                overlay.hide()

    activation = SpaceActivation(
        user_settings.get()["activation_seconds"],
        activated,
        overlay.show_progress,
        lambda message: update_status("error", message),
        deactivated,
        manual_finalize,
    )
    components["activation"] = activation
    components["deactivate"] = activation.deactivate
    overlay.start()
    runtime.update({
        "status": "ready",
        "message": f"Mantén ESPACIO durante {activation.seconds:g} segundos para activar.",
    })
    activation.start()
    server = threading.Thread(
        target=lambda: app.run(
            host=SETTINGS.host,
            port=SETTINGS.port,
            debug=False,
            use_reloader=False,
            threaded=True,
        ),
        daemon=True,
    )
    server.start()
    try:
        overlay.run()
    finally:
        activation.stop()
