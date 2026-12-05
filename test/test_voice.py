import subprocess

import pytest

from sofia.voice import VoiceSynthesizer


def test_speech_uses_espeak_stdin_without_python_callbacks(monkeypatch):
    calls = []

    def fake_run(*args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(args[0], 0, "", "")

    monkeypatch.setattr("sofia.voice.shutil.which", lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None)
    monkeypatch.setattr("sofia.voice.subprocess.run", fake_run)

    assert VoiceSynthesizer().speak("  Hola   SOFIA  ") == "spoken"
    assert calls[0][0][0] == ["/usr/bin/espeak-ng", "--stdin", "-v", "es", "-s", "175"]
    assert calls[0][1]["input"] == "Hola SOFIA"
    assert "shell" not in calls[0][1]


def test_speech_reports_missing_system_engine(monkeypatch):
    monkeypatch.setattr("sofia.voice.shutil.which", lambda _: None)

    with pytest.raises(RuntimeError, match="espeak-ng"):
        VoiceSynthesizer().speak("Hola")
