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
    assert calls[0][0][0] == [
        "/usr/bin/espeak-ng",
        "--stdin",
        "-v",
        "es+f3",
        "-s",
        "160",
        "-p",
        "65",
    ]
    assert calls[0][1]["input"] == "Hola SOFIA"
    assert "shell" not in calls[0][1]


def test_speech_reports_missing_system_engine(monkeypatch):
    monkeypatch.setattr("sofia.voice.shutil.which", lambda _: None)

    with pytest.raises(RuntimeError, match="espeak-ng"):
        VoiceSynthesizer().speak("Hola")


def test_speech_is_limited_to_a_short_result(monkeypatch):
    calls = []

    def fake_run(*args, **kwargs):
        calls.append(kwargs["input"])
        return subprocess.CompletedProcess(args[0], 0, "", "")

    monkeypatch.setattr("sofia.voice.shutil.which", lambda _: "/usr/bin/espeak-ng")
    monkeypatch.setattr("sofia.voice.subprocess.run", fake_run)

    VoiceSynthesizer().speak("una dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho diecinueve veinte")

    assert len(calls[0].split()) == 18
