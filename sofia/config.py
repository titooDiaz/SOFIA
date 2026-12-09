from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 3000
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-2.5-flash"))
    ollama_model: str = field(default_factory=lambda: os.getenv("OLLAMA_MODEL", "qwen3:1.7b"))
    activation_seconds: float = field(default_factory=lambda: float(os.getenv("ACTIVATION_SECONDS", "3")))
    silence_seconds: float = field(default_factory=lambda: float(os.getenv("SILENCE_SECONDS", "1")))
    max_steps: int = field(default_factory=lambda: int(os.getenv("MAX_TASK_STEPS", "60")))
    task_timeout_seconds: int = field(default_factory=lambda: int(os.getenv("TASK_TIMEOUT_SECONDS", "900")))
    state_dir: Path = field(default_factory=lambda: Path(os.getenv("SOFIA_STATE_DIR", "~/.local/state/sofia")).expanduser())

    def __post_init__(self) -> None:
        object.__setattr__(self, "state_dir", self.state_dir)


SETTINGS = Settings()
