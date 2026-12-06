from __future__ import annotations

import shutil
import subprocess


class VoiceSynthesizer:
    """Speak through the system eSpeak executable, avoiding native callbacks."""

    def speak(self, text: str) -> str | None:
        text = " ".join(text.split()).strip()
        if not text:
            return None
        text = " ".join(text.split()[:18])
        engine = shutil.which("espeak-ng") or shutil.which("espeak")
        if not engine:
            raise RuntimeError("Instala espeak-ng para habilitar la voz en Ubuntu.")

        result = subprocess.run(
            [engine, "--stdin", "-v", "es+f3", "-s", "160", "-p", "65"],
            input=text,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if result.returncode:
            details = result.stderr.strip() or f"código {result.returncode}"
            raise RuntimeError(f"Falló la síntesis de voz: {details}")
        return "spoken"
