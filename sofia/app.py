from __future__ import annotations

import os
from flask import Flask, jsonify, render_template, request

from .config import SETTINGS
from .gemini import GeminiProvider
from .memory import TaskMemory
from .permissions import CATEGORIES, PermissionManager
from .executor import TaskExecutor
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
    provider = GeminiProvider()
    executor = TaskExecutor(provider, permissions, memory, SETTINGS.max_steps, SETTINGS.task_timeout_seconds)
    voice = VoiceSynthesizer()
    runtime = {
        "status": "inactive",
        "message": "Mantén ESPACIO durante 3 segundos para activar.",
    }
    app.extensions["sofia"] = {
        "runtime": runtime,
        "executor": executor,
        "memory": memory,
        "voice": voice,
    }

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/status")
    def status():
        return jsonify({
            **runtime,
            "gemini_configured": bool(SETTINGS.gemini_api_key),
            "session_type": os.getenv("XDG_SESSION_TYPE", "unknown"),
            "desktop": os.getenv("XDG_CURRENT_DESKTOP", "unknown"),
        })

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
        runtime.update({"status": result.get("status", "error"), "message": result.get("message", "")})
        if result.get("message"):
            memory.add("assistant", str(result["message"]))
            voice.speak(str(result["message"]))
        return jsonify(result)

    @app.post("/api/tasks/stop")
    def stop_task():
        executor.stop()
        return jsonify({"status": "stopping"})

    @app.get("/api/memory")
    def get_memory():
        return jsonify(memory.snapshot())

    return app
