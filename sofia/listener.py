from __future__ import annotations

import os
from pathlib import Path


class SpeechListener:
    def __init__(self):
        self._model = None

    def transcribe_file(self, filename: str, language: str = "es") -> str:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("faster-whisper no está instalado.") from exc
        if self._model is None:
            self._model = WhisperModel("small", device="cpu", compute_type="int8")
        segments, _ = self._model.transcribe(filename, language=language)
        return "".join(segment.text for segment in segments).strip()
