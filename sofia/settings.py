from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any


DEFAULTS: dict[str, Any] = {
    "activation_seconds": 3.0,
    "silence_seconds": 1.0,
    "retry_limit": 5,
}


class UserSettings:
    def __init__(self, state_dir: Path):
        self.path = state_dir / "settings.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._values = DEFAULTS.copy()
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                stored = {}
            if isinstance(stored, dict):
                self._values.update({key: value for key, value in stored.items() if key in DEFAULTS})
        self._values = self._validated(self._values)

    def get(self) -> dict[str, Any]:
        with self._lock:
            return self._values.copy()

    def update(self, updates: dict[str, Any]) -> dict[str, Any]:
        unknown = set(updates) - set(DEFAULTS)
        if unknown:
            raise ValueError(f"Ajustes desconocidos: {', '.join(sorted(unknown))}")
        with self._lock:
            updated = self._validated({**self._values, **updates})
            self.path.write_text(json.dumps(updated, ensure_ascii=False, indent=2), encoding="utf-8")
            self.path.chmod(0o600)
            self._values = updated
            return updated.copy()

    @staticmethod
    def _validated(values: dict[str, Any]) -> dict[str, Any]:
        try:
            activation_seconds = float(values["activation_seconds"])
            silence_seconds = float(values["silence_seconds"])
            retry_value = values["retry_limit"]
            if isinstance(retry_value, bool) or float(retry_value) != int(retry_value):
                raise ValueError
            retry_limit = int(retry_value)
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError("Duración de ESPACIO y límite de reintentos deben ser números válidos.") from exc
        if not 0.5 <= activation_seconds <= 10:
            raise ValueError("La duración de ESPACIO debe estar entre 0.5 y 10 segundos.")
        if not 0.25 <= silence_seconds <= 5:
            raise ValueError("El silencio debe estar entre 0.25 y 5 segundos.")
        if not 0 <= retry_limit <= 10:
            raise ValueError("El límite de reintentos debe estar entre 0 y 10.")
        return {
            "activation_seconds": activation_seconds,
            "silence_seconds": silence_seconds,
            "retry_limit": retry_limit,
        }
