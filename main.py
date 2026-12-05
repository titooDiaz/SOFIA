import os
import threading
import time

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
    microphone = MicrophoneListener()

    def update_status(status: str, message: str = "") -> None:
        runtime.update({"status": status, "message": message})

    def activated() -> None:
        overlay.show_active("Escuchando...")
        update_status("listening", "Escuchando...")
        threading.Thread(target=listen_and_execute, daemon=True).start()

    def listen_and_execute() -> None:
        try:
            instruction = microphone.listen_and_transcribe()
            update_status("processing", f"Instrucción: {instruction}")
            overlay.set_message("Procesando...")
            memory.add("user", instruction)
            result = executor.run(instruction)
            message = str(result.get("message", ""))
            if message:
                memory.add("assistant", message)
                voice.speak(message)
            update_status(str(result.get("status", "completed")), message)
            overlay.set_message(message or "Listo")
            time.sleep(2.5)
        except Exception as exc:
            update_status("error", str(exc))
            overlay.set_message("Error: " + str(exc)[:65])
            time.sleep(4)
        finally:
            overlay.hide()

    activation = SpaceActivation(
        SETTINGS.activation_seconds,
        activated,
        overlay.show_progress,
        lambda message: update_status("error", message),
    )
    overlay.start()
    runtime.update({"status": "ready", "message": "Mantén ESPACIO durante 3 segundos para activar."})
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
