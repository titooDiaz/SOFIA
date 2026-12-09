from __future__ import annotations

import os

from flask import Flask, jsonify, render_template, request

from .config import SETTINGS
from .executor import TaskExecutor
from .gemini import GeminiProvider
from .memory import TaskMemory
from .permissions import CATEGORIES, PermissionManager
from .settings import UserSettings
from .voice import VoiceSynthesizer


def create_app() -> Flask:
    app = Flask(
        __name__,
        template_folder="../templates",
        static_folder="../static",
    )
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

    permissions = PermissionManager(SETTINGS.state_dir)
    memory = TaskMemory(SETTINGS.state_dir)
    user_settings = UserSettings(SETTINGS.state_dir)
    provider = GeminiProvider()
    voice = VoiceSynthesizer()
    activation_seconds = user_settings.get()["activation_seconds"]
    runtime = {
        "status": "inactive",
        "message": f"Mantén ESPACIO durante {activation_seconds:g} segundos para activar.",
    }

    executor = TaskExecutor(
        provider,
        permissions,
        memory,
        SETTINGS.max_steps,
        SETTINGS.task_timeout_seconds,
        retry_limit=user_settings.get()["retry_limit"],
        on_progress=lambda message: runtime.update({
            "status": "executing",
            "message": message,
        }),
    )
    app.extensions["sofia"] = {
        "runtime": runtime,
        "executor": executor,
        "memory": memory,
        "voice": voice,
        "settings": user_settings,
        "activation": None,
    }

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/status")
    def status():
        return jsonify({
            **runtime,
            "gemini_configured": bool(SETTINGS.gemini_api_key),
            "activation_seconds": user_settings.get()["activation_seconds"],
            "silence_seconds": user_settings.get()["silence_seconds"],
            "session_type": os.getenv("XDG_SESSION_TYPE", "unknown"),
            "desktop": os.getenv("XDG_CURRENT_DESKTOP", "unknown"),
        })

    @app.get("/api/settings")
    def get_settings():
        return jsonify(user_settings.get())

    @app.post("/api/settings")
    def update_settings():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "Se esperaba un objeto JSON con los ajustes."}), 400
        try:
            updated = user_settings.update(data)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        executor.retry_limit = updated["retry_limit"]
        activation = app.extensions["sofia"].get("activation")
        if activation is not None:
            activation.set_seconds(updated["activation_seconds"])
        if runtime["status"] == "ready":
            runtime["message"] = (
                f"Mantén ESPACIO durante {updated['activation_seconds']:g} segundos para activar."
            )
        return jsonify(updated)

    @app.get("/api/permissions")
    def get_permissions():
        return jsonify({"categories": CATEGORIES, "modes": permissions.modes(), "pending": permissions.pending})

    @app.post("/api/permissions/<category>")
    def set_permission(category: str):
        data = request.get_json(silent=True) or {}
        mode = data.get("mode")
        try:
            permissions.set_mode(category, mode)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        return jsonify({"category": category, "mode": mode})

    @app.post("/api/permissions/request/<request_id>")
    def respond_permission(request_id: str):
        data = request.get_json(silent=True) or {}
        approved = data.get("approved") is True
        result = permissions.respond(request_id, approved)
        if result is None:
            return jsonify({"error": "Solicitud no encontrada"}), 404
        return jsonify(result)

    @app.post("/api/tasks")
    def run_task():
        data = request.get_json(silent=True) or {}
        instruction = str(data.get("instruction", "")).strip()
        if not instruction:
            return jsonify({"error": "La instrucción no puede estar vacía."}), 400
        memory.add("user", instruction)
        runtime.update({"status": "processing", "message": "Procesando tarea."})
        result = executor.run(instruction)
        status_value = str(result.get("status", "error"))
        message = str(result.get("message", "No pude completar la tarea."))
        runtime.update({"status": status_value, "message": message})
        if message:
            memory.add("assistant", message)
            voice.speak(message)
        return jsonify({"status": status_value, "message": message})

    @app.post("/api/tasks/stop")
    def stop_task():
        deactivate = app.extensions["sofia"].get("deactivate")
        if deactivate:
            deactivate()
        executor.stop()
        return jsonify({"status": "stopping"})

    @app.get("/api/memory")
    def get_memory():
        return jsonify(memory.snapshot())

    return app
