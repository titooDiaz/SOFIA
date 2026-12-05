from __future__ import annotations

import json
from typing import Any

from .config import SETTINGS


class GeminiProvider:
    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or SETTINGS.gemini_api_key
        self.model = model or SETTINGS.gemini_model

    def plan(self, instruction: str, context: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY no está configurada.")

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise RuntimeError("El SDK de Gemini no está instalado.") from exc

        client = genai.Client(api_key=self.api_key)
        prompt = (
            "Eres SOFIA, un agente autónomo de escritorio para Ubuntu. "
            "Devuelve JSON únicamente con claves: plan, message, final. "
            "El plan es una lista de pasos con id, description, tool, arguments. "
            "Herramientas disponibles: terminal, open_application, mouse_move, mouse_click, "
            "keyboard_type, keyboard_hotkey, screenshot, wait, none. "
            "No uses herramientas peligrosas. Requiere verificación observable.\n"
            f"Instrucción: {instruction}\nContexto: {json.dumps(context, ensure_ascii=False)}"
        )
        response = client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0,
            ),
        )
        try:
            parsed = json.loads(response.text)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Gemini no devolvió JSON válido.") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("Gemini devolvió una respuesta inválida.")
        return parsed
