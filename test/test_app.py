from types import SimpleNamespace

from sofia.app import create_app


class FakeExecutor:
    def __init__(self, *args, **kwargs):
        pass

    def run(self, instruction):
        return {
            "status": "completed",
            "message": "Listo, pude abrir Firefox.",
            "plan": [{"tool": "open_application"}],
            "actions": [{"tool": "open_application", "result": {"ok": True}}],
        }

    def stop(self):
        pass


class FakeVoice:
    def speak(self, text):
        return "spoken"


def test_task_api_returns_only_short_result(monkeypatch, tmp_path):
    settings = SimpleNamespace(
        state_dir=tmp_path,
        max_steps=60,
        task_timeout_seconds=900,
        gemini_api_key="",
    )
    monkeypatch.setattr("sofia.app.SETTINGS", settings)
    monkeypatch.setattr("sofia.app.TaskExecutor", FakeExecutor)
    monkeypatch.setattr("sofia.app.VoiceSynthesizer", FakeVoice)

    response = create_app().test_client().post(
        "/api/tasks",
        json={"instruction": "Abre Firefox"},
    )

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "completed",
        "message": "Listo, pude abrir Firefox.",
    }
