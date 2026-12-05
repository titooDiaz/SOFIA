from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any


class TaskMemory:
    def __init__(self, state_dir: Path):
        self.path = state_dir / "memory.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {"conversation": [], "tasks": []}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data = loaded
            except (json.JSONDecodeError, OSError):
                pass

    def add(self, role: str, content: str) -> None:
        with self._lock:
            self._data.setdefault("conversation", []).append({"role": role, "content": content})
            self._data["conversation"] = self._data["conversation"][-20:]
            self._save()

    def save_task(self, task: dict[str, Any]) -> None:
        with self._lock:
            self._data.setdefault("tasks", []).append(task)
            self._data["tasks"] = self._data["tasks"][-100:]
            self._save()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._data))

    def _save(self) -> None:
        self.path.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.path.chmod(0o600)
