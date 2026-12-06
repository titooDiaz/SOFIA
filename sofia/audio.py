from __future__ import annotations

import queue
import threading
import time

import numpy as np


class MicrophoneListener:
    """Capture a short utterance using VAD, then transcribe it with Whisper."""

    def __init__(self):
        self._model = None

    def listen_and_transcribe(
        self,
        speech_timeout: float = 12.0,
        silence_seconds: float = 1.2,
        max_seconds: float = 20.0,
        cancel_event: threading.Event | None = None,
    ) -> str | None:
        try:
            import sounddevice as sd
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError("Instala sounddevice y faster-whisper para usar voz.") from exc

        sample_rate = 16000
        chunks: queue.Queue[np.ndarray] = queue.Queue()
        started = time.monotonic()

        def audio_callback(indata, frames, time_info, status):
            if status:
                return
            chunks.put(indata[:, 0].copy())

        try:
            stream = sd.InputStream(
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                blocksize=1024,
                callback=audio_callback,
            )
            stream.start()
        except Exception as exc:
            raise RuntimeError(f"No se pudo abrir el micrófono: {exc}") from exc

        samples: list[np.ndarray] = []
        speech_detected = False
        last_voice = started
        audio_started = started
        threshold = 0.012

        try:
            while time.monotonic() - audio_started < max_seconds:
                if cancel_event and cancel_event.is_set():
                    return None
                try:
                    chunk = chunks.get(timeout=0.2)
                except queue.Empty:
                    if not speech_detected and time.monotonic() - started >= speech_timeout:
                        raise RuntimeError("No detecté voz. Intenta hablar más cerca del micrófono.")
                    if speech_detected and time.monotonic() - last_voice >= silence_seconds:
                        break
                    continue

                samples.append(chunk)
                now = time.monotonic()
                if float(np.sqrt(np.mean(chunk * chunk))) >= threshold:
                    speech_detected = True
                    last_voice = now
                elif not speech_detected and now - started >= speech_timeout:
                    raise RuntimeError("No detecté voz. Intenta hablar más cerca del micrófono.")
                elif speech_detected and now - last_voice >= silence_seconds:
                    break
        finally:
            stream.stop()
            stream.close()

        if cancel_event and cancel_event.is_set():
            return None
        if not speech_detected or not samples:
            raise RuntimeError("No se detectó una instrucción hablada.")
        if self._model is None:
            self._model = WhisperModel("small", device="cpu", compute_type="int8")
        audio = np.concatenate(samples)
        segments, _ = self._model.transcribe(
            audio,
            language="es",
            beam_size=3,
            condition_on_previous_text=False,
        )
        if cancel_event and cancel_event.is_set():
            return None
        text = " ".join(segment.text.strip() for segment in segments).strip()
        if not text:
            raise RuntimeError("No pude transcribir la instrucción.")
        return text
